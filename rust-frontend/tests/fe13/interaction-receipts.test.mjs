import assert from 'node:assert/strict'
import test from 'node:test'
import { performance } from 'node:perf_hooks'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const operation = (targetId) => ({
  targetId,
  threadId: 'shared',
  operationId: crypto.randomUUID(),
  state: 'unknown',
  reviewed: false,
  action: 'interaction',
})
async function open(ctx) {
  const { page, commandRecords, sessionRow } = ctx
  page.setDefaultTimeout(9000)
  const original = operation('east')
  const other = operation('west')
  commandRecords.push(original, other)
  ctx.updateAttention(false, undefined, false)
  const writes = []
  page.on('request', (req) => {
    const path = new URL(req.url()).pathname
    if (req.method() !== 'GET' && /\/(responses|messages|review)$/.test(path)) writes.push(path)
  })
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await button(page, '核对上次操作').click()
  const panel = page.getByRole('dialog', { name: '会话操作记录' })
  const row = panel.locator('.operation-history-item').filter({ hasText: original.operationId })
  const submit = button(row, '已在原终端核对')
  await row.getByText('人工交互', { exact: true }).waitFor()
  await row.getByText('结果未知', { exact: true }).waitFor()
  assert.equal(await panel.locator('.operation-history-item').count(), 1)
  assert.equal(await panel.getByText(other.operationId, { exact: true }).count(), 0)
  const path = '/api/v2/targets/east/operations/' + original.operationId
  return { page, panel, original, other, path, row, submit, writes }
}

test('FE13.7 W21-058/059/063/066–072 interaction review checks object, action, operation and status before writing', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, panel, original, path, row, submit, writes } = await open(ctx)
      page.once('dialog', (dialog) => dialog.dismiss())
      await submit.click()
      assert.equal(original.reviewed, false)
      assert.deepEqual(writes, [])
      const alert = panel.getByRole('alert')
      for (const patch of [
        { targetId: 'west' },
        { threadId: 'auxiliary-id' },
        { operationId: crypto.randomUUID() },
        { action: 'message' },
        { reviewed: 'yes' },
        { state: 'submitting' },
        { state: 'awaiting_confirmation' },
      ]) {
        await page.route('**' + path, (route) => route.fulfill({ json: { ...original, ...patch } }), {
          times: 1,
        })
        page.once('dialog', (dialog) => dialog.accept())
        await Promise.all([page.waitForResponse('**' + path), submit.click()])
        await alert.waitFor()
        assert.match(await alert.innerText(), patch.state ? /操作仍在提交或等待确认/ : /操作记录范围不匹配/)
        assert.ok(await row.getByText('结果未知', { exact: true }).isVisible())
        assert.ok(await submit.isEnabled())
        assert.deepEqual(writes, [])
      }
      original.state = 'confirmed'
      page.once('dialog', (dialog) => dialog.accept())
      await submit.click()
      await row.getByText('已确认', { exact: true }).waitFor()
      assert.equal(await submit.count(), 0)
      assert.deepEqual(writes, [])
      assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
    },
    { holdVersions: () => true },
  ))

test('FE13.7 W21-060/061/075/172/173 a real late manual review remains unknown until refreshed', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, panel, original, path, row, submit, writes } = await open(ctx)
      const release = Promise.withResolvers()
      const review = path + '/review'
      await page.route('**' + review, async (route) => {
        await release.promise
        original.reviewed = true
        return route.fulfill({ json: original })
      })
      page.once('dialog', (dialog) => dialog.accept())
      try {
        const [request] = await Promise.all([page.waitForRequest('**' + review), submit.click()])
        assert.equal(request.method(), 'POST')
        assert.deepEqual(request.postDataJSON(), {})
        const start = performance.now()
        const refresh = button(panel, '刷新操作记录')
        const close = button(panel, '关闭操作记录')
        for (const item of [refresh, close, submit, panel.getByLabel('操作 ID')])
          assert.ok(await item.isDisabled())
        await page.keyboard.press('Escape')
        assert.ok(await panel.isVisible())
        await submit.evaluate((el) => el.click())
        await delay(12200)
        const elapsed = performance.now() - start
        assert.ok(elapsed >= 12000)
        t.diagnostic('Held the review receipt for ' + Math.round(elapsed) + ' ms')
        release.resolve()
        await panel.getByText(/连接或登录身份已变化/).waitFor()
        assert.ok(await row.getByText('结果未知', { exact: true }).isVisible())
        assert.ok(await submit.isEnabled())
        assert.ok(await close.isEnabled())
        assert.deepEqual(writes, [review])
        await refresh.click()
        await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
        assert.equal(await panel.getByRole('alert').count(), 0)
        assert.equal(await submit.count(), 0)
        assert.equal(original.state, 'unknown')
        assert.deepEqual(writes, [review])
        assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
      } finally {
        release.resolve()
      }
    },
    { holdVersions: () => true },
  ))

