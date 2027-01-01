import { check } from './check.mjs'

export async function inspect(page, r) {
  check('W21-114', [r.done, r.end, r.busyBefore], [['confirmed'], [], false])
  check('W21-116', [r.missing, r.pending.map((entry) => entry.id)], [['unknown'], ['record']])
  check('W21-117', [r.mismatch, r.pending.map((entry) => entry.action)], [['unknown'], ['rename']])
  check('W21-118', [r.denied, r.pending.length, r.busyBefore], ['synthetic', 1, false])
  check('W21-120', [r.stale.includes('身份已变化'), r.reads, r.pending.length], [true, 2, 1])

  const exact = await page.evaluate(async () => {
    window.owner.unmount()
    const calls = []
    window.register([window.view], {
      readLifecycleOperations: async (scope) => {
        calls.push([scope.target, scope.threadId])
        return []
      },
      readLifecycleOperation: async (scope, id) => {
        calls.push([scope.target, scope.threadId, id])
        return { ...window.view, state: 'rejected' }
      },
    })
    const [result] = await window.historyStore.inspect(window.subject, () => true)
    return [calls, result.state, window.getLocators(), window.historyStore.busy.value]
  })
  check('W21-115', exact, [
    [
      ['east', 'row'],
      ['east', 'row', 'record'],
    ],
    'rejected',
    [],
    false,
  ])
}

export function batch(r) {
  check(
    'W21-137',
    [r.initial, r.order],
    [Array.from({ length: 4 }, () => ['unknown', false]), ['first', 'second', 'third', 'fourth']],
  )
  check('W21-138', [r.during, r.kept], [1, r.order])
  check(
    'W21-141',
    [r.after[0], r.pending, r.visible.find((row) => row[0] === 'first')],
    [['pending', false], ['first'], ['first', 'submitting']],
  )
  check(
    'W21-142',
    [r.after[1], r.visible.some((row) => row[0] === 'second'), r.pending.includes('second')],
    [['skipped', false], false, false],
  )
  check(
    'W21-143',
    [r.after[2], r.end[2]],
    [
      ['unknown', true],
      ['rejected', false],
    ],
  )
  check('W21-144', [r.end[0], r.end[3], r.remaining], [['confirmed', false], ['rejected', false], []])
  check('W21-145', [r.changes, r.refreshed, r.total], [0, 1, 1])
}
export function known(r) {
  check('W21-123', [r.created, r.pending], [true, ['batch-item']])
  check('W21-124', [r.member, r.state, r.end], [true, 'confirmed', []])
  check('W21-125', [r.unknown, r.pending.includes('foreign')], [false, false])
  check('W21-126', [r.changed, r.pending.includes('batch-item')], [false, true])
}
export async function aborted(page, r) {
  check('W21-119', [r.second, r.busy], [[], false])
  check('W21-121', [r.msg.includes('身份已变化'), r.changes], [true, 0])
  check('W21-122', [r.aborted, r.busy, r.changes], [true, false, 0])
  check('W21-140', [r.state, r.changes], ['unknown', 0])

  // The original case invalidated login. Now retain login while revoking the
  // exact target at the await boundary, before the response can be published.
  const revoked = await page.evaluate(async () => {
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    let canRead = true,
      reads = 0,
      refreshes = 0,
      store
    const adapter = {
      readLifecycleBatch: async () => {
        reads++
        canRead = false
        return [{ ...window.view, action: 'archive', state: 'confirmed' }]
      },
    }
    const app = Vue.createApp({
      setup() {
        store = useLifecycle(
          adapter,
          window.identity,
          () => false,
          () => true,
          () => canRead,
          () => refreshes++,
          (target) => ({ target, epoch: 'a' }),
        )
        return () => null
      },
    })
    app.mount(document.createElement('div'))
    try {
      const [[key, receipt]] = store.batches.value
      if (store.batches.value.size !== 1 || receipt.batch.batchId !== 'b') throw Error('Wrong batch')
      await store.checkBatch(key)
      return [
        reads,
        receipt.checking,
        receipt.results[0].state,
        store.pendingOperations.value.length,
        refreshes,
      ]
    } finally {
      app.unmount()
    }
  })
  check('W21-139', revoked, [1, false, 'unknown', 1, 0])
}
export function shape(r) {
  check('W21-128', r.accepted.slice(0, 2), [true, false])
  check('W21-129', r.accepted.slice(5, 7), [true, false])
  check('W21-130', [r.accepted[8], r.states.at(-1)], [false, 'unknown'])
  check('W21-135', r.permissions[4], 'manage')
  check('W21-136', r.permissions[5], 'manage')
}
