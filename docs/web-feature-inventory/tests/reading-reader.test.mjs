import { test, assert, component, button } from './harness.mjs'
import { workbench, phone, gone, tick } from './workbench.mjs'

const path = '**/targets/east/threads/shared/transcript*'
const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
const row = (id, text = '消息 ' + id) => ({ id, type: 'agentMessage', text })
const turn = (id, items = [row(id)]) => ({ id, status: 'completed', items })
const pageJSON = (turns, nextCursor = null) => ({ ...scope, turns, nextCursor })
test('waiting for a transcript is distinct from an incompatible history response', () =>
  workbench(async ({ page: p, open, chat }) => {
    const release = Promise.withResolvers()
    await p.route(path, async (r) => {
      await release.promise
      return r.fulfill({ json: pageJSON([{ id: 'broken', items: null }]) })
    })
    try {
      await open()
      // CHECK read-opening
      await chat.getByText('正在读取消息…', { exact: true }).waitFor()
    } finally {
      release.resolve()
    }
    await chat.getByRole('alert').filter({ hasText: '会话消息格式不兼容。' }).waitFor()
    // CHECK read-invalid
    assert.ok(await button(chat, '重试读取').isHidden())
  }))

test('the native details for a busy read toggle with pointers, Enter and Space', () =>
  workbench(async ({ page: p, open, chat }) => {
    await p.route(path, (r) => r.fulfill({ status: 429, json: { code: 'HTTP_429', detail: '模拟繁忙' } }))
    await open()
    const summary = chat.locator('details summary')
    const isOpen = () => summary.evaluate((el) => el.parentElement.open)
    await summary.click()
    assert.ok(await isOpen())
    await summary.click()
    assert.ok(!(await isOpen()))
    await summary.press('Enter')
    assert.ok(await isOpen())
    await summary.press('Space')
    // CHECK read-error-detail
    assert.ok(!(await isOpen()))
  }))

test('scrolling up near the top reads once and a stationary cursor leaves prior rows visible', () =>
  workbench(async ({ page: p, open, chat }) => {
    const query = []
    const first = turn(
      'turn',
      Array.from({ length: 40 }, (_, i) => row(String(i))),
    )
    await p.route(path, (r) => {
      const cursor = new URL(r.request().url()).searchParams.get('cursor')
      query.push(cursor)
      return r.fulfill({ json: pageJSON([cursor ? turn('invalid') : first], 'same') })
    })
    await open()
    await chat.getByText('消息 39', { exact: true }).waitFor()
    await p.evaluate(() => document.fonts.ready)
    await tick(p)
    await chat.hover()
    await p.mouse.wheel(0, -22000)
    await chat.getByRole('alert').filter({ hasText: '历史分页游标未推进。' }).waitFor()
    // CHECK read-scroll-end
    assert.deepEqual(query, [null, 'same'])
    assert.equal(await chat.getByText('消息 invalid', { exact: true }).count(), 0)
    // CHECK read-stall
    assert.equal(await chat.getByText('消息 39', { exact: true }).count(), 1)
  }))

test('phone back cancels the pending read and does not leak it into another project', () =>
  workbench(async ({ page: p, open, chat }) => {
    const release = Promise.withResolvers()
    await p.route(path, async (route) => {
      await release.promise
      return route.fulfill({ json: pageJSON([turn('late')]) })
    })
    try {
      await open()
      await chat.getByText('正在读取消息…', { exact: true }).waitFor()
      await button(p, '返回会话列表').click()
      await gone(chat)
    } finally {
      release.resolve()
    }
    await open('项目 B')
    await chat.getByText('项目 B 最近消息', { exact: true }).waitFor()
    // CHECK read-leave
    assert.equal(await chat.getByText('消息 late', { exact: true }).count(), 0)
  }, phone))

