import { assert, component, test } from './harness.mjs'

test('普通读取全页九个、每目标三个，额度与消息时钟留出前台位置，排队可中止', async (t) => {
  const p = await component(t)
  const out = await p.evaluate(async () => {
    const { reserveRead } = await import('/src/workspace/readSlots.ts')
    const slot = (id, path = 'threads', signal) => reserveRead('/api/v2/targets/' + id + '/' + path, signal)
    const bypass = ['state', 'preferences', 'operation-history', 'pending', 'active-threads'].map(
      (path) => slot('a', path) === undefined,
    )
    const acquired = await Promise.all([slot('a', 'limits'), slot('a', 'threads/t/message-time')])
    const hits = []
    const waiting = slot('a', 'limits?epoch=e').then((release) => {
      hits.push('limit')
      release()
    })
    const other = await slot('a', 'models')
    const cancel = new AbortController()
    const blocked = slot('a', 'directories', cancel.signal).catch((e) => e)
    cancel.abort('closed')
    const third = await Promise.all(['b', 'c'].flatMap((k) => [slot(k), slot(k), slot(k)]))
    const tenth = slot('d').then((release) => {
      hits.push('global')
      release()
    })
    await Promise.resolve()
    const full = [...hits]
    other()
    await tenth
    const onlyGlobal = [...hits]
    acquired[0]()
    await waiting
    acquired[1]()
    third.forEach((v) => v())
    const fresh = await Promise.all([slot('a'), slot('a'), slot('a')])
    fresh.forEach((v) => v())
    return {
      bypass,
      cancel: await blocked,
      full,
      onlyGlobal,
      hits,
      pre: await slot('a', 'threads', cancel.signal).catch((e) => e),
    }
  })
  // CHECK slot-bypass
  assert.deepEqual(out.bypass, Array(5).fill(true))
  // CHECK slot-queue
  assert.deepEqual([out.full, out.onlyGlobal, out.hits], [[], ['global'], ['global', 'limit']])
  // CHECK slot-abort
  assert.deepEqual([out.cancel, out.pre], ['closed', 'closed'])
})

async function setup(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    const path = '/api/v2/targets/a'
    const calls = [],
      events = [],
      responses = [],
      waits = [],
      timers = []
    for (const kind of [api.READ_CONNECTION_LOST, api.READ_CONNECTION_RESTORED, api.AUTH_EXPIRED])
      window.addEventListener(kind, () => events.push(kind))
    api.bindSessionDevice('test-page')
    api.bindMutationReadiness(() => true)
    let time = Date.now()
    Date.now = () => time
    Math.random = () => 0
    const timeout = window.setTimeout.bind(window)
    window.setTimeout = (fn, ms, ...args) => {
      if (ms >= 12000) {
        timers.push(ms)
        return timeout(fn, ms, ...args)
      }
      waits.push(ms)
      time += ms
      window.onwait?.(ms)
      return timeout(fn, 0, ...args)
    }
    window.fetch = async (url, opt) => {
      calls.push({
        url,
        method: opt.method,
        device: opt.headers['X-RC-Device'],
        login: opt.headers['X-RC-Login'],
        keepalive: opt.keepalive,
        credentials: opt.credentials,
      })
      const r = responses.shift() ?? {}
      if (r instanceof Error) throw r
      if (typeof r === 'function') return r()
      return new Response(r.raw ?? JSON.stringify(r.body ?? {}), {
        status: r.status ?? 200,
        headers: r.headers,
      })
    }
    const capture = (promise) =>
      promise
        .then(() => ({ ok: true }))
        .catch((e) => ({
          message: String(e.message ?? e),
          status: e.status,
          code: e.code,
          requestId: e.requestId,
          retry: e.retryAfterMs,
          before: api.definitelyNotSent(e),
          transient: e.transientRead,
        }))
    Object.assign(window, { api, calls, events, responses, waits, timers, capture, basePath: path })
  })
  return p
}

