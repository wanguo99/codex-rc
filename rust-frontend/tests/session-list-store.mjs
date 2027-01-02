// Exercise extracted state and cursor coordination without a DOM, real identity
// or SSH. Vite resolves the same TypeScript modules used by the production app.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { getEventListeners } from 'node:events'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { computed, createRenderer, createSSRApp, effectScope, h, markRaw, nextTick, ref } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const vite = await createServer({
  root,
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useSessionCatalog, rowKey, captureSessionAlerts } = await vite.ssrLoadModule(
  '/src/features/catalog/sessionCatalogStore.ts',
)
const { useScopedPreferences } = await vite.ssrLoadModule('/src/features/catalog/preferencesStore.ts')
const { appearancePort } = await vite.ssrLoadModule('/src/adapters/v2/appearance.ts')
const { useWorkspaceAppearance } = await vite.ssrLoadModule(
  '/src/features/settings/useWorkspaceAppearance.ts',
)
const { useWorkspaceRealtime } = await vite.ssrLoadModule('/src/application/realtime/useWorkspaceRealtime.ts')
const { useTranscriptSubscription } = await vite.ssrLoadModule(
  '/src/application/realtime/useTranscriptSubscription.ts',
)
const { createWorkspaceEventHandler } = await vite.ssrLoadModule('/src/application/realtime/workspaceSync.ts')
const { mergeActiveCatalog } = await vite.ssrLoadModule('/src/domain/environment.ts')
const { workspaceAccess } = await vite.ssrLoadModule('/src/application/queries/workspaceAccess.ts')
const { useSessionList } = await vite.ssrLoadModule('/src/features/catalog/sessionListStore.ts')
const { catalogFailure, messageTimeRetryDelay } = await vite.ssrLoadModule('/src/shared/readFailure.ts')
const { useSessionPagination } = await vite.ssrLoadModule('/src/features/catalog/sessionPaginationStore.ts')
const { useSessionBatch } = await vite.ssrLoadModule('/src/features/lifecycle/useSessionBatch.ts')
const { useSessionManagement } = await vite.ssrLoadModule('/src/features/lifecycle/useSessionManagement.ts')
const { useSessionInteractions } = await vite.ssrLoadModule(
  '/src/features/interactions/useSessionInteractions.ts',
)
const { createInteractionSnapshotReads } = await vite.ssrLoadModule('/src/application/interactions/index.ts')
const { useOperationJournal } = await vite.ssrLoadModule('/src/application/commands/operationJournal.ts')
const { useSessionQuickActions } = await vite.ssrLoadModule('/src/features/catalog/useSessionQuickActions.ts')
const { useSessionReorder } = await vite.ssrLoadModule('/src/features/catalog/sessionReorderStore.ts')
const { rowDrag } = await vite.ssrLoadModule('/src/shared/browser/rowDrag.ts')
const { defaults, loadAppearance, matchesSession, saveAppearance } =
  await vite.ssrLoadModule('/src/appearance.ts')
const { emptyOrganization } = await vite.ssrLoadModule('/src/domain/preferences.ts')
const { scopeKey } = await vite.ssrLoadModule('/src/domain/scope.ts')
const { ApiError, bindSessionDevice, bindMutationReadiness } = await vite.ssrLoadModule(
  '/src/adapters/http/client.ts',
)
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { createTerminalChannel } = await vite.ssrLoadModule('/src/application/realtime/terminalChannel.ts')
const { terminalResumeCommand } = await vite.ssrLoadModule('/src/domain/terminalResume.ts')
const { directoryPath, directoryName } = await vite.ssrLoadModule('/src/domain/sessionGroups.ts')
const { useProjectFileUpload } = await vite.ssrLoadModule('/src/features/composer/projectFileUpload.ts')
const { useAttachments } = await vite.ssrLoadModule('/src/features/composer/useAttachments.ts')
const { useSessionDrafts } = await vite.ssrLoadModule('/src/features/composer/draftsStore.ts')
const { useDraftRecovery } = await vite.ssrLoadModule('/src/features/composer/useDraftRecovery.ts')
// Finish top-level Vite requests before a filtered test can install mock timers or close the server.
const { runCatalogRefresh, continueCatalog } = await vite.ssrLoadModule(
  '/src/features/catalog/catalogRefresh.ts',
)
const { useCatalogCoordinator } = await vite.ssrLoadModule('/src/features/catalog/index.ts')
const { useOperationPanel } = await vite.ssrLoadModule('/src/features/operations/operationPanel.ts')

const east = { target: 'east', epoch: 'first' }
const west = { target: 'west', epoch: 'first' }
const thread = (id, lastInputAt, extra = {}) => ({
  id,
  title: id,
  cwd: '/fixture/project',
  source: 'cli',
  status: 'idle',
  needsAttention: false,
  pendingCount: 0,
  flags: [],
  activeTurnId: null,
  attached: true,
  lastInputAt,
  ...extra,
})
const page = (scope, rows, extra = {}) => ({
  ...scope,
  rows,
  nextCursor: null,
  loadedIds: rows.map((row) => row.id),
  loadedComplete: true,
  ...extra,
})
const ready = (page) => ({ kind: 'ready', page })

const quietTimes = {
  read: async () => ({ lastInputAt: null, lastMessageAt: null }),
  updating: () => false,
  identityKey: () => 'first-owner',
  current: (_row, signal) => !signal.aborted,
}
function state(t, timeSource = quietTimes, prefs, searchSource) {
  const scope = effectScope()
  t.after(() => scope.stop())
  return scope.run(() => {
    const catalog = useSessionCatalog((target) => target)
    const preferences = ref({ east: emptyOrganization(), west: emptyOrganization() })
    const appearance = ref(defaults())
    const canNotify = (row) => !appearance.value.mutedSessions.some(matchesSession(row))
    const list = useSessionList({
      searchSource,
      appearance,
      canNotify,
      environments: ref([east, west].map((scope) => ({ ...scope, label: scope.target }))),
      refs: prefs
        ? computed(() => catalog.refs.value.filter((row) => !prefs.initialRead(row)))
        : catalog.refs,
      initialArchived: false,
      preference: prefs?.data ?? ((row) => preferences.value[row.target]),
      editable: prefs?.editable ?? (() => true),
      manualRank: prefs?.manualRank,
      inputTime: catalog.inputTime,
      timeSource: { retryDelay: messageTimeRetryDelay, ...timeSource },
    })
    return { ...catalog, ...list, preferences, scope, appearance, canNotify }
  })
}

test('W09-134/135 an old row cannot close its replacement across targets, epochs or sessions', async (t) => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const reset = [ref('loaded'), ref(''), ref(false)]
  const actions = scope.run(() =>
    useSessionQuickActions(
      reset,
      ref(false),
      { canManage: () => true, canDelete: () => true },
      { editable: () => true, busy: ref({}) },
    ),
  )
  const current = { ...east, threadId: 'same' }
  const opened = (row) => actions.forRow(row, () => true).open
  for (const other of [
    { ...current, ...west },
    { ...current, epoch: 'new' },
    { ...current, threadId: 'other' },
  ]) {
    actions.set(rowKey(current))
    actions.set(rowKey(other), true)
    actions.set(rowKey(current), false)
    assert.equal(opened(current), false)
    assert.equal(opened(other), true)
    actions.close({
      closest: (selector) => selector === '.thread-entry' && { dataset: { sessionKey: rowKey(other) } },
    })
    assert.equal(opened(other), true)
    actions.close(null)
    assert.equal(opened(other), false)
  }
  for (const [filter, value] of [
    [reset[0], 'all'],
    [reset[1], 'west'],
    [reset[2], true],
  ]) {
    actions.set(rowKey(current))
    filter.value = value
    await nextTick()
    assert.equal(opened(current), false)
  }
  actions.set(rowKey(current))
  assert.equal(actions.close(), true)
  assert.equal(actions.close(), false)
})

test('W09-130/134 only the open row needs lifecycle checks and archived actions obey current rights', (t) => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const archived = ref(false)
  const rights = { manageThreads: true, deleteThreads: true }
  const prefs = { editable: (row) => row.target === 'east', busy: ref({}) }
  const actions = scope.run(() =>
    useSessionQuickActions(
      [archived],
      archived,
      { canManage: () => rights.manageThreads, canDelete: () => rights.deleteThreads },
      prefs,
    ),
  )
  const a = { ...east, threadId: 'same' }
  const b = { ...west, threadId: 'same' }
  const calls = []
  const buttons = (entry) =>
    actions.forRow(entry, (row, action) => {
      calls.push([rowKey(row), action])
      return action === 'rename'
    })
  actions.set(rowKey(a))
  assert.equal(buttons(b).pin.disabled, true)
  assert.equal(buttons(b).rename.disabled, true)
  assert.deepEqual(calls, [])
  assert.deepEqual(buttons(a), {
    open: true,
    pin: { disabled: false },
    rename: { disabled: false },
    delete: { disabled: true },
  })
  assert.deepEqual(calls, [
    [rowKey(a), 'rename'],
    [rowKey(a), 'delete'],
  ])
  prefs.busy.value[scopeKey(a)] = true
  assert.equal(buttons(a).pin.disabled, true)
  rights.deleteThreads = false
  assert.equal(buttons(a).delete, undefined)
  rights.deleteThreads = true
  archived.value = true
  assert.deepEqual(buttons(a), {
    open: true,
    pin: undefined,
    rename: { disabled: false },
    delete: undefined,
  })
  rights.manageThreads = false
  assert.equal(buttons(a), undefined)
})

test('restoring a saved row never publishes an old selection or another source', async (t) => {
  const s = state(t)
  const ref = { ...east, threadId: 'saved' }
  s.catalog.value = [ready(page(east, [])), ready(page(west, [thread('saved', 10)]))]
  const current = () => true
  const loaded = (scope) => page(scope, [thread('saved', 20)])
  assert.equal(await s.restoreRow(ref, async () => loaded(west), current), undefined)
  assert.equal(await s.restoreRow(ref, async () => loaded({ ...east, epoch: 'old' }), current), undefined)
  let selected = true
  const delayed = Promise.withResolvers()
  const pending = s.restoreRow(
    ref,
    () => delayed.promise,
    () => selected,
  )
  selected = false
  delayed.resolve(loaded(east))
  assert.equal(await pending, undefined)
  assert.equal(s.restoredRow.value, null)
  assert.equal(await s.restoreRow(ref, async () => page(east, []), current), null)
  const restored = await s.restoreRow(ref, async () => loaded(east), current)
  assert.equal(rowKey(restored), rowKey(ref))
  assert.equal(restored.loaded, true)
  assert.equal(s.currentRow(ref).thread.lastInputAt, 20)
  assert.equal(rowKey(await s.restoreRow(ref, () => assert.fail('extra lookup'), current)), rowKey(ref))
})

test('a live catalog update wins over an earlier restoration query', async (t) => {
  const s = state(t)
  const ref = { ...east, threadId: 'saved' }
  s.catalog.value = [ready(page(east, []))]
  const delayed = Promise.withResolvers()
  const lookup = s.restoreRow(
    ref,
    () => delayed.promise,
    () => true,
  )
  s.replaceCatalog(east.target, ready(page(east, [thread('saved', 80)])))
  delayed.resolve(page(east, [thread('saved', 10)]))
  assert.equal((await lookup).thread.lastInputAt, 80)
  assert.equal(s.restoredRow.value, null)
})

test('list projection isolates equal IDs and exposes device and status filters with independent attention and loaded states', async (t) => {
  const s = state(t)
  s.catalog.value = [
    ready(
      page(east, [thread('same', 20), thread('peer', 10), thread('cold', 1)], {
        loadedIds: ['same', 'peer'],
      }),
    ),
    ready(page(west, [thread('same', 0, { needsAttention: true })])),
  ]
  assert.deepEqual(
    s.visibleRows.value.map((r) => [r.target, r.threadId]),
    [
      ['west', 'same'],
      ['east', 'same'],
      ['east', 'peer'],
      ['east', 'cold'],
    ],
  )
  const e = s.currentRow({ ...east, threadId: 'same' })
  const w = s.currentRow({ ...west, threadId: 'same' })
  assert.notEqual(rowKey(e), rowKey(w))
  assert.deepEqual(
    s.reorderPeers.value.get(rowKey(e)).map((r) => r.threadId),
    ['same', 'peer', 'cold'],
  )
  assert.equal(s.reorderPeers.value.has(rowKey(w)), false)
  s.filter.value = 'loaded'
  assert.equal(s.visibleRows.value.length, 3)
  s.targetFilter.value = 'east'
  assert.equal(s.visibleRows.value.length, 3)
  assert.equal(s.filter.value, 'all')
  assert.deepEqual(
    s.filterGroups.value.map((group) => group.kind),
    ['device', 'status'],
  )
  assert.deepEqual(
    s.groups.value.map((group) => group.id),
    ['flat'],
  )
  assert.equal(s.sort.value, 'recent')
  s.search.value = '  fixture  '
  s.submitSearch()
  assert.equal(s.catalogQuery.value.search, 'fixture')
  s.clearSearch()
  assert.equal(s.catalogQuery.value.search, '')
  s.rememberInputTimes(new Set([scopeKey(east), scopeKey(west)]))
  s.catalog.value = [ready(page(east, [thread('same', undefined)]))]
  assert.equal(s.inputTime(s.refs.value[0]), 20)
  s.catalog.value = [ready(page({ ...east, epoch: 'second' }, [thread('same', undefined)]))]
  assert.equal(s.currentRow(e), undefined)
  assert.equal(s.inputTime(s.refs.value[0]), 0)
  await nextTick()
})

test('legacy popup exclusions migrate once, without muting the inline default or new exceptions', (t) => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const popupExceptions = [{ target: 'west', threadId: 'same' }]
  const saved = { popupExceptions, autoInteractionPopup: true }
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: () => JSON.stringify(saved) },
  })
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous)
    else delete globalThis.localStorage
  })
  assert.deepEqual(loadAppearance().mutedSessions, popupExceptions)
  assert.deepEqual(loadAppearance().popupExceptions, undefined)
  saved.autoInteractionPopup = false
  assert.deepEqual(loadAppearance().mutedSessions, [])
  assert.deepEqual(loadAppearance().popupExceptions, undefined)
  saved.autoInteractionPopup = true
  saved.mutedSessions = []
  assert.deepEqual(loadAppearance().mutedSessions, [])
  assert.deepEqual(loadAppearance().popupExceptions, undefined)
})

async function appearanceFixture(t, browser) {
  const globals = browser ?? {
    window: { setTimeout, matchMedia: () => ({ matches: false, addEventListener() {} }) },
    document: { documentElement: { dataset: {} }, querySelector: () => null },
    getComputedStyle: () => ({ getPropertyValue: () => '' }),
  }
  for (const [key, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { configurable: true, value })
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, key, previous)
      else delete globalThis[key]
    })
  }
  bindSessionDevice('browser')
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
  })
  const calls = []
  t.mock.method(globalThis, 'fetch', (path, options) => {
    const { promise, resolve } = Promise.withResolvers()
    calls.push({
      path,
      method: options.method,
      body: options.body && JSON.parse(options.body),
      answer: (revision, mutedSessions, otherSettings = {}) =>
        resolve(Response.json({ revision, settings: { ...otherSettings, mutedSessions } })),
      fail: (status) =>
        resolve(status === 'lost' ? Promise.reject(new TypeError('offline')) : Response.json({}, { status })),
      busy: () => resolve(Response.json({}, { status: 429, headers: { 'Retry-After': '2' } })),
    })
    return promise
  })
  let store
  const rows = ref([])
  const pending = ref([])
  const notices = []
  const create = browser
    ? createRenderer({ createComment: () => ({}), insert() {}, remove() {} }).createApp
    : createSSRApp
  const app = create({
    setup() {
      const identity = { principalId: 'alice', workspaceId: 'site', deviceId: 'browser', generation: 1 }
      store = useWorkspaceAppearance(
        appearancePort,
        identity,
        () => true,
        () => captureSessionAlerts(rows, pending),
        (message) => notices.push(message),
      )
      return () => null
    },
  })
  if (browser) app.mount({})
  else await renderToString(app)
  return { store, calls, rows, pending, notices, unmount: () => app.unmount() }
}

for (const [current, previous] of [
  ['dark', 'light'],
  ['light', 'dark'],
]) {
  test(
    'W24-006/120/121/122/123: system theme uses current media before the first event, ' + current,
    async (t) => {
      const media = Object.assign(new EventTarget(), { matches: previous === 'dark' })
      const notify = (theme) =>
        media.dispatchEvent(Object.assign(new Event('change'), { matches: theme === 'dark' }))
      const root = { dataset: {} }
      const meta = {}
      const chrome = { dark: '#030a11', light: '#f5fbff' }
      const { store, calls, unmount } = await appearanceFixture(t, {
        window: Object.assign(new EventTarget(), { setTimeout, matchMedia: () => media }),
        document: Object.assign(new EventTarget(), {
          documentElement: root,
          querySelector: (key) => ({
            setAttribute(name, value) {
              meta[key + '.' + name] = value
            },
          }),
        }),
        getComputedStyle: () => ({
          getPropertyValue: (key) => (key === '--browser-chrome' ? chrome[root.dataset.theme] : ''),
        }),
        history: {
          state: { keep: true },
          replaceState(state) {
            this.state = state
          },
        },
      })
      function check(preference, theme) {
        assert.equal(store.appearance.value.theme, preference)
        assert.equal(store.theme.value, theme)
        assert.equal(root.dataset.theme, theme)
        assert.equal(meta['meta[name="color-scheme"].content'], theme)
        assert.equal(meta['meta[name="theme-color"].content'], chrome[theme])
        assert.deepEqual(history.state, { keep: true, codexRcThemePreference: preference })
      }
      assert.equal(getEventListeners(media, 'change').length, 1)
      calls[0].answer(1, [], { theme: current })
      await t.waitFor(() => assert.equal(store.loaded.value, true))
      // The media value has already changed, but change has not yet been delivered.
      media.matches = current === 'dark'
      store.setTheme('system')
      await t.waitFor(() => assert.equal(calls.length, 2))
      check(current, current)
      assert.equal(calls[1].body.revision, 1)
      assert.equal(calls[1].body.settings.theme, 'system')
      calls[1].answer(2, [], calls[1].body.settings)
      await t.waitFor(() => assert.equal(store.saving.value, false))
      assert.equal(store.syncError.value, '')
      check('system', current)
      media.matches = previous === 'dark'
      notify(previous)
      check('system', previous)
      // A delayed event from the first change must not undo the second.
      notify(current)
      check('system', previous)
      unmount()
      assert.equal(getEventListeners(media, 'change').length, 0)
      media.matches = current === 'dark'
      notify(current)
      check('system', previous)
      assert.deepEqual(
        calls.map(({ method }) => method),
        ['GET', 'PUT'],
      )
    },
  )
}

test('stage sort previews once and reconciles a missing receipt without caching an unconfirmed value', async (t) => {
  const { store, calls, notices } = await appearanceFixture(t)
  const sort = store.stageSort
  assert.equal(sort.value.change, undefined)
  const read = store.refreshMutes()
  calls[0].answer(7, [], { planStageOrder: 'forward' })
  await read
  const save = sort.value.change('unfinished')
  assert.equal(sort.value.value, 'unfinished')
  assert.equal(sort.value.change, undefined)
  assert.equal(store.appearance.value.planStageOrder, 'forward')
  await t.waitFor(() => assert.equal(calls.length, 2))
  assert.equal(calls[1].body.settings.planStageOrder, 'unfinished')
  calls[1].busy()
  await t.waitFor(() => assert.equal(calls.length, 3))
  assert.equal(sort.value.change, undefined)
  calls[2].answer(8, [], { planStageOrder: 'unfinished' })
  await save
  assert.equal(store.appearance.value.planStageOrder, 'unfinished')
  assert.equal(typeof sort.value.change, 'function')
  assert.deepEqual(
    calls.map((call) => call.method),
    ['GET', 'PUT', 'GET'],
  )
  assert.deepEqual(notices, [])
})

test('newer mute events supersede an initial read before any approval can appear', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const scope = { target: east.target, threadId: 'same' }
  let current = true
  const event = createWorkspaceEventHandler({
    identityCurrent: () => current,
    refreshMutes: store.refreshMutes,
    schedule: assert.fail,
    resetSelection: assert.fail,
  })
  const read = store.refreshMutes()
  const updates = [2, 3, 2].map((revision) => event({ kind: 'mutes', revision }))
  assert.equal(calls.length, 1)
  calls[0].answer(1, [])
  await new Promise(setImmediate)
  assert.equal(store.loaded.value, false)
  assert.equal(store.canNotify(scope), false)
  calls[1].answer(3, [scope])
  await Promise.all([read, ...updates])
  assert.equal(store.loaded.value, true)
  assert.equal(store.canNotify(scope), false)
  assert.equal(store.canNotify({ ...scope, target: west.target }), true)
  await event({ kind: 'mutes', revision: 3 })
  current = false
  await event({ kind: 'mutes', revision: 4 })
  assert.deepEqual(
    calls.map((c) => c.path),
    ['/api/v2/appearance', '/api/v2/appearance'],
  )
})

test('rate limited mute sync holds new alerts and leaves unrelated open approvals untouched', async (t) => {
  let now = 0
  t.mock.method(performance, 'now', () => now)
  const { store, calls, rows, pending } = await appearanceFixture(t)
  const scope = { ...east, threadId: 'same' }
  const other = { ...west, threadId: 'same' }
  const open = store.refreshMutes()
  calls[0].answer(1, [])
  await open
  rows.value = [scope, other].map((item) => ({ ...item, thread: thread(item.threadId, 1) }))
  pending.value = [{ ...west, items: [{ threadId: 'same', pendingKeys: ['existing'] }] }]
  const refresh = store.refreshMutes(2)
  assert.equal(store.canNotify(other), true)
  rows.value[0].thread.lastAgentVersion = 'new'
  assert.equal(store.canNotify(scope), false)
  assert.equal(store.isMuted(scope), false)
  pending.value.push({ ...east, items: [{ threadId: 'same', pendingKeys: ['new'] }] })
  assert.equal(store.canNotify(other), true)
  calls[1].busy()
  await refresh
  assert.equal(store.canNotify(scope), false)
  assert.equal(store.canNotify(other), true)
  assert.match(store.syncError.value, /暂缓新提醒/)
  store.retryMutes()
  assert.equal(calls.length, 2)
  now = 2000
  store.retryMutes()
  store.retryMutes()
  calls[2].answer(2, [scope])
  await new Promise(setImmediate)
  assert.equal(store.syncError.value, '')
  assert.equal(store.isMuted(scope), true)
  assert.equal(store.canNotify(scope), false)
  assert.equal(store.canNotify(other), true)
  store.retryMutes()
  assert.equal(calls.length, 3)

  // A reconnect may have missed an event. No message change is necessary
  // for a newly arrived approval in the same SSH workspace to be held.
  const reconnect = store.refreshMutes()
  pending.value[0].items[0].pendingKeys = ['another']
  assert.equal(store.canNotify(other), false)
  calls[3].answer(3, [scope])
  await reconnect
  assert.equal(store.canNotify(scope), false)
  assert.equal(store.canNotify(other), true)
})

test('an open settings panel cannot undo a remote mute and a local save ignores its own event', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const scope = { target: east.target, threadId: 'same' }
  const open = store.preparePanel()
  calls[0].answer(1, [])
  await open
  const draft = { ...store.appearance.value, theme: 'dark' }
  const update = store.refreshMutes(2)
  calls[1].answer(2, [scope])
  await update
  assert.equal(await store.savePanel(draft), false)
  assert.match(store.syncError.value, /其他设备/)
  assert.equal(store.canNotify(scope), false)
  const save = store.savePersonal({ mutedSessions: [] })
  await new Promise(setImmediate)
  const echo = store.refreshMutes(3)
  calls[2].answer(3, [], calls[2].body.settings)
  assert.equal(await save, true)
  await echo
  assert.equal(store.canNotify(scope), true)
  assert.deepEqual(
    calls.map((c) => c.method),
    ['GET', 'GET', 'PUT'],
  )
})

test('settings opened during a mute save keep both targets and discard retired overrides', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const here = { target: 'east', threadId: 'same' }
  const other = { target: 'west', threadId: 'same' }
  const first = store.refreshMutes()
  calls[0].answer(1, [])
  await first
  const remote = store.refreshMutes(2)
  const save = store.savePersonal((current) => ({ mutedSessions: [...current.mutedSessions, here] }))
  calls[1].answer(2, [other], { popupExceptions: [here] })
  await remote
  await t.waitFor(() => assert.equal(calls.length, 3))
  const put = calls[2].body
  assert.equal(put.revision, 2)
  assert.deepEqual(put.settings.mutedSessions, [other, here])
  assert.deepEqual(put.settings.popupExceptions, undefined)
  const opened = store.preparePanel()
  assert.equal(calls.length, 3)
  calls[2].answer(3, [other, here], put.settings)
  assert.equal(await save, true)
  await t.waitFor(() => assert.equal(calls.length, 4))
  calls[3].answer(3, [other, here], put.settings)
  await opened
  assert.equal(store.readingRevision(), 3)
  const panel = store.savePanel({ ...store.appearance.value, chatWidth: 67 })
  await t.waitFor(() => assert.equal(calls.length, 5))
  const body = calls[4].body
  assert.deepEqual(body, { revision: 3, settings: { ...put.settings, chatWidth: 67 } })
  calls[4].answer(4, body.settings.mutedSessions, body.settings)
  assert.equal(await panel, true)
  assert.equal(store.readingRevision(), 4)
  assert.equal(store.canNotify(here), false)
  assert.equal(store.canNotify(other), false)
  assert.deepEqual(
    calls.map((c) => c.method),
    ['GET', 'GET', 'PUT', 'GET', 'PUT'],
  )
})

test('mute hides unread and pending priority in the list without marking messages read', (t) => {
  const s = state(t)
  const pending = { lastAgentVersion: 'new', needsAttention: true, pendingCount: 1 }
  s.catalog.value = [
    ready(page(east, [thread('same', 1, pending), thread('other', 20)])),
    ready(page(west, [thread('same', 2, pending)])),
  ]
  const ids = () => s.visibleRows.value.map((r) => r.target + '/' + r.threadId)
  const selected = { ...east, threadId: 'same' }
  s.appearance.value.mutedSessions = [{ target: 'east', threadId: 'same' }]
  assert.deepEqual(ids(), ['west/same', 'east/other', 'east/same'])
  assert.equal(s.rowIsUnread(s.visibleRows.value[2]), false)
  assert.equal(s.rowIsUnread(s.visibleRows.value[0]), true)
  assert.equal(s.currentRow(selected).thread.needsAttention, true)
  assert.equal(s.preferences.value.east.seen.same, undefined)
  assert.deepEqual(
    s.groups.value.map((group) => group.rows),
    [s.visibleRows.value],
  )
  for (const filter of ['attention', 'unread']) {
    s.filter.value = filter
    assert.deepEqual(ids(), ['west/same'])
  }
  s.appearance.value.mutedSessions = []
  assert.deepEqual(ids(), ['west/same', 'east/same'])
  assert.ok(s.visibleRows.value.every(s.rowIsUnread))
  s.filter.value = 'attention'
  assert.deepEqual(ids(), ['west/same', 'east/same'])
})

