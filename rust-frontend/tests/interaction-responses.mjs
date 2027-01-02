// The command stub here owns no transport. Browser cases exercise fresh reads and actual v2 payloads.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRenderer, effectScope, nextTick, ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useInteractionDetails } = await vite.ssrLoadModule('/src/application/interactions/index.ts')
const { requireCurrentInteraction, useCommands } = await vite.ssrLoadModule(
  '/src/application/commands/index.ts',
)
const { InteractionChanged, reuseInteractionSnapshot } = await vite.ssrLoadModule(
  '/src/domain/interactionWindows.ts',
)
const { useDockDelivery } = await vite.ssrLoadModule('/src/features/interactions/useDockDelivery.ts')
const { interactionKey, sessionRefKey } = await vite.ssrLoadModule('/src/domain/scope.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { bindSessionDevice, bindMutationReadiness } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { ApiError, InteractionDenied } = await vite.ssrLoadModule('/src/shared/requestFailure.ts')
const east = { target: 'east', epoch: 'one', threadId: 'shared' }
const west = { ...east, target: 'west' }
const id = 'a'.repeat(32)
const key = 'one'
const answer = { answers: { q: ['保留'] } }
const question = () => ({
  key,
  method: 'agentMessage/asyncQuestion',
  title: '提问',
  reason: '说明',
  blocking: false,
  submitted: false,
  options: [],
  questions: [{ id: 'q', header: '甲', question: '原题', isOther: true, options: [{ label: '可选' }] }],
  contextVersion: 'a'.repeat(64),
  dismissVersion: 'b'.repeat(64),
})
function setup(t) {
  const effects = effectScope()
  const pending = ref([])
  const sent = []
  const refreshed = []
  const settled = []
  const fixture = { denied: [], request: question(), ready: true, result: 'confirmed', id }
  const details = effects.run(() =>
    useInteractionDetails(
      {
        pending,
        forgetForbidden: (scope) => fixture.denied.push(scope),
        readInteractions: async () => ({
          pending: [fixture.request],
          attached: true,
          permitted: true,
          messagePermitted: true,
          operations: [],
          needsAttention: true,
          pendingUncertain: !!fixture.uncertain,
        }),
        commands: {
          inspectInteractions: async () => false,
          respond: async (scope, request, value, current, unknown) => {
            if (!current()) throw Error('stale')
            sent.push({ scope, key: request.key, value })
            if (fixture.handler) return fixture.handler(current, unknown)
            if (fixture.result === 'early') throw Error('not sent')
            if (fixture.result === 'unknown') {
              unknown(fixture.id)
              throw Error('unknown')
            }
            return { id: fixture.id, state: fixture.result }
          },
        },
      },
      {
        interactionStatus: () => (fixture.ready ? 'ready' : 'waiting'),
        detailRevision: () => 'rev',
        refreshChangedPending: (scope) => refreshed.push(scope),
        queuePendingRefresh: (scope) => settled.push(scope),
      },
    ),
  )
  t.after(() => {
    details.invalidate()
    effects.stop()
  })
  const read = (scope = east) => details.readInteraction(scope, new AbortController().signal, () => true)
  const draft = async (scope = east) => (await read(scope)).drafts.get(key)
  const state = (scope = east) => details.responseState(scope, key)
  const send = (scope = east, value = answer) =>
    details.respondInteraction(scope, fixture.request, value, () => true)
  const resolve = (state, scope = east, extra = {}) =>
    details.resolveInteraction({ id, state, ...extra }, scope)
  const revise = (fields = {}) => {
    fixture.request = { ...structuredClone(fixture.request), ...fields }
  }
  return { fixture, details, pending, sent, settled, refreshed, read, draft, state, send, resolve, revise }
}

test('W18-620/753–755 submitted lock precedes dispatch, excludes repeats and never aliases another device', async (t) => {
  const h = setup(t)
  await h.draft()
  await h.draft(west)
  const gate = Promise.withResolvers()
  h.fixture.handler = () => gate.promise
  const waiting = h.send()
  assert.equal(h.state(), 'submitting')
  assert.equal(h.state(west), undefined)
  await assert.rejects(h.send(), /核对/)
  assert.equal(h.sent.length, 1)
  gate.resolve({ id, state: 'awaiting_confirmation' })
  await waiting
  assert.equal(h.state(), 'awaiting_confirmation')
  await assert.rejects(h.send(), /核对/)
  assert.equal(h.sent.length, 1)
  assert.deepEqual(h.refreshed, [east])
})
test('W18-757/767 release only an undispatched refusal and prevent sending while the scope is waiting', async (t) => {
  const h = setup(t)
  await h.draft()
  h.fixture.ready = false
  await assert.rejects(h.send(), /核对/)
  assert.deepEqual(h.sent, [])
  assert.equal(h.state(), undefined)
  h.fixture.ready = true
  h.fixture.result = 'early'
  await assert.rejects(h.send(), /not sent/)
  assert.equal(h.state(), undefined)
  assert.deepEqual(h.refreshed, [])
})
for (const [label, scope] of [
  ['target', west],
  ['epoch', { ...east, epoch: 'two' }],
  ['thread', { ...east, threadId: 'another' }],
  ['absent epoch', { target: east.target, threadId: east.threadId }],
]) {
  test('W18-755/771 refuse a matching operation on another ' + label, async (t) => {
    const h = setup(t)
    const draft = await h.draft()
    h.fixture.result = 'unknown'
    await assert.rejects(h.send(), /unknown/)
    h.resolve('rejected', scope)
    assert.equal(h.state(), 'unknown')
    assert.equal(draft.receiptNotice, undefined)
    assert.deepEqual(h.settled, [])
  })
}
test('W18-769–772/774 ignore wrong and unsettled receipts, settle by canonical operation ID exactly once', async (t) => {
  const h = setup(t)
  const draft = await h.draft()
  h.fixture.result = 'unknown'
  await assert.rejects(h.send(), /unknown/)
  assert.equal(h.state(), 'unknown')
  h.resolve('confirmed', east, { id: 'b'.repeat(32) })
  assert.equal(h.state(), 'unknown')
  h.resolve('unknown')
  h.resolve('awaiting_confirmation')
  assert.deepEqual(h.settled, [])
  assert.equal(h.state(), 'unknown')
  await assert.rejects(h.send(), /核对/)
  assert.equal(h.sent.length, 1)
  h.resolve('confirmed', east, { id: 'AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA' })
  assert.equal(h.state(), 'confirmed')
  h.resolve('rejected')
  h.resolve('confirmed')
  assert.equal(h.state(), 'confirmed')
  assert.equal(draft.receiptNotice, undefined)
  assert.deepEqual(h.settled, [east])
})
for (const [outcome, reviewed, notice] of [
  ['rejected', false, '交互请求未执行，请重新核对。'],
  ['unknown', true, '已人工核对，原操作结果仍未知。'],
]) {
  test(
    'W18-773/775 terminal ' + outcome + ' releases one lock and writes a single notice to the original draft',
    async (t) => {
      const h = setup(t)
      h.fixture.result = 'unknown'
      const d = await h.draft()
      await assert.rejects(h.send(), /unknown/)
      h.resolve(outcome, east, { reviewed })
      assert.equal(h.state(), undefined)
      assert.equal(d.receiptNotice, notice)
      delete d.receiptNotice
      h.resolve(outcome, east, { reviewed })
      assert.equal(d.receiptNotice, undefined)
      assert.deepEqual(h.settled, [east])
      assert.equal(h.sent.length, 1)
    },
  )
}
test('W18-743/769/774 version replacement alone cannot retire an unresolved write or taint its successor', async (t) => {
  const h = setup(t)
  await h.draft()
  h.fixture.result = 'unknown'
  await assert.rejects(h.send(), /unknown/)
  h.revise({ contextVersion: 'd'.repeat(64) })
  const newer = await h.draft()
  assert.equal(h.state(), 'unknown')
  await assert.rejects(h.send(), /核对/)
  assert.equal(h.sent.length, 1)
  h.resolve('rejected')
  assert.equal(h.state(), undefined)
  assert.equal(newer.receiptNotice, undefined)
  assert.deepEqual(h.settled, [east])
})
test('W18-743/770 complete removal retires the old operation, late replies cannot overwrite the newer lock', async (t) => {
  const h = setup(t)
  await h.draft()
  const gate = Promise.withResolvers()
  let stillCurrent
  h.fixture.handler = (current) => {
    stillCurrent = current
    return gate.promise
  }
  const old = h.send()
  h.pending.value = [{ ...east, complete: false, items: [] }]
  await nextTick()
  assert.equal(h.state(), 'submitting')
  h.pending.value = [{ ...east, complete: true, items: [] }]
  await nextTick()
  assert.equal(h.state(), undefined)
  h.fixture.handler = undefined
  h.fixture.result = 'unknown'
  h.fixture.id = 'c'.repeat(32)
  await h.draft()
  await assert.rejects(h.send(), /unknown/)
  assert.equal(stillCurrent(), false)
  gate.resolve({ id, state: 'confirmed' })
  await old
  assert.equal(h.state(), 'unknown')
  assert.deepEqual(h.refreshed, [])
  h.resolve('confirmed')
  assert.equal(h.state(), 'unknown')
})
test('W18-733/735/776 preserve answer-only drafts while a signed dismissal changes independently', async (t) => {
  const h = setup(t)
  const draft = await h.draft()
  draft.values.q = '自行输入'
  await h.send(east, { dismiss: true })
  assert.equal(h.state(), 'confirmed')
  h.revise({ dismissVersion: 'c'.repeat(64) })
  const newer = await h.draft()
  assert.equal(newer, draft)
  assert.equal(newer.values.q, '自行输入')
  assert.equal(h.state(), undefined)
  h.revise({ contextVersion: null })
  const unavailable = await h.draft()
  h.revise({ dismissVersion: 'd'.repeat(64) })
  assert.notEqual(await h.draft(), unavailable)
})
test('W18-630/776 an earlier delayed dismissal cannot hide the same short key with a new signature', async (t) => {
  const h = setup(t)
  await h.draft()
  h.fixture.result = 'awaiting_confirmation'
  await h.send(east, { dismiss: true })
  h.revise({ dismissVersion: 'c'.repeat(64) })
  await h.draft()
  assert.equal(h.state(), 'awaiting_confirmation')
  h.resolve('confirmed')
  assert.equal(h.state(), undefined)
  assert.deepEqual(h.settled, [east])
})
test('W18-734/737 discard old selections for a changed question even if a backend reused its version', async (t) => {
  const h = setup(t)
  const first = await h.draft()
  first.values.q = '可选'
  first.candidates.q = '可选'
  first.confirmed = new Set(['q'])
  h.revise({ questions: [{ id: 'q', question: '改题', options: [{ label: '可选' }] }] })
  const revised = await h.draft()
  assert.notEqual(revised, first)
  assert.equal(revised.values.q, undefined)
  assert.equal(revised.candidates.q, undefined)
  assert.equal(revised.confirmed, undefined)
  assert.equal(revised.reusable, undefined)
  assert.equal(revised.changed, true)
})
test('W18-649 a new draft instance must not be masked by an identical rendered payload', async (t) => {
  const h = setup(t)
  const old = await h.read()
  h.details.clearDrafts()
  const next = await h.read()
  const view = reuseInteractionSnapshot(old, next)
  assert.notEqual(view.drafts.get(key), old.drafts.get(key))
  assert.equal(view.drafts.get(key), next.drafts.get(key))
  assert.equal(reuseInteractionSnapshot(view, await h.read()), view)
})

test('W18-723/755/771 the same operation ID on two targets only settles the named subject', async (t) => {
  const h = setup(t)
  const a = await h.draft()
  const b = await h.draft(west)
  h.fixture.result = 'unknown'
  await assert.rejects(h.send(), /unknown/)
  await assert.rejects(h.send(west), /unknown/)
  h.details.resolveInteraction({ id, state: 'confirmed' })
  assert.equal(h.state(), 'unknown')
  assert.equal(h.state(west), 'unknown')
  assert.deepEqual(h.settled, [])
  h.resolve('confirmed', west)
  assert.equal(h.state(), 'unknown')
  assert.equal(h.state(west), 'confirmed')
  assert.deepEqual(h.settled, [west])
  h.resolve('rejected', east)
  assert.equal(h.state(), undefined)
  assert.equal(h.state(west), 'confirmed')
  assert.equal(a.receiptNotice, '交互请求未执行，请重新核对。')
  assert.equal(b.receiptNotice, undefined)
  assert.deepEqual(h.settled, [west, east])
})
test('W18-729/744/771 an old target epoch cannot settle a replacement, even with the same operation ID', async (t) => {
  const h = setup(t)
  h.fixture.result = 'unknown'
  await h.draft()
  await assert.rejects(h.send(), /unknown/)
  h.details.invalidate(east.target)
  assert.equal(h.state(), undefined)
  const newer = { ...east, epoch: 'new' }
  const d = await h.draft(newer)
  await assert.rejects(h.send(newer), /unknown/)
  h.resolve('rejected', east)
  assert.equal(h.state(newer), 'unknown')
  assert.equal(d.receiptNotice, undefined)
  assert.deepEqual(h.settled, [])
  h.resolve('confirmed', newer)
  assert.equal(h.state(newer), 'confirmed')
  assert.deepEqual(h.settled, [newer])
})
test('W18-734/736–741 re-enter free text explicitly, without previous choices, secrets or changed fields', async (t) => {
  const h = setup(t)
  for (const [mode, expected] of [
    ['plain', '自行输入'],
    ['secret', undefined],
    ['choice', undefined],
    ['fixed', undefined],
    ['definition', undefined],
    ['invalid', undefined],
    ['method', undefined],
  ]) {
    h.details.clearDrafts()
    h.fixture.request = question()
    const q = h.fixture.request.questions[0]
    if (mode === 'secret') q.isSecret = true
    if (mode === 'fixed') q.isOther = false
    const prior = await h.draft()
    prior.values.q = mode === 'choice' ? '可选' : '自行输入'
    prior.candidates.q = '可选'
    prior.confirmed = new Set(['q'])
    prior.choice = 'accept'
    h.revise({ contextVersion: 'f'.repeat(64) })
    if (mode === 'definition') h.fixture.request.questions[0].header = '新版'
    if (mode === 'invalid') h.fixture.request.contextIncomplete = true
    if (mode === 'method') h.fixture.request.method = 'item/tool/requestUserInput'
    const draft = await h.draft()
    assert.notEqual(draft, prior, mode)
    assert.equal(draft.values.q, undefined, mode)
    assert.equal(draft.candidates.q, undefined, mode)
    assert.equal(draft.confirmed, undefined, mode)
    assert.equal(draft.choice, undefined, mode)
    assert.equal(draft.reusable?.q, expected, mode)
  }
})
test('W18-742/743/745/750 incomplete detail and incomplete index never confirm the absence of a draft', async (t) => {
  const h = setup(t)
  const first = await h.draft()
  first.values.q = '临时输入'
  assert.equal(h.details.hasAnswerDraft(), true)
  h.fixture.uncertain = true
  const incomplete = await h.read()
  assert.equal(incomplete.complete, false)
  assert.equal(incomplete.blocked, true)
  assert.equal(incomplete.drafts, undefined)
  h.pending.value = [{ ...east, complete: false, items: [] }]
  await nextTick()
  h.fixture.uncertain = false
  assert.equal(await h.draft(), first)
  assert.equal(first.values.q, '临时输入')
  h.pending.value = [{ ...east, complete: true, items: [] }]
  await nextTick()
  assert.equal(h.details.hasAnswerDraft(), false)
  assert.notEqual(await h.draft(), first)
})
test('W18-626/627/756/759–763 late changes, mixed actions and stale approval options cannot be applied', () => {
  const original = question()
  const fresh = { ...original }
  const verify = (value, pending = [fresh], messages = true, ready = true) =>
    requireCurrentInteraction(original, value, pending, messages, ready)
  assert.equal(verify(answer), original.contextVersion)
  assert.equal(verify({ dismiss: true }), original.dismissVersion)
  assert.throws(() => verify(answer, []), /处理|变化/)
  assert.throws(() => verify(answer, [{ ...fresh, submitted: true }]), /处理|变化/)
  assert.throws(() => verify(answer, [{ ...fresh, contextVersion: 'd'.repeat(64) }]), InteractionChanged)
  assert.throws(
    () => verify(answer, [{ ...fresh, questions: [{ id: 'q', question: '改变题意' }] }]),
    /处理|变化/,
  )
  assert.throws(() => verify(answer, [{ ...fresh, responseDisabled: true }]), /处理|变化/)
  assert.throws(() => verify(answer, [fresh], false), /处理|变化/)
  assert.throws(() => verify(answer, [fresh], true, false), /处理|变化/)
  assert.equal(verify(answer, [{ ...fresh, dismissVersion: 'c'.repeat(64) }]), original.contextVersion)
  assert.equal(
    verify({ dismiss: true }, [{ ...fresh, contextVersion: 'c'.repeat(64) }]),
    original.dismissVersion,
  )
  assert.throws(
    () => verify({ dismiss: true }, [{ ...fresh, dismissVersion: 'd'.repeat(64) }]),
    InteractionChanged,
  )
  assert.throws(
    () => verify({ dismiss: true }, [{ ...fresh, questions: [{ id: 'q', question: '改变题意' }] }]),
    InteractionChanged,
  )
  assert.throws(() => verify({ ...answer, dismiss: true }), InteractionChanged)
  assert.throws(() => verify({ choice: 'accept', dismiss: true }), InteractionChanged)
  assert.throws(() => verify({ ...answer, choice: 'accept' }), /处理|变化/)
  assert.throws(() => verify({}), /处理|变化/)
  const approval = {
    ...original,
    method: 'item/commandExecution/requestApproval',
    questions: undefined,
    options: ['accept', 'decline'],
  }
  const decide = (choice, fresh) => requireCurrentInteraction(approval, { choice }, [fresh], true, true)
  assert.equal(decide('accept', approval), approval.contextVersion)
  assert.throws(() => decide('accept', { ...approval, options: ['decline'] }), /处理|变化/)
  assert.throws(() => decide('cancel', approval), /处理|变化/)
  assert.throws(() => decide('accept', { ...approval, contextIncomplete: true }), /处理|变化/)
})

test('W18-851/853/854 a version alone cannot authorize a refusal of a missing file or a truncated approval', () => {
  const command = {
    key: 'approve',
    method: 'item/commandExecution/requestApproval',
    contextVersion: 'a'.repeat(64),
    contextIncomplete: true,
    contextIssue: 'missing',
    submitted: false,
    options: ['accept', 'decline', 'cancel'],
  }
  const file = { ...command, method: 'item/fileChange/requestApproval' }
  const submit = (request, choice) => requireCurrentInteraction(request, { choice }, [request], true, true)
  for (const refusal of ['decline', 'cancel']) {
    assert.equal(submit(command, refusal), command.contextVersion)
    assert.equal(
      submit({ ...file, contextIncomplete: false, contextIssue: undefined }, refusal),
      file.contextVersion,
    )
  }
  assert.throws(() => submit(command, 'accept'), /处理|变化/)
  for (const unavailable of [
    file,
    { ...file, contextIssue: undefined },
    { ...file, contextIncomplete: false },
    { ...file, contextIssue: 'oversize' },
    { ...command, contextIssue: 'oversize' },
  ]) {
    for (const choice of command.options) assert.throws(() => submit(unavailable, choice), /处理|变化/)
  }
})

function setupDock(t) {
  const effects = effectScope()
  const finished = Promise.withResolvers()
  const busy = ref(false)
  const muted = ref(false)
  const sent = []
  const removed = []
  const hidden = new Set()
  const first = question()
  const second = { ...question(), key: 'two' }
  const approval = { key: 'third', blocking: true }
  const group = {
    source: { scope: east, keys: [first.key, second.key, approval.key] },
    lastStatus: 'ready',
    mustVerify: false,
    snapshot: { permitted: true, blocked: false, messagePermitted: true, pending: [first, second, approval] },
    drafts: new Map(),
    notices: new Map(),
    windowErrors: new Map(),
  }
  const groups = new Map([[sessionRefKey(east), group]])
  const owner = { item: first, replyState: undefined, resolved: 0 }
  const delivery = effects.run(() =>
    useDockDelivery(
      {
        get busy() {
          return busy.value
        },
        status: () => group.lastStatus,
        responseState: () => owner.replyState,
        canNotify: () => !muted.value,
        previewQueued: (scope, item) => () => removed.push([scope, item.key]),
        respond: async (scope, item, value, current) => {
          if (!current()) throw Error('stale')
          sent.push({ scope, key: item.key, value })
          return owner.reply ?? { id, state: 'confirmed' }
        },
      },
      {
        groups,
        hidden,
        reads: new Map(),
        front: () => ({ group, request: owner.item }),
        activeRequests: () => false,
        restoreFocus: () => {},
        hide: (id) => hidden.add(id),
        pump: finished.resolve,
        resolved: () => owner.resolved++,
      },
    ),
  )
  t.after(() => effects.stop())
  const send = (item = first, value = answer) => delivery.answer(group, item.key, value)
  return {
    finished: finished.promise,
    group,
    groups,
    first,
    second,
    owner,
    delivery,
    busy,
    muted,
    send,
    sent,
    hidden,
    removed,
  }
}

test('W18-619/622–625 do not respond from background, stale, submitted or unauthorized cards', (t) => {
  const h = setupDock(t)
  h.send(h.second)
  assert.deepEqual(h.sent, [])
  h.group.mustVerify = true
  h.send()
  assert.deepEqual(h.sent, [])
  h.group.mustVerify = false
  for (const [prop, value] of [
    ['permitted', false],
    ['messagePermitted', false],
    ['blocked', true],
  ]) {
    h.group.snapshot[prop] = value
    h.send()
    assert.deepEqual(h.sent, [], prop)
    h.group.snapshot[prop] = !value
  }
  h.owner.replyState = 'unknown'
  h.send()
  assert.deepEqual(h.sent, [])
  h.owner.replyState = undefined
  h.first.submitted = true
  h.send()
  assert.deepEqual(h.sent, [])
  assert.equal(h.delivery.deferredCount(), 0)
})
test('W18-620/621/628 duplicate and concurrent submits stop until the original reply is accepted', async (t) => {
  const h = setupDock(t)
  const gate = Promise.withResolvers()
  h.owner.reply = gate.promise
  h.send()
  h.send()
  h.owner.item = h.second
  h.send(h.second)
  assert.equal(h.delivery.isDelivering(interactionKey(east, key)), true)
  assert.equal(h.sent.length, 1)
  assert.equal(h.sent[0].key, key)
  assert.equal(h.owner.resolved, 0)
  gate.resolve({ id, state: 'confirmed' })
  await h.finished
  assert.equal(h.delivery.isDelivering(interactionKey(east, key)), false)
  assert.equal(h.owner.resolved, 1)
  assert.equal(h.hidden.has(interactionKey(east, key)), true)
})
test('W18-629 an awaiting answer hides only the matching card without claiming resolution', async (t) => {
  const h = setupDock(t)
  h.owner.reply = { id, state: 'awaiting_confirmation' }
  h.send()
  await h.finished
  assert.equal(h.owner.resolved, 0)
  assert.equal(h.hidden.has(interactionKey(east, key)), true)
  assert.equal(h.hidden.has(interactionKey(east, h.second.key)), false)
  assert.equal(h.sent.length, 1)
})
test('W18-507/508/512–516 retain queues while muted and release only an unchanged, unblocked answer once', async (t) => {
  const h = setupDock(t)
  h.first.responseDisabled = true
  h.second.responseDisabled = true
  h.send()
  h.owner.item = h.second
  h.send(h.second, { answers: { q: ['另一题'] } })
  assert.equal(h.delivery.visibleDeferred.value.length, 2)
  h.muted.value = true
  assert.equal(h.delivery.visibleDeferred.value.length, 0)
  assert.equal(h.delivery.deferredCount(), 2)
  h.busy.value = true
  await nextTick()
  h.group.snapshot.pending = [
    h.first,
    { ...h.second, responseDisabled: false, dismissVersion: 'f'.repeat(64) },
  ]
  h.delivery.sendDeferredAnswer()
  assert.deepEqual(h.sent, [])
  h.busy.value = false
  await nextTick()
  assert.deepEqual(h.sent, [{ scope: east, key: h.second.key, value: { answers: { q: ['另一题'] } } }])
  assert.equal(h.delivery.isDelivering(interactionKey(east, h.first.key)), true)
  assert.deepEqual(h.removed, [[east, h.second.key]])
  h.muted.value = false
  assert.equal(h.delivery.visibleDeferred.value.length, 1)
  h.delivery.sendDeferredAnswer()
  assert.equal(h.sent.length, 1)
})
test('W18-518/519 withdrawing a queued answer on a same-key context or payload change does not write', (t) => {
  for (const update of [{ contextVersion: '0'.repeat(64) }, { title: '内容更新' }]) {
    const h = setupDock(t)
    h.first.responseDisabled = true
    h.send()
    h.group.snapshot.pending = [{ ...h.first, ...update, responseDisabled: false }]
    h.delivery.sendDeferredAnswer()
    assert.equal(h.delivery.deferredCount(), 0)
    assert.deepEqual(h.removed, [[east, key]])
    assert.equal(h.group.notices.get(key), '排队答案未发送，请按最新内容作答。')
    assert.deepEqual(h.sent, [])
  }
})
test('W18-521/523–525 cancelling a group or resetting all queued answers retires each preview once', (t) => {
  for (const mode of ['offline', 'revoked', 'clear']) {
    const h = setupDock(t)
    h.first.responseDisabled = true
    h.send()
    if (mode === 'clear') h.delivery.clearDeferred()
    else h.delivery.cancelGroupAnswers(h.group, mode === 'offline' ? '请重新确认' : undefined)
    h.delivery.clearDeferred()
    assert.equal(h.delivery.deferredCount(), 0, mode)
    assert.equal(h.group.windowErrors.get(key), mode === 'offline' ? '请重新确认' : undefined)
    assert.deepEqual(h.removed, [[east, key]], mode)
    assert.deepEqual(h.sent, [], mode)
  }
})
test('W18-630/657 a removed group cannot emit a late resolution into its replacement', async (t) => {
  const h = setupDock(t)
  const gate = Promise.withResolvers()
  h.owner.reply = gate.promise
  h.send()
  h.groups.set(sessionRefKey(east), { ...h.group })
  gate.resolve({ id, state: 'confirmed' })
  await h.finished
  assert.equal(h.owner.resolved, 0)
  assert.equal(h.hidden.size, 0)
  assert.equal(h.sent.length, 1)
})

// The v2 adapter creates the actual write body. Only the current read and the transport are synthetic.
function commandFixture(t, count) {
  const waiting = Array.from({ length: count }, (_, n) => ({
    ...west,
    id: (n + 1).toString(16).padStart(32, '0'),
  }))
  for (const [name, value] of Object.entries({
    window: { setTimeout, clearTimeout },
    sessionStorage: { getItem: () => JSON.stringify(waiting), setItem() {} },
  })) {
    const prior = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { configurable: true, value })
    t.after(() => {
      if (prior) Object.defineProperty(globalThis, name, prior)
      else delete globalThis[name]
    })
  }
  bindSessionDevice('local-fixture')
  bindMutationReadiness(() => true)
  t.after(() => bindMutationReadiness(null))
  t.after(() => bindSessionDevice(null))
  const reads = [],
    writes = [],
    updates = []
  let commands, item
  const adapter = new ApiV2Adapter()
  t.mock.method(adapter, 'readInteractions', async (scope) => {
    reads.push(scope)
    return {
      permitted: true,
      attached: true,
      messagePermitted: true,
      pendingUncertain: false,
      pending: [item],
      operations: [],
    }
  })
  t.mock.method(globalThis, 'fetch', async (path, { method, body }) => {
    const data = JSON.parse(body)
    writes.push({ path, method, data })
    return Response.json({
      targetId: east.target,
      threadId: east.threadId,
      action: 'interaction',
      operationId: data.operationId,
      state: 'confirmed',
      reviewed: false,
    })
  })
  const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
  const app = renderer.createApp({
    setup() {
      commands = useCommands(
        adapter,
        { principalId: 'fixture', workspaceId: 'test', deviceId: 'device', generation: 1 },
        ref(null),
        ref(false),
        () => true,
        () => true,
        () => {},
        (record, subject) => updates.push([record, subject]),
      )
      return () => null
    },
  })
  app.mount({})
  t.after(() => app.unmount())
  const send = (request, value) => {
    item = request
    return commands.respond(
      east,
      request,
      value,
      () => true,
      () => assert.fail('unexpected unknown receipt'),
    )
  }
  return { commands, reads, writes, updates, send }
}
test('W18-758 a full operation journal rejects a new response before verification or dispatch', async (t) => {
  const h = commandFixture(t, 100)
  assert.equal(h.commands.pendingOperations.value.length, 100)
  await assert.rejects(h.send(question(), answer), /请先核对当前操作/)
  assert.deepEqual(h.reads, [])
  assert.deepEqual(h.writes, [])
  assert.equal(h.commands.pendingOperations.value.length, 100)
})
for (const [n, request, value] of [
  [
    764,
    {
      ...question(),
      method: 'item/commandExecution/requestApproval',
      questions: undefined,
      options: ['accept', 'decline'],
    },
    { choice: 'decline' },
  ],
  [765, question(), answer],
  [766, question(), { dismiss: true }],
]) {
  test(
    'W18-' + n + ' explicit v2 response contains one action, one scoped operation and the matching version',
    async (t) => {
      const h = commandFixture(t, 99)
      assert.equal(h.commands.pendingOperations.value.length, 99)
      const result = await h.send(request, value)
      assert.deepEqual(h.reads, [east])
      assert.equal(h.writes.length, 1)
      assert.equal(result.state, 'confirmed')
      assert.ok(result.id)
      assert.deepEqual(h.writes[0], {
        path: '/api/v2/targets/east/threads/shared/interactions/one/responses',
        method: 'POST',
        data: {
          ...value,
          contextVersion: value.dismiss ? request.dismissVersion : request.contextVersion,
          operationId: result.id,
          connectionEpoch: east.epoch,
        },
      })
      assert.equal(h.commands.pendingOperations.value.length, 99)
      assert.equal(h.updates.length, 1)
      assert.equal(h.updates[0][1].target, east.target)
      assert.equal(h.updates[0][1].threadId, east.threadId)
      assert.equal(h.updates[0][1].epoch, east.epoch)
    },
  )
}
test('W18-757/767 transport readiness can change after checking the displayed answer and before dispatch', async (t) => {
  const h = commandFixture(t, 0)
  bindMutationReadiness(() => false)
  await assert.rejects(h.send(question(), answer), /连接状态待核对/)
  assert.deepEqual(h.reads, [east])
  assert.deepEqual(h.writes, [])
  assert.equal(h.commands.pendingOperations.value.length, 0)
  assert.equal(h.commands.busy.value, false)
  assert.equal(h.updates.length, 1)
  assert.equal(h.updates[0][0].state, 'rejected')
})

test('INT-081 only a current, undispatched H091 denial can withdraw its thread', async (t) => {
  const h = setup(t)
  await h.draft()
  const denial = new InteractionDenied('会话授权已变化', 403)
  for (const error of [new ApiError('操作记录不可用', 403), new ApiError('控制读取失败', 404)]) {
    h.fixture.handler = () => Promise.reject(error)
    await assert.rejects(h.send(), error)
  }
  const held = Promise.withResolvers()
  h.fixture.handler = () => held.promise
  const previous = h.send()
  h.details.invalidate(east.target)
  await h.draft()
  held.reject(denial)
  await assert.rejects(previous, denial)
  assert.deepEqual(h.fixture.denied, [])
  h.fixture.handler = () => Promise.reject(denial)
  await assert.rejects(h.send(), denial)
  assert.deepEqual(h.fixture.denied, [east])
  await h.draft(west)
  h.fixture.handler = (_, unknown) => {
    unknown(id)
    throw denial
  }
  await assert.rejects(h.send(west), denial)
  assert.equal(h.state(west), 'unknown')
  assert.deepEqual(h.fixture.denied, [east])
})
