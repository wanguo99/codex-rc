// A pending question arrives while the first message is held before transport.
// Only an explicit non-dispatch response and a fresh empty index allow retry.
import assert from 'node:assert/strict'
import { button, narrow, fixture, pair, check, mode } from './registry_fixture.mjs'
import { open, base, selected, epoch, permit, firstText, message, matches } from './delivery_fixture.mjs'
import { stage, until } from './interaction_pair.mjs'
import { hold } from './delivery_preflight_pair.mjs'
const variant = process.env.RC_TASK_SCENARIO
const allowed = variant === 'pointer' || variant === 'enter'
const python = mode === 'python'
let armed, prior
function protect(req) {
  if (!permit(req)) return false
  if (req.method() === 'PATCH') return true
  if (!armed || req.url() !== selected + '/messages') return false
  const body = req.postDataJSON()
  if (armed === 'initial') {
    if (!message(body, firstText, null)) return false
  } else if (
    !allowed ||
    body.operationId === prior ||
    body.text !== firstText ||
    body.expectedTurnId !== null ||
    !body.inputVersion ||
    'followCurrent' in body
  )
    return false
  armed = undefined
  return true
}
async function update(ctx, step, count) {
  const received = ctx.page.waitForResponse(async (r) => {
    if (r.url() !== base + '/pending' || !r.ok()) return false
    const data = await r.json().catch(() => null)
    return (
      data?.complete &&
      data.epoch === epoch &&
      data.targetId === ctx.control.targetId &&
      data.items?.length === count
    )
  })
  await stage(step)
  return (await received).json()
}
async function run(page, _changes, activate, requireSerial = false) {
  let live
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const msg = JSON.parse(payload)
      if (msg.type === 'targets.changed' && msg.schemaVersion === 2) live = msg.targets
    }),
  )
  const ctx = await open(page, activate, requireSerial)
  const { input, send, writes, control } = ctx
  assert.equal(control.thread.activeTurnId ?? null, null)
  const path = selected + '/messages'
  await page.evaluate((path) => {
    const next = window.fetch
    const state = (window.retry = Promise.withResolvers())
    window.fetch = async function (input, init) {
      if (new URL(input, location.href).href === path && init.method === 'POST' && !state.started) {
        state.started = true
        await state.promise
      }
      return Reflect.apply(next, this, arguments)
    }
  }, path)
  await input.fill(firstText)
  armed = 'initial'
  await activate(send)
  await page.waitForFunction(() => window.retry.started)
  const active = await update(ctx, 'arrive', 1)
  assert.ok(active.items[0].threadId === control.thread.id && active.items[0].pendingKeys.length === 1)
  const response = page.waitForResponse(path)
  await page.evaluate(() => window.retry.resolve())
  const r = await response
  const data = await r.json()
  prior = writes[0].operationId
  assert.ok(
    !armed &&
      writes.length === 1 &&
      (python || requireSerial
        ? r.status() === 200 && matches(data, prior, 'message', 'rejected')
        : r.status() === 409 &&
          data.phase === 'before_dispatch' &&
          data.nextAction === 'correct' &&
          !!data.code &&
          data.code !== 'OPERATION_ID_CONFLICT'),
  )
  const rejected = page.locator('.chat .message.user').filter({ hasText: firstText })
  await rejected.getByRole('status', { name: '发送失败' }).waitFor()
  if (python || requireSerial) await page.getByText('操作未执行。', { exact: true }).waitFor()
  const retired = await update(ctx, 'retire', 0)
  assert.ok(retired.revision > active.revision)
  const retry = button(rejected, '发送失败')
  await retry.waitFor()
  const original = await rejected.elementHandle()
  const same = async () =>
    (await rejected.count()) === 1 && (await rejected.evaluate((el, old) => el === old, original))
  if (python || requireSerial)
    check(
      'W17-075',
      writes.length === 1 && (await same()) && (await retry.isVisible()),
      '空闲会话首发前实收阻塞题，H096 返回 HTTP 200 同号 rejected，显示操作未执行和失败气泡。明确退场前后无自动重发',
    )
  else
    check(
      'FE6.retry.409',
      writes.length === 1 && (await same()) && (await retry.isVisible()),
      'Rust 以 409 明确派发前拒绝，未观察到 200/rejected',
    )
  const draft = 'Keep this unsent text'
  const modal = page.getByRole('dialog', { name: '重新发送消息？' })
  const confirm = button(modal, '重新发送')
  const select = async (el) => {
    if (variant === 'enter') {
      await el.focus()
      await el.press('Enter')
    } else await activate(el)
  }
  const initialVersion = writes[0].inputVersion
  let ack
  const { fresh } = await hold(
    {
      ...ctx,
      // Real user input occurs before the retry dialog captures the intended turn.
      input: {
        fill: async (value) => {
          await input.fill(value)
          await send.waitFor()
          await select(retry)
          await modal.getByText(/将用原消息和附件开始新一轮/).waitFor()
          await select(button(modal, '取消'))
          await modal.waitFor({ state: 'detached' })
          assert.ok(writes.length === 1 && (await same()) && (await input.inputValue()) === value)
          await select(retry)
          await modal.getByText(/将用原消息和附件开始新一轮/).waitFor()
        },
      },
      send: confirm,
      activate: select,
    },
    draft,
    async () => {
      assert.ok(!(await modal.count()) && (await same()) && (await input.inputValue()) === draft)
      if (allowed) {
        ack = page.waitForResponse(path)
        armed = 'manual'
      } else {
        const before = live[control.targetId].revision
        await stage(variant)
        await until(() => live[control.targetId].revision > before)
      }
    },
  )
  if (!allowed) {
    await page.getByText('该会话已有新输入或新一轮，请核对后再发送。', { exact: true }).waitFor()
    await retry.waitFor()
    check(
      variant === 'replaced' ? 'W17-163' : 'W17-164',
      writes.length === 1 &&
        (await same()) &&
        (await input.inputValue()) === draft &&
        !!fresh.inputVersion &&
        fresh.inputVersion !== initialVersion &&
        (fresh.thread.activeTurnId ?? null) === (variant === 'replaced' ? variant : null),
      (variant === 'replaced' ? '确认空闲后另一轮接入' : '确认空闲后新增输入并已结束另一轮') +
        '，原预检发现变化，不派发第二次，原失败气泡和新草稿保留。未测同文多条',
    )
    return
  }
  const result = await ack
  const second = writes[1]
  assert.ok(
    !armed &&
      writes.length === 2 &&
      result.ok() &&
      matches(await result.json(), second.operationId) &&
      second.operationId !== prior &&
      second.inputVersion === fresh.inputVersion &&
      !fresh.thread.activeTurnId,
  )
  await ctx.sent(1).waitFor()
  const sent =
    (await same()) && (await input.inputValue()) === draft && !(await retry.count()) && writes.length === 2
  check(
    variant === 'enter' ? 'W17-158' : narrow ? 'W17-159' : 'W17-157',
    sent,
    (variant === 'enter' ? '键盘 Enter' : narrow ? '模拟触摸' : '鼠标') +
      '打开后取消一次，再明确确认。重新核对目标、回执、控制，一次新号首发原文，沿用气泡并保留新草稿。未测附件或连续双击',
  )
  if (python || requireSerial)
    check(
      'W17-165',
      sent &&
        fresh.serialMessages &&
        writes[0].followCurrent === true &&
        !('followCurrent' in second) &&
        second.expectedTurnId === null,
      (python ? 'Python' : 'Rust') +
        ' 串行能力有效时重试明确移除 followCurrent，使用确认中的空闲轮次及已核对输入版本。未测能力切换或同文多条',
    )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, protect))
export { run, protect as authorize }
