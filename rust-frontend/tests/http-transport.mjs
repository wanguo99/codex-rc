import assert from 'node:assert/strict'
import { getEventListeners } from 'node:events'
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

const { identityPort } = await vite.ssrLoadModule('/src/adapters/v2/identity.ts')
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
  // A 429 ends H064 even when the server supplies a short delay.
  assert.equal(calls, 1)
  assert.deepEqual(waits, [])
  // Other workspace reads retain both read-slot retries.
  await failure(getWhenAvailable(target + '/pending', new AbortController().signal))
  assert.equal(calls, 4)
  assert.equal(waits.length, 2)
  assert.ok(waits.every((ms) => ms >= 2000 && ms < 2150))
  await failure(write())
  assert.equal(calls, 5)
  marked = true
  assert.equal(readRetryDelay(await failure(read())), undefined)
  marked = false
  retry = '5'
  assert.equal((await failure(read())).retryAfterMs, 5000)
  t.mock.method(Date, 'now', () => 1700000000000)
  retry = new Date(Date.now() + 6000).toUTCString()
  assert.equal((await failure(read())).retryAfterMs, 6000)
  for (retry of ['0', '-1', '0.5', 'invalid']) assert.equal((await failure(read())).retryAfterMs, undefined)
  assert.equal(calls, 12)
  assert.equal(waits.length, 2)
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
  const version = 'a'.repeat(64)
  const upload = (signal = new AbortController().signal) =>
    uploadFile(thread + '/project-files', file, version, signal, (n) => progress.push(n))
  const receipt = { name: file.name, size: file.size, projectDirectoryVersion: version }
  globalThis.XMLHttpRequest = class {
    headers = {}
    responseHeaders = new Headers()
    upload = {}
    open(method, path) {
      assert.equal(method, 'POST')
      assert.equal(path, thread + '/project-files')
    }
    setRequestHeader(key, value) {
      assert.ok(!Object.hasOwn(this.headers, key))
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
  assert.equal(xhr.headers['X-RC-Project-Directory-Version'], version)
  xhr.upload.onprogress({ loaded: 2 })
  xhr.finish(201, receipt)
  assert.deepEqual(await first, receipt)
  const unsupported = upload()
  xhr.finish(201, receipt, marker)
  assert.ok(isStubResponse(await failure(unsupported)))
  for (const reply of [
    { ...receipt, size: 100 },
    { ...receipt, name: 'other.bin' },
    { name: file.name, size: file.size },
    { ...receipt, projectDirectoryVersion: 'b'.repeat(64) },
  ]) {
    const malformed = upload()
    xhr.finish(201, reply)
    assert.match((await failure(malformed)).message, /上传回执不匹配/)
  }
  const unconfirmed = upload()
  xhr.finish(200, receipt)
  assert.match((await failure(unconfirmed)).message, /上传未确认/)
  for (const [status, code] of [
    [409, 'PROJECT_DIRECTORY_CHANGED'],
    [422, 'PROJECT_DIRECTORY_VERSION_REQUIRED'],
  ]) {
    const rejected = upload()
    xhr.finish(status, { code, detail: '请重新选择文件。' })
    const error = await failure(rejected)
    assert.deepEqual([error.status, error.code, error.message], [status, code, '请重新选择文件。'])
  }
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

// Simulate WebKit cancelling reads before pagehide. A visible document can
// resume after a cancelled navigation, or stop painting until it is replaced.
function navigationRetry(t, status) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 5000 })
  window.setTimeout = setTimeout
  const frames = new Map()
  let id = 0
  window.requestAnimationFrame = (run) => {
    frames.set(++id, run)
    return id
  }
  window.cancelAnimationFrame = (handle) => frames.delete(handle)
  globalThis.document = { visibilityState: 'visible' }
  t.after(() => delete globalThis.document)
  const attempts = []
  const next = t.mock.method(globalThis, 'fetch', async (path, options) => {
    attempts.push([path, options.method])
    if (attempts.length === 1) {
      if (status) return Response.json({}, { status })
      throw new TypeError('interrupted')
    }
    return Response.json({ ready: true })
  })
  async function tick(ms) {
    t.mock.timers.tick(ms)
    await setImmediate()
  }
  const url = target + '/threads'
  return { url, attempts, frames, tick, next }
}

