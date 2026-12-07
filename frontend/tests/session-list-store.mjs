// Exercise extracted state and cursor coordination without a DOM, real identity
// or SSH. Vite resolves the same TypeScript modules used by the production app.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { effectScope, nextTick, ref } from 'vue'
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
const { useSessionCatalog, rowKey } = await vite.ssrLoadModule('/src/workspace/sessionCatalogStore.ts')
const { useSessionList } = await vite.ssrLoadModule('/src/workspace/sessionListStore.ts')
const { useSessionPagination } = await vite.ssrLoadModule('/src/workspace/sessionPaginationStore.ts')
const { useSessionReorder } = await vite.ssrLoadModule('/src/workspace/sessionReorderStore.ts')
const { defaults } = await vite.ssrLoadModule('/src/appearance.ts')
const { emptyOrganization } = await vite.ssrLoadModule('/src/domain/preferences.ts')
const { scopeKey } = await vite.ssrLoadModule('/src/domain/scope.ts')
const { ApiError } = await vite.ssrLoadModule('/src/api.ts')

const east = { target: 'east', epoch: 'first' }
const west = { target: 'west', epoch: 'first' }
const thread = (id, lastInputAt, extra = {}) => ({
  id,
  title: id,
  cwd: '/fixture/project',
  source: 'cli',
  status: 'idle',
  needsAttention: false,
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

function state(t) {
  const scope = effectScope()
  t.after(() => scope.stop())
  return scope.run(() => {
    const catalog = useSessionCatalog((target) => target)
    const preferences = ref({ east: emptyOrganization(), west: emptyOrganization() })
    const list = useSessionList({
      appearance: ref(defaults()),
      collapsed: ref(new Set()),
      environments: ref([east, west].map((scope) => ({ ...scope, label: scope.target }))),
      refs: catalog.refs,
      initialArchived: false,
      environmentLabels: true,
      preference: (row) => preferences.value[row.target],
      inputTime: catalog.inputTime,
    })
    return { ...catalog, ...list, preferences, scope }
  })
}

test('list projection isolates equal IDs and preserves attention, loaded and directory semantics', async (t) => {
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
  s.view.value = 'directory'
  assert.equal(s.groups.value.length, 1)
  s.toggleAllSections()
  assert.equal(s.allFolded.value, true)
  s.toggleAllSections()
  assert.equal(s.allFolded.value, false)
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

test('keyboard reorder uses one authorized priority tier and never mutates another target', async (t) => {
  const s = state(t)
  s.catalog.value = [
    ready(page(east, [thread('top', 20), thread('bottom', 10)])),
    ready(page(west, [thread('top', 0)])),
  ]
  const writes = []
  const r = s.scope.run(() =>
    useSessionReorder({
      batchMode: ref(false),
      archived: s.archived,
      reorderPeers: s.reorderPeers,
      list: s.list,
      sort: s.sort,
      prefs: { editable: () => true, busy: ref({}), temporary: () => false },
      currentRow: s.currentRow,
      async changePreference(scope, apply) {
        writes.push(scope.target)
        apply(s.preferences.value[scope.target])
        return true
      },
      showToast() {},
      resetOn: [s.filterSelection],
    }),
  )
  r.move(s.currentRow({ ...east, threadId: 'top' }), 1)
  await nextTick()
  assert.deepEqual(writes, ['east'])
  assert.deepEqual(s.preferences.value.east.manualOrder, ['bottom', 'top'])
  assert.deepEqual(s.preferences.value.west.manualOrder, [])
  assert.equal(s.sort.value, 'manual')
  assert.equal(r.reorderable(s.currentRow({ ...west, threadId: 'top' })), false)
})
