// All updates come from the disposable SSH peer. No fulfillment of HTTP or WSS traffic.
import assert from 'node:assert/strict'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, legacyPlan, exact, selectActive } from './plan_fixture.mjs'

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
async function run(page, writes, activate) {
  const { plan, read, header, transcript, path } = await selectActive(page, activate)
  const details = await read('plan', () => activate(header))
  check(
    'FE11.plan.empty',
    details.thread.attached && !details.plan && !details.lastPlan,
    '真实 H088 初次读取同一在途会话，无当前或上次清单',
  )
  const refresh = button(plan, '刷新')
  const live = plan.getByRole('progressbar', { name: '已完成阶段', exact: true })
  const saved = plan.getByRole('progressbar', { name: '上次已完成阶段', exact: true })
  async function meter(bar, n, max) {
    await bar.waitFor()
    return bar.evaluate((el, values) => el.value === values[0] && el.max === values[1], [n, max])
  }
  async function next(step) {
    await signal(step)
    await transcript.getByText(new RegExp(step)).first().waitFor()
    return read('plan', () => activate(refresh))
  }
  const start = await read('plan', () => signal('earlier'))
  await transcript
    .getByText(/earlier/)
    .first()
    .waitFor()
  await exact(plan, '当前阶段 3').waitFor()
  check(
    'W19-105.current',
    start.plan?.turnId === start.thread.activeTurnId &&
      start.plan.steps.length === 5 &&
      start.plan.steps[2].step === 'earlier phase 3' &&
      !start.lastPlan &&
      start.thread.planRevision &&
      (await meter(live, 2, 5)),
    '原生本轮五阶段经真实服务展示，第三项进行中，计数二比五',
  )
  const excerpt = plan.locator('.plan-excerpt')
  assert.equal(await excerpt.evaluate((el) => el.open), false)
  await activate(excerpt.locator('summary'))
  assert.equal(await excerpt.evaluate((el) => el.open), true)
  await activate(excerpt.locator('summary'))
  check(
    'W19-109.excerpt',
    !(await excerpt.evaluate((el) => el.open)) &&
      (await plan.locator('li[aria-current=step]').count()) === 1 &&
      (await plan.locator('li[aria-current=step]').getByText('阶段 3', { exact: true }).isVisible()),
    '第三阶段唯一高亮，摘要初始收起，展开后再次点击可收起',
  )
  const changed = await next('next')
  await exact(plan, '上次进行到阶段 3').waitFor()
  check(
    'W19-114.previous',
    !changed.plan &&
      same(changed.lastPlan, start.plan) &&
      changed.thread.activeTurnId !== start.plan.turnId &&
      (await meter(saved, 2, 5)) &&
      !(await live.count()) &&
      !(await plan.locator('li[aria-current=step]').count()),
    '换轮后保留上次已确认清单，旧进度仅作历史展示',
  )
  const current = await next('current')
  await exact(plan, '当前阶段 3').waitFor()
  const lists = plan.locator('.plan-steps > details')
  check(
    'W19-117.groups',
    current.plan?.turnId === changed.thread.activeTurnId &&
      current.plan.steps[2].step === 'current phase 3' &&
      same(current.lastPlan, start.plan) &&
      (await meter(live, 2, 5)) &&
      (await lists.evaluateAll((groups) => groups.length === 2 && groups[0].open && !groups[1].open)),
    '新轮次和上次清单同时存在，当前展开、上次收起',
  )
  const previous = lists.nth(1)
  await activate(previous.locator(':scope > summary'))
  const row = previous.locator('li').first()
  await activate(row.locator('summary'))
  check(
    'W19-112.collapse',
    (await row.locator('p').isHidden()) &&
      (await previous.locator('li').nth(1).locator('p').isVisible()) &&
      (await lists.first().locator('li').first().locator('p').isVisible()),
    '单独收起上次阶段不改变相邻项或本轮清单',
  )
  const repeat = await next('repeat')
  check(
    legacyPlan ? 'FE11.rust.reportId.gap' : 'FE11.plan.reportId',
    same(repeat.plan, current.plan) &&
      repeat.thread.planRevision === current.thread.planRevision &&
      (legacyPlan
        ? !current.thread.planReportId && !repeat.thread.planReportId
        : !!current.thread.planReportId &&
          !!repeat.thread.planReportId &&
          repeat.thread.planReportId !== current.thread.planReportId),
    legacyPlan
      ? '内容相同的两次上报无 planReportId，无法依靠该字段确认重复上报'
      : '重复上报内容不变，独立上报编号已更换',
  )
  const hundred = await next('hundred')
  await exact(plan, '已完成 99 / 100').waitFor()
  check(
    'FE11.plan.hundred',
    hundred.plan?.steps.length === 100 &&
      hundred.plan.steps[99].step === 'hundred 100' &&
      (await meter(live, 99, 100)),
    '100 项清单替换为新内容，显示最后一项与准确完成数',
  )
  let last = hundred
  for (const [step, n] of [
    ['oneMore', 101],
    ['fiveHundred', 500],
    ['long', 1],
  ]) {
    const incoming = await next(step)
    if (legacyPlan) {
      check(
        'FE11.rust.' + step + '.gap',
        same(incoming.plan, hundred.plan) &&
          !incoming.planIssue &&
          incoming.thread.planRevision === hundred.thread.planRevision &&
          (await meter(live, 99, 100)),
        '原生更新到达后 H088 仍为此前 100 项，未返回 planIssue。本次输入为 ' +
          (step === 'long' ? '单项 4096 字' : n + ' 项'),
      )
    } else {
      await exact(plan, '已完成 ' + (n - 1) + ' / ' + n).waitFor()
      check(
        'FE11.plan.' + step,
        incoming.plan?.steps.length === n &&
          incoming.plan.steps[n - 1].step === (step === 'long' ? '长'.repeat(4096) : step + ' ' + n) &&
          (await meter(live, n - 1, n)),
        '核对整表替换、最后一项和总计，输入为 ' + (step === 'long' ? '单项 4096 字' : n + ' 项'),
      )
    }
    last = incoming
  }
  const empty = await next('empty')
  if (legacyPlan) {
    check(
      'FE11.rust.empty.gap',
      !empty.plan &&
        same(empty.lastPlan, start.plan) &&
        !same(empty.lastPlan, last.plan) &&
        (await meter(saved, 2, 5)),
      '空表清空了本轮 100 项，回退到上一轮五项，未保留最近确认清单',
    )
  } else {
    check(
      'FE11.plan.emptyKeepsConfirmed',
      same(empty.plan, last.plan) &&
        empty.planIssue === '没有收到有效的阶段列表。' &&
        empty.thread.planReportId !== last.thread.planReportId &&
        (await meter(live, 0, 1)),
      '空清单不清除最近已确认进度',
    )
  }
  assert.ok(!writes.some((url) => url === path + '/messages'))
}
await pair(() => fixture(narrow, run, reader.permit))