for (const onRetry of ['paint', 'timeout', 'hidden', 'no animation API']) {
  test('GET interrupted before pagehide resumes on ' + onRetry, async (t) => {
    const { url, attempts, frames, tick } = navigationRetry(t)
    if (onRetry === 'hidden') document.visibilityState = 'hidden'
    if (onRetry === 'no animation API') delete window.requestAnimationFrame
    const pending = request(url)
    await setImmediate()
    assert.deepEqual(attempts, [[url, 'GET']])
    await tick(349)
    assert.equal(attempts.length, 1)
    assert.equal(frames.size, 0)
    await tick(1)
    if (onRetry === 'paint' || onRetry === 'timeout') {
      assert.equal(attempts.length, 1)
      assert.equal(frames.size, 1)
      if (onRetry === 'paint') frames.get(1)()
      else {
        // No frame at 1.8 seconds while a slow navigation still owns
        // the document. Even stalled rendering cannot extend a retry
        // beyond the existing five-second backoff ceiling.
        await tick(1450)
        assert.equal(attempts.length, 1)
        await tick(3199)
        assert.equal(attempts.length, 1)
        await tick(1)
      }
    }
    assert.deepEqual(await pending, { ready: true })
    await tick(1000)
    assert.equal(frames.size, 0)
    assert.deepEqual(attempts, [
      [url, 'GET'],
      [url, 'GET'],
    ])
  })
}

for (const mode of ['503', 'directory-tree']) {
  test('preserve normal read backoff for ' + mode, async (t) => {
    const { url, attempts, frames, tick } = navigationRetry(t, mode === '503' ? 503 : undefined)
    const read = mode === '503' ? [url, 'GET'] : [target + '/directory-tree', 'POST']
    const pending = request(read[0], mode === '503' ? undefined : {}, read[1])
    await setImmediate()
    await tick(349)
    assert.deepEqual(attempts, [read])
    await tick(1)
    assert.equal(frames.size, 0)
    assert.deepEqual(await pending, { ready: true })
    assert.deepEqual(attempts, [read, read])
  })
}

for (const reason of ['device', 'owner']) {
  test('pending GET frame releases on ' + reason + ' cancellation', async (t) => {
    const { url, attempts, frames, tick } = navigationRetry(t)
    const scope = new AbortController()
    const pending = request(url, undefined, 'GET', scope.signal)
    await setImmediate()
    await tick(350)
    assert.equal(frames.size, 1)
    const rejected = assert.rejects(pending, reason === 'device' ? { status: 409 } : { name: 'AbortError' })
    if (reason === 'device') bindSessionDevice('fixture-page', true)
    else scope.abort()
    await rejected
    assert.equal(frames.size, 0)
    await tick(1500)
    assert.equal(attempts.length, 1)
  })
}

test('a delayed foreground frame cannot extend the unowned GET retry budget', async (t) => {
  const { url, attempts, frames, tick, next } = navigationRetry(t)
  const gate = Promise.withResolvers()
  next.mock.mockImplementation(async () => {
    attempts.push([url, 'GET'])
    return gate.promise
  })
  const pending = request(url)
  await setImmediate()
  // A slow response is still within its individual timeout. A second
  // failure leaves only 200 ms for a frame after the second backoff.
  await tick(22000)
  gate.reject(new TypeError('offline'))
  await setImmediate()
  await tick(350)
  const again = Promise.withResolvers()
  next.mock.mockImplementation(async () => {
    attempts.push([url, 'GET'])
    return again.promise
  })
  assert.equal(frames.size, 1)
  frames.get(1)()
  await setImmediate()
  await tick(21750)
  again.reject(new TypeError('offline'))
  await setImmediate()
  await tick(700)
  assert.equal(frames.size, 1)
  const failure = assert.rejects(pending, { status: 0 })
  await tick(200)
  await failure
  assert.equal(frames.size, 0)
  assert.equal(attempts.length, 2)
})

