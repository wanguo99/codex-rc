import { test, assert, component, button, field, patch, emitted } from './harness.mjs'
import { workbench, gone } from './workbench.mjs'

const desktop = { holdVersions: () => true }
const sample = (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '示例窗口') })

test('non-recursive confirmed deletion after diagnostics with zero verified references', () =>
  workbench(
    async ({ page: p, sessionRow, lifecycleWrites }) => {
      let release
      const gate = new Promise((resolve) => {
        release = resolve
      })
      await p.route('**/threads/created-1/delete-diagnostics?*', async (r) => {
        await gate
        return r.fulfill({
          json: {
            targetId: 'west',
            threadId: 'created-1',
            epoch: 'west-epoch',
            reason: null,
            activeReferenceCount: 0,
            truncated: false,
            items: [],
          },
        })
      })
      const e = sessionRow('示例窗口')
      await e.locator('.row-more').click()
      await button(e, '删除').click()
      const d = p.getByRole('dialog', { name: '永久删除会话' })
      await button(d, '检查占用').click()
      try {
        // CHECK life-delete-loading
        await d.getByText('正在检查占用…').waitFor()
        assert.ok(await button(d, '复查占用').isDisabled())
        assert.equal(await button(d, '确认删除').count(), 0)
      } finally {
        release()
      }
      // CHECK life-delete-ordinary
      await d.getByText(/未发现占用/).waitFor()
      await button(d, '确认删除').click()
      await gone(e)
      assert.equal(lifecycleWrites.length, 1)
      assert.equal(lifecycleWrites[0].body.confirmId, 'created-1')
      assert.ok(!Object.hasOwn(lifecycleWrites[0].body, 'savedSideChatIds'))
    },
    desktop,
    sample,
    { expectedRows: 4 },
  ))

test('all related IDs must be distinct, explicit and unloaded, unknown count is never zero', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    const side = (id) => ({
      threadId: id,
      relation: 'attached',
      persistent: true,
      status: 'notLoaded',
      canInclude: true,
    })
    window.side = side
    window.reply = {
      items: [side('one'), side('two')],
      truncated: false,
      activeReferenceCount: 0,
      reason: 'attached_dependency',
    }
    await window.mount(
      'DeleteCheck.vue',
      { busy: false, threadId: 'main', inspect: async () => structuredClone(window.reply) },
      {},
      ['confirm'],
    )
  })
  const boxes = p.getByRole('checkbox'),
    review = button(p, '核对删除范围')
  await boxes.first().check()
  await boxes.last().check()
  await boxes.first().uncheck()
  // CHECK life-uncheck
  assert.ok(await review.isDisabled())
  await patch(p, { blocked: true })
  await gone(boxes.first())
  await patch(p, { blocked: false })
  for (const [items, count] of [
    [['one', 'one'], 0],
    [['main'], 0],
    [['one'], null],
    [['two'], 1],
    [[], 0],
  ]) {
    await p.evaluate(
      ([ids, count]) => {
        window.reply.items = ids.map(window.side)
        window.reply.activeReferenceCount = count
      },
      [items, count],
    )
    await button(p, '复查占用').click()
    await p.getByText(/关联会话依赖/).waitFor()
    // CHECK life-unsafe-id
    assert.equal(await boxes.count(), 0)
    assert.equal(await review.count(), 0)
  }
  const reasons = {
    active_references: '仍在其他地方使用',
    occupied_elsewhere: '关联会话正被其他地方使用',
    fork_dependency: '其他分支',
    unverifiable: '无法完整核对',
    other: '无法完整核对',
  }
  for (const [reason, label] of Object.entries(reasons)) {
    await p.evaluate((r) => {
      window.reply.reason = r
      window.reply.activeReferenceCount = null
    }, reason)
    await button(p, '复查占用').click()
    // CHECK life-delete-reasons
    await p.getByRole('status').filter({ hasText: label }).waitFor()
    assert.doesNotMatch(await p.getByRole('status').innerText(), /已核验活跃引用/)
    assert.equal(await button(p, '确认删除').count(), 0)
  }
  await p.evaluate(() =>
    Object.assign(window.reply, {
      items: [
        { threadId: 'main', relation: 'self', status: 'idle' },
        { threadId: 'desc', relation: 'descendant', status: 'active' },
      ],
    }),
  )
  await button(p, '复查占用').click()
  // CHECK life-relations
  await p.getByText(/当前会话 · 已加载/).waitFor()
  await p.getByText(/派生会话 · 运行中/).waitFor()
  await p.getByText(/请等待任务结束/).waitFor()
  assert.deepEqual(await emitted(p), [])
})

