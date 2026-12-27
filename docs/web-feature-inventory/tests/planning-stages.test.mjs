import { assert, test, component, mount, emitted, patch, button, active } from './harness.mjs'
import { workbench, phone, gone } from './workbench.mjs'
import { mountPlan } from './refresh-plan-mount.mjs'
const proposal = {
  text: '## 检查方案',
  revision: 'b'.repeat(64),
  turnId: 'plan',
  itemId: 'candidate',
  truncated: false,
}
const adopted = { ...proposal, text: '## 已确认任务', revision: 'a'.repeat(64) }
const attached = { attached: true, status: 'idle', flags: [], proposalRevision: proposal.revision }
const step = (text, status) => ({ step: text, status })
const prior = { turnId: 'prior', steps: [step('先前阶段', 'inProgress')] }
const plan = {
  turnId: 'task',
  steps: [step('准备', 'completed'), step('动手', 'inProgress'), step('收尾', 'pending')],
}
const openPlan = (p, data = {}, thread = attached) =>
  mountPlan(p, { thread, data, busy: false }, ['goal', 'discuss'])

test('本轮清单按原生首个进行项高亮，异常行和越界时间保留保守呈现', async (t) => {
  const p = await component(t)
  const data = {
    plan: { ...plan, steps: [...plan.steps, step('校验', 'inProgress'), step('扩展阶段', 'test')] },
    lastPlan: prior,
    lastPlanConfirmedAt: -1,
    planConfirmedAt: 8640000000000001,
  }
  await openPlan(p, data, { ...attached, status: 'active', activeTurnId: 'task' })
  // CHECK planning-time-bounds
  assert(await p.getByText(/最后更新|历史 · 上次确认/).isHidden())
  const rows = p.getByRole('list', { name: '本轮阶段' }).locator('li')
  // CHECK planning-unknown-stage
  assert.deepEqual(await rows.locator('small').allTextContents(), [
    '已完成',
    '进行中',
    '待开始',
    '上次进行中',
    '未知',
  ])
  assert.equal(await p.locator('[aria-current=step]').count(), 1)
  assert.match(await p.locator('[aria-current=step]').innerText(), /动手/)
  await patch(p, { thread: { ...attached, activeTurnId: 'different', status: 'active' } })
  // CHECK planning-turn-gap
  await p.getByText('尚未收到本轮阶段进度。').waitFor()
  await patch(p, { thread: { attached: false }, data: {} })
  // CHECK planning-history-empty
  await p.getByText('暂无已保存的阶段记录。').waitFor()
  assert.equal(await p.locator('button').count(), 0)
})

test('同版已采用方案不显示为新方案，缺少内容或版本时只能查看任务目标', async (t) => {
  const p = await component(t)
  await openPlan(p, { proposal, adoptedProposal: proposal })
  await p.getByText('开工时的方案').waitFor()
  // CHECK planning-duplicate-proposal
  assert.equal(await p.getByText('最新方案').count(), 0)
  for (const invalid of [{ revision: null }, { text: '   ' }, { revision: 'c'.repeat(64) }]) {
    await patch(p, { data: { proposal: { ...proposal, ...invalid } } })
    // CHECK planning-stale-proposal
    await p.getByText(/方案版本待核对/).waitFor()
    await button(p, '查看任务目标').click()
    assert.equal((await emitted(p)).at(-1)[1], undefined)
  }
  await patch(p, { data: { proposal }, thread: { ...attached, proposalPending: true } })
  // CHECK planning-pending-thread
  await p.getByText('上次方案').waitFor()
  assert.equal(await button(p, '设置任务目标').count(), 0)
  await patch(p, { thread: attached })
  await button(p, '设置任务目标').click()
  // CHECK planning-valid-proposal
  assert.deepEqual((await emitted(p)).at(-1), ['goal', proposal])
})

