import { test, assert, button, field } from './harness.mjs'
import { workbench, phone, swipe } from './workbench.mjs'

for (const mobile of [false, true]) {
  test('row, checkbox and independent batch selection shortcuts ' + (mobile ? 'phone' : 'desktop'), () =>
    workbench(
      async ({ page: p, sessionRow, lifecycleWrites, preferenceWrites }) => {
        const activate = (locator) => (mobile ? locator.tap() : locator.click())
        await activate(button(p, '批量管理'))
        const select = field(p, '批量操作')
        // CHECK early-batch-open
        await select.waitFor()
        await select.selectOption('pin')
        const entry = sessionRow('项目 A')
        const item = entry.locator('.thread-row')
        const checkbox = field(p, '选择会话 项目 A')
        const other = sessionRow('项目 B').locator('.thread-row')
        const peer = field(p, '选择会话 项目 B')
        const checked = async (on) => {
          assert.equal(await checkbox.isChecked(), on)
          assert.equal(await item.getAttribute('aria-pressed'), String(on))
          assert.equal(await peer.isDisabled(), on)
          assert.equal(await p.locator('.thread-entry.batch-selected').count(), Number(on))
          assert.equal(await item.getAttribute('aria-current'), null)
        }
        for (const key of mobile ? ['tap'] : ['click', 'Enter', 'Space']) {
          const toggle = () => (key === 'tap' || key === 'click' ? activate(item) : item.press(key))
          await toggle()
          // CHECK early-batch-row-in
          await checked(true)
          await other.focus()
          await p.keyboard.press('Enter')
          // CHECK early-batch-other-device
          await checked(true)
          await toggle()
          // CHECK early-batch-row-out
          await checked(false)
        }
        const mark = () => (mobile ? checkbox.tap() : checkbox.press('Space'))
        await mark()
        // CHECK early-batch-box-in
        await checked(true)
        await mark()
        // CHECK early-batch-box-out
        await checked(false)
        if (mobile) {
          await swipe(item, 290, -150)
          // CHECK early-batch-swipe
          assert.equal(await p.locator('.thread-entry.quick-actions-open').count(), 0)
          await checked(false)
        }
        await activate(item)
        await activate(button(p, '全选'))
        // CHECK early-batch-all
        assert.equal(await p.locator('.thread-entry input:checked').count(), 2)
        await activate(button(p, '清空'))
        // CHECK early-batch-clear
        await checked(false)
        await activate(button(p, '关闭批量管理'))
        // CHECK early-batch-close
        await checkbox.waitFor({ state: 'detached' })
        assert.equal(await item.getAttribute('aria-pressed'), null)
        assert.equal(lifecycleWrites.length, 0)
        assert.equal(preferenceWrites.length, 0)
      },
      { holdVersions: () => true, ...(mobile ? phone : {}) },
    ),
  )
}
