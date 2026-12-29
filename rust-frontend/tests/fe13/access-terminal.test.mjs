import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
async function terminal(ctx) {
  const { page, sessionRow } = ctx
  page.setDefaultTimeout(6000)
  const controls = [],
    closed = new EventEmitter()
  let bytes = 0,
    connections = 0
  await page.routeWebSocket('**/api/v2/terminal', (ws) => {
    connections++
    let target
    ws.onClose(() => closed.emit('closed', target))
    ws.onMessage((data) => {
      if (typeof data !== 'string') {
        bytes += data.length
        return
      }
      const event = JSON.parse(data)
      if (event.type === 'resize') return
      if (event.type !== 'open') {
        controls.push(event.type)
        if (event.type === 'inspect') closed.emit('inspecting', event.targetId, event.threadId)
        return
      }
      target = event.targetId
      controls.push([event.type, event.targetId, event.threadId, event.epoch, event.slot, event.instance])
      ws.send(
        JSON.stringify({
          type: 'ready',
          user: 'fixture',
          host: 'fixture.invalid',
          port: 22,
          persistent: true,
          slot: 1,
          instances: { 1: 'a'.repeat(32) },
        }),
      )
    })
  })
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await ctx.controls.waitForLiveSelection('east', 'shared')
  const entry = button(page, 'SSH 终端')
  const pane = page.getByRole('region', { name: 'SSH 终端', includeHidden: true })
  const check = (events, total = 1) => {
    assert.deepEqual(controls, events)
    assert.equal(connections, total)
    assert.equal(bytes, 0)
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.settingsWrites], [[], [], []])
  }
  return { pane, entry, check, closed }
}

const open = ['open', 'east', 'shared', 'east-epoch', 0, undefined]
for (const change of ['restricted', 'epoch', 'revoked', 'logout']) {
  test('W23-005,014,059,060 retire a pane without ending a remote instance on ' + change, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, versions, targets } = ctx
        const { pane, entry, check, closed } = await terminal(ctx)
        await entry.click()
        await pane.locator('strong').filter({ hasText: 'fixture@fixture.invalid' }).waitFor()
        check([open])
        const closing = once(closed, 'closed', { signal: AbortSignal.timeout(9000) })
        if (change === 'logout') {
          await pane.getByLabel('收起终端').click()
          await page.getByRole('button', { name: /用户账户菜单$/ }).click()
          await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
          await page.getByRole('heading', { name: '登录工作台' }).waitFor()
        } else {
          const east = targets.find((target) => target.id === 'east')
          if (change === 'restricted') east.terminalRestricted = true
          else if (change === 'revoked') east.manageable = false
          else versions.east.epoch = 'new-east'
          versions.east.revision++
          versions.west.epoch = 'new-west'
          const roster = page.waitForResponse('**/api/v2/targets')
          ctx.publish()
          const fresh = (await (await roster).json()).items.find((target) => target.id === 'east')
          assert.equal(fresh.terminalRestricted, change === 'restricted')
          assert.equal(fresh.manageable, change !== 'revoked')
        }
        await Promise.all([closing, pane.waitFor({ state: 'detached' })])
        if (change === 'restricted') {
          await entry.click()
          await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
        }
        check([open, 'close'])
      },
      { terminal: true },
    ),
  )
}

async function restrictEast(ctx, { preservePeer = false } = {}) {
  const { targets, page, versions } = ctx
  targets.find((row) => row.id === 'east').terminalRestricted = true
  versions.east.revision++
  // The live directory otherwise coalesces same-epoch events for six seconds.
  if (!preservePeer) versions.west.epoch = 'reconnected-west'
  const changed = page.waitForResponse('**/api/v2/targets')
  ctx.publish()
  const published = (await (await changed).json()).items.find((row) => row.id === 'east')
  assert.ok(published.terminalRestricted)
  assert.deepEqual(
    [published.manageable, published.configRevision, published.connectionState, versions.east.epoch],
    [true, 1, 'online', 'east-epoch'],
  )
}

test('W23-005,014 terminal restriction cancels a handshake before the delayed component can open an SSH pane', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { pane, entry, check, closed } = await terminal(ctx)
      const gate = Promise.withResolvers()
      const chunk = '**/assets/SshTerminal-*.js'
      await page.route(chunk, async (route) => {
        await gate.promise
        return route.continue()
      })
      try {
        const loading = page.waitForRequest(chunk)
        await entry.click()
        await loading
        const shell = page.getByText('正在打开 SSH 终端…', { exact: true })
        await shell.waitFor()
        const closing = once(closed, 'closed', { signal: AbortSignal.timeout(8000) })
        await restrictEast(ctx)
        await Promise.all([closing, shell.waitFor({ state: 'detached' })])
        await ctx.controls.waitForLiveSelection('east', 'shared')
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        const loaded = page.waitForResponse(chunk)
        gate.resolve()
        await (await loaded).finished()
        await entry.click()
        await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
        assert.equal(await pane.count(), 0)
        check([])
      } finally {
        gate.resolve()
      }
    },
    { terminal: true },
  ))

