// Mount the real Vue lifecycle with an inert host. Browser tests cover geometry and focus.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRenderer, nextTick, reactive, ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useDock } = await vite.ssrLoadModule('/src/features/interactions/useDock.ts')
const { previewTitle, requestError } = await vite.ssrLoadModule('/src/features/interactions/dock.ts')
const {
  INTERACTION_REFRESH_MS: interval,
  InteractionChanged,
  InteractionUnavailable,
} = await vite.ssrLoadModule('/src/domain/interactionWindows.ts')
const scope = { target: 'east', epoch: 'one', threadId: 'shared' }
const source = (keys, revision = 1) => ({ scope, keys, environment: '甲', title: '项目', revision })
const draft = () => reactive({ values: {}, candidates: {} })
const view = (keys, overrides = {}) => ({
  pending: keys.map((key) => ({
    key,
    title: key,
    method: 'item/commandExecution/requestApproval',
    contextVersion: 'a'.repeat(64),
    options: ['accept', 'decline'],
  })),
  drafts: new Map(keys.map((key) => [key, draft()])),
  needsAttention: !!keys.length,
  complete: true,
  permitted: true,
  messagePermitted: true,
  blocked: false,
  ...overrides,
})
const renderer = createRenderer({
  createComment: () => ({}),
  insert() {},
  remove() {},
  parentNode() {},
  nextSibling() {},
})
async function flush() {
  await nextTick()
  await nextTick()
}

function check(title, run) {
  test(title, async (t) => {
    t.mock.timers.enable({ apis: ['Date', 'setInterval', 'setTimeout'], now: 1000000 })
    const browser = {
      window: Object.assign(new EventTarget(), { setInterval, setTimeout }),
      document: Object.assign(new EventTarget(), { visibilityState: 'visible', querySelectorAll: () => [] }),
      HTMLElement: class {},
      requestAnimationFrame: () => 1,
      cancelAnimationFrame() {},
      ResizeObserver: class {
        observe() {}
        disconnect() {}
      },
    }
    for (const [name, value] of Object.entries(browser)) {
      const previous = Object.getOwnPropertyDescriptor(globalThis, name)
      Object.defineProperty(globalThis, name, { configurable: true, value })
      t.after(() => {
        if (previous) Object.defineProperty(globalThis, name, previous)
        else delete globalThis[name]
      })
    }
    const reads = []
    const writes = []
    const resolved = []
    const status = ref('ready')
    const mode = ref(true)
    const state = reactive(new Map())
    const props = reactive({
      busy: false,
      sources: [source(['a', 'b'])],
      status: () => status.value,
      automatic: () => mode.value,
      canNotify: () => true,
      responseState: (_, key) => state.get(key),
      read(scope, signal, current) {
        const operation = Promise.withResolvers()
        reads.push({ scope, signal, current, ...operation })
        return operation.promise
      },
      respond(scope, request, answer, current) {
        const operation = Promise.withResolvers()
        writes.push({ scope, request, answer, current, ...operation })
        return operation.promise
      },
    })
    let dock
    const app = renderer.createApp({
      setup() {
        dock = useDock(
          props,
          () => resolved.push(true),
          () => assert.fail('unexpected denial'),
        )
        return () => null
      },
    })
    app.mount({})
    let mounted = true
    function unmount() {
      if (mounted) app.unmount()
      mounted = false
    }
    try {
      await flush()
      assert.equal(reads.length, 1)
      const initial = view(['a', 'b'])
      reads[0].resolve(initial)
      await flush()
      const group = dock.front.value.group
      const keys = () => dock.windows.value.map((entry) => entry.request?.key)
      const advance = async (ms = interval) => {
        t.mock.timers.tick(ms)
        await flush()
      }
      const choose = () => dock.answer(group, 'a', { choice: 'decline' })
      await run({
        dock,
        unmount,
        group,
        keys,
        advance,
        choose,
        initial,
        reads,
        writes,
        resolved,
        status,
        mode,
        state,
        props,
      })
    } finally {
      unmount()
      await flush()
    }
  })
}

