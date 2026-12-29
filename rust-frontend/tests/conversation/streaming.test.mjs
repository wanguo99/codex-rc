import assert from 'node:assert/strict'
import test from 'node:test'
import { createRenderer, effectScope, nextTick, ref } from 'vue'
import {
  ApiError,
  openReader,
  page,
  scope,
  turn,
  useTranscriptSync,
  useTranscriptSubscription,
  createTranscriptSubscription,
} from './reader.mjs'

const writing = (text) => ({
  id: 'turn',
  status: 'inProgress',
  items: [{ id: 'reply', type: 'agentMessage', text }],
})
const partial = (text) => ({ turns: [writing(text)], nextCursor: null })
const currentText = (reader) => reader.transcript.value.turns.at(-1).items.at(-1).text
const patch = (delta) => ({
  scope,
  reset: false,
  turns: [{ ...writing(''), items: [{ id: 'reply', type: 'agentMessage', delta }] }],
})
const snapshot = (text) => ({
  scope,
  reset: true,
  resetReason: 'initial',
  turns: [writing(text)],
})

test('W12-083/085/244 · disconnecting while HTTP is in flight cannot replace an unfinished streamed reply', async (t) => {
  const { reader, calls, load } = openReader(t)
  const opening = load()
  calls[0].resolve(partial('draft'))
  await opening
  assert.equal(reader.acceptLive(snapshot('stream')), true)
  assert.equal(reader.acceptLive(patch(' tail')), true)
  const update = load('sync')
  reader.clearLive()
  calls[1].resolve(partial('stale divergence'))
  await update
  assert.equal(currentText(reader), 'stream tail')
  assert.equal(reader.liveReady.value, false)
  assert.equal(reader.acceptLive(patch(' without base')), false)
  assert.equal(currentText(reader), 'stream tail')
})

test('W12-085/086/244 · an empty reset does not make stale HTTP authoritative over prior live text', async (t) => {
  const { reader, calls, load } = openReader(t)
  const opening = load()
  reader.acceptLive(snapshot('wire'))
  calls[0].resolve(partial('wire'))
  await opening
  reader.clearLive()
  reader.acceptLive({ scope, reset: true, resetReason: 'reattach', turns: [] })
  const reread = load('sync')
  calls[1].resolve(partial('late snapshot'))
  await reread
  assert.equal(currentText(reader), 'wire')
  assert.equal(reader.acceptLive(snapshot('corrected live')), true)
  assert.equal(currentText(reader), 'corrected live')
  assert.equal(calls.length, 2)
})

test('W12-086/252 · leaving live mode does not prevent corrections for a subsequent HTTP-only selection', async (t) => {
  const { reader, calls, load } = openReader(t)
  const old = load()
  reader.acceptLive(snapshot('previous'))
  calls[0].resolve(partial('previous'))
  await old
  const other = { ...scope, target: 'west' }
  const opening = load('open', other)
  calls[1].resolve(partial('draft'))
  await opening
  reader.clearLive()
  const sync = load('sync', other)
  calls[2].resolve(partial('finished by HTTP'))
  await sync
  assert.equal(currentText(reader), 'finished by HTTP')
  assert.equal(reader.liveReady.value, false)
  assert.equal(reader.acceptLive(snapshot('cross-target')), true)
  assert.equal(currentText(reader), 'finished by HTTP')
})

test('W12-089/092/245 · an empty reattachment waits for text, bridges once and preserves newer deltas', async (t) => {
  const { reader, calls, ids, load, drain } = openReader(t)
  const opening = load()
  calls[0].resolve(page('a', 'previous'))
  await opening
  reader.clearLive()
  reader.acceptLive({ scope, reset: true, resetReason: 'reattach', turns: [] })
  await drain()
  assert.equal(calls.length, 1)
  reader.acceptLive({ ...snapshot('live'), reset: false })
  await drain()
  assert.equal(calls.length, 2)
  assert.equal(calls[1].query.singleAttempt, true)
  reader.acceptLive(patch(' update'))
  calls[1].resolve({ turns: [turn('a'), turn('b'), writing('live')], nextCursor: 'earlier' })
  await drain()
  assert.deepEqual(ids(), ['a', 'b', 'turn'])
  assert.equal(currentText(reader), 'live update')
  assert.equal(reader.transcript.value.nextCursor, 'previous')
  assert.equal(reader.gaps.value.size, 0)
  assert.equal(calls.length, 2)
})

