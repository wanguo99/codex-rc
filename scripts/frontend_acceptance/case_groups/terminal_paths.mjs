import { check } from './check.mjs'
const active = (el) => el.evaluate((node) => node === document.activeElement)
const frames = (ctx) => ctx.messages.map((m) => m.type)
const busy = (el) => el.getAttribute('aria-busy')
export async function clipboard(ctx) {
  await ctx.p.evaluate(() => {
    window.clipboardCalls = 0
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        readText: async () => {
          window.clipboardCalls++
          return ''
        },
        writeText: async () => {
          window.clipboardCalls++
        },
      },
    })
  })
}
export async function away({ input, binary }, resume) {
  check('W23-357', [await active(input), await resume.isDisabled(), binary.length], [true, true, 0])
}
export async function returned({ input, p, panel, binary, openFrames }, resume) {
  check(
    'W23-193',
    [
      binary.length,
      binary[0].at(-1),
      openFrames()[0].threadId,
      await p.evaluate(() => window.clipboardCalls),
    ],
    [1, 13, 'shared', 0],
  )
  check(
    'W23-357',
    [
      await active(panel.locator('.xterm-helper-textarea')),
      await input.inputValue(),
      await resume.isEnabled(),
      openFrames().length,
      binary.length,
    ],
    [true, '', true, 1, 1],
  )
}
export async function hidden(ctx, summary, ws) {
  const { panel, messages, openFrames, closed, binary } = ctx
  check(
    'W23-358',
    [
      await panel.count(),
      await summary.filter({ hasText: '终端 ×1 · 运行中' }).isVisible(),
      closed.includes(ws),
      messages.filter((f) => f.type === 'inspect').length,
      openFrames().length,
      binary.length,
    ],
    [0, true, false, 1, 1, 0],
  )
}
export async function preview({ binary }, el, content) {
  check(
    'W23-359',
    [await el.evaluate((pre, text) => pre.scrollTop > 0 && pre.textContent === text, content), binary.length],
    [true, 0],
  )
}
export async function scroll(list, opens, binary, before, after) {
  check(
    'W23-360',
    [
      await list.evaluate((el) => el.scrollTop > 0 && el.querySelectorAll('div').length === 4),
      opens.length,
      binary.length,
      before === after,
    ],
    [true, 1, 0, true],
  )
}
export async function key(ctx, report, i, key) {
  const id = key === 'Enter' ? 'W23-365' : 'W23-366',
    f = ctx.messages[i]
  check(
    id,
    [
      f.type,
      f.targetId,
      f.threadId,
      f.epoch,
      await busy(report),
      await report.isDisabled(),
      ctx.sockets.length,
      ctx.binary.length,
    ],
    ['inspect', 'east', 'shared', 'east-epoch', 'true', true, i + 1, 0],
  )
}
export async function editing(ctx, report, i) {
  check(
    'W23-370',
    [
      await report.isVisible(),
      ctx.sockets.length,
      ctx.closed.length,
      ctx.messages.length,
      ctx.openFrames().length,
    ],
    [false, i + 1, i, i + 1, 0],
  )
}
export async function latest(ctx, report, i, label) {
  check(
    'W23-371',
    [
      await report.filter({ hasText: label }).isVisible(),
      await report.isEnabled(),
      await busy(report),
      ctx.closed.length,
      ctx.messages.length,
    ],
    [true, true, 'false', i + 1, i + 1],
  )
}
export async function action(ctx, action) {
  const id = action === '工作计划' ? 'W23-373' : 'W23-374'
  const target = ctx.p.getByRole('dialog', {
    name: action === '工作计划' ? '工作计划' : '重命名会话',
    exact: true,
  })
  await target.waitFor()
  check(
    id,
    [
      await target.isVisible(),
      frames(ctx),
      ctx.closed.length,
      ctx.openFrames().length,
      ctx.binary.length,
      await ctx.p.getByText('终端状态未知，已保留上次记录。').count(),
    ],
    [true, ['inspect'], 1, 0, 0, 0],
  )
}
export async function restricted(ctx, report) {
  check(
    'W23-369',
    [
      await report.isVisible(),
      await busy(report),
      ctx.sockets.length,
      ctx.messages.length,
      ctx.binary.length,
    ],
    [true, 'false', 0, 0, 0],
  )
}
export async function local(ctx, report) {
  await report.evaluate((el) => el.click())
  check(
    'W23-367',
    [
      await report.getAttribute('aria-label'),
      await report.isDisabled(),
      ctx.messages.some((f) => f.type === 'inspect'),
      ctx.binary.length,
    ],
    ['终端 · 已连接', true, false, 0],
  )
}
export async function copy(report, sockets) {
  await report.evaluate((el) => el.click())
  check('W23-368', [await report.isDisabled(), await busy(report), sockets.length], [true, 'false', 0])
}
export async function ended(ctx, menu) {
  check(
    'W23-377',
    [await menu.locator('.terminal-summary').count(), ctx.openFrames().length, ctx.binary.length],
    [0, 1, 0],
  )
}
export async function finished(ended, terminal, selectMenu, observed, slot, send, by, tick) {
  if (ended) return
  await terminal(
    async (fresh) => {
      const { p, last, a, versions, publish, messages, closed, binary } = fresh
      const { report } = await selectMenu(fresh)
      await report.click()
      await by(p, () => messages.length === 1)
      const ws = last()
      const checking = await busy(report)
      a.terminalSlots = [slot(2, 'ended', 1700000000030)]
      versions.east.revision++
      publish()
      // The two-target fixture may wait six seconds for a live catalog refresh.
      await report.waitFor({ state: 'detached', timeout: 10000 })
      const pending = closed.length
      send(ws, { type: 'error', code: 'probe' })
      await by(p, () => closed.includes(ws))
      await tick(p)
      check(
        'W23-376',
        [
          checking,
          pending,
          frames(fresh),
          await report.count(),
          await p.getByText('终端状态未知，已保留上次记录。').count(),
          binary.length,
        ],
        ['true', 0, ['inspect'], 0, 0, 0],
      )
    },
    {},
    undefined,
    observed,
  )
}
