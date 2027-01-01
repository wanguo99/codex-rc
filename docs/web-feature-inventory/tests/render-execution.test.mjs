import { active, assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const command = {
  id: 'cmd',
  type: 'commandExecution',
  text: 'echo fixture',
  output: '合成输出',
  durationMs: 1250,
  exitCode: 0,
  status: 'completed',
}
const diff = {
  id: 'patch',
  type: 'fileChange',
  text: 'fixture.txt',
  output: '--- old\n+++ new\n-old\n+new\n+next',
  status: 'completed',
}
const tool = { id: 'tool', type: 'mcpToolCall', text: 'fixture/read', status: 'declined' }
const data = [command, diff, tool, { ...diff, id: 'file', text: 'head.txt', output: '', status: 'pending' }]
const modeNames = { inline: '实时', historical: '历史', details: '摘要' }
async function panel(p, mode) {
  await p.evaluate(
    async ({ mode, data }) => {
      window.copies = []
      window.callsByPage = []
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (text) => copies.push(text) },
      })
      const common = { connected: false }
      async function loadPage(cursor) {
        callsByPage.push(cursor)
        if (callsByPage.length === 1 || callsByPage.length === 3) throw Error('合成读取失败')
        if (callsByPage.length === 2)
          return await new Promise((resolve) => {
            window.release = () => resolve({ items: data, nextCursor: 'earlier' })
          })
        return {
          items: [
            { type: 'mcpToolCall', id: 'older', text: 'fixture/before' },
            { ...data[0], text: '重复旧预览' },
          ],
          nextCursor: null,
        }
      }
      if (mode === 'details') {
        await window.mount('ThreadDetails.vue', {
          ...common,
          thread: { id: 'thread', flags: [] },
          turns: [{ id: 'turn', hasActivity: true }],
          loadDetails: async () => ({ children: [], goal: null }),
          activityPage: (turn, cursor) => loadPage(cursor),
        })
      } else {
        await window.mount('TurnActivity.vue', {
          ...common,
          inlineOutput: mode === 'inline',
          historical: mode === 'historical',
          loadContent: async () => ({ text: '完整文本', nextOffset: null }),
          loadPage,
        })
      }
    },
    { mode, data },
  )
  if (mode === 'details') await button(p, '执行摘要').click()
}
for (const [mode, title] of Object.entries(modeNames)) {
  test('W14 ' + title + '记录分别核对首读错误、重试、续页、字段复制、差异详情和焦点', async (t) => {
    const p = await component(t, mode === 'historical' ? phone : {})
    await panel(p, mode)
    const root = p.locator('.turn-activity')
    // CHECK act-offline
    await root.getByText('后台未连接，暂时无法加载。').waitFor()
    assert.deepEqual(await p.evaluate(() => callsByPage), [])
    await patch(p, { connected: true })
    // CHECK act-error
    await root.getByRole('alert').waitFor()
    await button(root, '重试').click()
    // CHECK act-loading
    await root.getByText('正在加载执行记录…').waitFor()
    await p.evaluate(() => release())
    const groups = root.locator('.tool-item')
    await groups.nth(3).waitFor()
    const isDetail = mode === 'details'
    if (isDetail) {
      // CHECK act-details
      assert.equal(await groups.locator('summary').count(), 4)
      assert.equal(await groups.locator('.tool-preview').first().innerText(), command.text)
      assert.equal(await groups.locator('.tool-content:visible').count(), 0)
      for (const summary of await groups.locator('summary').all()) await summary.click()
      // CHECK act-summary-open
      assert.equal(await groups.locator('.tool-content:visible').count(), 4)
    } else if (mode === 'historical') {
      // CHECK act-history
      assert.equal(await groups.locator('summary').count(), 0)
      assert.equal(await root.evaluate((el) => getComputedStyle(el).maxHeight), '410px')
    } else {
      // CHECK act-inline
      assert.equal(await root.getByRole('region', { name: '执行输出' }).count(), 1)
      assert.equal(await groups.locator('summary').count(), 0)
    }
    const cmd = groups.nth(0),
      file = groups.nth(1),
      mcp = groups.nth(2),
      path = groups.nth(3)
    // CHECK act-data
    assert.deepEqual(await groups.locator('.tool-type').allInnerTexts(), [
      '命令执行',
      '文件修改',
      '工具调用',
      '文件修改',
    ])
    await cmd.getByText('退出码 0').waitFor()
    await cmd.getByText('1.3 秒').waitFor()
    await mcp.locator('.tool-failed').getByText('已拒绝').waitFor()
    await path.getByText('等待中').waitFor()
    await button(cmd, '复制命令').click()
    // CHECK act-copy-command
    await button(cmd, '已复制命令').waitFor()
    await button(cmd, '复制输出').click()
    // CHECK act-copy-output
    await button(cmd, '已复制输出').waitFor()
    assert.equal(await button(cmd, '已复制命令').count(), 0)
    await button(file, '复制差异').click()
    // CHECK act-copy-diff
    await button(file, '已复制差异').waitFor()
    await button(mcp, '复制内容').click()
    // CHECK act-copy-mcp
    await button(mcp, '已复制内容').waitFor()
    await button(path, '复制内容').click()
    // CHECK act-copy-path
    assert.deepEqual(await p.evaluate(() => copies), [
      command.text,
      command.output,
      diff.output,
      tool.text,
      'head.txt',
    ])
    assert.equal(await button(path, '查看输出详情').count(), 0)
    assert.equal(await button(mcp, '查看输出详情').count(), 0)
    // CHECK act-diff
    assert.equal(await file.locator('.diff-add').count(), 2)
    assert.equal(await file.locator('.diff-delete').count(), 1)
    assert.equal(await file.locator('.tool-change-add').count(), isDetail ? 0 : 1)
    if (!isDetail) {
      await file.getByTitle('新增 2 行').waitFor()
      await file.getByTitle('删除 1 行').waitFor()
    }
    for (const entry of [cmd, file]) {
      const view = button(entry, '查看输出详情')
      await view.click()
      const dialog = p.getByRole('dialog', { name: '输出详情' })
      const close = button(dialog, '关闭详情')
      await active(close)
      if (entry === cmd) {
        // CHECK act-dialog-command
        assert.equal(await dialog.locator('pre').innerText(), command.output)
        await p.keyboard.press('Escape')
      } else {
        // CHECK act-dialog-diff
        assert.equal(await dialog.locator('.diff-add').count(), 2)
        await close.click()
      }
      // CHECK act-dialog-return
      await gone(dialog)
      await active(view)
    }
    if (isDetail) {
      for (const summary of await groups.locator('summary').all()) await summary.press('Enter')
      // CHECK act-summary-close
      assert.equal(await groups.locator('.tool-content:visible').count(), 0)
      await cmd.locator('summary').press('Space')
      assert.ok(await cmd.locator('.tool-content').isVisible())
      await cmd.locator('summary').press('Space')
      assert.equal(await groups.locator('.tool-content:visible').count(), 0)
      await cmd.locator('summary').click()
      await cmd.locator('summary').click()
      assert.equal(await groups.locator('.tool-content:visible').count(), 0)
    }
    const earlier = button(root, '加载更早执行记录')
    await earlier.click()
    // CHECK act-page-error
    await root.getByText('合成读取失败').waitFor()
    assert.equal(await groups.count(), 4)
    await button(root, '重试').click()
    await gone(earlier)
    // CHECK act-page-retry
    assert.deepEqual(await p.evaluate(() => callsByPage), [null, null, 'earlier', 'earlier'])
    assert.equal(await groups.count(), 5)
    assert.match(await groups.first().textContent(), /fixture\/before/)
    assert.doesNotMatch(await groups.nth(1).textContent(), /重复旧预览/)
  })
}