test('W12-242/243 · same delivery ID after a scope switch cannot inherit the previous timer', async (t) => {
  const { reader, calls } = openReader(t)
  const waiting = new Map()
  const seen = []
  let next = 0
  t.mock.method(window, 'setTimeout', (callback, delay) => {
    waiting.set(++next, { callback, delay })
    return next
  })
  t.mock.method(globalThis, 'clearTimeout', (id) => waiting.delete(id))
  const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
  const current = ref(scope)
  const outgoing = ref([])
  let sync
  const app = renderer.createApp({
    setup() {
      sync = useTranscriptSync({
        scope: () => current.value,
        visibleOutgoing: outgoing,
        reader: { ...reader, load: async (row, kind) => seen.push([row.target, kind]) },
        streamIssue: ref(null),
        probing: ref(false),
        versions: ref(null),
      })
      return () => null
    },
  })
  app.mount({})
  try {
    outgoing.value = [{ id: 'shared', state: 'confirmed' }]
    await nextTick()
    const first = waiting.get(1)
    assert.equal(first.delay, 700)
    current.value = { ...scope, target: 'west' }
    outgoing.value = [{ id: 'shared', state: 'confirmed' }]
    await nextTick()
    assert.deepEqual([...waiting.keys()], [2])
    // Even a timer already removed from the browser queue must not drain a newer delivery.
    await first.callback()
    sync.poll()
    assert.deepEqual(seen, [])
    const second = waiting.get(2)
    waiting.delete(2)
    await second.callback()
    assert.deepEqual(seen, [['west', 'sync']])
    assert.equal(waiting.get(3).delay, 1800)
    assert.equal(calls.length, 0)
  } finally {
    app.unmount()
  }
  assert.equal(waiting.size, 0)
})

test('W12-085/086 · a disconnected guard applies only to streamed items, including corrections in the same turn', async (t) => {
  const { reader, calls, load } = openReader(t)
  const both = (wire, plain) => {
    const response = partial(wire)
    response.turns[0].items.push({ id: 'plain', type: 'agentMessage', text: plain })
    return response
  }
  const opening = load()
  calls[0].resolve(both('initial', 'waiting'))
  await opening
  reader.acceptLive(snapshot('streamed'))
  reader.clearLive()
  const sync = load('sync')
  calls[1].resolve(both('stale', 'corrected'))
  await sync
  assert.deepEqual(
    reader.transcript.value.turns[0].items.map((item) => item.text),
    ['streamed', 'corrected'],
  )
})

test('W12-072/085 · a disjoint late HTTP continuation cannot append a gap over an advancing live tail', async (t) => {
  const { reader, calls, load, ids } = openReader(t)
  const opening = load()
  calls[0].resolve(partial('head'))
  await opening
  reader.acceptLive(snapshot('live'))
  const reread = load('sync')
  reader.acceptLive(patch(' tail'))
  calls[1].resolve({ ...page('unrelated', 'previous'), prefetchOlder: true })
  await reread
  assert.equal(calls.length, 2)
  assert.deepEqual(ids(), ['turn'])
  assert.equal(currentText(reader), 'live tail')
  assert.equal(reader.gaps.value.size, 0)
})

test('W12-247/253 · during service update no page navigation dispatches, including a stale retry', async (t) => {
  const { reader, calls, load, updating, ids } = openReader(t)
  const opening = load()
  calls[0].resolve(page('head', 'previous'))
  await opening
  const older = load('older')
  calls[1].reject(new ApiError('temporary', 503))
  await older
  updating.value = true
  reader.retryHistory.value()
  reader.older()
  reader.jumpLatest()
  await load('gap')
  assert.equal(calls.length, 2)
  assert.deepEqual(ids(), ['head'])
  await load('open', { ...scope, epoch: 'new' })
  assert.equal(reader.selected.value.epoch, 'new')
  assert.equal(calls.length, 2)
  assert.equal(ids(), undefined)
  assert.equal(reader.retryHistory.value, undefined)
  assert.equal(reader.error.value, '')
})

test('W12-083/149 · repeated snapshots, deltas and prepends do not count as additional native messages', async (t) => {
  const { reader, calls, load } = openReader(t)
  const opening = load()
  calls[0].resolve({ ...partial('a'), nextCursor: 'past' })
  await opening
  reader.following.value = false
  reader.acceptLive(snapshot('a'))
  reader.acceptLive(patch('b'))
  reader.acceptLive(snapshot('ab'))
  assert.equal(reader.unseen.value, 0)
  const older = load('older')
  calls[1].resolve(page('past'))
  await older
  assert.equal(reader.unseen.value, 0)
  const response = (count) => ({
    turns: [writing('ab'), ...Array.from({ length: count }, (_, n) => turn(String(n)))],
    nextCursor: null,
  })
  for (const n of [99, 100]) {
    const sync = load('sync')
    calls.at(-1).resolve(response(n))
    await sync
    assert.equal(reader.unseen.value, n === 99 ? 99 : '99+')
  }
  reader.followReply()
  assert.equal(reader.unseen.value, 0)
})

