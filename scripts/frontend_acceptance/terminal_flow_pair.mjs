import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { confirmed, exact, input, manage, probe, signal, until } from './terminal_probe.mjs'

async function desktop(ctx, s) {
  const { page, panel, activate } = ctx
  const field = panel.locator('.xterm-helper-textarea')
  const focused = () => field.evaluate((el) => document.activeElement === el)
  await field.focus()
  const utf = await input(ctx, s, '试', () => page.keyboard.insertText('试'))
  const up = await input(ctx, s, '\x1b[A', () => page.keyboard.press('ArrowUp'))
  await until(() => confirmed(ctx))
  check(
    'W23-149',
    utf && up && s.bytes === 6 && (await focused()),
    '桌面 xterm 真实输入通道，单字 UTF-8 和方向控制序列分别只送三个匹配字节',
  )
  const enter = await input(ctx, s, '\r', () => activate(button(panel, '回车')))
  await until(() => confirmed(ctx))
  check(
    'W23-151',
    enter && (await focused()) && s.frames === 3 && s.bytes === 7,
    '桌面无候选时点击回车只送一个匹配字节，焦点留在 xterm',
  )
  await signal('mouse')
  const tracking = panel.locator('.xterm.enable-mouse-events')
  await tracking.waitFor()
  const screen = await panel.locator('.xterm-screen').boundingBox()
  const [cols, rows] = s.sizes.at(-1)
  assert.ok(cols >= 104 && rows >= 5)
  // Legacy X10 mouse encoding uses a single byte for the column. A column
  // past 95 distinguishes byte-preserving forwarding from a UTF-8 re-encode.
  const pair = [32, 35].map((b) => Buffer.from([27, 91, 77, b, 132, 35]))
  const click = await input(ctx, s, pair, () =>
    page.mouse.click(screen.x + (99.5 * screen.width) / cols, screen.y + (2.5 * screen.height) / rows),
  )
  await until(() => confirmed(ctx))
  await signal('restore')
  await tracking.waitFor({ state: 'detached' })
  check(
    'W23-150',
    click && s.frames === 5 && s.bytes === 19,
    '模拟端仅开启 xterm 鼠标报告。点第 100 列第 3 行，按下、松开各六个匹配字节，超过 ASCII 的列字节没有重编码',
  )
}
async function resize(ctx, s) {
  const { panel, page, activate } = ctx
  const prior = await settledGrid(panel, s)
  if (narrow) await page.setViewportSize({ width: 362, height: 667 })
  else await activate(button(panel, '最大化终端'))
  await settledGrid(panel, s, prior)
  const [cols, rows] = s.sizes.at(-1)
  check(
    'W23-145',
    cols >= 2 &&
      cols <= 500 &&
      rows >= 1 &&
      rows <= 300 &&
      (await panel.locator('.xterm-rows>div').count()) === rows &&
      ctx.streams.length === 1 &&
      !s.frames,
    '布局调整后仅在已就绪的原通道提交尺寸，仿真器行数与末次提交一致，模拟端收到全部调整',
  )
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { page, panel, header, activate } = ctx
  // Compare only the synthetic ready metadata and only in memory.
  let ready
  page.on('websocket', (ws) => {
    if (!ws.url().endsWith('/api/v2/terminal')) return
    ws.on('framereceived', ({ payload }) => {
      if (typeof payload !== 'string') return
      const f = JSON.parse(payload)
      if (f.type === 'ready')
        ready = { title: f.user + '@' + f.host + ':' + f.port, directory: '起始目录 ' + f.cwd }
    })
  })
  await activate(header)
  await until(async () => (await signal()).length === 1)
  const s = ctx.streams[0]
  const paste = button(panel, '粘贴')
  check(
    'W23-064',
    s.scope &&
      s.size &&
      s.sent.join() === 'open' &&
      !s.received.length &&
      !s.frames &&
      (await exact(panel, '连接中').isVisible()) &&
      (await paste.isDisabled()) &&
      (await button(panel, '断开终端').isEnabled()) &&
      (!narrow ||
        (!(await button(panel, '终端 1 管理').count()) &&
          (await panel.locator('.terminal-keyboard.read button:disabled').count()) === 7 &&
          (await panel.locator('.native-input').isDisabled()))),
    '模拟依赖挂起，就绪前显示连接中与可用断开入口，粘贴与窄屏输入均停用',
  )
  await signal('ready')
  await until(async () => ready && (await paste.isEnabled()))
  const focused = await panel.evaluate(
    (el) =>
      document.activeElement === (el.matches('.compact') ? el : el.querySelector('.xterm-helper-textarea')),
  )
  await manage(ctx, true)
  check(
    'W23-065',
    focused &&
      s.received.includes('ready') &&
      (await panel.locator('header strong').getAttribute('title')) === ready.title &&
      (await exact(panel, ready.directory).isVisible()) &&
      (await panel.locator('.xterm-rows>div').count()) > 0,
    '就绪后目标标题、起始目录与同通道服务确认相同，完成布局，桌面聚焦 xterm，窄屏聚焦面板并在管理区查看目录',
  )
  await manage(ctx, false)
  for (const [id, name] of [
    [147, 'keydown'],
    [148, 'keyup'],
  ]) {
    const stopped = await panel.evaluate((el, type) => {
      let arrived = false,
        bubbled = false
      const capture = () => {
        arrived = true
      }
      const leak = () => {
        bubbled = true
      }
      el.addEventListener(type, capture, { capture: true, once: true })
      document.addEventListener(type, leak)
      el.querySelector('.screen').dispatchEvent(new KeyboardEvent(type, { bubbles: true, key: 'Shift' }))
      document.removeEventListener(type, leak)
      return arrived && !bubbled
    }, name)
    check(
      'W23-' + id,
      stopped && !s.frames && ctx.streams.length === 1,
      '合成 ' + name + ' 到达面板，不冒泡到文档，不写入终端',
    )
  }
  await resize(ctx, s)
  if (!narrow) await desktop(ctx, s)
  else {
    await signal('mouse')
    await signal('restore')
  }
  const field = panel.locator('.xterm-helper-textarea')
  const pasteN = async (n) =>
    field.evaluate((el, size) => {
      const ev = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(ev, 'clipboardData', {
        value: { getData: (type) => (type === 'text/plain' ? 'k'.repeat(size) : '') },
      })
      el.dispatchEvent(ev)
      return ev.defaultPrevented
    }, n)
  const backlog = (n) =>
    page.evaluate(
      (v) =>
        Object.defineProperty(window.fixtureSocket, 'bufferedAmount', {
          configurable: true,
          get: () => v,
        }) !== null,
      n,
    )
  await backlog(1048576 - 32769)
  const chunk = await input(ctx, s, [Buffer.alloc(32768, 107), Buffer.of(107)], async () =>
    assert.ok(await pasteN(32769)),
  )
  await until(() => confirmed(ctx))
  check(
    'W23-073',
    chunk && s.frames === (narrow ? 2 : 7) && !s.closed,
    '合成缓冲量正好达到 1 MiB，32769 个普通输入字节仅分成 32768 和 1 两帧到达原模拟端',
  )
  await signal('done')
  await backlog(1048576)
  const before = s.frames
  assert.ok(await pasteN(1))
  await until(() => s.closed)
  check(
    'W23-074',
    s.frames === before &&
      s.sent.join() === 'open,close' &&
      !s.error &&
      (await paste.isDisabled()) &&
      (await panel.locator('.notice').filter({ hasText: '终端连接数或请求频率已达上限。' }).isVisible()) &&
      (await confirmed(ctx)),
    '仅覆盖浏览器 bufferedAmount 为 1 MiB。再输入一字节时本地报告容量不足，关闭原连接，多余字节未到达模拟端',
  )
}
// The closing management drawer and the following viewport change may
// each trigger a fit. Wait for xterm, the browser and the sink to agree.
async function settledGrid(panel, stream, prior = -1) {
  const grid = panel.locator('.xterm-rows>div')
  await until(async () => {
    const count = stream.sizes.length
    if (count <= prior) return false
    await panel.evaluate(
      () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
    )
    const rows = await grid.count()
    const received = (await signal())[0][2]
    return (
      count === received &&
      count === stream.sizes.length &&
      rows > 0 &&
      (!count || rows === stream.sizes.at(-1)[1])
    )
  })
  return stream.sizes.length
}
await probe(run)
