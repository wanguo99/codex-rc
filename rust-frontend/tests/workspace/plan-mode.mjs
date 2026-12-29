import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { swipe, touchDrag } from './touch.mjs'
import { onNextMessagePreflight } from './message-preflight.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'
import { allSessionActions, commonSessionActions, openSessionMenu } from '../session-inspection.mjs'

const base = '**/targets/east/threads/shared'
const viewport = { viewport: { width: 375, height: 812 }, hasTouch: true }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const modeAction = (panel, name) => button(panel, name).and(panel.locator('button.plan-mode:enabled'))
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
  const sections = []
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
    sections.push(section)
    return route.fulfill({
      json: {
        ...scope,
        thread: a,
        ...(section === 'plan'
          ? plan
          : {
              goal: {
                goal,
                attachmentSupported: options.attachmentSupported,
                creationModes: options.creationModes,
              },
              adoptedProposal: plan.adoptedProposal,
            }),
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
          attachment: body.useAttachment ? 'file' : null,
          updatedAt: 1,
          status: body.creationMode === 'paused' ? 'paused' : 'active',
          tokensUsed: 328,
          timeUsedSeconds: 12,
        }
        plan.adoptedProposal = plan.proposal
      }
      const op = { ...scope, operationId: body.operationId, action, state, reviewed: false, updatedAt: 1 }
      if (action === 'goal' && body.creationMode === 'start') op.goalStart = options.goalStart
      ctx.commandRecords.push(op)
      await route.fulfill({ json: op })
    })
  }
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  const input = page.getByLabel('会话消息输入')
  const toggle = page.locator('.composer-status').getByRole('checkbox', { name: 'Plan 模式', exact: true })
  await input.fill(draft)
  await toggle.waitFor()
  const planDialog = page.getByRole('dialog', { name: '工作计划', exact: true })
  const target = page.getByRole('dialog', { name: '任务目标', exact: true })
  const start = button(target, '按计划创建目标并开始')
  async function preview() {
    await button(page, '查看计划').tap()
    await button(planDialog, '创建目标').tap()
    return target.getByLabel('目标内容', { exact: true })
  }
  return { input, toggle, writes, sections, start, target, planDialog, plan, update, preview }
}

test('Plan: default chat swipe previews without reading, then opens the plan and returns directly to the draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { input, planDialog, sections, update, writes } = await mount(ctx)
    const transcript = page.locator('.chat .transcript')
    const menu = page.getByRole('dialog', { name: '会话管理' })
    const settled = () => page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.evaluate(() => document.fonts.ready)
    await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 300)
    const top = await transcript.evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))
      el.scrollTop -= 200
      el.dispatchEvent(new Event('scroll'))
      return el.scrollTop
    })
    await swipe(input, 275, -175)
    await swipe(transcript, 275, -24)
    await settled()
    await swipe(transcript, 275, -172, 0, 'hold')
    const preview = page.locator('[inert] .plan-window')
    await preview.waitFor()
    const box = await preview.boundingBox()
    assert.ok(box.x > 0 && box.x < viewport.viewport.width && box.x + box.width > viewport.viewport.width)
    assert.equal(await planDialog.count(), 0)
    assert.equal(await page.locator('.session-menu-dialog').count(), 0)
    update({ planRevision: 'b'.repeat(64), title: '项目 A · 进度更新' })
    await preview.getByText('项目 A · 进度更新', { exact: true }).waitFor()
    assert.equal(await preview.getByText('刷新', { exact: true }).count(), 1)
    await transcript.dispatchEvent('touchcancel')
    await settled()
    await preview.waitFor({ state: 'detached' })
    assert.deepEqual(sections, [])
    const drag = await touchDrag(page)
    await drag(transcript, 275, -172)
    const title = planDialog.getByRole('heading', { name: '手机端工作计划' })
    await title.scrollIntoViewIfNeeded()
    assert.deepEqual(sections, ['plan'])
    assert.equal(await menu.count(), 0)
    await drag(title, 70, 160)
    await planDialog.waitFor({ state: 'detached' })
    assert.equal(await menu.count(), 0)
    assert.ok(await transcript.isVisible())
    assert.ok(Math.abs((await transcript.evaluate((el) => el.scrollTop)) - top) < 3)
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: personal chat controls hide independently without changing the mode or blocking menu and swipe access', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls } = ctx
      const { input, toggle, planDialog, update, writes } = await mount(ctx, {
        thread: { collaborationMode: 'plan' },
      })
      const header = page.locator('.chat-header')
      const plan = button(header, '工作计划')
      const terminal = button(header, 'SSH 终端')
      const proposal = button(page, '查看计划')
      async function show(chatButtons) {
        personal.settings = { chatButtons }
        controls.eventSocket.send(
          JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: ++personal.revision }),
        )
        for (const [key, item] of [
          ['plan', plan],
          ['plan', proposal],
          ['terminal', terminal],
          ['planMode', toggle],
        ])
          await item.waitFor({ state: chatButtons.includes(key) ? 'visible' : 'hidden' })
      }
      assert.ok(await toggle.isChecked())
      await terminal.waitFor()
      await show(['terminal', 'planMode'])
      await show(['plan', 'planMode'])
      await show(['plan', 'terminal'])
      await show([])
      await swipe(page.locator('.chat .transcript'), 275, -175)
      await button(planDialog, '关闭 Plan').waitFor()
      await button(planDialog, '关闭工作计划').tap()
      const menu = await openSessionMenu(page)
      await button(commonSessionActions(menu), '工作计划').tap()
      await button(planDialog, '关闭 Plan').waitFor()
      await button(planDialog, '关闭工作计划').tap()
      await planDialog.waitFor({ state: 'detached' })
      update({ status: 'active', activeTurnId: 'work' })
      await page
        .locator('.composer-status')
        .getByText(/Codex 正在处理/)
        .waitFor()
      assert.equal(await toggle.count(), 0)
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { ...viewport, personal, terminal: true },
  )
})

for (const [mode, outcome, feedback] of [
  ['paused', null, '已暂停'],
  ['start', 'sent', '已发送一次启动消息'],
  ['start', 'observed', '已收到新一轮启动事件'],
  ['start', 'skipped', '已停止补发'],
  ['start', 'unknown', '启动消息结果待核对'],
]) {
  test('Goal creation: explicit ' + mode + ' ' + outcome + ' via the phone Plan preview', () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { input, writes, preview, target, plan } = await mount(ctx, {
          thread: { collaborationMode: 'plan' },
          creationModes: true,
          attachmentSupported: true,
          goalStart: outcome,
        })
        plan.proposal = { ...proposal, text: '确认方案及验收事项。'.repeat(500) }
        const field = await preview()
        assert.equal(await field.inputValue(), plan.proposal.text)
        for (const label of ['仅创建目标', '创建并开始']) assert.ok(await button(target, label).isEnabled())
        const action = button(target, mode === 'paused' ? '仅创建目标' : '创建并开始')
        await action.evaluate((el) => {
          el.click()
          el.click()
        })
        await target.getByText(feedback, { exact: mode === 'paused' }).waitFor()
        assert.equal(writes.length, 2)
        assert.equal(writes[0].collaborationMode, 'default')
        assert.equal(writes[1].creationMode, mode)
        assert.equal(writes[1].useAttachment, true)
        assert.equal(writes[1].expectedProposalRevision, proposal.revision)
        assert.equal(await input.inputValue(), draft)
        assert.deepEqual(ctx.commandWrites, [])
        assert.ok(await target.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
      },
      { ...viewport, viewport: { width: 320, height: 620 } },
    ),
  )
}

