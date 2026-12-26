import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { onNextMessagePreflight } from './message-preflight.mjs'
import { sendLiveFrame } from '../live-transcript.mjs'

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
        ...(section === 'plan'
          ? plan
          : {
              goal: { goal, attachmentSupported: options.attachmentSupported },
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
          status: 'active',
          tokensUsed: 328,
          timeUsedSeconds: 12,
        }
        plan.adoptedProposal = plan.proposal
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
