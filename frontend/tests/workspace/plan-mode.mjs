import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const base = '**/targets/east/threads/shared'
const viewport = { viewport: { width: 375, height: 812 }, hasTouch: true }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const proposal = {
  text: '## 手机端工作计划\n\n1. 接入原生 Plan 模式，保留草稿。\n2. 核对方案后创建任务目标。\n3. 检查手机上的执行进度。\n\n**验收**　切换模式不发消息，确认开工只启动一次。',
  turnId: 'proposal-turn',
  itemId: 'proposal-item',
  revision: 'a'.repeat(64),
  truncated: false,
}
const initial = '1'.repeat(32)
const draft = '保留这条未发送的消息'
async function mount(ctx, options = {}) {
  const { page, a, versions, sessionRow } = ctx
  page.setDefaultTimeout(6500)
  ctx.updateAttention(false, undefined, false)
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  const writes = []
  const plan = { proposal }
  let goal = null
  const update = (patch) => {
    Object.assign(a, patch)
    versions.east.revision++
    ctx.publish()
  }
  Object.assign(a, {
    collaborationMode: 'default',
    modeRevision: initial,
    proposalRevision: proposal.revision,
    proposalPending: false,
    ...options.thread,
  })
  await page.route(base + '/collaboration?*', (route) => {
    assert.equal(route.request().method(), 'GET')
    assert.equal(new URL(route.request().url()).searchParams.get('epoch'), scope.epoch)
    return route.fulfill({
      json: {
        ...scope,
        mode: a.collaborationMode,
        revision: a.modeRevision,
        supported: options.supported !== false,
      },
    })
  })
  await page.route(base + '/details?*', (route) => {
    const section = new URL(route.request().url()).searchParams.get('section')
    return route.fulfill({
      json: {
        ...scope,
        thread: a,
        ...(section === 'plan' ? plan : { goal: { goal }, adoptedProposal: plan.adoptedProposal }),
      },
    })
  })
  for (const action of ['goal', 'settings']) {
    await page.route(base + '/' + action, async (route) => {
      assert.equal(route.request().method(), 'PATCH')
      const body = route.request().postDataJSON()
      writes.push(body)
      assert.equal(body.connectionEpoch, scope.epoch)
      assert.ok(body.operationId)
      const state = options[action] ?? 'confirmed'
      if (action === 'settings' && state === 'confirmed') {
        a.collaborationMode = body.collaborationMode
        a.modeRevision = String(writes.length + 1).repeat(32)
        if (options.onSwitch) await options.onSwitch(a)
      } else if (action === 'goal' && state === 'confirmed') {
        if (options.onGoal) await options.onGoal(body)
        goal = {
          objective: body.objective,
          updatedAt: 1,
          status: 'active',
          tokensUsed: 328,
          timeUsedSeconds: 12,
        }
        plan.adoptedProposal = proposal
      }
      const op = { ...scope, operationId: body.operationId, action, state, reviewed: false, updatedAt: 1 }
      ctx.commandRecords.push(op)
      await route.fulfill({ json: op })
    })
  }
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const input = page.getByLabel('会话消息输入')
  const toggle = page.getByRole('checkbox', { name: 'Plan 模式', exact: true })
  await input.fill(draft)
  await toggle.waitFor()
  const planDialog = page.getByRole('dialog', { name: '工作计划', exact: true })
  const target = page.getByRole('dialog', { name: '任务目标', exact: true })
  const start = button(target, '按计划创建目标并开始')
  async function preview() {
    await button(page, '查看计划').tap()
    await button(planDialog, '设置任务目标').tap()
    return target.getByLabel('目标内容', { exact: true })
  }
  return { input, toggle, writes, start, target, planDialog, plan, update, preview }
}

