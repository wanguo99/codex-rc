import { active, assert, button, field, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

test('手机横竖屏从抽屉进入设置，点按外层留白放弃尚未保存的改动并返回导航', () => {
  const personal = { revision: 6, settings: { chatWidth: 72 } }
  return workbench(
    async ({ page: p }) => {
      const trigger = button(p, '展开导航侧栏')
      const dialog = p.getByRole('dialog', { name: '系统设置', exact: true })
      const width = field(dialog, '正文宽度百分比')
      const writes = []
      p.on('request', (r) => {
        if (r.method() === 'PUT' && r.url().endsWith('/appearance')) writes.push(r)
      })
      for (const viewport of [phone.viewport, { width: 820, height: 390 }]) {
        await p.setViewportSize(viewport)
        await trigger.tap()
        await button(p, '系统设置').tap()
        await width.waitFor()
        assert.equal(await dialog.getAttribute('aria-modal'), 'true')
        assert.equal(await width.inputValue(), '72')
        await width.fill('83')
        await dialog.getByRole('heading', { name: '系统设置' }).tap()
        assert.ok(await dialog.isVisible())
        await p.locator('.settings-panel.mobile-panel').tap({ position: { x: 3, y: 3 } })
        // CHECK probe-settings-touch-dismiss
        await gone(dialog)
        await active(trigger)
        assert.deepEqual(writes, [])
        assert.equal(personal.revision, 6)
      }
    },
    { ...phone, personal },
  )
})
