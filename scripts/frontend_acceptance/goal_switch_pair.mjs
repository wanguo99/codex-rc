import { goalReads } from './goal_reads.mjs'
import { button, field, check } from './registry_fixture.mjs'
import { scope, task, goalOK, details, dialog, allow, ids, goals } from './task_fixture_pair.mjs'
import { signal } from './plan_fixture.mjs'
await task(async (page, activate) => {
  if (!goalOK) return goals(page, activate)
  const { path, id, target, epoch } = scope
  const plan = await details(page, activate, button(page, '查看计划'), 'plan')
  const panel = dialog(page, '工作计划')
  const view = dialog(page, '任务目标')
  const input = field(view, '目标内容')
  const preview = button(panel, '创建目标')
  const open = button(view, '仅创建目标')
  const retry = '合成阻断'
  const settings = path + '/settings'
  const current = (data) =>
    data.targetId === target &&
    data.threadId === id &&
    data.epoch === epoch &&
    data.thread.id === id &&
    data.thread.attached
  const before = await details(page, activate, preview, 'goal')
  await input.fill(retry)
  const old = plan.thread.modeRevision
  allow(settings, {
    collaborationMode: 'default',
    expectedModeRevision: old,
    expectedProposalRevision: plan.proposal.revision,
  })
  // Hold the unmodified settings response after real service confirmation.
  await page.evaluate((url) => {
    const fetch = window.fetch
    const gate = new Promise((done) => {
      window.releaseMode = done
    })
    window.fetch = async (...args) => {
      const response = await fetch(...args)
      if (response.url === url && args[1]?.method === 'PATCH') {
        window.fetch = fetch
        await response.clone().arrayBuffer()
        await gate
      }
      return response
    }
  }, settings)
  const [accepted] = await Promise.all([page.waitForResponse(settings), activate(open)])
  const prior = goalReads()
  try {
    await signal('goal')
    await page.waitForTimeout(220)
  } finally {
    await page.evaluate(() => {
      window.releaseMode()
      delete window.releaseMode
    })
  }
  const receipt = await accepted.json()
  await view
    .getByRole('alert')
    .filter({ hasText: '已退出 Plan。会话状态或方案已变化，未创建目标。' })
    .waitFor()
  check(
    'W19-282',
    current(plan) &&
      current(before) &&
      before.thread.collaborationMode === 'plan' &&
      accepted.ok() &&
      receipt.action === 'settings' &&
      receipt.operationId === ids[0] &&
      receipt.state === 'confirmed' &&
      receipt.targetId === target &&
      receipt.threadId === id &&
      (await prior.observed(
        (thread, items, env) =>
          env.manageable &&
          thread.collaborationMode === 'default' &&
          thread.goalRevision === before.thread.goalRevision + 1 &&
          items.some(
            (op) => op.operationId === ids[0] && op.action === 'settings' && op.state === 'confirmed',
          ),
      )) &&
      ids.length === 1 &&
      (await input.inputValue()) === retry &&
      (await open.isDisabled()),
    '真实设置回执确认后暂缓向应用交付，合成端更改目标。切换后复核发现新修订，提示已退出 Plan，保留输入且未发目标动作',
  )
})
