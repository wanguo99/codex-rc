import { assert, component, test } from './harness.mjs'

// The store and operation preflight come from the pinned frontend. All reads,
// receipts, replacement versions and clocks below are local synthetic inputs.
async function model(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { useSessionInteractions } = await import('/src/workspace/sessionInteractionStore.ts')
    const { ApiError } = await import('/src/api.ts')
    const { ref } = window.Vue
    window.make = () => {
      const scope = { target: 'east', threadId: 't', epoch: 'e1' }
      const row = { threadId: 't', title: '示例', pendingCount: 1, pendingKeys: ['item'] }
      const index = (revision = 1, items = [row]) => ({ ...scope, revision, items, complete: true })
      const pending = ref([index()])
      const selected = ref(scope)
      const archived = ref(false)
      const appearance = ref({ autoInteractionPopup: false })
      const versions = ref({ east: { epoch: 'e1', revision: 1 } })
      const environments = ref([
        { target: 'east', connection: 'online', manageable: true, label: '合成设备' },
      ])
      const query = {
        key: 'item',
        title: '提问',
        method: 'agentMessage/asyncQuestion',
        options: [],
        submitted: false,
        blocking: false,
        contextVersion: 'a'.repeat(64),
        dismissVersion: 'b'.repeat(64),
        questions: [{ id: 'q', question: '说明', header: '1', isOther: true, options: [{ label: '可选' }] }],
      }
      const data = {
        active: true,
        write: true,
        notify: true,
        query,
        opened: [],
        alerts: [],
        scheduled: 0,
        signals: [],
        sent: [],
      }
      const store = useSessionInteractions({
        pending,
        selected,
        archived,
        appearance,
        versions,
        environments,
        visibleRows: ref([]),
        environmentLoaded: ref(true),
        isActive: () => data.active,
        identityCurrent: (signal) => data.active && !signal?.aborted,
        writeReady: () => data.write,
        canNotify: () => data.notify,
        label: (target) => target,
        schedule: () => data.scheduled++,
        expire: () => data.alerts.push('expired'),
        forgetForbidden: (ref) => data.alerts.push(ref.threadId),
        denyTarget: (target) => data.alerts.push(target),
        openSession: (ref) => data.opened.push(ref.threadId),
        readPendingIndex: async (ref, signal, busy) => {
          data.signals.push(signal)
          if (data.busy) busy()
          if (data.nextIndex) return data.nextIndex(ref, signal)
          if (data.status) throw new ApiError('模拟读取失败', data.status)
          return index(versions.value.east.revision)
        },
        readInteractions: async () => ({
          operations: [],
          permitted: !data.denied,
          messagePermitted: !data.messagesBlocked,
          attached: !data.detached,
          pendingUncertain: !!data.uncertain,
          pending: [data.query],
          needsAttention: true,
        }),
        commands: {
          inspectInteractions: async () => !!data.unsettled,
          respond: async (ref, request, value, current, uncertain) => {
            if (!current()) throw Error('stale')
            data.sent.push(value)
            if (data.fail === 'late') uncertain('op')
            if (data.fail) throw Error('模拟提交异常')
            return { id: 'op', state: data.result || 'confirmed' }
          },
        },
      })
      const read = () => store.readInteraction(scope, new AbortController().signal, () => true)
      const draft = async () => (await read()).drafts.get('item')
      const respond = (value = { answers: { q: ['答复'] } }) =>
        store.respondInteraction(scope, data.query, value, () => true)
      const state = () => store.responseState(scope, 'item') ?? null
      const fetch = async () => {
        const read = await store.readIndex(scope, new AbortController().signal)
        store.publishIndex(read)
        return read
      }
      return {
        data,
        scope,
        row,
        index,
        pending,
        selected,
        archived,
        appearance,
        versions,
        environments,
        store,
        read,
        draft,
        respond,
        state,
        fetch,
      }
    }
  })
  return p
}