test('Plan: closing during the mode change cancels the unsubmitted goal', () =>
  withWorkspaceFixture(async (ctx) => {
    const entered = Promise.withResolvers()
    const release = Promise.withResolvers()
    const { start, target, writes, preview } = await mount(ctx, {
      thread: { collaborationMode: 'plan' },
      onSwitch: async () => {
        entered.resolve()
        await release.promise
      },
    })
    await preview()
    await start.tap()
    await entered.promise
    try {
      await button(target, '关闭任务目标').tap()
      await target.waitFor({ state: 'detached' })
    } finally {
      release.resolve()
    }
    await ctx.page.locator('.plan-mode:not(.active) input:enabled').waitFor()
    assert.deepEqual(
      writes.map((x) => x.collaborationMode),
      ['default'],
    )
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: closing after dispatch tracks only the receipt and never stores goal text', () =>
  withWorkspaceFixture(async (ctx) => {
    const entered = Promise.withResolvers()
    const release = Promise.withResolvers()
    const { start, target, writes, preview } = await mount(ctx, {
      onGoal: async (body) => {
        entered.resolve(body.operationId)
        await release.promise
      },
    })
    const field = await preview()
    const objective = '一次性的确认文本，不能进操作记录'
    await field.fill(objective)
    await start.tap()
    const id = await entered.promise
    try {
      await button(target, '关闭任务目标').tap()
      await target.waitFor({ state: 'detached' })
      const storage = await ctx.page.evaluate(() => JSON.stringify(sessionStorage))
      assert.ok(storage.includes(id))
      assert.ok(!storage.includes(objective) && !storage.includes(proposal.text.slice(0, 8)))
    } finally {
      release.resolve()
    }
    await ctx.page.waitForFunction((id) => !JSON.stringify(sessionStorage).includes(id), id)
    assert.equal(writes.length, 1)
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: closing an unresolved goal hands its receipt to the background without a second write', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, commandRecords } = ctx
    const { start, target, writes, preview } = await mount(ctx, { goal: 'unknown' })
    const checks = []
    await page.route('**/targets/east/operations/*', (route) => {
      const request = route.request()
      const id = new URL(request.url()).pathname.split('/').at(-1)
      checks.push([request.method(), id])
      const original = commandRecords.find((record) => record.operationId === id)
      return route.fulfill({ json: { ...original, state: 'confirmed' } })
    })
    await preview()
    await start.tap()
    await target.getByText(/结果待核对/).waitFor()
    const id = writes[0].operationId
    assert.ok(await page.evaluate((id) => JSON.stringify(sessionStorage).includes(id), id))
    assert.deepEqual(checks, [])
    await button(target, '关闭任务目标').tap()
    await target.waitFor({ state: 'detached' })
    await page.waitForFunction((id) => !JSON.stringify(sessionStorage).includes(id), id)
    assert.deepEqual(checks, [['GET', id]])
    assert.equal(writes.length, 1)
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: explicit toggle, preview, one confirmed goal and live execution steps preserve the composer', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, commandWrites } = ctx
    const { input, toggle, writes, start, target, planDialog, plan, update, preview } = await mount(ctx)
    const historyCount = () => ctx.reads.filter((path) => path.includes('/transcript')).length
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const historyBefore = historyCount()
    assert.equal(await toggle.isChecked(), false)
    await toggle.tap()
    await page.locator('.plan-mode.active input:enabled').waitFor()
    assert.ok(await toggle.isChecked())
    assert.equal(historyCount(), historyBefore)
    assert.deepEqual(
      writes.map((x) => x.collaborationMode),
      ['plan'],
    )
    assert.equal(writes[0].expectedModeRevision, initial)
    assert.equal(await input.inputValue(), draft)
    const field = await preview()
    assert.equal(await field.inputValue(), proposal.text)
    const objective = '完成手机端计划和目标联动，验收时不重复启动。'
    await field.fill(objective)
    assert.equal(writes.length, 1)
    await start.evaluate((el) => {
      el.click()
      el.click()
    })
    await target.getByText('已激活', { exact: true }).waitFor()
    assert.equal(writes.length, 3)
    assert.equal(writes[1].collaborationMode, 'default')
    assert.equal(writes[1].expectedProposalRevision, proposal.revision)
    assert.equal(writes[1].expectedModeRevision, '2'.repeat(32))
    const { operationId, connectionEpoch, ...change } = writes[2]
    assert.notEqual(operationId, writes[1].operationId)
    assert.equal(connectionEpoch, ctx.versions.east.epoch)
    assert.deepEqual(change, {
      change: 'create',
      objective,
      expectedProposalRevision: proposal.revision,
      expectedModeRevision: '3'.repeat(32),
      expectedSwitchRevision: writes[1].expectedModeRevision,
    })
    await button(target, '查看工作计划').click()
    await planDialog.getByText('开工时的方案').waitFor()
    plan.plan = {
      turnId: 'work',
      steps: [
        { step: '接入原生模式', status: 'completed' },
        { step: '联动工作计划和目标', status: 'inProgress' },
        { step: '核对手机布局', status: 'pending' },
      ],
    }
    update({ planRevision: 'b'.repeat(64), status: 'active', activeTurnId: 'work' })
    await planDialog.getByText('已完成 1 / 3').waitFor()
    await button(planDialog, '关闭工作计划').tap()
    assert.ok(await toggle.isDisabled())
    assert.equal(await toggle.isChecked(), false)
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(commandWrites, [])
  }, viewport))

test('Plan: unknown initial mode is explicit, leaving does not start, unsupported modes do not write', () =>
  withWorkspaceFixture(async (ctx) => {
    const options = { thread: { collaborationMode: null } }
    const { input, toggle, writes } = await mount(ctx, options)
    assert.ok(await toggle.evaluate((el) => el.indeterminate))
    await toggle.tap()
    await ctx.page.locator('.plan-mode.active input:enabled').waitFor()
    await toggle.tap()
    await ctx.page.locator('.plan-mode:not(.active) input:enabled').waitFor()
    assert.deepEqual(
      writes.map((x) => x.collaborationMode),
      ['plan', 'default'],
    )
    options.supported = false
    await toggle.tap()
    await ctx.page.getByText(/暂不支持切换 Plan 模式/).waitFor()
    assert.equal(writes.length, 2)
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: changes during mode confirmation block the following goal write', () =>
  withWorkspaceFixture(async (ctx) => {
    const { start, target, writes, preview } = await mount(ctx, {
      thread: { collaborationMode: 'plan' },
      onSwitch: (a) => {
        a.proposalRevision = 'b'.repeat(64)
      },
    })
    await preview()
    await start.tap()
    await target.getByText(/已退出 Plan。会话状态或方案已变化/).waitFor()
    assert.deepEqual(
      writes.map((x) => x.collaborationMode),
      ['default'],
    )
    assert.equal(await target.getByLabel('目标内容').inputValue(), proposal.text)
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: already default, goal rejection keeps edits without issuing a settings write', () =>
  withWorkspaceFixture(async (ctx) => {
    const { start, target, writes, preview } = await mount(ctx, { goal: 'rejected' })
    const field = await preview()
    await field.fill('编辑过的目标')
    await start.tap()
    await target.getByText(/目标创建失败/).waitFor()
    assert.deepEqual(
      writes.map((x) => x.change),
      ['create'],
    )
    assert.equal(writes[0].expectedModeRevision, initial)
    assert.ok(!('expectedSwitchRevision' in writes[0]))
    assert.equal(await field.inputValue(), '编辑过的目标')
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))