// Use a controlled read port and the original Vue composable. This keeps the
// request overlap deterministic, including requests abandoned before completion.
async function startReader(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { useTranscriptReader } = await import('/src/workspace/transcriptStore.ts')
    const { ApiError } = await import('/src/api.ts')
    const { createApp, ref, h } = window.Vue
    const scope = { target: 'demo', epoch: 'view', threadId: 'thread' }
    const counters = { seen: 0, denied: 0, expired: 0 }
    const requests = []
    const archived = ref(false)
    const binding = ref({ account: 'account', revision: 1 })
    const visible = ref(true)
    Object.assign(window, { binding, visible })
    const positions = {
      read: async () => window.bookmark,
      write: () => {},
      retry: () => {},
      account: () => 'account',
      ready: () => true,
    }
    const port = {
      readTranscript: (ref, q, signal) =>
        new Promise((resolve, reject) => {
          requests.push({ q, signal, resolve, reject })
        }),
    }
    const app = createApp({
      setup() {
        const r = useTranscriptReader(
          port,
          archived,
          (signal) => !signal?.aborted,
          () => counters.expired++,
          () => counters.denied++,
          () => counters.seen++,
          () => false,
          positions,
          () => visible.value,
          () => binding.value,
        )
        window.reader = r
        return () =>
          h('div', { ref: r.chat, style: 'height:300px;overflow:auto;' }, [
            h(
              'div',
              { ref: r.content },
              r.transcript.value?.turns.flatMap((turn) =>
                turn.items.map((item) =>
                  h('p', { 'data-message-key': JSON.stringify([turn.id, item.id]) }, item.text),
                ),
              ),
            ),
          ])
      },
    })
    app.mount('#app')
    const load = (kind) => window.reader.load(scope, kind)
    Object.assign(window, {
      scope,
      load,
      ApiError,
      counters,
      requests,
      archived,
      finish: async (data) => {
        const current = requests.at(-1)
        if (typeof data === 'number') current.reject(new ApiError('模拟拒绝', data))
        else current.resolve(data)
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      },
    })
  })
  return p
}
const launch = (p, kind) =>
  p.evaluate((k) => {
    void window.load(k)
  }, kind)
const finish = (p, json) => p.evaluate((data) => window.finish(data), json)
const loaded = (p) => p.evaluate(() => window.reader.transcript.value?.turns.map((turn) => turn.id))
const req = (p) => p.evaluate(() => window.requests.map(({ q }) => [q.cursor ?? null, q.singleAttempt]))
const counts = (p) => p.evaluate(() => window.counters)
const initial = pageJSON([turn('turn')], 'older')
test('only the most recent explicit navigation is queued, while periodic sync is dropped', async (t) => {
  const p = await startReader(t)
  await launch(p, 'open')
  await finish(p, initial)
  const expected = [[null, false]]
  for (const [kind, path] of [
    ['older', ['older', false]],
    ['latest', [null, false]],
    ['gap', [null, true]],
  ]) {
    await launch(p, 'sync')
    expected.push([null, false])
    await launch(p, 'sync')
    await launch(p, kind === 'latest' ? 'gap' : 'latest')
    await launch(p, kind)
    assert.deepEqual(await req(p), expected)
    await finish(p, initial)
    expected.push(path)
    // CHECK read-queue
    assert.deepEqual(await req(p), expected)
    await finish(p, kind === 'older' ? pageJSON([turn('past')], 'deep') : initial)
    await p.evaluate(() => (window.reader.following.value = true))
  }
})
test('late and empty latest pages never replace the visible history when following changed', async (t) => {
  const p = await startReader(t)
  await launch(p, 'open')
  await finish(p, initial)
  await launch(p, 'latest')
  await finish(p, pageJSON([]))
  assert.deepEqual(await loaded(p), ['turn'])
  await launch(p, 'latest')
  await p.evaluate(() => (window.reader.following.value = false))
  await finish(p, pageJSON([turn('late')]))
  // CHECK read-latest
  assert.deepEqual(await loaded(p), ['turn'])
})
test('a bookmark and a manually loaded previous page do not publish a new read marker', async (t) => {
  const p = await startReader(t)
  await p.evaluate(
    () =>
      (window.bookmark = {
        turn: 'turn',
        item: 'turn',
        width: 360,
        block: -1,
        fraction: 0,
        offset: 0,
        pages: 1,
      }),
  )
  await launch(p, 'open')
  await finish(p, initial)
  assert.equal((await counts(p)).seen, 0)
  await launch(p, 'older')
  await finish(p, pageJSON([turn('past')]))
  assert.deepEqual(await loaded(p), ['past', 'turn'])
  // CHECK read-seen
  assert.equal((await counts(p)).seen, 0)
  await p.evaluate(() => (window.bookmark = null))
  await launch(p, 'open')
  await finish(p, initial)
  assert.equal((await counts(p)).seen, 1)
})
test('a 401 expires identity, 403 and initial 404 drop selection, an auxiliary 404 keeps it', async (t) => {
  const p = await startReader(t)
  await launch(p, 'open')
  await finish(p, 401)
  assert.equal((await counts(p)).expired, 1)
  await launch(p, 'open')
  await finish(p, 404)
  // CHECK read-denied
  assert.equal((await counts(p)).denied, 1)
  assert.ok(await p.evaluate(() => window.reader.selected.value === null))
  await launch(p, 'open')
  await finish(p, initial)
  const auxiliary = (status) =>
    p.evaluate(
      (code) =>
        window.reader
          .scopedRead(window.scope, new AbortController().signal, () =>
            Promise.reject(new window.ApiError('模拟拒绝', code)),
          )
          .catch((e) => e.status),
      status,
    )
  assert.equal(await auxiliary(404), 404)
  assert.deepEqual(await loaded(p), ['turn'])
  assert.equal(await auxiliary(403), 403)
  // CHECK read-scoped
  assert.equal((await counts(p)).denied, 2)
  assert.ok(await p.evaluate(() => window.reader.selected.value === null))
})
test('silent refresh errors keep history; a failed initial read suspends polling', async (t) => {
  const p = await startReader(t)
  await launch(p, 'open')
  await finish(p, initial)
  await launch(p, 'sync')
  await finish(p, 503)
  assert.deepEqual(await loaded(p), ['turn'])
  assert.deepEqual(await p.evaluate(() => [window.reader.historyIssue.value, window.reader.error.value]), [
    true,
    '',
  ])
  await launch(p, 'open')
  await finish(p, 429)
  await launch(p, 'sync')
  // CHECK read-error-sync
  assert.equal((await req(p)).length, 3)
})

