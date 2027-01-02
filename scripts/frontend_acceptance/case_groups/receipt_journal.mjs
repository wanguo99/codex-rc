import { check } from './check.mjs'

export async function journal(p, result) {
  check('W21-084', result.malformed, 0)
  check('W21-085', result.filtered, ['1'])
  check(
    'W21-086',
    [result.count, result.recent.length, result.recent[0], result.known],
    [1, 100, '13', false],
  )
  check('W21-095', result.settled, ['awaiting_confirmation'])
  const state = await p.evaluate(async () => {
    const { useOperationJournal } = await import('/src/application/commands/index.ts')
    const j = useOperationJournal(
      { principalId: 'synthetic', workspaceId: 'demo', deviceId: 'device' },
      'command',
    )
    const subject = { target: 'east', epoch: 'one', threadId: 'sample' }
    const base = { id: 'origin', ...subject, action: 'message' }
    j.remember([base])
    const wrong = j.record(subject, { ...base, action: 'interrupt', state: 'confirmed' })
    const prior = [wrong, j.pendingFor(subject).map((r) => [r.id, r.action]), j.recordedFor(subject).length]
    const states = () => j.recordedFor(subject).map((r) => [r.id, r.action, r.state])
    j.record(subject, { ...base, state: 'unknown', reviewed: true })
    const before = states()
    const accepted = j.record(subject, { ...base, state: 'confirmed' })
    return [prior, [before, accepted, states(), j.pendingFor(subject).length]]
  })
  check('W21-092', state[0], [false, [['origin', 'message']], 0])
  check('W21-094', state[1], [
    [['origin', 'message', 'unknown']],
    true,
    [['origin', 'message', 'confirmed']],
    0,
  ])
}

export function batch(result) {
  check('W21-090', [result.remaining, result.copied, result.hidden], [['a'], ['a', 'b', 'c'], false])
  check('W21-091', [result.copied.length, result.after], [3, 0])
}

export async function review(verify, set, counts) {
  // The historical test has already asserted its own totals. Repeat each isolated
  // input with the same transport so every W has its own read/write delta.
  async function attempt(before, after = {}) {
    const [r, w] = counts()
    set(before, after)
    const outcome = await verify()
    const [a, b] = counts()
    return [outcome, a - r, b - w]
  }
  for (const [id, state] of [
    ['W21-063', 'confirmed'],
    ['W21-064', 'rejected'],
    ['W21-065', 'unknown'],
  ]) {
    const reviewed = state === 'unknown'
    check(id, await attempt({ state, reviewed }), [[state, reviewed], 1, 0])
  }
  for (const [id, state] of [
    ['W21-066', 'submitting'],
    ['W21-067', 'awaiting_confirmation'],
  ]) {
    const [message, r, w] = await attempt({ state })
    check(id, [/仍在提交或等待确认/.test(message), r, w], [true, 1, 0])
  }
  for (const [id, field] of [
    ['W21-068', 'targetId'],
    ['W21-069', 'threadId'],
    ['W21-070', 'operationId'],
    ['W21-071', 'action'],
  ]) {
    const [message, r, w] = await attempt({ [field]: 'different' })
    check(id, [/范围不匹配/.test(message), r, w], [true, 1, 0])
  }
  for (const wrong of [{ state: 'confirmed' }, { reviewed: false }, { action: 'rename' }]) {
    const [message, r, w] = await attempt({}, wrong)
    check('W21-072', [/响应不匹配/.test(message), r, w], [true, 1, 1])
  }
}

export async function failed(page, review, rows, id) {
  check(
    'W21-062',
    [
      await page.evaluate(() => window.reviews),
      await review.isEnabled(),
      await rows.getByText('结果未知', { exact: true }).count(),
      await rows.getByText(/已人工核对/).count(),
    ],
    [[id], true, 1, 0],
  )
}

const focused = (control) => control.evaluate((el) => el === document.activeElement)
export async function reverse(input, close) {
  check('W21-077', [await focused(input), await focused(close)], [true, false])
}
export async function forward(input, close) {
  check('W21-076', [await focused(input), await focused(close)], [false, true])
}

export async function timers(page, result) {
  check('W21-111', result[0], 0)
  check('W21-113', result.slice(1), [[1000], false, true, 1])
  const state = await page.evaluate(async () => {
    const { ApiError } = await import('/src/shared/requestFailure.ts')
    const { useReceiptChecks } = await import('/src/application/commands/index.ts')
    let checks
    const app = Vue.createApp({
      setup() {
        checks = useReceiptChecks()
        return () => null
      },
    })
    app.mount(document.createElement('div'))
    const base = window.setTimeout
    const timers = []
    const visibility = Object.getOwnPropertyDescriptor(document, 'visibilityState')
    function show(value) {
      Object.defineProperty(document, 'visibilityState', { value, configurable: true })
      document.dispatchEvent(new Event('visibilitychange'))
    }
    window.setTimeout = (fn, ms) => {
      timers.push({ fn, ms })
      return 0
    }
    try {
      const stopped = {}
      for (const code of [401, 403, 429]) {
        const start = timers.length
        let reads = 0
        checks.start(
          'error-' + code,
          () => true,
          async () => {
            reads++
            throw new ApiError('fixture', code)
          },
        )
        await timers[start].fn()
        stopped[code] = [reads, timers.slice(start).map((t) => t.ms)]
      }
      let eligible = 0,
        reads = 0
      const start = timers.length
      checks.start(
        'pending',
        () => ++eligible > 0,
        async () => {
          reads++
        },
      )
      show('hidden')
      await timers[start].fn()
      show('hidden')
      const snapshot = () => [eligible, reads, timers.slice(start).map((t) => t.ms)]
      const hidden = snapshot()
      show('visible')
      await Vue.nextTick()
      show('visible')
      return { hidden, resumed: snapshot(), stopped }
    } finally {
      app.unmount()
      window.setTimeout = base
      if (visibility) Object.defineProperty(document, 'visibilityState', visibility)
      else delete document.visibilityState
    }
  })
  check('W21-105', state.hidden, [0, 0, [1000]])
  check('W21-106', state.resumed, [1, 1, [1000, 3000]])
  for (const [id, status] of [
    ['W21-108', 401],
    ['W21-109', 403],
    ['W21-110', 429],
  ]) {
    check(id, state.stopped[status], [1, [1000]])
  }
}
