import { test, assert, active, button, field, component, emitted, patch } from './harness.mjs'
import { tick, gone, workbench } from './workbench.mjs'

const id = 'aaaa1111-bbbb-2222-cccc-3333dddd4444'
const code = id.toUpperCase().replaceAll('-', '')
const open = async (t) => {
  const p = await component(t)
  await p.evaluate(async (id) => {
    window.reads = []
    window.canceled = 0
    window.reviews = []
    window.records = []
    window.pending = []
    window.locals = []
    window.waiting = false
    window.more = null
    window.broken = ''
    window.done = () => window.pending.shift()?.()
    const known = () => window.locals
    const loadPage = async (target, query, signal) => {
      signal.addEventListener('abort', () => {
        window.canceled++
      })
      window.reads.push([target, query])
      const items = window.records.filter((item) => item.target === target)
      if (window.waiting) await new Promise((resolve) => window.pending.push(resolve))
      if (window.broken) throw Error(window.broken)
      return { items, nextCursor: window.more }
    }
    const review = async (item) => {
      window.reviews.push(item.id)
      await new Promise((resolve) => window.pending.push(resolve))
      if (window.broken) throw Error(window.broken)
      return { ...item, reviewed: true }
    }
    window.sample = {
      target: 'east',
      id,
      threadId: 'fixture',
      reviewed: false,
      state: 'unknown',
      action: 'message',
    }
    await window.mount(
      'workspace/OperationHistoryPanel.vue',
      {
        targets: [
          { target: 'east', label: '东' },
          { target: 'west', label: '西' },
        ],
        initialTarget: 'east',
        initialThread: 'fixture',
        loadPage,
        known,
        review,
      },
      {},
      ['close'],
    )
  }, id)
  await p.getByText('暂无操作记录。').waitFor()
  const reads = () => p.evaluate(() => JSON.parse(JSON.stringify(window.reads)))
  const refresh = button(p, '刷新操作记录'),
    target = field(p, '操作记录连接'),
    filter = field(p, '操作状态')
  const close = button(p, '关闭操作记录'),
    only = field(p, '仅当前会话'),
    input = field(p, '操作 ID')
  const rows = p.locator('.operation-history-item')
  const lookup = button(p, '按 ID 查询')
  return { p, reads, refresh, target, filter, close, only, input, lookup, rows }
}

test('operation history state options, thread and target changes, revocation of the selected target', async (t) => {
  const { p, target, filter, refresh, reads, only, input } = await open(t)
  // CHECK review-scope
  assert.deepEqual(await reads(), [['east', { threadId: 'fixture' }]])
  await only.uncheck()
  assert.deepEqual((await reads()).at(-1), ['east', {}])
  await only.check()
  for (const state of ['submitting', 'awaiting_confirmation', 'confirmed', 'rejected', 'unknown', '']) {
    await filter.selectOption(state)
    // CHECK review-state-select
    assert.deepEqual((await reads()).at(-1), ['east', { threadId: 'fixture', ...(state ? { state } : {}) }])
  }
  const count = (await reads()).length
  await input.fill('invalid')
  await target.selectOption('')
  await gone(input)
  assert.ok(await refresh.isDisabled())
  // CHECK review-empty
  assert.equal((await reads()).length, count)
  await target.selectOption('west')
  assert.equal(await input.inputValue(), '')
  assert.equal(await only.count(), 0)
  assert.deepEqual((await reads()).at(-1), ['west', {}])
  await patch(p, { targets: [{ target: 'east', label: '东' }] })
  // CHECK review-fallback
  assert.ok(await only.isChecked())
  assert.equal(await target.inputValue(), 'east')
  await patch(p, { targets: [] })
  await gone(input)
  assert.equal(await target.inputValue(), '')
})

test('ID form guards against malformed input and ignores the state and thread scope of the list', async (t) => {
  const { p, target, filter, input, lookup, reads, refresh } = await open(t)
  assert.ok(await lookup.isDisabled())
  await filter.selectOption('confirmed')
  for (const s of ['unrelated', 'A'.repeat(31), '1'.repeat(33)]) {
    await input.fill(s)
    await lookup.click()
    // CHECK review-bad-format
    assert.equal(await input.evaluate((el) => el.validity.patternMismatch), true)
    assert.equal((await reads()).length, 2)
  }
  await input.fill(code)
  await input.press('Enter')
  // CHECK review-enter
  assert.deepEqual((await reads()).at(-1), ['east', { operationId: code }])
  await input.fill(id)
  await lookup.click()
  // CHECK review-click
  assert.deepEqual((await reads()).at(-1), ['east', { operationId: id }])
  const n = (await reads()).length
  await lookup.click()
  assert.equal((await reads()).length, n)
  await refresh.click()
  assert.equal((await reads()).length, n + 1)
  await button(p, '返回列表').click()
  // CHECK review-return
  assert.equal(await input.inputValue(), '')
  assert.deepEqual((await reads()).at(-1), ['east', { threadId: 'fixture', state: 'confirmed' }])
  await input.fill(id)
  await lookup.click()
  await target.selectOption('west')
  assert.equal(await input.inputValue(), '')
  assert.deepEqual((await reads()).at(-1), ['west', { state: 'confirmed' }])
})