test('pagination deduplicates in-flight loads, preserves earlier rows, and rejects stale epochs', async (t) => {
  const s = state(t)
  const initial = page(east, [thread('same', 20)], { nextCursor: 'second' })
  s.catalog.value = [ready(initial)]
  const requests = []
  let refreshing = false
  const denied = [],
    errors = []
  const p = s.scope.run(() =>
    useSessionPagination({
      classify: catalogFailure,
      ...s,
      readCatalogPage(scope, query, cursor, signal) {
        return new Promise((resolve, reject) =>
          requests.push({ scope, query, cursor, signal, resolve, reject }),
        )
      },
      identityCurrent: (signal) => !signal?.aborted,
      refreshInProgress: () => refreshing,
      denyTarget: (target) => denied.push(target),
      report: (error) => errors.push(error),
    }),
  )
  const first = p.loadMore(initial)
  await p.loadMore(initial)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].cursor, 'second')
  requests[0].resolve(page(east, [thread('same', 0), thread('old', 1)], { nextCursor: 'third' }))
  await first
  assert.equal(p.requestedDepth(east), 2)
  assert.equal(s.currentRow({ ...east, threadId: 'same' }).thread.lastInputAt, 20)
  assert.equal(p.paginating.value.size, 0)
  const second = p.loadMore(p.pageable.value[0])
  s.catalog.value = [
    ready(page({ ...east, epoch: 'new' }, [thread('fresh', 30)], { nextCursor: 'fresh-cursor' })),
  ]
  requests[1].resolve(page(east, [thread('stale', 0)]))
  await second
  assert.deepEqual(
    s.refs.value.map((r) => r.threadId),
    ['fresh'],
  )
  refreshing = true
  await p.loadMore(p.pageable.value[0])
  assert.equal(requests.length, 2)
  refreshing = false
  const third = p.loadMore(p.pageable.value[0])
  p.cancelPagination()
  assert.equal(requests[2].signal.aborted, true)
  requests[2].resolve(page({ ...east, epoch: 'new' }, [thread('late', 0)]))
  await third
  assert.deepEqual(
    s.refs.value.map((r) => r.threadId),
    ['fresh'],
  )
  const fourth = p.loadMore(p.pageable.value[0])
  requests[3].reject(new ApiError('fixture denied', 403))
  await fourth
  assert.deepEqual(denied, ['east'])
  assert.deepEqual(errors, [])
  const fifth = p.loadMore(p.pageable.value[0])
  s.search.value = 'other query'
  s.submitSearch()
  requests[4].resolve(page({ ...east, epoch: 'new' }, [thread('old-query', 0)]))
  await fifth
  assert.deepEqual(
    s.refs.value.map((r) => r.threadId),
    ['fresh'],
  )
  const sixth = p.loadMore(p.pageable.value[0])
  requests[5].resolve(page({ ...east, epoch: 'new' }, [], { nextCursor: 'fresh-cursor' }))
  await sixth
  assert.equal(errors.length, 1)
  assert.match(errors[0].message, /分页未推进/)
  s.filter.value = 'loaded'
  assert.deepEqual(p.pageable.value, [])
  s.filter.value = 'all'
  const seventh = p.loadMore(p.pageable.value[0])
  s.scope.stop()
  assert.equal(requests[6].signal.aborted, true)
  requests[6].resolve(page({ ...east, epoch: 'new' }, [thread('disposed', 0)]))
  await seventh
  assert.deepEqual(
    s.refs.value.map((r) => r.threadId),
    ['fresh'],
  )
  p.commitDepths(
    new Map([
      [scopeKey(east), 2],
      [scopeKey(west), 3],
    ]),
    new Set([scopeKey(west)]),
  )
  assert.equal(p.requestedDepth(east), 1)
  assert.equal(p.requestedDepth(west), 3)
})

test('W09-039–045: message searches cancel on scope change, isolate equal IDs and discard obsolete excerpts', async (t) => {
  const source = {
    classify: catalogFailure,
    current: (_row, signal) => !signal.aborted,
    forbidden: (row) => events.push(['forbidden', row.target]),
    expired: () => events.push(['expired']),
    read(row, query, signal) {
      const pending = Promise.withResolvers()
      requests.push({ row, query, signal, ...pending })
      return pending.promise
    },
  }
  const requests = [],
    events = []
  const s = state(t, quietTimes, undefined, source)
  s.catalog.value = [ready(page(east, [thread('same', 20)])), ready(page(west, [thread('same', 10)]))]
  s.search.value = 'test history'
  s.submitSearch()
  const first = s.searchMessages()
  assert.equal(requests.length, 1)
  assert.equal(requests[0].row.target, east.target)
  s.targetFilter.value = west.target
  assert.equal(requests[0].signal.aborted, true)
  requests[0].resolve({ matches: [{ excerpt: 'obsolete' }] })
  await first
  assert.equal(s.searchBusy.value, false)
  assert.equal(s.scans.size, 0)
  assert.deepEqual(s.visibleRows.value, [])
  const current = s.searchMessages()
  assert.equal(requests[1].row.target, west.target)
  assert.deepEqual(requests[1].query, { text: 'test history', cursor: null, archived: false, keywords: true })
  requests[1].resolve({ matches: [{ excerpt: 'verified' }], partialCount: 1 })
  await current
  assert.match(s.searchStatus.value, /部分/)
  assert.deepEqual(
    s.visibleRows.value.map((row) => row.target),
    [west.target],
  )
  s.targetFilter.value = ''
  const rejected = s.searchMessages()
  requests[2].reject(new ApiError('fixture', 403))
  await t.waitFor(() => assert.equal(requests.length, 4))
  requests[3].reject(new ApiError('fixture', 401))
  await rejected
  assert.deepEqual(events, [['forbidden', east.target], ['expired']])
  assert.equal(s.scans.size, 1)
  assert.equal(s.searchBusy.value, false)
  s.clearSearch()
  assert.equal(s.scans.size, 0)
})

test('W09-053/056: changing one target preference invalidates only its saved ranks and pins', (t) => {
  const s = state(t)
  s.catalog.value = [
    ready(page(east, [thread('a', 20), thread('b', 10)])),
    ready(page(west, [thread('a', 20), thread('b', 10)])),
  ]
  s.sort.value = 'manual'
  const names = () =>
    s.groups.value.map((group) => [group.pinned, group.rows.map((r) => r.target + '/' + r.threadId)])
  s.preferences.value.east.pins = ['b']
  s.preferences.value.west.manualOrder = ['b', 'a']
  assert.deepEqual(names(), [
    [true, ['east/b']],
    [false, ['east/a', 'west/b', 'west/a']],
  ])
  s.preferences.value.west.manualOrder.reverse()
  assert.deepEqual(names(), [
    [true, ['east/b']],
    [false, ['east/a', 'west/a', 'west/b']],
  ])
  s.preferences.value.east.pins = []
  assert.deepEqual(names(), [[false, ['east/a', 'west/a', 'east/b', 'west/b']]])
})

test('pins outrank pending sessions across devices even with manual order or matching IDs', (t) => {
  const s = state(t)
  s.preferences.value.east.pins = ['pin-a', 'pin-b']
  s.preferences.value.east.manualOrder = ['ordinary', 'pin-b', 'waiting', 'pin-a']
  s.catalog.value = [
    ready(
      page(east, [
        thread('ordinary', 40),
        thread('waiting', 30, { needsAttention: true }),
        thread('pin-a', 2),
        thread('pin-b', 1),
      ]),
    ),
    ready(page(west, [thread('pin-a', 100, { needsAttention: true, cwd: '/earlier' })])),
  ]
  const ids = () => s.visibleRows.value.map((row) => row.target + '/' + row.threadId)
  assert.deepEqual(ids(), ['east/pin-a', 'east/pin-b', 'west/pin-a', 'east/waiting', 'east/ordinary'])
  s.sort.value = 'manual'
  assert.deepEqual(ids(), ['east/pin-b', 'east/pin-a', 'west/pin-a', 'east/waiting', 'east/ordinary'])
  assert.deepEqual(
    s.reorderPeers.value.get(rowKey(s.visibleRows.value[0])).map((row) => row.threadId),
    ['pin-b', 'pin-a'],
  )
  assert.deepEqual(
    s.groups.value.map((g) => [g.id, g.pinned, g.rows.length]),
    [
      ['pinned:flat', true, 2],
      ['flat', false, 3],
    ],
  )
  assert.deepEqual(
    s.groups.value.flatMap((g) => g.rows),
    s.visibleRows.value,
  )
  s.preferences.value.east.pins = []
  assert.deepEqual(
    s.groups.value.map((group) => group.id),
    ['flat'],
  )
  assert.equal(ids()[0], 'west/pin-a')
})

test('only pins split the list, regardless of working directory or pending status', (t) => {
  const s = state(t)
  assert.deepEqual(s.groups.value, [])
  s.preferences.value.east.pins = ['pin-a', 'pin-b']
  s.catalog.value = [
    ready(
      page(east, [
        thread('a', 500, { cwd: '/a', needsAttention: true }),
        thread('pin-a', 10, { cwd: '/a/' }),
        thread('b', 600, { cwd: '/b' }),
        thread('pin-b', 1, { cwd: '/b', needsAttention: true }),
      ]),
    ),
  ]
  const ids = () => s.groups.value.flatMap((g) => g.rows.map((row) => row.threadId))
  assert.deepEqual(ids(), ['pin-b', 'pin-a', 'a', 'b'])
  assert.deepEqual(
    s.groups.value.map((group) => group.id),
    ['pinned:flat', 'flat'],
  )
  s.currentRow({ ...east, threadId: 'pin-b' }).thread.needsAttention = false
  assert.deepEqual(ids(), ['pin-a', 'pin-b', 'a', 'b'])
  assert.deepEqual(
    s.reorderPeers.value.get(rowKey(s.visibleRows.value[0])).map((row) => row.threadId),
    ['pin-a', 'pin-b'],
  )
  s.preferences.value.east.pins = ['pin-a', 'pin-b', 'a', 'b']
  assert.deepEqual(
    s.groups.value.map((g) => g.id),
    ['pinned:flat'],
  )
  s.preferences.value.east.pins = []
  assert.deepEqual(
    s.groups.value.map((g) => g.id),
    ['flat'],
  )
})

test('switching from live to history preserves the device selection, pins and chosen sort', async (t) => {
  const s = state(t)
  const pin = thread('pin', 1, { cwd: '/fixture/pinned' })
  const incoming = thread('incoming', 2, { needsAttention: true })
  s.preferences.value.east.pins = [pin.id]
  s.targetFilter.value = 'east'
  s.sort.value = 'title-desc'
  s.catalog.value = [ready(page(east, [pin, incoming])), ready(page(west, [pin]))]
  await nextTick()
  assert.deepEqual(
    s.visibleRows.value.map((row) => row.threadId),
    [pin.id, incoming.id],
  )
  s.catalog.value = [ready(page(east, [incoming])), ready(page(west, [pin]))]
  await nextTick()
  assert.deepEqual(
    s.visibleRows.value.map((row) => row.threadId),
    [incoming.id],
  )
  const cold = { ...pin, status: 'notLoaded', attached: false }
  s.catalog.value = [ready(page(east, [incoming, cold], { loadedIds: [incoming.id] }))]
  await nextTick()
  assert.equal(s.targetFilter.value, 'east')
  assert.equal(s.sort.value, 'title-desc')
  assert.deepEqual(
    s.visibleRows.value.map((row) => [row.threadId, row.loaded]),
    [
      [pin.id, false],
      [incoming.id, true],
    ],
  )
})

async function scopedPreferences(t, port, versions) {
  let prefs
  const { preferenceRevision } = workspaceAccess(port, { versions: versions ?? ref(null) })
  await renderToString(
    createSSRApp({
      setup() {
        prefs = useScopedPreferences(port, catalogFailure, preferenceRevision)
        return () => null
      },
    }),
  )
  t.after(() => prefs.prune([]))
  return prefs
}

test('a slow first preference read lets the list open, then restores pins and the reading account', async (t) => {
  const delayed = Promise.withResolvers()
  const signals = []
  const prefs = await scopedPreferences(t, {
    readPreferences(scope, signal) {
      assert.deepEqual(scope, east)
      signals.push(signal)
      return delayed.promise
    },
    writePreferences: assert.fail,
  })
  const list = state(t, quietTimes, prefs)
  const pending = thread('waiting', 10, { needsAttention: true, pendingCount: 1 })
  const same = thread('same', 1)
  list.catalog.value = [ready(page(west, [pending])), ready(page(east, [same]))]
  const order = () => list.visibleRows.value.map((row) => row.threadId)
  const loading = prefs.pull(east, 1)
  assert.equal(prefs.initialRead(east), true)
  assert.deepEqual(order(), ['waiting'])
  await t.waitFor(() => assert.deepEqual(order(), ['waiting', 'same']), { timeout: 2000 })
  assert.equal(prefs.initialRead(east), false)
  assert.equal(prefs.loaded(east), false)
  assert.equal(prefs.accountScope(east), null)
  assert.equal(signals[0].aborted, false)
  await prefs.pull(east, 1)
  assert.equal(signals.length, 1)
  delayed.resolve({
    ...east,
    scope: 'late-account',
    writable: true,
    temporary: false,
    revision: 1,
    data: { ...emptyOrganization(), pins: ['same'] },
  })
  await loading
  assert.equal(prefs.accountScope(east), 'late-account')
  assert.deepEqual(order(), ['same', 'waiting'])
  assert.deepEqual(
    list.groups.value.map((group) => group.pinned),
    [true, false],
  )
})

for (const outcome of ['recover', 'timeout', 'prune', 'replace', 'edit']) {
  test('preference timeout keeps pins and allows one scoped background retry: ' + outcome, async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const deadlines = []
    t.mock.method(AbortSignal, 'timeout', (ms) => {
      assert.equal(ms, 15000)
      const ctl = new AbortController()
      deadlines.push(ctl)
      return ctl.signal
    })
    let writes = 0
    const prefs = await scopedPreferences(t, {
      async readPreferences(scope, signal) {
        assert.deepEqual(scope, east)
        if (deadlines.length === 2 || (deadlines.length === 3 && outcome === 'timeout')) {
          deadlines.at(-1).abort()
          signal.throwIfAborted()
        }
        return preferenceView(scope, {
          data: { ...emptyOrganization(), pins: [deadlines.length === 1 ? 'old' : 'new'] },
        })
      },
      async writePreferences(current, data) {
        writes++
        return { ...current, revision: current.revision + 1, data }
      },
    })
    await prefs.pull(east, 1)
    await prefs.pull(east, 2)
    const notice = () => prefs.notices.value[scopeKey(east)]
    assert.deepEqual(prefs.data(east).pins, ['old'])
    assert.equal(notice(), '')
    await prefs.pull(east, 2)
    t.mock.timers.tick(1999)
    assert.equal(deadlines.length, 2)
    if (outcome === 'prune') prefs.prune([])
    if (outcome === 'replace') await prefs.pull(east, 3)
    if (outcome === 'edit')
      await prefs.change(east, (data) => {
        data.pins = ['edited']
      })
    t.mock.timers.tick(1)
    await nextTick()
    t.mock.timers.tick(60000)
    const skipped = outcome === 'prune' || outcome === 'edit'
    assert.equal(deadlines.length, skipped ? 2 : 3)
    assert.equal(writes, outcome === 'edit' ? 1 : 0)
    assert.deepEqual(
      prefs.data(east).pins,
      outcome === 'prune' ? [] : [outcome === 'timeout' ? 'old' : outcome === 'edit' ? 'edited' : 'new'],
    )
    assert.equal(notice() ?? '', outcome === 'timeout' ? '会话偏好读取超时' : '')
  })
}

test('temporary preferences recover server pins without a revision change or a write', async (t) => {
  let now = 0
  t.mock.method(performance, 'now', () => now)
  let reads = 0
  let writes = 0
  let verified = false
  const prefs = await scopedPreferences(t, {
    async readPreferences(scope) {
      reads++
      if (reads === 2) throw new Error('fixture unavailable')
      return {
        ...scope,
        scope: verified ? 'account' : null,
        writable: verified,
        temporary: !verified,
        revision: verified ? 5 : 0,
        data: { ...emptyOrganization(), pins: verified ? ['saved'] : [] },
      }
    },
    async writePreferences() {
      writes++
    },
  })
  const list = state(t, quietTimes, prefs)
  const rows = [thread('incoming', 2, { needsAttention: true }), thread('saved', 1)]
  list.catalog.value = [ready(page(east, rows))]
  await prefs.pull(east)
  assert.ok(prefs.temporary(east))
  assert.equal(list.visibleRows.value[0].threadId, 'incoming')
  await prefs.change(east, (data) => data.pins.push('incoming'))
  now = 29_999
  await prefs.pull(east)
  assert.equal(reads, 1)
  now++
  await prefs.pull(east)
  assert.equal(reads, 2)
  assert.equal(prefs.notices.value[scopeKey(east)], 'fixture unavailable')
  now = 59_999
  await prefs.pull(east)
  assert.equal(reads, 2)
  assert.deepEqual(prefs.data(east).pins, ['incoming'])
  now++
  await prefs.pull(east)
  assert.equal(reads, 3)
  assert.deepEqual(prefs.data(east).pins, ['incoming'])
  verified = true
  now += 30_000
  const recovering = prefs.pull(east)
  assert.equal(prefs.initialRead(east), false)
  await recovering
  assert.equal(prefs.accountScope(east), 'account')
  assert.deepEqual(prefs.data(east).pins, ['saved'])
  assert.equal(list.visibleRows.value[0].threadId, 'saved')
  now += 600_000
  await prefs.pull(east)
  assert.equal(reads, 4)
  assert.equal(writes, 0)
})

test('preference retry limits are scoped by target, epoch and revision and allow forced reads', async (t) => {
  t.mock.method(performance, 'now', () => 100)
  const calls = []
  const prefs = await scopedPreferences(t, {
    async readPreferences(scope) {
      calls.push(scopeKey(scope))
      if (calls.length === 1) throw new Error('first read failed')
      return {
        ...scope,
        temporary: true,
        writable: false,
        scope: null,
        revision: 0,
        data: emptyOrganization(),
      }
    },
  })
  const reconnected = { ...east, epoch: 'new' }
  await prefs.pull(east, 1)
  await prefs.pull(east, 1)
  assert.equal(calls.length, 1)
  await prefs.pull(east, 2)
  await prefs.pull(east, 2)
  await prefs.pull(east, 2, true)
  await prefs.pull(west, 2)
  await prefs.pull(reconnected, 2)
  prefs.prune([west, reconnected])
  await prefs.pull(west, 2)
  await prefs.pull(east, 2)
  assert.deepEqual(calls, [east, east, east, west, reconnected, east].map(scopeKey))
})

test('RC users sharing an SSH login keep separate pins across updates and reconnects', async (t) => {
  async function workspace(owner, environment, pin) {
    let data = { ...emptyOrganization(), pins: [pin] }
    let revision = 1
    const port = {
      async readPreferences(scope) {
        return { ...scope, scope: owner, revision, data, writable: true, temporary: false }
      },
      async writePreferences(current, next) {
        assert.equal(current.scope, owner)
        data = next
        return { ...current, revision: ++revision, data }
      },
    }
    const prefs = await scopedPreferences(t, port)
    const list = state(t, { ...quietTimes, identityKey: () => owner }, prefs)
    list.sort.value = 'message-recent'
    return { list, prefs, port, environment, pin, revision: () => revision }
  }
  const alice = await workspace('alice', east, 'alpha')
  const bob = await workspace('bob', west, 'beta')
  const unread = ({ list, environment }) =>
    list.rowIsUnread(list.currentRow({ ...environment, threadId: 'message' }))
  for (const [index, pending] of [false, true, false, true].entries()) {
    if (index === 2) alice.environment = { ...east, epoch: 'reconnected' }
    const version = 'reply-' + index
    // Both RC accounts see the exact same native IDs, messages and interaction keys.
    const rows = [
      thread('message', 1, { lastAgentVersion: version, lastMessageAt: 100 + index }),
      thread('request', 2, {
        lastMessageAt: 2,
        needsAttention: pending,
        pendingCount: pending ? 1 : 0,
        pendingKeys: pending ? ['approval-' + index] : [],
      }),
      thread('alpha', 5, { cwd: '/alpha', lastMessageAt: 5 }),
      thread('beta', 6, { cwd: '/beta', lastMessageAt: 6 }),
    ]
    for (const { list, prefs, environment, pin, revision } of [alice, bob]) {
      const check = () => {
        const ids = list.visibleRows.value.map((row) => row.threadId)
        assert.deepEqual(ids.slice(0, 2), [pin, pending ? 'request' : 'message'])
        assert.equal(list.groups.value[0].id, 'pinned:flat')
        assert.deepEqual(
          list.groups.value[0].rows.map((row) => row.threadId),
          [pin],
        )
      }
      const active = page(environment, rows)
      list.replaceCatalog(environment.target, ready(active))
      const firstRead = !prefs.loaded(environment)
      const loading = prefs.pull(environment, revision())
      assert.equal(prefs.initialRead(environment), firstRead)
      if (firstRead) assert.deepEqual(list.visibleRows.value, [])
      else check()
      await loading
      assert.equal(prefs.initialRead(environment), false)
      check()
      const history = page(environment, [...rows].reverse())
      list.replaceCatalog(environment.target, ready(mergeActiveCatalog(active, history)))
      prefs.prune([environment])
      check()
    }
    assert.equal(unread(alice), true)
    assert.equal(unread(bob), true)
    await alice.prefs.change(alice.environment, (next) => {
      next.seen.message = version
    })
    assert.equal(unread(alice), false)
    assert.equal(unread(bob), true)
  }
  assert.equal(alice.prefs.loaded(east), false)
  assert.equal(bob.prefs.loaded(west), true)
  bob.port.readPreferences = async () => {
    throw new Error('fixture unavailable')
  }
  const refresh = bob.prefs.pull(west, 0, true)
  assert.equal(bob.prefs.initialRead(west), false)
  assert.equal(bob.list.visibleRows.value[0].threadId, bob.pin)
  await refresh
  assert.equal(bob.prefs.initialRead(west), false)
  assert.equal(bob.list.visibleRows.value[0].threadId, bob.pin)
  const retry = { ...west, epoch: 'reconnected' }
  bob.list.replaceCatalog(retry.target, ready(page(retry, [thread('fresh', 1)])))
  const first = bob.prefs.pull(retry)
  assert.equal(bob.prefs.initialRead(retry), true)
  assert.deepEqual(bob.list.visibleRows.value, [])
  await first
  assert.equal(bob.prefs.initialRead(retry), false)
  assert.equal(bob.list.visibleRows.value[0].threadId, 'fresh')
  const retryRead = bob.prefs.pull(retry)
  assert.equal(bob.prefs.initialRead(retry), false)
  assert.equal(bob.list.visibleRows.value[0].threadId, 'fresh')
  await retryRead
})

test('saved chat controls and sort choices survive obsolete layouts and ignore invalid values', (t) => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const data = new Map()
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: (key) => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) },
  })
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous)
    else delete globalThis.localStorage
  })
  const key = 'fixture-layout'
  const all = ['plan', 'terminal', 'planMode']
  assert.deepEqual(defaults().chatButtons, all)
  assert.equal(defaults().chatSwipeLeft, 'plan')
  for (const [saved, swipe, buttons] of [
    [{}, 'plan', all],
    [{ chatSwipeLeft: 'menu', chatButtons: [] }, 'menu', []],
    [{ chatSwipeLeft: 'plan', chatButtons: ['terminal'] }, 'plan', ['terminal']],
    [{ chatSwipeLeft: 'invalid', chatButtons: true }, 'plan', all],
    [{ chatButtons: ['plan', 'plan', 'invalid', null, 'planMode'] }, 'plan', ['plan', 'planMode']],
  ]) {
    data.set(key, JSON.stringify(saved))
    const loaded = loadAppearance(key)
    saveAppearance(loaded, key)
    for (const value of [loaded, loadAppearance(key)]) {
      assert.equal(value.chatSwipeLeft, swipe)
      assert.deepEqual(value.chatButtons, buttons)
    }
  }
  for (const [order, expected] of [
    ['reverse', 'reverse'],
    ['forward', 'forward'],
    ['unfinished', 'unfinished'],
    ['unknown', 'reverse'],
    [undefined, 'reverse'],
  ]) {
    data.set(key, JSON.stringify({ planStageOrder: order }))
    const loaded = loadAppearance(key)
    assert.equal(loaded.planStageOrder, expected)
    saveAppearance(loaded, key)
    assert.equal(loadAppearance(key).planStageOrder, expected)
  }
  for (const sort of ['manual', 'message-oldest', 'directory', 'unknown', undefined]) {
    const expected = ['manual', 'message-oldest', 'directory'].includes(sort) ? sort : 'recent'
    data.set(key, JSON.stringify({ sessionSort: sort, sessionLayout: 'directory', sessionLayoutVersion: 2 }))
    const loaded = loadAppearance(key)
    assert.equal(loaded.sessionSort, expected)
    saveAppearance(loaded, key)
    for (const appearance of [loaded, JSON.parse(data.get(key))]) {
      assert.equal('sessionLayout' in appearance, false)
      assert.equal('sessionLayoutVersion' in appearance, false)
    }
    assert.equal(loadAppearance(key).sessionSort, expected)
  }
})

test('expired touch pointers cannot arm a drag preview or leave document listeners', () => {
  for (const failure of ['NotFoundError', 'InvalidStateError', null]) {
    let attempted = false
    const currentTarget = {
      setPointerCapture(pointer) {
        assert.equal(pointer, 41)
        attempted = true
        if (failure) throw new DOMException('Pointer is no longer active', failure)
      },
      hasPointerCapture: () => false,
    }
    const down = { isPrimary: true, pointerType: 'touch', button: 0, pointerId: 41, currentTarget }
    // No window or document is available here. Starting a timer or installing
    // a global listener after capture fails would throw.
    rowDrag(down, assert.fail, assert.fail, assert.fail)
    assert.equal(attempted, true)
  }
})

function preferenceView(scope, extra = {}) {
  return {
    ...scope,
    scope: scope.target + '-account',
    revision: 1,
    writable: true,
    temporary: false,
    data: { ...emptyOrganization(), pins: ['pin'] },
    ...extra,
  }
}

async function reorderFixture(t, port = {}) {
  const writes = []
  const notices = []
  const prefs = await scopedPreferences(t, {
    readPreferences: async (scope) => preferenceView(scope),
    writePreferences: assert.fail,
    async writeSessionOrder(pinned, order) {
      writes.push([pinned, Array.from(order, ([v, ids]) => [v.target, v.revision, { ...ids }])])
      return Array.from(order, ([v, ids]) => ({
        ...v,
        revision: v.revision + 1,
        manualRanks: { ...v.manualRanks, ...ids },
      }))
    },
    ...port,
  })
  await Promise.all([prefs.pull(east), prefs.pull(west)])
  const s = state(t, quietTimes, prefs)
  s.catalog.value = [
    ready(page(east, [thread('pin', 4), thread('same', 3), thread('other', 1)])),
    ready(page(west, [thread('pin', 2), thread('same', 2), thread('ask', 5, { needsAttention: true })])),
  ]
  const r = s.scope.run(() =>
    useSessionReorder({
      batchMode: ref(false),
      archived: s.archived,
      reorderPeers: s.reorderPeers,
      list: s.list,
      sort: s.sort,
      prefs,
      currentRow: s.currentRow,
      showToast: (message) => notices.push(message),
      resetOn: [s.filterSelection, s.sort],
    }),
  )
  const row = (scope, threadId) => s.currentRow({ ...scope, threadId })
  const ids = () => s.visibleRows.value.map((r) => r.target + '/' + r.threadId)
  return { r, s, prefs, writes, notices, row, ids }
}

test('manual order preserves legacy slots while merging ranked accounts and new rows', async (t) => {
  const { s, ids } = await reorderFixture(t, {
    readPreferences: async (scope) => {
      const local = scope.target === 'east'
      return preferenceView(scope, {
        data: { ...emptyOrganization(), manualOrder: local ? ['last', 'hidden', 'same'] : ['same'] },
        manualRanks: local ? { last: 0, same: 2 } : { same: 1 },
      })
    },
  })
  s.catalog.value = [
    ready(page(east, [thread('same', 5), thread('hidden', 4), thread('last', 2)])),
    ready(page(west, [thread('new', 3), thread('same', 1)])),
  ]
  s.sort.value = 'manual'
  assert.deepEqual(ids(), ['east/last', 'east/hidden', 'west/same', 'east/same', 'west/new'])
  s.targetFilter.value = 'east'
  assert.deepEqual(ids(), ['east/last', 'east/hidden', 'east/same'])
})

test('keyboard reorder shares authorized pin tiers across targets and keeps equal raw IDs distinct', async (t) => {
  const { r, s, prefs, writes, row, ids } = await reorderFixture(t)
  assert.equal(r.reorderable(row(west, 'ask')), false)
  assert.equal(r.reorderable(row(west, 'pin')), true)
  r.move(row(east, 'pin'), 1)
  assert.deepEqual(ids(), ['west/pin', 'east/pin', 'west/ask', 'east/same', 'west/same', 'east/other'])
  await new Promise(setImmediate)
  r.move(row(west, 'same'), -1)
  await new Promise(setImmediate)
  assert.equal(s.sort.value, 'manual')
  assert.deepEqual(writes, [
    [
      true,
      [
        ['west', 1, { pin: 0 }],
        ['east', 1, { pin: 1 }],
      ],
    ],
    [
      false,
      [
        ['west', 2, { same: 0 }],
        ['east', 2, { same: 1, other: 2 }],
      ],
    ],
  ])
  assert.deepEqual(ids(), ['west/pin', 'east/pin', 'west/ask', 'west/same', 'east/same', 'east/other'])
  assert.equal(prefs.manualRank(row(west, 'same')), 0)
  assert.equal(prefs.manualRank(row(east, 'same')), 1)
  assert.deepEqual(prefs.busy.value, {})
})

