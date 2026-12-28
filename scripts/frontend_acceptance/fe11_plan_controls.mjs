// Recheck the live control while only a historical checklist is available.
// No mode or plan writes are permitted in this isolated browser fixture.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const root = '**/targets/east/threads/shared'
const getButton = (where, name) => where.getByRole('button', { name, exact: true })
const note = 'Unsent draft during control revalidation'
const ready = { inputVersion: 'f'.repeat(64), serialMessages: true }
const prior = { turnId: 'previous', steps: [{ step: 'Previous checklist', status: 'inProgress' }] }
const where = (ctx) => ({ targetId: 'east', threadId: ctx.a.id, epoch: ctx.versions.east.epoch })

async function mount(ctx, activePlan) {
  const { a, page, sessionRow, controls } = ctx
  page.setDefaultTimeout(6500)
  ctx.updateAttention(false, undefined, false)
  Object.assign(a, {
    status: 'active',
    activeTurnId: 'now',
    collaborationMode: activePlan ? 'plan' : 'default',
    modeRevision: '1'.repeat(32),
    planRevision: 'a'.repeat(64),
    proposalRevision: null,
    proposalPending: false,
  })
  controls.controlStatusOverride = ready
  const data = { lastPlan: prior }
  const reads = []
  await page.route(root + '/details?*', (route) => {
    const request = route.request()
    assert.equal(request.method(), 'GET')
    assert.equal(new URL(request.url()).searchParams.get('section'), 'plan')
    reads.push({ plan: a.planRevision, proposal: a.proposalRevision, pending: a.proposalPending })
    return route.fulfill({ json: { ...where(ctx), thread: a, ...data } })
  })
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await controls.waitForLiveSelection('east', a.id)
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.fill(note)
  await getButton(page.locator('.chat-header'), '工作计划').click()
  const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
  await panel.getByText('上次进行到阶段 1', { exact: true }).waitFor()
  const priorSteps = panel.locator('ol[aria-label="上次阶段"]')
  assert.equal(await priorSteps.locator('li[aria-current=step]').count(), 0)
  assert.equal(await panel.locator('ol[aria-label="本轮阶段"]').count(), 0)
  await priorSteps.getByText(prior.steps[0].step, { exact: true }).waitFor()
  const verify = async () => {
    assert.equal(await input.inputValue(), note)
    for (const writes of [ctx.commandWrites, ctx.lifecycleWrites, ctx.settingsWrites, ctx.interactionWrites])
      assert.deepEqual(writes, [])
    assert.equal(controls.liveSelection.scope.threadId, a.id)
    assert.equal(controls.liveSelection.scope.target, 'east')
  }
  return { panel, verify, reads, data }
}
async function row(panel, mode, request) {
  const actions = panel.locator('.plan-row button')
  assert.deepEqual(
    (await actions.allTextContents()).map((s) => s.trim()),
    [mode, request, '创建或执行'],
  )
  const bounds = await actions.evaluateAll((controls) =>
    controls.map((node) => {
      const { left, right, width, top, bottom } = node.getBoundingClientRect()
      return { left, right, width, top, bottom }
    }),
  )
  for (const [i, cell] of bounds.entries()) {
    assert.ok(Math.abs(cell.width - bounds[0].width) <= 1 && cell.width > 0)
    assert.ok(Math.abs(cell.top - bounds[0].top) <= 1)
    if (i) assert.ok(cell.left >= bounds[i - 1].right)
  }
  return bounds[1]
}
async function control(ctx, thread, inputVersion) {
  const { page, controls } = ctx
  Object.assign(ctx.a, thread)
  controls.controlStatusOverride = { ...ready, inputVersion }
  const [reply] = await Promise.all([
    page.waitForResponse(root + '/control'),
    page.evaluate(() => {
      for (const value of ['hidden', 'visible']) {
        Object.defineProperty(document, 'visibilityState', { value, configurable: true })
        document.dispatchEvent(new Event('visibilitychange'))
      }
    }),
  ])
  const payload = await reply.json()
  assert.ok(reply.ok())
  for (const [k, v] of Object.entries(where(ctx))) {
    if (k === 'threadId') assert.equal(payload.thread.id, v)
    else assert.equal(payload[k], v)
  }
  assert.equal(payload.inputVersion, inputVersion)
  for (const [k, v] of Object.entries(thread)) assert.equal(payload.thread[k], v)
}

