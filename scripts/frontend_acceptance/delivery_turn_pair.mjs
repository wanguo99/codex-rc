// No decisions or terminal input. An independent observer verifies each
// synthetic turn through its own Web session before the primary GETs resume.
import assert from 'node:assert/strict'
import { mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import {
  selected,
  turn,
  epoch,
  firstText,
  peerText,
  lostText,
  permit,
  open,
  message,
  matches,
} from './delivery_fixture.mjs'
import { hold } from './delivery_preflight_pair.mjs'
import { stage } from './interaction_pair.mjs'

const shifts = process.env.RC_TASK_SCENARIO === 'shifts'
const serial = mode === 'python'
const stale = '该会话已有新输入或新一轮，请核对后再发送。'
function device(run) {
  const armed = { text: null }
  return fixture(
    narrow,
    async (page, _writes, activate) => run({ ...(await open(page, activate)), armed }),
    (req) => {
      if (!permit(req)) return false
      if (req.method() !== 'POST') return true
      if (
        shifts ||
        !armed.text ||
        req.url() !== selected + '/messages' ||
        req.postDataJSON().text !== armed.text
      )
        return false
      armed.text = null
      return true
    },
  )
}
async function refresh(ctx, expected) {
  const fresh = ctx.page.waitForResponse(async (r) => {
    if (r.url() !== selected + '/control' || !r.ok()) return false
    const data = await r.json().catch(() => null)
    return (
      data?.epoch === epoch &&
      data.thread.id === ctx.control.thread.id &&
      (data.thread.activeTurnId ?? null) === expected
    )
  })
  // Ask the normal foreground handler to refresh the synthetic observer.
  await ctx.page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  const result = await (await fresh).json()
  if (expected) await ctx.stop.waitFor()
  return result
}
async function shift(owner, observer) {
  async function retired(id, before, action, expected) {
    const text = 'unsent ' + action
    const previous = before.thread.activeTurnId ?? null
    const { fresh, recent } = await hold(owner, text, async () => {
      await stage(action)
      await refresh(observer, expected)
    })
    await owner.page.getByText(stale, { exact: true }).waitFor()
    check(
      id,
      !owner.writes.length &&
        !observer.writes.length &&
        !recent.items.length &&
        (fresh.thread.activeTurnId ?? null) === expected &&
        !!fresh.inputVersion &&
        fresh.inputVersion !== before.inputVersion &&
        (id === 'W17-063'
          ? previous === null && expected === null
          : id === 'W17-064'
            ? previous === 'first' && expected === null
            : previous === 'next' && expected === 'swap') &&
        (await owner.input.inputValue()) === text &&
        !(await owner.page.locator('.message.user').filter({ hasText: text }).count()),
      {
        'W17-063': '空闲预检期间合成端另开一轮并完成',
        'W17-064': '追加预检期间原轮次完成',
        'W17-065': '追加预检期间原轮次完成并被另一轮替换',
      }[id] + '，两台设备实读新状态，拒绝旧意图，原文字恢复且未发送',
    )
  }
  await retired('W17-063', owner.control, 'quick', null)
  await stage('first')
  await retired('W17-064', await refresh(owner, 'first'), 'ended', null)
  await stage('next')
  await retired('W17-065', await refresh(owner, 'next'), 'swap', 'swap')
}
async function advance(peer, first) {
  await peer.input.fill(firstText)
  await peer.send.waitFor()
  peer.armed.text = firstText
  const response = peer.page.waitForResponse(selected + '/messages')
  await peer.activate(peer.send)
  const ack = await response
  const data = peer.writes.at(-1)
  assert.ok(
    ack.ok() &&
      !peer.armed.text &&
      message(data, firstText, first ? null : turn) &&
      matches(await ack.json(), data.operationId),
  )
  await peer.stop.waitFor()
  return data.operationId
}
async function ahead(owner, peer, first, before) {
  const { page, writes, armed } = owner
  const text = first ? peerText : lostText
  const own = serial ? page.waitForResponse(selected + '/messages') : null
  let other
  const { fresh, recent } = await hold(owner, text, async () => {
    other = await advance(peer, first)
    if (serial) armed.text = text
  })
  const current =
    fresh.thread.activeTurnId === turn &&
    fresh.serialMessages === serial &&
    !!fresh.inputVersion &&
    fresh.inputVersion !== before.inputVersion &&
    (before.thread.activeTurnId ?? null) === (first ? null : turn) &&
    recent.items.some((r) => matches(r, other))
  if (serial) {
    const answer = await own
    const data = writes.at(-1)
    await owner.sent(first ? 2 : 4).waitFor()
    check(
      first ? 'W17-060' : 'W17-061',
      current &&
        answer.ok() &&
        matches(await answer.json(), data.operationId) &&
        !armed.text &&
        data.inputVersion === fresh.inputVersion &&
        message(data, text, turn) &&
        data.operationId !== other &&
        writes.length === (first ? 1 : 2) &&
        (await owner.input.inputValue()) === '',
      (first ? '空闲时第二台先发起轮次' : '同一活动轮次第二台先追加') +
        '，Python 明示支持连续输入，第一台仅使用最新输入版本和对应轮次追加一次',
    )
  } else {
    await page.getByText(stale, { exact: true }).waitFor()
    check(
      first ? 'FE6.turn.serial.blocked' : 'W17-066',
      current && !writes.length && !armed.text && (await owner.input.inputValue()) === text,
      first
        ? 'Rust 未提供跟随能力，第二台先发起任务，第一台不自动追加'
        : 'Rust 无连续输入能力，同一轮次出现新输入版本，第一台拒绝追加、原文保留且零消息写入',
    )
  }
}
async function run(owner, peer) {
  assert.notEqual(owner.session.deviceId, peer.session.deviceId)
  if (shifts) await shift(owner, peer)
  else {
    await ahead(owner, peer, true, owner.control)
    const active = await refresh(owner, turn)
    await refresh(peer, turn)
    await ahead(owner, peer, false, active)
    assert.equal(peer.writes.length, 2)
  }
}
await pair(() => device((owner) => device((peer) => run(owner, peer))))