test('阶段、历史、最新、整理中和已采用方案均可鼠标、触屏与键盘开合', async (t) => {
  const p = await component(t, phone)
  const data = { plan, lastPlan: prior, proposal, adoptedProposal: adopted }
  await openPlan(p, data)
  const cycle = async (label, defaultOpen) => {
    const target = p.locator('summary').filter({ hasText: label })
    const state = () => target.evaluate((el) => el.parentElement.open)
    // CHECK planning-stages-default
    assert.equal(await state(), defaultOpen)
    for (const key of ['Enter', 'Space', 'tap', 'click']) {
      const flip = () => (['click', 'tap'].includes(key) ? target[key]() : target.press(key))
      await flip()
      // CHECK planning-stages-open
      assert.equal(await state(), !defaultOpen)
      await flip()
      // CHECK planning-stages-close
      assert.equal(await state(), defaultOpen)
    }
  }
  await cycle('全部阶段', true)
  for (const label of ['上次阶段', '最新方案', '开工时的方案']) await cycle(label, false)
  await patch(p, { data: { ...data, proposalPending: true } })
  await cycle('上次方案', false)
  await openPlan(p, { proposal })
  await p.getByRole('heading', { name: '检查方案' }).waitFor()
  await cycle('最新方案', true)
  await mount(p, 'workspace/TaskGoal.vue', {
    thread: attached,
    objective: '',
    writable: true,
    data: {
      hasGoals: true,
      goal: { objective: '验收', updatedAt: 2, status: 'active' },
      adoptedProposal: adopted,
    },
  })
  await cycle('开工时的方案', false)
  await patch(p, { data: { hasGoals: true, goal: null }, draft: proposal })
  await cycle('查看方案原文', false)
})

test('空计划复制兼容回退，复制失败保留可选择的示例和手工复制说明', async (t) => {
  const p = await component(t, phone)
  await openPlan(p)
  await p.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', { value: undefined })
    document.execCommand = (cmd) => cmd === 'copy'
  })
  await button(p, '复制计划示例').tap()
  // CHECK planning-example-fallback
  await p.getByText('已复制，请回到对话粘贴。').waitFor()
  await p.evaluate(() => (document.execCommand = () => false))
  await button(p, '复制计划示例').tap()
  // CHECK planning-example-denied
  await p.getByText('请长按示例复制。').waitFor()
  const selectable = await p.locator('.task-sample').evaluate((el) => {
    const range = document.createRange()
    range.selectNodeContents(el)
    const selection = getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    return selection.toString()
  })
  // CHECK planning-example-selection
  assert.match(selectable, /请按阶段列出计划和验收条件/)
  assert.deepEqual(await emitted(p), [])
})

test('从计划核对目标，切换分区聚焦标题，刷新只重读目标，继续讨论还原聊天草稿', () =>
  workbench(
    async ({ page: p, open, input, commandWrites, settingsWrites, versions }) => {
      const sections = []
      let available = false
      const draft = '待继续讨论的内容'
      await p.route('**/threads/shared/details*', (route) => {
        const section = new URL(route.request().url()).searchParams.get('section')
        sections.push(section)
        return route.fulfill({
          json: {
            targetId: 'east',
            epoch: versions.east.epoch,
            threadId: 'shared',
            thread: { id: 'shared' },
            ...(section === 'goal' ? { goal: { goal: null } } : available ? { proposal } : {}),
          },
        })
      })
      await open()
      await input.fill(draft)
      const panel = p.getByRole('dialog', { name: '工作计划' })
      const goal = p.getByRole('dialog', { name: '任务目标' })
      await button(p.locator('.chat-header'), '工作计划').click()
      await button(panel, '查看任务目标').click()
      await button(goal, '查看工作计划').waitFor()
      // CHECK planning-focus-goal
      await active(goal.getByRole('heading', { name: '任务目标' }))
      await Promise.all([
        p.waitForResponse((response) => response.url().includes('details?section=goal')),
        button(goal, '刷新').click(),
      ])
      // CHECK planning-goal-refresh
      assert.deepEqual(sections, ['plan', 'goal', 'goal'])
      available = true
      await button(goal, '查看工作计划').click()
      await button(panel, '设置任务目标').click()
      await goal.getByLabel('目标内容').fill('不用于自动提交的修改')
      await button(goal, '返回工作计划').click()
      // CHECK planning-return
      await panel.getByRole('heading', { name: '检查方案' }).waitFor()
      await button(panel, '继续讨论').click()
      await gone(panel)
      // CHECK planning-discuss
      await active(input)
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(settingsWrites, [])
    },
    {},
    (ctx) => {
      ctx.a.proposalRevision = proposal.revision
    },
  ))
