import { assert, button, field, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

test('手机从核对操作进入原会话记录，遮罩和关闭按钮分别退出，不消除未核对状态', () =>
  workbench(
    async ({ page: p, open, commandRecords, commandWrites }) => {
      const operationId = '13'.repeat(16)
      const item = {
        action: 'settings',
        targetId: 'east',
        threadId: 'shared',
        operationId,
        state: 'awaiting_confirmation',
        reviewed: false,
      }
      commandRecords.push(item)
      await open()
      const trigger = button(p, '核对上次操作')
      const check = button(p, '核对操作')
      await p.getByText(/已提交，等待原生确认/).waitFor()
      assert.equal(await trigger.count(), 0)
      const evidence = []
      p.on('request', (req) => {
        if (req.url().includes('/operations/') && req.method() !== 'GET') evidence.push(req.method())
      })
      item.state = 'unknown'
      await check.tap()
      // CHECK probe-records-tap-refresh
      await trigger.waitFor()
      // CHECK probe-records-remote-only
      assert.equal(await p.locator('.composer .receipt-id').count(), 0)
      assert.ok(
        await p
          .getByText(/操作结果待核对/)
          .first()
          .isVisible(),
      )
      const panel = p.getByRole('dialog', { name: '会话操作记录' })
      for (const mode of ['backdrop', 'close']) {
        await trigger.tap()
        const row = panel.locator('article').filter({ hasText: operationId })
        await row.getByText('模型设置', { exact: true }).waitFor()
        // CHECK probe-records-tap-open
        assert.equal(await field(panel, '操作记录连接').inputValue(), 'east')
        assert.ok(await field(panel, '仅当前会话').isChecked())
        assert.ok(await button(row, '已在原终端核对').isVisible())
        if (mode === 'backdrop') {
          await p
            .locator('.modal-scrim')
            .filter({ has: panel })
            .tap({ position: { x: 3, y: 3 } })
          // CHECK probe-records-tap-mask
          await gone(panel)
        } else {
          await button(panel, '关闭操作记录').tap()
          // CHECK probe-records-tap-close
          await gone(panel)
        }
        assert.ok(await trigger.isVisible())
        assert.equal(item.reviewed, false)
        assert.deepEqual([commandWrites, evidence], [[], []])
      }
    },
    { ...phone, holdVersions: () => true },
  ))
