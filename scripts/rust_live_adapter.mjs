// Exercise the stock v2 adapter with two independent, controllable transports.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const require = createRequire(new URL('../frontend/package.json', import.meta.url))
const { createServer } = await import(require.resolve('vite'))
const vite = await createServer({
  root: fileURLToPath(new URL('../frontend/', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/apiV2.ts')
const { applyLivePatch } = await vite.ssrLoadModule('/src/liveTranscript.ts')

const scope = { target: 'synthetic', threadId: 'shared', epoch: 'generation' }
function channels(t) {
  const sockets = []
  class Socket {
    static CONNECTING = 0
    static OPEN = 1
    readyState = Socket.CONNECTING
    sent = []
    constructor(url, protocols) {
      assert.equal(url, 'wss://fixture.invalid/api/v2/events')
      assert.equal(protocols[0], 'codex-rc-v2')
      this.device = protocols[1]
      sockets.push(this)
    }
    close() {
      this.readyState = 3
    }
    open() {
      this.readyState = Socket.OPEN
      this.onopen()
      assert.deepEqual(this.selections(), [])
    }
    receive(frame) {
      this.onmessage({ data: JSON.stringify(frame) })
    }
    versions(options = {}) {
      this.receive({
        type: 'targets.changed',
        schemaVersion: 2,
        targets: { synthetic: { epoch: scope.epoch, revision: 1 } },
        ...options,
      })
    }
    selections() {
      return this.sent.filter((v) => v.type === 'transcript.subscribe')
    }
    send(raw) {
      this.sent.push(JSON.parse(raw))
    }
  }
  const window = Object.assign(new EventTarget(), { setTimeout })
  const document = Object.assign(new EventTarget(), { visibilityState: 'visible' })
  const globals = {
    WebSocket: Socket,
    window,
    document,
    location: { protocol: 'https:', host: 'fixture.invalid' },
  }
  const feeds = []
  t.after(() => {
    for (const feed of feeds) feed.close()
  })
  for (const [key, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { value, configurable: true })
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, key, previous)
      else delete globalThis[key]
    })
  }
  function start(deviceId) {
    const events = []
    let rows = []
    const adapter = new ApiV2Adapter()
    const feed = adapter.subscribe({ deviceId }, (event) => {
      events.push(event)
      if (event.kind !== 'transcript') return
      const next = applyLivePatch(rows, event)
      if (next === null) feed.selectTranscript(scope, false, true)
      else rows = next
    })
    feeds.push(feed)
    feed.selectTranscript(scope, false)
    const socket = sockets.at(-1)
    assert.equal(socket.device, 'device.' + deviceId)
    socket.open()
    return { feed, socket, events, text: () => rows.at(-1)?.items.at(-1)?.text }
  }
  return { start, sockets, window }
}

test('capability is local to each connection and is forgotten on a server downgrade', (t) => {
  const { start, sockets, window } = channels(t)
  const modern = start('modern')
  const legacy = start('legacy')
  const original = { type: 'transcript.subscribe', subscription: 1, scope }
  const negotiated = { transcriptRecoveryV1: true }
  // Malformed versions and live data before the first map are not negotiation.
  modern.socket.versions({ ...negotiated, targets: { synthetic: { epoch: 'generation', revision: -1 } } })
  modern.socket.receive({ type: 'transcript.live', schemaVersion: 2 })
  assert.deepEqual(modern.socket.selections(), [])
  modern.socket.versions(negotiated)
  assert.deepEqual(modern.socket.selections(), [{ ...original, ...negotiated }])
  assert.deepEqual(legacy.socket.selections(), [])
  legacy.socket.versions()
  assert.deepEqual(legacy.socket.selections(), [original])
  modern.feed.selectTranscript(scope, true)
  legacy.feed.selectTranscript(scope, true)
  const second = { ...original, subscription: 2, activity: true }
  assert.deepEqual(legacy.socket.selections().at(-1), second)
  assert.deepEqual(modern.socket.selections().at(-1), { ...second, ...negotiated })

  modern.socket.onclose({ code: 1006 })
  window.dispatchEvent(new Event('online'))
  assert.equal(sockets.length, 3)
  const replacement = sockets.at(-1)
  replacement.open()
  modern.socket.versions(negotiated)
  assert.deepEqual(replacement.selections(), [])
  replacement.versions()
  assert.deepEqual(replacement.selections(), [second])
  assert.equal(legacy.socket.selections().length, 2)
  assert.equal(modern.events.filter((e) => e.kind === 'disconnected').length, 1)
})

function send(page, stream, seq, payload, options = {}) {
  const reset = typeof payload === 'string'
  const item = { type: 'agentMessage', id: 'answer', ...(reset ? { text: payload } : payload) }
  page.socket.receive({
    type: 'transcript.live',
    schemaVersion: 2,
    targetId: scope.target,
    threadId: scope.threadId,
    epoch: scope.epoch,
    subscription: page.socket.selections().at(-1).subscription,
    reset,
    streamId: stream.repeat(32),
    seq,
    ...(reset ? { resetReason: seq === 1 ? 'initial' : 'window' } : { baseSeq: seq - 1 }),
    turns: [{ id: 'turn', status: 'inProgress', items: [item] }],
    ...options,
  })
}

function reader(start, id, stream) {
  const page = start(id)
  page.socket.versions({ transcriptRecoveryV1: true })
  send(page, stream, 1, 'A')
  assert.equal(page.text(), 'A')
  return page
}

test('a missed predecessor causes one fresh selection on the affected device only', (t) => {
  const { start } = channels(t)
  const left = reader(start, 'left', 'a')
  const right = reader(start, 'right', 'b')
  send(left, 'a', 2, { delta: 'B' })
  send(left, 'a', 2, { delta: 'B' })
  send(left, 'a', 1, 'stale')
  send(left, 'a', 2, {}, { baseSeq: 2, turns: [], activity: null })
  send(left, 'a', 3, { delta: 'C' })
  assert.equal(left.text(), 'ABC')
  assert.equal(left.socket.selections().length, 1)
  send(left, 'a', 5, { delta: 'lost predecessor' })
  send(left, 'a', 6, { delta: 'old selection' }, { subscription: 1 })
  send(left, 'a', 4, { delta: 'late' })
  send(left, 'c', 2, { delta: 'not reset' })
  send(right, 'b', 2, { delta: 'BCD' })
  assert.equal(left.text(), 'ABC')
  assert.equal(right.text(), 'ABCD')
  assert.equal(right.socket.selections().length, 1)
  assert.deepEqual(
    left.socket.selections().map((s) => s.subscription),
    [1, 2],
  )
  send(left, 'c', 1, 'ABCD')
  for (const field of ['epoch', 'targetId', 'threadId']) {
    send(left, 'a', 2, { delta: 'unrelated' }, { [field]: 'other' })
  }
  send(left, 'c', 2, { delta: 'E' })
  assert.equal(left.text(), 'ABCDE')
  assert.equal(left.socket.selections().length, 2)
  assert.equal(right.text(), 'ABCD')
})

test('a reset after a lost frame marks a gap even if the server reports overlap', (t) => {
  const page = reader(channels(t).start, 'reader', 'd')
  send(page, 'd', 3, 'new')
  assert.equal(page.events.at(-1).resetReason, 'gap')
  assert.equal(page.text(), 'new')
  send(page, 'd', 4, 'other')
  assert.equal(page.events.at(-1).resetReason, 'window')
  send(page, 'd', 5, { delta: '!' })
  assert.equal(page.text(), 'other!')
  assert.equal(page.socket.selections().length, 1)
})

test('a new stream, bad base or rejected delta cannot advance the replacement stream', (t) => {
  const page = reader(channels(t).start, 'reader', 'a')
  send(page, 'b', 2, { delta: 'changed stream' })
  assert.equal(page.socket.selections().length, 2)
  send(page, 'c', 1, 'C')
  send(page, 'c', 2, { delta: 'wrong base' }, { baseSeq: 0 })
  assert.equal(page.text(), 'C')
  assert.equal(page.socket.selections().length, 3)
  send(page, 'd', 1, 'D')
  send(page, 'd', 2, { id: 'missing', delta: 'unknown item' })
  assert.equal(page.text(), 'D')
  assert.equal(page.socket.selections().length, 4)
  send(page, 'e', 1, 'E')
  send(page, 'e', 2, { delta: 'F' })
  assert.equal(page.text(), 'EF')
  assert.equal(page.socket.selections().length, 4)
})
