import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

test('FE13.11 W15-023 keep a focused end caret visible when rotation wraps a long draft', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, commandWrites } = ctx
      page.setDefaultTimeout(8000)
      const errors = []
      page.on('pageerror', (e) => errors.push(/ResizeObserver/.test(e.message) ? 'resize' : e.name))
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').tap()
      const area = page.getByRole('textbox', { name: '会话消息输入', exact: true })
      const draft = '宽度缩小后应继续显示正在编辑的最后一行'.repeat(30) + '末段'
      await area.fill(draft)
      await page.evaluate(() => document.fonts.ready)
      async function resize(width, height) {
        await page.setViewportSize({ width, height })
        await page.evaluate(
          () =>
            new Promise((r) =>
              requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))),
            ),
        )
        return area.evaluate((el) => ({
          width: el.clientWidth,
          height: el.clientHeight,
          top: el.scrollTop,
          endGap: el.scrollHeight - el.clientHeight - el.scrollTop,
          focus: el === document.activeElement,
          selection: [el.selectionStart, el.selectionEnd],
        }))
      }
      for (const mode of ['middle', 'selection', 'blurred', 'end']) {
        await resize(844, 390)
        await area.evaluate(async (el, mode) => {
          el.focus()
          const end = mode === 'middle' ? 5 : el.value.length
          el.setSelectionRange(mode === 'selection' ? 0 : end, end)
          if (mode === 'blurred') el.blur()
          // Firefox scrolls to the selection asynchronously. Establish the
          // same user-chosen reading position after that browser adjustment.
          await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
          el.scrollTop = mode === 'end' ? el.scrollHeight : 0
        }, mode)
        const before = await resize(844, 390)
        const portrait = await resize(390, 844)
        const narrow = await resize(320, 844)
        console.log(
          JSON.stringify({ engine, mode, before, portrait, narrow, errors, writes: commandWrites.length }),
        )
        assert.ok(before.width > portrait.width && portrait.width > narrow.width)
        assert.ok(before.height < portrait.height && portrait.height === narrow.height)
        for (const state of [before, portrait, narrow]) {
          assert.equal(state.focus, mode !== 'blurred')
          assert.deepEqual(state.selection, before.selection)
          if (mode === 'end') {
            assert.equal(state.selection[0], draft.length)
            assert.ok(Math.abs(state.endGap) <= 2, 'End caret must stay within the editor')
          } else {
            assert.ok(state.top <= 2 && state.endGap > 100, 'Preserve the edit or reading position')
          }
        }
      }
      assert.equal(await area.inputValue(), draft)
      assert.deepEqual(commandWrites, [])
      assert.deepEqual(errors, [])
    },
    { hasTouch: true, viewport: { width: 844, height: 390 } },
  ))
