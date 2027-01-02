import { check } from './check.mjs'

async function focus(locator) {
  return locator.evaluate((el) => {
    const row = el.getBoundingClientRect()
    const list = el.closest('.session-menu-body').getBoundingClientRect()
    return el === document.activeElement && row.top < list.bottom && row.bottom > list.top
  })
}
export async function neighbor(index, selected, control) {
  const id = !selected.length ? 'W07-224' : index === selected.length ? 'W07-223' : 'W07-222'
  const expected = selected[Math.min(index, selected.length - 1)] ?? null
  check(
    id,
    [await focus(control), await control.evaluate((el) => el.closest('li')?.dataset.action ?? null)],
    [true, expected],
  )
}
export async function move(common, key, grip, status, actual, expected) {
  const id = {
    up: ['W07-225', 'W07-238'],
    ArrowUp: ['W07-226', 'W07-239'],
    down: ['W07-227', 'W07-240'],
    ArrowDown: ['W07-228', 'W07-241'],
    Shift: ['W07-229', 'W07-242'],
  }[key][Number(common)]
  const position = key === 'up' || key === 'ArrowUp' ? 1 : 2
  check(
    id,
    [actual, await status.textContent(), await focus(grip)],
    [expected, '置顶会话已移至第 ' + position + ' 项', true],
  )
}
export async function context(common, row, swallowed) {
  const id = common ? 'W07-243' : 'W07-230'
  check(id, [swallowed, await row.evaluate((el) => getComputedStyle(el).touchAction)], [true, 'none'])
}
export async function open(common, mobile, editor, actual, snapshot) {
  const id = common ? (mobile ? 'W07-170' : 'W07-169') : mobile ? 'W07-168' : 'W07-167'
  check(
    id,
    [
      actual,
      await editor.locator('.catalog button').count(),
      await editor.locator('button.remove').count(),
      await editor.locator('h3 span').allTextContents(),
    ],
    [snapshot, common ? 12 : 0, common ? snapshot.length : 0, common ? [String(snapshot.length)] : []],
  )
}
export async function discard(common, mobile, method, menu, editor, entry, personal, defaults, ctx) {
  if (mobile && method === 'close') return
  const id = {
    Escape: ['W07-234', 'W07-247'],
    close: ['W07-235', 'W07-248'],
    overlay: ['W07-236', 'W07-249'],
  }[method][Number(common)]
  check(
    id,
    [
      await menu.isVisible(),
      await editor.isVisible(),
      await entry.evaluate((el) => document.activeElement === el),
      personal.revision,
      personal.settings,
      ctx.commandWrites,
      ctx.lifecycleWrites,
    ],
    [true, false, true, 8, { sessionMenuActions: defaults }, [], []],
  )
}
