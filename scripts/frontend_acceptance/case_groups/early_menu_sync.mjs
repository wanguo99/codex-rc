import { check } from './check.mjs'

export function saved(writes, personal, defaults, order) {
  const id = 'W07-280'
  check(
    id,
    [
      writes.length,
      writes[0].revision,
      personal.revision,
      personal.settings.sessionMenuActions,
      personal.settings.sessionMenuOrder,
    ],
    [1, 0, 1, defaults, order],
  )
}
export async function blocked(common, local, incoming, editor, draft) {
  if (common) return
  const id = 'W07-285'
  check(
    id,
    [
      draft,
      draft[0] !== incoming[0],
      await editor.getByRole('button', { name: '保存', exact: true }).isDisabled(),
      await editor.getByRole('alert').isVisible(),
    ],
    [local, true, true, true],
  )
}
export async function remote(common, incoming, editor, draft, personal) {
  if (common) return
  const id = 'W07-285'
  check(id, [draft, personal.revision, await editor.getByRole('alert').count()], [incoming, 3, 0])
}
export function merged(common, sent, personal, remote, muted, local) {
  if (!common) return
  const id = 'W07-288'
  check(
    id,
    [
      sent.revision,
      sent.settings.sessionMenuActions,
      personal.settings.sessionMenuOrder,
      personal.settings.mutedSessions,
      personal.revision,
    ],
    [3, local, remote, muted, 4],
  )
}
export async function focused(requests, editor, draft) {
  const id = 'W07-284'
  check(
    id,
    [
      requests,
      draft,
      await editor.getByRole('alert').isVisible(),
      await editor.getByRole('button', { name: '保存', exact: true }).isDisabled(),
    ],
    [['GET', 'GET'], ['search', 'copyId'], true, true],
  )
}
export function conflict(common, stage, state, order) {
  const id = {
    same: ['W07-392', 'W07-395'],
    changed: ['W07-393', 'W07-396'],
    rolledBack: ['W07-394', 'W07-397'],
  }[stage][Number(common)]
  const blocked = stage === 'changed'
  check(id, state, [order, Number(blocked), !blocked, 0])
}
export async function header(common, menu, entry, writes) {
  const id = common ? 'W07-387' : 'W07-386'
  check(
    id,
    [await menu.isVisible(), await entry.evaluate((el) => document.activeElement === el), writes],
    [true, true, []],
  )
}
export function opened(common, source, order, writes) {
  const id = common ? 'W07-387' : 'W07-386'
  check(id, [order, writes], [source, []])
}
export async function dragged(touch, common, grip, ids, source, writes, editor) {
  if (touch) return
  const id = common ? 'W07-244' : 'W07-231'
  check(
    id,
    [
      await grip.getAttribute('data-pointer'),
      ids,
      await grip.evaluate((el) => el === document.activeElement),
      await editor.getByRole('status').textContent(),
      writes,
    ],
    ['mouse', ['rename', 'mute', 'pin', ...source.slice(3)], true, '置顶会话已移至第 3 项', []],
  )
}
export function retained(common, methods, draft, last, personal, original) {
  const id = common ? 'W07-399' : 'W07-398'
  check(id, [methods, draft, personal], [['PUT', 'GET'], last, original])
}
export async function retried(common, methods, writes, key, first, last, personal, entry) {
  const id = common ? 'W07-399' : 'W07-398'
  check(
    id,
    [
      methods,
      writes.map((w) => [w.revision, w.settings[key]]),
      personal.revision,
      personal.settings[key],
      await entry.evaluate((el) => el === document.activeElement),
    ],
    [
      ['PUT', 'GET', 'PUT'],
      [
        [4, first],
        [4, last],
      ],
      5,
      last,
      true,
    ],
  )
}