test('Goal creation: switching mode and waiting for the goal receipt only show progress', () =>
  withWorkspaceFixture(async (ctx) => {
    const leaving = Promise.withResolvers()
    const creating = Promise.withResolvers()
    const { preview, target, writes } = await mount(ctx, {
      thread: { collaborationMode: 'plan' },
      creationModes: true,
      goalStart: 'observed',
      onSwitch: () => leaving.promise,
      onGoal: () => creating.promise,
    })
    const start = button(target, '创建并开始')
    const warnings = target.locator('.caution, [role=alert]')
    const objective = await preview()
    try {
      await start.tap()
      await target.getByText(/正在退出 Plan/).waitFor()
      assert.ok(await start.isDisabled())
      assert.equal(await warnings.count(), 0, await target.innerText())
      leaving.resolve()
      await target.getByText(/正在创建目标并核对启动状态/).waitFor()
      assert.ok(await button(target, '仅创建目标').isDisabled())
      assert.equal(await warnings.count(), 0, await target.innerText())
      assert.equal(await objective.inputValue(), proposal.text)
    } finally {
      leaving.resolve()
      creating.resolve()
    }
    await target.getByText(/已收到新一轮启动事件/).waitFor()
    assert.equal(writes.length, 2)
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Goal creation: show a real start restriction before submitting', () =>
  withWorkspaceFixture(async (ctx) => {
    const { planDialog, target, writes } = await mount(ctx, {
      thread: { collaborationMode: 'plan', status: 'active', activeTurnId: 'in-flight' },
      creationModes: true,
    })
    await button(ctx.page.locator('.chat-header'), '工作计划').tap()
    await button(planDialog, '创建目标').tap()
    await target.getByText('请等当前轮结束再开始。').waitFor()
    assert.ok(await button(target, '创建并开始').isDisabled())
    assert.deepEqual(writes, [])
  }, viewport))

test('Goal creation: manual create verifies the idle thread and preserves the chat draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { input, writes, target } = await mount(ctx, { creationModes: true, goalStart: 'sent' })
    await button(commonSessionActions(await openSessionMenu(ctx.page)), '任务目标').tap()
    await button(target, '创建目标').tap()
    await target.getByLabel('目标内容', { exact: true }).fill('完成一个可验证的目标。')
    await button(target, '创建并开始').tap()
    await target.getByText(/已发送一次启动消息/).waitFor()
    assert.equal(writes.length, 1)
    assert.equal(writes[0].creationMode, 'start')
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: without a proposal the goal action opens manual creation without writing', () =>
  withWorkspaceFixture(async (ctx) => {
    const { input, writes, planDialog, plan, target } = await mount(ctx, {
      thread: { proposalRevision: null },
    })
    plan.proposal = null
    await button(ctx.page.locator('.chat-header'), '工作计划').tap()
    await button(planDialog, '创建或执行').tap()
    await button(target, '创建目标').waitFor()
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

function liveMode({ controls }, mode, revision, patch = {}) {
  const { scope, subscription } = controls.liveSelection
  controls.eventSocket.send(
    JSON.stringify({
      type: 'transcript.live',
      schemaVersion: 2,
      targetId: scope.target,
      epoch: scope.epoch,
      threadId: scope.threadId,
      subscription,
      reset: false,
      turns: [],
      collaboration: { mode, revision },
      ...patch,
    }),
  )
}

function otherDevice(ctx, mode, revision) {
  const { controls, versions } = ctx
  const { target } = controls.liveSelection.scope
  Object.assign(target === 'east' ? ctx.a : ctx.b, { collaborationMode: mode, modeRevision: revision })
  // A native settings notification advances only the control sequence.
  // The server sends the version map before a metadata-only live frame.
  versions[target].revision += 3
  controls.eventSocket.send(JSON.stringify({ type: 'targets.changed', schemaVersion: 2, targets: versions }))
  liveMode(ctx, mode, revision)
}

async function openPeerSession(ctx) {
  for (const version of Object.values(ctx.versions))
    Object.assign(version, { catalogRevision: 7, preferencesRevision: 0 })
  const mounted = await mount(ctx, { thread: { proposalRevision: null } })
  await ctx.controls.waitForLiveSelection('east', 'shared')
  await ctx.page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await ctx.page.locator('.plan-mode input:enabled:not(:checked):not(:indeterminate)').waitFor()
  liveMode(ctx, 'default', initial, { reset: true })
  return mounted
}

async function delayDirectory(page) {
  const release = Promise.withResolvers()
  await page.route('**/targets/*/threads?*', async (route) => {
    await release.promise
    await route.fallback()
  })
  return release.resolve
}

// A subsequent ordinary frame proves the previous ones have been processed
// without relying on an arbitrary sleep. Omitted collaboration must be inert.
async function marker({ controls, page }, text) {
  sendLiveFrame(controls, false, [
    {
      id: 'turn',
      status: 'completed',
      items: [{ id: 'marker-' + text, type: 'agentMessage', text }],
    },
  ])
  await page.getByText(text, { exact: true }).waitFor()
}

async function nextModeSnapshot(page) {
  const response = await page.waitForResponse(base + '/control')
  return (await response.json()).thread
}

for (const width of [320, 1280]) {
  test('Plan: three compact actions share one row and preserve the draft ' + width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        ctx.controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
        const { page } = ctx
        const { input, toggle, writes, planDialog } = await mount(ctx)
        await button(page.locator('.chat-header'), '工作计划').click()
        const mode = modeAction(planDialog, '开启 Plan')
        const update = button(planDialog, '更新计划')
        const goal = button(planDialog, '创建目标')
        await mode.waitFor()
        assert.equal(await planDialog.getByRole('checkbox', { name: 'Plan 模式' }).count(), 0)
        assert.ok(await update.isEnabled())
        const [first, second, third, heading] = await Promise.all([
          mode.boundingBox(),
          update.boundingBox(),
          goal.boundingBox(),
          planDialog.getByRole('heading', { name: '手机端工作计划', exact: true }).boundingBox(),
        ])
        assert.ok(first.x + first.width <= second.x && second.x + second.width <= third.x)
        for (const box of [second, third]) {
          assert.equal(box.y, first.y)
          assert.equal(box.height, first.height)
          assert.ok(Math.abs(box.width - first.width) < 1)
        }
        const controls = planDialog.getByRole('region', { name: '计划操作' })
        assert.ok((await controls.boundingBox()).height <= 92)
        assert.ok(
          await controls
            .locator('button:visible')
            .evaluateAll(
              (buttons) => buttons.length === 3 && buttons.every((el) => el.scrollWidth <= el.clientWidth),
            ),
        )
        assert.equal(await controls.getByRole('status').count(), 0)
        assert.ok(third.y + third.height <= heading.y && third.y + third.height <= page.viewportSize().height)
        assert.ok(await planDialog.evaluate((el) => el.scrollWidth <= el.clientWidth))
        if (width === 320) {
          for (const label of ['缩小工作计划', '放大工作计划']) {
            const size = button(planDialog, label)
            for (const target of [size, button(planDialog, '刷新')]) {
              const center = await target.evaluate((el) => {
                const text = document.createRange()
                text.selectNodeContents(el)
                const a = el.getBoundingClientRect()
                const b = text.getBoundingClientRect()
                return [a.left + a.right - b.left - b.right, a.top + a.bottom - b.top - b.bottom]
              })
              assert.ok(
                center.every((n) => Math.abs(n) <= 4),
                JSON.stringify(center),
              )
            }
            await size.tap()
          }
        } else assert.equal(await button(planDialog, '缩小工作计划').count(), 0)
        await mode.evaluate((el) => {
          el.click()
          el.click()
        })
        await modeAction(planDialog, '关闭 Plan').waitFor()
        assert.ok(await toggle.isChecked())
        assert.ok(await button(planDialog, '更新方案').isEnabled())
        assert.equal(writes.length, 1)
        if (width === 320) await button(planDialog, '缩小工作计划').tap()
        await toggle.click()
        await modeAction(planDialog, '开启 Plan').waitFor()
        assert.ok(await update.isEnabled())
        assert.deepEqual(
          writes.map((w) => w.collaborationMode),
          ['plan', 'default'],
        )
        assert.equal(await input.inputValue(), draft)
        assert.deepEqual(ctx.commandWrites, [])
      },
      { viewport: { width, height: 812 }, hasTouch: width === 320 },
    ),
  )
}

async function expectSwipeLocked(panel) {
  const body = panel.locator('.dialog-body')
  await swipe(body, 64, 165, 0, 'hold')
  assert.equal(await panel.page().locator('[data-swipe=task]').count(), 0)
  await body.dispatchEvent('touchcancel')
}

for (const action of ['mode', 'update']) {
  test('Plan: a right swipe cannot interrupt a pending ' + action, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, commandWrites } = ctx
      controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
      const gate = Promise.withResolvers()
      const { planDialog, writes, input } = await mount(ctx, { onSwitch: () => gate.promise })
      await button(page.locator('.chat-header'), '工作计划').tap()
      await modeAction(planDialog, '开启 Plan').waitFor()
      try {
        if (action === 'mode') {
          await modeAction(planDialog, '开启 Plan').tap()
          await button(planDialog, '切换中…').waitFor()
        } else {
          await onNextMessagePreflight(page, async (route) => {
            await gate.promise
            await route.fallback()
          })
          await button(planDialog, '更新计划').tap()
          await button(planDialog, '正在发送…').waitFor()
        }
        await expectSwipeLocked(planDialog)
        assert.deepEqual(commandWrites, [])
      } finally {
        gate.resolve()
      }
      if (action === 'mode') await modeAction(planDialog, '关闭 Plan').waitFor()
      else await planDialog.getByText(/已发送/).waitFor()
      await swipe(planDialog.locator('.dialog-body'), 64, 165)
      await planDialog.waitFor({ state: 'detached' })
      assert.equal(writes.length, action === 'mode' ? 1 : 0)
      assert.equal(commandWrites.length, action === 'mode' ? 0 : 1)
      assert.equal(await input.inputValue(), draft)
    }, viewport),
  )
}

test('Plan: a peer changes both the button and composer switch while the plan stays open', () =>
  withWorkspaceFixture(async (ctx) => {
    const { toggle, writes, planDialog } = await openPeerSession(ctx)
    await button(ctx.page.locator('.chat-header'), '工作计划').tap()
    await modeAction(planDialog, '开启 Plan').waitFor()
    otherDevice(ctx, 'plan', 'b'.repeat(32))
    await modeAction(planDialog, '关闭 Plan').waitFor()
    assert.ok(await toggle.isChecked())
    otherDevice(ctx, 'default', 'c'.repeat(32))
    await modeAction(planDialog, '开启 Plan').waitFor()
    assert.equal(await toggle.isChecked(), false)
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
  }, viewport))

test('Plan: another device toggles both ways without turns, catalog updates or draft replacement', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, reads, controls } = ctx
    const { input, toggle, writes } = await openPeerSession(ctx)
    const subscription = controls.liveSelection.subscription
    const history = () => reads.filter((path) => path.includes('/transcript')).length
    const before = history()
    const release = await delayDirectory(page)
    try {
      otherDevice(ctx, 'plan', 'b'.repeat(32))
      await page.locator('.plan-mode input:checked:enabled').waitFor()
      otherDevice(ctx, 'default', 'c'.repeat(32))
      await page.locator('.plan-mode input:enabled:not(:checked):not(:indeterminate)').waitFor()
      assert.equal(await toggle.isChecked(), false)
      assert.equal(await input.inputValue(), draft)
      assert.equal(controls.liveSelection.subscription, subscription)
      assert.equal(history(), before)
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      release()
    }
  }, viewport))

