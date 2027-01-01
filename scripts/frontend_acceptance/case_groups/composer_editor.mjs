import { check } from './check.mjs'

const state = (input) =>
  input.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd, el === document.activeElement])

export async function hints(input, writes) {
  check(
    'W15-002',
    [await input.getAttribute('placeholder'), await input.getAttribute('enterkeyhint'), writes],
    ['Enter 发送 · Shift+Enter 换行', 'send', []],
  )
}
export async function newline(input, writes) {
  check('W15-006', [await state(input), writes], [['  字😀\n', 6, 6, true], []])
}
export async function draft(page, input, writes) {
  check(
    'W15-005',
    [await state(input), await page.locator('.composer .draft-count').innerText(), writes],
    [['  字😀\nb  ', 9, 9, true], '4 字', []],
  )
}
export async function composition(input, states) {
  // Verify each key group separately. Use a local listener to distinguish an
  // IME state event from isComposing and the mobile keyCode 229 fallback.
  for (const [id, kind] of [
    ['W15-010', 'composition'],
    ['W15-011', 'isComposing'],
    ['W15-012', 'keyCode'],
  ]) {
    const result = await input.evaluate((el, kind) => {
      const bubbled = []
      const listener = (e) => bubbled.push(e.key)
      const before = window.calls.length
      document.addEventListener('keydown', listener)
      if (kind === 'composition')
        el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      for (const key of ['Escape', 'Enter', 'ArrowUp']) {
        el.dispatchEvent(
          new KeyboardEvent('keydown', {
            key,
            bubbles: true,
            cancelable: true,
            isComposing: kind === 'isComposing',
            keyCode: kind === 'keyCode' ? 229 : 0,
          }),
        )
      }
      if (kind === 'composition') el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
      document.removeEventListener('keydown', listener)
      return [bubbled, window.calls.length - before, el.value]
    }, kind)
    check(id, [result, states[1]], [[['Enter', 'ArrowUp'], 0, '正在编辑'], []])
  }
}

export async function modifier(input, modifier, initial, clean) {
  const id = {
    shiftKey: 'W15-066',
    ctrlKey: 'W15-067',
    altKey: 'W15-068',
    metaKey: 'W15-069',
    null: 'W15-070',
  }[modifier]
  check(id, [clean, (await state(input)).slice(0, 3)], [true, [initial, 0, modifier ? 0 : initial.length]])
}

export async function newlineRepair(kind, repair) {
  const id = { insertLineBreak: 'W15-028', insertParagraph: 'W15-029', insertText: 'W15-030' }[kind]
  check(
    id,
    [await repair('x😀', 2, kind), await repair('x字', 1, kind)],
    [
      ['x😀\n', 4],
      ['x字\n', 3],
    ],
  )
}
export async function bypass(reason, repair) {
  const id = { selected: 'W15-032', ime: 'W15-033', blur: 'W15-034' }[reason]
  check(id, await repair('xy', 1, 'insertLineBreak', reason), ['x\n', 2])
}
export async function measure(input, probe, event) {
  const id = { window: 'W15-020', font: 'W15-021' }[event]
  const resized = await input.evaluate(async (el, event) => {
    const raf = window.requestAnimationFrame
    let queued = 0
    window.requestAnimationFrame = (fn) => {
      queued++
      return raf.call(window, fn)
    }
    try {
      el.style.height = '54px'
      for (let i = 0; i < 3; i++) {
        if (event === 'font') document.fonts.dispatchEvent(new Event('loadingdone'))
        else window.dispatchEvent(new Event('resize'))
      }
    } finally {
      window.requestAnimationFrame = raf
    }
    await new Promise((resolve) => raf.call(window, resolve))
    return [queued, el.style.height]
  }, event)
  check(id, [resized, await probe.inputValue()], [[1, '160px'], ''])
}
export async function text(page, input) {
  check('W15-040', [await page.evaluate(() => window.reads), await input.inputValue()], [1, 'A甲\n乙\nD'])
  check('W15-043', await state(input), ['A甲\n乙\nD', 5, 5, true])
}
export async function cut(page, input) {
  check(
    'W15-048',
    [await page.evaluate(() => window.copied), await state(input)],
    ['A甲\n乙\nD', ['', 0, 0, true]],
  )
}
export async function cleared(page, input) {
  check(
    'W15-055',
    [await input.inputValue(), await page.getByText('已剪切全部文字。').count()],
    ['新内容', 0],
  )
}
export async function stale(page, op, input, msg) {
  const previous = await page.evaluate(() => window.copied ?? null)
  if (op === 'paste') {
    check(
      'W15-047',
      [await input.inputValue(), await page.getByText(msg).isVisible(), previous],
      ['paste 新内容', true, null],
    )
  } else {
    check(
      'W15-052',
      [await input.inputValue(), await page.getByText(msg).isVisible(), previous],
      ['cut 新内容', true, 'paste 新内容'],
    )
  }
}
export async function insert(input) {
  check('W15-042', await state(input), ['ab😀😀', 6, 6, true])
}
export function compact(widths) {
  check(
    'W15-025',
    widths.map((r) => r[2]),
    [false, true, true, true],
  )
  check(
    'W15-026',
    widths.map((r) => r[0]),
    ['4px', '3px', '2px', '2px'],
  )
  check(
    'W15-027',
    widths.map((r) => [r[1], r[3]]),
    [
      ['nowrap', false],
      ['nowrap', false],
      ['nowrap', false],
      ['wrap', true],
    ],
  )
}
export async function blocked(input, writes) {
  check(
    'W15-003',
    [await input.getAttribute('placeholder'), await input.isEditable(), await input.inputValue(), writes],
    ['等待交互后发送 · Shift+Enter 换行', true, '先写一部分', []],
  )
}
export async function management(panel, writes) {
  const choice = panel.locator('.template-choice').first()
  await choice.focus()
  check(
    'W15-144',
    [
      await choice.getAttribute('aria-disabled'),
      await choice.getAttribute('title'),
      await choice.evaluate((el) => el === document.activeElement),
      await panel.locator('.template-remove').first().isEnabled(),
      writes,
    ],
    ['true', '当前会话暂不可发送', true, true, []],
  )
}
export async function gone(page, kind, input) {
  if (kind === 'paste') {
    check(
      'W15-054',
      [await input.count(), await page.evaluate(() => [window.props.modelValue, window.calls])],
      [0, ['独立草稿', []]],
    )
  }
}

