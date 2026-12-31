import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import test from 'node:test'
import {
  captureRoster,
  duringEvent,
  holdOldRoster,
  observeRosterEvents,
  publishRoster,
} from './terminal-roster.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
async function terminal(ctx, { initialTarget = 'east', inventory } = {}) {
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
        if (event.type === 'inspect') {
          closed.emit('inspecting', event.targetId, event.threadId)
          if (inventory) ws.send(JSON.stringify({ type: 'inventory', slots: inventory }))
        }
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
  await observeRosterEvents(page)
  ctx.updateAttention(false, undefined, false)
  const initialTitle = initialTarget === 'east' ? '项目 A' : '项目 B'
  await loginWorkspace(ctx, { expectedRows: initialTarget === 'east' ? 3 : 1, initialTitle })
  await sessionRow(initialTitle).locator('.thread-row').click()
  await ctx.controls.waitForLiveSelection(initialTarget, 'shared')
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
async function retire(ctx, change, t, order) {
  const { page, versions, targets } = ctx
  const trace = captureRoster(t, page)
  const { pane, entry, check, closed } = await terminal(ctx)
  await entry.click()
  await pane.locator('strong').filter({ hasText: 'fixture@fixture.invalid' }).waitFor()
  check([open])
  const finish = order && (await holdOldRoster(ctx, order))
  const result = await duringEvent(closed, 'closed', 9000, async () => {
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
      const fresh = await publishRoster(ctx, trace)
      assert.equal(fresh.terminalRestricted, change === 'restricted')
      assert.equal(fresh.manageable, change !== 'revoked')
      assert.equal(fresh.configRevision, 1)
      if (finish) {
        await finish()
        trace.check(order)
      }
    }
    await pane.waitFor({ state: 'detached' })
  })
  assert.deepEqual(result, ['east'])
  if (change === 'restricted') {
    await entry.click()
    await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
  }
  check([open, 'close'])
}

for (const change of ['restricted', 'epoch', 'revoked', 'logout']) {
  test('W23-005,014,059,060 retire a pane without ending a remote instance on ' + change, (t) =>
    withWorkspaceFixture((ctx) => retire(ctx, change, t), { terminal: true }),
  )
}

for (const order of ['before', 'after']) {
  test('W23-014 · an old H045 arrives ' + order + ' the revocation response', (t) =>
    withWorkspaceFixture((ctx) => retire(ctx, 'revoked', t, order), { terminal: true }),
  )
}

test('W23-014 · a failed H045 dispatched before E04 delivery cannot own the epoch check', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, publish } = ctx
      await page.route('**/api/v2/targets', (route) =>
        route.request().headers()['x-fe13-prior'] ? route.abort() : route.fallback(),
      )
      // The Node listener is armed, but the browser is still on the old epoch.
      ctx.publish = async () => {
        const failed = await page.evaluate(() =>
          fetch('/api/v2/targets', {
            headers: { 'x-fe13-prior': '1', 'x-rc-device': 'fixture-device' },
          }).then(
            () => false,
            () => true,
          ),
        )
        assert.equal(failed, true)
        publish()
      }
      await retire(ctx, 'epoch', t)
    },
    { terminal: true },
  ))

test('W23-014 · a stale H045 cannot satisfy a missing read or strand the close listener', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, targets } = ctx
      const trace = captureRoster(t, page)
      const { closed, check } = await terminal(ctx)
      const finish = await holdOldRoster(ctx, 'missing')
      targets.find((target) => target.id === 'east').manageable = false
      ctx.versions.east.revision++
      ctx.versions.west.epoch = 'new-west'
      await assert.rejects(
        duringEvent(closed, 'closed', 9000, () => publishRoster(ctx, trace)),
        { name: 'TimeoutError' },
      )
      await finish()
      trace.check('missing')
      assert.equal(closed.listenerCount('closed'), 0)
      check([], 0)
    },
    { terminal: true },
  ))

