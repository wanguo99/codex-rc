// Multiple authorized targets can expose the same native thread and request keys.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { effectScope, nextTick, ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useSessionInteractions } = await vite.ssrLoadModule(
  '/src/features/interactions/useSessionInteractions.ts',
)
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { ApiError, bindSessionDevice } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { readInteractionRequests } = await vite.ssrLoadModule('/src/adapters/v2/interactions.ts')

const { useWorkspaceInvalidation } = await vite.ssrLoadModule(
  '/src/workspace/runtime/workspaceInvalidation.ts',
)
const { useEnvironmentRuntime } = await vite.ssrLoadModule(
  '/src/application/runtime/useEnvironmentRuntime.ts',
)

const east = { target: 'east', epoch: 'a', threadId: 'same' }
const west = { target: 'west', epoch: 'b', threadId: 'same' }
const index = (scope, keys = ['one', 'two']) => ({
  target: scope.target,
  epoch: scope.epoch,
  complete: true,
  revision: 1,
  items: keys.length
    ? [{ threadId: scope.threadId, pendingKeys: keys, pendingCount: keys.length, title: scope.target }]
    : [],
})
const snapshot = (keys = ['one', 'two']) => ({
  attached: true,
  permitted: true,
  messagePermitted: true,
  pendingUncertain: false,
  operations: [],
  needsAttention: true,
  pending: keys.map((key) => ({
    key,
    method: 'agentMessage/asyncQuestion',
    contextVersion: 'b'.repeat(64),
    blocking: false,
    questions: [{ id: 'q', question: '输入' }],
    options: [],
  })),
})
function setup(t, overrides = {}) {
  const scope = effectScope()
  const calls = []
  const selected = ref(east)
  const appearance = ref({ autoInteractionPopup: false })
  const versions = ref({ east: { epoch: east.epoch, revision: 1 }, west: { epoch: west.epoch, revision: 1 } })
  const pending = ref([index(east), index(west)])
  const visibleRows = ref([east])
  const store = scope.run(() =>
    useSessionInteractions({
      pending,
      visibleRows,
      selected,
      versions,
      appearance,
      archived: ref(false),
      canNotify: () => true,
      environments: ref([east, west].map((scope) => ({ ...scope, connection: 'online', manageable: true }))),
      environmentLoaded: ref(true),
      label: (target) => target,
      commands: {
        inspectInteractions: async () => false,
        respond: async () => assert.fail('unexpected write'),
      },
      readPendingIndex: async (scope) => index(scope),
      readInteractions: async () => snapshot(),
      identityCurrent: (signal) => !signal?.aborted,
      isActive: () => true,
      writeReady: () => true,
      openSession: (item) => calls.push(item.target),
      schedule: () => calls.push('refresh'),
      expire: () => assert.fail('unexpected expiry'),
      denyTarget: () => assert.fail('unexpected denial'),
      ...overrides,
    }),
  )
  const read = (target) => store.readInteraction(target, new AbortController().signal, () => true)
  t.after(() => {
    store.cancelPendingReads()
    scope.stop()
  })
  return { store, read, pending, selected, appearance, visibleRows, versions, calls }
}

test('W18-660–665 badge eligibility follows a complete current index independent of unread state', async (t) => {
  const { store, pending, versions, visibleRows, selected } = setup(t)
  const row = { ...east, thread: { needsAttention: false, pendingKeys: [] }, unread: true }
  assert.equal(store.rowAttention(row), true)
  row.unread = false
  assert.equal(store.rowAttention(row), true)
  assert.equal(store.rowAttention({ ...row, muted: true }), false)
  assert.deepEqual(
    store.pendingOutsideList.value.map((r) => r.target),
    ['west'],
  )
  visibleRows.value = []
  assert.deepEqual(
    store.pendingOutsideList.value.map((r) => r.target),
    ['east', 'west'],
  )
  selected.value = west
  assert.equal(store.selectedPending.value.target, 'west')
  assert.equal(store.rowAttention(row), true)
  pending.value = [index(west), index(east, [])]
  const stale = { ...row, thread: { needsAttention: true, pendingKeys: ['one'] } }
  assert.equal(store.rowAttention(stale), false)
  assert.equal(store.rowAttention({ ...stale, thread: { ...stale.thread, pendingUncertain: true } }), true)
  assert.equal(store.rowAttention({ ...stale, thread: { needsAttention: true } }), true)
  assert.equal(store.rowAttention({ ...row, ...west }), true)
  versions.value.east.revision++
  assert.equal(store.rowAttention(stale), true)
  pending.value[1].revision++
  pending.value[1].complete = false
  assert.equal(store.rowAttention(stale), true)
  assert.equal(store.interactionStatus(east), 'waiting')
  assert.equal(store.interactionStatus(west), 'ready')
})

test('W18-680–691 hiding or opening never settles requests; only complete keys retire each target draft', async (t) => {
  const { store, pending, selected, read, calls, appearance } = setup(t)
  const a = await read(east)
  const b = await read(west)
  a.drafts.get('one').values.q = 'first'
  b.drafts.get('one').values.q = 'second'
  store.closeInlineInteraction('one')
  assert.deepEqual(store.activeInteraction.value.hiddenKeys, ['one'])
  store.closeInlineInteraction()
  assert.equal(store.activeInteraction.value, undefined)
  assert.deepEqual(calls, ['refresh'])
  assert.equal(store.visiblePending.value.length, 2)
  store.chooseInteraction(store.selectedPending.value)
  assert.deepEqual(calls, ['refresh', 'east'])
  assert.deepEqual(store.activeInteraction.value.hiddenKeys, [])
  const opened = []
  store.interactionDock.value = {
    open: (source) => opened.push(source),
    isDelivering: () => false,
    clear: () => {},
  }
  appearance.value.autoInteractionPopup = true
  store.chooseInteraction(store.selectedPending.value)
  assert.deepEqual(
    opened.map((s) => s.scope),
    [east],
  )
  assert.equal(store.activeInteraction.value, undefined)
  assert.equal((await read(east)).drafts.get('one').values.q, 'first')
  appearance.value.autoInteractionPopup = false
  await nextTick()
  store.closeInlineInteraction('one')
  pending.value = [{ ...index(east), complete: false }, index(west)]
  await nextTick()
  await assert.rejects(read(east), /已变化/)
  assert.equal(store.visiblePending.value.length, 2)
  pending.value = [index(east), index(west)]
  await nextTick()
  assert.equal((await read(east)).drafts.get('one').values.q, 'first')
  pending.value = [index(east, ['two']), index(west)]
  await nextTick()
  assert.deepEqual(store.activeInteraction.value.hiddenKeys, [])
  pending.value = [index(east), index(west)]
  await nextTick()
  assert.equal((await read(east)).drafts.get('one').values.q, undefined)
  selected.value = west
  assert.equal((await read(west)).drafts.get('one').values.q, 'second')
  store.clearInteractionPresentation()
  assert.equal(store.hasAnswerDraft(), false)
  assert.equal(store.visiblePending.value.length, 2)
})

