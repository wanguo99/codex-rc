import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useOperationJournal, restrictedReviewOrigin } = await vite.ssrLoadModule(
  '/src/application/commands/operationJournal.ts',
)
const { useReceiptChecks } = await vite.ssrLoadModule('/src/application/commands/receiptChecks.ts')
const { useLifecycle } = await vite.ssrLoadModule('/src/workspace/lifecycleStore.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { subscribeEvents } = await vite.ssrLoadModule('/src/adapters/events.ts')
const { ApiError, definitelyNotSent, bindSessionDevice } = await vite.ssrLoadModule(
  '/src/adapters/http/client.ts',
)
const { composerText, goalContent, goalFields } = await vite.ssrLoadModule('/src/domain/composer.ts')
const { sameOperationId } = await vite.ssrLoadModule('/src/domain/operation.ts')

function replaceGlobal(t, name, value) {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, name)
  Object.defineProperty(globalThis, name, { value, configurable: true })
  t.after(() => {
    if (descriptor) Object.defineProperty(globalThis, name, descriptor)
    else delete globalThis[name]
  })
}

test('foreground bypasses a delayed reconnect once and ignores retired sockets after wake and logout', (t) => {
  const sockets = []
  const events = []
  const issues = []
  const document = Object.assign(new EventTarget(), { visibilityState: 'hidden' })
  const window = Object.assign(new EventTarget(), { setTimeout })
  class Socket {
    static CONNECTING = 0
    static OPEN = 1
    readyState = 0
    sent = []
    constructor() {
      sockets.push(this)
    }
    open(versions = { revision: 1 }) {
      this.readyState = 1
      this.onopen()
      // Visibility is safe before negotiation. A subscription must wait for
      // this socket's own capabilities, even when the previous peer was v2.
      assert.equal(
        this.sent.some((frame) => frame.type === 'transcript.subscribe'),
        false,
      )
      this.onmessage({ data: JSON.stringify(versions) })
    }
    close() {
      this.readyState = 3
    }
    send(value) {
      this.sent.push(JSON.parse(value))
    }
  }
  replaceGlobal(t, 'WebSocket', Socket)
  replaceGlobal(t, 'location', { protocol: 'https:', host: 'fixture.invalid' })
  replaceGlobal(t, 'window', window)
  replaceGlobal(t, 'document', document)
  const feed = subscribeEvents(
    '/api/v2/events',
    [],
    (value) => ({ east: { epoch: 'original', revision: value.revision } }),
    (event) => {
      events.push(event.kind)
      if (event.kind === 'disconnected') issues.push(event.issue)
    },
  )
  t.after(() => feed.close())
  const selected = { target: 'east', threadId: 'same', epoch: 'original' }
  feed.selectTranscript(selected, true)
  const first = sockets[0]
  first.open()
  const subscribe = { type: 'transcript.subscribe', subscription: 1, scope: selected, activity: true }
  assert.deepEqual(first.sent, [subscribe])
  first.onclose({ code: 1006, reason: 'service.updating' })
  window.dispatchEvent(new Event('online'))
  assert.equal(sockets.length, 1)
  document.visibilityState = 'visible'
  document.dispatchEvent(new Event('visibilitychange'))
  window.dispatchEvent(new Event('online'))
  assert.equal(sockets.length, 2)
  const second = sockets[1]
  second.open({ revision: 1, schemaVersion: 2, transcriptRecoveryV1: true })
  const visible = { type: 'workbench.visibility', visible: true }
  assert.deepEqual(second.sent, [visible, { ...subscribe, transcriptRecoveryV1: true }])
  first.onmessage({ data: '{"revision":2}' })
  first.onmessage({ data: '{"type":"service.updating","schemaVersion":2}' })
  first.onclose({ code: 1006 })
  assert.deepEqual(events, ['versions', 'disconnected', 'versions'])
  window.dispatchEvent(new Event('pageshow'))
  assert.equal(second.sent.length, 2)
  document.visibilityState = 'hidden'
  document.dispatchEvent(new Event('visibilitychange'))
  assert.deepEqual(second.sent.at(-1), { type: 'workbench.visibility', visible: false })
  document.visibilityState = 'visible'
  window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }))
  assert.equal(second.sent.at(-1).type, 'workbench.ping')
  second.onclose({ code: 1012, reason: 'untrusted description' })
  assert.deepEqual(issues, ['network', 'restart'])
  assert.equal(sockets.length, 3)
  const third = sockets[2]
  third.open()
  assert.deepEqual(third.sent, [visible, subscribe])
  third.onmessage({ data: '{"type":"service.updating","schemaVersion":2}' })
  third.onclose({ code: 1006 })
  assert.deepEqual(issues, ['network', 'restart', 'update'])
  feed.close()
  second.onclose({ code: 1006 })
  document.dispatchEvent(new Event('visibilitychange'))
  window.dispatchEvent(new Event('online'))
  assert.equal(sockets.length, 3)
  assert.deepEqual(events, [
    'versions',
    'disconnected',
    'versions',
    'probing',
    'disconnected',
    'versions',
    'disconnected',
  ])
})

