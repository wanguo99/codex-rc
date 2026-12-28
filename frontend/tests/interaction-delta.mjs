import assert from 'node:assert/strict'
import test from 'node:test'
import { commonSessionActions, openSessionMenu } from './session-inspection.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { swipe } from './workspace/touch.mjs'

const phone = { viewport: { width: 375, height: 812 }, hasTouch: true }
const draft = '保留手势草稿'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const menuChoice = () => ({ revision: 1, settings: { chatSwipeLeft: 'menu' } })
const slot = { slot: 2, instance: 'e'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
const proposal = {
  revision: 'a'.repeat(64),
  turnId: 'turn',
  itemId: 'proposal',
  text: '## 核对方案',
  truncated: false,
}

function heldRoute(gate) {
  return Promise.race([
    gate.promise,
    new Promise((_, reject) =>
      setTimeout(() => reject(new Error('Missing appearance request')), 8000).unref(),
    ),
  ])
}

function changed(ctx, revision, schemaVersion = 2) {
  ctx.controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion, revision }))
}

async function setup(ctx, { pending = false, mode = 'default', progress = {} } = {}) {
  const { page, a, versions } = ctx
  page.setDefaultTimeout(12000)
  ctx.updateAttention(false, undefined, false)
  Object.assign(a, {
    collaborationMode: mode,
    modeRevision: '1'.repeat(32),
    proposalRevision: pending ? undefined : proposal.revision,
    proposalPending: pending,
    terminalSlots: [slot],
  })
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  const actions = [],
    details = [],
    reports = []
  await page.route('**/targets/east/threads/shared/collaboration?*', (route) =>
    route.fulfill({ json: { ...scope, mode, revision: a.modeRevision, supported: true } }),
  )
  await page.route('**/targets/east/threads/shared/details?*', (route) => {
    details.push(new URL(route.request().url()).searchParams.get('section'))
    return route.fulfill({ json: { ...scope, thread: a, proposal, ...progress } })
  })
  await page.routeWebSocket('**/api/v2/terminal', (ws) =>
    ws.onMessage((raw) => {
      reports.push(JSON.parse(raw))
      ws.send(
        JSON.stringify({
          type: 'inventory',
          slots: [{ ...slot, state: 'idle', confirmedAt: slot.confirmedAt + 1000 }],
        }),
      )
    }),
  )
  page.on('request', (req) => {
    if (req.method() !== 'GET' && new URL(req.url()).pathname.endsWith('/shared/settings'))
      actions.push(req.method())
  })
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  const input = page.getByLabel('会话消息输入')
  await input.fill(draft)
  const header = page.locator('.chat-header')
  const toggle = button(header, '工作计划')
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
  const settled = () => page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
  return { input, header, toggle, menu, plan, details, reports, actions, settled }
}

