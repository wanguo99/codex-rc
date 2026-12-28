import { check } from './check.mjs'

const before = new WeakMap()
const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const active = (el) => el.evaluate((node) => node === document.activeElement)
const controls = (ctx) => ctx.messages.filter((m) => m.type !== 'resize').map((m) => m.type)
const icon = (el) => el.evaluate((button) => button.querySelector('svg').innerHTML)
const geometry = (el) =>
  el.evaluate((node) => {
    const { x, y, width, height } = node.getBoundingClientRect()
    return [x, y, width, height]
  })

export async function observe(ctx) {
  // Track the real screen observer and keep only a detached screen reference
  // to distinguish removal of xterm from hiding a Vue component.
  await ctx.p.evaluate(() => {
    const Observer = window.ResizeObserver
    window.watchScreen = { observed: 0, disconnected: 0, acquired: 0, lost: 0 }
    const state = window.watchScreen
    window.ResizeObserver = class extends Observer {
      observe(node, ...args) {
        if (node.matches('.ssh-terminal .screen')) {
          state.host = node
          this.terminal = true
          state.observed++
        }
        super.observe(node, ...args)
      }
      disconnect() {
        if (this.terminal) state.disconnected++
        super.disconnect()
      }
    }
  })
}
export async function opened(ctx) {
  const { panel, p, binary, openFrames } = ctx
  const title = panel.locator('header')
  await title.evaluate((header) => {
    const state = window.watchScreen
    header.addEventListener('gotpointercapture', () => state.acquired++)
    header.addEventListener('lostpointercapture', () => state.lost++)
  })
  const zoom = button(panel, '最大化终端')
  before.set(ctx, {
    icon: await icon(zoom),
    chat: await geometry(p.locator('.chat')),
    start: await geometry(panel),
  })
  const f = openFrames()[0]
  check(
    'W23-003',
    [
      openFrames().length,
      f.targetId,
      f.epoch,
      f.threadId,
      f.slot,
      !!f.pageId,
      f.cols > 0 && f.rows > 0,
      await panel.locator('.xterm').isVisible(),
      binary.length,
    ],
    [1, 'east', 'east-epoch', 'shared', 0, true, true, true, 0],
  )
}
export async function move(ctx, tick) {
  const { p, panel } = ctx
  const start = before.get(ctx).start,
    end = await geometry(panel)
  check(
    'W23-133',
    [
      start[0] > end[0] || start[1] > end[1],
      end[0],
      end[1],
      await p.evaluate(() => window.watchScreen.acquired),
    ],
    [true, 0, 0, 1],
  )
  await p.mouse.move(120, 35)
  await tick(p)
  check(
    'W23-134',
    [
      await geometry(panel),
      await p.evaluate(() => window.watchScreen.lost),
      await panel.locator('header').evaluate((bar) => bar.onpointermove === null),
    ],
    [end, 1, true],
  )
  before.get(ctx).dragged = end
}
export async function maximize(ctx) {
  const { panel, p } = ctx
  const restore = button(panel, '还原终端')
  const { width, height } = p.viewportSize()
  const old = before.get(ctx)
  check(
    'W23-136',
    [
      await geometry(panel),
      await restore.getAttribute('aria-pressed'),
      (await icon(restore)) !== old.icon,
      await geometry(p.locator('.chat')),
    ],
    [[0, 0, width, height], 'true', true, old.chat],
  )
}
export async function restore(ctx, tick) {
  const { panel, p } = ctx,
    old = before.get(ctx)
  const zoom = button(panel, '最大化终端')
  check(
    'W23-137',
    [
      await geometry(panel),
      await zoom.getAttribute('aria-pressed'),
      (await icon(zoom)) === old.icon,
      await geometry(p.locator('.chat')),
    ],
    [old.dragged, 'false', true, old.chat],
  )
  const bar = await panel.locator('header strong').boundingBox()
  const { width, height } = p.viewportSize()
  await p.mouse.move(bar.x + 5, bar.y + 3)
  await p.mouse.down()
  await p.mouse.move(width - 1, height - 1, { steps: 3 })
  await p.mouse.up()
  await tick(p)
  old.corner = await panel.boundingBox()
}
export function shrink(ctx, after) {
  const old = before.get(ctx).corner
  check(
    'W23-135',
    [
      after.x < old.x,
      after.y < old.y,
      after.x >= 0 && after.y >= 0,
      after.x + after.width <= 841,
      after.y + after.height <= 601,
      ctx.binary.length,
    ],
    [true, true, true, true, true, 0],
  )
}
export async function leave(ctx, tick) {
  const { p, binary, closed } = ctx
  const deadline = AbortSignal.timeout(3000)
  while (!closed.length && !deadline.aborted) await tick(p)
  check('W23-085', [controls(ctx), closed.length, binary.length], [['open', 'close'], 1, 0])
  const state = await p.evaluate(() => {
    const { observed, disconnected, host } = window.watchScreen
    window.dispatchEvent(new Event('resize'))
    return [
      observed > 0,
      observed === disconnected,
      host.isConnected,
      host.querySelectorAll('.xterm').length,
      document.querySelectorAll('.ssh-terminal').length,
    ]
  })
  await tick(p)
  check(
    'W23-086',
    [state, controls(ctx)],
    [
      [true, true, false, 0, 0],
      ['open', 'close'],
    ],
  )
}
export async function original(ctx) {
  before.set(ctx, await ctx.p.evaluate(() => [history.length, history.state?.terminalPage]))
}
export async function compact(ctx) {
  const { panel, p, binary } = ctx
  const [count, previous] = before.get(ctx)
  const geometry = await panel.evaluate((el) => {
    const box = el.getBoundingClientRect(),
      v = visualViewport
    return [box.x === v.offsetLeft, box.y === v.offsetTop, box.width === v.width, box.height === v.height]
  })
  check('W23-144', [geometry, binary.length], [[true, true, true, true], 0])
  const [length, marker] = await p.evaluate(() => [history.length, history.state?.terminalPage])
  check('W23-146', [length, !!marker && marker !== previous, ctx.openFrames().length], [count + 1, true, 1])
  before.set(ctx, [count, previous, marker])
}
export async function back(ctx) {
  const [, previous] = before.get(ctx)
  check(
    'W23-146',
    [
      (await ctx.p.evaluate(() => history.state?.terminalPage)) === previous,
      await ctx.panel.count(),
      controls(ctx),
    ],
    [true, 0, ['open']],
  )
}
export async function reopen(ctx) {
  const [count, , marker] = before.get(ctx)
  const [next, current] = await ctx.p.evaluate(() => [history.length, history.state?.terminalPage])
  check(
    'W23-146',
    [next, current === marker, ctx.openFrames().length, ctx.binary.length],
    [count + 1, true, 1, 0],
  )
}

