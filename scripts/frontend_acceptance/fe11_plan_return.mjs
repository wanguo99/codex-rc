// Synthetic workspace only. The panel changes sections but the selected session does not.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const draft = '未发出的合成草稿'
const turnId = 'fixture-active'
const steps = [
  { step: '阶段甲', status: 'completed' },
  { step: '阶段乙', status: 'inProgress' },
]
const root = '**/targets/east/threads/shared'
const fixture = (exercise, proposal = false) =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, a, versions, commandWrites } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    Object.assign(a, {
      collaborationMode: proposal ? 'plan' : 'default',
      modeRevision: '1'.repeat(32),
      status: proposal ? 'idle' : 'active',
      activeTurnId: proposal ? null : turnId,
      planRevision: 'e'.repeat(64),
      planReportId: 'a'.repeat(32),
      proposalPending: false,
      proposalRevision: null,
    })
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const reads = []
    const data = { plan: { turnId, steps } }
    await page.route(root + '/details?*', (route) => {
      const req = route.request()
      const section = new URL(req.url()).searchParams.get('section')
      assert.equal(req.method(), 'GET')
      reads.push(section)
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: a.id,
          epoch: versions.east.epoch,
          thread: a,
          ...(section === 'plan'
            ? data
            : { goal: { goal: null, attachmentSupported: false, creationModes: false } }),
        },
      })
    })
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await controls.waitForLiveSelection('east', a.id)
    const input = page.getByLabel('会话消息输入', { exact: true })
    await input.fill(draft)
    await button(page.locator('.chat-header'), '工作计划').click()
    const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
    const goal = page.getByRole('dialog', { name: '任务目标', exact: true })
    const request = button(panel, proposal ? '更新方案' : '更新计划')
    const waiting = panel.getByText(
      proposal ? '已发送，等待 Codex 回复' : '已发送，等待 Codex 上报阶段清单。',
      { exact: true },
    )
    await panel.getByText('已完成 1 / 2').waitFor()
    const enter = async () => {
      await button(panel, '创建或执行').click()
      await button(goal, '查看工作计划').waitFor()
      await goal.getByText('正在处理…', { exact: true }).waitFor({ state: 'detached' })
    }
    const back = async () => {
      await button(goal, '查看工作计划').click()
      await panel.getByText('已完成 1 / 2').waitFor()
    }
    async function sent() {
      await request.click()
      await waiting.waitFor()
      assert.ok(await request.isDisabled())
      assert.equal(commandWrites.length, 1)
      const { body } = commandWrites[0]
      assert.equal(body.expectedTurnId, proposal ? null : turnId)
      assert.equal(body.connectionEpoch, versions.east.epoch)
      assert.equal(body.text.includes(draft), false)
      assert.equal(ctx.commandRecords.at(-1).state, 'confirmed')
    }
    const update = (patch) => {
      Object.assign(a, patch)
      versions.east.revision++
      ctx.publish()
    }
    await exercise({ ctx, input, panel, goal, request, waiting, reads, data, sent, enter, back, update })
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(ctx.settingsWrites, [])
    assert.deepEqual(ctx.lifecycleWrites, [])
    assert.deepEqual(ctx.interactionWrites, [])
  })

test('W19-356/358/778 switching sections keeps a confirmed request locked until a new report', () =>
  fixture(async ({ ctx, panel, request, waiting, reads, sent, enter, back, update }) => {
    await sent()
    await enter()
    await back()
    assert.deepEqual(reads, ['plan', 'goal', 'plan'])
    assert.ok(await waiting.isVisible())
    assert.ok(await request.isDisabled())
    assert.ok(await button(panel, '重新生成计划').isDisabled())
    update({ planReportId: 'b'.repeat(32) })
    await panel.getByText(/阶段和进度未变/).waitFor()
    assert.ok(await request.isEnabled())
    assert.equal(ctx.commandWrites.length, 1)
  }))

test('W19-358/778 the original timeout runs in the goal section without reading the wrong section', () =>
  fixture(async ({ ctx, panel, reads, sent, enter, back, request, update }) => {
    await ctx.page.clock.install()
    await sent()
    await enter()
    await ctx.page.clock.fastForward(61000)
    await back()
    await panel.getByText(/已等待 60 秒/).waitFor()
    assert.deepEqual(reads, ['plan', 'goal', 'plan'])
    assert.ok(await request.isEnabled())
    update({ planReportId: 'c'.repeat(32) })
    await panel.getByText(/阶段和进度未变/).waitFor()
    assert.equal(ctx.commandWrites.length, 1)
  }))

