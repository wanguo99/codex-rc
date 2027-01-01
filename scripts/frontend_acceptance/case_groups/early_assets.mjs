import { check } from './check.mjs'

export function entry([dev, pending, request, timers]) {
  const build = 'W24-150'
  check(
    build,
    [dev, request, pending.at(-1), timers],
    [0, ['/__screen', 'no-store', 'omit', 'no-referrer', 'error'], true, [2500]],
  )
  // The unchanged valid fingerprint at index 3 already has a dedicated case.
  const [status, type, marker, , path, failure] = pending
  const invalidStatus = 'W24-152'
  check(invalidStatus, status, false)
  const plain = 'W24-153'
  check(plain, type, false)
  const shell = 'W24-154'
  check(shell, marker, false)
  const script = 'W24-156'
  check(script, path, false)
  const network = 'W24-157'
  check(network, failure, false)
}
export function cancel([replaced, timeout, pending, cleared, closed]) {
  const newer = 'W24-158'
  check(newer, replaced, [true, false])
  const deadline = 'W24-159'
  check(deadline, [replaced[1], timeout], [false, [true, true]])
  const dispose = 'W24-160'
  check(dispose, [pending, cleared, closed], [[2500], [], [true, true, true]])
}
export function defer([hidden, busy, dialog, region, input, textarea, editor]) {
  const page = 'W24-162'
  check(page, hidden, [2000])
  const activity = 'W24-163'
  check(activity, busy, [2000])
  const native = 'W24-164'
  check(native, dialog, [2000])
  const role = 'W24-165'
  check(role, region, [2000])
  const line = 'W24-166'
  check(line, input, [2000])
  const multi = 'W24-167'
  check(multi, textarea, [2000])
  const content = 'W24-168'
  check(content, editor, [2000])
}
export function guard(key, scope, callback) {
  const id = {
    streamIssue: 'W24-169',
    recovering: 'W24-170',
    serviceUpdates: 'W24-171',
    'props.shellModal': 'W24-172',
    'props.connectionsLocked': 'W24-173',
    activePanel: 'W24-174',
    workspaceModalOpen: 'W24-175',
    batchMode: 'W24-176',
    messageSearchOpen: 'W24-177',
    commandBusy: 'W24-178',
    lifecycleBusy: 'W24-179',
    batchBusy: 'W24-180',
    projectFileProgress: 'W24-181',
    attachmentReading: 'W24-182',
    composerInput: 'W24-183',
    hasAnswerDraft: 'W24-185',
    outgoing: 'W24-186',
  }[key]
  if (!id) return
  // Execute the real workspace predicate before, during and after one change.
  const busy = (name) => callback(...Object.values(scope(name)))
  check(id, [busy(), busy(key), busy()], [false, true, false])
}
