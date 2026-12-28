// Hold delivery of one real H108. An explicit local E07 event is needed to
// exercise a same-epoch reconnect without actually updating a running server.
// In a separate Python-only context the ephemeral app sends its own E07.
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

async function run(native) {
  const access = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      await page.addInitScript(() => {
        const transport = window.fetch.bind(window)
        const probe = (window.readerTest = { sent: 0, wireEvents: 0, snapshot: false })
        window.WebSocket = new Proxy(window.WebSocket, {
          construct(W, args) {
            const ws = new W(...args)
            if (!Array.isArray(args[1]) || !args[1].includes('codex-rc-v2')) return ws
            ws.addEventListener('message', (event) => {
              const f = JSON.parse(event.data)
              if (f.type === 'transcript.live' && event.isTrusted && f.reset === true) probe.snapshot = true
              if (f.type === 'service.updating' && f.schemaVersion === 2 && event.isTrusted)
                probe.wireEvents++
            })
            probe.inject = () => {
              if (ws.readyState !== W.OPEN) throw Error()
              ws.dispatchEvent(
                new MessageEvent('message', {
                  data: JSON.stringify({ type: 'service.updating', schemaVersion: 2 }),
                }),
              )
            }
            return ws
          },
        })
        window.fetch = async (path, init) => {
          const url = new URL(path, location.href)
          const pending = transport(path, init)
          if (url.origin !== location.origin || !url.pathname.endsWith('/transcript') || ++probe.sent !== 1)
            return pending
          const response = await pending
          const { targetId, threadId, epoch } = await response.clone().json()
          probe.first = { targetId, threadId, epoch }
          probe.signal = init.signal
          await new Promise((resolve) => {
            probe.release = resolve
          })
          return response
        }
      })
      const sockets = [],
        requests = []
      page.on('websocket', (socket) => {
        const state = { events: 0, targets: 0, subscriptions: 0 }
        sockets.push(state)
        socket.on('framereceived', ({ payload }) => {
          const f = JSON.parse(payload)
          if (f.type === 'targets.changed') state.targets++
          if (f.type === 'service.updating' && f.schemaVersion === 2) state.events++
        })
        socket.on('framesent', ({ payload }) => {
          if (JSON.parse(payload).type === 'transcript.subscribe') state.subscriptions++
        })
      })
      const initial = page.waitForResponse(api + 'targets')
      await page.goto(origin)
      const { deviceId } = await login(page, 'admin', password, activate)
      const t = (await (await initial).json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      const raw = await row.getAttribute('data-thread-id')
      const path = access.select(api + 'targets/' + encodeURIComponent(t.id), raw)
      const endpoint = path + '/transcript?'
      const head = (r) => r.url().startsWith(endpoint) && !new URL(r.url()).searchParams.has('cursor')
      page.on('request', (q) => {
        if (head(q)) requests.push(q)
      })
      await page.waitForFunction(() => !!window.readerTest.inject)
      const control = page.waitForResponse(path + '/control')
      control.catch(() => {})
      const [first] = await Promise.all([page.waitForResponse(head), activate(row.locator('.thread-row'))])
      // Keep only the H108 delivery in flight. A native delta sent before
      // the account and initial subscription settle is not an update test.
      const confirmed = await control
      await page.waitForFunction(() => !!window.readerTest.release && window.readerTest.snapshot)
      const before = await page.evaluate(() => window.readerTest.first)
      const current = (r) => r.targetId === t.id && r.threadId === raw && r.epoch === before.epoch
      const valid = (q) =>
        q.method() === 'GET' &&
        q.headers()['x-rc-device'] === deviceId &&
        new URL(q.url()).searchParams.get('archived') === 'false'
      const notice = page.getByText('服务更新中，正在自动重连…', { exact: true })
      check(
        'FE5.update.held',
        first.ok() &&
          confirmed.ok() &&
          sockets[0]?.subscriptions === 1 &&
          current(before) &&
          !!before.epoch &&
          requests.length === 1 &&
          valid(requests[0]) &&
          sockets.length === 1 &&
          sockets[0].targets > 0 &&
          (await page.evaluate(() => !window.readerTest.signal.aborted)),
        '当前设备已获真实首屏，暂扣交付时选择有效、读取尚未取消',
      )
      const next = native ? null : page.waitForResponse(head)
      next?.catch(() => {})
      if (native) await signal('notify')
      else {
        await page.evaluate(() => window.readerTest.inject())
        await signal('next')
      }
      await notice.waitFor()
      const state = await page.evaluate(() => {
        const p = window.readerTest
        const result = { aborted: p.signal.aborted, events: p.wireEvents, reads: p.sent }
        p.release()
        return result
      })
      check(
        native ? 'W12-244.native' : 'W12-244.controlled',
        state.aborted &&
          state.reads === 1 &&
          state.events === Number(native) &&
          sockets[0].events === Number(native) &&
          (await notice.isVisible()) &&
          requests.length === 1,
        native
          ? '临时 Python 应用向本设备发送真实 E07，更新提示可见，原历史读取已取消，未执行实际更新'
          : '本页向已连接的浏览器 WebSocket 派发受控 E07 事件，更新提示可见且先取消原读取，未把事件计作服务发送',
      )
      if (native) return
      const after = await next
      const latest = await after.json()
      await notice.waitFor({ state: 'detached' })
      const panel = page.locator('.chat .transcript')
      await panel.getByText('First checkpoint since update', { exact: true }).waitFor()
      check(
        'W12-245.controlled',
        after.ok() &&
          current(latest) &&
          latest.turns.some((t) =>
            t.items.some((i) => i.id === 'answer' && i.text === 'First checkpoint since update'),
          ) &&
          requests.length === 2 &&
          requests.every(valid) &&
          sockets.length === 2 &&
          sockets[1].targets > 0 &&
          sockets[1].subscriptions === 1 &&
          sockets.every((s) => !s.events) &&
          !(await panel.getByText('First checkpoint', { exact: true }).count()) &&
          (await panel.locator('.message').count()) === 1 &&
          !writes.some((u) => u.endsWith('/messages')),
        '受控 E07 后第二条真实工作台通道以原代次重新订阅一次，原选择无游标补读真实最新 H108，未显示旧结果或重发消息',
      )
    },
    access.permit,
  )
}
await pair(async () => {
  await run(false)
  if (mode === 'python') await run(true)
})