test('W19-357/358 a rejected send keeps its explanation through the goal view until a manual retry', () =>
  fixture(async ({ ctx, panel, enter, back, request, waiting }) => {
    ctx.controls.rejectNext = true
    await request.click()
    const failure = panel.locator('.plan-controls [role=status]')
    await failure.waitFor()
    await request.and(panel.locator(':enabled')).waitFor()
    assert.equal(ctx.commandRecords.at(-1).state, 'rejected')
    const reason = await failure.innerText()
    assert.match(reason, /Fixture rejected|发送失败|未发送|未提交/)
    await enter()
    await back()
    assert.equal(await failure.innerText(), reason)
    assert.equal(ctx.commandWrites.length, 1)
    await request.click()
    await waiting.waitFor()
    assert.equal(ctx.commandWrites.length, 2)
    assert.equal(ctx.commandRecords.at(-1).state, 'confirmed')
  }))

test('W19-114/115/358 a new active turn drops the old lock and shows the previous checklist as history', () =>
  fixture(async ({ ctx, panel, request, waiting, reads, data, sent, enter, back, update }) => {
    await sent()
    await enter()
    const verified = ctx.page.waitForResponse(
      async (r) =>
        r.ok() &&
        new URL(r.url()).pathname.endsWith('/threads/shared/control') &&
        (await r.json()).thread.activeTurnId === 'next',
    )
    data.lastPlan = data.plan
    data.plan = null
    update({ activeTurnId: 'next', planReportId: null, planRevision: 'd'.repeat(64) })
    await verified
    await back()
    await panel.getByText('上次进行到阶段 2').waitFor()
    assert.deepEqual(reads, ['plan', 'goal', 'plan'])
    assert.equal(await panel.locator('[aria-current=step]').count(), 0)
    assert.ok(await waiting.isHidden())
    assert.ok(await request.isEnabled())
    assert.equal(await panel.getByText(/已收到本轮清单/).count(), 0)
    assert.equal(ctx.commandWrites.length, 1)
  }))

test('W19-777/778 proposal waiting remains independent until the verified turn ends', () =>
  fixture(async ({ ctx, request, waiting, sent, enter, back, update }) => {
    await sent()
    await enter()
    await back()
    assert.ok(await waiting.isVisible())
    assert.ok(await request.isDisabled())
    update({ activeTurnId: null, status: 'idle' })
    await request.and(ctx.page.locator(':enabled')).waitFor()
    assert.equal(await waiting.count(), 0)
    assert.equal(ctx.commandWrites.length, 1)
  }, true))

test('W19-020/052/358 the original plan timer cannot affect a replacement connection', () =>
  fixture(async ({ ctx, panel, goal, request, waiting, reads, sent, enter, input }) => {
    const { page, versions } = ctx
    await page.clock.install()
    await sent()
    await enter()
    const epoch = 'east-successor'
    const checked = page.waitForResponse(
      async (r) =>
        r.ok() &&
        new URL(r.url()).pathname.endsWith('/threads/shared/control') &&
        (await r.json()).epoch === epoch,
    )
    versions.east.epoch = epoch
    versions.east.revision++
    ctx.publish()
    await checked
    await goal.waitFor({ state: 'detached' })
    await page.locator('.attach-button:enabled').waitFor()
    assert.equal(await input.inputValue(), '')
    const restore = button(page, '恢复上次草稿')
    await restore.click()
    await restore.waitFor({ state: 'detached' })
    assert.equal(await input.inputValue(), draft)
    await button(page.locator('.chat-header'), '工作计划').click()
    await panel.getByText('已完成 1 / 2').waitFor()
    assert.ok(await waiting.isHidden())
    assert.ok(await request.isEnabled())
    await page.clock.fastForward(61000)
    await panel.getByText('已完成 1 / 2').waitFor()
    assert.deepEqual(reads, ['plan', 'goal', 'plan'])
    assert.equal(await panel.getByText(/已等待 60 秒/).count(), 0)
    assert.equal(ctx.commandWrites.length, 1)
  }))

test('W19-358 an early return uses the remaining timeout and issues just one plan refresh', () =>
  fixture(async ({ ctx, panel, reads, sent, enter, back, waiting }) => {
    await ctx.page.clock.install()
    await sent()
    await enter()
    await ctx.page.clock.fastForward(40000)
    await back()
    assert.ok(await waiting.isVisible())
    await ctx.page.clock.fastForward(21000)
    await panel.getByText(/已等待 60 秒/).waitFor()
    await panel.getByText('正在处理…', { exact: true }).waitFor({ state: 'detached' })
    assert.deepEqual(reads, ['plan', 'goal', 'plan', 'plan'])
    assert.equal(ctx.commandWrites.length, 1)
  }))
