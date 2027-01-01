// Degrading local mutation readiness before a scroll leaves a known revision.
// Do not manufacture a History entry or a server response.
import { api, check, fixture, login, narrow, origin, pair, password, escapeURL } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { signal } from './plan_fixture.mjs'

const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['fraction', 'offset'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
const params = (q) => new URL(q.url()).searchParams
const primary = readerAccess(),
  other = readerAccess()
async function select(page, activate, reader) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const raw = await row.getAttribute('data-thread-id')
  const prefix = reader.select(api + 'targets/' + encodeURIComponent(target.id), raw) + '/reading?'
  const match = (q) => q.url().startsWith(prefix)
  const requests = []
  page.on('request', (q) => {
    if (match(q)) requests.push(q)
  })
  const response = (method) => page.waitForResponse((r) => match(r) && r.request().method() === method)
  const [r] = await Promise.all([response('GET'), activate(row.locator('.thread-row'))])
  const view = await r.json()
  const first = params(r)
  const authorized = () =>
    requests.every(
      (q) =>
        q.headers()['x-rc-device'] === deviceId &&
        params(q).get('archived') === 'false' &&
        params(q).get('scope') === first.get('scope') &&
        params(q).get('epoch'),
    )
  const methods = () => requests.map((q) => q.method()).join()
  const move = (top) =>
    page.locator('.chat .transcript').evaluate(
      (el, { top, touch }) => {
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -300 }))
        el.scrollTop = top
        el.dispatchEvent(new Event('scroll'))
      },
      { top, touch: narrow },
    )
  const at = (top) =>
    page.waitForFunction(
      (y) => Math.abs(document.querySelector('.chat .transcript')?.scrollTop - y) <= 3,
      top,
    )
  const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
  const settled = (n) =>
    page.waitForFunction((n) => history.state?.codexRcReadingPositions?.[0]?.version === n, n)
  async function write(top, revision) {
    const [reply] = await Promise.all([response('PATCH'), move(top)])
    const body = await reply.json()
    const input = reply.request().postDataJSON()
    await settled(revision + 1)
    if (
      !reply.ok() ||
      reply.url() !== r.url() ||
      input.revision !== revision ||
      body.revision !== revision + 1 ||
      !same(body.mark, input.mark) ||
      !same((await local()).mark, body.mark) ||
      !authorized()
    )
      throw Error()
    return body.mark
  }
  await page.waitForLoadState('networkidle')
  if (!r.ok() || !first.get('scope') || !authorized() || methods() !== 'GET') throw Error()
  return {
    deviceId,
    target,
    view,
    match,
    methods,
    authorized,
    move,
    at,
    local,
    settled,
    write,
    response,
    url: r.url(),
  }
}
async function run(page, writes, activate) {
  const {
    deviceId,
    target,
    view,
    match,
    methods,
    authorized,
    move,
    at,
    local,
    settled,
    write,
    response,
    url,
  } = await select(page, activate, primary)
  await page.waitForFunction(() => document.querySelector('.chat .transcript')?.scrollTop > 1500)
  const old = await write(250, 0)
  const generations = new Set([new URL(url).searchParams.get('epoch')])
  check(
    'FE5.revision.saved',
    view.revision === 0 && view.mark === null && methods() === 'GET,PATCH' && !!old,
    '首台从空位置实际保存首个锚点，服务回执与本页均为修订一',
  )
  async function retain(top, revision) {
    // Wait for the opening identity read and automatic positioning to settle
    // before introducing a separate transport interruption.
    await page.waitForLoadState('networkidle')
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    const n = methods(),
      prev = await local()
    await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-lost')))
    await move(top)
    await page.waitForFunction((v) => {
      const now = history.state?.codexRcReadingPositions?.[0]
      return now?.pending && now.version === v
    }, revision)
    const entry = await local()
    check(
      'FE5.revision.held.' + revision,
      !prev.pending &&
        prev.version === revision &&
        entry.change !== prev.change &&
        !same(entry.mark, prev.mark) &&
        entry.epoch === prev.epoch &&
        entry.account === prev.account &&
        entry.revision === target.configRevision &&
        methods() === n &&
        authorized(),
      '仅触发读取连接丢失事件，人工滚动在派发前被阻止。本页在相同身份下持有准确修订，未提交请求',
    )
    return entry
  }
  async function rotate(step) {
    let rotated = false
    await page.route(
      api + 'auth/session',
      async (route) => {
        const q = route.request()
        if (q.method() !== 'GET' || q.url() !== api + 'auth/session') return route.abort()
        try {
          await signal(step)
          rotated = true
        } finally {
          await route.continue()
        }
      },
      { times: 1 },
    )
    const [r] = await Promise.all([page.waitForResponse(api + 'targets'), page.reload()])
    const t = (await r.json()).items.find((t) => t.id === target.id)
    if (!rotated || !r.ok() || t?.connectionState !== 'online' || t.configRevision !== target.configRevision)
      throw Error()
  }
  async function refresh(step) {
    const [r] = await Promise.all([response('GET'), rotate(step)])
    const epoch = params(r).get('epoch')
    if (!r.ok() || !authorized() || generations.has(epoch)) throw Error()
    generations.add(epoch)
    return { data: await r.json(), epoch, url: r.url() }
  }
  const newer = await retain(730, 1)
  const [submitted, restored] = await Promise.all([response('PATCH'), refresh('equal')])
  const body = submitted.request().postDataJSON()
  const result = await submitted.json()
  await settled(2)
  await at(730)
  const resumed = await local()
  check(
    'W12-226.equal',
    restored.data.revision === 1 &&
      same(restored.data.mark, old) &&
      submitted.ok() &&
      submitted.url() === restored.url &&
      body.revision === 1 &&
      same(newer.mark, body.mark) &&
      result.revision === 2 &&
      same(result.mark, newer.mark) &&
      !resumed.pending &&
      resumed.change === newer.change &&
      resumed.epoch === restored.epoch &&
      same(resumed.mark, newer.mark) &&
      authorized() &&
      methods() === 'GET,PATCH,GET,PATCH',
    '同账号同配置换代后重读修订与待存版本相同，未增加滚动，仅提交该锚点一次，恢复原先本页位置',
  )
  let peerMark, stale
  await fixture(
    narrow,
    async (peer, _, tap) => {
      const next = await select(peer, tap, other)
      if (
        next.deviceId === deviceId ||
        next.url !== restored.url ||
        next.view.revision !== 2 ||
        !same(next.view.mark, newer.mark)
      )
        throw Error()
      await next.at(730)
      stale = await retain(410, 2)
      peerMark = await next.write(1150, 2)
      const waiting = await local()
      check(
        'FE5.revision.peer',
        next.methods() === 'GET,PATCH' &&
          !same(stale.mark, peerMark) &&
          waiting.pending &&
          waiting.change === stale.change &&
          waiting.version === 2 &&
          methods() === 'GET,PATCH,GET,PATCH',
        '首台待存的版本仍为二。另一台在相同账号和代次下成功提交不同锚点，服务已确认为修订三',
      )
    },
    other.permit,
  )
  const peerVersion = await refresh('peer')
  await settled(3)
  await at(1150)
  const accepted = await local()
  check(
    'W12-226.conflict',
    peerVersion.data.revision === 3 &&
      same(peerVersion.data.mark, peerMark) &&
      accepted.epoch === peerVersion.epoch &&
      !accepted.pending &&
      accepted.change !== stale.change &&
      same(accepted.mark, peerMark) &&
      authorized() &&
      methods() === 'GET,PATCH,GET,PATCH,GET',
    '同账号同配置再次换代，修订已不同。按新代次读取另一台的修订三并定位，未将本页过期锚点续交',
  )
  const interrupted = await retain(590, 3)
  let observed
  const firstUrl = new URL(url)
  await page.route(
    new RegExp('^' + escapeURL(origin + firstUrl.pathname) + '(?:[?#]|$)'),
    async (route) => {
      const q = route.request()
      if (!match(q) || q.method() !== 'GET' || q.headers()['x-rc-device'] !== deviceId) return route.abort()
      const actual = await route.fetch({ maxRedirects: 0 })
      if (actual.ok()) observed = await actual.json()
      await route.abort()
    },
    { times: 1 },
  )
  const [failed] = await Promise.all([
    page.waitForEvent('requestfailed', (q) => match(q) && q.method() === 'GET'),
    rotate('interrupted'),
  ])
  await at(590)
  await page.waitForLoadState('networkidle')
  const fallback = await local()
  check(
    'W12-226.interrupted',
    !generations.has(params(failed).get('epoch')) &&
      observed?.revision === 3 &&
      same(observed.mark, peerMark) &&
      !same(observed.mark, interrupted.mark) &&
      fallback.pending &&
      fallback.version === 3 &&
      fallback.change === interrupted.change &&
      fallback.epoch === interrupted.epoch &&
      same(fallback.mark, interrupted.mark) &&
      methods() === 'GET,PATCH,GET,PATCH,GET,GET' &&
      authorized() &&
      !writes.some((u) => u.endsWith('/messages')),
    '再换代后的真实复核已返回修订三，仅丢弃交付。定位到本页待存锚点，未跨代次冒认成功或续写',
  )
}
await pair(() => fixture(narrow, run, primary.permit))
