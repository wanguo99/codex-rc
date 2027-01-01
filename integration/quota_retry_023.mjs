// INT-060. Use the actual quota cache, workspace guard, v2 adapter and HTTP client.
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
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { workspaceAccess } = await vite.ssrLoadModule('/src/application/queries/workspaceAccess.ts')
const { useUsage } = await vite.ssrLoadModule('/src/features/usage/useUsage.ts')
const scope = { target: 'east', epoch: 'one' }
const prefix = '/api/v2/targets/east/'
const quota = (updatedAt) => ({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt })
const cases = [
  'persistent-headers', 'persistent-body', 'retry-success',
  'disconnect-backoff', 'cancel-backoff', '401', '403',
  'revoke-success', 'revoke-error', 'account-success', 'account-error',
  'disconnect-success', 'disconnect-error',
]

for (const name of cases) {
  test('INT-060 ' + name, async (t) => {
    const report = { name, business: [], h064: [], h070: [], samples: [], abort: null, unexpected: 0 }
    t.after(() => {
      bindSessionDevice(null)
      delete globalThis.window
      t.diagnostic('QUOTA ' + JSON.stringify(report))
    })
    const now = () => Date.now() - 31000
    t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
    // Node's native AbortSignal.timeout runs on the real clock. Use the original caller's deadline.
    t.mock.method(AbortSignal, 'timeout', (ms) => {
      const owner = new AbortController()
      setTimeout(() => owner.abort(new DOMException('Deadline', 'TimeoutError')), ms)
      return owner.signal
    })
    globalThis.window = Object.assign(new EventTarget(), { setTimeout })
    bindSessionDevice('fixture', true)
    resetReadConnection()
    const owner = new AbortController()
    let allowed = true
    const adapter = new ApiV2Adapter()
    const access = workspaceAccess(adapter, {
      currentRowScope: (row) => allowed && row.epoch === scope.epoch && row.target === scope.target,
      identityCurrent: (signal) => !signal?.aborted,
    })
    const usage = useUsage((row, signal) => {
      report.business.push(now())
      return access.readLimits(row, AbortSignal.any([signal, owner.signal]))
    })
    const late = /^(revoke|account|disconnect)-(success|error)$/.test(name)
    const denied = ['401', '403'].includes(name)
    const account = name.startsWith('account-')
    const disconnected = name.startsWith('disconnect-')
    let held
    t.mock.method(globalThis, 'fetch', async (path, options) => {
      if (options.method !== 'GET' || options.headers['X-RC-Device'] !== 'fixture' || options.signal.aborted)
        report.unexpected++
      if (path === prefix + 'pending') {
        report.h070.push(now())
        return Response.json({ targetId: scope.target, epoch: scope.epoch, revision: 1, complete: true, items: [] })
      }
      if (path !== prefix + 'limits' || !allowed) report.unexpected++
      report.h064.push(now())
      if (now() < 0) return Response.json(quota(1))
      if (now() >= 30000 || (account && now() >= 525)) return Response.json(quota(2))
      if (denied) return Response.json({}, { status: Number(name) })
      if (name === 'persistent-body')
        return new Response(new ReadableStream({ start(c) { c.error(new TypeError('Body lost')) } }))
      if (name === 'persistent-headers' || now() === 0) throw new TypeError('Headers lost')
      if (late) {
        const signal = options.signal
        let stream
        const response = new Response(new ReadableStream({ start(c) { stream = c } }))
        held = { signal, response, stream }
        return response
      }
      return Response.json(quota(2))
    })

    async function step(at, pull = false) {
      assert.ok(at >= now())
      t.mock.timers.tick(at - now())
      await setImmediate()
      if (pull) {
        void usage.pull(scope)
        await setImmediate()
      }
    }
    function sample() {
      const { limits, stale } = usage.value(scope)
      report.samples.push([now(), report.business.length, report.h064.length, limits?.updatedAt ?? null, stale])
    }
    if (denied) {
      await step(-30000, true)
      sample()
      assert.equal(usage.value(scope).limits.updatedAt, 1)
    }
    await step(0, true)
    if (name.endsWith('-backoff')) {
      await step(200)
      if (disconnected) usage.disconnected()
      else owner.abort()
      await setImmediate()
    }
    await step(349, true)
    await step(350)
    if (late) {
      assert.equal(held.response.bodyUsed, true)
      assert.equal(held.signal.aborted, false)
      await step(525)
      if (account) {
        usage.forget(scope.target)
        await step(525, true)
      } else if (disconnected) usage.disconnected()
      else {
        allowed = false
        usage.prune([])
      }
      report.abort = held.signal.aborted
      sample()
      await step(750)
      // The synthetic response ignores abort, so a real stale completion reaches the reader.
      if (name.endsWith('-error')) held.stream.error(new TypeError('Late body'))
      else {
        held.stream.enqueue(new TextEncoder().encode(JSON.stringify(quota(1))))
        held.stream.close()
      }
      await setImmediate()
    }
    for (const ms of [1049, 1050, 2450, 5250, 10250, 11999, 12000, 29999])
      await step(ms, !late || disconnected)
    sample()
    const before = [...report.h064]
    if (!late || disconnected) {
      await step(30000, true)
      sample()
      assert.deepEqual(report.business, denied ? [-30000, 0, 30000] : [0, 30000])
      if (name !== 'cancel-backoff') {
        assert.deepEqual(report.h064, [...before, 30000])
        assert.deepEqual(usage.value(scope).limits, quota(2))
      }
    }
    assert.equal(report.unexpected, 0)
    if (late) {
      assert.equal(report.abort, true)
      assert.deepEqual(before, account ? [0, 350, 525] : [0, 350])
      assert.deepEqual(report.business, account ? [0, 525] : disconnected ? [0, 30000] : [0])
      assert.deepEqual(report.h070, account ? [525] : disconnected ? [30000] : [])
      assert.deepEqual(usage.value(scope).limits, account || disconnected ? quota(2) : null)
      assert.equal(usage.value(scope).stale, false)
      assert.deepEqual(report.samples[1].slice(3), [account ? 2 : null, false])
    } else if (name === 'retry-success') {
      assert.deepEqual(before, [0, 350])
      assert.deepEqual(report.h070, [350, 30000])
      assert.deepEqual(report.samples[0].slice(3), [2, false])
    } else {
      const cancelled = name === 'cancel-backoff'
      assert.deepEqual(report.h070, denied ? [-30000, 30000] : cancelled ? [] : [30000])
      assert.deepEqual(report.samples.at(-2).slice(3), [null, false])
      if (name.startsWith('persistent-')) {
        assert.ok(before.length >= 1 && before.length <= 2, 'H064 transport retry limit exceeded')
      } else assert.deepEqual(before, denied ? [-30000, 0] : [0])
      if (cancelled) assert.deepEqual(report.h064, [0])
    }
  })
}
