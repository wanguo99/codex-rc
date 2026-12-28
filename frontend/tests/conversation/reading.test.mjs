import assert from 'node:assert/strict'
import test from 'node:test'
import { ref } from 'vue'
import { ApiError, mark, openReader, page, scope, turn } from './reader.mjs'

test('W12-065/096 · returning to the same thread still invalidates its earlier reads and denials', async (t) => {
  const { reader, calls, reports, load, ids } = openReader(t)
  const first = load()
  const extra = Promise.withResolvers()
  const activity = reader.scopedRead(scope, new AbortController().signal, () => extra.promise)
  const second = load('open', { ...scope, epoch: 'two' })
  const again = load()
  assert.deepEqual(
    calls.map((request) => request.signal.aborted),
    [true, true, false],
  )
  calls[0].resolve(page('old'))
  calls[1].reject(new ApiError('denied', 403))
  extra.reject(new ApiError('retired', 403))
  await assert.rejects(activity, /retired/)
  await Promise.all([first, second])
  assert.equal(reader.busy.value, true)
  assert.equal(reader.historyRead.value, false)
  assert.equal(ids(), undefined)
  assert.deepEqual(reports, [])
  calls[2].resolve(page('verified'))
  await again
  assert.deepEqual(ids(), ['verified'])
  assert.deepEqual(reports, [['seen', scope]])
})

test('W12-070/071/110 · cancel during continuation drops queued navigation and keeps the first paint', async (t) => {
  const { reader, calls, ids, load, drain } = openReader(t)
  const opening = load()
  calls[0].resolve({ ...page('head', 'previous'), prefetchOlder: true })
  await drain()
  assert.deepEqual(ids(), ['head'])
  assert.deepEqual(
    calls.map(({ query }) => [query.cursor, query.singleAttempt]),
    [
      [undefined, false],
      ['previous', true],
    ],
  )
  await load('latest')
  await load('gap')
  reader.cancelRead()
  assert.equal(calls[1].signal.aborted, true)
  calls[1].resolve(page('late'))
  await opening
  await drain()
  assert.deepEqual(ids(), ['head'])
  assert.equal(reader.busy.value, false)
  assert.equal(calls.length, 2)
})

test('W12-076/082/212 · a late bookmark cannot fetch older history after following a new reply', async (t) => {
  const pending = Promise.withResolvers()
  const { reader, calls, ids, load, drain } = openReader(t, () => pending.promise)
  const opening = load()
  calls[0].resolve(page('head', 'old'))
  await drain()
  reader.followReply()
  pending.resolve(mark)
  await drain()
  calls[1]?.resolve(page('old'))
  await opening
  assert.equal(calls.length, 1)
  assert.deepEqual(ids(), ['head'])
  assert.equal(reader.following.value, true)
})

test('W12-076/082/212 · manual movement while restoring an older page does not discard the opening page', async (t) => {
  const { reader, calls, ids, load, drain } = openReader(t, async () => mark)
  const opening = load()
  calls[0].resolve(page('head', 'cursor'))
  await drain()
  assert.equal(calls.length, 2)
  reader.followReply()
  calls[1].resolve(page('old'))
  await opening
  assert.deepEqual(ids(), ['head'])
  assert.equal(reader.following.value, true)
})

test('W12-079 · a bookmark cannot legitimize a page that repeats its cursor', async (t) => {
  const { reader, calls, ids, load, drain } = openReader(t, async () => mark)
  const opening = load()
  calls[0].resolve(page('head', 'same'))
  await drain()
  calls[1].resolve(page('old', 'same'))
  await opening
  assert.deepEqual(ids(), ['head'])
  assert.equal(reader.error.value, '历史分页游标未推进。')
  assert.equal(reader.historyIssue.value, true)
  assert.equal(reader.retryHistory.value, undefined)
})

