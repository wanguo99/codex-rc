import assert from 'node:assert/strict'
import test from 'node:test'
import { createServer } from 'vite'
import { computed, effectScope } from 'vue'

const server = await createServer({
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => server.close())
const { useWorkspaceLifetime } = await server.ssrLoadModule('/src/workspace/runtime/workspaceLifetime.ts')
const { useWorkspaceRuntime } = await server.ssrLoadModule('/src/application/runtime/useWorkspaceRuntime.ts')
const { useWorkspaceInvalidation } = await server.ssrLoadModule(
  '/src/workspace/runtime/workspaceInvalidation.ts',
)
const { useEnvironmentRuntime } = await server.ssrLoadModule(
  '/src/application/runtime/useEnvironmentRuntime.ts',
)
const { useSessionCatalog } = await server.ssrLoadModule('/src/features/catalog/sessionCatalogStore.ts')
const { scopeKey } = await server.ssrLoadModule('/src/domain/scope.ts')
const { useSessionDrafts } = await server.ssrLoadModule('/src/features/composer/draftsStore.ts')

const first = { target: 'a', epoch: 'one', threadId: 'shared' }
const other = { ...first, target: 'b' }
const ref = (value) => ({ value })
function lifetime(t) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] })
  globalThis.window = globalThis
  globalThis.document = { visibilityState: 'visible' }
  t.after(() => {
    delete globalThis.window
    delete globalThis.document
  })
  const events = []
  const add =
    (key) =>
    (...args) =>
      events.push([key, ...args])
  const owners = {
    retryMutes: add('mutes'),
    transcriptSync: { poll: add('transcript') },
    schedule: add('schedule'),
    quotaRecovery: ref(undefined),
    commands: { refresh: add('control') },
    pullUsage: add('usage'),
    catalog: ref([{ kind: 'ready', page: first }, { kind: 'ready', page: other }, { kind: 'loading' }]),
    versions: ref({ a: { epoch: 'one' }, b: { epoch: 'one', preferencesRevision: 0 } }),
    prefs: { pull: add('prefs') },
    cancelPendingReads: add('pending'),
    cancelPagination: add('paging'),
    usage: { prune: add('prune') },
    reader: { reset: add('reset') },
    realtime: { stop: add('stop') },
  }
  const life = useWorkspaceLifetime(() => owners)
  return { ...life, events, owners, tick: (ms) => t.mock.timers.tick(ms) }
}
test('a replacement notice owns its full timeout and expires without touching other resources', (t) => {
  const { showToast, toast, tick, events } = lifetime(t)
  showToast('first')
  tick(2200)
  showToast('second')
  tick(2399)
  assert.equal(toast.value, 'second')
  tick(1)
  assert.equal(toast.value, '')
  assert.deepEqual(events, [])
})
test('poll only retrieves preferences when their revision is absent and quota when requested', (t) => {
  const { pollWorkspace, owners, events } = lifetime(t)
  pollWorkspace()
  assert.deepEqual(events.splice(0), [['mutes'], ['transcript'], ['schedule'], ['prefs', first, 0, true]])
  owners.quotaRecovery.value = 'waiting'
  owners.versions.value.a.preferencesRevision = 1
  pollWorkspace()
  assert.deepEqual(events, [['mutes'], ['transcript'], ['schedule'], ['control'], ['usage']])
})
test('stop aborts active I/O before release and cannot restart polling or notifications', async (t) => {
  const { releaseWorkspace, pollWorkspace, showToast, toast, tick, events } = lifetime(t)
  const gate = Promise.withResolvers()
  const runtime = useWorkspaceRuntime({
    mount(signal) {
      signal.addEventListener('abort', () => events.push(['detach']))
    },
    begin() {},
    read(signal) {
      signal.addEventListener('abort', () => events.push(['abort']))
      return gate.promise
    },
    poll: pollWorkspace,
    probing: () => false,
    finish: () => assert.fail('stopped read published a result'),
    report: () => assert.fail('stopped read emitted an error'),
    release: releaseWorkspace,
  })
  runtime.start()
  showToast('before')
  runtime.stop()
  gate.reject(new Error('late read'))
  await gate.promise.catch(() => {})
  releaseWorkspace()
  showToast('late')
  pollWorkspace()
  tick(30000)
  assert.equal(toast.value, 'before')
  assert.deepEqual(events, [
    ['detach'],
    ['abort'],
    ['pending'],
    ['paging'],
    ['prune', []],
    ['reset'],
    ['stop'],
  ])
})

