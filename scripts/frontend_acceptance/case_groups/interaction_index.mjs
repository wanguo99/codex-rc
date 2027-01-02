import { check } from './check.mjs'

// Keep the two subscriptions distinct even when they use the same raw thread ID.
export async function subscriptions(page, legacy) {
  const outcome = await page.evaluate(async () => {
    const { createInteractionSnapshotReads } = await import('/src/application/interactions/index.ts')
    const { ApiError } = await import('/src/adapters/http/client.ts')
    const { store, scope, read, data, index, pending, versions } = window.make()
    const [first, second] = await Promise.all([read(), read()])
    const detail = [first === second, first.drafts === second.drafts, first.pending[0].key]
    const release = Promise.withResolvers()
    data.nextIndex = () => release.promise
    versions.value.east.revision = 2
    const directory = store.readIndex(scope, new AbortController().signal)
    const live = store.refreshChangedPending(scope)
    release.resolve(index(2))
    const [loaded] = await Promise.all([directory, live])
    store.publishIndex(loaded)
    const shared = [data.signals.length, loaded.sequence, pending.value[0].revision]
    const orders = []
    let current = true
    let revision = ['old']
    const cache = createInteractionSnapshotReads(
      () => JSON.stringify(revision),
      (source, signal, valid) => {
        const task = Promise.withResolvers()
        orders.push({ source, signal, valid, ...task })
        return task.promise
      },
    )
    const run = (source) =>
      cache.read(source, new AbortController().signal, () => current).catch((e) => [e.name, e.message])
    const east = run(scope)
    const shifted = run({ ...scope, epoch: 'next' })
    const distinct = orders.map((o) => [o.source.epoch, o.signal.aborted])
    orders[0].resolve('old-epoch')
    orders[1].resolve('new-epoch')
    const epochs = [distinct, await east, await shifted]
    const before = run(scope)
    revision = ['new']
    const after = run(scope)
    const canceled = [orders[2].signal.aborted, orders[3].valid()]
    orders[2].resolve('obsolete')
    orders[3].resolve('fresh')
    const replacement = [canceled, await before, await after]

    const west = { ...scope, target: 'west' }
    const x = run(scope),
      y = run(west)
    cache.invalidate('east')
    const isolated = [orders[4].signal.aborted, orders[5].signal.aborted]
    orders[4].resolve('stale')
    orders[5].resolve('west')
    const target = [isolated, await x, await y]
    const one = run(scope),
      two = run(west)
    cache.invalidate()
    const all = orders.slice(6).map((o) => o.signal.aborted)
    orders[6].resolve('stale')
    orders[7].resolve('stale')
    const cleared = [all, await one, await two]
    const success = run(scope),
      refused = run(west)
    current = false
    orders[8].resolve('stale')
    orders[9].reject(new ApiError('forbidden', 403))
    return { detail, shared, epochs, replacement, target, cleared, late: [await success, await refused] }
  })
  const stale = ['Error', '待处理请求已变化，请重新核对。']
  check('W18-777', outcome.detail, [true, true, 'item'])
  check('W18-778', outcome.shared, [1, 1, 2])
  check('W18-779', outcome.epochs, [
    [
      ['e1', false],
      ['next', false],
    ],
    'old-epoch',
    'new-epoch',
  ])
  check('W18-780', outcome.replacement, [[true, true], stale, 'fresh'])
  check('W18-781', legacy.slice(0, 2), ['AbortError', true])
  check('W18-782', legacy.slice(2, 4), ['AbortError', true])
  check('W18-783', outcome.target, [[true, false], stale, 'west'])
  check('W18-784', outcome.cleared, [[true, true], stale, stale])
  check('W18-785', legacy[8], 'TimeoutError')
  check('W18-786', outcome.late, [stale, stale])
}
export async function reuse(page) {
  const result = await page.evaluate(async () => {
    const { reuseInteractionSnapshot, sameRequestKeys } = await import('/src/domain/interactionWindows.ts')
    const a = {
      method: 'item/commandExecution/requestApproval',
      key: 'a',
      command: 'first',
      options: ['accept', 'decline'],
    }
    const b = { ...a, key: 'b' }
    const source = {
      pending: [a, b],
      needsAttention: true,
      permitted: true,
      messagePermitted: true,
      complete: true,
      blocked: false,
    }
    const reuse = (overrides) =>
      reuseInteractionSnapshot(source, { ...structuredClone(source), ...overrides })
    const flags = ['permitted', 'messagePermitted', 'complete', 'blocked', 'needsAttention'].map((key) => {
      const result = reuse({ [key]: !source[key] })
      return [
        result !== source,
        result[key] !== source[key],
        result.pending[0] === a,
        result.pending[1] === b,
      ]
    })
    const same = reuse({})
    const changed = reuse({ pending: [{ ...a, command: 'second' }, { ...b }] })
    const reverse = Object.fromEntries(Object.entries(a).reverse())
    const reordered = reuse({ pending: [reverse, b] })
    const moved = reuse({ pending: [b, a] })
    return {
      same: [same === source, same.pending[0] === a, same.pending[1] === b],
      flags,
      change: [
        changed !== source,
        changed.pending[0] !== a,
        changed.pending[0].command,
        changed.pending[1] === b,
      ],
      fields: [reordered !== source, reordered.pending[0] === reverse, reordered.pending[1] === b],
      moved: [
        moved !== source,
        moved.pending.map((x) => x.key),
        sameRequestKeys(['a', 'b'], ['b', 'a']),
        sameRequestKeys(['a', 'b'], ['a']),
        sameRequestKeys(['a', 'b'], ['a', 'b']),
      ],
    }
  })
  check('W18-787', result.same, [true, true, true])
  check('W18-788', result.flags, Array(5).fill([true, true, true, true]))
  check('W18-789', result.change, [true, true, 'second', true])
  check('W18-790', result.fields, [true, true, true])
  check('W18-791', result.moved, [true, ['b', 'a'], false, false, true])
}