test('an interrupted write never schedules a frame or a retry', async (t) => {
  const { frames, attempts, tick } = navigationRetry(t)
  const error = await failure(write())
  assert.equal(error.phase, 'unverified')
  await tick(5000)
  assert.equal(frames.size, 0)
  assert.deepEqual(attempts, [[thread + '/messages', 'POST']])
})

function navigationWithRecovery(t) {
  const f = navigationRetry(t)
  const locks = []
  const identity = (signal) => identityPort.identity(signal)
  Object.defineProperty(navigator, 'locks', {
    configurable: true,
    value: {
      async request(name, { signal }, read) {
        signal.throwIfAborted()
        assert.equal(name, 'codex-rc.browser')
        locks.push(Date.now())
        return read()
      },
    },
  })
  globalThis.history = {
    state: {},
    replaceState(next) {
      this.state = next
    },
  }
  t.after(() => {
    delete globalThis.history
    delete navigator.locks
  })
  let interrupted = true
  f.next.mock.mockImplementation(async (path, { method }) => {
    f.attempts.push([path, method])
    if (interrupted) throw new TypeError('interrupted')
    return Response.json(path === session ? { authenticated: false } : { ready: true })
  })
  return {
    ...f,
    locks,
    identity,
    recover() {
      interrupted = false
    },
  }
}

for (const mode of [
  'paint',
  'deadline',
  'rebind',
  'same turn invalidation',
  'peer cancelled',
  'last cancelled',
  'anonymous',
  'hidden',
]) {
  test('identity and a suspended GET: ' + mode, async (t) => {
    const { url, attempts, frames, tick, locks, identity, recover } = navigationWithRecovery(t)
    const peer = new AbortController()
    const own = new AbortController()
    const caller = new AbortController()
    if (mode === 'anonymous') bindSessionDevice(null, true)
    const first = request(mode === 'anonymous' ? session : url, undefined, 'GET', own.signal).catch((e) => e)
    const second =
      mode === 'peer cancelled' ? request(url, undefined, 'GET', peer.signal).catch((e) => e) : null
    await setImmediate()
    await tick(350)
    assert.equal(frames.size, second ? 2 : 1)
    recover()
    if (mode === 'hidden') document.visibilityState = 'hidden'
    const work = identity(caller.signal).catch((e) => e)
    await setImmediate()
    const early = locks.length
    if (mode === 'anonymous' || mode === 'hidden') {
      assert.equal((await work).authenticated, false)
      assert.equal(early, 1)
      own.abort()
      assert.equal((await first).name, 'AbortError')
      assert.equal(frames.size, 0)
      return
    }
    if (mode === 'deadline') {
      caller.abort(new DOMException('expired', 'TimeoutError'))
    } else if (mode === 'rebind') bindSessionDevice('fixture-page', true)
    else if (mode === 'peer cancelled') {
      peer.abort()
      assert.equal((await second).name, 'AbortError')
      await setImmediate()
      assert.equal(locks.length, 0)
      assert.equal(frames.size, 1)
    } else if (mode === 'last cancelled') own.abort()
    for (const run of [...frames.values()]) run()
    if (mode === 'same turn invalidation') bindSessionDevice('fixture-page', true)
    const result = await work
    const original = await first
    assert.equal(early, 0)
    assert.equal(frames.size, 0)
    if (mode === 'deadline' || mode === 'rebind' || mode === 'same turn invalidation') {
      if (mode === 'deadline') assert.equal(result.name, 'TimeoutError')
      else {
        assert.equal(result.status, 409)
        assert.equal(original.status, 409)
      }
      assert.deepEqual(locks, [])
      assert.equal((await identity(new AbortController().signal)).authenticated, false)
    } else {
      assert.equal(result.authenticated, false)
      if (mode === 'last cancelled') assert.equal(original.name, 'AbortError')
      else assert.equal(original.ready, true)
    }
    await tick(6000)
    assert.equal(locks.length, 1)
    assert.equal(attempts.filter(([path]) => path === session).length, 1)
  })
}

