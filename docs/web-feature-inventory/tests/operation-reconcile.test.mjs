import { assert, component, test } from './harness.mjs'

async function lifecycle(t) {
  const page = await component(t)
  await page.evaluate(async () => {
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const { ApiError } = await import('/src/api.ts')
    window.identity = { principalId: 'synthetic', workspaceId: 'scope', deviceId: 'one' }
    window.subject = { target: 'east', threadId: 'row' }
    window.view = { ...subject, epoch: 'a', action: 'rename', id: 'record' }
    window.mockError = (code) => new ApiError('synthetic', code)
    window.register = (locators, adapter) => {
      const key = operationStorageKey(identity, 'lifecycle')
      sessionStorage.setItem(key, JSON.stringify(locators))
      window.getLocators = () => JSON.parse(sessionStorage.getItem(key))
      window.okIdentity = true
      window.refreshCount = 0
      window.owner = Vue.createApp({
        setup() {
          window.historyStore = useLifecycle(
            adapter,
            identity,
            () => false,
            () => okIdentity,
            () => true,
            () => refreshCount++,
            (target) => ({ target, epoch: 'a' }),
          )
          return () => null
        },
      })
      owner.mount('#app')
    }
  })
  return page
}

test('对账优先使用列表中的原编号，缺失才单读，拒绝动作变化或不可靠终态', async (t) => {
  const p = await lifecycle(t)
  const v = await p.evaluate(async () => {
    let item = null,
      single,
      reads = 0
    register([view], {
      readLifecycleOperations: async () => (item ? [item] : []),
      readLifecycleOperation: async () => {
        reads++
        if (single instanceof Error) throw single
        return single
      },
    })
    const result = async (current) => {
      try {
        return (await historyStore.inspect(subject, () => current)).map((x) => x.state)
      } catch (e) {
        return e.message
      }
    }
    single = mockError(404)
    const missing = await result(true)
    single = mockError(403)
    const denied = await result(true)
    item = { ...view, state: 'confirmed', action: 'delete' }
    const mismatch = await result(true)
    const stale = await result(false)
    const pending = getLocators()
    const busyBefore = historyStore.busy.value
    item = { ...view, state: 'confirmed' }
    const done = await result(true)
    return { missing, denied, mismatch, stale, pending, busyBefore, reads, done, end: getLocators() }
  })
  // CHECK journal-exact
  assert.deepEqual([v.missing, v.denied, v.mismatch, v.reads], [['unknown'], 'synthetic', ['unknown'], 2])
  // CHECK journal-preflight
  assert.match(v.stale, /身份已变化/)
  assert.equal(v.pending.length, 1)
  assert.deepEqual([v.busyBefore, v.done, v.end], [false, ['confirmed'], []])
})

test('原批次受理中、已跳过、已人工核对与服务端后到结果分开，刷新只在新增确认时发生', async (t) => {
  const p = await lifecycle(t)
  const v = await p.evaluate(async () => {
    const entries = ['first', 'second', 'third', 'fourth'].map((id) => ({
      ...view,
      threadId: id,
      id,
      action: 'archive',
      batchId: 'batch',
    }))
    let states,
      delay,
      reads = 0,
      order
    register(entries, {
      readLifecycleBatch: async (batch) => {
        reads++
        order = batch.items.map((x) => x.operationId)
        if (delay) await delay
        return entries.map((item, i) => ({ ...item, state: states[i][0], reviewed: states[i][1] ?? false }))
      },
    })
    const statesOf = () =>
      historyStore.batches.value.get('batch').results.map((x) => [x.state, x.reviewed ?? false])
    const initial = statesOf()
    states = [['pending'], ['skipped'], ['unknown', true], ['rejected']]
    let unlock
    delay = new Promise((resolve) => (unlock = resolve))
    const first = historyStore.checkBatch('batch')
    await historyStore.checkBatch('batch')
    const during = reads
    unlock()
    await first
    const after = statesOf()
    const kept = getLocators().map((x) => x.id)
    const pending = historyStore.pendingOperations.value.map((x) => x.id)
    const visible = historyStore.operationHistory('east').map((x) => [x.id, x.state])
    const changes = refreshCount
    states = [['confirmed'], ['unknown'], ['rejected'], ['unknown']]
    await historyStore.checkBatch('batch')
    const refreshed = refreshCount
    states = [['unknown'], ['skipped'], ['unknown'], ['unknown']]
    await historyStore.checkBatch('batch')
    return {
      initial,
      order,
      during,
      after,
      kept,
      pending,
      visible,
      changes,
      refreshed,
      end: statesOf(),
      remaining: getLocators(),
      total: refreshCount,
    }
  })
  // CHECK journal-batch-read
  assert.deepEqual(
    v.initial,
    Array.from({ length: 4 }, () => ['unknown', false]),
  )
  assert.deepEqual(v.order, ['first', 'second', 'third', 'fourth'])
  assert.equal(v.during, 1)
  // CHECK journal-batch-skip
  assert.deepEqual(v.after, [
    ['pending', false],
    ['skipped', false],
    ['unknown', true],
    ['rejected', false],
  ])
  assert.deepEqual([v.kept, v.pending], [v.order, ['first']])
  assert.deepEqual(v.visible, [
    ['fourth', 'rejected'],
    ['third', 'unknown'],
    ['first', 'submitting'],
  ])
  // CHECK journal-batch-new
  assert.deepEqual(v.end, [
    ['confirmed', false],
    ['skipped', false],
    ['rejected', false],
    ['rejected', false],
  ])
  assert.deepEqual([v.changes, v.refreshed, v.total, v.remaining], [0, 1, 1, []])
})