test('only a structured refusal before dispatch can release a write', () => {
  for (const status of [0, 400, 401, 403, 404, 409, 422, 429, 503]) {
    const error = (code, phase, next) =>
      new ApiError('合成消息', status, undefined, false, code, undefined, phase, next)
    assert.equal(definitelyNotSent(error('INVALID_REQUEST')), false)
    assert.equal(definitelyNotSent(error('INVALID_REQUEST', 'before_dispatch')), false)
    assert.equal(definitelyNotSent(error('INVALID_REQUEST', 'unverified', 'reconcile')), false)
    assert.equal(definitelyNotSent(error('OPERATION_ID_CONFLICT', 'before_dispatch', 'correct')), false)
    assert.equal(definitelyNotSent(error('INVALID_REQUEST', 'before_dispatch', 'correct')), true)
  }
})

test('a copied tab cannot reuse another identity, device or workspace journal', (t) => {
  const values = new Map()
  replaceGlobal(t, 'sessionStorage', {
    getItem: (key) => values.get(key),
    setItem: (key, value) => values.set(key, value),
  })
  const identity = { principalId: 'u', workspaceId: 'w', deviceId: 'd', generation: 1 }
  const entry = {
    target: 'west',
    threadId: 'shared',
    epoch: 'epoch',
    id: crypto.randomUUID(),
    action: 'interaction',
  }
  const operations = useOperationJournal(identity, 'command')
  operations.remember([{ ...entry, text: '合成正文', answer: '合成答复', directoryToken: '合成目录' }])
  assert.deepEqual(JSON.parse([...values.values()][0]), [entry])
  for (const field of ['principalId', 'workspaceId', 'deviceId']) {
    const other = useOperationJournal({ ...identity, [field]: 'different' }, 'command')
    assert.deepEqual(other.pendingFor(entry), [])
  }
  const restored = useOperationJournal({ ...identity, generation: 2 }, 'command')
  const id = entry.id.replaceAll('-', '').toUpperCase()
  assert.equal(sameOperationId(id, entry.id), true)
  assert.equal(sameOperationId(id + '-', entry.id), false)
  assert.equal(restored.record(entry, { id, action: 'message', state: 'confirmed' }), false)
  assert.equal(restored.record(entry, { id, action: '', state: 'rejected' }), false)
  assert.equal(restored.pendingFor(entry).length, 1)
  restored.record(entry, { id, state: 'unknown', reviewed: true })
  restored.record(entry, { id, state: 'submitting' })
  assert.equal(restored.recordedFor(entry)[0].state, 'unknown')
  assert.equal(restored.recordedFor(entry)[0].reviewed, true)
  assert.equal(restored.pendingFor(entry).length, 0)
  restored.record(entry, { id, state: 'confirmed' })
  restored.record(entry, { id, state: 'unknown' })
  assert.equal(restored.recordedFor(entry)[0].state, 'confirmed')
})

