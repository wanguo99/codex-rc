// INT-100. Observe the individual HTTP and cache effects before a workspace learns of disabled access.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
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
const { bindSessionDevice, resetReadConnection, AUTH_EXPIRED, READ_CONNECTION_LOST } =
  await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { createSessionCoordinator } = await vite.ssrLoadModule('/src/auth/sessionCoordinator.ts')
const { workspaceAccess } = await vite.ssrLoadModule('/src/application/queries/workspaceAccess.ts')
const { useUsage } = await vite.ssrLoadModule('/src/features/usage/useUsage.ts')

const prefix = '/api/v2/targets/east/'
const scope = { target: 'east', epoch: 'one' }
const quota = (updatedAt) => ({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt })
const refused = (code) => ({ code, requestId: randomUUID(), detail: 'synthetic refusal' })
const cases = [
  ['active-401', 401, 'AUTH_REQUIRED'],
  ['active-409', 409, 'STALE_SCOPE'],
  ['active-503', 503, 'TARGET_READ_UNAVAILABLE'],
  ['retired-200', 200, null],
  ['retired-401', 401, 'AUTH_REQUIRED'],
]
for (const [name, status, code] of cases) {
  test('INT-100 ' + name, async (t) => {
    const retired = name.startsWith('retired')
    const followup = status === 409 || status === 503
    const row = {
      name, status, code, business: [], h064: [], h070: [], authExpired: [], readLost: [],
      aborted: null, current: null, states: [], unexpected: 0,
    }
    t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
    globalThis.window = Object.assign(new EventTarget(), { setTimeout })
    const now = () => Date.now() - 31000
    resetReadConnection()
    window.addEventListener(AUTH_EXPIRED, () => row.authExpired.push(now()))
    window.addEventListener(READ_CONNECTION_LOST, () => row.readLost.push(now()))
    const coordinator = createSessionCoordinator({
      async identity() {
        return {
          authenticated: true, mustChangePassword: false,
          identity: { principalId: 'user', deviceId: 'fixture', workspaceId: 'space', generation: 0 },
        }
      },
    }, bindSessionDevice)
    t.after(() => {
      coordinator.dispose()
      delete globalThis.window
      t.diagnostic('DISABLED ' + JSON.stringify(row))
    })
    const { identity } = await coordinator.restore()
    const access = workspaceAccess(new ApiV2Adapter(), {
      identityCurrent: (signal) => coordinator.isCurrent(identity, signal),
      currentRowScope: (s) => s.target === scope.target && s.epoch === scope.epoch,
    })
    const usage = useUsage((s, signal) => {
      row.business.push(now())
      return access.readLimits(s, signal)
    })
    const sample = () => {
      const { limits, stale } = usage.value(scope)
      row.states.push([now(), limits?.updatedAt ?? null, stale])
    }
    let held
    t.mock.method(globalThis, 'fetch', async (path, options) => {
      if (options.method !== 'GET' || options.headers['X-RC-Device'] !== 'fixture' || options.signal.aborted)
        row.unexpected++
      if (path === prefix + 'pending') {
        row.h070.push(now())
        return Response.json({ targetId: scope.target, epoch: scope.epoch, revision: 1, complete: true, items: [] })
      }
      if (path !== prefix + 'limits') row.unexpected++
      row.h064.push(now())
      if (now() < 0) return Response.json(quota(1))
      if (now() >= 30000) return Response.json(refused('AUTH_REQUIRED'), { status: 401 })
      if (held) return Response.json(code ? refused(code) : quota(2), { status })
      let stream
      const response = new Response(new ReadableStream({ start(c) { stream = c } }), { status })
      held = { signal: options.signal, stream, response }
      return response
    })

    await usage.pull(scope)
    sample()
    assert.deepEqual(usage.value(scope).limits, quota(1))
    t.mock.timers.tick(30000)
    const read = usage.pull(scope)
    await setImmediate()
    assert.equal(held.response.bodyUsed, true)
    assert.equal(held.signal.aborted, false)
    assert.equal(coordinator.isCurrent(identity), true)
    t.mock.timers.tick(100)
    if (retired) {
      coordinator.invalidate()
      usage.prune([])
    }
    row.aborted = held.signal.aborted
    row.current = coordinator.isCurrent(identity)
    sample()
    // Complete the old response even if a real browser would have stopped consuming its body.
    t.mock.timers.tick(100)
    held.stream.enqueue(new TextEncoder().encode(JSON.stringify(code ? refused(code) : quota(2))))
    held.stream.close()
    await setImmediate()
    sample()
    for (const ms of [550, 1250, 2650, 5450, 10450, 12000, 29999]) {
      t.mock.timers.tick(ms - now())
      await setImmediate()
    }
    await read
    if (followup) await usage.pull(scope)
    sample()
    if (followup) {
      t.mock.timers.tick(1)
      await usage.pull(scope)
      sample()
    }
    // Assert fixture integrity and retirement controls. The status comparison is descriptive.
    assert.equal(row.unexpected, 0)
    assert.equal(row.current, !retired)
    assert.equal(row.aborted, retired)
    if (retired) {
      assert.deepEqual(row.authExpired, [])
      assert.deepEqual(row.h064, [-30000, 0])
      assert.deepEqual(row.h070, [-30000])
      assert.equal(usage.value(scope).limits, null)
    }
  })
}
