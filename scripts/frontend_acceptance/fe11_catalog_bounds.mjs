// Isolated Vue modules with synthetic read ports. Both abort clocks below run at native speed.
import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../../frontend/tests/fixtures/component.mjs'

test('W08-009,104 independent first-page and background read schedules', { timeout: 40000 }, async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { effectScope, ref, nextTick } = window.Vue
    const { useSessionMessageTimes } = await import('/src/features/catalog/sessionMessageTimes.ts')
    const { useCatalogCoordinator } = await import('/src/features/catalog/useCatalogCoordinator.ts')
    const { useSessionCatalog } = await import('/src/features/catalog/sessionCatalogStore.ts')
    const { catalogFailure, workspaceReadReason } = await import('/src/shared/readFailure.ts')
    const timers = []
    const timeout = AbortSignal.timeout.bind(AbortSignal)
    AbortSignal.timeout = (ms) => {
      const entry = { ms, start: performance.now(), signal: timeout(ms) }
      timers.push(entry)
      return entry.signal
    }
    const trace = (signal) => {
      const timer = timers.find((x) => x.signal.aborted && x.signal.reason === signal.reason)
      return [timer?.ms, signal.reason?.name, Math.round(performance.now() - timer?.start)]
    }
    const owner = effectScope()
    const thread = (id) => ({ id, status: 'notLoaded' })
    const pageOf = (id) => ({
      target: 'east',
      epoch: 'one',
      loadedIds: [id],
      loadedComplete: true,
      nextCursor: null,
      rows: [thread(id)],
    })
    async function firstPage(known) {
      const projection = owner.run(() => useSessionCatalog((x) => x))
      const calls = [],
        signals = new Set()
      const active = Promise.withResolvers()
      let alarm
      const read = (kind, signal) => {
        calls.push(kind)
        signals.add(signal)
      }
      const source = {
        async readActiveCatalog(_target, signal) {
          read('active', signal)
          return active.promise
        },
        async readTargetCatalog(_target, _query, signal) {
          read('history', signal)
          if (!known) return pageOf('history')
          return new Promise((_, reject) =>
            signal.addEventListener(
              'abort',
              () => {
                alarm = trace(signal)
                reject(signal.reason)
              },
              { once: true },
            ),
          )
        },
      }
      const coordinator = owner.run(() =>
        useCatalogCoordinator({
          projection,
          source,
          catalogQuery: ref({ search: '', archived: false }),
          filter: ref('all'),
          targetFilter: ref(''),
          list: ref(null),
          versions: ref(known ? { east: { epoch: 'one', revision: 1 } } : null),
          loading: ref(true),
          current: ref(null),
          identityCurrent: () => true,
          refreshInProgress: () => false,
          classify: catalogFailure,
          reason: workspaceReadReason,
          label: (x) => x,
          readIndex: async (scope, signal) => {
            read('index ' + scope.epoch, signal)
            return { index: scope }
          },
          currentIndexRead: () => true,
          publishIndex: () => {},
          auth: { revalidateRecovery: async () => true },
          onActive: async () => null,
          onReady: async () => {},
        }),
      )
      const access = {
        allowed: new Set(['east']),
        manageable: new Set(['east']),
        scopeValid: (s) => s.target === 'east' && s.epoch === 'one',
      }
      const reading = coordinator.readCatalog(access, undefined, new AbortController().signal, () => true)
      const before = calls.slice()
      active.resolve(pageOf('live'))
      const answer = await reading
      return {
        before,
        calls,
        signals: signals.size,
        alarm,
        failures: answer.pageFailures,
        ids: projection.refs.value.map((x) => x.threadId),
      }
    }
    async function background() {
      const row = (target, threadId) => ({ target, epoch: 'one', threadId, thread: thread(threadId) })
      const rows = ref([row('east', 'a'), row('east', 'b'), row('west', 'c'), row('third', 'd')])
      const calls = [],
        sort = ref('message-recent')
      let alarm
      const second = Promise.withResolvers()
      const source = {
        updating: () => false,
        identityKey: () => 'fixture',
        current: () => true,
        retryDelay: () => undefined,
        read(item, _archive, signal) {
          const job = Promise.withResolvers()
          const { target, threadId } = item
          calls.push({ id: target + '/' + threadId, job })
          if (threadId === 'a')
            signal.addEventListener(
              'abort',
              () => {
                alarm = trace(signal)
                job.reject(signal.reason)
              },
              { once: true },
            )
          if (threadId === 'b') second.resolve()
          return job.promise
        },
      }
      const result = owner.run(() => useSessionMessageTimes(rows, ref(false), sort, source))
      const ids = () => calls.map((x) => x.id)
      const start = ids()
      calls[1].job.resolve({ lastMessageAt: 30 })
      await nextTick()
      const afterWest = ids()
      calls[2].job.resolve({ lastMessageAt: 40 })
      await nextTick()
      const afterThird = ids()
      await second.promise
      calls[3].job.resolve({ lastMessageAt: 20 })
      await nextTick()
      const times = () => result.timedRows.value.map((row) => row.thread.lastMessageAt ?? null)
      const before = times()
      rows.value = rows.value.slice(1)
      sort.value = 'title'
      await nextTick()
      sort.value = 'message-recent'
      await nextTick()
      return { start, afterWest, afterThird, alarm, before, after: times(), all: ids() }
    }
    try {
      return await Promise.all([firstPage(true), firstPage(false), background()])
    } finally {
      owner.stop()
      AbortSignal.timeout = timeout
    }
  })
  const [known, unknown, clock] = result
  assert.deepEqual(known.before, ['index one', 'active'])
  assert.deepEqual(known.calls, ['index one', 'active', 'history'])
  assert.deepEqual(unknown.before, ['active'])
  assert.deepEqual(unknown.calls, ['active', 'index one', 'history'])
  assert.deepEqual([known.signals, unknown.signals], [1, 1])
  assert.deepEqual(known.alarm.slice(0, 2), [12000, 'TimeoutError'])
  assert.deepEqual(known.failures, ['east · 历史目录暂不可用（读取超时，正在重试）'])
  assert.deepEqual(known.ids, ['live'])
  assert.deepEqual(unknown.ids, ['live', 'history'])
  assert.deepEqual(unknown.failures, [])
  assert.deepEqual(clock.start, ['east/a', 'west/c'])
  assert.deepEqual(clock.afterWest, ['east/a', 'west/c', 'third/d'])
  assert.deepEqual(clock.afterThird, ['east/a', 'west/c', 'third/d'])
  assert.deepEqual(clock.alarm.slice(0, 2), [15000, 'TimeoutError'])
  assert.deepEqual(clock.before, [null, 20, 30, 40])
  assert.deepEqual(clock.after, [20, 30, 40])
  assert.deepEqual(clock.all, ['east/a', 'west/c', 'third/d', 'east/b'])
  t.diagnostic(JSON.stringify({ firstMs: known.alarm[2], backgroundMs: clock.alarm[2] }))
})