for (const { scenario, active, nextDraft, versionChanged } of [
  { scenario: 'idle with the same input version' },
  { scenario: 'idle with a new input version', versionChanged: true },
  { scenario: 'active', active: true, versionChanged: true },
  {
    scenario: 'active with new draft',
    active: true,
    versionChanged: true,
    nextDraft: '下一条还在编辑的草稿',
  },
])
  test('Plan: message preflight blocks a silent switch to Default while ' + scenario, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, a } = ctx
      controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
      const { input, writes } = await mount(ctx, {
        thread: { collaborationMode: 'plan', proposalRevision: null },
      })
      await page.locator('.plan-mode input:checked:enabled').waitFor()
      const release = Promise.withResolvers()
      // The peer has already left Plan, but the socket has not delivered the
      // change. Only the send preflight sees it, even on a steerable turn.
      await onNextMessagePreflight(page, async (route) => {
        Object.assign(a, { collaborationMode: 'default', modeRevision: '2'.repeat(32) })
        if (active) Object.assign(a, { status: 'active', activeTurnId: 'from-peer' })
        if (versionChanged)
          controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
        await release.promise
        await route.fallback()
      })
      const sending = page.locator('button.send[aria-busy=true]')
      try {
        await page.locator('button.send:enabled').tap()
        await sending.waitFor()
        assert.equal(await input.inputValue(), '')
        if (nextDraft) await input.fill(nextDraft)
      } finally {
        release.resolve()
      }
      await sending.waitFor({ state: 'detached' })
      assert.deepEqual(
        ctx.writes.filter((path) => path.endsWith('/messages')),
        [],
      )
      assert.deepEqual(writes, [])
      await page.getByText('Plan 模式已变化，请核对后再发送。', { exact: true }).waitFor()
      await page.locator('.plan-mode input:not(:checked):not(:indeterminate)').waitFor()
      assert.equal(await input.inputValue(), nextDraft || draft)
      const preview = page.locator('.message.user').filter({ hasText: draft })
      if (nextDraft) await button(preview, '发送失败').waitFor()
      else assert.equal(await preview.count(), 0)
    }, viewport),
  )

test('plan window: a normal phone message can be sent while reading the proposal', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, commandWrites } = ctx
    const { input, writes, planDialog } = await mount(ctx, { thread: { collaborationMode: 'plan' } })
    const open = button(page, '查看计划')
    await open.tap()
    await planDialog.getByRole('heading', { name: '手机端工作计划', exact: true }).waitFor()
    assert.equal(await button(page.locator('.chat-header'), '工作计划').getAttribute('aria-expanded'), 'true')
    const expanded = await planDialog.boundingBox()
    assert.ok(expanded.width >= 355 && expanded.height >= 730)
    await button(planDialog, '缩小工作计划').tap()
    await input.tap()
    await input.fill('先把验收条件说清楚')
    await Promise.all([page.waitForResponse(base + '/messages'), page.locator('button.send:enabled').tap()])
    assert.equal(commandWrites.length, 1)
    assert.equal(commandWrites[0].body.text, '先把验收条件说清楚')
    assert.ok(await planDialog.isVisible())
    await button(planDialog, '放大工作计划').tap()
    assert.equal((await planDialog.boundingBox()).height, expanded.height)
    assert.deepEqual(writes, [])
  }, viewport))

test('Plan: message preflight may follow a peer turn if only the settings revision changed', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, a, commandWrites } = ctx
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    await mount(ctx, { thread: { collaborationMode: 'plan', proposalRevision: null } })
    await page.locator('.plan-mode input:checked:enabled').waitFor()
    await onNextMessagePreflight(page, async (route) => {
      Object.assign(a, { modeRevision: '2'.repeat(32), status: 'active', activeTurnId: 'from-peer' })
      controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
      await route.fallback()
    })
    await Promise.all([page.waitForResponse(base + '/messages'), page.locator('button.send:enabled').tap()])
    assert.equal(commandWrites.length, 1)
    const { body } = commandWrites[0]
    assert.equal(body.text, draft)
    assert.equal(body.expectedTurnId, 'from-peer')
    assert.equal(body.inputVersion, 'b'.repeat(64))
    assert.equal(body.followCurrent, true)
  }, viewport))

test('Plan: consecutive socket losses revalidate write access even with a stalled directory', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, a, versions, reads } = ctx
    const { input, writes } = await openPeerSession(ctx)
    const release = await delayDirectory(page)
    const pending = page.waitForRequest('**/targets/east/threads?*')
    const checks = () => reads.filter((path) => path.endsWith('/auth/session')).length
    const before = checks()
    try {
      for (const mode of ['plan', 'default']) {
        const socket = controls.eventSocket
        controls.liveSelection = null
        await socket.close({ code: 1001 })
        // The peer changes mode while this device has no socket. The new
        // subscription's first snapshot is its only hint about the change.
        const revision = (mode === 'plan' ? 'b' : 'c').repeat(32)
        Object.assign(a, { collaborationMode: mode, modeRevision: revision })
        versions.east.revision++
        await controls.waitForLiveSelection('east', 'shared')
        assert.notEqual(controls.eventSocket, socket)
        liveMode(ctx, mode, revision, { reset: true })
        const checked = mode === 'plan' ? ':checked' : ':not(:checked):not(:indeterminate)'
        await page.locator('.plan-mode input:enabled' + checked).waitFor({ timeout: 3500 })
        await pending
        assert.equal(await input.inputValue(), draft)
      }
      assert.equal(checks() - before, 2)
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      release()
    }
  }, viewport))

test('Plan: returning from the background rechecks a remote mode change without writing', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, reads } = ctx
    const { input, writes } = await openPeerSession(ctx)
    const visibility = (state) =>
      page.evaluate((value) => {
        Object.defineProperty(document, 'visibilityState', { value, configurable: true })
        document.dispatchEvent(new Event('visibilitychange'))
      }, state)
    const controlsRead = () =>
      reads.filter((path) => path.endsWith('/targets/east/threads/shared/control')).length
    const release = await delayDirectory(page)
    try {
      await visibility('hidden')
      const before = controlsRead()
      const revision = 'd'.repeat(32)
      otherDevice(ctx, 'plan', revision)
      await marker(ctx, '后台已收到模式通知')
      assert.equal(controlsRead(), before)
      const refreshed = nextModeSnapshot(page)
      await visibility('visible')
      assert.equal((await refreshed).modeRevision, revision)
      await page.locator('.plan-mode input:checked:enabled').waitFor()
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      release()
    }
  }, viewport))

test('Plan: a late control response cannot roll back the live mode or its newer same-mode revision', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, versions, a } = ctx
    const { input, toggle, writes } = await openPeerSession(ctx)
    const resumeDirectory = await delayDirectory(page)
    const release = Promise.withResolvers()
    const snapshot = {
      targetId: 'east',
      epoch: versions.east.epoch,
      thread: { ...a },
      attachmentPending: false,
    }
    await page.route(
      base + '/control',
      async (route) => {
        await release.promise
        await route.fulfill({ json: snapshot })
      },
      { times: 1 },
    )
    try {
      const request = page.waitForRequest(base + '/control')
      await page.evaluate(() => window.dispatchEvent(new Event('online')))
      await request
      otherDevice(ctx, 'plan', 'a'.repeat(32))
      await marker(ctx, '模式已先于控制回包到达')
      release.resolve()
      await page.locator('.plan-mode input:checked:enabled').waitFor()
      // Revisions are opaque, not ordered. Even a lexically smaller one wins.
      const newest = '3'.repeat(32)
      const updated = nextModeSnapshot(page)
      otherDevice(ctx, 'plan', newest)
      assert.equal((await updated).modeRevision, newest)
      await marker(ctx, '同一模式版本已更新')
      // A delayed hint is not write authority. The fresh HTTP state wins.
      const rechecked = nextModeSnapshot(page)
      liveMode(ctx, 'default', initial)
      assert.equal((await rechecked).collaborationMode, 'plan')
      await marker(ctx, '已核对过期的模式通知')
      assert.ok(await toggle.isChecked())
      assert.deepEqual(writes, [])
      await toggle.tap()
      await page.locator('.plan-mode input:enabled:not(:checked):not(:indeterminate)').waitFor()
      assert.equal(writes.length, 1)
      assert.equal(writes[0].collaborationMode, 'default')
      assert.equal(writes[0].expectedModeRevision, newest)
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      release.resolve()
      resumeDirectory()
    }
  }, viewport))

test('Plan: switches isolate reused thread IDs, previous subscriptions and unknown modes', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, b } = ctx
    Object.assign(b, { collaborationMode: 'default', modeRevision: 'e'.repeat(32) })
    const { toggle, writes } = await openPeerSession(ctx)
    const east = controls.liveSelection
    await ctx.showSessionList()
    await ctx.sessionRow('项目 B').locator('.thread-row').click()
    await controls.waitForLiveSelection('west', 'shared')
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await page.locator('.plan-mode input:enabled:not(:checked):not(:indeterminate)').waitFor()
    const west = controls.liveSelection
    assert.notEqual(west.subscription, east.subscription)
    liveMode(ctx, 'default', b.modeRevision, { reset: true })
    const controlsRead = () =>
      ctx.reads.filter((path) => path.endsWith('/targets/west/threads/shared/control')).length
    const before = controlsRead()
    for (const mismatch of [
      { targetId: 'east' },
      { threadId: 'other' },
      { epoch: 'retired-epoch' },
      { subscription: east.subscription },
    ])
      liveMode(ctx, 'plan', 'b'.repeat(32), mismatch)
    await marker(ctx, '切换后的实时回复')
    assert.equal(await toggle.isChecked(), false)
    assert.equal(controls.liveSelection.subscription, west.subscription)
    assert.equal(controlsRead(), before)
    const release = await delayDirectory(page)
    try {
      otherDevice(ctx, 'plan', 'c'.repeat(32))
      await page.locator('.plan-mode input:checked:enabled').waitFor()
      otherDevice(ctx, null, null)
      await page.locator('.plan-mode input:indeterminate:disabled').waitFor()
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      release()
    }
  }, viewport))

