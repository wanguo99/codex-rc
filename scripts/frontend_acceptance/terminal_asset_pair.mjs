import assert from 'node:assert/strict'
import { button, check, narrow, origin } from './registry_fixture.mjs'
import { exact, probe, signal, until } from './terminal_probe.mjs'

const mode = process.env.FE9_ASSET ?? 'held'
async function run(ctx) {
  if (!ctx.enabled) return
  const { page, activate, panel, header } = ctx
  const gate = Promise.withResolvers()
  const opening = exact(page, '正在打开 SSH 终端…')
  let requested = 0,
    invalid = false
  const asset = (url) =>
    url.origin === origin && /^\/assets\/SshTerminal-[A-Za-z0-9_-]+\.js$/.test(url.pathname)
  await page.route(asset, async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || !asset(new URL(req.url()))) {
      invalid = true
      return route.abort()
    }
    requested++
    await gate.promise
    return mode === 'failed' ? route.abort('failed') : route.continue()
  })
  await page.evaluate(() => {
    const add = window.addEventListener,
      remove = window.removeEventListener,
      opening = new Set()
    const stats = (window.assetStats = { watching: 0, closed: 0, seen: 0, released: 0 })
    window.addEventListener = function (name, fn, opts) {
      if (name === 'pagehide' && !opts?.signal) {
        opening.add(fn)
        stats.watching = opening.size
      }
      return add.call(this, name, fn, opts)
    }
    window.removeEventListener = function (name, fn, opts) {
      if (name === 'pagehide' && opening.delete(fn)) stats.watching = opening.size
      return remove.call(this, name, fn, opts)
    }
    const monitors = new WeakSet(),
      proto = ResizeObserver.prototype
    const observe = proto.observe,
      disconnect = proto.disconnect
    proto.observe = function (el, ...args) {
      if (el.matches('.ssh-terminal .screen') && !monitors.has(this)) {
        monitors.add(this)
        stats.seen++
      }
      return observe.call(this, el, ...args)
    }
    proto.disconnect = function () {
      if (monitors.delete(this)) stats.released++
      return disconnect.call(this)
    }
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(Base, args) {
        const ws = Reflect.construct(Base, args)
        if (args[0] === 'wss://' + location.host + '/api/v2/terminal') {
          const start = performance.now()
          ws.addEventListener('close', () => {
            stats.closed++
            stats.elapsed = performance.now() - start
          })
        }
        return ws
      },
    })
  })
  const stats = () => page.evaluate(() => window.assetStats)
  const leave = () => page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
  async function preconnect() {
    const n = ctx.streams.length
    await activate(header)
    await opening.waitFor()
    await until(() => requested === 1 && ctx.streams.length === n + 1)
    await page.waitForFunction(() => window.fixtureSocket?.readyState === WebSocket.OPEN)
    const s = ctx.streams[n]
    assert.ok(
      !invalid &&
        !s.sent.length &&
        !s.received.length &&
        !s.closed &&
        !(await panel.count()) &&
        !(await signal()).length &&
        (await stats()).watching === 1,
    )
    return s
  }
  async function cancelled(s) {
    await until(() => s.closed)
    await opening.waitFor({ state: 'detached' })
    return (
      !s.frames &&
      !s.sent.length &&
      !s.received.length &&
      !(await panel.count()) &&
      !(await signal()).length &&
      (await stats()).watching === 0
    )
  }
  try {
    if (mode === 'held') {
      const first = await preconnect()
      await leave()
      check(
        'W23-009',
        await cancelled(first),
        '本地依赖挂起期间触发 pagehide，未使用握手关闭、离页监听移除，未请求 PTY',
      )
      const second = await preconnect()
      const row = (name) =>
        page
          .locator('.thread-entry')
          .filter({ has: exact(page, name) })
          .locator('.thread-row')
      if (narrow) await activate(button(page, '返回会话列表'))
      await activate(row('alpha history'))
      await button(page, '恢复会话').waitFor()
      check(
        'W23-010',
        (await cancelled(second)) && !(await header.count()),
        '挂起期间明确切到未加载历史会话，撤销原选择与握手，未自动恢复或请求 PTY',
      )
      if (narrow) await activate(button(page, '返回会话列表'))
      await activate(row('alpha current'))
      await header.waitFor()
    }
    const s = await preconnect()
    const n = ctx.streams.length
    if (mode === 'expired') {
      await until(async () => s.closed && (await stats()).closed === n, 14500)
      const { elapsed } = await stats()
      assert.ok(
        elapsed >= 9900 &&
          elapsed < 15000 &&
          !s.sent.length &&
          !s.received.length &&
          !(await signal()).length,
      )
    }
    gate.resolve()
    if (mode === 'failed') {
      await exact(page, '终端加载失败，请刷新页面后重试。').waitFor()
      check(
        'W23-008',
        (await cancelled(s)) && requested === 1 && !invalid && ctx.streams.length === n,
        '仅阻断隔离包终端模块，加载失败后提示刷新重试，撤销握手与加载标记，未请求 PTY',
      )
      return
    }
    await panel.waitFor()
    await until(() => ctx.streams.at(-1)?.received.includes('ready'))
    const current = ctx.streams.at(-1)
    const opened =
      current.scope &&
      current.size &&
      current.sent.join() === 'open' &&
      !current.frames &&
      requested === 1 &&
      !invalid &&
      (await signal()).length === 1
    if (mode === 'expired') {
      check(
        'W23-011',
        opened &&
          current !== s &&
          ctx.streams.length === n + 1 &&
          (await page.evaluate(() => !window.fixtureState.invalid)),
        '同源设备握手等待本地模块，约 10 秒在服务 15 秒首帧期限前主动释放。迟到挂载另建握手，仅新连接请求终端',
      )
    } else {
      check(
        'W23-007',
        opened && current === s && ctx.streams.length === n,
        '本地终端模块延迟时已完成同源握手并显示正在打开，只有挂载后才请求 PTY',
      )
      check(
        'W23-062',
        current === s &&
          current.sent.length === 1 &&
          current.received.includes('ready') &&
          ctx.streams.length === n,
        '取用已打开的原握手发送一次开窗参数，未建立第二条交互通道',
      )
    }
    await leave()
    await panel.waitFor({ state: 'detached' })
    await until(() => current.closed)
    check(
      'W23-085',
      current.sent.join() === 'open,close' &&
        !current.frames &&
        !(await page.locator('.ssh-terminal').count()) &&
        (await stats()).watching === 0,
      '已挂载时合成 pagehide，原交互通道收到一次关闭，本页终端被移除，无结束请求',
    )
    const after = await stats()
    check(
      'W23-086',
      after.seen > 0 &&
        after.released === after.seen &&
        !(await page.locator('.ssh-terminal .xterm').count()) &&
        current.sent.join() === 'open,close',
      '面板卸载时屏幕尺寸观察器全部断开，仿真器节点移除，没有重复关闭。未判断堆回收',
    )
  } finally {
    gate.resolve()
  }
}
await probe(run)
