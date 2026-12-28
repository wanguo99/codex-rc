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
    const adapter = new ApiV2Adapter()
    const feed = adapter.subscribe({ deviceId }, (event) => events.push(event))
    feeds.push(feed)
    feed.selectTranscript(scope, false)
    const socket = sockets.at(-1)
    assert.equal(socket.device, 'device.' + deviceId)
    socket.open()
    return { feed, socket, events }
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
