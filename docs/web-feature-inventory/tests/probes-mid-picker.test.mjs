import { assert, button, field, test } from './harness.mjs'
import { workbench, phone, tick } from './workbench.mjs'

const landscape = { width: 944, height: 450 }

for (const portrait of [true, false]) {
  test(`directory picker CSS follows resize but its history layer follows opening width ${portrait}`, () =>
    workbench(
      async ({ page: p, versions, lifecycleWrites }) => {
        let reads = 0
        await p.route('**/targets/west/directories', (route) => {
          reads++
          return route.fulfill({
            json: {
              targetId: 'west',
              epoch: versions.west.epoch,
              paths: ['/fixture/Alpha'],
              nextCursor: null,
            },
          })
        })
        await button(p, '新建会话').tap()
        const owner = p.getByRole('dialog', { name: '新建会话' })
        await field(owner, '新建会话连接').selectOption('west')
        const flag = () => p.evaluate(() => Boolean(history.state?.directoryPicker))
        const open = button(owner, '工作目录')
        await open.tap()
        const picker = p.getByRole('dialog', { name: '选择工作目录' })
        const choice = picker.getByRole('radio', { name: /Alpha/ })
        await choice.check()
        assert.equal(await flag(), portrait)
        await p.setViewportSize(portrait ? landscape : phone.viewport)
        await tick(p)
        // CHECK probes-mid-picker-switch
        assert.ok(await p.locator('.workspace.mobile-layout').isVisible())
        assert.ok(await choice.isChecked())
        assert.equal(reads, 1)
        const box = await picker.boundingBox()
        if (portrait) {
          // CHECK probes-mid-picker-widen
          assert.ok(box.width < landscape.width)
          assert.equal(await flag(), true)
          await p.goBack()
        } else {
          // CHECK probes-mid-picker-narrow
          assert.deepEqual(box, { x: 0, y: 0, ...phone.viewport })
          assert.equal(await flag(), false)
          await button(picker, '取消选择目录').tap()
        }
        await open.waitFor()
        assert.equal(await flag(), false)
        assert.equal(lifecycleWrites.length, 0)
      },
      { hasTouch: true, viewport: portrait ? phone.viewport : landscape },
    ))
}
