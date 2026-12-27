import { assert, button, field, test } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const library = (p) => p.getByRole('dialog', { name: '常用提示词', exact: true })
const edit = (p) => field(library(p), '新的常用提示词')
const wide = { width: 1220, height: 820 }

test('empty desktop prompt editor can remain visible on a mobile list without an active chat', () =>
  workbench(
    async ({ page: p, commandWrites }) => {
      await button(p, '常用提示词').click()
      const panel = library(p)
      await button(panel, /添加常用提示词/).click()
      await edit(p).fill('编辑未提交')
      await p.setViewportSize(phone.viewport)
      await gone(p.locator('main.chat'))
      const choice = panel.locator('.template-choice').first()
      // CHECK probes-mid-library-hidden-source
      assert.ok(await panel.isVisible())
      assert.equal(await choice.getAttribute('aria-disabled'), 'true')
      assert.equal(await edit(p).inputValue(), '编辑未提交')
      await choice.scrollIntoViewIfNeeded()
      const box = await choice.boundingBox()
      assert.ok(
        await choice.evaluate((el) => {
          const r = el.getBoundingClientRect()
          return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))
        }),
      )
      await p.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
      assert.ok(await panel.isVisible())
      assert.equal(await edit(p).inputValue(), '编辑未提交')
      await button(panel, '关闭常用提示词').tap()
      assert.equal(await p.locator('.template-toggle').isVisible(), false)
      assert.equal(commandWrites.length, 0)
      await p.setViewportSize(wide)
      await button(p, '常用提示词').waitFor()
    },
    { hasTouch: true, viewport: wide },
  ))

for (const list of [true, false]) {
  test(`open prompt remains actionable while owner is hidden by ${list ? 'list' : 'reading'}`, () =>
    workbench(
      async ({ page: p, open, input, chat, commandWrites }) => {
        await open()
        await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await input.fill('仅作草稿保留')
        if (list) {
          await button(p, '返回会话列表').tap()
          await gone(chat)
          await p.setViewportSize(wide)
          await input.waitFor()
        } else {
          await button(p, '窗口内全屏').click()
          await p.locator('.workspace.chat-fullscreen').waitFor()
        }
        await button(p, '常用提示词').click()
        const panel = library(p)
        const choice = panel.locator('.template-choice').first()
        await choice.waitFor()
        const text = await choice.innerText()
        await p.setViewportSize(phone.viewport)
        await gone(input)
        await tick(p)
        // CHECK probes-mid-library-writable
        assert.ok(await panel.isVisible())
        assert.equal(await chat.isVisible(), !list)
        assert.equal(await choice.getAttribute('aria-disabled'), 'false')
        assert.equal(commandWrites.length, 0)
        await Promise.all([p.waitForResponse('**/targets/east/threads/shared/messages'), choice.tap()])
        await gone(panel)
        await tick(p)
        // CHECK probes-mid-library-submit
        assert.equal(commandWrites.length, 1)
        assert.equal(commandWrites[0].body.text, text)
        assert.equal(await chat.isVisible(), !list)
        assert.equal(await input.isVisible(), false)
        await p.setViewportSize(wide)
        await input.waitFor()
        assert.equal(await input.inputValue(), '仅作草稿保留')
        assert.equal(commandWrites.length, 1)
      },
      { hasTouch: true, viewport: list ? phone.viewport : wide },
    ))
}