for (const [scenario, active, mode, existingProposal = false] of [
  ['starts an idle turn without steps', false, 'default'],
  ['steers the active turn with existing steps', true, 'default'],
  ['steers a new RC thread before the first mode notification', true, null],
  ['discusses a new proposal in Plan mode', false, 'plan'],
  ['revises an existing proposal in Plan mode', false, 'plan', true],
]) {
  test('Plan: update request ' + scenario + ' and preserves the draft and file', () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, commandWrites } = ctx
      const inputVersion = 'a'.repeat(64)
      controls.controlStatusOverride = { inputVersion, serialMessages: true }
      const expectedTurnId = active ? 'fixture-active' : null
      const { input, writes, planDialog, plan, update } = await mount(ctx, {
        thread: {
          proposalRevision: existingProposal ? proposal.revision : null,
          collaborationMode: mode,
          status: active ? 'active' : 'idle',
          activeTurnId: expectedTurnId,
        },
      })
      if (!existingProposal) plan.proposal = null
      if (active) plan.plan = { turnId: expectedTurnId, steps: [{ step: '已有步骤', status: 'inProgress' }] }
      const [picker] = await Promise.all([page.waitForEvent('filechooser'), button(page, '添加附件').tap()])
      const file = { name: 'draft.txt', mimeType: 'text/plain', buffer: Buffer.from('未发送的附件内容') }
      await picker.setFiles(file)
      const attached = page.getByRole('list', { name: '待发送文件' }).getByText(file.name, { exact: true })
      await attached.waitFor()
      await page.locator('button.send:enabled').waitFor()
      await button(commonSessionActions(await openSessionMenu(page)), '工作计划').tap()
      const request = button(
        planDialog,
        mode === 'plan' ? (existingProposal ? '更新方案' : '生成方案') : active ? '更新计划' : '生成计划',
      )
      await request.waitFor()
      assert.ok(await request.isEnabled())
      if (active) assert.ok(await planDialog.locator('button.plan-mode').isDisabled())
      assert.ok(await button(planDialog, existingProposal ? '创建目标' : '创建或执行').isVisible())
      assert.deepEqual(commandWrites, [])
      await Promise.all([
        page.waitForResponse(base + '/messages'),
        request.evaluate((el) => {
          el.click()
          el.click()
        }),
      ])
      await planDialog.getByText(/已发送/).waitFor()
      assert.equal(commandWrites.length, 1)
      const { action, body } = commandWrites[0]
      assert.equal(action, 'message')
      assert.equal(body.expectedTurnId, expectedTurnId)
      assert.notEqual(body.followCurrent, true)
      assert.equal(body.inputVersion, inputVersion)
      if (mode === 'plan') {
        assert.match(body.text, /方案/)
        assert.match(body.text, /不执行/)
        assert.doesNotMatch(body.text, /update_plan/)
      } else {
        for (const keyword of [
          'update_plan',
          'pending',
          'in_progress',
          'completed',
          '每个阶段一项',
          '完整清单',
        ])
          assert.ok(body.text.includes(keyword), keyword)
        if (active) assert.ok(body.text.includes('每完成一个阶段就更新完整清单'))
      }
      assert.ok(!body.text.includes(draft) && !body.text.includes(file.buffer.toString()))
      assert.ok(!('images' in body) && !('files' in body))
      // Confirmation of the message alone must not synthesize an updated plan.
      assert.doesNotMatch(await planDialog.innerText(), /计划已更新|已更新工作计划/)
      if (active) await planDialog.getByText('已完成 0 / 1').waitFor()
      else assert.equal(await planDialog.getByRole('progressbar').count(), 0)
      if (mode !== 'plan') {
        plan.plan = {
          turnId: 'fixture-active',
          steps: [
            { step: '核对输入', status: 'completed' },
            { step: '真实上报的步骤', status: 'inProgress' },
          ],
        }
        update({ planRevision: 'c'.repeat(64), planReportId: '1'.repeat(32) })
        await planDialog.getByText('已完成 1 / 2').waitFor()
        await planDialog.getByText('已收到本轮清单。').waitFor()
      }
      await button(planDialog, '关闭工作计划').tap()
      await page
        .locator('.message.user')
        .filter({ hasText: mode === 'plan' ? '不执行' : 'update_plan' })
        .waitFor()
      assert.equal(await input.inputValue(), draft)
      await attached.waitFor()
      assert.equal(commandWrites.length, 1)
      assert.deepEqual(writes, [])
    }, viewport),
  )
}

test('Plan: checklist receipt requires a fresh report even if the proposal changes, with repeat and invalid reports', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, commandWrites } = ctx
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const { plan, planDialog, update, sections } = await mount(ctx, {
      thread: { status: 'active', activeTurnId: 'fixture-active', planReportId: 'a'.repeat(32) },
    })
    plan.plan = { turnId: 'fixture-active', steps: [{ step: '核对输入', status: 'inProgress' }] }
    await button(page.locator('.chat-header'), '工作计划').tap()
    const request = button(planDialog, '更新计划')
    await request.tap()
    const waiting = planDialog.getByText(/等待 Codex 上报/)
    await waiting.waitFor()
    const reads = sections.length
    update({ planRevision: 'b'.repeat(64) })
    await page.waitForResponse(base + '/details?*')
    assert.ok(sections.length > reads)
    assert.ok(await waiting.isVisible())
    assert.ok(await request.isDisabled())
    update({ planReportId: 'b'.repeat(32) })
    await planDialog.getByText(/阶段和进度未变/).waitFor()
    await request.tap()
    await waiting.waitFor()
    plan.planIssue = '阶段 7 超过 4096 个字符，请缩短说明。'
    update({ planReportId: 'c'.repeat(32) })
    await planDialog.getByText(/计划未更新。阶段 7/).waitFor()
    assert.ok(await request.isEnabled())
    await planDialog.getByText('已完成 0 / 1').waitFor()
    await button(planDialog, '刷新').tap()
    assert.equal(commandWrites.length, 2)
    plan.planIssue = null
    plan.plan.steps[0].status = 'completed'
    update({ planReportId: 'd'.repeat(32) })
    await planDialog.getByText('已完成 1 / 1').waitFor()
    assert.doesNotMatch(await planDialog.innerText(), /计划未更新/)
  }, viewport))

test('Plan: regenerate keeps the previous checklist on cancellation and a reply without a report', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, commandWrites } = ctx
      controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
      const { plan, planDialog, update, input } = await mount(ctx)
      plan.lastPlan = { turnId: 'previous', steps: [{ step: '保留这项', status: 'completed' }] }
      await button(page.locator('.chat-header'), '工作计划').tap()
      const regenerate = button(planDialog, '重新生成计划')
      page.once('dialog', (dialog) => dialog.dismiss())
      await regenerate.tap()
      assert.deepEqual(commandWrites, [])
      page.once('dialog', (dialog) => dialog.accept())
      await regenerate.tap()
      await planDialog.getByText(/等待 Codex 上报/).waitFor()
      assert.ok(await regenerate.isDisabled())
      assert.match(commandWrites[0].body.text, /重新生成计划.*update_plan.*只核对进度/)
      update({ status: 'active', activeTurnId: 'fixture-active', planRevision: 'a'.repeat(64) })
      await page.waitForResponse(base + '/details?*')
      await planDialog.getByText('保留这项').waitFor()
      update({ status: 'idle', activeTurnId: null })
      await planDialog.getByText(/本轮已结束，未收到/).waitFor()
      await planDialog.getByText('保留这项').waitFor()
      assert.equal(commandWrites.length, 1)
      assert.equal(await input.inputValue(), draft)
      update({ collaborationMode: 'plan', modeRevision: '2'.repeat(32) })
      await button(planDialog, '更新方案').waitFor()
      assert.equal(await regenerate.count(), 0)
    },
    { ...viewport, viewport: { width: 320, height: 640 } },
  ))

test('Plan: a timeout rechecks once without another message and a late report replaces the warning', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, commandWrites } = ctx
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const { plan, planDialog, update, sections } = await mount(ctx, {
      thread: { status: 'active', activeTurnId: 'fixture-active' },
    })
    await button(page.locator('.chat-header'), '工作计划').tap()
    const request = button(planDialog, '更新计划')
    await request.waitFor()
    await page.clock.install()
    await request.tap()
    await planDialog.getByText(/等待 Codex 上报/).waitFor()
    const reads = sections.length
    await Promise.all([page.waitForResponse(base + '/details?*'), page.clock.fastForward(61000)])
    await planDialog.getByText(/已等待 60 秒/).waitFor()
    assert.equal(sections.length, reads + 1)
    plan.plan = { turnId: 'fixture-active', steps: [{ step: '迟到的进度', status: 'completed' }] }
    update({ planReportId: 'e'.repeat(32) })
    await planDialog.getByText('已收到本轮清单。').waitFor()
    assert.equal(commandWrites.length, 1)
  }, viewport))

for (const [scenario, mode, { active, unverified, missingInput, preflight }] of [
  ['a running Plan discussion', 'plan', { active: true }],
  ['unverified mode', null, { unverified: true }],
  ['unverified Plan mode', 'plan', { unverified: true }],
  ['missing input version in Plan mode', 'plan', { missingInput: true }],
  ['peer entering Plan mode', 'default', { preflight: 'switch' }],
  ['peer leaving Plan mode', 'plan', { preflight: 'switch' }],
  ['new input on the same turn', 'default', { active: true, preflight: 'input' }],
  ['new pending interaction', 'default', { preflight: 'pending' }],
  ['new pending interaction in Plan mode', 'plan', { preflight: 'pending' }],
]) {
  test('Plan: update request blocked by ' + scenario, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, commandWrites, a, controls } = ctx
      controls.controlStatusOverride = {
        inputVersion: missingInput ? null : 'a'.repeat(64),
        serialMessages: true,
      }
      const { input, writes, planDialog } = await mount(ctx, {
        thread: {
          collaborationMode: mode,
          modeRevision: unverified ? null : initial,
          status: active ? 'active' : 'idle',
          activeTurnId: active ? 'original' : null,
        },
      })
      await button(commonSessionActions(await openSessionMenu(page)), '工作计划').tap()
      const request = button(planDialog, mode === 'plan' ? '更新方案' : '更新计划')
      await request.waitFor()
      if (!preflight) {
        if (unverified) {
          await planDialog.getByText(/核对会话模式/).waitFor()
          await planDialog.locator('button.plan-mode:disabled').waitFor()
        }
        assert.ok(await request.isDisabled())
        await request.evaluate((el) => el.click())
      } else {
        await onNextMessagePreflight(page, async (route) => {
          if (preflight === 'input')
            controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
          else if (preflight === 'pending') Object.assign(a, { pendingCount: 1, needsAttention: true })
          else
            Object.assign(a, {
              collaborationMode: mode === 'plan' ? 'default' : 'plan',
              modeRevision: '2'.repeat(32),
            })
          await route.fallback()
        })
        await request.tap()
        await planDialog.getByText(/已变化|已有新输入/).waitFor()
      }
      await button(planDialog, '关闭工作计划').tap()
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(
        ctx.writes.filter((path) => path.endsWith('/messages')),
        [],
      )
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(writes, [])
    }, viewport),
  )
}