test('review pending manual resume after dropped response, once and only once', () =>
  workbench(async ({ page: p, open, commandRecords, commandWrites }) => {
    await button(p, /加载更多会话/).click()
    await open('历史项目')
    let posted = 0,
      record
    await p.route('**/threads/older-id/resume', async (r) => {
      posted++
      record = {
        action: 'resume',
        targetId: 'west',
        threadId: 'older-id',
        operationId: r.request().postDataJSON().operationId,
        state: 'unknown',
        reviewed: false,
      }
      commandRecords.push(record)
      await r.abort()
    })
    await button(p, '恢复会话').click()
    const check = button(p, '核对恢复操作')
    await check.waitFor()
    // CHECK life-restore-check
    await p.locator('.reader-lifecycle .receipt-id').filter({ hasText: record.operationId }).waitFor()
    await check.click()
    assert.ok(await button(p, '恢复会话').isDisabled())
    record.state = 'confirmed'
    await check.click()
    await gone(check)
    assert.equal(posted, 1)
    assert.equal(commandWrites.length, 0)
  }, desktop))

test('batch check enforces single target and capacity, with pending, submitted and reviewed labels', () =>
  workbench(
    async ({ page: p, deviceFilter, statusFilter }) => {
      await deviceFilter.selectOption('west')
      await button(p, '批量管理').click()
      const action = field(p, '批量操作')
      await action.selectOption('archive')
      await button(p, '全选').click()
      // CHECK life-batch-limit
      assert.equal(await p.locator('.thread-entry input:checked').count(), 20)
      assert.equal(await p.locator('.thread-entry input:disabled').count(), 2)
      await button(p, '清空').click()
      assert.equal(await p.locator('.thread-entry input:checked').count(), 0)
      const first = p.locator('.thread-entry input').first()
      await first.check()
      await first.uncheck()
      assert.equal(await p.locator('.thread-entry input:checked').count(), 0)
      await first.check()
      await statusFilter.selectOption('archived')
      await p.waitForFunction(() => document.querySelector('[aria-label=批量操作]').value === 'unarchive')
      await statusFilter.selectOption('all')
      // CHECK life-batch-reset
      assert.equal(await action.inputValue(), 'archive')
      assert.equal(await p.locator('.thread-entry input:checked').count(), 0)
      await deviceFilter.selectOption('west')
      for (let i = 0; i < 4; i++) await p.locator('.thread-entry input').nth(i).check()
      let post,
        reads = 0,
        writes = 0,
        release
      const gate = new Promise((resolve) => {
        release = resolve
      })
      const payload = () => ({
        batchId: post.batchId,
        epoch: post.connectionEpoch,
        targetId: 'west',
        action: post.action,
        items: post.items.map(({ threadId, operationId }, i) => ({
          threadId,
          operationId,
          reviewed: i === 3,
          state: ['pending', 'submitting', 'awaiting_confirmation', 'unknown'][i],
        })),
      })
      await p.route('**/targets/west/batch', async (r) => {
        writes++
        post = r.request().postDataJSON()
        await gate
        await r.fulfill({ json: payload() })
      })
      let broken = true
      await p.route('**/targets/west/batches/*', (r) => {
        reads++
        return broken
          ? r.fulfill({ status: 404, json: { detail: 'fixture' } })
          : r.fulfill({ json: payload() })
      })
      await button(p, '确认归档 4 项').click()
      try {
        // CHECK life-batch-busy
        await p.getByText('正在处理所选会话…').waitFor()
        assert.ok(await action.isDisabled())
        assert.ok(await button(p, '关闭批量管理').isDisabled())
      } finally {
        release()
      }
      const results = p.getByRole('region', { name: '批量操作结果' })
      for (const label of ['尚未开始', '提交中', '等待确认', '结果未知 · 已人工核对']) {
        // CHECK life-batch-states
        await results.locator('li').filter({ hasText: label }).waitFor()
      }
      assert.equal(await results.locator('li code').count(), 3)
      await button(results, '核对批次').click()
      // CHECK life-batch-error
      await results.getByRole('alert').waitFor()
      broken = false
      await button(results, '核对批次').click()
      await gone(results.getByRole('alert'))
      assert.ok(reads >= 2)
      assert.equal(writes, 1)
    },
    desktop,
    (ctx) => {
      for (let i = 0; i < 21; i++)
        ctx.created.push({ target: 'west', thread: ctx.row('created-' + i, '候选 ' + i) })
    },
    { expectedRows: 24 },
  ))

