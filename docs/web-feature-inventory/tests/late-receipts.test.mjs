import { test, assert, component, button, field } from './harness.mjs'

test('精确查询期间改动状态和会话条件仅重读原编号，返回列表才应用新条件', async (t) => {
  const p = await component(t)
  const id = '01020304-0123-4567-89ab-aabbccddeeff'
  await p.evaluate(async (id) => {
    window.requests = []
    await window.mount('workspace/OperationHistoryPanel.vue', {
      targets: [{ target: 'east', label: '测试' }],
      initialThread: 'original',
      initialTarget: 'east',
      loadPage: async (target, query) => {
        requests.push(query)
        return {
          nextCursor: null,
          items: query.operationId
            ? [{ target, threadId: 'other', action: 'message', state: 'rejected', id }]
            : [],
        }
      },
      known: () => [],
    })
  }, id)
  await field(p, '操作 ID').fill(id)
  await button(p, '按 ID 查询').click()
  const row = p.getByRole('article')
  await row.getByText('已拒绝', { exact: true }).waitFor()
  await field(p, '操作状态').selectOption('confirmed')
  // CHECK late-receipt-state
  assert.deepEqual(await p.evaluate(() => requests.at(-1)), { operationId: id })
  await row.getByText('已拒绝', { exact: true }).waitFor()
  await field(p, '仅当前会话').uncheck()
  // CHECK late-receipt-thread
  await row.getByText('other', { exact: true }).waitFor()
  assert.equal(await p.evaluate(() => requests.filter((x) => x.operationId).length), 3)
  await button(p, '返回列表').click()
  // CHECK late-receipt-back
  assert.deepEqual(await p.evaluate(() => JSON.parse(JSON.stringify(requests))), [
    { threadId: 'original' },
    { operationId: id },
    { operationId: id },
    { operationId: id },
    { state: 'confirmed' },
  ])
})

test('创建回执跨页合并只保留同主体和同操作的一行，显示本机已确认的会话号', async (t) => {
  const p = await component(t)
  const id = '01020304-0123-4567-89ab-aabbccddeeff'
  await p.evaluate(async (id) => {
    const local = {
      target: 'east',
      threadId: null,
      id,
      action: 'create',
      state: 'confirmed',
      resourceId: 'actual',
    }
    const item = { ...local, id: id.replaceAll('-', '').toUpperCase(), state: 'unknown' }
    delete item.resourceId
    await window.mount('workspace/OperationHistoryPanel.vue', {
      targets: [{ target: 'east', label: '东' }],
      initialTarget: 'east',
      loadPage: async (_, q) => ({
        items: [{ ...item, threadId: q.cursor ? 'actual' : null }],
        nextCursor: q.cursor ? null : 'next',
      }),
      known: () => [local],
    })
  }, id)
  const row = p.getByRole('article')
  await row.getByText('actual', { exact: true }).waitFor()
  // CHECK late-receipt-create
  assert.equal(await row.locator('code').textContent(), id)
  await button(p, '加载更多操作').click()
  await row.getByText('已确认', { exact: true }).waitFor()
  assert.equal(await row.count(), 1)
  assert.equal(await button(p, '已在原终端核对').count(), 0)
})

test('单项复核原批次成员时只读原清单，未定、已跳过与真实结论分流', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const identity = { principalId: 'demo', workspaceId: 'test', deviceId: 'own' }
    const key = operationStorageKey(identity, 'lifecycle')
    const states = ['pending', 'skipped', 'confirmed', 'rejected', 'reviewed', 'absent']
    const data = states.map((id) => ({
      target: 'east',
      threadId: id,
      epoch: 'e',
      id,
      action: 'archive',
      batchId: 'batch-' + id,
    }))
    sessionStorage.setItem(key, JSON.stringify(data))
    let store
    const reads = []
    const adapter = {
      readLifecycleOperations: async (s) => [{ action: 'archive', id: s.threadId, state: 'confirmed' }],
      readLifecycleBatch: async (b) => {
        reads.push(b.batchId)
        const id = b.items[0].threadId
        return id === 'absent'
          ? []
          : [{ threadId: id, id, state: id === 'reviewed' ? 'unknown' : id, reviewed: id === 'reviewed' }]
      },
    }
    const app = Vue.createApp({
      setup() {
        store = useLifecycle(
          adapter,
          identity,
          () => false,
          () => true,
          () => true,
          () => {},
          () => null,
        )
        return () => null
      },
    })
    app.mount('#app')
    const reports = []
    for (const s of data) {
      const [r] = await store.inspect(s, () => true)
      reports.push([r.state, r.reviewed ?? false])
    }
    const pending = store.pendingOperations.value.map((x) => x.id)
    app.unmount()
    return { reports, reads, pending }
  })
  // CHECK late-receipt-original-batch
  assert.deepEqual(
    result.reads,
    ['pending', 'skipped', 'confirmed', 'rejected', 'reviewed', 'absent'].map((x) => 'batch-' + x),
  )
  // CHECK late-receipt-member
  assert.deepEqual(result.reports, [
    ['unknown', false],
    ['unknown', false],
    ['confirmed', false],
    ['rejected', false],
    ['unknown', true],
    ['unknown', false],
  ])
  assert.deepEqual(result.pending, ['pending', 'absent'])
})

