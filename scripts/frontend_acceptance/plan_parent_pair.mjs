import { touchDrag } from '../../frontend/tests/workspace/touch.mjs'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust as rustService, exact, selectActive } from './plan_fixture.mjs'
import { releasedParent } from './plan_parent_catalog.mjs'
async function run(page, writes, activate, requireCurrent = false) {
  const rust = rustService && !requireCurrent
  const selection = await selectActive(page, activate)
  const { plan, goal, header, read, h088, requests, path, raw } = selection
  const count = () => requests.filter((q) => q.url().startsWith(h088)).length
  const safe = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const first = await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  const old = await read('goal', () => activate(button(plan, '创建或执行')))
  await button(goal, '查看工作计划').waitFor()
  check(
    'FE8.parent.attached',
    first.thread.attached &&
      old.thread.attached &&
      (rust ? !old.goal : old.goal.goal === null) &&
      count() === 2 &&
      safe(),
    '任务目标来自明确打开的工作计划，起始接入有效且未写入',
  )
  const { row, failure } = await releasedParent(page, selection, () => signal('release'))
  if (failure) check('FE8.parent.catalog.' + failure, false, '父会话目录读取或交付未完成')
  const resume = button(page, '恢复会话')
  await resume.waitFor({ timeout: 16000 })
  const note = goal.locator('.progress-body p[role=status]').first()
  await note.waitFor()
  check(
    'FE8.parent.cold',
    row.id === raw &&
      !row.attached &&
      count() === 2 &&
      !(await button(goal, '刷新').count()) &&
      !(await button(goal, '查看工作计划').count()) &&
      !(await button(goal, '创建目标').count()) &&
      safe(),
    '接入解除后目标分区不可刷新、不可编辑，原目标信息已清除',
  )
  if (!narrow) {
    await activate(button(goal, '关闭任务目标'))
    await resume.waitFor()
    check(
      'FE8.parent.close',
      !(await goal.isVisible()) && !(await plan.count()) && count() === 2 && safe(),
      '桌面关闭已失效的目标分区，未自动恢复',
    )
    return
  }
  const drag = await touchDrag(page)
  await note.scrollIntoViewIfNeeded()
  const cold = await read('plan', () => drag(note, 74, 189))
  await exact(plan, '暂无已保存的阶段记录。').waitFor()
  check(
    'W19-628',
    !cold.thread.attached &&
      !cold.plan &&
      !cold.lastPlan &&
      !cold.proposal &&
      count() === 3 &&
      !(await goal.count()) &&
      !(await plan.locator('.plan-controls').count()) &&
      (await resume.isEnabled()) &&
      (await button(plan, '刷新').isEnabled()) &&
      safe(),
    '目标解除接入后右扫回原会话上层计划。仅重读同代次历史计划，提供刷新和手动恢复，未提交写入',
  )
}
export { run }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, reader.permit))