test('mobile header swipe keeps menu previews inert, cancels on a second finger and inspects slots only after a tap', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { input, header, menu, plan, details, reports, settled } = await setup(ctx)
      const layers = page.locator('.session-layers')
      await swipe(header, 270, -180, 0, 'hold')
      const summary = layers.locator('.terminal-summary')
      await summary.waitFor()
      assert.ok(await layers.evaluate((el) => el.inert))
      assert.equal(await layers.getAttribute('aria-hidden'), 'true')
      assert.match(await summary.getAttribute('aria-label'), /刷新终端状态.*运行中/)
      assert.ok(
        await summary.evaluate((el) => {
          el.focus()
          return document.activeElement !== el
        }),
      )
      assert.equal(await menu.count(), 0)
      const rect = await layers.locator('.session-menu-dialog').boundingBox()
      assert.ok(Math.abs(rect.x - (phone.viewport.width - 90)) < 2)
      assert.equal(rect.width, phone.viewport.width)
      await header.evaluate((el) => {
        const event = new Event('touchmove', { bubbles: true, cancelable: true })
        Object.defineProperty(event, 'touches', {
          value: [
            { identifier: 7, clientX: 90, clientY: 200 },
            { identifier: 8, clientX: 120, clientY: 200 },
          ],
        })
        el.dispatchEvent(event)
      })
      await settled()
      assert.equal(await layers.count(), 0)
      assert.equal(await header.locator('h2').innerText(), '项目 A')
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(reports, [])
      await swipe(header, 270, -180, 0, 'hold')
      const preview = await layers.locator('.session-menu-dialog').elementHandle()
      await header.evaluate((el) => {
        const event = new Event('touchend', { bubbles: true, cancelable: true })
        Object.defineProperties(event, {
          touches: { value: [] },
          changedTouches: { value: [{ identifier: 7, clientX: 90, clientY: 200 }] },
        })
        el.dispatchEvent(event)
      })
      await menu.waitFor()
      await settled()
      assert.equal(await preview.evaluate((el) => el.isConnected), false)
      assert.equal(await layers.evaluate((el) => el.inert), false)
      assert.equal(await menu.getByRole('heading', { name: '项目 A', exact: true }).count(), 1)
      assert.equal(await plan.count(), 0)
      assert.deepEqual(reports, [])
      await summary.tap()
      await summary.filter({ hasText: '前台空闲' }).waitFor()
      assert.equal(reports.length, 1)
      const { type, targetId, epoch, threadId } = reports[0]
      assert.deepEqual(
        { type, targetId, epoch, threadId },
        { type: 'inspect', targetId: 'east', epoch: ctx.versions.east.epoch, threadId: 'shared' },
      )
      await button(menu, '关闭会话管理').tap()
      await menu.waitFor({ state: 'detached' })
      assert.equal(await input.inputValue(), draft)
      assert.equal(await header.locator('h2').innerText(), '项目 A')
      assert.deepEqual(details, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { ...phone, terminal: true, personal: menuChoice() },
  ))

test('mobile chat abandons a held swipe when another device changes the destination', async () => {
  const personal = menuChoice()
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { header, input, menu, plan, details, settled } = await setup(ctx)
      await swipe(header, 270, -180, 0, 'hold')
      await page.locator('[inert] .session-menu-dialog').waitFor()
      personal.settings.chatSwipeLeft = 'plan'
      changed(ctx, ++personal.revision)
      await settled()
      assert.equal(await page.locator('.session-layers').count(), 0)
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(details, [])
      await swipe(header, 270, -180)
      await plan.getByRole('heading', { name: '核对方案' }).waitFor()
      assert.equal(await menu.count(), 0)
      assert.deepEqual(details, ['plan'])
    },
    { ...phone, personal },
  )
})

test('plan activation by Enter and mobile title tap close return focus and preserve the draft', () =>
  withWorkspaceFixture(async (ctx) => {
    const { input, toggle, menu, plan, details } = await setup(ctx)
    await toggle.press('Enter')
    await plan.getByRole('heading', { name: '核对方案' }).waitFor()
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
    assert.deepEqual(details, ['plan'])
    assert.equal(await menu.count(), 0)
    await toggle.tap()
    await plan.waitFor({ state: 'detached' })
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    assert.ok(await toggle.evaluate((el) => document.activeElement === el))
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(ctx.commandWrites, [])
  }, phone))

test('a pending proposal opens the plan once and the second request keeps the same panel', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const { input, plan, details, toggle, menu } = await setup(ctx, { pending: true })
    const pending = button(page, '方案整理中')
    await pending.click()
    await plan.getByRole('heading', { name: '核对方案' }).waitFor()
    assert.ok(await plan.isVisible())
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
    const original = await plan.elementHandle()
    await pending.click()
    assert.ok(await original.isVisible())
    assert.deepEqual(details, ['plan'])
    assert.equal(await menu.count(), 0)
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(ctx.commandWrites, [])
  }))