test('FE13.7 W21-012/026/074 changing targets retires the old request even when the thread IDs match', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, panel, other, original, row, writes } = await open(ctx)
      const old = '**/targets/east/operation-history*'
      const release = Promise.withResolvers()
      const returned = Promise.withResolvers()
      await page.route(old, async (route) => {
        await release.promise
        try {
          await route.fulfill({ json: { items: [original], nextCursor: null } })
        } finally {
          returned.resolve()
        }
      })
      try {
        await Promise.all([page.waitForRequest(old), button(panel, '刷新操作记录').click()])
        const target = panel.getByLabel('操作记录连接')
        await target.selectOption('west')
        await panel.getByText(other.operationId, { exact: true }).waitFor()
        release.resolve()
        await returned.promise
        await page.evaluate(
          () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
        )
        assert.equal(await target.inputValue(), 'west')
        assert.equal(await row.count(), 0)
        assert.equal(await panel.locator('.operation-history-item').count(), 1)
        assert.ok(await panel.getByText(other.operationId, { exact: true }).isVisible())
        assert.deepEqual(writes, [])
      } finally {
        release.resolve()
      }
    },
    { holdVersions: () => true },
  ))

test('FE13.7 W18-754/755 W21-003/004/005/159 a lost approval reply checks its original ID across a socket reconnect without resubmission', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, controls, commandRecords } = ctx
    page.setDefaultTimeout(13000)
    await loginWorkspace(ctx)
    await sessionRow('项目 B').locator('.thread-row').click()
    await controls.waitForLiveSelection('west', 'shared')
    const dock = page.locator('.interaction-dock')
    const badge = sessionRow('项目 B').locator('.red-dot.big')
    const accept = button(dock, '同意本次')
    await accept.and(page.locator(':enabled')).waitFor()
    const path = '/api/v2/targets/west/threads/shared/interactions/same-request/responses'
    const lost = operation('west')
    const writes = []
    await page.route('**' + path, (route) => {
      const request = route.request()
      const body = request.postDataJSON()
      writes.push(body)
      lost.operationId = body.operationId
      commandRecords.push(lost)
      return route.fulfill({ status: 503, json: { detail: '未收到原服务回执' } })
    })
    await Promise.all([page.waitForResponse('**' + path), accept.click()])
    const check = button(page, '核对操作')
    await check.waitFor()
    await dock.getByText(/操作结果待核对，请勿重复提交/).waitFor()
    assert.ok(await badge.isVisible())
    assert.ok(await accept.isDisabled())
    assert.equal(writes.length, 1)
    assert.equal(writes[0].choice, 'accept')
    assert.equal(writes[0].connectionEpoch, ctx.versions.west.epoch)
    const original = '/targets/west/operations/' + lost.operationId
    const receipt = page.waitForResponse((r) => r.url().endsWith(original) && r.ok())
    const oldSocket = controls.eventSocket
    controls.liveSelection = null
    await oldSocket.close({ code: 1001 })
    const [read] = await Promise.all([receipt, controls.waitForLiveSelection('west', 'shared')])
    assert.notEqual(controls.eventSocket, oldSocket)
    assert.equal(read.request().method(), 'GET')
    assert.equal((await read.json()).state, 'unknown')
    await check.waitFor()
    assert.equal(writes.length, 1)
    lost.state = 'confirmed'
    ctx.updateAttention(false)
    await badge.waitFor({ state: 'detached' })
    await dock.waitFor({ state: 'detached' })
    await check.waitFor({ state: 'detached' })
    assert.equal(writes.length, 1)
    assert.equal(lost.reviewed, false)
    assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
  }))