test('same request preserves the draft; revised versions never reuse choices, secrets or changed prompts', async (t) => {
  const p = await model(t)
  const actual = await p.evaluate(async () => {
    const rows = []
    for (const why of [
      'same',
      'token',
      'text',
      'secret',
      'option',
      'fixed',
      'change',
      'invalid',
      'method',
      'noAnswerVersion',
    ]) {
      const { data, draft, store } = window.make()
      if (why === 'secret') data.query.questions[0].isSecret = true
      if (why === 'fixed') data.query.questions[0].isOther = false
      if (why === 'noAnswerVersion') delete data.query.contextVersion
      const before = await draft()
      const value = why === 'option' ? '可选' : '模拟草稿'
      before.values.q = value
      before.candidates.q = '可选'
      before.confirmed = new Set(['q'])
      data.query = structuredClone(data.query)
      if (!['same', 'token', 'noAnswerVersion'].includes(why)) data.query.contextVersion = 'e'.repeat(64)
      if (['token', 'noAnswerVersion'].includes(why)) data.query.dismissVersion = 'c'.repeat(64)
      if (why === 'change') data.query.questions[0].question = '另一题'
      if (why === 'invalid') data.query.contextIncomplete = true
      if (why === 'method') data.query.method = 'item/tool/requestUserInput'
      const after = await draft()
      rows.push([
        why,
        before === after,
        !!after.confirmed,
        after.values.q ?? null,
        after.reusable?.q ?? null,
        after.candidates.q ?? null,
        store.hasAnswerDraft(),
      ])
    }
    return rows
  })
  // CHECK decisions-version-drafts
  assert.deepEqual(actual, [
    ...['same', 'token'].map((k) => [k, true, true, '模拟草稿', null, '可选', true]),
    ['text', false, false, null, '模拟草稿', null, true],
    ...['secret', 'option', 'fixed', 'change', 'invalid', 'method', 'noAnswerVersion'].map((k) => [
      k,
      false,
      false,
      null,
      null,
      null,
      false,
    ]),
  ])
})

test('single-use response locks, local draft cleanup, delayed rejection and reviewed-unknown notifications', async (t) => {
  const p = await model(t)
  const actual = await p.evaluate(async () => {
    const results = []
    for (const outcome of [
      'early',
      'confirmed',
      'rejected',
      'reviewed',
      'wrongId',
      'plainUnknown',
      'disconnect',
      'clear',
    ]) {
      const { data, state, respond, draft, store } = window.make()
      const form = await draft()
      data.fail = outcome === 'early' ? 'early' : 'late'
      await respond().catch(() => {})
      const before = state()
      if (outcome === 'disconnect') store.disconnectPending(true)
      else if (outcome === 'clear') store.cancelPendingReads()
      else
        store.resolveInteraction({
          id: outcome === 'wrongId' ? 'other' : 'op',
          state:
            outcome === 'confirmed'
              ? 'confirmed'
              : ['reviewed', 'plainUnknown'].includes(outcome)
                ? 'unknown'
                : 'rejected',
          reviewed: outcome === 'reviewed',
        })
      results.push([outcome, before, state(), form.receiptNotice ?? '', data.sent.length])
    }
    return results
  })
  // CHECK decisions-locks
  assert.deepEqual(actual, [
    ['early', null, null, '', 1],
    ['confirmed', 'unknown', 'confirmed', '', 1],
    ['rejected', 'unknown', null, '交互请求未执行，请重新核对。', 1],
    ['reviewed', 'unknown', null, '已人工核对，原操作结果仍未知。', 1],
    ...['wrongId', 'plainUnknown', 'disconnect'].map((k) => [k, 'unknown', 'unknown', '', 1]),
    ['clear', 'unknown', null, '', 1],
  ])
})

