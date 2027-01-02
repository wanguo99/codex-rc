// Preserve the generated service pages. Control only when the browser receives them.
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'
let scan, device
const permit = (q) =>
  q.method() === 'POST' &&
  q.url() === scan &&
  q.headers()['x-rc-device'] === device &&
  Object.keys(q.postDataJSON()).length === 0
const query = (r) => new URL(r.url()).searchParams
const cursor = (r) => query(r).get('cursor')
const watched = (p) => {
  p.catch(() => undefined)
  return p
}
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
async function run(page, writes, activate) {
  const init = watched(page.waitForResponse(api + 'targets'))
  const replies = [],
    requests = []
  page.on('response', (r) => {
    if (r.url().includes('/threads?')) replies.push(r)
  })
  page.on('request', (q) => {
    if (q.url().includes('/threads?')) requests.push(q)
  })
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await init).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  scan = base + '/scan'
  const path = base + '/threads?'
  const more = page.getByRole('button', { name: /加载更多会话.*alpha/ })
  const ready = page.locator('.thread-list .reader-row:enabled')
  const busy = page.locator('.thread-list .reader-row:disabled')
  const list = page.locator('.thread-list')
  const history = page.getByText('alpha history', { exact: true })
  const row = (num) => page.getByText('alpha extra ' + num, { exact: true })
  const asks = () => requests.filter(cursor)
  await ready.waitFor()
  await history.waitFor()
  await page.waitForLoadState('networkidle')
  const initial = await replies.at(-1).json()
  const epoch = initial.epoch
  function valid(q) {
    return (
      q.method() === 'GET' &&
      q.headers()['x-rc-device'] === device &&
      q.url().startsWith(path) &&
      query(q).get('limit') === '30' &&
      query(q).get('archived') === 'false' &&
      query(q).get('search') === ''
    )
  }
  check(
    'FE4.paging.start',
    !!epoch &&
      initial.targetId === target.id &&
      !!initial.nextCursor &&
      initial.threads.length === 4 &&
      requests.every(valid) &&
      !asks().length &&
      writes.length === 1,
    '普通目录同代次首页四条，保留真实服务游标，未主动追读',
  )
  // Constrain only the scroll container so the four synthetic rows overflow in either viewport.
  await list.evaluate((el) => {
    el.style.height = '110px'
    el.style.flex = 'none'
  })
  const scroll = (bottom) =>
    list.evaluate((el, gap) => {
      el.scrollTop = el.scrollHeight - el.clientHeight - gap
      el.dispatchEvent(new Event('scroll'))
      return el.scrollHeight - el.clientHeight - el.scrollTop
    }, bottom)
  async function hold(continuation) {
    const received = Promise.withResolvers(),
      release = Promise.withResolvers(),
      done = Promise.withResolvers()
    const deadline = setTimeout(() => received.reject(Error()), 10000)
    watched(received.promise)
    await page.route(
      (url) => url.href.startsWith(path) && url.searchParams.has('cursor') === continuation,
      async (route) => {
        const q = route.request()
        try {
          if (!valid(q)) return route.abort()
          const reply = await route.fetch({ maxRedirects: 0 })
          const body = await reply.json()
          if (!reply.ok() || body.targetId !== target.id || body.epoch !== epoch) throw Error()
          received.resolve({ body, q })
          if (await release.promise) await route.fulfill({ response: reply })
          else await route.abort()
        } finally {
          done.resolve()
        }
      },
      { times: 1 },
    )
    return {
      received: received.promise,
      async deliver(send) {
        clearTimeout(deadline)
        release.resolve(send)
        await done.promise
      },
    }
  }
  const timeout = await hold(true)
  let elapsed
  try {
    const distance = await scroll(121)
    await tick(page)
    const idle = !asks().length
    const start = performance.now()
    const edge = await scroll(120)
    const first = await timeout.received
    await busy.waitFor()
    await scroll(0)
    await tick(page)
    check(
      narrow ? 'W08-061' : 'W08-060',
      distance === 121 &&
        edge === 120 &&
        idle &&
        asks().length === 1 &&
        cursor(first.q) === initial.nextCursor &&
        (await more.isDisabled()) &&
        !(await row(3).count()),
      '合成滚动至底部还差 121 像素未请求，120 像素时请求同设备下一页，忙碌期间再到底不重复读取',
    )
    // The foreground workspace refreshes after a live update and every ten
    // seconds. Isolate a pending background read without faking its 12 s clock.
    await list.evaluate((el) => {
      el.scrollTop = 0
      el.style.height = ''
      el.style.flex = ''
      Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
    })
    await ready.waitFor({ timeout: 16800 })
    elapsed = performance.now() - start
    check(
      'W08-121',
      elapsed >= 11600 &&
        elapsed < 16500 &&
        (await more.getAttribute('aria-busy')) === 'false' &&
        (await history.isVisible()) &&
        !(await row(3).count()) &&
        asks().length === 1 &&
        (await list.getByRole('alert').innerText()).includes('会话加载超时，请重试') &&
        (await more.innerText()).includes('重试'),
      '滚动续页在 12 秒后解除忙碌，原位提示并允许重试，未接纳迟到页',
    )
  } finally {
    await timeout.deliver(false)
    await page.evaluate(() => delete document.visibilityState)
  }
  async function next() {
    const reply = watched(page.waitForResponse((r) => r.url().startsWith(path) && !!cursor(r)))
    await activate(more)
    return reply
  }
  const denied = await next()
  let retry
  if (mode === 'python') {
    await ready.waitFor()
    await page.getByRole('alert').waitFor()
    check(
      'W08-119',
      denied.status() === 503 &&
        cursor(denied) === initial.nextCursor &&
        asks().length === 2 &&
        (await history.isVisible()) &&
        !(await row(3).count()) &&
        (await more.isEnabled()),
      '普通续页原生读取失败，服务 503，保留旧行和继续按钮，提示错误，不绕过或自动重试',
    )
    retry = await next()
  } else {
    await row(3).waitFor()
    retry = replies.filter(cursor).at(-1)
    if (denied.status() !== 502 || cursor(denied) !== initial.nextCursor) throw Error()
  }
  const data = await retry.json()
  await row(3).waitFor()
  check(
    mode === 'python' ? 'W08-120' : 'FE4.paging.transient',
    retry.ok() &&
      data.epoch === epoch &&
      data.targetId === target.id &&
      !!data.nextCursor &&
      cursor(retry) === initial.nextCursor &&
      asks().length === 3 &&
      asks().every((q) => q.url() === retry.url() && valid(q)) &&
      (await history.isVisible()) &&
      !(await row(4).count()),
    mode === 'python'
      ? '再次手动续页使用原游标和授权范围，成功才新增第 2 页并保留下一游标'
      : '与 Python 相同的原生拒绝返回 502，客户端按短暂读取失败自动重试同游标，成功合并第二页，未验证人工重试',
  )
  if (narrow) return
  // A fresh mount gives the foreground scenario its own refresh timer after the
  // background test. Reuse the authorized browser session, never a cached cursor.
  await page.reload()
  await history.waitFor()
  await ready.waitFor()
  await page.waitForLoadState('networkidle')
  const snapshot = await replies.at(-1).json()
  const scanButton = page.locator('.scan-button:enabled')
  const refresh = async () => {
    const ok = watched(page.waitForResponse(scan))
    await activate(scanButton)
    const reply = await ok
    const body = await reply.json()
    if (!reply.ok() || !permit(reply.request()) || body.targetId !== target.id || body.epoch !== epoch)
      throw Error()
  }
  const pages = async (start) => {
    const records = replies.slice(start)
    let token = null
    const seen = []
    for (const r of records) {
      const data = await r.json()
      if (
        !r.ok() ||
        !valid(r.request()) ||
        cursor(r) !== token ||
        data.targetId !== target.id ||
        data.epoch !== epoch
      )
        throw Error()
      token = data.nextCursor
      seen.push(token)
    }
    return seen
  }
  const delayed = await hold(true)
  const start = replies.length
  try {
    await activate(more)
    const old = await delayed.received
    const cancelled = watched(page.waitForEvent('requestfailed', (q) => q === old.q))
    await refresh()
    await cancelled
    await row(3).waitFor()
    await scanButton.waitFor()
    const rebuilt = await pages(start)
    check(
      'W08-067',
      cursor(old.q) === snapshot.nextCursor &&
        rebuilt.length === 2 &&
        !!rebuilt[1] &&
        rebuilt[0] !== snapshot.nextCursor &&
        (await history.isVisible()) &&
        !(await row(4).count()),
      '显式点击加载更多后暂扣真实响应，前台扫描触发刷新取消原请求，使用同代次新首页游标重建到第二页',
    )
  } finally {
    await delayed.deliver(false)
  }
  const initialDepth = replies.length
  const fresh = await hold(false)
  try {
    const current = watched(page.waitForResponse(base + '/active-threads'))
    await refresh()
    const first = await fresh.received
    const live = await (await current).json()
    const entries = page.locator('.thread-entry')
    const coldId = await entries.filter({ has: history }).getAttribute('data-thread-id')
    const hotId = await entries
      .filter({ has: page.getByText('alpha current', { exact: true }) })
      .getAttribute('data-thread-id')
    check(
      'W08-020',
      live.epoch === epoch &&
        live.targetId === target.id &&
        live.loadedIds.includes(hotId) &&
        !live.loadedIds.includes(coldId) &&
        first.body.threads.some((t) => t.id === coldId) &&
        !first.body.loadedIds.includes(coldId) &&
        (await row(3).isVisible()) &&
        (await history.isVisible()),
      '同代次活跃清单已到、新历史首页待交付时，原两页的未加载记录依然可见。未模拟代次变化或活跃行被撤权',
    )
    if (
      !first.body.nextCursor ||
      first.body.nextCursor === snapshot.nextCursor ||
      !(await history.isVisible())
    )
      throw Error()
    const count = asks().length
    await activate(more)
    await busy.waitFor()
    await tick(page)
    if (asks().length !== count) throw Error()
  } finally {
    await fresh.deliver(true)
  }
  await row(4).waitFor()
  await ready.waitFor()
  const queued = await pages(initialDepth)
  check(
    'W08-068',
    queued.length === 3 && !!queued[2] && (await row(3).isVisible()) && !(await row(5).count()),
    '显式扫描后新首页仍挂起时点击一次续页，不发送旧游标。撤去延迟后按新游标恢复第二页并仅读取一次第三页',
  )
  const total = replies.length
  await refresh()
  await scanButton.waitFor()
  const kept = await pages(total)
  check(
    'W08-069',
    kept.length === 3 &&
      !!kept[2] &&
      kept[0] !== queued[0] &&
      (await row(4).isVisible()) &&
      !(await row(5).count()) &&
      writes.filter((url) => url === scan).length === 3,
    '同一身份、目标、代次与查询再次刷新，按新首页连续重建至明确请求的第三页，仍有续页时不自动追底',
  )
}
await pair(() => fixture(narrow, run, permit))
