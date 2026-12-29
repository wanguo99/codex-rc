import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { openSessionMenu, allSessionActions, commonSessionActions } from '../session-inspection.mjs'

const defaults = {
  sessionMenuOrder: [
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
  ],
  sessionMenuActions: ['plan', 'goal', 'children', 'copyResume'],
}
const custom = {
  sessionMenuOrder: [
    'goal',
    'mute',
    'details',
    'copyResume',
    'search',
    'plan',
    'rename',
    'copyId',
    'pin',
    'delete',
    'unarchive',
    'children',
  ],
  sessionMenuActions: ['copyId', 'unarchive', 'plan', 'details', 'goal'],
}
const button = (root, name) => root.getByRole('button', { name, exact: true })
const ids = (list) =>
  list.locator('[data-action]').evaluateAll((nodes) => nodes.map((node) => node.dataset.action))
const available = (list) => list.filter((key) => key !== 'unarchive')
const endpoint = '/api/v2/appearance'

async function openSettings(page) {
  await button(page, '系统设置').click()
  const dialog = page.getByRole('dialog', { name: '系统设置' })
  await dialog.getByRole('slider').waitFor()
  return dialog
}
async function closeSettings(dialog) {
  await button(dialog, '关闭设置').click()
  await dialog.waitFor({ state: 'detached' })
}
async function save(dialog) {
  const [response] = await Promise.all([
    dialog.page().waitForResponse((r) => r.url().endsWith(endpoint) && r.request().method() === 'PUT'),
    button(dialog, '保存设置').click(),
  ])
  assert.equal(response.status(), 200)
  await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  return response.request().postDataJSON()
}
async function menus(ctx, expected) {
  const { page, sessionRow } = ctx
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByRole('heading', { name: '项目 A', exact: true }).waitFor()
  const menu = await openSessionMenu(page)
  assert.deepEqual(await ids(await allSessionActions(menu)), available(expected.sessionMenuOrder))
  assert.deepEqual(await ids(commonSessionActions(menu)), available(expected.sessionMenuActions))
  await button(menu, '关闭会话管理').click()
  await menu.waitFor({ state: 'detached' })
}
async function login(ctx) {
  ctx.page.setDefaultTimeout(8000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
}
async function event(ctx, revision) {
  const received = ctx.page.waitForResponse(
    (r) => r.url().endsWith(endpoint) && r.request().method() === 'GET',
  )
  ctx.controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision }))
  const view = await (await received).json()
  assert.equal(view.revision, revision)
  return view.settings
}
const putCount = (ctx) => ctx.writes.filter((path) => path === endpoint).length

test('W24-098 two custom menu orders survive a normal save, reload, sign-in and a second device', async () => {
  const personal = {
    revision: 4,
    settings: { ...structuredClone(custom), planStageOrder: 'unfinished', theme: 'light' },
  }
  await withWorkspaceFixture(
    async (ctx) => {
      await login(ctx)
      const { page } = ctx
      await menus(ctx, custom)
      const first = await openSettings(page)
      await first.getByLabel('主题', { exact: true }).selectOption('dark')
      await first.getByRole('slider').fill('63')
      await first.getByRole('tab', { name: '交互', exact: true }).click()
      await first.getByRole('combobox', { name: '手机会话左滑' }).selectOption('menu')
      for (const name of ['工作计划按钮', 'SSH 终端按钮', 'Plan 模式开关'])
        await first.getByRole('switch', { name, exact: true }).uncheck()
      const body = await save(first)
      assert.equal(body.revision, 4)
      assert.equal(personal.revision, 5)
      assert.deepEqual(personal.settings, body.settings)
      assert.deepEqual(body.settings.sessionMenuActions, custom.sessionMenuActions)
      assert.deepEqual(body.settings.sessionMenuOrder, custom.sessionMenuOrder)
      assert.equal(body.settings.planStageOrder, 'unfinished')
      assert.equal(body.settings.chatWidth, 63)
      assert.deepEqual(body.settings.chatButtons, [])
      assert.equal(body.settings.chatSwipeLeft, 'menu')
      for (const key of ['width', 'railPinned', 'sessionSort']) assert.ok(!(key in body.settings))
      await closeSettings(first)
      await page.reload()
      await menus(ctx, custom)
      await page.getByRole('button', { name: /用户账户菜单$/ }).click()
      await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
      await page.getByLabel('用户名', { exact: true }).fill('fixture')
      await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
      await button(page, '登录').click()
      await menus(ctx, custom)
      await withWorkspaceFixture(
        async (peer) => {
          await login(peer)
          await menus(peer, custom)
          const draft = peer.page.getByLabel('会话消息输入')
          await draft.fill('peer draft')
          const panel = await openSettings(peer.page)
          assert.equal(await panel.getByRole('slider').inputValue(), '63')
          await panel.getByRole('slider').fill('72')
          const reset = await openSettings(page)
          await button(reset, '恢复默认').click()
          const final = await save(reset)
          assert.equal(final.revision, 5)
          assert.deepEqual(final.settings.sessionMenuOrder, defaults.sessionMenuOrder)
          assert.deepEqual(final.settings.sessionMenuActions, defaults.sessionMenuActions)
          assert.equal(final.settings.planStageOrder, 'unfinished')
          assert.deepEqual(final.settings.chatButtons, ['plan', 'terminal', 'planMode'])
          assert.equal(final.settings.chatSwipeLeft, 'plan')
          assert.equal(personal.revision, 6)
          await closeSettings(reset)
          assert.deepEqual(await event(peer, 6), final.settings)
          assert.equal(await panel.getByRole('slider').inputValue(), '72')
          await button(panel, '保存设置').click()
          await panel.getByRole('alert').filter({ hasText: '其他设备已修改设置' }).waitFor()
          assert.equal(await panel.getByRole('slider').inputValue(), '72')
          assert.equal(putCount(peer), 0)
          await closeSettings(panel)
          assert.equal(await draft.inputValue(), 'peer draft')
          await menus(peer, defaults)
          assert.deepEqual(peer.commandWrites, [])
        },
        { personal, terminal: true, deviceId: 'fixture-peer' },
      )
      await menus(ctx, defaults)
      assert.equal(putCount(ctx), 2)
      assert.equal(personal.revision, 6)
      assert.deepEqual(ctx.commandWrites, [])
    },
    { personal, terminal: true },
  )
})

