import { check } from './check.mjs'

export function delivery(result) {
  const backoff = 'W12-239',
    delayed = 'W12-240',
    matched = 'W12-241',
    changed = 'W12-242',
    poll = 'W12-243'
  const { waits, log } = result
  check(
    backoff,
    [waits.slice(0, 4), log.slice(0, 4)],
    [
      [700, 1800, 4500, 8000],
      ['sync', 'sync', 'sync', 'sync'],
    ],
  )
  check(delayed, [result.states[1].live, waits[4], log[5]], ['已收到实时快照', 2000, 'sync'])
  check(matched, [waits[5], result.cancel1, log.filter((k) => k === 'sync').length], [2000, true, 6])
  check(changed, [waits[6], result.cancel2, log.slice(6)], [2000, true, ['cancel', 'clear', 'gap']])
  check(poll, [result.suppressed, log[4], waits.length], [true, 'sync', 7])
}
export async function gates(p, states) {
  const invalid = 'W12-246',
    paused = 'W12-247'
  check(invalid, states[0], [null, 0, false])
  check(paused, states.slice(1), [
    ['demo', 0, false],
    ['demo', 1, false],
    ['demo', 2, true],
  ])
  const settled = await p.evaluate(() => {
    const s = window.fixture
    return [
      s.read.map((r) => [r.q.archived, r.q.singleAttempt, r.q.cursor ?? null]),
      s.reader.selected.value.threadId,
      s.reader.transcript.value.turns.map((t) => t.id),
      s.reader.busy.value,
    ]
  })
  check(paused, settled, [
    [
      [false, false, null],
      [false, true, null],
    ],
    'demo',
    ['current'],
    false,
  ])
  const stale = await p.evaluate(async () => {
    const s = window.fixture
    s.active = false
    await s.reader.load({ ...s.scope, threadId: 'other' }, 'open')
    return [s.reader.selected.value.threadId, s.reader.transcript.value.turns.map((t) => t.id), s.read.length]
  })
  check(invalid, stale, ['demo', ['current'], 2])
}
export function ticks(first, second, writes) {
  const id = 'W12-243'
  const count = (reads) => reads.filter((path) => path.endsWith('/east/threads/shared/transcript')).length
  check(id, [count(first), count(second), writes.length], [1, 1, 0])
}
