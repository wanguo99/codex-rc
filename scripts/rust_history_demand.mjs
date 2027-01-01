// P2-05 F16-022/042. Exercise the original frontend stores without a web service.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'
import { setImmediate as tick } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const require = createRequire(new URL('../frontend/package.json', import.meta.url))
const { createServer } = await import(require.resolve('vite'))
const { effectScope, ref } = require('vue')
const vite = await createServer({
  root: fileURLToPath(new URL('../frontend/', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useSessionMessageTimes } = await vite.ssrLoadModule('/src/workspace/sessionMessageTimes.ts')
const { readingPositions } = await vite.ssrLoadModule('/src/workspace/readingPositions.ts')
const { bindSessionDevice, bindMutationReadiness } = await vite.ssrLoadModule('/src/api.ts')

test('only paged, eligible rows, two devices at once and one request per target', async (t) => {
  const row = (target, id, status = 'notLoaded', extra = {}) => ({
    target,
    threadId: id,
    epoch: 'epoch',
    thread: { id, status, ...extra },
  })
  const listed = ref([])
  const archived = ref(false),
    sort = ref('recent')
  const scope = effectScope()
  t.after(() => scope.stop())
  const calls = [],
    gates = []
  const store = scope.run(() =>
    useSessionMessageTimes(listed, archived, sort, {
      identityKey: () => 'owner',
      current: (_, signal) => !signal.aborted,
      updating: () => false,
      async read(row, archive) {
        calls.push([row.threadId, archive])
        const gate = Promise.withResolvers()
        gates.push(gate)
        await gate.promise
        return { lastInputAt: 42, lastMessageAt: 43 }
      },
    }),
  )
  const visible = row('first', 'visible')
  store.clockVisible(visible, true)
  listed.value = [
    row('first', 'waiting'),
    row('first', 'loaded', 'idle'),
    row('second', 'indexed', 'notLoaded', { recencyAt: 123 }),
    row('second', 'fast'),
    row('third', 'third'),
    visible,
  ]
  await tick()
  assert.deepEqual(calls, [
    ['visible', false],
    ['fast', false],
  ])
  gates[1].resolve()
  await tick()
  assert.equal(calls[2][0], 'third')
  gates[2].resolve()
  await tick()
  assert.equal(calls.length, 3)
  gates[0].resolve()
  await tick()
  assert.equal(calls[3][0], 'waiting')
  gates[3].resolve()
  await tick()
  sort.value = 'message-recent'
  await tick()
  assert.deepEqual(calls.slice(4), [['indexed', false]])
  gates[4].resolve()
  await tick()
  listed.value.reverse()
  await tick()
  assert.equal(calls.length, 5)
  assert.equal(store.timedRows.value.find((r) => r.threadId === 'indexed').thread.recencyAt, 123)
  listed.value = [row('first', 'loaded', 'idle')]
  archived.value = true
  await tick()
  assert.deepEqual(calls.slice(5), [['loaded', true]])
  gates[5].resolve()
  await tick()
})

test('lost receipts and unavailable tab storage never replay a superseded scroll', async (t) => {
  const slot = {
    state: null,
    blocked: false,
    replaceState(next) {
      if (this.blocked) throw new Error('temporary storage denial')
      this.state = structuredClone(next)
    },
  }
  for (const [name, value] of Object.entries({
    history: slot,
    window: Object.assign(new EventTarget(), { setTimeout }),
  })) {
    const before = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { value, configurable: true })
    t.after(() => (before ? Object.defineProperty(globalThis, name, before) : delete globalThis[name]))
  }
  const owner = { deviceId: 'reader', principalId: 'owner', workspaceId: 'team' }
  bindSessionDevice(owner.deviceId)
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
  })
  const scope = effectScope()
  t.after(() => scope.stop())
  const reader = scope.run(() =>
    readingPositions(
      owner,
      () => 'account',
      () => 1,
      () => 0,
      () => true,
    ),
  )
  const thread = { target: 'left', threadId: 'one', epoch: 'first' }
  const mark = (block) => ({
    turn: 'turn',
    item: 'answer',
    width: 360,
    block,
    pages: 1,
    offset: 0,
    fraction: 0,
  })
  const attempts = []
  const lost = Promise.withResolvers()
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    const body = options.body && JSON.parse(options.body)
    attempts.push([options.method, options.keepalive, body?.revision, body?.mark?.block])
    if (attempts.length === 1) return lost.promise
    if (options.method === 'GET') return Response.json({ revision: 1, mark: mark(1) })
    return Response.json({ revision: 2, mark: body.mark })
  })
  slot.blocked = true
  reader.write(thread, false, mark(0))
  reader.retry()
  await tick()
  assert.equal(attempts.length, 0)
  slot.blocked = false
  reader.write(thread, false, mark(1))
  reader.write(thread, false, mark(2))
  await tick()
  assert.equal(attempts.length, 1)
  lost.reject(new TypeError('discarded'))
  await tick()
  reader.retry()
  await tick()
  assert.deepEqual(attempts, [
    ['PATCH', true, 0, 1],
    ['GET', false, undefined, undefined],
    ['PATCH', true, 1, 2],
  ])
  assert.ok(!slot.state.codexRcReadingPositions[0].pending)
})
