import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focused = (el) => el.evaluate((el) => el === document.activeElement)
const offsets = {
  ArrowLeft: [-24, 0],
  ArrowUp: [-24, -24],
  ArrowRight: [0, -24],
  ArrowDown: [0, 0],
  Home: [0, 0],
}
export async function focus(plan) {
  const id = 'W19-023'
  check(
    id,
    [await focused(plan), await plan.getAttribute('tabindex'), await plan.getAttribute('aria-description')],
    [true, '0', '拖动标题栏移动浮窗。聚焦浮窗时可用方向键移动，Home 键复位。'],
  )
}
export async function late(p, plan) {
  const id = 'W19-024'
  check(
    id,
    [await plan.isVisible(), await focused(plan), await focused(p.locator('textarea'))],
    [true, false, true],
  )
}
export async function observe(panel) {
  await panel.evaluate((el) => {
    window.capture = null
    el.addEventListener('pointerdown', (e) => {
      window.dragType = e.pointerType
      window.dragIntent = [el.offsetLeft - e.clientX, el.offsetTop - e.clientY]
    })
    el.addEventListener('pointermove', (e) => {
      if (el.hasPointerCapture(e.pointerId)) window.lastPoint = [e.clientX, e.clientY]
    })
    el.addEventListener('keydown', (e) => {
      window.planKey = e
    })
    el.addEventListener('gotpointercapture', (e) => {
      window.capture = [e.pointerType, el.hasPointerCapture(e.pointerId)]
    })
  })
}
export async function modified(panel, modifier, key, x, y) {
  const ids = {
    ArrowLeft: { Shift: 'W19-491', Control: 'W19-492', Alt: 'W19-493', Meta: 'W19-494' },
    ArrowRight: { Shift: 'W19-495', Control: 'W19-496', Alt: 'W19-497', Meta: 'W19-498' },
    ArrowUp: { Shift: 'W19-499', Control: 'W19-500', Alt: 'W19-501', Meta: 'W19-502' },
    ArrowDown: { Shift: 'W19-503', Control: 'W19-504', Alt: 'W19-505', Meta: 'W19-506' },
    Home: { Shift: 'W19-507', Control: 'W19-508', Alt: 'W19-509', Meta: 'W19-510' },
  }
  const id = ids[key][modifier]
  const [dx, dy] = offsets[key]
  const result = await panel.evaluate((el, modifier) => {
    const e = window.planKey
    return [
      el === document.activeElement,
      e.key,
      e.defaultPrevented,
      e.getModifierState(modifier),
      el.offsetLeft,
      el.offsetTop,
    ]
  }, modifier)
  check(id, result, [true, key, true, true, x + dx, y + dy])
  if (key === 'Home') {
    check(
      id,
      await panel.evaluate((el) =>
        ['--plan-x', '--plan-y'].map((k) => getComputedStyle(el).getPropertyValue(k)),
      ),
      ['', ''],
    )
  }
}
export async function arrow(panel, key, origin) {
  const ids = { ArrowLeft: 'W19-031', ArrowRight: 'W19-032', ArrowUp: 'W19-033', ArrowDown: 'W19-034' }
  const id = ids[key]
  const pos = await panel.boundingBox()
  check(
    id,
    [
      await focused(panel),
      await panel.evaluate(() => [window.planKey.key, window.planKey.defaultPrevented, window.scrollY]),
      Math.round(pos.x - origin.x),
      Math.round(pos.y - origin.y),
    ],
    [true, [key, true, 0], ...offsets[key]],
  )
}
export async function drag(panel, origin) {
  const id = 'W19-027'
  const pos = await panel.boundingBox()
  check(
    id,
    [
      await panel.evaluate(() => window.capture),
      pos.x < origin.x - 70,
      pos.y > origin.y,
      await panel.evaluate((el) => [el.offsetLeft, el.offsetTop]),
      await panel.evaluate((el) => el.onpointermove === null && el.onlostpointercapture === null),
    ],
    [
      ['mouse', true],
      true,
      true,
      await panel.evaluate(() => window.lastPoint.map((value, i) => value + window.dragIntent[i])),
      true,
    ],
  )
}
export async function switchSession(p, open, plan, header) {
  const id = 'W19-020',
    clean = 'W19-022'
  await open('项目 B')
  await plan.waitFor({ state: 'detached' })
  check(
    id,
    [
      await header.getAttribute('aria-expanded'),
      await focused(header),
      await p.locator('.plan-window').count(),
    ],
    ['false', false, 0],
  )
  check(
    clean,
    [
      await p.locator('.session-layers,.session-menu-scrim').count(),
      await p.locator('.chat-heading').getByText('项目 B', { exact: true }).isVisible(),
    ],
    [0, true],
  )
}
export async function observeReturn(p) {
  await button(p, '返回会话列表').evaluate((back) => {
    window.chatRefocused = false
    document.addEventListener('focusin', ({ target }) => {
      if (target !== back && target.closest('.chat-header')) window.chatRefocused = true
    })
  })
}
export async function list(ctx) {
  const id = 'W19-021'
  const p = ctx.page
  await button(p, '展开导航侧栏').waitFor()
  // Chromium may blur the tapped back button after painting the list.
  // Keep observing any explicit focus restoration during that transition.
  await p.waitForFunction(() => !document.activeElement?.closest('.chat-header'))
  check(
    id,
    [
      await p.locator('.session-layers,.plan-window').count(),
      await p.locator('.sessions:visible').count(),
      await p.evaluate(() => window.chatRefocused || !!document.activeElement?.closest('.chat-header')),
      ctx.commandWrites,
    ],
    [0, 1, false, []],
  )
}
export async function touchMove(ctx, touch, launch) {
  if (!touch) return
  const move = 'W19-028',
    bounds = 'W19-038'
  const p = ctx.page
  await launch(p, true)
  const panel = p.locator('.plan-window')
  await button(panel, '缩小工作计划').tap()
  await observe(panel)
  const origin = await panel.boundingBox()
  const { x, y } = await panel.locator('.task-title').boundingBox()
  // Playwright exposes native touch drags only on Chromium. Other engines
  // retain real mouse capture and relay touch pointer events to the handler.
  const native = p.context().browser().browserType().name() === 'chromium'
  const client = native
    ? await p.context().newCDPSession(p)
    : await (await import('../held-pointer.mjs')).heldPointer(p, 2)
  const send = (type, dy) =>
    client.send('Input.dispatchTouchEvent', { type, touchPoints: dy ? [{ x: x + 5, y: y + dy }] : [] })
  try {
    await send('touchStart', 10)
    await send('touchMove', 70)
    await send('touchMove', 360)
    await send('touchEnd')
  } finally {
    await client.detach()
  }
  const box = await panel.boundingBox()
  check(
    move,
    [
      await panel.evaluate(() => [window.dragType, ...window.capture]),
      box.y > origin.y + 70,
      box.y + box.height <= p.viewportSize().height,
      ctx.commandWrites,
    ],
    [['touch', native ? 'touch' : 'mouse', true], true, true, []],
  )
  await p.setViewportSize({ width: 568, height: 320 })
  await p.waitForFunction(() => document.querySelector('.plan-window')?.getBoundingClientRect().bottom <= 320)
  const fits = await panel.evaluate((el) => {
    const r = el.getBoundingClientRect(),
      layer = el.parentElement.getBoundingClientRect()
    return [
      r.width <= 448,
      r.height <= 600,
      r.left >= layer.left,
      r.top >= layer.top,
      Math.round(r.right) <= Math.round(layer.right),
      Math.round(r.bottom) <= Math.round(layer.bottom),
      window.scrollY,
    ]
  })
  check(bounds, fits, [true, true, true, true, true, true, 0])
}
