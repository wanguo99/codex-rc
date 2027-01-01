import { check } from './check.mjs'

export function events(result) {
  const initial = 'W22-089'
  check(initial, result.first, [
    ['connected', 'applyPendingVersions', 'pruneEnvironmentData'],
    ['ready', 'error'],
  ])
  const reset = 'W22-090'
  check(
    reset,
    [result.changed[0][0], result.changed[2]],
    [['resetSelection', null], { a: { epoch: 'two', revision: 1 } }],
  )
  const pending = 'W22-091'
  check(
    pending,
    [result.advanced[0], result.changed[1]],
    [
      ['applyPendingVersions', { a: { epoch: 'one', revision: 2 } }, { a: { epoch: 'one', revision: 1 } }],
      ['error'],
    ],
  )
  const changed = 'W22-098'
  check(
    changed,
    [result.advanced.at(-1), result.changed[0].at(-1), result.gone],
    [
      ['schedule', false],
      ['schedule', true],
      ['schedule', true],
    ],
  )
  const [mutes, probing, responsive, transcript, ...after] = result.events
  const settings = 'W22-100'
  check(settings, mutes, ['refreshMutes', 9])
  const testing = 'W22-101'
  check(testing, probing, ['probing'])
  const returned = 'W22-102'
  check(returned, responsive, ['responsive'])
  const body = 'W22-103'
  check(body, transcript, ['receiveTranscript', { kind: 'transcript', reset: true }])
  const interrupted = 'W22-099'
  check(
    interrupted,
    [result.cleared, after],
    [
      null,
      [
        ['disconnected', 'restart'],
        ['schedule', true],
      ],
    ],
  )
}
export function cancel(event, c, holdRead, flush) {
  c.document.visibilityState = 'visible'
  holdRead()
  flush()
  event.resetSelection()
  const reset = 'W22-090'
  check(reset, flush(), [['abort'], ['resetForReconnect']])
  c.liveActivity.value = { turnId: 'pending', items: [] }
  event.disconnected('network')
  const degraded = 'W22-099'
  check(
    degraded,
    [c.streamIssue.value, c.liveActivity.value, flush()],
    [
      'network',
      null,
      [['disconnected', false], ['usageLost'], ['disconnectPending', false], ['emit', 'degraded']],
    ],
  )
}
export function schedule(event, due) {
  const initial = due()
  event.schedule(false)
  const id = 'W22-098'
  check(id, [initial, due()], [[250], [250]])
}
const byRevision = [true, 'a', 2, false]
const byAttached = [true, 'a', 2, true]
const byThread = [true, 'b', 2, true]
export function revision(calls) {
  const id = 'W22-173'
  check(id, calls, [byRevision])
}
export function same(calls) {
  const id = 'W22-176'
  check(id, calls, [byRevision])
}
export function attached(calls) {
  const id = 'W22-174'
  check(id, calls, [byRevision, byAttached])
}
export function selected(calls) {
  const id = 'W22-175'
  check(id, calls, [byRevision, byAttached, byThread])
}
export function skipped(calls, doc, probing, versions, row, waiting, index) {
  const id = ['W22-177', 'W22-178', 'W22-179', 'W22-180'][index]
  const values = versions.value.t
  const reason = [
    ['hidden', false, 3, true, true],
    ['visible', true, 4, true, true],
    ['visible', false, 4, false, true],
    ['visible', false, 4, true, false],
  ][index]
  check(
    id,
    [
      [
        doc.visibilityState,
        probing.value,
        values.catalogRevision,
        values.epoch === row.value.epoch,
        waiting.value,
      ],
      calls,
    ],
    [reason, [byRevision, byAttached, byThread]],
  )
}