test('a bookmark only follows new scoped cursors up to its page allowance and honors a denial', async (t) => {
  const p = await startReader(t)
  await p.evaluate(
    () =>
      (window.bookmark = {
        turn: 'missing',
        item: 'missing',
        width: 360,
        block: -1,
        fraction: 0,
        offset: 0,
        pages: 1,
      }),
  )
  await launch(p, 'open')
  await finish(p, initial)
  await finish(p, pageJSON([turn('second')], 'third'))
  await finish(p, pageJSON([turn('third')], 'fourth'))
  assert.deepEqual(await req(p), [
    [null, false],
    ['older', false],
    ['third', false],
  ])
  assert.deepEqual(await loaded(p), ['turn'])
  await launch(p, 'open')
  await finish(p, initial)
  await finish(p, 403)
  // CHECK read-bound
  assert.equal((await counts(p)).denied, 1)
  assert.equal(await loaded(p), undefined)
})
test('revising configuration or account discards the current view; hidden selection does not issue a new read', async (t) => {
  const p = await startReader(t)
  await launch(p, 'open')
  await finish(p, initial)
  await p.evaluate(() => (window.binding.value = { account: 'account', revision: 2 }))
  await tick(p)
  assert.equal(await loaded(p), undefined)
  assert.equal((await req(p)).length, 2)
  await finish(p, pageJSON([turn('current')]))
  assert.deepEqual(await loaded(p), ['current'])
  await p.evaluate(() => {
    window.visible.value = false
    window.binding.value = { account: 'different', revision: 2 }
  })
  await tick(p)
  assert.equal(await loaded(p), undefined)
  // CHECK read-rebind
  assert.equal((await req(p)).length, 2)
})
test('when the control read lags behind navigation, cache restores content but not stale scroll intent', async (t) => {
  const p = await startReader(t)
  await launch(p, 'open')
  await finish(p, initial)
  await p.evaluate(async () => {
    const r = window.reader
    r.restoreSnapshot(window.scope)
    r.following.value = false
    void r.load({ ...window.scope, threadId: 'other' }, 'open')
    await window.Vue.nextTick()
    void r.load(window.scope, 'open')
    await window.Vue.nextTick()
    r.followReply()
    r.restoreSnapshot(window.scope)
  })
  assert.deepEqual(await loaded(p), ['turn'])
  // CHECK read-cache-move
  assert.ok(await p.evaluate(() => window.reader.following.value))
})
test('forgetting a view isolates its target; clearing all views releases the byte budget', async (t) => {
  const p = await component(t)
  const state = await p.evaluate(async () => {
    const { createTimelineCache } = await import('/src/workspace/timelineCache.ts')
    const cache = createTimelineCache()
    const binding = { account: 'sample', revision: 1 }
    const a = { target: 'one', threadId: 'thread', epoch: 'one' }
    const b = { ...a, target: 'two' }
    const snapshot = {
      pages: [{ turns: [{ id: 'turn', items: [{ id: 'item', type: 'userMessage', text: '样例' }] }] }],
      depth: 1,
      anchor: null,
    }
    for (const ref of [a, b]) cache.park(ref, binding, snapshot)
    cache.forget(a)
    const values = [cache.select(a, binding), cache.select(b, binding), cache.byteLength > 0]
    cache.clear()
    return [...values, cache.count, cache.byteLength]
  })
  // CHECK read-cache-forget
  assert.deepEqual(state, [false, true, true, 0, 0])
})
test('tab-local reading bookmarks cap at 32, check scope and configuration, and retain unrelated state', async (t) => {
  const p = await component(t)
  const state = await p.evaluate(async () => {
    const { readingPositions, clearReadingPositions } = await import('/src/workspace/readingPositions.ts')
    const view = { principalId: 'person', workspaceId: 'ws', deviceId: 'browser' }
    let revision = 1
    const positions = readingPositions(
      view,
      () => 'person',
      () => revision,
      () => undefined,
      () => true,
    )
    history.replaceState({ unrelated: true }, '')
    const ref = (i) => ({ target: 'device', threadId: 'thread' + i, epoch: 'epoch' })
    const mark = { turn: 'turn', item: 'item', offset: 0, pages: 1, width: 400, block: 1, fraction: 0 }
    for (let i = 0; i < 35; i++) positions.write(ref(i), false, mark)
    const read = (s, a = false) => positions.read(s, a, new AbortController().signal)
    const updated = { ...ref(34), epoch: 'different' }
    const count = history.state.codexRcReadingPositions.length
    const first = await read(ref(0))
    const archived = await read(ref(34), true)
    const equalVersion = await read(updated)
    revision = 2
    const changedVersion = await read(updated)
    clearReadingPositions()
    return [
      count,
      !!first,
      !!archived,
      equalVersion?.turn,
      !!changedVersion,
      history.state.unrelated,
      history.state.codexRcReadingPositions.length,
    ]
  })
  // CHECK read-local
  assert.deepEqual(state, [32, false, false, 'turn', false, true, 0])
})

