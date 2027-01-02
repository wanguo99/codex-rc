import { button, field, check, escapeURL } from './registry_fixture.mjs'
import { scope, task, python, details, dialog, exact, ids, goals, reads } from './task_fixture_pair.mjs'
import { signal } from './plan_fixture.mjs'
await task(async (page, activate) => {
  if (!python) return goals(page, activate)
  const { path, base, id, target, epoch } = scope
  const plan = await details(page, activate, button(page, '查看计划'), 'plan')
  const panel = dialog(page, '工作计划')
  const view = dialog(page, '任务目标')
  const input = field(view, '目标内容')
  const preview = button(panel, '创建目标')
  const open = button(view, '仅创建目标')
  const saved = exact(view, '之前编辑的目标草稿')
  const draft = '合成未确认预览'
  const retry = '合成已冲突草稿'
  const goal = path + '/details?section=goal'
  const current = (data) =>
    data.targetId === target &&
    data.threadId === id &&
    data.epoch === epoch &&
    data.thread.id === id &&
    data.thread.attached
  const noDraft = async () =>
    !(await input.count()) &&
    !(await saved.count()) &&
    !(await open.count()) &&
    !(await view
      .locator('.task-text')
      .filter({ hasText: /合成未确认预览|合成已冲突草稿/ })
      .count())
  async function detach(step) {
    const requests = () => reads.filter((r) => r.url() === goal).length
    const before = requests()
    const note = view.locator('.progress-body p[role=status]').first()
    // Unload during the next ordinary catalog read. This keeps the
    // authorized saved row in the same refresh as the lost subscription.
    const seen = Promise.withResolvers()
    await page.route(
      new RegExp('^' + escapeURL(base + '/threads?')),
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback()
        await signal('drop-' + step)
        await page.waitForTimeout(450)
        const response = await route.fetch({ maxRedirects: 0 })
        const row = (await response.json()).threads.find((t) => t.id === id)
        seen.resolve(response.ok() && row?.attached === false)
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    const cold = await Promise.race([seen.promise, page.waitForTimeout(34000).then(() => false)])
    await button(page, '恢复会话').waitFor({ timeout: 18000 })
    await input.waitFor({ state: 'detached' })
    await button(view, '刷新').waitFor({ state: 'detached' })
    await saved.waitFor({ state: 'detached' })
    await note.waitFor()
    const cleared =
      cold && (await noDraft()) && !(await button(view, '刷新').count()) && requests() === before
    const [fresh] = await Promise.all([
      page.waitForResponse(goal, { timeout: 18000 }),
      signal('restore-' + step),
    ])
    const after = await fresh.json()
    await button(view, '查看工作计划').waitFor()
    return {
      valid: cleared && fresh.ok() && current(after) && requests() === before + 1 && (await noDraft()),
      snapshot: after.goal.goal,
    }
  }
  const first = await details(page, activate, preview, 'goal')
  await input.fill(draft)
  const pending = (await input.inputValue()) === draft
  const empty = await detach('preview')
  check(
    'W19-478',
    pending &&
      current(first) &&
      !first.goal.goal &&
      empty.valid &&
      !empty.snapshot &&
      !ids.length &&
      !(await button(view, '返回工作计划').count()),
    '原生卸载中断方案预览，未恢复前清退输入且无额外目标读写。对端重新载入同会话后只重读一次目标，无旧预览',
  )
  const [planReply] = await Promise.all([
    page.waitForResponse(path + '/details?section=plan'),
    activate(button(view, '查看工作计划')),
  ])
  const active = await planReply.json()
  const [second] = await Promise.all([page.waitForResponse(goal), activate(preview)])
  const before = await second.json()
  await input.fill(retry)
  await signal('goal')
  await open.and(view.locator(':disabled')).waitFor()
  const stale = exact(view, '目标已变化，已保留草稿。请刷新核对。')
  await stale.waitFor()
  check(
    'W19-269',
    (await input.inputValue()) === retry &&
      (await open.isDisabled()) &&
      (await button(view, '创建并开始').isDisabled()) &&
      !ids.length,
    '原生目标修订先到，预览仍保留编辑，创建和创建并开始均被阻止并提示刷新',
  )
  const [refreshed] = await Promise.all([page.waitForResponse(goal), activate(button(view, '刷新'))])
  const conflict = await refreshed.json()
  await saved.waitFor()
  await activate(saved)
  const retained = (await view.locator('details[open] .task-text').textContent()) === retry
  const returned = await detach('conflict')
  await exact(view, '合成接入后目标').waitFor()
  check(
    'W19-482',
    planReply.ok() &&
      current(active) &&
      plan.proposal.revision === active.proposal.revision &&
      second.ok() &&
      current(before) &&
      !before.goal.goal &&
      retained &&
      refreshed.ok() &&
      current(conflict) &&
      conflict.goal.goal.objective === '合成冲突目标' &&
      returned.valid &&
      returned.snapshot.objective === '合成接入后目标' &&
      returned.snapshot.updatedAt === 103 &&
      !ids.length,
    '真实读取提示已有目标并能查看冲突草稿。第二次原生卸载与载入后仅展示当前目标，不再列出旧稿，也没重发操作',
  )
})
