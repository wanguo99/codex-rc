// A real module graph with synthetic, deferred ports. No network or storage.
import assert from 'node:assert/strict'
import test from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { createRenderer, ref as reactiveRef, watch } from 'vue'

const server = await createServer({
  configFile: false,
  plugins: [vue()],
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => server.close())
const { workspaceAccess } = await server.ssrLoadModule('/src/application/queries/workspaceAccess.ts')
const { sessionQueries } = await server.ssrLoadModule('/src/workspace/runtime/sessionQueries.ts')
const { workspaceRefresh } = await server.ssrLoadModule('/src/application/queries/workspaceRefresh.ts')
const { useSessionCatalog } = await server.ssrLoadModule('/src/features/catalog/sessionCatalogStore.ts')
const { scopeKey } = await server.ssrLoadModule('/src/domain/scope.ts')

const a = { target: 'a', epoch: 'e1', threadId: 'shared' }
const b = { ...a, target: 'b' }
const changed = { ...a, epoch: 'e2' }
const ref = (value) => ({ value })
const ok = new AbortController().signal

function account() {
  const state = { authenticated: true, ready: true, targets: new Set([a, b]) }
  const calls = [],
    seen = []
  const versions = ref(null)
  const port = {}
  for (const name of ['readPreferences', 'writePreferences', 'writeSessionOrder', 'readLimits'])
    port[name] = function (...args) {
      assert.equal(this, port)
      const gate = Promise.withResolvers()
      calls.push({ name, args, resolve: gate.resolve })
      return gate.promise
    }
  const access = workspaceAccess(port, {
    versions,
    currentRowScope: (scope) => state.targets.has(scope),
    identityCurrent: (signal) => state.authenticated && !signal?.aborted,
    writeReady: () => state.authenticated && state.ready,
    observeInputAccount: (scope, owner) => seen.push([scope, owner]),
  })
  return { ...access, state, calls, seen, versions }
}

test('an unverified identity blocks all preference, multi-target and quota calls before dispatch', async () => {
  const { preferences, state, calls, readLimits } = account()
  state.authenticated = false
  await assert.rejects(preferences.readPreferences(a, ok), /身份已变化/)
  await assert.rejects(preferences.writePreferences(a, {}), /身份或连接已变化/)
  await assert.rejects(preferences.writeSessionOrder(true, new Map([[a, {}]])), /身份或连接已变化/)
  await assert.rejects(readLimits(a, ok), /身份已变化/)
  assert.deepEqual(calls, [])
})

test('only a matching target, epoch and current projection may update the observed account', async () => {
  const { preferences, state, calls, seen, versions } = account()
  for (const [item, next, live] of [
    [a, null, true],
    [b, null, true],
    [changed, null, true],
    [a, { a: changed }, true],
    [a, { a: a }, false],
    [a, { a: a }, true],
  ]) {
    state.targets.add(a)
    versions.value = null
    const flight = preferences.readPreferences(a, ok)
    versions.value = next
    if (!live) state.targets.delete(a)
    const snapshot = { ...item, scope: 'fixture-' + calls.length }
    calls.at(-1).resolve(snapshot)
    assert.equal(await flight, snapshot)
  }
  assert.deepEqual(seen, [
    [a, 'fixture-1'],
    [a, 'fixture-6'],
  ])
})

test('cancelled preference and quota replies cannot populate the next identity', async () => {
  const { preferences, readLimits, calls, seen } = account()
  const ctrl = new AbortController()
  const old = preferences.readPreferences(a, ctrl.signal)
  const quota = readLimits(a, ctrl.signal)
  ctrl.abort()
  for (const call of calls) call.resolve({ ...a, scope: 'late' })
  await assert.rejects(old, /身份已变化/)
  await assert.rejects(quota, /身份或连接已变化/)
  assert.deepEqual(seen, [])
  assert.deepEqual(
    calls.map((c) => c.name),
    ['readPreferences', 'readLimits'],
  )
})

test('order writes require all target scopes and never retry after one disappears', async () => {
  const { preferences, state, calls } = account()
  const order = new Map([
    [a, { shared: 1 }],
    [b, { shared: 2 }],
  ])
  state.ready = false
  await assert.rejects(preferences.writeSessionOrder(true, order))
  state.ready = true
  state.targets.delete(b)
  await assert.rejects(preferences.writeSessionOrder(false, order))
  assert.equal(calls.length, 0)
  state.targets.add(b)
  const write = preferences.writeSessionOrder(false, order)
  state.targets.delete(a)
  calls[0].resolve([])
  await assert.rejects(write, /身份或连接已变化/)
  assert.deepEqual(
    calls.map(({ name, args }) => [name, ...args]),
    [['writeSessionOrder', false, order]],
  )
})

test('loss of the original identity rejects a late preference write even with a matching epoch', async () => {
  const { preferences, state, calls } = account()
  const first = preferences.writePreferences(a, {})
  calls.at(-1).resolve(a)
  assert.equal(await first, a)
  const next = preferences.writePreferences(a, {})
  state.authenticated = false
  calls.at(-1).resolve(a)
  await assert.rejects(next, /身份或连接已变化/)
  assert.equal(calls.length, 2)
})

function dialogs() {
  const calls = [],
    reader = {
      selected: ref(a),
      transcript: ref({ nextCursor: 'older' }),
      scopedRead(row, signal, read) {
        assert.equal(row, this.selected.value)
        assert.equal(signal, ok)
        return read(pageSignal)
      },
    }
  const pageSignal = new AbortController().signal
  const options = {
    reader,
    settingsRef: ref(a),
    managedRow: ref(a),
    archived: ref(false),
    terminal: ref(a),
    sameSelection: (row) => row === reader.selected.value,
    canDelete: () => true,
    lifecycleScopeAvailable: (row) => row === a,
    identityCurrent: (signal) => !signal.aborted,
  }
  const port = {}
  for (const kind of [
    'readModels',
    'readProfiles',
    'readTranscript',
    'readDeleteDiagnostics',
    'readResumeEndpoint',
  ])
    port[kind] = function (...args) {
      assert.equal(this, port)
      const next = Promise.withResolvers()
      calls.push({ kind, args, resolve: next.resolve })
      return next.promise
    }
  return { ...sessionQueries(port, options), options, pageSignal, calls }
}

test('model and profile reads borrow the selected reader signal and reject a switched dialog', async () => {
  const { readModels, readProfiles, options, calls, pageSignal } = dialogs()
  const model = readModels(ok)
  const profile = readProfiles(ok)
  for (const [i, kind] of ['readModels', 'readProfiles'].entries()) {
    const call = calls[i]
    assert.equal(call.kind, kind)
    assert.deepEqual(call.args, [a, pageSignal])
    call.resolve(kind)
  }
  assert.deepEqual(await Promise.all([model, profile]), ['readModels', 'readProfiles'])
  options.reader.selected.value = b
  assert.throws(() => readModels(ok), /会话已切换/)
  assert.throws(() => readProfiles(ok), /会话已切换/)
  assert.equal(calls.length, 2)
})

test('input history reads the original cursor and view without moving the reader', async () => {
  const { loadInputHistory, options, calls, pageSignal } = dialogs()
  const original = options.reader.transcript.value
  const flight = loadInputHistory(['newer'], ok)
  options.archived.value = true
  assert.deepEqual(calls[0].args, [a, { archived: false, cursor: 'older' }, pageSignal])
  calls[0].resolve({ turns: [{ items: [{ type: 'userMessage', text: 'older' }] }], nextCursor: 'older' })
  assert.deepEqual(await flight, ['newer', 'older'])
  assert.equal(options.reader.transcript.value, original)
  options.reader.selected.value = null
  assert.deepEqual(await loadInputHistory(['newer'], ok), ['newer'])
  assert.equal(calls.length, 1)
})

test('late deletion diagnostics cannot cross a target or epoch or survive a permission change', async () => {
  for (const invalidate of [
    (opts) => (opts.managedRow.value = b),
    (opts) => (opts.managedRow.value = changed),
    (opts) => (opts.canDelete = () => false),
    (opts) => (opts.lifecycleScopeAvailable = () => false),
    (opts) => (opts.identityCurrent = () => false),
  ]) {
    const { inspectDeletion, calls, options } = dialogs()
    const flight = inspectDeletion(ok)
    assert.deepEqual(calls[0].args, [a, false, ok])
    invalidate(options)
    calls[0].resolve({})
    await assert.rejects(flight, /会话或连接已变化/)
    await assert.rejects(inspectDeletion(ok))
    assert.equal(calls.length, 1)
  }
})

test('only the currently open terminal may request its endpoint and cancellation prevents a new read', async () => {
  const { readTerminalEndpoint, calls, options } = dialogs()
  const flight = readTerminalEndpoint(ok)
  assert.deepEqual(calls[0].args, [a, ok])
  calls[0].resolve({ kind: 'synthetic' })
  assert.deepEqual(await flight, { kind: 'synthetic' })
  await assert.rejects(readTerminalEndpoint(AbortSignal.abort()))
  options.terminal.value = null
  await assert.rejects(readTerminalEndpoint(ok))
  assert.equal(calls.length, 1)
})

function refreshFixture() {
  const output = []
  const rows = useSessionCatalog((name) => name)
  const mark =
    (name) =>
    (...args) =>
      output.push([name, ...args])
  const saved = ref(a)
  const identity = ref(true)
  const version = ref(null)
  const allowed = new Set(['a', 'b'])
  const manageable = new Set(['a', 'b', 'offline'])
  const pending = ref([a, b, { target: 'retired', epoch: 'old' }])
  const access = {
    allowed,
    manageable,
    missed: false,
    scopeValid: (scope) =>
      allowed.has(scope.target) && (!version.value || version.value[scope.target]?.epoch === scope.epoch),
    authorizedVersions: (scopes) => Object.fromEntries(scopes.map((s) => [s.target, s])),
  }
  const depths = new Map([[scopeKey(a), 1]])
  const result = { completedDepths: depths, pageFailures: [] }
  const page = (scope) => ({ ...scope, rows: [], loadedIds: [], loadedComplete: true, nextCursor: null })
  rows.replaceCatalog('retired', { kind: 'loading', target: 'retired' })
  rows.replaceCatalog('a', { kind: 'ready', page: page(a) })
  const env = {
    versions: version,
    environments: ref([{ target: 'a' }, { target: 'b' }]),
    async refresh(signal, current) {
      assert.ok(current())
      mark('environment')(signal)
      return access
    },
  }
  const reader = {
    selected: ref(a),
    reset: mark('reset'),
    revoke(scope) {
      mark('revoke')(scope)
      this.selected.value = null
    },
  }
  const options = {
    projection: rows,
    reader,
    pending,
    environment: env,
    recovery: { confirmReadConnection: mark('verified') },
    notifications: { target: 'b', prune: mark('notices') },
    prefs: { prune: mark('preferences') },
    usage: { prune: mark('usage') },
    drafts: { prune: mark('drafts') },
    error: ref('old'),
    catalogQuery: ref({ search: '', archived: false }),
    targetFilter: ref('retired'),
    async readCatalog(value, priority, signal, current) {
      assert.equal(value, access)
      assert.ok(current())
      mark('catalog')(priority, signal)
      return result
    },
    commitDepths: mark('depths'),
    identityCurrent: () => identity.value,
    pendingSession: () => saved.value,
    dismissOpenSession() {
      saved.value = null
    },
    retainOutgoing: (keep) => mark('outgoing')([a, b, changed].filter(keep)),
    resetForReconnect: mark('reconnect'),
    schedule: mark('schedule'),
    pruneSelection: mark('selection'),
  }
  const events = (kind) => output.filter((entry) => entry[0] === kind)
  return {
    output,
    events,
    env,
    options,
    saved,
    rows,
    allowed,
    manageable,
    access,
    result,
    identity,
    version,
    page,
    run: workspaceRefresh(options),
  }
}

test('authorized environment refresh retains only online targets and publishes missing targets as loading', async () => {
  const f = refreshFixture()
  f.access.missed = true
  assert.equal(await f.run(ok), true)
  const { options, events, rows } = f
  assert.deepEqual(
    rows.catalog.value.map((r) => r.kind),
    ['ready', 'loading'],
  )
  assert.equal(rows.catalog.value[1].target, 'b')
  assert.deepEqual(options.pending.value, [a, b])
  assert.equal(options.targetFilter.value, '')
  assert.equal(options.error.value, '')
  assert.deepEqual(
    f.output.map((e) => e[0]),
    [
      'environment',
      'schedule',
      'drafts',
      'verified',
      'catalog',
      'preferences',
      'usage',
      'outgoing',
      'drafts',
      'selection',
      'depths',
      'notices',
    ],
  )
  assert.equal(events('catalog')[0][1], 'a')
  assert.deepEqual(events('depths')[0].slice(1), [f.result.completedDepths, new Set([scopeKey(a)])])
  assert.deepEqual(events('outgoing')[0][1], [a, b])
})

test('an inaccessible saved locator is dropped before notification priority and partial failures stay visible', async () => {
  const f = refreshFixture()
  f.saved.value = { target: 'retired' }
  f.result.pageFailures.push('a', 'b')
  assert.equal(await f.run(ok), false)
  assert.equal(f.saved.value, null)
  assert.equal(f.events('catalog')[0][1], 'b')
  assert.equal(f.options.error.value, 'a · b')
  f.options.notifications.target = undefined
  await f.run(ok)
  assert.equal(f.events('catalog')[1][1], 'a')
})

for (const [reason, change] of [
  ['signal', (_f, c) => c.abort()],
  ['identity', (f) => (f.identity.value = false)],
  ['search', (f) => (f.options.catalogQuery.value = { search: 'different', archived: false })],
  ['archive', (f) => (f.options.catalogQuery.value = { search: '', archived: true })],
]) {
  test('a late environment list after ' + reason + ' invalidation cannot prune or publish', async () => {
    const f = refreshFixture()
    const gate = Promise.withResolvers()
    const ctrl = new AbortController()
    f.env.refresh = () => gate.promise
    const flight = f.run(ctrl.signal)
    change(f, ctrl)
    gate.resolve(f.access)
    assert.equal(await flight, undefined)
    assert.deepEqual(f.output, [])
    assert.equal(f.options.pending.value.length, 3)
    assert.equal(f.options.targetFilter.value, 'retired')
  })
  test('a late catalog after ' + reason + ' invalidation cannot commit cache or depth changes', async () => {
    const f = refreshFixture()
    const gate = Promise.withResolvers()
    const ctrl = new AbortController()
    const started = Promise.withResolvers()
    f.options.readCatalog = (access, priority, signal, current) => {
      started.resolve(current)
      return gate.promise
    }
    const flight = f.run(ctrl.signal)
    const current = await started.promise
    assert.equal(current(), true)
    change(f, ctrl)
    assert.equal(current(), false)
    gate.resolve(f.result)
    assert.equal(await flight, undefined)
    assert.deepEqual(
      f.output.map((e) => e[0]),
      ['environment', 'drafts', 'verified'],
    )
    assert.equal(f.options.error.value, 'old')
  })
}

test('a removed membership revokes the selected row before loading peers without saving or reconnecting', async () => {
  const f = refreshFixture()
  f.allowed.delete('a')
  f.manageable.delete('a')
  assert.equal(await f.run(ok), true)
  assert.deepEqual(f.events('revoke'), [['revoke', a]])
  assert.ok(f.output.indexOf(f.events('revoke')[0]) < f.output.indexOf(f.events('catalog')[0]))
  assert.deepEqual(f.events('reset'), [])
  assert.deepEqual(f.events('reconnect'), [])
  assert.equal(f.saved.value, null)
  assert.deepEqual(f.options.pending.value, [b])
})

test('a manageable offline target keeps the locator for a verified reconnection', async () => {
  const f = refreshFixture()
  f.allowed.delete('a')
  assert.equal(await f.run(ok), true)
  assert.deepEqual(f.events('revoke'), [])
  assert.equal(f.events('reconnect').length, 1)
  assert.deepEqual(f.saved.value, a)
})

test('an epoch change on the same selected session resets its reader and retires only the old epoch', async () => {
  const f = refreshFixture()
  f.version.value = { a: changed, b }
  f.options.readCatalog = async () => {
    f.rows.replaceCatalog('a', { kind: 'ready', page: f.page(changed) })
    return f.result
  }
  assert.equal(await f.run(ok), true)
  assert.equal(f.events('reconnect').length, 1)
  assert.equal(f.events('reset').length, 1)
  assert.deepEqual(f.events('outgoing')[0][1], [b, changed])
  assert.deepEqual(f.events('usage')[0][1], [f.page(changed), b])
})

test('a target denied during refresh cannot reset a new selection with the same raw thread identifier', async () => {
  const f = refreshFixture()
  f.options.readCatalog = async () => {
    f.allowed.delete('a')
    f.options.reader.selected.value = b
    f.rows.replaceCatalog('a', { kind: 'unavailable', target: 'a' })
    return f.result
  }
  assert.equal(await f.run(ok), true)
  assert.deepEqual(f.events('reset'), [])
  assert.deepEqual(f.events('outgoing')[0][1], [b])
  assert.deepEqual(f.events('preferences')[0][1], [])
})

// The prompt library needs a real Vue scope and synchronous identity invalidation.
async function promptFixture(t) {
  const { usePromptLibrary } = await server.ssrLoadModule('/src/application/queries/promptLibrary.ts')
  const scope = reactiveRef('one')
  const events = new EventTarget()
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
  Object.defineProperty(globalThis, 'window', { configurable: true, value: events })
  const reads = [],
    writes = []
  let library
  function wait(items, data) {
    const gate = Promise.withResolvers()
    items.push({ ...gate, ...data })
    return gate.promise
  }
  const app = createRenderer({ insert() {}, remove() {}, createComment: () => ({}) }).createApp({
    setup() {
      library = usePromptLibrary(
        {
          read: (signal) => wait(reads, { signal }),
          save: (body) => wait(writes, { body }),
          restoredEvent: 'test-reconnect',
        },
        scope,
      )
      return () => null
    },
  })
  t.after(() => {
    app.unmount()
    if (previous) Object.defineProperty(globalThis, 'window', previous)
    else delete globalThis.window
  })
  app.mount({})
  await new Promise(setImmediate)
  reads[0].resolve({ revision: 2, items: ['a', 'b'] })
  await new Promise(setImmediate)
  return { library, scope, reads, writes, events }
}

for (const [name, reply] of [
  ['wrong order', { revision: 3, items: ['a', 'c', 'b'] }],
  ['missing item', { revision: 3, items: ['a', 'b'] }],
  ['stale', { revision: 2, items: ['a', 'b', 'c'] }],
  ['jump', { revision: 4, items: ['a', 'b', 'c'] }],
]) {
  test('W15-128/130/132 prompt save reads back an unexpected success once · ' + name, async (t) => {
    const { library, reads, writes } = await promptFixture(t)
    const pending = library.save(['a', 'b', 'c'])
    writes[0].resolve(reply)
    await new Promise(setImmediate)
    assert.equal(reads.length, 2)
    assert.equal(library.busy.value, true)
    assert.deepEqual(library.items.value, ['a', 'b'])
    reads[1].resolve({ revision: 4, items: ['b', 'a'] })
    assert.equal(await pending, false)
    assert.deepEqual(library.items.value, ['b', 'a'])
    assert.ok(library.error.value)
    assert.equal(writes.length, 1)
  })
}

test('W15-129/131 prompt verification owns the write lock until its caller settles', async (t) => {
  const { library, reads, writes, events } = await promptFixture(t)
  const pending = library.save(['a', 'b', 'c'])
  writes[0].reject(new Error('no receipt'))
  await new Promise(setImmediate)
  let competing
  const stop = watch(library.ready, (ready) => {
    if (ready) competing = library.save(['a', 'b', 'c', 'd'])
  })
  t.after(stop)
  events.dispatchEvent(new Event('test-reconnect'))
  assert.equal(reads.length, 2)
  reads[1].resolve({ revision: 3, items: ['a', 'b', 'c'] })
  assert.equal(await pending, true)
  assert.equal(writes.length, 1)
  assert.equal(await competing, false)
  assert.equal(library.busy.value, false)
  const same = library.save([...library.items.value])
  assert.equal(writes[1].body.revision, 3)
  writes[1].resolve(writes[1].body)
  assert.equal(await same, true)
  assert.equal(reads.length, 2)
})

test('W15-133/134 a pending prompt verification cannot unlock the replacement identity', async (t) => {
  const { library, reads, writes, scope } = await promptFixture(t)
  const old = library.save(['old'])
  writes[0].reject(new Error('lost'))
  await new Promise(setImmediate)
  scope.value = null
  scope.value = 'two'
  assert.ok(reads[1].signal.aborted)
  assert.deepEqual(library.items.value, [])
  await new Promise(setImmediate)
  reads[2].resolve({ revision: 0, items: [] })
  await new Promise(setImmediate)
  const latest = library.save(['new'])
  reads[1].resolve({ revision: 3, items: ['old'] })
  assert.equal(await old, false)
  assert.equal(library.busy.value, true)
  assert.deepEqual(writes[1].body, { revision: 0, items: ['new'] })
  writes[1].resolve({ revision: 1, items: ['new'] })
  assert.equal(await latest, true)
  assert.deepEqual(library.items.value, ['new'])
})
