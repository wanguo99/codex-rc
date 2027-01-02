// W19-763..766. Keep the HTTP response intact. Delay only its return to the
// application, so an unrelated read cannot stand in for the plan preflight.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const thread = '/api/v2/targets/east/threads/shared'
const draft = '计划外的草稿'
const version = 'a'.repeat(64)
const button = (root, name) => root.getByRole('button', { name, exact: true })

function observe({ thread, submitted }) {
  const fetch = window.fetch.bind(window)
  const trace = (window.planDismiss = { writes: [] })
  window.fetch = async (input, init) => {
    const path = new URL(input instanceof Request ? input.url : input, location.href).pathname
    const method = init?.method ?? input.method ?? 'GET'
    const control = method === 'GET' && path === thread + '/control'
    const message = method === 'POST' && path === thread + '/messages'
    if ((method === 'POST' && /\/(messages|interrupt)$/.test(path)) || path === thread + '/goal')
      trace.writes.push(path)
    if (control && trace.returned) {
      const response = await fetch(input, init)
      if (response.ok) trace.refreshed = true
      return response
    }
    const clicked = control && trace.armed && !trace.started
    if (clicked) trace.started = true
    if (!clicked && !(submitted && message && !trace.release)) return fetch(input, init)
    const signal = init?.signal ?? input.signal
    const response = await fetch(input, init)
    const body = await response.clone().json()
    if (clicked) {
      trace.control = [response.status, body.targetId, body.epoch, body.thread.id, body.inputVersion]
      if (submitted) return response
    } else trace.receipt = [response.status, body.operationId, body.state]
    trace.signal = signal
    await new Promise((resolve) => (trace.release = resolve))
    trace.returned = true
    return response
  }
}

async function check(ctx, touch, submitted) {
  const { page, a, controls, versions, commandRecords, commandWrites } = ctx
  const tap = (target) => (touch ? target.tap() : target.click())
  page.setDefaultTimeout(5000)
  ctx.updateAttention(false, undefined, false)
  Object.assign(a, {
    proposalRevision: 'b'.repeat(64),
    collaborationMode: 'default',
    modeRevision: '1'.repeat(32),
    proposalPending: false,
  })
  controls.controlStatusOverride = { inputVersion: version, serialMessages: true }
  await page.addInitScript(observe, { thread, submitted })
  const posts = []
  page.on('request', (req) => {
    if (req.method() === 'POST' && /\/(messages|interrupt)$/.test(new URL(req.url()).pathname))
      posts.push(req)
  })
  await page.route('**' + thread + '/details?*', (route) =>
    route.fulfill({
      json: {
        targetId: 'east',
        threadId: a.id,
        epoch: versions.east.epoch,
        thread: a,
        goal: { goal: null },
        proposal: { text: '## 本地方案\n\n核对执行步骤。', revision: a.proposalRevision, truncated: false },
      },
    }),
  )
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.fill(draft)
  const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
  const update = button(panel, '更新计划')
  const launch = async () => {
    await tap(button(page.locator('.chat-header'), '工作计划'))
    await panel.getByRole('heading', { name: '本地方案' }).waitFor()
    await update.and(page.locator(':enabled')).waitFor()
  }
  await launch()
  // Only accept an H086 started in the task handling this exact button.
  await update.evaluate((el) => {
    el.addEventListener(
      'click',
      () => {
        window.planDismiss.armed = true
        setTimeout(() => (window.planDismiss.armed = false), 0)
      },
      { capture: true, once: true },
    )
  })
  try {
    await tap(update)
    await button(panel, '正在发送…').waitFor()
    await page.waitForFunction(() => !!window.planDismiss.release)
    assert.deepEqual(await page.evaluate(() => window.planDismiss.control), [
      200,
      'east',
      versions.east.epoch,
      a.id,
      version,
    ])
    if (submitted) {
      assert.equal(posts.length, 1)
      const body = posts[0].postDataJSON()
      assert.ok(body.operationId)
      assert.match(body.text, /update_plan/)
      assert.ok(!body.text.includes(draft))
      assert.deepEqual(await page.evaluate(() => window.planDismiss.receipt), [
        200,
        body.operationId,
        'confirmed',
      ])
    } else assert.equal(await page.evaluate(() => window.planDismiss.signal.aborted), false)
    assert.equal(await page.evaluate(() => !!window.planDismiss.returned), false)
    await tap(page.locator('.chat-heading h2'))
    await page.locator('.plan-window').waitFor({ state: 'detached' })
    assert.equal(await input.inputValue(), draft)
    assert.equal(await page.evaluate(() => !!window.planDismiss.signal?.aborted), !submitted)
    if (!submitted)
      assert.equal(await page.evaluate(() => window.planDismiss.signal.reason.name), 'AbortError')
    assert.equal(posts.length, Number(submitted))
    await page.evaluate(() => window.planDismiss.release())
    await page.waitForFunction(() => window.planDismiss.refreshed)
    await launch()
    assert.equal(await input.inputValue(), draft)
    assert.deepEqual(
      await page.evaluate(() => window.planDismiss.writes),
      submitted ? [thread + '/messages'] : [],
    )
    assert.equal(posts.length, Number(submitted))
    assert.deepEqual(
      commandWrites.map((w) => w.action),
      submitted ? ['message'] : [],
    )
    assert.deepEqual(
      commandRecords.filter((r) => r.threadId === a.id).map((r) => [r.action, r.operationId, r.state]),
      submitted ? [['message', posts[0].postDataJSON().operationId, 'confirmed']] : [],
    )
    assert.deepEqual(ctx.settingsWrites, [])
    assert.deepEqual(ctx.interactionWrites, [])
    assert.deepEqual(ctx.lifecycleWrites, [])
  } finally {
    await page.evaluate(() => window.planDismiss.release?.())
  }
}

for (const touch of [false, true])
  for (const submitted of [false, true]) {
    const id = touch ? (submitted ? 'W19-766' : 'W19-765') : submitted ? 'W19-764' : 'W19-763'
    const stage = submitted ? 'one dispatched plan message survives' : 'the exact H086 aborts before dispatch'
    test(id + ' outside dismissal · ' + stage, () =>
      withWorkspaceFixture(
        (ctx) => check(ctx, touch, submitted),
        touch ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
      ),
    )
  }
