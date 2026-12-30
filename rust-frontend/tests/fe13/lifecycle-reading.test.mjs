import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { computed, effectScope, nextTick, ref } from 'vue'
import { openReader, page, scope } from '../conversation/reader.mjs'

const server = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => server.close())
const { useSessionBatch } = await server.ssrLoadModule('/src/features/lifecycle/useSessionBatch.ts')
const { useWorkspaceInvalidation } = await server.ssrLoadModule(
  '/src/workspace/runtime/workspaceInvalidation.ts',
)
const { useSessionCatalog, rowKey } = await server.ssrLoadModule(
  '/src/features/catalog/sessionCatalogStore.ts',
)
const { useSessionDrafts } = await server.ssrLoadModule('/src/features/composer/draftsStore.ts')

const peer = { ...scope, threadId: 'peer' }
const west = { ...scope, target: 'west' }
const renewed = { ...scope, epoch: 'two' }
const actions = { archive: 'W10-167', unarchive: 'W10-168', delete: 'W10-169' }

async function fixture(t, action) {
  const { reader, archived, binding, load, calls, ids } = openReader(t)
  archived.value = action === 'unarchive'
  if (archived.value) binding.value = undefined // Archived rows cannot have a warm snapshot.
  // The fixture keeps a stable binding for loaded rows. A catalog refresh
  // cannot accidentally make a missing per-row cache eviction pass.
  const catalog = useSessionCatalog((name) => name)
  const entry = ({ target, epoch }) => ({
    kind: 'ready',
    page: {
      target,
      epoch,
      loadedIds: archived.value ? [] : ['shared', 'peer'],
      loadedComplete: true,
      rows: ['shared', 'peer'].map((id) => ({
        id,
        title: id,
        status: archived.value ? 'notLoaded' : 'idle',
        flags: [],
      })),
    },
  })
  catalog.catalog.value = [entry(scope), entry(west)]
  const effects = effectScope()
  t.after(() => effects.stop())
  const drafts = effects.run(() => useSessionDrafts(() => 'fixture'))
  let outgoing = [scope, peer, west, renewed]
  for (const row of outgoing) drafts.updateDraft(row, rowKey(row))
  const pulls = []
  const { applyLifecycleResult } = useWorkspaceInvalidation(() => ({
    reader,
    projection: catalog,
    drafts,
    retainOutgoing: (keep) => {
      outgoing = outgoing.filter(keep)
    },
    prefs: { pull: (row) => pulls.push(rowKey(row)) },
  }))
  const receipt = Promise.withResolvers()
  const submitted = []
  const batch = effects.run(() =>
    useSessionBatch({
      ...catalog,
      archived,
      groups: computed(() => [{ rows: catalog.refs.value }]),
      selectedEnvironment: ref('east'),
      filterSelection: ref('all'),
      query: ref(''),
      lifecycle: {
        busy: ref(false),
        pendingFor: () => [],
        submitBatch(rows, kind, view, current, eligible) {
          submitted.push([kind, view, current(), rows.every(eligible), rows.map(rowKey)])
          return receipt.promise
        },
      },
      canDelete: () => true,
      canManage: () => true,
      lifecycleBatchLimit: () => 10,
      lifecycleScopeAvailable: catalog.currentRowScope,
      applyLifecycleResult,
      preferenceError: ref(''),
      schedule() {},
      resetOn: [],
      closeQuickActions() {},
    }),
  )
  batch.batchMode.value = true
  batch.batchAction.value = action
  await nextTick()
  batch.toggleBatch(catalog.currentRow(scope))
  batch.toggleBatch(catalog.currentRow(peer))
  const start = () => {
    const commit = batch.commitBatch()
    assert.deepEqual(submitted, [[action, archived.value, true, true, [scope, peer].map(rowKey)]])
    assert.ok(catalog.currentRow(scope))
    return commit
  }
  function confirm() {
    receipt.resolve([
      { threadId: scope.threadId, state: 'confirmed' },
      { threadId: peer.threadId, state: 'rejected' },
    ])
  }
  async function open(row, text, before) {
    const count = calls.length
    const opening = load('open', row)
    assert.equal(calls.length, count + 1)
    const request = calls.at(-1)
    assert.deepEqual(request.ref, row)
    if (!archived.value) reader.restoreSnapshot(row)
    assert.deepEqual(ids(), before === undefined ? undefined : [before])
    request.resolve(page(text))
    await opening
    assert.deepEqual(ids(), before === undefined ? [text] : [before, text])
  }
  function settled() {
    assert.equal(submitted.length, 1)
    assert.deepEqual(
      batch.batchOutcome.value.items.map((item) => item.state),
      ['confirmed', 'rejected'],
    )
    assert.equal(catalog.currentRow(scope), undefined)
    assert.ok(catalog.currentRow(peer))
    assert.ok(catalog.currentRow(west))
    const kept = action === 'delete' ? [peer, west, renewed] : [scope, peer, west, renewed]
    assert.deepEqual(outgoing, kept)
    assert.equal(drafts.draft(scope), action === 'delete' ? '' : rowKey(scope))
    for (const row of kept) assert.equal(drafts.draft(row), rowKey(row))
    assert.deepEqual(pulls, action === 'delete' ? [rowKey(scope)] : [])
  }
  function ignored() {
    assert.equal(batch.batchOutcome.value, null)
    assert.equal(drafts.draft(scope), rowKey(scope))
    assert.deepEqual(pulls, [])
  }
  return {
    reader,
    catalog,
    load,
    calls,
    ids,
    open,
    start,
    confirm,
    settled,
    ignored,
    applyLifecycleResult,
    entry,
  }
}

