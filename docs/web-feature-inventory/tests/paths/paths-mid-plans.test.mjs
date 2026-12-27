import { assert, button, component, mount, patch, test } from '../harness.mjs'
import { gone, phone, tick } from '../workbench.mjs'

const scope = { target: 'east', epoch: 'fixture', threadId: 'shared' }
const thread = {
  id: 'shared',
  attached: true,
  flags: [],
  status: 'idle',
  collaborationMode: 'default',
  modeRevision: 'd'.repeat(32),
  proposalRevision: 'c'.repeat(64),
}

test('暂停目标只有在附件可读时才显示可以继续推进的说明，Plan 模式另有恢复限制', async (t) => {
  const p = await component(t)
  const data = (attachment) => ({
    hasGoals: true,
    goal: { status: 'paused', updatedAt: 5, objective: '合成目标', attachment },
  })
  await mount(p, 'workspace/TaskGoal.vue', {
    thread,
    data: data('file'),
    objective: '',
    writable: true,
    stale: false,
    busy: false,
    planMode: false,
    startBlocked: '',
  })
  const notice = p.getByText('目标已暂停。恢复后，Codex 可以继续推进。', { exact: true })
  const resume = button(p, '恢复目标')
  // CHECK path-mid-resume
  assert.ok(await notice.isVisible())
  assert.ok(await resume.isEnabled())
  await patch(p, { planMode: true })
  assert.ok(await notice.isVisible())
  assert.ok(await p.getByText('退出 Plan 模式后可恢复目标。').isVisible())
  assert.equal(await resume.count(), 0)
  await patch(p, { data: data('unavailable'), planMode: false })
  assert.ok(await p.getByText(/目标附件暂时无法读取/).isVisible())
  assert.equal(await notice.count(), 0)
  assert.equal(await resume.count(), 0)
  await patch(p, { data: data(undefined) })
  assert.ok(await notice.isVisible())
  assert.ok(await resume.isEnabled())
})

async function panel(p, section) {
  await p.evaluate(
    async ({ scope, thread, section }) => {
      window.reads = []
      window.writes = []
      const write = (...args) => window.writes.push(args)
      await window.mount('workspace/TaskProgress.vue', {
        scope,
        thread,
        section,
        environment: '测试环境',
        current: () => true,
        writable: () => true,
        mode: { enabled: true, changing: false },
        changeGoal: write,
        startPlan: write,
        reviewGoal: write,
        'onUpdate:section': (next) => {
          window.props.section = next
        },
        adapter: {
          async readSessionDetails(_, signal, part) {
            window.reads.push(part)
            return {
              hasGoals: true,
              goal: null,
              creationModes: true,
              proposal: { revision: thread.proposalRevision, text: '原始方案', truncated: false },
              hasChildren: true,
              moreChildren: true,
              children: [{ id: 'past', title: '历史子任务', status: 'notLoaded' }],
              plan: { turnId: 'first', steps: [{ step: '阶段一', status: 'inProgress' }] },
            }
          },
          async readChildTranscript(_, id) {
            window.reads.push(id)
            return { turns: [], nextCursor: null }
          },
        },
      })
    },
    { scope, thread, section },
  )
}
const readList = (p) => p.evaluate(() => window.reads)

test('方案预览失权后两种创建入口都禁用，返回再进读取初始正文，不沿用临时编辑', async (t) => {
  const p = await component(t)
  await panel(p, 'plan')
  const edit = p.getByLabel('目标内容', { exact: true })
  const create = button(p, '仅创建目标')
  const launch = button(p, '创建并开始')
  const preview = button(p, '设置任务目标')
  await preview.click()
  await edit.fill('只用于预览')
  assert.ok(await create.isEnabled())
  assert.ok(await launch.isEnabled())
  await patch(p, { mode: { enabled: false, changing: false } })
  await p.getByText(/暂时无法开始，请核对会话状态和操作权限/).waitFor()
  // CHECK path-mid-preview-denied
  assert.ok(await create.isDisabled())
  assert.ok(await launch.isDisabled())
  assert.equal(await edit.inputValue(), '只用于预览')
  await edit.evaluate((el) => el.form.requestSubmit())
  assert.deepEqual(await p.evaluate(() => window.writes), [])
  await button(p, '返回工作计划').click()
  await preview.waitFor()
  // CHECK path-mid-back-to-plan
  assert.deepEqual(await readList(p), ['plan', 'goal', 'plan'])
  assert.equal(await edit.count(), 0)
  await patch(p, { mode: { enabled: true, changing: false } })
  await preview.click()
  assert.equal(await edit.inputValue(), '原始方案')
  assert.deepEqual(await p.evaluate(() => window.writes), [])
})