export async function parallelIndex(page) {
  const observed = await page.evaluate(async () => {
    const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
    const { readPendingIndex } = await import('/src/adapters/v2/interactions.ts')
    const { store, data, pending, versions, scope, environments } = window.make()
    const west = { ...scope, target: 'west', epoch: 'w1' }
    versions.value.east.revision = 2
    versions.value.west = { revision: 2, epoch: 'w1' }
    environments.value.push({ ...environments.value[0], target: 'west' })
    const held = Promise.withResolvers()
    const calls = []
    const before = window.fetch
    let stale = false
    bindSessionDevice('fixture')
    window.fetch = async (path, init) => {
      calls.push([path, init.method])
      const targetId = path.split('/')[4]
      if (targetId === 'west') await held.promise
      return Response.json({
        targetId,
        epoch: stale ? 'retired' : versions.value[targetId].epoch,
        revision: 2,
        complete: true,
        items: [
          {
            threadId: 't',
            title: 'example',
            pendingCount: 1,
            pendingKeys: ['same'],
            pendingUncertain: false,
            attached: true,
            blockingAttention: true,
          },
        ],
      })
    }
    data.nextIndex = (ref, signal) => readPendingIndex('/targets/' + ref.target, ref, signal)
    const read = (source) => store.readIndex(source, new AbortController().signal)
    const visible = () => pending.value.map((i) => [i.target, i.revision, i.items[0]?.pendingKeys])
    try {
      const first = read(scope)
      const waiting = read(west)
      const history = read(scope)
      const a = await first
      store.publishIndex(a)
      const active = visible()
      const reused = await history
      const duplicate = [a.sequence === reused.sequence, a.index === reused.index, calls.length]
      store.publishIndex(reused)
      held.resolve()
      store.publishIndex(await waiting)
      const all = visible()
      const parallel = calls.slice()
      stale = true
      const mismatch = await read(scope)
      store.publishIndex(mismatch)
      return { parallel, active, duplicate, all, mismatch: [mismatch.error?.status, visible()] }
    } finally {
      held.resolve()
      window.fetch = before
      bindSessionDevice(null)
    }
  })
  const east = ['east', 2, ['same']]
  const both = [east, ['west', 2, ['same']]]
  check('W18-792', observed.parallel, [
    ['/api/v2/targets/east/pending', 'GET'],
    ['/api/v2/targets/west/pending', 'GET'],
  ])
  check('W18-793', observed.active, [east])
  check('W18-794', [observed.duplicate, observed.all], [[true, true, 2], both])
  check('W18-795', observed.mismatch, [409, both])
}

