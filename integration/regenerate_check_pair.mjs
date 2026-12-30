// Installed beside the pinned FE11 helpers in an isolated, read-only test copy.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { button, check, fixture, mode, narrow, pair } from './registry_fixture.mjs'
import { exact, reader, selectActive, signal } from './plan_fixture.mjs'

const variant = process.env.RC_REGEN_TEST
assert.ok(mode === 'python' && !narrow && ['invalid', 'replacement'].includes(variant))
const active = 'synthetic-turn'
const waiting = '已发送，等待 Codex 上报阶段清单。'
const ended = '本轮已结束，未收到新的阶段清单。请检查计划工具设置。'
const empty = '计划未更新。没有收到有效的阶段列表。'
const updated = '已收到本轮清单。'
// FE11_PROMPT

let permission
function permit(q) {
  if (reader.permit(q)) return true
  if (!permission || q.method() !== 'POST' || q.url() !== permission.messages) return false
  const { operationId, connectionEpoch, inputVersion, expectedTurnId, text, ...other } = q.postDataJSON()
  if (!operationId || connectionEpoch !== permission.epoch || !inputVersion || expectedTurnId !== active ||
      text !== prompt(4) || Object.keys(other).length) return false
  permission = undefined
  return true
}

async function run(page, writes, activate) {
  const { path, base, target, epoch, raw, deviceId, plan, header, transcript, requests, control, read } =
    await selectActive(page, activate)
  const messages = path + '/messages'
  const regenerate = button(plan, '重新生成计划')
  const request = plan.locator('button.plan-request')
  const tool = plan.locator('details.plan-tool')
  const hint = plan.locator('.plan-controls > p[role="status"]')
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const local = 'synthetic unsent draft'
  const sent = () => writes.filter((url) => url === messages).length
  const refresh = () => read('plan', () => activate(button(plan, '刷新')))
  const attached = (data) =>
    data.thread.id === raw && data.thread.attached && data.thread.status === 'active' &&
    data.thread.activeTurnId === active && data.thread.collaborationMode === 'default'
  const ready = () => plan.locator('button.regenerate:enabled').waitFor({ timeout: 18000 })

  async function observe(label, status, locked, count) {
    const text = (await hint.allTextContents()).map((s) => s.trim())
    const sample = {
      messages: sent(),
      toolRequests: requests.filter((q) => q.url().startsWith(base + '/plan-tool')).length,
      toolClosed: await tool.evaluate((el) => !el.open),
      draft: (await draft.inputValue()) === local,
      requestLocked: await request.isDisabled(),
      regenerateLocked: await regenerate.isDisabled(),
      hint: new Map([['', 'none'], [waiting, 'waiting'], [ended, 'ended'], [empty, 'invalid'],
                     [updated, 'replacement']]).get(text[0] ?? '') ?? 'other',
    }
    check(label, sample.messages === count && !sample.toolRequests && sample.toolClosed &&
      sample.draft && sample.requestLocked === locked && sample.regenerateLocked === locked &&
      same(text, status ? [status] : []), sample)
  }

  // Only the expected second, fixture-local confirm may open one POST.
  async function choose(yes) {
    const pending = page.waitForEvent('dialog')
    const action = activate(regenerate)
    const dialog = await pending
    const matches = dialog.type() === 'confirm' &&
      dialog.message() === '向 Codex 发消息重新划分阶段？收到有效清单前会保留原进度。'
    if (matches && yes && sent() === 0) {
      permission = { epoch, messages }
      await dialog.accept()
    } else await dialog.dismiss()
    await action
    assert.ok(matches)
  }

  await draft.fill(local)
  const start = await read('plan', () => activate(header))
  assert.ok(start.thread.activeTurnId === active && !start.plan && !start.lastPlan)
  await signal('default')
  await signal('steps')
  await exact(plan, '已完成 0 / 1').waitFor({ timeout: 18000 })
  const first = await refresh()
  await ready()
  assert.ok(attached(first) && first.plan.turnId === active && first.thread.planReportId &&
    first.planConfirmedAt > 0 && !first.planIssue)
  assert.deepEqual(first.plan.steps, [{ step: 'check synthetic phases', status: 'inProgress' }])
  assert.equal(await request.innerText(), '更新计划')
  assert.equal(await request.getAttribute('title'), '追加消息核对进度')
  const unchanged = (data) => attached(data) && same(data.plan, first.plan) &&
    data.planConfirmedAt === first.planConfirmedAt && data.thread.planReportId === first.thread.planReportId
  await observe('INT.regen.initial', '', false, 0)
  await choose(false)
  await signal('cancelled')
  assert.ok(unchanged(await refresh()))
  await ready()
  await observe('INT.regen.cancel', '', false, 0)

  const n = requests.length
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === messages && r.request().method() === 'POST'),
    choose(true),
  ])
  const post = response.request()
  const body = post.postDataJSON()
  const receipt = await response.json()
  const before = requests.slice(n, requests.indexOf(post)).findLast((q) => q.url() === control)
  const pre = await before.response()
  const data = await pre.json()
  check('INT.regen.receipt', !permission && sent() === 1 && pre.ok() && before.method() === 'GET' &&
    before.headers()['x-rc-device'] === deviceId && data.targetId === target && data.epoch === epoch &&
    attached(data) && data.thread.modeRevision && data.inputVersion === body.inputVersion &&
    data.thread.activeTurnId === body.expectedTurnId && post.headers()['x-rc-device'] === deviceId &&
    response.ok() && !response.headers()['x-rc-stub'] && receipt.state === 'confirmed' &&
    receipt.action === 'message' && receipt.targetId === target && receipt.threadId === raw &&
    receipt.operationId === body.operationId && body.text === prompt(4), 'H086 then one confirmed H096')
  await exact(transcript, prompt(4)).first().waitFor()
  // Keep the original wait. An early-end indication is a failure even if a later report arrives.
  let premature = false
  try {
    await exact(plan, waiting).waitFor()
  } catch (error) {
    if (error.name !== 'TimeoutError' || !(await exact(plan, ended).isVisible())) throw error
    premature = true
  }
  assert.ok(unchanged(await refresh()))
  await exact(plan, '已完成 0 / 1').waitFor()
  await exact(plan, premature ? ended : waiting).waitFor()
  if (premature) await ready()
  await observe(premature ? 'INT.regen.early.gap' : 'INT.regen.wait', premature ? ended : waiting,
                !premature, 1)

  const result = await read('plan', () => signal(variant))
  assert.ok(attached(result) && result.thread.planReportId &&
    result.thread.planReportId !== first.thread.planReportId)
  if (variant === 'invalid') {
    await exact(plan, empty).waitFor()
    assert.equal(result.planIssue, '没有收到有效的阶段列表。')
    assert.equal(result.planConfirmedAt, first.planConfirmedAt)
    assert.deepEqual(result.plan, first.plan)
    await exact(plan, '已完成 0 / 1').waitFor()
  } else {
    await exact(plan, updated).waitFor()
    await exact(plan, '已完成 1 / 2').waitFor()
    assert.ok(!result.planIssue && result.plan.turnId === active)
    assert.deepEqual(result.plan.steps, [{ step: 'one', status: 'completed' }, { step: 'two', status: 'inProgress' }])
  }
  await ready()
  await observe('INT.regen.' + variant, variant === 'invalid' ? empty : updated, false, 1)
}

await pair(() => fixture(false, run, permit))
