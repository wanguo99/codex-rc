import { test, assert, active, button, component, patch } from './harness.mjs'
import { workbench, gone, tick } from './workbench.mjs'

const menu = async (page, name) => {
  await button(page, '当前会话更多操作').click()
  await button(page, '展开全部操作').click()
  await button(page.getByRole('dialog', { name: '会话管理' }), name).click()
}
const historyDialog = async (page) => {
  await button(page, '搜索更早历史').click()
  const dialog = page.getByRole('dialog', { name: '搜索会话历史' })
  await dialog.waitFor()
  return dialog
}
const openQuery = async (page) => {
  await menu(page, '查找消息')
  const search = page.getByLabel('查找已加载消息', { exact: true })
  await search.waitFor()
  return search
}
const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
const transcript = (page, turns) =>
  page.route('**/targets/east/threads/shared/transcript?*', (r) =>
    r.fulfill({ json: { ...scope, turns, nextCursor: null } }),
  )
const searchRoute = '**/targets/east/threads/shared/history-search'
const historyRow = (id, role = 'assistant') => ({
  turnId: 'turn',
  itemId: String(id),
  role,
  excerpt: '历史摘要 ' + id,
})

test('loaded text uses literal, normalized keys and both keyboard directions', () =>
  workbench(async ({ page: p, open, chat, statusFilter }) => {
    await transcript(p, [
      {
        id: 'turn',
        status: 'completed',
        items: [
          { id: 'one', type: 'userMessage', text: 'Alpha CAFÉ .*' },
          { id: 'two', type: 'agentMessage', text: 'Alpha cafe\u0301 plain' },
          { id: 'three', type: 'agentMessage', text: 'other' },
        ],
      },
    ])
    await open()
    await chat.getByText('other', { exact: true }).waitFor()
    const q = await openQuery(p)
    await active(q)
    const status = p.locator('.message-search [role="status"]')
    assert.equal(await q.getAttribute('maxlength'), '300')
    assert.equal(await status.innerText(), '查找消息')
    assert.ok(await button(p, '搜索更早历史').isDisabled())
    await q.fill('  CaFé  ')
    // CHECK read-search
    assert.equal(await status.innerText(), '2 / 2')
    await q.press('Enter')
    assert.equal(await status.innerText(), '1 / 2')
    await q.press('Shift+Enter')
    // CHECK read-search-keys
    assert.equal(await status.innerText(), '2 / 2')
    await q.fill('.*')
    assert.equal(await status.innerText(), '1 / 1')
    await q.fill('absent')
    assert.ok(await button(p, '上一个匹配').isDisabled())
    await q.press('Enter')
    assert.equal(await status.innerText(), '无匹配')
    await statusFilter.selectOption('archived')
    await gone(q)
    // CHECK read-search-reset
    assert.equal(await p.locator('.message-match').count(), 0)
  }))

test('a later expansion updates match count before a match has been selected', () =>
  workbench(async ({ page: p, open }) => {
    await transcript(p, [
      {
        id: 'turn',
        status: 'completed',
        items: [{ id: 'long', type: 'agentMessage', text: '短预览', truncatedText: true }],
      },
    ])
    await p.route('**/targets/east/threads/shared/items/long?*', (r) =>
      r.fulfill({ json: { text: '短预览完整内容', nextOffset: null } }),
    )
    await open()
    const query = await openQuery(p)
    await query.fill('完整内容')
    await button(p, '加载完整文本').click()
    const status = p.locator('.message-search [role="status"]')
    await status.getByText('共 1 条').waitFor()
    // CHECK read-count
    assert.equal(await p.locator('.message-match').count(), 0)
    await query.press('Shift+Enter')
    assert.equal(await status.innerText(), '1 / 1')
  }))