for (const [action, id] of Object.entries(actions)) {
  test(id + ' · a direct batch confirmation clears the selected page and drops a late read', async (t) => {
    const { reader, load, calls, ids, open, start, confirm, settled, applyLifecycleResult } = await fixture(
      t,
      action,
    )
    await open(west, 'other')
    await open(scope, 'original')
    applyLifecycleResult(scope, 'rename')
    assert.deepEqual(ids(), ['original'])
    const n = calls.length
    const late = load('latest')
    assert.equal(calls.length, n + 1)
    const request = calls.at(-1)
    const commit = start()
    assert.deepEqual(ids(), ['original'])
    assert.equal(request.signal.aborted, false)
    confirm()
    await commit
    settled()
    assert.equal(request.signal.aborted, true)
    assert.equal(reader.selected.value, null)
    assert.equal(reader.transcript.value, null)
    request.resolve(page('late'))
    await late
    assert.equal(reader.transcript.value, null)
    await open(west, 'updated', action === 'unarchive' ? undefined : 'other')
  })
}

for (const action of ['archive', 'delete']) {
  test(actions[action] + ' · evict the parked page only for the confirmed row', async (t) => {
    const { reader, catalog, open, start, confirm, settled, ids, entry } = await fixture(t, action)
    await open(scope, 'retired')
    await open(peer, 'rejected')
    await open(west, 'other')
    const commit = start()
    confirm()
    await commit
    settled()
    assert.deepEqual(reader.selected.value, west)
    assert.deepEqual(ids(), ['other'])
    await open(peer, 'new peer', 'rejected')
    // Republish a synthetic row under the same key, holding its history read.
    // Even after fresh control verification, the retired page must stay absent.
    catalog.replaceCatalog(scope.target, entry(scope))
    await open(scope, 'new page')
  })
}

test('W10-169 · an old batch receipt cannot clear a replacement epoch', async (t) => {
  const { catalog, open, start, confirm, ids, entry, ignored } = await fixture(t, 'delete')
  const commit = start()
  catalog.replaceCatalog(renewed.target, entry(renewed))
  await open(renewed, 'replacement')
  confirm()
  await commit
  ignored()
  assert.ok(catalog.currentRow(renewed))
  assert.deepEqual(ids(), ['replacement'])
})