test('W12-083/098/109 · a transient history failure preserves live text and a manual recover does not replay', async (t) => {
  const { reader, calls, ids, load, drain } = openReader(t)
  const opening = load()
  reader.acceptLive({ scope, reset: true, turns: [turn('wire')] })
  calls[0].reject(new ApiError('synthetic busy', 503))
  await opening
  assert.deepEqual(ids(), ['wire'])
  assert.equal(reader.historyIssue.value, true)
  const recover = reader.retryHistory.value
  recover()
  assert.equal(calls[1].query.singleAttempt, true)
  calls[1].resolve(page('wire'))
  await drain()
  recover()
  assert.deepEqual(ids(), ['wire'])
  assert.equal(reader.historyIssue.value, false)
  assert.equal(reader.retryHistory.value, undefined)
  assert.equal(calls.length, 2)
})

test('W12-110 · unmount aborts one active request and prevents a late page from reviving it', async (t) => {
  const { reader, calls, ids, load, unmount } = openReader(t)
  const opening = load()
  await load('gap')
  unmount()
  assert.equal(calls[0].signal.aborted, true)
  calls[0].resolve(page('late'))
  await opening
  assert.equal(calls.length, 1)
  assert.equal(reader.selected.value, null)
  assert.equal(ids(), undefined)
})

test('W12-070/212/218 · a send before the first page also cancels the deferred bookmark', async (t) => {
  const visits = []
  const { reader, calls, ids, load, drain, settingsReady } = openReader(t, async () => {
    visits.push('bookmark')
    return mark
  })
  settingsReady.value = false
  const opening = load()
  reader.followReply()
  calls[0].resolve(page('head', 'old'))
  await opening
  assert.deepEqual(ids(), ['head'])
  settingsReady.value = true
  await drain()
  assert.deepEqual(visits, [])
  assert.equal(calls.length, 1)
})

test('W12-094/221 · moving before an outstanding bookmark read is denied never masks revocation', async (t) => {
  const { reader, calls, reports, load, drain, ids } = openReader(t, async () => mark)
  const opening = load()
  calls[0].resolve(page('head', 'cursor'))
  await drain()
  reader.followReply()
  calls[1].reject(new ApiError('revoked', 403))
  await opening
  assert.deepEqual(
    reports.filter(([kind]) => kind === 'forbidden'),
    [['forbidden', scope]],
  )
  assert.equal(ids(), undefined)
  assert.equal(reader.selected.value, null)
})

test('W18-712 · a denied scope cancels its bookmark and in-flight history, even if the port resolves late', async (t) => {
  const { reader, calls, reports, load, ids } = openReader(t)
  const opening = load()
  calls[0].resolve(page('prior'))
  await opening
  const reading = load('sync')
  assert.equal(calls.length, 2)
  const active = calls[1]
  for (const other of [
    { ...scope, epoch: 'other' },
    { ...scope, target: 'west' },
    { ...scope, threadId: 'next' },
  ]) {
    reader.revoke(other)
    assert.equal(active.signal.aborted, false)
    assert.deepEqual(ids(), ['prior'])
  }
  for (const [key, value] of Object.entries({
    KeyboardEvent: class extends Event {},
    requestAnimationFrame: () => 1,
  })) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { configurable: true, value })
    t.after(() => {
      if (previous) Object.defineProperty(globalThis, key, previous)
      else delete globalThis[key]
    })
  }
  const set = window.setTimeout
  let position
  window.setTimeout = (fn, delay) => {
    const timer = set(fn, delay)
    if (delay === 1000) position = timer
    return timer
  }
  const clear = globalThis.clearTimeout
  const cancelled = []
  t.mock.method(globalThis, 'clearTimeout', (timer) => {
    if (timer) cancelled.push(timer)
    clear(timer)
  })
  reader.chat.value = { clientWidth: 320, clientHeight: 600, scrollHeight: 1800, scrollTop: 1200 }
  reader.scroll()
  reader.intent()
  reader.chat.value.scrollTop = 400
  reader.scroll()
  assert.ok(position)
  reader.revoke(scope)
  assert.ok(cancelled.includes(position))
  assert.equal(active.signal.aborted, true)
  assert.equal(reader.selected.value, null)
  active.resolve(page('late'))
  await reading
  assert.equal(ids(), undefined)
  assert.equal(
    reports.some(([kind]) => kind === 'write'),
    false,
  )
})

