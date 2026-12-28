// Delay the view itself, before the existing W21 history pagination tests.
// Only synthetic fixture receipts are read. Never mark an operation reviewed.
import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const phone = { hasTouch: true, viewport: { width: 390, height: 820 } }
const chunk = '**/assets/OperationHistoryPanel-*.js'
const draft = '核对回执前的合成草稿'
const frames = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

async function scenario(ctx, outcome, mobile) {
  const { page, commandRecords, sessionRow } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  const item = {
    targetId: 'east',
    threadId: 'shared',
    reviewed: false,
    operationId: crypto.randomUUID(),
    action: 'settings',
    state: 'unknown',
  }
  commandRecords.push(item)
  const activate = (entry) => (mobile ? entry.tap() : entry.click())
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const trigger = button(page, '核对上次操作')
  const panel = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const loading = page.getByRole('dialog', { name: '正在加载会话操作', exact: true })
  const cancel = button(loading, '取消')
  const toast = page.getByText(/加载失败.*刷新/)
  const history = []
  const reviews = []
  const held = Promise.withResolvers()
  let loads = 0
  page.on('request', (r) => {
    const { pathname, searchParams } = new URL(r.url())
    if (pathname.endsWith('/operation-history'))
      history.push([r.method(), pathname, searchParams.get('threadId')])
    if (pathname.endsWith('/review')) reviews.push(r.method())
  })
  await page.route(chunk, async (route) => {
    loads++
    await held.promise
    return outcome === 'abort' ? route.abort('failed') : route.fallback()
  })
  try {
    await loginWorkspace(ctx)
    await activate(sessionRow('项目 A').locator('.thread-row'))
    await button(page, '核对操作').and(page.locator(':enabled')).waitFor()
    await editor.fill(draft)
    const workspace = await page.locator('.workspace').elementHandle()
    assert.equal(loads, 0)
    const [request, control] = await Promise.all([
      page.waitForRequest(chunk),
      page.waitForResponse('**/targets/east/threads/shared/control'),
      mobile ? trigger.tap() : trigger.press('Enter'),
    ])
    assert.ok(control.ok() && control.request().method() === 'GET')
    await cancel.and(page.locator(':focus')).waitFor()
    assert.deepEqual(history, [])
    assert.equal(await panel.count(), 0)
    let value = draft
    if (outcome === 'abort') {
      await page.waitForFunction(() =>
        [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => link.sheet),
      )
      await frames(page)
      const failed = page.waitForEvent('requestfailed', (r) => r === request)
      held.resolve()
      await failed
      await toast.waitFor()
      await loading.waitFor({ state: 'detached' })
      if (!mobile) await trigger.and(page.locator(':focus')).waitFor()
    } else {
      if (outcome === 'revoke') {
        const index = ctx.targets.findIndex((target) => target.id === 'east')
        assert.notEqual(index, -1)
        ctx.targets.splice(index, 1)
        // Match the new target list in the membership event.
        const { east, ...remaining } = ctx.versions
        assert.ok(east)
        ctx.controls.eventSocket.send(JSON.stringify({ type: 'targets.changed', targets: remaining }))
      } else if (outcome === 'escape') await page.keyboard.press('Escape')
      else await activate(cancel)
      await loading.waitFor({ state: 'detached' })
      if (outcome === 'revoke') {
        await sessionRow('项目 A').waitFor({ state: 'detached' })
        await activate(sessionRow('项目 B').locator('.thread-row'))
        await ctx.controls.waitForLiveSelection('west', 'shared')
        await editor.and(page.locator(':enabled')).waitFor()
        assert.equal(await editor.inputValue(), '')
        value = '同编号另一设备的独立草稿'
        await editor.fill(value)
        assert.equal(await trigger.count(), 0)
      } else if (!mobile) await trigger.and(page.locator(':focus')).waitFor()
      await activate(editor)
      await page.keyboard.press('End')
      await page.keyboard.insertText('等候')
      value += '等候'
      if (outcome === 'escape') await delay(2200)
      const arrived = page.waitForResponse(chunk)
      held.resolve()
      const response = await arrived
      assert.ok(response.ok())
      await page.evaluate(async (url) => {
        await import(url)
      }, response.url())
      await frames(page)
      assert.equal(await toast.count(), 0)
      assert.ok(await editor.evaluate((el) => el === document.activeElement))
    }
    assert.equal(loads, 1)
    assert.deepEqual(history, [])
    assert.equal(await page.getByRole('dialog').count(), 0)
    assert.ok(
      await workspace.evaluate((el) => el.isConnected && !sessionStorage.getItem('codex-rc.startup-retry')),
    )
    await activate(editor)
    assert.equal(await editor.inputValue(), value)
    await page.keyboard.press('End')
    await page.keyboard.insertText('继续')
    assert.equal(await editor.inputValue(), value + '继续')
    if (outcome === 'escape' || outcome === 'cancel') {
      await activate(trigger)
      await panel
        .locator('.operation-history-item')
        .filter({ hasText: item.operationId })
        .getByText('结果未知', { exact: true })
        .waitFor()
      assert.equal(await panel.getByLabel('操作记录连接').inputValue(), 'east')
      assert.ok(await panel.getByLabel('仅当前会话').isChecked())
      assert.deepEqual(history, [['GET', '/api/v2/targets/east/operation-history', 'shared']])
      await activate(button(panel, '关闭操作记录'))
      await panel.waitFor({ state: 'detached' })
    }
    assert.equal(item.state, 'unknown')
    assert.equal(item.reviewed, false)
    assert.deepEqual(
      [reviews, ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites],
      [[], [], [], []],
    )
  } finally {
    held.resolve()
  }
}

for (const [id, outcome, mobile] of [
  ['W21-006', 'abort', false],
  ['W21-169', 'abort', true],
  ['W21-006', 'escape', false],
  ['W21-169', 'cancel', true],
  ['W21-008', 'revoke', false],
]) {
  test(`${id} record panel ${outcome} before first history read · mobile=${mobile}`, () =>
    withWorkspaceFixture((ctx) => scenario(ctx, outcome, mobile), mobile ? phone : {}))
}
