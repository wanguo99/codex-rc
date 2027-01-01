import { check } from './check.mjs'

export async function rejected(x, dx, button, input, gesture, menu) {
  const id = x === 23 ? 'W07-093' : x === 367 ? 'W07-094' : 'W07-095'
  check(
    id,
    [dx, button, await input.isVisible(), await gesture.count(), await menu.count()],
    [x === 23 ? 180 : -170, x === 270, true, 0, 0],
  )
}
export async function denied(status, response, p, writes) {
  if (status === 400) return
  const id = status === 403 ? 'W07-098' : 'W07-099'
  check(
    id,
    [
      response.status(),
      await p.evaluate(() => !!history.state?.codexRcOpenSession),
      await p.locator('.chat-heading h2').textContent(),
      writes,
    ],
    [status, false, 'Codex RC', []],
  )
}
export function settled(state, events, commit) {
  const id = commit ? 'W07-107' : 'W07-108'
  check(
    id,
    [state, events],
    [
      [null, ''],
      [['previewForward', true], ['previewForward', false], ...(commit ? [['chatForward']] : [])],
    ],
  )
}
export async function collapse(method, upper, visible, common, initial) {
  const id = { click: 'W07-116', Enter: 'W07-117', Space: 'W07-118' }[method]
  check(
    id,
    [
      visible,
      common,
      await upper.getByRole('button', { name: '展开全部操作' }).getAttribute('aria-expanded'),
    ],
    [['pin', 'rename', 'mute', 'copyId'], initial, 'false'],
  )
}
export function compact(width, metrics) {
  const id = 'W07-130'
  check(
    id,
    [metrics.rect[0], metrics.buttons.slice(1)],
    [width, width <= 345 ? ['3px', '12px'] : ['6px', '13px']],
  )
}
export async function outside(selector, ctx, banner, fullscreen) {
  const id = { '.chat-heading h2': 'W07-406', '.tool-rail .brandmark': 'W07-408' }[selector]
  if (!id) return
  check(
    id,
    [await banner.isVisible(), await fullscreen.count(), ctx.interactionWrites, ctx.commandWrites],
    [true, 0, [], []],
  )
}