const renewed = { ...first, epoch: 'two' }
const sibling = { ...first, threadId: 'kept' }
function invalidation(t) {
  const events = []
  const add =
    (key) =>
    (...args) =>
      events.push([key, ...args])
  const effects = effectScope()
  t.after(() => effects.stop())
  const drafts = effects.run(() => useSessionDrafts(() => 'synthetic-account'))
  const projection = useSessionCatalog((name) => name)
  const scopes = [first, sibling, other, renewed]
  const refs = [first, other, renewed]
  projection.catalog.value = refs.map(({ target, epoch }) => ({
    kind: 'ready',
    page: {
      target,
      epoch,
      loadedIds: ['shared', 'kept'],
      rows: ['shared', 'kept'].map((id) => ({ id, terminalSlots: 1 })),
    },
  }))
  projection.restoredRow.value = { ...first, thread: { id: 'shared', terminalSlots: 2 } }
  const pending = ref(
    refs.map(({ target, epoch }) => ({
      target,
      epoch,
      items: [{ threadId: 'shared' }, { threadId: 'kept' }],
    })),
  )
  for (const item of scopes) {
    drafts.updateDraft(item, 'synthetic')
    assert.equal(drafts.draft(item), 'synthetic')
  }
  const outgoing = ref(scopes)
  const selected = ref(first)
  const saved = ref(first)
  const runtime = {
    active: true,
    cancel: add('cancel'),
    schedule: add('schedule'),
    refresh: add('refresh'),
    stop() {
      this.active = false
      events.push(['stop'])
    },
  }
  const reader = {
    selected,
    flushPosition: add('flush'),
    clearCache: add('cache'),
    reset: add('reset'),
    forget: add('forget'),
    revoke: add('revoke'),
    cancelPosition: add('cancel-position'),
  }
  const methods = useWorkspaceInvalidation(() => owners)
  const environment = useEnvironmentRuntime({}, methods.discardInputs)
  environment.environments.value = [first, other].map(({ target }) => ({ target, manageable: true }))
  const owners = {
    runtime,
    reader,
    environment,
    projection,
    drafts,
    pending,
    error: ref(''),
    prefs: { prune: add('prefs'), pull: add('read') },
    retainOutgoing(keep) {
      outgoing.value = outgoing.value.filter((item) => keep?.(item))
    },
    pendingSession: () => saved.value,
    dismissOpenSession: add('dismiss'),
    denyPendingTarget: add('deny-index'),
    forgetListState: add('forget-list'),
    cancelDirectory: add('cancel-directory'),
    revokePositions: add('revoke-positions'),
    forgetTerminal: add('terminal'),
    forgetTerminalTarget: add('terminals'),
    forgetUsage: add('usage'),
    invalidateAttachmentReads: add('attachments'),
    cancelProjectUpload: add('cancel-upload'),
    clearRetry: add('retry'),
    clearAppearance: add('appearance'),
    clearInteractionPresentation: add('interactions'),
    clearLocator: add('locator'),
    expired: add('expired'),
  }
  return { ...methods, ...owners, saved, selected, outgoing, events }
}

test('query reset drops the current catalog only, preserving restored rows, pending work and local drafts', (t) => {
  const { projection, pending, outgoing, drafts, events } = invalidation(t)
  const before = [projection.restoredRow.value, pending.value, outgoing.value]
  assert.ok(projection.catalog.value.length)
  projection.resetCatalog()
  assert.deepEqual(projection.catalog.value, [])
  assert.deepEqual([projection.restoredRow.value, pending.value, outgoing.value], before)
  assert.equal(drafts.draft(first), 'synthetic')
  assert.deepEqual(events, [])
})