test('a redacted review requires a unique pending target, action and operation in the device journal', (t) => {
  const values = new Map()
  replaceGlobal(t, 'sessionStorage', {
    getItem: (key) => values.get(key),
    setItem: (key, value) => values.set(key, value),
  })
  const identity = { principalId: 'u', workspaceId: 'w', deviceId: 'd', generation: 1 }
  for (const [kind, action] of [
    ['command', 'message'],
    ['command', 'interaction'],
    ['lifecycle', 'archive'],
  ]) {
    const journal = useOperationJournal(identity, kind)
    const entry = { target: 'east', threadId: 'shared', epoch: 'old', id: crypto.randomUUID(), action }
    const other = { ...entry, target: 'west' }
    journal.remember([entry, other])
    const item = { ...entry, threadId: null, state: 'unknown', reviewed: false }
    const result = {
      id: entry.id.replaceAll('-', '').toUpperCase(),
      action,
      state: 'unknown',
      reviewed: true,
    }
    const pending = journal.pending.value
    const match = (row, response = result, entries = pending) =>
      restrictedReviewOrigin(row, response, entries)
    for (const change of [
      { id: crypto.randomUUID() },
      { action: 'interrupt' },
      { action: undefined },
      { reviewed: false },
      { state: 'confirmed' },
      { state: 'rejected' },
    ])
      assert.equal(match(item, { ...result, ...change }), undefined)
    assert.equal(match({ ...item, target: 'missing' }), undefined)
    assert.equal(match({ ...item, threadId: 'shared' }), undefined)
    assert.equal(match({ ...item, action: 'interrupt' }, { ...result, action: 'interrupt' }), undefined)
    assert.equal(match(item, result, [{ ...entry, action: undefined }]), undefined)
    assert.equal(match(item, result, [...pending, { ...entry, threadId: 'other' }]), undefined)
    const otherDevice = useOperationJournal({ ...identity, deviceId: 'another' }, kind)
    assert.equal(match(item, result, otherDevice.pending.value), undefined)
    const origin = match(item)
    assert.deepEqual(origin, { target: 'east', threadId: 'shared' })
    assert.equal(journal.record(origin, result), true)
    assert.equal(item.threadId, null)
    assert.equal(journal.recordedFor(origin)[0].state, 'unknown')
    assert.equal(journal.recordedFor(origin)[0].reviewed, true)
    assert.equal(journal.pendingFor(origin).length, 0)
    assert.equal(journal.pendingFor(other).length, 1)
    journal.discard(other, other.id)
  }
})

test('exact batch reads reject reordered members, wrong scopes and unverifiable outcomes', async (t) => {
  const batch = {
    target: 'west',
    epoch: 'original',
    action: 'archive',
    batchId: crypto.randomUUID(),
    items: ['first', 'second'].map((threadId) => ({ threadId, operationId: crypto.randomUUID() })),
  }
  const items = batch.items.map((item) => ({ ...item, state: 'pending', reviewed: false }))
  const result = { ...batch, targetId: batch.target, items }
  const requests = []
  let override = {}
  replaceGlobal(t, 'window', { setTimeout })
  replaceGlobal(t, 'fetch', async (url, init) => {
    requests.push({ url, method: init.method })
    return Response.json({ ...result, ...override })
  })
  bindSessionDevice('fixture')
  t.after(() => bindSessionDevice(null))
  const adapter = new ApiV2Adapter()
  const read = () => adapter.readLifecycleBatch(batch, AbortSignal.timeout(3000))
  for (override of [
    { targetId: 'other' },
    { epoch: 'other' },
    { action: 'delete' },
    { batchId: crypto.randomUUID() },
    { items: null },
    { items: [null, items[1]] },
    { items: [{ ...items[0], operationId: undefined }, items[1]] },
    { items: [{ ...items[0], reviewed: null }, items[1]] },
    { items: [...items].reverse() },
    { items: items.slice(1) },
    { items: [{ ...items[0], state: 'unsupported', reviewed: true }, items[1]] },
    { items: [{ ...items[0], operationId: crypto.randomUUID() }, items[1]] },
  ])
    await assert.rejects(read)
  override = {}
  assert.equal((await read())[0].state, 'pending')
  assert.equal(requests.length, 13)
  assert.ok(requests.every((r) => r.method === 'GET' && r.url.endsWith('/batches/' + batch.batchId)))
})