export async function verification(page, notes) {
  const observed = await page.evaluate(async () => {
    const { store, pending, scope, data, index, versions, fetch } = window.make()
    const current = () => [
      store.interactionStatus(scope),
      pending.value[0].items[0]?.pendingKeys,
      store.pendingNotice.value,
    ]
    const hold = Promise.withResolvers()
    data.busy = true
    data.nextIndex = () => hold.promise
    const job = fetch()
    const busy = current()
    data.busy = false
    hold.resolve(index(1))
    await job
    data.nextIndex = null
    const restored = current()
    data.status = 503
    await fetch()
    const first = current()
    await fetch()
    const second = current()
    data.status = 0
    await fetch()
    const healthy = current()
    const late = Promise.withResolvers()
    data.nextIndex = () => late.promise
    const old = fetch()
    versions.value.east.revision = 2
    data.nextIndex = () => index(2)
    await fetch()
    late.reject(Error('previous failure'))
    await old
    return {
      busy,
      restored,
      first,
      second,
      healthy,
      late: [current(), pending.value[0].revision, pending.value[0].complete],
    }
  })
  const waiting = ['waiting', ['item'], '']
  const ready = ['ready', ['item'], '']
  const reason = (text) => '合成设备 · 待处理列表未更新（' + text + '）'
  check('W18-796', [observed.busy, observed.restored], [waiting, ready])
  check('W18-797', observed.first, waiting)
  check('W18-798', observed.second, ['waiting', ['item'], reason('设备暂时无响应')])
  check('W18-799', observed.healthy, ready)
  check('W18-800', observed.late, [ready, 2, true])
  const expected = [
    ['W18-801', '设备读取繁忙，正在重试'],
    ['W18-802', '请求频率过高，稍后重试'],
    ['W18-803', '设备连接已变化'],
    ['W18-804', '设备暂时无响应'],
    ['W18-805', '读取超时，正在重试'],
    ['W18-806', '读取失败，正在重试'],
  ]
  for (const [i, [id, text]] of expected.entries()) {
    check(id, notes[i], ['', reason(text), ''])
  }
}

