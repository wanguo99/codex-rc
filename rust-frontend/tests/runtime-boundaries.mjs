// Run against the built assets with node --test tests/runtime-boundaries.mjs.
// All HTTP and event traffic below stays inside the synthetic workspace fixture.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fixtureDeployment } from './fixture-deployment.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const phone = { hasTouch: true, viewport: { width: 390, height: 844 } }
const button = (page, name) => page.getByRole('button', { name, exact: true })
const editor = (page) => page.getByLabel('会话消息输入', { exact: true })

async function start(ctx) {
  const { page, controls } = ctx
  page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await controls.waitForLiveSelection('east', 'shared')
  await editor(page).waitFor()
}

function noOperations(ctx) {
  assert.deepEqual(ctx.commandWrites, [])
  assert.deepEqual(ctx.interactionWrites, [])
  assert.deepEqual(ctx.lifecycleWrites, [])
}

test('W01-019 the deployed character limit reaches the editor and blocks excess input before dispatch', () =>
  withWorkspaceFixture(
    async (ctx) => {
      await start(ctx)
      const { page } = ctx
      const input = editor(page)
      const send = button(page, '发送')
      const text = '合成文本😀'
      await input.fill(text)
      const warning = page.getByText('上限 4 字，已超出 1 字。', { exact: true })
      await warning.waitFor()
      assert.equal(await input.getAttribute('aria-invalid'), 'true')
      assert.ok(await send.isDisabled())
      await input.press('Enter')
      assert.equal(await input.inputValue(), text)
      await input.fill('  合成文😀  ')
      await warning.waitFor({ state: 'detached' })
      assert.equal(await input.getAttribute('aria-invalid'), 'false')
      assert.ok(await send.isEnabled())
      noOperations(ctx)
    },
    { deployment: () => fixtureDeployment({ messageLimits: { messageChars: 4 } }) },
  ))

function announce(ctx, revision) {
  ctx.controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision }))
}

async function afterEvents(ctx, text) {
  // A transcript reset on the same socket proves that earlier events have been
  // delivered. Retain the original liveSelection object to detect any resubscribe.
  const selected = ctx.controls.liveSelection
  sendLiveFrame(ctx.controls, true, [
    {
      id: 'turn',
      status: 'inProgress',
      items: [{ id: 'boundary', type: 'agentMessage', status: 'inProgress', text }],
    },
  ])
  await ctx.page.locator('.transcript').getByText(text, { exact: true }).waitFor()
  assert.equal(ctx.controls.liveSelection, selected)
}

test('W22-013 accept the maximum safe revision once and reject overflow and duplicates', () => {
  const personal = { revision: 1, settings: { theme: 'light' } }
  return withWorkspaceFixture(
    async (ctx) => {
      await start(ctx)
      const { page, controls } = ctx
      const selected = controls.liveSelection
      const reads = []
      await page.route('**/api/v2/appearance', (route) => {
        reads.push(route.request().method())
        return route.fallback()
      })
      const max = Number.MAX_SAFE_INTEGER
      announce(ctx, max + 1)
      await afterEvents(ctx, '非法修订后的有效正文')
      assert.deepEqual(reads, [])
      Object.assign(personal, { revision: max, settings: { theme: 'dark' } })
      announce(ctx, max)
      await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
      assert.deepEqual(reads, ['GET'])
      for (const value of [max - 1, max, max + 1]) announce(ctx, value)
      await afterEvents(ctx, '重复修订后的有效正文')
      assert.deepEqual(reads, ['GET'])
      assert.equal(controls.liveSelection, selected)
      noOperations(ctx)
    },
    { personal },
  )
})

async function plan(ctx) {
  const { page, a, versions } = ctx
  Object.assign(a, { status: 'active', activeTurnId: 'work' })
  const steps = ['completed', 'inProgress', 'pending'].map((status, i) => ({ status, step: '检查 ' + i }))
  await page.route('**/targets/east/threads/shared/details*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        epoch: versions.east.epoch,
        threadId: 'shared',
        thread: a,
        plan: { turnId: 'work', steps },
      },
    }),
  )
  await start(ctx)
  await editor(page).fill('订阅连续性草稿')
  await button(page.locator('.chat-header'), '工作计划').click()
  const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
  await panel.getByText('当前阶段 2').waitFor()
  const order = panel.getByRole('combobox', { name: '计划阶段顺序' })
  const first = panel.getByRole('list', { name: '本轮阶段' }).locator('li strong').first()
  return { panel, order, first }
}