// Account and cache permission are independent. The catalog still identifies
// a verified archived or unloaded row even though no warm snapshot is allowed.
for (const kind of ['archived', 'passive', 'late active', 'active', 'configuration']) {
  test(
    'W08-032/W12-096/218 · verify held ' + kind + ' selection before rereading without the old bookmark',
    async (t) => {
      const account = ref('owner')
      const checked = ref(false)
      let bookmarks = 0
      const x = openReader(
        t,
        async () => {
          return ++bookmarks === 1 ? undefined : mark
        },
        {
          account: () => account.value,
          canRebind: (row) =>
            checked.value &&
            row.target === scope.target &&
            row.epoch === scope.epoch &&
            row.threadId === scope.threadId,
        },
      )
      const { reader, archived, binding, calls, load, drain, ids, reports } = x
      archived.value = kind === 'archived'
      if (kind !== 'active' && kind !== 'configuration') binding.value = undefined
      const opening = load()
      calls[0].resolve(page('before'))
      await opening
      await drain()
      assert.deepEqual(ids(), ['before'])
      assert.equal(bookmarks, 1)
      const stale = load(archived.value ? 'latest' : 'sync')
      assert.equal(calls.length, 2)
      reader.cancelPosition()
      reader.reset(true)
      assert.equal(calls[1].signal.aborted, true)
      assert.deepEqual(reader.selected.value, scope)
      assert.equal(ids(), undefined)
      binding.value = undefined
      if (kind !== 'configuration') account.value = 'replacement'
      if (kind !== 'archived' && kind !== 'passive') binding.value = { account: account.value, revision: 2 }
      await drain()
      assert.equal(calls.length, 2, 'a cache binding alone cannot release the hold')
      checked.value = true
      await drain()
      assert.equal(
        calls.length,
        3,
        'the verified directory must restart history even without a cache binding',
      )
      assert.deepEqual(calls[2].ref, scope)
      assert.equal(calls[2].query.archived, archived.value)
      assert.equal(calls[2].query.cursor, undefined)
      calls[2].resolve(page('after', 'older'))
      await drain()
      calls[1].reject(new ApiError('obsolete', 403))
      await stale
      await drain()
      assert.deepEqual(ids(), ['after'])
      assert.deepEqual(reader.selected.value, scope)
      assert.equal(reader.busy.value, false)
      assert.equal(bookmarks, 1)
      assert.ok(reports.every(([type]) => type === 'seen'))
      assert.equal(calls.length, 3)
    },
  )
}

test('W08-032/W12-065 · a held row rejects stale live frames, polls, scoped reads and late authorization', async (t) => {
  const checked = ref(false)
  const { reader, calls, load, drain, ids } = openReader(t, undefined, { canRebind: () => checked.value })
  const opening = load()
  calls[0].resolve(page('old'))
  await opening
  reader.cancelPosition()
  reader.reset(true)
  reader.acceptLive({ scope, reset: true, turns: [turn('retired')] })
  assert.equal(ids(), undefined)
  assert.equal(reader.liveReady.value, false)
  const polling = load('sync')
  assert.equal(calls.length, 1)
  await polling
  let dispatched = false
  await assert.rejects(
    reader.scopedRead(scope, new AbortController().signal, async () => {
      dispatched = true
    }),
  )
  assert.equal(dispatched, false)
  const other = { ...scope, target: 'west' }
  const next = load('open', other)
  assert.equal(calls.length, 2)
  calls[1].resolve(page('peer'))
  await next
  checked.value = true
  await drain()
  assert.deepEqual(ids(), ['peer'])
  assert.deepEqual(reader.selected.value, other)
  assert.equal(calls.length, 2)
})