test('W08-015,064 history authority, completeness and multi-hop cursor cycle', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { mergeActiveCatalog } = await import('/src/domain/environment.ts')
    const { continueCatalog } = await import('/src/features/catalog/catalogRefresh.ts')
    const common = { target: 'east', epoch: 'one' }
    const live = {
      ...common,
      rows: [{ id: 'live' }, { id: 'same', status: 'active' }],
      loadedIds: ['live', 'same'],
      nextCursor: null,
    }
    const history = {
      ...common,
      rows: [{ id: 'same', status: 'notLoaded' }, { id: 'cold' }],
      loadedIds: [],
      nextCursor: 'a',
    }
    const merged = (x, y) =>
      mergeActiveCatalog({ ...live, loadedComplete: x }, { ...history, loadedComplete: y })
    const both = merged(true, true)
    const complete = [both, merged(true, false), merged(false, true), merged(false, false)].map(
      (x) => x.loadedComplete,
    )
    const sent = [],
      received = []
    let reason
    try {
      await continueCatalog(
        both,
        5,
        async (_, cursor) => {
          sent.push(cursor)
          return { ...history, rows: [], nextCursor: cursor === 'a' ? 'b' : 'a' }
        },
        (chunk) => received.push(chunk.nextCursor),
        () => true,
      )
    } catch (e) {
      reason = e.message
    }
    return { both, complete, sent, received, reason }
  })
  assert.deepEqual(result.both.rows, [{ id: 'live' }, { id: 'same', status: 'notLoaded' }, { id: 'cold' }])
  assert.deepEqual(result.both.loadedIds, ['live'])
  assert.equal(result.both.nextCursor, 'a')
  assert.deepEqual(result.complete, [true, false, false, false])
  assert.deepEqual(result.sent, ['a', 'b'])
  assert.deepEqual(result.received, ['b', 'a'])
  assert.equal(result.reason, '会话分页未推进')
})

