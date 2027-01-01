import { test, assert, button, field, component, patch } from './harness.mjs'
import { workbench, gone } from './workbench.mjs'

const desk = { holdVersions: () => true }
const start = (p) => button(p, '批量管理')
const close = (p) => button(p, '关闭批量管理')
const action = (p) => field(p, '批量操作')
const choice = (p, title) => field(p, '选择会话 ' + title)
const reports = (p) => p.getByRole('region', { name: '批量操作结果', exact: true })

test('archived delete diagnostics reject wrong device, thread, epoch, missing list and missing id before a manual recheck', () =>
  workbench(
    async (ctx) => {
      const { page: p, menu, statusFilter, lifecycleWrites } = ctx
      const good = {
        targetId: 'west',
        threadId: 'created-1',
        epoch: 'west-epoch',
        reason: null,
        truncated: false,
        activeReferenceCount: 0,
        items: [],
      }
      const inputs = [
        { targetId: 'other' },
        { threadId: 'other' },
        { epoch: 'stale' },
        { items: null },
        { items: [{ status: 'notLoaded' }] },
        {},
      ]
      const checks = []
      await p.route('**/threads/created-1/delete-diagnostics?*', (r) => {
        checks.push(Object.fromEntries(new URL(r.request().url()).searchParams))
        return r.fulfill({ json: { ...good, ...inputs[checks.length - 1] } })
      })
      await statusFilter.selectOption('archived')
      await ctx.open('示例存档')
      await button(p, '当前会话更多操作').click()
      await button(menu, '展开全部操作').click()
      await button(menu, '永久删除').click()
      const d = p.getByRole('dialog', { name: '永久删除会话' })
      const confirm = button(d, '确认删除')
      const fail = d.getByRole('alert').filter({ hasText: /检查失败/ })
      await confirm.waitFor()
      assert.equal(checks.length, 0)
      for (let n = 0; n < inputs.length; n++) {
        await button(d, n ? '复查占用' : '检查占用').click()
        if (n === inputs.length - 1) break
        await fail.waitFor()
        // CHECK proof-early-life-invalid-diagnostic
        assert.equal(await confirm.count(), 0)
      }
      await d.getByText(/未发现占用/).waitFor()
      // CHECK proof-early-life-diagnostic-query
      assert.deepEqual(checks, Array(inputs.length).fill({ archived: 'true', epoch: 'west-epoch' }))
      assert.equal(await fail.count(), 0)
      assert.equal(await confirm.count(), 1)
      assert.deepEqual(lifecycleWrites, [])
    },
    desk,
    (ctx) => ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-1', '示例存档') }),
  ))

test('fork, active, ephemeral or partial dependency descriptions never enable joint removal', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    const side = {
      threadId: 'side',
      relation: 'attached',
      persistent: true,
      status: 'notLoaded',
      canInclude: true,
    }
    const block = { items: [side], truncated: false, activeReferenceCount: 0, reason: 'attached_dependency' }
    const alternatives = [
      { relation: 'fork' },
      { status: 'active' },
      { status: 'idle' },
      { persistent: false },
      { canInclude: false },
    ]
    window.views = alternatives.map((v) => ({ ...block, items: [{ ...side, ...v }] }))
    window.views.push({ ...block, truncated: true }, { ...block, reason: 'fork_dependency' }, block)
    await window.mount('DeleteCheck.vue', {
      busy: false,
      threadId: 'main',
      inspect: async () => window.views.shift(),
    })
  })
  const section = p.getByRole('region', { name: '会话占用检查' })
  const retry = button(section, '复查占用')
  const review = button(section, '核对删除范围')
  const box = section.getByRole('checkbox')
  for (let i = 0; i < 7; i++) {
    await section.getByRole('status').waitFor()
    // CHECK proof-early-life-dependencies
    assert.equal(await box.count(), 0)
    assert.equal(await review.count(), 0)
    await retry.click()
  }
  await box.check()
  await review.click()
  await button(section, '确认删除主会话及 1 个侧聊').waitFor()
  await patch(p, { blocked: true })
  // CHECK proof-early-life-revoke
  assert.equal(await button(section, '确认删除主会话及 1 个侧聊').count(), 0)
  assert.equal(await box.count(), 0)
  await patch(p, { blocked: false })
  assert.equal(await review.count(), 0)
})