test('W18-777/783/786/825 a revoked target invalidates shared detail waits without consuming a late response', async (t) => {
  const hooks = []
  const checked = []
  const { store, read } = setup(t, {
    readInteractions: (scope, signal) => new Promise((resolve) => hooks.push({ scope, signal, resolve })),
    commands: {
      inspectInteractions: async (scope) => {
        checked.push(scope.target)
        return false
      },
    },
  })
  const first = read(east),
    second = read(east),
    other = read(west)
  assert.equal(hooks.length, 2)
  store.denyPendingTarget('east')
  assert.ok(hooks[0].signal.aborted)
  assert.equal(hooks[1].signal.aborted, false)
  for (const hook of hooks) hook.resolve(snapshot())
  await Promise.all([assert.rejects(first, /已变化/), assert.rejects(second, /已变化/)])
  assert.equal((await other).complete, true)
  assert.deepEqual(checked, ['west'])
  assert.equal(store.interactionStatus(east), 'gone')
  assert.deepEqual(
    store.visiblePending.value.map((x) => x.target),
    ['west'],
  )
})

test('W18-827/830/831 an epoch replacement clears only the retired target; reconnect waits for a complete index', async (t) => {
  const { store, read, pending, versions } = setup(t)
  for (const item of [east, west]) (await read(item)).drafts.get('one').values.q = item.target
  const previous = versions.value
  versions.value = { east: { epoch: 'next', revision: 1 }, west: previous.west }
  store.applyPendingVersions(versions.value, previous)
  await nextTick()
  assert.equal(store.interactionStatus(east), 'gone')
  assert.equal((await read(west)).drafts.get('one').values.q, 'west')
  const next = { ...east, epoch: 'next' }
  pending.value = [index(next), index(west)]
  await nextTick()
  assert.equal((await read(next)).drafts.get('one').values.q, undefined)
  store.disconnectPending(true)
  assert.ok(pending.value.every((x) => !x.complete))
  assert.equal(store.interactionStatus(west), 'waiting')
  assert.equal(store.visiblePending.value.length, 2)
  await assert.rejects(read(west), /已变化/)
  store.clearInteractionPresentation()
  assert.equal(store.hasAnswerDraft(), false)
})

function http(t, reply) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { setTimeout } })
  bindSessionDevice('browser')
  t.after(() => {
    bindSessionDevice(null)
    if (previous) Object.defineProperty(globalThis, 'window', previous)
    else delete globalThis.window
  })
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push([path, options.method])
    return reply(path, options)
  })
  return calls
}
function wire(scope) {
  const result = index(scope, ['shared'])
  const { threadId, title, pendingCount, pendingKeys } = result.items[0]
  return {
    targetId: result.target,
    epoch: result.epoch,
    revision: 2,
    complete: true,
    items: [
      {
        threadId,
        title,
        pendingCount,
        pendingKeys,
        attached: true,
        pendingUncertain: false,
        blockingAttention: null,
      },
    ],
  }
}

test('W18-792–795 pending-only GETs run across targets, sharing one in-flight result per revision', async (t) => {
  const { promise, resolve } = Promise.withResolvers()
  const calls = http(t, async (path) => {
    if (path.includes('west')) await promise
    return Response.json(wire(path.includes('east') ? east : west))
  })
  const adapter = new ApiV2Adapter()
  const { store, pending } = setup(t, {
    readPendingIndex: adapter.readPendingIndex.bind(adapter),
    readInteractions: async () => assert.fail('pending index must not read detail'),
  })
  const read = (target) => store.readIndex(target, new AbortController().signal)
  const first = read(east)
  const other = read(west)
  const also = read(east)
  try {
    const [a, b] = await Promise.all([first, also])
    assert.deepEqual(calls, [
      ['/api/v2/targets/east/pending', 'GET'],
      ['/api/v2/targets/west/pending', 'GET'],
    ])
    assert.equal(a.error, null)
    assert.equal(a.sequence, b.sequence)
    assert.equal(a.index, b.index)
    store.publishIndex(a)
    assert.equal(pending.value.find(({ target }) => target === east.target).revision, 2)
    assert.equal(pending.value.find(({ target }) => target === west.target).revision, 1)
  } finally {
    resolve()
  }
  store.publishIndex(await other)
  assert.deepEqual(
    pending.value.map(({ target, revision, items }) => [target, revision, items[0].pendingKeys]),
    [
      ['east', 2, ['shared']],
      ['west', 2, ['shared']],
    ],
  )
  assert.equal(calls.length, 2)
})

test('W18-795 rejects mismatched or invalid pending data and placeholder success without clearing a known key', async (t) => {
  let data = wire(east)
  let headers
  const calls = http(t, () => Response.json(data, { headers }))
  const adapter = new ApiV2Adapter()
  const { store, pending } = setup(t, { readPendingIndex: adapter.readPendingIndex.bind(adapter) })
  const read = () => store.readIndex(east, new AbortController().signal)
  for (const bad of [
    { epoch: west.epoch },
    { targetId: west.target },
    { revision: -1 },
    { complete: 1 },
    { items: null },
    { items: [null] },
    { items: [{ ...wire(east).items[0], pendingKeys: ['a', 'a'] }] },
    { items: [wire(east).items[0], wire(east).items[0]] },
  ]) {
    data = { ...wire(east), ...bad }
    const result = await read()
    assert.equal(result.index, null)
    assert.match(result.error.message, /变化|不兼容/)
    store.publishIndex(result)
    const row = pending.value.find(({ target }) => target === east.target)
    assert.deepEqual(row.items[0].pendingKeys, ['one', 'two'])
    assert.equal(row.complete, false)
  }
  headers = { 'X-RC-Stub': 'true' }
  data = wire(east)
  const failed = await read()
  assert.equal(failed.index, null)
  assert.equal(failed.error.stub, true)
  headers = undefined
  Object.assign(data.items[0], { pendingKeys: [], pendingUncertain: true, attached: false })
  assert.deepEqual((await read()).index.items, data.items)
  assert.ok(calls.every(([path, method]) => path === '/api/v2/targets/east/pending' && method === 'GET'))
})

