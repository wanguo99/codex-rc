import assert from 'node:assert/strict'

// These limits apply only to the fixed 3-pass Chromium timeline fixture.
// A long-running reconnect probe records changes without treating them as this workload.
export function withinHeapLimits(heap, dom) {
  const valid = (n) => Number.isSafeInteger(n) && n >= 0
  if (!Array.isArray(heap) || !Array.isArray(dom) || heap.length !== 3 || dom.length !== 3) return false
  if (!heap.every(valid) || !dom.every((item) => valid(item?.jsEventListeners))) return false
  return heap.at(-1) - heap[0] <= 1024 * 1024 && dom.at(-1).jsEventListeners <= dom[0].jsEventListeners + 5
}

export function summarizeRequests(records, expectedEngine) {
  assert.equal(records.length, 15, 'Expected three samples across all five scenarios')
  const summary = {}
  for (const name of ['fast', '120ms', '150ms', '150ms-slow-peer', 'active-first']) {
    const samples = records.filter((item) => item.scenario === name)
    assert.deepEqual(samples.map((item) => item.sample).sort(), [1, 2, 3])
    for (const {
      engine,
      sample,
      marks,
      startup,
      message,
      approvalOpen,
      approvalSubmit,
      ordinaryReads,
    } of samples) {
      assert.equal(engine, expectedEngine)
      assert.ok(Number.isFinite(marks.message) && marks.message > 0)
      assert.equal(startup.startedIdentity, 1)
      assert.ok(
        Number.isSafeInteger(startup.startedTotal) && startup.startedTotal >= 1 && startup.startedTotal <= 24,
        'Startup request budget exceeded',
      )
      // Missing business phases must not count as zero requests. The fixed
      // fixture exercises cross-target reads once and writes on every 120ms run.
      const operations = name === '120ms'
      for (const [phase, max, required] of [
        [message, 10, operations],
        [approvalOpen, 20, operations],
        [approvalSubmit, 22, operations],
        [ordinaryReads, 16, name === 'fast' && sample === 1],
      ]) {
        if (phase === undefined && !required) continue
        assert.ok(phase, 'Missing measured request phase')
        assert.equal(phase.startedIdentity, 0)
        if (required) assert.ok(phase.startedTotal > 0, 'Empty measured request phase')
        assert.ok(
          Number.isSafeInteger(phase.startedTotal) && phase.startedTotal >= 0 && phase.startedTotal <= max,
          'Ordinary business request budget exceeded',
        )
      }
    }
    const elapsed = samples.map((item) => item.marks.message).sort((a, b) => a - b)
    summary[name] = {
      medianMs: elapsed[1],
      maxMs: elapsed[2],
      maxRequests: Math.max(...samples.map((item) => item.startup.startedTotal)),
    }
  }

  return summary
}
