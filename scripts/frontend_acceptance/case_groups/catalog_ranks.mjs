import { check } from './check.mjs'

export async function ranks(page) {
  const result = await page.evaluate(async () => {
    const { useScopedPreferences } = await import('/src/features/catalog/index.ts')
    const { sortRows } = await import('/src/domain/catalog.ts')
    const east = { target: 'east', epoch: 'A' },
      west = { target: 'west', epoch: 'B' }
    const row = (scope, threadId) => ({ ...scope, threadId })
    const a = row(east, 'same'),
      b = row(west, 'same')
    const ordinary = [b, a]
    const pinned = [row(west, 'pin'), row(east, 'pin')]
    const hidden = row(east, 'hidden')
    const results = {}
    for (const mode of ['saved', 'reply', 'failed', 'temporary']) {
      const orderWrites = [],
        markWrites = []
      let pending = mode === 'temporary'
      const gate = Promise.withResolvers()
      const view = (scope) => {
        const temporary = pending && scope.target === 'west'
        const manualRanks = scope.target === 'east' ? { same: 5, pin: 1, hidden: 11 } : { same: 15, pin: 2 }
        return {
          ...scope,
          scope: temporary ? null : scope.target + '-verified',
          writable: !temporary,
          temporary,
          revision: 7,
          data: { pins: ['pin'], seen: {}, manualOrder: [] },
          manualRanks: temporary ? {} : manualRanks,
        }
      }
      const port = {
        async readPreferences(scope) {
          return view(scope)
        },
        async writeSessionOrder(pin, positions) {
          orderWrites.push([pin, [...positions].map(([v, pos]) => [v.target, v.revision, { ...pos }])])
          await gate.promise
          if (mode === 'failed') throw new Error('Synthetic failure')
          return [...positions].map(([v, pos]) => ({
            ...v,
            manualRanks: { ...v.manualRanks, same: pos.same === 0 ? 5 : 15 },
            revision: v.revision + 1,
          }))
        },
        async writePreferences(v, data) {
          markWrites.push([v.target, v.revision, data.seen.same])
          return { ...v, revision: v.revision + 1, data }
        },
      }
      let store
      const app = Vue.createApp({
        setup() {
          store = useScopedPreferences(port, () => 'other')
          return () => null
        },
      })
      app.mount(document.createElement('div'))
      try {
        await store.pull(east)
        await store.pull(west)
        const ordering = () => [...ordinary, ...pinned, hidden].map(store.manualRank)
        if (mode === 'temporary') {
          const saves = [await store.reorder(ordinary), await store.reorder(pinned)]
          const during = ordering()
          pending = false
          await store.pull(west, 9)
          results.temporary = { during, after: ordering(), saves, orderWrites, markWrites }
          continue
        }
        if (mode === 'saved') {
          const rows = [
            ['late', 8],
            ['fresh', 12],
            ['same', 2],
            ['hidden', 5],
          ].map(([id, time]) => ({ ...row(east, id), label: 'east', thread: { id, lastInputAt: time } }))
          results.sorted = sortRows(
            rows,
            store.data,
            (r) => r.thread.lastInputAt,
            'manual',
            store.manualRank,
          ).map((r) => r.threadId)
        }
        const move = store.reorder(ordinary)
        let version = 'a'.repeat(24)
        const seen = () => store.markSeen(a, version, () => version)
        const marks = [seen(), seen()]
        const before = markWrites.length
        if (mode === 'reply') version = 'b'.repeat(24)
        gate.resolve()
        const saved = await move
        await Promise.all(marks)
        results[mode] = {
          saved,
          orderWrites,
          markWrites,
          before,
          after: ordering(),
          seen: store.data(a).seen.same ?? null,
          released: !store.pendingEdit(a) && !store.pendingEdit(b),
        }
      } finally {
        app.unmount()
      }
    }
    return results
  })
  const { temporary, saved, reply, failed } = result
  const positions = [
    [
      false,
      [
        ['west', 7, { same: 0 }],
        ['east', 7, { same: 1 }],
      ],
    ],
  ]
  check('W09-204', result.sorted, ['same', 'hidden', 'fresh', 'late'])
  check('W09-208', [saved.orderWrites, saved.after, saved.saved], [positions, [5, 15, 2, 1, 11], true])
  check(
    'W09-210',
    [temporary.during, temporary.saves, temporary.orderWrites],
    [[0, 1, 0, 1, 11], ['temporary', 'temporary'], []],
  )
  check(
    'W09-212',
    [temporary.after, temporary.orderWrites, temporary.markWrites],
    [[15, 5, 2, 1, 11], [], []],
  )
  check(
    'W09-222',
    [reply.before, reply.markWrites, reply.seen, reply.saved, reply.released],
    [0, [], null, true, true],
  )
  check(
    'W09-223',
    [failed.saved, failed.orderWrites, failed.markWrites, failed.seen, failed.released],
    [false, positions, [], null, true],
  )
  const version = 'a'.repeat(24)
  check(
    'W09-252',
    [saved.before, saved.markWrites, saved.seen, saved.released],
    [0, [['east', 8, version]], version, true],
  )
}