test('429 只按短 Retry-After 等两次，接回旧页允许一次偏好冲突重读', async (t) => {
  const p = await setup(t)
  const data = await p.evaluate(async () => {
    const busy = (seconds) => ({ status: 429, headers: { 'Retry-After': seconds } })
    let notices = 0
    const get = async (suffix, ...items) => {
      responses.push(...items)
      const result = await capture(
        api.getWhenAvailable(basePath + suffix, new AbortController().signal, () => notices++),
      )
      return [result.status ?? 200, waits.splice(0)]
    }
    const requestId = '0'.repeat(36)
    const conflict = { status: 409, body: { requestId } }
    const checks = [
      await get('/pending', busy('1'), busy('3'), busy('1')),
      await get('/pending', busy('4')),
      await get('/pending', busy('0')),
      await get('/pending', busy('n/a')),
      await get('/pending', busy(new Date(Date.now() + 2000).toUTCString()), {}),
      await get('/preferences', conflict, conflict),
      await get('/preferences', { status: 409, body: { requestId, code: 'STALE' } }),
      await get('/preferences', { status: 409 }),
      await get('/pending', conflict),
    ]
    return { notices, checks }
  })
  // CHECK sync-http-wait
  assert.deepEqual(data.checks.slice(0, 4), [
    [429, [1000, 3000]],
    [429, []],
    [429, []],
    [429, []],
  ])
  // CHECK sync-http-date
  assert.ok(data.checks[4][0] === 200 && data.checks[4][1][0] > 1000 && data.checks[4][1][0] <= 2000)
  // CHECK sync-http-preferences
  assert.deepEqual(data.checks.slice(5), [
    [409, [500]],
    [409, []],
    [409, []],
    [409, []],
  ])
  assert.equal(data.notices, 4)
})

test('暂时只读失败的退避截止、合并告警、重新确认、明确不可读和视图自管重试', async (t) => {
  const p = await setup(t)
  const data = await p.evaluate(async () => {
    const many = Array(30).fill(new Error('link'))
    responses.push(...many)
    const offline = await capture(api.request(basePath + '/threads'))
    const schedule = waits.splice(0)
    responses.splice(0)
    responses.push({ status: 502, raw: 'x' }, { raw: 'true' }, { status: 500 }, {})
    const retry = await capture(api.request(basePath + '/limits'))
    const second = waits.splice(0)
    api.confirmReadConnection()
    api.confirmReadConnection()
    responses.push(
      { status: 503, body: { code: 'TARGET_READ_UNAVAILABLE' } },
      { status: 503 },
      { status: 502, raw: 'text' },
    )
    const explicit = await capture(api.request(basePath + '/threads'))
    const own = await capture(api.request(basePath + '/threads/t/transcript?cursor=a'))
    const invalid = await capture(api.request(basePath + '/threads/t/transcript'))
    const before = [...events]
    api.reportReadConnectionLoss()
    api.resetReadConnection()
    api.confirmReadConnection()
    return { schedule, offline, retry, second, explicit, own, invalid, events, before, remaining: waits }
  })
  // CHECK sync-http-backoff
  assert.deepEqual(data.schedule, [350, 700, 1400, 2800, ...Array(8).fill(5000)])
  assert.equal(data.offline.transient, true)
  // CHECK sync-http-retry
  assert.deepEqual([data.retry, data.second], [{ ok: true }, [350, 700, 1400]])
  // CHECK sync-http-recovered
  assert.deepEqual(data.before, ['codex-rc:read-connection-lost', 'codex-rc:read-connection-restored'])
  assert.equal(data.events.length, 3)
  // CHECK sync-http-target
  assert.deepEqual(
    [data.explicit.code, data.own.status, data.invalid.transient, data.remaining],
    ['TARGET_READ_UNAVAILABLE', 503, true, []],
  )
})

