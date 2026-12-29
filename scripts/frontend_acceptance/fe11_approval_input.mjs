// The workbench checks an approval on a different target while the selected
// session's editor changes. Never activate a decision button in this test.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
const phases = [
  ['W18-277', 'cleared'],
  ['W18-278', 'draft'],
  ['W18-279', 'composition'],
]
const settle = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
const focused = (locator) => locator.evaluate((el) => el === document.activeElement)

for (const mobile of [false, true]) {
  for (const [id, phase] of phases) {
    test(
      [
        'W18-276',
        id,
        engine,
        mobile ? 'touch' : 'desktop',
        'editor changed during approval verification',
        phase,
      ].join(' · '),
      () =>
        withWorkspaceFixture(
          async (ctx) => {
            const { page, a, controls, updateAttention, sessionRow } = ctx
            page.setDefaultTimeout(7000)
            updateAttention(false, undefined, false)
            await loginWorkspace(ctx)
            const select = sessionRow('项目 A').locator('.thread-row')
            if (mobile) await select.tap()
            else await select.click()
            await controls.waitForLiveSelection('east', a.id)
            const editor = page.getByLabel('会话消息输入', { exact: true })
            const accept = page.getByRole('button', { name: '同意本次', exact: true })
            const held = Promise.withResolvers()
            const path = '**/targets/west/threads/shared/interactions'
            await page.route(path, async (route) => {
              await held.promise
              await route.fallback()
            })
            const current = 'Local text still being edited'
            await editor.fill(phase === 'cleared' ? current : '')
            await editor.focus()
            const incoming = page.waitForRequest(path)
            const reply = page.waitForResponse(path)
            try {
              updateAttention(true, 'held-' + phase)
              const request = await incoming
              assert.ok(request.method() === 'GET' && request.headers()['x-rc-device'])
              assert.equal(await accept.count(), 0)
              if (phase === 'cleared') {
                await editor.selectText()
                await page.keyboard.press('Backspace')
              } else if (phase === 'draft') {
                await page.keyboard.insertText(current)
                await editor.evaluate((input) => input.setSelectionRange(1, 5))
              } else {
                await editor.dispatchEvent('compositionstart')
                assert.ok(await editor.evaluate((input) => input.hasAttribute('data-composing')))
              }
              assert.ok(await focused(editor))
              await page.evaluate(() => {
                window.decisionFocus = 0
                document.addEventListener('focusin', (evt) => {
                  if (evt.target.closest('.interaction-banner-buttons')) window.decisionFocus++
                })
              })
            } finally {
              held.resolve()
            }
            const response = await reply
            assert.ok(response.ok())
            const detail = await response.json()
            assert.equal(detail.targetId, 'west')
            assert.equal(detail.threadId, a.id)
            assert.equal(detail.epoch, ctx.versions.west.epoch)
            assert.ok(detail.pending.some((item) => item.key === 'held-' + phase))
            await accept.waitFor()
            await settle(page)
            assert.ok(await accept.isEnabled())
            const empty = phase === 'cleared'
            assert.equal(await page.evaluate(() => window.decisionFocus), empty ? 1 : 0)
            assert.ok(await focused(empty ? accept : editor))
            assert.equal(await editor.inputValue(), phase === 'draft' ? current : '')
            if (phase === 'draft')
              assert.deepEqual(await editor.evaluate((el) => [el.selectionStart, el.selectionEnd]), [1, 5])
            if (phase === 'composition') {
              await editor.dispatchEvent('compositionend')
              await page.keyboard.insertText('编辑中')
              await settle(page)
              assert.ok(await focused(editor))
              assert.equal(await editor.inputValue(), '编辑中')
              assert.equal(await page.evaluate(() => window.decisionFocus), 0)
            }
            assert.equal(controls.liveSelection.scope.target, 'east')
            for (const writes of [ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites])
              assert.equal(writes.length, 0)
            if (empty) {
              // W18-297. Returning to the empty editor is a user focus change,
              // even though collapsing the panel remounts the quick approval.
              const dock = page.locator('.interaction-dock')
              const details = dock.getByRole('button', { name: '查看详情', exact: true })
              if (mobile) await details.tap()
              else await details.click()
              const summary = dock.locator('.request-approval-details summary')
              await summary.waitFor()
              assert.ok(await focused(summary))
              const prior = await page.evaluate(() => window.decisionFocus)
              await editor.focus()
              await accept.waitFor()
              await settle(page)
              assert.equal(await dock.locator('.request-card').count(), 0)
              assert.ok(await accept.isEnabled())
              assert.ok(await focused(editor))
              assert.equal(await page.evaluate(() => window.decisionFocus), prior)
              await page.keyboard.press('x')
              assert.equal(await editor.inputValue(), 'x')
              assert.equal(controls.liveSelection.scope.target, 'east')
              for (const writes of [ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites])
                assert.equal(writes.length, 0)
            }
          },
          mobile ? { viewport: { width: 375, height: 812 }, hasTouch: true } : {},
        ),
    )
  }
}
