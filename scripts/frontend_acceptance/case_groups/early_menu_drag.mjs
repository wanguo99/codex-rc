import { check } from './check.mjs'

export async function commit(p, ids, order, transforms) {
  const id = 'W07-268'
  const grip = p.getByRole('button', { name: '排序置顶会话' })
  const released = await grip.evaluate(
    (el) => el === document.activeElement && !el.hasPointerCapture(window.activePointer),
  )
  check(
    id,
    [ids, transforms, released, await p.getByRole('status').textContent()],
    [['rename', 'pin', ...order.slice(2)], ['', '', ''], true, '置顶会话已移至第 2 项'],
  )
}
export async function invalid(method, calls, p, ids, order, locked) {
  const id = {
    nonprimary: 'W07-257',
    secondary: 'W07-258',
    zero: 'W07-259',
    failed: 'W07-260',
    thrown: 'W07-261',
  }[method]
  const capture = method === 'failed' || method === 'thrown'
  check(
    id,
    [calls, ids, locked, await p.locator('.dragging').count()],
    [[Number(capture), true], order, 0, 0],
  )
}
export async function cancel(method, states, order, p, emitted) {
  const id = {
    pointercancel: 'W07-269',
    lostpointercapture: 'W07-270',
    blur: 'W07-271',
    visibilitychange: 'W07-272',
    saving: 'W07-274',
    unmount: 'W07-275',
  }[method]
  if (!id) return
  const rows = await p.locator('ol li[data-action]').evaluateAll((all) => all.map((el) => el.dataset.action))
  check(
    id,
    [states, rows, emitted],
    [order.map(() => [false, '', false]), method === 'unmount' ? [] : order, []],
  )
}