test('receipt checks are serial, visibility-aware, bounded and honor Retry-After', async (t) => {
  const timers = []
  const document = Object.assign(new EventTarget(), { visibilityState: 'hidden' })
  replaceGlobal(t, 'document', document)
  replaceGlobal(t, 'window', { setTimeout: (run, delay) => timers.push({ run, delay }) })
  let checks
  await renderToString(
    createSSRApp({
      setup() {
        checks = useReceiptChecks()
        return () => null
      },
    }),
  )
  const unavailable = (status, retry) =>
    new ApiError('合成响应', status, undefined, false, undefined, undefined, undefined, undefined, retry)
  let count = 0
  const read = async () => {
    count++
    if (count === 2) throw unavailable(429, 12000)
  }
  checks.start('one', () => true, read)
  checks.start('one', () => true, read)
  assert.equal(timers.length, 1)
  assert.equal(timers[0].delay, 1000)
  await timers.shift().run()
  assert.equal(count, 0)
  document.visibilityState = 'visible'
  document.dispatchEvent(new Event('visibilitychange'))
  await Promise.resolve()
  for (const delay of [3000, 12000, 20000]) {
    assert.equal(timers[0].delay, delay)
    await timers.shift().run()
  }
  for (const status of [401, 403, 429]) checks.start('stop' + status, () => true, read, unavailable(status))
  assert.equal(count, 4)
  assert.equal(timers.length, 0)
  checks.start('revoked', () => false, read)
  await timers.shift().run()
  assert.equal(count, 4)
  assert.equal(timers.length, 0)
})

test('message, prompt and goal Unicode boundaries follow the server validators', () => {
  assert.equal(composerText('\u0085\u3000\r\n').valid, false)
  assert.equal(composerText('\ufeff').length, 1)
  assert.equal(composerText('\u001c').length, 1)
  assert.equal(composerText('\u001c', 'prompt').length, 0)
  assert.equal(composerText('😀'.repeat(64000)).valid, true)
  assert.equal(composerText('e\u0301'.repeat(32001)).excess, 2)
  assert.equal(composerText('  ' + '😀'.repeat(2001) + '  ', 'prompt').excess, 1)
  assert.equal(composerText('\u0085' + '😀'.repeat(4000) + '\u3000', 'goal').valid, true)
  assert.equal(composerText('字'.repeat(3999) + '👍🏽', 'goal').excess, 1)
  assert.equal(composerText('\u0085\n\u3000', 'goal').valid, false)
})

test('only confirmed long goals on supported targets use an attachment', () => {
  const direct = '😀'.repeat(4000)
  const long = direct + '末'
  const maximum = '👍🏽'.repeat(15000)
  assert.deepEqual(goalFields(' \u0085' + direct + '\u3000', true), { objective: direct })
  assert.deepEqual(goalFields(long, true), { objective: long, useAttachment: true })
  assert.deepEqual(goalFields(maximum, true), { objective: maximum, useAttachment: true })
  assert.equal(goalContent(maximum + '末', true).excess, 1)
  assert.throws(() => goalFields(maximum + '末', true), /30000/)
  assert.throws(() => goalFields('\n\u3000', true), /非空/)
  for (const unsupported of [undefined, false, 'true']) {
    assert.equal(goalContent(long, unsupported).useAttachment, false)
    assert.throws(() => goalFields(long, unsupported), /4000/)
  }
})

