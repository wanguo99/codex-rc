// A lifted, collapsed notification must leave the end of the transcript operable.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
import { presentQuestions } from '../../frontend/tests/workspace/question-cards.mjs'

for (const height of [820, 560]) {
  test(`W14-004/008 + W18-584: last switch under a mobile notification at height ${height}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await sessionRow('项目 A').locator('.thread-row').tap()
        const chat = page.locator('.chat .transcript')
        const last = chat.getByText('项目 A 最近消息', { exact: true })
        await last.waitFor()
        const control = chat.getByRole('switch', { name: '实时执行记录', exact: true })
        await control.waitFor()
        const dock = page.locator('.interaction-window-stack')
        const content = chat.locator('.transcript-content')
        const spacer = () => content.evaluate((el) => getComputedStyle(el, '::after').height)
        const before = await spacer()
        presentQuestions(
          ctx,
          [{ id: 'one', header: '问题', question: '确认', isOther: true, options: [{ label: '默认' }] }],
          false,
          true,
        )
        await dock.getByRole('button', { name: '输入', exact: true }).waitFor()
        const box = await control.elementHandle()
        // Check the actual target before Playwright can scroll on tap.
        for (const state of ['true', 'false']) {
          await page.waitForFunction((el) => {
            const r = el.getBoundingClientRect()
            const top = document.querySelector('.interaction-window-stack')?.getBoundingClientRect().top
            const x = (r.left + r.right) / 2
            return (
              r.bottom <= top &&
              [r.top + 3, r.bottom - 3].every((y) => el.contains(document.elementFromPoint(x, y)))
            )
          }, box)
          await control.tap()
          await page.waitForFunction(([el, value]) => el.getAttribute('aria-checked') === value, [box, state])
          assert.ok(await dock.isVisible())
          assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
        }
        await last.tap()
        await dock.waitFor({ state: 'detached' })
        assert.equal(await spacer(), before)
        assert.equal(
          await page.locator('.workspace').evaluate((el) => el.style.getPropertyValue('--dock-height')),
          '',
        )
        assert.deepEqual(
          [ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites, ctx.lifecycleWrites],
          [[], [], [], []],
        )
      },
      { hasTouch: true, viewport: { width: 390, height } },
    ))
}

test('W14-008: a collapsed card does not move an older reading position', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').tap()
      const chat = page.locator('.chat .transcript')
      await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
      const at = () => chat.evaluate((el) => el.scrollTop)
      const tick = () =>
        page.evaluate(
          () =>
            new Promise((done) =>
              requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(done))),
            ),
        )
      await tick()
      await chat.dispatchEvent('touchmove')
      await chat.evaluate((el) => {
        el.scrollTop = el.scrollTop - 300
      })
      await page.locator('.chat .transcript:not(.follow-latest)').waitFor()
      await tick()
      const position = await at()
      assert.ok(position > 0)
      presentQuestions(
        ctx,
        [{ id: 'one', header: '问题', question: '确认', isOther: true, options: [{ label: '默认' }] }],
        false,
        true,
      )
      await page.locator('.interaction-window-stack .interaction-banner').waitFor()
      await page.waitForFunction(
        () =>
          parseFloat(getComputedStyle(document.querySelector('.transcript-content'), '::after').height) > 0,
      )
      await tick()
      assert.equal(await at(), position)
      assert.deepEqual(
        [ctx.interactionWrites, ctx.commandWrites, ctx.windowWrites, ctx.lifecycleWrites],
        [[], [], [], []],
      )
    },
    { hasTouch: true, viewport: { width: 390, height: 820 } },
  ))
