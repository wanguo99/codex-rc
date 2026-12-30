// Run inside a verified A or B export. Measure the quota store clock independently
// from browser network events. Keep the separate real-time H064 checks unchanged.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'

const root = new URL('../../frontend/', import.meta.url)
const info = JSON.parse(readFileSync(new URL('../fe13-source.json', root), 'utf8'))
assert.ok(['A', 'B'].includes(info.group))
assert.equal(info.source, info.group === 'A' ? 'frontend' : 'rust-frontend')
const require = createRequire(new URL('package.json', root))
const { createServer } = await import(require.resolve('vite'))
const server = await createServer({
  root: fileURLToPath(root),
  configFile: false,
  optimizeDeps: { noDiscovery: true, include: [] },
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
})
after(() => server.close())
const path = info.group === 'A' ? '/src/workspace/usageStore.ts' : '/src/features/usage/useUsage.ts'
const { useUsage, USAGE_REFRESH_MS } = await server.ssrLoadModule(path)

for (const failure of ['disconnect', 'reject']) {
  test(info.group + ' W20-057/066 · quota interval after ' + failure, async (t) => {
    assert.equal(USAGE_REFRESH_MS, 30000)
    let now = 1000
    t.mock.method(Date, 'now', () => now)
    const scope = { target: 'east', epoch: 'one' }
    const result = (usedPercent) => ({
      available: true,
      items: [{ windows: [{ usedPercent }] }],
      updatedAt: now,
    })
    const held = Promise.withResolvers()
    const attempts = []
    let signal
    const usage = useUsage(async (target, current) => {
      assert.deepEqual(target, scope)
      attempts.push(now)
      if (attempts.length !== 2) return result(12)
      if (failure === 'reject') throw new Error('quota read unavailable')
      signal = current
      return held.promise
    })
    await usage.pull(scope)
    now = 31000
    const interrupted = usage.pull(scope)
    if (failure === 'disconnect') {
      assert.equal(signal.aborted, false)
      usage.disconnected()
      assert.equal(signal.aborted, true)
      held.resolve(result(85))
    }
    await interrupted
    assert.equal(usage.value(scope).stale, true)
    assert.equal(usage.value(scope).limits.updatedAt, 1000)
    for (const delay of [0, 10000, 29500, 29999]) {
      now = 31000 + delay
      await usage.pull(scope)
      assert.deepEqual(attempts, [1000, 31000])
    }
    now++
    await usage.pull(scope)
    assert.deepEqual(attempts, [1000, 31000, 61000])
    assert.equal(usage.value(scope).stale, false)
    assert.equal(usage.value(scope).limits.updatedAt, 61000)
  })
}