test('W10-153: recheck each selected member, write readiness and authority after batch preflight', async () => {
  const rows = ['one', 'two'].map((threadId) => ({ target: 'east', epoch: 'first', threadId }))
  const reads = []
  const writes = []
  let invalid, pending, store
  const adapter = {
    lifecycleBatchLimit: 20,
    readLifecyclePermissions(scope) {
      reads.push(scope)
      return pending.promise
    },
    async submitLifecycleBatch(batch) {
      writes.push(batch.items.map((item) => item.threadId))
      return batch.items.map(({ operationId: id, threadId }) => ({ id, threadId, state: 'confirmed' }))
    },
  }
  await renderToString(
    createSSRApp({
      setup() {
        store = useLifecycle(
          adapter,
          { principalId: 'owner', workspaceId: 'workspace', deviceId: 'device' },
          () => invalid !== 'identity',
          () => true,
          () => true,
          () => {},
          () => rows[0],
        )
        return () => null
      },
    }),
  )
  for (const change of ['permission', 'selection', 'identity', 'two', 'none']) {
    pending = Promise.withResolvers()
    invalid = null
    const before = reads.length
    const result = store.submitBatch(
      rows,
      'archive',
      false,
      () => invalid !== 'selection',
      (row) => row.threadId !== invalid,
    )
    assert.equal(reads.length, before + 1)
    assert.equal(store.busy.value, true)
    assert.deepEqual(writes, [])
    invalid = change
    pending.resolve({ manage: change !== 'permission' })
    if (change === 'none') {
      assert.deepEqual(
        (await result).map((item) => item.state),
        ['confirmed', 'confirmed'],
      )
      assert.deepEqual(writes, [['one', 'two']])
    } else {
      await assert.rejects(result, { message: '权限、会话或连接已变化。' })
      assert.equal(store.batches.value.size, 0)
      assert.deepEqual(writes, [])
    }
    assert.equal(store.busy.value, false)
    assert.equal(store.pendingOperations.value.length, 0)
  }
})

test('after reconnection only a manual verified read may recover an old batch', async (t) => {
  const scope = { target: 'west', epoch: 'new' }
  const entry = {
    target: 'west',
    epoch: 'original',
    threadId: 'same',
    action: 'archive',
    id: crypto.randomUUID(),
    batchId: crypto.randomUUID(),
  }
  replaceGlobal(t, 'sessionStorage', { getItem: () => JSON.stringify([entry]), setItem: () => {} })
  const calls = []
  let allow = false
  const adapter = {
    async readLifecyclePermissions(current) {
      calls.push(['verify', current.epoch])
      return { manage: allow }
    },
    async readLifecycleBatch(batch) {
      calls.push(['read', batch.batchId, batch.epoch])
      return [{ ...entry, state: 'skipped' }]
    },
  }
  let lifecycle
  await renderToString(
    createSSRApp({
      setup() {
        lifecycle = useLifecycle(
          adapter,
          {},
          () => true,
          () => true,
          (s) => s.epoch === scope.epoch,
          () => {},
          () => scope,
        )
        return () => null
      },
    }),
  )
  assert.deepEqual(calls, [])
  const [key] = lifecycle.batches.value.keys()
  await lifecycle.checkBatch(key)
  assert.equal(lifecycle.pendingFor(entry).length, 1)
  allow = true
  await lifecycle.checkBatch(key)
  assert.deepEqual(calls, [
    ['verify', 'new'],
    ['verify', 'new'],
    ['read', entry.batchId, 'original'],
  ])
  assert.equal(lifecycle.pendingFor(entry).length, 0)
})

test('receipt reconciliation stops if a response outlives the identity or target grant', async () => {
  const { useOperationHistory } = await vite.ssrLoadModule('/src/features/operations/operationHistory.ts')
  for (const action of ['load', 'review']) {
    for (const invalidated of ['identity', 'target']) {
      let identity = true
      let granted = true
      const applied = []
      const response = Promise.withResolvers()
      const entry = {
        id: crypto.randomUUID(),
        target: 'east',
        threadId: 'shared',
        action: 'message',
        state: 'unknown',
        reviewed: false,
      }
      const journal = {
        operationHistory: () => [],
        pendingOperations: { value: [entry] },
        reviewKnown: () => applied.push('receipt'),
      }
      const { loadOperationHistory, reviewHistoryOperation } = useOperationHistory({
        adapter: { readOperationHistory: () => response.promise, reviewOperation: () => response.promise },
        commands: { ...journal, records: { value: [] }, refresh: () => applied.push('refresh') },
        lifecycle: journal,
        selected: { value: null },
        authorizedOperationTarget: (target) => target === 'east' && granted,
        identityCurrent: () => identity,
        writeReady: () => identity,
        schedule: () => applied.push('schedule'),
      })
      const signal = new AbortController().signal
      const pending =
        action === 'load'
          ? loadOperationHistory('east', { operationId: entry.id }, signal)
          : reviewHistoryOperation(entry, signal)
      if (invalidated === 'identity') identity = false
      else granted = false
      const result = { ...entry, reviewed: true }
      response.resolve(action === 'load' ? { items: [result], nextCursor: null } : result)
      await assert.rejects(pending, /连接或登录身份已变化/)
      assert.deepEqual(applied, [])
    }
  }
})