test('身份切换、读取取消、提交前阻挡和写入后未知结果均不重放', async (t) => {
  const p = await setup(t)
  const data = await p.evaluate(async () => {
    const get = (...params) => capture(api.request(...params))
    const a = new AbortController()
    responses.push(new Error('link'))
    window.onwait = () => a.abort('cancel')
    const abort = await get(basePath + '/threads', undefined, 'GET', a.signal)
    const stale = await get(basePath + '/messages', {}, 'POST', a.signal)
    window.onwait = () => api.bindSessionDevice('replacement')
    responses.push({ status: 429, headers: { 'Retry-After': '1' } })
    const changed = await capture(api.getWhenAvailable(basePath + '/pending', new AbortController().signal))
    delete window.onwait
    responses.push(() => {
      api.bindSessionDevice('new')
      return new Response('{}')
    })
    const late = await get(basePath + '/state')
    api.bindMutationReadiness(() => false)
    const refused = await get(basePath + '/threads', {})
    api.bindMutationReadiness(() => true)
    responses.push(new Error('unknown'), {
      status: 409,
      body: {
        code: 'OPERATION_ID_CONFLICT',
        phase: 'before_dispatch',
        nextAction: 'correct',
        requestId: 'bad',
      },
    })
    const lost = await get(basePath + '/threads', {})
    const conflict = await get(basePath + '/threads', { operationId: 'op' })
    api.bindSessionDevice(null)
    const unbound = await get(basePath + '/state')
    const unsupported = await get('/other')
    return { abort, stale, changed, late, refused, lost, conflict, unbound, unsupported, calls }
  })
  // CHECK sync-http-cancel
  assert.deepEqual([data.abort.message, data.stale.before], ['cancel', true])
  // CHECK sync-http-stale
  assert.deepEqual(
    [data.changed.status, data.late.status, data.unbound.status, data.unsupported.status],
    [409, 409, 409, 400],
  )
  // CHECK sync-http-block
  assert.deepEqual([data.refused.code, data.refused.before], ['WEB_SCOPE_NOT_READY', true])
  // CHECK sync-http-unknown
  assert.deepEqual(
    [data.lost.status, data.lost.before, data.conflict.before, data.conflict.requestId],
    [0, false, false, undefined],
  )
  assert.deepEqual(
    data.calls.map((c) => c.method),
    ['GET', 'GET', 'GET', 'POST', 'POST'],
  )
})

test('设备头、读取期限、历史位置保活、两个只读 POST、401 通知和登录版本', async (t) => {
  const p = await setup(t)
  const got = await p.evaluate(async () => {
    const get = (...args) => capture(api.request(...args))
    responses.push(
      { body: { loginVersion: 'v' } },
      {},
      {},
      {},
      {},
      {},
      new Error('offline'),
      {},
      new Error('offline'),
      {},
      { status: 401 },
      { status: 401 },
    )
    await get('/api/v2/auth/session')
    await get('/api/v2/auth/login', {})
    await get(basePath + '/threads/t/reading?v=1', {}, 'PATCH')
    await get(basePath + '/state')
    await get(basePath + '/threads/t/transcript')
    await get('/api/v2/admin/updates', { action: 'check' })
    await get(basePath + '/directory-tree', {})
    await get(basePath + '/threads/t/history-search', {})
    await get('/api/v2/auth/session')
    await get(basePath + '/pending')
    return { calls, waits, timers, events }
  })
  // CHECK sync-http-device
  assert.deepEqual(
    got.calls.slice(0, 4).map((c) => [c.device, c.login, c.keepalive, c.credentials]),
    [
      [undefined, undefined, false, 'same-origin'],
      [undefined, 'v', false, 'same-origin'],
      ['test-page', undefined, true, 'same-origin'],
      ['test-page', undefined, false, 'same-origin'],
    ],
  )
  // CHECK sync-http-deadline
  assert.deepEqual(got.timers, [12000, 12000, 30000, 25000, 25000, 25000, 25000, 25000, 12000, 25000])
  // CHECK sync-http-post
  assert.deepEqual(
    got.calls.slice(6, 10).map((c) => c.url.split('/').at(-1)),
    ['directory-tree', 'directory-tree', 'history-search', 'history-search'],
  )
  // CHECK sync-http-expired
  assert.deepEqual(got.events, ['codex-rc:read-connection-lost', 'codex-rc:auth-expired'])
})
