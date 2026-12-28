// Local-only request budget and measured latency summary. The existing fixed
// fixture retains its stronger identity, scope, mutation and ordering checks.
// Wall-clock numbers are reported, not turned into runner-dependent hard gates.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { summarizeRequests } from './performance-limits.mjs'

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
const summary = summarizeRequests(records, process.env.PLAYWRIGHT_BROWSER || 'chromium')
console.log(JSON.stringify(summary, null, 2))
console.log('PASS local request budgets (latency is observational)')
