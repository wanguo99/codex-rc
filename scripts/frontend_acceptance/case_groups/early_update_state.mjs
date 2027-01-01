import { check } from './check.mjs'

const methods = (r) => r.log.map((v) => v.method)
const writes = (r) => r.log.filter((v) => v.method === 'POST')
const read = { method: 'GET', device: 'fixture', params: null }
const uuid = (value) => /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)
export function initial(pending) {
  const id = 'W24-653'
  check(id, [pending.log, pending.latest, pending.receipt], [[read], null, null])
  const timeout = 'W24-658'
  check(timeout, [pending.timers, pending.log.length], [[25000], 1])
}
export function renew(pending, revoked, allowed, after) {
  const id = 'W24-654'
  check(
    id,
    [pending.log.length, revoked.aborted, revoked.timers, allowed.log, allowed.latest],
    [1, 1, [], [read, read], '0.1.0'],
  )
  const idle = 'W24-693'
  check(idle, [allowed.timers, after.log.at(-1), after.timers], [[300000], read, [300000]])
}
export function duplicate(waiting, again) {
  const id = 'W24-660'
  check(
    id,
    [writes(again).length, writes(again), again.pending, again.open],
    [1, writes(waiting), 'check', false],
  )
}
export function retry(error, ok) {
  const id = 'W24-692'
  check(
    id,
    [error.timers, error.error, error.log, ok.log, ok.error],
    [[30000], '模拟更新失败', [read], [read, read], ''],
  )
}
export function configuration(holding, conflict, end) {
  const settings = 'W24-665'
  check(
    settings,
    [
      holding.timers,
      holding.pending,
      writes(holding).length,
      writes(conflict).length,
      conflict.timers,
      end.timers,
    ],
    [[], 'configure', 1, 1, [30000], [300000]],
  )
  const id = 'W24-661'
  const operations = writes(end)
  check(
    id,
    [
      new Set(operations.map((w) => w.params.operationId)).size,
      operations.every(
        (w) =>
          w.device === 'fixture' &&
          uuid(w.params.operationId) &&
          w.params.action === 'configure' &&
          w.params.target === null &&
          w.params.settings.confirmAutomatic === false,
      ),
    ],
    [2, true],
  )
}
export function block(issue, pending, again) {
  const id = issue.offline ? 'W24-667' : issue.invalid ? 'W24-669' : 'W24-668'
  check(
    id,
    [again.log, again.active, again.message, again.timers],
    [pending.log, true, '正在核对检查结果…', [500]],
  )
}
export function unknown(issue, pending, ok) {
  const id = issue.offline ? 'W24-667' : issue.invalid ? 'W24-669' : 'W24-668'
  const command = pending.log.at(-1)
  check(
    id,
    [
      command.method,
      command.params.action,
      command.device,
      uuid(command.params.operationId),
      ok.log.slice(pending.log.length),
      ok.active,
      ok.message,
      ok.error,
    ],
    ['POST', 'check', 'fixture', true, [read], false, '', ''],
  )
}
export function install(waiting, { device, params }) {
  const key = 'W24-661'
  check(
    key,
    [device, uuid(params.operationId), params.action, params.target, 'settings' in params],
    ['fixture', true, 'install', '0.1.0', false],
  )
  const id = 'W24-673'
  check(
    id,
    [
      waiting.receipt === params.operationId,
      waiting.pending,
      waiting.open,
      waiting.installing,
      waiting.timers,
    ],
    [true, 'install', true, true, [25000]],
  )
}
export function quick(started, current) {
  const fast = 'W24-689'
  check(fast, [started.timers, methods(current)], [[500], ['GET', 'POST', 'GET', 'GET', 'GET']])
  const visible = 'W24-690'
  check(visible, [current.open, current.timers, current.receipt === started.receipt], [true, [1200], true])
}
export function lost(problem, previous, interrupted, poll) {
  const cmd = previous.log.at(-1)
  if (problem.hold) {
    const id = 'W24-664'
    check(
      id,
      [
        previous.timers,
        interrupted.aborted - previous.aborted,
        interrupted.log,
        interrupted.receipt === cmd.params.operationId,
      ],
      [[25000], 1, previous.log, true],
    )
  } else {
    const id = problem.offline ? 'W24-677' : 'W24-678'
    check(
      id,
      [
        interrupted.reconnecting,
        interrupted.installing,
        interrupted.receipt === cmd.params.operationId,
        interrupted.open,
        interrupted.timers,
      ],
      [true, true, true, true, [500]],
    )
  }
  const retry = 'W24-679'
  check(
    retry,
    [poll.receipt === cmd.params.operationId, poll.reconnecting, poll.log.slice(interrupted.log.length)],
    [true, true, [read]],
  )
}
export function finished(state, interrupted, result) {
  const id = state === 'failed' ? 'W24-684' : state === 'interrupted' ? 'W24-686' : null
  if (!id) return
  const outcome = state === 'failed' ? '升级失败' : '更新中断，请核对服务版本'
  check(
    id,
    [
      result.outcome,
      result.receipt,
      result.open,
      result.reconnecting,
      result.log.slice(interrupted.log.length),
    ],
    [outcome, null, true, false, [read, read]],
  )
}
export function adopt(first, newer, other) {
  const id = 'W24-682'
  check(
    id,
    [
      first.receipt !== other,
      newer.receipt === other,
      newer.open,
      newer.outcome,
      newer.installing,
      methods(newer),
    ],
    [true, true, true, '', true, ['GET', 'GET']],
  )
}