test('explicit local clearing flushes positions before clearing history and refreshes without signing out', (t) => {
  const { clearDeviceData, events, drafts, outgoing, runtime } = invalidation(t)
  globalThis.history = {
    state: { codexRcReadingPositions: [{ id: 'synthetic' }], unrelated: true },
    replaceState(next) {
      events.push(['history'])
      this.state = next
    },
  }
  t.after(() => {
    delete globalThis.history
  })
  clearDeviceData()
  assert.deepEqual(history.state, { codexRcReadingPositions: [], unrelated: true })
  assert.equal(runtime.active, true)
  assert.equal(drafts.hasDraft(), false)
  assert.deepEqual(outgoing.value, [])
  assert.deepEqual(events, [
    ['flush'],
    ['cache'],
    ['history'],
    ['dismiss'],
    ['attachments'],
    ['appearance'],
    ['prefs', []],
    ['refresh'],
  ])
})
test('identity expiry stops first, drops private drafts and presentation, and emits once', (t) => {
  const { expire, events, drafts, outgoing, runtime } = invalidation(t)
  const late = drafts.freeze(first)
  expire()
  expire()
  assert.equal(runtime.active, false)
  assert.equal(late.restore(), false)
  assert.equal(drafts.hasDraft(), false)
  assert.deepEqual(outgoing.value, [])
  assert.deepEqual(events, [['stop'], ['cache'], ['prefs', []], ['interactions'], ['expired']])
})
test('account change removes terminal previews and rejected uploads on that target despite a stable epoch', (t) => {
  const { environment, drafts, projection, events, outgoing } = invalidation(t)
  const late = drafts.freeze(first)
  const previous = [
    projection.currentRow(first),
    projection.currentRow(renewed),
    projection.restoredRow.value,
  ]
  assert.deepEqual(
    previous.map((row) => row.thread.terminalSlots),
    [1, 1, 2],
  )
  environment.observeAccount(first, 'before')
  environment.observeAccount(first, 'before')
  assert.deepEqual(events, [])
  environment.observeAccount(first, 'after')
  assert.equal(late.restore(), false)
  assert.equal(drafts.draft(sibling), '')
  assert.equal(drafts.draft(renewed), '')
  assert.equal(drafts.draft(other), 'synthetic')
  assert.deepEqual(outgoing.value, [other])
  for (const row of previous) assert.equal(row.thread.terminalSlots, undefined)
  assert.equal(projection.currentRow(first), undefined)
  assert.equal(projection.currentRow(renewed), undefined)
  assert.equal(projection.restoredRow.value, null)
  assert.equal(projection.currentRow(other).thread.terminalSlots, 1)
  assert.deepEqual(events, [
    ['revoke-positions', { target: 'a' }],
    ['terminals', 'a'],
    ['usage', 'a'],
    ['forget-list', 'a'],
    ['cancel-position'],
    ['reset', true],
    ['attachments'],
    ['cancel-upload'],
    ['retry'],
    ['deny-index', 'a'],
  ])
})
test('denial during a live refresh cancels first and dismisses only the affected locator', (t) => {
  const { denyLiveTarget, projection, events, outgoing, drafts } = invalidation(t)
  denyLiveTarget('a')
  assert.equal(projection.currentRow(first), undefined)
  assert.equal(projection.currentRow(renewed), undefined)
  assert.equal(projection.currentRow(other).target, 'b')
  assert.deepEqual(projection.catalog.value.at(-1), { kind: 'unavailable', target: 'a' })
  assert.equal(drafts.draft(other), 'synthetic')
  assert.deepEqual(outgoing.value, [other])
  assert.deepEqual(events, [
    ['cancel'],
    ['revoke-positions', { target: 'a' }],
    ['terminals', 'a'],
    ['usage', 'a'],
    ['forget-list', 'a'],
    ['cancel-position'],
    ['reset', true],
    ['attachments'],
    ['cancel-upload'],
    ['retry'],
    ['deny-index', 'a'],
    ['revoke', first],
    ['dismiss'],
    ['schedule'],
  ])
})
test('a failed page on the other target leaves the selected input, active upload and locator alone', (t) => {
  const { clearDeniedTarget, projection, events, outgoing, drafts } = invalidation(t)
  const manageable = new Set(['a', 'b'])
  clearDeniedTarget('b', manageable)
  assert.deepEqual([...manageable], ['a'])
  assert.equal(projection.currentRow(first).thread.terminalSlots, 1)
  assert.equal(projection.currentRow(other), undefined)
  assert.equal(drafts.draft(first), 'synthetic')
  assert.deepEqual(outgoing.value, [first, sibling, renewed])
  assert.deepEqual(events, [
    ['revoke-positions', { target: 'b' }],
    ['terminals', 'b'],
    ['usage', 'b'],
    ['forget-list', 'b'],
    ['deny-index', 'b'],
  ])
})
test('per-thread revocation only erases that exact target, epoch and raw ID from all projections', (t) => {
  const { forgetForbidden, projection, events, outgoing, drafts, pending, error } = invalidation(t)
  const late = drafts.freeze(first)
  forgetForbidden(first)
  assert.equal(projection.restoredRow.value, null)
  assert.equal(projection.currentRow(first), undefined)
  assert.equal(late.restore(), false)
  assert.deepEqual(
    projection.catalog.value.map(({ page }) => page.loadedIds),
    [['kept'], ['shared', 'kept'], ['shared', 'kept']],
  )
  assert.deepEqual(
    pending.value.map((index) => index.items.map((item) => item.threadId)),
    [['kept'], ['shared', 'kept'], ['shared', 'kept']],
  )
  assert.deepEqual(outgoing.value, [sibling, other, renewed])
  for (const item of outgoing.value) {
    assert.equal(drafts.draft(item), 'synthetic')
    assert.equal(projection.currentRow(item).loaded, true)
  }
  assert.match(error.value, /授权已变化/)
  assert.deepEqual(events, [
    ['cancel-directory', first],
    ['revoke-positions', first],
    ['locator', first],
    ['revoke', first],
    ['terminal', first],
    ['schedule'],
  ])
})

