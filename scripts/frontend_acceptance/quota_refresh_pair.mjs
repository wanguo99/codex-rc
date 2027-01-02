import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  mode,
  narrow,
  origin,
  password,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { permit } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
const exact = (root, text) => root.getByText(text, { exact: true })
async function tick() {
  assert.ok(socketPath?.endsWith('/plan.sock'))
  const socket = createConnection(socketPath)
  try {
    const done = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write('tick\n')
    assert.equal((await done)[0].toString(), 'ok')
  } finally {
    socket.destroy()
  }
}
async function initial(page, activate) {
  const requests = []
  page.on('request', (req) => {
    if (req.url().startsWith(api)) requests.push(req.url())
  })
  await page.goto(origin)
  const [index] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    login(page, 'admin', password, activate),
  ])
  const [target] = (await index.json()).items
  s.base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  await row.waitFor()
  s.id = await row.getAttribute('data-thread-id')
  s.path = s.base + '/threads/' + encodeURIComponent(s.id)
  const url = s.base + '/limits'
  const [transcript, reading] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(s.path + '/transcript?')),
    page.waitForResponse(url),
    activate(row),
  ])
  const data = await transcript.json()
  assert.ok(data.epoch && data.threadId === s.id && data.targetId === target.id)
  await exact(page.locator('.transcript'), 'alpha paired message').waitFor()
  const strip = page.locator('.session-status-bar')
  const fold = strip.locator('.status-fold')
  const quota = strip.locator('.quota-control')
  const reset = strip.locator('.quota-reset-control')
  const view = page.getByRole('dialog', { name: '账户额度', exact: true })
  Object.assign(s, {
    page,
    activate,
    strip,
    fold,
    quota,
    reset,
    view,
    requests,
    url,
  })
  assert.ok(reading.ok() && reading.request().method() === 'GET')
  const limits = await reading.json()
  if (mode === 'rust') {
    check(
      'FE8.Rust.refresh.blocked',
      reading.headers()['x-rc-stub'] === 'true' &&
        !limits.available &&
        !limits.items.length &&
        !(await quota.count()),
      'Rust 额度不可用，不进入依赖真实额度的刷新流程',
    )
    return
  }
  await fold.waitFor()
  await quota.waitFor()
  assert.equal(await fold.getAttribute('aria-expanded'), 'false')
  assert.ok(await reset.isHidden())
  return limits
}
async function windowsText(reset) {
  const parts = await reset.locator('.reset-window').allTextContents()
  assert.equal(parts.length, 2)
  return parts.map((text, index) => {
    const prefix = index ? ' · ' : '重置 '
    assert.ok(text.startsWith(prefix))
    return text.slice(prefix.length)
  })
}
async function details(limits) {
  const { page, activate, view, quota, reset } = s
  const windows = limits.items[0].windows
  check(
    'W20-071',
    windows.map((w) => w.usedPercent).join() === '27,64' &&
      (await quota.getAttribute('title')) === '额度 73% · 36%',
    '状态栏百分比仅取第一组两窗的 100 减已用值，保持原始顺序',
  )
  const parts = await windowsText(reset)
  check(
    'W20-077',
    (await reset.count()) === 1 &&
      parts.every((p) => p.includes(':') && p.includes('（剩余') && p.endsWith('）')),
    '相邻的重置时间和倒计时合并为同一字段，每个窗口含本地时间及剩余时长',
  )
  check('W20-081', parts[0].startsWith('5h ') && windows[0].durationMinutes === 300, '首窗整小时使用 5h 标记')
  check('W20-080', parts[1].startsWith('7d ') && windows[1].durationMinutes === 10080, '次窗整天使用 7d 标记')
  const labels = await page.evaluate(
    ({ updatedAt, windows }) => {
      const pad = (n) => String(n).padStart(2, '0')
      const time = (d) => [d.getHours(), d.getMinutes(), d.getSeconds()].map(pad).join(':')
      return {
        update: time(new Date(updatedAt * 1000)),
        dates: windows.map(({ resetsAt }) => {
          const d = new Date(resetsAt * 1000)
          const date = [d.getFullYear(), pad(d.getMonth() + 1), pad(d.getDate())].join('/')
          return {
            full: date + ' ' + time(d),
            compact: date + ' (周' + '日一二三四五六'[d.getDay()] + ') ' + time(d).slice(0, 5),
            later: d.getFullYear() > new Date().getFullYear(),
          }
        }),
      }
    },
    { updatedAt: limits.updatedAt, windows },
  )
  check('W20-086', parts[1].includes(labels.dates[1].compact), '跨日窗口显示浏览器本地月日、星期和时分')
  check(
    'W20-087',
    labels.dates[1].later && parts[1].startsWith('7d ' + labels.dates[1].compact),
    '跨年重置时间在紧凑摘要中注明四位年份',
  )
  check('W20-089', parts[1].includes('剩余401d 07h'), '长窗口剩余 401 天 7 小时 30 分钟，摘要向下取整到小时')
  check('W20-090', parts[0].includes('剩余3h 17m'), '短窗口初始剩余 3 小时 17 分 45 秒，摘要向下取整到分钟')
  await activate(quota)
  await view.waitFor()
  const groups = view.locator('.quota-detail')
  const first = groups.nth(0),
    second = groups.nth(1)
  check(
    'W20-102',
    limits.items.length === 2 &&
      (await groups.count()) === 2 &&
      (await exact(first, '初始额度').isVisible()) &&
      (await exact(second, '补充额度').isVisible()) &&
      (await groups.locator('progress').count()) === 4,
    '详情按原始顺序展示两组和四个额度窗口',
  )
  check('W20-103', await exact(first, '7 天 · 剩余 36%').isVisible(), '整天时长用天表示')
  check('W20-104', await exact(first, '5 小时 · 剩余 73%').isVisible(), '整小时时长用小时表示')
  check('W20-105', await exact(second, '85 分钟 · 剩余 69%').isVisible(), '非整小时以分钟显示')
  check('W20-106', await exact(second, '次额度 · 剩余 25%').isVisible(), '时长缺失时保留次窗标识')
  check(
    'W20-109',
    (await first.locator('.quota-detail-window small').allTextContents()).join() ===
      labels.dates.map((d) => '重置时间：' + d.full).join(),
    '按浏览器本地时区核对两个窗口的年月日和时分秒',
  )
  check(
    'W20-110',
    (await exact(second, '重置时间：未知').count()) === 2 && (await second.locator('progress').count()) === 2,
    '缺失重置时间的窗口显示未知，保留两条进度信息',
  )
  check(
    'W20-111',
    await exact(view, '更新于 ' + labels.update + ' · 每 30 秒刷新').isVisible(),
    '按真实 updatedAt 核对本地时分秒和刷新说明',
  )
}
async function refresh() {
  const { page, activate, url, view, fold, quota, reset } = s
  const panel = await view.elementHandle()
  const old = exact(view, '暂时无法更新，显示上次有效额度。')
  const failures = []
  // The failure applies only to the exact signed-in target GET. The first and
  // final reads go directly to the service. No timer or response is fabricated.
  // Compare dispatches on one browser clock. A route callback and a request
  // event run at different points in Playwright's transport.
  await page.evaluate((url) => {
    const send = window.fetch
    window.limitAttempts = []
    window.fetch = function (input, init) {
      if (new URL(input instanceof Request ? input.url : input, location.href).href === url)
        window.limitAttempts.push(Date.now())
      return send.call(this, input, init)
    }
  }, url)
  const fail = (route) => {
    failures.push({ at: performance.now(), method: route.request().method() })
    return route.abort('failed')
  }
  await page.route(url, fail)
  try {
    await wait(32000)
    await tick()
    await old.waitFor({ timeout: 20000 })
  } finally {
    await page.unroute(url, fail)
  }
  assert.ok(failures.length && failures.every((item) => item.method === 'GET'))
  check(
    'W20-062',
    (await panel.evaluate((el) => el.isConnected)) &&
      (await view.locator('progress').count()) === 4 &&
      (await exact(view, '初始额度').isVisible()),
    '故意中断一次刷新读取，仍保留上次真实两组四窗',
  )
  check(
    'W20-073',
    (await quota.getAttribute('title')) === '额度 73% · 36% · 上次读取' &&
      (await quota.textContent()).includes('旧'),
    '主行百分比未改变并标注旧值',
  )
  check(
    'W20-095',
    (await reset.getAttribute('title')).endsWith(' · 上次读取') && (await reset.textContent()).includes('旧'),
    '重置摘要与完整提示均标注上次读取',
  )
  check(
    'W20-112',
    (await old.isVisible()) && (await exact(view, '5 小时 · 剩余 73%').isVisible()),
    '详情保留上次窗口并明确提示暂时无法更新',
  )
  const first = failures[0].at
  const before = performance.now()
  const observed = page.waitForRequest(url, { timeout: 46000 })
  const answer = page.waitForResponse(url, { timeout: 46000 })
  await wait(Math.max(0, 32000 - (before - first)))
  await tick()
  const [request, response] = await Promise.all([observed, answer])
  const attempts = await page.evaluate(() => window.limitAttempts)
  check(
    'W20-057',
    request.method() === 'GET' &&
      attempts.length === failures.length + 1 &&
      attempts.at(-1) - attempts[0] >= 30000,
    '从本轮失败的首次尝试到下一次刷新至少 30 秒，读失败重试单独计入本轮',
  )
  const next = await response.json()
  await exact(view, '恢复后的额度').waitFor()
  check(
    'W20-061',
    response.ok() && next.available && next.items[0].windows.length === 2 && !(await old.count()),
    '新响应明确可用且有窗口，撤下暂时不可用提示',
  )
  check(
    'W20-063',
    (await quota.getAttribute('title')) === '额度 55% · 30%' && !(await exact(view, '初始额度').count()),
    '有效读取替换原有两组，主行恢复新值且撤下旧标记',
  )
  check(
    'W20-240',
    (await panel.evaluate((el) => el.isConnected)) &&
      (await view.locator('.quota-detail').count()) === 1 &&
      (await view.locator('progress').evaluateAll((nodes) => nodes.map((n) => n.value).join() === '55,30')),
    '同一已挂载窗口直接展示新组和新进度，没有关闭重开',
  )
  assert.equal(await fold.getAttribute('aria-expanded'), 'false')
  await activate(button(view, '关闭额度详情'))
  await view.waitFor({ state: 'detached' })
  await activate(fold)
  const parts = await windowsText(reset)
  check('W20-082', parts[0].startsWith('45m '), '首窗 45 分钟以分钟呈现')
  check(
    'W20-083',
    parts[1].startsWith('次 ') && next.items[0].windows[1].kind === 'secondary',
    '时长缺失用次窗标记',
  )
  check(
    'W20-088',
    parts[1] === '次 —' && (await reset.getAttribute('title')).endsWith(' · 次 未知'),
    '缺失重置时间不推测日期',
  )
  if (narrow)
    check(
      'W20-096',
      await reset.locator('.reset-window').evaluateAll(
        (nodes) =>
          nodes.length === 2 &&
          nodes.every((el) => {
            const css = getComputedStyle(el)
            return (
              css.display === 'inline-block' &&
              css.fontVariantNumeric === 'tabular-nums' &&
              el.getBoundingClientRect().width <= el.parentElement.getBoundingClientRect().width + 1
            )
          }),
      ),
      '窄屏展开后两个独立行内块数字等宽，各窗口不超过可用宽度',
    )
  check(
    'W20-238',
    (await reset.isVisible()) &&
      !(await reset.getAttribute('title')).includes('上次读取') &&
      !(await reset.textContent()).includes('旧') &&
      (await quota.getAttribute('title')) === '额度 55% · 30%',
    '在折叠状态接收新组，展开后新摘要、百分比和旧值标记保持一致',
  )
}
async function run(page, writes, activate) {
  const limits = await initial(page, activate)
  if (mode === 'python') {
    await details(limits)
    await refresh()
  }
  check(
    'FE8.quota.safety',
    !s.requests.includes(s.base + '/account') &&
      !writes.some((u) => u.startsWith(s.path) && !u.startsWith(s.path + '/reading?')),
    '未读取额外账户接口，无模型或会话写入，额度仅通过只读入口取得',
  )
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
