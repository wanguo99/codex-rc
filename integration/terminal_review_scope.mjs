// W23-038. The built Web talks only to its fixed, synthetic FE workspace fixture.
import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'
import test from 'node:test'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { commonSessionActions, openSessionMenu } from './session-inspection.mjs'

test('W23-038 remove both observations and one pending check on one target only', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, targets, versions, a, a2, b } = ctx
    const close = page.getByRole('button', { name: '关闭会话管理', exact: true })
    const closed = new EventEmitter()
    const frames = []
    let sockets = 0
    page.setDefaultTimeout(17000)
    const slot = (state, stamp) => ({
      slot: 2, instance: 'a'.repeat(32), state, confirmedAt: 1700000000000 + stamp,
    })
    for (const row of [a, a2, b]) row.terminalSlots = [slot('active', 0)]
    await page.routeWebSocket('**/api/v2/terminal', (ws) => {
      const order = ++sockets
      ws.onClose(() => closed.emit('closed-' + order))
      ws.onMessage((data) => {
        assert.equal(typeof data, 'string')
        const item = JSON.parse(data)
        frames.push([item.type, item.targetId, item.epoch, item.threadId])
        if (order < 4) ws.send(JSON.stringify({ type: 'inventory', slots: [slot('idle', order)] }))
      })
    })
    async function report(row) {
      if (await close.isVisible()) await close.click()
      await ctx.sessionRow(row.title).locator('.thread-row').click()
      const target = row === b ? 'west' : 'east'
      await page.waitForFunction(({ target, threadId }) => {
        const selected = history.state?.codexRcOpenSession
        return selected?.target === target && selected?.threadId === threadId
      }, { target, threadId: row.id })
      const section = commonSessionActions(await openSessionMenu(page))
      await section.waitFor()
      return section.locator('.terminal-summary')
    }
    const east = targets.find((row) => row.id === 'east')
    async function access(enabled) {
      east.manageable = enabled
      versions.east.revision++
      const roster = page.waitForResponse('**/api/v2/targets')
      ctx.publish()
      const response = (await (await roster).json()).items
      assert.equal(response.find((row) => row.id === 'east').manageable, enabled)
      assert.equal(response.find((row) => row.id === 'west').manageable, true)
    }
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const expected = []
    for (const row of [a, a2, b]) {
      const summary = await report(row)
      const target = row === b ? 'west' : 'east'
      const done = once(closed, 'closed-' + (sockets + 1), { signal: AbortSignal.timeout(9000) })
      await summary.filter({ hasText: '运行中' }).click()
      await Promise.all([done, summary.filter({ hasText: '前台空闲' }).waitFor()])
      expected.push(['inspect', target, versions[target].epoch, row.id])
      assert.deepEqual(frames, expected)
    }
    const pending = await report(a2)
    await pending.filter({ hasText: '前台空闲' }).click()
    await pending.filter({ hasText: '正在核对终端' }).waitFor()
    assert.equal(await pending.isDisabled(), true)
    const stopped = once(closed, 'closed-4', { signal: AbortSignal.timeout(19000) })
    for (const row of [a, a2, b]) delete row.terminalSlots
    await Promise.all([access(false), stopped, pending.waitFor({ state: 'detached' })])
    await (await report(b)).filter({ hasText: '前台空闲' }).waitFor()
    await close.click()
    a.title = '恢复主会话'
    a2.title = '恢复辅助会话'
    await access(true)
    for (const row of [a, a2]) assert.equal(await (await report(row)).count(), 0)
    await (await report(b)).filter({ hasText: '前台空闲' }).waitFor()
    expected.push(['inspect', 'east', versions.east.epoch, a2.id])
    assert.deepEqual(frames, expected)
    assert.equal(sockets, 4)
    assert.equal(await page.getByText('终端状态未知，已保留上次记录。', { exact: true }).count(), 0)
    assert.equal(await page.getByRole('region', { name: 'SSH 终端', includeHidden: true }).count(), 0)
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.settingsWrites], [[], [], []])
  }, { terminal: true }))

test('W23-031 only an explicit check opens the next target after cancellation', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, a, b, versions } = ctx
    const closed = new EventEmitter()
    const events = [], pages = new Set()
    let sockets = 0
    for (const row of [a, b])
      row.terminalSlots = [{ slot: 2, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1700000000000 }]
    await page.routeWebSocket('**/api/v2/terminal', (ws) => {
      const order = ++sockets
      ws.onClose(() => { events.push('close-' + order); closed.emit('close-' + order) })
      ws.onMessage((data) => {
        const item = JSON.parse(data)
        assert.deepEqual(Object.keys(item).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
        assert.match(item.pageId, /^[a-f0-9-]{36}$/)
        pages.add(item.pageId)
        events.push([item.type, item.targetId, item.threadId, item.epoch])
        if (order === 1) closed.emit('pending')
        else ws.send(JSON.stringify({ type: 'inventory', slots: [
          { slot: 2, instance: 'b'.repeat(32), state: 'idle', confirmedAt: 1700000001000 },
        ] }))
      })
    })
    const watch = (name) => once(closed, name, { signal: AbortSignal.timeout(9000) })
    async function choose(row, target) {
      await ctx.sessionRow(row.title).locator('.thread-row').click()
      await ctx.controls.waitForLiveSelection(target, row.id)
      const report = commonSessionActions(await openSessionMenu(page)).locator('.terminal-summary')
      await report.filter({ hasText: '运行中' }).waitFor()
      return report
    }
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    assert.equal(a.id, b.id)
    const east = await choose(a, 'east')
    const pending = watch('pending')
    await east.click()
    await Promise.all([pending, east.filter({ hasText: '正在核对终端' }).waitFor()])
    const cancelled = watch('close-1')
    await page.getByRole('button', { name: '关闭会话管理', exact: true }).click()
    const west = await choose(b, 'west')
    await cancelled
    const expected = [['inspect', 'east', a.id, versions.east.epoch], 'close-1']
    assert.deepEqual(events, expected)
    assert.equal(sockets, 1)
    const done = watch('close-2')
    await west.click()
    await Promise.all([done, west.filter({ hasText: '前台空闲' }).waitFor()])
    assert.deepEqual(events, [...expected, ['inspect', 'west', b.id, versions.west.epoch], 'close-2'])
    assert.equal(pages.size, 2)
    assert.equal(sockets, 2)
    assert.equal(await page.getByText('终端状态未知，已保留上次记录。', { exact: true }).count(), 0)
    assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.settingsWrites], [[], [], []])
  }, { terminal: true }))

