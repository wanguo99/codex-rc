import { check } from './check.mjs'

export async function locks(p) {
  const result = await p.evaluate(async () => {
    const { scope, store, respond, state, data, draft } = window.make()
    await draft()
    const first = respond()
    const initial = [state(), data.sent.length]
    const others = [{ target: 'west' }, { epoch: 'e2' }, { threadId: 'other' }].map(
      (fields) => store.responseState({ ...scope, ...fields }, 'item') ?? null,
    )
    const attempts = await Promise.allSettled([first, respond()])
    return [initial, others, attempts.map((a) => a.status), data.sent.length, state(), data.signals.length]
  })
  check('W18-753', result[0], ['submitting', 1])
  check('W18-754', result.slice(2, 4), [['fulfilled', 'rejected'], 1])
  check('W18-755', result[1], [null, null, null])
  check('W18-770', result.slice(4), ['confirmed', 1])
}

export async function delayed(p, actual) {
  const rows = Object.fromEntries(actual.map(([name, ...item]) => [name, item]))
  check('W18-767', rows.early, [null, null, '', 1])
  check(
    'W18-769',
    [rows.disconnect, rows.clear],
    [
      ['unknown', 'unknown', '', 1],
      ['unknown', null, '', 1],
    ],
  )
  const results = await p.evaluate(async () => {
    const run = async (result, change = {}) => {
      const { scope, store, data, draft, respond, state, versions } = window.make()
      const form = await draft()
      data.fail = 'late'
      await respond().catch(() => {})
      const before = state()
      versions.value.east.revision++
      store.resolveInteraction({ id: 'op', ...result }, { ...scope, ...change })
      await window.Vue.nextTick()
      return [before, state(), form.receiptNotice ?? '', data.signals.length, data.sent.length]
    }
    const decline = { state: 'rejected' }
    return {
      different: await run({ ...decline, id: 'other' }),
      retired: await run(decline, { epoch: 'e2' }),
      missing: await run(decline, { epoch: undefined }),
      elsewhere: await run(decline, { target: 'west' }),
      thread: await run(decline, { threadId: 'other' }),
      confirmed: await run({ state: 'confirmed' }),
      rejected: await run(decline),
      unknown: await run({ state: 'unknown' }),
      reviewed: await run({ state: 'unknown', reviewed: true }),
    }
  })
  const held = ['unknown', 'unknown', '', 0, 1]
  check(
    'W18-771',
    [results.different, results.retired, results.missing, results.elsewhere, results.thread],
    Array(5).fill(held),
  )
  check('W18-772', results.confirmed, ['unknown', 'confirmed', '', 1, 1])
  check('W18-773', results.rejected, ['unknown', null, '交互请求未执行，请重新核对。', 1, 1])
  check('W18-774', results.unknown, held)
  check('W18-775', results.reviewed, ['unknown', null, '已人工核对，原操作结果仍未知。', 1, 1])
}
export async function revised(found) {
  check(
    'W18-776',
    [found.before, found.after, found.sameDraft, found.hold],
    ['confirmed', null, true, 'awaiting_confirmation'],
  )
}
