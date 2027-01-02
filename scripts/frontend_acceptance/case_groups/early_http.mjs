import { check } from './check.mjs'

export async function slots(p, out) {
  const admitted = await p.evaluate(async () => {
    const { reserveRead } = await import('/src/adapters/http/readSlots.ts')
    const accepted = [],
      release = []
    for (const path of [
      'threads',
      'threads/t/transcript?cursor=x',
      'limits',
      'models',
      'directories',
      'account',
    ]) {
      const take = await reserveRead('/api/v2/targets/example/' + path)
      accepted.push(typeof take === 'function')
      take?.()
    }
    const seen = []
    for (const target of ['a', 'b', 'c', 'd'])
      for (let index = 0; index < 3; index++) {
        reserveRead('/api/v2/targets/' + target + '/threads').then((done) => {
          seen.push(target)
          release.push(done)
        })
      }
    await Promise.resolve()
    const before = [...seen]
    release[0]()
    await Promise.resolve()
    const after = [...seen]
    release.slice(1).forEach((done) => done())
    await Promise.resolve()
    release.slice(after.length).forEach((done) => done())
    return { accepted, before, after, total: seen.length }
  })
  const path = 'W22-135'
  check(path, [admitted.accepted, out.bypass], [Array(6).fill(true), Array(5).fill(true)])
  const capacity = 'W22-136'
  const first = ['a', 'a', 'a', 'b', 'b', 'b', 'c', 'c', 'c']
  check(capacity, [admitted.before, admitted.after, out.full], [first, [...first, 'd'], []])
  const priority = 'W22-137'
  check(priority, [out.onlyGlobal, out.hits], [['global'], ['global', 'limit']])
  const reclaim = 'W22-139'
  check(reclaim, [admitted.total, out.pre, out.cancel], [12, 'closed', 'closed'])
}
export async function pressure(p, data) {
  const wait = 'W22-167'
  check(wait, data.checks.slice(0, 4), [
    [429, [1000, 3000]],
    [429, []],
    [429, []],
    [429, []],
  ])
  const jitter = await p.evaluate(async () => {
    Math.random = () => 0.9999
    const busy = { status: 429, headers: { 'Retry-After': '1' } }
    responses.push(busy, busy, busy)
    const before = calls.length
    let notices = 0
    const result = await capture(
      api.getWhenAvailable(basePath + '/pending', new AbortController().signal, () => notices++),
    )
    return [result.status, notices, calls.length - before, waits]
  })
  const limited = 'W22-169'
  check(limited, [jitter, data.notices], [[429, 2, 3, [1149, 1149]], 4])
  const preference = 'W22-170'
  check(preference, data.checks.slice(5), [
    [409, [500]],
    [409, []],
    [409, []],
    [409, []],
  ])
}
const lost = 'codex-rc:read-connection-lost',
  restored = 'codex-rc:read-connection-restored'