for (const flag of ['isSecret', 'isOther']) {
  test('W18-001/345 validate the optional ' + flag + ' flag before creating an editor', async (t) => {
    const question = { id: 'q', question: '输入', options: [{ label: '甲' }] }
    const request = { ...snapshot().pending[0], title: '输入', submitted: false }
    const data = {
      ...snapshot(),
      targetId: east.target,
      epoch: east.epoch,
      threadId: east.threadId,
      pending: [request],
    }
    const calls = http(t, () => Response.json(data))
    const read = () =>
      readInteractionRequests('/targets/east/threads/same', east, new AbortController().signal)
    for (const value of [undefined, null, false, true]) {
      request.questions = [{ ...question, [flag]: value }]
      assert.equal((await read()).pending[0].questions[0][flag], value)
    }
    for (const value of [0, 1, 'false', 'true', [], {}]) {
      request.questions = [{ ...question, [flag]: value }]
      await assert.rejects(read(), /不兼容/)
    }
    assert.equal(calls.length, 10)
    assert.ok(calls.every(([, method]) => method === 'GET'))
  })
}

test('W18-001/002 interaction view rejects a mismatched scope, missing flags, duplicate keys and stub headers', async (t) => {
  const request = { ...snapshot().pending[0], title: '输入', submitted: false }
  const valid = {
    targetId: east.target,
    threadId: east.threadId,
    epoch: east.epoch,
    attached: true,
    pendingUncertain: false,
    needsAttention: true,
    pending: [request],
  }
  let value = valid
  let headers
  const calls = http(t, () => Response.json(value, { headers }))
  const read = () => readInteractionRequests('/targets/east/threads/same', east, new AbortController().signal)
  assert.deepEqual((await read()).pending, [request])
  for (const bad of [
    { epoch: west.epoch },
    { threadId: 'other' },
    { targetId: west.target },
    { attached: 1 },
    { pendingUncertain: undefined },
    { needsAttention: null },
    { pending: [request, request] },
    { pending: [{ ...request, submitted: undefined }] },
  ]) {
    value = { ...valid, ...bad }
    await assert.rejects(read(), /变化|不兼容|重复/)
  }
  value = valid
  headers = { 'X-RC-Stub': 'true' }
  await assert.rejects(read(), (error) => error.stub === true)
  assert.ok(
    calls.every(
      ([path, method]) => path === '/api/v2/targets/east/threads/same/interactions' && method === 'GET',
    ),
  )
})

test('W18-721 each pending group retains its own target, epoch and revision', (t) => {
  const { store, pending } = setup(t)
  pending.value = [
    { ...index(west, ['b']), revision: 8 },
    { ...index(east, ['a']), revision: 3 },
  ]
  assert.deepEqual(
    store.visiblePending.value.map(({ target, epoch, threadId, revision, pendingKeys }) => [
      target,
      epoch,
      threadId,
      revision,
      pendingKeys,
    ]),
    [
      [west.target, west.epoch, west.threadId, 8, ['b']],
      [east.target, east.epoch, east.threadId, 3, ['a']],
    ],
  )
})
test('W18-722 muting one target filters its alerts without erasing pending data', (t) => {
  const muted = ref('east')
  const { store, pending } = setup(t, { canNotify: (scope) => scope.target !== muted.value })
  assert.deepEqual(
    store.visiblePending.value.map((r) => r.target),
    ['west'],
  )
  assert.equal(store.selectedPending.value, undefined)
  assert.equal(store.activeInteraction.value, undefined)
  assert.equal(pending.value.length, 2)
  muted.value = ''
  assert.deepEqual(
    store.visiblePending.value.map((r) => r.target),
    ['east', 'west'],
  )
  assert.equal(store.selectedPending.value.target, 'east')
})
test('W18-723 a shared native thread and short request key never alias another target', (t) => {
  const { store, selected } = setup(t)
  const sources = store.pendingSources.value
  assert.deepEqual(
    sources.map(({ scope }) => scope),
    [east, west],
  )
  assert.deepEqual(sources[0].keys, sources[1].keys)
  store.closeInlineInteraction('one')
  assert.deepEqual(store.activeInteraction.value.hiddenKeys, ['one'])
  selected.value = west
  assert.deepEqual(store.activeInteraction.value.hiddenKeys, [])
  assert.equal(store.activeInteraction.value.target, 'west')
})
test('W18-724 a muted target still contributes fresh source keys and version for a queued reply', async (t) => {
  const { interactionKey } = await vite.ssrLoadModule('/src/domain/scope.ts')
  const muted = ref(false)
  const queued = ref(true)
  const { store, pending } = setup(t, { canNotify: (scope) => scope.target !== 'east' || !muted.value })
  store.interactionDock.value = {
    open: () => {},
    clear: () => {},
    isDelivering: (id) => queued.value && id === interactionKey(east, 'queued'),
  }
  pending.value = [{ ...index(east, ['queued']), revision: 11 }, index(west, ['elsewhere'])]
  assert.equal(store.activeInteraction.value, undefined)
  assert.equal(store.selectedPending.value.target, 'east')
  muted.value = true
  pending.value = [{ ...index(east, ['queued']), revision: 17 }, index(west, ['elsewhere'])]
  const source = store.pendingSources.value.find((row) => row.scope.target === 'east')
  assert.equal(source.revision, 17)
  assert.deepEqual(source.keys, ['queued'])
  assert.deepEqual(source.scope, east)
  assert.equal(
    store.visiblePending.value.some((row) => row.target === 'east'),
    false,
  )
  muted.value = false
  assert.equal(store.activeInteraction.value, undefined)
  queued.value = false
  assert.deepEqual(store.activeInteraction.value.pendingKeys, ['queued'])
})

test('W18-725–731 a pending target is readable only when online, permitted, verified and still pending', async (t) => {
  const env = { ...east, connection: 'online', manageable: true }
  const environments = ref([{ ...env, connection: 'offline' }])
  let ready = true
  const calls = []
  const { store, pending, versions, read } = setup(t, {
    environments,
    writeReady: () => ready,
    readInteractions: async (scope) => {
      calls.push(scope)
      return snapshot()
    },
  })
  const state = () => store.interactionStatus(east)
  assert.equal(state(), 'waiting')
  await assert.rejects(read(east), /变化/)
  environments.value = [env]
  ready = false
  assert.equal(state(), 'waiting')
  await assert.rejects(read(east), /变化/)
  ready = true
  pending.value = [{ ...index(east), complete: false }]
  assert.equal(state(), 'waiting')
  await assert.rejects(read(east), /变化/)
  pending.value = [index(east)]
  environments.value = [{ ...env, manageable: false }]
  assert.equal(state(), 'gone')
  await assert.rejects(read(east), /变化/)
  environments.value = [env]
  versions.value.east.epoch = 'new'
  assert.equal(state(), 'gone')
  await assert.rejects(read(east), /变化/)
  assert.deepEqual(calls, [])
  versions.value.east.epoch = east.epoch
  assert.equal(state(), 'ready')
  assert.deepEqual(
    (await read(east)).pending.map((item) => item.key),
    ['one', 'two'],
  )
  assert.deepEqual(calls, [east])
  pending.value = [index(east, [])]
  assert.equal(state(), 'done')
  await assert.rejects(read(east), /变化/)
  assert.deepEqual(calls, [east])
})

