import { button, field, check, api } from './registry_fixture.mjs'
import { scope, python, task, goals, exact, ids } from './task_fixture_pair.mjs'
import { signal } from './plan_fixture.mjs'

await task(async (page, activate) => {
  const { path, base, id, target, epoch } = scope
  const detail = path + '/details?section=goal'
  const control = path + '/control'
  const recent = base + '/operations?threadId=' + encodeURIComponent(id)
  let reads = 0
  page.on('request', (q) => {
    if (q.url() === detail) reads++
  })
  const result = await goals(page, activate)
  if (!python) return
  const { view, goal } = result
  const input = field(view, '目标内容')
  const alert = view.getByRole('alert')
  const select = (label) => activate(button(view, label))
  const replace = button(view, '确认替换目标')
  const draft = '合成重拟不提交'
  const ready = view.getByText(/目标已变化，请保留需要的内容/)
  async function preflight(step, label) {
    let held = false,
      chosen
    await page.route(
      control,
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback()
        chosen = route.request()
        if (step !== 'changed') {
          await signal(step)
          await page.waitForTimeout(150)
        }
        const response = await route.fetch({ maxRedirects: 0 })
        if (step === 'changed') {
          await signal(step)
          await ready.waitFor()
          held = await input.isDisabled()
        }
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    const [a, b, c] = await Promise.all([
      page.waitForResponse((r) => r.request() === chosen),
      page.waitForResponse(recent),
      page.waitForResponse(api + 'targets'),
      select(label),
    ])
    const state = await a.json(),
      journal = await b.json(),
      env = await c.json()
    if (
      [a, b, c].some((r) => !r.ok() || r.request().method() !== 'GET') ||
      state.targetId !== target ||
      state.epoch !== epoch ||
      state.thread.id !== id ||
      !state.thread.attached ||
      journal.items.length ||
      !env.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')
    )
      throw Error('invalid preflight reads')
    return { thread: state.thread, held }
  }
  await select('恢复目标')
  const changed = await preflight('plan', '确认恢复目标')
  await alert.filter({ hasText: '请先退出 Plan 模式' }).waitFor()
  check(
    'W19-256',
    goal.goal.status === 'paused' &&
      changed.thread.collaborationMode === 'plan' &&
      reads === 1 &&
      !ids.length &&
      (await button(view, '取消').isEnabled()),
    '确认恢复后原生同一会话切至 Plan，控制预检报告新模式，要求先退出，未派发恢复',
  )
  await select('取消')
  const [resumed] = await Promise.all([page.waitForResponse(detail), signal('resume')])
  const active = await resumed.json()
  await exact(view, '合成已恢复').waitFor()
  await select('重新制定目标')
  await input.fill(draft)
  const busy = await preflight('busy', '确认替换目标')
  await alert.filter({ hasText: '未替换目标' }).waitFor()
  check(
    'W19-575',
    resumed.ok() &&
      active.thread.status === 'idle' &&
      active.goal.goal.status === 'active' &&
      busy.thread.status === 'active' &&
      busy.thread.activeTurnId === 'synthetic-preflight' &&
      (await replace.isDisabled()) &&
      (await input.inputValue()) === draft &&
      reads === 2 &&
      !ids.length,
    '确认空闲替换后合成端开始新一轮，实时控制、操作与设备均重新读取，保留草稿并取消替换',
  )
  await signal('idle')
  await replace.and(view.locator(':enabled')).waitFor()
  await page.waitForTimeout(320)
  const prior = await preflight('changed', '确认替换目标')
  await alert.filter({ hasText: '未替换目标' }).waitFor()
  const safe =
    prior.held &&
    prior.thread.status === 'idle' &&
    !prior.thread.activeTurnId &&
    prior.thread.goalRevision === active.thread.goalRevision &&
    (await input.inputValue()) === draft &&
    (await input.isEnabled()) &&
    (await replace.isDisabled()) &&
    reads === 2 &&
    !ids.length
  const [current] = await Promise.all([page.waitForResponse(detail), select('取消')])
  const latest = await current.json()
  await exact(view, '合成已变化').waitFor()
  check(
    'W19-576',
    safe &&
      current.ok() &&
      latest.thread.goalRevision === prior.thread.goalRevision + 1 &&
      latest.goal.goal.updatedAt === 102 &&
      reads === 3 &&
      !ids.length,
    '真实空闲控制已返回但暂缓交付，其间原生目标修订到达，旧稿保留且未派发，取消编辑后才重读新修订',
  )
})
