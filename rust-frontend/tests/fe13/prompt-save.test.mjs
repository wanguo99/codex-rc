import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const endpoint = '**/api/v2/prompts'

for (const mode of ['edited', 'readback', 'composition', 'cancel', 'retyped', 'wrong reply', 'unchanged']) {
  test('W15-128–132/158/160/164/165 prompt confirmation belongs to the submitted edit · ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, lifecycleWrites, commandWrites, interactionWrites } = ctx
      page.setDefaultTimeout(8500)
      await loginWorkspace(ctx)
      await button(page, '常用提示词').click()
      const panel = page.getByRole('dialog', { name: '常用提示词' })
      const open = panel.getByRole('button', { name: /添加常用提示词/ })
      const editor = panel.getByLabel('新的常用提示词')
      const submit = button(panel, '添加')
      const saved = panel.locator('.template-choice')
      await open.click()
      await editor.fill('第一条')
      const list = ['账号收藏', '第一条']
      const wrong = mode === 'wrong reply'
      const reread = mode === 'readback'
      const release = Promise.withResolvers()
      const log = []
      await page.route(endpoint, async (route) => {
        const req = route.request()
        log.push(req.method() === 'PUT' ? req.postDataJSON() : 'GET')
        if (log.length === 1) {
          if (reread) return route.fulfill({ status: 409, json: { detail: '修订已变化' } })
          await release.promise
          return route.fulfill({ json: { revision: 1, items: wrong ? [...list].reverse() : list } })
        }
        if (req.method() === 'GET') {
          await release.promise
          return route.fulfill({ json: { revision: 1, items: wrong ? ['另一端已更新'] : list } })
        }
        return route.fulfill({ json: { revision: 2, items: [...list, '第二条'] } })
      })
      try {
        const pending = page.waitForRequest(
          (req) => req.url().endsWith('/api/v2/prompts') && req.method() === (reread ? 'GET' : 'PUT'),
        )
        await submit.click()
        await pending
        assert.ok(await editor.isEditable())
        assert.ok(await submit.isDisabled())
        assert.ok(await button(panel, '移除常用提示词').isDisabled())
        if (mode === 'cancel') {
          await button(panel, '取消').click()
          await saved.first().focus()
        } else if (mode === 'composition') {
          await editor.focus()
          await editor.evaluate((element) => {
            element.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
            element.value = '拼音输入'
            element.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true }))
          })
        } else if (['edited', 'readback', 'retyped'].includes(mode)) {
          await editor.fill('第二条')
          if (mode === 'retyped') await editor.fill('第一条')
        }
        await page.evaluate(() => window.dispatchEvent(new Event('online')))
        release.resolve()
        await panel.locator('.template-remove:enabled').first().waitFor()
        const first = { revision: 0, items: list }
        if (wrong) {
          assert.deepEqual(log, [first, 'GET'])
          await panel.getByRole('alert').filter({ hasText: '请核对列表后重新保存' }).waitFor()
          assert.deepEqual(await saved.allTextContents(), ['另一端已更新'])
          assert.equal(await editor.inputValue(), '第一条')
        } else {
          assert.deepEqual(log, reread ? [first, 'GET'] : [first])
          assert.deepEqual(await saved.allTextContents(), list)
          if (mode === 'unchanged' || mode === 'cancel') {
            assert.equal(await editor.count(), 0)
            const active = mode === 'cancel' ? saved.first() : open
            assert.ok(await active.evaluate((el) => el === document.activeElement))
          } else {
            assert.equal(await editor.count(), 1)
            assert.ok(await editor.evaluate((el) => el === document.activeElement))
            if (mode === 'composition') {
              assert.ok(await submit.isDisabled())
              assert.equal(await editor.inputValue(), '拼音输入')
              await editor.evaluate((element) => {
                element.value = '第二条'
                element.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
              })
            }
            assert.equal(await editor.inputValue(), mode === 'retyped' ? '第一条' : '第二条')
          }
        }
        assert.equal(await panel.getByText('已添加。', { exact: true }).count(), mode === 'unchanged' ? 1 : 0)
        if (['edited', 'readback', 'composition'].includes(mode)) {
          const before = log.slice()
          await submit.click()
          await open.waitFor()
          assert.deepEqual(log, [...before, { revision: 1, items: [...list, '第二条'] }])
          assert.deepEqual(await saved.allTextContents(), [...list, '第二条'])
        }
        assert.deepEqual([commandWrites, lifecycleWrites, interactionWrites], [[], [], []])
      } finally {
        release.resolve()
      }
    }),
  )
}