check(
  'W18-637/638/641/658 unrelated revisions coalesce, hidden pages pause until visible',
  async ({ props, group, advance, reads }) => {
    const previous = group.snapshot
    props.sources = [source(['a', 'b'], 2)]
    await flush()
    props.sources = [{ ...source(['a', 'b'], 3), title: '修改标题' }]
    await flush()
    assert.equal(group.source.revision, 3)
    assert.equal(group.source.title, '修改标题')
    assert.equal(group.snapshot, previous)
    await advance(interval - 1)
    assert.equal(reads.length, 1)
    await advance(1)
    assert.equal(reads.length, 2)
    reads[1].resolve(previous)
    await flush()
    assert.equal(group.snapshot, previous)
    document.visibilityState = 'hidden'
    document.dispatchEvent(new Event('visibilitychange'))
    await advance(interval * 2)
    assert.equal(reads.length, 2)
    document.visibilityState = 'visible'
    document.dispatchEvent(new Event('visibilitychange'))
    await flush()
    assert.equal(reads.length, 3)
    reads[2].resolve(previous)
    await flush()
    await advance()
    assert.equal(reads.length, 4)
  },
)

check(
  'W18-639/642–643/646–649 reordering invalidates in-flight results and refreshed drafts replace only their own cards',
  async ({ props, group, initial, reads, keys, resolved, advance }) => {
    props.sources = [source(['b', 'a'], 2)]
    await flush()
    assert.equal(reads.length, 2)
    assert.equal(group.mustVerify, true)
    assert.deepEqual(group.source.keys, ['b', 'a'])
    props.sources = [source(['b'], 3)]
    await flush()
    assert.deepEqual(keys(), ['b'])
    assert.equal(reads.length, 2)
    reads[1].resolve(view(['b', 'a']))
    await flush()
    assert.equal(group.snapshot, initial)
    assert.equal(group.mustVerify, true)
    assert.equal(reads.length, 3)
    const current = view(['b'])
    reads[2].resolve(current)
    await flush()
    assert.deepEqual(keys(), ['b'])
    assert.equal(group.drafts.has('a'), false)
    assert.equal(group.drafts.get('b'), current.drafts.get('b'))
    assert.equal(group.mustVerify, false)
    assert.deepEqual(resolved, [])
    await advance()
    assert.equal(reads.length, 4)
    reads[3].resolve(view([]))
    await flush()
    assert.deepEqual(keys(), [])
    assert.deepEqual(resolved, [true])
  },
)

check(
  'W18-635/644/645/650 incomplete and missing snapshots retain disabled cards until verified',
  async ({ advance, reads, group, initial, keys, choose, writes }) => {
    const old = initial.drafts.get('a')
    old.values.q = '保留'
    for (const change of [{ complete: false }, { needsAttention: true }]) {
      await advance()
      reads.at(-1).resolve(view([], change))
      await flush()
      assert.deepEqual(keys(), ['a', 'b'])
      assert.equal(group.snapshot.blocked, true)
      assert.equal(group.drafts.get('a'), old)
      assert.equal(group.drafts.get('a').values.q, '保留')
      choose()
      assert.deepEqual(writes, [])
    }
    await advance()
    reads.at(-1).reject(Error('读取暂停'))
    await flush()
    assert.equal(group.error, '读取暂停')
    assert.deepEqual(keys(), ['a', 'b'])
    assert.equal(group.snapshot.blocked, true)
    choose()
    assert.deepEqual(writes, [])
  },
)

check(
  'W18-655–657 waiting aborts outstanding reads, reconnect bypasses the interval, removal retires the group',
  async ({ advance, reads, group, keys, status, resolved, choose, writes }) => {
    await advance()
    status.value = 'waiting'
    await flush()
    assert.equal(reads[1].signal.aborted, true)
    assert.equal(reads[1].current(), false)
    assert.equal(group.mustVerify, true)
    choose()
    assert.deepEqual(writes, [])
    reads[1].resolve(view([]))
    await flush()
    assert.deepEqual(keys(), ['a', 'b'])
    status.value = 'ready'
    await flush()
    assert.equal(reads.length, 3)
    assert.equal(reads[2].current(), true)
    status.value = 'gone'
    await flush()
    assert.deepEqual(keys(), [])
    assert.equal(reads[2].signal.aborted, true)
    reads[2].resolve(view(['a', 'b']))
    await flush()
    assert.deepEqual(keys(), [])
    assert.deepEqual(resolved, [])
  },
)

