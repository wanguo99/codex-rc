// Observe only the scope and mode fields on a real device WSS. No fake
// response or event is injected into the browser's data channel.
import { narrow, button, check, pair, fixture, origin } from './registry_fixture.mjs'
import { reader, signal, rust, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
async function until(ready, timeout = 16000) {
  const end = Date.now() + timeout
  do {
    const value = await ready()
    if (value) return value
    await wait(45)
  } while (Date.now() < end)
  throw Error()
}
async function run(page, writes, activate) {
  await page.addInitScript(() => {
    const Native = window.WebSocket
    let current
    window.WebSocket = new Proxy(Native, {
      construct(target, args) {
        current = Reflect.construct(target, args)
        return current
      },
    })
    window.disconnectFixture = () => current.close()
    window.fixtureVisible = (visible) => {
      Object.defineProperty(document, 'visibilityState', {
        configurable: true,
        get: () => (visible ? 'visible' : 'hidden'),
      })
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => !visible })
      document.dispatchEvent(new Event('visibilitychange'))
    }
  })
  const streams = [],
    reads = []
  page.on('websocket', (ws) => {
    const record = { url: ws.url(), sent: [], frames: [], closed: false }
    streams.push(record)
    ws.on('close', () => (record.closed = true))
    ws.on('framesent', ({ payload }) => {
      const m = JSON.parse(payload)
      if (m.type === 'transcript.subscribe') record.sent.push(m)
    })
    ws.on('framereceived', ({ payload }) => {
      const { type, schemaVersion, subscription, targetId, epoch, threadId, collaboration, reset } =
        JSON.parse(payload)
      if (type === 'transcript.live')
        record.frames.push({ schemaVersion, subscription, targetId, epoch, threadId, collaboration, reset })
    })
  })
  const { plan, header, read, control, deviceId, raw, path, target, epoch, requests, transcript } =
    await selectActive(page, activate)
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const label = plan.locator('button.plan-mode')
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const original = 'preserved synthetic entry'
  const same = async () =>
    (await draft.inputValue()) === original &&
    !writes.some((u) => u.startsWith(path + '/settings') || u.startsWith(path + '/messages'))
  const count = () => requests.filter((q) => q.url() === control).length
  const ready = async (mode) =>
    (await box.isEnabled()) &&
    (await box.isChecked()) === (mode === 'plan') &&
    (await label.isEnabled()) &&
    (await label.innerText()) === (mode === 'plan' ? '关闭 Plan' : '开启 Plan')
  const valid = (s, f) => {
    const sub = s.sent.at(-1)
    return (
      s.url === origin.replace(/^https:/, 'wss:') + '/api/v2/events' &&
      s.sent.length === 1 &&
      sub.scope.target === target &&
      sub.scope.epoch === epoch &&
      sub.scope.threadId === raw &&
      sub.subscription === f.subscription &&
      f.schemaVersion === 2 &&
      f.targetId === target &&
      f.epoch === epoch &&
      f.threadId === raw
    )
  }
  page.on('response', async (r) => {
    if (r.url() !== control || !r.ok()) return
    try {
      const d = await r.json()
      if (
        d.targetId === target &&
        d.thread.id === raw &&
        d.epoch === epoch &&
        r.request().headers()['x-rc-device'] === deviceId
      )
        reads.push({ mode: d.thread.collaborationMode, revision: d.thread.modeRevision })
    } catch {}
  })
  await draft.fill(original)
  await read('plan', () => activate(header))
  await label.waitFor()
  const stream = streams[0]
  await until(() => stream.frames.length)
  check(
    'FE8.E05.initial',
    valid(stream, stream.frames[0]) && stream.frames[0].reset && (await same()),
    '授权 WSS 首帧属于唯一目标、代次、会话和订阅，浮窗与草稿已就绪',
  )
  await transcript.evaluate((el) => {
    el.scrollTop = 180
  })
  await until(() =>
    transcript.evaluate((el) => el.scrollTop > 0 && el.scrollTop + el.clientHeight < el.scrollHeight - 50),
  )
  const baseline = await transcript.evaluate((el) => el.scrollTop)
  const retained = async () =>
    baseline > 0 && Math.abs((await transcript.evaluate((el) => el.scrollTop)) - baseline) < 3
  if (rust) {
    for (const step of ['default', 'plan', 'plan', 'default', 'stale', 'new', 'hidden']) await signal(step)
    check(
      'FE8.E05.none',
      !stream.frames.some((f) => f.collaboration?.revision) &&
        (await label.isDisabled()) &&
        (await box.isDisabled()) &&
        (await same()),
      'Rust 同一订阅未提供可核对的协作修订，两处模式均禁用，未作同功能推断',
    )
  } else {
    let revision
    for (const [step, id] of [
      ['default', 'FE8.default'],
      ['plan', 'W19-337'],
      ['plan', 'W19-339'],
      ['default', 'W19-338'],
    ]) {
      const n = stream.frames.length,
        k = reads.length
      await signal(step)
      const f = await until(() => stream.frames.slice(n).find((x) => x.collaboration?.mode === step))
      await until(() =>
        reads.slice(k).some((x) => x.mode === step && x.revision === f.collaboration.revision),
      )
      await until(() => ready(step))
      const latest = f.collaboration.revision
      const stable =
        valid(stream, f) &&
        !!latest &&
        latest !== revision &&
        streams.length === 1 &&
        (await retained()) &&
        (await same()) &&
        (await plan.isVisible())
      check(
        id,
        stable,
        '订阅收到 ' + step + ' 的新修订，控制回读与元数据一致，只有原订阅，保留历史阅读位置和草稿',
      )
      if (id === 'W19-337' || id === 'W19-338') {
        check(
          step === 'plan' ? 'W19-534' : 'W19-535',
          stable && (await ready(step)),
          '对端切换至 ' + step + '，输入区选中状态与浮窗按钮同步，本页面未写入设置',
        )
      }
      revision = latest
    }
    let hold = true
    const pause = Promise.withResolvers(),
      arrived = Promise.withResolvers()
    await page.route(control, async (route) => {
      if (!hold || route.request().method() !== 'GET') return route.fallback()
      const response = await route.fetch({ maxRedirects: 0 })
      const { thread } = await response.json()
      if (thread.collaborationMode === 'plan') {
        hold = false
        arrived.resolve(thread.modeRevision)
        await pause.promise
      }
      try {
        await route.fulfill({ response })
      } catch {
        if (!route.request().failure()) throw Error()
      }
    })
    await label.evaluate((el) => {
      const observer = new MutationObserver(() => {
        if (el.innerText === '关闭 Plan') window.transientPlan = true
      })
      observer.observe(el, { childList: true, characterData: true, subtree: true })
      window.sawTransient = () => {
        observer.disconnect()
        return !!window.transientPlan
      }
    })
    const staleCount = stream.frames.length
    await signal('stale')
    const rev = await Promise.race([arrived.promise, wait(7000, null, { ref: false })])
    const late = stream.frames.slice(staleCount).some((f) => f.collaboration?.revision === rev)
    const k = reads.length
    await signal('new')
    const newer = await until(() =>
      stream.frames.slice(staleCount).find((x) => x.collaboration?.mode === 'default'),
    )
    pause.resolve()
    await until(() => reads.slice(k).some((x) => x.revision === newer.collaboration.revision))
    await until(() => ready('default'))
    check(
      'W19-340',
      !!rev &&
        late &&
        valid(stream, newer) &&
        newer.collaboration.revision !== rev &&
        !(await page.evaluate(() => window.sawTransient())) &&
        (await same()),
      '延迟原生 Plan 对应的真实 H086 结果，新默认模式先到，重新核对新修订，旧响应未把浮窗改为 Plan',
    )
    const frames = stream.frames.length
    await page.evaluate(() => window.fixtureVisible(false))
    const n = count(),
      prior = reads.length
    await signal('hidden')
    const hidden = await until(() =>
      stream.frames.slice(frames).find((f) => f.collaboration?.mode === 'plan'),
    )
    await wait(240)
    const deferred = count() === n && !(await box.isChecked())
    await page.evaluate(() => window.fixtureVisible(true))
    await until(() => ready('plan'))
    await until(() => reads.slice(prior).some((x) => x.revision === hidden.collaboration.revision))
    check(
      'W19-343',
      valid(stream, hidden) && deferred && count() > n && (await same()),
      '模拟 document 隐藏，实际收到 Plan 提示但不触发控制读取；前台恢复后同代次回读并同步草稿与模式',
    )
  }
  const prior = count(),
    n = reads.length
  await page.evaluate(() => window.disconnectFixture())
  await signal('reconnect')
  const next = await until(() => streams.at(-1) !== stream && streams.at(-1).frames.length && streams.at(-1))
  const first = next.frames[0]
  await until(() => count() > prior && reads.length > n)
  const restored =
    stream.closed &&
    valid(next, first) &&
    first.reset &&
    streams.length === 2 &&
    (await same()) &&
    (await plan.isVisible())
  if (!rust) {
    await until(() => ready('default'))
    await until(() =>
      reads.slice(n).some((x) => x.mode === 'default' && x.revision === first.collaboration?.revision),
    )
    check(
      'W19-342',
      restored && first.collaboration?.mode === 'default' && !!first.collaboration.revision,
      '关闭夹具浏览器的工作台套接字，对端切换后重新订阅同一会话，首帧协作与控制回读一致，切换入口恢复可用且保留草稿',
    )
  } else {
    check(
      'W19-342.unavailable',
      restored &&
        !first.collaboration?.revision &&
        reads.slice(n).every((x) => !x.revision && !x.mode) &&
        (await box.isDisabled()) &&
        (await label.isDisabled()),
      'Rust 断开后建立同范围的新订阅，首帧及控制仍无可用模式修订，两处保持禁用，未重放写入',
    )
  }
}
await pair(() => fixture(narrow, run, reader.permit))