test('diagnostic cancellation revokes held reads and only a safe positive integer is displayed', async (t) => {
  const p = await component(t)
  const proof = await p.evaluate(async () => {
    const { deleteBlockMessage } = await import('/src/domain/lifecycle.ts')
    const reads = []
    await window.mount('DeleteCheck.vue', {
      busy: false,
      threadId: 'main',
      inspect: (signal) => new Promise((resolve) => reads.push({ signal, resolve })),
    })
    const show = () => document.querySelector('.delete-check').innerText
    const data = { items: [], activeReferenceCount: 0, truncated: false, reason: null }
    window.props.blocked = true
    await Vue.nextTick()
    reads[0].resolve(data)
    await new Promise(requestAnimationFrame)
    const blocked = show()
    window.props.blocked = false
    await Vue.nextTick()
    document.querySelector('.delete-check button').click()
    window.mountedApp.unmount()
    reads[1].resolve(data)
    await Vue.nextTick()
    const labels = [null, 0, -2, 1.5, Number.MAX_SAFE_INTEGER + 1, 2].map((activeReferenceCount) =>
      deleteBlockMessage({ reason: 'active_references', activeReferenceCount }).includes('已核验活跃引用'),
    )
    return { blocked, aborted: reads.map((x) => x.signal.aborted), labels }
  })
  // CHECK proof-early-life-diagnostic-abort
  assert.deepEqual(proof.aborted, [true, true])
  assert.doesNotMatch(proof.blocked, /未发现占用|确认删除/)
  // CHECK proof-early-life-reference
  assert.deepEqual(proof.labels, [false, false, false, false, false, true])
})

test('batch preference writes keep unselected ids, captured message versions and the current revision', () =>
  workbench(
    async ({ page: p, preferences, lifecycleWrites }) => {
      await start(p).click()
      const options = action(p)
      const mine = choice(p, '项目 A'),
        other = choice(p, '项目 B')
      assert.equal(await options.inputValue(), 'pin')
      // CHECK proof-early-life-no-batch-scope
      assert.ok(await button(p, '全选').isDisabled())
      for (const kind of ['pin', 'unpin', 'seen']) {
        await options.selectOption(kind)
        const before = preferences.east.revision
        await mine.check()
        // CHECK proof-early-life-preference-scope
        assert.ok(await other.isDisabled())
        assert.equal(await p.locator('.thread-entry input:checked').count(), 1)
        await button(p, '清空').click()
        assert.equal(await options.inputValue(), kind)
        assert.equal(await mine.isChecked(), false)
        await mine.check()
        const [result] = await Promise.all([
          p.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().includes('/east/preferences')),
          button(p, '确认（1）').click(),
        ])
        const body = result.request().postDataJSON()
        await p.locator('.thread-entry input:checked').first().waitFor({ state: 'detached' })
        // CHECK proof-early-life-batch-pref-write
        assert.equal(body.revision, before)
        assert.deepEqual(body.data.pins, kind === 'pin' ? ['shared', 'hidden'] : ['hidden'])
        assert.deepEqual(
          body.data.seen,
          kind === 'seen' ? { hidden: 'legacy', shared: 'version' } : { hidden: 'legacy' },
        )
      }
      assert.equal(lifecycleWrites.length, 0)
    },
    desk,
    (ctx) => {
      ctx.preferences.east.data.pins = ['hidden']
      ctx.preferences.east.data.seen = { hidden: 'legacy' }
      ctx.a.lastAgentVersion = 'version'
    },
  ))

