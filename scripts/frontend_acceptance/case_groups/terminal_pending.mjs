import { check } from './check.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const status = (panel, name) =>
  button(panel, name).getAttribute(
    name === '终端 1 管理' || name === '更多按键' ? 'aria-expanded' : 'aria-pressed',
  )
const pending = (ctx) => ctx.p.evaluate(() => window.pastes.length)
const focused = (field) => field.evaluate((el) => el === document.activeElement)
const isSystem = (panel) => panel.locator('.terminal-keyboard.system').count()
const same = (frame, expected) => !!frame && Buffer.from(frame).equals(Buffer.from(expected))

export async function modifier(ctx, key) {
  const { panel, binary } = ctx
  if (key === '终端 1 管理') {
    check(
      'W23-652',
      [
        await status(panel, key),
        await panel.locator('.terminal-options').count(),
        binary.length,
        await pending(ctx),
      ],
      ['true', 1, 0, 0],
    )
    return
  }
  if ((await status(panel, key)) !== 'true') return
  const id = key === 'Ctrl' ? 'W23-650' : 'W23-651'
  check(
    id,
    [
      await status(panel, key),
      await status(panel, key === 'Ctrl' ? 'Alt' : 'Ctrl'),
      binary.length,
      await pending(ctx),
    ],
    ['true', 'false', 0, 0],
  )
}
export async function late(ctx, tap, resolve, by) {
  const { p, panel, binary } = ctx
  const count = binary.length
  await tap(panel, '粘贴', '系统键盘')
  const outstanding = await pending(ctx)
  await resolve(p, '过期模拟数据')
  check(
    'W23-649',
    [
      outstanding,
      binary.length - count,
      await pending(ctx),
      await isSystem(panel),
      await panel.locator('.native-input:focus').count(),
    ],
    [1, 0, 0, 1, 1],
  )
  await p.setViewportSize({ width: 1280, height: 800 })
  await button(panel, '终端 1 管理').waitFor({ state: 'hidden' })
  await panel.locator('.xterm-helper-textarea').focus()
  await button(panel, '粘贴').click()
  await p.keyboard.type('d')
  await by(p, () => binary.length === count + 1)
  await resolve(p, '过期模拟数据')
  check('W23-656', [binary.length - count, same(binary.at(-1), [100]), await pending(ctx)], [1, true, 0])
}
export async function layout(ctx) {
  const { panel, binary } = ctx
  check(
    'W23-658',
    [
      await status(panel, '更多符号'),
      await status(panel, '更多按键'),
      binary.length,
      same(binary[0], '示例'),
      await pending(ctx),
    ],
    ['true', 'true', 1, true, 0],
  )
}
export async function obsolete(ctx, next, resume) {
  const { panel, binary } = ctx
  const id = {
    Ctrl: 'W23-660',
    Alt: 'W23-661',
    系统键盘: 'W23-662',
    '终端 1 管理': 'W23-663',
    粘贴: 'W23-664',
  }[next]
  const state =
    next === '粘贴'
      ? (await pending(ctx)) === 0
      : next === '系统键盘'
        ? (await isSystem(panel)) === 1
        : (await status(panel, next)) === 'true'
  check(
    id,
    [state, await resume.isEnabled(), binary.length, await panel.getByText(/无法获取恢复命令/).count()],
    [true, true, 0, 0],
  )
}
export async function replacement(ctx) {
  const { panel, binary } = ctx
  check(
    'W23-654',
    [
      binary.length,
      binary[0].at(-1),
      await pending(ctx),
      await panel.locator('.terminal-keyboard.read').count(),
    ],
    [1, 13, 0, 1],
  )
}

export async function period(ctx, result, requests) {
  const { binary, panel } = ctx
  check(
    'W23-636',
    [result, binary.length, same(binary[0], '提交'), requests, await pending(ctx), await isSystem(panel)],
    [
      [
        [false, false],
        [true, true],
      ],
      1,
      true,
      0,
      0,
      1,
    ],
  )
}
export async function hardware(ctx) {
  const { binary, panel } = ctx
  check(
    'W23-637',
    [binary.length, same(binary[0], [3]), same(binary[1], '词'), await isSystem(panel)],
    [2, true, true, 1],
  )
}

// Observe each action on a separate candidate. One combined callback cannot
// show which button changed the mode, consumed a modifier or read the clipboard.
export async function composing(ctx, field, tap, by) {
  const { p, panel, binary } = ctx
  await tap(panel, '系统键盘')
  for (const [id, key] of [
    ['W23-665', '粘贴'],
    ['W23-667', '终端 1 管理'],
    ['W23-668', 'Ctrl'],
    ['W23-668', '回车'],
    ['W23-669', '命令键盘'],
    ['W23-669', '收起键盘'],
    ['W23-670', 'paste'],
  ]) {
    const before = binary.length
    await field.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = '候选'
    })
    let captured = true
    if (key === 'paste') {
      captured = await field.evaluate((el) => {
        const data = new DataTransfer()
        data.setData('text/plain', '插入')
        let propagated = false
        const record = () => (propagated = true)
        el.addEventListener('paste', record)
        const sent = el.dispatchEvent(
          new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data }),
        )
        el.removeEventListener('paste', record)
        return !sent && !propagated
      })
    } else await button(panel, key).tap()
    const during = [
      captured,
      await focused(field),
      await field.inputValue(),
      await status(panel, 'Ctrl'),
      await isSystem(panel),
      await panel.locator('.terminal-options').count(),
      await pending(ctx),
      binary.length - before,
    ]
    await field.evaluate((el) => el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true })))
    await by(p, () => binary.length > before)
    check(
      id,
      [during, binary.length - before, same(binary.at(-1), '候选'), await field.inputValue()],
      [[true, true, '候选', 'false', 1, 0, 0, 0], 1, true, ''],
    )
  }
}
export async function preserve(ctx, key, prevented, native) {
  const { panel, binary } = ctx
  if (key === '终端 1 管理') {
    check(
      'W23-386',
      [prevented[0], await focused(native), await panel.locator('.terminal-options').count(), binary.length],
      [true, true, 0, 0],
    )
    check(
      'W23-387',
      [prevented[1], await focused(native), await status(panel, key), binary.length],
      [true, true, 'false', 0],
    )
  } else {
    check(
      'W23-333',
      [prevented[1], await focused(native), await status(panel, key), binary.length],
      [true, true, 'false', 0],
    )
  }
}
export async function fonts({ panel, binary }) {
  const sizes = await panel
    .locator('.terminal-keyboard.command')
    .evaluate((el) =>
      [
        '.aux button',
        '.bottom button:not(.special)',
        '.line:not(.bottom) button:not(.special)',
        '.line button.special',
      ].map((s) => getComputedStyle(el.querySelector(s)).fontSize),
    )
  check('W23-642', [sizes, binary.length], [['13px', '13px', '19px', '16px'], 0])
}
