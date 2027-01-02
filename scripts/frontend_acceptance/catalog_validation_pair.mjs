// H052 and H080 reach the temporary service intact. Only the selected response
// copies are invalidated in one tab. The final denial is from the service.
import { api, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { signal } from './plan_fixture.mjs'

function observe(index) {
  const s = (window.catalogCopies = { active: 0, pages: 0, waiting: false })
  const first = new Promise((r) => (s.release = r))
  const revoked = new Promise((r) => (s.next = r))
  const versions = Promise.withResolvers()
  const transport = window.fetch.bind(window)
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(W, args) {
      const ws = new W(...args)
      ws.addEventListener('message', (e) => {
        const frame = JSON.parse(e.data)
        if (frame.type !== 'targets.changed') return
        if (frame.schemaVersion === 2) versions.resolve()
        if (s.waiting) e.stopImmediatePropagation()
      })
      return ws
    },
  })
  const modified = (response, data) =>
    new Response(JSON.stringify(data), {
      status: response.status,
      headers: { 'Content-Type': 'application/json' },
    })
  window.fetch = async (path, opts) => {
    const url = new URL(path, location.href)
    if (url.href === index && !s.path) {
      // Keep all four attempts on one real first-page cursor. A late initial
      // map triggers a catch-up refresh which can replace or cancel that read.
      await versions.promise
      const response = await transport(path, opts)
      if (response.ok) {
        const { items } = await response.clone().json()
        const target = items?.find((t) => t.label === 'alpha')
        if (target) s.path = index + '/' + encodeURIComponent(target.id)
      }
      return response
    }
    if (!s.path || !url.href.startsWith(s.path + '/')) return transport(path, opts)
    if (url.href === s.path + '/active-threads' && !s.released) {
      const response = await transport(path, opts)
      const data = await response.clone().json()
      s.active++
      return modified(response, { ...data, loadedIds: [] })
    }
    if (!url.href.startsWith(s.path + '/threads?')) return transport(path, opts)
    const cursor = url.searchParams.get('cursor')
    if (!cursor) {
      const response = await transport(path, opts)
      if (!s.released) {
        s.held = true
        await first
      }
      return response
    }
    const n = ++s.pages
    if (n === 5) {
      s.waiting = true
      await revoked
    }
    const response = await transport(path, opts)
    if (n > 3) return response
    const data = await response.clone().json()
    const mismatch =
      n === 1
        ? { nextCursor: cursor }
        : n === 2
          ? { targetId: 'foreign-fixture' }
          : { epoch: 'previous-fixture' }
    return modified(response, { ...data, ...mismatch })
  }
}
async function run(page, writes, activate) {
  const index = api + 'targets'
  await page.addInitScript(observe, index)
  const replies = []
  page.on('response', (r) => replies.push(r))
  const initial = page.waitForResponse(index)
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await initial).json()).items.find((t) => t.label === 'alpha')
  const root = index + '/' + encodeURIComponent(target.id)
  const url = root + '/threads?'
  const item = (v) => page.locator('.thread-entry').filter({ has: page.getByText(v, { exact: true }) })
  const current = item('alpha current')
  const prior = item('alpha history')
  const extra = item('alpha continuation')
  const peer = item('beta current')
  const more = page.getByRole('button', { name: /加载更多会话.*alpha/ })
  await page.waitForFunction(() => window.catalogCopies.held)
  await peer.waitFor()
  const listed = replies.find((r) => r.url() === root + '/active-threads')
  const wire = await listed.json()
  const ready = await page.evaluate(() => window.catalogCopies.active)
  const hidden = !(await current.count()) && !(await prior.count())
  await page.evaluate(() => {
    const s = window.catalogCopies
    s.released = true
    s.release()
  })
  await current.waitFor()
  await prior.waitFor()
  await more.waitFor()
  const head = await replies.findLast((r) => r.url().startsWith(url)).json()
  check(
    'W08-011',
    ready > 0 &&
      hidden &&
      listed.ok() &&
      wire.targetId === target.id &&
      wire.nextCursor === null &&
      wire.threads.length === 1 &&
      wire.loadedIds.length === 1 &&
      wire.threads[0].id === wire.loadedIds[0] &&
      wire.epoch === head.epoch &&
      head.targetId === target.id &&
      !!head.nextCursor &&
      (await current.count()) === 1 &&
      !(await extra.count()),
    '真实 H052 活跃行与加载编号匹配，仅交付副本删去加载集合，不发布错误行。另一目标可见，放行同代次真实 H080 后当前活跃和历史行均恢复',
  )
  const cursor = (r) => new URL(r.url()).searchParams.get('cursor')
  const matches = (r) => r.url().startsWith(url) && !!cursor(r)
  let next = head.nextCursor
  const errors = ['会话分页未推进。', '会话连接已变化。', '会话连接已变化。']
  for (let n = 1; n <= 4; n++) {
    const [response] = await Promise.all([page.waitForResponse(matches), activate(more)])
    const body = await response.json()
    const delivered =
      response.ok() &&
      response.request().method() === 'GET' &&
      response.request().headers()['x-rc-device'] === deviceId &&
      cursor(response) === next &&
      body.targetId === target.id &&
      body.epoch === wire.epoch &&
      body.nextCursor &&
      body.nextCursor !== next &&
      body.threads.length === 1
    await page.locator('.thread-list .reader-row:enabled').first().waitFor()
    if (n < 4)
      await page
        .getByText(errors[n - 1], { exact: true })
        .first()
        .waitFor()
    else await extra.waitFor()
    const valid =
      delivered &&
      (await page.evaluate(() => window.catalogCopies.pages)) === n &&
      replies.filter(matches).length === n &&
      (await current.count()) === 1 &&
      (await prior.count()) === 1 &&
      (await peer.count()) === 1
    if (n < 4) {
      check(
        ['W08-064', 'W08-065.target', 'W08-065.epoch'][n - 1],
        valid && !(await extra.count()) && (await more.isEnabled()),
        '同游标真实续页已推进。仅本页交付' +
          ['重复游标', '其他设备编号', '旧连接代次'][n - 1] +
          '后提示失败，未错误合并、未自动追页，仍可显式重试',
      )
    } else {
      next = body.nextCursor
      check(
        'FE4.validation.accepted',
        valid && (await extra.count()) === 1 && (await more.isEnabled()),
        '第四次显式读取不修改交付，增量只合并一次，保留下一页',
      )
    }
  }
  const last = page.waitForResponse(matches)
  last.catch(() => {})
  await activate(more)
  await page.waitForFunction(() => window.catalogCopies.waiting)
  await signal('revoke')
  await page.evaluate(() => window.catalogCopies.next())
  const denied = await last
  await current.waitFor({ state: 'detached' })
  await extra.waitFor({ state: 'detached' })
  await peer.waitFor()
  check(
    'W08-066',
    [403, 404].includes(denied.status()) &&
      denied.request().headers()['x-rc-device'] === deviceId &&
      cursor(denied) === next &&
      !(await prior.count()) &&
      !(await more.count()) &&
      (await item('beta history').isVisible()) &&
      writes.length === 1,
    '下一续页前只撤下第一台临时注册，实际 H080 拒绝后撤下该目标及已合并行，第二台同号会话保留，无原生写入',
  )
}
await pair(() => fixture(narrow, run))
