import { check } from './check.mjs'

const pressed = (button) => button.getAttribute('aria-pressed')
async function frames(ctx, count, tick) {
  const deadline = AbortSignal.timeout(3000)
  while (ctx.binary.length < count && !deadline.aborted) await tick(ctx.p)
  return ctx.binary.length
}

export async function hint(ctx, control, label) {
  const id = {
    'tester@host.invalid:22': 'W23-244',
    '/demo': 'W23-245',
    在空闲命令行直接执行当前会话的恢复命令: 'W23-247',
    最大化终端: 'W23-248',
    '收起终端，保持连接': 'W23-250',
  }[label]
  check(
    id,
    [
      await control.evaluate((el, expected) => el.matches(':hover') && el.title === expected, label),
      ctx.openFrames().length,
      ctx.binary.length,
    ],
    [true, 1, 0],
  )
}
export async function systemPaste(ctx) {
  check(
    'W23-255',
    [ctx.text() === '新\r系统', await ctx.p.evaluate(() => window.answers.length), ctx.openFrames().length],
    [true, 0, 1],
  )
}

export async function keyboard(ctx, input, initial, codes, tick) {
  // The archive first pressed a through m, reopened the keyboard, then
  // pressed n through z. Ctrl+V follows the clipboard route instead.
  const named = [
    ['W23-261', 1],
    ['W23-262', 2],
    ['W23-263', 3],
    ['W23-264', 4],
    ['W23-265', 5],
    ['W23-266', 6],
    ['W23-267', 7],
    ['W23-268', 8],
    ['W23-269', 9],
    ['W23-270', 10],
    ['W23-271', 11],
    ['W23-272', 12],
    ['W23-274', 14],
    ['W23-275', 15],
    ['W23-276', 16],
    ['W23-277', 17],
    ['W23-278', 18],
    ['W23-279', 19],
    ['W23-280', 20],
    ['W23-281', 21],
    ['W23-282', 23],
    ['W23-283', 24],
    ['W23-284', 25],
  ]
  const original = [...initial, ...codes.keys],
    before = ctx.binary.length
  const upper = await input.evaluate(
    (el, keys) =>
      keys.map((key) =>
        el.dispatchEvent(
          new KeyboardEvent('keydown', { key, ctrlKey: true, bubbles: true, cancelable: true }),
        ),
      ),
    named.map(([, code]) => String.fromCharCode(code + 64)),
  )
  await frames(ctx, before + named.length, tick)
  for (const [i, [id, code]] of named.entries()) {
    const first = ctx.binary[code - 1 - Number(code > 22)]
    const second = ctx.binary[before + i]
    check(
      id,
      [original[code - 1], upper[i], first?.length, first?.[0], second?.length, second?.[0]],
      [false, false, 1, code, 1, code],
    )
  }
  for (const [id, key, extra, untouched] of [
    ['W23-286', 'k', { metaKey: true }, codes.meta],
    ['W23-287', '[', {}, codes.punctuation],
    ['W23-288', 'c', { isComposing: true }, codes.ime],
  ]) {
    const allowed = await input.evaluate(
      (el, init) =>
        el.dispatchEvent(
          new KeyboardEvent('keydown', { ...init, ctrlKey: true, bubbles: true, cancelable: true }),
        ),
      { key, ...extra },
    )
    await tick(ctx.p)
    check(id, [untouched, allowed, ctx.binary.length], [true, true, before + named.length])
  }
}

export async function assisted(ctx, input, ctrl, states, tick) {
  // The first sample comes from the original full alphabet and symbols.
  // Select Ctrl for every lowercase counterpart independently as well.
  const keys = [
    ['W23-292', 1],
    ['W23-293', 2],
    ['W23-294', 3],
    ['W23-295', 4],
    ['W23-296', 5],
    ['W23-297', 6],
    ['W23-298', 7],
    ['W23-299', 8],
    ['W23-300', 9],
    ['W23-301', 10],
    ['W23-302', 11],
    ['W23-303', 12],
    ['W23-305', 14],
    ['W23-306', 15],
    ['W23-307', 16],
    ['W23-308', 17],
    ['W23-309', 18],
    ['W23-310', 19],
    ['W23-311', 20],
    ['W23-312', 21],
    ['W23-313', 23],
    ['W23-314', 24],
    ['W23-315', 25],
    ['W23-316', 26],
    ['W23-317', 0],
    ['W23-318', 27],
    ['W23-319', 28],
    ['W23-320', 29],
    ['W23-321', 30],
    ['W23-322', 31],
  ]
  const count = ctx.binary.length
  const cap = await pressed(ctrl)
  for (const [i, [id, code]] of keys.entries()) {
    const offset = i + Number(i >= 12)
    const chunk = ctx.binary[offset]
    check(id, [states[offset], chunk?.length, chunk?.[0], cap], ['', 1, code, 'false'])
  }
  const letters = keys.filter(([, code]) => code > 0 && code < 27)
  const lower = await input.evaluate(
    (el, letters) => {
      const ctrl = [...document.querySelectorAll('.aux button')].find((b) => b.innerText === 'Ctrl')
      return letters.map((data) => {
        ctrl.click()
        el.value = data
        el.dispatchEvent(new InputEvent('input', { bubbles: true, data }))
        return el.value
      })
    },
    letters.map(([, code]) => String.fromCharCode(96 + code)),
  )
  await frames(ctx, count + letters.length, tick)
  for (const [i, [id, code]] of letters.entries()) {
    const chunk = ctx.binary[count + i]
    check(id, [lower[i], chunk?.length, chunk?.[0], await pressed(ctrl)], ['', 1, code, 'false'])
  }
}

export async function choice(ctx, ctrl, alt, index) {
  const [id, expected] = [
    ['W23-325', [27, 100]],
    ['W23-326', [4]],
    ['W23-327', [3]],
  ][index]
  check(
    id,
    [
      ctx.binary.length,
      Buffer.from(ctx.binary[index]).equals(Buffer.from(expected)),
      await pressed(ctrl),
      await pressed(alt),
    ],
    [index + 1, true, 'false', 'false'],
  )
}

export async function capture(ctx, input, tick) {
  for (const [id, modifier] of [
    ['W23-289', 'ctrlKey'],
    ['W23-290', 'metaKey'],
  ]) {
    const outcome = await input.evaluate((el, key) => {
      let seen = 0
      const observe = () => seen++
      el.addEventListener('keydown', observe)
      const allowed = el.dispatchEvent(
        new KeyboardEvent('keydown', {
          key: 'V',
          code: 'KeyV',
          bubbles: true,
          cancelable: true,
          shiftKey: true,
          [key]: true,
        }),
      )
      el.removeEventListener('keydown', observe)
      return [allowed, seen]
    }, modifier)
    await tick(ctx.p)
    check(id, [outcome, ctx.binary.length, ctx.binary[0][0]], [[true, 0], 1, 22])
  }
}
