import { assert, button, component, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

test('记录页刷新尚在等待时模拟归档筛选变化，丢弃原范围和在途读取', () =>
  workbench(
    async ({ page: p, open, statusFilter, commandRecords }) => {
      const operationId = 'a'.repeat(32)
      commandRecords.push({
        action: 'settings',
        targetId: 'east',
        threadId: 'shared',
        operationId,
        state: 'unknown',
        reviewed: false,
      })
      await statusFilter.selectOption('loaded')
      await open()
      await button(p, '核对上次操作').click()
      const panel = p.getByRole('dialog', { name: '会话操作记录', exact: true })
      await panel.locator('article').filter({ hasText: operationId }).waitFor()
      await p.evaluate(() => {
        const next = window.fetch.bind(window)
        window.fetch = (input, options) => {
          const path = new URL(input.url || input, location.href).pathname
          if (!path.endsWith('/operation-history')) return next(input, options)
          const signal = options?.signal ?? input.signal
          window.pendingHistory = signal
          return new Promise((_, reject) =>
            signal.addEventListener('abort', () => reject(signal.reason), { once: true }),
          )
        }
      })
      await button(panel, '刷新操作记录').click()
      await p.waitForFunction(() => window.pendingHistory && !window.pendingHistory.aborted)
      // A mounted dialog normally hides the selector. Emulate a concurrent change
      // of the workspace filter to exercise the watcher during an outstanding read.
      await p.locator('select[aria-label="筛选值"]').evaluate((el) => {
        el.value = 'archived'
        el.dispatchEvent(new Event('change', { bubbles: true }))
      })
      await gone(panel)
      // CHECK proof-late-history-archive
      assert.equal(await statusFilter.inputValue(), 'archived')
      assert.ok(await p.evaluate(() => window.pendingHistory.aborted))
      assert.equal(await p.locator('.operation-history-item').count(), 0)
    },
    { holdVersions: () => true },
  ))

test('命令和生命周期日志只在按设备及可选会话过滤后补齐缺少的未定结果', async (t) => {
  const p = await component(t)
  const views = await p.evaluate(async () => {
    const { useOperationJournal } = await import('/src/workspace/operationJournal.ts')
    const identity = { principalId: 'a', workspaceId: 'test', deviceId: 'synthetic' }
    return ['command', 'lifecycle'].map((kind) => {
      const journal = useOperationJournal(identity, kind)
      const item = (threadId, id, target = 'east') => ({
        target,
        threadId,
        id,
        action: kind === 'command' ? 'message' : 'rename',
      })
      const active = item('one', 'present')
      const missing = item('one', 'unseen')
      const other = item('two', 'elsewhere')
      const elsewhere = item('one', 'second', 'west')
      journal.remember([active, missing, other, elsewhere])
      journal.record(active, { id: active.id, state: 'awaiting_confirmation' })
      const read = (target, threadId) =>
        journal.operationHistory(target, threadId).map((r) => [r.id, r.state])
      const first = read('east', 'one'),
        full = read('east'),
        west = read('west')
      journal.record(missing, { id: missing.id, state: 'confirmed' })
      const after = read('east', 'one')
      return { first, full, west, after }
    })
  })
  const present = ['present', 'awaiting_confirmation']
  const first = [present, ['unseen', 'unknown']]
  const settled = ['unseen', 'confirmed']
  for (const [i, view] of views.entries()) {
    // CHECK proof-late-history-fill
    assert.deepEqual(view, {
      first,
      full: [...first, ['elsewhere', 'unknown']],
      west: [['second', 'unknown']],
      after: i ? [settled, present] : [present, settled],
    })
  }
})

test('恢复命令、单会话变更与批量回执时分别执行四次有界只读核对，批次按原编号去重', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    const { useCommands } = await import('/src/workspace/commandStore.ts')
    const who = { principalId: 'one', workspaceId: 'demo', deviceId: 'synthetic' }
    const entry = (action, id, threadId, batchId) => ({
      target: 'east',
      threadId,
      id,
      epoch: 'current',
      action,
      batchId,
    })
    sessionStorage.setItem(
      operationStorageKey(who, 'command'),
      JSON.stringify([entry('message', 'message-id', 'one'), entry('interaction', 'answer-id', 'two')]),
    )
    sessionStorage.setItem(
      operationStorageKey(who, 'lifecycle'),
      JSON.stringify([
        entry('rename', 'single-id', 'three'),
        entry('archive', 'item-a', 'four', 'batch-1'),
        entry('archive', 'item-b', 'five', 'batch-1'),
      ]),
    )
    const jobs = [],
      timeout = [],
      reads = [],
      deadlines = [],
      waiting = []
    const read = async (_subject, id, signal) => {
      reads.push(id)
      deadlines.push(signal)
      return { id, state: 'unknown' }
    }
    const adapter = {
      readCommand: read,
      readLifecycleOperation: read,
      readLifecycleBatch: async (batch, signal) => {
        reads.push([batch.batchId, ...batch.items.map((x) => x.operationId)])
        deadlines.push(signal)
        return batch.items.map((i) => ({ threadId: i.threadId, id: i.operationId, state: 'unknown' }))
      },
    }
    const yes = () => true
    const none = () => {}
    let commands, lifecycle
    const app = Vue.createApp({
      setup() {
        commands = useCommands(adapter, who, Vue.ref(null), Vue.ref(false), yes, yes, none, none, yes)
        lifecycle = useLifecycle(adapter, who, yes, yes, yes, none, () => null)
        return () => null
      },
    })
    const original = window.setTimeout,
      limit = AbortSignal.timeout
    const waves = []
    try {
      window.setTimeout = (job, ms) => jobs.push({ job, ms })
      AbortSignal.timeout = (ms) => {
        timeout.push(ms)
        return limit(ms)
      }
      app.mount('#app')
      for (let round = 0; round < 4; round++) {
        const todo = jobs.splice(0)
        waves.push(todo.map((x) => x.ms))
        await Promise.all(todo.map((x) => x.job()))
      }
      waiting.push(commands.pendingOperations.value.length, lifecycle.pendingOperations.value.length)
      return {
        waves,
        reads,
        timeout,
        waiting,
        extra: jobs.length,
        canceled: deadlines.filter((s) => s.aborted).length,
      }
    } finally {
      app.unmount()
      window.setTimeout = original
      AbortSignal.timeout = limit
    }
  })
  // CHECK proof-late-history-poll
  assert.deepEqual(
    result.waves,
    [1000, 3000, 8000, 20000].map((delay) => Array(4).fill(delay)),
  )
  assert.deepEqual(result.timeout, Array(16).fill(12000))
  assert.deepEqual(
    result.reads,
    Array.from({ length: 4 }, () => [
      'message-id',
      'answer-id',
      'single-id',
      ['batch-1', 'item-a', 'item-b'],
    ]).flat(),
  )
  assert.deepEqual([result.extra, result.canceled, result.waiting], [0, 16, [2, 3]])
})
