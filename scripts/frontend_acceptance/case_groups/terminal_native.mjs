import { check } from './check.mjs'

const pressed = (el) => el.getAttribute('aria-pressed')
const focused = (panel) => panel.locator('.native-input:focus').count()
const equals = (frame, bytes) => !!frame && Buffer.from(frame).equals(Buffer.from(bytes))
const seen = new WeakMap()

export async function transition(ctx, keys, field) {
  check('W23-159', [keys, await field.inputValue(), ctx.binary.length], [Array(3).fill([229, false]), '', 0])
  for (const [id, type] of [
    ['W23-147', 'keydown'],
    ['W23-148', 'keyup'],
  ]) {
    const result = await field.evaluate((el, type) => {
      let target = 0,
        escaped = 0
      const onTarget = () => target++,
        outside = () => escaped++
      document.addEventListener(type, outside)
      el.addEventListener(type, onTarget, { once: true })
      el.dispatchEvent(new KeyboardEvent(type, { key: 'q', bubbles: true, cancelable: true }))
      document.removeEventListener(type, outside)
      return [target, escaped]
    }, type)
    check(id, [result, ctx.binary.length], [[1, 0], 0])
  }
}
export async function inactive(ctx, mode, field, untouched, tick) {
  const { panel, binary } = ctx
  const frozen = await panel.locator('.terminal-keyboard.' + mode).count()
  const state = [await focused(panel), binary.length, frozen]
  check('W23-631', [untouched[0], await field.inputValue(), state], [true, '不生效', [0, 0, 1]])
  check('W23-632', [untouched[1], state], [true, [0, 0, 1]])
  check('W23-633', [untouched[2], state], [true, [0, 0, 1]])
  check('W23-634', [untouched[3], state], [false, [0, 0, 1]])
  await field.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.value = '未激活的合成'
    el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
  })
  await tick(ctx.p)
  check('W23-635', [await field.inputValue(), await focused(panel), binary.length], ['未激活的合成', 0, 0])
}
export async function reactivated(ctx, field) {
  check('W23-631', [await focused(ctx.panel), await field.inputValue(), ctx.binary.length], [1, '', 0])
}
export async function clip(ctx, metrics, height) {
  const [, , actual, overflow] = await metrics()
  check('W23-409', [actual, overflow, ctx.openFrames().length, ctx.binary.length], [height, 'clip', 1, 0])
}
export async function color(ctx, key, before, after) {
  const id = key === '大写' ? 'W23-644' : 'W23-645'
  check(
    id,
    [before[0], after[0], before[1], after[1], after[2], ctx.binary.length],
    ['false', 'true', 'rgb(34, 49, 70)', 'rgb(34, 49, 70)', 'rgb(16, 23, 33)', 0],
  )
}
export async function control({ binary, panel }) {
  check('W23-176', [binary.length, equals(binary.at(-1), [4]), await focused(panel)], [9, true, 1])
}
export async function shortcut({ panel, binary }, key) {
  const assignment = {
    Esc: ['W23-178', [27]],
    '↑': ['W23-179', [27, 91, 65]],
    Tab: ['W23-180', [9]],
    '←': ['W23-181', [27, 91, 68]],
    '↓': ['W23-182', [27, 91, 66]],
    '→': ['W23-183', [27, 91, 67]],
  }[key]
  if (!assignment) return
  const [id, code] = assignment
  check(
    id,
    [
      equals(binary.at(-1), code),
      await focused(panel),
      await panel.locator('.terminal-keyboard.system').count(),
    ],
    [true, 1, 1],
  )
}
export async function select(ctx, key, b) {
  seen.set(ctx, ctx.binary.length)
  const id = key === 'Ctrl' ? 'W23-185' : 'W23-186'
  check(id, [await pressed(b), await focused(ctx.panel)], ['true', 1])
}
export async function consume(ctx, key, b) {
  const [id, code] = key === 'Ctrl' ? ['W23-185', [17]] : ['W23-186', [27, 113]]
  check(
    id,
    [await pressed(b), ctx.binary.length - seen.get(ctx), equals(ctx.binary.at(-1), code)],
    ['false', 1, true],
  )
}
export async function cancel(ctx, key, b, expected) {
  const id = key === 'Ctrl' ? 'W23-187' : 'W23-188'
  check(
    id,
    [await pressed(b), ctx.binary.length - seen.get(ctx), ctx.text() === expected],
    ['false', 1, true],
  )
}

// A second pass after the original key sequence checks the pending text
// and the control code separately. The field is focused through the UI.
export async function buffer({ panel, binary, p }, tick) {
  for (const [id, key, bytes] of [
    ['W23-164', 'deleteContentBackward', [127]],
    ['W23-166', 'insertLineBreak', [13]],
    ['W23-167', 'insertParagraph', [13]],
    ['W23-168', 'Enter', [13]],
    ['W23-169', 'Backspace', [127]],
    ['W23-170', 'Escape', [27]],
    ['W23-171', 'Tab', [9]],
    ['W23-172', 'ArrowUp', [27, 91, 65]],
    ['W23-173', 'ArrowDown', [27, 91, 66]],
    ['W23-174', 'ArrowLeft', [27, 91, 68]],
    ['W23-175', 'ArrowRight', [27, 91, 67]],
  ]) {
    if (!(await focused(panel))) await panel.getByRole('button', { name: '系统键盘', exact: true }).tap()
    const count = binary.length,
      field = panel.getByLabel('终端输入', { exact: true })
    const allowed = await field.evaluate((el, key) => {
      el.value = 'q'
      const flags = { bubbles: true, cancelable: true }
      return el.dispatchEvent(
        /[a-z]/.test(key[0])
          ? new InputEvent('beforeinput', { inputType: key, ...flags })
          : new KeyboardEvent('keydown', { key, ...flags }),
      )
    }, key)
    const deadline = AbortSignal.timeout(3000)
    while (binary.length < count + 2 && !deadline.aborted) await tick(p)
    const read = bytes[0] === 13
    check(
      id,
      [
        allowed,
        await field.inputValue(),
        binary.length - count,
        equals(binary[count], [113]),
        equals(binary[count + 1], bytes),
        await focused(panel),
        await panel.locator('.terminal-keyboard.read').count(),
      ],
      [false, '', 2, true, true, Number(!read), Number(read)],
    )
  }
}
export function transfer({ binary }, type) {
  const id = type === 'insertFromPaste' ? 'W23-162' : 'W23-163'
  check(
    id,
    [binary.length, equals(binary.at(-2), 'synthetic'), equals(binary.at(-1), 'next')],
    [type === 'insertFromPaste' ? 6 : 8, true, true],
  )
}
export async function ime(ctx, k, expected) {
  check('W23-159', [ctx.text() === expected, await k.inputValue(), await focused(ctx.panel)], [true, '', 0])
}
export async function touch(ctx, kind, line) {
  const id = { touchmove: 'W23-238', touchend: 'W23-239', touchcancel: 'W23-240', multi: 'W23-241' }[kind]
  check(
    id,
    [
      await line.evaluate((el) => el.isConnected && getSelection().isCollapsed),
      ctx.binary.length,
      await focused(ctx.panel),
    ],
    [true, 0, 0],
  )
}
// A completed touch can still paint the physical :active state for one frame.
// Sample the latched modifier only after release, without waiting for a color.
export async function release(p, shift) {
  await shift.and(p.locator('button:not(:active)')).waitFor()
}
