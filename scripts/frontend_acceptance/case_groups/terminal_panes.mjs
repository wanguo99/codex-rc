import { check } from './check.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const expanded = (element) => element.getAttribute('aria-expanded')
const active = (el) => el.evaluate((node) => node === document.activeElement)
const read = (panel) => panel.locator('.terminal-keyboard.read').count()
const field = (panel) => panel.locator('.native-input')
const manager = (panel, n) => button(panel, '终端 ' + n + ' 管理')
const frames = (ctx) => ctx.messages.filter((m) => m.type !== 'resize').map((m) => m.type)

export async function focus({ panel, binary, openFrames }, n) {
  check(
    'W23-639',
    [
      await panel.getAttribute('tabindex'),
      await active(panel),
      await active(field(panel)),
      openFrames().length,
      binary.length,
    ],
    ['-1', true, false, n, 0],
  )
}

export async function opened({ panel, binary, openFrames }, n, toggle, options) {
  if (n > 1) {
    const id = { 2: 'W23-380', 3: 'W23-382', 4: 'W23-384' }[n]
    const current = button(options, '终端 ' + n)
    check(
      id,
      [
        await expanded(toggle),
        await current.getAttribute('aria-pressed'),
        await button(options, '断开终端').count(),
        await options.locator('.tools span').isVisible(),
        openFrames().length,
        binary.length,
      ],
      ['true', 'true', 1, true, n, 0],
    )
  }
  check(
    'W23-388',
    [await read(panel), await button(panel, '更多按键').count(), await active(field(panel)), binary.length],
    [1, 0, false, 0],
  )
}
export async function folded(ctx, n, toggle, options) {
  const id = ['W23-379', 'W23-381', 'W23-383', 'W23-385'][n - 1]
  check(
    id,
    [await expanded(toggle), await options.count(), await read(ctx.panel), frames(ctx), ctx.binary.length],
    ['false', 0, 1, Array(n).fill('open'), 0],
  )
}
export async function command({ panel, binary }, options) {
  check(
    'W23-648',
    [await options.count(), await button(panel, 'q').isVisible(), await active(field(panel)), binary.length],
    [0, true, false, 0],
  )
  check(
    'W23-388',
    [
      await expanded(button(panel, '更多按键')),
      await button(panel, 'Ctrl').getAttribute('aria-pressed'),
      await button(panel, '大写').getAttribute('aria-pressed'),
    ],
    ['false', 'false', 'false'],
  )
}
export async function temporary(ctx, kind, prompts) {
  if (kind !== '临时') return
  check(
    'W23-402',
    [await ctx.panel.count(), prompts.length, frames(ctx), ctx.binary.length],
    [0, 2, ['open', 'close'], 0],
  )
}
export async function waiting({ panel, binary }, controls) {
  check(
    'W23-394',
    [
      await panel.locator('header').getByText('连接中').isVisible(),
      await button(panel, '收起终端').isEnabled(),
      await panel.locator('button.manage').count(),
      await controls.evaluateAll((nodes) => nodes.every((n) => n.disabled)),
      binary.length,
    ],
    [true, true, 0, true, 0],
  )
}
export async function failure({ panel, binary }) {
  check(
    'W23-395',
    [
      await panel.locator('.terminal-options').isVisible(),
      await panel.locator('button.manage').count(),
      await button(panel, '刷新终端状态').isVisible(),
      await button(panel.locator('header'), '断开终端').isEnabled(),
      await field(panel).isDisabled(),
      binary.length,
    ],
    [true, 0, true, true, true, 0],
  )
}
export async function reconnected({ panel, binary, openFrames }, instance) {
  check(
    'W23-396',
    [
      await panel.locator('.terminal-options').count(),
      await active(panel),
      await button(panel, '系统键盘').isEnabled(),
      await expanded(manager(panel, 1)),
      openFrames().at(-1).instance === instance,
      binary.length,
    ],
    [0, true, true, 'false', true, 0],
  )
}
export async function exit(ctx, stage, count) {
  const { panel, p, header, binary } = ctx
  await p.waitForFunction(() => !history.state?.terminalPage)
  const id = stage === 'pending' ? 'W23-398' : 'W23-399'
  check(
    id,
    [await panel.count(), await active(header), frames(ctx), binary.length],
    [0, true, Array.from({ length: count }, () => ['open', 'close']).flat(), 0],
  )
}
export async function landscape({ panel, binary, openFrames }) {
  const layout = await panel.evaluate((el) => {
    const box = el.getBoundingClientRect(),
      view = window.visualViewport
    return [
      el.classList.contains('compact'),
      Math.abs(box.width - view.width) <= 1,
      Math.abs(box.height - view.height) <= 1,
      view.width > view.height,
    ]
  })
  check('W23-139', [layout, openFrames().length, binary.length], [[true, true, true, true], 1, 0])
  check(
    'W23-407',
    [
      await button(panel, '更多符号').getAttribute('aria-pressed'),
      await expanded(button(panel, '更多按键')),
      await button(panel, 'Alt').getAttribute('aria-pressed'),
      await field(panel).inputValue(),
    ],
    ['true', 'true', 'true', ''],
  )
}
export async function desktop({ panel, binary }) {
  check(
    'W23-140',
    [
      await panel.evaluate((el) => el.classList.contains('compact')),
      await field(panel).count(),
      await button(panel, '最大化终端').isVisible(),
      binary.length,
    ],
    [false, 0, true, 0],
  )
}
export async function again({ panel, openFrames, binary }, action) {
  check(
    'W23-054',
    [
      await read(panel),
      await expanded(manager(panel, 1)),
      await active(field(panel)),
      openFrames().length,
      binary.length,
    ],
    [1, 'false', false, 1, 0],
  )
  check(
    'W23-639',
    [
      await active(panel),
      await panel.getAttribute('tabindex'),
      await field(panel).inputValue(),
      ['命令键盘', '系统键盘', '终端 1 管理'].includes(action),
    ],
    [true, '-1', '', true],
  )
}

export async function remote(panel, frames, binary, n, instance) {
  const id = ['W23-343', 'W23-344', 'W23-345', 'W23-346'][n - 1]
  check(
    id,
    [
      frames.filter((f) => f.slot === n).length,
      frames.at(-1).instance === instance,
      await button(panel, '终端 ' + n).getAttribute('aria-pressed'),
      await manager(panel, n).isVisible(),
      binary.length,
    ],
    [1, true, 'true', true, 0],
  )
}
export async function select(p, panel, frames, binary, n) {
  await manager(panel, n).waitFor()
  const id = ['W23-339', 'W23-340', 'W23-341', 'W23-342'][n - 1]
  check(
    id,
    [
      await active(panel),
      await read(panel),
      await active(field(panel)),
      frames.map((f) => f.slot),
      binary.length,
    ],
    [true, 1, false, [0, 3, 2, 4], 0],
  )
  const old = await p
    .locator('.ssh-terminal')
    .evaluateAll((nodes) =>
      nodes
        .filter((el) => getComputedStyle(el).display === 'none')
        .map((el) => [
          !!el.querySelector('.terminal-keyboard.read'),
          !!el.querySelector('.terminal-options'),
          el.contains(document.activeElement),
        ]),
    )
  check('W23-054', old, Array(3).fill([true, false, false]))
}