// Keep the real wire decoder and subscription serials. Old and new accounts
// deliberately share the target, epoch, thread, turn and item identifiers.
for (const recovery of [false, true]) {
  for (const reopen of [false, true]) {
    test(
      'W08-032/W14-016/W22-040 · retire live binding before ' +
        (reopen ? 'same-tick reopen' : 'verified rebind') +
        (recovery ? ' with recovery' : ' on legacy frames'),
      async (t) => {
        const checked = ref(false)
        const { reader, archived, visible, binding, calls, load, drain, ids } = openReader(t, undefined, {
          canRebind: () => checked.value,
        })
        const effects = effectScope()
        t.after(() => effects.stop())
        const sent = [],
          modes = []
        const subscription = effects.run(() =>
          useTranscriptSubscription({
            selected: reader.selected,
            held: reader.held,
            archived,
            visible: () => visible.value,
            acceptLive: reader.acceptLive,
            clearLive: reader.clearLive,
            syncMode: (_, hint) => modes.push(hint.mode),
          }),
        )
        const wire = createTranscriptSubscription(
          (text) => sent.push(JSON.parse(text)),
          (event) => {
            if (event.kind === 'transcript') subscription.receive(event)
          },
        )
        wire.targetsChanged({ east: { epoch: scope.epoch } }, recovery)
        subscription.attach(wire.selectTranscript)
        function deliver(selection, seq, text, mode = 'plan') {
          wire.receive({
            type: 'transcript.live',
            schemaVersion: 2,
            subscription: selection.subscription,
            targetId: scope.target,
            epoch: scope.epoch,
            threadId: scope.threadId,
            reset: true,
            turns: [writing(text)],
            activity: {
              turnId: 'turn',
              items: [{ id: 'op', type: 'commandExecution', text }],
            },
            collaboration: { mode, revision: null },
            ...(recovery && {
              seq,
              streamId: selection.subscription.toString(16).padStart(32, '0'),
              resetReason: seq === 1 ? 'initial' : 'window',
            }),
          })
        }
        const opening = load()
        calls[0].resolve(partial('before'))
        await opening
        subscription.toggleExecution()
        await drain()
        const old = sent.at(-1)
        assert.deepEqual(old.scope, scope)
        assert.equal(old.activity, true)
        const initialCount = sent.length
        if (reopen) {
          deliver(old, 1, 'old')
          assert.equal(currentText(reader), 'old')
          assert.equal(subscription.liveActivity.value.items[0].text, 'old')
          assert.deepEqual(modes.splice(0), ['plan'])
        }
        reader.cancelPosition()
        reader.reset(true)
        assert.equal(sent.at(-1).scope, null, 'unsubscribe synchronously before any late frame')
        assert.equal(subscription.liveActivity.value, null)
        if (reopen) deliver(old, 2, 'during hold')
        assert.equal(subscription.liveActivity.value, null)
        assert.deepEqual(modes, [])
        binding.value = undefined
        if (!reopen) await drain()
        assert.equal(calls.length, 1)
        assert.equal(ids(), undefined)
        binding.value = { account: 'replacement', revision: 2 }
        checked.value = true
        const next = reopen ? load() : undefined
        await drain()
        assert.equal(calls.length, 2)
        calls[1].resolve(partial('after'))
        await next
        await drain()
        const active = sent.at(-1)
        assert.equal(sent.length, initialCount + 2)
        assert.deepEqual(active.scope, scope)
        assert.notEqual(active.subscription, old.subscription)
        assert.equal(active.activity, true)
        deliver(old, reopen ? 3 : 1, 'retired')
        assert.equal(currentText(reader), 'after')
        assert.equal(reader.liveReady.value, false)
        assert.equal(subscription.liveActivity.value, null)
        assert.deepEqual(modes, [])
        deliver(active, 1, 'fresh', 'default')
        assert.equal(currentText(reader), 'fresh')
        assert.equal(reader.liveReady.value, true)
        assert.equal(subscription.liveActivity.value.items[0].text, 'fresh')
        assert.deepEqual(modes, ['default'])
        assert.equal(calls.length, 2)
      },
    )
  }
}
