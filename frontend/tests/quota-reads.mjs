import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'

const scope = { target: 'east', epoch: 'first' }
const reply = (value, status = 200) => ({
  status,
  ok: status === 200,
  headers: new Headers({ 'Retry-After': '1' }),
  json: async () => value,
})
const valid = (label) => reply({ available: true, items: [{ label, windows: [{}] }] })

// Exercise the real quota store, adapter and transport on the same virtual clock.
export async function quotaReadTests(vite) {
  const { useUsage } = await vite.ssrLoadModule('/src/workspace/usageStore.ts')
  const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/apiV2.ts')
  const { AUTH_EXPIRED, bindSessionDevice, resetReadConnection } = await vite.ssrLoadModule('/src/api.ts')

  function setup(t, respond, verify) {
    t.mock.timers.enable({ apis: ['Date', 'setTimeout'] })
    t.mock.method(AbortSignal, 'timeout', (ms) => {
      const timer = new AbortController()
      setTimeout(() => timer.abort(), ms)
      return timer.signal
    })
    const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
    const expired = []
    const events = Object.assign(new EventTarget(), { setTimeout })
    events.addEventListener(AUTH_EXPIRED, () => expired.push(Date.now()))
    Object.defineProperty(globalThis, 'window', { configurable: true, value: events })
    bindSessionDevice('fixture')
    t.after(() => {
      bindSessionDevice(null)
      resetReadConnection()
      if (previous) Object.defineProperty(globalThis, 'window', previous)
      else delete globalThis.window
    })
    const limits = []
    const pending = []
    t.mock.method(globalThis, 'fetch', async (path, { signal }) => {
      if (path.endsWith('/pending')) {
        pending.push(Date.now())
        if (verify) return verify()
        return reply({ targetId: scope.target, epoch: scope.epoch, items: [] })
      }
      limits.push(Date.now())
      return respond(limits.length, signal)
    })
    const adapter = new ApiV2Adapter()
    const usage = useUsage(adapter.readLimits.bind(adapter))
    const advance = async (ms) => {
      await setImmediate()
      t.mock.timers.tick(ms)
      await setImmediate()
    }
    return { usage, limits, pending, expired, advance }
  }

  for (const fault of ['headers', 'body']) {
    test('INT-060: two transport failures (' + fault + ') exhaust a single retry', async (t) => {
      const { usage, limits, pending, advance } = setup(t, (n) => {
        if (n > 2) return valid('new')
        if (fault === 'headers') throw new TypeError('connection lost')
        return { ...reply(null), json: async () => JSON.parse('{"available":') }
      })
      const read = usage.pull(scope)
      await advance(350)
      await advance(700)
      assert.deepEqual(limits, [0, 350])
      await read
      await advance(28_949)
      await usage.pull(scope)
      assert.deepEqual(limits, [0, 350])
      assert.deepEqual(pending, [])
      await advance(1)
      await usage.pull(scope)
      assert.deepEqual(limits, [0, 350, 30_000])
      assert.deepEqual(pending, [30_000])
      assert.equal(usage.value(scope).limits.items[0].label, 'new')
    })
  }

  test('INT-060: retry and repeated refreshes share a single deadline and pending check', async (t) => {
    const { usage, limits, pending, advance } = setup(t, (n) => {
      if (n === 1) throw new TypeError('connection lost')
      return valid('ready')
    })
    const first = usage.pull(scope)
    await advance(349)
    await usage.pull(scope)
    assert.deepEqual(limits, [0])
    await advance(1)
    await first
    assert.deepEqual(pending, [350])
    await advance(29_649)
    await usage.pull(scope)
    assert.deepEqual(limits, [0, 350])
    await advance(1)
    await usage.pull(scope)
    assert.deepEqual(limits, [0, 350, 30_000])
  })

  test('INT-060: a transport failure just before the 12 s deadline cannot start a late retry', async (t) => {
    const held = Promise.withResolvers()
    const { usage, limits, pending, advance } = setup(t, () => held.promise)
    const first = usage.pull(scope)
    await advance(11_900)
    held.reject(new TypeError('connection lost'))
    await advance(100)
    await first
    await advance(350)
    assert.deepEqual(limits, [0])
    assert.deepEqual(pending, [])
  })

  for (const phase of ['backoff', 'body']) {
    test('INT-060: disconnect during ' + phase + ' cancels without resetting the gate', async (t) => {
      const held = Promise.withResolvers()
      const { usage, limits, pending, advance } = setup(t, (n) => {
        if (n > 1) return valid('current')
        if (phase === 'backoff') throw new TypeError('connection lost')
        return { ok: true, status: 200, json: () => held.promise }
      })
      const read = usage.pull(scope)
      await advance(200)
      usage.disconnected()
      t.after(() => held.resolve({}))
      await usage.pull(scope)
      await advance(29_799)
      await usage.pull(scope)
      assert.deepEqual(limits, [0])
      await advance(1)
      await usage.pull(scope)
      held.resolve(await valid('old').json())
      await read
      assert.deepEqual(limits, [0, 30_000])
      assert.deepEqual(pending, [30_000])
      assert.equal(usage.value(scope).limits.items[0].label, 'current')
    })
  }

  for (const status of [401, 403, 409, 429, 503]) {
    test('INT-100/060: quota HTTP ' + status + ' ends the read without retry', async (t) => {
      const { usage, limits, pending, expired, advance } = setup(t, (n) =>
        n === 1 ? valid('previous') : reply({ detail: 'unavailable' }, status),
      )
      await usage.pull(scope)
      await advance(30_000)
      const next = usage.pull(scope)
      await advance(2000)
      await advance(10_000)
      assert.deepEqual(limits, [0, 30_000])
      await next
      assert.deepEqual(pending, [0])
      assert.deepEqual(expired, status === 401 ? [30_000] : [])
      const cached = usage.value(scope)
      assert.equal(cached.stale, status !== 401 && status !== 403)
      if (cached.stale) assert.equal(cached.limits.items[0].label, 'previous')
      else assert.equal(cached.limits, null)
    })
  }

  test('INT-060: pending verification keeps its own GET policy and rejects an old epoch', async (t) => {
    let attempts = 0
    const { usage, limits, pending, advance } = setup(
      t,
      () => valid('unverified'),
      () => {
        if (++attempts <= 2) throw new TypeError('connection lost')
        return reply({ targetId: scope.target, epoch: 'old', items: [] })
      },
    )
    const read = usage.pull(scope)
    await advance(350)
    await advance(700)
    await read
    assert.deepEqual(limits, [0])
    assert.deepEqual(pending, [0, 350, 1050])
    assert.equal(usage.value(scope).limits, null)
  })

  for (const status of [401, 403]) {
    for (const fault of ['truncated', 'stalled']) {
      test('INT-100: quota ' + status + ' withdraws at headers even when the body is ' + fault, async (t) => {
        const held = Promise.withResolvers()
        t.after(() => held.resolve({}))
        const cancel = t.mock.fn(async () => {})
        const json = t.mock.fn(async () => {
          if (fault === 'truncated') throw new TypeError('response lost')
          return held.promise
        })
        const { usage, expired, limits, pending, advance } = setup(t, (n) => {
          if (n === 2) return { ...reply(null, status), body: { cancel }, json }
          return valid(n === 1 ? 'old' : 'replacement')
        })
        await usage.pull(scope)
        await advance(30_000)
        const denied = usage.pull(scope)
        await advance(0)
        const expected = status === 401 ? [30_000] : []
        assert.deepEqual(expired, expected)
        assert.equal(usage.value(scope).limits, null)
        assert.equal(cancel.mock.callCount(), 1)
        assert.equal(json.mock.callCount(), 0)
        await usage.pull(scope)
        assert.deepEqual(limits, [0, 30_000])
        bindSessionDevice('replacement', true)
        usage.prune([])
        await usage.pull(scope)
        held.resolve({ code: 'AUTH_REQUIRED' })
        await denied
        assert.deepEqual(expired, expected)
        assert.deepEqual(pending, [0, 30_000])
        assert.equal(usage.value(scope).limits.items[0].label, 'replacement')
      })
    }
  }

  test('INT-100: a cancelled read cannot expire the device on late 401 headers', async (t) => {
    const held = Promise.withResolvers()
    const { usage, expired, limits, advance } = setup(t, () => held.promise)
    const read = usage.pull(scope)
    await advance(100)
    usage.disconnected()
    held.resolve(reply({ code: 'AUTH_REQUIRED' }, 401))
    await read
    await usage.pull(scope)
    assert.deepEqual(expired, [])
    assert.deepEqual(limits, [0])
  })

  test('INT-100: a late 401 from the previous login cannot invalidate the new quota', async (t) => {
    const held = Promise.withResolvers()
    const { usage, expired, pending, advance } = setup(t, (n) =>
      n === 1 ? held.promise : valid('replacement'),
    )
    const old = usage.pull(scope)
    await advance(100)
    bindSessionDevice('replacement', true)
    usage.prune([])
    await usage.pull(scope)
    held.resolve(reply({ code: 'AUTH_REQUIRED' }, 401))
    await old
    assert.deepEqual(expired, [])
    assert.deepEqual(pending, [100])
    assert.equal(usage.value(scope).limits.items[0].label, 'replacement')
  })
}
