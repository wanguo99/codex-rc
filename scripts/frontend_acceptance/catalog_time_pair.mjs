// Only GET results from the real fixture. Scroll out before the first reply can reach the clock.
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'
const rust = mode === 'rust'
const start = (n) => (n === 9 ? new Date().setHours(12, 0, 0, 0) / 1000 : 1700000000 + n * 3600)
const watched = (p) => {
  p.catch(() => undefined)
  return p
}
const tick = (p) =>
  p.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
async function run(page, writes, activate) {
  const targets = watched(page.waitForResponse(api + 'targets'))
  const first = watched(page.waitForResponse((r) => r.url().includes('/threads?')))
  const initial = Promise.withResolvers()
  const release = Promise.withResolvers()
  const arrived = Promise.withResolvers()
  const requests = [],
    responses = [],
    forbidden = [],
    failed = [],
    aborted = [],
    started = new Map(),
    ended = new Map()
  const isClock = (r) => r.url().endsWith('/message-time?archived=false')
  const subject = (r) => decodeURIComponent(new URL(r.url()).pathname.split('/').at(-2))
  const list = page.locator('.thread-list'),
    sort = page.locator('.session-sort')
  const row = (n) =>
    page.locator('.thread-entry').filter({ has: page.getByText('clock ' + n, { exact: true }) })
  const time = (n) => row(n).locator('.time')
  const hidden = () =>
    page.evaluate(
      () =>
        Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true }) && true,
    )
  const visible = () =>
    page.evaluate(() => {
      delete document.visibilityState
      document.dispatchEvent(new Event('visibilitychange'))
    })
  page.on('request', (q) => {
    if (isClock(q)) {
      requests.push(q)
      started.set(q, performance.now())
    }
    if (
      q.url().includes('/transcript?') ||
      (q.url().includes('/threads?') && new URL(q.url()).searchParams.has('cursor'))
    )
      forbidden.push(q)
  })
  page.on('requestfailed', (q) => {
    if (isClock(q)) aborted.push(q)
  })
  page.on('response', (r) => {
    if (isClock(r)) {
      ;(r.ok() ? responses : failed).push(r)
      ended.set(r, performance.now())
    }
  })
  await page.route('**/targets/*/threads?*', async (route) => {
    await initial.promise
    await route.fallback()
  })
  await page.route(
    '**/threads/*/message-time?*',
    async (route) => {
      const q = route.request()
      if (q.method() !== 'GET' || !isClock(q) || new URL(q.url()).origin !== origin) return route.abort()
      const data = await route.fetch({ maxRedirects: 0 })
      arrived.resolve({ q, data })
      await release.promise
      await route.abort()
    },
    { times: 1 },
  )
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  await list.evaluate((el) => {
    el.style.height = '205px'
    el.style.flex = 'none'
  })
  await sort.selectOption('title-asc')
  const clockRequest = watched(page.waitForRequest(isClock))
  initial.resolve()
  const catalog = await (await first).json()
  await clockRequest
  const { q, data } = await arrived.promise

  const firstBody = await data.json()
  const triggered = page.locator('[data-thread-id="' + subject(q) + '"] .time')
  const within = (clock) =>
    clock.evaluate((el) => {
      const rc = el.getBoundingClientRect(),
        wrap = el.closest('.thread-list').getBoundingClientRect()
      return rc.top < wrap.bottom && rc.bottom > wrap.top
    })
  const visibleBefore = await within(triggered)
  await tick(page)
  check(
    'FE4.clock.blocked',
    data.ok() &&
      firstBody.epoch === catalog.epoch &&
      firstBody.targetId === target.id &&
      firstBody.threadId === subject(q) &&
      !catalog.loadedIds.includes(subject(q)) &&
      visibleBefore &&
      (await triggered.innerText()) === '—' &&
      requests.length === 1 &&
      !forbidden.length,
    '标题排序，屏内冷行时间读取暂挂，显示横线，未触发其他设备写入或历史读取',
  )
  const persisted = (name) =>
    page.evaluate((mode) => {
      const keys = Object.keys(localStorage).filter((s) => s.startsWith('codex-rc.workspace.appearance.v1:'))
      return keys.length === 1 && JSON.parse(localStorage.getItem(keys[0])).sessionSort === mode
    }, name)
  const sorted = async () =>
    page
      .locator('.thread-entry .session-title-text')
      .allTextContents()
      .then((names) =>
        names
          .filter((name) => name.startsWith('clock '))
          .map((v) => Number(v.split(' ')[1]))
          .join(),
      )
  check(
    'W08-104.serial',
    (await within(time(2))) && requests.length === 1 && !responses.length && (await persisted('title-asc')),
    '同一目标两个时钟位于视口，首个时间请求未返回时另一个未启动。本项只验目标内串行，不含多目标上限和超时',
  )
  if (!narrow) {
    await triggered.hover()
    check(
      'W08-097',
      (await triggered.innerText()) === '—' &&
        (await triggered.getAttribute('title')) === '最后消息时间未知' &&
        (await triggered.getAttribute('aria-label')) === '最后消息时间未知' &&
        !(await triggered.locator('time').count()),
      '首个时间请求还未返回时桌面悬停，保留横线和最后消息时间未知的说明',
    )
  }
  const bottom = watched(page.waitForResponse((r) => isClock(r) && r.ok() && r.request() !== q))
  const lost = watched(page.waitForEvent('requestfailed', (v) => v === q))
  await list.evaluate((el) => (el.scrollTop = el.scrollHeight))
  await lost
  release.resolve()
  await bottom
  await row(9).locator('.time time').waitFor()
  await page.waitForLoadState('networkidle')
  check(
    'W08-106',
    !(await within(triggered)) &&
      (await triggered.innerText()) === '—' &&
      !responses.some((r) => r.request() === q) &&
      responses.length >= 1 &&
      requests.length === responses.length + aborted.length &&
      aborted.includes(q),
    '标题排序不需要屏外时间，已发起的屏内 GET 移出视口后被取消，未提交迟到的结果，继续读取新显示行',
  )
  const cold = await Promise.all(
    Array.from({ length: 9 }, async (_, i) => ({
      n: i + 1,
      id: await row(i + 1).getAttribute('data-thread-id'),
    })),
  )
  const displays = async ({ n }) => {
    const base = start(n)
    if (!rust && n === 2)
      return (
        (await time(n).innerText()) === '—' &&
        (await time(n).getAttribute('aria-label')) === '最后消息时间未知'
      )
    return (
      (await time(n).locator('time').getAttribute('datetime')) ===
      new Date((base + (rust ? 90 : 34)) * 1000).toISOString()
    )
  }
  const seen = cold.find((v) => v.n === 9 && responses.some((r) => subject(r) === v.id))
  check(
    'W08-101',
    seen &&
      (await within(time(seen.n))) &&
      (await displays(seen)) &&
      !catalog.loadedIds.includes(seen.id) &&
      !forbidden.length,
    rust
      ? '新显示的未加载行只读 H095，按 Rust 返回的轮次结束时间显示，未恢复或追页，存在与消息时间的差异'
      : '新显示的未加载行仅按 H095 消息完成时间显示，未恢复或追页',
  )
  const count = requests.length
  await hidden()
  await sort.selectOption('message-recent')
  await tick(page)
  const asleep = requests.length === count && count < cold.length
  await visible()
  await page.waitForFunction(
    (n) => document.querySelectorAll('.thread-entry .time time').length >= n,
    rust ? 9 : 8,
  )
  await page.waitForLoadState('networkidle')
  const find = (id) => responses.filter((r) => subject(r) === id)
  const scope = (q) =>
    q.url().startsWith(api + 'targets/' + encodeURIComponent(target.id) + '/threads/') &&
    q.headers()['x-rc-device'] === deviceId &&
    q.method() === 'GET'
  const full =
    responses.length === 9 &&
    cold.every((r) => find(r.id).length === 1) &&
    requests.length === 9 + failed.length + aborted.length &&
    requests.every(scope)
  check('W08-108', asleep && full, '浏览器模拟后台，排序触发的屏外补读暂停。前台可见事件后继续读完当前页')
  for (const { id, n } of cold) {
    const r = find(id)[0]
    const body = await r.json()
    const base = start(n)
    const input = rust ? base : n === 2 ? null : base + 10
    const last = rust ? base + 90 : n === 2 ? null : base + 34
    if (
      !r.ok() ||
      body.epoch !== catalog.epoch ||
      body.targetId !== target.id ||
      body.threadId !== id ||
      body.lastMessageAt !== last ||
      body.lastInputAt !== input ||
      !(await displays({ n }))
    )
      throw Error()
  }
  if (!rust) {
    const attempts = requests.filter((q) => subject(q) === cold[3].id)
    check(
      'W08-105',
      failed.length === 2 &&
        failed.every((r, i) => r.status() === 503 && r.request() === attempts[i]) &&
        attempts.length === 3 &&
        started.get(attempts[1]) - ended.get(failed[0]) >= 575 &&
        started.get(attempts[2]) - ended.get(failed[1]) >= 1175 &&
        find(cold[3].id)[0].request() === attempts[2],
      '指定冷行前两次原生按条读取失败，H095 返回 503。分别等待 600 和 1200 毫秒后重试，第三次读取成功，未改写服务响应',
    )
  } else if (failed.length) throw Error()
  check(
    'W08-102',
    full && !forbidden.length && (await sorted()) === (rust ? '9,8,7,6,5,4,3,2,1' : '9,8,7,6,5,4,3,1,2'),
    rust
      ? '消息降序覆盖已获取页中的屏外行，Rust 使用轮次时刻，包括原生消息时刻缺失的一行'
      : '消息降序补读屏外行，按显式消息时刻排序，原生未提供消息时间的一行保留未知并排在末尾',
  )
  const down = rust ? '9,8,7,6,5,4,3,2,1' : '9,8,7,6,5,4,3,1,2'
  const up = rust ? '1,2,3,4,5,6,7,8,9' : '1,3,4,5,6,7,8,9,2'
  const semantic = rust ? 'Rust 使用轮次时刻，存在服务取值差异' : 'Python 使用原生消息时间，未知靠后'
  check(
    'W09-048',
    (await sorted()) === down && (await persisted('message-recent')),
    '最近消息排序及本机保存。' + semantic,
  )
  async function labelled(n, kind, stamp, today = false) {
    return time(n).evaluate(
      (el, { kind, stamp, today }) => {
        const d = new Date(stamp * 1000)
        const full = kind + '时间：' + d.toLocaleString('zh-CN', { hour12: false })
        const date = today ? '' : d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' }) + ' '
        const label =
          date + d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
        return (
          el.title === full &&
          el.getAttribute('aria-label') === full &&
          el.querySelector('time')?.dateTime === d.toISOString() &&
          el.innerText === label
        )
      },
      { kind, stamp, today },
    )
  }
  check(
    'W08-100',
    await labelled(1, '最后消息', start(1) + (rust ? 90 : 34)),
    '按最后消息排序时标注最后消息完整本地时间。' + semantic,
  )
  if (!narrow) {
    await time(9).hover()
    check(
      'W08-095',
      await labelled(9, '最后消息', start(9) + (rust ? 90 : 34), true),
      '桌面悬停当日行，仅显示时分，保留 ISO、标题和完整读屏描述。' + semantic,
    )
    await time(1).hover()
    check(
      'W08-096',
      await labelled(1, '最后消息', start(1) + (rust ? 90 : 34)),
      '桌面悬停跨日行，显示月日、时分及完整标题、读屏、ISO 值。' + semantic,
    )
  }
  await sort.selectOption('message-oldest')
  await tick(page)
  check(
    'W08-103',
    requests.length === 9 + failed.length + aborted.length &&
      writes.length === 1 &&
      !forbidden.length &&
      (await sorted()) === (rust ? '1,2,3,4,5,6,7,8,9' : '1,3,4,5,6,7,8,9,2'),
    '同账号、代次及已加载页切换升序，复用本次时间缓存，无重复读取或跟随游标。未压测容量与批处理阈值',
  )
  check(
    'W09-049',
    (await sorted()) === up && (await persisted('message-oldest')),
    '最早消息排序及本机保存。' + semantic,
  )
  await sort.selectOption('recent')
  await tick(page)
  check(
    'W09-046',
    (await sorted()) === down && (await persisted('recent')),
    '最近输入排序及本机保存。' + semantic,
  )
  check(
    'W08-098',
    await labelled(1, '最后输入', start(1) + (rust ? 0 : 10)),
    '已获取输入时刻的行使用最后输入时间标题。' + semantic,
  )
  await sort.selectOption('oldest')
  await tick(page)
  check(
    'W09-047',
    (await sorted()) === up &&
      (await persisted('oldest')) &&
      requests.length === 9 + failed.length + aborted.length,
    '最早输入排序及本机保存，复用同次读取返回的输入时间。' + semantic,
  )
}
await pair(() => fixture(narrow, run))