test('W18-746–749 verify detail before control while operations and permissions run in parallel', async (t) => {
  const adapter = new ApiV2Adapter()
  const signal = new AbortController().signal
  const start = Promise.withResolvers()
  const detail = Promise.withResolvers()
  const operations = [{ id: 'local-journal', action: 'message', state: 'confirmed', reviewed: false }]
  const path = '/api/v2/targets/east/threads/same/'
  const control = path + 'control'
  const journal = '/api/v2/targets/east/operations?threadId=same'
  const thread = {
    id: east.threadId,
    title: 'synthetic',
    cwd: '.',
    flags: [],
    pendingCount: 1,
    needsAttention: true,
    canSend: false,
  }
  let hold
  const authorizations = []
  let environments = [{ target: east.target, manageable: true, connection: 'online' }]
  const value = {
    targetId: east.target,
    threadId: east.threadId,
    epoch: east.epoch,
    attached: true,
    pendingUncertain: false,
    needsAttention: true,
    pending: [{ ...snapshot().pending[0], title: '输入', submitted: false }],
  }
  const calls = http(t, async (url, options) => {
    if (hold?.path === url) {
      hold.started.resolve(options.signal)
      return new Promise((_, reject) =>
        options.signal.addEventListener('abort', () => reject(options.signal.reason), { once: true }),
      )
    }
    if (url === control) return Response.json({ targetId: east.target, epoch: east.epoch, thread })
    if (url === journal)
      return Response.json({
        items: operations.map(({ id, ...item }) => ({
          ...item,
          targetId: east.target,
          threadId: east.threadId,
          operationId: id,
        })),
      })
    assert.equal(url, path + 'interactions')
    start.resolve()
    await detail.promise
    return Response.json(value)
  })
  t.mock.method(adapter, 'listEnvironments', async (...args) => {
    authorizations.push(args)
    return environments
  })
  const current = adapter.readInteractions(east, signal)
  await start.promise
  try {
    // Observe the actual HTTP boundary without relying on private adapter methods.
    assert.deepEqual([...calls].sort(), [
      [journal, 'GET'],
      [path + 'interactions', 'GET'],
    ])
    assert.equal(
      calls.some(([url]) => url === control),
      false,
    )
    assert.deepEqual(authorizations, [[signal]])
  } finally {
    detail.resolve()
  }
  const result = await current
  assert.deepEqual(calls.slice(2), [[control, 'GET']])
  assert.deepEqual(result.pending, value.pending)
  assert.deepEqual(result.operations, operations)
  assert.equal(result.permitted, true)
  assert.equal(result.messagePermitted, true)
  for (const change of [{ target: west.target }, { connection: 'offline' }, { manageable: false }]) {
    environments = [{ target: east.target, manageable: true, connection: 'online', ...change }]
    const denied = await adapter.readInteractions(east, signal)
    assert.equal(denied.permitted, false)
    assert.equal(denied.messagePermitted, false)
  }
  value.epoch = 'retired'
  await assert.rejects(adapter.readInteractions(east, signal), /变化/)
  assert.equal(calls.filter(([url]) => url === control).length, 4)
  value.epoch = east.epoch
  for (const path of [control, journal]) {
    hold = { path, started: Promise.withResolvers() }
    const controller = new AbortController()
    const pending = adapter.readInteractions(east, controller.signal)
    const active = await hold.started.promise
    assert.equal(active.aborted, false)
    controller.abort()
    assert.equal(active.aborted, true)
    await assert.rejects(pending)
  }
})

test('W18-750–752 uncertain views create no drafts and unresolved operations block decisions', async (t) => {
  const operations = [{ id: 'synthetic-write' }]
  const inspected = []
  let view = { ...snapshot(['two', 'one']), operations, pendingUncertain: true }
  let unsettled = false
  const { read } = setup(t, {
    readInteractions: async () => view,
    commands: {
      inspectInteractions: async (scope, recent) => {
        inspected.push([scope, recent])
        return unsettled
      },
      respond: async () => assert.fail('detail cannot dispatch responses'),
    },
  })
  const uncertain = await read(east)
  assert.equal(uncertain.complete, false)
  assert.equal(uncertain.drafts, undefined)
  assert.equal(uncertain.blocked, true)
  view = { ...view, pendingUncertain: false }
  unsettled = true
  const held = await read(east)
  assert.equal(held.complete, true)
  assert.equal(held.blocked, true)
  assert.deepEqual(inspected, [
    [east, operations],
    [east, operations],
  ])
  assert.deepEqual([...held.drafts.keys()], ['two', 'one'])
  assert.notEqual(held.drafts.get('one'), held.drafts.get('two'))
  unsettled = false
  view = { ...view, attached: false }
  const detached = await read(east)
  assert.equal(detached.permitted, false)
  assert.equal(detached.messagePermitted, true)
  assert.equal(detached.blocked, false)
})

test('W18-660 raw incomplete items never add or clear a badge, even on repeated disconnects', async (t) => {
  const { store, pending, read } = setup(t, {
    readInteractions: async () => assert.fail('incomplete index must not read details'),
  })
  const current = { ...east, thread: { needsAttention: false, pendingKeys: [] } }
  const catalog = { ...current, threadId: 'other', thread: { needsAttention: true, pendingKeys: ['q'] } }
  const elsewhere = { ...current, ...west }
  pending.value = [{ ...index(east), complete: false, revision: 2 }, index(west)]
  for (let i = 0; i < 3; i++) {
    assert.equal(store.rowAttention(current), false)
    assert.equal(store.rowAttention(catalog), true)
    assert.equal(store.rowAttention(elsewhere), true)
    assert.equal(store.interactionStatus(east), 'waiting')
    await assert.rejects(read(east), /变化/)
    store.disconnectPending(true)
  }
  store.denyPendingTarget(west.target)
  assert.equal(store.rowAttention(elsewhere), false)
  assert.equal(store.interactionStatus(west), 'gone')
})

