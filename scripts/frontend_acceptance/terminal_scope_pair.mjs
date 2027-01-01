import assert from 'node:assert/strict'
import { api, button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, probe, signal, until } from './terminal_probe.mjs'

let last
async function prepare(page) {
  page.on('websocket', (socket) => {
    if (!socket.url().endsWith('/api/v2/events')) return
    socket.on('framereceived', ({ payload }) => {
      if (typeof payload !== 'string') return
      const f = JSON.parse(payload)
      if (f.type === 'targets.changed') last = f.targets
    })
  })
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { page, header, panel, activate } = ctx
  const scenario = process.env.FE9_SCOPE ?? 'switch'
  const row = (name) => page.locator('.thread-entry').filter({ has: exact(page, 'alpha ' + name) })
  const click = (name) => activate(button(panel, name))
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const report = menu.locator('.terminal-summary')
  const hide = async () => {
    await click('收起终端')
    await panel.waitFor({ state: 'hidden' })
  }
  async function pick(name, refused = false) {
    if (narrow && (await button(page, '返回会话列表').isVisible()))
      await activate(button(page, '返回会话列表'))
    const entry = row(name)
    ctx.thread = await entry.getAttribute('data-thread-id')
    const path =
      api + 'targets/' + encodeURIComponent(ctx.target) + '/threads/' + encodeURIComponent(ctx.thread)
    const [control] = await Promise.all([
      page.waitForResponse(path + '/control'),
      activate(entry.locator('.thread-row')),
    ])
    if (refused) {
      return [403, 404].includes(control.status())
    }
    const data = await control.json()
    assert.ok(
      control.ok() && data.thread.id === ctx.thread && data.thread.attached && data.epoch === ctx.epoch,
    )
    await header.waitFor()
  }
  async function inspect(hold) {
    await activate(button(page, '当前会话更多操作'))
    await report.waitFor()
    if (hold) await signal('hold')
    const n = ctx.streams.length
    await activate(report)
    if (hold) await signal('started')
    await until(() => ctx.streams[n]?.sent.join() === 'inspect')
    const s = ctx.streams[n]
    assert.ok(s.scope && !s.slot && !s.frames && (!hold || (!s.closed && (await report.isDisabled()))))
    return s
  }
  const first = await attach(ctx)
  await until(() => first.status.length)
  if (scenario === 'capacity') {
    for (let i = 2; i <= 4; i++) {
      if (narrow) await click('终端 ' + (i - 1) + ' 管理')
      await click('添加终端')
      await until(() => ctx.streams[i - 1]?.status.length)
      const s = ctx.streams[i - 1]
      assert.ok(s.scope && s.slot === i && s.readySlot === i && s.actual && !s.resumed && !s.frames)
    }
    await hide()
    await pick('history')
    let warned = false
    page.once('dialog', async (d) => {
      warned = d.type() === 'alert' && d.message() === '本页最多打开 4 个终端，请先断开不再使用的终端。'
      await d.dismiss()
    })
    await activate(header)
    await until(() => ctx.streams[4]?.closed)
    const extra = ctx.streams[4]
    check(
      'W23-053',
      warned &&
        ctx.streams.length === 5 &&
        !extra.sent.length &&
        !extra.received.length &&
        !extra.frames &&
        (await page.locator('.ssh-terminal').count()) === 4 &&
        ctx.streams.slice(0, 4).every((s) => s.sent.join() === 'open' && !s.frames && !s.closed) &&
        (await confirmed(ctx)),
      '已开启四个模拟持久槽位，切换到另一条预先加载的合成会话主动开窗。仅取消第五次预握手并提示先断开，前四条通道不受影响',
    )
    return
  }
  await hide()
  if (scenario === 'epoch') {
    const read = await inspect(true)
    const old = last?.[ctx.target]
    assert.ok(old?.epoch === ctx.epoch)
    await signal('epoch')
    await until(
      () => read.closed && first.closed && last !== undefined && last[ctx.target]?.epoch !== ctx.epoch,
    )
    await signal('done')
    check(
      'W23-036',
      ctx.streams.length === 2 &&
        !read.received.length &&
        read.sent.join() === 'inspect' &&
        !(await page.locator('.ssh-terminal').count()) &&
        !(await report.count()) &&
        !first.sent.includes('end') &&
        (await confirmed(ctx)),
      '仅使隔离管理器的已验证账号代次失效。工作台收到真实 targets.changed，旧观测和窗口移除，在途只读连接撤销，无补发',
    )
    return
  }
  await pick('history')
  const second = await attach(ctx)
  await until(() => second.status.length)
  assert.ok(first.actual !== second.actual && second.status[0].state === 'active')
  await hide()
  const stale = await inspect(true)
  await activate(button(menu, '关闭会话管理'))
  await until(() => stale.closed)
  await signal('done')
  await pick('current')
  const quiet = ctx.streams.length === 3 && !first.closed && !second.closed
  const fresh = await inspect(false)
  await until(() => fresh.closed && fresh.rows?.length === 1)
  check(
    'W23-031',
    quiet &&
      ctx.streams.length === 4 &&
      stale.sent.join() === 'inspect' &&
      !stale.received.length &&
      fresh.rows[0].instance === first.actual &&
      fresh.rows[0].state === 'idle' &&
      (await report.filter({ hasText: '前台空闲' }).isVisible()) &&
      !first.closed &&
      !second.closed,
    '两条合成会话事先均为已加载。退出原会话菜单撤销在途核对，切换本身未另开连接，明确点击后只检查新会话原实例',
  )
  await activate(button(menu, '关闭会话管理'))
  await signal('deny')
  const denied = await pick('history', true)
  await until(() => second.closed)
  await until(
    async () => (await page.locator('.ssh-terminal').count()) === 1 && !(await row('history').count()),
  )
  const scoped = ctx.streams.length === 4 && !first.closed
  await pick('current')
  await activate(header)
  await panel.waitFor()
  // The last selected group was removed. Switching groups prepares one
  // handshake, then finds the surviving pane and cancels it before open.
  await until(() => ctx.streams[4]?.closed)
  const unused = ctx.streams[4]
  check(
    'W23-013',
    denied &&
      second.closed &&
      !second.sent.includes('end') &&
      scoped &&
      !unused.sent.length &&
      !unused.received.length &&
      !unused.frames &&
      ctx.streams.length === 5 &&
      !first.closed &&
      first.sent.join() === 'open' &&
      (await button(panel, '粘贴').isEnabled()) &&
      (await confirmed(ctx)),
    '仅收紧隔离管理器的会话允许列表。原会话读取被拒，旧行和该面板移除。另一会话重显原面板，预握手在发送开窗前取消，无新 PTY 或结束请求',
  )
}
await probe(run, prepare)
