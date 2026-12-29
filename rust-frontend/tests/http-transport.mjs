import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const {
  ApiError,
  AUTH_EXPIRED,
  READ_CONNECTION_LOST,
  bindSessionDevice,
  bindMutationReadiness,
  request,
  getWhenAvailable,
  definitelyNotSent,
  isStubResponse,
  resetReadConnection,
  uploadFile,
} = await vite.ssrLoadModule('/src/adapters/http/client.ts')

const { readRetryDelay } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')

test.beforeEach((t) => {
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout })
  bindSessionDevice('fixture-page', true)
  bindMutationReadiness(() => true)
  resetReadConnection()
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
    delete globalThis.window
  })
})

const target = '/api/v2/targets/east'
const thread = target + '/threads/fixture'
const session = '/api/v2/auth/session'
const operationId = 'aaaa0000-1111-4222-8333-444444444444'
const requestId = '55555555-6666-4777-8888-999999999999'
const marker = { 'X-RC-Stub': 'true' }
const write = (signal) => request(thread + '/messages', { operationId }, 'POST', signal)
async function failure(promise) {
  try {
    await promise
  } catch (error) {
    assert.ok(error instanceof ApiError, String(error))
    return error
  }
  assert.fail('Request unexpectedly succeeded')
}

test('W08-011 active rows match the loaded IDs one to one, independent of order', async (t) => {
  const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
  const adapter = new ApiV2Adapter()
  let page
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push([path, options.method])
    return Response.json(page)
  })
  function read(loadedIds, ids) {
    page = {
      targetId: 'east',
      epoch: 'fixture',
      nextCursor: null,
      loadedComplete: true,
      loadedIds,
      threads: ids.map((id) => ({
        id,
        title: id,
        cwd: '/fixture',
        status: 'idle',
        flags: [],
        pendingCount: 0,
        needsAttention: false,
        canSend: false,
      })),
    }
    return adapter.readActiveCatalog('east', new AbortController().signal)
  }
  for (const [loaded, rows] of [
    [['a'], ['b']],
    [['a', 'a'], ['a']],
    [
      ['a', 'b'],
      ['a', 'a'],
    ],
    [
      ['a', 'b', 'b'],
      ['a', 'a', 'b'],
    ],
    [['a'], []],
  ]) {
    await assert.rejects(read(loaded, rows), /活跃会话目录不完整/)
  }
  assert.deepEqual((await read([], [])).rows, [])
  const valid = await read(['a', 'b'], ['b', 'a'])
  assert.deepEqual(
    valid.rows.map((item) => item.id),
    ['b', 'a'],
  )
  assert.deepEqual(valid.loadedIds, ['a', 'b'])
  assert.deepEqual(calls, Array(7).fill([target + '/active-threads', 'GET']))
})

test('login version, device binding and explicit session expiry remain scoped', async (t) => {
  let value = { authenticated: false, loginVersion: 'fixture-version' }
  let status = 200
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, ...options })
    return typeof value === 'string' ? new Response(value, { status }) : Response.json(value, { status })
  })
  let expired = 0
  window.addEventListener(AUTH_EXPIRED, () => expired++)
  bindSessionDevice(null)
  assert.equal((await failure(request('/api/v2/targets'))).status, 409)
  assert.equal((await failure(request('/external'))).status, 400)
  await request(session)
  value = { authenticated: false, loginVersion: {} }
  await failure(request(session))
  value = { authenticated: true }
  await request('/api/v2/auth/login', {})
  bindSessionDevice('new-page')
  await write()
  assert.deepEqual(
    calls.map((call) => [call.method, call.headers['X-RC-Login'], call.headers['X-RC-Device']]),
    [
      ['GET', undefined, undefined],
      ['GET', undefined, undefined],
      ['POST', 'fixture-version', undefined],
      ['POST', undefined, 'new-page'],
    ],
  )
  assert.ok(calls.every((call) => call.credentials === 'same-origin'))
  status = 401
  value = 'not-json'
  assert.equal((await failure(request(target + '/status'))).message, '响应无效，请刷新核对。')
  value = { detail: 'expired' }
  await failure(request(session))
  assert.equal(expired, 0)
  await failure(request(target + '/status'))
  assert.equal(expired, 1)
})