test('render every operation label including legacy queue records, status and fallback', async (t) => {
  const { p, refresh, rows, only } = await open(t)
  const names = {
    create: '新建会话',
    resume: '恢复会话',
    rename: '重命名',
    archive: '归档',
    unarchive: '恢复归档',
    delete: '永久删除',
    message: '发送消息',
    interrupt: '停止任务',
    interaction: '人工交互',
    settings: '模型设置',
    permissions: '权限模式',
    goal: '任务目标',
    plan_tool: '计划工具设置',
    plan_release: '应用计划工具到原会话',
    queue_add: '加入队列',
    queue_update: '编辑队列',
    queue_delete: '移除队列消息',
    queue_reorder: '调整队列顺序',
    queue_start: '启动队列',
    future_action: 'future_action',
  }
  const status = {
    submitting: '提交中',
    awaiting_confirmation: '等待确认',
    confirmed: '已确认',
    rejected: '已拒绝',
    unknown: '结果未知',
  }
  await p.evaluate(
    ([actions, states]) => {
      window.records = actions.map((action, i) => ({
        ...window.sample,
        id: ('' + i).padStart(32, '0'),
        action,
        state: states[i % 5],
      }))
    },
    [Object.keys(names), Object.keys(status)],
  )
  await refresh.click()
  const labels = await rows.allInnerTexts()
  // CHECK review-labels
  assert.equal(labels.length, Object.keys(names).length)
  for (const [i, label] of labels.entries()) {
    assert.ok(label.includes(Object.values(names)[i]))
    assert.ok(label.includes(Object.values(status)[i % 5]))
    assert.ok(!label.includes('fixture'))
  }
  await only.uncheck()
  await rows.last().getByText('fixture').waitFor()
  // CHECK review-warning
  assert.equal(await button(p, '已在原终端核对').count(), 4)
  await p.getByText(/确认原终端中的实际结果后/).waitFor()
})

test('history cursor stall, duplicate ID across formats, refining verified server rows only', async (t) => {
  const { p, refresh, rows, reads } = await open(t)
  const more = button(p, '加载更多操作')
  await p.evaluate((code) => {
    window.locals = [
      { ...window.sample, id: code, state: 'confirmed' },
      { ...window.sample, id: 'only-in-memory' },
    ]
    window.more = 'second'
    window.records = [window.sample]
  }, code)
  await refresh.click()
  // CHECK review-refine
  assert.equal(await rows.count(), 1)
  await rows.getByText('已确认', { exact: true }).waitFor()
  await more.click()
  // CHECK review-stall
  await p
    .getByRole('alert')
    .filter({ hasText: /分页未推进/ })
    .waitFor()
  assert.deepEqual((await reads()).at(-1), ['east', { threadId: 'fixture', cursor: 'second' }])
  assert.equal(await rows.count(), 1)
  await p.evaluate((code) => {
    window.more = null
    window.records = [
      { ...window.sample, id: code },
      { ...window.sample, id: 'd'.repeat(32), state: 'rejected' },
    ]
  }, code)
  await more.click()
  await gone(more)
  // CHECK review-next
  assert.equal(await rows.count(), 2)
  await rows.first().getByText('已确认', { exact: true }).waitFor()
  await rows.last().getByText('已拒绝', { exact: true }).waitFor()
  assert.equal(await p.getByRole('alert').count(), 0)
})

test('canceled reads cannot replace the next target or reenable the wrong page', async (t) => {
  const { p, target, refresh, rows } = await open(t)
  await p.evaluate(() => {
    window.waiting = true
    window.records = [window.sample]
  })
  await refresh.click()
  assert.ok(await refresh.isDisabled())
  const count = await p.evaluate(() => window.canceled)
  await p.evaluate(() => (window.waiting = false))
  await target.selectOption('west')
  await p.evaluate(() => window.done())
  await tick(p)
  // CHECK review-stale
  assert.equal(await rows.count(), 0)
  assert.ok(await refresh.isEnabled())
  assert.ok((await p.evaluate(() => window.canceled)) > count)
  await p.evaluate(() => (window.broken = '合成读取异常'))
  await refresh.click()
  // CHECK review-error
  await p.getByRole('alert').filter({ hasText: '合成读取异常' }).waitFor()
  await p.evaluate(() => (window.broken = ''))
  await refresh.click()
  assert.equal(await p.getByRole('alert').count(), 0)
})

