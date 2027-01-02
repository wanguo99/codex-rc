import { goalReads } from './goal_reads.mjs'
import { button, field, check } from './registry_fixture.mjs'
import { scope, task, python, details, dialog, exact, allow, ids, goals } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  if (!python) return goals(page, activate)
  const { path, id, target, epoch } = scope
  const plan = await details(page, activate, button(page, '查看计划'), 'plan')
  const panel = dialog(page, '工作计划')
  const view = dialog(page, '任务目标')
  const body = panel.locator('.progress-body')
  const preview = button(panel, '创建目标')
  const input = field(view, '目标内容')
  const open = button(view, '仅创建目标')
  const step = path + '/details?section='
  const proposal = plan.proposal
  const original = plan.thread.modeRevision
  const edited = '合成重试目标'
  const draft = '合成已放弃预览'
  const current = (data) =>
    data.targetId === target && data.epoch === epoch && data.threadId === id && data.thread.id === id
  await preview.waitFor()
  await exact(panel, '合成方案步骤').first().waitFor()
  const position = await body.evaluate((el) => {
    el.scrollTop = 6
    return el.scrollTop
  })
  const initial = await details(page, activate, preview, 'goal')
  await input.fill(draft)
  const [read] = await Promise.all([
    page.waitForResponse(step + 'plan'),
    activate(button(view, '返回工作计划')),
  ])
  const returned = await read.json()
  await preview.waitFor()
  const after = await body.evaluate((el) => el.scrollTop)
  const [again] = await Promise.all([page.waitForResponse(step + 'goal'), activate(preview)])
  const reopened = await again.json()
  await open.waitFor()
  check(
    'W19-174',
    !initial.goal.goal &&
      read.ok() &&
      current(returned) &&
      returned.proposal.revision === proposal.revision &&
      position > 0 &&
      after === position &&
      again.ok() &&
      current(reopened) &&
      !reopened.goal.goal &&
      (await input.inputValue()) === proposal.text &&
      !ids.length,
    '主动返回原方案时丢弃本次编辑，按原作用域重读计划并恢复非零滚动位置，再开预览只见原方案且没有派发',
  )
  await input.fill(edited)
  const settings = path + '/settings'
  const goal = path + '/goal'
  allow(settings, {
    collaborationMode: 'default',
    expectedModeRevision: original,
    expectedProposalRevision: proposal.revision,
  })
  let mode
  allow(goal, (fields) => {
    mode = fields.expectedModeRevision
    return {
      change: 'create',
      creationMode: 'paused',
      objective: edited,
      expectedModeRevision: /^[a-f0-9]{32}$/.test(mode) ? mode : null,
      expectedSwitchRevision: original,
      expectedProposalRevision: proposal.revision,
    }
  })
  const [change, written, refresh] = await Promise.all([
    page.waitForResponse(settings),
    page.waitForResponse(goal),
    page.waitForResponse(step + 'goal'),
    activate(open),
  ])
  const switched = await change.json()
  const rejected = await written.json()
  const reread = await refresh.json()
  const receipt = (r, n, action, state) =>
    r.targetId === target &&
    r.threadId === id &&
    r.operationId === ids[n] &&
    r.action === action &&
    r.state === state
  const warning = view.getByRole('alert').filter({ hasText: '已退出 Plan，目标创建失败，已保留草稿' })
  await warning.waitFor()
  check(
    'W19-302',
    change.ok() &&
      receipt(switched, 0, 'settings', 'confirmed') &&
      written.ok() &&
      receipt(rejected, 1, 'goal', 'rejected') &&
      refresh.ok() &&
      current(reread) &&
      !reread.goal.goal &&
      mode !== original &&
      reread.thread.modeRevision === mode &&
      reread.thread.collaborationMode === 'default' &&
      ids.length === 2 &&
      (await input.inputValue()) === edited &&
      (await open.isEnabled()),
    '退出 Plan 已真实确认，原生瞬时已有目标令创建回执拒绝，复核空目标后仍保留修改和已退出说明',
  )
  const prior = goalReads()
  allow(
    goal,
    prior.beforeWrite({
      change: 'create',
      creationMode: 'paused',
      objective: edited,
      expectedModeRevision: mode,
      expectedProposalRevision: proposal.revision,
    }),
  )
  const [retry, latest] = await Promise.all([
    page.waitForResponse(goal),
    page.waitForResponse(step + 'goal'),
    activate(open),
  ])
  const confirmed = await retry.json()
  const accepted = await latest.json()
  await exact(view, edited).first().waitFor()
  check(
    'W19-303',
    (await prior.observed(
      (thread, items, env) =>
        env.manageable &&
        thread.modeRevision === mode &&
        thread.collaborationMode === 'default' &&
        thread.proposalRevision === proposal.revision &&
        items.some((op) => receipt(op, 1, 'goal', 'rejected')),
    )) &&
      retry.ok() &&
      receipt(confirmed, 2, 'goal', 'confirmed') &&
      !confirmed.goalStart &&
      latest.ok() &&
      current(accepted) &&
      accepted.goal.goal.status === 'paused' &&
      accepted.goal.goal.objective === edited &&
      ids.length === 3 &&
      ids[1] !== ids[2] &&
      !(await warning.count()) &&
      !(await input.count()),
    '用户再次确认，沿用已核验默认模式和原方案修订，以新操作号提交保留正文，未再退出 Plan 或重复创建',
  )
})