test('a compact plan survives cancelled menu swipes, then yields to the committed menu exactly once', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { header, input, plan, menu, toggle, details, settled } = await setup(ctx)
      await toggle.tap()
      await plan.getByRole('heading', { name: '核对方案' }).waitFor()
      await button(plan, '缩小工作计划').tap()
      await swipe(header, 270, -180, 0, 'hold')
      assert.equal(await page.locator('.workspace').getAttribute('data-swipe'), 'menu')
      assert.equal(await page.locator('.session-menu-dialog').count(), 0)
      assert.ok(await button(plan, '放大工作计划').isVisible())
      await header.dispatchEvent('touchcancel')
      await settled()
      assert.ok(await button(plan, '放大工作计划').isVisible())
      assert.equal(await menu.count(), 0)
      await swipe(header, 270, -180)
      await menu.waitFor()
      await settled()
      assert.ok(await menu.isVisible())
      assert.equal(await plan.count(), 0)
      await button(menu, '关闭会话管理').tap()
      await menu.waitFor({ state: 'detached' })
      assert.equal(await plan.count(), 0)
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(details, ['plan'])
    },
    { ...phone, personal: menuChoice() },
  ))

// A catalog update on the same socket is a deterministic barrier for earlier events.
async function catalogBarrier(ctx, title) {
  ctx.a.title = title
  ctx.versions.east.revision++
  ctx.publish()
  await ctx.page.locator('.chat-header').getByRole('heading', { name: title, exact: true }).waitFor()
}

test('layout events ignore invalid and applied revisions, coalesce newer revisions and never render a stale read', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls } = ctx
      const { toggle, input } = await setup(ctx)
      const requests = []
      const first = Promise.withResolvers(),
        retry = Promise.withResolvers()
      await page.route('**/api/v2/appearance', (route) => {
        requests.push(route.request().method())
        if (requests.length === 1) return first.resolve(route)
        if (requests.length === 2) return retry.resolve(route)
        return route.fallback()
      })
      changed(ctx, 2, 1)
      for (const invalid of [0, -1, 2.5, Number.MAX_SAFE_INTEGER + 1, '2', null]) changed(ctx, invalid)
      await catalogBarrier(ctx, '忽略无效事件')
      assert.deepEqual(requests, [])
      const selection = controls.liveSelection
      assert.equal(selection.scope.threadId, 'shared')
      changed(ctx, 2)
      const read = await heldRoute(first)
      changed(ctx, 3)
      changed(ctx, 4)
      await catalogBarrier(ctx, '等待最新外观')
      assert.deepEqual(requests, ['GET'])
      await read.fulfill({ json: { revision: 2, settings: { chatButtons: [] } } })
      const latest = await heldRoute(retry)
      assert.ok(await toggle.isVisible())
      await latest.fulfill({ json: { revision: 4, settings: { chatButtons: [] } } })
      await toggle.waitFor({ state: 'detached' })
      assert.equal(await toggle.count(), 0)
      changed(ctx, 4)
      changed(ctx, 3)
      await catalogBarrier(ctx, '不重复读取')
      assert.deepEqual(requests, ['GET', 'GET'])
      assert.equal(controls.liveSelection, selection)
      assert.equal(await input.inputValue(), draft)
    },
    { personal: { revision: 1, settings: { mutedSessions: [] } } },
  ))

test('layout reads retain unchanged alerts, hold new ones and reconcile a remote mute without an answer', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(12000)
      await loginWorkspace(ctx)
      const popup = page.locator('.interaction-window-stack')
      const approve = button(popup, '同意本次')
      await approve.waitFor()
      const first = Promise.withResolvers()
      await page.route('**/api/v2/appearance', (route) => first.resolve(route), { times: 1 })
      changed(ctx, 2)
      const read = await heldRoute(first)
      assert.ok(await approve.isVisible())
      ctx.updateAttention(false)
      await popup.waitFor({ state: 'detached' })
      ctx.b.title = '项目 B 新提醒'
      ctx.updateAttention(true, 'another-key')
      const west = sessionRow(ctx.b.title)
      await west.waitFor()
      assert.equal(await approve.count(), 0)
      await read.fulfill({
        json: { revision: 2, settings: { mutedSessions: [{ target: 'west', threadId: 'shared' }] } },
      })
      await west.getByLabel('已勿扰').waitFor()
      assert.equal(await west.getByLabel('已勿扰').count(), 1)
      assert.equal(await approve.count(), 0)
      assert.deepEqual(ctx.interactionWrites, [])
    },
    { personal: { revision: 1, settings: { mutedSessions: [] } } },
  ))