check(
  'W18-625/631/634 preview labels distinguish submitted and unknown, confirmed keys remain hidden',
  async ({ dock, keys, state, choose, writes }) => {
    state.set('a', 'submitting')
    await flush()
    assert.equal(previewTitle(dock.front.value), '已提交，等待确认')
    choose()
    assert.deepEqual(writes, [])
    state.set('a', 'unknown')
    await flush()
    assert.match(previewTitle(dock.front.value), /结果待核对/)
    assert.match(requestError(dock.front.value), /请勿重复提交/)
    choose()
    assert.deepEqual(writes, [])
    state.set('a', 'confirmed')
    await flush()
    assert.deepEqual(keys(), ['b'])
    state.delete('a')
    await flush()
    assert.deepEqual(keys(), ['b'])
  },
)
check(
  'W18-632/633/640 errors keep the draft, then refresh without replay after submission',
  async ({ dock, group, initial, choose, writes, advance, keys, reads }) => {
    const old = initial.drafts.get('a')
    old.choice = 'decline'
    choose()
    assert.equal(writes.length, 1)
    await advance(interval * 2)
    assert.equal(reads.length, 1)
    writes[0].reject(new InteractionChanged())
    await flush()
    assert.equal(reads.length, 2)
    assert.match(group.notices.get('a'), /按最新内容操作/)
    assert.equal(group.windowErrors.get('a'), undefined)
    reads[1].resolve(initial)
    await flush()
    assert.equal(group.drafts.get('a').choice, 'decline')
    assert.deepEqual(keys(), ['a', 'b'])
    assert.equal(writes.length, 1)
    dock.bringForward(dock.windows.value.find(({ request }) => request.key === 'a'))
    choose()
    assert.equal(writes.length, 2)
    writes[1].reject(Error('合成拒绝'))
    await flush()
    const failed = dock.windows.value.find(({ request }) => request.key === 'a')
    assert.equal(requestError(failed), '合成拒绝')
    assert.match(previewTitle(failed), /提交未完成/)
    assert.equal(group.drafts.get('a'), old)
    assert.equal(writes.length, 2)
  },
)
check(
  'W18-629/636 only the rejected receipt reopens its hidden key for urgent verification',
  async ({ group, initial, keys, choose, writes, reads, resolved }) => {
    choose()
    writes[0].resolve({ state: 'awaiting_confirmation' })
    await flush()
    assert.deepEqual(keys(), ['b'])
    assert.deepEqual(resolved, [])
    reads[1].resolve(initial)
    await flush()
    const current = group.drafts.get('a')
    current.receiptNotice = '请核对结果'
    await flush()
    assert.deepEqual(keys(), ['a', 'b'])
    assert.equal(group.windowErrors.get('a'), '请核对结果')
    assert.equal(group.windowErrors.has('b'), false)
    assert.equal(current.receiptNotice, undefined)
    assert.equal(group.mustVerify, true)
    assert.equal(reads.length, 3)
    choose()
    assert.equal(writes.length, 1)
    reads[2].resolve(initial)
    await flush()
    assert.equal(group.mustVerify, false)
    assert.equal(writes.length, 1)
  },
)
check(
  'W18-629 a submitted detail can change its signature before the count-only index arrives',
  async ({ props, choose, reads, writes, keys, advance, resolved }) => {
    choose()
    writes[0].resolve({ state: 'awaiting_confirmation' })
    await flush()
    const waiting = view(['a', 'b'])
    Object.assign(waiting.pending[0], { submitted: true, contextVersion: 'b'.repeat(64) })
    reads.at(-1).resolve(waiting)
    await flush()
    assert.deepEqual(keys(), ['b'])
    await advance()
    const newer = view(['a', 'b'])
    newer.pending[0].contextVersion = 'c'.repeat(64)
    reads.at(-1).resolve(newer)
    await flush()
    assert.deepEqual(keys(), ['a', 'b'])
    assert.deepEqual(resolved, [])
    assert.equal(writes.length, 1)
    props.sources = [source(['b'], 2)]
    await flush()
    assert.deepEqual(keys(), ['b'])
  },
)

