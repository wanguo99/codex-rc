import { test, assert, component } from './harness.mjs'

test('operations only store the minimal fields, cap the queue per kind and discard damaged or unavailable tab data', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const { useOperationJournal } = await import('/src/workspace/operationJournal.ts')
    const identity = { principalId: 'one', deviceId: 'device', workspaceId: 'test' }
    const key = operationStorageKey(identity, 'command')
    const base = { target: 'east', threadId: 'one', action: 'message', epoch: 'v1' }
    const entry = (n) => ({ ...base, id: String(n), extra: 'omit' })
    const open = () => useOperationJournal(identity, 'command')
    sessionStorage.setItem(key, 'invalid')
    const malformed = open().pending.value.length
    sessionStorage.setItem(
      key,
      JSON.stringify([null, { ...entry(0), threadId: null }, { bad: true }, entry(1)]),
    )
    const filtered = open().pending.value.map((i) => i.id)
    sessionStorage.setItem(key, JSON.stringify(Array.from({ length: 101 }, (_, i) => entry(i))))
    const j = open()
    const full = j.exceedsLimit(),
      size = j.pending.value.length
    const other = useOperationJournal(identity, 'lifecycle').exceedsLimit()
    j.record(base, { state: 'confirmed', id: '0' })
    const room = [j.exceedsLimit(1), j.exceedsLimit(2)]
    sessionStorage.removeItem(key)
    Object.defineProperty(window, 'sessionStorage', {
      get() {
        throw Error('Unavailable')
      },
    })
    const local = open()
    local.remember([entry(1), entry(1)])
    const count = local.pendingFor(base).length
    local.record(base, { id: '1', state: 'awaiting_confirmation' })
    local.record(base, { id: '1', state: 'submitting' })
    const settled = local.recordedFor(base).map((r) => r.state)
    local.discard(base, '1')
    for (let i = 0; i < 113; i++) local.record(base, { id: String(i), state: 'confirmed' })
    return {
      malformed,
      filtered,
      size,
      full,
      other,
      room,
      count,
      settled,
      known: local.knows(base, '1'),
      recent: local.operationHistory('east').map((i) => i.id),
    }
  })
  // CHECK journal-invalid
  assert.equal(result.malformed, 0)
  assert.deepEqual(result.filtered, ['1'])
  // CHECK journal-capacity
  assert.equal(result.size, 100)
  assert.ok(result.full && !result.other)
  assert.deepEqual(result.room, [false, true])
  // CHECK journal-memory
  assert.equal(result.count, 1)
  assert.deepEqual(result.settled, ['awaiting_confirmation'])
  assert.equal(result.known, false)
  assert.equal(result.recent.length, 100)
  assert.equal(result.recent[0], '13')
})

test('all batch members retain their order until every member settles and then clear together', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const { useOperationJournal } = await import('/src/workspace/operationJournal.ts')
    const identity = { principalId: 'fixture', workspaceId: 'ws', deviceId: 'device' }
    const key = operationStorageKey(identity, 'lifecycle')
    const mk = () => useOperationJournal(identity, 'lifecycle')
    const entries = ['a', 'b', 'c'].map((id) => ({
      target: 'east',
      threadId: id,
      id,
      epoch: 'v1',
      action: 'archive',
      batchId: 'batch',
    }))
    const j = mk()
    j.remember(entries)
    j.record(entries[1], { state: 'confirmed', id: 'b' })
    j.discard(entries[2], 'c')
    const remaining = j.pending.value.map((r) => r.id)
    const copied = mk().pending.value.map((r) => r.id)
    const hidden = sessionStorage.getItem(key).includes('done')
    j.record(entries[0], { id: 'a', state: 'unknown', reviewed: true })
    return { remaining, copied, hidden, after: mk().pending.value.length }
  })
  // CHECK journal-all
  assert.deepEqual(result, { remaining: ['a'], copied: ['a', 'b', 'c'], hidden: false, after: 0 })
})

test('manual checks re-read the exact receipt, refuse a changed action or status and validate the review response', async (t) => {
  const p = await component(t)
  const record = {
    targetId: 'east',
    threadId: 'sample',
    operationId: 'abcfa210-a120-0000-1234-00123456789a',
    action: 'message',
    state: 'unknown',
    reviewed: false,
  }
  let before,
    after,
    reads = 0,
    writes = 0
  await p.route('**/operations/*', (r) => {
    reads++
    return r.fulfill({ json: { ...record, ...before } })
  })
  await p.route('**/operations/*/review', (r) => {
    writes++
    return r.fulfill({ json: { ...record, reviewed: true, ...after } })
  })
  const verify = () =>
    p.evaluate(async (r) => {
      const api = await import('/src/api.ts')
      api.bindSessionDevice('fixture')
      api.bindMutationReadiness(() => true)
      const { reviewOperation } = await import('/src/adapters/apiV2.ts')
      try {
        const outcome = await reviewOperation(
          { ...r, target: r.targetId, id: r.operationId },
          new AbortController().signal,
        )
        return [outcome.state, outcome.reviewed]
      } catch (e) {
        return e.message
      }
    }, record)
  for (const key of ['targetId', 'threadId', 'operationId', 'action']) {
    before = { [key]: 'different' }
    // CHECK journal-mismatch
    assert.match(await verify(), /范围不匹配/)
  }
  for (const state of ['submitting', 'awaiting_confirmation']) {
    before = { state }
    // CHECK journal-still
    assert.match(await verify(), /仍在提交或等待确认/)
  }
  for (const state of ['confirmed', 'rejected', 'unknown']) {
    before = { state, reviewed: state === 'unknown' }
    // CHECK journal-already
    assert.deepEqual(await verify(), [state, before.reviewed])
  }
  assert.equal(writes, 0)
  before = {}
  for (const outcome of [{ state: 'confirmed' }, { reviewed: false }, { action: 'rename' }]) {
    after = outcome
    // CHECK journal-bad-reply
    assert.match(await verify(), /响应不匹配/)
  }
  after = {}
  assert.deepEqual(await verify(), ['unknown', true])
  assert.equal(reads, 13)
  assert.equal(writes, 4)
})

test('a receipt scheduler freezes overlong Retry-After, serializes reads and aborts on unmount', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { ApiError } = await import('/src/api.ts')
    const { useReceiptChecks } = await import('/src/workspace/receiptChecks.ts')
    let checks, signal, complete
    const app = Vue.createApp({
      setup() {
        checks = useReceiptChecks()
        return () => null
      },
    })
    app.mount('#app')
    const base = window.setTimeout
    const timers = []
    window.setTimeout = (fn, ms) => {
      timers.push({ fn, ms })
      return 0
    }
    const read = (s) => {
      signal = s
      return new Promise((r) => {
        complete = r
      })
    }
    try {
      const later = new ApiError(
        'fixture',
        429,
        undefined,
        false,
        undefined,
        undefined,
        undefined,
        undefined,
        2147483648,
      )
      checks.start('long', () => true, read, later)
      const count = timers.length
      checks.start('pending', () => true, read)
      const current = timers[0].fn()
      checks.start('pending', () => true, read)
      const delays = timers.map((r) => r.ms)
      const before = signal.aborted
      app.unmount()
      complete()
      await current
      checks.start('closed', () => true, read)
      return [count, delays, before, signal.aborted, timers.length]
    } finally {
      window.setTimeout = base
    }
  })
  // CHECK journal-abort
  assert.deepEqual(result, [0, [1000], false, true, 1])
})
