// Hold a genuine bookmark write at the browser while the peer explicitly disables sync.
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const reader = readerAccess(),
  prefs = api + 'appearance'
const wait = (p) => {
  p.catch(() => undefined)
  return p
}
const bounded = (p) =>
  Promise.race([p, new Promise((_, reject) => setTimeout(() => reject(Error()), 12000).unref())])
const local = (page) => page.evaluate(() => history.state.codexRcReadingPositions[0])
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['offset', 'fraction'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
let via, choice
function approve(q) {
  if (q.url() !== prefs || q.method() !== 'PUT' || q.headers()['x-rc-device'] !== via) return false
  const { revision, settings } = q.postDataJSON()
  return Number.isSafeInteger(revision) && settings.syncReading === choice && !settings.mutedSessions.length
}
async function run(page, writes, activate) {
  const initial = wait(page.waitForResponse(api + 'targets'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const path = reader.select(
    api + 'targets/' + encodeURIComponent(target.id),
    await row.getAttribute('data-thread-id'),
  )
  const chat = page.locator('.chat .transcript')
  const endpoint = path + '/reading?'
  const observed = []
  page.on('request', (q) => {
    if (q.url().startsWith(endpoint)) observed.push(q)
  })
  const response = (method) =>
    wait(page.waitForResponse((r) => r.url().startsWith(endpoint) && r.request().method() === method))
  const first = response('GET')
  await activate(row.locator('.thread-row'))
  const reading = await first
  const initialPosition = await reading.json()
  const sameDevice = () =>
    observed.every((q) => q.url() === reading.url() && q.headers()['x-rc-device'] === deviceId)
  const methods = () => observed.map((q) => q.method()).join()
  const move = (top) =>
    chat.evaluate(
      (el, { top, touch }) => {
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
        el.scrollTop = top
        el.dispatchEvent(new Event('scroll'))
      },
      { top, touch: narrow },
    )
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1000)
  await page.waitForLoadState('networkidle')
  check(
    'FE5.pause.initial',
    reading.ok() &&
      initialPosition.revision === 0 &&
      initialPosition.mark === null &&
      sameDevice() &&
      methods() === 'GET',
    '首台设备仅按原账号读取空位置，无未决写入',
  )
  await fixture(
    narrow,
    async (peer, peerWrites, tap) => {
      await peer.goto(origin)
      via = (await login(peer, 'admin', password, tap)).deviceId
      if (narrow) await tap(button(peer, '展开导航侧栏'))
      await tap(button(peer, '系统设置'))
      const panel = peer.getByRole('dialog', { name: '系统设置', exact: true })
      await tap(panel.getByRole('tab', { name: '交互', exact: true }))
      const sync = panel.getByRole('switch', { name: '跨设备同步阅读进度' })
      async function set(value) {
        if ((await sync.isChecked()) === value) throw Error()
        choice = value
        await tap(sync)
        const pending = wait(peer.waitForResponse((r) => r.url() === prefs && r.request().method() === 'PUT'))
        await tap(button(panel, '保存设置'))
        const reply = await pending
        if (!approve(reply.request())) throw Error()
        if (reply.ok()) await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
        return reply
      }
      async function verify(value, revision) {
        const fresh = wait(page.waitForResponse((r) => r.url() === prefs && r.request().method() === 'GET'))
        await page.evaluate(() => window.dispatchEvent(new Event('focus')))
        const r = await fresh
        const settings = await r.json()
        await page.waitForLoadState('networkidle')
        return r.ok() && settings.revision === revision && (settings.settings?.syncReading ?? true) === value
      }
      const before = Promise.withResolvers(),
        request = Promise.withResolvers(),
        held = Promise.withResolvers(),
        release = Promise.withResolvers()
      await page.route(
        reading.url(),
        async (route) => {
          const q = route.request()
          if (!reader.permit(q) || q.method() !== 'PATCH' || q.headers()['x-rc-device'] !== deviceId)
            return route.abort()
          before.resolve(q)
          if (!(await request.promise)) return route.abort()
          const r = await route.fetch({ maxRedirects: 0 })
          held.resolve(r)
          await release.promise
          await route.fulfill({ response: r })
        },
        { times: 1 },
      )
      try {
        await move(262)
        const dispatched = await bounded(before.promise)
        const outgoing = dispatched.postDataJSON()
        const disabled = await set(false)
        request.resolve(true)
        const original = await bounded(held.promise)
        const result = await original.json()
        if (mode === 'rust') {
          const ack = response('PATCH')
          release.resolve()
          const confirmed = await ack
          const unchanged = await verify(true, disabled.request().postDataJSON().revision)
          check(
            'FE5.pause.blocked',
            unchanged &&
              via !== deviceId &&
              disabled.status() === 422 &&
              peerWrites.length === 2 &&
              original.ok() &&
              confirmed.ok() &&
              result.revision === 1 &&
              same(outgoing.mark, result.mark) &&
              sameDevice() &&
              methods() === 'GET,PATCH',
            'H016 显式关闭在 Rust 返回 422，重新读取个人设置仍为原修订，未生效。原设备仍按先前授权保存，未验已关闭的拒绝和重新开启',
          )
          return
        }
        const opposite = await disabled.json()
        const off = await verify(false, opposite.revision)
        check(
          'FE5.pause.disabled',
          via !== deviceId &&
            disabled.ok() &&
            !opposite.settings.syncReading &&
            off &&
            original.status() === 409 &&
            result.code === 'READING_SYNC_DISABLED' &&
            methods() === 'GET,PATCH',
          '第二台在界面明确关闭同步，首台复核新设置。已派发的位置提交被真实服务拒绝，暂不递交回包',
        )
        const enabled = await set(true)
        const updated = await enabled.json()
        if (
          !enabled.ok() ||
          updated.revision !== opposite.revision + 1 ||
          !(await verify(true, updated.revision))
        )
          throw Error()
        await move(740)
        await page.waitForFunction(
          (block) =>
            history.state.codexRcReadingPositions[0].pending &&
            history.state.codexRcReadingPositions[0].mark?.block !== block,
          outgoing.mark.block,
        )
        const recent = await local(page)
        const reread = response('GET')
        const saved = wait(
          page.waitForResponse(
            (r) =>
              r.url() === reading.url() && r.request().method() === 'PATCH' && r.request() !== dispatched,
          ),
        )
        release.resolve()
        const current = await (await reread).json()
        const settled = await saved
        const body = await settled.json()
        const fresh = settled.request().postDataJSON()
        await page.waitForFunction(() => history.state.codexRcReadingPositions[0].version === 1)
        const last = await local(page)
        check(
          'W12-231',
          current.revision === 0 &&
            current.mark === null &&
            fresh.revision === 0 &&
            settled.ok() &&
            body.revision === 1 &&
            same(fresh.mark, recent.mark) &&
            same(body.mark, recent.mark) &&
            !same(outgoing.mark, recent.mark) &&
            same(last.mark, recent.mark) &&
            !last.pending &&
            sameDevice() &&
            methods() === 'GET,PATCH,GET,PATCH' &&
            peerWrites.length === 3,
          '两台分别核实重新开启后的设置修订，旧位置拒绝迟到时仅以新滚动重取修订并写入一次，未重放旧位置',
        )
      } finally {
        request.resolve(false)
        release.resolve()
      }
    },
    approve,
  )
}
await pair(() => fixture(narrow, run, reader.permit))