test('W14 展示状态、退出码与完整差异统计，失败复制不覆盖其他字段', async (t) => {
  const p = await component(t)
  await mount(p, 'ChatItem.vue', { inlineActivity: true, item: command })
  for (const [status, label] of Object.entries({
    inProgress: '执行中',
    completed: '已完成',
    failed: '失败',
    declined: '已拒绝',
    interrupted: '已中断',
    pending: '等待中',
    custom: 'custom',
  })) {
    await patch(p, { item: { ...command, status } })
    // CHECK act-state
    assert.equal(await p.locator('.tool-state').innerText(), label)
    assert.equal(await p.locator('.tool-failed').count(), Number(['failed', 'declined'].includes(status)))
  }
  const actions = [
    { type: 'read', text: 'README' },
    { type: 'search', text: '内容' },
    { type: 'listFiles', text: '资料' },
    { type: 'listFiles' },
  ]
  await patch(p, { item: { ...command, exitCode: 1, durationMs: 0, activityActions: actions } })
  // CHECK act-explore
  assert.equal(await p.locator('.tool-type').innerText(), '探索')
  assert.deepEqual(await p.locator('.tool-actions li').allInnerTexts(), [
    '读取 README',
    '搜索 内容',
    '列出文件 资料',
    '列出文件',
  ])
  await p.getByText('退出码 1').waitFor()
  await p.getByText('0.0 秒').waitFor()
  await p.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async () => {
          throw Error('fixture')
        },
      },
    })
    document.execCommand = () => false
  })
  await button(p, '复制输出').click()
  // CHECK act-clipboard-error
  await button(p, '复制失败').waitFor()
  assert.ok(await button(p, '复制命令').isVisible())
  await patch(p, { item: { ...diff, truncatedOutput: true } })
  // CHECK act-diff-truncated
  assert.equal(await p.locator('.tool-change-add,.tool-change-remove').count(), 0)
  await p.getByText('内容较长，当前为节选。').waitFor()
  await patch(p, { item: { ...diff, output: '+++ header\n--- header\n+++literal\n---literal' } })
  // CHECK act-diff-boundary
  assert.equal(await p.locator('.tool-change-add').innerText(), '+1')
  assert.equal(await p.locator('.tool-change-remove').innerText(), '−1')
  assert.equal(await p.locator('.diff-add,.diff-delete').count(), 0)
})