test('drag waits for the latest read receipt and cancels if the user filters the list while waiting', async (t) => {
  for (const filter of [false, true]) {
    const gate = Promise.withResolvers()
    const { r, s, prefs, writes, row } = await reorderFixture(t, {
      async writePreferences(view, data) {
        await gate.promise
        return { ...view, data, revision: view.revision + 1 }
      },
    })
    const source = row(east, 'pin')
    const mark = prefs.change(source, (data) => {
      data.seen.pin = 'a'.repeat(24)
    })
    assert.equal(r.reorderable(source), true)
    r.move(source, 1)
    assert.equal(r.reorderable(source), false)
    assert.deepEqual(writes, [])
    if (filter) {
      s.targetFilter.value = 'east'
      await nextTick()
      s.targetFilter.value = ''
      await nextTick()
    }
    gate.resolve()
    await mark
    await new Promise(setImmediate)
    assert.deepEqual(
      writes,
      filter
        ? []
        : [
            [
              true,
              [
                ['west', 1, { pin: 0 }],
                ['east', 2, { pin: 1 }],
              ],
            ],
          ],
    )
    assert.equal(r.reorderable(source), true)
    assert.equal(prefs.data(east).seen.pin, 'a'.repeat(24))
  }
})

test('read marks wait for reordering without acknowledging a new reply or a stale scope', async (t) => {
  for (const outcome of ['saved', 'newer', 'unmounted', 'failed']) {
    const gate = Promise.withResolvers()
    const marks = []
    const { prefs, row } = await reorderFixture(t, {
      async writeSessionOrder(_, order) {
        await gate.promise
        if (outcome === 'failed') throw new Error('Order not saved')
        return Array.from(order, ([view, manualRanks]) => ({
          ...view,
          revision: view.revision + 1,
          manualRanks,
        }))
      },
      async writePreferences(view, data) {
        marks.push([view.target, view.revision, data.seen])
        return { ...view, data, revision: view.revision + 1 }
      },
    })
    const left = row(east, 'same')
    const right = row(west, 'same')
    const move = prefs.reorder([right, left])
    const seen = 'a'.repeat(24)
    let current = seen
    const mark = () => prefs.markSeen(left, seen, () => current)
    const receipts = [mark(), mark()]
    assert.deepEqual(marks, [])
    if (outcome === 'newer') current = 'b'.repeat(24)
    if (outcome === 'unmounted') prefs.prune([])
    gate.resolve()
    await Promise.all([move, ...receipts])
    assert.deepEqual(marks, outcome === 'saved' ? [['east', 2, { same: seen }]] : [])
    assert.equal(prefs.pendingEdit(left), undefined)
    assert.equal(prefs.pendingEdit(right), undefined)
    assert.deepEqual(prefs.data(west).seen, {})
  }
})

test('moving onto a different tier or changing the catalog during a gesture cancels the drop', async (t) => {
  const { r, s, row, writes, notices } = await reorderFixture(t)
  const source = row(east, 'same')
  const pointer = { pointerId: 7, isPrimary: true }
  const place = (target) =>
    r.moveDrag(pointer, { target: { dataset: { sessionKey: rowKey(target) } }, place() {} })
  r.startDrag(source, pointer)
  place(row(west, 'same'))
  place(row(west, 'pin'))
  r.endDrag(pointer)
  assert.deepEqual(writes, [])
  r.startDrag(source, pointer)
  place(row(west, 'same'))
  row(west, 'same').thread.needsAttention = true
  r.endDrag(pointer)
  assert.equal(s.sort.value, 'recent')
  assert.match(notices[0], /列表已变化/)
  assert.deepEqual(writes, [])
})

test('read-only peers keep their slots and are excluded from the saved permutation', async (t) => {
  const { r, row, ids, writes } = await reorderFixture(t, {
    readPreferences: async (v) => preferenceView(v, { writable: v.target === 'east' }),
  })
  assert.equal(r.reorderable(row(west, 'same')), false)
  assert.equal(r.reorderable(row(east, 'pin')), false)
  r.move(row(east, 'same'), 1)
  await new Promise(setImmediate)
  assert.deepEqual(writes, [[false, [['east', 1, { other: 0, same: 1 }]]]])
  assert.deepEqual(ids().slice(3), ['east/other', 'west/same', 'east/same'])
})

test('unverified account ordering is in memory only, independent per pin tier and cleared on verification', async (t) => {
  let temporary = true
  const { r, row, ids, writes, prefs } = await reorderFixture(t, {
    readPreferences: async (v) =>
      preferenceView(
        v,
        temporary && v.target === 'west' ? { writable: false, temporary: true, scope: null } : {},
      ),
  })
  r.move(row(east, 'pin'), 1)
  await new Promise(setImmediate)
  r.move(row(west, 'same'), -1)
  await new Promise(setImmediate)
  assert.deepEqual(ids(), ['west/pin', 'east/pin', 'west/ask', 'west/same', 'east/same', 'east/other'])
  temporary = false
  await prefs.pull(west, 2)
  assert.deepEqual(ids(), ['east/pin', 'west/pin', 'west/ask', 'east/same', 'west/same', 'east/other'])
  assert.deepEqual(writes, [])
})

test('filtering to a verified target and moving its rows keeps a temporary peer in its slot', async (t) => {
  const { r, s, prefs, row, ids, writes } = await reorderFixture(t, {
    readPreferences: async (scope) =>
      preferenceView(scope, scope.target === 'west' ? { writable: false, temporary: true, scope: null } : {}),
  })
  r.move(row(west, 'same'), -1)
  await new Promise(setImmediate)
  assert.deepEqual(ids().slice(-3), ['west/same', 'east/same', 'east/other'])
  s.targetFilter.value = 'east'
  await nextTick()
  r.move(row(east, 'other'), -1)
  await new Promise(setImmediate)
  s.targetFilter.value = ''
  await nextTick()
  assert.deepEqual(ids().slice(-3), ['west/same', 'east/other', 'east/same'])
  assert.deepEqual(writes, [[false, [['east', 1, { other: 0, same: 1 }]]]])
  prefs.prune([east])
  assert.equal(prefs.manualRank(row(east, 'other')), 0)
})

test('an incomplete response never applies half a reorder, and a lost target cannot be restored by a late reply', async (t) => {
  for (const lost of [false, true]) {
    const reads = []
    const delayed = Promise.withResolvers()
    const { prefs, row } = await reorderFixture(t, {
      readPreferences: async (v) => {
        reads.push(v.target)
        return preferenceView(v)
      },
      writeSessionOrder: () => delayed.promise,
    })
    const left = row(east, 'pin')
    const right = row(west, 'pin')
    const saved = prefs.reorder([right, left])
    assert.equal(prefs.manualRank(right), 0)
    if (lost) prefs.prune([east])
    delayed.resolve([
      preferenceView(west, { revision: 2, manualRanks: { pin: 0 } }),
      preferenceView(east, { revision: 2, manualRanks: lost ? { pin: 1 } : {} }),
    ])
    assert.equal(await saved, false)
    assert.equal(prefs.manualRank(left), undefined)
    assert.equal(prefs.manualRank(right), undefined)
    assert.equal(prefs.loaded(west), !lost)
    assert.deepEqual(reads, lost ? ['east', 'west', 'east'] : ['east', 'west', 'west', 'east'])
    assert.deepEqual(prefs.busy.value, {})
  }
})

test('batch selection preserves target and lifecycle eligibility; confirmed results alone update the catalog', async (t) => {
  const s = state(t)
  s.preferences.value.east.pins = ['peer']
  s.catalog.value = [
    ready(
      page(east, [
        thread('same', 20),
        thread('peer', 10, { cwd: '/fixture/other' }),
        thread('pending', 5, { needsAttention: true }),
      ]),
    ),
    ready(page(west, [thread('same', 10)])),
  ]
  const applied = [],
    calls = []
  const b = s.scope.run(() =>
    useSessionBatch({
      ...s,
      prefs: { editable: () => true, busy: ref({}), data: (row) => s.preferences.value[row.target] },
      lifecycle: {
        busy: ref(false),
        pendingFor: () => [],
        async submitBatch(rows, action, archived, current, eligible) {
          assert.ok(current())
          assert.ok(rows.every(eligible))
          calls.push({ rows: rows.map(rowKey), action, archived })
          return [
            { threadId: 'same', state: 'confirmed' },
            { threadId: 'peer', state: 'rejected' },
          ]
        },
      },
      canManage: () => true,
      canDelete: () => false,
      lifecycleBatchLimit: () => 10,
      lifecycleScopeAvailable: s.currentRowScope,
      changePreference: async () => false,
      applyLifecycleResult: (row, action) => applied.push([rowKey(row), action]),
      preferenceError: ref(''),
      schedule() {},
      resetOn: [s.filterSelection, s.query],
      closeQuickActions() {},
    }),
  )
  b.batchMode.value = true
  b.batchAction.value = 'delete'
  await nextTick()
  const same = s.currentRow({ ...east, threadId: 'same' })
  assert.equal(b.batchDisabled(same), true)
  b.batchAction.value = 'archive'
  await nextTick()
  b.toggleBatch(same)
  assert.equal(b.batchDisabled(s.currentRow({ ...west, threadId: 'same' })), true)
  assert.equal(b.batchDisabled(s.currentRow({ ...east, threadId: 'pending' })), true)
  assert.deepEqual(
    b.selectableBatch.value.map((row) => row.threadId),
    ['peer', 'same'],
  )
  b.selectBatchRows()
  await b.commitBatch()
  assert.deepEqual(calls, [
    { rows: [rowKey(same), rowKey({ ...east, threadId: 'peer' })], action: 'archive', archived: false },
  ])
  assert.deepEqual(applied, [[rowKey(same), 'archive']])
  assert.equal(b.batchOutcome.value.items[1].state, 'rejected')
  assert.equal(b.batch.value.size, 0)
  s.query.value = 'changed'
  await nextTick()
  assert.equal(b.batchOutcome.value, null)
})

test('management resolves scoped row and revalidates directory reads; no automatic lifecycle submission', async (t) => {
  const s = state(t)
  s.catalog.value = [ready(page(east, [thread('same', 20)]))]
  const row = s.currentRow({ ...east, threadId: 'same' })
  let authorized = true,
    resolveRead,
    resolveBrowse
  let writes = 0
  const selected = ref(row)
  const m = s.scope.run(() =>
    useSessionManagement({
      ...s,
      selected,
      current: ref(row),
      batchBusy: ref(false),
      lifecycle: {
        busy: ref(false),
        pendingFor: () => [],
        async submit() {
          writes++
          return null
        },
        async inspect() {
          return []
        },
      },
      lifecycleScopeAvailable: (scope) => authorized && s.currentRowScope(scope),
      lifecycleCurrent: (scope) => authorized && s.currentRowScope(scope),
      canManage: () => true,
      canDelete: () => true,
      closeQuickActions() {},
      identityCurrent: () => authorized,
      verifyClipboard: async () => false,
      readResumeEndpoint: async () => {
        throw new Error('unused')
      },
      readDirectories: () =>
        new Promise((resolve) => {
          resolveRead = resolve
        }),
      browseDirectories: () =>
        new Promise((resolve) => {
          resolveBrowse = resolve
        }),
      createTargets: ref([{ ...east, label: 'east' }]),
      applyLifecycleResult() {},
      openLifecycleResult() {},
      sameSelection: () => authorized,
      control: ref(null),
      refreshCommandControl: async () => {},
      schedule() {},
    }),
  )
  assert.equal(m.quickActionAllowed(row, 'delete'), true)
  assert.equal(m.quickActionAllowed(row, 'rename'), true)
  m.management.value = { scope: row, archived: false }
  assert.equal(
    m.managementActions.value.some((action) => action.kind === 'archive'),
    false,
  )
  assert.ok(m.managementActions.value.some((action) => action.kind === 'delete' && action.enabled))
  assert.equal(writes, 0)
  const pendingRead = m.directorySource.value.read(east, null, new AbortController().signal)
  const pendingBrowse = m.directorySource.value.browse(
    east,
    { directory: null, cursor: null },
    new AbortController().signal,
  )
  authorized = false
  resolveRead({ ...east, items: [], complete: true, nextCursor: null })
  resolveBrowse({ ...east, items: [], nextCursor: null })
  await assert.rejects(pendingRead, /登录身份已变化/)
  await assert.rejects(pendingBrowse, /登录身份已变化/)
  assert.equal(m.quickActionAllowed(row, 'delete'), false)
  assert.equal(m.quickActionAllowed(row, 'rename'), false)
  s.catalog.value = []
  await nextTick()
  assert.equal(m.management.value, null)
  assert.equal(writes, 0)
})

test('mute hides dock and inline alerts while keeping requests and answer drafts', async (t) => {
  const s = state(t)
  const item = { threadId: 'same', title: 'fixture', pendingKeys: ['question'], pendingCount: 1 }
  const pending = ref([east, west].map((env) => ({ ...env, revision: 1, complete: true, items: [item] })))
  const selected = ref({ ...east, threadId: 'same' })
  const c = s.scope.run(() =>
    useSessionInteractions({
      pending,
      selected,
      appearance: s.appearance,
      canNotify: s.canNotify,
      visibleRows: ref([]),
      archived: ref(false),
      environmentLoaded: ref(true),
      environments: ref([east, west].map((env) => ({ ...env, manageable: true, connection: 'online' }))),
      versions: ref(null),
      label: (target) => target,
      isActive: () => true,
      writeReady: () => true,
      openSession: () => assert.fail('muted interaction opened'),
      commands: { inspectInteractions: async () => false },
      readInteractions: async () => ({
        attached: true,
        permitted: true,
        pending: [{ key: 'question', contextVersion: 'a'.repeat(64) }],
      }),
    }),
  )
  const read = () => c.readInteraction(selected.value, new AbortController().signal, () => true)
  const eastRow = c.visiblePending.value[0]
  const first = await read()
  first.drafts.get('question').values.answer = 'draft'
  assert.equal(c.dockInteractions.value, true)
  s.appearance.value.mutedSessions = [{ target: 'east', threadId: 'same' }]
  await nextTick()
  assert.equal(c.globalPopup(selected.value), false)
  assert.equal(c.interactionStatus(selected.value), 'ready')
  assert.equal(c.dockInteractions.value, false)
  assert.equal(c.activeInteraction.value, undefined)
  assert.deepEqual(
    c.visiblePending.value.map((r) => r.target),
    ['west'],
  )
  assert.deepEqual(
    c.pendingOutsideList.value.map((r) => r.target),
    ['west'],
  )
  // Existing deliveries still need the authoritative keys for both targets.
  assert.deepEqual(
    c.pendingSources.value.map((r) => r.scope.target),
    ['east', 'west'],
  )
  s.appearance.value.autoInteractionPopup = false
  assert.equal(c.activeInteraction.value, undefined)
  c.chooseInteraction(eastRow)
  assert.equal(c.hasAnswerDraft(), true)
  s.appearance.value.mutedSessions = []
  assert.equal(c.activeInteraction.value.target, 'east')
  assert.equal((await read()).drafts.get('question').values.answer, 'draft')
})

test('pending presentation keeps revisions and environments separate; cancellation cannot replace a newer index', async (t) => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const item = { threadId: 'same', title: 'fixture', pendingKeys: ['request'], pendingCount: 1 }
  const index = (env, revision, items = [item], complete = true) => ({ ...env, revision, items, complete })
  const pending = ref([index(east, 3), index(west, 2)])
  const selected = ref({ ...east, threadId: 'same' })
  const versions = ref({ east: { epoch: east.epoch, revision: 3 }, west: { epoch: west.epoch, revision: 2 } })
  const requests = [],
    opened = [],
    forbidden = []
  let writable = true,
    expires = 0,
    writes = 0,
    finishResponse
  const c = scope.run(() =>
    useSessionInteractions({
      pending,
      selected,
      versions,
      visibleRows: ref([]),
      appearance: ref({ ...defaults(), autoInteractionPopup: false }),
      canNotify: () => true,
      archived: ref(false),
      environmentLoaded: ref(true),
      environments: ref(
        [east, west].map((env) => ({ ...env, manageable: true, connection: 'online', label: env.target })),
      ),
      label: (target) => target,
      commands: {
        async inspectInteractions() {
          return false
        },
        async respond() {
          writes++
          return new Promise((resolve) => (finishResponse = resolve))
        },
      },
      readInteractions: async () => {
        throw new Error('unused')
      },
      readPendingIndex: (scope, signal) =>
        new Promise((resolve, reject) => requests.push({ scope, signal, resolve, reject })),
      isActive: () => true,
      identityCurrent: (signal) => !signal?.aborted,
      writeReady: () => writable,
      expire: () => expires++,
      forgetForbidden: (scope) => forbidden.push(scope),
      denyTarget: (target) => forbidden.push(target),
      openSession: (scope) => opened.push(scope.target),
      schedule() {},
    }),
  )
  const e = { ...east, threadId: 'same' },
    w = { ...west, threadId: 'same' }
  assert.equal(c.interactionStatus(e), 'ready')
  assert.equal(c.interactionStatus(w), 'ready')
  c.closeInlineInteraction()
  assert.equal(c.activeInteraction.value, undefined)
  selected.value = w
  assert.equal(c.activeInteraction.value.target, 'west')
  c.chooseInteraction(c.activeInteraction.value)
  assert.deepEqual(opened, ['west'])
  writable = false
  assert.equal(c.interactionStatus(e), 'waiting')
  writable = true
  const older = c.readIndex(east, new AbortController().signal)
  requests.at(-1).resolve(index(east, 2, []))
  c.publishIndex(await older)
  assert.equal(c.interactionStatus(e), 'ready')
  const read = c.refreshChangedPending(east)
  await c.refreshChangedPending(east)
  assert.equal(requests.length, 2)
  const cancelled = requests.at(-1)
  c.cancelPendingReads()
  const old = c.refreshChangedPending(east)
  const replacement = requests.at(-1)
  cancelled.resolve(index(east, 4, []))
  await read
  await c.refreshChangedPending(east)
  assert.equal(requests.at(-1), replacement)
  assert.equal(c.interactionStatus(e), 'ready')
  versions.value.east = { epoch: 'new', revision: 0 }
  c.applyPendingVersions(versions.value, null)
  assert.equal(replacement.signal.aborted, true)
  replacement.resolve(index(east, 5, []))
  await old
  assert.equal(c.interactionStatus(e), 'gone')
  const stale = c.readIndex(west, new AbortController().signal)
  c.denyPendingTarget('west')
  requests.at(-1).resolve(index(west, 3))
  c.publishIndex(await stale)
  assert.equal(c.interactionStatus(w), 'gone')
  const foreign = c.readIndex(west, new AbortController().signal)
  requests.at(-1).resolve(index(east, 5))
  c.publishIndex(await foreign)
  assert.equal(c.interactionStatus(w), 'gone')
  const fresh = c.readIndex(west, new AbortController().signal)
  requests.at(-1).resolve(index(west, 4))
  c.publishIndex(await fresh)
  assert.equal(c.interactionStatus(w), 'ready')
  const beforeRemoval = c.readIndex(west, new AbortController().signal)
  const knownVersions = versions.value
  const withoutWest = { east: knownVersions.east }
  versions.value = withoutWest
  c.applyPendingVersions(withoutWest, knownVersions)
  versions.value = knownVersions
  c.applyPendingVersions(knownVersions, withoutWest)
  requests.at(-1).resolve(index(west, 5))
  c.publishIndex(await beforeRemoval)
  assert.equal(c.interactionStatus(w), 'waiting')
  const restored = c.readIndex(west, new AbortController().signal)
  requests.at(-1).resolve(index(west, 5))
  c.publishIndex(await restored)
  assert.equal(c.interactionStatus(w), 'ready')
  // The historical page finishes after the live revision changes. Its
  // original complete index must not cancel the queued response.
  const count = requests.length
  versions.value.west.revision = 6
  c.publishIndex(await restored)
  assert.equal(c.interactionStatus(w), 'ready')
  assert.equal(requests.length, count + 1)
  requests.at(-1).resolve(index(west, 6, [item], false))
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(c.interactionStatus(w), 'waiting', 'an actual incomplete read still blocks submission')
  assert.equal(writes, 0)
  const beforeDisconnect = c.readIndex(west, new AbortController().signal)
  const disconnectedRequest = requests.at(-1)
  const obsoleteDenial = c.readIndex(west, new AbortController().signal)
  c.disconnectPending()
  requests.at(-1).reject(new ApiError('fixture forbidden', 403))
  const denied = await obsoleteDenial
  assert.equal(c.currentIndexRead(denied, true), false)
  disconnectedRequest.resolve(index(west, 6))
  c.publishIndex(await beforeDisconnect)
  assert.equal(c.interactionStatus(w), 'waiting')
  c.interactionDenied(e, new ApiError('fixture forbidden', 403))
  assert.deepEqual(forbidden, [e])
  c.interactionDenied(e, new ApiError('fixture expired', 401))
  assert.equal(expires, 1)
  assert.equal(writes, 0)
  const afterDisconnect = c.readIndex(west, new AbortController().signal)
  requests.at(-1).resolve(index(west, 7))
  c.publishIndex(await afterDisconnect)
  const request = { key: 'request' }
  const firstResponse = c.respondInteraction(w, request, { choice: 'accept' }, () => true)
  assert.equal(c.responseState(w, request.key), 'submitting')
  assert.equal(c.responseState(e, request.key), undefined)
  await assert.rejects(
    c.respondInteraction(w, request, { choice: 'accept' }, () => true),
    /请先核对/,
  )
  finishResponse({ id: 'op', state: 'confirmed' })
  await firstResponse
  assert.equal(c.responseState(w, request.key), 'confirmed')
  assert.equal(writes, 1)
  requests.at(-1).resolve(index(west, 8, []))
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(c.responseState(w, request.key), undefined)
  const oldDenial = c.refreshChangedPending(west)
  versions.value.west = { epoch: 'replacement', revision: 1 }
  requests.at(-1).reject(new ApiError('obsolete denial', 403))
  await oldDenial
  assert.deepEqual(forbidden, [e])
  const currentDenial = c.refreshChangedPending({ target: west.target, epoch: 'replacement' })
  requests.at(-1).reject(new ApiError('no longer available', 404))
  await currentDenial
  assert.deepEqual(forbidden, [e, west.target])
})

test('interaction snapshot reads share a verified scope and discard replies from an earlier request index', async () => {
  const reads = []
  let version = 'request-a'
  const broker = createInteractionSnapshotReads(
    () => version,
    (scope, signal) => new Promise((resolve, reject) => reads.push({ scope, signal, resolve, reject })),
  )
  const a = { ...east, threadId: 'same' }
  const b = { ...west, threadId: 'same' }
  const ready = () => true
  const cancelled = new AbortController()
  const live = new AbortController()
  const first = broker.read(a, cancelled.signal, ready)
  const second = broker.read(a, live.signal, ready)
  const other = broker.read(b, live.signal, ready)
  assert.equal(reads.length, 2)
  cancelled.abort()
  await assert.rejects(first, { name: 'AbortError' })
  assert.equal(reads[0].signal.aborted, false)
  reads[0].resolve({ pending: [{ key: 'request-a' }] })
  assert.deepEqual(await second, { pending: [{ key: 'request-a' }] })
  version = 'request-b'
  const fresh = broker.read(b, live.signal, ready)
  assert.equal(reads[1].signal.aborted, true)
  reads[1].reject(new ApiError('fixture forbidden', 403))
  await assert.rejects(other, (error) => !(error instanceof ApiError) && /重新核对/.test(error.message))
  reads[2].resolve({ pending: [{ key: 'request-b' }] })
  assert.deepEqual(await fresh, { pending: [{ key: 'request-b' }] })
})

test('operation journals read and write legacy records and keep the target and confirmed result', (t) => {
  const identity = {
    principalId: 'fixture',
    workspaceId: 'space',
    deviceId: 'browser',
    generation: 1,
  }
  const suffix = JSON.stringify(['central', 'fixture', 'space', 'browser'])
  const commandKey = 'codex-rc.unified.operations.' + suffix
  const lifecycleKey = 'codex-rc.lifecycle.' + suffix
  const a = { target: 'east', threadId: 'same', id: 'same-id' }
  const b = { ...a, target: 'west' }
  const create = { ...a, threadId: null }
  const data = new Map([
    [commandKey, JSON.stringify([a, b, create])],
    [lifecycleKey, JSON.stringify([create])],
  ])
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage')
  Object.defineProperty(globalThis, 'sessionStorage', {
    configurable: true,
    value: { getItem: (key) => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) },
  })
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, 'sessionStorage', previous)
    else delete globalThis.sessionStorage
  })
  const commands = useOperationJournal(identity, 'command')
  const lifecycle = useOperationJournal(identity, 'lifecycle')
  assert.deepEqual(commands.pendingFor(a), [a])
  assert.deepEqual(commands.pendingFor(b), [b])
  assert.deepEqual(commands.pendingFor(create), [])
  assert.deepEqual(lifecycle.pendingFor(create), [create])
  assert.deepEqual(useOperationJournal({ ...identity, deviceId: 'other' }, 'command').pendingFor(a), [])
  commands.record(a, { id: a.id, state: 'confirmed' })
  commands.record(a, { id: a.id, state: 'unknown' })
  commands.record(a, { id: a.id, state: 'unknown', reviewed: true })
  assert.equal(commands.recordedFor(a)[0].state, 'confirmed')
  assert.deepEqual(JSON.parse(data.get(commandKey)), [b])
  const reload = useOperationJournal({ ...identity, generation: 2 }, 'command')
  assert.deepEqual(reload.pendingFor(b), [b])
  reload.record(b, { id: b.id, state: 'unknown', reviewed: true })
  assert.deepEqual(reload.pendingFor(b), [])
  assert.equal(reload.recordedFor(b)[0].state, 'unknown')
  assert.equal(reload.recordedFor(b)[0].reviewed, true)
  lifecycle.remember([{ ...a, epoch: 'first' }])
  assert.deepEqual(JSON.parse(data.get(lifecycleKey)), [create, a])
  lifecycle.discard(a, a.id)
  assert.deepEqual(JSON.parse(data.get(lifecycleKey)), [create])
})

test('API v2 retries only short slot waits, within the current login and GET lifetime', async (t) => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { setTimeout } })
  bindSessionDevice('browser')
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
    if (previous) Object.defineProperty(globalThis, 'window', previous)
    else delete globalThis.window
  })
  const adapter = new ApiV2Adapter()
  const calls = []
  let seconds = null
  t.mock.method(globalThis, 'fetch', async (_path, options) => {
    calls.push(options.method)
    return Response.json(
      { code: 'HTTP_429', detail: 'busy' },
      { status: 429, headers: seconds ? { 'Retry-After': seconds } : {} },
    )
  })
  const ctl = new AbortController()
  const busy = (e) => e instanceof ApiError && e.status === 429
  await assert.rejects(adapter.readPendingIndex(east, ctl.signal, assert.fail), busy)
  seconds = '60'
  await assert.rejects(adapter.readPendingIndex(east, ctl.signal, assert.fail), busy)
  seconds = '1'
  await assert.rejects(
    adapter.readPendingIndex(east, ctl.signal, () => ctl.abort()),
    { name: 'AbortError' },
  )
  await assert.rejects(
    adapter.readPendingIndex(east, new AbortController().signal, () => bindSessionDevice('other-browser')),
    (e) => e instanceof ApiError && e.status === 409,
  )
  await assert.rejects(
    adapter.submitInteraction(
      { ...east, threadId: 'same' },
      'request',
      { choice: 'accept', contextVersion: 'a'.repeat(64) },
      () => {},
    ),
    busy,
  )
  assert.deepEqual(calls, ['GET', 'GET', 'GET', 'GET', 'POST'])
})

