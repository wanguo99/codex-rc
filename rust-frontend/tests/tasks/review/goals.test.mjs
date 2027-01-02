import assert from 'node:assert/strict'
import { test } from 'node:test'
import { panel } from '../panel.mjs'
import { button, proposal } from './workspace.mjs'

const editor = (page) => page.getByRole('textbox', { name: '目标内容', exact: true })
const changes = (page) => page.evaluate(() => task.writes)
const goal = { objective: '临时目标', revision: 'a1', updatedAt: 2, status: 'active' }
const edited = '保留这份未提交的修订'
const fresh = (page, goal) =>
  page.evaluate((goal) => task.resolve(task.reads.length - 1, { hasGoals: true, goal }), goal)

async function preview(t, creationModes = true) {
  const page = await panel(t)
  await page.evaluate(async (proposal) => {
    const { ref, createApp, h } = window.Vue
    const { usePlanMode } = await import('/src/application/commands/usePlanMode.ts')
    await task.update({
      collaborationMode: 'plan',
      modeRevision: 'mode-a',
      proposalRevision: proposal.revision,
      goalRevision: 1,
    })
    const selected = ref(task.props.scope)
    const control = ref({ thread: JSON.parse(JSON.stringify(task.props.thread)), targetRevision: 1 })
    const commands = {
      control,
      canSettings: ref(true),
      error: ref(''),
      async submit(body) {
        task.writes.push(body)
        control.value = {
          ...control.value,
          thread: { ...control.value.thread, collaborationMode: 'default', modeRevision: 'mode-b' },
        }
        return true
      },
      async refresh() {
        return control.value
      },
      async changeGoal(scope, body, onId) {
        task.writes.push(body)
        onId('goal')
        return { id: 'goal', action: 'goal', state: 'unknown' }
      },
    }
    const app = createApp({
      setup() {
        const plan = usePlanMode(commands, selected, () => true)
        task.props.startPlan = plan.startPlan
        return () => h('div')
      },
    })
    app.mount(document.createElement('div'))
    task.props.reviewGoal = () => {}
    await task.resolve(task.reads.length - 1, { proposal })
  }, proposal)
  await button(page, '创建目标').click()
  await page.evaluate(
    (creationModes) => task.resolve(task.reads.length - 1, { hasGoals: true, creationModes }),
    creationModes,
  )
  await editor(page).fill(edited)
  return page
}

test('W19-201/202/203/204/205/206/210 status fallback and unverified execution survive a sequence of refreshes', async (t) => {
  const page = await panel(t, { section: 'goal' })
  for (const [status, text] of [
    ['blocked', '受阻'],
    ['complete', '已完成'],
    ['usageLimited', '用量受限'],
    ['budgetLimited', '预算受限'],
    [null, '状态未知'],
    ['future', 'future'],
    ['active', '已激活'],
  ]) {
    if (status !== 'blocked') await button(page, '刷新').click()
    await fresh(page, { ...goal, status })
    assert.equal(await page.locator('.task-card .task-status').innerText(), text)
    assert.equal(await button(page, '暂停目标').count(), Number(status === 'active'))
    assert.equal(await button(page, '恢复目标').count(), 0)
  }
  await page.evaluate(() => task.update({ status: 'systemError' }))
  assert.equal(await page.locator('.task-card [role=status]').innerText(), '正在核对会话执行状态。')
  assert.deepEqual(await changes(page), [])
})

test('W19-240/241/242/243/244 implicit submit and launch restrictions never disable the explicit paused alternative', async (t) => {
  const page = await panel(t, { section: 'goal' })
  await page.evaluate(async () => {
    await task.update({ collaborationMode: 'default', modeRevision: 'mode-a' })
    task.props.adapter.readCommandControl = async () => task.writes.push('control')
    await task.resolve(0, { hasGoals: true, creationModes: true })
  })
  await button(page, '创建目标').click()
  await editor(page).fill(edited)
  const start = button(page, '创建并开始')
  const pause = button(page, '仅创建目标')
  assert.ok((await start.isEnabled()) && (await pause.isEnabled()))
  await page.locator('.progress-body form').evaluate((el) => el.requestSubmit())
  for (const [update, reason] of [
    [{ pendingUncertain: true }, '请先处理待交互请求。'],
    [{ pendingUncertain: false, activeTurnId: 'other' }, '请等会话空闲后再开始。'],
    [{ activeTurnId: null, modeRevision: null }, '会话模式待核对，暂时只能创建暂停目标。'],
  ]) {
    await page.evaluate((update) => task.update(update), update)
    assert.ok(await page.getByText(reason, { exact: true }).isVisible())
    assert.ok(await start.isDisabled())
    assert.ok(await pause.isEnabled())
    await page.locator('.progress-body form').evaluate((el) => el.requestSubmit())
    assert.equal(await editor(page).inputValue(), edited)
  }
  assert.deepEqual(await changes(page), [])
})