test('W18-660/795 only the previous complete H070 result survives an incomplete update', async (t) => {
  const other = { ...east, threadId: 'other' }
  let data = { ...wire(other), complete: false }
  const calls = http(t, () => Response.json(data))
  const adapter = new ApiV2Adapter()
  const { store, pending, versions, read } = setup(t, {
    readPendingIndex: adapter.readPendingIndex.bind(adapter),
    readInteractions: async () => assert.fail('a retained badge is not submission authority'),
  })
  const badge = (scope) =>
    store.rowAttention({ ...scope, thread: { needsAttention: false, pendingKeys: [] } })
  const refresh = async () => store.publishIndex(await store.readIndex(east, new AbortController().signal))
  pending.value = [index(west)]
  await refresh()
  assert.equal(badge(other), false)
  data = wire(east)
  await refresh()
  assert.equal(store.interactionStatus(east), 'ready')
  data = { ...wire(other), complete: false, revision: 3 }
  await refresh()
  assert.equal(badge(east), true)
  assert.equal(badge(other), false)
  assert.equal(store.interactionStatus(east), 'waiting')
  await assert.rejects(read(east), /变化/)
  assert.equal(store.interactionStatus(west), 'ready')
  store.disconnectPending(true)
  assert.equal(badge(east), true)
  assert.equal(badge(west), true)
  versions.value.east.revision = 3
  assert.equal(badge(east), false)
  data = { ...wire(other), revision: 3 }
  await refresh()
  assert.equal(badge(east), false)
  assert.equal(badge(other), true)
  assert.equal(store.interactionStatus(east), 'done')
  assert.equal(store.interactionStatus(other), 'ready')
  assert.deepEqual(calls, Array(4).fill(['/api/v2/targets/east/pending', 'GET']))
})

test('W18-795 a failed index refresh preserves a verified dot ahead of the catalog without allowing a response', async (t) => {
  let data = wire(east)
  const calls = http(t, () => Response.json(data))
  const adapter = new ApiV2Adapter()
  const archived = ref(false)
  const { store, pending, versions } = setup(t, {
    archived,
    readPendingIndex: adapter.readPendingIndex.bind(adapter),
  })
  const row = { ...east, thread: { needsAttention: false, pendingKeys: [] } }
  const refresh = async () => store.publishIndex(await store.readIndex(east, new AbortController().signal))
  pending.value = [index(east, []), index(west, [])]
  assert.equal(store.rowAttention(row), false)
  await refresh()
  assert.equal(store.rowAttention(row), true)
  assert.equal(store.interactionStatus(east), 'ready')

  data = { ...wire(east), epoch: west.epoch, items: [] }
  await refresh()
  assert.equal(store.interactionStatus(east), 'waiting')
  assert.equal(store.rowAttention(row), true)
  assert.equal(store.rowAttention({ ...row, muted: true }), false)
  assert.equal(store.rowAttention({ ...row, ...west }), false)
  assert.equal(store.rowAttention({ ...row, epoch: 'new' }), false)
  assert.equal(store.rowAttention({ ...row, threadId: 'other' }), false)
  const other = { ...row, threadId: 'other', thread: { needsAttention: true, pendingKeys: ['q'] } }
  assert.equal(store.rowAttention(other), true)
  archived.value = true
  assert.equal(store.rowAttention(row), false)
  archived.value = false
  versions.value.east.revision = 3
  assert.equal(store.rowAttention(row), false)
  data = { ...wire(east), revision: 3, items: [] }
  await refresh()
  assert.equal(store.interactionStatus(east), 'done')
  assert.equal(store.rowAttention(row), false)
  assert.equal(store.rowAttention(other), false)
  assert.deepEqual(calls, Array(3).fill(['/api/v2/targets/east/pending', 'GET']))
})

for (const result of [200, 401, 403, 404, 503, 'new epoch', 'new binding', 'stop']) {
  test('W08-035 W18-712 a session refusal keeps only current index denials · ' + result, async (t) => {
    const calls = []
    const gates = []
    const { store, pending, versions, read } = setup(t, {
      readPendingIndex(scope, signal) {
        const gate = Promise.withResolvers()
        gates.push({ scope, signal, ...gate })
        return gate.promise
      },
      expire: () => calls.push('expire'),
      denyTarget: (target) => calls.push(target),
    })
    const sibling = { ...east, threadId: 'sibling' }
    pending.value[0].items.push(...index(sibling).items)
    ;(await read(sibling)).drafts.get('one').values.q = '同目标的另一个答复'
    const signal = new AbortController().signal
    const catalog = store.readIndex(east, signal)
    const live = store.refreshChangedPending(east)
    assert.equal(gates.length, 1)
    store.retireIndexReads(east.target)
    pending.value = [index(sibling), index(west)]
    assert.equal(gates[0].signal.aborted, false)
    if (result === 'new epoch') {
      const previous = versions.value
      versions.value = { ...previous, east: { epoch: 'next', revision: 1 } }
      store.applyPendingVersions(versions.value, previous)
    }
    if (result === 'new binding') store.denyPendingTarget(east.target)
    if (result === 'stop') store.cancelPendingReads()
    if (typeof result === 'string') assert.equal(gates[0].signal.aborted, true)
    const fresh = result === 200 ? store.readIndex(east, signal) : null
    if (fresh) {
      assert.equal(gates.length, 2)
      gates[0].resolve(index(east))
    } else gates[0].reject(new ApiError('fixture', typeof result === 'number' ? result : 404))
    const old = await catalog
    await live
    store.publishIndex(old)
    assert.deepEqual(calls, result === 401 ? ['expire'] : [403, 404].includes(result) ? ['east'] : [])
    assert.equal(store.currentIndexRead(old, true), [401, 403, 404].includes(result))
    assert.equal(store.interactionStatus(west), 'ready')
    if (fresh || result === 503) {
      assert.equal(store.interactionStatus(east), 'done')
      assert.equal(store.interactionStatus(sibling), 'ready')
      assert.equal((await read(sibling)).drafts.get('one').values.q, '同目标的另一个答复')
    }
    if (fresh) {
      gates[1].resolve(index(east))
      store.publishIndex(await fresh)
      assert.equal(store.interactionStatus(east), 'ready')
    }
  })
}

test('W18-712 a forbidden session retires earlier index reads without losing other answers', async (t) => {
  const requests = []
  const { store, pending, read } = setup(t, {
    readPendingIndex(scope, signal) {
      const gate = Promise.withResolvers()
      requests.push({ scope, signal, ...gate })
      return gate.promise
    },
  })
  const sibling = { ...east, threadId: 'sibling' }
  pending.value[0].items.push(...index(sibling).items)
  const siblingDraft = (await read(sibling)).drafts.get('one')
  siblingDraft.values.q = '保留同目标另一会话'
  const peerDraft = (await read(west)).drafts.get('one')
  peerDraft.values.q = '保留同编号另一目标'
  const stale = store.refreshChangedPending(east)
  const peer = store.refreshChangedPending(west)
  store.cancelIndexReads(east.target)
  pending.value = [index(sibling), index(west)]
  assert.equal(requests[0].signal.aborted, true)
  assert.equal(requests[1].signal.aborted, false)
  const fresh = store.refreshChangedPending(east)
  requests[0].resolve(index(east))
  requests[1].resolve(index(west))
  await Promise.all([stale, peer])
  assert.equal(store.interactionStatus(east), 'done')
  assert.equal(store.interactionStatus(sibling), 'ready')
  assert.equal((await read(sibling)).drafts.get('one').values.q, '保留同目标另一会话')
  assert.equal((await read(west)).drafts.get('one').values.q, '保留同编号另一目标')
  const authorized = index(east)
  authorized.items.push(...index(sibling).items)
  requests[2].resolve(authorized)
  await fresh
  assert.equal(store.interactionStatus(east), 'ready')
  assert.equal((await read(sibling)).drafts.get('one').values.q, '保留同目标另一会话')
})

