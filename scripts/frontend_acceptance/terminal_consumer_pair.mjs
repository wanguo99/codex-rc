import assert from 'node:assert/strict'
import { button, check } from './registry_fixture.mjs'
import { attach, confirmed, manage, probe, signal, until } from './terminal_probe.mjs'

// Only the isolated page sees these projected inbound events. No malformed
// request is sent. Check the original stream independently on the wire.
async function projected(ctx, frame) {
  await ctx.page.evaluate((data) => {
    const ws = window.fixtureSocket
    const emit = (value) => ws.dispatchEvent(new MessageEvent('message', { data: value }))
    if (ws.readyState !== WebSocket.OPEN) throw Error('Fixture transport unavailable')
    if (data === 'early' || data === 'backlog') {
      const marker = new TextEncoder().encode('RCFIX')
      if (data === 'early') emit(marker.buffer)
      else {
        const bytes = new Uint8Array(1048576)
        bytes.set(marker)
        emit(new Uint8Array([32]).buffer)
        emit(bytes.buffer)
      }
    } else if (data === 'invalid') emit('{')
    else emit(JSON.stringify(data))
  }, frame)
}
async function stopped(ctx, s, label, pendingOpen = false) {
  await until(() => s.closed)
  await ctx.panel.locator('.notice').filter({ hasText: label }).waitFor()
  // Firefox may expose the fixture's refusal on the wire after close was
  // requested. No channel was granted and the capacity notice must survive.
  const refused = pendingOpen && s.received.join() === 'error' && s.error === 'connection'
  return (
    s.sent.join() === 'open,close' &&
    (refused || (!s.error && (!pendingOpen || !s.received.length))) &&
    !s.frames &&
    !s.bytes &&
    (await button(ctx.panel, '粘贴').isDisabled()) &&
    (await ctx.panel.locator('.xterm-rows').evaluate((el) => !el.textContent.includes('RCFIX'))) &&
    (await confirmed(ctx))
  )
}
async function inventory(ctx, s) {
  await manage(ctx, true)
  const { panel } = ctx
  const list = panel.locator('.inventory-rows>div>span:first-child')
  const summary = panel.locator('.inventory summary')
  const present = async (text) => (await list.allTextContents()).join() === text
  const [first] = s.status[0].rows
  const row = (slot, state = 'idle', time = 1, name = String(slot)) => ({
    slot,
    state,
    confirmedAt: first.confirmedAt + time,
    instance: name.repeat(32),
  })
  const post = (slots) => projected(ctx, { type: 'inventory', slots })
  const bad = [
    [first, row(2), row(3), row(4), row(1)],
    [first, row(2), row(2)],
    [row(0)],
    [row(5)],
    [row(2.5)],
    [row(2, 'invalid')],
    [row(2, 'active', 1, 'A')],
    [{ ...row(2), instance: 'b'.repeat(31) }],
    [{ ...row(2), instance: 'b'.repeat(33) }],
    ...[0, -1, 1.2, 8640000000000001, '1'].map((confirmedAt) => [{ ...row(2), confirmedAt }]),
  ]
  for (const rows of bad) {
    await post(rows)
    assert.ok(
      (await summary.filter({ hasText: '状态未知，已保留上次记录。' }).count()) === 1 &&
        (await present('终端 1 · 前台空闲')),
    )
    await post([first])
    assert.ok((await summary.filter({ hasText: '前台空闲' }).count()) === 1)
  }
  await post([row(4), row(3, 'ended'), row(2), first])
  check(
    'W23-017',
    (await present('终端 1 · 前台空闲,终端 2 · 前台空闲,终端 3 · 已结束,终端 4 · 前台空闲')) &&
      !s.closed &&
      !s.rows,
    '仅投影到浏览器消费者。超限、重复、越界、无效状态时间或实例均整表拒绝，四条有效槽位按槽号显示，原服务未发检查帧',
  )
  await post([row(2, 'active', 2, 'b')])
  await post([row(2, 'idle', 1), row(3, 'active', 3), row(4, 'active', 1, 'c')])
  check(
    'W23-018',
    (await present('终端 1 · 前台空闲,终端 2 · 运行中,终端 3 · 已结束,终端 4 · 前台空闲')) &&
      !s.closed &&
      !s.frames &&
      !s.rows,
    '仅投影到浏览器消费者。新时间不同实例替换第 2 槽，过时更新、同刻异实例及已结束实例的重现均未覆盖有效记录',
  )
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { header, panel, activate } = ctx
  const click = (k) => activate(button(panel, k))
  const capacity = '终端连接数或请求频率已达上限。'
  await activate(header)
  await signal('pending')
  const first = ctx.streams[0]
  assert.ok(first.scope && first.size && !first.received.length)
  await projected(ctx, 'early')
  // Release the dependency after the browser requests close. Waiting for the
  // network close before unblocking the server can deadlock the handshake.
  await until(() => first.sent.join() === 'open,close')
  assert.ok(await ctx.page.evaluate(() => window.fixtureSocket.readyState >= WebSocket.CLOSING))
  assert.deepEqual(first.received, [])
  await signal('release')
  check(
    'W23-071',
    await stopped(ctx, first, capacity, true),
    '仅在浏览器投影早到输出。已开窗尚未就绪时显示容量提示，未渲染测试标记，真实通道发 close',
  )
  await click('关闭')
  await panel.waitFor({ state: 'detached' })
  const s = await attach(ctx)
  await until(() => s.status.length)
  await inventory(ctx, s)
  await projected(ctx, 'backlog')
  check(
    'W23-072',
    await stopped(ctx, s, capacity),
    '已就绪后仅在浏览器同步投影 1 字节及 1 MiB 的积压，未显示超限标记，容量提示后只关闭当前通道',
  )
  async function resume() {
    const n = ctx.streams.length
    await click('接回终端')
    await until(() => ctx.streams.length === n + 1 && ctx.streams[n].status.length)
    const next = ctx.streams[n]
    assert.ok(next.instance === s.actual && next.resumed)
    return next
  }
  const malformed = await resume()
  await projected(ctx, 'invalid')
  const guarded = await stopped(ctx, malformed, '终端数据格式不正确。')
  const unknown = await resume()
  await projected(ctx, { type: 'error', code: 'fixture-unrecognized' })
  check(
    'W23-101',
    guarded && (await stopped(ctx, unknown, '终端连接已结束。')) && ctx.streams.length === 4,
    '仅在消费者投影无法解析的控制消息与未知错误码，分别显示格式错误与通用提示，每个可写通道只发一次关闭，原服务无错误帧',
  )
}
await probe(run)