test('personal chat shortcuts are independent and restored without changing the running mode or opening a terminal', async () => {
  const personal = { revision: 1, settings: {} }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { header, plan, input, reports, details, toggle, actions } = await setup(ctx, { mode: 'plan' })
      const terminal = button(header, 'SSH 终端')
      const proposalButton = button(page, '查看计划')
      const mode = page.locator('.composer-status').getByRole('checkbox', { name: 'Plan 模式', exact: true })
      async function update(chatButtons) {
        personal.settings.chatButtons = chatButtons
        changed(ctx, ++personal.revision)
        const nodes = [toggle, proposalButton, terminal, mode]
        const expected = ['plan', 'plan', 'terminal', 'planMode'].map((key) => chatButtons.includes(key))
        await Promise.all(nodes.map((node, i) => node.waitFor({ state: expected[i] ? 'visible' : 'hidden' })))
        return Promise.all(nodes.map((node) => node.isVisible()))
      }
      assert.deepEqual(await update(['terminal', 'planMode']), [false, false, true, true])
      await swipe(header, 270, -180)
      await plan.getByRole('heading', { name: '核对方案' }).waitFor()
      assert.equal(await plan.count(), 1)
      await button(plan, '关闭工作计划').tap()
      await plan.waitFor({ state: 'detached' })
      assert.deepEqual(await update(['plan', 'planMode']), [true, true, false, true])
      const menu = await openSessionMenu(page)
      const common = commonSessionActions(menu)
      assert.match(await common.locator('.terminal-summary').getAttribute('aria-label'), /运行中/)
      await button(menu, '关闭会话管理').tap()
      await menu.waitFor({ state: 'detached' })
      assert.deepEqual(await update(['plan', 'terminal']), [true, true, true, false])
      await toggle.tap()
      const planMode = button(plan, '关闭 Plan')
      await planMode.waitFor()
      assert.ok(await planMode.isEnabled())
      await button(plan, '关闭工作计划').tap()
      await plan.waitFor({ state: 'detached' })
      assert.deepEqual(await update([]), [false, false, false, false])
      await button(commonSessionActions(await openSessionMenu(page)), '工作计划').tap()
      await planMode.waitFor()
      assert.ok(await planMode.isVisible())
      await button(plan, '关闭工作计划').tap()
      await plan.waitFor({ state: 'detached' })
      assert.deepEqual(await update(['plan', 'terminal', 'planMode']), [true, true, true, true])
      assert.ok(await mode.isChecked())
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(details, ['plan', 'plan', 'plan'])
      assert.deepEqual(reports, [])
      assert.deepEqual(actions, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { ...phone, terminal: true, personal },
  )
})

test('disabled terminal deployment suppresses both header and menu even with an active summary', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { header, reports } = await setup(ctx)
      assert.equal(await button(header, 'SSH 终端').count(), 0)
      const menu = await openSessionMenu(ctx.page)
      assert.equal(await menu.locator('.terminal-summary').count(), 0)
      assert.equal(await button(menu, 'SSH 终端').count(), 0)
      assert.deepEqual(reports, [])
    },
    { terminal: false },
  ))