test('已知单项与创建回执只按原主体登记，确认后更新原批次未决行', async (t) => {
  const p = await lifecycle(t)
  const v = await p.evaluate(async () => {
    const create = { ...view, threadId: null, action: 'create' }
    const batch = { ...view, id: 'batch-item', action: 'archive', batchId: 'batch' }
    register([create, batch], {})
    const registerKnown = (item, action = item.action) =>
      historyStore.reviewKnown(subject, { ...item, action, state: 'confirmed' })
    const unknown = registerKnown({ ...view, id: 'foreign' })
    const changed = registerKnown(batch, 'delete')
    const created = registerKnown(create)
    const pending = historyStore.pendingOperations.value.map((x) => x.id)
    const member = registerKnown(batch)
    const state = historyStore.batches.value.get('batch').results[0].state
    return { unknown, changed, created, pending, member, state, end: getLocators() }
  })
  // CHECK journal-subject
  assert.deepEqual(v, {
    unknown: false,
    changed: false,
    created: true,
    pending: ['batch-item'],
    member: true,
    state: 'confirmed',
    end: [],
  })
})

test('异步读取期间身份切换不发布批次，核对在途拒绝重入，销毁中止读取', async (t) => {
  const p = await lifecycle(t)
  const v = await p.evaluate(async () => {
    let unblock
    const delayed = new Promise((resolve) => (unblock = resolve))
    const item = { ...view, batchId: 'b', action: 'archive' }
    let readSignal
    register([item], {
      readLifecycleBatch: async () => {
        window.okIdentity = false
        return [{ ...item, state: 'confirmed' }]
      },
      readLifecycleOperations: async (subject, signal) => {
        readSignal = signal
        await delayed
        return []
      },
    })
    await historyStore.checkBatch('b')
    const state = historyStore.batches.value.get('b').results[0].state
    window.okIdentity = true
    const first = historyStore.inspect(subject, () => true)
    const second = await historyStore.inspect(subject, () => true)
    owner.unmount()
    window.okIdentity = false
    unblock()
    const msg = await first.then(
      () => '',
      (e) => e.message,
    )
    return {
      state,
      second,
      aborted: readSignal.aborted,
      msg,
      busy: historyStore.busy.value,
      changes: refreshCount,
    }
  })
  // CHECK journal-aborted
  assert.deepEqual([v.state, v.second, v.aborted, v.busy, v.changes], ['unknown', [], true, false, 0])
  assert.match(v.msg, /身份已变化/)
})

test('无会话回执区分创建、计划工具和经脱敏的结果，后到创建要求有效会话标识', async (t) => {
  const p = await component(t)
  const v = await p.evaluate(async () => {
    const { lifecycleRecord } = await import('/src/adapters/operationReceipts.ts')
    const { confirmedCreation, parseOperationState } = await import('/src/domain/operation.ts')
    const { lifecyclePermission } = await import('/src/domain/lifecycle.ts')
    const use = (action, threadId, state, expected = null) => {
      try {
        return lifecycleRecord(
          { targetId: 'east', threadId, state, action, operationId: 'id', reviewed: false },
          'id',
          { target: 'east', threadId: expected },
        )
      } catch {
        return null
      }
    }
    const rows = [
      use('plan_tool', null, 'confirmed'),
      use('plan_tool', 'one', 'confirmed', 'one'),
      use('create', null, 'unknown'),
      use('create', '   ', 'confirmed'),
      use('create', 'row', 'confirmed'),
      use('rename', null, 'unknown'),
      use('rename', null, 'confirmed'),
      use('delete', 'one', 'rejected', 'one'),
      use('create', 'row', 'bad'),
    ]
    const lookup = rows.filter(Boolean)
    return {
      accepted: rows.map(Boolean),
      resource: confirmedCreation(lookup, 'id')?.resourceId,
      absent: !!confirmedCreation(lookup, 'other'),
      states: ['submitting', 'awaiting_confirmation', 'confirmed', 'rejected', 'unknown', 'bad'].map(
        parseOperationState,
      ),
      permissions: ['delete', 'create', 'rename', 'resume', 'archive', 'unarchive'].map(lifecyclePermission),
    }
  })
  // CHECK journal-shape
  assert.deepEqual(v.accepted, [true, false, true, false, true, true, false, true, false])
  assert.deepEqual([v.resource, v.absent], ['row', false])
  assert.deepEqual(v.states, [
    'submitting',
    'awaiting_confirmation',
    'confirmed',
    'rejected',
    'unknown',
    'unknown',
  ])
  // CHECK journal-scopes
  assert.deepEqual(v.permissions, ['delete', 'create', 'manage', 'manage', 'manage', 'manage'])
})