async function restrictEast(ctx, { preservePeer = false } = {}) {
  const { targets, page, versions } = ctx
  targets.find((row) => row.id === 'east').terminalRestricted = true
  versions.east.revision++
  // The live directory otherwise coalesces same-epoch events for six seconds.
  if (!preservePeer) versions.west.epoch = 'reconnected-west'
  const published = await publishRoster(ctx)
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
        await duringEvent(closed, 'closed', 8000, async () => {
          await restrictEast(ctx)
          await shell.waitFor({ state: 'detached' })
        })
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
      const closing = await duringEvent(closed, 'closed', 8000, () =>
        restrictEast(ctx, { preservePeer: true }),
      )
      assert.deepEqual(closing, ['east'])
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
      const inspecting = await duringEvent(closed, 'inspecting', 7000, () => summary.click())
      assert.deepEqual(inspecting, ['east', 'shared'])
      await summary.filter({ hasText: /正在核对终端/ }).waitFor()
      await duringEvent(closed, 'closed', 7000, async () => {
        await restrictEast(ctx)
        await summary.waitFor({ state: 'detached' })
      })
      assert.ok(await group.isVisible())
      assert.equal(await pane.count(), 0)
      assert.equal(await page.getByText('终端状态未知，已保留上次记录。').count(), 0)
      check(['inspect'])
    },
    { terminal: true },
  ))

for (const state of ['active', 'ended', 'absent', 'invalid']) {
  test('W23-016/369 control-only target never inspects its catalog summary: ' + state, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        if (state !== 'absent')
          ctx.a.terminalSlots = [{ slot: 1, instance: 'c'.repeat(32), state, confirmedAt: 1700000000000 }]
        const { entry, pane, check } = await terminal(ctx)
        const group = commonSessionActions(await openSessionMenu(page))
        await group.waitFor()
        const summary = group.locator('.terminal-summary')
        if (state === 'active') {
          await summary.waitFor()
          assert.match(await summary.innerText(), /终端 ×1 · 运行中 · 上次确认/)
          assert.equal(await summary.isEnabled(), true)
          await summary.click()
          await summary.press('Enter')
          await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => done())))
          assert.equal(await summary.getAttribute('aria-busy'), 'false')
          assert.ok(await summary.isEnabled())
        } else assert.equal(await summary.count(), 0)
        await button(page, '关闭会话管理').click()
        await entry.click()
        await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。', { exact: true }).waitFor()
        assert.equal(await pane.count(), 0)
        check([], 0)
      },
      { terminal: true, controlOnly: 'east' },
    ),
  )
}

for (const change of ['offline', 'unmanaged', 'epoch', 'configuration', 'same grant']) {
  test('W23-014/369 only a withdrawn grant suppresses the original catalog summary: ' + change, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, targets, versions } = ctx
        const east = targets.find((row) => row.id === 'east')
        const firstVisit = change === 'offline' || change === 'unmanaged'
        if (change === 'offline') east.connectionState = 'offline'
        if (change === 'unmanaged') east.manageable = false
        const { check, pane, entry } = await terminal(ctx, { initialTarget: firstVisit ? 'west' : 'east' })
        if (!firstVisit) {
          await restrictEast(ctx)
          await entry.click()
          await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
        }
        east.terminalRestricted = true
        east.manageable = true
        east.connectionState = 'online'
        if (change === 'epoch') versions.east.epoch = 'second-east'
        if (change === 'configuration') east.configRevision++
        ctx.a.title = '重新核验的目录'
        ctx.a.terminalSlots = [
          { slot: 1, instance: 'd'.repeat(32), state: 'idle', confirmedAt: 1700000000200 },
        ]
        versions.east.revision++
        versions.west.epoch = 'second-west'
        ctx.publish()
        await ctx.sessionRow(ctx.a.title).locator('.thread-row').click()
        await page.waitForFunction(
          ({ epoch, revision }) => {
            const selected = history.state?.codexRcOpenSession
            return selected?.epoch === epoch && selected.revision === revision && selected.account
          },
          { epoch: versions.east.epoch, revision: east.configRevision },
        )
        const group = commonSessionActions(await openSessionMenu(page))
        await group.waitFor()
        const summary = group.locator('.terminal-summary')
        if (change === 'same grant') assert.equal(await summary.count(), 0)
        else {
          await summary.waitFor()
          assert.match(await summary.innerText(), /终端 ×1 · 前台空闲 · 上次确认/)
          await summary.click()
          assert.equal(await summary.getAttribute('aria-busy'), 'false')
        }
        await button(page, '关闭会话管理').click()
        await entry.click()
        await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
        assert.equal(await pane.count(), 0)
        check([], 0)
      },
      { terminal: true },
    ),
  )
}

const slot = { slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1700000000000 }
const observed = { ...slot, state: 'idle', confirmedAt: slot.confirmedAt + 1000 }