test('archived mobile chat previews the restricted menu and returns without loading a plan or opening a terminal', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, created, row, statusFilter, sessionRow } = ctx
      ctx.updateAttention(false, undefined, false)
      created.push({
        target: 'west',
        archived: true,
        thread: {
          ...row('created-1', '已归档项目'),
          attached: false,
          status: 'notLoaded',
          terminalSlots: [slot],
        },
      })
      await loginWorkspace(ctx)
      await statusFilter.selectOption('archived')
      await sessionRow('已归档项目').locator('.thread-row').click()
      const header = page.locator('.chat-header')
      await header.getByText('已归档项目', { exact: true }).waitFor()
      assert.equal(await button(header, 'SSH 终端').count(), 0)
      await swipe(header, 260, -160, 0, 'hold')
      const layers = page.locator('.session-layers')
      await layers.locator('.session-menu-dialog').waitFor()
      assert.ok(await layers.evaluate((el) => el.inert))
      assert.equal(await layers.locator('.plan-window').count(), 0)
      await header.dispatchEvent('touchcancel')
      await layers.waitFor({ state: 'detached' })
      await swipe(header, 260, -160)
      const menu = page.getByRole('dialog', { name: '会话管理' })
      await menu.getByRole('heading', { name: '已归档项目' }).waitFor()
      assert.equal(await menu.getByRole('button', { name: /^(工作计划|任务目标|子智能体)$/ }).count(), 0)
      assert.equal(await menu.locator('.terminal-summary').count(), 0)
      await swipe(menu, 90, 170)
      await menu.waitFor({ state: 'detached' })
      assert.equal(await header.locator('h2').innerText(), '已归档项目')
      assert.deepEqual(
        ctx.reads.filter((path) => path.endsWith('/details')),
        [],
      )
      assert.deepEqual(
        ctx.writes.filter((path) => path.endsWith('/appearance')),
        [],
      )
      assert.deepEqual(ctx.lifecycleWrites, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { ...phone, terminal: true },
  ))

test('settings reset affects only the draft until saved and preserves device choices and plan order', async () => {
  const personal = {
    revision: 1,
    settings: {
      chatWidth: 61,
      chatButtons: [],
      chatSwipeLeft: 'menu',
      planStageOrder: 'forward',
      mutedSessions: [{ target: 'west', threadId: 'shared' }],
      statusFields: [],
    },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const sort = page.getByLabel('会话排序', { exact: true })
      await sort.selectOption('message-oldest')
      await button(page, '固定侧栏').click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      const open = async () => {
        const [read] = await Promise.all([
          page.waitForResponse('**/api/v2/appearance'),
          button(page, '系统设置').click(),
        ])
        await panel.waitFor()
        assert.equal(read.request().method(), 'GET')
        assert.equal(
          await panel.getByRole('tab', { name: '外观', exact: true }).getAttribute('aria-selected'),
          'true',
        )
        assert.equal(await panel.getByRole('slider').inputValue(), '61')
      }
      const close = async () => {
        await button(panel, '关闭设置').click()
        await panel.waitFor({ state: 'detached' })
      }
      await open()
      await button(panel, '恢复默认').click()
      assert.equal(await panel.getByRole('slider').inputValue(), '90')
      await close()
      assert.equal(personal.revision, 1)
      assert.deepEqual(personal.settings.chatButtons, [])
      assert.equal(personal.settings.chatSwipeLeft, 'menu')
      assert.equal(await button(page, '取消固定').count(), 1)
      await open()
      await button(panel, '恢复默认').click()
      await button(panel, '保存设置').click()
      await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await close()
      assert.equal(personal.revision, 2)
      assert.equal(personal.settings.theme, 'dark')
      assert.equal(personal.settings.chatWidth, 90)
      assert.deepEqual(personal.settings.statusFields, [
        'model',
        'effort',
        'git',
        'context',
        'quota',
        'connection',
        'permission',
        'resetTime',
        'resetCountdown',
      ])
      assert.deepEqual(personal.settings.mutedSessions, [])
      assert.deepEqual(personal.settings.sessionMenuActions, ['plan', 'goal', 'children', 'copyResume'])
      assert.deepEqual(personal.settings.sessionMenuOrder, [
        'pin',
        'rename',
        'mute',
        'copyId',
        'search',
        'details',
        'plan',
        'goal',
        'children',
        'copyResume',
        'unarchive',
        'delete',
      ])
      assert.deepEqual(personal.settings.chatButtons, ['plan', 'terminal', 'planMode'])
      assert.equal(personal.settings.chatSwipeLeft, 'plan')
      assert.equal(personal.settings.planStageOrder, 'forward')
      assert.equal(await sort.inputValue(), 'message-oldest')
      assert.equal(await button(page, '取消固定').count(), 1)
      assert.deepEqual(
        ctx.writes.filter((path) => path.endsWith('/appearance')),
        ['/api/v2/appearance'],
      )
    },
    { terminal: true, personal },
  )
})