test('delivery sync observes bounded delays, poll suppression, restoration and separate read health', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useTranscriptSync } = await import('/src/workspace/transcriptSync.ts')
    const { conversationHealth } = await import('/src/connectionHealth.ts')
    const { createApp, h, ref, nextTick, inject } = window.Vue
    const scope = ref({ target: 'device', epoch: 'now', threadId: 'thread' })
    const outgoing = ref([]),
      streamIssue = ref(null),
      probing = ref(false),
      versions = ref({ device: { epoch: 'now' } })
    const log = [],
      waits = [],
      scheduled = new Map()
    const reader = {
      busy: ref(false),
      historyIssue: ref(false),
      historyRead: ref(false),
      liveReady: ref(false),
      load: (s, k) => log.push(k),
      cancelRead: () => log.push('cancel'),
      clearLive: () => log.push('clear'),
    }
    let sync, health
    const child = {
      setup() {
        health = inject(conversationHealth)
        return () => null
      },
    }
    const app = createApp({
      setup() {
        sync = useTranscriptSync({
          scope: () => scope.value,
          reader,
          visibleOutgoing: outgoing,
          streamIssue,
          probing,
          versions,
        })
        return () => h(child)
      },
    })
    app.mount('#app')
    const realSet = window.setTimeout,
      realClear = window.clearTimeout
    const state = () => health('device', 'now')
    const states = [state()]
    let counter = 0
    try {
      window.setTimeout = (fn, ms) => {
        waits.push(ms)
        scheduled.set(++counter, fn)
        return counter
      }
      window.clearTimeout = (id) => scheduled.delete(id)
      const fire = async () => {
        const [id, fn] = scheduled.entries().next().value
        scheduled.delete(id)
        await fn()
      }
      const add = async (id) => {
        outgoing.value = [{ state: 'confirmed', id }]
        await nextTick()
      }
      await add('initial')
      sync.poll()
      const suppressed = log.length === 0
      for (let n = 0; n < 4; n++) await fire()
      sync.poll()
      reader.liveReady.value = true
      reader.historyRead.value = true
      states.push(state())
      await add('next')
      await fire()
      await add('third')
      outgoing.value = []
      await nextTick()
      const cancel1 = scheduled.size === 0
      await add('fourth')
      scope.value = null
      await nextTick()
      const cancel2 = scheduled.size === 0
      scope.value = { target: 'device', epoch: 'now', threadId: 'thread' }
      outgoing.value = []
      await nextTick()
      reader.busy.value = true
      probing.value = true
      states.push(state())
      streamIssue.value = 'update'
      reader.historyIssue.value = true
      states.push(state())
      sync.disconnected(true)
      sync.connected()
      sync.connected()
      return { waits, log, suppressed, cancel1, cancel2, states }
    } finally {
      window.setTimeout = realSet
      window.clearTimeout = realClear
      app.unmount()
    }
  })
  // CHECK read-health
  assert.deepEqual(result.states, [
    { live: '等待快照', history: '未读取' },
    { live: '已收到实时快照', history: '最近读取成功' },
    { live: '核验中', history: '读取中' },
    { live: '已中断，等待重连', history: '读取失败，请返回对话重试' },
  ])
  assert.ok(result.suppressed && result.cancel1 && result.cancel2)
  assert.deepEqual(result.waits, [700, 1800, 4500, 8000, 2000, 2000, 2000])
  // CHECK read-sync
  assert.deepEqual(result.log, [...Array(6).fill('sync'), 'cancel', 'clear', 'gap'])
})
