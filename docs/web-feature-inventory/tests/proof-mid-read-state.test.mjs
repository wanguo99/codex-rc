import { assert, component, test } from './harness.mjs'

// Invoke the same SFC callbacks as the asynchronous workspace. Keep the real reader
// methods in place and observe which exact scope a completed operation retires.
test('cache invalidation routes archive and delete to one scope, and archive mode, local reset and expiration to all', async (t) => {
  const p = await component(t)
  await p.route('**/api/v2/appearance', (r) => r.fulfill({ json: { revision: 0, settings: null } }))
  const observed = await p.evaluate(async () => {
    const identity = { principalId: 'fixture', workspaceId: 'space', deviceId: 'client' }
    const scope = { target: 'demo', epoch: 'one', threadId: 'sample' }
    const records = []
    await window.mount(
      'workspace/SessionWorkspace.vue',
      {
        identity,
        manageThreads: true,
        deleteThreads: true,
        identityCurrent: (_, signal) => !signal?.aborted,
        identityWriteReady: () => true,
        verifySensitive: async () => true,
        revalidateRecovery: async () => true,
        adapter: {
          listEnvironments: async () => [],
          subscribe: () => ({ close() {}, selectTranscript() {} }),
          readPreferences: async (s) => ({
            ...s,
            scope: 'account',
            revision: 1,
            writable: false,
            data: { seen: {}, manualOrder: [], pins: [] },
          }),
        },
      },
      {},
      ['expired'],
    )
    const w = window.mountedApp._instance.subTree.component.setupState
    const reader = w.reader
    const wrap =
      (name, fn) =>
      (...args) => {
        records.push([name, ...args])
        return fn(...args)
      }
    for (const key of ['forget', 'clearCache']) reader[key] = wrap(key, reader[key])
    const note = (action) => [action, records.splice(0)]
    const state = []
    for (const action of ['rename', 'archive', 'delete']) {
      w.applyLifecycleResult(scope, action)
      state.push(note(action))
    }
    w.filter = 'archived'
    state.push(note('archived'))
    w.clearDeviceData()
    state.push(note('clear'))
    w.expire()
    state.push(note('expired'))
    return { state, events: window.calls }
  })
  const forget = [['forget', { target: 'demo', epoch: 'one', threadId: 'sample' }]]
  // CHECK proof-mid-cache-life
  assert.deepEqual(observed.state.slice(0, 3), [
    ['rename', []],
    ['archive', forget],
    ['delete', forget],
  ])
  // CHECK proof-mid-cache-switch
  assert.deepEqual(observed.state[3], ['archived', [['clearCache']]])
  // CHECK proof-mid-cache-clear
  assert.deepEqual(observed.state[4], ['clear', [['clearCache']]])
  // CHECK proof-mid-cache-expire
  assert.deepEqual(observed.state[5], ['expired', [['clearCache']]])
  assert.deepEqual(observed.events, [['expired']])
})

async function readerPage(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { ref, h, createApp } = window.Vue
    const { useTranscriptReader } = await import('/src/workspace/transcriptStore.ts')
    window.a = { target: 'demo', threadId: 'thread-a', epoch: 'one' }
    window.b = { ...window.a, threadId: 'thread-b' }
    window.readerApp = createApp({
      setup() {
        const adapter = {
          async readTranscript(scope) {
            if (window.holdReading) await new Promise((resolve) => (window.releaseRead = resolve))
            const item = { type: 'agentMessage', id: 'text', text: scope.threadId }
            return { turns: [{ id: 'turn', status: 'completed', items: [item] }], nextCursor: null }
          },
        }
        const positions = {
          ready: () => true,
          account: () => 'account',
          read: async () => undefined,
          retry() {},
          write() {},
        }
        window.reader = useTranscriptReader(
          adapter,
          ref(false),
          (sig) => !sig?.aborted,
          () => {},
          () => {},
          () => {},
          () => false,
          positions,
          () => true,
          () => ({ account: 'account', revision: 1 }),
        )
        return () => h('div')
      },
    })
    window.readerApp.mount('#app')
  })
  return p
}