test('batch status panels show newest first, summarize reviewed and unresolved rows separately and never replay on reopening', () =>
  workbench(
    async ({ page: p }) => {
      const posts = []
      const build = (post) => ({
        targetId: 'west',
        epoch: 'west-epoch',
        batchId: post.batchId,
        action: 'archive',
        items: post.items.map((item, i) => ({
          ...item,
          state: i ? 'unknown' : 'pending',
          reviewed: i === 1,
        })),
      })
      await p.route('**/targets/west/batch', (r) => {
        const post = r.request().postDataJSON()
        posts.push(post)
        return r.fulfill({ json: build(post) })
      })
      await p.route('**/targets/west/batches/*', (r) => {
        const post = posts.find((x) =>
          r
            .request()
            .url()
            .endsWith('/' + x.batchId),
        )
        return r.fulfill({ json: build(post) })
      })
      await start(p).click()
      await action(p).selectOption('archive')
      for (const i of [0, 2]) {
        await choice(p, '候选 ' + i).check()
        await choice(p, '候选 ' + (i + 1)).check()
        await button(p, '确认归档 2 项').click()
        await reports(p)
          .nth(i / 2)
          .waitFor()
        await reports(p)
          .first()
          .getByText(/已人工核对 1/)
          .waitFor()
      }
      const regions = reports(p)
      const panels = () =>
        regions.evaluateAll((list) =>
          list.map((el) => ({
            id: el.querySelector('code').textContent,
            summary: el.querySelector('[role=status]').textContent.trim().replace(/\s+/g, ' '),
            ids: [...el.querySelectorAll('li code')].map((code) => code.textContent),
          })),
        )
      // CHECK proof-early-life-batch-summary
      assert.deepEqual(
        await panels(),
        [...posts].reverse().map((post) => ({
          id: post.batchId,
          summary: '已确认 0 · 已拒绝 0 · 已跳过 0 · 待核对 1 · 已人工核对 1',
          ids: [post.items[0].operationId],
        })),
      )
      await close(p).click()
      await gone(regions.first())
      await start(p).click()
      await action(p).selectOption('archive')
      // CHECK proof-early-life-batch-close
      assert.deepEqual(
        (await panels()).map((panel) => panel.id),
        posts.map((x) => x.batchId).reverse(),
      )
      assert.equal(await p.locator('.thread-entry input:checked').count(), 0)
      assert.equal(posts.length, 2)
      await action(p).selectOption('delete')
      await p.getByText(/永久删除会话及其派生会话历史，操作不可撤销/).waitFor()
      // CHECK proof-early-life-batch-action
      assert.equal(await regions.count(), 0)
      assert.equal(posts.length, 2)
    },
    desk,
    (ctx) => {
      for (let i = 0; i < 4; i++)
        ctx.created.push({ target: 'west', thread: ctx.row('created-' + i, '候选 ' + i) })
    },
    { expectedRows: 7 },
  ))

test('a batch rechecks eligibility, identity and permission after the authorization read', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    const identity = { principalId: 'demo', workspaceId: 'space', deviceId: 'client' }
    let store,
      kind,
      gate,
      reads = 0,
      writes = 0,
      ready = true,
      eligible = true,
      current = true
    const rows = ['a', 'b'].map((threadId) => ({ target: 'test', epoch: 'one', threadId }))
    const app = Vue.createApp({
      setup() {
        store = useLifecycle(
          {
            lifecycleBatchLimit: 20,
            readLifecyclePermissions: () => {
              reads++
              return gate.promise
            },
            submitLifecycleBatch: () => {
              writes++
              throw Error('unexpected')
            },
          },
          identity,
          () => ready,
          () => true,
          () => true,
          () => {},
          () => null,
        )
        return () => null
      },
    })
    app.mount('#app')
    const errors = []
    for (kind of ['permission', 'selection', 'identity', 'eligibility']) {
      gate = Promise.withResolvers()
      ready = eligible = current = true
      const request = store.submitBatch(
        rows,
        'archive',
        false,
        () => current,
        (row) => eligible || row.threadId === 'a',
      )
      ready = kind !== 'identity'
      current = kind !== 'selection'
      eligible = kind !== 'eligibility'
      gate.resolve({ manage: kind !== 'permission' })
      try {
        await request
      } catch (e) {
        errors.push(e.message)
      }
    }
    const waiting = store.pendingOperations.value.length
    app.unmount()
    return { errors, waiting, reads, writes }
  })
  // CHECK proof-early-life-batch-preflight
  assert.deepEqual(result, {
    errors: Array(4).fill('权限、会话或连接已变化。'),
    waiting: 0,
    reads: 4,
    writes: 0,
  })
})

test('after a reconnect only an explicit permission check allows a read of the old batch and preserves its original epoch and item order', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useLifecycle } = await import('/src/workspace/lifecycleStore.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const identity = { principalId: 'demo', workspaceId: 'space', deviceId: 'client' }
    const key = operationStorageKey(identity, 'lifecycle')
    const entries = ['second', 'first'].map((id) => ({
      target: 'test',
      epoch: 'old',
      threadId: id,
      id: 'op-' + id,
      batchId: 'batch',
      action: 'archive',
    }))
    sessionStorage.setItem(key, JSON.stringify(entries))
    const reads = [],
      epochs = []
    let store,
      allowed = false
    const app = Vue.createApp({
      setup() {
        store = useLifecycle(
          {
            readLifecyclePermissions: async (scope) => {
              epochs.push(scope.epoch)
              return { manage: allowed }
            },
            readLifecycleBatch: async (batch) => {
              reads.push([batch.batchId, batch.epoch, batch.items.map((v) => v.operationId)])
              return batch.items.map((v) => ({
                threadId: v.threadId,
                id: v.operationId,
                batchId: 'batch',
                state: 'confirmed',
                reviewed: false,
              }))
            },
          },
          identity,
          () => true,
          () => true,
          (scope) => scope.epoch === 'new',
          () => {},
          (target) => ({ target, epoch: 'new' }),
        )
        return () => null
      },
    })
    app.mount('#app')
    const original = store.batches.value.get('batch')
    await store.checkBatch('batch')
    const denied = [reads.length, store.pendingOperations.value.length]
    allowed = true
    await store.checkBatch('batch')
    const final = [store.pendingOperations.value.length, original.batch.epoch]
    app.unmount()
    return { epochs, reads, denied, final }
  })
  // CHECK proof-early-life-batch-old
  assert.deepEqual(result, {
    epochs: ['new', 'new'],
    reads: [['batch', 'old', ['op-second', 'op-first']]],
    denied: [0, 2],
    final: [0, 'old'],
  })
})