export async function native(page, source, passed) {
  const id = { 键盘示例: 'W15-038', 菜单示例: 'W15-039' }[source]
  check(
    id,
    [passed, await page.evaluate(() => [handled.at(-1), window.calls])],
    [true, [[source, false], []]],
  )
}
export async function focus(input, prev) {
  const id = prev ? 'W15-075' : 'W15-076'
  check(id, await input.evaluate((el) => [el.value, el === document.activeElement]), [
    prev ? '较新' : '原稿',
    true,
  ])
}
export async function back(reason, input, aborted) {
  if (reason === '替换') return
  const id = { Escape: 'W15-088', ArrowDown: 'W15-089', 轻触下一条: 'W15-090' }[reason]
  check(id, [aborted, await input.inputValue()], [true, reason === 'Escape' ? '原稿' : '较新'])
}
export async function next(reason, input) {
  if (reason !== '轻触下一条') return
  check(
    'W15-074',
    await input.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd, el.selectionDirection]),
    ['原稿', 0, 2, 'backward'],
  )
}
export function retire(event, result) {
  const id = { expire: 'W15-115', unmount: 'W15-116' }[event]
  check(
    id,
    [result.before, result.after],
    [
      [true, '本次输入', 1, 1, true],
      [false, '', false, '', '', false],
    ],
  )
}
export async function guarded(page, action, guard, initial, button, tick) {
  const paste = action === '粘贴文字、图片或文件'
  const id = paste
    ? { disabled: 'W15-208', libraryOnly: 'W15-209' }[guard]
    : { disabled: 'W15-210', libraryOnly: 'W15-211' }[guard]
  const expected = guard === 'libraryOnly' ? [false, false, 'function'] : [true, true, 'function']
  check(
    id,
    [
      initial,
      await page.evaluate(() => [window.edits, window.calls, window.props.modelValue]),
      await page.locator('.paste-note').count(),
      await button.isEnabled(),
    ],
    [expected, [[], [], '原稿'], 0, true],
  )
  if (!paste || guard !== 'disabled') return

  // Delay a rich clipboard read until after the editor retires. A text-only
  // read cannot prove that an old attachment is kept out of the next draft.
  await page.evaluate(() => {
    window.reads = 0
    navigator.clipboard.read = () =>
      new Promise((resolve) => {
        window.finishFile = () =>
          resolve([
            {
              types: ['image/png'],
              getType: async () => {
                window.reads++
                return new Blob(['fixture'], { type: 'image/png' })
              },
            },
          ])
      })
  })
  await button.click()
  await page.evaluate(() => {
    window.mountedApp.unmount()
    window.finishFile()
  })
  await tick(page)
  check(
    'W16-037',
    [
      await page.evaluate(() => [window.reads, window.edits, window.calls, window.props.modelValue]),
      await button.count(),
    ],
    [[1, [], [], '原稿'], 0],
  )
}
