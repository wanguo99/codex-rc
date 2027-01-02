import { button, field, check, escapeURL } from './registry_fixture.mjs'
import {
  scope,
  task,
  python,
  details,
  dialog,
  exact,
  allow,
  ids,
  goals,
  reads,
} from './task_fixture_pair.mjs'
import { goalReads } from './goal_reads.mjs'
import { signal } from './plan_fixture.mjs'
const early = process.env.RC_TASK_SCENARIO === 'early'

await task(async (page, activate) => {
  if (!python) return goals(page, activate)
  const { path, base, id, target, epoch } = scope
  const current = (d) =>
    d.targetId === target && d.epoch === epoch && d.threadId === id && d.thread.id === id && d.thread.attached
  const goal = path + '/details?section=goal'
  const settings = path + '/settings'
  const active = base + '/active-threads'
  const history = base + '/threads?'
  const plan = await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const panel = dialog(page, '工作计划')
  const view = dialog(page, '任务目标')
  const preview = button(panel, '创建目标')
  const editor = field(view, '目标内容')
  const saved = exact(view, '之前编辑的目标草稿')
  const submit = button(view, '仅创建目标')
  const reload = button(view, '刷新')
  const alert = view.getByRole('alert').filter({ hasText: '已退出 Plan。会话状态或方案已变化，未创建目标。' })
  const previous = '合成接入前预览'
  const draft = '合成重接后编辑'
  const count = () => reads.filter((r) => r.url() === goal).length
  await details(page, activate, preview, 'goal')
  await editor.fill(previous)
  const seen = Promise.withResolvers()
  await page.route(
    new RegExp('^' + escapeURL(history)),
    async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      await signal('drop-preview')
      await page.waitForTimeout(450)
      const response = await route.fetch({ maxRedirects: 0 })
      const d = await response.json()
      seen.resolve(
        response.ok() &&
          d.targetId === target &&
          d.epoch === epoch &&
          d.threads.some((t) => t.id === id && !t.attached),
      )
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  const dropped = await Promise.race([seen.promise, page.waitForTimeout(34000).then(() => false)])
  await button(page, '恢复会话').waitFor({ timeout: 18000 })
  await editor.waitFor({ state: 'detached' })
  await reload.waitFor({ state: 'detached' })
  check(
    'FE8.reentry.cold',
    dropped && (await view.isVisible()) && !(await saved.count()) && !ids.length && count() === 1,
    '同一合成会话真实转入历史，旧预览已清理，未发目标动作',
  )
  const [live] = await Promise.all([
    page.waitForResponse(goal, { timeout: 18000 }),
    signal('restore-preview'),
  ])
  const attached = await live.json()
  await button(view, '查看工作计划').waitFor()
  const observed = reads.length
  const release = Promise.withResolvers()
  const catalog = (u) => u.href === active || u.href.startsWith(history)
  if (early) {
    // Only delay future catalogs. No response body, control or write is replaced.
    await page.route(catalog, async (route) => {
      await release.promise
      await route.fallback()
    })
  } else {
    await page.waitForResponse(
      async (r) => {
        if (!r.ok() || !catalog(new URL(r.url()))) return false
        const data = await r.json()
        return (
          data.targetId === target &&
          data.epoch === epoch &&
          data.threads.some((t) => t.id === id && t.attached)
        )
      },
      { timeout: 35000 },
    )
  }
  try {
    const [r] = await Promise.all([
      page.waitForResponse(path + '/details?section=plan'),
      activate(button(view, '查看工作计划')),
    ])
    const reopened = await r.json()
    const [response] = await Promise.all([page.waitForResponse(goal), activate(preview)])
    const before = await response.json()
    await submit.waitFor()
    const rechecked = reads.slice(observed).some((r) => catalog(new URL(r.url())))
    check(
      'FE8.reentry.ready',
      live.ok() &&
        current(attached) &&
        !attached.goal.goal &&
        r.ok() &&
        current(reopened) &&
        reopened.proposal.revision === plan.proposal.revision &&
        response.ok() &&
        current(before) &&
        !before.goal.goal &&
        before.thread.collaborationMode === 'plan' &&
        (await editor.inputValue()) === plan.proposal.text &&
        rechecked !== early &&
        count() === 3 &&
        !ids.length,
      early
        ? 'H088 已确认同一会话重新接入，目录尚保留先前的历史记录，重开只带入原方案'
        : '同一会话的接入控制和目录均已更新，重开只带入原方案',
    )
    await editor.fill(draft)
    allow(settings, {
      collaborationMode: 'default',
      expectedModeRevision: before.thread.modeRevision,
      expectedProposalRevision: reopened.proposal.revision,
    })
    await page.evaluate((url) => {
      const fetch = window.fetch
      const gate = new Promise((resolve) => {
        window.releaseSettings = resolve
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
    const [accepted] = await Promise.all([page.waitForResponse(settings), activate(submit)])
    const prior = goalReads()
    try {
      await signal('goal')
      await page.waitForTimeout(220)
    } finally {
      await page.evaluate(() => {
        window.releaseSettings()
        delete window.releaseSettings
      })
    }
    const receipt = await accepted.json()
    await alert.waitFor()
    check(
      'FE8.reentry.switch',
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
        ids.length === 1,
      '设置回执确认后暂缓向应用交付，原生端增加一个目标。控制复查仍为已接入，明确停止目标写入',
    )
    await page.waitForTimeout(730)
    check(
      'W19-282.reentry',
      count() === 3 &&
        (await alert.isVisible()) &&
        (await editor.count()) === 1 &&
        (await editor.inputValue()) === draft &&
        (await submit.isDisabled()) &&
        ids.length === 1,
      '未再次断开，核对模式时不能把旧历史目录视为新失联，保留重接后的编辑和冲突提示，无自动刷新或写入',
    )
    const [refresh] = await Promise.all([page.waitForResponse(goal), activate(reload)])
    const data = await refresh.json()
    await saved.waitFor()
    await activate(saved)
    check(
      'FE8.reentry.conflict',
      refresh.ok() &&
        current(data) &&
        data.goal.goal.objective === '合成新目标' &&
        (await view.locator('details[open] .task-text').textContent()) === draft &&
        !(await editor.count()) &&
        count() === 4 &&
        ids.length === 1,
      '主动刷新后按新目标显示并保留只读冲突稿，不重复退出或替换目标',
    )
  } finally {
    release.resolve()
  }
})