check(
  'W18-629/646 a count-only answer stays retired when its sibling refreshes with submitted details',
  async ({ props, choose, reads, writes, keys, resolved }) => {
    choose()
    writes[0].resolve({ state: 'awaiting_confirmation' })
    await flush()
    const delayed = reads.at(-1)
    props.sources = [source(['b'], 2)]
    await flush()
    delayed.resolve(view(['a', 'b']))
    await flush()
    const waiting = view(['a', 'b'])
    Object.assign(waiting.pending[0], { submitted: true, contextVersion: 'b'.repeat(64) })
    assert.notEqual(reads.at(-1), delayed)
    reads.at(-1).resolve(waiting)
    await flush()
    assert.deepEqual(keys(), ['b'])
    props.sources = [source(['a', 'b'], 3)]
    await flush()
    assert.deepEqual(keys(), ['b'])
    const replacement = view(['a', 'b'])
    replacement.pending[0].contextVersion = 'c'.repeat(64)
    reads.at(-1).resolve(replacement)
    await flush()
    assert.deepEqual(keys(), ['a', 'b'])
    assert.equal(writes.length, 1)
    assert.deepEqual(resolved, [])
  },
)

for (const ordering of ['receipt first', 'index first', 'other device', 'uncertain first']) {
  check(
    'W18-625/629/643 the last answer key leaves a count-only index · ' + ordering,
    async ({ dock, props, advance, choose, reads, writes, keys, resolved, status }) => {
      props.sources = [source(['a'], 2)]
      await flush()
      reads.at(-1).resolve(view(['a']))
      await flush()
      assert.deepEqual(keys(), ['a'])
      const local = ordering !== 'other device'
      if (local) {
        choose()
        assert.equal(writes.length, 1)
        if (ordering !== 'index first') writes[0].resolve({ state: 'awaiting_confirmation' })
        await flush()
        assert.deepEqual(keys(), [])
      } else await advance()
      if (ordering === 'uncertain first') {
        props.sources = [{ ...source([], 3), uncertain: true }]
        await flush()
      }
      const inFlight = reads.at(-1)
      props.sources = [source([], 4)]
      await flush()
      if (ordering === 'index first') {
        assert.equal(writes[0].current(), false)
        writes[0].resolve({ state: 'awaiting_confirmation' })
      } else {
        assert.equal(inFlight.signal.aborted, true)
        inFlight.resolve(view(['a']))
      }
      await flush()
      // An empty heading counts as a window too. No background read may
      // automatically re-open submitted details or settle the badge.
      assert.deepEqual(keys(), [])
      const count = reads.length
      await advance(interval * 2)
      assert.equal(reads.length, count)
      assert.deepEqual(keys(), [])
      assert.deepEqual(resolved, [])
      dock.open(props.sources[0])
      await flush()
      assert.equal(reads.length, count + 1)
      const submitted = view(['a'])
      submitted.pending[0].submitted = true
      reads.at(-1).resolve(submitted)
      await flush()
      assert.deepEqual(keys(), ['a'])
      const entry = dock.front.value
      assert.equal(entry.request.submitted, true)
      assert.equal(dock.canUseRequest(entry.group, entry.request), false)
      dock.answer(entry.group, 'a', { choice: 'decline' })
      assert.equal(writes.length, Number(local))
      status.value = 'done'
      props.sources = []
      await flush()
      assert.deepEqual(keys(), [])
      assert.deepEqual(resolved, [true])
    },
  )
}

