import { check } from './check.mjs'

export async function cache(p, result, limits) {
  const coalesced = 'W20-056',
    interval = 'W20-057',
    expires = 'W20-059',
    none = 'W20-060',
    stale = 'W20-062',
    identity = 'W20-064',
    access = 'W20-065',
    prune = 'W20-067',
    epoch = 'W20-068'
  check(coalesced, [result.inflight, result.during], [1, [limits.updatedAt, false]])
  check(none, result.afterEmpty, [limits.updatedAt, true])
  check(
    stale,
    [result.transient, result.afterDisconnect],
    [
      [limits.updatedAt, true],
      [true, [limits.updatedAt, true]],
    ],
  )
  check(identity, result.clear401, [null, false])
  check(access, result.clear403, [null, false])
  check(prune, [result.kept[0], result.kept[2], result.cleared], [true, null, null])
  check(
    epoch,
    [result.kept[1], result.kept.slice(3)],
    [
      [null, false],
      [901, false],
    ],
  )
  const extra = await p.evaluate(async (limits) => {
    const { useUsage } = await import('/src/features/usage/index.ts')
    const scope = { target: 'east', epoch: 'active' }
    const timers = [],
      replies = []
    const timeout = AbortSignal.timeout
    const date = Date.now
    let now = 0
    try {
      Date.now = () => now
      AbortSignal.timeout = (ms) => {
        const controller = new AbortController()
        timers.push({ ms, controller })
        return controller.signal
      }
      const usage = useUsage(
        (_, signal) => new Promise((resolve, reject) => replies.push({ signal, resolve, reject })),
      )
      const read = () => [replies.length, usage.value(scope).limits?.updatedAt, usage.value(scope).stale]
      const first = usage.pull(scope)
      replies[0].resolve(limits)
      await first
      now = 30000
      const temporary = usage.pull(scope)
      replies[1].reject(new Error('fixture'))
      await temporary
      now = 59999
      await usage.pull(scope)
      const before = read()
      now++
      const old = usage.pull(scope)
      const opened = read()
      timers[2].controller.abort()
      const expired = [replies[2].signal.aborted, read()]
      now += 30000
      const next = usage.pull(scope)
      replies[3].resolve({ ...limits, updatedAt: 501 })
      await next
      replies[2].resolve({ ...limits, updatedAt: 99 })
      await old
      return { before, opened, expired, after: read(), deadlines: timers.map((t) => t.ms) }
    } finally {
      Date.now = date
      AbortSignal.timeout = timeout
    }
  }, limits)
  check(
    interval,
    [result.gate, extra.before, extra.opened],
    [1, [2, limits.updatedAt, true], [3, limits.updatedAt, true]],
  )
  check(
    expires,
    [extra.deadlines, extra.expired, extra.after],
    [Array(4).fill(12000), [true, [3, limits.updatedAt, true]], [4, 501, false]],
  )
}
export async function restored(actual, limits) {
  const none = 'W20-060',
    success = 'W20-061',
    failed = 'W20-062',
    recovered = 'W20-063'
  check(none, actual[0], [null, false])
  check(success, actual[1], [limits.updatedAt, false])
  check(failed, actual[2], [limits.updatedAt, true])
  check(recovered, actual.slice(2), [
    [limits.updatedAt, true],
    [5, false],
  ])
}
const traces = new WeakMap()
const input = (p) => p.getByLabel('会话消息输入', { exact: true })
const draft = '额度恢复后保留本地文本'
const waiting = '当前额度已用完，发送新消息可能仍会失败。'
const unknown = '暂时无法核对额度。'
const ready = '额度已恢复，发送新消息可继续此会话。'
const messages = (p) =>
  Promise.all(
    [waiting, unknown, ready].map((text) => p.locator('.composer').getByText(text, { exact: true }).count()),
  )
export async function watch(p) {
  const calls = { control: 0, limits: 0 }
  traces.set(p, calls)
  await p.getByRole('button', { name: /额度 75%/ }).waitFor()
  await input(p).fill(draft)
  p.on('request', (r) => {
    const path = new URL(r.url()).pathname
    if (path.endsWith('/shared/control')) calls.control++
    if (path.endsWith('/limits')) calls.limits++
  })
}
export async function depleted(p, writes) {
  const recovery = 'W20-124',
    empty = 'W20-126'
  check(recovery, [await messages(p), await input(p).inputValue(), writes], [[1, 0, 0], draft, []])
  check(
    empty,
    [
      await p.locator('.composer').getByText(waiting, { exact: true }).isVisible(),
      await input(p).isEnabled(),
      writes,
    ],
    [true, true, []],
  )
}
export async function recovery(p, status, writes) {
  const poll = 'W20-125',
    unavailable = 'W20-127',
    active = 'W20-124'
  const missing = status === 'unavailable'
  check(
    missing ? unavailable : active,
    [await messages(p), await input(p).inputValue(), writes],
    [missing ? [0, 1, 0] : [0, 0, 1], draft, []],
  )
  const calls = traces.get(p)
  check(poll, [calls.control >= (missing ? 1 : 2), calls.limits, writes], [true, 0, []])
  if (missing) return
  await p.evaluate(() => {
    const now = Date.now
    Date.now = () => now() + 31000
  })
  const path = '**/targets/east/'
  const nextLimit = p.waitForRequest(path + 'limits')
  const nextControl = p.waitForRequest(path + 'threads/shared/control')
  await p.evaluate(() => window.pollUsage())
  const [quota, control] = await Promise.all([nextLimit, nextControl])
  check(
    poll,
    [quota.method(), control.method(), calls.limits, await input(p).inputValue(), writes],
    ['GET', 'GET', 1, draft, []],
  )
}