test('scope and permission changes prevent stale responses; a revised dismissal unlocks only the corresponding question', async (t) => {
  const p = await model(t)
  const found = await p.evaluate(async () => {
    const { nextTick } = window.Vue
    const { store, scope, data, read, draft, respond, state, pending, index } = window.make()
    const states = []
    for (const flags of [
      { detached: true },
      { denied: true },
      { messagesBlocked: true },
      { uncertain: true },
      { unsettled: true },
      {},
    ]) {
      Object.assign(
        data,
        { detached: false, denied: false, messagesBlocked: false, uncertain: false, unsettled: false },
        flags,
      )
      const s = await read()
      states.push([s.permitted, s.messagePermitted, s.complete, s.blocked, !!s.drafts])
    }
    let initial = await draft()
    initial.values.q = '已填'
    await respond({ dismiss: true })
    await nextTick()
    const before = state()
    data.query = { ...data.query, dismissVersion: '3'.repeat(64) }
    const newer = await draft()
    const after = state()
    data.result = 'awaiting_confirmation'
    await respond()
    await nextTick()
    const hold = state()
    pending.value = [{ ...index(1, []), complete: false }]
    await nextTick()
    const uncertain = [state(), store.hasAnswerDraft(), store.interactionStatus(scope)]
    pending.value = [index(2, [])]
    await nextTick()
    const done = [state(), store.hasAnswerDraft(), store.interactionStatus(scope)]
    return { states, before, after, hold, uncertain, done, sameDraft: newer === initial }
  })
  // CHECK decisions-eligibility
  assert.deepEqual(found.states, [
    [false, true, true, false, true],
    [false, true, true, false, true],
    [true, false, true, false, true],
    [true, true, false, true, false],
    [true, true, true, true, true],
    [true, true, true, false, true],
  ])
  // CHECK decisions-retire
  assert.deepEqual(
    [found.before, found.after, found.hold, found.sameDraft],
    ['confirmed', null, 'awaiting_confirmation', true],
  )
  assert.deepEqual(found.uncertain, ['awaiting_confirmation', true, 'waiting'])
  assert.deepEqual(found.done, [null, false, 'done'])
})

test('inline close set, mode change, mute, archived sessions, authoritative disappearance and shared draft cleanup', async (t) => {
  const p = await model(t)
  const result = await p.evaluate(async () => {
    const { nextTick } = window.Vue
    const { store, data, pending, index, scope, archived, appearance, draft } = window.make()
    const visible = () => !!store.activeInteraction.value
    const view = []
    const row = store.visiblePending.value[0]
    const shared = await draft()
    shared.values.q = '正文'
    shared.dismissed = new Set(['q'])
    store.closeInlineInteraction('item')
    view.push(visible())
    store.chooseInteraction(row)
    view.push(visible(), shared.dismissed.size)
    store.closeInlineInteraction()
    view.push(visible(), data.scheduled)
    pending.value = [index(2, [])]
    await nextTick()
    pending.value = [index(3)]
    await nextTick()
    view.push(visible(), store.hasAnswerDraft())
    store.closeInlineInteraction()
    appearance.value.autoInteractionPopup = true
    await nextTick()
    view.push(visible(), store.globalPopup(scope))
    appearance.value.autoInteractionPopup = false
    await nextTick()
    view.push(visible())
    archived.value = true
    view.push(visible())
    archived.value = false
    data.notify = false
    store.chooseInteraction(row)
    data.notify = true
    const next = await draft()
    next.values.q = '模拟'
    store.clearInteractionPresentation()
    return { view, opened: data.opened, has: store.hasAnswerDraft() }
  })
  // CHECK decisions-presentation
  assert.deepEqual(result, {
    view: [false, true, 0, false, 1, true, false, false, true, true, false],
    opened: ['t'],
    has: false,
  })
})