test('manual review waits for the result and locks dismissal. Failure leaves a second manual attempt', async (t) => {
  const { p, refresh, close, rows, target, filter, input } = await open(t)
  await p.evaluate(() => (window.records = [window.sample]))
  await refresh.click()
  const review = button(p, '已在原终端核对')
  p.once('dialog', (d) => d.dismiss())
  await review.click()
  assert.deepEqual(await p.evaluate(() => window.reviews), [])
  for (const fail of [true, false]) {
    p.once('dialog', (d) => d.accept())
    await review.click()
    // CHECK review-busy
    for (const control of [target, filter, input, refresh, close, review])
      assert.ok(await control.isDisabled())
    await p.locator('section.dialog').dispatchEvent('keydown', { key: 'Escape' })
    await p.mouse.click(2, 3)
    assert.deepEqual(await emitted(p), [])
    await p.evaluate((f) => {
      window.broken = f ? '操作核对响应不匹配。' : ''
      window.done()
    }, fail)
    if (fail) {
      // CHECK review-rejected
      await p
        .getByRole('alert')
        .filter({ hasText: /响应不匹配/ })
        .waitFor()
      assert.ok(await review.isEnabled())
    }
  }
  // CHECK review-success
  await rows.getByText('结果未知 · 已人工核对').waitFor()
  await gone(review)
  assert.deepEqual(await p.evaluate(() => window.reviews), [id, id])
})

test('operation dialog focus cycle and independent close events', async (t) => {
  const { p, close, input } = await open(t)
  await close.focus()
  await close.press('Shift+Tab')
  // CHECK review-focus
  await active(input)
  await input.press('Tab')
  await active(close)
  await close.click()
  await close.press('Escape')
  await p.mouse.click(2, 2)
  // CHECK review-close
  assert.deepEqual(await emitted(p), [['close'], ['close'], ['close']])
})

test('target and control state survive exact receipt checks for other actions', () =>
  workbench(
    async ({ page: p, open, commandRecords }) => {
      const rec = {
        action: 'settings',
        targetId: 'east',
        threadId: 'shared',
        operationId: id,
        state: 'awaiting_confirmation',
        reviewed: false,
      }
      commandRecords.push(rec)
      await open()
      // CHECK review-await
      await p.getByText(/已提交，等待原生确认/).waitFor()
      assert.equal(await button(p, '核对上次操作').count(), 0)
      rec.state = 'unknown'
      await button(p, '核对操作').click()
      await button(p, '核对上次操作').click()
      const panel = p.getByRole('dialog', { name: '会话操作记录' })
      await panel.getByText('模型设置', { exact: true }).waitFor()
      const original = commandRecords.length
      rec.state = 'confirmed'
      let posts = 0
      await p.route('**/operations/*/review', (r) => {
        posts++
        return r.abort()
      })
      p.once('dialog', (d) => d.accept())
      await button(panel, '已在原终端核对').click()
      // CHECK review-resolved
      await panel.getByRole('article').getByText('已确认', { exact: true }).waitFor()
      assert.equal(posts, 0)
      assert.equal(commandRecords.length, original)
    },
    { holdVersions: () => true },
  ))

test('waiting on an interrupt receipt shows the operation ID while the composer is blocked', () =>
  workbench(
    async ({ page: p, open }) => {
      let release, request
      const gate = new Promise((resolve) => {
        release = resolve
      })
      await p.route('**/targets/east/threads/shared/interrupt', async (r) => {
        request = r.request().postDataJSON()
        await gate
        await r.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            action: 'interrupt',
            operationId: request.operationId,
            state: 'rejected',
            reviewed: false,
          },
        })
      })
      await open()
      await button(p, '■ 停止').click()
      await button(p, '确认停止').click()
      const composer = p.locator('.composer')
      try {
        await composer.getByText(/正在等待操作回执/).waitFor()
        // CHECK review-submitting
        assert.equal(await composer.locator('.receipt-id').innerText(), request.operationId)
        assert.ok(await button(composer, '核对操作').isDisabled())
      } finally {
        release()
      }
      await composer
        .getByRole('alert')
        .filter({ hasText: /未执行/ })
        .waitFor()
    },
    { holdVersions: () => true },
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'fixture-active' }),
  ))

test('failed control read is shown and a selection change drops the review overlay', () =>
  workbench(
    async ({ page: p, open, commandRecords, sessionRow }) => {
      commandRecords.push({
        action: 'settings',
        targetId: 'east',
        threadId: 'shared',
        operationId: id,
        state: 'unknown',
        reviewed: false,
      })
      await open()
      const check = button(p, '核对操作')
      await check.waitFor()
      await p.route('**/targets/east/threads/shared/control', (r) =>
        r.fulfill({ status: 422, json: { detail: '合成范围变化' } }),
      )
      await check.click()
      // CHECK review-read-error
      await p.locator('.composer').getByRole('alert').waitFor()
      await p.unroute('**/targets/east/threads/shared/control')
      if (!(await button(p, '核对上次操作').isVisible())) {
        await open('辅助项目')
        await open()
      }
      await button(p, '核对上次操作').click()
      const panel = p.getByRole('dialog', { name: '会话操作记录' })
      await panel.waitFor()
      await sessionRow('辅助项目')
        .locator('.thread-row')
        .evaluate((el) => el.click())
      // CHECK review-dismiss
      await gone(panel)
      await p.locator('.chat-heading').getByText('辅助项目', { exact: true }).waitFor()
    },
    { holdVersions: () => true },
  ))
