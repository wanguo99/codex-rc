// Independent replay of the complete, unmodified npm test:timeline stdout.
// env -u RC_TIMELINE_ASSETS -u RC_TIMELINE_BASELINE npm_config_update_notifier=false PLAYWRIGHT_BROWSER=chromium RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 npm --prefix frontend run test:timeline > "$log"
// node scripts/frontend_acceptance/fe11_heap.mjs "$log" --exit-code "$?"
// Retain the command and build separately. stdout alone cannot establish either.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { withinHeapLimits } from '../../frontend/tests/performance-limits.mjs'

const integer = (n, minimum = 0) => Number.isSafeInteger(n) && n >= minimum
const positive = (n) => Number.isFinite(n) && n > 0

function viewport(rows, device) {
  assert.ok(
    rows.every((row) => row.engine === 'chromium' && row.device === device),
    'wrong viewport or engine',
  )
  const [{ switching: s }, { reading: r }, w] = rows
  assert.ok(
    s.switches === 60 && s.subscribed === 60 && s.sockets === 1,
    'expected three passes of 20 switches',
  )
  assert.ok(
    Number.isSafeInteger(s.growth) && s.growth <= 0 && s.reopened === (device === 'desktop' ? null : false),
    'switch regression',
  )
  assert.ok(withinHeapLimits(s.heap, s.dom), 'fixed heap/listener limits')
  assert.ok(
    s.heap.every((n) => integer(n, 1)) &&
      s.dom.every((sample) => ['documents', 'nodes', 'jsEventListeners'].every((k) => integer(sample[k], 1))),
    'missing CDP measurement',
  )
  assert.ok(
    Number.isFinite(r.drift) &&
      r.drift >= 0 &&
      r.drift <= 3 &&
      r.jumped === false &&
      r.followed === true &&
      r.ordered === true &&
      r.cursor === true,
    'reading position',
  )
  assert.ok(
    r.beforeJump === 2 &&
      [2, 3].includes(r.getCount) &&
      r.gaps === 0 &&
      r.duplicates === 0 &&
      integer(r.bytes, 1),
    'reading pagination',
  )
  assert.ok(
    w.count === 100 && w.writes === 101 && integer(w.frames, 100) && integer(w.pollsSuppressed),
    'send workload',
  )
  assert.ok(positive(w.paintP95) && w.paintP95 <= 100 && positive(w.echoP95), 'send latency')
  assert.ok(
    ['missing', 'blank', 'unread', 'replaced', 'duplicates'].every((k) => w[k] === 0),
    'send regression',
  )
  assert.ok(
    w.gets.catalog === 0 &&
      w.gets.transcript === 0 &&
      integer(w.gets.control, 1) &&
      integer(w.gets.operations, 1),
    'send requests',
  )
  return {
    heap: s.heap,
    heapDelta: s.heap[2] - s.heap[0],
    dom: s.dom,
    listenerDelta: s.dom[2].jsEventListeners - s.dom[0].jsEventListeners,
    paintP95: w.paintP95,
    echoP95: w.echoP95,
    pollsSuppressed: w.pollsSuppressed,
  }
}

export function audit(text, code) {
  assert.equal(code, '0', 'missing or failed process exit')
  const [, banner, command, blank, ...data] = text.split('\n')
  assert.ok(
    text.startsWith('\n') &&
      /^> [^\n]+ test:timeline$/.test(banner) &&
      command === '> node tests/timeline-performance.mjs' &&
      blank === '',
    'unexpected npm output',
  )
  assert.ok(data.length === 7 && data.pop() === '', 'incomplete or mixed timeline')
  const rows = data.map((line) => {
    const row = JSON.parse(line)
    assert.equal(JSON.stringify(row), line, 'expected original JSON.stringify output without duplicate keys')
    return row
  })
  return {
    logSha256: createHash('sha256').update(text).digest('hex'),
    desktop: viewport(rows.slice(0, 3), 'desktop'),
    mobile: viewport(rows.slice(3), 'mobile'),
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  assert.ok(process.argv.length === 5 && process.argv[3] === '--exit-code', 'expected LOG --exit-code CODE')
  console.log(JSON.stringify(audit(readFileSync(process.argv[2], 'utf8'), process.argv[4])))
}
