import { assert, component, test } from './harness.mjs'

// Replace only the wire and clock in one disposable browser context.
// Use the actual adapter to exercise frame negotiation and the event parser.
async function rig(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    const timers = new Map()
    const sockets = [],
      notices = [],
      events = []
    let index = 0,
      visible = true,
      subscription
    window.setTimeout = (fn, ms) => {
      timers.set(++index, { fn, ms })
      return index
    }
    window.clearTimeout = (id) => timers.delete(id)
    Object.defineProperty(document, 'visibilityState', { get: () => (visible ? 'visible' : 'hidden') })
    Object.defineProperty(navigator, 'serviceWorker', {
      value: { controller: { postMessage: (data) => notices.push(data) } },
    })
    window.WebSocket = class {
      static OPEN = 1
      static CONNECTING = 0
      sent = []
      readyState = 0
      constructor(url, protocols) {
        this.url = url
        this.protocols = protocols
        sockets.push(this)
      }
      send(text) {
        if (this.failPing && text.includes('ping')) throw Error('offline')
        this.sent.push(JSON.parse(text))
      }
      close() {
        this.readyState = 3
      }
      open() {
        this.readyState = 1
        this.onopen()
      }
      frame(data) {
        this.onmessage({ data: typeof data === 'string' ? data : JSON.stringify(data) })
      }
      drop(code) {
        this.close()
        this.onclose({ code })
      }
    }
    const scope = { target: 'a', epoch: 'e', threadId: 't' }
    const versions = {
      type: 'targets.changed',
      schemaVersion: 2,
      targets: { a: { epoch: 'e', revision: 1 } },
      transcriptRecoveryV1: true,
    }
    const live = {
      type: 'transcript.live',
      schemaVersion: 2,
      targetId: 'a',
      epoch: 'e',
      threadId: 't',
      subscription: 1,
      reset: true,
      resetReason: 'initial',
      streamId: 'a'.repeat(32),
      seq: 1,
      turns: [],
    }
    let refuse = false
    Object.assign(window, {
      sockets,
      events,
      notices,
      live,
      scope,
      versions,
      start() {
        subscription = new ApiV2Adapter().subscribe({ deviceId: 'page' }, (event) => {
          events.push(event)
          if (refuse && event.kind === 'transcript') {
            refuse = false
            subscription.selectTranscript(scope, false, true)
          }
        })
        return subscription
      },
      refuseNext() {
        refuse = true
      },
      kinds: () => events.map((e) => e.kind),
      select: (...args) => subscription.selectTranscript(...args),
      stop: () => subscription.close(),
      pending: () => [...timers.values()].map((v) => v.ms).sort((a, b) => a - b),
      fire(ms) {
        const entry = [...timers].find(([, v]) => v.ms === ms)
        if (!entry) throw Error('no such timer ' + ms)
        timers.delete(entry[0])
        entry[1].fn()
      },
      setVisible(v, emit = true) {
        visible = v
        if (emit) document.dispatchEvent(new Event('visibilitychange'))
      },
      online: () => window.dispatchEvent(new Event('online')),
      pageShow: (persisted) => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted })),
      pageHide: () => window.dispatchEvent(new PageTransitionEvent('pagehide')),
    })
  })
  return p
}

test('工作台在有效版本表后只发送最后一个选择，握手前消息和畸形帧无效', async (t) => {
  const p = await rig(t)
  const seen = await p.evaluate(() => {
    start()
    const s = sockets[0]
    select({ ...scope, threadId: 'u' }, false)
    select({ ...scope, title: '不可传输' }, true)
    online()
    s.open()
    s.frame({ ...live, subscription: 2 })
    for (const bad of [
      '{',
      'null',
      { ...versions, schemaVersion: 3 },
      { type: 'unknown' },
      ...[
        1,
        null,
        [],
        { '': { epoch: 'e', revision: 0 } },
        { a: { epoch: '', revision: 0 } },
        { a: { epoch: 'e', revision: -1 } },
        { a: { epoch: 'e', revision: 0.1 } },
      ].map((targets) => ({ ...versions, targets })),
    ])
      s.frame(bad)
    const before = [s.sent.length, kinds(), pending()]
    s.frame({
      ...versions,
      targets: {
        a: { epoch: 'e', revision: 0, preferencesRevision: 7, catalogRevision: -1 },
        b: { epoch: 'f', revision: 1, catalogRevision: 0, preferencesRevision: 0.4 },
      },
    })
    select(scope, true)
    s.frame(versions)
    const during = [...s.sent]
    select(scope, false)
    select(null, false)
    return {
      before,
      during,
      after: s.sent.slice(2),
      pending: pending(),
      path: s.url === 'ws://' + location.host + '/api/v2/events',
      protocols: s.protocols,
      events,
    }
  })
  // CHECK sync-handshake
  assert.deepEqual([seen.path, seen.protocols], [true, ['codex-rc-v2', 'device.page']])
  // CHECK sync-first sync-malformed
  assert.deepEqual(seen.before, [1, [], [10000, 20000]])
  // CHECK sync-revisions
  assert.deepEqual(seen.events[0].versions, {
    a: { epoch: 'e', revision: 0, preferencesRevision: 7 },
    b: { epoch: 'f', revision: 1, catalogRevision: 0 },
  })
  const selected = {
    type: 'transcript.subscribe',
    scope: { target: 'a', epoch: 'e', threadId: 't' },
    subscription: 2,
    transcriptRecoveryV1: true,
  }
  // CHECK sync-select
  assert.deepEqual(seen.during, [
    { type: 'workbench.visibility', visible: true },
    { ...selected, activity: true },
  ])
  // CHECK sync-unselect
  assert.deepEqual(seen.after, [
    { ...selected, subscription: 3 },
    { ...selected, subscription: 4, scope: null },
  ])
  assert.deepEqual(seen.pending, [20000])
})