check(
  'W18-637/638 four independent groups can read at once, hidden requests stop polling',
  async ({ dock, props, reads, advance }) => {
    props.sources = [
      ...props.sources,
      ...Array.from({ length: 5 }, (_, i) => ({
        ...source(['x']),
        scope: { ...scope, target: 'group-' + i },
      })),
    ]
    await flush()
    assert.deepEqual(
      reads.slice(1).map((r) => r.scope.target),
      ['group-0', 'group-1', 'group-2', 'group-3'],
    )
    reads[2].resolve(view(['x']))
    await flush()
    assert.equal(reads.length, 6)
    assert.equal(reads[5].scope.target, 'group-4')
    for (const k of [1, 3, 4, 5]) reads[k].resolve(view(['x']))
    await flush()
    const visible = dock.windows.value
    assert.equal(visible.length, 7)
    for (const entry of visible) dock.close(entry)
    await flush()
    assert.equal(dock.windows.value.length, 0)
    await advance(interval * 3)
    assert.equal(reads.length, 6)
  },
)
check(
  'W18-659 inline preference hides the global group without confirming any request',
  async ({ mode, keys, reads, resolved, writes }) => {
    mode.value = false
    await flush()
    assert.deepEqual(keys(), [])
    assert.deepEqual(resolved, [])
    assert.deepEqual(writes, [])
    mode.value = true
    await flush()
    assert.equal(reads.length, 2)
    assert.deepEqual(keys(), [])
    reads[1].resolve(view(['a', 'b']))
    await flush()
    assert.deepEqual(keys(), ['a', 'b'])
  },
)

for (const [number, change] of [
  [508, 'inline'],
  [521, 'waiting'],
  [523, 'gone'],
  [524, 'clear'],
  [525, 'unmount'],
]) {
  check(
    'W18-' + number + ' the queue follows its authorized group · ' + change,
    async ({ dock, props, group, mode, reads, writes, status, advance, unmount }) => {
      let cleared = 0
      props.previewQueued = () => () => {
        cleared++
      }
      await advance()
      const snapshot = view(['a', 'b'])
      const question = {
        key: 'a',
        title: '询问',
        method: 'agentMessage/asyncQuestion',
        blocking: false,
        submitted: false,
        options: [],
        responseDisabled: true,
        questions: [{ id: 'q', question: '原题', isOther: true }],
        contextVersion: 'a'.repeat(64),
      }
      snapshot.pending[0] = question
      reads[1].resolve(snapshot)
      await flush()
      group.drafts.get('a').values.q = '保留'
      dock.answer(group, 'a', { answers: { q: ['保留'] } })
      await flush()
      assert.equal(dock.deferredCount(), 1)
      assert.equal(cleared, 0)
      assert.deepEqual(writes, [])
      if (change === 'inline') {
        mode.value = false
        await flush()
        assert.equal(dock.windows.value.length, 0)
        assert.equal(dock.deferredCount(), 1)
        assert.equal(cleared, 0)
        await advance()
        assert.equal(reads.length, 3)
        assert.deepEqual(reads[2].scope, scope)
        reads[2].resolve(view([]))
      } else if (change === 'unmount') unmount()
      else if (change === 'clear') dock.clear()
      else status.value = change
      await flush()
      assert.equal(dock.deferredCount(), 0)
      assert.equal(cleared, 1)
      assert.deepEqual(writes, [])
      if (change === 'waiting') {
        assert.match(group.windowErrors.get('a'), /已保留/)
        assert.equal(group.drafts.get('a').values.q, '保留')
      } else assert.equal(dock.windows.value.length, 0)
      unmount()
      const previous = reads.length
      await advance(interval * 3)
      assert.equal(reads.length, previous)
      assert.equal(cleared, 1)
      assert.deepEqual(writes, [])
    },
  )
}

function asyncQuestion(revision = '1') {
  const snapshot = view(['a', 'b'])
  snapshot.pending[0] = {
    key: 'a',
    title: '询问',
    method: 'agentMessage/asyncQuestion',
    blocking: false,
    submitted: false,
    options: [],
    questions: [{ id: 'q', question: '题目' + revision, isOther: true }],
    contextVersion: 'a'.repeat(64),
    dismissVersion: revision.repeat(64),
  }
  return snapshot
}
async function install({ advance, reads, keys }) {
  await advance()
  reads.at(-1).resolve(asyncQuestion())
  await flush()
  assert.deepEqual(keys(), ['a', 'b'])
}
async function retireAll({ advance, reads, keys }) {
  await advance()
  reads.at(-1).resolve(view([]))
  await flush()
  assert.deepEqual(keys(), [])
}
async function returned({ props, status }) {
  status.value = 'done'
  props.sources = []
  await flush()
  status.value = 'ready'
  props.sources = [source(['a', 'b'], 3)]
  await flush()
}

