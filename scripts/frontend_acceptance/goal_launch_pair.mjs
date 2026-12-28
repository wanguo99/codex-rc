import { button, field, check } from './registry_fixture.mjs'
import { goalOK, task, goals, exact, commitGoal, version, details, ids } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!goalOK) return
  const { view } = result
  const click = (name) => activate(button(view, name))
  async function start(objective) {
    await click('创建目标')
    await field(view, '目标内容').fill(objective)
    const { goal, receipt, control } = await commitGoal(page, activate, button(view, '创建并开始'), {
      change: 'create',
      creationMode: 'start',
      objective,
    })
    await exact(view, objective).waitFor()
    check(
      'W19-255',
      control.modeRevision &&
        control.collaborationMode === 'default' &&
        control.status === 'idle' &&
        !control.activeTurnId &&
        !control.needsAttention &&
        !control.pendingCount &&
        !control.flags.length,
      '开始前的实际控制快照为空闲，无活动轮、待交互和阻塞标记，具备模式修订',
    )
    check(
      'W19-258',
      goal.status === 'active' && goal.objective === objective && !!receipt.goalStart,
      '只提交创建并开始目标请求，确认回执和启动结果分开，后续读回已激活',
    )
    return { goal, receipt }
  }
  async function clear(goal) {
    await click('清除目标')
    const current = await commitGoal(page, activate, button(view, '确认清除目标'), {
      change: 'clear',
      ...version(goal),
    })
    await button(view, '创建目标').waitFor()
    check('FE8.goal.clear', !current.goal, '分支之间明确清除合成目标并核实空值')
  }
  const queued = await start('合成排队目标')
  const stopped = view.getByText(/已停止补发/)
  await stopped.waitFor()
  check(
    'W19-288',
    queued.receipt.goalStart === 'skipped' && ids.length === 1,
    '合成队列非空，服务跳过启动，提示核对对话和目标状态',
  )
  const refreshed = await details(page, activate, button(view, '刷新'), 'goal')
  await exact(view, '已暂停').waitFor()
  const paused = refreshed.goal.goal
  check(
    'W19-290',
    paused.status === 'paused' &&
      paused.revision !== queued.goal.revision &&
      paused.updatedAt > queued.goal.updatedAt &&
      !(await stopped.count()) &&
      ids.length === 1,
    '重读发现目标已暂停、时间与修订均变化，清除上次开工反馈，未再次写入',
  )
  await clear(paused)
  const launched = await start('合成启动目标')
  await view.getByText(/已发送一次启动消息/).waitFor()
  check(
    'W19-287',
    launched.receipt.goalStart === 'sent' && ids.length === 3,
    '服务向合成原生端发送一次启动消息，页面提示在对话核对',
  )
  check(
    'W19-285',
    launched.receipt.action === 'goal' && launched.receipt.operationId === ids.at(-1) && ids.length === 3,
    '浏览器只发一次目标操作，隔离服务端等待两秒并核实队列、会话和目标后发出唯一合成启动',
  )
  await clear(launched.goal)
  const reported = await start('合成已开工目标')
  await view.getByText(/已收到新一轮启动事件/).waitFor()
  check(
    'W19-286',
    reported.receipt.goalStart === 'observed' && ids.length === 5,
    '目标写入期间新轮已启动并结束，服务报告已观察到，无启动重放',
  )
})
