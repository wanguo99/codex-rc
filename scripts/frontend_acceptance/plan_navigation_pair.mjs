import { touchDrag } from '../../frontend/tests/workspace/touch.mjs'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust as rustService, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
async function run(page, writes, activate, requireCurrent = false) {
  const rust = rustService && !requireCurrent
  const { plan, goal, header, h088, read, path, requests } = await selectActive(page, activate)
  const drag = narrow ? await touchDrag(page) : undefined
  const all = () => requests.filter((q) => q.url().startsWith(h088)).length
  const safe = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const task = button(plan, '创建或执行')
  const create = button(goal, '创建目标')
  const input = goal.getByLabel('目标内容', { exact: true })
  const back = button(goal, '查看工作计划')
  const refresh = button(goal, '刷新')
  const empty = exact(plan, '还没有方案')
  const absent = goal.getByText(/当前后台暂时无法提供目标信息/)
  const subject = exact(goal, 'previous objective')
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const common = menu.getByRole('region', { name: '常用操作', exact: true })
  const more = button(page, '当前会话更多操作')
  const fromPlan = async () => read('goal', () => activate(task))
  await read('plan', () => activate(header))
  await empty.waitFor()
  const count = all()
  const manual = await fromPlan()
  await back.waitFor()
  if (!rust) {
    await create.waitFor()
    check(
      'W19-171.manual',
      manual.goal?.goal === null &&
        manual.goal.creationModes &&
        all() === count + 1 &&
        (await create.isEnabled()) &&
        !(await input.count()) &&
        safe(),
      '没有方案时只读取目标，确认当前目标为空，显示明确创建入口，未带入方案或自动启动',
    )
    await activate(create)
    await input.waitFor()
    const save = button(goal, '仅创建目标')
    const launch = button(goal, '创建并开始')
    const blank =
      (await input.inputValue()) === '' &&
      (await save.isDisabled()) &&
      (await launch.isDisabled()) &&
      !(await refresh.count())
    await input.fill('unsubmitted manual goal')
    check(
      'W19-781',
      blank && (await save.isEnabled()) && all() === count + 1 && safe(),
      '手动创建正文初始为空，填写前不可确认，填写本地草稿后仅开放明确操作，未提交目标',
    )
    await activate(button(goal, '取消'))
    await back.waitFor()
  } else {
    check(
      'W19-171.unavailable',
      !manual.goal &&
        (await absent.isVisible()) &&
        !(await create.count()) &&
        !(await input.count()) &&
        safe(),
      'Rust 无目标能力，提示当前不可用，只保留返回与刷新，没有编辑或写入',
    )
  }
  const opened = await read('plan', async () => {
    if (narrow) {
      const from = rust ? absent : exact(goal, '希望 Codex 达成什么结果？')
      await from.scrollIntoViewIfNeeded()
      await drag(from, 74, 186)
    } else await activate(back)
  })
  await empty.waitFor()
  if (narrow)
    check(
      'W19-624',
      opened.thread.attached && !opened.plan && !opened.proposal && all() === count + 2 && safe(),
      '由创建或执行进入普通目标分区，右扫重新读取原计划与方案，未发写请求',
    )
  await activate(button(plan, '关闭工作计划'))
  await activate(more)
  await read('goal', () => activate(button(common, '任务目标')))
  await back.waitFor()
  await read('plan', () => activate(back))
  await empty.waitFor()
  await signal('active')
  const existing = await read('goal', async () => {
    if (narrow) {
      await empty.scrollIntoViewIfNeeded()
      await drag(empty, 70, 178)
    } else await activate(task)
  })
  await back.waitFor()
  if (narrow)
    check(
      'W19-626',
      existing.thread.attached && all() === count + 5 && safe(),
      '从目标查看计划后右扫，重读同一会话上层的目标分区，未写入或开工',
    )
  const duration = goal
    .locator('dl > div')
    .filter({ has: exact(page, '累计用时') })
    .locator('dd')
  if (!rust) await subject.waitFor()
  else await absent.waitFor()
  if (!rust) {
    await exact(goal, '13').waitFor()
    await page.waitForFunction((el) => parseInt(el.innerText) >= 9, await duration.elementHandle(), {
      timeout: 6000,
    })
  }
  const prior = rust ? 0 : parseInt(await duration.innerText())
  const gate = Promise.withResolvers()
  const ready = Promise.withResolvers()
  await page.route(
    h088 + 'goal',
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 })
      ready.resolve()
      await gate.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const reading = read('goal', () => activate(refresh))
  await ready.promise
  const single = await refresh.isDisabled()
  gate.resolve()
  const same = await reading
  await wait(140)
  const sustained = rust ? 0 : parseInt(await duration.innerText())
  await signal('adjusted')
  const newer = await read('goal', () => activate(refresh))
  if (rust) {
    await absent.waitFor()
    check(
      'W19-047.unavailable',
      single &&
        !existing.goal &&
        !same.goal &&
        !newer.goal &&
        !(await create.count()) &&
        all() === count + 7 &&
        safe(),
      '连续刷新均无目标数据，读取期间禁用刷新，未开放创建或调用写接口',
    )
  } else {
    await exact(goal, '21').waitFor()
    const adjusted = parseInt(await duration.innerText())
    check(
      'W19-047',
      single &&
        existing.goal.goal.revision &&
        same.goal.goal.revision === existing.goal.goal.revision &&
        existing.goal.goal.timeUsedSeconds === 7 &&
        same.goal.goal.timeUsedSeconds === 7 &&
        same.goal.goal.tokensUsed === 13 &&
        newer.goal.goal.timeUsedSeconds === 35 &&
        newer.goal.goal.tokensUsed === 21 &&
        prior >= 9 &&
        sustained >= prior &&
        adjusted >= 35 &&
        adjusted < 40 &&
        all() === count + 7 &&
        safe(),
      '相同目标状态、版本和累计秒数的报告保留本地计时，刷新期间禁用重复读取，新报告校准秒数和 Token 数',
    )
  }
  await activate(button(goal, '关闭任务目标'))
  await read('plan', () => activate(header))
  await empty.waitFor()
  const actual = await fromPlan()
  await back.waitFor()
  if (!rust)
    check(
      'W19-171.existing',
      actual.goal.goal.objective === 'previous objective' &&
        (await subject.isVisible()) &&
        !(await input.count()) &&
        !(await create.count()) &&
        safe(),
      '已有目标时只展示该目标，保留原文且不进入编辑',
    )
  await signal('release')
  await button(page, '恢复会话').waitFor({ timeout: 21000 })
  await wait(220)
  check(
    'FE8.navigation.release',
    !(await goal.isVisible()) && !(await plan.isVisible()) && all() === count + 9 && safe(),
    '当前会话变为历史后，关闭分区，不再读取目标或自动恢复',
  )
}
export { run }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, reader.permit))
