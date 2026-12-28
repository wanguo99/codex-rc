import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (loc) => loc.evaluate((e) => e === document.activeElement)
export async function stale(control) {
  const id = 'W20-073',
    title = 'W20-074'
  check(id, await control.innerText(), '额度 100% · 0% · 旧 ▾')
  check(title, await control.getAttribute('title'), '额度 100% · 0% · 上次读取')
}
export async function summary(times) {
  const day = 'W20-080',
    minutes = 'W20-082',
    title = 'W20-094',
    old = 'W20-095'
  const labels = await times.locator('.reset-window').allTextContents()
  const tip = await times.getAttribute('title')
  check(minutes, [labels.length, labels[0].startsWith('重置 90m ')], [2, true])
  check(day, [labels.length, labels[1].includes('2d ')], [2, true])
  check(
    title,
    [
      tip.startsWith('额度重置时间（浏览器本地时间）：90m '),
      tip.match(/\d{4}\/\d\d\/\d\d \(周.\) \d\d:\d\d/g)?.length,
    ],
    [true, 2],
  )
  check(old, [(await times.innerText()).endsWith(' · 旧'), tip.endsWith(' · 上次读取')], [true, true])
}
export async function reverse(times) {
  const id = 'W20-078'
  check(
    id,
    [
      await times.count(),
      /剩余|待更新/.test(await times.first().innerText()),
      /\d\d:\d\d/.test(await times.last().innerText()),
    ],
    [2, true, true],
  )
}
export async function separate(p, times) {
  const id = 'W20-079'
  const controls = p.locator('.status-row-secondary .status-control')
  check(
    id,
    [
      await times.count(),
      await controls.nth(1).innerText(),
      /\d\d:\d\d/.test(await times.first().innerText()),
      /剩余|待更新/.test(await times.last().innerText()),
    ],
    [2, '上下文 —', true, true],
  )
}
const quota = (windows) => ({ available: true, items: [{ id: 'one', label: '限额组', windows }] })
export async function times(p, mount, patch) {
  const single = 'W20-075',
    hours = 'W20-081',
    short = 'W20-084',
    long = 'W20-085',
    other = 'W20-086',
    mobile = 'W20-096',
    day = 'W20-089',
    hour = 'W20-090',
    minute = 'W20-091',
    seconds = 'W20-092',
    due = 'W20-093'
  const now = await p.evaluate(() => new Date(2030, 0, 8, 8, 0, 0).getTime() / 1000)
  await p.clock.setFixedTime(new Date(now * 1000))
  const windowFor = (durationMinutes, after, kind = 'primary') => ({
    kind,
    durationMinutes,
    resetsAt: now + after,
    usedPercent: 75,
  })
  const limits = quota([windowFor(300, 3600), windowFor(1440, 7200, 'secondary')])
  await mount(p, 'QuotaResetStatus.vue', { limits, mode: 'resetTime', stale: false })
  const field = p.locator('.quota-reset-control')
  const read = () => field.locator('.reset-window').allTextContents()
  const clock = await read()
  check(single, clock, ['重置 5h 09:00', ' · 1d 01/08 (周二) 10:00'])
  check(hours, clock[0].split(' ')[1], '5h')
  check(short, clock[0], '重置 5h 09:00')
  check(long, clock[1], ' · 1d 01/08 (周二) 10:00')
  await patch(p, { limits: quota([windowFor(300, 86400 + 3660)]) })
  check(other, await read(), ['重置 5h 01/09 (周三) 09:01'])
  for (const [id, remaining, expected] of [
    [day, 2 * 86400 + 3 * 3600 + 3599, '剩余2d 03h'],
    [hour, 7460, '剩余2h 04m'],
    [minute, 179, '剩余2m'],
    [seconds, 59, '剩余<1m'],
    [due, 0, '待更新'],
    [due, -1, '待更新'],
  ]) {
    await patch(p, { limits: quota([windowFor(300, remaining)]), mode: 'resetCountdown' })
    check(id, await read(), ['重置 5h ' + expected])
  }
  await p.setViewportSize({ width: 320, height: 620 })
  await mount(p, 'SessionStatusBar.vue', {
    limits,
    thread: { id: 'demo' },
    fields: ['resetTime', 'resetCountdown'],
    quotaStale: false,
  })
  const fit = await field.locator('.reset-window').evaluateAll((nodes) =>
    nodes.map((e) => {
      const s = getComputedStyle(e),
        r = e.getBoundingClientRect()
      return [
        s.display,
        s.fontVariantNumeric,
        r.right <= innerWidth + 1,
        r.width <= e.parentElement.clientWidth + 1,
      ]
    }),
  )
  check(mobile, fit, Array(2).fill(['inline-block', 'tabular-nums', true, true]))
}
export async function background(p, field) {
  const id = 'W20-098'
  check(
    id,
    [
      await p.evaluate(() => document.hidden),
      /90m 剩余1m/.test(await field.innerText()),
      await p.evaluate(() => window.interval),
    ],
    [true, true, 30000],
  )
}
export async function visible(p, field) {
  const id = 'W20-098'
  check(
    id,
    [await p.evaluate(() => document.hidden), /90m 剩余<1m/.test(await field.innerText())],
    [false, true],
  )
}
export async function details(p, panel, progress, limits, patch) {
  const all = 'W20-055',
    groups = 'W20-102',
    day = 'W20-103',
    hour = 'W20-104',
    minute = 'W20-105',
    kinds = 'W20-106',
    remaining = 'W20-107',
    names = 'W20-108',
    clock = 'W20-109',
    updated = 'W20-111',
    old = 'W20-112'
  const blocks = panel.locator('section.quota-detail')
  const segments = panel.locator('.quota-detail-window')
  check(
    all,
    await blocks.evaluateAll((nodes) => nodes.map((e) => e.querySelectorAll('progress').length)),
    [2, 2, 1],
  )
  check(
    groups,
    [await blocks.locator('strong').allTextContents(), await progress.count()],
    [['第一组', '第二组', '第三组'], 5],
  )
  const labels = await segments.locator('span').allTextContents()
  check(day, labels[1], '2 天 · 剩余 0%')
  check(hour, labels[2], '5 小时 · 剩余 49.5%')
  check(minute, labels[0], '90 分钟 · 剩余 100%')
  check(kinds, labels.slice(-2), ['次额度 · 剩余 70%', '主额度 · 剩余 100%'])
  check(remaining, await progress.evaluateAll((nodes) => nodes.map((n) => n.value)), [100, 0, 49.5, 70, 100])
  check(
    names,
    await progress.evaluateAll((nodes) => nodes.map((n) => [n.max, n.getAttribute('aria-label')])),
    ['第一组 90 分钟', '第一组 2 天', '第二组 5 小时', '第二组 次额度', '第三组 主额度'].map((name) => [
      100,
      name + ' 剩余额度',
    ]),
  )
  check(
    old,
    [
      await panel.getByText('暂时无法更新，显示上次有效额度。', { exact: true }).isVisible(),
      await progress.count(),
    ],
    [true, 5],
  )
  const at = await p.evaluate(() => new Date(2030, 0, 8, 8, 2, 7).getTime() / 1000)
  await patch(p, {
    limits: {
      ...limits,
      updatedAt: at,
      items: [{ ...limits.items[0], windows: [{ ...limits.items[0].windows[0], resetsAt: at + 1 }] }],
    },
    stale: false,
  })
  check(clock, await segments.locator('small').innerText(), '重置时间：2030/01/08 08:02:08')
  check(
    updated,
    [
      await panel.getByText('更新于 08:02:07 · 每 30 秒刷新', { exact: true }).isVisible(),
      await panel.getByText(/上次有效额度/).count(),
    ],
    [true, 0],
  )
}
export async function unavailable(p, panel, patch) {
  const id = 'W20-112'
  check(
    id,
    [await panel.getByText(/并非无限额度/).isVisible(), await panel.getByText(/暂不提供账户额度/).count()],
    [true, 0],
  )
  await patch(p, { unsupported: true })
  check(
    id,
    [
      await panel.getByText(/并非无限额度/).count(),
      await panel.getByText(/暂不提供账户额度/).isVisible(),
      await panel.getByRole('progressbar').count(),
    ],
    [0, true, 0],
  )
}
export async function focus(p, dialog, only) {
  const reverse = 'W20-115',
    forward = 'W20-114'
  check(reverse, [await focused(only), await dialog.getByRole('button').count()], [true, 1])
  await p.keyboard.press('Tab')
  check(forward, [await focused(only), await dialog.isVisible()], [true, true])
}
export async function closed(p, kind, trigger, dialog, key, writes) {
  if (kind !== '额度') return
  const id = { click: 'W20-116', tap: 'W20-117', Enter: 'W20-118', Space: 'W20-119' }[key]
  check(
    id,
    [await dialog.count(), await focused(trigger), await p.locator('.chat-heading h2').innerText(), writes],
    [0, true, '项目 A', []],
  )
}
export async function backdrop(p, title, panel, origin) {
  if (title !== '账户额度') return
  const id = 'W20-121'
  check(
    id,
    [await panel.count(), await focused(origin), await p.locator('.chat[inert]').count()],
    [0, true, 0],
  )
}