// Same native question keys can recur across a binding change; the verified
// answer version is scoped to the account. Wire the actual owner callbacks.
function setupBinding(t, overrides = {}) {
  const noop = () => {}
  let version = 'a'
  const fixture = setup(t, {
    readInteractions: async (scope) => {
      const reply = snapshot()
      for (const item of reply.pending)
        item.contextVersion = (scope.target === east.target ? version : 'a').repeat(64)
      return reply
    },
    ...overrides,
  })
  const { store, pending } = fixture
  const owners = {
    projection: { forgetTargetState: noop },
    forgetListState: noop,
    reader: { selected: ref(null) },
    drafts: { forgetTarget: noop },
    revokePositions: noop,
    forgetTerminalTarget: noop,
    forgetUsage: noop,
    retainOutgoing: noop,
    pending,
    denyPendingTarget: store.denyPendingTarget,
  }
  const retirement = useWorkspaceInvalidation(() => owners)
  const summaries = [east, west].map(({ target }) => ({
    target,
    label: target,
    connection: 'online',
    manageable: true,
    configRevision: 1,
  }))
  const environment = useEnvironmentRuntime(
    {
      adapter: { listEnvironments: async () => summaries },
      revalidateRecovery: async () => true,
    },
    retirement.discardInputs,
  )
  environment.environments.value = structuredClone(summaries)
  environment.observeAccount(east, 'first')
  environment.observeAccount(west, 'first')
  return {
    ...fixture,
    environment,
    publish: async (scope = east) =>
      store.publishIndex(await store.readIndex(scope, new AbortController().signal)),
    editQuestion() {
      version = 'b'
    },
    async replace(kind) {
      version = 'b'
      if (kind === 'account') assert.equal(environment.observeAccount(east, 'second'), true)
      else {
        summaries[0].configRevision++
        await environment.refresh(new AbortController().signal, () => true)
        assert.equal(environment.targetRevision(east), 2)
      }
    },
  }
}

for (const kind of ['account', 'configuration']) {
  test(
    'W18-736/743/825 same epoch ' + kind + ' replacement retires the previous answer and stale index',
    async (t) => {
      const { store, read, replace, publish } = setupBinding(t)
      const original = (await read(east)).drafts.get('one')
      original.values.q = 'first answer'
      const peer = (await read(west)).drafts.get('one')
      peer.values.q = 'independent'
      const stale = await store.readIndex(east, new AbortController().signal)
      await replace(kind)
      store.publishIndex(stale)
      assert.notEqual(store.interactionStatus(east), 'ready')
      assert.deepEqual(
        store.visiblePending.value.map((row) => row.target),
        ['west'],
      )
      await assert.rejects(read(east), /已变化/)
      await publish()
      const next = (await read(east)).drafts.get('one')
      assert.notEqual(next, original)
      assert.equal(next.values.q, undefined)
      assert.equal(next.reusable?.q, undefined)
      assert.equal((await read(west)).drafts.get('one').values.q, 'independent')
    },
  )
}

test('W18-732/736/742/830 unchanged account survives a short WSS outage and manual reuse after a revision', async (t) => {
  const { store, read, environment, editQuestion, publish } = setupBinding(t)
  const original = (await read(east)).drafts.get('one')
  original.values.q = 'keep'
  store.disconnectPending(true)
  assert.equal(store.interactionStatus(east), 'waiting')
  assert.equal(environment.observeAccount(east, 'first'), false)
  await publish()
  assert.equal((await read(east)).drafts.get('one').values.q, 'keep')
  editQuestion()
  const changed = (await read(east)).drafts.get('one')
  assert.equal(changed.values.q, undefined)
  assert.equal(changed.reusable.q, 'keep')
})

test('W18-777/780/783 old shared detail reads cannot restore a draft after an account change', async (t) => {
  const held = Promise.withResolvers()
  let inflight
  let inspected = 0
  const { store, read, replace, publish } = setupBinding(t, {
    readInteractions: async (_scope, signal) => {
      if (inflight) return snapshot()
      inflight = signal
      return held.promise
    },
    commands: {
      inspectInteractions: async () => {
        inspected++
        return false
      },
    },
  })
  const first = read(east),
    second = read(east)
  const results = Promise.allSettled([first, second])
  await replace('account')
  held.resolve(snapshot())
  assert.equal(inflight.aborted, true)
  assert.ok((await results).every((r) => r.status === 'rejected'))
  assert.equal(inspected, 0)
  await publish()
  assert.equal((await read(east)).complete, true)
  assert.equal(inspected, 1)
  assert.equal(store.interactionStatus(east), 'ready')
})

test('W18-753/755/771/829 response ownership cannot pass to a replacement binding or a parallel answer', async (t) => {
  let current
  let writes = 0
  const held = Promise.withResolvers()
  const nextHeld = Promise.withResolvers()
  const firstId = 'a'.repeat(32)
  const { store, read, replace, publish } = setupBinding(t, {
    commands: {
      inspectInteractions: async () => false,
      respond: async (_scope, _request, _answer, valid) => {
        assert.equal(valid(), true)
        if (++writes === 1) {
          current = valid
          return held.promise
        }
        return nextHeld.promise
      },
    },
  })
  const submit = (request) =>
    store.respondInteraction(east, request, { answers: { q: ['example'] } }, () => true)
  const previous = (await read(east)).pending[0]
  const sent = submit(previous)
  await assert.rejects(submit(previous), /先核对/)
  assert.equal(writes, 1)
  await replace('account')
  assert.equal(current(), false)
  await publish()
  const next = (await read(east)).pending[0]
  assert.notEqual(next.contextVersion, previous.contextVersion)
  assert.equal(store.responseState(east, 'one'), undefined)
  assert.equal(writes, 1)
  const sentNext = submit(next)
  held.resolve({ id: firstId, state: 'confirmed' })
  await sent
  assert.equal(store.responseState(east, 'one'), 'submitting')
  await assert.rejects(submit(next), /先核对/)
  assert.equal(writes, 2)
  nextHeld.resolve({ id: 'b'.repeat(32), state: 'confirmed' })
  await sentNext
  assert.equal(store.responseState(east, 'one'), 'confirmed')
})