test('rebinding the device in the login lock queue cancels the old identity read', async (t) => {
  const { url, attempts, frames, tick, identity, recover } = navigationWithRecovery(t)
  const active = request(url)
  await setImmediate()
  await tick(350)
  recover()
  const gate = Promise.withResolvers()
  let queued
  t.mock.method(navigator.locks, 'request', async (name, { signal }, read) => {
    assert.equal(name, 'codex-rc.browser')
    queued = signal
    await gate.promise
    signal.throwIfAborted()
    return read()
  })
  const check = identity(new AbortController().signal)
  await setImmediate()
  assert.equal(queued, undefined)
  for (const frame of [...frames.values()]) frame()
  assert.equal((await active).ready, true)
  assert.equal(queued.aborted, false)
  assert.equal(getEventListeners(queued, 'abort').length, 0)
  bindSessionDevice('fixture-page', true)
  assert.equal(queued.aborted, true)
  gate.resolve()
  await assert.rejects(check, { status: 409 })
  assert.ok(attempts.every(([path]) => path !== session))
})

function interruptedResponse(t, options = {}) {
  const { next, tick, frames, attempts } = navigationRetry(t)
  let body
  const status = options.status ?? 200
  const stream = new ReadableStream({
    start(controller) {
      body = controller
      controller.enqueue(new TextEncoder().encode('{"items":'))
    },
  })
  const headers = new Response(stream, { status })
  next.mock.mockImplementation(async (path, { method }) => {
    attempts.push([path, method, Date.now()])
    return attempts.length === 1 ? headers : Response.json({ items: [] })
  })
  return { tick, frames, attempts, body, headers }
}

for (const kind of ['targets', 'operations']) {
  test('cancelled ' + kind + ' response body waits for the original document to resume', async (t) => {
    const { tick, frames, attempts, body, headers } = interruptedResponse(t)
    const path = kind === 'targets' ? '/api/v2/targets' : target + '/operations?threadId=fixture'
    const result = request(path)
    await setImmediate()
    assert.equal(headers.bodyUsed, true)
    body.error(
      kind === 'targets' ? new TypeError('interrupted') : new DOMException('Interrupted', 'AbortError'),
    )
    await tick(0)
    await tick(349)
    assert.equal(attempts.length, 1)
    await tick(1)
    const count = attempts.length
    const waiting = frames.size
    await tick(600)
    for (const run of [...frames.values()]) run()
    assert.deepEqual(await result, { items: [] })
    assert.equal(count, 1)
    assert.equal(waiting, 1)
    assert.deepEqual(attempts, [
      [path, 'GET', 5000],
      [path, 'GET', 5950],
    ])
    assert.equal(frames.size, 0)
  })
}