test('a refused write, an aborted request and an unconfirmed dispatch are distinct and never replayed', async (t) => {
  let sends = 0
  let send = async () => {
    throw new Error('lost response')
  }
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    sends++
    return send(options)
  })
  bindMutationReadiness(null)
  assert.ok(definitelyNotSent(await failure(write())))
  bindMutationReadiness(() => true)
  assert.ok(definitelyNotSent(await failure(write(AbortSignal.abort()))))
  assert.equal(sends, 0)
  const unknown = await failure(write())
  assert.equal(unknown.status, 0)
  assert.equal(unknown.operationId, operationId)
  assert.equal(unknown.phase, 'unverified')
  assert.equal(unknown.nextAction, 'reconcile')
  assert.equal(definitelyNotSent(unknown), false)
  const cancel = new AbortController()
  send = async ({ signal }) => {
    cancel.abort()
    signal.throwIfAborted()
  }
  assert.equal(definitelyNotSent(await failure(write(cancel.signal))), false)
  send = () => new Response('invalid')
  assert.equal((await failure(write())).operationId, operationId)
  const refused = { code: 'NOT_IMPLEMENTED', phase: 'before_dispatch', nextAction: 'correct', requestId }
  send = () => Response.json(refused, { status: 422, headers: marker })
  const error = await failure(write())
  assert.equal(error.status, 422)
  assert.ok(isStubResponse(error))
  assert.ok(definitelyNotSent(error))
  assert.equal(error.requestId, requestId)
  assert.ok(error.message.includes(requestId))
  send = () =>
    Response.json(
      { ...refused, code: 'OPERATION_ID_CONFLICT', requestId: '-'.repeat(36), operationId: 'different' },
      { status: 409 },
    )
  const conflict = await failure(write())
  assert.equal(conflict.requestId, undefined)
  assert.equal(conflict.operationId, operationId)
  assert.equal(definitelyNotSent(conflict), false)
  send = () => Response.json({ ...refused, phase: 'unverified', nextAction: 'reconcile' }, { status: 409 })
  assert.equal(definitelyNotSent(await failure(write())), false)
  assert.equal(sends, 6)
})

test('only the three explicitly optional empty lists can degrade; ordinary 2xx placeholders cannot succeed', async (t) => {
  let value = { items: [] }
  let headers = marker
  let status = 200
  let calls = 0
  t.mock.method(globalThis, 'fetch', async () => {
    calls++
    return Response.json(value, { status, headers })
  })
  const lists = [
    '/api/v2/environment-requests',
    '/api/v2/admin/account-tickets',
    '/api/v2/admin/open-invitations',
  ]
  for (const path of lists) {
    const degraded = await request(path)
    assert.ok(isStubResponse(degraded))
    assert.deepEqual(degraded.items, [])
  }
  value = { items: [{ id: 'fixture' }] }
  await failure(request(lists[0]))
  for (const path of [
    '/api/v2/admin/updates',
    '/api/v2/auth/recovery-settings',
    '/api/v2/notifications',
    ...['account/usage', 'limits', 'models', 'plan-tool'].map((suffix) => target + '/' + suffix),
    ...[
      'collaboration',
      'delete-diagnostics',
      'models',
      'permission-profiles',
      'plan-release',
      'settings',
    ].map((suffix) => thread + '/' + suffix),
  ]) {
    const error = await failure(request(path))
    assert.equal(error.code, 'NOT_IMPLEMENTED', path)
    assert.ok(isStubResponse(error))
  }
  await failure(request(thread + '/history-search', { query: 'fixture' }))
  value = { operationId, state: 'confirmed', phase: 'before_dispatch', nextAction: 'correct' }
  const stubWrite = await failure(write())
  assert.ok(isStubResponse(stubWrite))
  assert.equal(definitelyNotSent(stubWrite), false)
  assert.equal(stubWrite.operationId, operationId)
  status = 503
  assert.ok(isStubResponse(await failure(request(target + '/limits'))))
  assert.equal(calls, 20)
  status = 200
  for (headers of [{}, { 'X-RC-Stub': 'false' }]) {
    const normal = await write()
    assert.equal(isStubResponse(normal), false)
    assert.equal(normal.state, 'confirmed')
  }
})

