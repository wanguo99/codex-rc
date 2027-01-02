import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const chunk = '**/assets/PromptPicker-*.js'
async function setup(ctx) {
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const { page } = ctx
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  const input = page.getByLabel('会话消息输入')
  await input.fill('保留的草稿')
  await page.locator('button.send:enabled').waitFor()
  return {
    input,
    trigger: page.getByRole('button', { name: '常用提示词', exact: true }),
    dialog: page.getByRole('dialog', { name: '常用提示词', exact: true }),
  }
}

test('prompt picker: loading starts on demand, Escape cancels and a late module cannot steal focus', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const gate = Promise.withResolvers()
    let loads = 0
    await page.route(chunk, async (route) => {
      loads++
      await gate.promise
      await route.continue()
    })
    try {
      const { input, trigger, dialog } = await setup(ctx)
      assert.equal(loads, 0)
      const request = page.waitForRequest(chunk)
      await trigger.click()
      await request
      const pending = page.getByRole('dialog', { name: '正在打开常用提示词', exact: true })
      await pending.locator('button:focus').waitFor()
      await page.keyboard.press('Escape')
      await page.locator('.template-toggle:focus').waitFor()
      assert.equal(await trigger.getAttribute('aria-expanded'), 'false')
      const loaded = page.waitForResponse(chunk)
      gate.resolve()
      await (await loaded).finished()
      await page.evaluate(() => new Promise(requestAnimationFrame))
      assert.equal(await dialog.count(), 0)
      assert.equal(await pending.count(), 0)
      assert.equal(await trigger.evaluate((el) => el === document.activeElement), true)
      await trigger.click()
      await dialog.locator('.template-choice:focus').waitFor()
      await page.keyboard.press('Escape')
      await page.locator('.template-toggle:focus').waitFor()
      assert.equal(loads, 1)
      assert.equal(await input.inputValue(), '保留的草稿')
      assert.deepEqual(ctx.commandWrites, [])
    } finally {
      gate.resolve()
    }
  }))

test('prompt picker: failed loading on a phone closes the dialog, restores focus and never sends', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await page.route(chunk, (route) => route.abort(), { times: 1 })
      const { input, trigger, dialog } = await setup(ctx)
      await trigger.tap()
      await page.getByText('提示词加载失败，请刷新页面后重试。', { exact: true }).waitFor()
      await page.locator('.template-toggle:focus').waitFor()
      assert.equal(await trigger.getAttribute('aria-expanded'), 'false')
      assert.equal(await dialog.count(), 0)
      assert.equal(await input.inputValue(), '保留的草稿')
      assert.deepEqual(ctx.commandWrites, [])
      await page.reload()
      await page.getByLabel('会话消息输入').waitFor()
      await trigger.tap()
      await dialog.locator('.template-choice').first().waitFor()
      await dialog.getByRole('button', { name: '关闭常用提示词' }).tap()
      assert.deepEqual(ctx.commandWrites, [])
    },
    { viewport: { width: 390, height: 820 }, hasTouch: true },
  ))
