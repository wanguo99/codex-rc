import { check } from './check.mjs'

export function binding(report) {
  const same = 'W22-181'
  check(same, [report[0], report[3]], ['same', 'same-json'])
  const replacement = 'W22-182'
  check(replacement, report[1], 409)
  const restored = 'W22-183'
  check(restored, report[2], 409)
  const stale = 'W22-184'
  check(stale, report[4], 409)
  const aborted = 'W22-185'
  check(aborted, report[5], '原读取已撤销')
}
export async function cleanup(results, p) {
  const extra = await p.evaluate(async () => {
    const api = await import('/src/adapters/http/client.ts')
    const pending = []
    const before = window.setTimeout,
      after = window.clearTimeout
    const counts = new Map()
    try {
      window.setTimeout = (_, ms) => {
        const id = counts.size + 1
        counts.set(id, ms)
        return id
      }
      window.clearTimeout = (id) => counts.delete(id)
      for (const action of ['check', 'install'])
        for (const kind of ['complete', 'cancel', 'invalid']) {
          const owner = new AbortController()
          const signal = owner.signal
          const add = signal.addEventListener.bind(signal),
            remove = signal.removeEventListener.bind(signal)
          const handlers = new Set()
          signal.addEventListener = (key, fn, options) => {
            if (key === 'abort') handlers.add(fn)
            add(key, fn, options)
          }
          signal.removeEventListener = (key, fn, options) => {
            if (key === 'abort') handlers.delete(fn)
            remove(key, fn, options)
          }
          const attempts = []
          window.fetch = async (_, options) => {
            attempts.push([
              JSON.parse(options.body).action,
              Array.from(counts.values()),
              handlers.size,
              options.signal !== signal,
            ])
            if (kind === 'cancel') {
              owner.abort('cancel')
              throw options.signal.reason
            }
            return new Response(kind === 'invalid' ? 'x' : '{}')
          }
          const result = await api.request('/api/v2/admin/updates', { action }, 'POST', signal).then(
            () => true,
            (e) => [e.phase, e.nextAction, api.definitelyNotSent(e)],
          )
          pending.push([attempts, counts.size, handlers.size, result])
        }
    } finally {
      window.setTimeout = before
      window.clearTimeout = after
    }
    return pending
  })
  const clean = 'W22-186'
  check(
    clean,
    results.slice(0, 3).map((x) => [x.before, x.after, x.dispatched]),
    Array(3).fill([[[25000], 1, true], [[], 0], 1]),
  )
  for (const [index, id] of ['W22-187', 'W22-188'].entries()) {
    const action = index === 0 ? 'check' : 'install'
    check(
      id,
      extra.slice(index * 3, index * 3 + 3).map((row) => row.slice(0, 3)),
      Array(3).fill([[[action, [25000], 1, true]], 0, 0]),
    )
  }
  const read = 'W22-189'
  check(read, [results[1].result, results[1].dispatched], ['主动退出', 1])
  const write = 'W22-190'
  const unknown = ['unverified', 'reconcile', false]
  check(
    write,
    [results[4].result, results[4].dispatched, extra.map((row) => row.at(-1))],
    ['网络连接异常，请核对操作结果。', 1, [true, unknown, unknown, true, unknown, unknown]],
  )
}
export async function summaries(p, results) {
  const outcomes = await p.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const adapter = new ApiV2Adapter()
    const signal = new AbortController().signal
    const scope = { target: 'east', epoch: 'e', threadId: 'a' }
    const base = {
      id: 'a',
      title: '示例',
      cwd: '/fixture',
      flags: [],
      pendingCount: 0,
      needsAttention: false,
      canSend: true,
    }
    const cases = [
      { id: 1 },
      { title: null },
      { cwd: 0 },
      { flags: null },
      { pendingCount: 1.5 },
      { pendingKeys: [1] },
      { needsAttention: 1 },
      { planReleasePending: 1 },
      { canSend: 1 },
    ]
    const replies = []
    for (const bad of cases) {
      const thread = { ...base, ...bad }
      const data = {
        targetId: 'east',
        epoch: 'e',
        threads: [thread],
        nextCursor: null,
        loadedIds: ['a'],
        loadedComplete: true,
      }
      window.fetch = async (path) => {
        const url = new URL(path, location.href)
        if (url.pathname.endsWith('/operations')) return Response.json({ items: [] })
        if (url.pathname.endsWith('/targets'))
          return Response.json({ items: [{ id: 'east', manageable: true, connectionState: 'online' }] })
        return Response.json(url.pathname.endsWith('/control') ? { ...data, thread } : data)
      }
      const inspect = (promise) =>
        promise.then(
          () => false,
          (e) => e.message,
        )
      replies.push(
        await Promise.all([
          inspect(adapter.readActiveCatalog('east', signal)),
          inspect(adapter.readCatalogPage(scope, { archived: false, search: '' }, null, signal)),
          inspect(adapter.readCommandControl(scope, signal)),
        ]),
      )
    }
    return replies
  })
  const invalid = '会话数据格式不兼容。'
  // A mismatched ID also violates the active-set membership and selected
  // thread guards. Those two checks run before normalizing the summary.
  const identifier = 'W22-191'
  check(
    identifier,
    [results.checks[0], outcomes[0]],
    [invalid, ['活跃会话目录不完整。', invalid, '会话连接已变化。']],
  )
  for (const [index, id] of [
    'W22-192',
    'W22-193',
    'W22-194',
    'W22-195',
    'W22-196',
    'W22-197',
    'W22-198',
    'W22-199',
  ].entries()) {
    const i = index + 1
    const direct = i === 5 ? results.checks.slice(5, 7) : [results.checks[i > 5 ? i + 1 : i]]
    check(id, [direct, outcomes[i]], [Array(i === 5 ? 2 : 1).fill(invalid), [invalid, invalid, invalid]])
  }
  const model = 'W22-200'
  check(model, results.compatible[0], null)
  const state = 'W22-201'
  check(state, results.compatible[1], 'unknown')
  const turn = 'W22-202'
  check(turn, results.compatible[2], null)
  const user = 'W22-203'
  check(user, results.roles[0], { role: 'user', preview: '示例' })
  const agent = 'W22-204'
  check(agent, results.roles[1], { role: 'agent', preview: '示例' })
  const other = 'W22-205'
  check(other, [results.roles[2], results.roles[3], results.compatible[3]], [null, null, null])
}