test('W24-098 first save loses its receipt, reads once and never replays or confirms a newer edit', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      await login(ctx)
      const { page } = ctx
      const panel = await openSettings(page)
      const width = panel.getByRole('slider')
      await width.fill('67')
      const writes = []
      const calls = []
      const gate = Promise.withResolvers()
      await page.route('**/api/v2/appearance', async (route) => {
        const request = route.request()
        calls.push(request.method())
        if (request.method() !== 'PUT') return route.fallback()
        const body = request.postDataJSON()
        writes.push(body)
        // The server has committed before the device sees a transport failure.
        personal.revision = body.revision + 1
        personal.settings = body.settings
        await gate.promise
        await route.abort('failed')
      })
      try {
        await Promise.all([
          page.waitForRequest((r) => r.url().endsWith(endpoint) && r.method() === 'PUT'),
          button(panel, '保存设置').click(),
        ])
        await width.fill('78')
        ctx.controls.eventSocket.send(
          JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: 1 }),
        )
      } finally {
        gate.resolve()
      }
      await panel.getByRole('alert').filter({ hasText: '未确认保存' }).waitFor()
      assert.deepEqual(calls, ['PUT', 'GET'])
      assert.equal(writes[0].revision, 0)
      assert.equal(personal.revision, 1)
      assert.equal(personal.settings.chatWidth, 67)
      assert.equal(await width.inputValue(), '78')
      assert.equal(await panel.getByText('已保存', { exact: true }).count(), 0)
      await closeSettings(panel)
      const reopened = await openSettings(page)
      assert.equal(await reopened.getByRole('slider').inputValue(), '67')
      assert.equal(writes.length, 1)
      assert.deepEqual(ctx.commandWrites, [])
    },
    { personal },
  )
})

test('W22-013/115 W24-136/142 E08, foreground and reconnect each read once without replaying edits', async () => {
  const west = { target: 'west', threadId: 'shared' }
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      await login(ctx)
      const { page, sessionRow, controls } = ctx
      await sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      const input = page.getByLabel('会话消息输入')
      await input.fill('keep this draft')
      const muted = sessionRow('项目 B').getByLabel('已勿扰')
      const requests = []
      page.on('request', (r) => {
        if (r.url().endsWith(endpoint)) requests.push(r.method())
      })
      // The first remote save has no earlier account snapshot to build on.
      personal.revision = 1
      personal.settings = { ...custom, mutedSessions: [west], theme: 'dark' }
      await event(ctx, 1)
      await muted.waitFor()
      assert.equal(await sessionRow('项目 A').getByLabel('已勿扰').count(), 0)
      assert.deepEqual(requests, ['GET'])
      await menus(ctx, custom)
      controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision: 1 }))
      const visibility = (hidden) =>
        page.evaluate((hidden) => {
          Object.defineProperty(document, 'hidden', { value: hidden, configurable: true })
          Object.defineProperty(document, 'visibilityState', {
            value: hidden ? 'hidden' : 'visible',
            configurable: true,
          })
          document.dispatchEvent(new Event('visibilitychange'))
        }, hidden)
      await visibility(true)
      personal.revision = 2
      // A partial legacy response omits the complete menu and empties only shortcuts.
      personal.settings = { sessionMenuActions: [], mutedSessions: [], theme: 'light' }
      const foreground = page.waitForResponse('**/api/v2/appearance')
      await visibility(false)
      assert.equal((await (await foreground).json()).revision, 2)
      await muted.waitFor({ state: 'detached' })
      await menus(ctx, { ...custom, sessionMenuActions: [] })
      assert.deepEqual(requests, ['GET', 'GET'])
      const previous = controls.eventSocket
      const reconnect = page.waitForResponse('**/api/v2/appearance')
      await previous.close({ code: 1001 })
      // No E08 is sent for the change during the disconnected interval.
      personal.revision = 3
      personal.settings = { ...defaults, mutedSessions: [west], theme: 'dark' }
      assert.equal((await (await reconnect).json()).revision, 3)
      assert.notEqual(controls.eventSocket, previous)
      await muted.waitFor()
      await menus(ctx, defaults)
      assert.equal(await input.inputValue(), 'keep this draft')
      assert.deepEqual(requests, ['GET', 'GET', 'GET'])
      assert.equal(putCount(ctx), 0)
      assert.deepEqual(ctx.commandWrites, [])
    },
    { personal },
  )
})