test('W09-039–045 partial search, removed rows and disposal have distinct outcomes', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { effectScope, ref, nextTick } = window.Vue
    const { useSessionSearch } = await import('/src/features/catalog/sessionSearch.ts')
    const { catalogFailure } = await import('/src/shared/readFailure.ts')
    const { ApiError } = await import('/src/shared/requestFailure.ts')
    const row = (target) => ({
      target,
      epoch: 'one',
      threadId: 'same',
      label: target,
      thread: { title: 'row', cwd: '/fixture' },
    })
    const east = row('east'),
      west = row('west')
    const pageOf = (extra) => ({ matches: [{ excerpt: 'needle' }], ...extra })
    const outcomes = []
    for (const kind of [401, 403, 404, 503, 'partial', 'limit']) {
      const owner = effectScope()
      const trace = []
      try {
        const search = owner.run(() =>
          useSessionSearch(ref([east, west]), ref('needle'), ref(false), {
            read: async (row) => {
              trace.push(row.target)
              if (row.target === 'west') return pageOf()
              if (typeof kind === 'number') throw new ApiError('synthetic', kind)
              return pageOf(kind === 'partial' ? { partialCount: 1 } : { limitReached: true })
            },
            current: () => true,
            classify: catalogFailure,
            expired: () => trace.push('expired'),
            forbidden: (row) => trace.push('denied ' + row.target),
          }),
        )
        await search.scan()
        outcomes.push([
          kind,
          trace,
          search.status.value,
          search.results.value.map((row) => row.target),
          search.busy.value,
        ])
      } finally {
        owner.stop()
      }
    }
    const rows = ref([east, west]),
      pending = Promise.withResolvers(),
      last = Promise.withResolvers()
    const owner = effectScope()
    let signal
    const search = owner.run(() =>
      useSessionSearch(rows, ref('needle'), ref(false), {
        read: async (row, _query, ctl) => {
          signal = ctl
          if (row.target === 'east') return pageOf()
          return rows.value.length === 2 ? pending.promise : last.promise
        },
        current: () => true,
        classify: catalogFailure,
      }),
    )
    const first = search.scan()
    await nextTick()
    const loaded = search.results.value.map((row) => row.target)
    rows.value = []
    await nextTick()
    const removed = search.scans.size
    pending.resolve(pageOf())
    await first
    const late = search.scans.size
    rows.value = [west]
    const second = search.scan()
    const busy = search.busy.value
    owner.stop()
    const aborted = signal.aborted
    last.resolve(pageOf())
    await second
    return {
      outcomes,
      loaded,
      removed,
      late,
      busy,
      aborted,
      after: search.scans.size,
      locked: search.busy.value,
    }
  })
  const partial = '已查 2 个会话 · 部分内容未能检查'
  assert.deepEqual(result.outcomes, [
    [401, ['east', 'expired'], '', [], false],
    [403, ['east', 'denied east', 'west'], partial, ['west'], false],
    [404, ['east', 'denied east', 'west'], partial, ['west'], false],
    [503, ['east', 'west'], partial, ['west'], false],
    ['partial', ['east', 'west'], partial, ['east', 'west'], false],
    ['limit', ['east', 'west'], partial, ['east', 'west'], false],
  ])
  assert.deepEqual(result.loaded, ['east'])
  assert.equal(result.removed, 0)
  assert.equal(result.late, 0)
  assert.deepEqual([result.busy, result.aborted, result.after, result.locked], [true, true, 0, false])
})
