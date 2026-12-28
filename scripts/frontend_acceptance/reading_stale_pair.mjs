// A normal bookmark save is dispatched with the current epoch. Delay only
// its arrival so that the real server can check and reject the old scope.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { signal } from './plan_fixture.mjs'

const reader = readerAccess()
const same = (a, b) =>
  a &&
  b &&
  ['turn', 'item', 'width', 'pages', 'block'].every((k) => a[k] === b[k]) &&
  ['fraction', 'offset'].every(
    (k) => Math.abs(a[k] - b[k]) <= Number.EPSILON * Math.max(Math.abs(a[k]), Math.abs(b[k])),
  )
const params = (q) => new URL(q.url()).searchParams
async function run(page, writes, activate) {
  const ready = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await ready).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const path = reader.select(
    api + 'targets/' + encodeURIComponent(target.id),
    await row.getAttribute('data-thread-id'),
  )
  const reading = (q) => q.url().startsWith(path + '/reading?')
  const requests = []
  page.on('request', (q) => {
    if (reading(q)) requests.push(q)
  })
  const [initial] = await Promise.all([page.waitForResponse(reading), activate(row.locator('.thread-row'))])
  const panel = page.locator('.chat .transcript')
  const move = (top) =>
    panel.evaluate(
      (el, { top, touch }) => {
        el.dispatchEvent(touch ? new TouchEvent('touchmove') : new WheelEvent('wheel', { deltaY: -350 }))
        el.scrollTop = top
        el.dispatchEvent(new Event('scroll'))
      },
      { top, touch: narrow },
    )
  const epoch = params(initial).get('epoch'),
    scope = params(initial).get('scope')
  const methods = () => requests.map((q) => q.method()).join()
  const scoped = () =>
    requests.every(
      (q) =>
        q.headers()['x-rc-device'] === deviceId &&
        params(q).get('archived') === 'false' &&
        params(q).get('epoch') &&
        params(q).get('scope') === scope,
    )
  const update = (r) => r.url() === initial.url() && r.request().method() === 'PATCH'
  const local = () => page.evaluate(() => history.state?.codexRcReadingPositions?.[0])
  await page.waitForFunction(
    () =>
      document.querySelector('.chat .transcript')?.scrollTop > 1500 &&
      history.state?.codexRcOpenSession?.account,
  )
  await page.waitForLoadState('networkidle')
  const [stored] = await Promise.all([page.waitForResponse(update), move(270)])
  const first = await stored.json()
  await page.waitForFunction(() => history.state?.codexRcReadingPositions?.[0]?.version === 1)
  check(
    'FE5.stale.initial',
    initial.ok() &&
      (await initial.json()).revision === 0 &&
      epoch &&
      scope &&
      stored.ok() &&
      stored.request().postDataJSON().revision === 0 &&
      first.revision === 1 &&
      same(first.mark, (await local()).mark) &&
      methods() === 'GET,PATCH' &&
      scoped(),
    '同一账号的原始代次已经保存首个书签，实际结果与本页均为修订一',
  )
  let denied
  await page.route(
    initial.url(),
    async (route) => {
      const q = route.request()
      if (
        q.url() !== initial.url() ||
        q.method() !== 'PATCH' ||
        q.headers()['x-rc-device'] !== deviceId ||
        !reader.permit(q)
      )
        return route.abort()
      await signal('rotate')
      const actual = await route.fetch({ maxRedirects: 0 })
      denied = { status: actual.status(), code: (await actual.json()).code }
      await route.fulfill({ response: actual })
    },
    { times: 1 },
  )
  const refreshed = page.waitForResponse(
    (r) => reading(r) && r.request().method() === 'GET' && params(r).get('epoch') !== epoch,
  )
  refreshed.catch(() => {})
  const [late] = await Promise.all([page.waitForResponse(update), move(890)])
  const rejected = late.request().postDataJSON()
  check(
    'FE5.stale.refused',
    late.status() === 409 &&
      denied.status === 409 &&
      (await late.json()).code === denied.code &&
      denied.code === 'STALE_SCOPE' &&
      !same(rejected.mark, first.mark) &&
      rejected.revision === 1 &&
      scoped(),
    '新定位在旧代次派发，实际抵达前明确断开并重连同一临时目标。服务拒绝未修改的旧代次请求，浏览器收到真实 409 STALE_SCOPE',
  )
  const read = await refreshed
  const current = await read.json()
  await page.waitForFunction(
    () =>
      Math.abs(document.querySelector('.chat .transcript')?.scrollTop - 270) <= 3 &&
      history.state?.codexRcReadingPositions?.[0]?.version === 1,
  )
  await page.evaluate(() => {
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('codex-rc:read-connection-restored'))
  })
  await page.waitForTimeout(1200)
  const after = await local()
  check(
    'W12-232.scope',
    read.ok() &&
      current.revision === 1 &&
      same(current.mark, first.mark) &&
      after.epoch === params(read).get('epoch') &&
      after.account === scope &&
      after.version === 1 &&
      !after.pending &&
      same(after.mark, first.mark) &&
      methods() === 'GET,PATCH,PATCH,GET' &&
      scoped() &&
      !writes.some((u) => u.endsWith('/messages')),
    '原设备由工作台事件自行重新核实，按新代次只读最初确认的修订一和锚点。中断后唤醒没有重放被拒定位，未发消息',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
