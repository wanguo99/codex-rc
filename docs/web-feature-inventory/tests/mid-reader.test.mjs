import { assert, component, test } from './harness.mjs'

// Independent read and identity gates let a page settle after a switch, a
// local scroll, or a restart without making an actual service request.
async function readerFixture(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { useTranscriptReader } = await import('/src/workspace/transcriptStore.ts')
    const { ApiError } = await import('/src/api.ts')
    const { ref, createApp, h } = window.Vue
    const scope = { target: 'east', epoch: 'e', threadId: 'demo' }
    const state = { scope, active: true, updating: false, visible: true, read: [], bookmarks: [], seen: 0 }
    state.ready = ref(true)
    state.page = (id, nextCursor = null) => ({
      turns: [{ id, status: 'completed', items: [{ id, type: 'agentMessage', text: id }] }],
      nextCursor,
    })
    const adapter = {
      readTranscript: (scope, q, signal) =>
        new Promise((resolve, reject) =>
          state.read.push({ q, signal, resolve, fail: (status) => reject(new ApiError('模拟错误', status)) }),
        ),
    }
    const positions = {
      ready: () => state.ready.value,
      account: () => 'demo-account',
      retry() {},
      write() {},
      async read() {
        state.bookmarks.push(1)
        return state.bookmark
      },
    }
    state.app = createApp({
      setup() {
        state.reader = useTranscriptReader(
          adapter,
          ref(false),
          (signal) => state.active && !signal.aborted,
          () => {},
          () => {},
          () => state.seen++,
          () => state.updating,
          positions,
          () => state.visible,
          () => ({ account: 'demo-account', revision: 1 }),
        )
        return () => h('div')
      },
    })
    state.app.mount('#app')
    state.load = (kind) => state.reader.load(scope, kind)
    window.fixture = state
  })
  return p
}

test('W12 身份或更新状态改变后，后台、重试与手动加载均重新检查资格', async (t) => {
  const p = await readerFixture(t)
  const states = await p.evaluate(async () => {
    const s = window.fixture
    const r = s.reader
    const log = []
    const note = () => log.push([r.selected.value?.threadId ?? null, s.read.length, r.busy.value])
    s.active = false
    await s.load('open')
    note()
    s.active = true
    s.updating = true
    await s.load('open')
    note()
    s.updating = false
    const open = s.load('open')
    s.read.at(-1).fail(429)
    await open
    const retry = r.retryHistory.value
    s.updating = true
    retry()
    r.jumpLatest()
    r.fillGap(1)
    void s.load('sync')
    note()
    s.updating = false
    retry()
    note()
    s.read.at(-1).resolve(s.page('current'))
    return log
  })
  // CHECK mid-reader-expired mid-reader-updating
  assert.deepEqual(states, [
    [null, 0, false],
    ['demo', 0, false],
    ['demo', 1, false],
    ['demo', 2, true],
  ])
  await p.waitForFunction(() => !window.fixture.reader.busy.value)
  assert.equal(await p.evaluate(() => window.fixture.reader.transcript.value.turns[0].id), 'current')
})

test('W12 历史读取退到后台时保留手动重试，跳到最新会撤下未执行的自动重试', async (t) => {
  const p = await readerFixture(t)
  const result = await p.evaluate(async () => {
    const s = window.fixture
    const r = s.reader
    const scheduled = new Map()
    const native = window.setTimeout
    const clear = window.clearTimeout
    window.setTimeout = (fn, ms, ...args) => {
      if (ms !== 1200) return native(fn, ms, ...args)
      scheduled.set(-1, fn)
      return -1
    }
    window.clearTimeout = (id) => {
      if (!scheduled.delete(id)) clear(id)
    }
    const fail = async () => {
      const opening = s.load('open')
      s.read.at(-1).fail(503)
      await opening
    }
    await fail()
    const initial = r.error.value
    s.visible = false
    scheduled.get(-1)()
    const hidden = [r.error.value, s.read.length, !!r.retryHistory.value]
    s.visible = true
    r.retryHistory.value()
    const manual = s.read.at(-1).q.singleAttempt
    s.read.at(-1).resolve(s.page('回到聊天'))
    await new Promise((resolve) => native(resolve))
    await fail()
    const before = scheduled.size
    r.jumpLatest()
    const after = [scheduled.size, s.read.length]
    s.read.at(-1).resolve(s.page('最新消息'))
    window.setTimeout = native
    window.clearTimeout = clear
    return { initial, hidden, manual, before, after }
  })
  // CHECK mid-reader-hidden
  assert.deepEqual(result.hidden, ['历史暂时无法读取', 1, true])
  assert.equal(result.initial, '正在恢复历史消息…')
  assert.equal(result.manual, true)
  // CHECK mid-reader-manual
  assert.deepEqual([result.before, ...result.after], [1, 0, 4])
})