export async function network(p, data) {
  const transport = 'W22-158'
  check(transport, [data.offline.status, data.offline.transient], [0, true])
  const report = await p.evaluate(async () => {
    const results = []
    for (const failure of [{ status: 502, raw: 'x' }, { status: 500 }, { raw: 'true' }]) {
      responses.push(failure, {})
      const before = calls.length
      const result = await capture(api.request(basePath + '/limits'))
      results.push([result.ok, calls.length - before, waits.splice(0)])
    }
    const { reserveRead } = await import('/src/adapters/http/readSlots.ts')
    const free = []
    for (let i = 0; i < 3; i++) reserveRead(basePath + '/threads').then((done) => free.push(done))
    await Promise.resolve()
    const count = free.length
    free.forEach((done) => done())
    return { results, count }
  })
  for (const [i, id] of ['W22-159', 'W22-160', 'W22-161'].entries()) {
    check(id, report.results[i], [true, 2, [350]])
  }
  const released = 'W22-139'
  check(released, report.count, 3)
  const target = 'W22-162'
  check(
    target,
    [data.explicit.status, data.explicit.code, data.explicit.transient],
    [503, 'TARGET_READ_UNAVAILABLE', false],
  )
  const transcript = 'W22-163'
  check(transcript, [data.own.status, data.invalid.transient, data.remaining], [503, true, []])
  const delay = 'W22-164'
  const elapsed = data.schedule.reduce((sum, ms) => sum + ms, 0)
  check(
    delay,
    [data.schedule, elapsed >= 45000, elapsed - data.schedule.at(-1) < 45000],
    [[350, 700, 1400, 2800, ...Array(8).fill(5000)], true, true],
  )
  const degraded = 'W22-165'
  check(
    degraded,
    data.before.filter((kind) => kind === lost),
    [lost],
  )
  const confirmed = 'W22-166'
  check(
    confirmed,
    [data.before, data.events],
    [
      [lost, restored],
      [lost, restored, lost],
    ],
  )
}
export async function identity(p, data) {
  const paths = 'W22-140'
  check(
    paths,
    [data.unbound.status, data.unsupported.status, data.calls.some((c) => !c.url.startsWith('/api/v2/'))],
    [409, 400, false],
  )
  const denied = 'W22-145'
  check(
    denied,
    [data.refused.code, data.refused.before, data.calls.filter((c) => c.method === 'POST').length],
    ['WEB_SCOPE_NOT_READY', true, 2],
  )
  const report = await p.evaluate(async () => {
    api.bindSessionDevice('again')
    const stopped = new AbortController()
    stopped.abort('view closed')
    const before = calls.length
    const read = await capture(api.request(basePath + '/status', undefined, 'GET', stopped.signal))
    const write = await capture(api.request(basePath + '/threads', {}, 'POST', stopped.signal))
    const cancelled = calls.length - before
    const requestId = '00000000-0000-4000-8000-000000000999'
    const operationId = 'fixture-operation'
    const marker = { code: 'INVALID', phase: 'before_dispatch', nextAction: 'correct', requestId }
    const checks = []
    for (const change of [
      {},
      { phase: 'unknown' },
      { nextAction: 'wait' },
      { code: null },
      { code: 'OPERATION_ID_CONFLICT' },
    ]) {
      responses.push({ status: 409, body: { ...marker, ...change } })
      const reply = await capture(api.request(basePath + '/threads', { operationId }))
      checks.push([reply.before, reply.message.includes(requestId), reply.message.includes(operationId)])
    }
    return { read, write, cancelled, checks }
  })
  const read = 'W22-146'
  check(read, [report.read.message, report.cancelled], ['view closed', 0])
  const write = 'W22-147'
  check(
    write,
    [report.write.before, report.write.code, report.cancelled, data.stale.before],
    [true, 'WEB_SCOPE_NOT_READY', 0, true],
  )
  const stale = 'W22-153'
  check(stale, [data.changed.status, data.late.status, data.calls[2].device], [409, 409, 'replacement'])
  const unknown = 'W22-154'
  check(
    unknown,
    [data.lost.status, data.lost.before, data.lost.message.includes('核对'), data.calls.map((c) => c.method)],
    [0, false, true, ['GET', 'GET', 'GET', 'POST', 'POST']],
  )
  const clear = 'W22-155'
  check(
    clear,
    [report.checks.map(([before]) => before), data.conflict.before],
    [[true, false, false, false, false], false],
  )
  const hint = 'W22-156'
  check(
    hint,
    [report.checks.every(([, request, operation]) => request && operation), data.conflict.requestId],
    [true, undefined],
  )
  const close = 'W22-171'
  check(
    close,
    [data.abort.message, data.calls.filter((c) => c.method === 'GET' && c.url.endsWith('/threads')).length],
    ['cancel', 1],
  )
  const changed = 'W22-172'
  check(
    changed,
    [data.changed.status, data.calls.filter((c) => c.url.endsWith('/pending')).map((c) => c.device)],
    [409, ['test-page']],
  )
}
export async function deadlines(p, { calls, timers, waits }) {
  const header = 'W22-141'
  check(
    header,
    calls.slice(0, 3).map((c) => [c.device, c.login, c.credentials]),
    [
      [undefined, undefined, 'same-origin'],
      [undefined, 'v', 'same-origin'],
      ['test-page', undefined, 'same-origin'],
    ],
  )
  const keep = 'W22-142'
  check(
    keep,
    calls.filter((c) => c.keepalive).map((c) => [c.method, c.url]),
    [['PATCH', '/api/v2/targets/a/threads/t/reading?v=1']],
  )
  for (const [i, id] of ['W22-143', 'W22-144'].entries()) {
    const suffix = i === 0 ? '/directory-tree' : '/threads/t/history-search'
    const selected = calls.filter((c) => c.url.endsWith(suffix))
    check(id, [selected.map((c) => c.method), waits[i]], [['POST', 'POST'], 350])
  }
  const install = await p.evaluate(async () => {
    await capture(api.request('/api/v2/admin/updates', { action: 'install' }))
    return timers.at(-1)
  })
  const login = 'W22-148'
  check(login, [timers[0], timers[8]], [12000, 12000])
  const target = 'W22-149'
  check(target, [calls[3].url, timers[1]], ['/api/v2/targets/a/status', 12000])
  const body = 'W22-150'
  check(body, [calls[4].url, timers[2]], ['/api/v2/targets/a/threads/t/transcript', 30000])
  const normal = 'W22-151'
  check(normal, [calls.at(-1).url, timers.at(-1)], ['/api/v2/targets/a/pending', 25000])
  const update = 'W22-152'
  check(update, [timers[3], install], [25000, 25000])
}