test('lifecycle: stale permission or operation reads cannot start another request', async (t) => {
  const scope = { target: 'east', epoch: 'first', threadId: 'same' }
  const entry = { target: scope.target, threadId: scope.threadId, action: 'resume', id: crypto.randomUUID() }
  replaceGlobal(t, 'sessionStorage', { getItem: () => JSON.stringify([entry]), setItem: () => {} })
  for (const expired of ['identity', 'target'])
    for (const step of ['permission', 'list']) {
      const calls = []
      let valid = true
      const response = (name, value) => {
        calls.push(name)
        if (step === name) valid = false
        return Promise.resolve(value)
      }
      let lifecycle
      await renderToString(
        createSSRApp({
          setup() {
            lifecycle = useLifecycle(
              {
                readLifecyclePermissions: () => response('permission', { manage: true }),
                readLifecycleOperations: () => response('list', []),
                readLifecycleOperation: () => response('record', { ...entry, state: 'confirmed' }),
                submitLifecycle: () => response('write', { ...entry, state: 'confirmed' }),
              },
              {},
              () => true,
              () => expired !== 'identity' || valid,
              () => expired !== 'target' || valid,
              () => {},
              () => scope,
            )
            return () => null
          },
        }),
      )
      const current = () => expired !== 'target' || valid
      const result =
        step === 'permission'
          ? lifecycle.submit({ kind: 'resume', scope }, current)
          : lifecycle.inspect(scope, current)
      await assert.rejects(result, /登录身份已变化/)
      assert.deepEqual(calls, [step], expired + ' during ' + step)
      assert.equal(lifecycle.pendingFor(scope).length, 1)
      assert.equal(lifecycle.busy.value, false)
    }
})

test('W21-081,083,085,088–089: discard empty locators and retire duplicate spellings of the same command once', (t) => {
  const id = crypto.randomUUID()
  const compact = id.toUpperCase().replaceAll('-', '')
  const entry = { target: 'east', threadId: 'shared', id, action: 'message', epoch: 'current' }
  const saved = JSON.stringify([
    { ...entry, id: '' },
    { ...entry, threadId: '' },
    { ...entry, target: '  ' },
    { ...entry, body: 'unsaved content' },
    { ...entry, id: compact },
    { ...entry, id: compact, target: 'west' },
  ])
  const data = []
  replaceGlobal(t, 'sessionStorage', {
    getItem: () => saved,
    setItem: (_, value) => data.push(JSON.parse(value)),
  })
  const journal = useOperationJournal(
    { principalId: 'fixture', workspaceId: 'test', deviceId: 'device' },
    'command',
  )
  assert.deepEqual(journal.pending.value, [entry, { ...entry, id: compact, target: 'west' }])
  assert.equal(journal.record(entry, { id: compact, state: 'confirmed', action: 'message' }), true)
  assert.deepEqual(journal.pendingFor(entry), [])
  assert.deepEqual(data, [[{ ...entry, id: compact, target: 'west' }]])
})