test('API v2 operation adapters reject a mismatched receipt and do not retry the write', async (t) => {
  bindSessionDevice('browser')
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
  })
  const adapter = new ApiV2Adapter()
  const session = { ...east, threadId: 'same' }
  let submittedId
  let receipt
  const onId = (id) => (submittedId = id)
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    const body = JSON.parse(options.body)
    calls.push({ path, body, method: options.method })
    assert.equal(body.operationId, submittedId)
    assert.equal(body.connectionEpoch, session.epoch)
    return Response.json({
      operationId: body.operationId.replaceAll('-', ''),
      targetId: session.target,
      threadId: session.threadId,
      reviewed: false,
      state: 'confirmed',
      ...receipt,
    })
  })
  receipt = { action: 'message', targetId: 'west' }
  await assert.rejects(
    adapter.submitCommand(session, { kind: 'message', text: 'fixture', expectedTurnId: null }, onId),
    /操作记录范围不匹配/,
  )
  receipt = { action: 'message' }
  await assert.rejects(
    adapter.submitInteraction(session, 'request', { choice: 'accept', contextVersion: 'a'.repeat(64) }, onId),
    /操作记录范围不匹配/,
  )
  receipt = { action: 'create', threadId: 'new-thread' }
  const created = await adapter.submitLifecycle(
    { kind: 'create', scope: east, directoryId: 'directory' },
    onId,
  )
  assert.equal(created.resourceId, 'new-thread')
  assert.equal(created.id, submittedId)
  assert.deepEqual(
    calls.map(({ method, path }) => [method, path]),
    [
      ['POST', '/api/v2/targets/east/threads/same/messages'],
      ['POST', '/api/v2/targets/east/threads/same/interactions/request/responses'],
      ['POST', '/api/v2/targets/east/threads'],
    ],
  )
  assert.equal(calls[2].body.cwd, 'directory')
})

test('catalog refresh preserves only the interrupted explicit page depth in the same scope', async (t) => {
  const s = state(t)
  const initial = page(east, [thread('same', 20)], { nextCursor: 'second' })
  const peer = page(west, [thread('same', 10)], { nextCursor: 'peer-second' })
  s.catalog.value = [ready(initial), ready(peer)]
  let allowed = true
  const requests = []
  const p = s.scope.run(() =>
    useSessionPagination({
      classify: catalogFailure,
      ...s,
      readCatalogPage(scope, query, cursor, signal) {
        return new Promise((resolve) => requests.push({ scope, signal, resolve }))
      },
      identityCurrent: (signal) => allowed && !signal?.aborted,
      refreshInProgress: () => false,
      denyTarget() {
        assert.fail('unexpected denial')
      },
      report(error) {
        assert.fail(error.message)
      },
    }),
  )
  const first = p.loadMore(initial)
  p.pausePaginationForRefresh()
  assert.equal(requests[0].signal.aborted, true)
  assert.equal(p.requestedDepth(east), 2)
  assert.equal(p.requestedDepth(west), 1)
  assert.equal(p.requestedDepth({ ...east, epoch: 'next' }), 1)
  allowed = false
  assert.equal(p.requestedDepth(east), 1)
  allowed = true
  s.filter.value = 'loaded'
  assert.equal(p.requestedDepth(east), 1)
  s.filter.value = 'all'
  s.query.value = 'different'
  assert.equal(p.requestedDepth(east), 1)
  s.query.value = ''
  requests[0].resolve(page(east, [thread('late', 1)]))
  await first
  assert.deepEqual(
    s.refs.value.map((row) => row.threadId),
    ['same', 'same'],
  )
  p.finishPaginationRefresh()
  assert.equal(p.requestedDepth(east), 1)
  const second = p.loadMore(initial)
  p.pausePaginationForRefresh()
  p.commitDepths(new Map([[scopeKey(east), 2]]), new Set([scopeKey(east)]))
  requests[1].resolve(page(east, [thread('also-late', 1)]))
  await second
  assert.equal(p.requestedDepth(east), 2)
  assert.equal(p.requestedDepth(west), 1)
})

test('a click arriving during refresh is applied once, only after a healthy same-scope refresh', async (t) => {
  const s = state(t)
  const initial = page(east, [thread('same', 20)], { nextCursor: 'second' })
  s.catalog.value = [ready(initial)]
  let refreshing = true
  const requests = []
  const p = s.scope.run(() =>
    useSessionPagination({
      classify: catalogFailure,
      ...s,
      readCatalogPage(scope, query, cursor, signal) {
        return new Promise((resolve) => requests.push({ scope, cursor, signal, resolve }))
      },
      identityCurrent: (signal) => !signal?.aborted,
      refreshInProgress: () => refreshing,
      denyTarget() {
        assert.fail('unexpected denial')
      },
      report(error) {
        assert.fail(error.message)
      },
    }),
  )
  p.pausePaginationForRefresh()
  s.catalog.value = [ready({ ...initial, nextCursor: null })]
  assert.equal(p.pageable.value[0].nextCursor, 'second', 'Active-only projection retains the button')
  await p.loadMore(initial)
  await p.loadMore(initial)
  assert.equal(requests.length, 0)
  assert.equal(p.requestedDepth(east), 1, 'New explicit continuation does not block the current refresh')
  p.commitDepths(new Map([[scopeKey(east), 2]]), new Set([scopeKey(east)]))
  refreshing = false
  p.finishPaginationRefresh(true)
  assert.equal(requests.length, 0)
  assert.equal(p.pageable.value.length, 0, 'Old cursor not retained after refresh')
  p.clearDepths()
  refreshing = true
  s.catalog.value = [ready(initial)]
  // The target's refresh already consumed its depth, then the click arrived.
  assert.equal(p.requestedDepth(east), 1)
  await p.loadMore(initial)
  const updated = { ...initial, nextCursor: 'fresh-cursor' }
  s.catalog.value = [ready(updated)]
  p.commitDepths(new Map([[scopeKey(east), 1]]), new Set([scopeKey(east)]))
  refreshing = false
  p.finishPaginationRefresh(true)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].cursor, 'fresh-cursor')
  requests[0].resolve(page(east, [thread('history', 1)]))
  await nextTick()
  assert.equal(p.requestedDepth(east), 2)
  p.clearDepths()
  s.catalog.value = [ready(initial)]
  refreshing = true
  await p.loadMore(initial)
  refreshing = false
  p.finishPaginationRefresh(false)
  assert.equal(requests.length, 1)
})

test('manual resume commands preserve the exact target address and raw ID through the target shell', () => {
  const id = "thread 'foo' \\ space $name & exit 9"
  const socket = "/fixture/a 'quoted' path.sock"
  const bash = terminalResumeCommand(id, { kind: 'unix', path: socket })
  const windows = terminalResumeCommand(id, { kind: 'windows-default' })
  const [executable, argv, expected] =
    process.platform === 'win32'
      ? [
          'pwsh',
          [
            '-NoProfile',
            '-NonInteractive',
            '-Command',
            'function codex { ConvertTo-Json -Compress -InputObject @($args) }; ' + windows,
          ],
          ['resume', '--remote', 'unix://', id],
        ]
      : [
          'bash',
          ['-c', 'codex() { printf "%s\\n" "$@"; }; ' + bash],
          ['resume', '--remote', 'unix://' + socket, id],
        ]
  const capture = spawnSync(executable, argv, { encoding: 'utf8' })
  assert.equal(capture.status, 0, capture.stderr || capture.error?.message)
  const received =
    process.platform === 'win32' ? JSON.parse(capture.stdout) : capture.stdout.trimEnd().split('\n')
  assert.deepEqual(received, expected)
  assert.equal(
    terminalResumeCommand('-thread', { kind: 'windows-default' }),
    'codex resume --remote unix:// -- -thread',
  )
  assert.throws(() => terminalResumeCommand('thread', { kind: 'unix', path: 'windows-default' }))
  assert.throws(() => terminalResumeCommand('thread\n', { kind: 'windows-default' }))
})

test('directory names respect Windows drives and literal POSIX backslashes', () => {
  const cwd = 'D:/合成 Project/测试/'
  const display = 'D:\\合成 Project\\测试'
  assert.equal(directoryPath(cwd), display)
  assert.equal(directoryName(cwd), '测试')
  assert.equal(directoryPath('D:/'), 'D:\\')
  assert.equal(directoryName('D:\\'), 'D:\\')
  assert.equal(directoryName('/fixture/a\\b'), 'a\\b')
  assert.equal(directoryName('/'), '/')
  assert.equal(directoryName(''), '')
})

test('directory sort is flat, compares basenames and stays selected across filters', (t) => {
  const s = state(t)
  s.sort.value = 'directory'
  s.catalog.value = [
    ready(
      page(east, [
        thread('z', 20, { cwd: '/a/z' }),
        thread('a', 3, { cwd: 'D:\\workspace\\a' }),
        thread('a-newer', 7, { cwd: 'D:/workspace/a/' }),
        thread('missing', 30, { cwd: '' }),
      ]),
    ),
    ready(page(west, [thread('b', 1, { cwd: '/x/b' })])),
  ]
  const ids = () => s.visibleRows.value.map((row) => row.threadId)
  assert.deepEqual(ids(), ['a-newer', 'a', 'b', 'z', 'missing'])
  assert.deepEqual(
    s.groups.value.map((group) => group.id),
    ['flat'],
  )
  s.targetFilter.value = 'east'
  assert.deepEqual(ids(), ['a-newer', 'a', 'z', 'missing'])
  s.filter.value = 'loaded'
  assert.deepEqual(ids(), ['a-newer', 'a', 'b', 'z', 'missing'])
  s.filter.value = 'archived'
  assert.equal(s.archived.value, true)
  s.sessionFilters.showDevices()
  assert.equal(s.archived.value, false)
  assert.equal(s.sort.value, 'directory')
})

test('only same-account unsent text can be recovered once in the original tab', () => {
  const scope = effectScope()
  const account = ref('verified')
  try {
    const drafts = scope.run(() =>
      useSessionDrafts((ref) => (ref.target === east.target ? account.value : 'other')),
    )
    const original = { ...east, threadId: 'shared' }
    const next = { ...original, epoch: 'next' }
    const other = { ...west, threadId: original.threadId }
    const authorized = new Set([east.target, west.target])
    const versions = { east: { epoch: next.epoch, revision: 1 }, west: { epoch: other.epoch, revision: 1 } }
    drafts.updateDraft(original, 'draft')
    drafts.updateAttachments(original, ['synthetic image'], [{ name: 'synthetic.txt', text: 'data' }])
    drafts.prune(versions, authorized)
    assert.equal(drafts.draft(next), '')
    assert.equal(drafts.recoverable(other), false)
    assert.equal(drafts.recoverable(next), true)
    drafts.recover(next, 'wrong')
    assert.equal(drafts.draft(next), '')
    drafts.recover(next, 'verified')
    assert.equal(drafts.draft(next), 'draft')
    assert.deepEqual(drafts.attachments(next), [])
    assert.deepEqual(drafts.fileAttachments(next), [])
    assert.equal(drafts.recoverable(next), false)
    const later = { ...next, epoch: 'later' }
    drafts.prune({ east: { epoch: later.epoch, revision: 1 } }, authorized)
    account.value = 'changed'
    drafts.observeAccount(later, account.value)
    account.value = 'verified'
    assert.equal(drafts.recoverable(later), false)
    drafts.updateDraft(later, 'revoked')
    drafts.prune({}, new Set())
    drafts.prune(versions, authorized)
    assert.equal(drafts.recoverable(next), false)
    drafts.updateDraft(later, 'sign out')
    drafts.prune(versions, authorized)
    drafts.clear()
    assert.equal(drafts.recoverable(next), false)

    // An unverified account cannot carry text into a new connection epoch.
    account.value = null
    drafts.updateDraft(original, 'unverified')
    drafts.prune(versions, authorized)
    account.value = 'verified'
    assert.equal(drafts.recoverable(next), false)
  } finally {
    scope.stop()
  }
})

const cold = (id, extra = {}) =>
  thread(id, null, { status: 'notLoaded', attached: false, updatedAt: 1, ...extra })
const settled = () => new Promise((resolve) => setTimeout(resolve, 0))

test('input caches keep real live inputs without freezing missing keys or obsolete recency', async (t) => {
  const s = state(t)
  s.sort.value = 'title-asc'
  const project = (row) => {
    s.catalog.value = [ready(page(east, [row]))]
    s.rememberInputTimes(new Set([scopeKey(east)]))
    return s.inputTime(s.refs.value[0])
  }
  assert.equal(project(cold('one')), 0)
  assert.equal(project(cold('one', { recencyAt: 4 })), 4)
  assert.equal(project(cold('one', { recencyAt: 9 })), 9)
  assert.equal(project(thread('one', 15)), 15)
  assert.equal(project(thread('one', null)), 15)
  assert.equal(project(cold('one', { recencyAt: 19 })), 19)
  assert.equal(project(cold('one', { updatedAt: 9000 })), 0)
})

test('unseen cold rows across directories participate in both time orders without bypassing filters or pins', async (t) => {
  const calls = []
  const s = state(t, {
    ...quietTimes,
    async read(row) {
      calls.push(row.threadId)
      if (row.threadId === 'unknown') return { lastMessageAt: null, lastInputAt: null }
      return { lastMessageAt: 90, lastInputAt: 20 }
    },
  })
  s.sort.value = 'title-asc'
  s.targetFilter.value = 'east'
  const rows = [
    thread('live', 30, { lastMessageAt: 40 }),
    cold('indexed', { recencyAt: 10, lastMessageAt: 60 }),
    cold('history', { cwd: '/other' }),
    cold('unknown', { cwd: '/third', updatedAt: 2000 }),
  ]
  s.catalog.value = [
    ready(page(east, rows, { loadedIds: ['live'] })),
    ready(page(west, [cold('filtered')], { loadedIds: [] })),
  ]
  await nextTick()
  assert.deepEqual(calls, [])
  const ids = () => s.visibleRows.value.map((r) => r.threadId)
  const groups = () => s.groups.value.map((g) => g.id)
  s.sort.value = 'recent'
  await settled()
  assert.deepEqual(calls, ['history', 'unknown'])
  assert.deepEqual(ids(), ['live', 'history', 'indexed', 'unknown'])
  assert.deepEqual(groups(), ['flat'])
  s.sort.value = 'oldest'
  assert.deepEqual(ids(), ['indexed', 'history', 'live', 'unknown'])
  s.sort.value = 'message-recent'
  assert.deepEqual(ids(), ['history', 'indexed', 'live', 'unknown'])
  assert.deepEqual(groups(), ['flat'])
  s.sort.value = 'message-oldest'
  assert.deepEqual(ids(), ['live', 'indexed', 'history', 'unknown'])
  assert.deepEqual(groups(), ['flat'])
  s.preferences.value.east.pins = ['history']
  assert.equal(ids()[0], 'history')
  s.refs.value[3].thread.needsAttention = true
  assert.deepEqual(ids().slice(0, 2), ['history', 'unknown'])
  assert.deepEqual(groups(), ['pinned:flat', 'flat'])
  assert.equal(s.refs.value[2].thread.lastMessageAt, undefined, 'catalog is not overwritten')
  await settled()
  assert.deepEqual(calls, ['history', 'unknown'])
})

test('time requests serialize per target, cancel offscreen work and isolate owner, archive, epoch and metadata', async (t) => {
  const owner = ref('first')
  let allowed = true
  const calls = []
  const s = state(t, {
    read(row, archived, signal) {
      return new Promise((resolve) => {
        calls.push({
          row,
          archived,
          signal,
          finish: (time) => resolve({ lastMessageAt: time, lastInputAt: 2 }),
        })
      })
    },
    current: (_row, signal) => allowed && !signal.aborted,
    updating: () => false,
    identityKey: () => owner.value,
  })
  s.sort.value = 'title-asc'
  s.catalog.value = [
    ready(page(east, [cold('same'), cold('peer')], { loadedIds: [] })),
    ready(page(west, [cold('same')], { loadedIds: [] })),
  ]
  const time = (target) =>
    s.visibleRows.value.find((r) => r.target === target && r.threadId === 'same')?.thread.lastMessageAt
  for (const row of s.refs.value) s.clockVisible(row, true)
  await nextTick()
  assert.deepEqual(
    calls.map((c) => c.row.target),
    ['east', 'west'],
  )
  s.clockVisible(s.refs.value[1], false)
  await nextTick()
  assert.equal(calls[0].signal.aborted, false)
  calls[0].finish(10)
  calls[1].finish(20)
  await settled()
  assert.equal(calls.length, 2)
  assert.equal(time('east'), 10)
  assert.equal(time('west'), 20)
  s.clockVisible(s.refs.value[0], false)
  await nextTick()
  s.clockVisible(s.refs.value[0], true)
  await nextTick()
  assert.equal(calls.length, 2)
  s.refs.value[0].thread.updatedAt++
  await nextTick()
  assert.equal(time('east'), undefined)
  allowed = false
  calls[2].finish(30)
  await settled()
  assert.equal(time('east'), undefined)
  allowed = true
  s.refs.value[0].thread.recencyAt = 12
  await nextTick()
  assert.equal(calls.length, 4)
  s.clockVisible(s.refs.value[0], false)
  s.clockVisible(s.refs.value[2], false)
  await nextTick()
  assert.equal(calls[3].signal.aborted, true)
  calls[3].finish(40)
  await settled()
  assert.equal(time('east'), undefined)
  s.clockVisible(s.refs.value[0], true)
  await nextTick()
  calls[4].finish(50)
  await settled()
  assert.equal(time('east'), 50)
  owner.value = 'second'
  await nextTick()
  assert.equal(time('east'), undefined)
  assert.equal(time('west'), undefined)
  s.filter.value = 'archived'
  await nextTick()
  assert.equal(calls[5].signal.aborted, true)
  calls[5].finish(60)
  await settled()
  assert.equal(calls[6].archived, true)
  assert.equal(time('east'), undefined)
  s.catalog.value = [ready(page({ ...east, epoch: 'second' }, [cold('same')], { loadedIds: [] }))]
  s.clockVisible(s.refs.value[0], true)
  await nextTick()
  assert.equal(calls[6].signal.aborted, true)
  calls[6].finish(70)
  await settled()
  assert.equal(calls[7].row.epoch, 'second')
  assert.equal(time('east'), undefined)
  s.scope.stop()
  assert.equal(calls[7].signal.aborted, true)
  calls[7].finish(80)
})

test('time sorting retains all current rows past the cache limit and reuses them on reversal', async (t) => {
  let calls = 0
  const s = state(t, {
    ...quietTimes,
    async read(row) {
      calls++
      return { lastInputAt: null, lastMessageAt: Number(row.threadId) }
    },
  })
  const rows = Array.from({ length: 510 }, (_, i) => cold(String(i + 1), { recencyAt: 1 }))
  s.catalog.value = [ready(page(east, rows, { loadedIds: [] }))]
  await settled()
  assert.equal(calls, 0, 'the default order uses the available native index')
  s.sort.value = 'message-recent'
  await settled()
  assert.equal(calls, 510)
  assert.deepEqual(
    s.visibleRows.value.map((r) => r.thread.lastMessageAt),
    rows.map((r) => Number(r.id)).reverse(),
  )
  s.sort.value = 'message-oldest'
  await settled()
  assert.deepEqual(
    s.visibleRows.value.map((r) => r.thread.lastMessageAt),
    rows.map((r) => Number(r.id)),
  )
  assert.equal(calls, 510)
})

test('offscreen sort changes release pending reads and an on-screen clock does not move manual slots', async (t) => {
  const calls = []
  const s = state(t, {
    ...quietTimes,
    read(row, archived, signal) {
      return new Promise((resolve) => calls.push({ signal, resolve }))
    },
  })
  const rows = [thread('live', 20), cold('unseen'), cold('shown')]
  s.sort.value = 'message-recent'
  s.catalog.value = [ready(page(east, rows, { loadedIds: ['live'] }))]
  await nextTick()
  assert.equal(calls.length, 1)
  s.sort.value = 'manual'
  s.clockVisible(s.refs.value[2], true)
  await nextTick()
  assert.equal(calls[0].signal.aborted, true)
  const previous = s.visibleRows.value.map((r) => r.threadId)
  calls[0].resolve({ lastMessageAt: 99, lastInputAt: 88 })
  await settled()
  calls[1].resolve({ lastMessageAt: 60, lastInputAt: 50 })
  await settled()
  assert.deepEqual(
    s.visibleRows.value.map((r) => r.threadId),
    previous,
  )
  assert.equal(s.visibleRows.value.find((r) => r.threadId === 'shown').thread.lastMessageAt, 60)
  assert.equal(s.visibleRows.value.find((r) => r.threadId === 'unseen').thread.lastMessageAt, undefined)
  s.sort.value = 'recent'
  assert.equal(s.visibleRows.value[0].threadId, 'shown')
  await nextTick()
  assert.equal(calls.length, 3)
  s.refs.value[1].thread.status = 'idle'
  s.refs.value[1].thread.lastMessageAt = 30
  s.refs.value[1].thread.lastInputAt = 25
  await nextTick()
  assert.equal(calls[2].signal.aborted, true)
  calls[2].resolve({ lastMessageAt: 300, lastInputAt: 250 })
  await settled()
  assert.deepEqual(
    s.visibleRows.value.map((r) => r.threadId),
    ['shown', 'unseen', 'live'],
  )
  assert.equal(s.visibleRows.value[1].thread.lastMessageAt, 30)
})

function coordinated(t, source, options = {}) {
  const projection = state(t)
  const loading = ref(true)
  const scope = new AbortController()
  const events = []
  const allowed = new Set([east.target])
  const manageable = new Set(allowed)
  const scopeValid = (row) => allowed.has(row.target) && row.epoch === east.epoch
  const access = { allowed, manageable, scopeValid }
  const identityCurrent = (signal) => !scope.signal.aborted && !signal?.aborted
  const coordinator = projection.scope.run(() =>
    useCatalogCoordinator({
      ...projection,
      projection,
      pending: ref([]),
      source,
      loading,
      identityCurrent,
      refreshInProgress: () => false,
      classify: catalogFailure,
      reason: () => 'fixture',
      versions: ref({ east: { epoch: east.epoch, revision: 1 } }),
      current: ref(null),
      label: (target) => target,
      readIndex: async (row) => {
        events.push('index')
        return { index: { ...row, items: [] } }
      },
      publishIndex: () => events.push('publish'),
      currentIndexRead: () => true,
      clearDeniedTarget(target, targets) {
        targets.delete(target)
        projection.replaceCatalog(target, { kind: 'unavailable', target })
        events.push('denied')
      },
      auth: { revalidateRecovery: async () => true },
      onActive: async () => {
        events.push('active')
        return 'selected'
      },
      onReady: async (_page, _signal, prior) => events.push(['ready', prior]),
      schedule: () => events.push('schedule'),
      unavailable: () => events.push('unavailable'),
      forgetIndex: () => events.push('forget'),
      ...options,
    }),
  )
  return {
    ...projection,
    events,
    loading,
    scope,
    access,
    coordinator,
    read: () => coordinator.readCatalog(access, undefined, scope.signal, identityCurrent),
    ids: () => projection.refs.value.map((row) => row.threadId),
  }
}

// Use the same target-scoped cancellation callback as SessionWorkspace.
function boundDirectory(t, source, options = {}) {
  const projection = useSessionCatalog(
    (target) => target,
    (scope, resetDepth) => suite.coordinator.cancelDirectory(scope, resetDepth),
  )
  const suite = coordinated(t, source, { projection, ...options })
  const oldRow = { ...east, threadId: 'passive' }
  const restored = { ...east, threadId: 'beyond-list' }
  const counterpart = { ...west, threadId: 'passive' }
  projection.catalog.value = [east, west].map((scope) =>
    ready(
      page(
        scope,
        [
          thread('occupied', 90, { terminalSlots: 2 }),
          thread('passive', 80, { status: 'notLoaded', attached: false }),
        ],
        { loadedIds: ['occupied'], nextCursor: 'old-' + scope.target },
      ),
    ),
  )
  return { ...suite, ...projection, oldRow, restored, counterpart }
}

test('W08-019/070/119 retiring a binding removes old page, retained locator and queued continuation immediately', async (t) => {
  let refreshing = true
  const continuations = []
  const s = boundDirectory(
    t,
    {
      readCatalogPage: async (scope, _query, cursor) => {
        continuations.push(cursor)
        return page(scope, [])
      },
    },
    { refreshInProgress: () => refreshing },
  )
  const { coordinator: p } = s
  const outside = await s.restoreRow(
    s.restored,
    async () => page(east, [thread('beyond-list', 100, { terminalSlots: 1 })]),
    () => true,
  )
  assert.ok(outside)
  const old = s.currentRow({ ...east, threadId: 'occupied' })
  const peer = s.currentRow(s.counterpart)
  p.pausePaginationForRefresh()
  await p.loadMore(p.pageable.value.find((row) => row.target === east.target))
  assert.ok(p.paginating.value.has(east.target))
  s.forgetTargetState(east.target)
  assert.equal(old.thread.lastInputAt, undefined)
  assert.equal(old.thread.terminalSlots, undefined)
  assert.equal(outside.thread.lastInputAt, undefined)
  assert.equal(outside.thread.terminalSlots, undefined)
  assert.deepEqual(s.catalog.value[0], { kind: 'loading', target: east.target })
  assert.equal(s.currentRowScope(east), false)
  assert.equal(s.currentRow(s.oldRow), undefined)
  assert.equal(s.currentRow(s.restored), undefined)
  assert.equal(s.restoredRow.value, null)
  assert.equal(p.paginating.value.has(east.target), false)
  assert.deepEqual(
    p.pageable.value.map((row) => row.nextCursor),
    ['old-west'],
  )
  assert.equal(s.currentRow(s.counterpart).thread, peer.thread)
  s.replaceCatalog(east.target, ready(page(east, [thread('new', 1)], { nextCursor: 'new' })))
  refreshing = false
  p.finishPaginationRefresh(true)
  assert.deepEqual(continuations, [])
  assert.equal(s.currentRow(s.restored), undefined)
  assert.equal(s.currentRow(s.oldRow), undefined)
  assert.equal(s.currentRow({ ...east, threadId: 'new' }).thread.lastInputAt, 1)
})

for (const replaced of [true, false]) {
  test(
    'W08-015/032 transient history fallback after ' + (replaced ? 'retiring' : 'keeping') + ' the binding',
    async (t) => {
      const held = Promise.withResolvers()
      const started = Promise.withResolvers()
      let attempts = 0
      const s = boundDirectory(t, {
        readActiveCatalog: async () => page(east, [thread('new-live', 2)]),
        async readTargetCatalog() {
          if (attempts++) return page(east, [thread('passive', 3, { title: 'fresh' })])
          started.resolve()
          return held.promise
        },
      })
      if (replaced) s.forgetTargetState(east.target)
      const load = s.read()
      await started.promise
      const during = s.currentRow(s.oldRow)
      held.reject(new ApiError('temporary', 503))
      const result = await load
      assert.equal(result.pageFailures.length, 1)
      assert.equal(!!during, !replaced)
      assert.equal(!!s.currentRow(s.oldRow), !replaced)
      assert.equal(s.currentRow(s.counterpart).thread.title, 'passive')
      assert.equal(s.currentRow({ ...east, threadId: 'new-live' }).loaded, true)
      assert.deepEqual((await s.read()).pageFailures, [])
      assert.equal(s.currentRow(s.oldRow).thread.title, 'fresh')
    },
  )
}

for (const replaced of [true, false]) {
  test(
    'W08-067/069 completed page depth after ' + (replaced ? 'a binding change' : 'a single row removal'),
    async (t) => {
      const calls = []
      const s = boundDirectory(t, {
        readActiveCatalog: async (target) => page(target === 'east' ? east : west, [thread('live', 3)]),
        readTargetCatalog: async (target) =>
          page(target === 'east' ? east : west, [thread('first', 2)], { nextCursor: 'new-' + target }),
        readCatalogPage: async (scope, _query, cursor) => {
          calls.push(cursor)
          return page(scope.target === 'east' ? east : west, [thread('second', 1)])
        },
      })
      s.access.allowed.add(west.target)
      s.access.manageable.add(west.target)
      const { coordinator: p } = s
      for (const page of [...p.pageable.value]) await p.loadMore(page)
      assert.deepEqual(calls, ['old-east', 'old-west'])
      assert.equal(p.completedDepth(east), 2)
      assert.equal(p.completedDepth(west), 2)
      if (replaced) s.forgetTargetState(east.target)
      else s.removeRow(s.oldRow, true)
      calls.length = 0
      const result = await s.read()
      assert.deepEqual(calls.sort(), replaced ? ['new-west'] : ['new-east', 'new-west'])
      assert.equal(result.completedDepths.get(scopeKey(east)), replaced ? 1 : 2)
      assert.equal(result.completedDepths.get(scopeKey(west)), 2)
      assert.equal(!!s.currentRow({ ...east, threadId: 'second' }), !replaced)
      assert.ok(s.currentRow({ ...west, threadId: 'second' }))
    },
  )
}