test('historical search pages de-duplicate, reject a stationary cursor and independently resume the preview', () =>
  workbench(async ({ page: p, open }) => {
    const scans = [],
      offsets = []
    await p.route(searchRoute, (route) => {
      scans.push(route.request().postDataJSON())
      return route.fulfill({
        json: {
          matches:
            scans.length === 1
              ? [historyRow(1), historyRow(2, 'user')]
              : [historyRow(1), historyRow(scans.length + 1)],
          scanned: 6,
          partialCount: 1,
          nextCursor: ['older', 'earlier', 'earlier'][scans.length - 1],
          limitReached: false,
        },
      })
    })
    await p.route('**/targets/east/threads/shared/items/*?*', (route) => {
      const params = new URL(route.request().url()).searchParams
      const offset = Number(params.get('offset'))
      offsets.push([params.get('turnId'), params.get('field'), offset])
      return route.fulfill({
        json: offset ? { text: '后半段', nextOffset: null } : { text: '前半段', nextOffset: 3 },
      })
    })
    await open()
    await (await openQuery(p)).fill('  历史摘要  ')
    const dialog = await historyDialog(p)
    const q = dialog.getByLabel('历史搜索词')
    assert.equal(await q.getAttribute('maxlength'), '300')
    assert.equal(scans.length, 0)
    await button(dialog, '开始搜索').click()
    const more = button(dialog, '继续搜索更早历史')
    await more.waitFor()
    await q.fill('另一个词')
    assert.ok(await more.isDisabled())
    await q.fill('历史摘要')
    await more.click()
    await dialog.getByText(/已扫描 12 项，匹配 3 条/).waitFor()
    assert.equal(await dialog.locator('article').count(), 3)
    await dialog.getByText(/2 项过长/).waitFor()
    assert.equal(scans[0].query, '历史摘要')
    assert.equal(scans[0].cursor, null)
    assert.equal(scans[0].archived, false)
    assert.equal(scans[1].cursor, 'older')
    await more.click()
    await dialog.getByText(/历史搜索分页未推进/).waitFor()
    // CHECK read-history
    assert.equal(await dialog.locator('article').count(), 3)
    await button(dialog, '查看原消息').first().click()
    await button(dialog, '加载更多原文').click()
    await dialog.getByText('前半段后半段').waitFor()
    assert.ok(await button(dialog, '加载更多原文').isHidden())
    await button(dialog, '关闭').click()
    await gone(dialog.locator('.history-search-preview'))
    // CHECK read-preview
    assert.deepEqual(offsets, [
      ['turn', 'text', 0],
      ['turn', 'text', 3],
    ])
  }))

test('closing by button or backdrop restores focus, and dismissing export creates no download', () =>
  workbench(async ({ page: p, open, chat }) => {
    await open()
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const q = await openQuery(p)
    await q.fill('最近消息')
    const history = await historyDialog(p)
    await button(history, '关闭历史搜索').click()
    await gone(history)
    await active(button(p, '搜索更早历史'))
    await historyDialog(p)
    await p.mouse.click(3, 3)
    await gone(history)
    await active(button(p, '搜索更早历史'))
    await q.press('Escape')
    await menu(p, '会话详情')
    const details = p.getByRole('dialog', { name: '会话详情' })
    const downloads = []
    p.on('download', (d) => downloads.push(d.suggestedFilename()))
    const dialogs = []
    p.on('dialog', (d) => {
      dialogs.push(d.message())
      return d.dismiss()
    })
    await button(details, '导出已加载消息').click()
    await tick(p)
    assert.match(dialogs[0], /敏感信息/)
    // CHECK read-export
    assert.deepEqual(downloads, [])
    await p.mouse.click(3, 3)
    await gone(details)
    // CHECK read-close
    await active(button(p, '当前会话更多操作'))
  }))

async function standaloneHistory(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    window.abortCount = 0
    window.searchPhase = 'hold'
    window.pendingPreview = {}
    await window.mount('HistorySearchPanel.vue', {
      threadId: 'sample',
      initialQuery: '预览',
      connected: true,
      findLoaded: () => [],
      async searchPage(query, cursor, signal) {
        if (window.searchPhase === 'error') throw Error('模拟历史读取异常')
        if (window.searchPhase === 'hold') {
          await new Promise((resolve) =>
            signal.addEventListener(
              'abort',
              () => {
                window.abortCount++
                resolve()
              },
              { once: true },
            ),
          )
        }
        const matches = Array.from({ length: window.searchPhase === 'many' ? 210 : 2 }, (_, i) => ({
          itemId: String(i),
          turnId: 't',
          role: 'user',
          excerpt: '预览' + i,
        }))
        return {
          matches,
          scanned: 350,
          partialCount: 0,
          nextCursor: window.searchPhase === 'many' ? 'more' : null,
          limitReached: window.searchPhase === 'limit',
        }
      },
      async readItem(turn, id, offset, signal) {
        if (id === '0')
          await new Promise((resolve) => {
            window.pendingPreview = { resolve, signal }
          })
        if (window.searchPhase === 'bad-item') throw Error('模拟原文不可用')
        return { text: '原文' + id, nextOffset: null }
      },
    })
  })
  return p
}
test('search can stop, recover, and distinguish server and browser ceilings', async (t) => {
  const p = await standaloneHistory(t)
  const begin = button(p, '开始搜索')
  await begin.click()
  assert.ok(await begin.isDisabled())
  await button(p, '停止').click()
  // CHECK read-stop
  assert.equal(await p.evaluate(() => window.abortCount), 1)
  await p.getByText(/已扫描 0 项，匹配 0 条/).waitFor()
  await p.evaluate(() => (window.searchPhase = 'error'))
  await begin.click()
  await p.getByText('模拟历史读取异常').waitFor()
  // CHECK read-history-error
  assert.ok(await begin.isEnabled())
  await p.evaluate(() => (window.searchPhase = 'limit'))
  await begin.click()
  await p.getByText(/100 页扫描上限/).waitFor()
  await p.evaluate(() => (window.searchPhase = 'many'))
  await begin.click()
  await p.getByText(/200 条上限/).waitFor()
  assert.ok(await button(p, '继续搜索更早历史').isHidden())
  // CHECK read-history-limit
  assert.equal(await p.locator('article').count(), 200)
  await patch(p, { connected: false })
  assert.ok(await begin.isDisabled())
})
test('selecting another historical result aborts a pending preview and drops its late response', async (t) => {
  const p = await standaloneHistory(t)
  await p.evaluate(() => (window.searchPhase = 'preview'))
  await button(p, '开始搜索').click()
  const view = button(p, '查看原消息')
  await view.first().click()
  await view.last().click()
  await p.getByText('原文1', { exact: true }).waitFor()
  assert.ok(
    await p.evaluate(() => {
      window.pendingPreview.resolve()
      return window.pendingPreview.signal.aborted
    }),
  )
  await tick(p)
  // CHECK read-preview-swap
  assert.equal(await p.locator('.history-search-preview pre').innerText(), '原文1')
  await p.evaluate(() => (window.searchPhase = 'bad-item'))
  await view.last().click()
  await p.getByText('模拟原文不可用').waitFor()
})

