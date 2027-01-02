// The original store, HTTP client and adapter run without mounting the workspace.
// Mock the browser timer origin, transport and device binding only.
import { setImmediate } from 'node:timers/promises'
import { mock } from 'node:test'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'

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
const { bindSessionDevice, resetReadConnection } = await vite.ssrLoadModule('/src/api.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/apiV2.ts')
const { useUsage } = await vite.ssrLoadModule('/src/workspace/usageStore.ts')
const scope = { target: 'east', epoch: 'one' }
const quota = (updatedAt) => ({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt })
const pending = { targetId: scope.target, epoch: scope.epoch, revision: 1, complete: true, items: [] }

async function exercise(name) {
  const result = { name, business: [], h064: [], h070: [], samples: [], unexpected: 0 }
  const now = () => Date.now() - 31000
  mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
  // Use the product's deadline even when the simulated clock advances faster than wall time.
  mock.method(AbortSignal, 'timeout', (ms) => {
    const controller = new AbortController()
    setTimeout(() => controller.abort(new DOMException('Deadline', 'TimeoutError')), ms)
    return controller.signal
  })
  globalThis.window = Object.assign(new EventTarget(), { setTimeout })
  bindSessionDevice('fixture', true)
  resetReadConnection()
  const adapter = new ApiV2Adapter()
  let firstSignal, held
  const usage = useUsage((row, signal) => {
    result.business.push(now())
    if (now() === 0) firstSignal = signal
    return adapter.readLimits(row, signal)
  })
  const late = name.startsWith('late-')
  const denied = ['401', '403'].includes(name)
  const seed = denied || late
  mock.method(globalThis, 'fetch', async (path, options) => {
    if (options.method !== 'GET' || options.headers['X-RC-Device'] !== 'fixture' || options.signal.aborted)
      result.unexpected++
    const index = path === '/api/v2/targets/east/pending'
    if (!index && path !== '/api/v2/targets/east/limits') result.unexpected++
    const calls = index ? result.h070 : result.h064
    calls.push(now())
    if (late && now() === 0 && index === name.includes('pending')) {
      // Ignore abort at the response boundary to deliver a genuinely late completion.
      let body
      const response = new Response(new ReadableStream({ start(c) { body = c } }))
      held = { response, body, signal: options.signal }
      return response
    }
    if (index) return Response.json(pending)
    if (now() < 0) return Response.json(quota(1))
    if (now() === 0 && denied) return Response.json({}, { status: Number(name) })
    if (now() < 30000 && name === 'persistent-headers') throw new TypeError('Headers lost')
    if ((now() < 30000 && name === 'persistent-body') ||
        (now() === 0 && ['retry-success', 'disconnect-backoff'].includes(name))) {
      return new Response(new ReadableStream({ start(c) { c.error(new TypeError('Body lost')) } }))
    }
    return Response.json(quota(now() === 0 ? 2 : 3))
  })

  async function step(time, pull = false) {
    if (time < now()) throw new Error('Clock moved backwards')
    mock.timers.tick(time - now())
    await setImmediate()
    if (pull) {
      void usage.pull(scope)
      await setImmediate()
    }
  }
  function sample() {
    const { limits, stale } = usage.value(scope)
    result.samples.push([now(), limits?.updatedAt ?? null, stale])
  }
  if (seed) {
    await step(-30000, true)
    sample()
  }
  await step(0, true)
  if (late || name.startsWith('disconnect-')) {
    await step(200)
    if (late) result.waiting = held?.response.bodyUsed === true && !held.signal.aborted
    usage.disconnected()
    result.aborted = !!firstSignal?.aborted
    if (late) result.transportAborted = !!held?.signal.aborted
    await setImmediate()
    sample()
  }
  // Only the early probe asks for a new refresh before the original deadline.
  if (!late) {
    for (const ms of [349, 350, 1049, 1050, 2450, 5250, 10250, 11999, 12000]) await step(ms, true)
  }
  if (late && !name.includes('early')) await step(29999)
  else await step(29999, true)
  sample()
  await step(30000, true)
  sample()
  if (late && held) {
    await step(30100)
    if (name.endsWith('error')) held.body.error(new TypeError('Late body'))
    else {
      held.body.enqueue(new TextEncoder().encode(JSON.stringify(name.includes('pending') ? pending : quota(2))))
      held.body.close()
    }
    await setImmediate()
    sample()
  }
  return result
}

try {
  for (const name of [
    'success', '401', '403', 'retry-success', 'persistent-body', 'persistent-headers',
    'disconnect-idle', 'disconnect-backoff', 'late-early-success',
    'late-limits-success', 'late-limits-error', 'late-pending-success', 'late-pending-error',
  ]) {
    try {
      console.log(JSON.stringify(await exercise(name)))
    } finally {
      mock.timers.reset()
      mock.restoreAll()
      bindSessionDevice(null)
      delete globalThis.window
    }
  }
} finally {
  await vite.close()
}