test('workspace retires only the intended row and removes drafts, outgoing history and refreshes preferences only on deletion', async (t) => {
  const p = await component(t)
  await p.route('**/api/v2/appearance', (r) => r.fulfill({ json: { revision: 0, settings: null } }))
  const result = await p.evaluate(async () => {
    const target = { target: 'east', threadId: 'one', epoch: 'first' }
    const second = { ...target, threadId: 'two' },
      other = { ...target, target: 'west' },
      old = { ...target, epoch: 'old' }
    const membership = [target, second, other, old]
    const identity = { principalId: 'test', workspaceId: 'demo', deviceId: 'fixture' }
    const pref = []
    const adapter = {
      listEnvironments: async () => [],
      subscribe: () => ({ close() {}, selectTranscript() {} }),
      readPreferences: async (s) => {
        pref.push([s.target, s.threadId, s.epoch])
        return {
          ...s,
          scope: 'account',
          revision: 1,
          writable: true,
          data: { pins: [], manualOrder: [], seen: {} },
        }
      },
    }
    await window.mount('workspace/SessionWorkspace.vue', {
      identity,
      adapter,
      manageThreads: true,
      deleteThreads: true,
      identityCurrent: () => true,
      identityWriteReady: () => true,
      verifySensitive: async () => true,
      revalidateRecovery: async () => true,
    })
    await new Promise(requestAnimationFrame)
    const w = window.mountedApp._instance.subTree.component.setupState
    const forget = w.reader.forget,
      reset = w.reader.reset,
      events = []
    w.reader.forget = (s) => {
      events.push('forget ' + s.target + ' ' + s.epoch + ' ' + s.threadId)
      return forget(s)
    }
    w.reader.reset = () => {
      events.push('reset')
      return reset()
    }
    const page = (scope) => ({
      kind: 'ready',
      page: {
        target: scope.target,
        epoch: scope.epoch,
        label: scope.target,
        loadedIds: ['one', 'two'],
        loadedComplete: true,
        nextCursor: null,
        rows: ['one', 'two'].map((id) => ({ id, title: id, cwd: 'sample', status: 'idle', flags: [] })),
      },
    })
    const results = {}
    for (const action of ['rename', 'archive', 'unarchive', 'delete']) {
      w.catalog = [page(target), page(other), page(old)]
      w.selected = target
      w.outgoing = membership.map((scope) => ({ scope }))
      for (const s of membership) w.drafts.updateDraft(s.target, s.epoch, s.threadId, 'sample')
      events.length = 0
      w.applyLifecycleResult(target, action)
      results[action] = {
        effects: [...events],
        rows: w.catalog.map((i) => i.page.rows.map((r) => r.id)),
        drafts: membership.map((scope) => w.drafts.draft(scope)),
        outgoing: w.outgoing.map((r) => [r.scope.target, r.scope.epoch, r.scope.threadId]),
        preferenceReads: [...pref],
      }
    }
    window.mountedApp.unmount()
    return results
  })
  // CHECK proof-early-life-rename-keeps
  assert.deepEqual(result.rename.effects, [])
  assert.deepEqual(result.rename.rows, Array(3).fill(['one', 'two']))
  for (const name of ['archive', 'unarchive', 'delete']) {
    const state = result[name]
    // CHECK proof-early-life-retire-row
    assert.deepEqual(state.effects, ['forget east first one', 'reset'])
    assert.deepEqual(state.rows, [['two'], ['one', 'two'], ['one', 'two']])
    if (name !== 'delete') {
      assert.deepEqual(state.drafts, Array(4).fill('sample'))
      assert.deepEqual(state.preferenceReads, [])
      assert.equal(state.outgoing.length, 4)
    }
  }
  // CHECK proof-early-life-retire-outgoing
  assert.deepEqual(result.delete.outgoing, [
    ['east', 'first', 'two'],
    ['west', 'first', 'one'],
    ['east', 'old', 'one'],
  ])
  assert.deepEqual(result.delete.drafts, ['', 'sample', 'sample', 'sample'])
  assert.deepEqual(result.delete.preferenceReads, [['east', 'one', 'first']])
})