test('teardown actually evicts parked content before any new page read can resolve', async (t) => {
  const p = await readerPage(t)
  const result = await p.evaluate(async () => {
    const r = window.reader
    const open = async (s) => {
      await r.load(s, 'open')
      r.restoreSnapshot(s)
    }
    const revisit = async () => {
      window.holdReading = true
      const next = r.load(a, 'open')
      r.restoreSnapshot(a)
      const old = r.transcript.value?.turns[0].items[0].text ?? null
      window.releaseRead()
      await next
      window.holdReading = false
      return old
    }
    await open(a)
    await open(b)
    const before = await revisit()
    await open(b)
    window.readerApp.unmount()
    // Only the test retains this discarded reader. Reopen to inspect its former in-memory cache.
    return [before, await revisit()]
  })
  // CHECK proof-mid-cache-unmount
  assert.deepEqual(result, ['thread-a', null])
})

test('streaming measures updated turns at 250 milliseconds, except resets, final results and in-flight page reads', async (t) => {
  const p = await readerPage(t)
  const result = await p.evaluate(async () => {
    const r = window.reader
    await r.load(a, 'open')
    const enc = TextEncoder.prototype.encode
    const calls = [],
      accepted = []
    let now = 0,
      n = 0
    TextEncoder.prototype.encode = function (value) {
      if (value.includes('measured-turn')) calls.push(now)
      return enc.call(this, value)
    }
    Object.defineProperty(performance, 'now', { configurable: true, value: () => now })
    try {
      const event = (ms, reset = false, status = 'inProgress') => {
        now = ms
        accepted.push(
          r.acceptLive({
            scope: a,
            reset,
            turns: [
              {
                id: 'measured-turn',
                status,
                items: [{ id: 'm', type: 'agentMessage', text: '正在执行' + ++n }],
              },
            ],
          }),
        )
      }
      event(1, true)
      event(2)
      event(250)
      event(251)
      event(252, true)
      event(253, false, 'completed')
      r.busy.value = true
      event(660, true)
      r.busy.value = false
      event(662, true)
      return { calls, accepted }
    } finally {
      TextEncoder.prototype.encode = enc
      delete performance.now
    }
  })
  assert.deepEqual(result.accepted, Array(8).fill(true))
  // CHECK proof-mid-stream-budget
  assert.deepEqual(result.calls, [1, 251, 252, 253, 662])
})

test('concurrent bookmark lookups reuse the local mark during both GET and PATCH, with one request each', async (t) => {
  const p = await component(t)
  const calls = [],
    held = []
  await p.route('**/threads/book/reading?*', (r) => {
    calls.push(r.request().method())
    held.push(r)
  })
  await p.evaluate(async () => {
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/api.ts')
    const { readingPositions } = await import('/src/workspace/readingPositions.ts')
    bindSessionDevice('client')
    bindMutationReadiness(() => true)
    const identity = { principalId: 'fixture', workspaceId: 'space', deviceId: 'client' }
    const pos = readingPositions(
      identity,
      () => 'account',
      () => 1,
      () => window.syncVersion,
      () => true,
    )
    const thread = { target: 'demo', epoch: 'one', threadId: 'book' }
    const save = (id) =>
      pos.write(thread, false, {
        turn: 'turn',
        item: id,
        pages: 1,
        block: 0,
        width: 300,
        fraction: 0,
        offset: 0,
      })
    window.readMark = () => pos.read(thread, false, new AbortController().signal)
    window.saveMark = save
    save('local')
    window.syncVersion = 1
  })
  const first = p.waitForRequest('**/threads/book/reading?*')
  await p.evaluate(() => {
    window.reading = window.readMark()
  })
  await first
  // CHECK proof-mid-mark-get
  assert.equal(await p.evaluate(async () => (await window.readMark()).item), 'local')
  assert.deepEqual(calls, ['GET'])
  await held.shift().fulfill({ json: { revision: 6, mark: null } })
  await p.evaluate(() => window.reading)
  const written = p.waitForRequest('**/threads/book/reading?*')
  await p.evaluate(() => window.saveMark('newer'))
  assert.equal((await written).postDataJSON().revision, 6)
  // CHECK proof-mid-mark-patch
  assert.equal(await p.evaluate(async () => (await window.readMark()).item), 'newer')
  assert.deepEqual(calls, ['GET', 'PATCH'])
  await held.shift().fulfill({ json: { revision: 7 } })
  await p.waitForFunction(() => history.state.codexRcReadingPositions[0]?.version === 7)
})