test('W23-014,016 old slot metadata disappears when a connected target becomes control-only', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      ctx.a.terminalSlots = [
        { slot: 1, instance: 'c'.repeat(32), state: 'active', confirmedAt: 1700000000000 },
      ]
      const { entry, check } = await terminal(ctx)
      const summary = async () => {
        const group = commonSessionActions(await openSessionMenu(page))
        await group.waitFor()
        return group.locator('.terminal-summary')
      }
      await (await summary()).waitFor()
      await button(page, '关闭会话管理').click()
      await restrictEast(ctx)
      await entry.click()
      await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
      assert.equal(await (await summary()).count(), 0)
      await button(page, '关闭会话管理').click()
      check([], 0)
    },
    { terminal: true },
  ))

test('W23-014 removing access to a hidden pane preserves its peer with the same raw thread ID', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { entry, pane, closed, check } = await terminal(ctx)
      const visible = page.getByRole('region', { name: 'SSH 终端' })
      const peer = ['open', 'west', 'shared', 'west-epoch', 0, undefined]
      await entry.click()
      await visible.getByText('fixture@fixture.invalid', { exact: false }).first().waitFor()
      await visible.getByLabel('收起终端').click()
      await ctx.sessionRow('项目 B').locator('.thread-row').click()
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      await entry.click()
      await visible.getByText('fixture@fixture.invalid', { exact: false }).first().waitFor()
      assert.equal(await pane.count(), 2)
      check([open, peer], 2)
      const closing = once(closed, 'closed', { signal: AbortSignal.timeout(8000) })
      await restrictEast(ctx, { preservePeer: true })
      assert.deepEqual(await closing, ['east'])
      assert.equal(await pane.count(), 1)
      assert.ok(await visible.isVisible())
      check([open, peer, 'close'], 2)
      await visible.getByLabel('收起终端').click()
      await ctx.sessionRow(ctx.a.title).locator('.thread-row').click()
      await entry.click()
      await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
      await ctx.sessionRow('项目 B').locator('.thread-row').click()
      await entry.click()
      await visible.waitFor()
      check([open, peer, 'close'], 2)
    },
    { terminal: true },
  ))

test('W23-014,054,059 revoking terminal access clears all panes on the target and ignores a late synthetic paste', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const { entry, pane, closed, check } = await terminal(ctx)
      const visible = page.getByRole('region', { name: 'SSH 终端' })
      const auxiliary = ['open', 'east', 'auxiliary-id', 'east-epoch', 0, undefined]
      await entry.click()
      await visible.locator('strong').filter({ hasText: 'fixture@fixture.invalid' }).waitFor()
      await visible.getByLabel('收起终端').click()
      await ctx.sessionRow('辅助项目').locator('.thread-row').click()
      await page.locator('.chat-heading').getByText('辅助项目', { exact: true }).waitFor()
      await entry.click()
      await visible.locator('strong').filter({ hasText: 'fixture@fixture.invalid' }).waitFor()
      assert.equal(await pane.count(), 2)
      check([open, auxiliary], 2)
      await page.evaluate(() => {
        Object.defineProperty(navigator, 'clipboard', {
          configurable: true,
          value: {
            readText: () =>
              new Promise((resolve) => {
                window.finishPaste = () => resolve('synthetic')
              }),
          },
        })
      })
      await button(visible, '粘贴').click()
      await page.waitForFunction(() => !!window.finishPaste)
      const targets = []
      closed.on('closed', (target) => targets.push(target))
      await restrictEast(ctx)
      await pane.first().waitFor({ state: 'detached' })
      await page.evaluate(async () => {
        window.finishPaste()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      assert.deepEqual(targets, ['east', 'east'])
      assert.equal(await pane.count(), 0)
      await entry.click()
      await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
      check([open, auxiliary, 'close', 'close'], 2)
    },
    { terminal: true },
  ))

test('W23-014,016 withdrawing terminal access cancels a status check while the session menu stays open', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      ctx.a.terminalSlots = [
        { slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1700000000000 },
      ]
      const { closed, check, pane } = await terminal(ctx)
      const group = commonSessionActions(await openSessionMenu(page))
      const summary = group.locator('.terminal-summary')
      const inspecting = once(closed, 'inspecting', { signal: AbortSignal.timeout(7000) })
      await summary.click()
      assert.deepEqual(await inspecting, ['east', 'shared'])
      await summary.filter({ hasText: /正在核对终端/ }).waitFor()
      const cancelled = once(closed, 'closed', { signal: AbortSignal.timeout(7000) })
      await restrictEast(ctx)
      await Promise.all([cancelled, summary.waitFor({ state: 'detached' })])
      assert.ok(await group.isVisible())
      assert.equal(await pane.count(), 0)
      assert.equal(await page.getByText('终端状态未知，已保留上次记录。').count(), 0)
      check(['inspect'])
    },
    { terminal: true },
  ))
