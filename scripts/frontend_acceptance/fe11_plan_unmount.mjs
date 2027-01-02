// Drive the parent's section model directly. Ordinary buttons and swipe-back
// already prevent this navigation during a send. The component fixture blocks all APIs.
import assert from 'node:assert/strict'
import test from 'node:test'
import { panel } from '../../frontend/tests/tasks/panel.mjs'

const thread = { activeTurnId: 'A', status: 'active', collaborationMode: 'default' }
const plan = { turnId: 'A', steps: [{ step: '核对清单', status: 'inProgress' }] }
const initial = { plan, planReportId: 'a'.repeat(32) }
const goal = { hasGoals: true, goal: null }

async function start(t) {
  const page = await panel(t)
  page.setDefaultTimeout(6000)
  const button = (name) => page.getByRole('button', { name, exact: true })
  const waiting = page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true })
  const sending = page.getByText('正在发送计划请求', { exact: true })
  const request = button('更新计划')
  const snapshot = () =>
    page.evaluate(() => ({
      reads: task.reads.map((r) => r.section),
      writes: task.writes.map((w) => [w.kind, w.signal.aborted]),
    }))
  const read = (value) => page.evaluate((value) => task.resolve(task.reads.length - 1, value), value)
  const update = (patch) => page.evaluate((patch) => task.update(patch), patch)
  const finish = (index, error = '') =>
    page.evaluate(
      async ({ index, error }) => {
        task.writes[index].finish(error)
        await Promise.resolve()
        await window.Vue.nextTick()
      },
      { index, error },
    )
  const visit = async (section, value) => {
    const n = await page.evaluate((section) => {
      task.props.section = section
      return task.reads.length
    }, section)
    await page.waitForFunction((n) => task.reads.length > n, n)
    await read(value)
  }
  await page.evaluate(() => {
    task.props.requestPlan = (_scope, _text, signal, kind) =>
      new Promise((finish) => task.writes.push({ signal, kind, finish }))
  })
  await update(thread)
  await read(initial)
  await request.click()
  await sending.waitFor()
  assert.ok(await button('创建或执行').isDisabled())
  assert.deepEqual(await snapshot(), { reads: ['plan'], writes: [['steps', false]] })
  return { page, button, waiting, sending, request, snapshot, read, update, finish, visit }
}

test('W19-052/055/356/358 parent navigation preserves one in-flight plan request, then waits for a report', async (t) => {
  const { button, waiting, sending, request, snapshot, finish, visit, read, update } = await start(t)
  await visit('goal', goal)
  assert.deepEqual(await snapshot(), { reads: ['plan', 'goal'], writes: [['steps', false]] })
  await visit('plan', initial)
  assert.ok(await sending.isVisible())
  assert.ok(await button('正在发送…').isDisabled())
  assert.ok(await button('重新生成计划').isDisabled())
  await finish(0)
  await waiting.waitFor()
  assert.ok(await request.isDisabled())
  assert.equal(await sending.count(), 0)
  assert.deepEqual(await snapshot(), { reads: ['plan', 'goal', 'plan'], writes: [['steps', false]] })
  const planReportId = 'b'.repeat(32)
  await update({ planReportId })
  await read({ plan, planReportId })
  assert.ok(await request.isEnabled())
  assert.deepEqual(await snapshot(), { reads: ['plan', 'goal', 'plan', 'plan'], writes: [['steps', false]] })
})

test('W19-055/358/778 goal metadata cannot settle an old checklist or start a goal reread', async (t) => {
  const { page, waiting, request, snapshot, finish, visit } = await start(t)
  await page.clock.install()
  // Deliberately supply conflicting fields from the wrong section.
  await visit('goal', { ...goal, plan, planReportId: 'b'.repeat(32), planIssue: '非计划分区的无效回执' })
  await finish(0)
  await page.clock.fastForward(61000)
  assert.deepEqual(await snapshot(), { reads: ['plan', 'goal'], writes: [['steps', false]] })
  await visit('plan', initial)
  await page.getByText(/已等待 60 秒/).waitFor()
  assert.equal(await waiting.count(), 0)
  assert.ok(await request.isEnabled())
  assert.deepEqual(await snapshot(), { reads: ['plan', 'goal', 'plan'], writes: [['steps', false]] })
})

test('W19-055/358 the plan never renders a goal payload during the return read', async (t) => {
  const { page, waiting, request, visit, read, finish } = await start(t)
  await visit('goal', { ...goal, plan, planReportId: 'b'.repeat(32), planIssue: '非计划分区的无效回执' })
  await finish(0)
  await page.evaluate(() => (task.props.section = 'plan'))
  await page.waitForFunction(() => task.reads.length === 3)
  await page.getByText('正在处理…', { exact: true }).waitFor()
  assert.equal(await page.getByText(/非计划分区的无效回执/).count(), 0)
  assert.equal(await request.count(), 0)
  await read(initial)
  await waiting.waitFor()
  assert.ok(await request.isDisabled())
})

test('W19-114/358/778 a new turn cannot confirm an older send during a goal visit', async (t) => {
  const { page, request, snapshot, visit, update, finish } = await start(t)
  await visit('goal', goal)
  const planReportId = 'b'.repeat(32)
  await update({ activeTurnId: 'B', planReportId })
  await finish(0)
  await visit('plan', { plan: { ...plan, turnId: 'B' }, lastPlan: plan, planReportId })
  assert.ok(await request.isEnabled())
  assert.equal(await page.getByText(/已收到本轮清单|等待 Codex 上报/).count(), 0)
  assert.deepEqual(await snapshot(), { reads: ['plan', 'goal', 'plan'], writes: [['steps', false]] })
})

test('W19-052/053/358 detachment aborts the request and a late completion cannot unlock a later send', async (t) => {
  const { page, waiting, request, sending, snapshot, update, read, finish } = await start(t)
  await update({ attached: false })
  await read({ lastPlan: plan })
  assert.deepEqual((await snapshot()).writes, [['steps', true]])
  await update({ attached: true })
  await read(initial)
  assert.ok(await request.isEnabled())
  await request.click()
  await sending.waitFor()
  await finish(0, '旧发送失败')
  assert.ok(await sending.isVisible())
  assert.equal(await page.getByText('旧发送失败').count(), 0)
  await finish(1)
  await waiting.waitFor()
  assert.ok(await request.isDisabled())
  assert.deepEqual(await snapshot(), {
    reads: ['plan', 'plan', 'plan'],
    writes: [
      ['steps', true],
      ['steps', false],
    ],
  })
})

test('W19-052/358 closing the entire panel cancels the send without a delayed read', async (t) => {
  const { page, snapshot, finish } = await start(t)
  await page.clock.install()
  await page.evaluate(() => task.app.unmount())
  await finish(0)
  await page.clock.fastForward(61000)
  assert.equal(await page.getByRole('dialog').count(), 0)
  assert.deepEqual(await snapshot(), { reads: ['plan'], writes: [['steps', true]] })
})