test('可见性续报、冻结恢复、网络回归、隐藏撤销探测和清通知分别可观测', async (t) => {
  const p = await rig(t)
  const seen = await p.evaluate(() => {
    start()
    const s = sockets[0]
    s.open()
    s.frame(versions)
    fire(20000)
    pageHide()
    pageShow(false)
    const paused = pending()
    pageShow(true)
    online()
    online()
    const probing = pending()
    setVisible(false)
    online()
    const hidden = pending()
    s.frame({ type: 'workbench.pong', schemaVersion: 2, sequence: 1 })
    setVisible(true)
    for (const [sequence, schemaVersion] of [
      [1, 2],
      [2, 1],
      [3, 2],
    ])
      s.frame({ type: 'workbench.pong', sequence, schemaVersion })
    const ignored = kinds()
    for (let i = 0; i < 2; i++) s.frame({ type: 'workbench.pong', schemaVersion: 2, sequence: 2 })
    return { paused, probing, hidden, ignored, events: kinds(), sent: s.sent, notices, after: pending() }
  })
  // CHECK sync-visibility sync-pages
  assert.deepEqual(
    seen.sent.filter((v) => v.type === 'workbench.visibility').map((v) => v.visible),
    [true, true, false, true, false, true],
  )
  // CHECK sync-probe
  assert.deepEqual(
    seen.sent.filter((v) => v.type === 'workbench.ping').map((v) => v.sequence),
    [1, 2],
  )
  // CHECK sync-suspend
  assert.deepEqual([seen.paused, seen.probing, seen.hidden, seen.after], [[], [2000, 20000], [], [20000]])
  // CHECK sync-pong
  assert.deepEqual(
    [seen.ignored, seen.events],
    [
      ['versions', 'probing', 'probing'],
      ['versions', 'probing', 'probing', 'responsive'],
    ],
  )
  // CHECK sync-notices
  assert.deepEqual(seen.notices, ['rc-clear', 'rc-clear', 'rc-clear'])
})

test('握手截止、网络恢复抢先建连、旧套接字迟到、降级兼容和完整释放', async (t) => {
  const p = await rig(t)
  const seen = await p.evaluate(() => {
    setVisible(false, false)
    start()
    select(scope, false)
    const [old] = sockets
    old.open()
    old.frame({ ...versions, type: 'unknown' })
    fire(10000)
    const first = [pending(), old.sent, old.readyState, notices.length]
    setVisible(true)
    const second = sockets[1]
    second.open()
    second.frame(versions)
    old.open()
    old.drop(1006)
    old.frame({ type: 'service.updating', schemaVersion: 2 })
    second.drop(1012)
    fire(2000)
    const current = sockets[2]
    current.open()
    current.frame({ type: 'targets.changed', targets: {} })
    current.frame({ ...live, seq: 8, streamId: 'legacy' })
    online()
    stop()
    stop()
    setVisible(true)
    pageShow(true)
    pageHide()
    online()
    current.drop(1012)
    current.frame(versions)
    return {
      first,
      versions: events.filter((e) => e.kind === 'versions').length,
      issues: events.filter((e) => e.kind === 'disconnected').map((e) => e.issue),
      selected: [second, current].map((s) => s.sent[1]),
      count: sockets.length,
      kinds: kinds(),
      pending: pending(),
      last: current.readyState,
    }
  })
  // CHECK sync-timeout
  assert.deepEqual(seen.first, [[2000], [], 3, 0])
  // CHECK sync-restart
  assert.deepEqual(seen.issues, ['network', 'restart'])
  // CHECK sync-old sync-legacy
  assert.deepEqual(
    seen.selected.map((s) => [s.scope.threadId, s.transcriptRecoveryV1]),
    [
      ['t', true],
      ['t', undefined],
    ],
  )
  // CHECK sync-stop
  assert.deepEqual(
    [seen.versions, seen.count, seen.pending, seen.last, seen.kinds.slice(-2)],
    [2, 3, [], 3, ['transcript', 'probing']],
  )
})

