import { button, field, check } from './registry_fixture.mjs'
import { scope, task, goals, python, exact, allow, commitGoal, ids } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!python) return
  const { view } = result
  const { path, base, id, target, epoch } = scope
  const endpoint = path + '/goal'
  const detail = path + '/details?section=goal'
  const input = field(view, '目标内容')
  const invalid = 'Read the Codex goal objective file at synthetic-reference before continuing.'
  const objective = '合成开工回执'
  let lookup = 0
  page.on('request', (q) => {
    if (q.url().startsWith(base + '/operations/')) lookup++
  })
  await activate(button(view, '创建目标'))
  await input.fill(invalid)
  allow(endpoint, { change: 'create', creationMode: 'paused', objective: invalid })
  const [rejected] = await Promise.all([page.waitForResponse(endpoint), activate(button(view, '仅创建目标'))])
  const error = await rejected.json()
  await view.getByRole('alert').filter({ hasText: error.detail }).waitFor()
  check(
    'W19-292',
    rejected.status() === 422 &&
      error.code === 'INVALID_REQUEST' &&
      error.phase === 'before_dispatch' &&
      error.nextAction === 'correct' &&
      (await input.isEnabled()) &&
      (await input.inputValue()) === invalid &&
      !(await button(view, '核对结果').count()) &&
      ids.length === 1 &&
      !lookup,
    '提交仅含合成占位值的保留引用格式，Python 明确派发前拒绝，展示实际校验错误，保留可编辑输入，未查不存在的回执',
  )
  await input.fill(objective)
  const resultText = view.getByText('启动消息结果待核对，请先查看操作记录，避免重复发送。', { exact: true })
  const { goal, receipt } = await commitGoal(page, activate, button(view, '创建并开始'), {
    change: 'create',
    creationMode: 'start',
    objective,
  })
  await resultText.waitFor()
  await exact(view, objective).waitFor()
  const [reload] = await Promise.all([page.waitForResponse(detail), activate(button(view, '刷新'))])
  const latest = await reload.json()
  await resultText.waitFor()
  check(
    'W19-289',
    receipt.goalStart === 'unknown' &&
      goal.status === 'active' &&
      reload.ok() &&
      latest.epoch === epoch &&
      latest.threadId === id &&
      latest.targetId === target &&
      latest.goal.goal.revision === goal.revision &&
      ids.length === 2 &&
      ids[0] !== ids[1] &&
      !(await button(view, '重新制定目标').count()),
    '用户改写为合成正文后真实目标确认，虚拟原生端省略启动结果，服务返回 unknown。提示核对操作，刷新同版目标后仍不重发或开放空闲替换',
  )
})
