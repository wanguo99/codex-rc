// A list page can become stale. No invented HTTP errors or session material.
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
import { expireSession } from './expired_session_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const reader = readerAccess()
const query = (r) => new URL(r.url()).searchParams
const watch = (p) => {
  p.catch(() => {})
  return p
}
async function run(page, writes, activate) {
  const targets = watch(page.waitForResponse(api + 'targets'))
  const main = page.locator('.workspace')
  const row = (name) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + name, { exact: true }) })
  const cold = row('history'),
    active = row('current')
  const chat = page.locator('.chat')
  const history = chat.getByRole('heading', { name: 'alpha history', exact: true })
  const scroll = chat.locator('.transcript')
  const older = button(scroll, '加载更早消息')
  const replies = [],
    requests = []
  page.on('response', (r) => replies.push(r))
  page.on('request', (q) => requests.push(q))
  // networkidle may have resolved on the previous selection. Let every
  // in-flight workbench request settle before expiring this device so the
  // history page, not another pending read, receives the first 401.
  const inflight = new Set()
  page.on('request', (q) => {
    if (q.url().startsWith(api)) inflight.add(q)
  })
  for (const event of ['requestfinished', 'requestfailed']) page.on(event, (q) => inflight.delete(q))
  async function quiet() {
    const end = performance.now() + 7000
    while (performance.now() < end) {
      if (!inflight.size) {
        const count = requests.length
        await page.evaluate(
          () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
        )
        if (!inflight.size && requests.length === count) return
      }
      await new Promise((resolve) => setTimeout(resolve, 50))
    }
    throw Error()
  }
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const id = await cold.getAttribute('data-thread-id')
  const current = await active.getAttribute('data-thread-id')
  await quiet()
  const first = reader.select(base, id) + '/transcript?'
  const initial = watch(page.waitForResponse((r) => r.url().startsWith(first)))
  await activate(cold.locator('.thread-row'))
  const stale = await initial
  await cold.waitFor({ state: 'detached' })
  await active.waitFor()
  check(
    'W12-095',
    stale.status() === 404 &&
      stale.request().method() === 'GET' &&
      stale.request().headers()['x-rc-device'] === deviceId &&
      !query(stale).has('cursor') &&
      query(stale).get('archived') === 'false' &&
      requests.filter((q) => q.url().startsWith(first)).length === 1 &&
      !(await history.count()) &&
      !(await button(page, '恢复会话').count()) &&
      (await active.getAttribute('data-thread-id')) === current &&
      (await main.isVisible()) &&
      writes.length === 1,
    '当前账号目录有旧行，按原始编号重查已不可用，H108 首屏实际 404 后撤下原行和选择，保留其他会话与登录',
  )
  const url = reader.select(base, current) + '/transcript?'
  const firstPage = watch(page.waitForResponse((r) => r.url().startsWith(url)))
  await activate(active.locator('.thread-row'))
  const head = await firstPage
  const latest = await head.json()
  await scroll.getByText('Chapter 0', { exact: true }).waitFor()
  await older.waitFor()
  await page.locator('.transcript-content > button:enabled').first().waitFor()
  await quiet()
  const pages = replies.filter((r) => r.url().startsWith(url))
  const tail = await pages.at(-1).json()
  check(
    'FE5.loss.available',
    head.ok() &&
      latest.threadId === current &&
      latest.targetId === target.id &&
      latest.epoch === tail.epoch &&
      !!tail.nextCursor &&
      pages.length === (mode === 'rust' ? 1 : 2) &&
      (await older.isEnabled()),
    '另一个会话正常显示首屏并取得可继续向前的服务端游标',
  )
  // Expire only the selected history GET, leaving the browser authenticated
  // until it has actually asked for that cursor. Deliver the service's own
  // response unchanged, then let the subsequent session read see no cookie.
  const wire = await expireSession(
    page,
    (u) => u.startsWith(url) && new URL(u).searchParams.get('cursor') === tail.nextCursor,
    (request) => request.method() === 'GET' && request.headers()['x-rc-device'] === deviceId,
  )
  // Wait for the history control to settle before tapping in Firefox.
  // Its initial screen location may still change when the latest turn snaps to the bottom.
  await older.scrollIntoViewIfNeeded()
  await quiet()
  const offset = replies.length
  const session = watch(page.waitForResponse(api + 'auth/session'))
  const denied = watch(
    page.waitForResponse((r) => r.url().startsWith(url) && query(r).get('cursor') === tail.nextCursor),
  )
  await activate(older)
  const failed = await denied,
    rechecked = await session,
    auth = await rechecked.json()
  await page.locator('#login-name').waitFor()
  await main.waitFor({ state: 'detached' })
  check(
    'W12-093',
    wire.denied === 401 &&
      wire.attempts === 1 &&
      wire.session === 200 &&
      failed.status() === 401 &&
      replies.slice(offset).find((r) => r.status() === 401) === failed &&
      failed.request().method() === 'GET' &&
      failed.request().headers()['x-rc-device'] === deviceId &&
      rechecked.ok() &&
      auth.authenticated === false &&
      !(await scroll.count()) &&
      requests.filter((q) => q.url() === failed.url()).length === 1,
    '浏览器用原游标翻页，仅此 GET 去掉临时登录并取得真实 401，清空该临时上下文登录，随后复核身份并回到登录页，无重试',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
