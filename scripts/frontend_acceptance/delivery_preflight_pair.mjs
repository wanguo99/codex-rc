// Hold the real three preflight GETs. Only the controlled variant changes
// the browser's copy of one field in a verified H086 response at a time.
import assert from 'node:assert/strict'
import { api, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import {
  base,
  selected,
  epoch,
  firstText,
  peerText,
  permit,
  open,
  message,
  matches,
} from './delivery_fixture.mjs'

const variant = process.env.RC_TASK_SCENARIO
const changed = '会话状态已变化，请刷新后重新操作。'
let submitted = false
function device(name, visit) {
  return fixture(
    narrow,
    async (page, _writes, activate) => {
      const initial = page.waitForResponse(api + 'targets')
      const ctx = await open(page, activate)
      const list = await (await initial).json()
      ctx.initial = list.items.find((t) => t.id === ctx.control.targetId)
      await visit(ctx)
    },
    (req) => {
      if (!permit(req)) return false
      if (req.method() !== 'POST') return true
      if (
        name !== variant ||
        submitted ||
        req.url() !== selected + '/messages' ||
        req.postDataJSON().text !== firstText
      )
        return false
      submitted = true
      return true
    },
  )
}
async function hold(ctx, text, during, alter) {
  const { page, send, input, control, writes, activate } = ctx
  const startCount = writes.length
  const controlUrl = selected + '/control'
  const urls = [
    controlUrl,
    base + '/operations?' + new URLSearchParams({ threadId: control.thread.id }),
    api + 'targets',
  ]
  await input.fill(text)
  await send.waitFor()
  // Arm only in the click handler. Background traffic before the click,
  // including an older control read that gets cancelled, cannot stand in
  // for the application's own preflight.
  await send.evaluate(
    (el, { urls, alter }) => {
      const native = window.fetch
      let release
      const pause = new Promise((done) => {
        release = done
      })
      const operation = (window.qualify = { release, started: new Set() })
      el.addEventListener(
        'click',
        () => {
          operation.active = true
        },
        { capture: true, once: true },
      )
      window.fetch = async function (input, options) {
        const i = options?.method === 'GET' ? urls.indexOf(new URL(input, location.href).href) : -1
        if (!operation.active || i < 0) return Reflect.apply(native, this, arguments)
        operation.started.add(i)
        await pause
        const response = await Reflect.apply(native, this, arguments)
        if (!alter || i !== 0 || !response.ok) return response
        const data = await response.json()
        const record = alter.field === 'inputVersion' ? data : data.thread
        operation.changed = record[alter.field] !== alter.value
        record[alter.field] = alter.value
        return new Response(JSON.stringify(data), {
          status: response.status,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      operation.restore = () => {
        operation.active = false
        window.fetch = native
        release()
      }
    },
    { urls, alter },
  )
  await activate(send)
  await page.waitForFunction(() => window.qualify.started.size === 3)
  assert.equal(writes.length, startCount)
  assert.equal(await send.count(), 0)
  if (during) await during()
  const requests = new Set()
  const watch = (req) => {
    if (req.method() === 'GET' && urls.includes(req.url())) requests.add(req)
  }
  page.on('request', watch)
  const reads = Promise.all(
    urls.map((url) => page.waitForResponse((r) => r.url() === url && requests.has(r.request()) && r.ok())),
  )
  await page.evaluate(() => window.qualify.restore())
  const replies = await reads
  page.off('request', watch)
  const [fresh, recent, where] = await Promise.all(replies.map((r) => r.json()))
  const target = where.items.find((t) => t.id === control.targetId)
  assert.ok(
    target?.manageable &&
      target.connectionState === 'online' &&
      fresh.thread.id === control.thread.id &&
      fresh.epoch === epoch &&
      fresh.targetId === target.id,
  )
  if (alter) {
    assert.ok(
      fresh.thread.canSend &&
        fresh.thread.attached &&
        !fresh.thread.pendingUncertain &&
        !fresh.thread.activeTurnId &&
        !!fresh.inputVersion,
    )
    await page.waitForFunction(() => window.qualify.changed)
  }
  return { fresh, recent, target }
}

async function current(ctx) {
  const { page, input, send, writes } = ctx
  await input.fill(firstText)
  await send.waitFor()
  // Hold one older control read, already delivered by the service. Preserve
  // its signal so the browser reports the application's real cancellation.
  await page.evaluate((url) => {
    const native = window.fetch
    const timeout = AbortSignal.timeout
    let release
    const pause = new Promise((done) => {
      release = done
    })
    const old = (window.olderRead = { release })
    AbortSignal.timeout = function (ms) {
      if (old.waiting && ms === 15000) old.deadline = true
      return Reflect.apply(timeout, this, [ms])
    }
    window.fetch = async function (path, options) {
      const result = await Reflect.apply(native, this, arguments)
      if (
        !old.waiting &&
        options?.method === 'GET' &&
        new URL(path, location.href).href === url &&
        result.ok &&
        !options.signal.aborted
      ) {
        old.waiting = true
        options.signal.addEventListener(
          'abort',
          () => {
            old.cancelled = true
          },
          { once: true },
        )
        await pause
      }
      return result
    }
  }, selected + '/control')
  await page.waitForFunction(() => window.olderRead.waiting, undefined, { timeout: 18000 })
  const original = ctx.initial
  const response = page.waitForResponse(selected + '/messages')
  let lock = false
  const start = performance.now()
  const { fresh, target, recent } = await hold(ctx, firstText, async () => {
    lock = await page.evaluate(() => {
      const o = window.olderRead
      o.release()
      return o.cancelled && o.deadline
    })
  })
  const ack = await response
  await ctx.sent(1).waitFor()
  check(
    'W17-052',
    lock &&
      performance.now() - start < 15000 &&
      target.configRevision === original.configRevision &&
      !!target.configRevision &&
      fresh.thread.attached &&
      !recent.items.length &&
      ack.ok() &&
      writes.length === 1 &&
      message(writes[0], firstText, null) &&
      fresh.inputVersion === writes[0].inputVersion &&
      matches(await ack.json(), writes[0].operationId),
    '暂缓旧控制读，发送预检主动取消原信号并设置十五秒期限，写入锁内实读三项、匹配目标修订、连接与会话后只写一次',
  )
}

async function unknown(ctx) {
  await device('unknown', async (peer) => {
    assert.notEqual(ctx.session.deviceId, peer.session.deviceId)
    let other
    const { recent, fresh } = await hold(ctx, peerText, async () => {
      await peer.input.fill(firstText)
      const pending = peer.page.waitForResponse(selected + '/messages')
      await peer.activate(peer.send)
      const result = await pending
      other = peer.writes[0].operationId
      assert.ok(result.ok() && matches(await result.json(), other, 'message', 'unknown'))
      await button(peer.page, '核对上次操作').waitFor()
    })
    await ctx.page.getByText(changed, { exact: true }).waitFor()
    await button(ctx.page, '发送失败').waitFor()
    check(
      'W17-073',
      fresh.thread.canSend &&
        recent.items.length === 1 &&
        matches(recent.items[0], other, 'message', 'unknown') &&
        ctx.writes.length === 0 &&
        peer.writes.length === 1 &&
        (await ctx.page.locator('.message.user').filter({ hasText: peerText }).count()) === 1,
      '第一台预检期间第二台收到真实未知回执。首台读到该未决消息，提示状态已变化并保留失败气泡，未越过它发送',
    )
  })
}

async function controlled(ctx) {
  const cases = [
    [
      'W17-067',
      { field: 'inputVersion', value: null },
      '无法核对输入版本，请刷新后再发送。',
      '原输入版本缺失',
    ],
    [
      'W17-053',
      { field: 'collaborationMode', value: 'plan' },
      'Plan 模式已变化，请核对后再发送。',
      '预检时模式变为 Plan',
    ],
    ['W17-070', { field: 'canSend', value: false }, changed, '发送资格已撤销'],
    ['W17-071', { field: 'pendingUncertain', value: true }, changed, '待办不确定'],
    ['W17-072', { field: 'attached', value: false }, changed, '会话已脱离'],
  ]
  let failed = 0
  for (const [id, alter, notice, reason] of cases) {
    const text = 'not sent ' + id
    const { recent } = await hold(ctx, text, null, alter)
    await ctx.page.getByText(notice, { exact: true }).waitFor()
    if (notice === changed) failed++
    const bubbles = ctx.page.locator('.message.user').filter({ hasText: text })
    const retained =
      notice === changed
        ? (await bubbles.count()) === 1 && (await button(bubbles, '发送失败').isVisible())
        : (await ctx.input.inputValue()) === text && !(await bubbles.count())
    check(
      id,
      retained &&
        (await button(ctx.page, '发送失败').count()) === failed &&
        !recent.items.length &&
        ctx.writes.length === 0 &&
        !submitted,
      '仅受控修改本次真实控制快照的一个字段，' + reason + '，明确报错且消息未发出',
    )
  }
}

export { hold }
if (process.argv[1] === import.meta.filename)
  await pair(() => device('current', (ctx) => ({ current, unknown, controlled })[variant](ctx)))