test('invalid success envelopes fail closed; session-order retains its array response', async (t) => {
  let value
  t.mock.method(globalThis, 'fetch', async () => Response.json(value))
  for (const [path, reply, method] of [
    [session, {}],
    [session, { authenticated: 1 }],
    ['/api/v2/auth/login', { authenticated: false }, 'POST'],
    ['/api/v2/auth/password', {}, 'POST'],
    ['/api/v2/appearance', { revision: '0', settings: null }, 'PUT'],
    ['/api/v2/targets', { items: {} }],
    ['/api/v2/session-order', {}, 'PATCH'],
    [thread + '/messages', null, 'POST'],
    [thread + '/settings', [], 'PATCH'],
  ]) {
    value = reply
    const error = await failure(request(path, undefined, method))
    assert.equal(error.status, 200, path)
    assert.equal(definitelyNotSent(error), false)
  }
  value = [{ targetId: 'east' }]
  assert.deepEqual(await request('/api/v2/session-order', {}, 'PATCH'), value)
})

test('short Retry-After values only reschedule selected GETs, never writes or stubs', async (t) => {
  let retry = '2'
  let marked = false
  let calls = 0
  const waits = []
  t.mock.method(window, 'setTimeout', (fn, ms) => {
    if (ms < 5000) waits.push(ms)
    return setTimeout(fn, ms < 5000 ? 0 : ms)
  })
  t.mock.method(globalThis, 'fetch', async () => {
    calls++
    return Response.json(
      { detail: 'busy' },
      { status: 429, headers: { 'Retry-After': retry, ...(marked ? marker : {}) } },
    )
  })
  const read = () => getWhenAvailable(target + '/limits', new AbortController().signal)
  assert.equal(readRetryDelay(await failure(read())), 2000)
  assert.equal(waits.length, 2)
  assert.ok(waits.every((ms) => ms >= 2000 && ms < 2150))
  await failure(write())
  assert.equal(calls, 4)
  marked = true
  assert.equal(readRetryDelay(await failure(read())), undefined)
  marked = false
  retry = '5'
  assert.equal((await failure(read())).retryAfterMs, 5000)
  t.mock.method(Date, 'now', () => 1700000000000)
  retry = new Date(Date.now() + 6000).toUTCString()
  assert.equal((await failure(read())).retryAfterMs, 6000)
  for (retry of ['0', '-1', '0.5', 'invalid']) assert.equal((await failure(read())).retryAfterMs, undefined)
  assert.equal(calls, 11)
})

test('only a scoped conflict with a server request ID can retry preferences', async (t) => {
  const delays = []
  const seen = []
  t.mock.method(window, 'setTimeout', (fn, ms) => {
    if (ms < 5000) delays.push(ms)
    return setTimeout(fn, ms < 5000 ? 0 : ms)
  })
  let body
  t.mock.method(globalThis, 'fetch', async () => {
    seen.push(body)
    return Response.json(body, { status: 409 })
  })
  for (body of [{ requestId: '0'.repeat(36) }, { requestId, code: 'STALE' }, { requestId }])
    await failure(getWhenAvailable(target + '/preferences', new AbortController().signal))
  assert.equal(seen.length, 4)
  assert.equal(delays.length, 1)
  assert.ok(delays[0] >= 500 && delays[0] < 650)
})

test('read slots and an invalidated device release queued and active reads without dispatching stale work', async (t) => {
  const sent = []
  t.mock.method(globalThis, 'fetch', async (path, { signal, method, headers }) => {
    if (method === 'POST') return Response.json({ operationId })
    sent.push([path, headers['X-RC-Device']])
    if (headers['X-RC-Device'] === 'new-page') return Response.json({ items: [] })
    return new Promise((_, reject) =>
      signal.addEventListener('abort', () => reject(signal.reason), { once: true }),
    )
  })
  const jobs = Array.from({ length: 12 }, (_, i) =>
    request('/api/v2/targets/' + Math.floor(i / 4) + '/threads'),
  )
  const settled = Promise.allSettled(jobs)
  await setImmediate()
  assert.equal(sent.length, 9)
  assert.deepEqual(
    [...new Set(sent.map(([path]) => path))].map((key) => sent.filter(([path]) => path === key).length),
    [3, 3, 3],
  )
  await write()
  bindSessionDevice('new-page')
  for (const job of await settled) {
    assert.equal(job.status, 'rejected')
    assert.equal(job.reason.status, 409)
  }
  assert.equal(sent.length, 9)
  await request(target + '/threads')
  assert.deepEqual(sent.at(-1), [target + '/threads', 'new-page'])
})

