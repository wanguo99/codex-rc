// Offline boundary and negative controls. No browser or traffic is required.
import assert from 'node:assert/strict'
import test from 'node:test'
import { summarizeRequests, withinHeapLimits } from './performance-limits.mjs'

function samples() {
  const records = []
  const phase = (startedTotal, startedIdentity = 0) => ({ startedIdentity, startedTotal })
  for (const scenario of ['fast', '120ms', '150ms', '150ms-slow-peer', 'active-first']) {
    for (const sample of [1, 2, 3]) {
      const entry = {
        engine: 'chromium',
        scenario,
        sample,
        marks: { message: sample },
        startup: phase(24, 1),
      }
      if (scenario === 'fast' && sample === 1) entry.ordinaryReads = phase(16)
      if (scenario === '120ms')
        Object.assign(entry, { message: phase(10), approvalOpen: phase(20), approvalSubmit: phase(22) })
      records.push(entry)
    }
  }
  return records
}

test('Three passes allow exactly 1 MiB and five listeners, reject either overage or missing data', () => {
  const testLimits = (growth, listeners) =>
    withinHeapLimits(
      [1000, 1250, 1000 + growth],
      [200, 203, 200 + listeners].map((jsEventListeners) => ({ jsEventListeners })),
    )
  const mib = 1024 * 1024
  assert.ok(testLimits(mib, 5))
  assert.ok(!testLimits(mib + 1, 0))
  assert.ok(!testLimits(0, 6))
  assert.ok(!testLimits(NaN, 0))
  assert.ok(!withinHeapLimits([], []))
})

test('The fixed startup and ordinary budgets allow the boundary and reject one additional request or identity check', () => {
  const records = samples()
  assert.deepEqual(summarizeRequests(records, 'chromium').fast, { medianMs: 2, maxMs: 3, maxRequests: 24 })
  for (const key of ['startup', 'ordinaryReads', 'message', 'approvalOpen', 'approvalSubmit']) {
    const phase = records.find((r) => r[key])[key]
    phase.startedTotal++
    assert.throws(() => summarizeRequests(records, 'chromium'), /budget exceeded/)
    phase.startedTotal--
    phase.startedIdentity++
    assert.throws(() => summarizeRequests(records, 'chromium'), assert.AssertionError)
    phase.startedIdentity--
  }
})

test('Every required business phase, sample, engine and milestone must be present', () => {
  for (const key of ['ordinaryReads', 'message', 'approvalOpen', 'approvalSubmit']) {
    const records = samples()
    delete records.find((r) => r[key])[key]
    assert.throws(() => summarizeRequests(records, 'chromium'), /Missing measured request phase/)
  }
  const entries = samples()
  assert.throws(() => summarizeRequests(entries, 'webkit'), assert.AssertionError)
  for (const modify of [
    (records) => records.pop(),
    (records) => {
      records[1].sample = 1
    },
    (records) => {
      records[1].marks.message = null
    },
    (records) => {
      records[1].startup.startedTotal = -1
    },
    (records) => {
      records[0].ordinaryReads.startedTotal = NaN
    },
  ]) {
    const records = samples()
    modify(records)
    assert.throws(() => summarizeRequests(records, 'chromium'), assert.AssertionError)
  }
})

test('A measured business phase cannot have zero started requests in the fixed fixture', () => {
  for (const key of ['ordinaryReads', 'message', 'approvalOpen', 'approvalSubmit']) {
    const records = samples()
    records.find((r) => r[key])[key].startedTotal = 0
    assert.throws(() => summarizeRequests(records, 'chromium'), /Empty measured request phase/)
  }
})