async function openPlanTool(ctx, { view, outcome = 'confirmed' } = {}) {
  const { page, versions } = ctx
  const epoch = versions.east.epoch
  const config = {
    targetId: 'east',
    epoch,
    enabled: null,
    effective: false,
    writable: true,
    reason: null,
    revision: 'a'.repeat(64),
    ...view,
  }
  const reads = []
  const patches = []
  await page.route('**/targets/*/plan-tool*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    assert.equal(url.pathname, '/api/v2/targets/east/plan-tool')
    if (request.method() === 'GET') {
      assert.equal(url.searchParams.get('epoch'), epoch)
      reads.push(config.revision)
      return route.fulfill({ json: config })
    }
    assert.equal(request.method(), 'PATCH')
    const body = request.postDataJSON()
    patches.push(body)
    if (outcome === 'conflict') {
      config.revision = 'f'.repeat(64)
      return route.fulfill({
        status: 409,
        json: {
          code: 'WRITE_REJECTED',
          phase: 'before_dispatch',
          nextAction: 'correct',
          detail: '配置版本已变化，请重新核对。',
        },
      })
    }
    if (outcome === 'confirmed') {
      config.enabled = config.effective = body.enabled
      config.revision = (body.enabled ? 'b' : 'c').repeat(64)
    }
    const record = {
      targetId: 'east',
      threadId: null,
      action: 'plan_tool',
      operationId: body.operationId,
      state: outcome,
      reviewed: false,
      updatedAt: 1,
    }
    ctx.commandRecords.push(record)
    return route.fulfill({ json: record })
  })
  const { input, writes, planDialog } = await mount(ctx)
  await button(page, '查看计划').tap()
  const settings = planDialog.getByText('计划工具设置', { exact: true })
  await settings.waitFor()
  assert.deepEqual(reads, [], 'Opening the plan must not fetch target configuration')
  await settings.tap()
  const close = async () => {
    await button(planDialog, '关闭工作计划').tap()
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(writes, [])
    assert.deepEqual(ctx.commandWrites, [])
    assert.deepEqual(ctx.lifecycleWrites, [])
    assert.ok(!ctx.writes.some((path) => path.endsWith('/resume')))
  }
  return { panel: planDialog, config, reads, patches, close }
}

async function assertPlanToolLocked(panel) {
  const actions = panel.getByRole('button', { name: /^(开启|关闭)计划工具$|^确认(开启|关闭)$/ })
  for (const action of await actions.all()) assert.ok(await action.isDisabled())
}

test('Plan tool: lazy account settings, cancel and explicitly enable then disable with fresh revisions', () =>
  withWorkspaceFixture(async (ctx) => {
    const { panel, patches, reads, close } = await openPlanTool(ctx)
    const enable = button(panel, '开启计划工具')
    const disable = button(panel, '关闭计划工具')
    await enable.waitFor()
    assert.deepEqual(reads, ['a'.repeat(64)])
    assert.equal(await button(panel, '应用到原会话').count(), 0, 'An inherited value cannot be applied')
    await enable.tap()
    await button(panel, '确认开启').waitFor()
    const scope = await panel.innerText()
    assert.match(scope, /east/)
    assert.match(scope, /账号|账户/)
    assert.match(scope, /(其他|所有|新建|新开|重新加载|新).*会话/)
    await button(panel, '取消').tap()
    assert.deepEqual(patches, [])
    for (const enabled of [true, false]) {
      await (enabled ? enable : disable).tap()
      const confirm = button(panel, enabled ? '确认开启' : '确认关闭')
      await confirm.waitFor()
      assert.equal(patches.length, enabled ? 0 : 1)
      await confirm.evaluate((el) => {
        el.click()
        el.click()
      })
      await (enabled ? disable : enable).waitFor()
      assert.equal(patches.length, enabled ? 1 : 2)
      const { operationId, ...change } = patches.at(-1)
      assert.match(operationId, /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i)
      assert.deepEqual(change, {
        enabled,
        confirmed: true,
        connectionEpoch: ctx.versions.east.epoch,
        expectedRevision: (enabled ? 'a' : 'b').repeat(64),
      })
      assert.equal(reads.at(-1), (enabled ? 'b' : 'c').repeat(64))
    }
    assert.notEqual(patches[0].operationId, patches[1].operationId)
    await close()
  }, viewport))

for (const outcome of ['conflict', 'rejected']) {
  test('Plan tool: no success or automatic replay after ' + outcome, () =>
    withWorkspaceFixture(async (ctx) => {
      const { panel, patches, close } = await openPlanTool(ctx, { outcome })
      await button(panel, '开启计划工具').tap()
      await button(panel, '确认开启').tap()
      await panel.getByText(/设置未保存/).waitFor()
      assert.equal(await button(panel, '关闭计划工具').count(), 0)
      await close()
      assert.equal(patches.length, 1)
      assert.equal(patches[0].expectedRevision, 'a'.repeat(64))
    }, viewport),
  )
}

for (const [scenario, view] of [
  ['different target', { targetId: 'west' }],
  ['stale epoch', { epoch: 'retired-epoch' }],
  ['overridden setting', { writable: false, reason: 'overridden', revision: null }],
]) {
  test('Plan tool: no confirmation for ' + scenario, () =>
    withWorkspaceFixture(async (ctx) => {
      const { panel, patches, reads, close } = await openPlanTool(ctx, { view })
      await panel
        .getByText(/已变化|不匹配|无法核对|无法读取|覆盖/)
        .first()
        .waitFor()
      assert.equal(reads.length, 1)
      await assertPlanToolLocked(panel)
      await close()
      assert.deepEqual(patches, [])
    }, viewport),
  )
}

test('Plan tool: an unknown write can only be checked by its original operation ID', () =>
  withWorkspaceFixture(async (ctx) => {
    const { panel, patches, reads, config, close } = await openPlanTool(ctx, { outcome: 'unknown' })
    await button(panel, '开启计划工具').tap()
    await button(panel, '确认开启').tap()
    await panel.getByText(/保存结果待核对/).waitFor()
    await expectSwipeLocked(panel)
    await assertPlanToolLocked(panel)
    assert.equal(patches.length, 1)
    const id = patches[0].operationId
    const original = ctx.commandRecords.find((record) => record.operationId === id)
    const checks = []
    await ctx.page.route('**/targets/east/operations/*', async (route) => {
      const request = route.request()
      checks.push([request.method(), new URL(request.url()).pathname])
      Object.assign(config, { enabled: true, effective: true, revision: 'b'.repeat(64) })
      return route.fulfill({ json: { ...original, state: 'confirmed' } })
    })
    await button(panel, '核对结果').tap()
    await button(panel, '关闭计划工具').waitFor()
    assert.deepEqual(checks, [['GET', '/api/v2/targets/east/operations/' + id]])
    assert.equal(reads.at(-1), config.revision)
    await close()
    assert.equal(patches.length, 1)
  }, viewport))

test('Plan tool: reopen an unknown save and review the current setting without another PATCH', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { panel, patches, reads, config, close } = await openPlanTool(ctx, { outcome: 'unknown' })
    await button(panel, '开启计划工具').tap()
    await button(panel, '确认开启').tap()
    const pending = panel.getByText(/保存结果待核对/)
    await pending.waitFor()
    await close()
    await panel.waitFor({ state: 'detached' })

    const id = patches[0].operationId
    const original = ctx.commandRecords.find((op) => op.operationId === id)
    const path = '/api/v2/targets/east/operations/' + id
    const checks = []
    const reviews = []
    config.pendingOperationId = id
    await page.route('**/targets/east/operations/**', (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (request.method() === 'GET') {
        checks.push(url.pathname)
        // The account value changed after reopening. Show the newly read value
        // for manual review even though the original receipt is still unknown.
        Object.assign(config, { enabled: true, effective: true, revision: 'b'.repeat(64) })
        return route.fulfill({ json: original })
      }
      reviews.push([request.method(), url.pathname, request.postDataJSON()])
      config.pendingOperationId = null
      return route.fulfill({ json: { ...original, reviewed: true } })
    })

    await button(page, '查看计划').tap()
    await panel.getByText('计划工具设置', { exact: true }).tap()
    await pending.waitFor()
    await assertPlanToolLocked(panel)
    assert.deepEqual(reads, ['a'.repeat(64), 'a'.repeat(64)])
    await button(panel, '核对结果').tap()
    const review = button(panel, '已核对配置')
    await review.waitFor()
    assert.deepEqual(checks, [path])
    assert.equal(reads.at(-1), 'b'.repeat(64))
    assert.match(await panel.locator('.plan-tool').innerText(), /已开启/)
    await assertPlanToolLocked(panel)

    for (const accept of [false, true]) {
      const confirmation = page.waitForEvent('dialog').then(async (dialog) => {
        if (accept) await dialog.accept()
        else await dialog.dismiss()
        assert.equal(dialog.type(), 'confirm')
      })
      await Promise.all([confirmation, review.tap()])
      if (!accept) {
        assert.deepEqual(reviews, [])
        await assertPlanToolLocked(panel)
      }
    }
    await button(panel, '关闭计划工具').waitFor()
    assert.deepEqual(reviews, [['POST', path + '/review', {}]])
    await close()
    assert.equal(patches.length, 1)
  }, viewport))

