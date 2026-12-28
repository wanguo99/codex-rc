import { check } from './check.mjs'

export async function motion(p, state, style) {
  const id = state === 'submitting' ? 'W24-202' : 'W24-203'
  check(
    id,
    [await p.locator('.message-delivery').getAttribute('data-state'), ...style],
    [state, 'none', '0s', 'auto', 'dotted', 'none'],
  )
}
export function regular(style) {
  const id = 'W24-201'
  check(id, [style[0], style[4]], ['scan-spin', 'rail-enter'])
}
export async function tabFocus(tab, panel) {
  const id = 'W24-208'
  const region = panel.getByRole('tabpanel')
  check(
    id,
    [
      await tab.evaluate((el) => el === document.activeElement && el.tabIndex === 0),
      await tab.getAttribute('aria-controls'),
      await region.getAttribute('aria-labelledby'),
      await panel.locator('[role="tab"][tabindex="0"]').count(),
    ],
    [true, await region.getAttribute('id'), await tab.getAttribute('id'), 1],
  )
}
export async function restore(settings, panel) {
  const id = 'W24-191'
  check(
    id,
    [
      await panel.isVisible(),
      await settings.evaluate(
        (el) => el === document.activeElement && el.matches(':enabled') && !!el.getClientRects().length,
      ),
    ],
    [false, true],
  )
}
export async function zoom(p, title, f, viewport) {
  const id = title === '竖屏' ? 'W24-209' : 'W24-210'
  const { width, height } = p.viewportSize()
  check(
    id,
    [
      height > width,
      /user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=/i.test(viewport),
      await f.evaluate((el) => getComputedStyle(el).fontSize),
    ],
    [title === '竖屏', false, '16px'],
  )
}
export async function touch(p, title, save, close) {
  const [id, size] = title === '竖屏' ? ['W24-211', 36] : ['W24-212', 34]
  const { width, height } = p.viewportSize()
  const [box, button] = await Promise.all([close.boundingBox(), save.boundingBox()])
  check(
    id,
    [
      box.width,
      box.height,
      [box, button].every(
        (b) => b.x >= 0 && b.y >= 0 && b.x + b.width <= width + 1 && b.y + b.height <= height + 1,
      ),
      title === '横屏' || button.height >= 44,
    ],
    [size, size, true, true],
  )
}
export function focus([start, previous, next, fromOutside, after, none]) {
  const initial = 'W24-187'
  check(initial, start, 'first')
  const forward = 'W24-188'
  check(
    forward,
    [next, fromOutside],
    [
      [true, 'first'],
      [true, 'first'],
    ],
  )
  const reverse = 'W24-189'
  check(reverse, [start, previous], ['first', [true, 'last']])
  const empty = 'W24-190'
  check(empty, none, [true, 'opener'])
  const moved = 'W24-192'
  check(moved, after, 'outside')
}
export function dismiss(counts) {
  // Convert the cumulative callback count to increments for each gesture.
  const [complete, secondary, right, fromContent, toContent, other, cancel, miss, click] = counts.map(
    (total, i) => total - (counts[i - 1] ?? 0),
  )
  const primary = 'W24-193'
  check(primary, complete, 1)
  const second = 'W24-194'
  check(second, secondary, 0)
  const alternate = 'W24-195'
  check(alternate, right, 0)
  const out = 'W24-196'
  check(out, fromContent, 0)
  const into = 'W24-197'
  check(into, [toContent, miss], [0, 0])
  const pointer = 'W24-198'
  check(pointer, other, 0)
  const aborted = 'W24-199'
  check(aborted, cancel, 0)
  const orphan = 'W24-200'
  check(orphan, click, 0)
}