test('shared reads honor final cancellation, timeout, version change and stale consumer checks', async (t) => {
  const p = await model(t)
  const result = await p.evaluate(async () => {
    const { createSharedSnapshotReads } = await import('/src/workspace/interactionSnapshotReads.ts')
    const scope = { target: 'east', epoch: 'e' }
    const observations = []
    let version = 1
    let valid = true
    const broker = createSharedSnapshotReads(
      (s) => s.target,
      () => version,
      (_, signal, check) =>
        new Promise((resolve, reject) => {
          observations.push({ signal, check, resolve })
          signal.addEventListener('abort', () => reject(signal.reason), { once: true })
        }),
      15000,
    )
    const read = (ctl) => broker.read(scope, ctl.signal, () => valid).catch((e) => e.name)
    const a = new AbortController(),
      b = new AbortController()
    const one = read(a),
      two = read(b)
    a.abort()
    const first = await one
    const retained = !observations[0].signal.aborted
    b.abort()
    const last = await two
    const released = observations[0].signal.aborted
    const stale = read(new AbortController())
    version++
    const validStart = observations[1].check()
    observations[1].resolve('旧数据')
    const staleResult = await stale
    const newer = read(new AbortController())
    valid = false
    observations[2].resolve('其他消费者')
    const notCurrent = await newer
    valid = true
    const gone = read(new AbortController())
    broker.invalidate(scope.target)
    const invalidation = await gone
    const timeout = createSharedSnapshotReads(
      (s) => s.target,
      () => 'ready',
      (_, signal) =>
        new Promise((_, reject) => {
          signal.addEventListener('abort', () => reject(signal.reason), { once: true })
        }),
      10,
    )
    const expired = await timeout.read(scope, new AbortController().signal, () => true).catch((e) => e.name)
    return [first, retained, last, released, validStart, staleResult, notCurrent, invalidation, expired]
  })
  // CHECK decisions-shared
  assert.deepEqual(result, [
    'AbortError',
    true,
    'AbortError',
    true,
    false,
    'Error',
    'Error',
    'Error',
    'TimeoutError',
  ])
})

test('preflight binds exactly one of choice, answers or signed dismissal and verifies fresh scope', async (t) => {
  const p = await model(t)
  const results = await p.evaluate(async () => {
    const { requireCurrentInteraction } = await import('/src/workspace/commandStore.ts')
    const { query } = window.make().data
    const approval = {
      key: 'auth',
      method: 'item/commandExecution/requestApproval',
      options: ['accept', 'acceptForSession', 'decline'],
      contextVersion: 'c'.repeat(64),
    }
    const complete = { choice: 'accept' },
      reject = { choice: 'decline' },
      answer = { answers: { q: ['回答'] } },
      dismiss = { dismiss: true }
    const check = (item, value, fresh = item, allowed = true, ready = true) => {
      try {
        return requireCurrentInteraction(item, value, fresh ? [fresh] : [], allowed, ready)[0]
      } catch (e) {
        return e.message.includes('本次操作未发送') ? 'updated' : 'blocked'
      }
    }
    const missing = { ...approval, contextIncomplete: true }
    return {
      valid: [
        check(approval, complete),
        check(missing, reject),
        check(query, answer),
        check(query, dismiss),
        check(query, answer, { ...query, dismissVersion: 'c'.repeat(64) }),
        check(query, dismiss, { ...query, contextVersion: null, responseDisabled: true }),
      ],
      outdated: [
        check(query, answer, { ...query, contextVersion: 'e'.repeat(64) }),
        check(query, dismiss, { ...query, dismissVersion: 'd'.repeat(64) }),
        check(query, dismiss, { ...query, questions: [{ ...query.questions[0], question: '已修改' }] }),
        check(query, { dismiss: false }),
        check(query, { ...dismiss, ...answer }),
        check(query, { ...dismiss, ...complete }),
      ],
      invalid: [
        check(query, answer, null),
        check(query, answer, { ...query, key: 'other' }),
        check(query, answer, query, false),
        check(query, answer, query, true, false),
        check(query, dismiss, { ...query, submitted: true }),
        check(query, answer, { ...query, submitted: true }),
        check(query, answer, { ...query, responseDisabled: true }),
        check(query, answer, { ...query, title: '不同' }),
        check(query, complete),
        check(query, {}),
        check(approval, answer),
        check(approval, { ...complete, ...answer }),
        check(approval, { choice: 'acceptAlways' }),
        check(missing, complete),
        check(missing, { choice: 'acceptForSession' }),
        check({ ...query, contextVersion: 'z' }, answer),
        check({ ...query, blocking: true }, dismiss),
      ],
    }
  })
  // CHECK decisions-preflight-store
  assert.deepEqual(results.valid, ['c', 'c', 'a', 'b', 'a', 'b'])
  assert.deepEqual(results.outdated, Array(6).fill('updated'))
  assert.deepEqual(results.invalid, Array(17).fill('blocked'))
})