test('W14 实时和历史可加载长命令或变更路径，详情摘要仅有节选', async (t) => {
  const p = await component(t)
  for (const layout of ['inlineOutput', 'historical', 'details']) {
    await p.evaluate(
      async ({ layout, items }) => {
        window.readArgs = []
        await window.mount('TurnActivity.vue', {
          connected: true,
          [layout]: true,
          loadPage: async () => ({ items, nextCursor: null }),
          loadContent:
            layout !== 'details'
              ? async (id, field, offset) => {
                  readArgs.push([id, field, offset])
                  return { text: offset === 0 ? '上半段' : '下半段', nextOffset: offset === 0 ? 3 : null }
                }
              : undefined,
        })
      },
      { layout, items: [command, diff].map((item) => ({ ...item, truncatedText: true })) },
    )
    const more = button(p, '加载完整文本')
    const groups = p.locator('.tool-item')
    await groups.nth(1).waitFor()
    if (layout === 'details') {
      // CHECK act-detail-preview
      assert.equal(await more.count(), 0)
      continue
    }
    for (const idx of [0, 1]) {
      await more.first().click()
      // CHECK act-expand-text
      await groups.nth(idx).getByText('上半段', { exact: true }).waitFor()
      await more.first().click()
      // CHECK act-expand-tail
      await groups.nth(idx).getByText('上半段下半段', { exact: true }).waitFor()
    }
    assert.deepEqual(await p.evaluate(() => readArgs), [
      ['cmd', 'text', 0],
      ['cmd', 'text', 3],
      ['patch', 'text', 0],
      ['patch', 'text', 3],
    ])
    assert.equal(await more.count(), 0)
  }
})

test('W14 切换到同原始 ID 的其他目标和返回后保持各自开关，手机点按与空格独立触发', () =>
  workbench(async ({ page: p, open, showSessionList }) => {
    const sw = p.getByRole('switch', { name: '实时执行记录' })
    await open()
    await sw.tap()
    // CHECK act-phone-on
    assert.equal(await sw.getAttribute('aria-checked'), 'true')
    await showSessionList()
    await open('项目 B')
    // CHECK act-scope-isolation
    assert.equal(await sw.getAttribute('aria-checked'), 'false')
    await showSessionList()
    await open()
    await sw.waitFor()
    assert.equal(await sw.getAttribute('aria-checked'), 'true')
    await sw.press('Space')
    // CHECK act-space-off
    assert.equal(await sw.getAttribute('aria-checked'), 'false')
    await sw.press('Enter')
    // CHECK act-enter-on
    assert.equal(await sw.getAttribute('aria-checked'), 'true')
    await sw.press('Enter')
    // CHECK act-enter-off
    assert.equal(await sw.getAttribute('aria-checked'), 'false')
    await sw.tap()
    await sw.tap()
    // CHECK act-phone-off
    assert.equal(await sw.getAttribute('aria-checked'), 'false')
  }, phone))
