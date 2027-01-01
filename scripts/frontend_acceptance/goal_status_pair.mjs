import { task, goals, python, exact, ids, details } from './task_fixture_pair.mjs'
import { button, check } from './registry_fixture.mjs'

await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!python) return
  const { view } = result
  const state = view.locator('.task-status')
  const reload = button(view, '刷新')
  const statuses = [
    ['W19-201', 'blocked', '受阻'],
    ['W19-202', 'complete', '已完成'],
    ['W19-203', 'usageLimited', '用量受限'],
    ['W19-204', 'budgetLimited', '预算受限'],
    ['W19-205', null, '状态未知'],
    ['W19-206', 'future', 'future'],
    ['W19-210', 'active', '已激活'],
  ]
  for (const [index, [id, status, label]] of statuses.entries()) {
    const source = index ? await details(page, activate, reload, 'goal') : null
    const value = (source ? source.goal : result.goal).goal
    const text = '合成目标 ' + (index + 1)
    await exact(view, text).waitFor()
    const ordinary = status !== 'active'
    const expected = ordinary
      ? !(await view.getByRole('button', { name: /恢复目标|暂停目标/ }).count())
      : source.thread.status === 'systemError' && (await exact(view, '正在核对会话执行状态。').isVisible())
    check(
      id,
      expected &&
        (value.status ?? null) === status &&
        value.objective === text &&
        (await state.innerText()) === label &&
        !ids.length,
      ordinary
        ? '当前会话 H088 重现「' + label + '」，原目标未替换为可暂停或可恢复状态'
        : '会话为 systemError，已激活目标仍待核对是否正在执行。没有启动或续发',
    )
  }
})
