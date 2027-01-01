// H078 is permitted only for the two temporary targets. Never fabricate a response.
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const base = (t) => api + 'targets/' + encodeURIComponent(t.id)
const scan = (t) => base(t) + '/scan'
const allowed = new Set()
const permit = (q) =>
  q.method() === 'POST' && allowed.has(q.url()) && Object.keys(q.postDataJSON()).length === 0
const pull = (row, dy) =>
  row.evaluate((el, d) => {
    const send = (type, y) => {
      const point = { identifier: 1, clientX: 180, clientY: 90 + y }
      const event = new Event(type, { bubbles: true, cancelable: true })
      Object.defineProperties(event, {
        touches: { value: type === 'touchend' ? [] : [point] },
        changedTouches: { value: [point] },
      })
      el.dispatchEvent(event)
    }
    send('touchstart', 0)
    send('touchmove', d)
    send('touchend', d)
  }, dy)
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  const replies = []
  page.on('response', (r) => {
    if (r.url().startsWith(api + 'targets')) replies.push(r)
  })
  const holding = Promise.withResolvers()
  const home = (r, t) =>
    r.url().startsWith(base(t) + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'false'
  const upfront = []
  await page.route('**/targets/*/threads?*', async (route) => {
    upfront.push(route.request().url())
    await holding.promise
    await route.fallback()
  })
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const targets = (await (await initial).json()).items
  const seen = (t, key) => replies.findLast((r) => r.ok() && r.url() === base(t) + '/' + key)
  const current = page.getByText('alpha current', { exact: true })
  const old = page.getByText('alpha history', { exact: true })
  const waitUntil = async (predicate) => {
    for (let n = 0; n < 240; n++) {
      if (await predicate()) return
      await page.waitForTimeout(40)
    }
    throw new Error()
  }
  const epochs = new Map()
  try {
    await current.waitFor()
    await waitUntil(() =>
      targets.every(
        (t) =>
          seen(t, 'active-threads') &&
          seen(t, 'pending') &&
          upfront.some((url) => url.startsWith(base(t) + '/threads?')),
      ),
    )
    for (const t of targets) {
      allowed.add(scan(t))
      const active = await seen(t, 'active-threads').json()
      const todo = await seen(t, 'pending').json()
      if (
        !active.epoch ||
        todo.targetId !== t.id ||
        active.targetId !== t.id ||
        todo.epoch !== active.epoch ||
        typeof todo.complete !== 'boolean' ||
        !Array.isArray(todo.items)
      )
        throw Error()
      epochs.set(t.id, active.epoch)
    }
    check(
      'W08-009',
      targets.length === 2 &&
        epochs.size === 2 &&
        !targets.some((t) => replies.some((r) => home(r, t))) &&
        !(await old.count()),
      '两台合成设备的历史首页仍未返回时，活跃目录和待办索引均已按同代次读取完成',
    )
  } finally {
    holding.resolve()
  }
  await old.waitFor()
  await page.getByText('beta history', { exact: true }).waitFor()
  const title = page.locator('.scan-button')
  const empty = button(page, '扫描活动会话')
  const complete = page.locator('.scan-complete')
  const status = page.locator('.scan-notice.failed')
  const progress = page.locator('.pull-refresh')
  const sent = []
  page.on('request', (q) => {
    if (allowed.has(q.url())) sent.push(q.url())
  })
  const scans = () => sent.slice()
  const currentRow = page.locator('.thread-entry').filter({ has: current }).locator('.thread-row')
  const doScan = async (id, fire, chosen, { lose = false } = {}) => {
    const count = scans().length
    const held = Promise.withResolvers()
    const ready = []
    const gate = async (route) => {
      const q = route.request()
      if (!permit(q) || q.headers()['x-rc-device'] !== deviceId) return route.abort()
      const result = await route.fetch({ maxRedirects: 0 })
      const body = await result.json()
      const t = chosen.find((t) => q.url() === scan(t))
      ready.push(
        result.ok() &&
          !!t &&
          body.targetId === t.id &&
          body.epoch === epochs.get(t.id) &&
          Number.isInteger(body.total),
      )
      await held.promise
      if (lose && t === chosen[0]) return route.abort()
      await route.fulfill({ response: result })
    }
    await page.route('**/targets/*/scan', gate)
    const before = replies.length
    let locked, inputs
    try {
      await fire()
      await waitUntil(() => ready.length === chosen.length)
      if (narrow) {
        await progress.filter({ hasText: '正在刷新' }).waitFor()
        locked = await progress.locator('.spinning').isVisible()
        await pull(currentRow, 90)
      } else {
        locked =
          (await title.isDisabled()) &&
          (await title.getAttribute('aria-label')) === '扫描中' &&
          (await title.locator('.spinning').isVisible())
        await title.evaluate((el) => el.click())
      }
      inputs = scans().slice(count)
    } finally {
      held.resolve()
    }
    await (lose ? status : complete).waitFor()
    const notified = performance.now()
    await waitUntil(() => targets.every((t) => replies.slice(before).some((r) => home(r, t) && r.ok())))
    await page.unroute('**/targets/*/scan', gate)
    if (narrow) await progress.waitFor({ state: 'detached' })
    else await page.locator('.scan-button:enabled').waitFor()
    const matching =
      inputs.sort().join() === chosen.map(scan).sort().join() && scans().length === count + chosen.length

    const size = page.viewportSize()
    const width = narrow || ['W08-040', 'W08-041', 'W08-056'].includes(id) ? 390 : 1360
    const action = id === 'W08-041' ? '按 Enter' : narrow ? '合成触摸松开' : '点击'
    check(
      id,
      size.width === width &&
        ready.every(Boolean) &&
        matching &&
        locked &&
        (lose ? await status.isVisible() : !(await status.count())),
      width +
        'px ' +
        action +
        '，逐一核对 H078 授权设备、代次、请求数和扫描后目录读取。' +
        (lose ? '丢弃一次真实成功回包，提示未确认。' : '确认完成，未发重复请求。'),
    )
    return { locked, notified }
  }
  if (narrow) {
    await pull(currentRow, 73)
    await progress.waitFor({ state: 'detached' })
    if (scans().length) throw Error()
    await doScan('W08-049', () => pull(currentRow, 74), targets)
  } else {
    const firstScan = await doScan('W08-039', () => activate(title), targets)
    check(
      'W08-054',
      firstScan.locked &&
        (await title.isEnabled()) &&
        (await title.getAttribute('aria-label')) === '扫描会话' &&
        !(await title.locator('.spinning').count()) &&
        scans().length === 2,
      '在途时更名、禁用并旋转，解除后恢复原名和可用状态，等待中重复点击不派发',
    )
    await complete.waitFor({ state: 'detached' })
    const elapsed = performance.now() - firstScan.notified
    check(
      'W08-055',
      elapsed >= 2450 && elapsed <= 4100 && (await title.isEnabled()),
      '完整刷新后列表标题提示自动撤下，扫描入口仍可用',
    )
    await doScan('W08-042', () => activate(empty), targets)
  }
  const first = targets.find((t) => t.label === 'alpha')
  await sessionFilter(page, 'device').selectOption(first.id)
  await page.getByText('beta history', { exact: true }).waitFor({ state: 'detached' })
  if (narrow) await doScan('W08-117', () => pull(currentRow, 80), [first])
  else {
    await doScan('W08-043', () => activate(title), [first])
    await page.setViewportSize({ width: 390, height: 844 })
    await empty.waitFor({ state: 'hidden' })
    await doScan('W08-040', () => title.click(), [first])
    await doScan('W08-056', () => title.click(), [first], { lose: true })
    await doScan('W08-041', () => title.press('Enter'), [first])
  }
  check(
    'FE4.scan.scope',
    writes.length === 1 &&
      (await current.isVisible()) &&
      (await old.isVisible()) &&
      !(await status.count()) &&
      scans().every((url) => allowed.has(url)),
    '筛选后仍在当前列表，后续扫描清理未确认提示，未写入排序或恢复历史',
  )
  if (!narrow) await page.setViewportSize({ width: 1360, height: 840 })
  const former = scans().length
  const archived = page.getByText('alpha archived', { exact: true })
  const line = page.locator('.thread-entry').filter({ has: archived }).locator('.thread-row')
  const archives = (t) =>
    page.waitForResponse(
      (r) =>
        r.url().startsWith(base(t) + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
    )
  const refresh = button(page, '刷新历史')
  const read = async (fire) => {
    const pending = Promise.all(targets.map(archives))
    await fire()
    return pending
  }
  // Both peers deliberately share a thread ID. Validate the actual page from
  // each target on first entry as well as on every explicit archive refresh.
  const validArchives = async (catalog) => {
    if (catalog.length !== targets.length) return false
    for (const [i, reply] of catalog.entries()) {
      const target = targets[i]
      const request = reply.request()
      if (
        reply.status() !== 200 ||
        reply.headers()['x-rc-stub'] === 'true' ||
        request.method() !== 'GET' ||
        request.headers()['x-rc-device'] !== deviceId
      )
        return false
      const data = await reply.json()
      if (
        data.targetId !== target.id ||
        data.epoch !== epochs.get(target.id) ||
        data.threads.length !== 1 ||
        data.threads[0].title !== target.label + ' archived' ||
        data.threads[0].attached !== false
      )
        return false
    }
    return true
  }
  const catalog = await read(() => sessionFilter(page, 'status').selectOption('archived'))
  await current.waitFor({ state: 'detached' })
  await line.waitFor()
  check(
    'FE4.archive.scope',
    (await validArchives(catalog)) && (await line.isVisible()) && scans().length === former,
    '两目标 H080 归档均返回可读取的历史，出现归档行，不触发普通目录扫描',
  )
  const rerun = async (id, fire) => {
    const before = replies.length
    const block = Promise.withResolvers()
    let n = 0
    const pause = async (route) => {
      n++
      await block.promise
      await route.fallback()
    }
    await page.route('**/targets/*/threads?*', pause)
    const pending = read(fire)
    let frozen = false
    try {
      await waitUntil(() => n === 2)
      if (narrow) {
        await progress.filter({ hasText: '正在刷新' }).waitFor()
        frozen = await progress.locator('.spinning').isVisible()
        await pull(line, 110)
      } else frozen = await refresh.isDisabled()
    } finally {
      block.resolve()
    }
    const match = await validArchives(await pending)
    await page.unroute('**/targets/*/threads?*', pause)
    await waitUntil(() => (narrow ? progress.count().then((count) => count === 0) : refresh.isEnabled()))
    check(
      id,
      match &&
        n === 2 &&
        frozen &&
        scans().length === former &&
        (await line.isVisible()) &&
        !replies.slice(before).some((r) => r.url().endsWith('/active-threads')),
      page.viewportSize().width + 'px 归档刷新只读两目标的归档历史，进行中锁定入口，无活跃清单、扫描或恢复',
    )
  }
  if (narrow) {
    await rerun('W08-050', () => pull(page.locator('.thread-list'), 90))
    await rerun('W08-118', () => pull(line, 74))
  } else {
    await rerun('W08-044', () => activate(refresh))
    await rerun('W08-046', () => activate(empty))
    await page.setViewportSize({ width: 390, height: 844 })
    await empty.waitFor({ state: 'hidden' })
    await rerun('W08-045', () => activate(refresh))
  }
}
await pair(() => fixture(narrow, run, permit))