check('W18-490 a retired group waits for a complete index before reusing the async key', async (ctx) => {
  const { props, status, reads, keys, advance, writes, dock } = ctx
  await install(ctx)
  await retireAll(ctx)
  const count = reads.length
  await advance(interval * 2)
  assert.equal(reads.length, count)
  status.value = 'waiting'
  props.sources = []
  await flush()
  status.value = 'ready'
  props.sources = [source(['a', 'b'], 2)]
  await flush()
  assert.equal(reads.length, count)
  assert.deepEqual(keys(), [])
  props.sources = [{ ...source(['b'], 2), uncertain: true }]
  await flush()
  props.sources = [source(['a', 'b'], 2)]
  await flush()
  assert.equal(reads.length, count)
  assert.deepEqual(keys(), [])
  await returned(ctx)
  assert.equal(reads.length, count + 1)
  assert.deepEqual(keys(), [])
  reads.at(-1).resolve(asyncQuestion('2'))
  await flush()
  assert.deepEqual(keys(), ['a'])
  assert.equal(dock.front.value.request.dismissVersion, '2'.repeat(64))
  assert.deepEqual(writes, [])
})

check('W18-490 local dismissal stays hidden for this page until explicitly reopened', async (ctx) => {
  const { dock, reads, keys, writes } = ctx
  await install(ctx)
  dock.close(dock.front.value)
  await flush()
  assert.deepEqual(keys(), ['b'])
  await retireAll(ctx)
  const count = reads.length
  await returned(ctx)
  assert.equal(reads.length, count)
  assert.deepEqual(keys(), [])
  dock.open(source(['a', 'b'], 3), {})
  await flush()
  assert.equal(reads.length, count + 1)
  reads.at(-1).resolve(asyncQuestion('2'))
  await flush()
  assert.deepEqual(keys(), ['a', 'b'])
  assert.deepEqual(writes, [])
})

check('W18-490 one retired async key cannot flash old content while its sibling survives', async (ctx) => {
  const { props, group, keys, reads, writes, dock } = ctx
  await install(ctx)
  const count = reads.length
  props.sources = [source(['b'], 2)]
  await flush()
  assert.equal(reads.length, count + 1)
  assert.deepEqual(keys(), ['b'])
  assert.equal(group.mustVerify, true)
  props.sources = [source(['a', 'b'], 3)]
  await flush()
  assert.deepEqual(keys(), ['b'])
  reads.at(-1).resolve(view(['b']))
  await flush()
  assert.equal(reads.length, count + 2)
  assert.deepEqual(keys(), ['b'])
  reads.at(-1).resolve(asyncQuestion('2'))
  await flush()
  assert.deepEqual(keys(), ['a', 'b'])
  assert.equal(dock.windows.value[0].request.dismissVersion, '2'.repeat(64))
  assert.deepEqual(writes, [])
})

check('W18-490 the same raw key is independent across target and epoch', async (ctx) => {
  const { props, reads, writes, dock } = ctx
  await install(ctx)
  await retireAll(ctx)
  const count = reads.length
  const elsewhere = [
    { ...scope, target: 'west' },
    { ...scope, epoch: 'two' },
  ]
  props.sources = [source(['a', 'b'], 2), ...elsewhere.map((scope) => ({ ...source(['a', 'b']), scope }))]
  await flush()
  assert.equal(reads.length, count + 2)
  assert.deepEqual(
    reads.slice(count).map((read) => read.scope),
    elsewhere,
  )
  for (const read of reads.slice(count)) read.resolve(asyncQuestion('2'))
  await flush()
  assert.deepEqual(
    dock.windows.value.filter(({ request }) => request?.key === 'a').map(({ group }) => group.source.scope),
    elsewhere,
  )
  assert.deepEqual(writes, [])
})

