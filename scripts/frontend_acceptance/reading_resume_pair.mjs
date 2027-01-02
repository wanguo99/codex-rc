// Drop only the delivery of real replies. Do not supply records or service responses.
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const reader = readerAccess()
function watched(promise) {
  // Suppress unhandled rejections on page teardown if the triggering action fails first.
  promise.catch(() => undefined)
  return promise
}
let scan
const permit = (q) =>
  reader.permit(q) || (q.url() === scan && q.method() === 'POST' && !Object.keys(q.postDataJSON()).length)
const same = (a, b) =>
  a &&
  b &&
  Object.keys(a).sort().join() === 'block,fraction,item,offset,pages,turn,width' &&
  Object.keys(b).sort().join() === 'block,fraction,item,offset,pages,turn,width' &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['offset', 'fraction'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
async function run(page, writes, activate) {
  const initial = watched(page.waitForResponse(api + 'targets'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const id = await row.getAttribute('data-thread-id')
  const path = reader.select(base, id)
  const reading = path + '/reading?'
  const panel = page.locator('.chat .transcript')
  const activity = []
  const requests = []
  const updated = () =>
    watched(page.waitForResponse((r) => r.url().startsWith(reading) && r.request().method() === 'PATCH'))
  page.on('request', (r) => {
    if (r.url().startsWith(reading)) requests.push(r)
  })
  const read = watched(page.waitForResponse((r) => r.url().startsWith(reading)))
  await activate(row.locator('.thread-row'))
  const received = await read
  const endpoint = received.url()
  const params = new URL(endpoint).searchParams
  const state = await received.json()
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1000)
  await page.evaluate(() => document.fonts.ready)
  await page.waitForLoadState('networkidle')
  await page.evaluate(() => {
    window.recovery = []
    for (const name of ['online', 'codex-rc:read-connection-lost', 'codex-rc:read-connection-restored'])
      window.addEventListener(name, () => window.recovery.push(name))
  })
  const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
  const move = (top) =>
    panel.evaluate(
      (el, { top, touch }) => {
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -500 }))
        el.scrollTop = top
        el.dispatchEvent(new Event('scroll'))
      },
      { top, touch: narrow },
    )
  const calls = () => requests.map((q) => q.method()).join()
  const scoped = () => requests.every((q) => q.url() === endpoint && q.headers()['x-rc-device'] === deviceId)
  check(
    'FE5.resume.initial',
    received.ok() &&
      state.revision === 0 &&
      state.mark === null &&
      !!params.get('epoch') &&
      !!params.get('scope') &&
      scoped() &&
      calls() === 'GET',
    '首次从原会话和代次读到空定位，本页尚无写入',
  )
  async function interrupt(revision, offset) {
    const before = requests.length
    const dispatch = async (method, top) => {
      const failure = watched(
        page.waitForEvent('requestfailed', (q) => q.url() === endpoint && q.method() === method),
      )
      await page.route(
        endpoint,
        async (route) => {
          const q = route.request()
          if (
            q.method() !== method ||
            q.headers()['x-rc-device'] !== deviceId ||
            (method === 'PATCH' && !reader.permit(q))
          )
            return route.abort()
          const r = await route.fetch({ maxRedirects: 0 })
          const body = await r.json()
          activity.push({ ok: r.ok(), body, q })
          await route.abort()
        },
        { times: 1 },
      )
      await move(top)
      await failure
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      )
      return activity.at(-1)
    }
    const first = await dispatch('PATCH', offset)
    const committed = first.q.postDataJSON()
    const dropped = await local()
    const second = await dispatch('GET', offset + 200)
    const queued = await local()
    check(
      'FE5.resume.lost.' + revision,
      first.ok &&
        second.ok &&
        first.body.revision === revision + 1 &&
        committed.revision === revision &&
        same(first.body.mark, committed.mark) &&
        dropped.version === null &&
        !dropped.pending &&
        second.body.revision === revision + 1 &&
        same(second.body.mark, committed.mark) &&
        queued.version === null &&
        queued.pending &&
        !same(queued.mark, committed.mark) &&
        requests.length === before + 2 &&
        scoped(),
      '真实位置写入已确认但回包丢失，更新滚动后只发 GET。读取也中断，最新位置待同步，未重放旧 PATCH',
    )
    return queued
  }
  const pending = await interrupt(0, 220)
  const hold = Promise.withResolvers()
  const release = Promise.withResolvers()
  await page.route(
    endpoint,
    async (route) => {
      const q = route.request()
      if (q.method() !== 'GET' || q.headers()['x-rc-device'] !== deviceId) return route.abort()
      const r = await route.fetch({ maxRedirects: 0 })
      hold.resolve(await r.json())
      await release.promise
      await route.fulfill({ response: r })
    },
    { times: 1 },
  )
  const timeout = setTimeout(() => hold.reject(Error()), 4500)
  let recent, saved
  try {
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    const renewed = await watched(hold.promise)
    const online = await page.evaluate(() => window.recovery.slice())
    check(
      'W12-234',
      online.join() === 'online' &&
        renewed.revision === 1 &&
        scoped() &&
        calls() === 'GET,PATCH,GET,GET' &&
        (await local()).change === pending.change,
      '人工触发浏览器 online 后，同设备身份只重读本页待存位置的当前修订，没有重复派发旧写入',
    )
    // Use the actual scroll save delay. An artificial visibilitychange also
    // triggers an unrelated identity reload while online is being processed.
    await move(680)
    await page.waitForFunction(
      (old) => history.state.codexRcReadingPositions[0].change !== old,
      pending.change,
    )
    recent = await local()
    saved = updated()
  } finally {
    clearTimeout(timeout)
    release.resolve()
  }
  const confirmed = await saved
  const accepted = await confirmed.json()
  const request = confirmed.request().postDataJSON()
  await page.waitForFunction(() => history.state.codexRcReadingPositions[0].version === 2)
  const final = await local()
  check(
    'W12-233',
    recent.change !== pending.change &&
      recent.pending &&
      !same(recent.mark, pending.mark) &&
      confirmed.ok() &&
      accepted.revision === 2 &&
      request.revision === 1 &&
      same(recent.mark, request.mark) &&
      same(accepted.mark, request.mark) &&
      same(final.mark, accepted.mark) &&
      !final.pending &&
      calls() === 'GET,PATCH,GET,GET,PATCH' &&
      scoped(),
    'GET 等待期间另一次人工滚动以新位置和服务返回修订提交一次，服务回执与本页锚点一致',
  )
  if (!narrow) {
    const again = await interrupt(2, 360)
    scan = base + '/scan'
    const index = api + 'targets'
    let lost = 0
    await page.route(
      index,
      async (route) => {
        if (route.request().method() !== 'GET') return route.abort()
        lost++
        await route.abort()
      },
      { times: 1 },
    )
    const probe = watched(page.waitForResponse(index))
    const next = updated()
    await activate(button(page, '扫描会话'))
    const reread = await probe
    const end = await next
    const body = await end.json()
    const outgoing = end.request().postDataJSON()
    await page.waitForFunction(() => history.state.codexRcReadingPositions[0].version === 4)
    const last = await local()
    const events = await page.evaluate(() => window.recovery.slice())
    check(
      'W12-235',
      !last.pending &&
        same(last.mark, again.mark) &&
        lost === 1 &&
        reread.ok() &&
        reread.request().headers()['x-rc-device'] === deviceId &&
        events.join() === 'online,codex-rc:read-connection-lost,codex-rc:read-connection-restored' &&
        end.ok() &&
        body.revision === 4 &&
        outgoing.revision === 3 &&
        same(outgoing.mark, again.mark) &&
        same(body.mark, again.mark) &&
        scoped() &&
        calls() === 'GET,PATCH,GET,GET,PATCH,PATCH,GET,GET,PATCH' &&
        writes.filter((u) => u === scan).length === 1,
      '明确触发目录扫描，首次环境清单读取受控中断，授权复读成功和真实恢复事件后，只提交原设备的最新待存位置',
    )
  }
}
await pair(() => fixture(narrow, run, permit))
