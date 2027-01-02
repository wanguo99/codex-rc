import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { button, draft, prepare } from '../tasks/review/workspace.mjs'

const turnId = 'fixture-active'
function stages(count, size = 16) {
  const steps = Array.from({ length: count }, (_, index) => ({
    step: String(index + 1).padStart(size - 1, '段') + '🔎',
    status: index === 0 ? 'completed' : index === 1 ? 'inProgress' : 'pending',
  }))
  return { turnId, steps }
}

async function progress(ctx) {
  const { a, versions, controls } = ctx
  Object.assign(a, {
    status: 'active',
    activeTurnId: turnId,
    planRevision: 'a'.repeat(64),
    planReportId: 'a'.repeat(32),
  })
  controls.controlStatusOverride = { inputVersion: 'd'.repeat(64), serialMessages: true }
  const { page, input, toggle, plan, path, scope, writes } = await prepare(ctx)
  let revision = 0
  const reads = []
  const data = {
    plan: stages(2),
    planConfirmedAt: 1767225600000,
    lastPlan: { ...stages(3), turnId: 'previous' },
  }
  await page.route(path + 'details?*', (route) => {
    const req = route.request()
    assert.equal(req.method(), 'GET')
    assert.equal(new URL(req.url()).searchParams.get('section'), 'plan')
    reads.push(a.planReportId)
    return route.fulfill({ json: { ...scope, thread: a, ...data } })
  })
  await toggle.click()
  await plan.getByText('当前阶段 2', { exact: true }).waitFor()
  const publish = async (change, fields = {}) => {
    const before = reads.length
    const response = page.waitForResponse(path + 'details?*')
    Object.assign(data, change)
    Object.assign(a, fields)
    versions.east.revision++
    ctx.publish()
    const result = await response
    assert.equal(result.status(), 200)
    assert.equal((await result.json()).thread.planReportId, a.planReportId)
    assert.equal(reads.length, before + 1)
  }
  const report = async (change) => {
    const next = (++revision).toString(16)
    const fields = { planReportId: next.padStart(32, '0') }
    if (change.plan) fields.planRevision = next.padStart(64, '0')
    await publish(change, fields)
  }
  return { page, plan, input, report, publish, data, writes, reads }
}

