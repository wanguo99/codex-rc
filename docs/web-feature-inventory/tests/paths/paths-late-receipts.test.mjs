import { assert, button, test } from '../harness.mjs'
import { tick, workbench } from '../workbench.mjs'

test('人工核对 POST 已发出时等待实际 12 秒期限，响应到达才解锁，刷新后取回已核对状态', () =>
  workbench(
    async ({ page: p, open, commandRecords, commandWrites }) => {
      const id = 'a'.repeat(32)
      const record = {
        action: 'settings',
        targetId: 'east',
        threadId: 'shared',
        operationId: id,
        state: 'unknown',
        reviewed: false,
      }
      commandRecords.push(record)
      await open()
      await button(p, '核对上次操作').click()
      const panel = p.getByRole('dialog', { name: '会话操作记录', exact: true })
      const row = panel.locator('article').filter({ hasText: id })
      const review = button(row, '已在原终端核对')
      const close = button(panel, '关闭操作记录')
      const refresh = button(panel, '刷新操作记录')
      const input = panel.getByLabel('操作 ID', { exact: true })
      await review.waitFor()
      const path = '/api/v2/targets/east/operations/' + id
      const pattern = '**' + path + '/review'
      const gate = Promise.withResolvers()
      let posts = 0
      await p.route(pattern, async (r) => {
        posts++
        await gate.promise
        await r.fallback()
      })
      await p.evaluate((path) => {
        const timeout = AbortSignal.timeout
        AbortSignal.timeout = function (ms) {
          const signal = timeout.call(this, ms)
          if (ms === 12000) {
            window.reviewDeadline = signal
            AbortSignal.timeout = timeout
          }
          return signal
        }
        window.reviewRequests = []
        const next = window.fetch.bind(window)
        window.fetch = (input, options) => {
          const url = new URL(input.url || input, location.href)
          if (url.pathname === path || url.pathname === path + '/review')
            window.reviewRequests.push([options.method, !!options.signal])
          return next(input, options)
        }
      }, path)
      p.once('dialog', (d) => d.accept())
      try {
        const pending = p.waitForRequest(pattern)
        await review.click()
        assert.equal((await pending).method(), 'POST')
        await p.waitForFunction(() => window.reviewDeadline?.aborted, null, { timeout: 22000 })
        await tick(p)
        // CHECK path-review-signals
        assert.deepEqual(await p.evaluate(() => window.reviewRequests.slice(0, 2)), [
          ['GET', true],
          ['POST', false],
        ])
        assert.equal(await p.evaluate(() => window.reviewDeadline.reason.name), 'TimeoutError')
        // CHECK path-review-hold
        assert.deepEqual(await Promise.all([close, review, refresh, input].map((el) => el.isDisabled())), [
          true,
          true,
          true,
          true,
        ])
        assert.equal(await panel.getByRole('alert').count(), 0)
        assert.equal(record.reviewed, false)
        assert.equal(posts, 1)
      } finally {
        gate.resolve()
      }
      await panel.getByRole('alert').waitFor()
      // CHECK path-review-stale
      assert.equal(await panel.getByRole('alert').innerText(), '连接或登录身份已变化。')
      assert.equal(record.reviewed, true)
      assert.equal(await row.locator('span').innerText(), '结果未知')
      assert.deepEqual(await Promise.all([close, review, refresh, input].map((el) => el.isEnabled())), [
        true,
        true,
        true,
        true,
      ])
      await refresh.click()
      await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
      // CHECK path-review-refresh
      assert.equal(await review.count(), 0)
      assert.equal(await panel.getByRole('alert').count(), 0)
      assert.equal(posts, 1)
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => true },
  ))