for (const end of [
  'history',
  'denied',
  'expired',
  'active',
  'epoch',
  'cancelled',
  'replaced',
  'ineligible',
]) {
  test(
    'W08-010/033 W18-793/794 only a verified second projection can preempt history · ' + end,
    async (t) => {
      const pending = ref([])
      const history = Promise.withResolvers()
      const retry = Promise.withResolvers()
      let attempts = 0,
        historyReads = 0,
        signal
      const live = page(east, [thread('verified', 21)])
      const stored = page(east, [thread('native', 12)])
      const s = coordinated(
        t,
        {
          readActiveCatalog(target, request) {
            assert.equal(target, east.target)
            if (++attempts === 1) return page(east, [])
            signal = request
            return retry.promise
          },
          readTargetCatalog() {
            historyReads++
            return history.promise
          },
        },
        { pending },
      )
      const tip = { ...east, complete: true, items: [{ threadId: 'never-a-row' }] }
      const job = s.read()
      const done = job.then(
        () => true,
        (e) => e,
      )
      await settled()
      assert.equal(historyReads, 1)
      pending.value = [
        { ...tip, epoch: 'stale' },
        { ...tip, target: west.target },
        { ...tip, complete: false },
      ]
      await settled()
      assert.equal(attempts, 1)
      if (end === 'cancelled') s.coordinator.cancelDirectory(east)
      else if (end === 'ineligible') history.resolve(stored)
      await settled()
      pending.value = [tip]
      await settled()
      const skipped = end === 'ineligible' || end === 'cancelled'
      assert.equal(attempts, skipped ? 1 : 2)
      if (end === 'active') {
        retry.resolve(live)
        await settled()
        assert.deepEqual(s.ids(), ['verified'])
        assert.equal(s.events.filter((e) => e === 'active').length, 1)
      } else if (end === 'epoch') {
        retry.resolve({ ...live, epoch: 'replacement' })
        await settled()
        assert.ok(s.events.includes('schedule'))
      } else if (end === 'replaced') {
        s.coordinator.cancelDirectory(east)
        s.replaceCatalog('east', ready(page({ ...east, epoch: 'replacement' }, [thread('kept', 8)])))
      }
      const status = end === 'denied' ? 403 : end === 'expired' ? 401 : 0
      const error = new ApiError('fixture', status)
      if (status) history.reject(error)
      else history.resolve(stored)
      await settled()
      assert.ok(!signal || signal.aborted)
      const cameFirst = await Promise.race([done, Promise.resolve(false)])
      retry.resolve(live)
      await settled()
      assert.equal(cameFirst, status === 401 ? error : true)
      if (status === 403) assert.deepEqual([...s.access.allowed], [])
      const expected =
        status || end === 'cancelled' || end === 'epoch'
          ? []
          : end === 'replaced'
            ? ['kept']
            : end === 'active'
              ? ['verified', 'native']
              : ['native']
      assert.deepEqual(s.ids(), expected)
      pending.value = [tip]
      await settled()
      assert.equal(attempts, skipped ? 1 : 2)
      assert.equal(historyReads, 1)
      assert.equal(s.events.includes('active'), end === 'active')
    },
  )
}
for (const response of ['empty', 'invalidated', 'unauthorized', 'denied', 'current']) {
  test('W08-010/033/112 first incomplete H070 triggers at most one H052 recheck · ' + response, async (t) => {
    const requests = []
    let valid = true
    const s = coordinated(
      t,
      {
        async readActiveCatalog() {
          requests.push('active')
          if (requests.length === 1 || response === 'empty') return page(east, [])
          if (response === 'denied') throw new ApiError('again', 404)
          if (response === 'invalidated') valid = false
          return page(east, [thread('verified', 24)])
        },
        async readTargetCatalog() {
          requests.push('history')
          return page(east, [thread('native', 12)])
        },
      },
      {
        auth: { revalidateRecovery: async () => response !== 'unauthorized' },
        currentIndexRead: () => valid,
        readIndex: async () => ({
          index: { ...east, complete: false, items: [{ attached: false, threadId: 'unverified' }] },
        }),
      },
    )
    await s.read()
    const ready = response === 'current' || response === 'empty'
    assert.deepEqual(requests, ready ? ['active', 'active', 'history'] : ['active', 'active'])
    assert.deepEqual(s.ids(), !ready ? [] : response === 'current' ? ['verified', 'native'] : ['native'])
    assert.equal(s.events.includes('active'), response === 'current')
    assert.equal(s.events.includes('denied'), response === 'denied')
    assert.equal(s.events.includes('schedule'), response === 'invalidated')
  })
}

test('W08-009/010/015/020: publish verified live rows with passive history before the bounded page', async (t) => {
  const pending = Promise.withResolvers(),
    started = Promise.withResolvers(),
    history = Promise.withResolvers()
  const s = coordinated(
    t,
    {
      async readActiveCatalog() {
        s.events.push('readActive')
        return page(east, [thread('live', 21)])
      },
      async readTargetCatalog(_target, query) {
        s.events.push('readHistory')
        started.resolve(query)
        return history.promise
      },
    },
    {
      readIndex: async () => {
        s.events.push('index')
        return pending.promise
      },
    },
  )
  s.catalog.value = [ready(page(east, [thread('stale', 10), cold('saved')], { loadedIds: ['stale'] }))]
  const job = s.read()
  await settled()
  assert.deepEqual(s.events, ['index', 'readActive'])
  assert.deepEqual(s.ids(), ['stale', 'saved'])
  pending.resolve({ index: east })
  assert.deepEqual(await started.promise, { search: '', archived: false })
  assert.deepEqual(s.events, ['index', 'readActive', 'publish', 'active', 'readHistory'])
  assert.equal(s.loading.value, false)
  assert.deepEqual(s.ids(), ['live', 'saved'])
  history.resolve(page(east, [cold('archival')], { nextCursor: 'more', loadedIds: [] }))
  const result = await job
  assert.equal(result.completedDepths.get(scopeKey(east)), 1)
  assert.deepEqual(s.ids(), ['live', 'archival'])
  assert.deepEqual(s.events.slice(-2), ['publish', ['ready', 'selected']])
  assert.equal(s.coordinator.pageable.value[0].nextCursor, 'more')
})

test('W08-012/013/032: archive and search skip the active request and ignore a cancelled history', async (t) => {
  for (const archived of [true, false]) {
    const pending = Promise.withResolvers()
    const s = coordinated(t, {
      async readActiveCatalog() {
        s.events.push('unexpected active')
      },
      async readTargetCatalog(_target, query) {
        s.events.push(query)
        return pending.promise
      },
    })
    if (archived) s.filter.value = 'archived'
    else s.query.value = 'saved'
    const job = s.read()
    s.scope.abort()
    pending.resolve(page(east, [thread('stale', 11)]))
    assert.equal(await job, undefined)
    assert.deepEqual(s.ids(), [])
    assert.deepEqual(s.events, ['index', { archived, search: archived ? '' : 'saved' }])
  }
})

test('W08-033/034/035: denial in the live, pending or saved request revokes only that target', async (t) => {
  for (const part of ['live', 'pending', 'history']) {
    const denied = new ApiError('fixture', 403)
    const s = coordinated(
      t,
      {
        async readActiveCatalog() {
          if (part === 'live') throw denied
          return page(east, [thread('live', 21)])
        },
        async readTargetCatalog() {
          s.events.push('history')
          throw denied
        },
      },
      part === 'pending' ? { readIndex: async () => ({ index: null, error: denied }) } : {},
    )
    s.catalog.value = [ready(page(east, [thread('same', 11)])), ready(page(west, [thread('same', 21)]))]
    await s.read()
    assert.equal(s.events.at(-1), 'denied')
    assert.equal(s.events.includes('history'), part === 'history')
    assert.equal(s.access.allowed.size, 0)
    assert.equal(s.access.manageable.size, 0)
    assert.equal(s.currentRow({ ...east, threadId: 'same' }), undefined)
    assert.equal(s.currentRow({ ...west, threadId: 'same' }).thread.lastInputAt, 21)
  }
})

for (const final of ['denied', 'expired', 'transient', 'new epoch', 'new binding', 'logout']) {
  test('W08-033/035 W18-712 a refused row cannot mask an independent index check · ' + final, async (t) => {
    const index = Promise.withResolvers()
    const live = Promise.withResolvers()
    const row = { ...east, threadId: 'same' }
    const sibling = { ...east, threadId: 'sibling' }
    const initial = page(east, [thread('same', 10), thread('sibling', 20)])
    let targetSignal
    const s = coordinated(
      t,
      {
        readActiveCatalog: () => live.promise,
        readTargetCatalog: assert.fail,
      },
      {
        readIndex: (_, signal) => {
          targetSignal = signal
          return index.promise
        },
      },
    )
    let epoch = east.epoch
    const { scopeValid } = s.access
    s.access.scopeValid = (scope) => scope.epoch === epoch && scopeValid(scope)
    s.catalog.value = [ready(initial)]
    const reading = s.read()
    await settled()
    s.removeRow(row, true, (scope) => s.coordinator.cancelDirectory(scope, false, true))
    assert.equal(targetSignal.aborted, false)
    assert.equal(s.currentRow(row), undefined)
    assert.equal(s.currentRow(sibling).thread.lastInputAt, 20)
    live.resolve(initial)
    await settled()
    if (final === 'new epoch') epoch = 'next'
    if (final === 'new binding') s.coordinator.cancelDirectory(east, true)
    if (final === 'logout') s.scope.abort()
    assert.equal(targetSignal.aborted, final === 'new binding' || final === 'logout')
    const error = new ApiError('fixture', final === 'expired' ? 401 : final === 'transient' ? 503 : 404)
    index.resolve({ index: null, error })
    if (final === 'expired') await assert.rejects(reading, error)
    else await reading
    assert.equal(s.currentRow(row), undefined)
    assert.equal(!!s.currentRow(sibling), final !== 'denied')
    assert.deepEqual(s.events, final === 'denied' ? ['denied'] : [])
  })
}

for (const phase of ['live', 'history', 'continuation', 'index revalidation']) {
  test('W08-032/034: an obsolete denial cannot revoke the next epoch during ' + phase, async (t) => {
    const entered = Promise.withResolvers(),
      finish = Promise.withResolvers()
    const denied = new ApiError('stale fixture', phase === 'live' ? 403 : 404)
    async function rejectAfterRollover() {
      entered.resolve()
      await finish.promise
      throw denied
    }
    const versions = ref({ east: { epoch: east.epoch, revision: 1 } })
    const s = coordinated(
      t,
      {
        readActiveCatalog: phase === 'live' ? rejectAfterRollover : async () => page(east, []),
        readTargetCatalog:
          phase === 'history' ? rejectAfterRollover : async () => page(east, [], { nextCursor: 'more' }),
        readCatalogPage: rejectAfterRollover,
      },
      {
        versions,
        ...(phase === 'index revalidation'
          ? {
              readIndex: async () => ({ index: null, error: denied }),
              auth: {
                async revalidateRecovery() {
                  entered.resolve()
                  await finish.promise
                  return true
                },
              },
            }
          : {}),
      },
    )
    if (phase === 'index revalidation') s.query.value = 'saved'
    if (phase === 'continuation')
      s.coordinator.commitDepths(new Map([[scopeKey(east), 2]]), new Set([scopeKey(east)]))
    s.access.scopeValid = (row) =>
      s.access.allowed.has(row.target) && versions.value[row.target].epoch === row.epoch
    const job = s.read()
    await entered.promise
    const fresh = { ...east, epoch: 'new' }
    versions.value.east.epoch = fresh.epoch
    s.catalog.value = [ready(page(fresh, [thread('same', 31)]))]
    finish.resolve()
    await job
    assert.equal(s.events.includes('denied'), false)
    assert.equal(s.access.allowed.has('east'), true)
    assert.equal(s.access.manageable.has('east'), true)
    assert.equal(s.currentRow({ ...fresh, threadId: 'same' }).thread.lastInputAt, 31)
  })
}

test('W08-033/034: initial denial before any WSS version still revokes access', async (t) => {
  for (const phase of ['live', 'history']) {
    const denied = async () => {
      throw new ApiError('first read', 403)
    }
    const s = coordinated(
      t,
      { readActiveCatalog: denied, readTargetCatalog: denied },
      { versions: ref(null) },
    )
    if (phase === 'history') s.query.value = 'saved'
    await s.read()
    assert.deepEqual(s.events, ['denied'])
    assert.equal(s.access.allowed.size, 0)
    assert.equal(s.access.manageable.size, 0)
  }
})

test('W08-034: a late loadMore denial respects the latest catalog scope', async (t) => {
  const result = Promise.withResolvers()
  const s = coordinated(
    t,
    { readCatalogPage: async () => result.promise },
    { denyTarget: () => s.events.push('denied') },
  )
  const initial = page(east, [cold('shared')], { nextCursor: 'more' })
  s.catalog.value = [ready(initial)]
  const job = s.coordinator.loadMore(initial)
  assert.equal(s.coordinator.paginating.value.has('east'), true)
  const current = { ...east, epoch: 'new' }
  s.catalog.value = [ready(page(current, [thread('shared', 46)]))]
  result.reject(new ApiError('late continuation', 404))
  await job
  assert.deepEqual(s.events, [])
  assert.equal(s.currentRow({ ...current, threadId: 'shared' }).thread.lastInputAt, 46)
  assert.equal(s.coordinator.paginating.value.size, 0)
})

test('W08-032/112: cancellation or rejected recovery while verifying the index stops the saved read', async (t) => {
  for (const revoked of [false, true]) {
    const verifying = Promise.withResolvers(),
      reply = Promise.withResolvers()
    const s = coordinated(
      t,
      {
        async readActiveCatalog() {
          return page(east, [thread('live', 21)])
        },
        async readTargetCatalog() {
          s.events.push('unexpected history')
          return page(east, [])
        },
      },
      {
        auth: {
          revalidateRecovery: async () => {
            verifying.resolve()
            return reply.promise
          },
        },
      },
    )
    const job = s.read()
    await verifying.promise
    if (revoked) s.scope.abort()
    reply.resolve(revoked)
    await job
    assert.deepEqual(s.events, ['index'])
    assert.deepEqual(s.ids(), [])
  }
})

test('refresh prioritizes the selection, bounds workers and stops stale queued reads', async () => {
  const gate = Promise.withResolvers()
  const started = []
  let current = true
  const job = runCatalogRefresh(
    new Set(['a', 'b', 'c', 'd', 'd']),
    'd',
    () => current,
    async (target) => {
      started.push(target)
      await gate.promise
    },
  )
  assert.deepEqual(started, ['d', 'a', 'b'])
  current = false
  gate.resolve()
  await job
  assert.deepEqual(started, ['d', 'a', 'b'])
})

test('a late continuation cannot publish or fetch its next cursor after scope loss', async () => {
  const start = page(east, [], { nextCursor: '1' })
  const gate = Promise.withResolvers()
  let current = true
  let calls = 0
  const job = continueCatalog(
    start,
    3,
    async () => {
      calls++
      return gate.promise
    },
    () => assert.fail('late page'),
    () => current,
  )
  current = false
  gate.resolve(page(east, [thread('late', 1)], { nextCursor: '2' }))
  await job
  assert.equal(calls, 1)
  await assert.rejects(
    continueCatalog(
      start,
      2,
      async () => page(west, []),
      () => assert.fail('foreign page'),
      () => true,
    ),
    /分页已变化/,
  )
})

test('attachment removal is isolated by connection, thread and attachment kind', (t) => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const drafts = scope.run(() => useSessionDrafts(() => 'account'))
  const a = { ...east, threadId: 'shared' },
    b = { ...west, threadId: 'shared' }
  for (const row of [a, b]) {
    drafts.updateAttachments(row, ['image'], [{ name: 'fixture.txt', content: 'test' }])
  }
  drafts.removeAttachment(a, 0, false)
  assert.equal(drafts.fileAttachments(a).length, 0)
  assert.equal(drafts.attachments(a).length, 1)
  drafts.removeAttachment(a, 0, true)
  assert.equal(drafts.attachments(a).length, 0)
  assert.equal(drafts.attachments(b).length, 1)
  assert.equal(drafts.fileAttachments(b).length, 1)
  const original = drafts.freeze(b)
  assert.equal(original.restore(), true)
  drafts.updateDraft(a, 'unsent')
  const inFlight = drafts.freeze(a)
  assert.equal(drafts.hasDraft(), true)
  scope.stop()
  assert.equal(drafts.hasDraft(), false)
  assert.equal(inFlight.restore(), false)
})

test('empty new sessions use creation time only in recent orders, below attention and pins', (t) => {
  const s = state(t)
  s.preferences.value.east.pins = ['pin']
  s.catalog.value = [
    ready(
      page(east, [
        thread('old', 10, { lastMessageAt: 10 }),
        thread('unknown', null, { updatedAt: 999 }),
        thread('first', null, { initialCreatedAt: 20 }),
        thread('second', null, { initialCreatedAt: 21, cwd: '/fixture/new' }),
        thread('pin', 2, { lastMessageAt: 2 }),
        thread('attention', 1, { needsAttention: true }),
      ]),
    ),
  ]
  const ids = () => s.visibleRows.value.map((r) => r.threadId)
  for (const mode of ['recent', 'message-recent']) {
    s.sort.value = mode
    assert.deepEqual(ids(), ['pin', 'attention', 'second', 'first', 'old', 'unknown'])
    assert.deepEqual(
      s.groups.value.flatMap((group) => group.rows),
      s.visibleRows.value,
    )
  }
  s.sort.value = 'message-oldest'
  assert.equal(ids()[2], 'old')
  s.sort.value = 'message-recent'
  s.catalog.value[0].page.rows[0].lastMessageAt = 22
  assert.equal(ids()[2], 'old')
})

test('target read scheduling reserves interactive capacity, releases on cancel and isolates targets', async () => {
  const { reserveRead } = await vite.ssrLoadModule('/src/adapters/http/readSlots.ts')
  const base = '/api/v2/targets/east/'
  const path = base + 'threads/id/transcript'
  assert.equal(reserveRead(base + 'pending'), undefined)
  assert.equal(reserveRead(base + 'active-threads'), undefined)
  assert.equal(reserveRead(base + 'operations'), undefined)
  const one = await reserveRead(path),
    two = await reserveRead(path)
  let background = false
  const low = reserveRead(base + 'limits').then((release) => {
    background = true
    return release
  })
  const three = await reserveRead(base + 'threads/id/interactions')
  const controller = new AbortController()
  const cancelled = reserveRead(path, controller.signal)
  controller.abort()
  await assert.rejects(cancelled, { name: 'AbortError' })
  const other = await reserveRead('/api/v2/targets/west/threads')
  other()
  one()
  await Promise.resolve()
  assert.equal(background, false)
  two()
  const release = await low
  release()
  three()
})

test('realtime: a pending selection cannot cross identity replacement or reopen a retired connection', async () => {
  const scope = effectScope()
  const auth = { principalId: 'test', deviceId: 'device', generation: 1, workspaceId: null }
  const selected = ref({ ...east, threadId: 'shared' })
  const archived = ref(false)
  const visible = ref(true)
  const frames = []
  const observations = []
  let opens = 0,
    closes = 0,
    receive,
    current = true
  const port = {
    subscribe(identity, callback) {
      assert.equal(identity, auth)
      opens++
      receive = callback
      return {
        close() {
          closes++
        },
        selectTranscript: (...args) => frames.push(args),
      }
    },
  }
  const subscription = scope.run(() =>
    useTranscriptSubscription({
      selected,
      archived,
      visible: () => visible.value,
      syncMode: (_, hint) => observations.push(hint.mode),
      acceptLive: (event) => {
        observations.push(event.scope.target)
        return false
      },
      clearLive: () => observations.push('clear'),
    }),
  )
  const runtime = useWorkspaceRealtime(port, auth, subscription, {
    selected,
    versions: ref(null),
    catalog: ref([]),
    identityCurrent: () => current,
    refreshMutes: () => observations.push('mutes'),
  })
  runtime.start()
  runtime.start()
  const active = selected.value
  const event = { kind: 'transcript', scope: active, reset: true, turns: [], collaboration: { mode: 'plan' } }
  assert.deepEqual(frames, [[active, false, false]])
  receive(event)
  assert.deepEqual(observations.splice(0), ['plan', 'east', 'clear'])
  assert.deepEqual(frames.at(-1), [active, false, true])
  subscription.toggleExecution()
  await nextTick()
  assert.deepEqual(frames.at(-1), [active, true, false])
  const subscribed = frames.length
  const activity = { id: 'synthetic' }
  receive({ kind: 'transcript', scope: active, reset: false, turns: [], activity })
  assert.deepEqual(subscription.liveActivity.value, activity)
  subscription.clearActivity()
  await nextTick()
  assert.equal(subscription.liveActivity.value, null)
  assert.equal(subscription.showExecution.value, true)
  assert.equal(frames.length, subscribed)
  visible.value = false
  receive(event)
  await nextTick()
  assert.deepEqual(frames.at(-1), [null, false, false])
  selected.value = { ...west, threadId: 'shared' }
  visible.value = true
  receive(event)
  await nextTick()
  assert.deepEqual(frames.at(-1), [selected.value, false, false])
  const before = frames.length
  selected.value = { ...west, threadId: 'other' }
  current = false
  receive({ kind: 'mutes', revision: 1 })
  await nextTick()
  assert.equal(frames.length, before)
  assert.equal(closes, 1)
  runtime.stop()
  runtime.stop()
  current = true
  runtime.start()
  receive(event)
  receive({ kind: 'mutes', revision: 2 })
  assert.deepEqual(observations, [])
  assert.deepEqual([opens, closes], [1, 1])
  scope.stop()
})

for (const status of [409, 422, 503, 'lost', 'incomplete']) {
  test(`settings: ${status} keeps the draft and reconciles exactly once without replay`, async (t) => {
    const { store, calls } = await appearanceFixture(t)
    const open = store.preparePanel()
    calls[0].answer(1, [], { planStageOrder: 'unfinished', chatButtons: ['plan'] })
    await open
    const draft = {
      ...store.appearance.value,
      chatButtons: [],
      chatSwipeLeft: 'menu',
      sessionMenuActions: [],
    }
    const written = store.savePanel(draft)
    await t.waitFor(() => assert.equal(calls.length, 2))
    const { settings } = calls[1].body
    assert.equal(calls[1].body.revision, 1)
    assert.deepEqual(settings.chatButtons, [])
    assert.deepEqual(settings.sessionMenuActions, [])
    assert.equal(settings.sessionMenuOrder.length, 12)
    assert.equal(settings.chatSwipeLeft, 'menu')
    assert.equal(settings.planStageOrder, 'unfinished')
    assert.equal(settings.railPinned, undefined)
    assert.equal(await store.savePanel(draft), false)
    if (status === 'incomplete') calls[1].answer(2, [], { chatSwipeLeft: 'menu' })
    else calls[1].fail(status)
    await new Promise(setImmediate)
    assert.deepEqual(
      calls.map((c) => c.method),
      ['GET', 'PUT', 'GET'],
    )
    assert.equal(store.saving.value, true)
    assert.equal(await store.savePanel(draft), false)
    calls[2].answer(2, [], { chatButtons: ['terminal'] })
    assert.equal(await written, false)
    assert.match(store.syncError.value, status === 409 ? /其他设备/ : /未确认保存/)
    assert.deepEqual(draft.chatButtons, [])
    assert.deepEqual(store.appearance.value.chatButtons, ['terminal'])
    assert.equal(store.saving.value, false)
    assert.equal(await store.savePanel(draft), false)
    assert.equal(calls.length, 3)
  })
}

test('settings: a lower revision or malformed layout cannot replace a confirmed snapshot', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const initial = store.preparePanel()
  calls[0].answer(9, [], { chatButtons: [], planStageOrder: 'unfinished' })
  await initial
  for (const [revision, bad] of [
    [8, { chatButtons: ['plan'] }],
    [10, { chatButtons: null }],
    [11, { chatButtons: ['terminal', 'terminal'] }],
    [11, { planStageOrder: 'invalid' }],
    [11, { sessionMenuOrder: [] }],
    [11, { sessionMenuActions: ['unsafe'] }],
    [11, { chatSwipeLeft: 'invalid' }],
    [-1, {}],
    [1.2, {}],
  ]) {
    const reload = store.preparePanel()
    calls.at(-1).answer(revision, [], bad)
    await reload
    assert.match(store.syncError.value, /同步失败/)
    assert.deepEqual(store.appearance.value.chatButtons, [])
    assert.equal(store.appearance.value.planStageOrder, 'unfinished')
  }
})

for (const source of ['settings read', 'save receipt', 'save recovery']) {
  test(`settings: reconnect during ${source} waits for a new mute snapshot`, async (t) => {
    const { store, calls } = await appearanceFixture(t)
    const scope = { ...east, threadId: 'same' }
    const open = store.preparePanel()
    calls[0].answer(1, [])
    await open
    const reading = source === 'settings read'
    const recovery = source === 'save recovery'
    const pending = reading
      ? store.preparePanel()
      : store.savePanel({ ...store.appearance.value, theme: 'light' })
    await new Promise(setImmediate)
    if (recovery) {
      calls[1].fail('lost')
      await new Promise(setImmediate)
    }

    // The other device muted the session while this device was disconnected.
    // Even a successful reply dispatched before reconnect cannot attest to it.
    const stale = calls.at(-1)
    const reconnect = store.refreshMutes()
    assert.equal(store.canNotify(scope), false)
    stale.answer(reading ? 1 : 2, [], calls[1].body?.settings)
    await new Promise(setImmediate)
    assert.equal(store.canNotify(scope), false)
    const methods = reading ? ['GET', 'GET'] : recovery ? ['GET', 'PUT', 'GET'] : ['GET', 'PUT']
    assert.deepEqual(
      calls.map((c) => c.method),
      [...methods, 'GET'],
    )
    calls.at(-1).answer(3, [{ target: scope.target, threadId: scope.threadId }])
    await Promise.all([pending, reconnect])
    store.retryMutes()
    assert.equal(store.isMuted(scope), true)
    assert.equal(store.canNotify(scope), false)
    assert.equal(store.canNotify({ ...west, threadId: scope.threadId }), true)
    assert.equal(calls.length, methods.length + 1)
  })
}

test('settings: a rejected save and a concurrent E08 share the same readback', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const initial = store.preparePanel()
  calls[0].answer(6, [])
  await initial
  const save = store.savePanel({ ...store.appearance.value, chatButtons: [] })
  await new Promise(setImmediate)
  const peer = store.refreshMutes(7)
  calls[1].fail(409)
  await new Promise(setImmediate)
  assert.equal(calls.length, 3)
  calls[2].answer(7, [], { chatButtons: ['terminal'] })
  await peer
  assert.equal(await save, false)
  assert.match(store.syncError.value, /其他设备/)
  assert.deepEqual(store.appearance.value.chatButtons, ['terminal'])
  assert.deepEqual(
    calls.map((c) => c.method),
    ['GET', 'PUT', 'GET'],
  )
})

test('settings: a failed reconciliation does not retry in HTTP or in a pending revision handler', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const initial = store.preparePanel()
  calls[0].answer(2, [])
  await initial
  const save = store.savePanel(store.appearance.value)
  await new Promise(setImmediate)
  const peer = store.refreshMutes(3)
  calls[1].fail('lost')
  await new Promise(setImmediate)
  calls[2].fail(503)
  await new Promise(setImmediate)
  assert.equal(calls.length, 3)
  assert.equal(await save, false)
  await peer
  assert.match(store.syncError.value, /未确认保存/)
  assert.deepEqual(
    calls.map((c) => c.method),
    ['GET', 'PUT', 'GET'],
  )
  store.retryMutes()
  calls[3].answer(3, [])
  await new Promise(setImmediate)
  assert.equal(store.syncError.value, '')
})

test('settings: a legacy partial snapshot leaves device geometry and new account fields alone', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const initial = store.preparePanel()
  calls[0].answer(1, [], { chatButtons: [], chatSwipeLeft: 'menu', sessionMenuActions: [] })
  await initial
  store.appearance.value.width = 370
  const sync = store.refreshMutes(2)
  calls[1].answer(2, [], { width: 300, theme: 'light', railPinned: true, sessionSort: 'manual' })
  await sync
  assert.deepEqual(store.appearance.value.chatButtons, [])
  assert.deepEqual(store.appearance.value.sessionMenuActions, [])
  assert.equal(store.appearance.value.chatSwipeLeft, 'menu')
  assert.equal(store.appearance.value.width, 370)
  assert.equal(store.appearance.value.theme, 'light')
  assert.equal(store.appearance.value.railPinned, false)
  assert.equal(store.appearance.value.sessionSort, 'recent')
})

