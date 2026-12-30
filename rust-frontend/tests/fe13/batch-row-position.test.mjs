import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const chunk = '**/assets/SessionBatchPanel-*.js'
const frame = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

for (const touch of [false, true]) {
  const input = touch ? 'touch' : 'mouse'
  test(`batch: late controls keep the originally targeted checkbox under the ${input} point`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, created, row } = ctx
        ctx.updateAttention(false, undefined, false)
        for (let i = 1; i <= 5; i++)
          created.push({
            target: 'west',
            thread: { ...row('extra-' + i, '合成会话 ' + i), lastInputAt: 30 - i },
          })
        await loginWorkspace(ctx, { expectedRows: 8 })
        await ctx.deviceFilter.selectOption('west')
        const gate = Promise.withResolvers()
        await page.route(chunk, async (route) => {
          await gate.promise
          await route.continue()
        })
        const panel = page.getByLabel('批量操作', { exact: true })
        const label = '选择会话 合成会话 3'
        const checkbox = page.getByRole('checkbox', { name: label, exact: true })
        try {
          const open = page.getByRole('button', { name: '批量管理', exact: true })
          await Promise.all([page.waitForRequest(chunk), touch ? open.tap() : open.click()])
          await page.getByText('正在打开批量管理…', { exact: true }).waitFor()
          await checkbox.waitFor()
          await frame(page)
          assert.equal(await panel.count(), 0)
          assert.ok(await checkbox.isEnabled())
          const before = await checkbox.boundingBox()
          const x = before.x + before.width / 2
          const y = before.y + before.height / 2
          if (!touch) await page.mouse.move(x, y)
          gate.resolve()
          await panel.waitFor()
          await frame(page)
          // Resolve the coordinate once, before the controls arrive. A locator click
          // would find the new position and conceal selection of a different session.
          if (touch) await page.touchscreen.tap(x, y)
          else await page.mouse.click(x, y)
          await frame(page)
          assert.deepEqual(
            await page
              .locator('.batch-row-check input:checked')
              .evaluateAll((nodes) => nodes.map((el) => el.getAttribute('aria-label'))),
            [label],
          )
          assert.equal(await checkbox.isChecked(), true)
          assert.deepEqual(await checkbox.boundingBox(), before)
          assert.deepEqual(ctx.preferenceWrites, [])
          assert.deepEqual(ctx.commandWrites, [])
          assert.deepEqual(ctx.lifecycleWrites, [])
        } finally {
          gate.resolve()
        }
      },
      { viewport: { width: touch ? 390 : 1360, height: 840 }, hasTouch: touch },
    ))
}
