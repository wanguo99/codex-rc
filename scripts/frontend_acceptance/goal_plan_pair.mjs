import { button, field, check } from './registry_fixture.mjs'
import { goalOK, task, dialog, exact, scope, details, allow, ids, reads } from './task_fixture_pair.mjs'
const scenario = process.env.RC_TASK_SCENARIO
const switched = scenario !== 'default'
const creationMode = scenario === 'legacy' ? undefined : scenario === 'start' ? 'start' : 'paused'
const objective = '合成方案验收目标'
const draft = '合成草稿'
await task(async (page, activate) => {
  const { path, id, target, epoch } = scope
  const input = field(page, '会话消息输入')
  await input.fill(draft)
  const open = goalOK ? button(page, '查看计划') : button(page.locator('.chat-header'), '工作计划')
  const plan = await details(page, activate, open, 'plan')
  const panel = dialog(page, '工作计划')
  if (!goalOK) {
    await exact(panel, '还没有方案').waitFor()
    check(
      'FE8.Rust.proposal',
      !plan.proposal && !plan.proposalPending && !ids.length && !(await button(panel, '创建目标').count()),
      'Rust H088 未返回提案，保持无方案且不能按方案开工',
    )
    return
  }
  const preview = button(panel, '创建目标')
  await preview.waitFor()
  const proposal = plan.proposal
  const original = plan.thread.modeRevision
  check(
    'W19-007',
    proposal?.text === objective &&
      !!original &&
      proposal.revision === plan.thread.proposalRevision &&
      plan.thread.status === 'idle' &&
      plan.thread.attached &&
      (await open.getAttribute('aria-expanded')) !== 'false',
    '已接入空闲会话有已核对的提案，输入区查看计划打开工作计划并可预览目标',
  )
  if (!creationMode) {
    await page.route(
      path + '/details?section=goal',
      async (route) => {
        const response = await route.fetch()
        const data = await response.json()
        delete data.goal.creationModes
        await route.fulfill({ response, json: data })
      },
      { times: 1 },
    )
  }
  const initial = await details(page, activate, preview, 'goal')
  const view = dialog(page, '任务目标')
  const label =
    creationMode === undefined
      ? '按计划创建目标并开始'
      : creationMode === 'paused'
        ? '仅创建目标'
        : '创建并开始'
  const confirm = button(view, label)
  await confirm.waitFor()
  check(
    'FE8.preview.' + scenario,
    initial.goal.goal === null &&
      initial.goal.creationModes === (creationMode ? true : undefined) &&
      (await field(view, '目标内容').inputValue()) === objective &&
      (await confirm.isEnabled()) &&
      !ids.length,
    '新建前只读核对空目标和方案草稿，模式、操作与聊天输入尚未变更',
  )
  const settings = path + '/settings'
  const goal = path + '/goal'
  if (switched)
    allow(settings, {
      collaborationMode: 'default',
      expectedModeRevision: original,
      expectedProposalRevision: proposal.revision,
    })
  let expectedMode, beforeWrite
  allow(goal, (fields) => {
    beforeWrite = reads.length
    expectedMode = fields.expectedModeRevision
    return {
      change: 'create',
      objective,
      ...(creationMode ? { creationMode } : {}),
      expectedProposalRevision: proposal.revision,
      expectedModeRevision: /^[a-f0-9]{32}$/.test(expectedMode) ? expectedMode : null,
      ...(switched ? { expectedSwitchRevision: original } : {}),
    }
  })
  const offset = reads.length
  const [response, setting, updated] = await Promise.all([
    page.waitForResponse(goal),
    switched ? page.waitForResponse(settings) : null,
    page.waitForResponse(path + '/details?section=goal'),
    activate(confirm),
  ])
  const receipt = await response.json()
  const current = await updated.json()
  const checked = await Promise.all(
    reads
      .slice(offset, beforeWrite)
      .filter((r) => r.url() === path + '/control')
      .map((r) => r.json().catch(() => null)),
  )
  const fresh = checked.find((c) => c?.thread.modeRevision === expectedMode)
  if (switched) {
    const prior = await setting.json()
    check(
      'W19-280',
      setting.ok() &&
        prior.state === 'confirmed' &&
        prior.action === 'settings' &&
        prior.operationId === ids[0] &&
        prior.threadId === id &&
        prior.targetId === target &&
        original !== expectedMode &&
        fresh?.thread.collaborationMode === 'default',
      '只提交带旧模式和方案修订的设置，收到确认后核对默认模式的新修订',
    )
  } else {
    check(
      'W19-281',
      ids.length === 1 && expectedMode === original && fresh?.thread.collaborationMode === 'default',
      '原为默认模式，直接刷新控制并复用原模式修订，未提交设置或携带切换前修订',
    )
  }
  check(
    'W19-283',
    response.ok() &&
      receipt.state === 'confirmed' &&
      receipt.action === 'goal' &&
      receipt.targetId === target &&
      receipt.threadId === id &&
      receipt.operationId === ids.at(-1) &&
      fresh.epoch === epoch &&
      fresh.targetId === target &&
      fresh.thread.id === id &&
      fresh.thread.proposalRevision === proposal.revision &&
      ids.length === (switched ? 2 : 1),
    '方案、模式、目标和会话与控制回读一致，目标请求使用独立操作号',
  )
  const result = current.goal.goal
  await view.locator('.task-card > .task-text').filter({ hasText: objective }).waitFor()
  const intact = (await input.inputValue()) === draft
  check(
    creationMode === 'start' ? 'W19-277' : creationMode === 'paused' ? 'W19-276' : 'W19-278',
    intact &&
      updated.ok() &&
      current.targetId === target &&
      current.threadId === id &&
      current.epoch === epoch &&
      current.adoptedProposal?.revision === proposal.revision &&
      result.objective === objective &&
      result.status === (creationMode === 'paused' ? 'paused' : 'active') &&
      (creationMode === 'start' ? receipt.goalStart === 'observed' : !receipt.goalStart),
    creationMode === 'start'
      ? '明确选择创建并开始，合成端已观察到开工，浏览器未发启动消息'
      : creationMode === 'paused'
        ? '仅创建保存为暂停目标，保留聊天草稿且未启动'
        : '只在目标预览回包省去创建能力，单按钮请求未带 creationMode，保留聊天草稿且未补发',
  )
})