test('complete vs partial results, transient and repeated failures, cancellation, readiness, denial and epoch changes', async (t) => {
  const p = await model(t)
  const actual = await p.evaluate(async () => {
    const { store, scope, data, index, fetch, pending, environments, versions } = window.make()
    const status = () => store.interactionStatus(scope)
    const statuses = [status()]
    data.status = 503
    await fetch()
    statuses.push(status(), !!store.pendingNotice.value, pending.value[0].items.length)
    await fetch()
    statuses.push(status(), !!store.pendingNotice.value)
    environments.value[0].connection = 'offline'
    statuses.push(status(), !!store.pendingNotice.value)
    environments.value[0].connection = 'online'
    data.status = 0
    await fetch()
    statuses.push(status(), !!store.pendingNotice.value)
    data.nextIndex = async () => ({ ...index(), items: [], complete: false })
    await fetch()
    statuses.push(status(), pending.value[0].items.length)
    data.nextIndex = async () => index(4)
    await fetch()
    data.nextIndex = async () => index(2, [])
    await fetch()
    statuses.push(status(), pending.value[0].revision)
    data.write = false
    statuses.push(status())
    data.write = true
    environments.value[0].manageable = false
    statuses.push(status())
    environments.value[0].manageable = true
    data.active = false
    statuses.push(status())
    data.active = true
    data.nextIndex = undefined
    for (const code of [401, 403, 404]) {
      data.status = code
      await store.refreshChangedPending(scope)
    }
    store.denyPendingTarget(scope.target)
    statuses.push(status(), pending.value.length)
    data.status = 0
    await store.refreshChangedPending(scope)
    statuses.push(status())
    await fetch()
    statuses.push(status())
    const old = versions.value
    versions.value = { east: { epoch: 'e2', revision: 1 } }
    store.applyPendingVersions(versions.value, old)
    statuses.push(status(), pending.value.length)
    return { statuses, alerts: data.alerts }
  })
  // CHECK decisions-index-status
  assert.deepEqual(actual.statuses, [
    'ready',
    'waiting',
    false,
    1,
    'waiting',
    true,
    'waiting',
    false,
    'ready',
    false,
    'waiting',
    1,
    'ready',
    4,
    'waiting',
    'gone',
    'gone',
    'gone',
    0,
    'gone',
    'ready',
    'gone',
    0,
  ])
  // CHECK decisions-index-denied
  assert.deepEqual(actual.alerts, ['expired', 'east', 'east'])
})

test('coalesced live pending updates: latest target wins, 900 ms cadence, three parallel reads, hidden or up-to-date skipped', async (t) => {
  const p = await model(t)
  const actual = await p.evaluate(async () => {
    const { store, scope, data, pending, environments, versions } = window.make()
    const seen = [],
      waiting = []
    let now = 100
    Object.defineProperty(performance, 'now', { configurable: true, value: () => now })
    const schedule = window.setTimeout
    const timers = []
    window.setTimeout = (run, delay, ...rest) => {
      if (delay === 900) {
        timers.push(run)
        return 42
      }
      return schedule(run, delay, ...rest)
    }
    const tick = () => {
      now += 900
      timers.shift()?.()
    }
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    const targets = ['east', 'beta', 'gamma', 'delta', 'extra']
    const groups = targets.map((target) => ({ ...scope, target }))
    environments.value = targets.map((target) => ({
      target,
      label: target,
      connection: 'online',
      manageable: true,
    }))
    versions.value = Object.fromEntries(targets.map((target) => [target, { epoch: 'e1', revision: 2 }]))
    data.nextIndex = (source) =>
      new Promise((done) => {
        seen.push([source.target, now])
        waiting.push(() => done({ ...source, revision: 2, complete: true, items: [] }))
      })
    store.queuePendingRefresh(groups[0])
    store.queuePendingRefresh(groups[0])
    const omitted = seen.length
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
    store.queuePendingRefresh(groups[0])
    for (const group of groups.slice(1)) store.queuePendingRefresh(group)
    tick()
    tick()
    tick()
    const parallel = seen.length
    waiting.shift()()
    for (let i = 0; i < 15; i++) await Promise.resolve()
    const continued = seen.length
    store.queuePendingRefresh(groups[0])
    tick()
    const cancelled = data.signals.slice(1)
    store.cancelPendingReads()
    for (const done of waiting) done()
    for (let i = 0; i < 15; i++) await Promise.resolve()
    window.setTimeout = schedule
    delete performance.now
    store.queuePendingRefresh(groups[0])
    return {
      omitted,
      parallel,
      continued,
      seen,
      aborted: cancelled.every((signal) => signal.aborted),
      published: pending.value.map((i) => [i.target, i.revision]),
    }
  })
  // CHECK decisions-pump
  assert.deepEqual(actual, {
    omitted: 0,
    parallel: 3,
    continued: 4,
    seen: [
      ['east', 100],
      ['beta', 1000],
      ['gamma', 1900],
      ['delta', 2800],
    ],
    aborted: true,
    published: [['east', 2]],
  })
})