test('生命周期核对与提交互斥，检查后的权限变化阻止写入，已确认的晚到回执不切到旧会话', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    const identity = { principalId: 'demo', workspaceId: 'test', deviceId: 'own' }
    let store,
      active = true,
      eligible = true,
      writes = 0,
      checks = 0,
      finish
    const command = {
      scope: { target: 'east', threadId: 'original', epoch: 'e' },
      kind: 'rename',
      name: 'example',
      archived: false,
    }
    const gate = new Promise((resolve) => (finish = resolve))
    const adapter = {
      readLifecyclePermissions: async () => ({ manage: true }),
      readLifecycleOperations: async () => {
        checks++
        await gate
        return []
      },
      submitLifecycle: async (_, onId) => {
        writes++
        onId('test-id')
        active = false
        return { id: 'test-id', action: 'rename', state: 'confirmed' }
      },
    }
    const app = Vue.createApp({
      setup() {
        store = useLifecycle(
          adapter,
          identity,
          () => true,
          () => true,
          () => true,
          () => {},
          () => null,
        )
        return () => null
      },
    })
    app.mount('#app')
    const submit = () =>
      store
        .submit(
          command,
          () => active,
          () => eligible,
        )
        .catch((e) => e.message)
    const first = submit()
    const busy = await submit()
    eligible = false
    finish()
    const change = await first
    const before = [checks, writes, store.busy.value]
    eligible = true
    const late = await submit()
    const after = [checks, writes, store.busy.value, store.operationHistory('east').map((x) => x.state)]
    app.unmount()
    return { busy, change, before, late, after }
  })
  // CHECK late-receipt-busy
  assert.match(result.busy, /正在处理会话操作/)
  // CHECK late-receipt-eligibility
  assert.match(result.change, /已变化/)
  assert.deepEqual(result.before, [1, 0, false])
  // CHECK late-receipt-late-confirm
  assert.equal(result.late, null)
  assert.deepEqual(result.after, [2, 1, false, ['confirmed']])
})

test('待确认命令只发布日志接受的状态和原代次，核对完成立即停掉同号定时器', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useCommands } = await import('/src/workspace/commandStore.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const identity = { principalId: 'demo', workspaceId: 'test', deviceId: 'own' }
    const subject = { target: 'east', threadId: 'a' }
    const source = { ...subject, epoch: 'old', id: 'test-id', action: 'message' }
    const key = operationStorageKey(identity, 'command')
    sessionStorage.setItem(key, JSON.stringify([source]))
    const updates = [],
      cancel = [],
      jobs = []
    let store
    const app = Vue.createApp({
      setup() {
        store = useCommands(
          {},
          identity,
          Vue.ref({ ...subject, epoch: 'current' }),
          Vue.ref(false),
          () => true,
          () => true,
          () => {},
          (r, s) => updates.push([r.state, s.epoch]),
          () => true,
        )
        return () => null
      },
    })
    const set = window.setTimeout,
      clear = window.clearTimeout
    try {
      window.setTimeout = (_, ms) => jobs.push(ms)
      window.clearTimeout = (n) => cancel.push(n)
      app.mount('#app')
      const review = (state, action = 'message') =>
        store.reviewKnown(subject, { id: source.id, state, action })
      review('awaiting_confirmation')
      review('submitting')
      review('confirmed', 'interrupt')
      const before = [store.pendingOperations.value.length, cancel.length]
      review('rejected')
      const after = [store.pendingOperations.value.length, store.error.value]
      app.unmount()
      return { jobs, cancel, before, after, updates }
    } finally {
      window.setTimeout = set
      window.clearTimeout = clear
    }
  })
  // CHECK late-receipt-original-epoch
  assert.deepEqual(result.updates, [
    ['awaiting_confirmation', 'old'],
    ['awaiting_confirmation', 'old'],
    ['awaiting_confirmation', 'old'],
    ['rejected', 'old'],
  ])
  assert.deepEqual(result.after, [0, ''])
  // CHECK late-receipt-cancel
  assert.deepEqual([result.jobs, result.before, result.cancel], [[1000], [1, 0], [1]])
})
