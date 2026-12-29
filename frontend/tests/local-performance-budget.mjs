// Local-only request budget and measured latency summary. The existing fixed
// fixture retains its stronger identity, scope, mutation and ordering checks.
// Wall-clock numbers are reported, not turned into runner-dependent hard gates.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const env = { ...process.env, RC_AUTH_BASELINE_SAMPLES: '3' }
delete env.RC_AUTH_BASELINE_SCENARIO
const run = spawnSync(
  process.execPath,
  [fileURLToPath(new URL('./auth-schedule-baseline.mjs', import.meta.url))],
  {
    env,
    encoding: 'utf8',
    timeout: 240_000,
  },
)
process.stdout.write(run.stdout ?? '')
process.stderr.write(run.stderr ?? '')
assert.equal(run.status, 0, 'Fixed performance fixture failed')
const records = run.stdout
  .split('\n')
  .filter((line) => line.startsWith('{'))
  .map(JSON.parse)
assert.equal(records.length, 15, 'Expected three samples across all five scenarios')
const summary = {}
for (const name of ['fast', '120ms', '150ms', '150ms-slow-peer', 'active-first']) {
  const samples = records.filter((item) => item.scenario === name)
  assert.equal(samples.length, 3)
  for (const { startup, message, approvalOpen, approvalSubmit, ordinaryReads } of samples) {
    assert.equal(startup.startedIdentity, 1)
    assert.ok(startup.startedTotal <= 24, 'Startup request budget exceeded')
    for (const [phase, max] of [
      [message, 10],
      [approvalOpen, 20],
      [approvalSubmit, 22],
      [ordinaryReads, 16],
    ]) {
      if (phase) {
        assert.equal(phase.startedIdentity, 0)
        assert.ok(phase.startedTotal <= max, 'Ordinary business request budget exceeded')
      }
    }
  }
  const elapsed = samples.map((item) => item.marks.message).sort((a, b) => a - b)
  summary[name] = {
    medianMs: elapsed[1],
    maxMs: elapsed[2],
    maxRequests: Math.max(...samples.map((item) => item.startup.startedTotal)),
  }
}
console.log(JSON.stringify(summary, null, 2))
console.log('PASS local request budgets (latency is observational)')