// Inspect the delay requested by the real HTTP client. Advance its retry without waiting wall time.
export async function contention(page) {
  const results = await page.evaluate(async () => {
    const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
    const { readPendingIndex } = await import('/src/adapters/v2/interactions.ts')
    const native = window.fetch
    const schedule = window.setTimeout
    const scope = { target: 'east', epoch: 'e' }
    async function attempt(after, mode) {
      bindSessionDevice('first', true)
      const controller = new AbortController()
      const calls = [],
        delays = []
      let held = 0
      window.fetch = async (path, init) => {
        calls.push(path === '/api/v2/targets/east/pending' && init.method === 'GET')
        if (mode === 'release' && calls.length === 2)
          return Response.json({ targetId: 'east', epoch: 'e', revision: 5, complete: true, items: [] })
        return Response.json(
          { detail: 'fixture busy' },
          { status: 429, headers: after ? { 'Retry-After': after } : {} },
        )
      }
      window.setTimeout = (fn, ms, ...args) => {
        if (ms < 1000 || ms >= 3150) return schedule(fn, ms, ...args)
        delays.push(ms)
        return schedule(() => {
          if (mode === 'new') bindSessionDevice('new', true)
          if (mode === 'deadline') controller.abort(new DOMException('fixture deadline', 'TimeoutError'))
          fn(...args)
        }, 0)
      }
      const outcome = await readPendingIndex('/targets/east', scope, controller.signal, () => held++).then(
        (r) => r.revision,
        (e) => e.status || e.name,
      )
      return [
        calls.length,
        calls.every(Boolean),
        held,
        delays.length,
        delays.every((ms) => ms >= Number(after) * 1000 && ms < Number(after) * 1000 + 150),
        outcome,
      ]
    }
    try {
      return [
        await attempt('3', 'release'),
        await attempt(null, 'release'),
        await attempt('4', 'release'),
        await attempt('1', 'always'),
        await attempt('1', 'deadline'),
        await attempt('1', 'new'),
      ]
    } finally {
      window.fetch = native
      window.setTimeout = schedule
      bindSessionDevice(null)
    }
  })
  check('W18-807', results[0], [2, true, 1, 1, true, 5])
  check('W18-808', results.slice(1, 3), Array(2).fill([1, true, 0, 0, true, 429]))
  check('W18-809', results.slice(3, 5), [
    [3, true, 2, 2, true, 429],
    [1, true, 1, 1, true, 'TimeoutError'],
  ])
  check('W18-810', results[5], [1, true, 1, 1, true, 409])
}
export async function scheduling(page, actual) {
  const extra = await page.evaluate(async () => {
    const { scope, versions, environments, store, data, pending, index } = window.make()
    const calls = []
    const held = Promise.withResolvers()
    data.nextIndex = async (ref) => {
      calls.push(ref.epoch)
      await held.promise
      return { ...index(3), epoch: ref.epoch }
    }
    store.queuePendingRefresh(scope)
    const current = calls.length
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    versions.value = { east: { epoch: 'e2', revision: 2 } }
    store.queuePendingRefresh({ ...scope, epoch: 'e2' })
    versions.value = { east: { epoch: 'e3', revision: 3 } }
    store.queuePendingRefresh({ ...scope, epoch: 'e3' })
    const background = calls.length
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
    // Resume the queue without replacing the queued east entry.
    store.queuePendingRefresh({ target: 'inaccessible', epoch: 'unused' })
    held.resolve()
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    const latest = [calls, pending.value.map((i) => [i.epoch, i.revision]), environments.value.length]
    store.cancelPendingReads()
    return { current, background, latest }
  })
  check('W18-811', actual.seen[0], ['east', 100])
  check('W18-812', [actual.omitted, extra.background, extra.latest[0]], [0, 0, ['e3']])
  check('W18-813', extra.latest, [['e3'], [['e3', 3]], 1])
  check(
    'W18-814',
    [actual.seen, actual.parallel, actual.continued],
    [
      [
        ['east', 100],
        ['beta', 1000],
        ['gamma', 1900],
        ['delta', 2800],
      ],
      3,
      4,
    ],
  )
  check(
    'W18-815',
    [extra.current, actual.published, actual.seen.filter(([target]) => target === 'east').length],
    [0, [['east', 2]], 1],
  )
  check(
    'W18-828',
    [actual.aborted, actual.seen.some(([target]) => target === 'extra'), actual.published],
    [true, false, [['east', 2]]],
  )
}
export async function authorization(page) {
  const outcomes = await page.evaluate(async () => {
    const { ApiError } = await import('/src/adapters/http/client.ts')
    const checked = []
    for (const code of [401, 403, 404]) {
      const { data, store, scope, versions, pending } = window.make()
      data.status = code
      await store.refreshChangedPending(scope)
      const current = data.alerts.splice(0)
      const hold = Promise.withResolvers()
      data.nextIndex = () => hold.promise
      const delayed = store.refreshChangedPending(scope)
      const previous = versions.value
      versions.value = { east: { epoch: 'replacement', revision: 2 } }
      store.applyPendingVersions(versions.value, previous)
      hold.reject(new ApiError('obsolete', code))
      await delayed
      checked.push([code, current, [data.alerts, pending.value.length, store.pendingNotice.value]])
    }
    return checked
  })
  for (const [i, [id, code, notice]] of [
    ['W18-816', 401, 'expired'],
    ['W18-817', 403, 'east'],
    ['W18-818', 404, 'east'],
  ].entries()) {
    check(id, outcomes[i].slice(0, 2), [code, [notice]])
    check('W18-819', outcomes[i][2], [[], 0, ''])
  }
}

