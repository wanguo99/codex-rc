// INT-003: explicit continuation keeps its cursor and offers a retry.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'

async function recovery(page, writes, activate) {
  const pages = []
  page.on('response', (r) => {
    if (r.url().includes('/threads?')) pages.push(r)
  })
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const list = page.locator('.thread-list')
  const more = list.getByRole('button', { name: /加载更多会话.*alpha/ })
  const ready = list.locator('.reader-row:enabled')
  const history = list.getByText('alpha history', { exact: true })
  const row = list.getByText('alpha extra 3', { exact: true })
  const alert = list.getByRole('alert')
  await ready.waitFor()
  await history.waitFor()
  await page.waitForLoadState('networkidle')
  const initial = pages.at(-1)
  const first = await initial.json()
  const path = api + 'targets/' + encodeURIComponent(first.targetId) + '/threads'
  const query = (response) => new URL(response.url()).searchParams
  const continuation = (response) => response.url().startsWith(path + '?') && query(response).has('cursor')
  const next = () => pages.filter(continuation)
  check(
    'FE13.paging.first',
    first.threads.length === 4 && first.epoch && first.nextCursor && !next().length && writes.length === 1,
    '隔离账号首页四行，已取得真实游标，尚未续读',
  )
  // Preserve both the service's payload and the client's 12 s timer. Hold only
  // delivery. Prevent a foreground poll from rebuilding this cursor meanwhile.
  await page.evaluate((path) => {
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
    const send = window.fetch.bind(window)
    let count = 0
    window.fetch = async (url, init) => {
      const target = new URL(url, location.href)
      if (target.origin + target.pathname !== path || !target.searchParams.has('cursor') || ++count !== 1)
        return send(url, init)
      const start = performance.now()
      const elapsed = new Promise((resolve) => {
        init.signal.addEventListener('abort', () => resolve(performance.now() - start), { once: true })
      })
      const response = await send(url, init)
      const body = await response.arrayBuffer()
      window.pageDeadline = await elapsed
      return new Response(body, { status: response.status, headers: response.headers })
    }
  }, path)
  // A click can queue behind a startup refresh. Bind all three attempts to
  // the last first-page response before dispatch, never a later refresh.
  let source
  page.on('request', (request) => {
    if (source || !continuation(request)) return
    source = pages.findLast((r) => r.url() === initial.url() && r.ok() && !r.headers()['x-rc-stub'])
  })
  await activate(more)
  await list.locator('.reader-row:disabled').waitFor()
  await ready.waitFor({ timeout: 16800 })
  const elapsed = await page.evaluate(() => window.pageDeadline)
  const current = await source?.json()
  const valid = (r) => {
    const q = query(r)
    return (
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      q.get('cursor') === current.nextCursor &&
      q.get('limit') === '30' &&
      q.get('archived') === 'false' &&
      q.get('search') === ''
    )
  }
  const matches = async (response) => {
    if (!response.ok()) return false
    const data = await response.json()
    return (
      data.targetId === first.targetId &&
      data.epoch === first.epoch &&
      data.threads.length === 1 &&
      !!data.nextCursor &&
      data.nextCursor !== current.nextCursor
    )
  }
  check(
    'FE13.paging.late',
    elapsed >= 11600 &&
      elapsed < 16500 &&
      next().length === 1 &&
      current?.targetId === first.targetId &&
      current.epoch === first.epoch &&
      current.threads.length === 4 &&
      current.nextCursor &&
      source.request().headers()['x-rc-device'] === deviceId &&
      valid(next()[0]) &&
      (await matches(next()[0])) &&
      (await more.getAttribute('aria-busy')) === 'false' &&
      (await history.isVisible()) &&
      !(await row.count()),
    '已返回的原生第二页在客户端超时后交付，原行和原游标保留，按钮释放，不接纳迟到行',
  )
  const timeout = '会话加载超时，请重试'
  check(
    'FE13.R52.notice',
    (await alert.count()) === 1 &&
      (await alert.isVisible()) &&
      (await alert.innerText()).includes(timeout) &&
      (await more.innerText()).includes('重试'),
    '主动续页超时显示列表内重试按钮',
  )
  const advance = async () => {
    const [reply] = await Promise.all([page.waitForResponse(continuation), activate(more)])
    await ready.waitFor()
    return reply
  }
  const rejected = await advance()
  check(
    'W08-119',
    rejected.status() === 503 &&
      next().length === 2 &&
      valid(rejected) &&
      (await alert.isVisible()) &&
      !(await alert.innerText()).includes(timeout) &&
      (await history.isVisible()) &&
      !(await row.count()),
    '用户重试时原生读取被拒，503 提示替换超时提示，目录仍可用，没有自动补发',
  )
  const success = await advance()
  await row.waitFor()
  check(
    'W08-120',
    (await matches(success)) &&
      next().length === 3 &&
      next().every((r) => valid(r) && r.url() === success.url()) &&
      (await row.count()) === 1 &&
      (await history.isVisible()) &&
      !(await alert.count()) &&
      !(await list.getByText('alpha extra 4', { exact: true }).count()) &&
      writes.length === 1,
    '三次请求作用域和游标一致，显式重试成功只新增一行并清除提示，除登录外无写入',
  )
}

await pair(() => fixture(narrow, recovery))