test('W18-755/771/829 a short same-account outage retains the unknown lock until its matching receipt', async (t) => {
  const id = 'c'.repeat(32)
  let writes = 0
  const { store, read, publish, environment } = setupBinding(t, {
    commands: {
      inspectInteractions: async () => false,
      respond: async (_scope, _request, _answer, valid, unknown) => {
        assert.ok(valid())
        writes++
        unknown(id)
        throw new Error('unknown result')
      },
    },
  })
  const previous = await read(east)
  const draft = previous.drafts.get('one')
  draft.values.q = 'keep'
  const submit = () =>
    store.respondInteraction(east, previous.pending[0], { answers: { q: ['keep'] } }, () => true)
  await assert.rejects(submit(), /unknown result/)
  store.disconnectPending(true)
  assert.equal(environment.observeAccount(east, 'first'), false)
  await publish()
  assert.equal((await read(east)).drafts.get('one').values.q, 'keep')
  assert.equal(store.responseState(east, 'one'), 'unknown')
  store.resolveInteraction({ id, state: 'confirmed' }, west)
  assert.equal(store.responseState(east, 'one'), 'unknown')
  await assert.rejects(submit(), /先核对/)
  store.resolveInteraction({ id, state: 'rejected' }, east)
  assert.equal(store.responseState(east, 'one'), undefined)
  assert.match(draft.receiptNotice, /未执行/)
  assert.equal(writes, 1)
})

const extra = { ...east, threadId: 'new-session' }
function streamPage(revision = 2) {
  return { ...wire(extra), target: east.target, revision }
}

test('F15-005 W18-660/792/820–822 lagging keys can only request a read-only preview', async (t) => {
  const details = []
  const { store, versions, pending, read } = setup(t, {
    readPendingIndex: async () => streamPage(),
    readInteractionPreview: async (scope) => {
      details.push(scope)
      return snapshot(['shared', 'unrelated'])
    },
  })
  const draft = (await read(east)).drafts.get('one')
  draft.values.q = '保留草稿'
  const original = pending.value
  const lag = await store.readIndex(east, new AbortController().signal)
  versions.value.east.revision = 3
  store.publishIndex(lag, false)
  assert.equal(store.presentationStatus(extra), 'preview')
  assert.equal(store.interactionStatus(extra), 'done')
  assert.equal(pending.value, original)
  assert.equal(store.pendingSources.value.length, 2)
  assert.equal(store.visiblePending.value.length, 2)
  assert.equal(store.rowAttention({ ...extra, thread: { needsAttention: false, pendingKeys: [] } }), false)
  await assert.rejects(read(extra), /已变化/)
  const view = await store.readPresentation(extra, new AbortController().signal, () => true)
  assert.deepEqual(details, [extra])
  assert.deepEqual(
    view.pending.map((request) => request.key),
    ['shared'],
  )
  assert.equal(view.drafts, undefined)
  assert.equal(view.permitted, false)
  assert.equal(view.blocked, true)
  await assert.rejects(
    store.respondInteraction(extra, view.pending[0], { choice: 'accept' }, () => true),
    /核对/,
  )
  assert.equal((await read(east)).drafts.get('one'), draft)
  assert.equal(draft.values.q, '保留草稿')
  assert.equal(store.interactionStatus(west), 'ready')
})

for (const reason of [
  'older at dispatch',
  'unattached',
  'uncertain',
  'incomplete',
  'denied',
  'wrong epoch',
]) {
  test('W18-795/820–825 ignore ineligible lagging keys · ' + reason, async (t) => {
    const data = streamPage()
    if (reason === 'unattached') data.items[0].attached = false
    if (reason === 'uncertain') data.items[0].pendingUncertain = true
    if (reason === 'incomplete') data.complete = false
    if (reason === 'wrong epoch') data.epoch = 'stale'
    const { store, versions } = setup(t, {
      readPendingIndex: async () => data,
      readInteractionPreview: async () => assert.fail('previewed an untrusted row'),
    })
    if (reason === 'older at dispatch') versions.value.east.revision = 3
    if (reason === 'denied') store.denyPendingTarget('east')
    const lag = await store.readIndex(east, new AbortController().signal)
    versions.value.east.revision = 4
    store.publishIndex(lag, false)
    assert.notEqual(store.presentationStatus(extra), 'preview')
    await assert.rejects(
      store.readPresentation(extra, new AbortController().signal, () => true),
      /已变化/,
    )
    assert.equal(store.interactionStatus(west), 'ready')
  })
}

for (const reason of [
  'next revision',
  'accepted',
  'session withdrawn',
  'epoch change',
  'access revoked',
  'disconnect',
]) {
  test('W18-779/786/821/827 retain only the same live preview scope · ' + reason, async (t) => {
    let data = streamPage()
    const detail = Promise.withResolvers()
    let requests = 0
    const { store, versions } = setup(t, {
      readPendingIndex: async () => data,
      readInteractionPreview: async () => {
        requests++
        return detail.promise
      },
    })
    const read = () => store.readIndex(east, new AbortController().signal)
    const lag = await read()
    versions.value.east.revision = 3
    store.publishIndex(lag, false)
    const preview = () => store.readPresentation(extra, new AbortController().signal, () => true)
    const first = preview()
    const second = preview()
    const accepted = reason === 'next revision'
    const done = accepted
      ? Promise.all([first, second])
      : Promise.all([assert.rejects(first, /已变化/), assert.rejects(second, /已变化/)])
    assert.equal(requests, 1)
    if (reason === 'epoch change') {
      const previous = versions.value
      versions.value = { ...previous, east: { epoch: 'next', revision: 1 } }
      store.applyPendingVersions(versions.value, previous)
    } else if (reason === 'access revoked') store.denyPendingTarget('east')
    else if (reason === 'session withdrawn') store.retireIndexReads('east')
    else if (reason === 'disconnect') store.disconnectPending()
    else {
      data = streamPage(3)
      const next = await read()
      if (accepted) versions.value.east.revision = 4
      store.publishIndex(next, false)
    }
    detail.resolve(snapshot(['shared']))
    const [result] = await done
    assert.equal(store.presentationStatus(extra) === 'preview', accepted)
    if (accepted) assert.equal(result.permitted, false)
    if (reason === 'accepted') assert.equal(store.interactionStatus(extra), 'ready')
  })
}
for (const action of ['replacement', 'revocation', 'disconnect']) {
  test(
    'W18-783/784/786/819 obsolete waiters settle even if the old transport ignores abort · ' + action,
    async (t) => {
      const a = Promise.withResolvers()
      const b = Promise.withResolvers()
      const gate = Promise.withResolvers()
      const { store, versions, read } = setup(t, {
        readPendingIndex: () => gate.promise,
        readInteractions: (scope) => (scope.target === east.target ? a.promise : b.promise),
      })
      const indexWait = store.readIndex(east, new AbortController().signal)
      const old = read(east)
      const twin = read(east)
      const peer = read(west)
      const stopping = action === 'disconnect'
      let pendingDone = false,
        detailDone = false
      const reads = Promise.all([assert.rejects(old, /已变化/), assert.rejects(twin, /已变化/)]).then(() => {
        detailDone = true
      })
      const checked = indexWait.then((result) => {
        assert.equal(store.currentIndexRead(result, true), false)
        pendingDone = true
      })
      const other = stopping ? assert.rejects(peer, /已变化/) : peer
      if (stopping) store.disconnectPending()
      else if (action === 'replacement') {
        const previous = versions.value
        versions.value = { ...previous, east: { epoch: 'next', revision: 1 } }
        store.applyPendingVersions(versions.value, previous)
      } else store.denyPendingTarget('east')
      await new Promise((resolve) => setImmediate(resolve))
      const beforeReturn = [pendingDone, detailDone]
      gate.reject(new ApiError('late', 401))
      a.resolve(snapshot())
      b.resolve(snapshot())
      await Promise.all([checked, reads])
      if (stopping) await other
      else assert.equal((await other).complete, true)
      assert.deepEqual(beforeReturn, [true, true])
    },
  )
}

