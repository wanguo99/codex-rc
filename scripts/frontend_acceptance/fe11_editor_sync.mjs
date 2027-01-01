// FE11.8, after restoring synchronous questions. Block any new editor request
// so focus and first-use assertions cannot accidentally rely on a warm cache.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
import { presentQuestions } from '../../frontend/tests/workspace/question-cards.mjs'

for (const fixed of [true, false]) {
  test('W18-288–290 first gesture focuses the available editor, choices=' + fixed, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        let chunks = 0
        await page.route('**/assets/QuestionEditor-*.js', (route) => {
          chunks++
          return route.abort()
        })
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const question = { id: 'colour', header: '选择', question: '合成颜色' }
        if (fixed) question.options = [{ label: '蓝' }, { label: '绿' }]
        presentQuestions(ctx, [question], true)
        const stack = page.locator('.interaction-window-stack')
        await stack.locator('.interaction-question-action').tap()
        const card = stack.locator('.request-card')
        await card.waitFor()
        const field = card.locator(fixed ? '.option-list' : '.question input')
        assert.equal(await field.count(), 1)
        assert.equal(await field.evaluate((el) => el === document.activeElement), true)
        if (fixed) assert.equal(await card.locator('.option').count(), 2)
        else {
          await field.fill('临时答案')
          await stack.getByRole('button', { name: '收起交互面板' }).tap()
          await stack.locator('.interaction-question-action').tap()
          assert.equal(await field.inputValue(), '临时答案')
          await page.keyboard.press('Escape')
          await card.waitFor({ state: 'detached' })
          assert.equal(ctx.a.needsAttention, true)
          assert.deepEqual(ctx.a.pendingKeys, ['batch'])
        }
        assert.equal(chunks, 0)
        assert.deepEqual([ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])
      },
      { hasTouch: true, viewport: { width: 390, height: 780 } },
    ),
  )
}