test('W22-224 only plan order changes across two devices without replacing the live subscription', async () => {
  const personal = { revision: 1, settings: { chatWidth: 64 } }
  await withWorkspaceFixture(
    async (desktop) => {
      const { controls, page } = desktop
      const { panel, order, first } = await plan(desktop)
      // Seed the complete settings through the real editor, then compare every
      // field on the next device's PUT instead of assuming client defaults.
      await order.selectOption('forward')
      await first.filter({ hasText: '阶段 1' }).waitFor()
      const before = structuredClone(personal)
      const selected = controls.liveSelection
      const socket = controls.eventSocket
      await withWorkspaceFixture(
        async (mobile) => {
          const other = await plan(mobile)
          assert.equal(await other.order.inputValue(), 'forward')
          const reads = []
          await page.route('**/api/v2/appearance', (route) => {
            reads.push(route.request().method())
            return route.fallback()
          })
          await other.order.selectOption('unfinished')
          await other.first.filter({ hasText: '阶段 2' }).waitFor()
          assert.deepEqual(personal, {
            revision: before.revision + 1,
            settings: { ...before.settings, planStageOrder: 'unfinished' },
          })
          assert.equal(await first.textContent(), '阶段 1')
          announce(desktop, personal.revision)
          await first.filter({ hasText: '阶段 2' }).waitFor()
          assert.equal(await order.inputValue(), 'unfinished')
          announce(desktop, personal.revision)
          announce(desktop, before.revision)
          await button(panel, '关闭工作计划').click()
          await afterEvents(desktop, '排序切换后的有效正文')
          assert.deepEqual(reads, ['GET'])
          assert.equal(controls.eventSocket, socket)
          assert.equal(controls.liveSelection, selected)
          assert.equal(await editor(page).inputValue(), '订阅连续性草稿')
          noOperations(mobile)
          noOperations(desktop)
        },
        { ...phone, personal, deviceId: 'fixture-mobile' },
      )
    },
    { personal, deviceId: 'fixture-desktop' },
  )
})

async function notify(page, key, response) {
  const ticket = key.repeat(32)
  const path = '**/api/v2/notifications/open/' + ticket
  await page.route(path, (route) => route.fulfill(response), { times: 1 })
  const finished = page.waitForResponse(path)
  await page.evaluate((ticket) => {
    navigator.serviceWorker.dispatchEvent(
      new MessageEvent('message', {
        data: { type: 'rc-open-notice', ticket },
      }),
    )
  }, ticket)
  const read = await finished
  assert.equal(read.status(), response.status ?? 200)
  await read.finished()
}

test('W22-209 a mobile drawer rejects expired or absent notification targets until a valid lookup', () =>
  withWorkspaceFixture(async (ctx) => {
    await start(ctx)
    const { page, controls } = ctx
    const socket = controls.eventSocket
    const original = controls.liveSelection
    await editor(page).fill('通知前草稿')
    await button(page, '返回会话列表').tap()
    await button(page, '展开导航侧栏').tap()
    await controls.waitForLiveSelection(undefined, undefined)
    const cleared = controls.liveSelection
    assert.equal(cleared.scope, null)
    const drawer = page.locator('.rail-drawer')
    await drawer.waitFor()
    await notify(page, 'e', { status: 403, json: { detail: '无权使用通知' } })
    const refreshed = page.waitForResponse('**/targets/east/threads?*')
    await notify(page, 'a', { json: { target: 'east', thread: 'absent' } })
    await refreshed
    assert.ok(await drawer.isVisible())
    assert.equal(controls.liveSelection, cleared)
    await notify(page, 'v', { json: { target: 'east', thread: 'shared' } })
    await controls.waitForLiveSelection('east', 'shared')
    await page.locator('.workspace.mobile-chat').waitFor()
    assert.equal(controls.eventSocket, socket)
    assert.deepEqual(controls.liveSelection.scope, original.scope)
    assert.equal(controls.liveSelection.subscription, cleared.subscription + 1)
    assert.ok(await page.locator('main.chat').evaluate((el) => el.inert))
    await button(page, '关闭导航侧栏').tap()
    await drawer.waitFor({ state: 'detached' })
    assert.equal(await editor(page).inputValue(), '通知前草稿')
    noOperations(ctx)
  }, phone))

test('W02-026 a private 401 retires the old workspace then rebinds the same verified device once', (t) =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    await start(ctx)
    const original = controls.eventSocket
    const mounted = await page.locator('.workspace').elementHandle()
    const release = Promise.withResolvers()
    const identity = []
    const denied = []
    await page.route('**/api/v2/auth/session', async (route) => {
      identity.push(route.request().method())
      await release.promise
      return route.fallback()
    })
    await page.route(
      '**/api/v2/targets/east/threads/shared/details*',
      (route) => {
        denied.push(route.request().headers()['x-rc-device'])
        return route.fulfill({ status: 401, json: { detail: 'fixture recheck' } })
      },
      { times: 1 },
    )
    try {
      await button(page.locator('.chat-header'), '工作计划').click()
      await t.waitFor(() => assert.deepEqual(identity, ['GET']))
      await page.locator('.workspace').waitFor({ state: 'detached' })
      assert.equal(await mounted.evaluate((root) => root.isConnected), false)
      assert.equal(controls.eventSocket, original)
      assert.deepEqual(denied, ['fixture-device'])
      noOperations(ctx)
    } finally {
      release.resolve()
    }
    const target = ctx.sessionRow('项目 A').locator('.thread-row')
    await target.waitFor()
    await t.waitFor(() => assert.notEqual(controls.eventSocket, original))
    const read = page.waitForRequest('**/targets/east/threads/shared/control')
    await target.click()
    assert.equal((await read).headers()['x-rc-device'], 'fixture-device')
    await editor(page).waitFor()
    assert.equal(controls.mostSockets, 1)
    assert.deepEqual(identity, ['GET'])
    noOperations(ctx)
  }))