check('W18-491/630 retiring the last key during a close does not unlock a pending request', async (ctx) => {
  const { dock, group, reads, writes, state, keys } = ctx
  await install(ctx)
  const answer = { dismiss: true }
  dock.answer(group, 'a', answer)
  await flush()
  assert.equal(writes.length, 1)
  assert.equal(writes[0].current(), true)
  const count = reads.length
  await returned(ctx)
  assert.equal(writes[0].current(), false)
  assert.equal(reads.length, count)
  assert.equal(writes.length, 1)
  state.set('a', 'unknown')
  writes[0].resolve({ state: 'unknown' })
  await flush()
  assert.equal(reads.length, count + 1)
  reads.at(-1).resolve(asyncQuestion('2'))
  await flush()
  assert.deepEqual(keys(), ['a', 'b'])
  const current = dock.front.value
  assert.equal(current.response, 'unknown')
  assert.equal(current.request.dismissVersion, '2'.repeat(64))
  dock.answer(current.group, 'a', answer)
  await flush()
  assert.equal(writes.length, 1)
  assert.equal(dock.canUseRequest(current.group, current.request), false)
})

check('W18-490 an empty first detail can retire while no group is mounted', async (ctx) => {
  const { props, status, reads, writes, keys } = ctx
  const other = { ...scope, target: 'west' }
  const next = { ...source(['a']), scope: other }
  props.sources = [source(['a', 'b']), next]
  await flush()
  assert.equal(reads.length, 2)
  reads.at(-1).resolve(view([]))
  await flush()
  assert.deepEqual(keys(), ['a', 'b'])
  assert.equal(reads.length, 2)
  // The index leaves while status is waiting. Its completion can arrive
  // without another source-list mutation or a mounted group for this scope.
  status.value = 'waiting'
  props.sources = []
  await flush()
  status.value = 'done'
  await flush()
  status.value = 'ready'
  props.sources = [{ ...next, revision: 2 }]
  await flush()
  assert.equal(reads.length, 3)
  assert.deepEqual(reads.at(-1).scope, other)
  reads.at(-1).resolve(view(['a']))
  await flush()
  assert.deepEqual(keys(), ['a'])
  assert.deepEqual(writes, [])
})

check(
  'W18-490 coalesced indexes recheck a newer revision without redisplaying the old question',
  async (ctx) => {
    const { advance, dock, props, reads, keys, writes } = ctx
    await install(ctx)
    await retireAll(ctx)
    const count = reads.length
    props.sources = [{ ...source(['a', 'b'], 2), uncertain: true }]
    await advance(interval * 2)
    assert.equal(reads.length, count)
    // The empty index lost a revision race. The new index reuses the same keys.
    props.sources = [source(['a', 'b'], 3)]
    await flush()
    await advance()
    assert.equal(reads.length, count + 1)
    assert.deepEqual(keys(), [])
    reads.at(-1).resolve(asyncQuestion())
    await flush()
    assert.deepEqual(keys(), [])
    await advance(interval * 2)
    assert.equal(reads.length, count + 1)
    props.sources = [source(['a', 'b'], 4)]
    await flush()
    await advance()
    assert.equal(reads.length, count + 2)
    assert.deepEqual(keys(), [])
    reads.at(-1).resolve(asyncQuestion('2'))
    await flush()
    assert.deepEqual(keys(), ['a'])
    assert.equal(dock.front.value.request.dismissVersion, '2'.repeat(64))
    assert.deepEqual(writes, [])
  },
)
for (const before of ['local hide', 'cancel loading', 'stale detail']) {
  check(
    'W18-490/625/643 explicit opening after a peer answers · ' + before,
    async ({ dock, props, reads, keys, writes, resolved }) => {
      props.sources = [source(['a'], 2)]
      await flush()
      reads.at(-1).resolve(view(['a']))
      await flush()
      if (before === 'local hide') dock.close(dock.front.value)
      props.sources = [source([], 3)]
      await flush()
      assert.deepEqual(keys(), [])
      dock.open(props.sources[0])
      await flush()
      assert.deepEqual(keys(), [undefined])
      const submitted = view(['a'])
      submitted.pending[0].submitted = true
      if (before === 'cancel loading') {
        const late = reads.at(-1)
        dock.close(dock.front.value)
        await flush()
        late.resolve(submitted)
        await flush()
        assert.deepEqual(keys(), [])
        dock.open(props.sources[0])
        await flush()
        assert.notEqual(reads.at(-1), late)
      }
      reads.at(-1).resolve(before === 'stale detail' ? view(['a']) : submitted)
      await flush()
      assert.deepEqual(keys(), ['a'])
      const entry = dock.front.value
      assert.equal(dock.canUseRequest(entry.group, entry.request), false)
      dock.answer(entry.group, 'a', { choice: 'decline' })
      assert.deepEqual(writes, [])
      assert.deepEqual(resolved, [])
    },
  )
}