async function openPlanRelease(ctx, enabled = true, onRead) {
  const scope = { targetId: 'east', epoch: ctx.versions.east.epoch, threadId: 'shared' }
  const view = { ...scope, state: 'ready', enabled, revision: 'd'.repeat(64), pendingOperationId: null }
  const reads = []
  const posts = []
  const result = {
    targetId: 'east',
    threadId: 'shared',
    action: 'plan_release',
    state: 'confirmed',
    reviewed: false,
    updatedAt: 1,
  }
  await ctx.page.route(base + '/plan-release*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    assert.equal(url.pathname, '/api/v2/targets/east/threads/shared/plan-release')
    if (request.method() === 'GET') {
      assert.equal(url.searchParams.get('epoch'), scope.epoch)
      reads.push(view.revision)
      await onRead?.()
      return route.fulfill({ json: view })
    }
    assert.equal(request.method(), 'POST')
    assert.equal(url.search, '')
    const body = request.postDataJSON()
    posts.push(body)
    return route.fulfill({ json: { ...result, operationId: body.operationId } })
  })
  const { panel, patches, close } = await openPlanTool(ctx, { view: { enabled, effective: enabled } })
  const apply = button(panel, '应用到原会话')
  const confirm = button(panel, '确认应用')
  await apply.waitFor()
  assert.deepEqual(reads, [], 'Opening the account settings must not preflight the current session')
  return {
    panel,
    apply,
    confirm,
    view,
    result,
    posts,
    reads,
    close: async () => {
      await close()
      assert.deepEqual(patches, [])
    },
  }
}

test('Plan release: explicit preflight, cancellation and one confirmed POST with a fresh session revision', () =>
  withWorkspaceFixture(async (ctx) => {
    const { panel, apply, confirm, view, posts, reads, close } = await openPlanRelease(ctx)
    await apply.tap()
    await confirm.waitFor()
    const copy = await panel.locator('.plan-tool').innerText()
    assert.match(copy, /开启.*所有 RC\s*页面.*这一条会话/s)
    assert.match(copy, /MCP 连接.*临时状态.*手动恢复/s)
    assert.match(copy, /其他终端.*退出同一会话.*其他 RC 账号.*75 秒.*恢复监控/s)
    await assertPlanToolLocked(panel)
    assert.ok(await button(panel, '更新计划').isDisabled())
    await button(panel, '取消').tap()
    assert.deepEqual(posts, [])
    view.revision = 'e'.repeat(64)
    await apply.tap()
    await confirm.waitFor()
    assert.deepEqual(reads, ['d'.repeat(64), view.revision])
    await confirm.evaluate((el) => {
      el.click()
      el.click()
    })
    await panel.getByText(/已暂停本会话.*手动恢复/).waitFor()
    assert.equal(posts.length, 1)
    const { operationId, ...change } = posts[0]
    assert.match(operationId, /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i)
    assert.deepEqual(change, {
      confirmed: true,
      connectionEpoch: view.epoch,
      expectedRevision: view.revision,
    })
    assert.equal(await apply.count(), 0)
    await close()
  }, viewport))

for (const size of [
  { width: 375, height: 570 },
  { width: 740, height: 320 },
  { width: 1280, height: 625 },
]) {
  test('Plan release: visible confirmation above a short plan window at ' + size.width, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        const { panel, apply, confirm, reads, posts, close } = await openPlanRelease(ctx)
        const review = page.getByRole('dialog', { name: '确认应用计划工具', exact: true })
        const cancel = button(review, '取消')
        const checkChoices = async () => {
          await review.waitFor()
          await review.getByText(ctx.a.title, { exact: true }).waitFor()
          // A Playwright click would scroll an offscreen footer into view and hide this regression.
          for (const control of [cancel, confirm]) {
            assert.ok(
              await control.evaluate((el) => {
                const { left, top, width, height, right, bottom } = el.getBoundingClientRect()
                return (
                  top >= 0 &&
                  left >= 0 &&
                  bottom <= innerHeight &&
                  right <= innerWidth &&
                  document.elementFromPoint(left + width / 2, top + height / 2) === el
                )
              }),
            )
          }
          assert.ok(await cancel.evaluate((el) => document.activeElement === el))
          assert.deepEqual(posts, [])
        }
        await apply.tap()
        await checkChoices()
        await page.keyboard.press('Escape')
        await review.waitFor({ state: 'hidden' })
        assert.ok(await panel.isVisible())
        assert.ok(await apply.evaluate((el) => document.activeElement === el))
        await apply.tap()
        await checkChoices()
        await page.touchscreen.tap(3, 3)
        await review.waitFor({ state: 'hidden' })
        assert.equal(reads.length, 2)
        assert.deepEqual(posts, [])
        await close()
      },
      { viewport: size, hasTouch: true },
    ),
  )
}

test('Plan release: invalidating a slow inspection explains the cancellation without a late dialog', () =>
  withWorkspaceFixture(async (ctx) => {
    const entered = Promise.withResolvers()
    const resume = Promise.withResolvers()
    const { panel, apply, confirm, posts, close } = await openPlanRelease(ctx, true, () => {
      entered.resolve()
      return resume.promise
    })
    try {
      await apply.tap()
      await entered.promise
      await panel.getByText('正在核对会话…', { exact: true }).waitFor()
      ctx.a.goalRevision = 1
      ctx.versions.east.revision++
      ctx.publish()
      await panel.getByText(/会话或设置已变化，本次未提交/).waitFor({ timeout: 15000 })
    } finally {
      resume.resolve()
    }
    assert.equal(await confirm.count(), 0)
    await apply.tap()
    await confirm.waitFor()
    await button(panel, '取消').tap()
    assert.deepEqual(posts, [])
    await close()
  }, viewport))

test('Plan release: no confirmation for blocked, changed or out-of-scope preflight responses', () =>
  withWorkspaceFixture(async (ctx) => {
    const { panel, apply, confirm, view, posts, close } = await openPlanRelease(ctx)
    const original = { ...view }
    for (const [patch, reason] of [
      [{ state: 'busy' }, /当前轮结束/],
      [{ state: 'pending' }, /处理待交互请求.*排队消息/],
      [{ state: 'goal' }, /有活动目标/],
      [{ state: 'waiting' }, /等待会话卸载/],
      [{ state: 'unsaved' }, /无可恢复的历史/],
      [{ enabled: false }, /设置已变化/],
      [{ epoch: 'previous' }, /无法核对会话/],
      [{ targetId: 'west' }, /无法核对会话/],
      [{ threadId: 'auxiliary-id' }, /无法核对会话/],
      [{ revision: 'invalid' }, /无法核对会话/],
    ]) {
      Object.assign(view, original, patch)
      await apply.tap()
      await panel.locator('.plan-tool').getByText(reason).waitFor()
      assert.equal(await confirm.count(), 0)
    }
    Object.assign(view, original)
    await apply.tap()
    await confirm.waitFor()
    ctx.a.goalRevision = 1
    ctx.versions.east.revision++
    ctx.publish()
    await confirm.waitFor({ state: 'detached', timeout: 15000 })
    await panel.getByText(/会话或设置已变化，本次未提交/).waitFor()
    await apply.waitFor()
    await close()
    assert.deepEqual(posts, [])
  }, viewport))

test('Plan release: reopen an unknown operation and check the original receipt without resubmitting', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { panel, apply, confirm, view, result, posts, reads, close } = await openPlanRelease(ctx, false)
    await apply.tap()
    await panel.getByText(/保存为「关闭」/).waitFor()
    result.state = 'unknown'
    await confirm.tap()
    const pending = panel.getByText(/应用结果待核对/)
    await pending.waitFor()
    assert.equal(await apply.count(), 0)
    await close()
    await panel.waitFor({ state: 'detached' })
    const id = posts[0].operationId
    Object.assign(view, { pendingOperationId: id, state: 'waiting', revision: null, enabled: null })
    const checks = []
    await page.route('**/targets/east/operations/*', async (route) => {
      const request = route.request()
      checks.push([request.method(), new URL(request.url()).pathname])
      const threadId = checks.length === 1 ? 'auxiliary-id' : 'shared'
      return route.fulfill({ json: { ...result, threadId, operationId: id, state: 'confirmed' } })
    })
    await button(page, '查看计划').tap()
    await panel.getByText('计划工具设置', { exact: true }).tap()
    await apply.tap()
    await pending.waitFor()
    assert.equal(await confirm.count(), 0)
    await button(panel, '核对结果').tap()
    await pending.waitFor()
    assert.equal(await apply.count(), 0)
    await button(panel, '核对结果').tap()
    await panel.getByText(/已暂停本会话.*手动恢复/).waitFor()
    const lookup = ['GET', '/api/v2/targets/east/operations/' + id]
    assert.deepEqual(checks, [lookup, lookup])
    assert.equal(reads.length, 2)
    await close()
    assert.equal(posts.length, 1)
  }, viewport))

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
    await button(planDialog, '更新计划').waitFor()
    await button(planDialog, '创建或执行').waitFor()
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

for (const attachmentSupported of [false, true]) {
  test(
    'Plan: a long objective is validated before switching modes, attachment support ' + attachmentSupported,
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { target, plan, preview, writes, start, input } = await mount(ctx, {
          thread: { collaborationMode: 'plan' },
          attachmentSupported,
        })
        const long = '😀'.repeat(4000) + '尾'
        plan.proposal = { ...proposal, text: long }
        const field = await preview()
        assert.equal(await field.inputValue(), long)
        if (attachmentSupported) {
          await target.getByText(/全文将保存到目标设备的 Codex 附件目录/).waitFor()
          assert.ok(await start.isEnabled())
          await field.fill('字'.repeat(30001))
          await target.getByText(/上限为 30000/).waitFor()
        } else {
          await target.getByText(/不支持保存目标附件/).waitFor()
        }
        assert.ok(await start.isDisabled())
        await start.evaluate((el) => el.click())
        assert.deepEqual(writes, [])
        const objective = attachmentSupported ? long : '缩短后直接提交'
        await field.fill(objective)
        await start.tap()
        await target.getByText('已激活', { exact: true }).waitFor()
        assert.equal(writes.length, 2)
        assert.equal(writes[0].collaborationMode, 'default')
        assert.ok(!('objective' in writes[0]) && !('useAttachment' in writes[0]))
        assert.equal(writes[1].objective, objective)
        assert.equal(writes[1].expectedProposalRevision, proposal.revision)
        assert.equal(writes[1].expectedSwitchRevision, initial)
        assert.equal(writes[1].useAttachment, attachmentSupported ? true : undefined)
        assert.equal(await input.inputValue(), draft)
        assert.deepEqual(ctx.commandWrites, [])
      }, viewport),
  )
}

