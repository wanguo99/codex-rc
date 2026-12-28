import { check } from './check.mjs'

const active = (el) => el.evaluate((node) => node === document.activeElement)
const button = (panel, name) => panel.getByRole('button', { name, exact: true })
export async function down({ binary }, mobile, control, input, cancelled) {
  if (mobile) return
  const key = await control.evaluate((el) => el.getAttribute('aria-label') || el.innerText.trim())
  const [pointer, mouse] = {
    恢复会话: ['W23-202', 'W23-330'],
    粘贴: ['W23-203', 'W23-331'],
    回车: ['W23-204', 'W23-332'],
  }[key]
  check(pointer, [cancelled[0], await active(input), binary.length], [true, true, 0])
  check(mouse, [cancelled[1], cancelled[2], await active(input), binary.length], [true, true, true, 0])
}
export function selection({ binary }, copied, sample) {
  for (const [index, id] of ['W23-334', 'W23-335', 'W23-336'].entries()) {
    const [cancelled, text] = copied.other[index]
    check(id, [cancelled, text.length, binary.length], [false, 0, 0])
  }
  check(
    'W23-337',
    [
      copied.count >= 3,
      copied.whole[0],
      copied.whole[1] === sample + '\n' + copied.end,
      copied.good[1] === sample + '\nlast-line',
      binary.length,
    ],
    [true, true, true, true, 0],
  )
}
export async function shortcut({ p, binary }, field, observed, tick) {
  for (const [index, [id, data]] of [
    ['W23-212', { key: 'v', ctrlKey: true }],
    ['W23-213', { key: 'V', metaKey: true }],
    ['W23-214', { key: 'Insert', shiftKey: true }],
    ['W23-215', { key: 'Other', code: 'KeyV', ctrlKey: true }],
  ].entries()) {
    const trigger = await field.evaluate((el, data) => {
      let reached = false
      const listener = () => (reached = true)
      el.addEventListener('keydown', listener)
      const allowed = el.dispatchEvent(
        new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...data }),
      )
      el.removeEventListener('keydown', listener)
      return [allowed, reached]
    }, data)
    await tick(p)
    check(id, [observed[0][index], trigger, binary.length], [true, [true, false], 0])
  }
}
export async function preview({ binary }, dialog, text, index) {
  const id = ['W23-220', 'W23-219', 'W23-221'][Math.floor(index / 2)]
  const exact = await dialog.locator('pre').evaluate((el, sample) => el.textContent === sample, text)
  check(
    id,
    [
      await active(button(dialog, '取消')),
      exact,
      await button(dialog, '原样发送').isEnabled(),
      binary.length,
    ],
    [true, true, true, 0],
  )
}
export async function cancel({ panel, binary }, dialog, index) {
  const id = ['W23-226', 'W23-225', 'W23-224'][index % 3]
  check(
    id,
    [await dialog.count(), await active(panel.locator('.xterm-helper-textarea')), binary.length],
    [0, true, 0],
  )
}
export async function late({ panel, p, binary, openFrames }, action) {
  const id = action === 'focus' ? 'W23-211' : 'W23-210'
  const current =
    action === 'focus'
      ? p.getByLabel('会话消息输入', { exact: true })
      : panel.locator('.xterm-helper-textarea')
  check(id, [await active(current), binary.length, openFrames().length], [true, 0, 1])
}
export async function option(prompt, option, saves, binary) {
  check(
    'W23-222',
    [await prompt.isVisible(), await option.isChecked(), saves.length, binary.length],
    [true, true, 0, 0],
  )
}
export async function mobile(panel, input, prompt, cancel, saves, binary) {
  const id = cancel === 'mask' ? 'W23-350' : 'W23-351'
  check(
    id,
    [
      await prompt.count(),
      await active(panel),
      await active(input),
      await panel.locator('.terminal-keyboard.read').count(),
      binary.length,
      saves.length,
    ],
    [0, true, false, 1, 0, 0],
  )
}
export async function snapshot({ binary, panel }, close, input, output) {
  const id = close === 'button' ? 'W23-235' : 'W23-236'
  check(
    id,
    [await output.count(), await active(input), await panel.locator('.screen').isVisible(), binary.length],
    [0, true, true, 0],
  )
}
export async function resume({ panel, binary, openFrames }, via, options, toggle) {
  if (via !== '终端屏幕') return
  check(
    'W23-672',
    [
      await options.count(),
      await toggle.getAttribute('aria-expanded'),
      binary.length,
      binary[0].at(-1),
      await button(panel, '恢复会话').isEnabled(),
      openFrames().length,
    ],
    [0, 'false', 1, 13, true, 1],
  )
}
export async function restored({ panel, binary }, options, output, toggle) {
  check(
    'W23-674',
    [
      await active(panel),
      await options.isVisible(),
      await toggle.getAttribute('aria-expanded'),
      await output.count(),
      await button(options, '断开终端').isVisible(),
      binary.length,
    ],
    [true, true, 'true', 0, true, 0],
  )
}
export async function command({ panel, binary }, via, dialog) {
  const id = via === '遮罩' ? 'W23-675' : 'W23-676'
  check(
    id,
    [
      await active(panel),
      await dialog.count(),
      await button(panel, 'Ctrl').getAttribute('aria-pressed'),
      await button(panel, '大写').getAttribute('aria-pressed'),
      await button(panel, 'q').isVisible(),
      binary.length,
    ],
    [true, 0, 'false', 'false', true, 0],
  )
}
