import { check } from './check.mjs'

const scope = { target: 'a', epoch: 'e', threadId: 't' }
const frame = (subscription, activity = false, target = scope) => ({
  type: 'transcript.subscribe',
  subscription,
  scope: target,
  ...(activity && { activity: true }),
  transcriptRecoveryV1: true,
})
export async function subscriptions(p, seen) {
  const timeout = 'W22-002'
  check(timeout, [seen.before[2], seen.pending], [[10000, 20000], [20000]])
  const early = 'W22-039'
  check(
    early,
    [seen.before[0], seen.before[1], seen.events.map((e) => e.kind)],
    [1, [], ['versions', 'versions']],
  )
  const target = 'W22-004'
  const { a, b } = seen.events[0].versions
  check(
    target,
    [
      await p.evaluate(() => events.every((e) => Object.getPrototypeOf(e.versions) === null)),
      a.epoch,
      a.revision,
      b.epoch,
      b.revision,
    ],
    [true, 'e', 0, 'f', 1],
  )
  const preferences = 'W22-005'
  check(preferences, [a.preferencesRevision, Object.hasOwn(b, 'preferencesRevision')], [7, false])
  const catalog = 'W22-006'
  check(catalog, [Object.hasOwn(a, 'catalogRevision'), b.catalogRevision], [false, 0])
  const single = 'W22-008'
  check(single, seen.during[1], frame(2, true))
  const duplicate = 'W22-009'
  check(duplicate, [seen.during.length, seen.after.map((e) => e.subscription)], [2, [3, 4]])
  const toggle = await p.evaluate(async () => {
    const { useTranscriptSubscription } =
      await import('/src/application/realtime/useTranscriptSubscription.ts')
    const { ref, nextTick, effectScope } = window.Vue
    const owner = effectScope()
    const visible = ref(true)
    const adapter = owner.run(() =>
      useTranscriptSubscription({
        selected: ref(scope),
        archived: ref(false),
        visible: () => visible.value,
        acceptLive: () => true,
        clearLive() {},
        syncMode() {},
      }),
    )
    const s = sockets[0]
    const sample = () => [
      s.sent.at(-1),
      adapter.liveActivity.value?.turnId ?? null,
      adapter.showExecution.value,
    ]
    adapter.attach(select)
    adapter.toggleExecution()
    await nextTick()
    const enabled = sample()
    s.frame({ ...live, subscription: 6, activity: { turnId: 'running', items: [] } })
    adapter.receive(events.at(-1))
    const active = sample()
    adapter.toggleExecution()
    await nextTick()
    const disabled = sample()
    adapter.toggleExecution()
    await nextTick()
    s.frame({ ...live, subscription: 8, activity: { turnId: 'running', items: [] } })
    adapter.receive(events.at(-1))
    visible.value = false
    await nextTick()
    const cleared = sample()
    const count = events.length
    s.frame({ ...live, subscription: 8, activity: { turnId: 'late', items: [] } })
    owner.stop()
    return {
      enabled,
      active,
      disabled,
      cleared,
      ignored: events.length === count,
      connected: s.readyState === 1,
    }
  })
  const enabled = 'W22-010'
  check(
    enabled,
    [toggle.enabled, toggle.active],
    [
      [frame(6, true), null, true],
      [frame(6, true), 'running', true],
    ],
  )
  const disabled = 'W22-011'
  check(disabled, [toggle.disabled, seen.after[0]], [[frame(7), null, false], frame(3)])
  const clear = 'W22-012'
  check(
    clear,
    [toggle.cleared, toggle.ignored, toggle.connected, seen.after[1]],
    [[frame(9, false, null), null, true], true, true, frame(4, false, null)],
  )
  const alternate = await p.evaluate(() => {
    const result = []
    for (const schemaVersion of [undefined, 2]) {
      stop()
      start()
      select(scope, false)
      const s = sockets.at(-1)
      s.open()
      s.frame({ ...versions, schemaVersion, transcriptRecoveryV1: schemaVersion === undefined })
      const first = s.sent.at(-1)
      s.frame(versions)
      select(scope, true)
      const second = s.sent.at(-1)
      s.frame({ type: 'targets.changed', schemaVersion, targets: {} })
      result.push([first, second, events.at(-1), s.sent.at(-1)])
    }
    return result
  })
  const negotiated = 'W22-007'
  check(
    negotiated,
    [
      seen.during[1].transcriptRecoveryV1,
      alternate.map(([first, second]) => [
        Object.hasOwn(first, 'transcriptRecoveryV1'),
        Object.hasOwn(second, 'transcriptRecoveryV1'),
      ]),
    ],
    [
      true,
      [
        [false, false],
        [false, false],
      ],
    ],
  )
  const empty = 'W22-003'
  check(
    empty,
    alternate.map(([first, second, event, last]) => [first.scope, second.scope, event, last.scope]),
    [0, 1].map(() => [scope, scope, { kind: 'versions', versions: {} }, null]),
  )
}
export async function repair(p, seen) {
  const isolated = await p.evaluate(() => {
    const s = sockets[0]
    const send = (overrides) => {
      const before = s.sent.length,
        count = events.length
      s.frame({ ...live, subscription: 4, ...overrides })
      return [s.sent.length - before, events.length - count]
    }
    const wrong = [{ subscription: 3 }, { targetId: 'x' }, { epoch: 'old' }, { threadId: 'b' }].map(
      (mismatch) => [
        send({ ...mismatch, seq: 4, resetReason: 'window' }),
        send({ ...mismatch, turns: null }),
      ],
    )
    const stale = [send({ seq: 2, resetReason: 'gap' }), send({ seq: 3, resetReason: 'window' })]
    const gap = send({ seq: 6, resetReason: 'window' })
    const reason = events.at(-1).resetReason
    const malformed = send({ turns: null })
    const awaiting = [
      send({ subscription: 5, turns: null }),
      send({ subscription: 5, reset: false, resetReason: undefined }),
    ]
    const recovered = send({ subscription: 5 })
    const changed = send({ subscription: 5, streamId: 'b'.repeat(32) })
    const baseline = send({ subscription: 6 })
    const divergent = send({ subscription: 6, seq: 3, baseSeq: 2, reset: false, resetReason: undefined })
    return {
      wrong,
      stale,
      gap,
      reason,
      malformed,
      awaiting,
      recovered,
      changed,
      baseline,
      divergent,
      extra: s.sent.slice(-3),
    }
  })
  for (const [i, id] of ['W22-040', 'W22-041', 'W22-042', 'W22-043'].entries()) {
    check(id, isolated.wrong[i], [
      [0, 0],
      [0, 0],
    ])
  }
  const invalid = 'W22-044'
  check(
    invalid,
    [seen.awaiting, isolated.malformed, isolated.awaiting, isolated.recovered, isolated.extra[0]],
    [
      [3, ['versions']],
      [1, 0],
      [
        [0, 0],
        [0, 0],
      ],
      [0, 1],
      frame(5),
    ],
  )
  const skipped = 'W22-045'
  check(
    skipped,
    [isolated.stale, isolated.changed, isolated.baseline, isolated.divergent, isolated.extra.slice(1)],
    [
      [
        [0, 0],
        [0, 0],
      ],
      [1, 0],
      [0, 1],
      [1, 0],
      [frame(6), frame(7)],
    ],
  )
  const gap = 'W22-055'
  check(gap, [isolated.gap, isolated.reason, seen.reasons.slice(0, 2)], [[0, 1], 'gap', ['initial', 'gap']])
}