test('late replies and retries cannot cross a device generation, even when the ID is unchanged', async (t) => {
  let attempts = 0
  let lose = false
  t.mock.method(globalThis, 'fetch', async () => {
    attempts++
    if (lose) throw new Error('offline')
    bindSessionDevice('fixture-page', true)
    return Response.json({ state: 'confirmed' })
  })
  assert.equal((await failure(request(target + '/status'))).status, 409)
  const stale = await failure(write())
  assert.equal(stale.status, 409)
  assert.equal(stale.operationId, operationId)
  assert.equal(stale.phase, 'unverified')
  assert.equal(stale.nextAction, 'reconcile')
  assert.equal(definitelyNotSent(stale), false)
  lose = true
  window.addEventListener(READ_CONNECTION_LOST, () => bindSessionDevice(null))
  assert.equal((await failure(request(target + '/status'))).status, 409)
  assert.equal(attempts, 3)
})

test('XHR validates the file receipt and shares stub, scope and structured error handling', async (t) => {
  let xhr
  const progress = []
  const file = new File(['abc'], 'fixture.bin')
  const upload = (signal = new AbortController().signal) =>
    uploadFile(thread + '/project-files', file, signal, (n) => progress.push(n))
  const receipt = { name: file.name, size: file.size }
  globalThis.XMLHttpRequest = class {
    headers = {}
    responseHeaders = new Headers()
    upload = {}
    open(method, path) {
      assert.equal(method, 'POST')
      assert.equal(path, thread + '/project-files')
    }
    setRequestHeader(key, value) {
      this.headers[key] = value
    }
    getResponseHeader(key) {
      return this.responseHeaders.get(key)
    }
    send(value) {
      assert.equal(value, file)
      xhr = this
    }
    finish(status, response, headers = {}) {
      this.status = status
      this.response = response
      this.responseHeaders = new Headers(headers)
      this.onload()
    }
    abort() {
      this.onabort()
    }
  }
  t.after(() => delete globalThis.XMLHttpRequest)
  const first = upload()
  assert.equal(xhr.headers['X-RC-Device'], 'fixture-page')
  xhr.upload.onprogress({ loaded: 2 })
  xhr.finish(201, receipt)
  assert.deepEqual(await first, receipt)
  const unsupported = upload()
  xhr.finish(201, receipt, marker)
  assert.ok(isStubResponse(await failure(unsupported)))
  const malformed = upload()
  xhr.finish(201, { ...receipt, size: 100 })
  assert.match((await failure(malformed)).message, /上传回执不匹配/)
  const busy = upload()
  xhr.finish(
    429,
    { code: 'BUSY', requestId, phase: 'before_dispatch', nextAction: 'correct' },
    { 'Retry-After': '2' },
  )
  const error = await failure(busy)
  assert.equal(error.requestId, requestId)
  assert.equal(error.retryAfterMs, 2000)
  assert.ok(definitelyNotSent(error))
  const controller = new AbortController()
  const canceled = upload(controller.signal)
  controller.abort()
  await assert.rejects(canceled, { name: 'AbortError' })
  const stale = upload()
  bindSessionDevice('new-page')
  xhr.upload.onprogress({ loaded: 3 })
  xhr.finish(201, receipt)
  assert.equal((await failure(stale)).status, 409)
  assert.deepEqual(progress, [2])
})