test('探测超时、发送出错、已关闭和异常断线立即替换，策略拒绝和容量限制延迟', async (t) => {
  const p = await rig(t)
  const results = await p.evaluate(() => {
    start()
    const out = []
    for (const reason of ['timer', 'throw', 'closed', 1006, 1008, 1013]) {
      const s = sockets.at(-1)
      s.open()
      s.frame(versions)
      if (reason === 'throw') s.failPing = true
      if (reason === 'closed') s.close()
      online()
      if (reason === 'timer') fire(2000)
      if (typeof reason === 'number') s.drop(reason)
      out.push([reason, sockets.at(-1) !== s, pending()])
      if (sockets.at(-1) === s) fire(2000)
    }
    return out
  })
  // CHECK sync-probe-replace
  assert.deepEqual(
    results.slice(0, 4),
    ['timer', 'throw', 'closed', 1006].map((r) => [r, true, [10000]]),
  )
  // CHECK sync-probe-denied
  assert.deepEqual(
    results.slice(4),
    [1008, 1013].map((r) => [r, false, [2000]]),
  )
})

test('通知修订严格为正安全整数，显式升级优先于无语义关闭', async (t) => {
  const p = await rig(t)
  const response = await p.evaluate(() => {
    start()
    const [s] = sockets
    s.open()
    for (const revision of [0, -1, 3.1, '1', Number.MAX_SAFE_INTEGER + 1, 13])
      s.frame({ type: 'mutes.changed', schemaVersion: 2, revision })
    s.frame({ type: 'mutes.changed', schemaVersion: 3, revision: 7 })
    s.frame({ type: 'service.updating', schemaVersion: 1 })
    s.frame({ type: 'service.updating', schemaVersion: 2 })
    s.drop(1006)
    return [events, pending()]
  })
  // CHECK sync-mutes
  assert.deepEqual(response[0][0], { kind: 'mutes', revision: 13 })
  // CHECK sync-updating
  assert.deepEqual(response, [
    [
      { kind: 'mutes', revision: 13 },
      { kind: 'disconnected', issue: 'update' },
    ],
    [2000],
  ])
})

test('同范围坏帧仅重订一次，跳号重置标为缺口，消费拒绝不提交旧位置', async (t) => {
  const p = await rig(t)
  const seen = await p.evaluate(() => {
    start()
    select(scope, false)
    const [s] = sockets
    s.open()
    s.frame(versions)
    for (const mismatch of [{ subscription: 0 }, { targetId: 'b' }, { epoch: 'x' }, { threadId: 'u' }])
      s.frame({ ...live, ...mismatch, turns: null })
    const untouched = s.sent.length
    s.frame({ ...live, turns: null })
    const emit = (subscription, overrides) => s.frame({ ...live, subscription, ...overrides })
    emit(2, { turns: null })
    emit(2, { reset: false, turns: [], resetReason: undefined })
    const awaiting = [s.sent.length, kinds()]
    emit(2, {})
    emit(2, {})
    emit(2, { seq: 4, resetReason: 'window' })
    emit(2, { seq: 3, resetReason: 'gap' })
    emit(2, { seq: 4, baseSeq: 4, reset: false, resetReason: undefined })
    emit(2, { seq: 6, baseSeq: 4, reset: false, resetReason: undefined })
    refuseNext()
    emit(3, {})
    emit(4, {})
    emit(4, { seq: 2, resetReason: 'reattach' })
    emit(4, { seq: 3, resetReason: 'window' })
    return {
      untouched,
      awaiting,
      subscriptions: s.sent.slice(1).map((v) => v.subscription),
      reasons: events.filter((e) => e.kind === 'transcript').map((e) => e.resetReason),
    }
  })
  // CHECK sync-match sync-repair
  assert.deepEqual([seen.untouched, seen.awaiting], [2, [3, ['versions']]])
  // CHECK sync-reject
  assert.deepEqual(seen.subscriptions, [1, 2, 3, 4])
  // CHECK sync-reset
  assert.deepEqual(seen.reasons, ['initial', 'gap', undefined, 'initial', 'initial', 'reattach', 'window'])
})