test('W21-060,068,075: losing a target during the exact receipt read prevents the review POST', async (t) => {
  const { useOperationHistory } = await vite.ssrLoadModule('/src/features/operations/operationHistory.ts')
  const { bindMutationReadiness } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
  let granted = true
  const methods = []
  const op = {
    target: 'east',
    threadId: 'shared',
    id: crypto.randomUUID(),
    action: 'message',
    state: 'unknown',
    reviewed: false,
  }
  replaceGlobal(t, 'window', { setTimeout })
  replaceGlobal(t, 'fetch', async (url, init) => {
    methods.push(init.method)
    granted = false
    return Response.json({ ...op, targetId: op.target, operationId: op.id, reviewed: init.method === 'POST' })
  })
  bindSessionDevice('fixture')
  bindMutationReadiness(() => true)
  t.after(() => {
    bindMutationReadiness(null)
    bindSessionDevice(null)
  })
  const { reviewHistoryOperation } = useOperationHistory({
    adapter: new ApiV2Adapter(),
    commands: { reviewKnown: assert.fail, refresh: assert.fail },
    lifecycle: { reviewKnown: assert.fail },
    selected: { value: null },
    authorizedOperationTarget: () => granted,
    identityCurrent: () => true,
    writeReady: () => true,
    schedule: assert.fail,
  })
  await assert.rejects(reviewHistoryOperation(op, AbortSignal.timeout(5000)), /连接或登录身份已变化/)
  assert.deepEqual(methods, ['GET'])
})

test('W21-101: HTTP, command and recovery consumers share a single operative rejection classifier', async () => {
  const failure = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
  const reply = await vite.ssrLoadModule('/src/adapters/http/reply.ts')
  for (const api of [failure, reply]) {
    assert.equal(api.ApiError, ApiError)
    assert.equal(api.definitelyNotSent, definitelyNotSent)
    assert.equal(api.definitelyNotSent(reply.beforeDispatch('declined')), true)
    assert.equal(api.definitelyNotSent(reply.unverified('unconfirmed', 409)), false)
  }
})

// Only tab locators survive reload. Timer execution is explicit so a job that
// was skipped or cancelled by a namesake in another target cannot pass.
async function restoredReceipts(t, kind, entries, adapter) {
  const { useCommandReceipts } = await vite.ssrLoadModule('/src/application/commands/useCommandReceipts.ts')
  const timers = new Map()
  const originalClear = globalThis.clearTimeout
  let saved = JSON.stringify(entries)
  replaceGlobal(t, 'document', Object.assign(new EventTarget(), { visibilityState: 'visible' }))
  replaceGlobal(t, 'window', {
    setTimeout(run, delay) {
      const id = Symbol()
      timers.set(id, { run, delay })
      return id
    },
  })
  replaceGlobal(t, 'clearTimeout', (id) => {
    if (!timers.delete(id) && typeof id !== 'symbol') originalClear(id)
  })
  replaceGlobal(t, 'sessionStorage', {
    getItem: () => saved,
    setItem: (_key, value) => {
      saved = value
    },
  })
  const identity = { workspaceId: 'w', principalId: 'u', deviceId: 'tab', generation: 1 }
  let store
  const yes = () => true
  const ignore = () => {}
  await renderToString(
    createSSRApp({
      setup() {
        store =
          kind === 'command'
            ? useCommandReceipts(
                adapter,
                identity,
                { value: null },
                { value: null },
                yes,
                yes,
                ignore,
                ignore,
              )
            : useLifecycle(adapter, identity, yes, yes, yes, ignore, ignore)
        return () => null
      },
    }),
  )
  return {
    store,
    saved: () => JSON.parse(saved),
    async firstChecks() {
      for (const [key, { run, delay }] of [...timers]) {
        if (!timers.delete(key)) continue
        assert.equal(delay, 1000)
        await run()
      }
      assert.equal(timers.size, 0)
    },
  }
}

for (const kind of ['command', 'lifecycle']) {
  for (const settle of [false, true]) {
    test(`W21-081/082/088/089: ${kind} namesakes keep isolated ${settle ? 'cancellation' : 'reads'}`, async (t) => {
      const id = crypto.randomUUID()
      const alias = id.toUpperCase().replaceAll('-', '')
      const entries = ['east', 'west'].map((target, i) => ({
        target,
        epoch: 'epoch',
        threadId: 'same',
        id: i ? alias : id,
        action: kind === 'command' ? 'send' : 'archive',
      }))
      const reads = []
      async function read(scope, id) {
        reads.push([scope.target, scope.threadId, id])
        return { id, state: 'confirmed' }
      }
      const ctx = await restoredReceipts(t, kind, entries, {
        readCommand: read,
        readLifecycleOperation: read,
      })
      if (settle) ctx.store.reviewKnown(entries[0], { id: alias, state: 'confirmed' })
      await ctx.firstChecks()
      assert.deepEqual(
        reads,
        entries.slice(settle ? 1 : 0).map((e) => [e.target, e.threadId, e.id]),
      )
      assert.deepEqual(ctx.saved(), [])
    })
  }
}