test('Plan: attachment rejection after leaving discussion preserves the complete draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const options = {
      thread: { collaborationMode: 'plan' },
      attachmentSupported: true,
      goal: 'rejected',
    }
    const { target, preview, writes, start } = await mount(ctx, options)
    const field = await preview()
    const objective = '合成任务'.repeat(1200) + '保留末尾'
    await field.fill(objective)
    await start.tap()
    await target.getByText(/已退出 Plan，目标创建失败，已保留草稿/).waitFor()
    assert.equal(await field.inputValue(), objective)
    assert.equal(writes.length, 2)
    assert.equal(writes[1].useAttachment, true)
    options.goal = 'confirmed'
    await start.tap()
    await target.getByText('已激活', { exact: true }).waitFor()
    assert.equal(writes.length, 3)
    assert.equal(writes[2].objective, objective)
    assert.equal(writes[2].useAttachment, true)
    assert.notEqual(writes[1].operationId, writes[2].operationId)
    assert.ok(!('expectedSwitchRevision' in writes[2]))
    assert.deepEqual(ctx.commandWrites, [])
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

function publishRelease(ctx, state) {
  Object.assign(ctx.a, {
    status: state === 'unloaded' ? 'notLoaded' : 'idle',
    planReleasePending: state === 'waiting',
    attachNote: state === 'waiting' ? '正在等待 Codex 卸载会话，卸载后请手动恢复。' : '',
    canSend: state === 'attached',
    attached: state === 'attached',
  })
  ctx.versions.east.revision++
  ctx.publish()
}

for (const root of ['goal', 'plan']) {
  test('Plan release: a right swipe skips a detached goal from ' + root, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      const { planDialog, target, input, writes } = await mount(ctx)
      const menu = await openSessionMenu(page)
      const common = commonSessionActions(menu)
      if (root === 'goal') {
        await button(common, '任务目标').tap()
        await button(target, '查看工作计划').tap()
        await button(planDialog, '创建目标').waitFor()
      } else {
        await button(common, '工作计划').tap()
        await button(planDialog, '创建目标').tap()
        await target.getByLabel('目标内容').waitFor()
      }
      publishRelease(ctx, 'waiting')
      if (root === 'plan') {
        await target.getByText(/正在等待 Codex 卸载会话/).waitFor()
        await swipe(target.locator('.dialog-body'), 64, 165)
      }
      await planDialog.getByText(/正在等待 Codex 卸载会话/).waitFor()
      await planDialog.locator('button.outline:enabled').filter({ hasText: '刷新' }).waitFor()
      await swipe(planDialog.locator('.dialog-body'), 64, 165)
      await menu.waitFor()
      await allSessionActions(menu)
      assert.equal(
        await menu.getByRole('button', { name: '任务目标', exact: true, includeHidden: true }).count(),
        0,
      )
      assert.deepEqual(writes, [])
      assert.deepEqual(ctx.lifecycleWrites, [])
      assert.ok(!ctx.writes.some((path) => path.endsWith('/resume')))
      await button(menu, '关闭会话管理').tap()
      // The composer is deliberately absent while the remote subscription is paused.
      publishRelease(ctx, 'attached')
      await input.waitFor()
      assert.equal(await input.inputValue(), draft)
    }, viewport),
  )
}

test('Plan release: live wait survives directory updates until manual recovery, preserving the draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, commandWrites } = ctx
    const { panel, apply, confirm, posts } = await openPlanRelease(ctx)
    const restore = button(page, '恢复会话')
    await apply.tap()
    await confirm.tap()
    await panel.getByText(/已暂停本会话/).waitFor()
    publishRelease(ctx, 'waiting')
    await panel.getByText(/正在等待 Codex 卸载会话/).waitFor()
    assert.equal(await apply.count(), 0)
    assert.equal(await panel.getByText(/接入会话后可查看/).count(), 0)
    await button(panel, '关闭工作计划').tap()
    await page.getByText(/正在等待 Codex 卸载会话/).waitFor()
    await page.locator('.chat-header').getByText('等待卸载', { exact: true }).waitFor()
    assert.equal(await button(page, '接入会话').count(), 0)
    assert.equal(await restore.count(), 0)
    assert.equal(await page.getByLabel('会话消息输入').count(), 0)
    assert.deepEqual(lifecycleWrites, [])
    // The fixture omits this older saved session on the first page.
    const original = page.waitForRequest((req) => {
      const url = new URL(req.url())
      return url.pathname.endsWith('/targets/east/threads') && url.searchParams.get('search') === 'shared'
    })
    publishRelease(ctx, 'unloaded')
    await Promise.all([original, restore.waitFor()])
    assert.deepEqual(lifecycleWrites, [])
    await restore.tap()
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), draft)
    assert.equal(lifecycleWrites.length, 1)
    assert.equal(lifecycleWrites[0].path, '/api/v2/targets/east/threads/shared/resume')
    assert.equal(posts.length, 1)
    assert.deepEqual(commandWrites, [])
  }, viewport))

test('Plan release: immediate unload can skip waiting and leave the selected thread beyond page one', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, commandWrites } = ctx
    const { panel, apply, confirm, posts } = await openPlanRelease(ctx)
    await apply.tap()
    await confirm.tap()
    await panel.getByText(/已暂停本会话/).waitFor()
    // A zero native delay can coalesce unsubscribe and close into one directory change.
    const lookups = []
    page.on('request', (request) => {
      const url = new URL(request.url())
      if (url.pathname.endsWith('/threads') && url.searchParams.get('search')) {
        lookups.push([url.pathname, url.searchParams.get('search')])
      }
    })
    publishRelease(ctx, 'unloaded')
    const restore = button(page, '恢复会话')
    // The workspace can coalesce directory changes for six seconds.
    await restore.waitFor({ timeout: 12000 })
    assert.deepEqual(lookups, [['/api/v2/targets/east/threads', 'shared']])
    assert.equal(posts.length, 1)
    assert.deepEqual(lifecycleWrites, [])
    await restore.tap()
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), draft)
    assert.equal(lifecycleWrites.length, 1)
    assert.deepEqual(commandWrites, [])
  }, viewport))

test('Plan release: retry an immediate unload lookup after a transient 503 on the next catalog refresh', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, commandWrites } = ctx
    const { input } = await mount(ctx)
    const restore = button(page, '恢复会话')
    let lookups = 0
    await page.route('**/targets/east/threads?*', (route) => {
      if (new URL(route.request().url()).searchParams.get('search') !== 'shared') return route.fallback()
      if (++lookups > 1) return route.fallback()
      return route.fulfill({
        status: 503,
        json: { code: 'TARGET_READ_UNAVAILABLE', detail: 'Temporary catalog interruption' },
      })
    })
    // The other client released the session before this page saw the waiting state.
    publishRelease(ctx, 'unloaded')
    await page.getByText(/历史目录暂不可用/).waitFor({ state: 'attached', timeout: 12000 })
    assert.equal(lookups, 1)
    assert.equal(await restore.count(), 0)
    publishRelease(ctx, 'unloaded')
    await restore.waitFor({ timeout: 12000 })
    assert.equal(lookups, 2)
    assert.deepEqual(lifecycleWrites, [])
    await restore.tap()
    assert.equal(await input.inputValue(), draft)
    assert.equal(lifecycleWrites.length, 1)
    assert.equal(lifecycleWrites[0].path, '/api/v2/targets/east/threads/shared/resume')
    assert.deepEqual(commandWrites, [])
  }, viewport))

test('Plan release: the open panel explains a retained session when another subscriber stays', () =>
  withWorkspaceFixture(async (ctx) => {
    const { panel, apply, confirm, posts, close } = await openPlanRelease(ctx)
    await apply.tap()
    await confirm.tap()
    await panel.getByText(/已暂停本会话/).waitFor()
    publishRelease(ctx, 'waiting')
    await panel.getByText(/正在等待 Codex 卸载会话/).waitFor({ timeout: 15000 })
    publishRelease(ctx, 'attached')
    await panel.getByText(/未能卸载.*恢复监控.*旧设置/).waitFor({ timeout: 15000 })
    assert.equal(await button(ctx.page, '恢复会话').count(), 0)
    assert.equal(posts.length, 1)
    await close()
  }, viewport))

test('Plan release: waiting on another client ends without auto-submitting or dropping an edited draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, lifecycleWrites, commandWrites } = ctx
    const { input } = await mount(ctx)
    publishRelease(ctx, 'waiting')
    const waiting = page.getByText(/正在等待 Codex 卸载会话/)
    await waiting.waitFor()
    assert.equal(await button(page, '接入会话').count(), 0)
    assert.equal(await button(page, '恢复会话').count(), 0)
    publishRelease(ctx, 'attached')
    await waiting.waitFor({ state: 'detached' })
    await page.locator('.chat-header').getByText('空闲', { exact: true }).waitFor()
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual([lifecycleWrites, commandWrites], [[], []])
    assert.ok(!ctx.writes.some((path) => /\/(resume|plan-release)$/.test(path)))
  }, viewport))