export async function publishing(page) {
  const observed = await page.evaluate(async () => {
    const { store, data, index, fetch, pending, scope, versions, row } = window.make()
    const status = () => [
      pending.value[0]?.revision ?? null,
      pending.value[0]?.complete ?? null,
      pending.value[0]?.items[0]?.pendingKeys ?? null,
      store.interactionStatus(scope),
    ]
    const gate = Promise.withResolvers()
    versions.value.east.revision = 3
    let attempts = 0
    data.nextIndex = () => (++attempts === 1 ? index(2, []) : gate.promise)
    await fetch()
    const older = [status(), attempts]
    gate.resolve(index(3, [{ ...row, pendingKeys: ['current'] }]))
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    const updated = status()
    data.nextIndex = () => index(5)
    await fetch()
    data.nextIndex = () => index(4, [])
    await fetch()
    const preserved = status()
    data.nextIndex = () => ({ ...index(6, []), complete: false })
    await fetch()
    const uncertain = status()
    data.nextIndex = () => index(7)
    store.denyPendingTarget('east')
    await store.refreshChangedPending(scope)
    const denied = status()
    await fetch()
    return { older, updated, preserved, uncertain, denied, restored: status() }
  })
  check('W18-820', observed.updated, [3, true, ['current'], 'ready'])
  check('W18-821', observed.older, [[1, true, ['item'], 'ready'], 2])
  check('W18-822', observed.preserved, [5, true, ['item'], 'ready'])
  check('W18-823', observed.uncertain, [5, false, ['item'], 'waiting'])
  check(
    'W18-824',
    [observed.denied, observed.restored],
    [
      [null, null, null, 'gone'],
      [7, true, ['item'], 'ready'],
    ],
  )
}
export async function retiring(page) {
  const result = await page.evaluate(async () => {
    const rows = []
    for (const trigger of ['deny', 'remove', 'epoch']) {
      const { draft, respond, state, store, scope, data, pending, versions, index } = window.make()
      versions.value.west = { epoch: 'w1', revision: 1 }
      pending.value.push({ ...index(), target: 'west', epoch: 'w1' })
      const form = await draft()
      form.values.q = 'draft'
      data.fail = 'late'
      await respond().catch(() => {})
      const before = [state(), store.hasAnswerDraft()]
      const held = Promise.withResolvers()
      data.nextIndex = () => held.promise
      const delayed = store.refreshChangedPending(scope)
      const previous = versions.value
      if (trigger === 'deny') store.denyPendingTarget(scope.target)
      else {
        versions.value = {
          west: previous.west,
          ...(trigger === 'epoch' ? { east: { epoch: 'renewed', revision: 1 } } : {}),
        }
        store.applyPendingVersions(versions.value, previous)
      }
      held.resolve(index(9))
      await delayed
      rows.push([
        trigger,
        before,
        state(),
        store.hasAnswerDraft(),
        pending.value.map((i) => [i.target, i.epoch]),
        data.alerts,
        data.signals.at(-1).aborted,
      ])
    }
    return rows
  })
  for (const [i, [id, trigger]] of [
    ['W18-825', 'deny'],
    ['W18-826', 'remove'],
    ['W18-827', 'epoch'],
  ].entries()) {
    check(id, result[i], [trigger, ['unknown', true], null, false, [['west', 'w1']], [], true])
  }
}

export async function reset(page) {
  const outcome = await page.evaluate(async () => {
    const { data, respond, state, draft, store, pending, scope, versions } = window.make()
    const form = await draft()
    form.values.q = 'draft'
    data.fail = 'late'
    await respond().catch(() => {})
    store.disconnectPending(true)
    const lock = [state(), data.sent.length, store.hasAnswerDraft()]
    const disconnected = [
      pending.value[0].complete,
      pending.value[0].items[0].pendingKeys,
      store.interactionStatus(scope),
    ]
    let clears = 0
    store.interactionDock.value = { clear: () => clears++, isDelivering: () => false }
    store.closeInlineInteraction('item')
    const hidden = store.activeInteraction.value === undefined
    store.cancelPendingReads()
    store.clearInteractionPresentation()
    const retired = [
      hidden,
      store.activeInteraction.value?.hiddenKeys,
      clears,
      state(),
      store.hasAnswerDraft(),
    ]

    const set = window.setTimeout,
      clear = window.clearTimeout
    let queued = false,
      canceled = false
    window.setTimeout = (run, ms, ...args) => {
      if (ms > 0 && ms <= 900) {
        queued = true
        return -77
      }
      return set(run, ms, ...args)
    }
    window.clearTimeout = (timer) => {
      if (timer === -77) canceled = true
      else clear(timer)
    }
    try {
      const held = Promise.withResolvers()
      data.nextIndex = () => held.promise
      versions.value.east.revision = 2
      store.queuePendingRefresh(scope)
      store.queuePendingRefresh(scope)
      const first = data.signals.at(-1)
      store.cancelPendingReads()
      held.resolve(null)
      await Promise.resolve()
      return {
        lock,
        disconnected,
        retired,
        clean: [queued, canceled, first.aborted, data.signals.length, data.sent.length],
      }
    } finally {
      window.setTimeout = set
      window.clearTimeout = clear
    }
  })
  check('W18-829', outcome.lock, ['unknown', 1, true])
  check('W18-830', outcome.disconnected, [false, ['item'], 'waiting'])
  check('W18-831', outcome.retired, [true, [], 1, null, false])
  check('W18-832', outcome.clean, [true, true, true, 1, 1])
}