test('batch pin, unpin and read use shared preferences, selecting another device clears rows', () =>
  workbench(async ({ page: p, preferences, deviceFilter, lifecycleWrites }) => {
    await button(p, '批量管理').click()
    const select = field(p, '批量操作')
    for (const action of ['pin', 'unpin', 'seen']) {
      await select.selectOption(action)
      await field(p, '选择会话 项目 A').check()
      const peer = field(p, '选择会话 项目 B')
      assert.ok(await peer.isDisabled())
      await button(p, '全选').click()
      await Promise.all([
        p.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().includes('/east/preferences')),
        button(p, '确认（2）').click(),
      ])
      await p.locator('.thread-entry input:checked').first().waitFor({ state: 'detached' })
      // CHECK life-batch-prefs
      assert.deepEqual(preferences.east.data.pins.sort(), action === 'pin' ? ['auxiliary-id', 'shared'] : [])
      if (action === 'seen')
        assert.deepEqual(Object.keys(preferences.east.data.seen).sort(), ['auxiliary-id', 'shared'])
    }
    await field(p, '选择会话 项目 A').check()
    await deviceFilter.selectOption('west')
    await deviceFilter.selectOption('east')
    // CHECK life-batch-scope
    assert.equal(await p.locator('.thread-entry input:checked').count(), 0)
    assert.equal(lifecycleWrites.length, 0)
  }, desktop))

test('only target is preselected, losing all targets while open clears prior choice', () =>
  workbench(
    async ({ page: p, targets, versions, publish }) => {
      await button(p, '新建会话').click()
      const fieldTarget = field(p, '新建会话连接')
      // CHECK life-targets
      assert.equal(await fieldTarget.inputValue(), 'east')
      targets.splice(0)
      delete versions.east
      publish()
      await p.getByText('暂无可用连接。', { exact: true }).waitFor()
      assert.ok(await button(p, '创建会话').isDisabled())
    },
    {},
    (ctx) => {
      ctx.targets.splice(1)
      delete ctx.versions.west
    },
    { expectedRows: 2 },
  ))

test('a late verified creation reopens the thread without late title or model mutations', () =>
  workbench(async ({ page: p, controls, surfaceCreated, lifecycleWrites, settingsWrites, commandWrites }) => {
    controls.loseCreation = true
    await button(p, '新建会话').click()
    await field(p, '新建会话连接').selectOption('west')
    await field(p, '初始模型').selectOption('fixture-next')
    await field(p, '会话名（可选）').fill('不会重放的名称')
    await button(p, '工作目录').click()
    await button(p, '加载更多目录').click()
    await p.getByRole('radio', { name: /west-page-two/ }).check()
    await button(p, '选择此目录').click()
    await button(p, '创建会话').click()
    await p.getByText('操作结果待核对', { exact: true }).waitFor()
    surfaceCreated(controls.pendingCreation)
    await button(p, '核对新建操作').click()
    await p.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
    // CHECK life-late
    assert.equal(lifecycleWrites.length, 1)
    assert.deepEqual(settingsWrites, [])
    assert.deepEqual(commandWrites, [])
  }, desktop))

