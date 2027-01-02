import { check } from './check.mjs'

export async function move(key, ctx, sort) {
  if (key !== 'ArrowDown') return
  const writes = ctx.sessionOrderWrites.map((body) => [
    body.pinned,
    body.targets.map((t) => [t.targetId, t.positions]),
  ])
  check(
    'W09-107',
    [writes, ctx.preferences.east.data.manualOrder, await sort.inputValue()],
    [[[false, [['east', { 'auxiliary-id': 0, shared: 1 }]]]], ['auxiliary-id', 'shared'], 'manual'],
  )
}
export async function cancel(reason, ctx, ghost, list) {
  const id = { Escape: 'W09-118', blur: 'W09-119', pointercancel: 'W09-120', lostpointercapture: 'W09-121' }[
    reason
  ]
  const residual = await list.locator('[data-drag-slot],.sorting-rows').count()
  check(
    id,
    [await ghost.count(), residual, ctx.preferenceWrites.length, ctx.sessionOrderWrites.length],
    [0, 0, 0, 0],
  )
}
export function reset(records) {
  // Status, device, search, sort and batch booleans are changed individually.
  const ids = ['W09-122', 'W09-123', 'W09-124', 'W09-251', 'W09-125']
  for (const [index, id] of ids.entries()) {
    check(id, records.slice(index * 2, index * 2 + 2), [true, false])
  }
}
export async function expired(p, ghost) {
  for (const failure of ['NotFoundError', 'InvalidStateError', 'no capture']) {
    const before = await p.evaluate((failure) => {
      const row = document.querySelector('.thread-row')
      row.setPointerCapture = () => {
        if (failure !== 'no capture') throw new DOMException('synthetic', failure)
      }
      row.hasPointerCapture = () => false
      const count = window.probe.events.length
      window.probe.fire('pointerdown')
      return count
    }, failure)
    await p.clock.runFor(351)
    const userEvents = await p.evaluate(
      (start) => [window.probe.events.slice(start), window.probe.fire('contextmenu')],
      before,
    )
    check('W09-161', [userEvents, await ghost.count()], [[[], true], 0])
  }
}
export function edges(proof) {
  check(
    'W09-114',
    proof.changes.filter((n) => n < 0),
    [-14],
  )
  check(
    'W09-115',
    proof.changes.filter((n) => n > 0),
    [14],
  )
}
export function sameId(ok) {
  check(
    'W09-199',
    [ok.saved, ok.reads, ok.writes, ok.ranks, ok.released],
    [true, ['north', 'south'], 1, [3, 32], true],
  )
}
export function conflict(mode, result) {
  if (mode !== 'conflict') return
  check(
    'W09-239',
    [result.saved, result.writes, result.reads.slice(2), result.ranks, result.notices[0], result.released],
    [false, 1, ['north', 'south'], [19, 8], '其他设备已更新偏好，已刷新，请重新应用本次修改。', true],
  )
}
export function edit(r) {
  check(
    'W09-224',
    [r.before, r.busy, r.concurrent, r.drag, r.saved, r.after, r.count, r.done],
    [[], true, false, false, true, ['a'], 1, true],
  )
}
export function peers(results) {
  for (const [name, id] of [
    ['changed', 'W09-219'],
    ['reversed', 'W09-220'],
  ]) {
    const result = results[name]
    check(
      id,
      [result.busy, result.writes, result.sort, result.messages],
      [true, [], 'title', ['会话列表已变化，请重新拖动。']],
    )
  }
  check(
    'W09-241',
    [results.sort.writes, results.sort.sort, results.rollback.sort],
    [[['right', 'left']], 'directory', 'title'],
  )
}