test('W12 超限阻止自动恢复和衔接，仍允许手动补缺，换会话撤下全部保护键', async (t) => {
  const p = await readerFixture(t)
  const proof = await p.evaluate(async () => {
    const s = window.fixture
    const r = s.reader
    s.ready.value = false
    const open = s.load('open')
    const page = s.page('超限', 'cursor')
    page.turns[0].items[0].text = '字'.repeat(1_400_000)
    page.prefetchOlder = true
    s.read.at(-1).resolve(page)
    await open
    r.extraPins.value = new Set(['旧锚点'])
    s.ready.value = true
    await window.Vue.nextTick()
    void s.load('bridge')
    const limit = [r.historyLimited.value, s.read.length, s.bookmarks.length]
    r.fillGap(0)
    const manual = [s.read.length, s.read.at(-1).q.cursor]
    const active = s.read.at(-1)
    const openOther = r.load({ ...s.scope, threadId: 'new' }, 'open')
    const reset = [active.signal.aborted, r.extraPins.value.size, r.historyLimited.value, r.transcript.value]
    active.resolve(s.page('迟到的旧页'))
    s.read.at(-1).resolve(s.page('新消息'))
    await openOther
    return { limit, manual, reset, current: r.transcript.value.turns.map((t) => t.id) }
  })
  // CHECK mid-reader-limited
  assert.deepEqual(proof.limit, [true, 1, 0])
  assert.deepEqual(proof.manual, [2, 'cursor'])
  // CHECK mid-reader-clear
  assert.deepEqual(proof.reset, [true, 0, false, null])
  assert.deepEqual(proof.current, ['新消息'])
})

test('W12 延后恢复期间用户已移动，旧书签的补页返回后不得滚回', async (t) => {
  const p = await readerFixture(t)
  const snapshot = await p.evaluate(async () => {
    const s = window.fixture
    s.ready.value = false
    s.bookmark = { turn: 'old', item: 'old', pages: 2, offset: 0, block: 0, width: 300, fraction: 0 }
    const opening = s.load('open')
    s.read.at(-1).resolve(s.page('now', 'before'))
    await opening
    s.ready.value = true
    await new Promise((resolve) => setTimeout(resolve))
    const order = s.read.map((r) => r.q.cursor ?? null)
    s.reader.followReply()
    s.read.at(-1).resolve(s.page('old'))
    await new Promise((resolve) => setTimeout(resolve))
    return [
      order,
      s.reader.transcript.value.turns.map((t) => t.id),
      s.reader.following.value,
      s.reader.busy.value,
    ]
  })
  // CHECK mid-reader-moved
  assert.deepEqual(snapshot, [[null, 'before'], ['now'], true, false])
})

test('W12 卸载中止主历史、附属请求及排队导航，清空已显示的诊断与实时状态', async (t) => {
  const p = await readerFixture(t)
  const after = await p.evaluate(async () => {
    const s = window.fixture
    const r = s.reader
    const open = s.load('open')
    s.read.at(-1).resolve(s.page('当前消息', '前页'))
    await open
    r.acceptLive({ scope: s.scope, reset: true, resetReason: 'initial', turns: s.page('当前消息').turns })
    const older = s.load('older')
    s.read.at(-1).fail(503)
    await older
    let scoped
    const attachment = r.scopedRead(
      s.scope,
      new AbortController().signal,
      (signal) =>
        new Promise((resolve) => {
          scoped = { signal, resolve }
        }),
    )
    const retry = r.retryHistory.value
    const synced = s.load('sync')
    r.older()
    const before = [r.liveReady.value, r.historyIssue.value, !!retry, r.busy.value]
    s.app.unmount()
    retry()
    scoped.resolve('旧正文')
    s.read.at(-1).resolve(s.page('旧消息'))
    await synced
    return {
      before,
      stopped: [
        s.read.at(-1).signal.aborted,
        scoped.signal.aborted,
        await attachment.catch((e) => e.message),
      ],
      after: [
        r.selected.value,
        r.transcript.value,
        r.historyIssue.value,
        r.liveReady.value,
        r.busy.value,
        r.historyDetail.value,
        s.read.length,
      ],
    }
  })
  // CHECK mid-reader-unmount
  assert.deepEqual(after.before, [true, true, true, true])
  assert.deepEqual(after.stopped, [true, true, '会话连接已变化。'])
  assert.deepEqual(after.after, [null, null, false, false, false, '', 3])
})

test('W12 改变滚动根、暂停虚拟化、卸载消息块都断开原先的两个观察器', async (t) => {
  const p = await component(t)
  const records = await p.evaluate(async () => {
    const { default: Block } = await import('/src/TranscriptBlock.vue')
    const { h, createApp, ref, shallowRef, nextTick } = window.Vue
    const groups = []
    const root = shallowRef(document.body)
    const enabled = ref(true)
    window.IntersectionObserver = class {
      constructor(callback, options) {
        this.row = { outside: options.root === document.body, callback, detached: [] }
        groups.push(this.row)
      }
      observe() {}
      disconnect() {
        this.row.detached.push('交叉')
      }
    }
    window.ResizeObserver = class {
      constructor() {
        this.row = groups.at(-1)
      }
      observe() {}
      disconnect() {
        this.row.detached.push('宽度')
      }
    }
    const app = createApp({
      render: () =>
        h(Block, { root: root.value, enabled: enabled.value, signature: 'item' }, () => h('p', '正文')),
    })
    app.mount('#app')
    await nextTick()
    groups[0].callback([{ isIntersecting: false }])
    await nextTick()
    const states = [!!document.querySelector('.turn-placeholder')]
    root.value = document.querySelector('#app')
    await nextTick()
    states.push(!!document.querySelector('.turn-placeholder'))
    enabled.value = false
    await nextTick()
    enabled.value = true
    await nextTick()
    app.unmount()
    return [states, groups.map((a) => [a.outside, ...a.detached])]
  })
  // CHECK mid-reader-rebind mid-reader-observers
  assert.deepEqual(records, [
    [true, false],
    [
      [true, '交叉', '宽度'],
      [false, '交叉', '宽度'],
      [false, '交叉', '宽度'],
    ],
  ])
})