// Public H088 responses carry the last confirmed steps and a separate issue
// on rejection. The native validator and store are exercised by service tests.
test('FE13.5 W19-105/108/109/114/115/117 accepted limits and rejected report diagnostics keep exact steps and timestamps', () =>
  withWorkspaceFixture(async (ctx) => {
    const { plan, report, publish, data, writes } = await progress(ctx)
    const rows = plan.getByLabel('本轮阶段').locator('li')
    const complete = plan.getByLabel('已完成阶段', { exact: true })
    const timestamp = plan.locator('.plan-overview .muted')
    const verify = async () => {
      const expected = data.plan.steps
      assert.equal(await complete.getAttribute('max'), String(expected.length))
      assert.equal(await complete.getAttribute('value'), '1')
      assert.deepEqual(
        await rows.evaluateAll((elements) => elements.map((el) => el.value)),
        expected.map((_, i) => expected.length - i),
      )
      const texts = await rows.locator('p').allTextContents()
      assert.ok(texts.every((step, i) => step === expected[expected.length - 1 - i].step))
      assert.equal(await plan.locator('li[aria-current="step"]').getAttribute('value'), '2')
    }
    for (const [count, size] of [
      [100, 16],
      [101, 16],
      [499, 16],
      [500, 16],
      [2, 4096],
      [50, 4000],
    ]) {
      const next = stages(count, size)
      assert.equal(
        next.steps.reduce((sum, row) => sum + Array.from(row.step).length, 0),
        count * size,
      )
      await report({ plan: next, planConfirmedAt: data.planConfirmedAt + 1000 })
      await plan.getByText('已完成 1 / ' + count, { exact: true }).waitFor()
      await verify()
    }
    const before = await timestamp.innerText()
    for (const issue of [
      '清单超过 500 个阶段，请合并相近阶段。',
      '阶段 2 超过 4096 个字符，请缩短说明。',
      '阶段说明合计超过 200000 个字符，请精简清单。',
      '没有收到有效的阶段列表。',
      '阶段 1 缺少有效内容。',
      '阶段 3 的状态无效。',
    ]) {
      await report({ planIssue: issue })
      await plan.getByText('计划未更新。' + issue, { exact: true }).waitFor()
      assert.equal(await timestamp.innerText(), before)
      await verify()
    }
    await publish(
      { lastPlan: data.plan, lastPlanConfirmedAt: data.planConfirmedAt, plan: null, planIssue: null },
      { activeTurnId: 'next', planRevision: 'b'.repeat(64), planReportId: null },
    )
    await plan.getByText('上次进行到阶段 2', { exact: true }).waitFor()
    assert.equal(await rows.count(), 0)
    assert.equal(await plan.locator('[aria-current=step]').count(), 0)
    assert.equal(await plan.getByLabel('上次已完成阶段').getAttribute('max'), '50')
    assert.equal(await plan.getByLabel('上次阶段').locator('li').count(), 50)
    assert.deepEqual([writes, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
  }))

test('FE13.5 W19-350/355/356/357/358/517/778 regenerate cancel, rejection, deliberate retry and replacement', () =>
  withWorkspaceFixture(async (ctx) => {
    const { plan, page, report, publish, input, writes } = await progress(ctx)
    const { controls, commandWrites } = ctx
    const request = button(plan, '更新计划')
    const regenerate = button(plan, '重新生成计划')
    const waiting = plan.getByText(/等待 Codex 上报阶段清单/)
    page.once('dialog', (d) => d.dismiss())
    await regenerate.click()
    assert.deepEqual(writes, [])
    controls.rejectNext = true
    page.once('dialog', (d) => d.accept())
    await regenerate.click()
    await plan
      .locator('.plan-controls [role=status]')
      .filter({ hasText: /Fixture rejected|发送失败|未发送|未提交/ })
      .waitFor()
    await request.and(plan.locator(':enabled')).waitFor()
    assert.equal(ctx.commandRecords.at(-1).state, 'rejected')
    assert.equal(commandWrites.length, 1)
    page.once('dialog', (d) => d.accept())
    await regenerate.click()
    await waiting.waitFor()
    await request.evaluate((el) => el.click())
    assert.equal(ctx.commandRecords.at(-1).state, 'confirmed')
    assert.equal(commandWrites.length, 2)
    assert.notEqual(commandWrites[0].body.operationId, commandWrites[1].body.operationId)
    for (const { body } of commandWrites) {
      assert.equal(body.expectedTurnId, turnId)
      assert.equal(body.followCurrent, undefined)
      assert.match(body.text, /重新生成计划.*update_plan.*继续/)
      assert.ok(!body.text.includes(draft))
    }
    await publish({}, { proposalRevision: 'f'.repeat(64), planRevision: 'e'.repeat(64) })
    assert.ok(await waiting.isVisible())
    assert.ok(await regenerate.isDisabled())
    await report({ planIssue: '没有收到有效的阶段列表。' })
    await plan.getByText(/计划未更新。没有收到有效的阶段列表/).waitFor()
    await plan.getByText('已完成 1 / 2').waitFor()
    assert.ok(await regenerate.isEnabled())
    page.once('dialog', (d) => d.accept())
    await regenerate.click()
    await waiting.waitFor()
    await report({ plan: stages(5), planIssue: null })
    await plan.getByText('已收到本轮清单。', { exact: true }).waitFor()
    await plan.getByText('已完成 1 / 5').waitFor()
    assert.ok(await regenerate.isEnabled())
    assert.equal(commandWrites.length, 3)
    assert.deepEqual(writes, Array(3).fill(['POST', '/api/v2/targets/east/threads/shared/messages']))
    assert.equal(await input.inputValue(), draft)
  }))