for (const change of ['configuration', 'account']) {
  test('W23-014/015 retire one target menu and hidden pane on ' + change, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, a, a2, b, versions, targets, preferences } = ctx
      page.setDefaultTimeout(19000)
      const closed = new EventEmitter()
      const frames = [], releases = []
      let sockets = 0
      const call = (name) => page.getByRole('button', { name, exact: true })
      const panes = page.getByRole('region', { name: 'SSH 终端', includeHidden: true })
      const visible = page.getByRole('region', { name: 'SSH 终端' })
      const east = targets.find((row) => row.id === 'east')
      const epoch = versions.east.epoch
      const watch = (name) => once(closed, name, { signal: AbortSignal.timeout(20000) })
      a2.terminalSlots = [{ slot: 2, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1700000000000 }]
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        const order = ++sockets
        ws.onClose(() => { releases.push(order); closed.emit('closed-' + order) })
        ws.onMessage((data) => {
          const item = JSON.parse(data)
          if (item.type === 'resize') return
          frames.push([order, item.type, item.targetId, item.threadId, item.epoch, item.slot, item.instance])
          if (item.type === 'inspect') closed.emit('pending')
          if (item.type === 'open') ws.send(JSON.stringify({
            type: 'ready', user: 'fixture', host: 'fixture.invalid', port: 22, persistent: true,
            slot: 1, instances: { 1: (order > 2 ? 'b' : 'a').repeat(32) },
          }))
        })
      })
      const choose = async (row, target) => {
        if (await call('关闭会话管理').isVisible()) await call('关闭会话管理').click()
        await ctx.sessionRow(row.title).locator('.thread-row').click()
        await ctx.controls.waitForLiveSelection(target, row.id)
      }
      const openPane = async () => {
        await call('SSH 终端').click()
        await visible.locator('strong').filter({ hasText: 'fixture@fixture.invalid' }).waitFor()
        await visible.getByLabel('收起终端').click()
        await visible.waitFor({ state: 'hidden' })
      }
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      assert.equal(a.id, b.id)
      await choose(b, 'west')
      await openPane()
      await choose(a, 'east')
      await openPane()
      assert.equal(await panes.count(), 2)
      await choose(a2, 'east')
      const summary = commonSessionActions(await openSessionMenu(page)).locator('.terminal-summary')
      const pending = watch('pending')
      await summary.filter({ hasText: '运行中' }).click()
      await Promise.all([pending, summary.filter({ hasText: '正在核对终端' }).waitFor()])
      const released = [watch('closed-2'), watch('closed-3')]
      delete a2.terminalSlots
      if (change === 'configuration') east.configRevision++
      else {
        preferences.east.scope = 'd'.repeat(64)
        versions.east.preferencesRevision = 1
      }
      versions.east.revision++
      a2.title = '新的辅助会话'
      ctx.publish()
      await Promise.all([...released, summary.waitFor({ state: 'detached' })])
      assert.deepEqual([...releases].sort(), [2, 3])
      assert.equal(await panes.count(), 1)
      assert.equal(sockets, 3)
      await choose(a2, 'east')
      await page.waitForFunction(({ epoch, revision, account }) => {
        const state = history.state?.codexRcOpenSession
        return state?.epoch === epoch && state.revision === revision && state.account === account
      }, { epoch, revision: east.configRevision, account: preferences.east.scope })
      const group = commonSessionActions(await openSessionMenu(page))
      await group.waitFor()
      assert.equal(await group.locator('.terminal-summary').count(), 0)
      await choose(b, 'west')
      // The previous panel was East. Explicitly returning to West first
      // preconnects, then cancels the unused handshake on finding its live pane.
      const unused = watch('closed-4')
      await openPane()
      await unused
      assert.equal(sockets, 4)
      assert.equal(await panes.count(), 1)
      assert.deepEqual([...releases].sort(), [2, 3, 4])
      await choose(a, 'east')
      await openPane()
      assert.equal(sockets, 5)
      assert.deepEqual(frames, [
        [1, 'open', 'west', b.id, versions.west.epoch, 0, undefined],
        [2, 'open', 'east', a.id, epoch, 0, undefined],
        [3, 'inspect', 'east', a2.id, epoch, undefined, undefined],
        [2, 'close', undefined, undefined, undefined, undefined, undefined],
        [5, 'open', 'east', a.id, epoch, 0, undefined],
      ])
      assert.equal(await page.getByText('终端状态未知，已保留上次记录。', { exact: true }).count(), 0)
      assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.settingsWrites], [[], [], []])
    }, { terminal: true }))
}