test('settings: a late PUT after device replacement never starts a read with the next binding', async (t) => {
  const { store, calls } = await appearanceFixture(t)
  const initial = store.preparePanel()
  calls[0].answer(2, [], { theme: 'dark' })
  await initial
  const save = store.savePanel({ ...store.appearance.value, theme: 'light' })
  await new Promise(setImmediate)
  assert.equal(calls.length, 2)
  bindSessionDevice('second-device')
  bindSessionDevice('browser')
  calls[1].answer(3, [], calls[1].body.settings)
  await new Promise(setImmediate)
  assert.deepEqual(
    calls.map((c) => c.method),
    ['GET', 'PUT'],
  )
  assert.equal(await save, false)
  assert.equal(store.appearance.value.theme, 'dark')
  await store.refreshMutes(4)
  assert.equal(await store.savePanel(store.appearance.value), false)
  assert.equal(calls.length, 2)
})

test('manual order reads one global rank per eligible row and preserves its pin tier', async () => {
  const { sortRows, sections } = await vite.ssrLoadModule('/src/domain/catalog.ts')
  const rows = [east, west].flatMap((s) =>
    ['a', 'b', 'c', 'pending', 'locked'].map((id, i) => ({
      ...s,
      label: s.target,
      thread: thread(id, i + 1, { needsAttention: id === 'pending' }),
    })),
  )
  const eastPrefs = { ...emptyOrganization(), pins: ['a', 'b'] }
  const westPrefs = { ...emptyOrganization(), pins: ['b'] }
  const preference = (r) => (r.target === east.target ? eastPrefs : westPrefs)
  const observed = new Set()
  const ordered = sortRows(
    rows,
    preference,
    (r) => r.thread.lastInputAt,
    'manual',
    (r) => {
      assert.equal(observed.has(r), false)
      observed.add(r)
      return rows.indexOf(r)
    },
    (r) => r.thread.id !== 'locked',
  )
  assert.equal(observed.size, 6)
  const [pinned, ordinary] = sections(ordered, preference)
  assert.deepEqual(pinned.rows, [rows[0], rows[1], rows[6]])
  assert.deepEqual(
    ordinary.rows.filter((row) => observed.has(row)),
    [rows[2], rows[5], rows[7]],
  )
})

test('W09-226–238: invalid H114 receipts publish no partial ranks and refresh only participating scopes', async (t) => {
  const cases = [
    [
      226,
      (_a, b) => {
        b.manualRanks = {}
      },
    ],
    [
      227,
      (_a, b) => {
        b.manualRanks.pin = 0
      },
    ],
    [
      228,
      (a, b) => {
        a.manualRanks.pin = 2
        b.manualRanks.pin = 1
      },
    ],
    [
      229,
      (_a, b) => {
        b.manualRanks.pin = 1.5
      },
    ],
    [
      230,
      (_a, b) => {
        b.manualRanks.pin = Number.MAX_SAFE_INTEGER + 1
      },
    ],
    [
      231,
      (_a, b) => {
        b.target = 'other'
      },
    ],
    [
      232,
      (_a, b) => {
        b.epoch = 'stale'
      },
    ],
    [233, (_a, _b, views) => views.reverse()],
    [234, (_a, _b, views) => views.push(preferenceView({ target: 'extra', epoch: 'other' }))],
    [235, (_a, _b, views) => views.pop()],
    [
      236,
      (_a, b) => {
        b.scope = 'other'
      },
    ],
    [
      237,
      (_a, b) => {
        b.revision = 1
      },
    ],
    [
      238,
      (_a, b) => {
        b.revision = 3
      },
    ],
  ]
  for (const [id, tamper] of cases) {
    const reads = []
    let writes = 0
    const { prefs, row } = await reorderFixture(t, {
      async readPreferences(scope) {
        reads.push(scope.target)
        return preferenceView(scope)
      },
      async writeSessionOrder() {
        writes++
        const views = [
          preferenceView(west, { revision: 2, manualRanks: { pin: 0 } }),
          preferenceView(east, { revision: 2, manualRanks: { pin: 1 } }),
        ]
        tamper(...views, views)
        return views
      },
    })
    reads.length = 0
    const moved = [row(west, 'pin'), row(east, 'pin')]
    assert.equal(await prefs.reorder(moved), false, String(id))
    assert.equal(writes, 1)
    assert.deepEqual(reads, ['west', 'east'])
    assert.deepEqual(moved.map(prefs.manualRank), [undefined, undefined])
    assert.deepEqual(prefs.busy.value, {})
    assert.equal(
      prefs.notices.value[scopeKey(west)],
      [233, 234, 236, 237, 238].includes(id)
        ? '偏好作用域已变化，请重新核对。'
        : '会话排序结果不完整，请刷新。',
      String(id),
    )
  }
})

test('INT-040 W09-241 a save coalesces newer catalog markers without replaying the edit', async (t) => {
  const release = Promise.withResolvers()
  let writes = 0
  let reads = 0
  const prefs = await scopedPreferences(t, {
    async readPreferences(scope) {
      reads++
      return preferenceView(scope, { revision: reads })
    },
    async writePreferences(view) {
      writes++
      await release.promise
      return { ...view, revision: view.revision + 1 }
    },
  })
  await prefs.pull(west, 3)
  const saved = prefs.change(west, (next) => next.pins.push('pin'))
  await prefs.pull(west, 4)
  await prefs.pull(west, 5)
  assert.equal(reads, 1)
  release.resolve()
  assert.equal(await saved, true)
  await new Promise(setImmediate)
  assert.equal(reads, 2)
  await prefs.pull(west, 5)
  assert.equal(reads, 2)
  assert.equal(writes, 1)
})

for (const scenario of ['failed read', 'changed during read', 'retired']) {
  test('INT-040 W09-226/227 invalid ranks reconcile each delivered marker once · ' + scenario, async (t) => {
    const marker = ref({
      west: { epoch: west.epoch, preferencesRevision: 7, revision: 21 },
      east: { epoch: east.epoch, preferencesRevision: 19, revision: 33 },
    })
    const reads = []
    const sent = Promise.withResolvers()
    const release = Promise.withResolvers()
    let writes = 0
    const prefs = await scopedPreferences(
      t,
      {
        async readPreferences(scope) {
          reads.push(scope.target)
          if (writes && scope.target === 'west' && reads.length === 2) {
            sent.resolve()
            await release.promise
            if (scenario === 'failed read') throw new Error('重新读取失败')
          }
          return preferenceView(scope, { manualRanks: { pin: scope.target === 'east' ? 1 : 0 } })
        },
        async writeSessionOrder() {
          writes++
          return [
            preferenceView(east, { revision: 2, manualRanks: { pin: 0 } }),
            preferenceView(west, { revision: 2, manualRanks: {} }),
          ]
        },
      },
      marker,
    )
    const refresh = () =>
      Promise.all([prefs.pull(east, 19), prefs.pull(west, marker.value.west.preferencesRevision)])
    await refresh()
    reads.length = 0
    const change = prefs.reorder([east, west].map((scope) => ({ ...scope, threadId: 'pin' })))
    await sent.promise
    if (scenario !== 'failed read') {
      marker.value.west.preferencesRevision++
      await refresh()
      marker.value.west.preferencesRevision++
      await refresh()
      if (scenario === 'retired') prefs.forgetTarget('west')
    }
    release.resolve()
    assert.equal(await change, false)
    await new Promise(setImmediate)
    assert.deepEqual(reads, scenario === 'changed during read' ? ['east', 'west', 'west'] : ['east', 'west'])
    if (scenario === 'retired') assert.equal(prefs.loaded(west), false)
    else {
      await refresh()
      await refresh()
      assert.deepEqual(reads, ['east', 'west', 'west'])
    }
    assert.equal(writes, 1)
  })
}

for (const timing of ['known', 'before read', 'during read', 'after read', 'other epoch', 'no marker']) {
  test(
    'W09-097/226 H114 recovery remembers only the marker observed at H073 dispatch · ' + timing,
    async (t) => {
      const marker = ref({
        west: { epoch: west.epoch, preferencesRevision: 7, revision: 21 },
        east: { epoch: east.epoch, preferencesRevision: 19, revision: 33 },
      })
      if (timing === 'other epoch') marker.value.west.epoch = 'other'
      if (timing === 'no marker') delete marker.value.west.preferencesRevision
      const reads = []
      const sent = Promise.withResolvers()
      const release = Promise.withResolvers()
      let writes = 0
      const prefs = await scopedPreferences(
        t,
        {
          async readPreferences(scope) {
            reads.push(scope.target)
            if (!writes) return preferenceView(scope)
            sent.resolve()
            await release.promise
            return preferenceView(scope, {
              revision: 2,
              manualRanks: { pin: scope.target === 'west' ? 0 : 1 },
            })
          },
          async writeSessionOrder() {
            writes++
            if (timing === 'before read') marker.value.west.preferencesRevision++
            return [
              preferenceView(west, { revision: 2, manualRanks: { pin: 0 } }),
              preferenceView(east, { revision: 2, manualRanks: {} }),
            ]
          },
        },
        marker,
      )
      const row = (scope) => ({ ...scope, threadId: 'pin' })
      const order = [row(west), row(east)]
      const westRevision = () =>
        marker.value.west.epoch === west.epoch ? (marker.value.west.preferencesRevision ?? 0) : 0
      const refresh = () => Promise.all([prefs.pull(west, westRevision()), prefs.pull(east, 19)])
      await refresh()
      reads.length = 0
      const changed = prefs.reorder(order)
      await sent.promise
      await refresh()
      assert.deepEqual(reads, ['west', 'east'])
      if (timing === 'during read') marker.value.west.preferencesRevision++
      release.resolve()
      assert.equal(await changed, false)
      const message = () => prefs.notices.value[scopeKey(west)]
      assert.equal(message(), '会话排序结果不完整，请刷新。')
      assert.deepEqual(order.map(prefs.manualRank), [0, 1])
      if (timing === 'after read') marker.value.west.preferencesRevision++
      await refresh()
      await refresh()
      if (['during read', 'after read'].includes(timing)) assert.deepEqual(reads, ['west', 'east', 'west'])
      else {
        assert.deepEqual(reads, ['west', 'east'])
        assert.equal(message(), '会话排序结果不完整，请刷新。')
      }
      if (timing === 'no marker') {
        await prefs.pull(west, 0, true)
        assert.deepEqual(reads, ['west', 'east', 'west'])
      }
      assert.equal(writes, 1)
      assert.deepEqual(prefs.busy.value, {})
    },
  )
}

test('W09-239/241: rejected order keeps a newer sort and never reports a failed refresh as confirmed', async (t) => {
  for (const failure of ['read', 'account', 'unsupported']) {
    const gate = Promise.withResolvers()
    let armed = false,
      writes = 0
    const reads = []
    const { prefs, row, r, s } = await reorderFixture(t, {
      async readPreferences(scope) {
        if (!armed) return preferenceView(scope)
        reads.push(scope.target)
        if (failure === 'read' && scope.target === 'east') throw new Error('fixture unavailable')
        if (failure === 'account' && scope.target === 'west') return preferenceView(scope, { scope: 'other' })
        return preferenceView(scope)
      },
      async writeSessionOrder() {
        writes++
        await gate.promise
        throw new ApiError('fixture', failure === 'unsupported' ? 405 : 409)
      },
    })
    armed = true
    r.move(row(east, 'pin'), 1)
    assert.equal(s.sort.value, 'manual')
    const pending = prefs.pendingEdit(east)
    s.sort.value = 'directory'
    gate.resolve()
    assert.equal(await pending, false)
    await nextTick()
    assert.equal(s.sort.value, 'directory')
    assert.equal(writes, 1)
    assert.deepEqual(reads, ['west', 'east'])
    const message = prefs.notices.value[scopeKey(west)]
    if (failure === 'read') {
      assert.doesNotMatch(message, /已刷新/)
      assert.match(message, /回读失败/)
    } else if (failure === 'account') {
      assert.equal(message, '')
      assert.equal(prefs.notices.value[scopeKey(east)], '')
    } else assert.match(message, /不支持/)
  }
})

test('W09-243: H114 accepts a dense 2,000-row permutation and never dispatches duplicate or oversized snapshots', async (t) => {
  const writes = []
  const p = await scopedPreferences(t, {
    async readPreferences(scope) {
      return preferenceView(scope)
    },
    async writeSessionOrder(_pinned, order) {
      writes.push(order)
      return Array.from(order, ([v, positions]) => ({
        ...v,
        revision: v.revision + 1,
        manualRanks: positions,
      }))
    },
  })
  const targets = Array.from({ length: 129 }, (_, i) => ({ target: 'fixture-' + i, epoch: 'e' }))
  const stale = { ...targets[1], epoch: 'other' }
  await Promise.all([...targets, stale].map((scope) => p.pull(scope)))
  const rows = Array.from({ length: 2001 }, (_, i) => ({ ...targets[i % 128], threadId: 'original-' + i }))
  assert.equal(await p.reorder(rows), false)
  assert.match(p.notices.value[scopeKey(rows[0])], /2000/)
  assert.equal(await p.reorder(targets.map((scope) => ({ ...scope, threadId: 'same' }))), false)
  assert.equal(await p.reorder([rows[1], { ...stale, threadId: 'other' }]), false)
  assert.equal(await p.reorder([rows[1], rows[1]]), false)
  assert.equal(writes.length, 0)
  assert.equal(await p.reorder(rows.slice(0, 2000)), true)
  assert.equal(writes.length, 1)
  assert.equal(writes[0].size, 128)
  const ranks = [...writes[0].values()].flatMap((item) => Object.values(item)).sort((a, b) => a - b)
  assert.deepEqual(
    ranks,
    Array.from({ length: 2000 }, (_, i) => i),
  )
})

test('manual ordering refuses a stale or misrouted preference view before a write', async () => {
  const { prepareSessionOrder } = await vite.ssrLoadModule('/src/domain/sessionOrder.ts')
  const rows = [east, west].map((scope) => ({ ...scope, threadId: 'same' }))
  const correct = preferenceView(east)
  for (const wrong of [
    { ...west, epoch: 'old' },
    { target: 'another', epoch: west.epoch },
  ]) {
    const view = preferenceView(wrong)
    assert.equal(
      prepareSessionOrder(rows, (r) => (r.target === east.target ? correct : view)),
      undefined,
    )
  }
})

// FE4.6. These ports are synthetic. A delayed confirmation may arrive after
// selection or permission changes without granting access to the new view.
test('creation: defaults, exact late receipt, and no model or rename replay after a stale selection', async () => {
  const { useSessionCreation } = await vite.ssrLoadModule('/src/features/lifecycle/useSessionCreation.ts')
  const stale = Promise.withResolvers()
  const calls = []
  let current = true,
    authorized = true
  const choice = { directoryId: '/fixture/new', directoryToken: 'choice' }
  const receipt = { action: 'create', resourceId: 'same', state: 'confirmed', id: 'this' }
  const creation = useSessionCreation(
    {
      createTargets: ref([east, west]),
      selectedEnvironment: ref('east'),
      selected: ref(west),
      lifecycleCurrent: () => authorized,
      identityCurrent: () => authorized,
      sameSelection: () => current,
      readCreationModels: () => {
        calls.push('models')
        return stale.promise
      },
      lifecycle: {
        pendingFor: () => [{ id: 'this' }],
        async submit(command, valid, eligible) {
          calls.push(command)
          assert.ok(valid() && eligible())
          current = false
          return receipt
        },
        async inspect(subject, valid) {
          assert.equal(valid(), true)
          calls.push(subject)
          return [{ ...receipt, id: 'other', resourceId: 'wrong' }, receipt]
        },
      },
      openLifecycleResult: (scope, result) => calls.push([scope, result.resourceId]),
      refreshCommandControl: () => calls.push('refresh'),
      applyModel: () => calls.push('settings'),
    },
    ref(''),
  ).value
  assert.equal(creation.initialTarget, 'east')
  assert.deepEqual(creation.pending(east), ['this'])
  const ctl = new AbortController()
  const first = creation.models(east, ctl.signal)
  authorized = false
  stale.resolve({ available: true, items: [] })
  await assert.rejects(first, /登录身份已变化/)
  await assert.rejects(creation.models(east, ctl.signal), /登录身份已变化/)
  assert.deepEqual(calls, ['models'])
  authorized = true
  await creation.create(east, choice, '显式命名', { model: 'fixture' }, () => current)
  assert.deepEqual(calls, ['models', { kind: 'create', scope: east, ...choice }])
  current = true
  await creation.check(east, 'this', () => current)
  assert.deepEqual(calls.slice(2), [{ target: 'east', threadId: null }, [east, 'same']])
})

test('entry: only explicit attach or recovery for the same target, thread and epoch', async (t) => {
  const { useSessionEntry } = await vite.ssrLoadModule('/src/features/lifecycle/useSessionEntry.ts')
  const scope = effectScope()
  t.after(() => scope.stop())
  const selected = ref({ ...east, threadId: 'same' })
  const current = ref({ ...selected.value, loaded: true, thread: thread('same', 1) })
  const control = ref({ thread: { attached: false }, attachmentPending: true })
  const archived = ref(false)
  const pending = ref([])
  const calls = []
  let switchWhileReading = false
  const entry = scope.run(() =>
    useSessionEntry(
      {
        selected,
        current,
        control,
        archived,
        lifecycleCurrent: () => true,
        sameSelection: (row) => rowKey(row) === rowKey(selected.value),
        lifecycle: {
          busy: ref(false),
          pendingFor: () => pending.value,
          async submit(command, valid, eligible) {
            assert.equal(command.kind, 'resume')
            assert.ok(valid() && eligible())
            calls.push(rowKey(command.scope))
            if (switchWhileReading) selected.value = { ...west, threadId: 'same' }
            return { state: 'confirmed', action: 'resume', resourceId: 'same' }
          },
        },
        refreshCommandControl: async (force) => calls.push(['refresh', force]),
        openLifecycleResult: (row, _, id) => calls.push(['open', rowKey(row), id]),
        schedule() {},
      },
      ref(''),
    ),
  )
  const key = rowKey(selected.value)
  assert.ok(entry.sessionSyncing.value)
  await entry.enterSession()
  assert.deepEqual(calls, [])
  control.value.attachmentPending = false
  current.value.thread.attached = false
  current.value.thread.planReleasePending = true
  assert.ok(entry.releaseNote.value)
  assert.equal(entry.sessionEntry.value, null)
  current.value.thread.planReleasePending = false
  assert.equal(entry.sessionEntry.value.action, 'attach')
  assert.deepEqual(calls, [])
  await entry.enterSession()
  assert.deepEqual(calls, [key, ['refresh', true]])
  current.value.loaded = false
  current.value.thread.status = 'notLoaded'
  current.value.thread.pendingUncertain = true
  assert.equal(entry.sessionEntry.value, null)
  current.value.thread.pendingUncertain = false
  archived.value = true
  assert.equal(entry.sessionEntry.value, null)
  archived.value = false
  assert.equal(entry.sessionEntry.value.action, 'resume')
  pending.value = [{ id: 'pending' }]
  await entry.enterSession()
  assert.equal(calls.length, 2)
  pending.value = []
  await entry.enterSession()
  assert.deepEqual(calls.slice(2), [key, ['open', key, 'same']])
  switchWhileReading = true
  await entry.enterSession()
  assert.deepEqual(calls.slice(4), [key])
})

for (const change of ['authorization and identity', 'query changed and restored']) {
  test('batch: invalidate pending preflight after ' + change, async (t) => {
    const s = state(t)
    s.catalog.value = [
      ready(page(east, [thread('same', 3), thread('peer', 2)])),
      ready(page(west, [thread('same', 1)])),
    ]
    const calls = [],
      applied = []
    const held = Promise.withResolvers()
    let authorized = true
    const b = s.scope.run(() =>
      useSessionBatch({
        ...s,
        prefs: { editable: () => true, busy: ref({}) },
        lifecycle: {
          busy: ref(false),
          pendingFor: () => [],
          batches: ref(new Map()),
          async submitBatch(rows, action, archived, current, eligible) {
            calls.push([action, ...rows.map(rowKey)])
            await held.promise
            if (!current() || !rows.every(eligible)) throw new Error('已失效')
            return rows.map((row) => ({ threadId: row.threadId, state: 'confirmed' }))
          },
        },
        canManage: () => true,
        canDelete: () => authorized,
        lifecycleBatchLimit: () => 20,
        lifecycleScopeAvailable: s.currentRowScope,
        changePreference: async (row) => {
          calls.push(['preference', rowKey(row)])
          return true
        },
        applyLifecycleResult: (row, action) => applied.push([action, rowKey(row)]),
        preferenceError: ref(''),
        schedule() {},
        resetOn: [s.filterSelection, s.query],
        closeQuickActions() {},
      }),
    )
    const row = s.currentRow({ ...east, threadId: 'same' })
    b.batchMode.value = true
    await nextTick()
    b.toggleBatch(row)
    assert.equal(b.batch.value.size, 1)
    b.batchMode.value = false
    await b.commitBatch()
    assert.deepEqual(calls, [])
    b.batchMode.value = true
    b.batchAction.value = 'delete'
    await nextTick()
    b.toggleBatch(row)
    const pending = b.commitBatch()
    assert.equal(b.batchBusy.value, true)
    await b.commitBatch()
    assert.deepEqual(calls, [['delete', rowKey(row)]])
    if (change === 'query changed and restored') {
      s.query.value = 'another search'
      await nextTick()
      s.query.value = ''
      await nextTick()
      assert.equal(b.batch.value.size, 0)
    } else {
      authorized = false
      s.catalog.value = [ready(page(west, [thread('same', 1)]))]
    }
    held.resolve()
    await pending
    assert.deepEqual(applied, [])
    assert.equal(b.batchBusy.value, false)
    assert.equal(b.batchOutcome.value, null)
    assert.equal(b.batch.value.size, 0)
  })
}

test('batch: invalid per-item receipts cannot settle even one member', async () => {
  const { batchResults } = await vite.ssrLoadModule('/src/adapters/operationReceipts.ts')
  const batchId = crypto.randomUUID()
  const items = ['same', 'peer'].map((threadId) => ({ threadId, operationId: crypto.randomUUID() }))
  const batch = { ...east, action: 'archive', batchId, items }
  const receipt = {
    targetId: 'east',
    epoch: east.epoch,
    action: 'archive',
    batchId,
    items: items.map((item, i) => ({ ...item, reviewed: false, state: i ? 'unknown' : 'confirmed' })),
  }
  assert.deepEqual(
    batchResults(batch, receipt).map((i) => [i.threadId, i.state]),
    [
      ['same', 'confirmed'],
      ['peer', 'unknown'],
    ],
  )
  for (const mismatch of [
    { targetId: 'west' },
    { epoch: 'old' },
    { action: 'delete' },
    { batchId: crypto.randomUUID() },
    { items: [] },
    { items: [...receipt.items].reverse() },
    ...[
      { state: 'unexpected' },
      { operationId: crypto.randomUUID() },
      { reviewed: 1 },
      { threadId: 'same' },
    ].map((fields) => ({
      items: [receipt.items[0], { ...receipt.items[1], ...fields }],
    })),
  ])
    assert.throws(() => batchResults(batch, { ...receipt, ...mismatch }), /范围不匹配|无法核验|回执不完整/)
})

for (const state of [
  'pending',
  'skipped',
  'submitting',
  'confirmed',
  'rejected',
  'unknown',
  'awaiting_confirmation',
]) {
  test('W10-161: validate the entire batch before settling a member · ' + state, async () => {
    const { batchResults } = await vite.ssrLoadModule('/src/adapters/operationReceipts.ts')
    const items = ['first', 'second'].map((threadId) => ({ threadId, operationId: crypto.randomUUID() }))
    const batch = { ...east, action: 'archive', batchId: crypto.randomUUID(), items }
    const parse = (reviewed) =>
      batchResults(batch, {
        targetId: east.target,
        epoch: east.epoch,
        batchId: batch.batchId,
        action: batch.action,
        items: [
          { ...items[0], state: 'confirmed', reviewed: false },
          { ...items[1], state, reviewed },
        ],
      })
    if (state === 'awaiting_confirmation') assert.throws(() => parse(false), /无法核验/)
    else assert.equal(parse(false)[1].state, state)
    if (state === 'unknown') assert.equal(parse(true)[1].reviewed, true)
    else assert.throws(() => parse(true), /无法核验/)
  })
}

test('W15-095,098,108: a changed account cannot read or submit a stale draft before discard runs', () => {
  const scope = effectScope()
  try {
    const account = ref('first')
    const drafts = scope.run(() => useSessionDrafts(() => account.value))
    const row = { ...east, threadId: 'same' }
    drafts.updateDraft(row, 'only first')
    drafts.updateAttachments(row, ['synthetic'], [{ name: 'private.txt', text: 'first' }])
    account.value = 'second'
    assert.equal(drafts.draft(row), '')
    assert.deepEqual(drafts.attachments(row), [])
    assert.deepEqual(drafts.fileAttachments(row), [])
    const { restore, ...payload } = drafts.freeze(row)
    assert.deepEqual(payload, { text: '', images: [], files: [] })
    drafts.updateDraft(row, 'only second')
    assert.equal(restore(), false)
    assert.equal(drafts.draft(row), 'only second')
  } finally {
    scope.stop()
  }
})

test('W15-103–108: only publish a checked draft after the scoped read accepts it', async () => {
  const effects = effectScope()
  try {
    const original = { ...east, threadId: 'shared' }
    const row = { ...original, epoch: 'next' }
    const account = ref('verified')
    const selected = ref(row)
    const drafts = effects.run(() => useSessionDrafts(() => account.value))
    drafts.updateDraft(original, 'text')
    drafts.updateAttachments(original, ['synthetic image'], [])
    drafts.prune({ [row.target]: { epoch: row.epoch, revision: 1 } }, new Set([row.target]))
    const observed = []
    const reply = { ...row, scope: account.value }
    let accept = false
    let read = Promise.withResolvers()
    const reader = {
      selected,
      inputVerified: ref(true),
      async scopedRead(scope, signal, fn) {
        const result = await fn(signal)
        if (!accept) throw new Error('changed binding')
        return result
      },
    }
    const port = { readPreferences: () => read.promise }
    const state = effects.run(() =>
      useDraftRecovery(
        drafts,
        reader,
        port,
        () => true,
        () => true,
        (scope, id) => {
          observed.push(id)
          drafts.observeAccount(scope, id)
        },
      ),
    )
    assert.equal(state.canRestoreDraft.value, true)
    const checking = state.restoreDraft()
    read.resolve(reply)
    await checking
    assert.equal(state.draftError.value, 'changed binding')
    assert.deepEqual(observed, [])
    assert.equal(state.restoringDraft.value, false)
    assert.equal(state.draft.value, '')
    accept = true
    read = Promise.withResolvers()
    const late = state.restoreDraft()
    assert.equal(state.draftError.value, '')
    state.draft.value = 'editing'
    read.resolve(reply)
    await late
    assert.equal(state.draft.value, 'editing')
    assert.deepEqual(observed, ['verified'])
    state.draft.value = ''
    await state.restoreDraft()
    assert.equal(state.draft.value, 'text')
    assert.equal(state.draftError.value, '')
    assert.deepEqual(state.images.value, [])
    assert.equal(state.canRestoreDraft.value, false)
    assert.deepEqual(observed, ['verified', 'verified'])

    // Revocation during a new draft must still erase the old account.
    const newer = { ...row, epoch: 'newer' }
    drafts.prune({ [row.target]: { epoch: newer.epoch, revision: 2 } }, new Set([row.target]))
    selected.value = newer
    read = Promise.withResolvers()
    const switched = state.restoreDraft()
    state.draft.value = 'editing again'
    read.resolve({ ...newer, scope: 'other' })
    await switched
    assert.equal(state.draft.value, '')
    assert.equal(state.canRestoreDraft.value, false)
    assert.equal(drafts.hasDraft(), false)
    assert.deepEqual(observed, ['verified', 'verified', 'other'])
  } finally {
    effects.stop()
  }
})

