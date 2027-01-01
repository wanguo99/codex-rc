import { check } from './check.mjs'

const visible = (state) => ({ type: 'workbench.visibility', visible: state })
const ping = (sequence) => ({ type: 'workbench.ping', sequence })
const subscription = {
  type: 'transcript.subscribe',
  subscription: 1,
  scope: { target: 'a', epoch: 'e', threadId: 't' },
  transcriptRecoveryV1: true,
}
export function traceVisibility(p) {
  return p.evaluate(() => {
    window.steps = []
    for (const name of ['start', 'fire', 'pageHide', 'pageShow', 'setVisible', 'online']) {
      const fn = window[name]
      window[name] = (...args) => {
        const from = sockets[0]?.sent.length ?? 0,
          before = notices.length
        const result = fn(...args)
        steps.push({
          name,
          arg: args[0],
          sent: sockets[0].sent.slice(from),
          cleared: notices.slice(before),
          timers: pending(),
        })
        return result
      }
    }
  })
}
export async function visibility(p, seen) {
  const steps = await p.evaluate(() => steps)
  const [start, renew, hide, ordinary, restore, online, repeat, background, offline, foreground] = steps
  const first = 'W22-021'
  check(first, [seen.sent[0], renew.arg], [visible(true), 20000])
  const renewed = 'W22-022'
  check(renewed, [renew.sent, renew.timers], [[visible(true)], [20000]])
  const leaving = 'W22-023'
  check(leaving, [hide.sent, hide.timers], [[visible(false)], []])
  const hidden = 'W22-024'
  check(
    hidden,
    [background.sent, background.timers, background.cleared, offline.sent, offline.timers],
    [[visible(false)], [], [], [], []],
  )
  const active = 'W22-025'
  check(
    active,
    [foreground.sent, foreground.timers],
    [
      [visible(true), ping(2)],
      [2000, 20000],
    ],
  )
  const cache = 'W22-026'
  check(
    cache,
    [ordinary.sent, ordinary.timers, ordinary.cleared, restore.sent, restore.timers],
    [[], [], [], [visible(true), ping(1)], [2000, 20000]],
  )
  const opened = 'W22-027'
  check(opened, start.cleared, ['rc-clear'])
  const shown = 'W22-028'
  check(shown, foreground.cleared, ['rc-clear'])
  const resumed = 'W22-029'
  check(resumed, restore.cleared, ['rc-clear'])
  const heartbeat = 'W22-031'
  check(
    heartbeat,
    [
      online.sent,
      repeat.sent,
      seen.sent.filter((x) => x.type !== 'workbench.visibility'),
      seen.probing,
      seen.after,
    ],
    [[], [], [ping(1), ping(2)], [2000, 20000], [20000]],
  )
  const reload = await p.evaluate(() => {
    const s = sockets[0]
    online()
    const probe = s.sent.at(-1)
    s.frame({ type: 'workbench.pong', schemaVersion: 2, sequence: 3 })
    s.drop(1006)
    const delayed = [s.readyState, pending(), events.at(-1)]
    online()
    return { probe, delayed, next: [sockets.length, pending(), sockets.at(-1).sent] }
  })
  const disconnected = 'W22-015'
  check(disconnected, reload.delayed, [3, [2000], { kind: 'disconnected', issue: 'network' }])
  const reconnect = 'W22-030'
  check(reconnect, [reload.probe, reload.next], [ping(3), [2, [10000], []]])
}
export function traceSockets(p) {
  return p.evaluate(() => {
    window.late = []
    window.removed = []
    for (const owner of [window, document]) {
      const remove = owner.removeEventListener
      owner.removeEventListener = function (type, ...args) {
        if (['online', 'visibilitychange', 'pagehide', 'pageshow'].includes(type)) removed.push(type)
        return remove.call(this, type, ...args)
      }
    }
    const state = () => [sockets.length, sockets.map((s) => s.sent.length), pending(), kinds()]
    for (const method of ['open', 'drop', 'frame']) {
      const call = WebSocket.prototype[method]
      WebSocket.prototype[method] = function (...args) {
        const stale = this === sockets[0] && sockets.length > 1
        const before = state()
        const result = call.apply(this, args)
        if (stale) late.push([method, before, state()])
        return result
      }
    }
  })
}
export async function old(p, seen) {
  const [late, removed] = await p.evaluate(() => [late, removed.sort()])
  const restart = 'W22-016'
  const legacy = { ...subscription }
  delete legacy.transcriptRecoveryV1
  check(
    restart,
    [seen.issues, seen.selected],
    [
      ['network', 'restart'],
      [subscription, legacy],
    ],
  )
  for (const [method, id] of Object.entries({ open: 'W22-017', frame: 'W22-018', drop: 'W22-019' })) {
    const changes = late.filter(([event]) => event === method).map(([, before, after]) => [before, after])
    const steady = [2, [0, 2], [20000], ['disconnected', 'versions']]
    check(id, changes, [[steady, steady]])
  }
  const closed = 'W22-020'
  check(
    closed,
    [removed, seen.count, seen.pending, seen.last, seen.versions],
    [['online', 'pagehide', 'pageshow', 'visibilitychange'], 3, [], 3, 2],
  )
}
export function select(p) {
  return p.evaluate(() => {
    const open = window.start
    window.start = () => {
      const result = open()
      select(scope, false)
      return result
    }
  })
}
export async function replacement(p, results) {
  const outcomes = await p.evaluate(() => {
    const last = sockets.at(-1)
    last.open()
    last.frame(versions)
    return sockets.map((s) => s.sent.filter((x) => x.type === 'transcript.subscribe'))
  })
  for (const [i, id] of ['W22-033', 'W22-034', 'W22-035', 'W22-036', 'W22-037', 'W22-038'].entries()) {
    const cause = ['timer', 'throw', 'closed', 1006, 1008, 1013][i]
    check(
      id,
      [results[i], outcomes[i], outcomes[i + 1]],
      [[cause, i < 4, [i < 4 ? 10000 : 2000]], [subscription], [subscription]],
    )
  }
}