for (const scenario of [
  'existing-503',
  'invalid-json',
  'expired',
  'write',
  'cancelled',
  'no-retry',
  'budget',
]) {
  test('a body read failure preserves ' + scenario + ' behavior', async (t) => {
    const status = scenario === 'existing-503' ? 503 : scenario === 'expired' ? 403 : 200
    const { tick, frames, attempts, body, headers } = interruptedResponse(t, { status })
    const path = '/api/v2/targets'
    const controller = new AbortController()
    const result = (
      scenario === 'write'
        ? write(controller.signal)
        : request(path, undefined, 'GET', controller.signal, scenario !== 'no-retry')
    ).catch((e) => e)
    await setImmediate()
    assert.equal(headers.bodyUsed, true)
    if (scenario === 'cancelled') controller.abort()
    if (scenario === 'invalid-json') body.close()
    else body.error(new TypeError('interrupted'))
    await tick(0)
    await tick(350)
    if (scenario === 'budget') {
      assert.equal(frames.size, 1)
      await tick(4649)
      assert.equal(attempts.length, 1)
      await tick(1)
      assert.deepEqual(await result, { items: [] })
      assert.equal(attempts[1][2] - attempts[0][2], 5000)
    }
    assert.equal(frames.size, 0)
    const value = await result
    if (scenario === 'existing-503' || scenario === 'invalid-json' || scenario === 'budget') {
      assert.deepEqual(value, { items: [] })
      assert.equal(attempts.length, 2)
      if (scenario !== 'budget') assert.equal(attempts[1][2] - attempts[0][2], 350)
    } else {
      assert.equal(attempts.length, 1)
      if (scenario === 'cancelled') assert.equal(value.name, 'AbortError')
      else assert.equal(value.status, status)
      if (scenario === 'write') {
        assert.equal(value.phase, 'unverified')
        assert.equal(value.operationId, operationId)
      }
      if (scenario === 'no-retry') assert.equal(value.transientRead, true)
    }
  })
}

for (const mode of ['second paints', 'first revoked', 'last revoked', 'same device', 'owner deadline']) {
  test('identity during a shared GET backoff: ' + mode, async (t) => {
    const { url, attempts, frames, tick, locks, identity, recover } = navigationWithRecovery(t)
    const one = new AbortController()
    const two = new AbortController()
    const caller = new AbortController()
    const read = (owner) => request(url, undefined, 'GET', owner.signal).catch((e) => e)
    const first = read(one)
    await setImmediate()
    const second = read(two)
    await setImmediate()
    await tick(200)
    recover()
    const result = identity(caller.signal).catch((e) => e)
    await setImmediate()
    assert.deepEqual(locks, [])
    assert.equal(frames.size, 0)
    if (mode === 'same device') {
      bindSessionDevice('fixture-page', true)
      const fresh = identity(new AbortController().signal)
      assert.equal((await result).status, 409)
      assert.equal((await first).status, 409)
      assert.equal((await second).status, 409)
      assert.equal((await fresh).authenticated, false)
      assert.deepEqual(locks, [5200])
    } else if (mode === 'owner deadline') {
      caller.abort(new DOMException('expired', 'TimeoutError'))
      assert.equal((await result).name, 'TimeoutError')
      one.abort()
      two.abort()
      assert.equal((await first).name, 'AbortError')
      assert.equal((await second).name, 'AbortError')
      assert.deepEqual(locks, [])
    } else {
      if (mode !== 'second paints') {
        one.abort()
        assert.equal((await first).name, 'AbortError')
        assert.deepEqual(locks, [])
      }
      if (mode === 'last revoked') {
        two.abort()
        assert.equal((await second).name, 'AbortError')
      } else {
        await tick(150)
        assert.equal(frames.size, mode === 'second paints' ? 2 : 1)
        assert.deepEqual(locks, [])
        const paint = [...frames.values()].at(-1)
        paint()
        assert.equal((await second).ready, true)
        if (mode === 'second paints') {
          assert.deepEqual(locks, [5350])
          assert.equal(frames.size, 1)
          one.abort()
          assert.equal((await first).name, 'AbortError')
        }
      }
      assert.equal((await result).authenticated, false)
      assert.deepEqual(locks, [mode === 'last revoked' ? 5200 : 5350])
    }
    await tick(6000)
    assert.equal(frames.size, 0)
    assert.equal(attempts.filter(([path]) => path === session).length, locks.length)
  })
}

