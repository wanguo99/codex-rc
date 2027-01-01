import { test, assert, component } from './harness.mjs'

test('a multi-target receipt must be a single ordered revision and a strictly increasing complete ranking', async (t) => {
  const page = await component(t)
  const outcomes = await page.evaluate(async () => {
    const { useScopedPreferences } = await import('/src/workspace/preferencesStore.ts')
    const { ApiError } = await import('/src/api.ts')
    const out = {}
    for (const mode of [
      'ok',
      'missing',
      'omitted',
      'duplicate',
      'backward',
      'fractional',
      'unsafe',
      'stale',
      'skipped',
      'wrongScope',
      'wrongEpoch',
      'wrongTarget',
      'swapped',
      'extra',
      'conflict',
      'lost',
      'changedAccount',
    ]) {
      const view = (target) => ({
        target,
        epoch: 'run-' + target,
        scope: 'scope-' + target,
        writable: true,
        revision: 4,
        data: { pins: [], manualOrder: [], seen: {} },
        manualRanks: { same: target === 'north' ? 19 : 8 },
      })
      const rows = ['north', 'south'].map((target) => ({ target, epoch: 'run-' + target, threadId: 'same' }))
      let writes = 0
      const reads = []
      const port = {
        async readPreferences({ target }) {
          const snapshot = view(target)
          if (mode === 'changedAccount' && writes) snapshot.scope = 'different'
          reads.push(target)
          return snapshot
        },
        async writeSessionOrder(pinned, order) {
          writes++
          const next = [...order].map(([v, pos]) => ({
            ...view(v.target),
            revision: v.revision + 1,
            manualRanks: { same: pos.same === 0 ? 3 : 32 },
          }))
          const second = next[1]
          if (mode === 'missing') second.manualRanks = {}
          if (mode === 'omitted') next.pop()
          if (mode === 'duplicate') second.manualRanks.same = 3
          if (mode === 'backward') second.manualRanks.same = 1
          if (mode === 'fractional') second.manualRanks.same = 8.5
          if (mode === 'unsafe') second.manualRanks.same = Number.MAX_SAFE_INTEGER + 1
          if (mode === 'stale') second.revision--
          if (mode === 'skipped') second.revision++
          if (mode === 'wrongScope') second.scope += '-new'
          if (mode === 'wrongEpoch') second.epoch += '-new'
          if (mode === 'wrongTarget') second.target = 'elsewhere'
          if (mode === 'swapped') next.reverse()
          if (mode === 'extra') next.push(next[0])
          if (mode === 'conflict' || mode === 'changedAccount') throw new ApiError('simulated', 409)
          if (mode === 'lost') throw new Error('lost')
          return next
        },
      }
      let prefs
      const app = Vue.createApp({
        setup() {
          prefs = useScopedPreferences(port)
          return () => null
        },
      })
      app.mount(document.createElement('div'))
      for (const row of rows) await prefs.pull(row)
      const saved = await prefs.reorder(rows)
      out[mode] = {
        saved,
        writes,
        reads,
        ranks: rows.map(prefs.manualRank),
        notices: rows.map((v) => prefs.notices.value[prefs.key(v)]),
        released: !Object.keys(prefs.busy.value).length && rows.every((row) => !prefs.pendingEdit(row)),
      }
      app.unmount()
    }
    return out
  })
  // CHECK refresh-rank-valid
  assert.deepEqual(outcomes.ok, {
    saved: true,
    writes: 1,
    reads: ['north', 'south'],
    ranks: [3, 32],
    notices: ['', ''],
    released: true,
  })
  for (const [mode, result] of Object.entries(outcomes)) {
    if (mode === 'ok') continue
    const message = [
      'missing',
      'omitted',
      'duplicate',
      'backward',
      'fractional',
      'unsafe',
      'wrongEpoch',
      'wrongTarget',
    ].includes(mode)
      ? '会话排序结果不完整，请刷新。'
      : mode === 'changedAccount'
        ? ''
        : mode === 'lost'
          ? 'lost'
          : mode === 'conflict'
            ? '其他设备已更新偏好，已刷新，请重新应用本次修改。'
            : '偏好作用域已变化，请重新核对。'
    // CHECK refresh-rank-rejected
    assert.deepEqual(
      result,
      {
        saved: false,
        writes: 1,
        reads: ['north', 'south', 'north', 'south'],
        ranks: [19, 8],
        notices: [message, ''],
        released: true,
      },
      mode,
    )
  }
})

