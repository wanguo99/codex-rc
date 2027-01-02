// Invoke the production state store with a controlled target port. Each run
// owns its snapshots. Grouped writes, reads and automatic read marks are separate.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useScopedPreferences } = await vite.ssrLoadModule('/src/features/catalog/preferencesStore.ts')
const { catalogFailure } = await vite.ssrLoadModule('/src/shared/readFailure.ts')
const { ApiError } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
const east = { target: 'east', epoch: 'e', threadId: 'same' }
const west = { target: 'west', epoch: 'w', threadId: 'same' }
const version = 'a'.repeat(24)
function view({ target, epoch }, revision, same, hidden) {
  return {
    target,
    epoch,
    scope: target + '-owner',
    writable: true,
    temporary: false,
    revision,
    manualRanks: { same, hidden },
    data: { pins: ['pin'], manualOrder: ['same', 'hidden'], seen: {} },
  }
}

async function fixture(t, port) {
  let prefs
  await renderToString(
    createSSRApp({
      setup() {
        prefs = useScopedPreferences(port, catalogFailure)
        return () => null
      },
    }),
  )
  t.after(() => prefs.prune([]))
  await Promise.all([prefs.pull(east), prefs.pull(west)])
  return prefs
}

for (const outcome of ['ok', 'newer', 'removed', 'rebound', 'read-only', 'conflict', 'lost', 'partial']) {
  test('F09-069 F21-030/116 delayed two-target order and duplicate seen marks / ' + outcome, async (t) => {
    const gate = Promise.withResolvers()
    const targets = { east: view(east, 7, 0, 1), west: view(west, 11, 3, 2) }
    const orders = [],
      marks = [],
      reads = []
    const prefs = await fixture(t, {
      async readPreferences({ target }) {
        reads.push(target)
        return structuredClone(targets[target])
      },
      async writeSessionOrder(pinned, order) {
        orders.push([
          pinned,
          ...Array.from(order, ([s, p]) => [s.target, s.epoch, s.scope, s.revision, { ...p }]),
        ])
        await gate.promise
        if (outcome === 'conflict') throw new ApiError('revision', 409)
        const saved = { east: view(east, 8, 3, 1), west: view(west, 12, 0, 2) }
        if (outcome === 'partial') return [saved.west]
        if (outcome === 'read-only') saved.east.writable = false
        if (!['removed', 'rebound'].includes(outcome)) Object.assign(targets, saved)
        if (outcome === 'lost') throw new TypeError('receipt lost')
        return [saved.west, saved.east]
      },
      async writePreferences(current, data) {
        marks.push([current.target, current.scope, current.revision, data.seen])
        return { ...current, revision: current.revision + 1, data }
      },
    })
    reads.length = 0
    const move = prefs.reorder([west, east])
    assert.deepEqual(orders, [
      [false, ['west', 'w', 'west-owner', 11, { same: 0 }], ['east', 'e', 'east-owner', 7, { same: 1 }]],
    ])
    assert.deepEqual([west, east].map(prefs.manualRank), [0, 3])
    assert.deepEqual(
      [west, east].map((r) => prefs.manualRank({ ...r, threadId: 'hidden' })),
      [2, 1],
    )
    assert.equal(prefs.pendingEdit(west), prefs.pendingEdit(east))
    let current = version
    const seen = () => prefs.markSeen(east, version, () => current)
    const first = seen(),
      second = seen()
    if (outcome === 'newer') current = 'b'.repeat(24)
    if (outcome === 'removed' || outcome === 'rebound') prefs.forgetTarget('east')
    if (outcome === 'rebound') {
      targets.east = { ...view(east, 9, 8, 7), scope: 'another-owner' }
      await prefs.pull(east)
    }
    assert.deepEqual(marks, [])
    gate.resolve()
    const [ordered] = await Promise.all([move, first, second])
    assert.equal(ordered, ['ok', 'newer', 'read-only'].includes(outcome))
    assert.deepEqual(marks, outcome === 'ok' ? [['east', 'east-owner', 8, { same: version }]] : [])
    assert.equal(orders.length, 1)
    assert.deepEqual(prefs.data(west).seen, {})
    assert.deepEqual(prefs.busy.value, {})
    assert.equal(prefs.pendingEdit(east), undefined)
    assert.equal(prefs.pendingEdit(west), undefined)
    const expectedReads =
      outcome === 'removed'
        ? ['west']
        : outcome === 'rebound'
          ? ['east', 'west']
          : ordered
            ? []
            : ['west', 'east']
    assert.deepEqual(reads, expectedReads)
    assert.equal(prefs.loaded(east), outcome !== 'removed')
    if (outcome === 'rebound') assert.equal(prefs.accountScope(east), 'another-owner')
    const committed = ordered || outcome === 'lost'
    assert.equal(prefs.manualRank(west), committed ? 0 : 3)
    if (outcome !== 'removed')
      assert.equal(prefs.manualRank(east), outcome === 'rebound' ? 8 : committed ? 3 : 0)
    if (outcome === 'conflict') assert.match(prefs.notices.value[prefs.key(west)], /其他设备已更新/)
  })
}

test('F09-082 W09-248 new slots follow hidden ranks on excluded devices and roll back together', async (t) => {
  const gate = Promise.withResolvers()
  const sent = []
  const prefs = await fixture(t, {
    async readPreferences(row) {
      return row.target === 'west' ? view(west, 5, 11, 6) : view(east, 1, 2, 4)
    },
    async writeSessionOrder(_pinned, order) {
      sent.push(...Array.from(order, ([v, p]) => [v.target, { ...p }]))
      await gate.promise
      throw new ApiError('conflict', 409)
    },
    writePreferences: assert.fail,
  })
  const added = { ...east, threadId: 'added' }
  const move = prefs.reorder([added, east])
  assert.deepEqual(sent, [['east', { added: 0, same: 1 }]])
  assert.deepEqual([added, east, west].map(prefs.manualRank), [2, 12, 11])
  gate.resolve()
  assert.equal(await move, false)
  assert.deepEqual([added, east, west].map(prefs.manualRank), [undefined, 2, 11])
  assert.equal(sent.length, 1)
})
