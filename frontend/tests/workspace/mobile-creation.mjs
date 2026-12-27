import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const [kind, value] of [
  ['device', ''],
  ['status', 'loaded'],
]) {
  test('navigation: mobile create, return and refresh from ' + kind + ' filter', async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, lifecycleWrites, commandWrites } = ctx
        ctx.updateAttention(false)
        await loginWorkspace(ctx)
        const button = (name) => page.getByRole('button', { name, exact: true })
        const filter = kind === 'status' ? ctx.statusFilter : ctx.deviceFilter
        await filter.selectOption(value)
        await button('新建会话').click()
        const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
        await dialog.getByLabel('新建会话连接').selectOption('west')
        const directory = dialog.getByRole('button', { name: '工作目录', exact: true })
        assert.ok(
          await directory.evaluate((el) => {
            const field = getComputedStyle(el)
            const select = getComputedStyle(el.closest('.workspace-picker').querySelector('select'))
            const arrows = el.querySelector('svg').getBoundingClientRect()
            const box = el.getBoundingClientRect()
            return (
              field.backgroundColor === select.backgroundColor &&
              field.borderTopColor === select.borderTopColor &&
              arrows.width > 0 &&
              arrows.right <= box.right &&
              box.right - arrows.right < 18
            )
          }),
        )
        await directory.click()
        await dialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
        await dialog.getByRole('radio', { name: /west-page-two/ }).check()
        await dialog.getByRole('button', { name: '选择此目录', exact: true }).click()
        await button('创建会话').click()
        const heading = page.getByRole('heading', { name: '空白会话 1', exact: true })
        await heading.waitFor()
        await button('返回会话列表').click()
        await ctx.sessionRow('空白会话 1').waitFor()
        assert.equal(await page.getByLabel('筛选类型', { exact: true }).inputValue(), kind)
        assert.equal(await filter.inputValue(), value)
        await page.reload()
        await button('新建会话').waitFor()
        assert.equal(await heading.isVisible(), false)
        assert.equal(lifecycleWrites.length, 1)
        assert.equal(commandWrites.length, 0)
      },
      { viewport: { width: 390, height: 800 }, hasTouch: true },
    )
  })
}
