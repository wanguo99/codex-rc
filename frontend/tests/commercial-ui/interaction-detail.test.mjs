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
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/apiV2.ts')
const { ApiError, bindSessionDevice, InteractionDenied } = await vite.ssrLoadModule('/src/api.ts')
const { InteractionUnavailable } = await vite.ssrLoadModule('/src/interactionWindows.ts')

test.beforeEach(() => {
  bindSessionDevice('fixture')
  globalThis.window = { setTimeout }
})
test.afterEach(() => {
  bindSessionDevice(null)
  delete globalThis.window
})

for (const scenario of ['headers', 'journal-first', 'journal-only', 'forbidden-first']) {
  test(`H091: classify detail separately from concurrent authorization and journal reads (${scenario})`, async (t) => {
    const scope = { target: 'west', threadId: 'same', epoch: 'current' }
    const adapter = new ApiV2Adapter()
    const detail = Promise.withResolvers()
    const status = scenario === 'forbidden-first' ? 403 : 503
    const other = new ApiError('fixture journal', status)
    const fetch = t.mock.method(globalThis, 'fetch', async (url) => {
      assert.equal(url, '/api/v2/targets/west/threads/same/interactions')
      return detail.promise
    })
    adapter.readThreadControl = async () => ({})
    adapter.listEnvironments = async () => []
    adapter.readThreadOperations = async () => {
      if (scenario !== 'headers') throw other
      return []
    }
    const result = adapter.readInteractions(scope, AbortSignal.timeout(1500)).catch((e) => e)
    await setImmediate()
    if (scenario === 'forbidden-first') assert.equal(await result, other)
    let cancelled = false
    if (scenario === 'journal-only') {
      detail.resolve(Response.json({ ...scope, targetId: scope.target, pending: [] }))
      assert.equal(await result, other)
    } else {
      const body = new ReadableStream({ cancel: () => (cancelled = true) })
      detail.resolve(new Response(body, { status: 503 }))
      if (scenario !== 'forbidden-first') assert.ok((await result) instanceof InteractionUnavailable)
      await setImmediate()
      assert.equal(cancelled, true)
    }
    assert.equal(fetch.mock.callCount(), 1)
  })
}

for (const source of ['detail', 'control', 'journal']) {
  test('H091: preflight classifies a missing ' + source + ' by its actual source', async (t) => {
    const ref = { target: 'west', threadId: 'same', epoch: 'current' }
    const adapter = new ApiV2Adapter()
    adapter.listEnvironments = async () => []
    adapter.readThreadOperations = async () => {
      if (source === 'journal') throw new ApiError('journal', 404)
      return []
    }
    adapter.readThreadControl = async () => {
      if (source === 'control') throw new ApiError('control', 404)
    }
    t.mock.method(globalThis, 'fetch', async () =>
      source === 'detail'
        ? Response.json({ detail: 'detail' }, { status: 404 })
        : Response.json({ ...ref, targetId: ref.target, pending: [] }),
    )
    await assert.rejects(adapter.readInteractions(ref, AbortSignal.timeout(1500)), (error) => {
      assert.equal(error.status, 404)
      assert.equal(error.message, source)
      assert.equal(error instanceof InteractionDenied, source === 'detail')
      return true
    })
  })
}
