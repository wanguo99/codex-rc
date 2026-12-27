import { active, assert, button, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

test('通知目标先核对已翻页的目录，明确存在的未加载行与不存在的行都不恢复或读取对话', () =>
  workbench(async ({ page: p, sessionRow, deviceFilter, commandWrites, lifecycleWrites }) => {
    await button(p, '加载更多会话 · west').click()
    const row = sessionRow('历史项目').locator('.thread-meta')
    await row.waitFor()
    assert.equal(await row.innerText(), '未加载 · west')
    await p.evaluate(() => {
      // Capture dispatch order before parallel fixture routes complete.
      const next = window.fetch.bind(window)
      window.noticeReads = []
      window.fetch = (input, options) => {
        const url = new URL(input.url || input, location.href)
        window.noticeReads.push(url.pathname)
        return next(input, options)
      }
    })
    for (const [key, thread] of [
      ['h', 'older-id'],
      ['x', 'not-in-catalog'],
    ]) {
      await deviceFilter.selectOption('')
      const ticket = key.repeat(32)
      const path = '/api/v2/notifications/open/' + ticket
      await p.route('**' + path, (r) => r.fulfill({ json: { target: 'west', thread } }))
      const continuation = p.waitForResponse((response) => {
        const url = new URL(response.url())
        return url.pathname.endsWith('/west/threads') && url.searchParams.get('cursor') === 'older'
      })
      await p.evaluate((ticket) => {
        window.noticeReads = []
        navigator.serviceWorker.dispatchEvent(
          new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
        )
      }, ticket)
      const result = await (await continuation).json()
      await p.waitForFunction(() => document.querySelector('[aria-label="筛选值"]')?.value === 'west')
      await row.waitFor()
      await tick(p)
      const reads = await p.evaluate(() => window.noticeReads)
      // CHECK path-notice-priority
      assert.equal(
        reads.find((s) => s.endsWith('/active-threads')),
        '/api/v2/targets/west/active-threads',
      )
      assert.equal(reads.filter((s) => s === path).length, 1)
      // CHECK path-notice-page
      assert.deepEqual(
        result.threads.map((t) => [t.id, t.status, t.attached]),
        [['older-id', 'notLoaded', false]],
      )
      assert.deepEqual(result.loadedIds, [])
      // CHECK path-notice-match
      assert.equal(
        result.threads.some((t) => t.id === thread),
        thread === 'older-id',
      )
      assert.equal(await row.innerText(), '未加载 · west')
      // CHECK path-notice-filter-only
      assert.equal(await deviceFilter.inputValue(), 'west')
      assert.equal(await p.locator('.chat-heading h2').innerText(), 'Codex RC')
      // CHECK path-notice-no-actions
      assert.deepEqual(
        reads.filter((s) => /\/(resume|transcript|messages)$/.test(s)),
        [],
      )
      assert.deepEqual([commandWrites, lifecycleWrites], [[], []])
    }
  }))

test('手机关闭版本信息仍展示安装进度并按原操作号继续核对', () => {
  const updates = []
  return workbench(
    async ({ page: p }) => {
      const trigger = button(p, '展开导航侧栏')
      await trigger.tap()
      await button(p, /^Codex RC v/).tap()
      const panel = p.getByRole('dialog', { name: '版本信息' })
      await button(panel, '开始更新').tap()
      const progress = p.locator('.update-float')
      await progress.getByText('正在准备更新…').waitFor()
      await button(panel, '关闭版本信息').tap()
      await gone(panel)
      await active(trigger)
      // CHECK path-version-mobile-close
      assert.ok(await progress.isVisible())
      assert.equal(await progress.getByRole('status').innerText(), '正在准备更新…')
      const response = await p.waitForResponse(
        (r) => r.request().method() === 'GET' && r.url().endsWith('/api/v2/admin/updates'),
      )
      const result = await response.json()
      // CHECK path-version-mobile-read
      assert.equal(result.operationId, updates[0].operationId)
      assert.deepEqual(
        updates.map((item) => item.action),
        ['install'],
      )
      assert.ok(await progress.getByRole('progressbar').isVisible())
      await button(progress, '收起更新进度').tap()
      await gone(progress)
    },
    { ...phone, updates },
  )
})
