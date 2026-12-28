import { check } from './check.mjs'

const state = (target) => target.evaluate((el) => el.parentElement.open)
const progress = (p) =>
  p
    .locator('.plan-meter')
    .evaluate((el) => [
      el.querySelector('progress').value,
      el.querySelector('progress').max,
      el.querySelector('span').innerText,
    ])
const values = (el) => el.locator('li').evaluateAll((rows) => rows.map((r) => r.value))
const clock = (p) =>
  p
    .locator('p.muted,.history-time')
    .filter({ hasText: /最后更新|上次确认/ })
    .allTextContents()
const text = (p, value) => p.getByText(value, { exact: true })
export async function active(p, rows) {
  const id = 'W19-109',
    statuses = 'W19-112',
    invalid = 'W19-111'
  check(
    id,
    [
      await p.locator('[aria-current=step]').count(),
      await p.locator('[aria-current=step]').evaluate((el) => [el.value, el.querySelector('p').textContent]),
      await p.locator('.task-line strong').textContent(),
      await p.locator('.task-card .task-text').textContent(),
    ],
    [1, [2, '动手'], '当前阶段 2', '动手'],
  )
  check(
    statuses,
    await rows.evaluateAll((rs) =>
      rs.map((r) => [
        r.value,
        r.querySelector('strong').innerText,
        r.querySelector('small').innerText,
        r.querySelector('span').innerText,
      ]),
    ),
    [
      [5, '阶段 5', '未知', ''],
      [4, '阶段 4', '上次进行中', ''],
      [3, '阶段 3', '待开始', ''],
      [2, '阶段 2', '进行中', ''],
      [1, '阶段 1', '已完成', '✓'],
    ],
  )
  check(invalid, await clock(p), [])
}
export async function gap(p) {
  const id = 'W19-114'
  check(
    id,
    [
      await p.locator('.plan-meter,[aria-current=step],ol[aria-label=本轮阶段]').count(),
      await text(p, '尚未收到本轮阶段进度。').isVisible(),
      await p.locator('ol[aria-label=上次阶段] li').count(),
    ],
    [0, true, 1],
  )
}
export async function replacement(p, openPlan, plan, prior, attached, patch) {
  const replace = 'W19-108',
    complete = 'W19-110',
    time = 'W19-111',
    ended = 'W19-113',
    forward = 'W19-787',
    unfinished = 'W19-788'
  const start = Date.UTC(2026, 5, 20, 13, 47)
  const data = { plan, lastPlan: prior, planConfirmedAt: start + 5400000, lastPlanConfirmedAt: start }
  const active = { ...attached, status: 'active', activeTurnId: plan.turnId }
  await openPlan(p, data, active)
  check(
    replace,
    [await values(p.locator('ol[aria-label=本轮阶段]')), await progress(p)],
    [
      [3, 2, 1],
      [1, 3, '33%'],
    ],
  )
  check(
    complete,
    [await p.locator('.task-status').innerText(), await progress(p)],
    ['已完成 1 / 3', [1, 3, '33%']],
  )
  const times = await p.evaluate(
    (start) => [start + 5400000, start].map((t) => new Date(t).toLocaleString('zh-CN', { hour12: false })),
    start,
  )
  check(time, await clock(p), ['最后更新 ' + times[0], '历史 · 上次确认 ' + times[1]])
  for (const bad of [null, 0, 100.5, Number.MAX_SAFE_INTEGER + 1]) {
    await patch(p, { data: { ...data, planConfirmedAt: bad, lastPlanConfirmedAt: bad } })
    check(time, [await clock(p), await progress(p)], [[], [1, 3, '33%']])
  }
  await patch(p, { thread: attached })
  check(
    ended,
    [
      await progress(p),
      await p.locator('[aria-current=step]').count(),
      await p.locator('.task-line strong').textContent(),
      await text(p, '动手').isVisible(),
    ],
    [[1, 3, '33%'], 0, '阶段进度', true],
  )
  const done = plan.steps.map((s) => ({ ...s, status: 'completed' }))
  await patch(p, { data: { plan: { ...plan, steps: done } } })
  check(
    complete,
    [await progress(p), await p.locator('.task-line strong').innerText(), await p.locator('li.done').count()],
    [[3, 3, '100%'], '全部阶段已完成', 3],
  )
  await patch(p, { data: { plan: { ...plan, steps: [] } } })
  check(replace, await p.locator('.plan-meter,.plan-steps').count(), 0)
  const steps = ['completed', 'pending', 'inProgress', 'completed', 'pending'].map((status, i) => ({
    step: '执行' + (i + 1),
    status,
  }))
  await patch(p, { data: { plan: { ...plan, steps }, lastPlan: { ...prior, steps } }, thread: active })
  await p.evaluate(() => {
    window.props.sort.change = (value) => {
      window.props.sort.value = value
    }
  })
  for (const [order, id, rows] of [
    ['forward', forward, [1, 2, 3, 4, 5]],
    ['unfinished', unfinished, [3, 2, 5, 1, 4]],
  ]) {
    await p.getByLabel('计划阶段顺序').selectOption(order)
    check(
      id,
      [
        await values(p.locator('ol[aria-label=本轮阶段]')),
        await values(p.locator('ol[aria-label=上次阶段]')),
        await p
          .locator('[aria-current=step]')
          .evaluate((el) => [el.value, el.closest('ol').getAttribute('aria-label')]),
        await progress(p),
      ],
      [rows, rows, [3, '本轮阶段'], [2, 5, '40%']],
    )
  }
  await patch(p, { thread: { ...active, attached: false } })
  check(
    replace,
    [
      await p.locator('.plan-meter,[aria-current=step],ol[aria-label=本轮阶段]').count(),
      await values(p.locator('ol[aria-label=上次阶段]')),
    ],
    [0, [3, 2, 5, 1, 4]],
  )
}
export async function start(label, target) {
  if (!['全部阶段', '上次阶段'].includes(label)) return
  const id = 'W19-117'
  check(id, [await state(target), await target.isVisible()], [label === '全部阶段', true])
}
export async function toggle(label, key, target, open) {
  if (!['全部阶段', '上次阶段'].includes(label)) return
  const current = label === '全部阶段'
  const map = current
    ? {
        click: ['W19-118', 'W19-119'],
        tap: ['W19-120', 'W19-121'],
        Enter: ['W19-122', 'W19-123'],
        Space: ['W19-124', 'W19-125'],
      }
    : {
        click: ['W19-126', 'W19-127'],
        tap: ['W19-128', 'W19-129'],
        Enter: ['W19-130', 'W19-131'],
        Space: ['W19-132', 'W19-133'],
      }
  const id = map[key][open ? 0 : 1]
  const rows = target.locator('..').locator('li p')
  check(
    id,
    [
      await state(target),
      await target.isVisible(),
      await rows.first().isVisible(),
      await rows.allTextContents(),
    ],
    [open, true, open, current ? ['收尾', '动手', '准备'] : ['先前阶段']],
  )
}