test('preference edits remain invisible before confirmation and an overlapping drop cannot win', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useScopedPreferences } = await import('/src/workspace/preferencesStore.ts')
    const scope = { target: 'fixture', epoch: 'one' }
    const snapshot = {
      ...scope,
      scope: 'owner',
      writable: true,
      revision: 7,
      data: { pins: [], manualOrder: [], seen: {} },
    }
    const [a, b] = ['a', 'b'].map((threadId) => ({ ...scope, threadId }))
    let count = 0,
      send
    const port = {
      async readPreferences() {
        return snapshot
      },
      writePreferences(v, data) {
        count++
        return new Promise((resolve) => {
          send = () => resolve({ ...v, data, revision: v.revision + 1 })
        })
      },
    }
    let store
    const app = Vue.createApp({
      setup() {
        store = useScopedPreferences(port)
        return () => null
      },
    })
    app.mount(document.createElement('div'))
    await store.pull(scope)
    const noop = await store.change(scope, () => {})
    const edit = store.change(scope, (data) => data.pins.push('a'))
    const before = [...store.data(a).pins]
    const busy = !!store.busy.value[store.key(a)]
    const concurrent = await store.change(b, (data) => data.pins.push('b'))
    const drag = await store.reorder([a, b])
    send()
    const saved = await edit
    const after = [...store.data(a).pins]
    const acrossTiers = await store.reorder([a, b])
    const single = await store.reorder([a])
    const stale = await store.markSeen(a, 'old', () => 'new')
    const done = store.pendingEdit(a) === undefined
    app.unmount()
    return { before, after, busy, concurrent, drag, acrossTiers, single, count, saved, noop, stale, done }
  })
  // CHECK refresh-rank-lock
  assert.deepEqual(result, {
    before: [],
    after: ['a'],
    busy: true,
    concurrent: false,
    drag: false,
    acrossTiers: false,
    single: false,
    count: 1,
    saved: true,
    noop: true,
    stale: false,
    done: true,
  })
})

test('the ordering lock cancels queued drops on a failed edit or changed peer list and keeps a later sort choice', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const { useSessionReorder } = await import('/src/workspace/sessionReorderStore.ts')
    const { rowKey } = await import('/src/workspace/sessionCatalogStore.ts')
    const out = {}
    for (const mode of ['changed', 'reversed', 'failed', 'reset', 'sort', 'rollback', 'good', 'temporary']) {
      const [a, b] = ['left', 'right'].map((target) => ({ target, epoch: 'run', threadId: 'shared' }))
      const peers = Vue.shallowRef(
        new Map([
          [rowKey(a), [a, b]],
          [rowKey(b), [a, b]],
        ]),
      )
      const sort = Vue.ref('title'),
        generation = Vue.ref(0)
      let edit, finish
      const wait = new Promise((resolve) => {
        edit = resolve
      })
      const writes = [],
        messages = []
      const scoped = Vue.effectScope()
      const api = scoped.run(() =>
        useSessionReorder({
          batchMode: Vue.ref(false),
          archived: Vue.ref(false),
          reorderPeers: peers,
          list: Vue.ref(null),
          sort,
          prefs: {
            pendingEdit: () => wait,
            reorder: (rows) => {
              writes.push(rows.map((x) => x.target))
              return new Promise((resolve) => {
                finish = resolve
              })
            },
          },
          currentRow: (r) => r,
          showToast: (msg) => messages.push(msg),
          resetOn: [generation],
        }),
      )
      api.move(a, 1)
      const busy = !api.reorderable(b)
      api.move(b, -1)
      if (mode === 'changed') peers.value = new Map([[rowKey(a), [a]]])
      if (mode === 'reversed') peers.value = new Map([[rowKey(a), [b, a]]])
      if (mode === 'reset') generation.value++
      await Vue.nextTick()
      edit(mode !== 'failed')
      await new Promise((resolve) => setTimeout(resolve, 0))
      if (mode === 'sort') sort.value = 'directory'
      if (finish) finish(mode === 'temporary' ? 'temporary' : mode === 'good')
      await Vue.nextTick()
      out[mode] = { busy, writes, messages, sort: sort.value }
      scoped.stop()
    }
    return out
  })
  const idle = { busy: true, writes: [], messages: [], sort: 'title' }
  const once = { ...idle, writes: [['right', 'left']] }
  // CHECK refresh-rank-generation
  assert.deepEqual(results.failed, idle)
  assert.deepEqual(results.reset, idle)
  for (const mode of ['changed', 'reversed'])
    assert.deepEqual(results[mode], { ...idle, messages: ['会话列表已变化，请重新拖动。'] })
  // CHECK refresh-rank-sort
  assert.deepEqual(results.sort, { ...once, sort: 'directory' })
  assert.deepEqual(results.rollback, once)
  assert.deepEqual(results.good, { ...once, sort: 'manual' })
  assert.deepEqual(results.temporary, { ...once, sort: 'manual', messages: ['手动排序仅在本次连接中保留。'] })
})
