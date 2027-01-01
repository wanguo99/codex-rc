import { check } from './check.mjs'
const button = (root, name) => root.getByRole('button', { name, exact: true })
async function blocked({ panel, binary, openFrames }) {
  const observed = await panel.evaluate(async (el) => {
    const data = new DataTransfer()
    data.setData('text/plain', '模拟插入')
    const input = el.querySelector('.xterm-helper-textarea')
    input.focus()
    const cancelled = !input.dispatchEvent(
      new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }),
    )
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
    return [el.inert, !el.contains(document.activeElement), cancelled]
  })
  return [...observed, binary.length, openFrames().length]
}
export async function tool(ctx, input, tick) {
  const { p } = ctx
  const trigger = button(p.locator('.session-status-bar'), '模型与权限：fixture-model')
  await trigger.click()
  const panel = p.getByRole('dialog', { name: '模型与权限设置' })
  await panel.waitFor()
  const during = await blocked(ctx)
  await button(panel, '关闭模型与权限设置').click()
  await panel.waitFor({ state: 'hidden' })
  await tick(p)
  check(
    'W23-082',
    [during, await ctx.panel.evaluate((el) => el.inert), ctx.binary.length],
    [[true, true, true, 0, 1], false, 0],
  )
  await input.focus()
}
export async function dialog(ctx, profile, tick) {
  await tick(ctx.p)
  check('W23-080', [await profile.isVisible(), await blocked(ctx)], [true, [true, true, true, 0, 1]])
}
export async function inspection(ctx, inspect, socket, count) {
  check(
    'W23-100',
    [
      ctx.closed.includes(socket),
      await inspect.isEnabled(),
      ctx.messages.filter((f) => f.type === 'inspect').length,
      ctx.openFrames().length,
      ctx.binary.length,
    ],
    [true, true, count, 1, 0],
  )
}
export async function update(ctx) {
  check(
    'W23-084',
    [await ctx.p.locator('.update-float').isVisible(), await blocked(ctx)],
    [true, [true, true, true, 0, 1]],
  )
}
export async function restore(ctx) {
  check(
    'W23-084',
    [await ctx.panel.evaluate((el) => el.inert), ctx.openFrames().length, ctx.binary.length],
    [false, 1, 0],
  )
}

export async function invalidate(terminal, ready, send, slot, tick, openSessionMenu) {
  const east = slot(2),
    west = slot(3),
    fresh = slot(1, 'idle', 1700000005000)
  for (const [id, account] of [
    ['W23-014', false],
    ['W23-015', true],
  ]) {
    // A button may preconnect a socket but reuse a pane without opening a shell.
    const owners = new Map()
    await terminal(
      async (ctx) => {
        const {
          panel,
          header,
          open,
          openFrames,
          p,
          a,
          targets,
          preferences,
          versions,
          publish,
          closed,
          binary,
        } = ctx
        const show = async (title, n) => {
          await open(title)
          await header.click()
          await panel.getByRole('button', { name: '终端 ' + n, pressed: true, exact: true }).waitFor()
          await button(panel, '收起终端').click()
          await panel.waitFor({ state: 'hidden' })
        }
        await show('项目 B', 3)
        await show('项目 A', 2)
        delete a.terminalSlots
        // Live catalog refreshes are coalesced for at least six seconds.
        const applied = p.waitForResponse(
          (r) =>
            r.request().method() === 'GET' &&
            new URL(r.url()).pathname.endsWith(
              account ? '/targets/east/preferences' : '/targets/east/threads',
            ),
          { timeout: 10000 },
        )
        if (account) {
          preferences.east.scope = 'c'.repeat(64)
          versions.east.preferencesRevision = 1
        } else {
          targets.find((t) => t.id === 'east').configRevision++
          versions.east.revision++
        }
        publish()
        await (await applied).finished()
        const deadline = AbortSignal.timeout(3500)
        while (!closed.some((s) => owners.has(s)) && !deadline.aborted) await tick(p)
        const closedPanes = () => closed.filter((ws) => owners.has(ws)).map((ws) => owners.get(ws))
        const prior = closedPanes()
        const menu = await openSessionMenu(p)
        const previous = await menu.locator('.terminal-summary').count()
        await button(menu, '关闭会话管理').click()
        await show('项目 A', 1)
        await show('项目 B', 3)
        check(
          id,
          [
            prior,
            previous,
            closedPanes(),
            openFrames().map((f) => [f.targetId, f.threadId, f.epoch, f.slot, f.instance]),
            binary.length,
          ],
          [
            ['east'],
            0,
            ['east'],
            [
              ['west', 'shared', 'west-epoch', 3, west.instance],
              ['east', 'shared', 'east-epoch', 2, east.instance],
              ['east', 'shared', 'east-epoch', 0, undefined],
            ],
            0,
          ],
        )
      },
      {},
      (ws, f) => {
        if (f.type !== 'open') return
        owners.set(ws, f.targetId)
        const item = f.targetId === 'west' ? west : f.instance ? east : fresh
        ready(ws, {
          slot: item.slot,
          persistent: true,
          resumed: !!f.instance,
          inspect: true,
          instances: { [item.slot]: item.instance },
        })
        send(ws, { type: 'status', state: item.state, slots: [item] })
      },
      ({ a, b }) => {
        a.terminalSlots = [east]
        b.terminalSlots = [west]
      },
    )
  }
}