for (const change of ['epoch', 'configuration', 'account', 'regrant']) {
  test('W23-014/015/369 a confirmed label survives a restriction but cannot cross ' + change, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, versions, targets, preferences } = ctx
        ctx.a.terminalSlots = [slot]
        const { check, pane, entry } = await terminal(ctx, { inventory: [observed] })
        const summary = async () => {
          const group = commonSessionActions(await openSessionMenu(page))
          await group.waitFor()
          return group.locator('.terminal-summary')
        }
        const label = await summary()
        await label.filter({ hasText: '运行中' }).click()
        await label.filter({ hasText: '前台空闲' }).waitFor()
        const confirmed = await label.innerText()
        await button(page, '关闭会话管理').click()
        check(['inspect'])
        delete ctx.a.terminalSlots
        await restrictEast(ctx)
        await entry.click()
        await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
        const saved = await summary()
        assert.equal(await saved.innerText(), confirmed)
        await saved.click()
        await saved.press('Space')
        assert.equal(await saved.getAttribute('aria-busy'), 'false')
        assert.equal(await saved.innerText(), confirmed)
        await button(page, '关闭会话管理').click()
        check(['inspect'])
        const east = targets.find((row) => row.id === 'east')
        if (change === 'epoch') versions.east.epoch = 'second-east'
        if (change === 'configuration') east.configRevision++
        if (change === 'account') {
          preferences.east.scope = 'd'.repeat(64)
          versions.east.preferencesRevision = 1
        }
        if (change === 'regrant') east.terminalRestricted = false
        versions.east.revision++
        versions.west.epoch = 'fresh-west'
        ctx.a.title = '新目录原会话'
        ctx.publish()
        await ctx.sessionRow(ctx.a.title).locator('.thread-row').click()
        await page.waitForFunction(
          ({ epoch, revision, account }) => {
            const selected = history.state?.codexRcOpenSession
            return selected?.epoch === epoch && selected.revision === revision && selected.account === account
          },
          { epoch: versions.east.epoch, revision: east.configRevision, account: preferences.east.scope },
        )
        assert.equal(await (await summary()).count(), 0)
        await button(page, '关闭会话管理').click()
        assert.equal(await pane.count(), 0)
        check(['inspect'])
        if (change === 'regrant') {
          await entry.click()
          await pane.getByText('fixture@fixture.invalid', { exact: false }).first().waitFor()
          check(['inspect', open], 2)
        }
      },
      { terminal: true },
    ),
  )
}

for (const change of ['close', 'restricted', 'failed', 'ready']) {
  test('W23-027/029/030/031/033 read-only inspection loads on demand: ' + change, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        ctx.a.terminalSlots = [slot]
        const gate = Promise.withResolvers()
        const chunk = '**/assets/inspect-*.js'
        let requests = 0
        await page.route(chunk, async (route) => {
          requests++
          await gate.promise
          if (change === 'failed') return route.abort()
          return route.continue()
        })
        try {
          const { check, entry, pane } = await terminal(ctx, { inventory: [observed] })
          const group = commonSessionActions(await openSessionMenu(page))
          const summary = group.locator('.terminal-summary')
          await summary.filter({ hasText: '运行中' }).waitFor()
          assert.equal(requests, 0)
          const loading = page.waitForRequest(chunk)
          await summary.click()
          await loading
          await summary.filter({ hasText: '正在核对终端' }).waitFor()
          assert.ok(await summary.isDisabled())
          await summary.evaluate((el) => el.click())
          check([], 0)
          if (change === 'close') await button(page, '关闭会话管理').click()
          if (change === 'restricted') await restrictEast(ctx)
          if (change === 'close' || change === 'restricted') await summary.waitFor({ state: 'detached' })
          const finished = change !== 'failed' && page.waitForResponse(chunk)
          gate.resolve()
          if (finished) await (await finished).finished()
          const error = page.getByText('终端状态未知，已保留上次记录。', { exact: true })
          if (change === 'close') {
            await openSessionMenu(page)
            await summary.filter({ hasText: '运行中' }).waitFor()
          } else if (change === 'restricted') {
            await button(page, '关闭会话管理').click()
            await entry.click()
            await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
          } else if (change === 'failed') {
            await error.waitFor()
            await summary.filter({ hasText: '状态未知' }).waitFor()
          } else await summary.filter({ hasText: '前台空闲' }).waitFor()
          if (change !== 'restricted') assert.ok(await summary.isEnabled())
          if (change !== 'failed') assert.equal(await error.count(), 0)
          assert.equal(await pane.count(), 0)
          assert.equal(requests, 1)
          if (change === 'ready') check(['inspect'])
          else check([], 0)
        } finally {
          gate.resolve()
        }
      },
      { terminal: true },
    ),
  )
}