for (const action of ['rename', 'archive', 'unarchive', 'delete']) {
  test('confirmed ' + action + ' prunes only the intended session state', (t) => {
    const { applyLifecycleResult, projection, events, outgoing, drafts } = invalidation(t)
    applyLifecycleResult(first, action)
    const ids = projection.catalog.value[0].page.rows.map((item) => item.id)
    assert.deepEqual(ids, action === 'rename' ? ['shared', 'kept'] : ['kept'])
    assert.equal(drafts.draft(first), action === 'delete' ? '' : 'synthetic')
    assert.equal(drafts.draft(other), 'synthetic')
    assert.equal(outgoing.value.includes(first), action !== 'delete')
    const expected = action === 'rename' ? [] : [['forget', first], ['reset']]
    if (action === 'delete') expected.push(['read', first, 0, true])
    assert.deepEqual(events, expected)
  })
}

for (const change of ['account', 'configuration', 'target denial', 'thread denial', 'delete', 'archive']) {
  test('W09-060 preserve live input times only inside their authorized scope · ' + change, async (t) => {
    const f = invalidation(t)
    const { projection, environment } = f
    const commit = () => projection.rememberInputTimes(new Set([first, other, renewed].map(scopeKey)))
    const hidden = { ...first, threadId: 'filtered' }
    const publish = (rows) => {
      projection.catalog.value = [first, other, renewed].map(({ target, epoch }) => ({
        kind: 'ready',
        page: {
          target,
          epoch,
          loadedIds: rows.map(([id]) => id),
          rows: rows.map(([id, lastInputAt]) => ({ id, status: 'idle', lastInputAt, recencyAt: 10 })),
        },
      }))
      commit()
    }
    const clock = (scope) => projection.inputTime(projection.currentRow(scope))
    // The first clock is remembered, one source is still visible, one is filtered out.
    publish([
      ['shared', 90],
      ['kept', 80],
      ['filtered', 70],
    ])
    publish([['shared'], ['kept', 80]])
    const previous = projection.currentRow(first)
    const observed = computed(() => projection.inputTime(previous))
    assert.equal(observed.value, 90)
    if (change === 'account') {
      environment.observeAccount(first, 'previous')
      environment.observeAccount(first, 'next')
    } else if (change === 'configuration') {
      const targets = [first, other].map(({ target }) => ({
        target,
        connection: 'online',
        manageable: true,
        configRevision: 1,
      }))
      const runtime = useEnvironmentRuntime(
        {
          adapter: { listEnvironments: async () => targets },
          revalidateRecovery: async () => true,
        },
        f.discardInputs,
      )
      runtime.environments.value = targets.map((item) => ({
        ...item,
        configRevision: item.target === first.target ? 0 : 1,
      }))
      await runtime.refresh(new AbortController().signal, () => true)
    } else if (change === 'target denial') f.denyLiveTarget(first.target)
    else if (change === 'thread denial') f.forgetForbidden(first)
    else f.applyLifecycleResult(first, change)
    if (change === 'account' || change === 'configuration') {
      assert.equal(observed.value, 10)
      assert.equal(projection.currentRow(first), undefined)
    }
    // A late refresh commits before the old projection is replaced.
    commit()
    publish([['shared'], ['kept'], ['filtered']])
    const targetLost = ['account', 'configuration', 'target denial'].includes(change)
    assert.equal(clock(first), change === 'archive' ? 90 : 10)
    assert.equal(clock(sibling), targetLost ? 10 : 80)
    assert.equal(clock(hidden), targetLost ? 10 : 70)
    assert.equal(clock(renewed), targetLost ? 10 : 90)
    assert.equal(clock(other), 90)
    publish([['shared', 140]])
    publish([['shared']])
    assert.equal(clock(first), 140)
  })
}
