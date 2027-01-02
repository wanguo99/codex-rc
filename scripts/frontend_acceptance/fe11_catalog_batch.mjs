// Actual Tab navigation and row hover while the open thread and bulk selection coexist.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const row = (entry) => entry.locator('.thread-row')

function colors(entry) {
  return entry.evaluate((node) => {
    const root = document.documentElement
    const previous = root.dataset.theme
    try {
      return ['light', 'dark'].map((theme) => {
        root.dataset.theme = theme
        const { backgroundColor, borderColor, boxShadow } = getComputedStyle(node)
        return { backgroundColor, borderColor, boxShadow }
      })
    } finally {
      if (previous === undefined) delete root.dataset.theme
      else root.dataset.theme = previous
    }
  })
}

async function tabTo(page, control) {
  const limit = await page.locator('button,a[href],input,select,textarea,[tabindex]').count()
  // The panel opener has just changed to the close button. Start keyboard
  // navigation there so every engine traverses the same controls.
  await page.getByRole('button', { name: '关闭批量管理', exact: true }).focus()
  for (let step = 0; step <= limit; step++) {
    await page.keyboard.press('Tab')
    if (await control.evaluate((node) => node.matches(':focus-visible'))) {
      assert.ok(
        await control.evaluate((node) => {
          const { outlineStyle, outlineWidth, outlineColor } = getComputedStyle(node)
          return (
            node === document.activeElement &&
            !['none', 'hidden'].includes(outlineStyle) &&
            parseFloat(outlineWidth) >= 1 &&
            outlineColor !== 'rgba(0, 0, 0, 0)'
          )
        }),
      )
      return
    }
  }
  assert.fail('Tab did not reach the current row from the bulk panel')
}

for (const currentPinned of [false, true]) {
  const current = currentPinned ? '项目 A' : '项目 B'
  const other = currentPinned ? '项目 B' : '项目 A'
  const id = currentPinned ? 'W09-157' : 'W09-156'
  test(['W08-134', id, engine, 'focus and hover survive an independent bulk choice'].join(' · '), () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, a, b, controls, sessionRow, preferences } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      preferences.east.data.pins = [a.id]
      await loginWorkspace(ctx)
      const open = sessionRow(current)
      const peer = sessionRow(other)
      const button = (name) => page.getByRole('button', { name, exact: true })
      await sessionRow('项目 A').getByTitle('已置顶').waitFor()
      await row(open).click()
      await controls.waitForLiveSelection(currentPinned ? 'east' : 'west', currentPinned ? a.id : b.id)
      await button('批量管理').click()
      await open.getByRole('checkbox').waitFor()
      await page.mouse.move(0, 0)
      assert.ok(await page.evaluate(() => matchMedia('(hover: hover)').matches))
      const initial = await colors(open)
      const plain = await colors(peer)
      for (const paint of initial) assert.match(paint.boxShadow, /inset/)
      await row(peer).hover()
      const hovered = await colors(peer)
      for (const i of [0, 1]) assert.notEqual(hovered[i].backgroundColor, plain[i].backgroundColor)
      await row(peer).click()
      assert.equal(await row(peer).getAttribute('aria-pressed'), 'true')
      assert.ok(await peer.getByRole('checkbox').isChecked())
      assert.equal(await row(peer).getAttribute('aria-current'), null)
      const selected = await colors(peer)
      for (const i of [0, 1]) {
        assert.notEqual(selected[i].backgroundColor, hovered[i].backgroundColor)
        assert.notEqual(selected[i].borderColor, plain[i].borderColor)
      }
      await row(open).hover()
      assert.deepEqual(await colors(open), initial)
      assert.deepEqual(await colors(peer), selected)
      await page.mouse.move(0, 0)
      await tabTo(page, row(open))
      assert.deepEqual(await colors(open), initial)
      // A batch is restricted to one target even when both use the same thread ID.
      assert.equal(await row(open).getAttribute('aria-disabled'), 'true')
      await page.keyboard.press('Space')
      assert.equal(await open.getByRole('checkbox').isChecked(), false)
      assert.ok(await peer.getByRole('checkbox').isChecked())
      await row(peer).click()
      assert.equal(await peer.getByRole('checkbox').isChecked(), false)
      await page.mouse.move(0, 0)
      await tabTo(page, row(open))
      assert.ok(await open.getByRole('checkbox').isEnabled())
      await page.keyboard.press('Space')
      assert.ok(await open.getByRole('checkbox').isChecked())
      assert.equal(await peer.getByRole('checkbox').isChecked(), false)
      assert.equal(await row(open).getAttribute('aria-current'), 'true')
      const both = await colors(open)
      for (const i of [0, 1]) {
        assert.equal(both[i].boxShadow, initial[i].boxShadow)
        assert.notEqual(both[i].borderColor, initial[i].borderColor)
        assert.notEqual(both[i].backgroundColor, selected[i].backgroundColor)
      }
      await row(open).hover()
      assert.deepEqual(await colors(open), both)
      await button('关闭批量管理').click()
      await open.getByRole('checkbox').waitFor({ state: 'detached' })
      await page.mouse.move(0, 0)
      assert.deepEqual(await colors(peer), plain)
      assert.deepEqual(await colors(open), initial)
      assert.equal(await row(open).getAttribute('aria-current'), 'true')
      assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 1)
      assert.deepEqual(ctx.commandWrites, [])
      assert.deepEqual(preferences.east.data.pins, [a.id])
    }),
  )
}