test('W15-105,106: draft recovery failures belong only to the current empty editor', async () => {
  const effects = effectScope()
  try {
    const original = { ...east, threadId: 'draft' }
    const next = { ...original, epoch: 'new' }
    const selected = ref(next)
    const available = ref(true)
    const drafts = effects.run(() => useSessionDrafts(() => 'account'))
    drafts.updateDraft(original, 'previous')
    drafts.prune({ [next.target]: { epoch: next.epoch, revision: 1 } }, new Set([next.target]))
    let requests = 0
    let read
    const state = effects.run(() =>
      useDraftRecovery(
        drafts,
        { selected, inputVerified: ref(true), scopedRead: (s, signal, run) => run(signal) },
        {
          readPreferences: () => {
            requests++
            read = Promise.withResolvers()
            return read.promise
          },
        },
        () => available.value,
        () => true,
        () => assert.fail('An unsuccessful read cannot verify the account'),
      ),
    )
    async function fail(change = () => {}) {
      const count = requests
      const request = state.restoreDraft()
      await state.restoreDraft()
      assert.equal(requests, count + 1)
      change()
      read.reject(new ApiError('synthetic read error', 422))
      await request
      assert.equal(state.restoringDraft.value, false)
    }
    await fail()
    assert.equal(state.draftError.value, 'synthetic read error')
    assert.equal(state.canRestoreDraft.value, true)
    state.draft.value = 'new text'
    state.draft.value = ''
    assert.equal(state.draftError.value, '')
    await fail()
    available.value = false
    available.value = true
    assert.equal(state.draftError.value, '')
    await fail()
    selected.value = { ...next, threadId: 'another' }
    selected.value = next
    assert.equal(state.draftError.value, '')
    await fail(() => (selected.value = { ...next, threadId: 'another' }))
    selected.value = next
    assert.equal(state.draftError.value, '')
    await fail(() => drafts.clear())
    assert.equal(state.canRestoreDraft.value, false)
    assert.equal(state.draftError.value, '')
  } finally {
    effects.stop()
  }
})

test('W15-095/101 W16-002/009: a delayed preference read cannot erase retained attachments', async (t) => {
  const row = { ...east, threadId: 'shared' }
  const selected = ref(row)
  const pending = Promise.withResolvers()
  const view = { ...east, scope: 'same-account', revision: 2, writable: true, data: emptyOrganization() }
  let reads = 0
  let clicks = 0
  const input = markRaw({ click: () => clicks++ })
  const renderer = createRenderer({ createElement: () => input, insert() {}, remove() {} })
  let prefs, drafts, editor
  const app = renderer.createApp({
    setup() {
      prefs = useScopedPreferences(
        { readPreferences: () => (++reads === 1 ? view : pending.promise) },
        catalogFailure,
      )
      drafts = useSessionDrafts(prefs.accountScope)
      editor = useAttachments(
        drafts,
        {},
        selected,
        ref(false),
        { canSend: ref(true), busy: ref(false), checking: ref(false) },
        ref(false),
        (scope) => scope === selected.value,
        () => undefined,
      )
      return () => h('input', { ref: 'picker' })
    },
  })
  app.mount({})
  t.after(() => app.unmount())
  await prefs.pull(row)
  const files = [{ name: 'saved.txt', content: 'saved' }]
  drafts.updateAttachments(row, ['saved-image'], files)
  drafts.updateDraft(row, 'unsent')

  // The connection is still manageable. Control recovers before account preferences.
  selected.value = null
  prefs.prune([])
  drafts.prune({}, new Set([east.target]))
  const recheck = prefs.pull(row)
  selected.value = { ...row }
  assert.equal(drafts.hiddenInput(row), true)
  editor.chooseAttachment()
  assert.equal(clicks, 0)
  editor.pasteFiles([new File(['next'], 'next.txt')])
  assert.equal(editor.attachmentReading.value, false)
  editor.removeAttachment(0, false)
  pending.resolve(view)
  await recheck
  drafts.observeAccount(row, view.scope)
  assert.equal(drafts.draft(row), 'unsent')
  assert.deepEqual(drafts.attachments(row), ['saved-image'])
  assert.deepEqual(drafts.fileAttachments(row), files)
  editor.chooseAttachment()
  assert.equal(clicks, 1)
})

test('W16-184,189,191,195: late upload progress and receipts cannot report success after cancellation', async () => {
  const scope = effectScope()
  try {
    const pending = Promise.withResolvers()
    const writes = []
    const file = new File(['fixture'], 'first.bin')
    const directory = { cwd: '/fixture/start', version: 'a'.repeat(64) }
    const picked = { value: 'selected', files: [file, file] }
    const panel = scope.run(() =>
      useProjectFileUpload(
        ref({ click() {} }),
        () => ({ ...east, threadId: 'shared' }),
        () => true,
        {
          readProjectDirectory: async () => ({ ...directory }),
          uploadProjectFile(row, item, version, signal, progress) {
            writes.push({ row, item, version, signal, progress })
            return pending.promise
          },
        },
        () => directory,
        () => false,
      ),
    )
    panel.choose()
    panel.selected({ currentTarget: picked })
    assert.equal(picked.value, '')
    await nextTick()
    assert.equal(writes.length, 1)
    assert.equal(writes[0].version, directory.version)
    writes[0].progress(1)
    assert.equal(panel.progress.value, 14)
    panel.stop()
    assert.equal(writes[0].signal.aborted, true)
    writes[0].progress(file.size)
    const progress = panel.progress.value
    pending.resolve({ name: file.name, size: file.size, projectDirectoryVersion: directory.version })
    await nextTick()
    assert.equal(writes.length, 1)
    assert.equal(panel.progress.value, null)
    assert.match(panel.note.value, /已完成 0\/2.*已取消上传/)
    assert.notEqual(progress, 100)
  } finally {
    scope.stop()
  }
})

test('W16-162,178–179,186: an old chooser or batch never uploads into a replacement directory', async () => {
  const scope = effectScope()
  try {
    const row = { ...east, threadId: 'shared' }
    let directory = { cwd: '/fixture/start', version: 'a'.repeat(64) }
    const file = new File(['fixture'], 'first.bin')
    const second = new File(['fixture'], 'second.bin')
    const picked = { value: 'selected', files: [file] }
    const writes = []
    const pending = Promise.withResolvers()
    const panel = scope.run(() =>
      useProjectFileUpload(
        ref({ click() {} }),
        () => row,
        () => true,
        {
          readProjectDirectory: async () => ({ ...directory }),
          uploadProjectFile(subject, item, version) {
            assert.equal(version, directory.version)
            writes.push([subject.threadId, item.name])
            return pending.promise
          },
        },
        () => directory,
        () => false,
      ),
    )
    panel.choose()
    directory = { ...directory, cwd: '/fixture/replacement' }
    panel.selected({ currentTarget: picked })
    await nextTick()
    assert.equal(writes.length, 0)
    panel.offer.value = {
      scope: row,
      items: [file, second].map((file) => ({ file, reason: 'over' })),
      directory,
    }
    panel.confirm()
    await nextTick()
    assert.deepEqual(writes, [['shared', 'first.bin']])
    directory = { ...directory, cwd: '/fixture/another' }
    pending.resolve({ name: file.name, size: file.size, projectDirectoryVersion: directory.version })
    await nextTick()
    assert.deepEqual(writes, [['shared', 'first.bin']])
    assert.equal(panel.progress.value, null)
    assert.match(panel.note.value, /已完成 1\/2.*目录已变化/)
  } finally {
    scope.stop()
  }
})

test('W23-017–018,035: retain only confirmed slot metadata and reject stale instance replacement', async () => {
  const { readTerminalSlots, mergeTerminals } = await vite.ssrLoadModule('/src/domain/terminalStatus.ts')
  const slot = { slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 11 }
  const incoming = [{ ...slot, extension: { unexpected: true } }]
  const rows = readTerminalSlots(incoming)
  incoming[0].state = 'idle'
  assert.deepEqual(rows, [slot])
  assert.equal(readTerminalSlots([slot, slot]), null)
  const ended = { ...slot, state: 'ended' }
  assert.deepEqual(mergeTerminals([ended], [{ ...slot, confirmedAt: 12 }]), [ended])
  assert.deepEqual(mergeTerminals([ended], [{ ...slot, instance: 'b'.repeat(32) }]), [ended])
  const replacement = { ...slot, instance: 'b'.repeat(32), confirmedAt: 12 }
  assert.deepEqual(mergeTerminals([ended], [replacement]), [replacement])
})

function terminalLink() {
  const connections = []
  function socket() {
    const frames = []
    const link = {
      frames,
      readyState: WebSocket.CONNECTING,
      bufferedAmount: 0,
      send(frame) {
        // Keep only frame metadata and byte lengths from this synthetic transport.
        frames.push(typeof frame === 'string' ? JSON.parse(frame) : frame.byteLength)
      },
      close() {
        link.readyState = WebSocket.CLOSED
      },
      activate() {
        link.readyState = WebSocket.OPEN
        link.onopen()
      },
    }
    connections.push(link)
    return link
  }
  const subject = {
    device: 'fixture',
    scope: { ...east, threadId: 'shared', transport: { connect: socket }, pending: { take: socket } },
    slotNumber: 1,
    instance: 'a'.repeat(32),
  }
  const display = []
  const signals = []
  const ready = ref(false)
  const failures = []
  const channel = createTerminalChannel(
    subject,
    { cols: 80, rows: 24, write: (bytes, done) => display.push([bytes.byteLength, done]) },
    ready,
    ref(false),
    (event) => {
      signals.push(event.type)
      ready.value = event.type === 'ready'
    },
    (failure) => {
      failures.push(failure)
      channel.close()
    },
  )
  const establish = (ws) => {
    ws.activate()
    ws.onmessage({
      data: JSON.stringify({
        type: 'ready',
        user: 'fixture',
        host: 'host.invalid',
        port: 22,
        persistent: true,
        slot: 1,
        instances: { 1: 'a'.repeat(32) },
      }),
    })
  }
  return { channel, subject, connections, display, signals, failures, establish, ready }
}

test('W23-040,059,062–063,073,085,145: stale bindings cannot open, write, resize or deliver data', () => {
  for (const change of [
    (subject) => {
      subject.device = 'other'
    },
    ({ scope }) => {
      scope.target = 'other'
    },
    ({ scope }) => {
      scope.threadId = 'another'
    },
    ({ scope }) => {
      scope.epoch = 'another'
    },
  ]) {
    const first = terminalLink()
    first.channel.open(false)
    const [pending] = first.connections
    change(first.subject)
    pending.activate()
    assert.deepEqual(first.failures, ['changed'])
    assert.equal(pending.readyState, WebSocket.CLOSED)
    assert.deepEqual(
      pending.frames.map((f) => f.type),
      ['close'],
    )
    const { channel, subject, connections, display, failures, establish } = terminalLink()
    channel.open(false)
    const [ws] = connections
    establish(ws)
    assert.deepEqual(ws.frames[0], {
      type: 'open',
      targetId: 'east',
      epoch: 'first',
      threadId: 'shared',
      slot: 1,
      instance: subject.instance,
      cols: 80,
      rows: 24,
      pageId: ws.frames[0].pageId,
      defaultDirectory: false,
    })
    assert.match(ws.frames[0].pageId, /^[\da-f-]{36}$/)
    channel.resize({ cols: 90, rows: 25 })
    assert.deepEqual(ws.frames[1], { type: 'resize', cols: 90, rows: 25 })
    change(subject)
    assert.equal(channel.write(new Uint8Array(1)), false)
    assert.equal(channel.control('inspect'), false)
    assert.equal(channel.control('end', subject.instance), false)
    channel.resize({ cols: 91, rows: 25 })
    ws.onmessage({ data: new ArrayBuffer(1) })
    assert.deepEqual(display, [])
    assert.deepEqual(failures, ['changed'])
    assert.deepEqual(
      ws.frames.map((f) => f.type),
      ['open', 'resize', 'close'],
    )
    assert.equal(channel.token(), null)
  }
})

test('W23-070–074,085,149–150: each connection has its own bounded output and never replays input', () => {
  const { channel, connections, display, signals, failures, establish } = terminalLink()
  channel.open(false)
  const [early] = connections
  early.activate()
  early.onmessage({ data: new ArrayBuffer(1) })
  assert.deepEqual(failures, ['capacity'])
  assert.deepEqual(display, [])
  channel.open(false)
  const first = connections.at(-1)
  establish(first)
  assert.equal(channel.write(new Uint8Array(65537)), true)
  assert.deepEqual(first.frames.slice(1), [32768, 32768, 1])
  first.onmessage({ data: new ArrayBuffer(1048576) })
  first.onmessage({ data: new ArrayBuffer(1) })
  assert.deepEqual(failures, ['capacity', 'capacity'])
  assert.equal(channel.token(), null)
  channel.open(false)
  const next = connections.at(-1)
  establish(next)
  first.onmessage({ data: JSON.stringify({ type: 'idle' }) })
  first.onmessage({ data: new ArrayBuffer(1) })
  first.onclose()
  assert.deepEqual(signals, ['ready', 'ready'])
  next.onmessage({ data: new ArrayBuffer(1) })
  display[0][1]()
  assert.deepEqual(
    display.map(([n]) => n),
    [1048576, 1],
  )
  next.bufferedAmount = 1048576
  channel.write(new Uint8Array(1))
  assert.deepEqual(failures, ['capacity', 'capacity', 'capacity'])
  assert.deepEqual(
    next.frames.map((f) => f.type),
    ['open', 'close'],
  )
})

test('W23-042,063,065,101,113: an invalid peer or a different confirmed instance rejects the binding', () => {
  const peer = {
    type: 'ready',
    user: 'fixture',
    host: 'host.invalid',
    port: 22,
    persistent: true,
    slot: 1,
    instances: { 1: 'a'.repeat(32) },
  }
  for (const [change, expected] of [
    [{ user: '' }, 'frame'],
    [{ host: null }, 'frame'],
    [{ port: 0 }, 'frame'],
    [{ port: 65536 }, 'frame'],
    [{ port: 22.1 }, 'frame'],
    [{ slot: 2, instances: { 2: 'a'.repeat(32) } }, 'slot'],
    [{ instances: { 1: 'b'.repeat(32) } }, 'slot'],
  ]) {
    const { channel, connections, signals, failures, ready } = terminalLink()
    channel.open(false)
    const [ws] = connections
    ws.activate()
    ws.onmessage({ data: JSON.stringify({ ...peer, ...change }) })
    assert.deepEqual(failures, [expected])
    assert.deepEqual(signals, [])
    assert.equal(ready.value, false)
    assert.equal(channel.token(), null)
    assert.deepEqual(
      ws.frames.map((f) => f.type),
      ['open', 'close'],
    )
  }
})

test('W18-712 session denial cancels an old continuation, keeps peers and accepts only fresh pages', async (t) => {
  const s = state(t)
  const current = page(east, [thread('same', 20), thread('sibling', 10)], { nextCursor: 'second' })
  const peer = page(west, [thread('same', 5)], { nextCursor: 'second' })
  s.catalog.value = [ready(current), ready(peer)]
  let refreshing = false
  const requests = []
  const p = s.scope.run(() =>
    useSessionPagination({
      classify: catalogFailure,
      ...s,
      readCatalogPage(scope, query, cursor, signal) {
        const gate = Promise.withResolvers()
        requests.push({ scope, signal, ...gate })
        return gate.promise
      },
      identityCurrent: (signal) => !signal?.aborted,
      refreshInProgress: () => refreshing,
      denyTarget: () => assert.fail('unexpected target denial'),
      report: (error) => assert.fail(error.message),
    }),
  )
  const first = p.loadMore(current)
  const other = p.loadMore(peer)
  p.cancelPage(east)
  s.removeRow({ ...east, threadId: 'same' }, true)
  assert.equal(requests[0].signal.aborted, true)
  assert.equal(requests[1].signal.aborted, false)
  const replacement = p.loadMore(p.pageable.value.find((p) => p.target === east.target))
  assert.equal(requests.length, 3)
  requests[0].resolve(page(east, [thread('same', 40)]))
  requests[1].resolve(page(west, [thread('older', 1)]))
  await Promise.all([first, other])
  assert.equal(s.currentRow({ ...east, threadId: 'same' }), undefined)
  assert.equal(s.currentRow({ ...east, threadId: 'sibling' }).thread.lastInputAt, 10)
  assert.equal(s.currentRow({ ...west, threadId: 'same' }).thread.lastInputAt, 5)
  assert.equal(s.currentRow({ ...west, threadId: 'older' }).thread.lastInputAt, 1)
  assert.equal(p.paginating.value.has(east.target), true)
  requests[2].resolve(page(east, [thread('same', 50)], { nextCursor: 'third' }))
  await replacement
  assert.equal(s.currentRow({ ...east, threadId: 'same' }).thread.lastInputAt, 50)
  assert.equal(p.requestedDepth(east), 2)
  const next = p.pageable.value[0]
  const flight = p.loadMore(next)
  p.pausePaginationForRefresh()
  assert.equal(p.requestedDepth(east), 3)
  refreshing = true
  await p.loadMore(next)
  p.cancelPage(east)
  refreshing = false
  p.finishPaginationRefresh(true)
  requests[3].resolve(page(east, [thread('ignored', 0)]))
  await flight
  assert.equal(p.requestedDepth(east), 2)
  assert.equal(requests.length, 4)
  assert.equal(s.currentRow({ ...east, threadId: 'ignored' }), undefined)
})

for (const phase of ['active', 'history', 'locator']) {
  test('W18-712 revocation drops delayed ' + phase + ' results independently of peer reads', async (t) => {
    const gates = { east: Promise.withResolvers(), west: Promise.withResolvers() }
    const visited = []
    const signals = new Map()
    const denied = { ...east, threadId: 'same' }
    const selected = { ...east, threadId: 'sibling' }
    const original = (scope) => page(scope, [thread('same', 1), thread('sibling', 2)])
    async function wait(part, scope, signal) {
      if (part !== phase) return
      signals.set(scope.target, signal)
      await gates[scope.target].promise
    }
    const s = coordinated(
      t,
      {
        async readActiveCatalog(target, signal) {
          const scope = target === 'east' ? east : west
          await wait('active', scope, signal)
          return original(scope)
        },
        async readTargetCatalog(target, _query, signal) {
          const scope = target === 'east' ? east : west
          await wait('history', scope, signal)
          return original(scope)
        },
      },
      {
        async onReady(scope, signal, _early, current) {
          await wait('locator', scope, signal)
          if (current()) visited.push(scope.target)
        },
      },
    )
    s.access.allowed.add(west.target)
    s.access.manageable.add(west.target)
    s.catalog.value = [ready(original(east)), ready(original(west))]
    const old = s.read()
    await settled()
    assert.equal(signals.size, 2)
    s.coordinator.cancelDirectory(denied)
    s.removeRow(denied, true)
    assert.equal(signals.get('east').aborted, true)
    assert.equal(signals.get('west').aborted, false)
    gates.east.resolve()
    gates.west.resolve()
    await old
    assert.equal(s.currentRow(denied), undefined)
    assert.equal(s.currentRow(selected).thread.lastInputAt, 2)
    assert.equal(s.currentRow({ ...denied, target: 'west' }).thread.lastInputAt, 1)
    assert.deepEqual(visited, ['west'])
    await s.read()
    assert.equal(s.currentRow(denied).thread.lastInputAt, 1)
    assert.equal(visited.filter((target) => target === 'east').length, 1)
  })
}

test('refreshing one target preserves the slots of other targets and drops the old epoch', (t) => {
  const s = state(t)
  const slots = () => s.refs.value.map(({ target }) => target)
  s.stageTargets(new Set([east.target, west.target]))
  s.replaceCatalog(east.target, ready(page(east, [thread('shared', 10)])))
  s.replaceCatalog(west.target, ready(page(west, [thread('shared', 20)])))
  assert.deepEqual(slots(), ['east', 'west'])
  const updated = { ...east, epoch: 'second' }
  s.replaceCatalog(east.target, ready(page(updated, [thread('shared', 30)])))
  assert.deepEqual(slots(), ['east', 'west'])
  assert.equal(s.currentRowScope(east), false)
  assert.equal(s.currentRowScope(updated), true)
  assert.equal(s.currentRowScope(west), true)
  s.replaceCatalog(east.target, { kind: 'unavailable', target: east.target })
  assert.deepEqual(slots(), ['west'])
  s.replaceCatalog(east.target, ready(page(updated, [thread('shared', 30)])))
  assert.deepEqual(slots(), ['east', 'west'])
})

test('W08-035 scoped operations require an online managed record for their own target', async () => {
  const { onlineManagedTarget } = await vite.ssrLoadModule('/src/domain/environment.ts')
  const first = { target: east.target, manageable: true, connection: 'online', configRevision: 7 }
  const peer = { ...first, target: west.target }
  assert.equal(onlineManagedTarget([peer], east), undefined)
  for (const invalid of [
    { manageable: false },
    { connection: 'offline' },
    { connection: 'connecting' },
    { connection: 'failed' },
    { connection: 'unknown' },
  ])
    assert.equal(onlineManagedTarget([peer, { ...first, ...invalid }], east), undefined)
  assert.equal(onlineManagedTarget([peer, first], east), first)
})

test('W18-712 adapter checks retain target, epoch, thread and caller failure message', async () => {
  const { matchesEnvironment, checkThread } = await vite.ssrLoadModule('/src/adapters/v2/requests.ts')
  const scope = { ...east, threadId: 'shared' }
  const response = { targetId: east.target, epoch: east.epoch, threadId: scope.threadId }
  assert.equal(matchesEnvironment(scope, response), true)
  checkThread(scope, response)
  for (const different of [{ targetId: west.target }, { epoch: 'later' }, { threadId: 'sibling' }]) {
    const actual = { ...response, ...different }
    assert.equal(matchesEnvironment(scope, actual), 'threadId' in different)
    assert.throws(() => checkThread(scope, actual, '交互请求归属已变化。'), {
      message: '交互请求归属已变化。',
    })
  }
})

// One target's account can change while another target is still refreshing.
// The displayed label cannot identify the author of a history error.
for (const failure of ['none', 'peer', 'replacement']) {
  test('W08-030/032 recheck retains only current history failures · ' + failure, async (t) => {
    const reads = { east: 0, west: 0 }
    const indexReads = { east: 0, west: 0 }
    const firstDone = Promise.withResolvers()
    const releasePeer = Promise.withResolvers()
    const s = coordinated(
      t,
      {
        async readActiveCatalog(target) {
          return page(target === 'east' ? east : west, [thread('live', 1)])
        },
        async readTargetCatalog(target) {
          reads[target]++
          if (target === 'east' && reads.east === 1) throw new ApiError('retired', 503)
          if (target === 'west') await releasePeer.promise
          if (target === 'west' && failure === 'peer') throw new ApiError('peer', 503)
          if (target === 'east' && failure === 'replacement') throw new ApiError('replacement', 503)
          return page(target === 'east' ? east : west, [thread(target + '-fresh', 2)])
        },
      },
      {
        label: () => '同名设备',
        versions: ref({ east: { epoch: east.epoch, revision: 1 }, west: { epoch: west.epoch, revision: 1 } }),
        readIndex: async (scope) => {
          indexReads[scope.target]++
          return { index: scope }
        },
        reason: (cause) => cause.message,
        onReady: async (row, signal) => {
          if (row.target === 'east' && reads.east === 1) firstDone.resolve(signal)
        },
      },
    )
    s.access.allowed.add(west.target)
    s.access.manageable.add(west.target)
    const refresh = s.read()
    const previous = await firstDone.promise
    s.coordinator.cancelDirectory(east)
    s.coordinator.recheckAccount(east)
    assert.equal(previous.aborted, true)
    releasePeer.resolve()
    const result = await refresh
    assert.deepEqual(reads, { east: 2, west: 1 })
    assert.deepEqual(indexReads, reads)
    assert.equal(s.events.includes('schedule'), false)
    assert.equal(s.ids().includes('east-fresh'), failure !== 'replacement')
    assert.equal(s.ids().includes('west-fresh'), failure !== 'peer')
    assert.equal(s.currentRowScope(east), true)
    assert.equal(s.currentRowScope(west), true)
    assert.deepEqual(
      result.pageFailures,
      failure === 'none' ? [] : ['同名设备 · 历史目录暂不可用（' + failure + '）'],
    )
  })
}

// A re-authorized target may reuse both the epoch and the preferences
// revision. A stale GET, CAS reply or cached account cannot own that slot.
async function preferenceBinding(t, overrides = {}) {
  const { useEnvironmentRuntime } = await vite.ssrLoadModule(
    '/src/application/runtime/useEnvironmentRuntime.ts',
  )
  const projection = useSessionCatalog((target) => target)
  const publish = (scope) => projection.replaceCatalog(scope.target, ready(page(scope, [thread('same', 1)])))
  publish(east)
  publish(west)
  const next = [east, west].map(({ target }) => ({
    target,
    label: 'same',
    connection: 'online',
    manageable: true,
    configRevision: 1,
  }))
  const reads = []
  const environment = useEnvironmentRuntime(
    {
      adapter: { listEnvironments: async () => next },
      revalidateRecovery: async () => true,
    },
    projection.forgetTargetState,
    (target) => prefs.forgetTarget(target),
  )
  environment.environments.value = structuredClone(next)
  const access = workspaceAccess(
    {
      async readPreferences(scope, signal) {
        reads.push({ target: scope.target, signal })
        const fresh =
          scope.target === east.target && reads.filter((item) => item.target === east.target).length > 1
        const view = preferenceView(scope, {
          scope: fresh ? 'fresh' : scope.target,
          data: { ...emptyOrganization(), pins: fresh ? [] : ['same'] },
        })
        return overrides.read?.(view, signal) ?? view
      },
      writePreferences: overrides.write ?? assert.fail,
    },
    {
      identityCurrent: (signal) => !signal?.aborted,
      writeReady: () => true,
      currentRowScope: projection.currentRowScope,
      versions: environment.versions,
      observeInputAccount: environment.observeAccount,
    },
  )
  const prefs = await scopedPreferences(t, access.preferences)
  await prefs.pull(west, 1)
  return { prefs, reads, publish, next, environment }
}

for (const reason of ['denial', 'configuration']) {
  test('W08-032/035 ' + reason + ' retires a cached preference revision only for that target', async (t) => {
    const { prefs, reads, publish, next, environment } = await preferenceBinding(t)
    await prefs.pull(east, 1)
    assert.equal(prefs.accountScope(east), 'east')
    if (reason === 'denial') environment.forget(east.target)
    else {
      next[0].configRevision++
      await environment.refresh(new AbortController().signal, () => true)
    }
    assert.equal(prefs.accountScope(east), null)
    assert.equal(prefs.editable(east), false)
    assert.deepEqual(prefs.data(east).pins, [])
    assert.deepEqual(prefs.data(west).pins, ['same'])
    publish(east)
    await prefs.pull(east, 1)
    await prefs.pull(west, 1)
    assert.equal(prefs.accountScope(east), 'fresh')
    assert.equal(prefs.accountScope(west), 'west')
    assert.deepEqual(
      reads.map((item) => item.target),
      ['west', 'east', 'east'],
    )
  })
}

test('W08-032/035 a late preferences GET cannot repopulate a re-authorized scope', async (t) => {
  const old = Promise.withResolvers()
  const { prefs, reads, publish, environment } = await preferenceBinding(t, {
    read: (view) => (view.scope === 'east' ? old.promise : view),
  })
  const first = prefs.pull(east, 1)
  environment.forget(east.target)
  publish(east)
  await prefs.pull(east, 1)
  old.resolve(preferenceView(east))
  await first
  assert.equal(reads[1].signal.aborted, true)
  assert.equal(prefs.accountScope(east), 'fresh')
  assert.deepEqual(prefs.data(east).pins, [])
  assert.equal(prefs.accountScope(west), 'west')
})

test('W08-032/035 a late preferences write cannot confirm or refresh over a replacement', async (t) => {
  const held = Promise.withResolvers()
  let writes = 0
  const { prefs, reads, publish, environment } = await preferenceBinding(t, {
    write: async (scope, data) => {
      writes++
      await held.promise
      return { ...scope, data, revision: scope.revision + 1 }
    },
  })
  await prefs.pull(east, 1)
  const edit = prefs.change(east, (data) => {
    data.pins = ['prior']
  })
  assert.equal(writes, 1)
  environment.forget(east.target)
  publish(east)
  await prefs.pull(east, 1)
  held.resolve()
  assert.equal(await edit, false)
  assert.equal(prefs.accountScope(east), 'fresh')
  assert.deepEqual(prefs.data(east).pins, [])
  assert.equal(prefs.accountScope(west), 'west')
  assert.deepEqual(
    reads.map((item) => item.target),
    ['west', 'east', 'east'],
  )
  assert.equal(writes, 1)
})