test('子智能体历史组的四种开合方式都只切换本地视图，直到明确点选才读取子对话', async (t) => {
  const p = await component(t, phone)
  await panel(p, 'children')
  await p.getByText('仅显示首批可核验记录。').waitFor()
  // CHECK path-mid-children-first
  assert.deepEqual(await readList(p), ['children'])
  const toggle = p.locator('summary')
  const entry = button(p, /历史子任务/)
  for (const action of ['click', 'tap', 'Enter', 'Space']) {
    const flip = () => (action === 'click' || action === 'tap' ? toggle[action]() : toggle.press(action))
    await flip()
    await tick(p)
    // CHECK path-mid-children-open
    assert.ok(await entry.isVisible())
    assert.deepEqual(await readList(p), ['children'])
    await flip()
    await tick(p)
    // CHECK path-mid-children-collapse
    assert.equal(await entry.isVisible(), false)
    assert.deepEqual(await readList(p), ['children'])
  }
  await toggle.tap()
  await entry.tap()
  await gone(entry)
  assert.deepEqual(await readList(p), ['children', 'past'])
})

async function bind(p) {
  await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture-plan')
    api.bindMutationReadiness(() => true)
  })
}

test('工作计划工具状态随活动轮匹配变化，只有同一轮的阶段才能用于能力提示', async (t) => {
  const p = await component(t)
  await bind(p)
  const requests = []
  await p.route('**/targets/east/plan-tool*', (route) => {
    requests.push(route.request().method())
    return route.fulfill({
      json: {
        targetId: 'east',
        epoch: 'fixture',
        enabled: true,
        effective: true,
        writable: true,
        reason: null,
        revision: 'c'.repeat(64),
      },
    })
  })
  await panel(p, 'plan')
  const tool = p.locator('.plan-tool')
  await tool.locator('summary').click()
  const observed = tool.getByText('当前会话已收到原生阶段清单。', { exact: true })
  const pending = tool.getByText('当前会话的工具可用性尚未核实。', { exact: true })
  await observed.waitFor()
  await patch(p, { thread: { ...thread, status: 'active', activeTurnId: 'second' } })
  // CHECK path-mid-plan-stale-turn
  assert.ok(await pending.isVisible())
  assert.equal(await observed.count(), 0)
  assert.ok(await button(tool, '关闭计划工具').isEnabled())
  await patch(p, { thread: { ...thread, status: 'active', activeTurnId: 'first' } })
  // CHECK path-mid-plan-current-turn
  assert.ok(await observed.isVisible())
  assert.equal(await pending.count(), 0)
  assert.ok(await button(tool, '关闭计划工具').isEnabled())
  assert.deepEqual(requests, ['GET'])
})

test('重新核对已人工复核的卸载回执只读原编号，不显示暂停成功，重新预检才显示确认', async (t) => {
  const p = await component(t)
  await bind(p)
  const reqs = []
  const id = 'e'.repeat(32)
  const subject = { targetId: 'east', epoch: 'fixture', threadId: 'shared' }
  let pending = true
  await p.route('**/api/v2/targets/east/**', (r) => {
    const req = r.request()
    const { pathname } = new URL(req.url())
    reqs.push([req.method(), pathname])
    return r.fulfill({
      json: pathname.includes('/operations/')
        ? {
            ...subject,
            operationId: id,
            action: 'plan_release',
            state: 'unknown',
            reviewed: true,
            updatedAt: 2,
          }
        : {
            ...subject,
            enabled: false,
            state: pending ? 'waiting' : 'ready',
            pendingOperationId: pending ? id : null,
            revision: pending ? null : 'a'.repeat(64),
          },
    })
  })
  await mount(p, 'workspace/PlanRelease.vue', { scope, thread, disabled: false, enabled: false })
  const apply = button(p, '应用到原会话')
  const check = button(p, '核对结果')
  const lookup = ['GET', '/api/v2/targets/east/threads/shared/plan-release']
  await apply.click()
  await p.getByText(id, { exact: true }).waitFor()
  await check.click()
  await p.getByText('已人工核对，请重新检查会话状态。').waitFor()
  // CHECK path-mid-release-review
  assert.deepEqual(reqs, [lookup, ['GET', '/api/v2/targets/east/operations/' + id]])
  assert.equal(await p.getByText(/已暂停本会话/).count(), 0)
  assert.equal(await check.count(), 0)
  assert.equal(await button(p, '确认应用').count(), 0)
  assert.ok(await apply.isEnabled())
  pending = false
  await apply.click()
  await button(p, '确认应用').waitFor()
  assert.deepEqual(reqs, [lookup, ['GET', '/api/v2/targets/east/operations/' + id], lookup])
  const text = await p.locator('#app').innerText()
  // CHECK path-mid-release-off-notice
  assert.match(text, /保存为「关闭」.*所有 RC 页面将暂停订阅/)
  assert.match(text, /MCP 连接.*临时状态可能丢失.*手动恢复/)
  assert.match(text, /其他终端可能延迟卸载.*约 2 分钟.*恢复监控/)
})