test('late details and reused snapshots do not override changed keys, order, access flags or object fields', async (t) => {
  const p = await model(t)
  const actual = await p.evaluate(async () => {
    const { reuseInteractionSnapshot, reusePendingRequests, sameRequestKeys } =
      await import('/src/interactionWindows.ts')
    const { query } = window.make().data
    const first = {
      pending: [query],
      permitted: true,
      messagePermitted: true,
      complete: true,
      blocked: false,
      needsAttention: true,
    }
    const unchanged = reuseInteractionSnapshot(first, structuredClone(first)) === first
    const flags = ['permitted', 'messagePermitted', 'complete', 'blocked', 'needsAttention'].map((flag) => {
      const next = reuseInteractionSnapshot(first, { ...structuredClone(first), [flag]: !first[flag] })
      return next !== first && next.pending[0] === query
    })
    const content = [
      { ...query, questions: { ...query.questions } },
      { ...query, other: 1 },
      { ...query, questions: undefined },
      { ...query, questions: [{ ...query.questions[0], options: [] }] },
      Object.fromEntries(Object.entries(query).reverse()),
      { ...query, key: 'moved' },
    ].map((item) => reusePendingRequests([query], [item])[0] === item)
    const before = ['x', 'y']
    return [
      unchanged,
      flags,
      content,
      [
        sameRequestKeys(before, ['x', 'y']),
        sameRequestKeys(before, ['y', 'x']),
        sameRequestKeys(before, ['x']),
      ],
    ]
  })
  // CHECK decisions-identity
  assert.deepEqual(actual, [true, Array(5).fill(true), Array(6).fill(true), [true, false, false]])
})

test('pending failure explanations distinguish contention, ordinary throttling, version loss, server errors, timeout and fallback', async (t) => {
  const p = await model(t)
  const notes = await p.evaluate(async () => {
    const { ApiError } = await import('/src/api.ts')
    const values = []
    for (const error of [
      Object.assign(new ApiError('模拟', 429), { retryAfterMs: 1000 }),
      new ApiError('模拟', 429),
      new ApiError('模拟', 409),
      new ApiError('模拟', 503),
      new DOMException('模拟', 'TimeoutError'),
      new Error('模拟'),
    ]) {
      const { data, store, fetch } = window.make()
      data.nextIndex = async () => {
        throw error
      }
      await fetch()
      const silent = store.pendingNotice.value
      await fetch()
      const notice = store.pendingNotice.value
      data.nextIndex = null
      await fetch()
      values.push([silent, notice, store.pendingNotice.value])
    }
    return values
  })
  // CHECK decisions-read-errors
  assert.deepEqual(
    notes,
    [
      '设备读取繁忙，正在重试',
      '请求频率过高，稍后重试',
      '设备连接已变化',
      '设备暂时无响应',
      '读取超时，正在重试',
      '读取失败，正在重试',
    ].map((reason) => ['', '合成设备 · 待处理列表未更新（' + reason + '）', '']),
  )
})