test('batch receipt validation binds order, targets, action, row operation, known states and review flag', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { batchResults } = await import('/src/adapters/operationReceipts.ts')
    const items = ['one', 'two'].map((id) => ({
      threadId: id,
      operationId: 'op-' + id,
      state: 'confirmed',
      reviewed: false,
    }))
    const batch = { target: 'west', epoch: 'one', batchId: 'batch', action: 'archive', items }
    const reply = { ...batch, targetId: 'west' }
    const wrong = [
      { targetId: 'east' },
      { epoch: 'other' },
      { batchId: 'old' },
      { action: 'delete' },
      { items: null },
      { items: [items[0]] },
      { items: [items[1], items[0]] },
      ...[{ operationId: 'other' }, { threadId: 'other' }, { state: 'missing' }, { reviewed: null }].map(
        (change) => ({ items: [items[0], { ...items[1], ...change }] }),
      ),
    ]
    const failures = wrong.map((fields) => {
      try {
        batchResults(batch, { ...reply, ...fields })
        return 'accepted'
      } catch (e) {
        return e.message
      }
    })
    return { failures, ids: batchResults(batch, reply).map((r) => r.id) }
  })
  // CHECK proof-early-life-batch-invalid
  assert.deepEqual(result.failures, [
    ...Array(9).fill('批量操作结果范围不匹配，请核对原操作。'),
    '批量回执状态无法核验。',
    '批量回执不完整。',
  ])
  assert.deepEqual(result.ids, ['op-one', 'op-two'])
})

test('pending management receipt blocks repeated lifecycle writes and renders the final scope-specific verdict', async (t) => {
  const p = await component(t)
  for (const state of ['confirmed', 'rejected']) {
    await p.evaluate(async (state) => {
      const { useSessionManagement } = await import('/src/workspace/sessionManagementStore.ts')
      const row = {
        target: 'west',
        threadId: 'item',
        epoch: 'old',
        label: 'west',
        loaded: true,
        thread: { id: 'item', title: '示例会话', status: 'idle', flags: [] },
      }
      const pending = Vue.ref([{ id: 'sample-id' }])
      const owner = Vue.effectScope()
      let store
      window.owner = owner
      window.reads = []
      store = owner.run(() =>
        useSessionManagement({
          archived: Vue.ref(false),
          selected: Vue.ref(row),
          current: Vue.ref(row),
          currentRow: () => row,
          lifecycleScopeAvailable: () => true,
          identityCurrent: () => true,
          canManage: () => true,
          canDelete: () => true,
          lifecycle: {
            busy: Vue.ref(false),
            pendingFor: () => pending.value,
            inspect: async (subject) => {
              window.reads.push([subject.target, subject.epoch, subject.threadId])
              pending.value = []
              return [{ id: 'sample-id', state }]
            },
          },
          schedule: () => {},
        }),
      )
      store.openManagement(row, null)
      await window.mount('workspace/SessionManagement.vue', {
        mobile: true,
        favorites: [],
        order: [...(await import('/src/appearance.ts')).SESSION_ACTIONS],
        saveMenu: async () => false,
        settingsReady: true,
        settingsBusy: false,
        settingsError: '',
        muted: false,
        thread: row.thread,
        environment: row.target,
        archived: false,
        busy: false,
        notice: '',
        error: '',
        canInspect: true,
        canCopy: true,
        actions: store.managementActions.value,
        pending: store.managementPending.value,
        onCheck: async () => {
          await store.checkManagement()
          Object.assign(window.props, {
            pending: store.managementPending.value,
            notice: store.managementNotice.value,
            error: store.managementError.value,
          })
        },
      })
    }, state)
    const check = button(p, '核对管理操作')
    await p.getByText('sample-id', { exact: true }).waitFor()
    // CHECK proof-early-life-menu-pending
    assert.ok((await button(p, '重命名').isDisabled()) && (await button(p, '永久删除').isDisabled()))
    await check.click()
    await p
      .getByText(state === 'confirmed' ? '后台已确认操作。' : '后台未执行该操作。', { exact: true })
      .waitFor()
    // CHECK proof-early-life-menu-final
    assert.deepEqual(await p.evaluate(() => window.reads), [['west', 'old', 'item']])
    assert.ok((await button(p, '重命名').isEnabled()) && (await button(p, '永久删除').isEnabled()))
    assert.equal(await check.count(), 0)
    await p.evaluate(() => window.owner.stop())
  }
})