export async function reuse(ctx) {
  check(
    'W23-006',
    [
      await active(ctx.panel.locator('.xterm-helper-textarea')),
      controls(ctx),
      ctx.sockets.length,
      ctx.binary.length,
    ],
    [true, ['open'], 1, 0],
  )
}
export async function disconnect(ctx) {
  check('W23-252', [await active(ctx.header), controls(ctx), ctx.binary.length], [true, ['open', 'close'], 0])
}

export async function logout(terminal, openReady, managed, slot, tick) {
  await terminal(
    async (ctx) => {
      const { p, panel, openFrames, binary } = ctx
      await openReady(ctx)
      await button(panel, '添加终端').click()
      await panel.getByRole('button', { name: '终端 2', pressed: true, exact: true }).waitFor()
      await panel.locator('.xterm-helper-textarea').waitFor({ state: 'attached' })
      await button(panel, '收起终端').click()
      const count = await p.locator('.ssh-terminal').count()
      await button(p, /用户账户菜单$/).click()
      await p.getByRole('menuitem', { name: '退出登录', exact: true }).click()
      await p.getByRole('heading', { name: '登录工作台' }).waitFor()
      const deadline = AbortSignal.timeout(3000)
      while (ctx.closed.length < 2 && !deadline.aborted) await tick(p)
      check(
        'W23-060',
        [
          count,
          openFrames().length,
          controls(ctx),
          ctx.closed.length,
          await p.locator('.ssh-terminal').count(),
          binary.length,
        ],
        [2, 2, ['open', 'open', 'close', 'close'], 2, 0, 0],
      )
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open') managed(ws, frame.slot || 1, frame.slot ? [slot(1), slot(2)] : [slot(1)])
    },
  )
}
