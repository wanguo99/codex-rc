// Synthetic pointer locations bracket the documented CSS-pixel edge. Start and cancel the drag in a browser.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

test('W15-178,179,186 check every edge move and Escape cleanup without saving', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, promptLibraries, commandWrites } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      const original = Array.from({ length: 22 }, (_, i) => '样例 ' + i)
      promptLibraries[0].items = [...original]
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').click()
      const open = page.getByRole('button', { name: '常用提示词', exact: true })
      await open.click()
      const panel = page.getByRole('dialog', { name: '常用提示词' })
      const list = panel.locator('.template-list')
      const handle = list.locator('.template-choice').last()
      await handle.waitFor()
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await list.evaluate(async (el) => {
        el.scrollTop = el.scrollHeight
        el.addEventListener('pointerdown', (e) => (window.edgePointer = e.pointerId), {
          once: true,
          capture: true,
        })
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
      })
      const last = await handle.boundingBox()
      await page.mouse.move(last.x + 12, last.y + 6)
      await page.mouse.down()
      await page.mouse.move(last.x + 12, last.y - 55, { steps: 4 })
      const ghost = page.locator('.drag-preview')
      await ghost.waitFor()
      const result = await handle.evaluate((el) => {
        const list = el.closest('.template-list')
        list.scrollTop = Math.floor((list.scrollHeight - list.clientHeight) / 2)
        const { left, right, top, bottom } = list.getBoundingClientRect()
        const x = Math.ceil(left + 18)
        const move = (x, y) => {
          const before = list.scrollTop
          const event = new PointerEvent('pointermove', {
            pointerId: window.edgePointer,
            pointerType: 'mouse',
            buttons: 1,
            clientX: x,
            clientY: y,
            bubbles: true,
          })
          el.dispatchEvent(event)
          return list.scrollTop - before
        }
        const up = Math.ceil(top + 24)
        const down = Math.floor(bottom - 24)
        return [
          [move(x, up), move(x, up - 1), move(x + 1, up - 2), move(Math.floor(left) - 1, up - 1)],
          [move(x, down), move(x, down + 1), move(x + 1, down + 2), move(Math.ceil(right) + 1, down + 1)],
        ]
      })
      assert.deepEqual(result[0], [0, -14, -14, 0])
      assert.deepEqual(result[1], [0, 14, 14, 0])
      await page.keyboard.press('Escape')
      await page.mouse.up()
      assert.equal(await ghost.count(), 0)
      if (!(await panel.isVisible())) await open.click()
      await handle.waitFor()
      assert.deepEqual(
        await list.locator('.template-option').evaluateAll((rows) => rows.map((x) => x.style.order)),
        original.map(() => ''),
      )
      assert.equal(await page.locator('[data-drag-slot],.sorting-rows').count(), 0)
      assert.deepEqual(promptLibraries[0], { revision: 0, items: original })
      assert.equal(commandWrites.length, 0)
    },
    { viewport: { width: 470, height: 520 } },
  ))