for (const status of [200, 401, 403, 404]) {
  test('W18-779/786/816–819 detach old H070 before delivering its late ' + status, async (t) => {
    const held = Promise.withResolvers()
    const next = { ...east, epoch: 'next' }
    const alerts = []
    let oldSignal
    const denied = () => Response.json({ detail: 'retired' }, { status })
    const calls = http(t, (_path, { signal }) => {
      if (!oldSignal) {
        oldSignal = signal
        return held.promise
      }
      return calls.length === 2 ? Response.json(wire(next)) : denied()
    })
    window.dispatchEvent = () => alerts.push('event')
    const adapter = new ApiV2Adapter()
    const { store, pending, versions } = setup(t, {
      readPendingIndex: adapter.readPendingIndex.bind(adapter),
      expire: () => alerts.push('expire'),
      denyTarget: (target) => alerts.push(target),
    })
    const outside = new AbortController()
    const catalog = store.readIndex(east, outside.signal)
    const live = store.refreshChangedPending(east)
    let finished = false
    const both = Promise.all([catalog, live]).then(([read]) => {
      finished = true
      return read
    })
    assert.equal(calls.length, 1)
    const previous = versions.value
    versions.value = { ...previous, east: { epoch: next.epoch, revision: 2 } }
    store.applyPendingVersions(versions.value, previous)
    assert.equal(oldSignal.aborted, true)
    assert.equal(outside.signal.aborted, false)
    await store.refreshChangedPending(next)
    assert.equal(calls.length, 2)
    const summary = () => pending.value.map((p) => [p.target, p.epoch, p.complete, p.items[0].pendingKeys])
    const expected = [
      [west.target, west.epoch, true, ['one', 'two']],
      [next.target, next.epoch, true, ['shared']],
    ]
    assert.deepEqual(summary(), expected)
    await new Promise((resolve) => setImmediate(resolve))
    const detached = finished
    held.resolve(status === 200 ? Response.json({ ...wire(east), items: [] }) : denied())
    const stale = await both
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(store.currentIndexRead(stale, true), false)
    store.publishIndex(stale)
    assert.deepEqual(summary(), expected)
    assert.deepEqual(alerts, [])
    assert.equal(store.pendingNotice.value, '')
    if (status !== 200) {
      await store.refreshChangedPending(next)
      assert.deepEqual(alerts, status === 401 ? ['event', 'expire'] : ['east'])
    }
    assert.deepEqual(calls, Array(status === 200 ? 2 : 3).fill(['/api/v2/targets/east/pending', 'GET']))
    assert.equal(detached, true)
  })
}

test('W18-777/781/782 only the last observer aborts the shared GET', async (t) => {
  const gates = []
  const { store } = setup(t, {
    readInteractions: (_scope, signal) => {
      const gate = Promise.withResolvers()
      gates.push({ ...gate, signal })
      return gate.promise
    },
  })
  const a = new AbortController()
  const b = new AbortController()
  const waiting = (ctl) => store.readInteraction(east, ctl.signal, () => true)
  const first = waiting(a)
  const second = waiting(b)
  assert.equal(gates.length, 1)
  const own = new Error('caller left')
  a.abort(own)
  await assert.rejects(first, (e) => e === own)
  assert.equal(gates[0].signal.aborted, false)
  gates[0].resolve(snapshot())
  assert.equal((await second).complete, true)
  const next = waiting(b)
  assert.equal(gates.length, 2)
  b.abort()
  await assert.rejects(next, { name: 'AbortError' })
  assert.equal(gates[1].signal.aborted, true)
  gates[1].reject(new ApiError('late', 403))
})

for (const mode of ['body', 'journal first', 'journal only', 'denied first']) {
  test('INT-069 only H091 503 withdraws pending content · ' + mode, async (t) => {
    const adapter = new ApiV2Adapter()
    t.mock.method(adapter, 'listEnvironments', async () => [])
    const detail = Promise.withResolvers()
    const cancelled = []
    const calls = http(t, async (url) => {
      if (url.endsWith('/interactions')) {
        await detail.promise
        if (mode === 'journal only')
          return Response.json({
            targetId: 'east',
            threadId: 'same',
            epoch: 'a',
            attached: true,
            pendingUncertain: false,
            needsAttention: false,
            pending: [],
          })
        return new Response(
          new ReadableStream({
            cancel() {
              cancelled.push(url)
            },
          }),
          { status: 503 },
        )
      }
      if (url.endsWith('/control'))
        return Response.json({
          targetId: 'east',
          epoch: 'a',
          thread: {
            id: 'same',
            title: 'fixture',
            cwd: '.',
            flags: [],
            pendingCount: 0,
            needsAttention: false,
            canSend: false,
          },
        })
      assert.match(url, /operations\?threadId=same$/)
      return mode === 'body'
        ? Response.json({ items: [] })
        : Response.json({ code: 'TARGET_READ_UNAVAILABLE' }, { status: mode === 'denied first' ? 403 : 503 })
    })
    const signal = new AbortController()
    const result = adapter.readInteractions(east, signal.signal).catch((e) => e)
    await new Promise((resolve) => setImmediate(resolve))
    if (mode === 'denied first') assert.equal((await result).status, 403)
    detail.resolve()
    await new Promise((resolve) => setImmediate(resolve))
    try {
      assert.equal(cancelled.length, mode === 'journal only' ? 0 : 1)
      const error = await result
      if (mode === 'denied first' || mode === 'journal only') {
        assert.ok(error instanceof ApiError)
        assert.equal(error.status, mode === 'denied first' ? 403 : 503)
      } else assert.match(error.message, /暂时无法作答/)
      assert.equal(calls.filter(([url]) => url.endsWith('/interactions')).length, 1)
    } finally {
      signal.abort()
    }
  })
}