test('stage order keeps the current step and completion, reconciles each rejected edit once and drops obsolete progress', async () => {
  const personal = { revision: 1, settings: {} }
  const steps = ['completed', 'pending', 'inProgress', 'completed', 'pending'].map((status, i) => ({
    status,
    step: '原始阶段 ' + (i + 1),
  }))
  const progress = { plan: { turnId: 'work', steps }, lastPlan: { turnId: 'past', steps } }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      // Corrupt only the pre-login local cache. The server response omits this field.
      await page.addInitScript(() =>
        window.addEventListener('DOMContentLoaded', () => {
          const key = 'codex-rc.appearance.v1'
          const saved = JSON.parse(localStorage.getItem(key))
          localStorage.setItem(key, JSON.stringify({ ...saved, planStageOrder: 'unknown' }))
        }),
      )
      Object.assign(ctx.a, { status: 'active', activeTurnId: 'work' })
      const { plan, toggle } = await setup(ctx, { progress })
      await toggle.click()
      const order = plan.getByRole('combobox', { name: '计划阶段顺序' })
      await order.waitFor()
      assert.equal(await order.inputValue(), 'reverse')
      await plan.getByText('上次阶段', { exact: true }).click()
      const logs = []
      page.on('request', (req) => {
        if (req.url().endsWith('/api/v2/appearance')) logs.push(req.method())
      })
      const ready = () => order.and(plan.locator('select:enabled')).waitFor()
      for (const [value, sequence] of [
        ['forward', [1, 2, 3, 4, 5]],
        ['unfinished', [3, 2, 5, 1, 4]],
        ['reverse', [5, 4, 3, 2, 1]],
      ]) {
        const previous = await order.inputValue()
        logs.length = 0
        const blocked = Promise.withResolvers()
        await page.route('**/api/v2/appearance', (route) => blocked.resolve(route), { times: 1 })
        await order.selectOption(value)
        const failure = await heldRoute(blocked)
        assert.equal(failure.request().postDataJSON().settings.planStageOrder, value)
        assert.ok(await order.isDisabled())
        await failure.fulfill({ status: 409, json: { detail: '设置已变更' } })
        await ready()
        assert.deepEqual(logs, ['PUT', 'GET'])
        assert.equal(await order.inputValue(), previous)
        await order.selectOption(value)
        await ready()
        assert.deepEqual(logs, ['PUT', 'GET', 'PUT'])
        assert.equal(personal.settings.planStageOrder, value)
        assert.equal(await plan.getByText('当前阶段 3', { exact: true }).count(), 1)
        assert.equal(await plan.getByText('已完成 2 / 5', { exact: true }).count(), 1)
        for (const name of ['本轮阶段', '上次阶段']) {
          const list = plan.getByRole('list', { name, exact: true })
          assert.deepEqual(
            await list.locator('li p').allTextContents(),
            sequence.map((n) => '原始阶段 ' + n),
          )
          assert.deepEqual(
            await list.locator('[aria-current=step] strong').allTextContents(),
            name === '本轮阶段' ? ['阶段 3'] : [],
          )
        }
      }
      progress.plan.turnId = 'obsolete'
      await button(plan, '刷新').click()
      await plan.getByText('尚未收到本轮阶段进度。', { exact: true }).waitFor()
      assert.equal(await plan.getByRole('progressbar').count(), 0)
      assert.equal(await plan.getByRole('list', { name: '本轮阶段' }).count(), 0)
      assert.equal(await plan.locator('[aria-current=step]').count(), 0)
      assert.deepEqual(ctx.commandWrites, [])
    },
    { personal },
  )
})