test('W08-032 observing a new account must not abort the preferences read that established it', async (t) => {
  const { prefs, reads, publish } = await preferenceBinding(t)
  await prefs.pull(east, 1)
  await prefs.pull(east, 2)
  assert.equal(reads[2].signal.aborted, false)
  assert.equal(prefs.accountScope(east), 'fresh')
  publish(east)
  await prefs.pull(east, 2)
  assert.deepEqual(
    reads.map((item) => item.target),
    ['west', 'east', 'east'],
  )
})

// The same target, epoch, raw ID and server timestamps may be published
// immediately after the previous binding retires. No filter change is needed.
function scopedLookups(t, { search, time }) {
  const events = []
  const current = (row, signal) => !signal.aborted && store.currentRowScope(row)
  const store = state(t, { ...quietTimes, current, read: time ?? quietTimes.read }, undefined, {
    current,
    classify: catalogFailure,
    read: search,
    forbidden: (row) => events.push(row.target),
    expired: () => events.push('expired'),
  })
  const publish = (scope) =>
    store.replaceCatalog(
      scope.target,
      ready(
        page(
          scope,
          [thread('same', null, { status: 'notLoaded', attached: false, updatedAt: 10, recencyAt: 5 })],
          { loadedIds: [] },
        ),
      ),
    )
  if (search) {
    store.search.value = 'term absent from titles'
    store.submitSearch()
  } else store.sort.value = 'message-recent'
  return {
    store,
    events,
    publish,
    replace() {
      store.forgetTarget(east.target)
      store.forgetTargetState(east.target)
      publish(east)
    },
    excerpt: (scope) => store.scans.get(rowKey({ ...scope, threadId: 'same' }))?.excerpt,
    clock: (scope) =>
      store.visibleRows.value.find((row) => row.target === scope.target)?.thread.lastMessageAt,
  }
}

for (const status of [200, 401, 403, 404]) {
  test(
    'W09-039/042/044 late H090 ' + status + ' cannot affect a re-authorized row or erase a peer hit',
    async (t) => {
      const held = Promise.withResolvers(),
        entered = Promise.withResolvers()
      const calls = []
      const { store, events, publish, replace, excerpt } = scopedLookups(t, {
        search: async (row, _query, signal) => {
          calls.push(row.target)
          if (row.target === east.target && calls.length === 2) {
            entered.resolve(signal)
            return held.promise
          }
          return { matches: [{ excerpt: 'current ' + row.target }] }
        },
      })
      publish(west)
      publish(east)
      const scan = store.searchMessages()
      const signal = await entered.promise
      assert.equal(excerpt(west), 'current west')
      replace()
      if (status === 200) held.resolve({ matches: [{ excerpt: 'retired' }] })
      else held.reject(new ApiError('retired', status))
      await scan
      assert.deepEqual(events, [])
      assert.equal(excerpt(east), undefined)
      assert.equal(signal.aborted, true)
      assert.equal(excerpt(west), 'current west')
      assert.equal(store.searchBusy.value, false)
      await store.searchMessages()
      assert.equal(excerpt(east), 'current east')
      assert.deepEqual(calls, ['west', 'east', 'east'])
    },
  )
}

test('W09-042/044 peer H090 survives targeted retirement and ordinary row replacement', async (t) => {
  const held = Promise.withResolvers(),
    entered = Promise.withResolvers()
  const calls = []
  const { store, publish, replace, excerpt } = scopedLookups(t, {
    search: async (row, _query, signal) => {
      calls.push(row.target)
      if (row.target === west.target) {
        entered.resolve(signal)
        return held.promise
      }
      return { matches: [{ excerpt: 'before' }] }
    },
  })
  publish(east)
  publish(west)
  const scan = store.searchMessages()
  const signal = await entered.promise
  assert.equal(excerpt(east), 'before')
  replace()
  assert.equal(signal.aborted, false)
  held.resolve({ matches: [{ excerpt: 'preserved' }] })
  await scan
  assert.equal(excerpt(east), undefined)
  assert.equal(excerpt(west), 'preserved')
  publish(west)
  await nextTick()
  assert.equal(excerpt(west), 'preserved')
  assert.deepEqual(calls, ['east', 'west'])
})

for (const phase of ['cached', 'running', 'failed']) {
  test('W08-101/103/105/106/107 retire only one target’s ' + phase + ' H095 state', async (t) => {
    const calls = []
    const first = Promise.withResolvers(),
      peer = Promise.withResolvers()
    const { publish, replace, clock } = scopedLookups(t, {
      time: async (row, _archived, signal) => {
        calls.push({ target: row.target, signal })
        if (row.target === west.target) return peer.promise
        if (calls.length === 1) {
          if (phase === 'running') return first.promise
          if (phase === 'failed') throw new ApiError('retired', 404)
          return { lastMessageAt: 10, lastInputAt: 1 }
        }
        return { lastMessageAt: 20, lastInputAt: 2 }
      },
    })
    publish(east)
    publish(west)
    await settled()
    assert.deepEqual(
      calls.map((c) => c.target),
      ['east', 'west'],
    )
    if (phase === 'cached') {
      peer.resolve({ lastMessageAt: 30, lastInputAt: 3 })
      await settled()
      assert.equal(clock(east), 10)
    }
    replace()
    assert.equal(calls[1].signal.aborted, false)
    if (phase === 'running') {
      assert.equal(calls[0].signal.aborted, true)
      first.resolve({ lastMessageAt: 10, lastInputAt: 1 })
    }
    peer.resolve({ lastMessageAt: 30, lastInputAt: 3 })
    await settled()
    assert.equal(clock(east), 20)
    assert.equal(clock(west), 30)
    publish(east)
    publish(west)
    await settled()
    assert.deepEqual(
      calls.map((c) => c.target),
      ['east', 'west', 'east'],
    )
  })
}

test('W09-035/043 H090 ignores queued work for a retired target until a fresh explicit scan', async (t) => {
  const entered = Promise.withResolvers(),
    held = Promise.withResolvers()
  const calls = []
  const { store, publish, replace, excerpt } = scopedLookups(t, {
    search: async (row, _query, signal) => {
      calls.push(row.target)
      if (row.target === west.target) {
        entered.resolve(signal)
        return held.promise
      }
      return { matches: [{ excerpt: 'current east' }] }
    },
  })
  publish(west)
  publish(east)
  const scan = store.searchMessages()
  const signal = await entered.promise
  replace()
  assert.equal(signal.aborted, false)
  held.resolve({ matches: [{ excerpt: 'peer' }] })
  await scan
  assert.deepEqual(calls, ['west'])
  assert.equal(excerpt(west), 'peer')
  assert.equal(excerpt(east), undefined)
  await store.searchMessages()
  assert.deepEqual(calls, ['west', 'east'])
  assert.equal(excerpt(east), 'current east')
})

test('W09-039 H090 expiry aborts all targets in this scan and requests identity recovery once', async (t) => {
  const reads = []
  const { store, publish, events } = scopedLookups(t, {
    search: async (row, _query, signal) => {
      reads.push({ target: row.target, signal })
      if (row.target === west.target) throw new ApiError('expired', 401)
      return { matches: [] }
    },
  })
  publish(east)
  publish(west)
  await store.searchMessages()
  assert.deepEqual(events, ['expired'])
  assert.deepEqual(
    reads.map(({ target, signal }) => [target, signal.aborted]),
    [
      ['east', true],
      ['west', true],
    ],
  )
})

function preferenceClock(t) {
  let now = 0
  t.mock.timers.enable({ apis: ['setTimeout'] })
  t.mock.method(performance, 'now', () => now)
  t.mock.method(AbortSignal, 'timeout', (ms) => {
    assert.equal(ms, 15_000)
    const clock = new AbortController()
    setTimeout(() => clock.abort(new DOMException('', 'TimeoutError')), ms)
    return clock.signal
  })
  return (ms) => {
    now += ms
    t.mock.timers.tick(ms)
  }
}

const stalledPreference = (signal) =>
  new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason), { once: true }))

test('W09-096/097 first H073 timeout never hides the visible rows again on retry', async (t) => {
  const tick = preferenceClock(t)
  const recovered = Promise.withResolvers()
  const calls = []
  const prefs = await scopedPreferences(t, {
    readPreferences(scope, signal) {
      calls.push(scope.target)
      return calls.length === 1 ? stalledPreference(signal) : recovered.promise
    },
    writePreferences: assert.fail,
  })
  const list = state(t, quietTimes, prefs)
  list.catalog.value = [ready(page(west, [thread('other', 2)])), ready(page(east, [thread('pin', 1)]))]
  const rows = () => list.visibleRows.value.map((row) => row.threadId)
  const first = prefs.pull(east, 1)
  tick(249)
  assert.deepEqual(rows(), ['other'])
  tick(1)
  assert.deepEqual(rows(), ['other', 'pin'])
  tick(14_750)
  await first
  await prefs.pull(east, 1)
  tick(1999)
  assert.deepEqual(calls, ['east'])
  tick(1)
  assert.deepEqual(calls, ['east', 'east'])
  assert.equal(prefs.notices.value[scopeKey(east)], undefined)
  assert.deepEqual(rows(), ['other', 'pin'])
  recovered.resolve(preferenceView(east))
  await nextTick()
  assert.deepEqual(rows(), ['pin', 'other'])
})

for (const action of ['pin', 'reorder']) {
  test('W09-098/104 local ' + action + ' cancels retries only for affected targets', async (t) => {
    const tick = preferenceClock(t)
    const calls = []
    const writes = []
    const prefs = await scopedPreferences(t, {
      readPreferences(scope, signal) {
        calls.push(scope.target)
        if (calls.length === 3 || calls.length === 4) return stalledPreference(signal)
        const local = scope.target === 'east' && calls.length === 1
        return preferenceView(scope, local ? { temporary: true, writable: false, scope: null } : {})
      },
      writePreferences: (...args) => writes.push(args),
      writeSessionOrder: (...args) => writes.push(args),
    })
    await prefs.pull(east, 1)
    await prefs.pull(west, 1)
    const slow = Promise.all([prefs.pull(east, 2), prefs.pull(west, 2)])
    tick(15_000)
    await slow
    const row = { ...east, threadId: 'same' }
    if (action === 'pin') assert.ok(await prefs.change(east, (data) => data.pins.push('same')))
    else assert.equal(await prefs.reorder([row, { ...west, threadId: 'same' }]), 'temporary')
    tick(2_000)
    await nextTick()
    assert.deepEqual(calls, ['east', 'west', 'east', 'west', ...(action === 'pin' ? ['west'] : [])])
    assert.ok(prefs.temporary(east))
    if (action === 'pin') assert.deepEqual(prefs.data(east).pins, ['pin', 'same'])
    else assert.equal(prefs.manualRank(row), 0)
    assert.deepEqual(writes, [])
  })
}

for (const started of [false, true]) {
  test(
    'W09-104 retiring a target cancels its ' + (started ? 'active' : 'scheduled') + ' retry',
    async (t) => {
      const tick = preferenceClock(t)
      const old = Promise.withResolvers()
      let attempts = 0
      const { prefs, reads, environment, publish } = await preferenceBinding(t, {
        read(view, signal) {
          if (view.target !== east.target) return view
          if (++attempts === 1) return stalledPreference(signal)
          if (started && attempts === 2) return old.promise
          return view
        },
      })
      const first = prefs.pull(east, 1)
      tick(15_000)
      await first
      tick(started ? 2000 : 1999)
      environment.forget(east.target)
      tick(1)
      assert.equal(attempts, started ? 2 : 1)
      if (started) assert.equal(reads.at(-1).signal.aborted, true)
      publish(east)
      await prefs.pull(east, 1)
      old.resolve(preferenceView(east))
      await new Promise(setImmediate)
      tick(60_000)
      assert.equal(attempts, started ? 3 : 2)
      assert.equal(prefs.accountScope(east), 'fresh')
      assert.deepEqual(prefs.data(east).pins, [])
      assert.equal(prefs.notices.value[scopeKey(east)], '')
      assert.deepEqual(prefs.data(west).pins, ['same'])
      assert.equal(reads.filter((r) => r.target === west.target).length, 1)
    },
  )
}

test('W09-097/100 forced timeout shows one target error and cools the same revision for 30s', async (t) => {
  const tick = preferenceClock(t)
  const calls = []
  const prefs = await scopedPreferences(t, {
    readPreferences(scope, signal) {
      calls.push(scope.target)
      return calls.length === 3 ? stalledPreference(signal) : preferenceView(scope)
    },
    writePreferences: assert.fail,
  })
  await prefs.pull(east, 1)
  await prefs.pull(west, 1)
  const forced = prefs.pull(east, 2, true)
  tick(15_000)
  await forced
  tick(29_999)
  await prefs.pull(east, 2)
  assert.deepEqual(calls, ['east', 'west', 'east'])
  assert.equal(prefs.notices.value[scopeKey(east)], '会话偏好读取超时')
  assert.equal(prefs.notices.value[scopeKey(west)], '')
  assert.deepEqual(prefs.data(east).pins, ['pin'])
  tick(1)
  await prefs.pull(east, 2)
  assert.deepEqual(calls, ['east', 'west', 'east', 'east'])
  assert.equal(prefs.notices.value[scopeKey(east)], '')
})

test('W08-064: a non-adjacent repeated cursor never publishes the returning page, even at the requested depth', async () => {
  const first = page(east, [thread('first', 3)], { nextCursor: 'a' })
  const published = []
  await assert.rejects(
    continueCatalog(
      first,
      3,
      async (_, cursor) => page(east, [thread(cursor, 1)], { nextCursor: cursor === 'a' ? 'b' : 'a' }),
      (value) => published.push(value),
      () => true,
    ),
    /分页未推进/,
  )
  assert.deepEqual(
    published.map((p) => p.nextCursor),
    ['b'],
  )
  assert.deepEqual(published[0].rows.map((r) => r.id).sort(), ['a', 'first'])
  assert.equal(first.nextCursor, 'a')
})

test('W08-058/064/070: timed-out continuation is visible, retry is explicit and cannot rewind through a cycle', async (t) => {
  const s = state(t)
  const first = page(east, [thread('first', 3)], { nextCursor: 'a' })
  s.catalog.value = [ready(first)]
  const errors = [],
    requests = [],
    deadlines = []
  t.mock.method(AbortSignal, 'timeout', (ms) => {
    assert.equal(ms, 12000)
    const ctl = new AbortController()
    deadlines.push(ctl)
    return ctl.signal
  })
  const p = s.scope.run(() =>
    useSessionPagination({
      ...s,
      classify: catalogFailure,
      readCatalogPage(_, query, cursor, signal) {
        const job = Promise.withResolvers()
        requests.push({ ...job, cursor, signal })
        signal.addEventListener('abort', () => job.reject(signal.reason), { once: true })
        return job.promise
      },
      identityCurrent: (signal) => !signal?.aborted,
      refreshInProgress: () => false,
      denyTarget: assert.fail,
      report: (error) => errors.push(error.message),
    }),
  )
  const more = () => p.loadMore(p.pageable.value[0])
  const timed = more()
  deadlines[0].abort(new DOMException('', 'TimeoutError'))
  await timed
  assert.equal(p.paginating.value.size, 0)
  assert.equal(p.completedDepth(east), 1)
  assert.deepEqual(errors, ['会话加载超时，请重试'])
  assert.equal(requests.length, 1)
  const retry = more()
  requests[1].resolve(page(east, [thread('added', 2)], { nextCursor: 'b' }))
  await retry
  const cycle = more()
  requests[2].resolve(page(east, [thread('invalid', 1)], { nextCursor: 'a' }))
  await cycle
  assert.equal(p.completedDepth(east), 2)
  assert.deepEqual(s.refs.value.map((r) => r.threadId).sort(), ['added', 'first'])
  assert.match(errors[1], /分页未推进/)
  const cancel = more()
  p.cancelPagination()
  await cancel
  assert.equal(errors.length, 2)
  assert.deepEqual(
    requests.map((r) => r.cursor),
    ['a', 'a', 'b', 'b'],
  )
})

function operationEntry() {
  const scope = effectScope()
  const calls = []
  const a = { target: 'east', threadId: 'same', epoch: 'a' }
  const b = { target: 'west', threadId: 'same', epoch: 'b' }
  const gate = Promise.withResolvers()
  const state = {
    environments: ref([a, b].map(({ target }) => ({ target, manageable: true }))),
    selected: ref(a),
    archived: ref(false),
    active: () => true,
    management: ref({ scope: b }),
    managementPending: ref([{}]),
    checkManagement: () => gate.promise,
    refreshCommands: () => calls.push('refresh'),
    closeCreation: () => calls.push('closeCreation'),
    closeManagement: (restoreFocus) => calls.push(['closeManagement', restoreFocus]),
  }
  return { scope, calls, state, a, b, gate, ...scope.run(() => useOperationPanel(state)) }
}

test('operation records use verified selection and distinct creation and management scopes', async () => {
  const panel = operationEntry()
  const { state, b, recordContext, calls } = panel
  panel.openCommandRecords()
  assert.deepEqual(recordContext.value, { target: 'east', threadId: 'same' })
  state.selected.value = b
  await nextTick()
  assert.equal(recordContext.value, null)
  state.environments.value[1].manageable = false
  panel.openCommandRecords()
  panel.openCreationRecords('west')
  panel.openManagementRecords()
  assert.equal(recordContext.value, null)
  assert.deepEqual(calls, ['refresh'])
  panel.openCreationRecords('east')
  assert.deepEqual(recordContext.value, { target: 'east' })
  state.archived.value = true
  await nextTick()
  assert.equal(recordContext.value, null)
  state.environments.value[1].manageable = true
  const check = panel.checkPendingManagement()
  panel.gate.resolve()
  await check
  assert.deepEqual(recordContext.value, { target: 'west', threadId: 'same' })
  assert.deepEqual(calls, ['refresh', 'closeCreation', ['closeManagement', false]])
  panel.scope.stop()
  assert.equal(recordContext.value, null)
})

for (const change of ['replace', 'resolve', 'revoke', 'stop'])
  test('operation records cannot reopen after a pending check and ' + change, async () => {
    const panel = operationEntry()
    const { state, b, scope, gate } = panel
    const pending = panel.checkPendingManagement()
    if (change === 'replace') state.management.value = { scope: { ...b } }
    if (change === 'resolve') state.managementPending.value = []
    if (change === 'revoke') state.environments.value[1].manageable = false
    if (change === 'stop') scope.stop()
    gate.resolve()
    await pending
    assert.equal(panel.recordContext.value, null)
    assert.deepEqual(panel.calls, [])
    scope.stop()
  })

test('W09-130/134 two thousand closed rows reuse button props without retaining rows or old rights', (t) => {
  const scope = effectScope()
  t.after(() => scope.stop())
  let manage = true
  const history = ref(false)
  const busy = ref({})
  const actions = scope.run(() =>
    useSessionQuickActions(
      [history],
      history,
      { canManage: () => manage, canDelete: () => true },
      { editable: () => true, busy },
    ),
  )
  const read = (row) => actions.forRow(row, () => assert.fail('closed row queried lifecycle'))
  const row = { ...east, threadId: 'same' }
  const closed = read(row)
  const variants = new Set(Array.from({ length: 2000 }, (_, i) => read({ ...row, threadId: String(i) })))
  assert.equal(variants.size, 1)
  assert.ok(variants.has(closed))
  busy.value[scopeKey(row)] = true
  assert.equal(read(row).pin.disabled, true)
  assert.equal(closed.pin.disabled, false)
  manage = false
  assert.equal(read(row).rename, undefined)
  history.value = true
  assert.equal(read(row), undefined)
  manage = true
  assert.equal(read(row).pin, undefined)
  assert.equal(read(row).delete, undefined)
})

test('W08-035 W09-216 a retired write cannot unlock a new edit on the same target', async (t) => {
  const old = Promise.withResolvers()
  const fresh = Promise.withResolvers()
  const written = []
  const { prefs, environment, publish } = await preferenceBinding(t, {
    async write(scope, data) {
      written.push(scope.scope)
      await (scope.scope === 'fresh' ? fresh : old).promise
      return { ...scope, data, revision: scope.revision + 1 }
    },
  })
  await prefs.pull(east, 1)
  const pin = (id) => prefs.change(east, (data) => data.pins.push(id))
  const first = pin('old')
  environment.forget(east.target)
  publish(east)
  await prefs.pull(east, 1)
  const second = pin('new')
  old.resolve()
  assert.equal(await first, false)
  assert.ok(prefs.busy.value[scopeKey(east)])
  assert.equal(await pin('overlap'), false)
  assert.deepEqual(written, ['east', 'fresh'])
  fresh.resolve()
  assert.equal(await second, true)
  assert.deepEqual(prefs.busy.value, {})
  assert.deepEqual(prefs.data(east).pins, ['new'])
})

for (const during of ['drag', 'read mark']) {
  for (const change of ['refresh', 'account', 'read-only', 'rebind', 'epoch', 'cancel']) {
    test('F09-067 W09-116/117/215 order intent during ' + during + ' / ' + change, async (t) => {
      const gate = Promise.withResolvers()
      const orders = []
      let other = west
      let current = preferenceView(other)
      const { r, s, prefs, row, notices } = await reorderFixture(t, {
        readPreferences: async (scope) => (scope.target === west.target ? current : preferenceView(scope)),
        async writePreferences(view, data) {
          await gate.promise
          return { ...view, data, revision: view.revision + 1 }
        },
        async writeSessionOrder(pinned, order) {
          assert.equal(pinned, true)
          orders.push(Array.from(order, ([v, pos]) => [v.target, v.epoch, v.scope, v.revision, pos.pin]))
          return Array.from(order, ([v, manualRanks]) => ({ ...v, manualRanks, revision: v.revision + 1 }))
        },
      })
      const source = row(east, 'pin')
      const e = { isPrimary: true, pointerId: 1 }
      const mark = during === 'read mark'
      const version = 'b'.repeat(24)
      const pending = mark && prefs.markSeen(source, version, () => version)
      if (mark) r.move(source, 1)
      else r.startDrag(source, e)
      assert.deepEqual(orders, [])
      if (change === 'cancel') {
        s.targetFilter.value = 'east'
        s.targetFilter.value = ''
      } else {
        if (change === 'epoch') other = { ...west, epoch: 'next' }
        if (change === 'rebind' || change === 'epoch') prefs.forgetTarget(west.target)
        if (change === 'read-only') {
          current = preferenceView(other, { revision: 6, writable: false })
          await prefs.pull(other, 6, true)
          assert.equal(prefs.editable(other), false)
        }
        if (change !== 'refresh') s.catalog.value = [s.catalog.value[0]]
        current = preferenceView(other, { revision: 7 })
        if (change === 'account') current.scope = 'replacement'
        await prefs.pull(other, 7, true)
        s.catalog.value = [s.catalog.value[0], ready(page(other, [thread('pin', 2)]))]
      }
      if (mark) {
        gate.resolve()
        assert.equal(await pending, true)
      } else {
        const target = { dataset: { sessionKey: rowKey(row(other, 'pin')) } }
        r.moveDrag(e, { target, place() {} })
        r.endDrag(e)
      }
      await new Promise(setImmediate)
      assert.ok(r.reorderable(row(east, 'pin')))
      if (change !== 'refresh') {
        assert.deepEqual(orders, [])
        assert.equal(s.sort.value, 'recent')
        // A changed epoch has no drop target in the original gesture.
        if (change === 'cancel' || (change === 'epoch' && !mark)) assert.deepEqual(notices, [])
        else assert.match(notices[0], /列表已变化/)
        r.move(row(east, 'pin'), 1)
        await new Promise(setImmediate)
      }
      assert.deepEqual(orders, [
        [
          [other.target, other.epoch, current.scope, current.revision, 0],
          [east.target, east.epoch, 'east-account', mark ? 2 : 1, 1],
        ],
      ])
      assert.equal(s.sort.value, 'manual')
    })
  }
}

for (const change of ['refresh', 'rebind']) {
  test('F09-074 W09-239/241 lost order receipt while a peer reconciles / ' + change, async (t) => {
    const slow = Promise.withResolvers()
    const sent = Promise.withResolvers()
    const reads = []
    let writes = 0
    const { r, row, prefs, s } = await reorderFixture(t, {
      async readPreferences(scope) {
        if (!writes) return preferenceView(scope)
        reads.push(scope.target)
        if (scope.target === east.target) await slow.promise
        return preferenceView(scope, {
          revision: 2,
          manualRanks: { pin: scope.target === west.target ? 0 : 1 },
        })
      },
      async writeSessionOrder() {
        writes++
        await sent.promise
        throw new Error('lost receipt')
      },
    })
    r.move(row(east, 'pin'), 1)
    const pending = prefs.pendingEdit(east)
    s.sort.value = 'title-desc'
    sent.resolve()
    await new Promise(setImmediate)
    assert.deepEqual(reads, ['west', 'east'])
    if (change === 'rebind') prefs.forgetTarget(west.target)
    await prefs.pull(west, 3, true)
    slow.resolve()
    assert.equal(await pending, false)
    await new Promise(setImmediate)
    assert.equal(prefs.notices.value[scopeKey(west)], change === 'refresh' ? 'lost receipt' : '')
    assert.equal(prefs.notices.value[scopeKey(east)], '')
    assert.equal(s.sort.value, 'title-desc')
    assert.deepEqual(
      [west, east].map((v) => prefs.manualRank(row(v, 'pin'))),
      [0, 1],
    )
    assert.equal(writes, 1)
    assert.deepEqual(reads, ['west', 'east', 'west'])
  })
}

test('W08-121: a queued click owns its deadline and a late continuation cannot clear a new retry', async (t) => {
  const s = state(t)
  const first = page(east, [thread('first', 3)], { nextCursor: 'old' })
  s.catalog.value = [ready(first)]
  let refreshing = true
  const deadlines = [],
    reads = [],
    errors = []
  t.mock.method(AbortSignal, 'timeout', (ms) => {
    assert.equal(ms, 12000)
    const timeout = new AbortController()
    deadlines.push(timeout)
    return timeout.signal
  })
  const p = s.scope.run(() =>
    useSessionPagination({
      ...s,
      classify: catalogFailure,
      refreshInProgress: () => refreshing,
      identityCurrent: (signal) => !signal?.aborted,
      denyTarget: assert.fail,
      report: (error, page) => errors.push([error.message, page.nextCursor]),
      readCatalogPage(_, query, cursor, signal) {
        const read = Promise.withResolvers()
        reads.push({ ...read, cursor, signal })
        return read.promise
      },
    }),
  )
  const click = () => p.loadMore(p.pageable.value[0])
  const timeout = (index) => deadlines[index].abort(new DOMException('', 'TimeoutError'))
  // Expiry while the first page is still refreshing must not dispatch a late request.
  p.pausePaginationForRefresh()
  await click()
  await click()
  assert.equal(deadlines.length, 1)
  timeout(0)
  assert.equal(p.paginating.value.size, 0)
  assert.deepEqual(errors, [['会话加载超时，请重试', 'old']])
  refreshing = false
  p.finishPaginationRefresh(true)
  assert.equal(reads.length, 0)

  refreshing = true
  p.pausePaginationForRefresh()
  await click()
  s.catalog.value = [ready({ ...first, nextCursor: 'current' })]
  refreshing = false
  p.finishPaginationRefresh(true)
  assert.equal(deadlines.length, 2)
  assert.equal(reads[0].cursor, 'current')
  timeout(1)
  assert.ok(reads[0].signal.aborted)
  assert.equal(p.paginating.value.size, 0)
  assert.deepEqual(errors[1], ['会话加载超时，请重试', 'current'])
  const retry = click()
  reads[0].resolve(page(east, [thread('stale', 1)]))
  await nextTick()
  assert.ok(p.paginating.value.has(east.target))
  assert.equal(p.completedDepth(east), 1)
  assert.equal(reads[1].cursor, 'current')
  reads[1].resolve(page(east, [thread('accepted', 2)], { nextCursor: 'next' }))
  await retry
  timeout(2)
  assert.equal(p.completedDepth(east), 2)
  assert.deepEqual(s.refs.value.map((r) => r.threadId).sort(), ['accepted', 'first'])
  assert.equal(errors.length, 2)
  refreshing = true
  p.pausePaginationForRefresh()
  await click()
  p.cancelPage(east)
  timeout(3)
  assert.equal(errors.length, 2)
  assert.equal(p.paginating.value.size, 0)
})