async function detailsView(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    window.phase = 'regular'
    window.detailCalls = []
    window.activityCalls = []
    await window.mount('ThreadDetails.vue', {
      thread: {
        id: 'sample',
        source: '模拟来源',
        status: 'idle',
        updatedAt: 1000,
        model: '后续版本',
        actualModel: '实际版本',
        contextRemainingPercent: 52,
      },
      connected: true,
      readOnly: false,
      turns: Array.from({ length: 13 }, (_, i) => ({ id: 'turn' + i, hasActivity: i !== 12 })),
      async loadDetails() {
        window.detailCalls.push(window.phase)
        if (window.phase === 'fail') throw Error('模拟详情读取异常')
        return {
          unavailable: window.phase === 'partial',
          goal: { objective: '合成目标', status: 'active', tokensUsed: 13, tokenBudget: 40 },
          children: [{ id: 'child', title: '示例子会话', role: 'worker', status: 'idle' }],
        }
      },
      async activityPage(turnId, cursor) {
        window.activityCalls.push([turnId, cursor])
        return { items: [], nextCursor: null }
      },
    })
  })
  return p
}
test('detail tabs retain the right metadata, tolerate partial reads and reload only when eligible', async (t) => {
  const p = await detailsView(t)
  await p.getByText('合成目标', { exact: true }).waitFor()
  await button(p, '概览').click()
  await p.getByText(/来源：模拟来源 · idle/).waitFor()
  await p.getByText(/分叉功能.*不可用/).waitFor()
  await button(p, '模型/使用量').click()
  await p.getByText(/后续模型：后续版本/).waitFor()
  await p.getByText(/重路由：实际版本/).waitFor()
  await p.getByText(/剩余：52%/).waitFor()
  await p.getByText(/手动上下文压缩.*不可用/).waitFor()
  await button(p, '目标/子会话').click()
  await p.getByText(/示例子会话/).waitFor()
  // CHECK read-details
  assert.match(await p.locator('.goal-card').innerText(), /13 Token.*40/)
  await p.evaluate(() => (window.phase = 'partial'))
  await button(p, '刷新').click()
  await p.getByText(/部分详情在当前后台不可用/).waitFor()
  await p.evaluate(() => (window.phase = 'fail'))
  await button(p, '刷新').click()
  await p.getByText('模拟详情读取异常').waitFor()
  assert.ok(await p.getByText('合成目标', { exact: true }).isVisible())
  await p.evaluate(() => (window.phase = 'regular'))
  await patch(p, { connected: false })
  await p.getByText('未报告任务目标').waitFor()
  await p.getByText('无可见子会话').waitFor()
  assert.ok(await button(p, '刷新').isDisabled())
  await patch(p, { connected: true })
  await p.getByText('合成目标', { exact: true }).waitFor()
  await patch(p, { readOnly: true })
  await p.getByText(/恢复会话后可读取/).waitFor()
  assert.ok(await button(p, '刷新').isDisabled())
  await patch(p, { readOnly: false })
  await p.getByText('合成目标', { exact: true }).waitFor()
  // CHECK read-detail-refresh
  assert.deepEqual(await p.evaluate(() => window.detailCalls), [
    'regular',
    'partial',
    'fail',
    'regular',
    'regular',
  ])
})
test('execution summary offers ten loaded activity turns, preserving explicit selection only while available', async (t) => {
  const p = await detailsView(t)
  await button(p, '执行摘要').click()
  const choice = p.getByRole('combobox')
  assert.equal(await choice.locator('option').count(), 10)
  assert.equal(await choice.inputValue(), 'turn11')
  await choice.selectOption({ label: '向前第 9 轮' })
  await choice.selectOption({ label: '最新一轮' })
  await patch(p, { turns: [{ id: 'single', hasActivity: true }] })
  await gone(choice)
  // CHECK read-activity
  assert.deepEqual(await p.evaluate(() => window.activityCalls), [
    ['turn11', null],
    ['turn2', null],
    ['turn11', null],
    ['single', null],
  ])
  await patch(p, { turns: [] })
  await p.getByText('当前加载范围没有执行记录。').waitFor()
})