for (const destination of ['plan', 'menu']) {
  const profile = { ...phone, personal: { revision: 1, settings: { chatSwipeLeft: destination } } }
  test(
    'W07-039/044/428 selection, scrolling, edge and multi-touch abort the ' + destination + ' gesture',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page } = ctx
        const { input, details, actions, reports, settled } = await setup(ctx)
        const transcript = page.locator('.transcript')
        const absent = async (reason) => {
          await settled()
          assert.equal(await page.locator('.session-layers').count(), 0, reason)
          assert.equal(await input.inputValue(), draft)
          assert.deepEqual(
            [details, reports, actions, ctx.commandWrites, ctx.interactionWrites],
            [[], [], [], [], []],
          )
        }
        await swipe(transcript, phone.viewport.width - 5, -195)
        await absent('system edge')
        await transcript.evaluate((el) => {
          const selection = getSelection()
          selection.selectAllChildren(el)
          if (selection.isCollapsed) throw new Error('Missing selection')
        })
        await swipe(transcript, 265, -195)
        await absent('selection')
        await transcript.evaluate((el) => {
          getSelection().removeAllRanges()
          const box = document.createElement('div')
          box.id = 'overflow-fixture'
          box.style.cssText = 'width:48px;overflow-x:auto;white-space:nowrap'
          box.textContent = 'scrollable'.repeat(20)
          el.appendChild(box)
          if (box.scrollWidth <= box.clientWidth) throw new Error('Missing scroll range')
        })
        const scroll = transcript.locator('#overflow-fixture')
        await swipe(scroll, 265, -195)
        await scroll.evaluate((el) => el.remove())
        await absent('horizontal scroll')
        await swipe(transcript, 265, -195, 0, 'hold')
        await page.locator('.session-layers[inert]').waitFor()
        await transcript.evaluate((el) => {
          const event = new Event('touchmove', { bubbles: true, cancelable: true })
          Object.defineProperty(event, 'touches', {
            value: [7, 8].map((identifier) => ({ identifier, clientX: 60, clientY: 200 })),
          })
          el.dispatchEvent(event)
        })
        await absent('two fingers')
        await swipe(transcript, 265, -195, 0, 'touchcancel')
        await absent('touchcancel')
      }, profile),
  )
  test(
    'W07-040/045/091/092/429 releasing the ' + destination + ' preview after switching targets cannot commit',
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page } = ctx
        const { input, header, details, reports, actions, settled } = await setup(ctx)
        await swipe(header, 270, -200, 0, 'hold')
        const layers = page.locator('.session-layers[inert]')
        await layers.waitFor()
        const controls = await layers.locator('button').evaluateAll((elements) =>
          elements.map((el) => {
            el.focus()
            return document.activeElement === el
          }),
        )
        assert.ok(controls.length && controls.every((focused) => !focused))
        await ctx
          .sessionRow('项目 B')
          .locator('.thread-row')
          .evaluate((el) => el.click())
        await page.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
        await settled()
        await header.evaluate((el) => {
          const event = new Event('touchend', { bubbles: true, cancelable: true })
          Object.defineProperties(event, {
            touches: { value: [] },
            changedTouches: { value: [{ identifier: 7, clientX: 70, clientY: 200 }] },
          })
          el.dispatchEvent(event)
        })
        await settled()
        assert.equal(await page.locator('.session-layers').count(), 0)
        assert.equal(await input.inputValue(), '')
        await ctx
          .sessionRow('项目 A')
          .locator('.thread-row')
          .evaluate((el) => el.click())
        await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
        // The chat heading switches before the per-thread draft is restored.
        await page.waitForFunction(
          (draft) => document.querySelector('textarea[aria-label="会话消息输入"]')?.value === draft,
          draft,
        )
        assert.equal(await input.inputValue(), draft)
        assert.deepEqual(
          [details, reports, actions, ctx.commandWrites, ctx.interactionWrites],
          [[], [], [], [], []],
        )
      }, profile),
  )
}