test('W19-020/022/519/537/775/785 verified plan actions follow the current control and leave with its session', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, commandWrites } = ctx
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const { planDialog, plan, update, writes } = await mount(ctx, {
      thread: { collaborationMode: null, proposalRevision: null },
    })
    plan.proposal = null
    const opener = button(page.locator('.chat-header'), '工作计划')
    await opener.click()
    const titles = () =>
      planDialog.locator('.plan-row button').evaluateAll((nodes) => nodes.map((el) => el.title))
    const mode = button(planDialog, '开启 Plan')
    await mode.waitFor()
    assert.ok(await mode.isEnabled())
    assert.ok(await button(planDialog, '生成计划').isEnabled())
    assert.deepEqual(await titles(), [
      '只讨论方案，不执行任务',
      '发消息整理阶段清单',
      '先查看目标，再确认操作',
    ])
    assert.equal(await planDialog.locator('.plan-controls > [role=status]').count(), 0)
    update({ status: 'active', activeTurnId: 'running' })
    await planDialog.locator('.plan-request[title="追加消息核对进度"]').waitFor()
    assert.ok(await mode.isDisabled())
    await mode.evaluate((el) => el.click())
    assert.ok(await planDialog.locator('.plan-request').isEnabled())
    update({
      status: 'idle',
      activeTurnId: null,
      collaborationMode: 'plan',
      modeRevision: '2'.repeat(32),
      proposalPending: true,
    })
    await planDialog.getByText('Codex 正在整理新方案…', { exact: true }).waitFor()
    const request = button(planDialog, '生成方案')
    await request.waitFor()
    assert.ok(await request.isDisabled())
    assert.ok(await planDialog.getByText('请核对会话模式、待办和权限', { exact: true }).isVisible())
    await request.evaluate((el) => el.click())
    plan.proposal = proposal
    update({ proposalRevision: proposal.revision, proposalPending: false })
    await button(planDialog, '更新方案').waitFor()
    assert.deepEqual(await titles(), [
      '退出方案讨论，切回普通模式',
      '发消息整理方案',
      '带入最新方案，确认后创建',
    ])
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByRole('heading', { name: '项目 B', exact: true }).waitFor()
    await planDialog.waitFor({ state: 'detached' })
    assert.equal(await opener.getAttribute('aria-expanded'), 'false')
    assert.ok(await opener.evaluate((el) => el !== document.activeElement))
    assert.equal(await page.locator('.session-layers,.session-menu-scrim').count(), 0)
    assert.deepEqual(writes, [])
    assert.deepEqual(commandWrites, [])
  }))

test(
  'W19-352/357/359 a rejected progress preflight can retry and closing before dispatch cancels it',
  { timeout: 30000 },
  () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, commandWrites } = ctx
      controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
      const { planDialog, input, writes } = await mount(ctx)
      const opener = button(page.locator('.chat-header'), '工作计划')
      await opener.click()
      const request = button(planDialog, '更新计划')
      await onNextMessagePreflight(page, async (route) => {
        controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
        await route.fallback()
      })
      await request.click()
      await planDialog.getByText(/已有新输入/).waitFor()
      assert.deepEqual(commandWrites, [])
      await planDialog.locator('.plan-request:enabled').waitFor()
      const release = Promise.withResolvers()
      const started = Promise.withResolvers()
      const resumed = Promise.withResolvers()
      await onNextMessagePreflight(page, async (route) => {
        started.resolve()
        await release.promise
        await route.fallback()
        resumed.resolve()
      })
      try {
        await request.click()
        await planDialog.getByText('正在发送计划请求', { exact: true }).waitFor()
        await started.promise
        assert.equal(await planDialog.getByText(/已有新输入/).count(), 0)
        await button(planDialog, '关闭工作计划').click()
        await planDialog.waitFor({ state: 'detached' })
      } finally {
        release.resolve()
      }
      await resumed.promise
      await page.locator('button.send:enabled').waitFor()
      await opener.click()
      await request.waitFor()
      assert.ok(await request.isEnabled())
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(
        ctx.writes.filter((path) => path.endsWith('/messages')),
        [],
      )
      assert.deepEqual(commandWrites, [])
      await Promise.all([page.waitForResponse(base + '/messages'), request.click()])
      await planDialog.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true }).waitFor()
      assert.equal(commandWrites.length, 1)
      assert.equal(commandWrites[0].body.inputVersion, 'b'.repeat(64))
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(writes, [])
    }),
)

test('W19-355/671 sending locks tool writes and right swipe closes only after the receipt', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, commandWrites } = ctx
    controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const { panel, patches } = await openPlanTool(ctx)
    const tool = button(panel, '开启计划工具')
    await tool.waitFor()
    assert.ok(await tool.isEnabled())
    const body = panel.locator('.dialog-body')
    const release = Promise.withResolvers()
    await onNextMessagePreflight(page, async (route) => {
      await release.promise
      await route.fallback()
    })
    try {
      await button(panel, '更新计划').tap()
      await panel.getByText('正在发送计划请求', { exact: true }).waitFor()
      assert.ok(await tool.isDisabled())
      await tool.evaluate((el) => el.click())
      assert.equal(await button(panel, '确认开启').count(), 0)
      await swipe(body, 60, 176)
      assert.equal(await page.locator('[data-swipe=task]').count(), 0)
      assert.ok(await panel.isVisible())
      assert.deepEqual(commandWrites, [])
    } finally {
      release.resolve()
    }
    await panel.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true }).waitFor()
    assert.ok(await tool.isEnabled())
    await swipe(body, 60, 176)
    await panel.waitFor({ state: 'detached' })
    assert.ok(await page.getByRole('heading', { name: '项目 A', exact: true }).isVisible())
    assert.equal(await page.getByLabel('会话消息输入').inputValue(), draft)
    assert.equal(commandWrites.length, 1)
    assert.deepEqual(patches, [])
  }, viewport))

test('W19-347/355/796 confirming a plan tool release silences and then restores the request restriction', () =>
  withWorkspaceFixture(async (ctx) => {
    ctx.controls.controlStatusOverride = { inputVersion: null, serialMessages: true }
    const { panel, apply, confirm, posts, close } = await openPlanRelease(ctx)
    const request = button(panel, '更新计划')
    const hint = panel.getByText('请核对会话模式、待办和权限', { exact: true })
    await hint.waitFor()
    assert.ok(await request.isDisabled())
    await apply.tap()
    await confirm.waitFor()
    assert.equal(await hint.count(), 0)
    assert.ok(await request.isDisabled())
    await request.evaluate((el) => el.click())
    await button(panel, '取消').tap()
    await hint.waitFor()
    assert.ok(await request.isDisabled())
    assert.deepEqual(posts, [])
    await close()
  }, viewport))

test('W19-774/796 a running proposal waits through a refresh without stacking hints', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    ctx.controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const { planDialog } = await mount(ctx, {
      thread: { collaborationMode: 'plan', status: 'active', activeTurnId: 'running' },
    })
    await button(page.locator('.chat-header'), '工作计划').click()
    const wait = planDialog.getByText('本轮结束后可请求方案', { exact: true })
    await wait.waitFor()
    const release = Promise.withResolvers()
    await page.route(
      base + '/details?*',
      async (route) => {
        await release.promise
        await route.fallback()
      },
      { times: 1 },
    )
    try {
      await button(planDialog, '刷新').click()
      await planDialog.getByText('正在处理…', { exact: true }).waitFor()
      assert.equal(await wait.count(), 0)
      assert.equal(await planDialog.getByText(/请核对会话模式/).count(), 0)
      assert.ok(await button(planDialog, '更新方案').isDisabled())
    } finally {
      release.resolve()
    }
    await wait.waitFor()
    assert.ok(await button(planDialog, '更新方案').isDisabled())
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('W19-775 a proposal recovers from each unsafe control without dispatching on recovery', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    const ready = { inputVersion: 'a'.repeat(64), serialMessages: true }
    controls.controlStatusOverride = ready
    const { planDialog, writes } = await mount(ctx, { thread: { collaborationMode: 'plan' } })
    await button(page.locator('.chat-header'), '工作计划').click()
    const request = button(planDialog, '更新方案')
    const hint = planDialog.getByText('请核对会话模式、待办和权限', { exact: true })
    await request.waitFor()
    assert.ok(await request.isEnabled())
    async function recheck(values) {
      controls.controlStatusOverride = { ...ready, ...values }
      const [reply] = await Promise.all([
        page.waitForResponse(base + '/control'),
        page.evaluate(() => {
          const visible = (value) => {
            Object.defineProperty(document, 'visibilityState', { value, configurable: true })
            document.dispatchEvent(new Event('visibilitychange'))
          }
          visible('hidden')
          visible('visible')
        }),
      ])
      const current = await reply.json()
      assert.ok(reply.ok())
      assert.equal(current.thread.id, ctx.a.id)
      assert.equal(current.inputVersion, { ...ready, ...values }.inputVersion)
      for (const [name, value] of Object.entries(values)) {
        if (name !== 'inputVersion') assert.deepEqual(current.thread[name], value)
      }
    }
    for (const block of [
      { inputVersion: null },
      { pendingCount: 1 },
      { needsAttention: true },
      { flags: ['waitingOnApproval'] },
      { modeRevision: null },
      { proposalPending: true },
    ]) {
      await recheck(block)
      await hint.waitFor()
      assert.ok(await request.isDisabled(), JSON.stringify(block))
      await request.evaluate((el) => el.click())
      await recheck({})
      await hint.waitFor({ state: 'detached' })
      assert.ok(await request.isEnabled(), JSON.stringify(block))
      assert.deepEqual(ctx.commandWrites, [])
      assert.deepEqual(writes, [])
    }
  }))

test('W19-355/774 an application review suspends a ready request and closes when a peer starts a proposal', () =>
  withWorkspaceFixture(async (ctx) => {
    ctx.controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
    const { panel, apply, confirm, posts, close } = await openPlanRelease(ctx)
    const request = button(panel, '更新计划')
    assert.ok(await request.isEnabled())
    await apply.tap()
    await confirm.waitFor()
    assert.ok(await request.isDisabled())
    await request.evaluate((el) => el.click())
    await button(panel, '取消').tap()
    await confirm.waitFor({ state: 'detached' })
    assert.ok(await request.isEnabled())
    await apply.tap()
    await confirm.waitFor()
    Object.assign(ctx.a, {
      status: 'active',
      activeTurnId: 'running',
      collaborationMode: 'plan',
      modeRevision: '2'.repeat(32),
    })
    ctx.versions.east.revision++
    ctx.publish()
    await confirm.waitFor({ state: 'detached' })
    await panel.getByText('本轮结束后可请求方案', { exact: true }).waitFor()
    assert.ok(await button(panel, '更新方案').isDisabled())
    assert.ok(await apply.isDisabled())
    assert.deepEqual(posts, [])
    await close()
  }, viewport))
