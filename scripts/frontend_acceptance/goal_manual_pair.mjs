import { goalReads } from './goal_reads.mjs'
import { button, field, check, narrow } from './registry_fixture.mjs'
import {
  allow,
  goals,
  python,
  exact,
  dialog,
  version,
  scope,
  commitGoal,
  ids,
  task,
} from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!python) return
  const { view, goal } = result
  const { path, id, target, epoch } = scope
  const click = (name) => activate(button(view, name))
  const input = field(view, '目标内容')
  const message = exact(page.locator('.transcript'), 'alpha paired message')
  await click('创建目标')
  await input.fill('  合成暂停目标  ')
  const created = await commitGoal(page, activate, button(view, '仅创建目标'), {
    change: 'create',
    creationMode: 'paused',
    objective: '合成暂停目标',
  })
  await exact(view, '已暂停').waitFor()
  check(
    'W19-257',
    goal.goal === null &&
      goal.creationModes &&
      created.goal.status === 'paused' &&
      created.goal.objective === '合成暂停目标' &&
      !created.receipt.goalStart &&
      ids.length === 1 &&
      (await button(view, '恢复目标').isEnabled()),
    '仅创建明确携带 paused，真实回执后读到修整正文、暂停状态与恢复入口，未启动任务',
  )
  let current = created.goal
  async function replace(key, objective) {
    const old = current
    const start = ids.length
    await click('重新制定目标')
    await input.fill('  ' + objective + '  ')
    const confirm = button(view, '确认替换目标')
    await confirm.focus()
    const endpoint = path + '/goal'
    const before = goalReads()
    allow(endpoint, before.beforeWrite({ change: 'edit', replaceIfIdle: true, objective, ...version(old) }))
    const [written, refreshed] = await Promise.all([
      page.waitForResponse(endpoint),
      page.waitForResponse(path + '/details?section=goal'),
      confirm.press(key),
    ])
    const receipt = await written.json()
    const details = await refreshed.json()
    current = details.goal.goal
    await exact(view, objective).waitFor()
    return (
      (await before.observed(
        (thread, items, env) =>
          env.manageable &&
          thread.status === 'idle' &&
          !thread.activeTurnId &&
          items.every((op) => op.state === 'confirmed'),
      )) &&
      written.ok() &&
      refreshed.ok() &&
      receipt.state === 'confirmed' &&
      receipt.action === 'goal' &&
      receipt.targetId === target &&
      receipt.threadId === id &&
      !receipt.goalStart &&
      receipt.operationId === ids.at(-1) &&
      ids.length === start + 1 &&
      details.epoch === epoch &&
      details.targetId === target &&
      details.threadId === id &&
      current.status === 'active' &&
      current.revision !== old.revision &&
      current.updatedAt > old.updatedAt &&
      current.objective === objective &&
      !(await input.count())
    )
  }
  if (!narrow) {
    await click('恢复目标')
    current = (
      await commitGoal(page, activate, button(view, '确认恢复目标'), {
        change: 'resume',
        ...version(current),
      })
    ).goal
    await exact(view, '已激活').waitFor()
    check(
      'W19-697',
      await replace('Enter', '合成回车重拟'),
      '桌面在确认按钮按 Enter，以旧目标时间和修订、空闲替换标志及修整正文提交一次，回读新版，无开工消息',
    )
    check(
      'W19-698',
      await replace('Space', '合成空格重拟'),
      '桌面在确认按钮按 Space，以上一回执的新修订单次空闲替换，返回更新后的目标，未携带创建模式或启动消息',
    )
  }
  await click('清除目标')
  const cleared = await commitGoal(page, activate, button(view, '确认清除目标'), {
    change: 'clear',
    ...version(current),
  })
  await button(view, '创建目标').waitFor()
  check(
    'W19-263',
    cleared.goal === null &&
      !cleared.receipt.goalStart &&
      ids.length === (narrow ? 2 : 5) &&
      (await message.count()) === 1 &&
      !(await exact(view, current.objective).count()),
    '按当前修订 clear 后重新读取空目标，原会话消息仍在，合成端只收到一次目标清除',
  )
  const [plan] = await Promise.all([
    page.waitForResponse(path + '/details?section=plan'),
    click('查看工作计划'),
  ])
  const data = await plan.json()
  const panel = dialog(page, '工作计划')
  await button(panel, '创建或执行').waitFor()
  check(
    'W19-173',
    plan.ok() &&
      plan.request().method() === 'GET' &&
      data.threadId === id &&
      data.targetId === target &&
      data.epoch === epoch &&
      !(await view.count()) &&
      (await panel.isVisible()),
    '从任务目标显式回到上一层工作计划，按原目标、会话和连接代次重新读取计划',
  )
})