test('one confirmed paint releases the shared wait for later identity checks too', async (t) => {
  const { url, attempts, frames, tick, locks, identity, recover } = navigationWithRecovery(t)
  const one = new AbortController()
  const two = new AbortController()
  const first = request(url, undefined, 'GET', one.signal)
  await setImmediate()
  await tick(250)
  const second = request(url, undefined, 'GET', two.signal).catch((e) => e)
  await setImmediate()
  recover()
  await tick(100)
  assert.equal(frames.size, 1)
  frames.get(1)()
  assert.equal((await first).ready, true)
  const pending = identity(new AbortController().signal)
  await setImmediate()
  const beforeRevoke = [...locks]
  two.abort()
  assert.equal((await second).name, 'AbortError')
  assert.equal((await pending).authenticated, false)
  assert.deepEqual(beforeRevoke, [5350])
  assert.equal(attempts.filter(([path]) => path === session).length, 1)
  assert.equal(frames.size, 0)
})

test('identity requested synchronously by the connection loss listener waits for paint', async (t) => {
  const { url, attempts, frames, tick, locks, identity, recover } = navigationWithRecovery(t)
  let result
  window.addEventListener(READ_CONNECTION_LOST, () => {
    recover()
    result = identity(new AbortController().signal)
  })
  const work = request(url)
  await setImmediate()
  assert.ok(result)
  assert.deepEqual(locks, [])
  await tick(350)
  assert.equal(frames.size, 1)
  await tick(4649)
  assert.deepEqual(locks, [])
  await tick(1)
  assert.equal((await result).authenticated, false)
  assert.equal((await work).ready, true)
  assert.deepEqual(locks, [10000])
  assert.equal(attempts.filter(([path]) => path === session).length, 1)
  assert.equal(frames.size, 0)
})

for (const mode of ['hidden', 'no animation API', '503', 'directory-tree', 'write']) {
  test('identity bypasses an ineligible backoff: ' + mode, async (t) => {
    const { url, attempts, frames, tick, locks, identity, recover, next } = navigationWithRecovery(t)
    if (mode === 'hidden') document.visibilityState = 'hidden'
    if (mode === 'no animation API') delete window.requestAnimationFrame
    if (mode === '503') {
      next.mock.mockImplementationOnce(async (path, { method }) => {
        attempts.push([path, method])
        return Response.json({}, { status: 503 })
      })
    }
    const pending = (
      mode === 'write'
        ? write()
        : mode === 'directory-tree'
          ? request(target + '/directory-tree', {})
          : request(url)
    ).catch((e) => e)
    await setImmediate()
    await tick(200)
    recover()
    const result = identity(new AbortController().signal)
    await setImmediate()
    assert.deepEqual(locks, [5200])
    assert.equal((await result).authenticated, false)
    await tick(150)
    assert.equal(frames.size, 0)
    if (mode === 'write') {
      assert.ok((await pending) instanceof ApiError)
      assert.equal(attempts.filter(([, m]) => m === 'POST').length, 1)
    } else assert.equal((await pending).ready, true)
    assert.equal(attempts.filter(([path]) => path === session).length, 1)
  })
}

test('a 200 body interrupted during navigation releases a pending identity check when hidden', async (t) => {
  const { url, attempts, frames, tick, locks, identity, recover, next } = navigationWithRecovery(t)
  next.mock.mockImplementationOnce(async (path, { method }) => {
    attempts.push([path, method])
    return new Response(
      new ReadableStream({
        start(controller) {
          controller.error(new DOMException('interrupted', 'AbortError'))
        },
      }),
    )
  })
  const read = request(url)
  await setImmediate()
  await tick(300)
  recover()
  const work = identity(new AbortController().signal)
  await setImmediate()
  assert.deepEqual(locks, [])
  document.visibilityState = 'hidden'
  await tick(50)
  assert.equal(frames.size, 0)
  assert.equal((await read).ready, true)
  assert.equal((await work).authenticated, false)
  assert.deepEqual(locks, [5350])
})