check(
  'W18-643/821 ordered preview keys can cycle without returning a stale detail',
  async ({ dock, props, status, keys, reads, writes, resolved }) => {
    status.value = 'done'
    props.sources = []
    await flush()
    const initial = resolved.length
    const show = async (key, revision) => {
      status.value = 'preview'
      props.sources = [source([key], revision)]
      await flush()
      return reads.at(-1)
    }
    const first = await show('a', 3)
    assert.equal(await show('a', 4), first)
    assert.ok(first.current())
    await show('b', 5)
    assert.equal(first.current(), false)
    first.resolve(view(['a']))
    await flush()
    const other = reads.at(-1)
    assert.notEqual(other, first)
    await show('a', 6)
    assert.equal(other.current(), false)
    other.resolve(view(['b']))
    await flush()
    const current = reads.at(-1)
    assert.notEqual(current, other)
    const next = view(['a'])
    next.pending[0].title = '新审批'
    current.resolve(next)
    await flush()
    assert.deepEqual(keys(), ['a'])
    assert.equal(dock.front.value.request.title, '新审批')
    dock.answer(dock.front.value.group, 'a', { choice: 'decline' })
    assert.deepEqual(writes, [])
    await show('c', 7)
    assert.deepEqual(keys(), [])
    status.value = 'done'
    props.sources = []
    await flush()
    assert.equal(resolved.length, initial)
  },
)

check('INT-069 H091 failure cancels a queued answer until an explicit new decision', async (ctx) => {
  const { advance, dock, group, keys, reads, writes } = ctx
  const blocked = asyncQuestion()
  blocked.pending[0].responseDisabled = true
  await advance()
  reads.at(-1).resolve(blocked)
  await flush()
  group.drafts.get('a').values.q = '草稿'
  dock.answer(group, 'a', { answers: { q: ['草稿'] } })
  assert.equal(dock.deferredCount(), 1)
  await advance()
  reads.at(-1).reject(new InteractionUnavailable(new Error('fixture')))
  await flush()
  assert.equal(dock.deferredCount(), 0)
  assert.deepEqual(keys(), [undefined])
  assert.match(group.error, /暂时无法作答/)
  assert.equal(group.drafts.get('a').values.q, '草稿')
  await advance()
  reads.at(-1).resolve({ ...asyncQuestion(), complete: false })
  await flush()
  assert.deepEqual(keys(), [undefined])
  assert.equal(group.mustVerify, true)
  dock.open(group.source)
  reads.at(-1).resolve(asyncQuestion('2'))
  await flush()
  assert.deepEqual(keys(), ['a', 'b'])
  assert.equal(group.error, '')
  assert.equal(group.snapshot.pending[0].questions[0].question, '题目2')
  assert.deepEqual(writes, [])
})

check('INT-069 a late successful read cannot restore cards after a failed preflight', async (ctx) => {
  const { advance, group, choose, reads, writes, keys, resolved } = ctx
  await advance()
  const stale = reads.at(-1)
  choose()
  assert.ok(stale.signal.aborted)
  writes[0].reject(new InteractionUnavailable(new Error('fixture')))
  await flush()
  assert.equal(group.snapshot, null)
  stale.resolve(view(['a', 'b']))
  await flush()
  assert.deepEqual(keys(), [undefined])
  assert.match(group.error, /暂时无法作答/)
  await advance()
  reads.at(-1).resolve(view([]))
  await flush()
  assert.deepEqual(keys(), [])
  assert.deepEqual(resolved, [])
  assert.equal(writes.length, 1)
})
