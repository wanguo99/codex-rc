// F16-045. Load the unmodified reading store in a disposable Vite scope.
// A second mount reuses only tab history, just as a page reload would.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'
import { setImmediate as drain } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const require = createRequire(new URL('../frontend/package.json', import.meta.url))
const { createServer } = await import(require.resolve('vite'))
const { effectScope } = require('vue')
const vite = await createServer({
  root: fileURLToPath(new URL('../frontend/', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { readingPositions } = await vite.ssrLoadModule('/src/workspace/readingPositions.ts')
const { bindSessionDevice, bindMutationReadiness } = await vite.ssrLoadModule('/src/api.ts')
const owner = { deviceId: 'fixture', principalId: 'viewer', workspaceId: 'sample' }
const scope = { target: 'east', threadId: 'shared', epoch: 'first' }
const mark = (block) => ({
  turn: 'turn',
  item: 'answer',
  offset: 0,
  pages: 1,
  width: 350,
  block,
  fraction: 0.1,
})
const opened = (store, epoch) => store.read({ ...scope, epoch }, false, new AbortController().signal)

function fixture(t, reply) {
  const events = []
  const window = Object.assign(new EventTarget(), { setTimeout })
  const history = {
    state: null,
    replaceState(data) {
      this.state = structuredClone(data)
    },
  }
  for (const [name, value] of Object.entries({ window, history })) {
    const before = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { configurable: true, value })
    t.after(() => (before ? Object.defineProperty(globalThis, name, before) : delete globalThis[name]))
  }
  bindSessionDevice(owner.deviceId)
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
  })
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const epoch = new URL(url, 'https://localhost').searchParams.get('epoch')
    const body = options.body && JSON.parse(options.body)
    events.push([options.method, epoch, body?.revision, body?.mark?.block])
    return reply(options, epoch)
  })
  let instance
  t.after(() => instance?.stop())
  function mount(account = 'account', revision = 1) {
    instance?.stop()
    instance = effectScope()
    return instance.run(() =>
      readingPositions(
        owner,
        () => account,
        () => revision,
        () => 0,
        () => true,
      ),
    )
  }
  return { events, mount }
}

for (const changed of [false, true]) {
  test('reopen pending scroll on a reverified connection, remote advanced=' + changed, async (t) => {
    const { mount, events } = fixture(t, ({ method }, epoch) => {
      if (epoch === 'first' && method === 'PATCH')
        return Response.json({ code: 'SERVICE_UNAVAILABLE' }, { status: 503 })
      if (epoch === 'first') return Response.json({ revision: 6, mark: mark(1) })
      if (method === 'PATCH') return Response.json({ revision: 7, mark: mark(2) })
      return Response.json({ revision: changed ? 7 : 6, mark: mark(3) })
    })
    const first = mount()
    assert.deepEqual(await opened(first, 'first'), mark(1))
    first.write(scope, false, mark(2))
    await drain()
    const next = mount()
    assert.deepEqual(await opened(next, 'next'), mark(changed ? 3 : 2))
    await drain()
    const expected = [
      ['GET', 'first', undefined, undefined],
      ['PATCH', 'first', 6, 2],
      ['GET', 'next', undefined, undefined],
    ]
    if (!changed) expected.push(['PATCH', 'next', 6, 2])
    assert.deepEqual(events, expected)
  })
}

test('a stalled remote read falls back only within a matching account and target revision', async (t) => {
  const { mount } = fixture(t, ({ signal }, epoch) => {
    if (epoch === 'first') return Response.json({ revision: 4, mark: mark(4) })
    if (epoch !== 'next') return Response.json({ code: 'SERVICE_UNAVAILABLE' }, { status: 503 })
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => resolve(Response.json({ revision: 6, mark: mark(8) })), 5000)
      signal.addEventListener(
        'abort',
        () => {
          clearTimeout(timer)
          reject(signal.reason)
        },
        { once: true },
      )
    })
  })
  assert.deepEqual(await opened(mount(), 'first'), mark(4))
  const start = performance.now()
  assert.deepEqual(await opened(mount(), 'next'), mark(4))
  const duration = performance.now() - start
  assert.ok(duration >= 1700 && duration < 3500)
  assert.equal(await opened(mount('other'), 'third'), undefined)
  assert.equal(await opened(mount('account', 2), 'third'), undefined)
})