for (const touch of [false, true]) {
  const viewport = touch ? { width: 320, height: 568 } : { width: 1180, height: 802 }
  test(
    [
      'W19-115 W19-347 W19-517 W19-774',
      engine,
      touch ? 'touch' : 'desktop',
      'a previous checklist keeps its identity as mode and input readiness change',
    ].join(' · '),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          const { panel, verify } = await mount(ctx, true)
          const update = getButton(panel, '更新方案')
          const wait = panel.getByText('本轮结束后可请求方案', { exact: true })
          const restricted = panel.getByText('请核对会话模式、待办和权限', { exact: true })
          const regenerate = getButton(panel, '重新生成计划')
          const mode = page
            .locator('.composer-status')
            .getByRole('checkbox', { name: 'Plan 模式', exact: true })
          await wait.waitFor()
          await row(panel, '关闭 Plan', '更新方案')
          assert.ok((await update.isDisabled()) && (await mode.isChecked()))
          assert.equal(await restricted.count(), 0)
          assert.equal(await regenerate.count(), 0)
          await update.evaluate((node) => node.click())
          await control(ctx, { status: 'idle', activeTurnId: null }, 'b'.repeat(64))
          await update.and(panel.locator(':enabled')).waitFor()
          assert.equal(await wait.count(), 0)
          assert.equal(await regenerate.count(), 0)
          const next = { collaborationMode: 'default', modeRevision: '2'.repeat(32) }
          await control(ctx, next, null)
          await restricted.waitFor()
          const request = getButton(panel, '更新计划')
          const bounds = await row(panel, '开启 Plan', '更新计划')
          assert.ok((await request.isDisabled()) && (await regenerate.isDisabled()))
          assert.equal(await mode.isChecked(), false)
          assert.ok((await regenerate.boundingBox()).y >= bounds.bottom)
          await regenerate.evaluate((node) => node.click())
          await request.evaluate((node) => node.click())
          await verify()
          await control(ctx, next, 'c'.repeat(64))
          await request.and(panel.locator(':enabled')).waitFor()
          assert.ok(await regenerate.isEnabled())
          assert.equal(await restricted.count(), 0)
          assert.equal(await wait.count(), 0)
          await panel.getByText('上次进行到阶段 1', { exact: true }).waitFor()
          await verify()
        },
        { viewport, hasTouch: touch },
      ),
  )
}

// Withhold a complete first response. The next request uses the normal fixture
// route and publishes a distinct snapshot while the first is still held.
async function supersede(ctx, mounted, patch, update) {
  const { page, a, versions } = ctx
  const { panel, data, reads } = mounted
  const name = 'Stale checklist'
  const current = { turnId: 'now', steps: [{ step: 'Current snapshot', status: 'inProgress' }] }
  data.plan = { turnId: 'now', steps: [{ step: name, status: 'inProgress' }] }
  await page.evaluate(() => {
    const original = window.fetch
    const held = Promise.withResolvers()
    const state = (window.stalePlan = {
      release: held.resolve,
      restore: () => {
        window.fetch = original
      },
    })
    window.fetch = async function (input, options) {
      const match = new URL(input, location.href).pathname.endsWith('/targets/east/threads/shared/details')
      if (!match || state.selected) return original.call(this, input, options)
      state.selected = true
      const response = await original.call(this, input, options)
      const body = await response.clone().json()
      state.old = body.plan?.steps[0].step
      state.signal = options.signal
      await held.promise
      state.released = true
      return response
    }
  })
  try {
    await getButton(panel, '刷新').click()
    await page.waitForFunction((text) => window.stalePlan.old === text, name)
    const count = reads.length
    Object.assign(a, patch)
    Object.assign(data, { plan: current }, update)
    versions.east.revision++
    const [response] = await Promise.all([
      page.waitForResponse(root + '/details?section=plan'),
      ctx.publish(),
    ])
    const body = await response.json()
    assert.ok(response.ok())
    assert.equal(reads.length, count + 1)
    assert.deepEqual(body.plan, current)
    for (const [key, value] of Object.entries(where(ctx))) assert.equal(body[key], value)
    for (const [key, value] of Object.entries(patch)) assert.equal(body.thread[key], value)
    for (const [key, value] of Object.entries(update)) assert.deepEqual(body[key], value)
    await panel.getByText('当前阶段 1', { exact: true }).waitFor()
    assert.equal(await page.evaluate(() => window.stalePlan.signal.aborted), true)
  } finally {
    await page.evaluate(async () => {
      const state = window.stalePlan
      state.restore()
      state.release()
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())))
    })
  }
  assert.ok(await page.evaluate(() => window.stalePlan.released))
  assert.equal(await panel.getByText(name, { exact: true }).count(), 0)
  const rows = panel.locator('ol[aria-label="本轮阶段"]')
  await rows.locator('[aria-current=step]').getByText('Current snapshot', { exact: true }).waitFor()
  assert.equal(await rows.locator('li').count(), 1)
  await mounted.verify()
}
test(
  'W19-105 W19-106 W19-107 · ' +
    engine +
    ' · stage, proposal and pending events each supersede a held plan detail',
  () =>
    withWorkspaceFixture(
      async (ctx) => {
        const current = await mount(ctx, false)
        const { panel } = current
        await supersede(ctx, current, { planRevision: 'b'.repeat(64) }, {})
        const preview = getButton(panel, '创建目标')
        assert.equal(await preview.count(), 0)
        const proposal = {
          turnId: 'previous',
          itemId: 'sample-proposal',
          text: 'Newly confirmed proposal',
          revision: 'e'.repeat(64),
          truncated: false,
        }
        await supersede(ctx, current, { proposalRevision: proposal.revision }, { proposal })
        assert.ok(await preview.isEnabled())
        await panel.getByText('最新方案', { exact: true }).waitFor()
        await supersede(ctx, current, { proposalPending: true }, { proposalPending: true })
        await panel.getByText('Codex 正在整理新方案…', { exact: true }).waitFor()
        assert.equal(await preview.count(), 0)
        assert.ok(await getButton(panel, '创建或执行').isVisible())
      },
      { viewport: { width: 1180, height: 802 } },
    ),
)
