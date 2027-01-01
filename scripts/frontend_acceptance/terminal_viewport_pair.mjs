import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, manage, probe, until } from './terminal_probe.mjs'

const focused = (loc) => loc.evaluate((el) => document.activeElement === el)
const close = (x, y) => Math.abs(x - y) <= 1
const same = (one, two) => ['x', 'y', 'width', 'height'].every((k) => close(one[k], two[k]))
async function settled(page) {
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
}
async function fit(panel, rect) {
  const box = await panel.boundingBox()
  return box && same(box, { x: 0, y: 0, ...rect })
}
async function waitSize(ctx, s, n) {
  await until(
    async () =>
      s.sizes.length > n && s.sizes.at(-1)[1] === (await ctx.panel.locator('.xterm-rows>div').count()),
  )
  return !s.closed && !s.frames && (await confirmed(ctx))
}
async function desktop(ctx, s) {
  const { panel, page, activate } = ctx
  const chat = page.locator('.chat')
  const bar = panel.locator('header')
  const title = bar.locator('strong')
  const start = await panel.boundingBox()
  await bar.evaluate((el) => {
    const state = (window.grabs = { on: 0, off: 0 })
    el.addEventListener('gotpointercapture', () => state.on++)
    el.addEventListener('lostpointercapture', () => state.off++)
    el.dispatchEvent(new PointerEvent('pointerdown', { button: 2, bubbles: true }))
    el.querySelector('button').dispatchEvent(new PointerEvent('pointerdown', { button: 0, bubbles: true }))
  })
  assert.ok(await bar.evaluate((el) => !el.onpointermove && !window.grabs.on))
  const b = await title.boundingBox()
  await page.mouse.move(b.x + 10, b.y + 6)
  await page.mouse.down()
  await page.mouse.move(1350, 831, { steps: 5 })
  const moved = await panel.boundingBox()
  check(
    'W23-133',
    (await page.evaluate(() => window.grabs.on === 1)) &&
      !same(start, moved) &&
      close(moved.x + moved.width, 1360) &&
      close(moved.y + moved.height, 840),
    '桌面标题主键拖动有指针捕获，右下限制在视口内；非主键或标题按钮的单独按下未启动拖动',
  )
  await page.mouse.up()
  // Keep the pointer away from the navigation rail, which expands on hover.
  await page.mouse.move(890, 124)
  await until(() => bar.evaluate((el) => window.grabs.off === 1 && !el.onpointermove))
  check(
    'W23-134',
    same(moved, await panel.boundingBox()),
    '释放捕获后移除移动处理，后续鼠标移动没有改变最后位置',
  )
  const before = await chat.boundingBox()
  assert.equal(await page.locator('.workspace.rail-expanded').count(), 0)
  const buttons = panel.locator('header .header-more')
  const graphic = () => buttons.locator('svg').evaluate((el) => el.innerHTML)
  const original = await graphic()
  await buttons.hover()
  check(
    'W23-248',
    (await buttons.getAttribute('title')) === '最大化终端' && !s.frames,
    '悬停普通窗口尺寸按钮，标题为最大化终端',
  )
  await activate(button(panel, '最大化终端'))
  await settled(page)
  await until(() => fit(panel, { width: 1360, height: 840 }))
  const max = await graphic()
  check(
    'W23-136',
    (await fit(panel, { width: 1360, height: 840 })) &&
      original !== max &&
      (await buttons.getAttribute('aria-pressed')) === 'true' &&
      same(before, await chat.boundingBox()),
    '最大化占满桌面，按下状态与图标改变，底层聊天位置尺寸保持',
  )
  await buttons.hover()
  check(
    'W23-249',
    (await buttons.getAttribute('title')) === '还原终端' && !s.frames,
    '悬停最大化后的尺寸按钮，标题为还原终端',
  )
  await activate(button(panel, '还原终端'))
  await settled(page)
  check(
    'W23-137',
    same(moved, await panel.boundingBox()) &&
      same(before, await chat.boundingBox()) &&
      original === (await graphic()) &&
      (await buttons.getAttribute('aria-pressed')) === 'false',
    '还原后返回上次浮窗几何位置、图标及按下状态，聊天布局未变',
  )
  const n = s.sizes.length
  await page.setViewportSize({ width: 1080, height: 720 })
  const adapted = await waitSize(ctx, s, n)
  const box = await panel.boundingBox()
  check(
    'W23-135',
    adapted && close(box.x + box.width, 1080) && close(box.y + box.height, 720),
    '缩小桌面视口后，原贴边浮窗重新限制在可见范围，仿真器行数与新尺寸一致',
  )
}
async function compact(ctx, s) {
  const { panel, page, activate } = ctx
  const key = (k) => button(panel, k)
  const tap = (k) => activate(key(k))
  const pressed = async (k) => (await key(k).getAttribute('aria-pressed')) === 'true'
  const screen = panel.locator('.screen')
  const keyboard = panel.locator('.terminal-keyboard')
  const state = async () =>
    page.evaluate(() => ({ has: !!history.state?.terminalPage, n: window.mobilePushes }))
  await until(async () => (await state()).has)
  const initial = (await state()).n
  await page.evaluate(() => history.back())
  await panel.waitFor({ state: 'hidden' })
  check(
    'W23-132',
    initial === 1 &&
      !(await state()).has &&
      (await ctx.header.isVisible()) &&
      !s.closed &&
      s.sent.join() === 'open',
    '窄屏浏览器后退离开本页终端历史层，只收起窗口，原会话和连接保留',
  )
  await activate(ctx.header)
  await panel.waitFor()
  await page.evaluate(() => {
    window.dispatchEvent(new Event('resize'))
    window.dispatchEvent(new Event('resize'))
  })
  await settled(page)
  const again = await state()
  check(
    'W23-146',
    again.has && again.n === 2 && ctx.streams.length === 1,
    '第一次显示和收起后重新展示各推入一次返回标记，连续调整没有重复添加',
  )
  await page.setViewportSize({ width: 760, height: 810 })
  await until(() => fit(panel, { width: 760, height: 810 }))
  check(
    'W23-138',
    (await keyboard.isVisible()) && (await panel.evaluate((el) => el.matches('.compact'))),
    '宽度恰为 760 时紧凑布局填满竖屏可见视口',
  )
  const seen = await screen.boundingBox()
  const h = async () => await key('Esc').evaluate((el) => el.getBoundingClientRect().height)
  const initialHeight = await h()
  const n = s.sizes.length
  await panel.evaluate((root) => {
    const observer = new MutationObserver(() => {
      if (!root.querySelector('.terminal-keyboard.command')) return
      observer.disconnect()
      const host = root.querySelector('.screen')
      window.clippedGrid =
        host.querySelector('.xterm-screen').clientHeight > host.clientHeight &&
        getComputedStyle(host).overflow === 'clip'
    })
    observer.observe(root, { childList: true, subtree: true })
  })
  await tap('命令键盘')
  const shrunk = await waitSize(ctx, s, n)
  const placed = await screen.boundingBox()
  check(
    'W23-409',
    shrunk &&
      seen.height > placed.height &&
      (await page.evaluate(() => window.clippedGrid)) &&
      (await screen.evaluate((el) => el.querySelector('.xterm-screen').clientHeight <= el.clientHeight)),
    '展开命令键盘压缩可用高度。新行列适配前旧网格超出部分被裁剪，随后实际行数与提交一致',
  )
  await key('收起键盘').focus()
  await page.keyboard.press('Tab')
  const tab = await key('q').evaluate((el) => {
    const st = getComputedStyle(el)
    return (
      el === document.activeElement &&
      st.outlineStyle === 'solid' &&
      st.outlineWidth === '2px' &&
      st.outlineOffset === '-2px'
    )
  })
  check(
    'W23-646',
    tab && !s.frames && (await confirmed(ctx)),
    '从收起键盘按钮按 Tab 到首字母，焦点轮廓宽 2 像素且内缩 2 像素，未输入终端',
  )
  await tap('123')
  await tap('更多符号')
  await tap('更多按键')
  await tap('Alt')
  const keep = async () =>
    (await pressed('更多符号')) &&
    (await pressed('Alt')) &&
    (await key('更多按键').getAttribute('aria-expanded')) === 'true'
  const coarse = await page.evaluate(() => matchMedia('(pointer: coarse)').matches)
  if (coarse) {
    await page.setViewportSize({ width: 860, height: 540 })
    await until(() => fit(panel, { width: 860, height: 540 }))
    check(
      'W23-139',
      (await keep()) && (await panel.evaluate((el) => el.matches('.compact'))),
      '浏览器报告粗指针，宽 860、高度恰 540 的横屏仍为紧凑布局',
    )
  } else check('FE9.coarse.unavailable', true, '此模拟设备未报告粗指针，未验短屏粗指针分支')
  const previous = s.sizes.length
  await page.setViewportSize({ width: 359, height: 380 })
  await until(() => fit(panel, { width: 359, height: 380 }))
  check(
    'W23-407',
    (await waitSize(ctx, s, previous)) && (await keep()),
    '连续紧凑模式内调整宽高后，符号、附加行及未使用的 Alt 保留，原通道提交新行列',
  )
  const middle = await h()
  const style = await keyboard.evaluate((el) => {
    const font = (s) => getComputedStyle(el.querySelector(s)).fontSize
    const c = getComputedStyle(el)
    return {
      fonts: [
        font('.aux button'),
        font('.bottom button:not(.special)'),
        font('.line:first-child button'),
        font('.special'),
      ].join(),
      interaction:
        (c.userSelect === 'none' || c.webkitUserSelect === 'none') &&
        getComputedStyle(el.querySelector('button')).touchAction === 'manipulation',
    }
  })
  check(
    'W23-642',
    style.fonts === '13px,13px,19px,16px',
    '359 像素时辅助键和底行 13 像素，普通字符 19 像素，专用切换按键 16 像素',
  )
  await page.setViewportSize({ width: 359, height: 310 })
  await until(() => fit(panel, { width: 359, height: 310 }))
  check(
    'W23-641',
    close(initialHeight, 45) &&
      close(middle, 38) &&
      close(await h(), 32) &&
      style.interaction &&
      placed.height < seen.height,
    '810、380、310 高度分别核对 45、38、32 像素键高，按键区域禁选字并采用 manipulation，展开后让出显示区',
  )
}
async function visual(ctx, s) {
  const { panel, page } = ctx
  const width = 390,
    height = 844
  await page.setViewportSize({ width, height })
  await until(() => fit(panel, { width, height }))
  const update = async (type, rect) => {
    await page.evaluate(
      ({ type, rect }) => {
        const view = window.visualViewport
        if (!view) throw Error('Visual viewport unavailable')
        for (const [name, v] of Object.entries(rect))
          Object.defineProperty(view, name, { configurable: true, value: v })
        view.dispatchEvent(new Event(type))
      },
      { type, rect },
    )
    await settled(page)
    return fit(panel, { x: rect.offsetLeft, y: rect.offsetTop, width: rect.width, height: rect.height })
  }
  const projected = { offsetLeft: 5, offsetTop: 18, width: 379, height: 796 }
  check(
    'W23-141',
    (await update('scroll', projected)) && !s.closed,
    '在浏览器投影视口滚动，面板同步可视区域位置、宽度和高度',
  )
  const n = s.sizes.length
  check(
    'W23-142',
    (await update('resize', { ...projected, height: 492 })) && (await waitSize(ctx, s, n)),
    '仅投影视觉视口高度缩小至 492 像素模拟软键盘遮挡，底边与可见区一致，提交更新行列',
  )
  await page.evaluate(() => {
    for (const name of ['offsetLeft', 'offsetTop', 'width', 'height']) delete visualViewport[name]
    visualViewport.dispatchEvent(new Event('resize'))
  })
  await until(() => fit(panel, { width, height }))
  const after = s.sizes.length
  await page.setViewportSize({ width: 430, height: 760 })
  await until(() => fit(panel, { width: 430, height: 760 }))
  check(
    'W23-143',
    (await waitSize(ctx, s, after)) && !s.frames,
    '实际调整浏览器视口至 430 × 760，原窗口位置尺寸与可见区域一致，未模拟浏览器页面缩放倍率',
  )
}
async function transition(ctx, s) {
  const { panel, page, activate } = ctx
  const tap = (k) => activate(button(panel, k))
  await tap('粘贴')
  await page.waitForFunction(() => !!window.completePaste)
  const before = s.sizes.length
  await page.setViewportSize({ width: 1024, height: 720 })
  await until(() => panel.evaluate((el) => !el.matches('.compact')))
  const restored = await waitSize(ctx, s, before)
  const geometry = await panel.boundingBox()
  check(
    'W23-140',
    restored &&
      geometry.width < 1024 &&
      geometry.height < 720 &&
      (await button(panel, '最大化终端').isVisible()) &&
      !(await panel.locator('.terminal-keyboard').count()),
    '紧凑条件解除，宽屏恢复桌面浮窗和尺寸控制，触摸键盘移除',
  )
  await page.evaluate(() => window.completePaste())
  await panel.locator('.xterm-helper-textarea').focus()
  const n = s.sizes.length
  await page.setViewportSize({ width: 760, height: 720 })
  await until(() => fit(panel, { width: 760, height: 720 }))
  check(
    'W23-144',
    (await waitSize(ctx, s, n)) && (await panel.evaluate((el) => el.matches('.compact'))),
    '从宽屏回到 760 宽，媒体条件改变后切换为可视视口大小并重新适配',
  )
  check(
    'W23-408',
    !(await focused(panel.locator('.xterm-helper-textarea'))) &&
      (await panel.locator('.terminal-keyboard.read').isVisible()) &&
      !s.frames &&
      !ctx.invalid &&
      (await confirmed(ctx)),
    '命令模式跨越紧凑断点后旧粘贴作废，桌面输入框在切回手机时失焦，恢复阅读单行。未覆盖切换时已打开的只读快照',
  )
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { panel, page, header, activate } = ctx
  await page.evaluate(() => {
    const push = history.pushState
    window.mobilePushes = 0
    history.pushState = function (data, ...args) {
      if (data?.terminalPage) window.mobilePushes++
      return push.call(this, data, ...args)
    }
    navigator.clipboard.readText = () =>
      new Promise((resolve) => {
        window.completePaste = () => {
          delete window.completePaste
          resolve('k')
        }
      })
  })
  await header.focus()
  const s = await attach(ctx)
  if (narrow) {
    await compact(ctx, s)
    await visual(ctx, s)
    await transition(ctx, s)
  } else await desktop(ctx, s)
  if (narrow) await activate(button(panel, '命令键盘'))
  await activate(button(panel, '粘贴'))
  await page.waitForFunction(() => !!window.completePaste)
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  await page.evaluate(() => window.completePaste())
  await settled(page)
  const hidden =
    (await focused(header)) && !s.frames && !s.closed && s.sent.join() === 'open' && (await confirmed(ctx))
  if (!narrow) check('W23-251', hidden, '桌面收起后焦点回到打开控件，原连接保持')
  await activate(header)
  await panel.waitFor()
  check(
    'W23-131',
    hidden &&
      (!narrow || (await panel.locator('.terminal-keyboard.read').isVisible())) &&
      ctx.streams.length === 1 &&
      !s.frames,
    '收起保留连接并退回原控件，迟到剪贴板读取作废，再次打开不重连，窄屏回到阅读行',
  )
  await manage(ctx, true)
  let accepted = false
  page.once('dialog', async (d) => {
    accepted = d.type() === 'confirm' && d.message().includes('结束终端 1')
    if (accepted) await d.accept()
    else await d.dismiss()
  })
  await activate(button(panel, '断开终端'))
  await panel.waitFor({ state: 'detached' })
  await until(() => s.closed)
  assert.ok(accepted && s.sent.join() === 'open,close' && !s.frames)
  if (!narrow) check('W23-252', await focused(header), '桌面明确确认断开临时终端，恢复仍在原页的打开控件焦点')
}
await probe(run)
