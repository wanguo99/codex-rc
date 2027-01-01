// Observe the real API event and cache before any mounted workspace can invalidate itself.
import { mock } from 'node:test'
import { setImmediate } from 'node:timers/promises'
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
const api = await vite.ssrLoadModule('/src/api.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/apiV2.ts')
const { useUsage } = await vite.ssrLoadModule('/src/workspace/usageStore.ts')
const { createSessionCoordinator } = await vite.ssrLoadModule('/src/auth/sessionCoordinator.ts')
const scope = { target: 'east', epoch: 'one' }
const quota = (updatedAt) => ({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt })
const codes = { 401: 'AUTH_REQUIRED', 409: 'STALE_SCOPE', 503: 'TARGET_READ_UNAVAILABLE' }

async function exercise(status, retired) {
  const row = {
    status, retired, h064: [], h070: [], states: [], expired: [], lost: [], unexpected: 0,
  }
  mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
  const now = () => Date.now() - 31000
  globalThis.window = Object.assign(new EventTarget(), { setTimeout })
  window.addEventListener(api.AUTH_EXPIRED, () => row.expired.push(now()))
  window.addEventListener(api.READ_CONNECTION_LOST, () => row.lost.push(now()))
  api.resetReadConnection()
  const session = createSessionCoordinator({
    async identity() {
      return {
        authenticated: true, mustChangePassword: false,
        identity: { principalId: 'user', workspaceId: 'space', deviceId: 'fixture' },
      }
    },
  }, api.bindSessionDevice)
  const { identity } = await session.restore()
  const adapter = new ApiV2Adapter()
  const usage = useUsage((ref, signal) => adapter.readLimits(ref, signal))
  const sample = () => {
    const { limits, stale } = usage.value(scope)
    row.states.push([now(), session.isCurrent(identity), limits?.updatedAt ?? null, stale])
  }
  let held
  mock.method(globalThis, 'fetch', async (path, { method, headers, signal }) => {
    if (method !== 'GET' || headers['X-RC-Device'] !== 'fixture' || signal.aborted) row.unexpected++
    if (path === '/api/v2/targets/east/pending') {
      row.h070.push(now())
      return Response.json({ targetId: scope.target, epoch: scope.epoch, revision: 1, complete: true, items: [] })
    }
    if (path !== '/api/v2/targets/east/limits') row.unexpected++
    row.h064.push(now())
    if (now() < 0) return Response.json(quota(1))
    if (now() >= 30000) return Response.json({ code: codes[401] }, { status: 401 })
    let stream
    const response = new Response(new ReadableStream({ start(c) { stream = c } }), { status })
    held = { signal, response, stream }
    return response
  })
  await usage.pull(scope)
  sample()
  mock.timers.tick(30000)
  const active = usage.pull(scope)
  await setImmediate()
  row.pending = held.response.bodyUsed && !held.signal.aborted
  mock.timers.tick(100)
  if (retired) {
    session.invalidate()
    usage.prune([])
  }
  row.cancelled = held.signal.aborted
  sample()
  mock.timers.tick(100)
  const data = status === 200 ? quota(2) : { code: codes[status] }
  held.stream.enqueue(new TextEncoder().encode(JSON.stringify(data)))
  held.stream.close()
  await active
  sample()
  if (status === 409 || status === 503) {
    for (const t of [29999, 30000]) {
      mock.timers.tick(t - now())
      await usage.pull(scope)
      sample()
    }
  }
  session.dispose()
  return row
}

try {
  for (const [status, retired] of [[401, false], [409, false], [503, false], [200, true], [401, true]]) {
    console.log(JSON.stringify(await exercise(status, retired)))
    mock.timers.reset()
    mock.restoreAll()
    delete globalThis.window
  }
} finally {
  await vite.close()
}
