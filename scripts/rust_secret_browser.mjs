// The unmodified workbench should discard a secret field on any form revision.
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from '../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../frontend/tests/workspace/login.mjs'
import { presentQuestions } from '../frontend/tests/workspace/question-cards.mjs'

await withWorkspaceFixture(async (ctx) => {
  const page = ctx.page
  await page.addInitScript(() =>
    localStorage.setItem('codex-rc.appearance.v1', '{"autoInteractionPopup":false}'),
  )
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow('项目 A').locator('.thread-row').click()
  const show = (question) => presentQuestions(ctx, [
    { id: 's', header: '甲', question: 'A?', isOther: true, isSecret: true },
    { id: 'b', header: '乙', question, isOther: true },
  ], true)
  show('B?')
  const panel = page.locator('.reader-inline-interaction')
  const input = panel.locator('input[type=password]')
  await input.fill('fixture')
  show('C?')
  await panel.getByText('C?', { exact: true }).waitFor()
  assert.equal(await input.inputValue(), '')
  assert.equal(await panel.getByText('找回之前的答案').count(), 0)
  assert.equal(ctx.windowWrites.length, 0)
}, { hasTouch: true })
console.log('PASS masked answer cleared after a sibling question changed')
