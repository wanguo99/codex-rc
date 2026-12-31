import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { bindSessionDevice, resetReadConnection } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { readPendingIndex } = await vite.ssrLoadModule('/src/adapters/v2/interactions.ts')
const { readLimits } = await vite.ssrLoadModule('/src/adapters/v2/usage.ts')
const { useUsage } = await vite.ssrLoadModule('/src/features/usage/useUsage.ts')

const scope = { target: 'east', epoch: 'one' }
const path = '/api/v2/targets/east'
const limits = path + '/limits'
const pending = path + '/pending'
const api = { readLimits, readPendingIndex: (...args) => readPendingIndex('/targets/east', ...args) }

function fixture(t) {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
  globalThis.window = Object.assign(new EventTarget(), { setTimeout })
  bindSessionDevice('fixture', true)
  resetReadConnection()
  t.after(() => {
    bindSessionDevice(null)
    delete globalThis.window
  })
  const owner = new AbortController()
  const usage = useUsage((scope, signal) => api.readLimits(scope, AbortSignal.any([owner.signal, signal])))
  return { owner, usage }
}

for (const reason of [
  'body',
  'disconnected',
  'explicit',
  'same device rebound',
  'epoch retired',
  '401',
  '403',
]) {
  test('W20-057/059/064–067 · interrupted H064 body with ' + reason, async (t) => {
    const { owner, usage } = fixture(t)
    const calls = []
    let stream, signal
    t.mock.method(globalThis, 'fetch', async (url, options) => {
      calls.push([url, options.method, options.headers['X-RC-Device']])
      if (url === pending)
        return Response.json({ targetId: 'east', epoch: 'one', revision: 1, complete: true, items: [] })
      if (calls.length === 3) {
        signal = options.signal
        return new Response(
          new ReadableStream({
            start(controller) {
              stream = controller
              controller.enqueue(new TextEncoder().encode('{"items":'))
            },
          }),
          { status: Number(reason) || 200 },
        )
      }
      return Response.json({
        available: true,
        items: [{ windows: [{ usedPercent: 12 }] }],
        updatedAt: Date.now(),
      })
    })
    await usage.pull(scope)
    assert.equal(usage.value(scope).limits.updatedAt, 1000)
    t.mock.timers.tick(30000)
    const read = usage.pull(scope)
    await setImmediate()
    stream.error(new DOMException('Interrupted', 'AbortError'))
    await setImmediate()
    // The fetch signal is detached by the time the caller stops the request during backoff.
    if (reason === 'disconnected') usage.disconnected()
    if (reason === 'explicit') owner.abort()
    if (reason === 'same device rebound') bindSessionDevice('fixture', true)
    if (reason === 'epoch retired') usage.prune([{ ...scope, epoch: 'two' }])
    assert.equal(signal.aborted, false)
    t.mock.timers.tick(349)
    await setImmediate()
    assert.equal(calls.length, 3)
    t.mock.timers.tick(1)
    await read
    const expected = [limits, pending, limits]
    if (reason === 'body') expected.push(limits, pending)
    assert.deepEqual(
      calls,
      expected.map((url) => [url, 'GET', 'fixture']),
    )
    const state = usage.value(scope)
    if (reason === 'body') assert.equal(state.limits.updatedAt, 31350)
    if (['401', '403', 'epoch retired'].includes(reason)) assert.equal(state.limits, null)
    if (reason === 'disconnected') {
      assert.equal(state.stale, true)
      assert.equal(state.limits.updatedAt, 1000)
      t.mock.timers.tick(29649)
      await usage.pull(scope)
      assert.equal(calls.length, 3)
      t.mock.timers.tick(1)
      await usage.pull(scope)
      assert.deepEqual(
        calls.slice(3),
        [limits, pending].map((url) => [url, 'GET', 'fixture']),
      )
      assert.equal(usage.value(scope).limits.updatedAt, 61000)
    }
  })
}

for (const reason of ['cancel', 'device', 'account', 'epoch', 'disconnect']) {
  for (const late of ['success', 'failure']) {
    test(`INT-060 · H064 late body ${late} after ${reason}`, async (t) => {
      const { owner, usage } = fixture(t)
      const next = reason === 'epoch' ? { ...scope, epoch: 'two' } : scope
      const quota = (updatedAt) => ({
        available: true,
        items: [{ windows: [{ usedPercent: 12 }] }],
        updatedAt,
      })
      const calls = []
      let stream, first, signal
      t.mock.method(globalThis, 'fetch', async (url, options) => {
        calls.push([url, options.method, options.headers['X-RC-Device']])
        if (url === pending)
          return Response.json({
            targetId: 'east',
            epoch: next.epoch,
            revision: 1,
            complete: true,
            items: [],
          })
        if (calls.length > 1) return Response.json(quota(2))
        signal = options.signal
        // Deliberately ignore abort while the caller is consuming a 200 body.
        first = new Response(
          new ReadableStream({
            start: (controller) => {
              stream = controller
            },
          }),
        )
        return first
      })
      const read = usage.pull(scope)
      await setImmediate()
      assert.equal(first.bodyUsed, true)
      assert.equal(signal.aborted, false)
      if (reason === 'cancel') owner.abort()
      if (reason === 'device') bindSessionDevice('replacement')
      if (reason === 'account') usage.forget(scope.target)
      if (reason === 'epoch') usage.prune([next])
      if (reason === 'disconnect') usage.disconnected()
      assert.equal(signal.aborted, true)
      if (reason === 'disconnect') {
        t.mock.timers.tick(29999)
        await usage.pull(scope)
        assert.equal(calls.length, 1)
        t.mock.timers.tick(1)
      }
      const replaced = ['account', 'epoch', 'disconnect'].includes(reason)
      if (replaced) {
        await usage.pull(next)
        assert.equal(usage.value(next).limits.updatedAt, 2)
      }
      if (late === 'success') {
        stream.enqueue(new TextEncoder().encode(JSON.stringify(quota(1))))
        stream.close()
      } else stream.error(new TypeError('Interrupted body'))
      await setImmediate()
      t.mock.timers.tick(30000)
      await read
      const expected = replaced ? [limits, limits, pending] : [limits]
      assert.deepEqual(
        calls,
        expected.map((url) => [url, 'GET', 'fixture']),
      )
      assert.deepEqual(usage.value(next).limits, replaced ? quota(2) : null)
      assert.equal(usage.value(next).stale, false)
      if (reason === 'epoch') assert.equal(usage.value(scope).limits, null)
    })
  }
}

test('INT-060 · loss before headers and WSS disconnect keep the original H064 start time', async (t) => {
  const { usage } = fixture(t)
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push([url, options.method, Date.now()])
    if (calls.length === 1) throw new TypeError('Network unavailable')
    if (url === pending)
      return Response.json({ targetId: 'east', epoch: 'one', revision: 1, complete: true, items: [] })
    return Response.json({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt: 2 })
  })
  const read = usage.pull(scope)
  await setImmediate()
  await usage.pull(scope)
  t.mock.timers.tick(200)
  usage.disconnected()
  await read
  t.mock.timers.tick(29799)
  await usage.pull(scope)
  assert.deepEqual(calls, [[limits, 'GET', 1000]])
  assert.equal(usage.value(scope).limits, null)
  t.mock.timers.tick(1)
  await usage.pull(scope)
  assert.deepEqual(calls.slice(1), [
    [limits, 'GET', 31000],
    [pending, 'GET', 31000],
  ])
  assert.equal(usage.value(scope).limits.updatedAt, 2)
})
