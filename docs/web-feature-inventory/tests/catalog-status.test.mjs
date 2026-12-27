import { test, assert, component, mount, patch } from './harness.mjs'

test('scope loading, status texts, muted precedence and cross-platform initials', async (t) => {
  const p = await component(t)
  const info = await p.evaluate(async () => {
    const { loadedState } = await import('/src/workspace/sessionCatalogStore.ts')
    const { initials, statusText } = await import('/src/workspace/sessionPresentation.ts')
    return [
      [
        loadedState({ loadedIds: ['a'] }, 'a'),
        loadedState({ loadedIds: [], loadedComplete: true }, 'a'),
        loadedState({ loadedIds: [], loadedComplete: false }, 'a'),
      ],
      [
        statusText({ needsAttention: true }),
        statusText({ needsAttention: true, blockingAttention: false }),
        statusText({ needsAttention: true, status: 'active' }, true),
        statusText({ status: 'idle', planReleasePending: true }),
        ...['idle', 'notLoaded', 'systemError', 'unknown'].map((status) => statusText({ status })),
      ],
      ['/tmp/demo', 'D:\\work\\测试', '/'].map((cwd) => initials({ cwd })),
    ]
  })
  assert.deepEqual(info[0], [true, false, null])
  assert.deepEqual(info[1], [
    '等待交互',
    '异步提问',
    '正在执行',
    '等待卸载',
    '空闲',
    '未加载',
    '异常',
    '正在核对任务状态',
  ])
  // CHECK catalog-status
  assert.deepEqual(info[2], ['DE', '测试', 'CO'])
})

test('read errors preserve the device-specific reason and waiting hint', async (t) => {
  const p = await component(t)
  const labels = await p.evaluate(async () => {
    const { ApiError } = await import('/src/api.ts')
    const { workspaceReadReason } = await import('/src/workspace/readFailure.ts')
    return [
      Object.assign(new ApiError('', 429), { retryAfterMs: 300 }),
      new ApiError('', 429),
      new ApiError('', 409),
      new ApiError('', 502),
      new DOMException('', 'TimeoutError'),
      new TypeError(),
    ].map(workspaceReadReason)
  })
  // CHECK catalog-reason
  assert.deepEqual(labels, [
    '设备读取繁忙，正在重试',
    '请求频率过高，稍后重试',
    '设备连接已变化',
    '设备暂时无响应',
    '读取超时，正在重试',
    '读取失败，正在重试',
  ])
})

test('header connection label never overrides a cold scope', async (t) => {
  const p = await component(t)
  await mount(p, 'workspace/WorkspaceChatHeader.vue', {
    thread: { title: '样例' },
    initials: '样例',
    status: '空闲',
    statusTone: 'idle',
    quick: false,
    cold: false,
    live: false,
    menuOpen: false,
    mobile: false,
    fullscreen: false,
    terminal: false,
    plan: false,
    planOpen: false,
  })
  const state = p.locator('.live-label')
  for (const [live, cold, expected] of [
    [false, false, '重连中'],
    [true, false, '实时'],
    [true, true, '历史'],
  ]) {
    await patch(p, { live, cold })
    // CHECK catalog-label
    assert.equal((await state.textContent()).trim(), expected)
  }
})

test('row clock, ordinary snippets and matching text retain independent priorities', async (t) => {
  const p = await component(t)
  const now = await p.evaluate(() => Math.floor(Date.now() / 1000))
  const thread = {
    title: '样例',
    id: 'id',
    lastInputAt: now,
    lastMessageAt: now - 172800,
    lastMessage: { role: 'user', preview: '输入' },
  }
  await mount(p, 'SessionRow.vue', {
    thread,
    attention: false,
    inputClock: now,
    statusTone: 'idle',
    selected: false,
    pinned: false,
    unread: false,
    initials: '样例',
    device: 'west',
    statusText: '空闲',
    reorderable: false,
    dragging: false,
  })
  const preview = p.locator('.thread-preview')
  assert.equal(await preview.textContent(), '你：输入')
  const clock = p.locator('.time')
  assert.match(await clock.getAttribute('title'), /^最后输入时间/)
  assert.match(await clock.textContent(), /^\d\d:\d\d$/)
  await patch(p, {
    thread: { ...thread, lastMessage: { role: 'agent', preview: '回复' } },
    inputClock: now - 172800,
  })
  assert.equal(await preview.textContent(), '回复')
  assert.match(await clock.getAttribute('title'), /^输入排序参考时间/)
  assert.match(await clock.textContent(), /\d\d.\d\d \d\d:\d\d$/)
  await patch(p, { hidePreview: true })
  assert.equal(await preview.count(), 0)
  await p.evaluate(() => delete window.props.inputClock)
  assert.match(await clock.getAttribute('title'), /^最后消息时间/)
  await patch(p, { searchExcerpt: '命中', thread: { ...thread, lastMessageAt: null } })
  // CHECK catalog-preview
  assert.equal(await preview.textContent(), '消息：命中')
  assert.equal(await clock.getAttribute('aria-label'), '最后消息时间未知')
  // CHECK catalog-clock
  assert.equal(await clock.textContent(), '—')
})

test('cold clock queue pauses in background and retries transient errors at most twice', async (t) => {
  const p = await component(t)
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 1000))
  await p.evaluate(async () => {
    const { useSessionMessageTimes } = await import('/src/workspace/sessionMessageTimes.ts')
    const { ApiError } = await import('/src/api.ts')
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    window.counts = {}
    window.scope = Vue.effectScope()
    window.items = Vue.ref(
      ['a', 'b', 'c'].map((id) => ({
        target: id,
        epoch: 'epoch',
        threadId: id,
        thread: { status: 'notLoaded' },
      })),
    )
    window.scope.run(() =>
      useSessionMessageTimes(window.items, Vue.ref(false), Vue.ref('message-recent'), {
        updating: () => false,
        current: () => true,
        identityKey: () => 'sample',
        async read(row) {
          const id = row.target
          counts[id] = (counts[id] ?? 0) + 1
          throw new ApiError('test', id === 'b' ? 403 : 503)
        },
      }),
    )
  })
  const counts = () => p.evaluate(() => window.counts)
  assert.deepEqual(await counts(), {})
  await p.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  assert.deepEqual(await counts(), { a: 1, b: 1, c: 1 })
  await p.evaluate(() => window.items.value.pop())
  await p.clock.runFor(599)
  assert.equal((await counts()).a, 1)
  await p.clock.runFor(1)
  assert.deepEqual(await counts(), { a: 2, b: 1, c: 1 })
  await p.clock.runFor(1199)
  assert.equal((await counts()).a, 2)
  await p.clock.runFor(1)
  assert.equal((await counts()).a, 3)
  await p.evaluate(() => window.scope.stop())
  await p.clock.runFor(3000)
  // CHECK catalog-retry
  assert.deepEqual(await counts(), { a: 3, b: 1, c: 1 })
})
