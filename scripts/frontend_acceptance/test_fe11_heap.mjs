import assert from 'node:assert/strict'
import test from 'node:test'
import { audit } from './fe11_heap.mjs'

function fixture() {
  return ['desktop', 'mobile'].flatMap((device) => {
    const base = { device, engine: 'chromium' }
    return [
      {
        ...base,
        switching: {
          switches: 60,
          subscribed: 60,
          sockets: 1,
          growth: 0,
          reopened: device === 'desktop' ? null : false,
          heap: [1, 2, 1048577],
          dom: [1, 1, 6].map((jsEventListeners) => ({ jsEventListeners, documents: 2, nodes: 3 })),
        },
      },
      {
        ...base,
        reading: {
          drift: 3,
          jumped: false,
          followed: true,
          ordered: true,
          cursor: true,
          beforeJump: 2,
          getCount: 3,
          gaps: 0,
          duplicates: 0,
          bytes: 12,
        },
      },
      {
        ...base,
        count: 100,
        writes: 101,
        frames: 100,
        pollsSuppressed: 0,
        paintP95: 100,
        echoP95: 25,
        missing: 0,
        blank: 0,
        unread: 0,
        replaced: 0,
        duplicates: 0,
        gets: { catalog: 0, transcript: 0, control: 200, operations: 200 },
      },
    ]
  })
}

function encode(rows) {
  return (
    '\n> codex-rc-web test:timeline\n> node tests/timeline-performance.mjs\n\n' +
    rows.map((row) => JSON.stringify(row)).join('\n') +
    '\n'
  )
}

test('fixed limits include 1 MiB and five listeners', () => {
  const data = audit(encode(fixture()), '0')
  assert.equal(data.desktop.heapDelta, 1048576)
  assert.equal(data.mobile.listenerDelta, 5)
})

test('missing, synthetic zero, excessive and ordinary samples', () => {
  for (const mutate of [
    (s) => s.heap.pop(),
    (s) => s.dom.pop(),
    (s) => (s.heap[0] = 0),
    (s) => (s.dom[0].jsEventListeners = 0),
    (s) => delete s.dom[1].nodes,
    (s) => s.heap[2]++,
    (s) => s.dom[2].jsEventListeners++,
    (s) => (s.switches = s.subscribed = 20),
    (s) => (s.sockets = 0),
    (s) => (s.growth = 1),
  ]) {
    const rows = fixture()
    mutate(rows[3].switching)
    assert.throws(() => audit(encode(rows), '0'))
  }
})

test('whole timeline and successful exit required', () => {
  for (const mutate of [
    (rows) => rows.pop(),
    (rows) => rows.push(rows[5]),
    (rows) => (rows[2].engine = 'webkit'),
    (rows) => (rows[3].device = 'desktop'),
    (rows) => (rows[1].reading.cursor = false),
    (rows) => (rows[5].paintP95 = 100.01),
    (rows) => (rows[5].writes = 100),
    (rows) => (rows[2].blank = 1),
    (rows) => (rows[5].gets.transcript = 1),
  ]) {
    const rows = fixture()
    mutate(rows)
    assert.throws(() => audit(encode(rows), '0'))
  }
  const text = encode(fixture())
  assert.throws(() => audit(text, '1'))
  assert.throws(() => audit(text))
  assert.throws(() => audit(text.replace('"frames":100', '"frames":0,"frames":100'), '0'))
})
