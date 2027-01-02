// Fixed native stage notifications cross the real backend and WSS. The
// appearance writes affect only a fresh, disposable personal settings record.
import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'

const appearance = api + 'appearance'
let expected
function permit(q) {
  if (reader.permit(q)) return true
  if (q.url() !== appearance || q.method() !== 'PUT' || !expected) return false
  const { revision, settings } = q.postDataJSON()
  if (
    !Number.isSafeInteger(revision) ||
    settings.planStageOrder !== expected ||
    settings.mutedSessions?.length !== 0
  )
    return false
  expected = undefined
  return true
}
const statuses = ['completed', 'pending', 'inProgress', 'completed', 'pending']
function matches(group, role) {
  return (
    !!group?.turnId &&
    group.steps.length === 5 &&
    group.steps.every((row, i) => row.status === statuses[i] && row.step === role + ' phase ' + (i + 1))
  )
}
async function run(page, writes, activate) {
  const { plan, h088, header, requests, read, transcript } = await selectActive(page, activate)
  const details = () => requests.filter((q) => q.url() === h088 + 'plan').length
  const first = await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  check(
    'FE8.stages.empty',
    first.thread.attached && !first.plan && !first.lastPlan && details() === 1,
    '同一在途轮次初始无计划',
  )
  const refresh = button(plan, '刷新')
  const groups = plan.locator('.plan-steps details')
  const order = plan.getByLabel('计划阶段顺序', { exact: true })
  const meter = plan.getByRole('progressbar', { name: '已完成阶段' })
  const current = groups.filter({ has: exact(page, '全部阶段') })
  const past = groups.filter({ has: exact(page, '上次阶段') })
  const reveal = async (el) => el.evaluate((d) => d.open)
  async function next(step) {
    if (rust) {
      await signal(step)
      await transcript.getByText(new RegExp(step)).first().waitFor()
      return read('plan', () => activate(refresh))
    }
    const data = await read('plan', () => signal(step))
    await transcript.getByText(new RegExp(step)).first().waitFor()
    return data
  }
  if (rust) {
    const before = details()
    let clear = true
    for (const step of ['earlier', 'next', 'current', 'later']) {
      const fresh = await next(step)
      await exact(plan, '还没有方案').waitFor()
      clear &&=
        fresh.thread.attached &&
        !fresh.plan &&
        !fresh.lastPlan &&
        !fresh.thread.planRevision &&
        !(await groups.count()) &&
        !(await meter.count()) &&
        !(await order.count())
    }
    check(
      'W19-105.unavailable',
      clear && details() === before + 4,
      'Rust 同序原生阶段与轮次更新后正文屏障均到达，逐次显式 H088 仍无阶段及修订，本次观察未自动重读或显示进度',
    )
    check(
      'W19-046.empty',
      clear && (await refresh.isVisible()),
      '刷新后阶段仍为空，保留手动刷新入口，不认定有可保留的折叠项',
    )
    return
  }
  const before = details()
  const a = await next('earlier')
  await current.waitFor()
  const b = await next('next')
  await exact(plan, '尚未收到本轮阶段进度。').waitFor()
  const c = await next('current')
  await current.waitFor()
  await past.waitFor()
  await exact(plan, '已完成 2 / 5').waitFor()
  check(
    'W19-105',
    details() >= before + 3 &&
      matches(a.plan, 'earlier') &&
      !a.lastPlan &&
      !b.plan &&
      matches(b.lastPlan, 'earlier') &&
      matches(c.plan, 'current') &&
      matches(c.lastPlan, 'earlier') &&
      c.plan.turnId === c.thread.activeTurnId &&
      c.lastPlan.turnId === a.plan.turnId &&
      b.thread.activeTurnId === c.plan.turnId &&
      new Set([a, b, c].map((x) => x.thread.planRevision)).size === 3,
    '停在计划面板时自动读取每次同会话变更，换轮不复用旧完成数，新清单及历史各自绑定原生轮次',
  )
  check(
    'W19-117',
    (await reveal(current)) &&
      !(await reveal(past)) &&
      (await current.locator('ol').isVisible()) &&
      !(await past.locator('ol').isVisible()),
    '本轮清单默认展开，首次出现的上次阶段默认收起',
  )
  const summary = async () =>
    (await exact(plan, '当前阶段 3').isVisible()) &&
    (await exact(plan, '已完成 2 / 5').isVisible()) &&
    (await meter.evaluate((el) => el.value === 2 && el.max === 5)) &&
    (await exact(plan, '40%').isVisible())
  const correct = async (el, values) =>
    el.locator('li').evaluateAll(
      (nodes, { values, active }) =>
        nodes.length === 5 &&
        nodes.every((li, i) => {
          const k = values[i],
            done = k === 1 || k === 4,
            now = active && k === 3
          return (
            li.value === k &&
            li.querySelector('strong').textContent === '阶段 ' + k &&
            li.querySelector('p').textContent === (active ? 'current' : 'earlier') + ' phase ' + k &&
            li.classList.contains('done') === done &&
            li.querySelector('small').textContent ===
              (done ? '已完成' : k === 3 ? (now ? '进行中' : '上次进行中') : '待开始') &&
            li.getAttribute('aria-current') === (now ? 'step' : null)
          )
        }),
      { values, active: el === current },
    )
  const reverse = [5, 4, 3, 2, 1]
  const count = details()
  for (const [el, id, on, key] of [
    [current, narrow ? 'W19-121' : 'W19-119', false],
    [current, narrow ? 'W19-120' : 'W19-118', true],
    [past, narrow ? 'W19-128' : 'W19-126', true],
    [past, narrow ? 'W19-129' : 'W19-127', false],
    ...(narrow
      ? []
      : [
          [current, 'W19-123', false, 'Enter'],
          [current, 'W19-122', true, 'Enter'],
          [current, 'W19-125', false, 'Space'],
          [current, 'W19-124', true, 'Space'],
          [past, 'W19-130', true, 'Enter'],
          [past, 'W19-131', false, 'Enter'],
          [past, 'W19-132', true, 'Space'],
          [past, 'W19-133', false, 'Space'],
        ]),
  ]) {
    const title = el.locator('summary')
    if (key) {
      await title.focus()
      await page.keyboard.press(key)
    } else await activate(title)
    await el.locator('ol').waitFor({ state: on ? 'visible' : 'hidden' })
    check(
      id,
      details() === count &&
        (await reveal(el)) === on &&
        (await title.isVisible()) &&
        (await correct(el, reverse)) &&
        (await summary()),
      (key || (narrow ? '轻点' : '点击')) +
        (on ? '展开' : '收起') +
        (el === current ? '本轮' : '上次') +
        '阶段，保留标题、编号、原文和状态，进度稳定且不重读详情',
    )
  }
  await activate(past.locator('summary'))
  await past.locator('ol').waitFor()
  for (const [value, id, values] of [
    ['forward', 'W19-787', [1, 2, 3, 4, 5]],
    ['unfinished', 'W19-788', [3, 2, 5, 1, 4]],
    ['reverse', 'W19-786', reverse],
  ]) {
    expected = value
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
      order.selectOption(value),
    ])
    const changed = await response.json()
    await order.evaluate(async (e) => {
      for (let i = 0; e.disabled && i < 180; i++)
        await new Promise((resolve) => requestAnimationFrame(resolve))
    })
    check(
      id,
      !expected &&
        response.ok() &&
        changed.settings.planStageOrder === value &&
        changed.revision === response.request().postDataJSON().revision + 1 &&
        (await order.inputValue()) === value &&
        (await order.isEnabled()) &&
        (await reveal(current)) &&
        (await reveal(past)) &&
        (await correct(current, values)) &&
        (await correct(past, values)) &&
        (await summary()) &&
        details() === count,
      '原生顺序完成、待开始、进行中、完成、待开始，切为 ' +
        value +
        ' 后两组均按 ' +
        values.join('、') +
        ' 展示，只有本轮阶段 3 高亮，完成 2/5，个人偏好修订确认且未重读阶段',
    )
  }
  await activate(current.locator('summary'))
  await current.locator('ol').waitFor({ state: 'hidden' })
  await plan.focus()
  await page.keyboard.press('ArrowDown')
  const position = async () => plan.evaluate((el) => [el.offsetLeft, el.offsetTop].join())
  const stable = await position()
  const gate = Promise.withResolvers()
  const seen = Promise.withResolvers()
  await page.route(
    h088 + 'plan',
    async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      const response = await route.fetch({ maxRedirects: 0 })
      seen.resolve()
      await gate.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  let locked = false
  const repeated = await read('plan', async () => {
    await activate(refresh)
    await Promise.race([seen.promise, wait(4000, undefined, { ref: false })])
    locked = await refresh.isDisabled()
    await refresh.evaluate((el) => el.click())
    gate.resolve()
  })
  await past.locator('ol').waitFor()
  check(
    'W19-046',
    locked &&
      details() === count + 1 &&
      (await position()) === stable &&
      !(await reveal(current)) &&
      (await reveal(past)) &&
      repeated.plan.turnId === c.plan.turnId &&
      repeated.lastPlan.turnId === c.lastPlan.turnId &&
      (await correct(current, reverse)) &&
      (await correct(past, reverse)),
    '显式刷新仅一次，等待时刷新禁用，保持位置及同轮次同角色开合状态，阶段内容与顺序不变',
  )
  const later = await next('later')
  await exact(plan, '尚未收到本轮阶段进度。').waitFor()
  check(
    'W19-114',
    !later.plan &&
      later.thread.activeTurnId !== c.plan.turnId &&
      later.lastPlan.turnId === c.plan.turnId &&
      matches(later.lastPlan, 'current') &&
      !(await current.count()) &&
      !(await meter.count()) &&
      !(await plan.locator('[aria-current=step]').count()) &&
      !(await reveal(past)),
    '轮次切换后移除本轮进度与高亮，原阶段成为新的历史清单并默认收起，提示尚无本轮进度',
  )
  check(
    'FE8.stages.readonly',
    writes.filter((u) => u === appearance).length === 3 &&
      !requests.some((q) => q.url().startsWith(h088) && q.url() !== h088 + 'plan'),
    '三次显式个人排序，未写计划或读取其他任务分区',
  )
}
await pair(() => fixture(narrow, run, permit))