test('archive menu exits through separate close, cancel, backdrop and Escape paths', () =>
  workbench(
    async ({ page: p, statusFilter, menu, lifecycleWrites, open }) => {
      await statusFilter.selectOption('archived')
      await open('归档窗口')
      await button(p, '当前会话更多操作').click()
      const d = p.getByRole('dialog', { name: '恢复归档', exact: true })
      for (const exit of ['cancel', 'escape', 'backdrop', 'close']) {
        await button(menu, '展开全部操作').click()
        await button(menu, '恢复归档').click()
        const cancel = button(d, '取消')
        await cancel.waitFor()
        assert.match(await d.innerText(), /不会自动开始任务/)
        if (exit === 'cancel') await cancel.click()
        if (exit === 'escape') await cancel.press('Escape')
        if (exit === 'backdrop') await p.mouse.click(3, 3)
        if (exit === 'close') await d.getByTitle('关闭', { exact: true }).click()
        // CHECK life-unarchive-close
        await menu.waitFor()
        assert.equal(lifecycleWrites.length, 0)
      }
      await button(menu, '展开全部操作').click()
      await button(menu, '永久删除').click()
      await p
        .getByRole('dialog', { name: '永久删除会话', exact: true })
        .getByText(/不可撤销/)
        .waitFor()
      // CHECK life-archived-delete
      assert.equal(lifecycleWrites.length, 0)
    },
    desktop,
    (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('created-1', '归档窗口'), archived: true }),
  ))

test('temporary batch pin stays in the verified connection', () =>
  workbench(
    async ({ page: p, preferenceWrites, sessionRow }) => {
      await button(p, '批量管理').click()
      await field(p, '选择会话 项目 A').check()
      // CHECK life-pref-temporary
      await p.getByText('会话偏好仅在本次连接中保留。', { exact: true }).waitFor()
      await button(p, '确认（1）').click()
      await sessionRow('项目 A').getByTitle('已置顶').waitFor()
      assert.equal(preferenceWrites.length, 0)
    },
    desktop,
    (ctx) => {
      ctx.preferences.east.scope = null
      ctx.preferences.east.writable = false
    },
  ))

test('batch preference capacity, duplicate IDs and null response version', async (t) => {
  const p = await component(t)
  const verdicts = await p.evaluate(async () => {
    const { applyBatch } = await import('/src/sessionSelection.ts')
    const rows = (n) => Array.from({ length: n }, (_, i) => ({ id: String(i) }))
    const base = { pins: [], seen: {}, manualOrder: [] }
    const outcomes = []
    for (const [data, action, threads] of [
      [base, 'pin', []],
      [base, 'pin', rows(101)],
      [{ ...base, pins: rows(100).map((v) => v.id) }, 'pin', [{ id: 'new' }]],
      [{ ...base, seen: Object.fromEntries(rows(2000).map((v) => [v.id, v.id])) }, 'seen', [{ id: 'new' }]],
    ]) {
      try {
        applyBatch(data, threads, action)
        outcomes.push('accepted')
      } catch (error) {
        outcomes.push(error.message)
      }
    }
    return [
      outcomes,
      applyBatch(base, rows(100), 'pin').pins.length,
      applyBatch(base, [{ id: 'a' }, { id: 'a' }], 'seen').seen,
    ]
  })
  // CHECK life-pref-limit
  assert.deepEqual(
    verdicts[0].map((s) => s.slice(0, 3)),
    ['请选择', '请选择', '超过共', '超过共'],
  )
  assert.equal(verdicts[1], 100)
  assert.deepEqual(verdicts[2], { a: null })
})