test('W10-163/166 and W21-090/091: restored batches keep separate manifests, manual checks and timers', async (t) => {
  const batchId = crypto.randomUUID()
  const entries = [
    ['east', 'old', 'first'],
    ['west', 'old', 'first'],
    ['east', 'old', 'next'],
    ['east', 'new', 'other'],
  ].map(([target, epoch, threadId]) => ({
    target,
    epoch,
    threadId,
    batchId,
    action: 'archive',
    id: crypto.randomUUID(),
  }))
  const reads = []
  const ctx = await restoredReceipts(t, 'lifecycle', entries, {
    async readLifecycleBatch(batch) {
      reads.push([
        batch.target,
        batch.epoch,
        batch.batchId,
        batch.items.map((i) => [i.threadId, i.operationId]),
      ])
      return batch.items.map(({ threadId, operationId: id }) => ({
        threadId,
        id,
        batchId,
        state: 'confirmed',
      }))
    },
  })
  const { store, saved } = ctx
  const expected = (indexes) => {
    const { target, epoch } = entries[indexes[0]]
    return [target, epoch, batchId, indexes.map((i) => [entries[i].threadId, entries[i].id])]
  }
  assert.equal(store.batches.value.size, 3)
  const { useSessionBatch } = await vite.ssrLoadModule('/src/features/lifecycle/useSessionBatch.ts')
  let view
  await renderToString(
    createSSRApp({
      setup() {
        view = useSessionBatch({
          refs: { value: [] },
          groups: { value: [] },
          archived: { value: false },
          lifecycle: store,
          prefs: {},
          lifecycleBatchLimit: () => 10,
          lifecycleScopeAvailable: () => true,
          resetOn: [],
          closeQuickActions: () => {},
        })
        view.batchMode.value = true
        view.batchAction.value = 'archive'
        view.batchOutcome.value = {
          scope: entries[1],
          items: [{ batchId, threadId: 'first', title: 'west only' }],
        }
        return () => null
      },
    }),
  )
  const panels = view.batchPanels.value
  assert.equal(new Set(panels.map((p) => p.key)).size, 3)
  assert.deepEqual(
    panels.map((p) => p.items[0].title),
    ['other', 'west only', 'first'],
  )
  const west = panels[1].key
  await store.checkBatch(west)
  assert.deepEqual(reads, [expected([1])])
  assert.deepEqual(saved(), [entries[0], entries[2], entries[3]])
  store.reviewKnown(entries[0], { id: entries[0].id, state: 'confirmed' })
  assert.deepEqual(saved(), [entries[0], entries[2], entries[3]])
  await ctx.firstChecks()
  assert.deepEqual(reads, [expected([1]), expected([0, 2]), expected([3])])
  assert.deepEqual(saved(), [])
})

test('W21-082: a single lifecycle read and a batch with the same ID both run', async (t) => {
  const id = crypto.randomUUID().replaceAll('-', '')
  const single = { target: 'east', epoch: 'old', threadId: 'first', action: 'archive', id }
  const member = { ...single, threadId: 'second', batchId: id, id: crypto.randomUUID() }
  const calls = []
  const ctx = await restoredReceipts(t, 'lifecycle', [single, member], {
    async readLifecycleOperation(scope, id) {
      calls.push(scope.threadId)
      return { id, state: 'confirmed' }
    },
    async readLifecycleBatch(batch) {
      calls.push(batch.items[0].threadId)
      return [{ ...member, state: 'confirmed' }]
    },
  })
  await ctx.firstChecks()
  assert.deepEqual(calls, ['first', 'second'])
  assert.deepEqual(ctx.saved(), [])
})