test('W19-246/259/290 canceling legacy creation sends nothing, a new confirmation omits creation mode and stale feedback', async (t) => {
  const page = await panel(t, { section: 'goal' })
  await page.evaluate(async () => {
    await task.update({ collaborationMode: 'default', modeRevision: 'mode-a' })
    task.props.adapter.readCommandControl = async () => ({
      thread: task.props.thread,
      operations: [],
      settingsPermitted: true,
    })
    task.props.reviewGoal = () => {}
    task.props.changeGoal = async (_, body, onId) => {
      task.writes.push(body)
      onId('goal')
      return { id: 'goal', action: 'goal', state: 'confirmed', goalStart: 'sent' }
    }
    await task.resolve(0, { hasGoals: true })
  })
  await button(page, '创建目标').click()
  await editor(page).fill('撤销这一份')
  await button(page, '取消').click()
  assert.equal(await editor(page).count(), 0)
  assert.deepEqual(await changes(page), [])
  await button(page, '创建目标').click()
  assert.equal(await editor(page).inputValue(), '')
  await editor(page).fill(edited)
  await button(page, '确认创建目标').click()
  await page.waitForFunction(() => task.reads.length === 2)
  await fresh(page, { ...goal, objective: edited })
  const sent = page.getByText(/已发送一次启动消息/)
  await sent.waitFor()
  await button(page, '刷新').click()
  await fresh(page, { ...goal, objective: edited })
  assert.ok(await sent.isVisible())
  await button(page, '刷新').click()
  await fresh(page, { ...goal, objective: edited, revision: 'next' })
  assert.equal(await sent.count(), 0)
  assert.ok(await page.getByText(/尚未确认目标正在执行/).isVisible())
  assert.deepEqual(await changes(page), [{ change: 'create', objective: edited }])
})

test('W19-269/270/271/272/273/274 both choices stop while proposal, mode, activity or permission differs', async (t) => {
  const page = await preview(t)
  for (const [thread, enabled, reason] of [
    [{ proposalRevision: 'other' }, true, /方案正在更新或已变化/],
    [{ proposalRevision: proposal.revision, collaborationMode: null }, true, /当前模式待核对/],
    [{ collaborationMode: 'plan', pendingCount: 1 }, true, /请先处理会话中的待交互请求/],
    [{ pendingCount: 0, activeTurnId: 'other' }, true, /请等当前轮结束/],
    [{ activeTurnId: null }, false, /暂时无法开始/],
    [{ goalRevision: 2 }, true, /目标已变化，已保留草稿/],
  ]) {
    await page.evaluate(
      async ({ thread, enabled }) => {
        task.props.mode.enabled = enabled
        await task.update(thread)
      },
      { thread, enabled },
    )
    assert.ok(await page.getByText(reason).isVisible())
    for (const name of ['创建并开始', '仅创建目标']) assert.ok(await button(page, name).isDisabled())
    assert.equal(await editor(page).inputValue(), edited)
    await page.locator('.progress-body form').evaluate((el) => el.requestSubmit())
    assert.deepEqual(await changes(page), [])
  }
})

test('W19-276/277/278 all explicit proposal routes bind both revisions and never send an extra launch message', async (t) => {
  for (const [choice, mode] of [
    ['按计划创建目标并开始', undefined],
    ['仅创建目标', 'paused'],
    ['创建并开始', 'start'],
  ]) {
    const page = await preview(t, mode !== undefined)
    assert.deepEqual(await changes(page), [])
    await button(page, choice).evaluate((el) => {
      el.click()
      el.click()
    })
    await button(page, '核对结果').waitFor()
    assert.deepEqual(await changes(page), [
      {
        kind: 'settings',
        collaborationMode: 'default',
        expectedModeRevision: 'mode-a',
        expectedProposalRevision: proposal.revision,
      },
      {
        change: 'create',
        objective: edited,
        expectedModeRevision: 'mode-b',
        expectedProposalRevision: proposal.revision,
        expectedSwitchRevision: 'mode-a',
        ...(mode ? { creationMode: mode } : {}),
      },
    ])
    assert.equal(await page.locator('.progress-body code').innerText(), 'goal')
  }
})

test('W19-480 a temporary error retains a conflicting preview but a later denial retires it', async (t) => {
  const page = await preview(t)
  const refresh = button(page, '刷新')
  const saved = page.getByText('之前编辑的目标草稿', { exact: true })
  await refresh.click()
  await fresh(page, goal)
  await saved.waitFor()
  await refresh.click()
  await page.evaluate(async () => {
    const { ApiError } = await import('/src/adapters/http/client.ts')
    task.reads.at(-1).reject(new ApiError('暂时不可用', 503))
  })
  await page.getByText('暂时不可用', { exact: true }).waitFor()
  assert.equal(await saved.count(), 0)
  await refresh.click()
  await fresh(page, goal)
  await saved.click()
  assert.ok(await page.getByText(edited, { exact: true }).isVisible())
  await refresh.click()
  await page.evaluate(() => task.reject(task.reads.length - 1, '无法访问'))
  await refresh.click()
  await fresh(page, goal)
  assert.equal(await saved.count(), 0)
  assert.deepEqual(await changes(page), [])
})

test('W19-770 whitespace-only changes preserve typed text but cannot submit a regular edit', async (t) => {
  const page = await panel(t, { section: 'goal' })
  await page.evaluate(() => {
    task.props.adapter.readCommandControl = async () => task.writes.push('preflight')
  })
  await fresh(page, { ...goal, status: 'paused' })
  await button(page, '编辑目标').click()
  const value = '  ' + goal.objective + '  '
  await editor(page).fill(value)
  assert.ok(await button(page, '确认编辑目标').isDisabled())
  await page.locator('.progress-body form').evaluate((el) => el.requestSubmit())
  assert.equal(await editor(page).inputValue(), value)
  assert.deepEqual(await changes(page), [])
})