test('idle upgrade accounts for overlapping private writes and retires only the previous binding', async (t) => {
  const { recoveryPort } = await vite.ssrLoadModule('/src/adapters/http/recovery.ts')
  const pending = []
  t.mock.method(globalThis, 'fetch', () => new Promise((resolve) => pending.push(resolve)))
  const busy = recoveryPort.hasPendingWrites
  const get = request('/api/v2/notifications')
  assert.equal(busy(), false)
  pending.shift()(Response.json({}))
  await get
  const first = write()
  const second = request('/api/v2/notifications', { barkKey: null }, 'PUT')
  assert.equal(busy(), true)
  pending.shift()(Response.json({}))
  await first
  assert.equal(busy(), true)
  bindSessionDevice('fixture-page', true)
  assert.equal(busy(), false)
  const third = write()
  pending.shift()(Response.json({}))
  assert.equal((await failure(second)).phase, 'unverified')
  assert.equal(busy(), true)
  pending.shift()(Response.json({}, { status: 409 }))
  assert.equal((await failure(third)).status, 409)
  assert.equal(busy(), false)
  assert.deepEqual(pending, [])
})

test('W22-148–152: bound each H079 attempt on the v2 route and clear its own timer', async (t) => {
  const scheduled = new Map()
  const released = []
  const calls = []
  t.mock.method(window, 'setTimeout', (_, ms) => {
    const id = scheduled.size + 1
    scheduled.set(id, ms)
    return id
  })
  // In this Node fixture window and the global timer functions are separate.
  t.mock.method(globalThis, 'clearTimeout', (id) => {
    if (scheduled.has(id)) released.push(id)
    else window.clearTimeout(id)
  })
  t.mock.method(globalThis, 'fetch', async (path, { method, signal }) => {
    calls.push([path, method, scheduled.get(scheduled.size), signal.aborted])
    return Response.json(path === session ? { authenticated: false, loginVersion: 'test' } : {})
  })
  await request(session)
  await request(target + '/status')
  await request('/api/v2/targets/alpha%20beta/status', undefined, 'GET', new AbortController().signal)
  await request(target + '/pending')
  await request(thread + '/transcript?limit=30')
  await request('/api/v2/admin/updates', { action: 'check' })
  assert.deepEqual(calls, [
    [session, 'GET', 12000, false],
    [target + '/status', 'GET', 12000, false],
    ['/api/v2/targets/alpha%20beta/status', 'GET', 12000, false],
    [target + '/pending', 'GET', 25000, false],
    [thread + '/transcript?limit=30', 'GET', 30000, false],
    ['/api/v2/admin/updates', 'POST', 25000, false],
  ])
  assert.deepEqual(released, [1, 2, 3, 4, 5, 6])
})

for (const outcome of ['revoked', 'confirmed', 'reviewed']) {
  test(
    'review keeps the original operation and checks permission immediately before POST: ' + outcome,
    async (t) => {
      const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
      const id = '1'.repeat(32)
      const operation = target + '/operations/' + id
      const item = { target: 'east', threadId: 'fixture', id, action: 'message' }
      const receipt = {
        targetId: 'east',
        threadId: 'fixture',
        operationId: id,
        action: 'message',
        state: 'unknown',
        reviewed: false,
      }
      const reads = Promise.withResolvers()
      const sent = Promise.withResolvers()
      const calls = []
      let ready = true
      t.mock.method(globalThis, 'fetch', async (path, options) => {
        calls.push([options.method, path])
        if (options.method === 'GET') {
          sent.resolve()
          await reads.promise
          return Response.json({ ...receipt, state: outcome === 'confirmed' ? 'confirmed' : 'unknown' })
        }
        assert.deepEqual(JSON.parse(options.body), {})
        return Response.json({ ...receipt, reviewed: true })
      })
      const pending = new ApiV2Adapter().reviewOperation(item, new AbortController().signal, () => {
        calls.push('check')
        return ready
      })
      await sent.promise
      ready = outcome !== 'revoked'
      reads.resolve()
      if (!ready) await assert.rejects(pending, /连接或登录身份已变化/)
      else {
        const result = await pending
        assert.deepEqual(
          [result.id, result.state, result.reviewed],
          [id, outcome === 'confirmed' ? 'confirmed' : 'unknown', outcome === 'reviewed'],
        )
      }
      const expected = [['GET', operation]]
      if (outcome !== 'confirmed') expected.push('check')
      if (outcome === 'reviewed') expected.push(['POST', operation + '/review'])
      assert.deepEqual(calls, expected)
    },
  )
}
