// Run from an isolated, extracted A or B frontend with its own installed modules.
// Only the clock, device binding and the HTTP boundary are synthetic.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { mock } from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { pathToFileURL } from 'node:url'

const group = process.argv[2]
assert.ok(['A', 'B'].includes(group))
const root = process.cwd()
const resolve = createRequire(root + '/package.json').resolve
const { createServer } = await import(pathToFileURL(resolve('vite')))
const vite = await createServer({
  root,
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
const load = (a, b) => vite.ssrLoadModule('/src/' + (group === 'A' ? a : b) + '.ts')
const { bindSessionDevice, resetReadConnection } = await load('api', 'adapters/http/client')
const { reserveRead } = await load('workspace/readSlots', 'adapters/http/readSlots')
const { useUsage } = await load('workspace/usageStore', 'features/usage/useUsage')
const { ApiV2Adapter } = await load('adapters/apiV2', 'adapters/v2/workspace')
const scope = { target: 'east', epoch: 'one' }
const base = '/api/v2/targets/east/'

async function exercise(wait, cancel) {
  const attempts = []
  const reads = []
  const pending = []
  mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
  const now = () => Date.now() - 1000
  mock.method(AbortSignal, 'timeout', (ms) => {
    const ctl = new AbortController()
    setTimeout(() => ctl.abort(), ms)
    return ctl.signal
  })
  globalThis.window = Object.assign(new EventTarget(), { setTimeout })
  bindSessionDevice('fixture', true)
  resetReadConnection()
  const port = new ApiV2Adapter()
  const usage = useUsage((...args) => {
    reads.push(now())
    return port.readLimits(...args)
  })
  mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.method, 'GET')
    assert.equal(options.signal.aborted, false)
    if (url === base + 'pending') {
      pending.push(now())
      return Response.json({ targetId: 'east', epoch: 'one', revision: 1, complete: true, items: [] })
    }
    assert.equal(url, base + 'limits')
    attempts.push(now())
    if (now() < 30000) return new Response('{"available":', { status: 200 })
    return Response.json({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt: now() })
  })
  const release = await Promise.all(
    ['control', 'transcript'].map((suffix) => reserveRead(base + 'threads/t/' + suffix)),
  )
  const pull = usage.pull(scope)
  mock.timers.tick(wait)
  assert.deepEqual(attempts, [])
  if (cancel === 'queued') usage.disconnected()
  release.forEach((done) => done())
  await setImmediate()
  if (cancel === 'backoff') usage.disconnected()
  mock.timers.tick(350)
  await setImmediate()
  await pull
  assert.deepEqual(attempts, cancel === 'queued' ? [] : cancel === 'backoff' ? [wait] : [wait, wait + 350])
  const gate = 30000 + (cancel === 'queued' ? 0 : wait)
  for (const ms of new Set([29999, 30000, gate - 1, gate].sort((a, b) => a - b))) {
    mock.timers.tick(ms - now())
    await usage.pull(scope)
  }
  assert.equal(reads.length, 2)
  assert.deepEqual(pending, [attempts.at(-1)])
  assert.equal(usage.value(scope).limits?.updatedAt, attempts.at(-1))
  const interval = attempts.at(-1) - (cancel === 'queued' ? 0 : attempts[0])
  console.log(JSON.stringify({ group, wait, cancel, reads, attempts, pending, interval }))
  if (interval !== 30000) process.exitCode = 1
}

try {
  for (const wait of [0, 40]) {
    for (const cancel of ['none', 'backoff', 'queued']) {
      try {
        await exercise(wait, cancel)
      } finally {
        mock.timers.reset()
        mock.restoreAll()
        bindSessionDevice(null)
        delete globalThis.window
      }
    }
  }
} finally {
  await vite.close()
}
