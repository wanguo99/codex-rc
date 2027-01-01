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

const { reserveRead } = await vite.ssrLoadModule('/src/adapters/http/readSlots.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { workspaceAccess } = await vite.ssrLoadModule('/src/application/queries/workspaceAccess.ts')

const scope = { target: 'east', epoch: 'one' }
const path = '/api/v2/targets/east'
const limits = path + '/limits'
const pending = path + '/pending'
const api = {
  readLimits,
  readPendingIndex: (scope, signal) => readPendingIndex('/targets/' + scope.target, scope, signal),
}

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

for (const failures of [
  ['network', 'network'],
  ['body', 'body'],
  ['503', 'body'],
  ['503-cut', 'network'],
  ['network', '503'],
  ['busy', 'busy'],
  ['busy', 'network'],
  ['body', 'busy'],
]) {
  const expected = ['body', 'network'].includes(failures[0]) ? [0, 350] : [0]
  test(`INT-060 · H064 dispatch limit across ${failures.join(' then ')}`, async (t) => {
    const { usage } = fixture(t)
    t.mock.method(Math, 'random', () => 0)
    const attempts = []
    const checks = []
    t.mock.method(globalThis, 'fetch', async (url, options) => {
      const now = Date.now() - 1000
      assert.equal(options.method, 'GET')
      if (url === pending) {
        checks.push(now)
        return Response.json({ targetId: 'east', epoch: 'one', revision: 1, complete: true, items: [] })
      }
      assert.equal(url, limits)
      const failure = now < 30000 ? failures[attempts.length] : undefined
      attempts.push(now)
      if (failure === 'network') throw new TypeError('Network unavailable')
      if (failure === 'body')
        return new Response(
          new ReadableStream({ start: (stream) => stream.error(new TypeError('Cut body')) }),
        )
      if (failure === 'busy') return Response.json({}, { status: 429, headers: { 'Retry-After': '1' } })
      if (failure === '503-cut') return new Response('{"code":', { status: 503 })
      if (failure === '503') return Response.json({}, { status: 503 })
      return Response.json({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt: now })
    })
    const read = usage.pull(scope)
    await setImmediate()
    const retryAt = failures[0] === 'busy' ? 1000 : 350
    t.mock.timers.tick(retryAt)
    await setImmediate()
    // A definitive refusal ends this read even with a short Retry-After.
    t.mock.timers.tick(29999 - retryAt)
    await read
    await usage.pull(scope)
    assert.deepEqual(attempts, expected)
    assert.deepEqual(checks, [])
    assert.equal(usage.value(scope).limits, null)
    t.mock.timers.tick(1)
    await usage.pull(scope)
    assert.deepEqual(attempts, [...expected, 30000])
    assert.deepEqual(checks, [30000])
    assert.equal(usage.value(scope).limits.updatedAt, 30000)
  })
}

test('INT-100 · H064 403 withdraws only the denied quota without reading the body', async (t) => {
  const { usage } = fixture(t)
  const other = { ...scope, target: 'west' }
  const expired = t.mock.fn()
  window.addEventListener('codex-rc:auth-expired', expired)
  const cancel = t.mock.fn(async () => {})
  const json = t.mock.fn(() => new Promise(() => {}))
  let reads = 0
  t.mock.method(globalThis, 'fetch', async (url) => {
    if (url.endsWith('/pending'))
      return Response.json({
        targetId: url === pending ? 'east' : 'west',
        epoch: 'one',
        revision: 1,
        complete: true,
        items: [],
      })
    if (url === limits && ++reads === 2) return { status: 403, body: { cancel }, json }
    return Response.json({ available: true, items: [{ windows: [{ usedPercent: 12 }] }] })
  })
  await usage.pull(other)
  await usage.pull(scope)
  assert.ok(usage.value(scope).limits)
  t.mock.timers.tick(30000)
  const read = usage.pull(scope)
  await setImmediate()
  assert.equal(json.mock.callCount(), 0)
  assert.equal(cancel.mock.callCount(), 1)
  await read
  assert.equal(usage.value(scope).limits, null)
  assert.equal(usage.value(scope).stale, false)
  assert.ok(usage.value(other).limits)
  assert.equal(expired.mock.callCount(), 0)
  await usage.pull(scope)
  assert.equal(reads, 2)
})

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

for (const outcome of ['success', 'two failures', 'cancel queued', 'cancel backoff', 'deadline']) {
  test('INT-060 · first H064 dispatch after waiting for a read slot · ' + outcome, async (t) => {
    fixture(t)
    const access = workspaceAccess(new ApiV2Adapter(), {
      identityCurrent: (signal) => !signal.aborted,
      currentRowScope: (row) => row.epoch === scope.epoch && row.target === scope.target,
    })
    const usage = useUsage(access.readLimits)
    const attempts = []
    const checks = []
    t.mock.method(AbortSignal, 'timeout', (ms) => {
      const controller = new AbortController()
      setTimeout(() => controller.abort(), ms)
      return controller.signal
    })
    t.mock.method(globalThis, 'fetch', async (url) => {
      const now = Date.now() - 1000
      if (url === pending) {
        checks.push(now)
        return Response.json({ targetId: 'east', epoch: 'one', revision: 1, complete: true, items: [] })
      }
      assert.equal(url, limits)
      attempts.push(now)
      if (now < 30000 && outcome !== 'success') throw new TypeError('Interrupted')
      return Response.json({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt: now })
    })
    const releases = await Promise.all(
      ['control', 'transcript'].map((part) => reserveRead(path + '/threads/t/' + part)),
    )
    const read = usage.pull(scope)
    const queued = outcome === 'cancel queued' || outcome === 'deadline'
    const wait = outcome === 'deadline' ? 12000 : 34
    t.mock.timers.tick(wait)
    if (outcome === 'cancel queued') usage.disconnected()
    releases.forEach((release) => release())
    await setImmediate()
    if (outcome === 'cancel backoff') usage.disconnected()
    t.mock.timers.tick(350)
    await setImmediate()
    await read
    const first = queued ? [] : outcome === 'two failures' ? [34, 384] : [34]
    assert.deepEqual(attempts, first)
    const gate = queued ? 30000 : 30034
    t.mock.timers.tick(gate - wait - 351)
    await usage.pull(scope)
    assert.deepEqual(attempts, first)
    t.mock.timers.tick(1)
    await usage.pull(scope)
    assert.deepEqual(attempts, [...first, gate])
    assert.deepEqual(checks, outcome === 'success' ? [34, gate] : [gate])
    assert.equal(usage.value(scope).limits.updatedAt, gate)
  })
}
