// System-color emulation is a separate assertion from ordinary dark/light themes.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

function inspect(entry) {
  return entry.evaluate((el) => {
    const sample = document.createElement('span')
    sample.style.cssText =
      'position:fixed;visibility:hidden;forced-color-adjust:none;border:1px solid Highlight'
    document.body.append(sample)
    const reference = getComputedStyle(sample).borderLeftColor
    sample.remove()
    const style = getComputedStyle(el)
    return {
      media: matchMedia('(forced-colors: active)').matches,
      reference,
      color: style.borderLeftColor,
      visible:
        parseFloat(style.borderLeftWidth) > 0 &&
        style.borderLeftStyle === 'solid' &&
        style.borderLeftColor !== 'transparent' &&
        !/rgba\(.*?,\s*0\)$/.test(style.borderLeftColor),
      selected: el.classList.contains('selected'),
      current: el.querySelector('.thread-row').getAttribute('aria-current'),
      stripe: style.boxShadow,
    }
  })
}
for (const mobile of [false, true]) {
  test(
    [
      'F09-079',
      mobile ? 'W08-132 W08-133' : 'W08-130 W08-131',
      engine,
      'forced colors keep the current border distinct',
    ].join(' · '),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, a, b, sessionRow, preferences } = ctx
          page.setDefaultTimeout(8000)
          ctx.updateAttention(false, undefined, false)
          assert.equal(a.id, b.id)
          preferences.east.data.pins = [a.id]
          await loginWorkspace(ctx)
          const entries = ['项目 A', '项目 B'].map((title) => sessionRow(title))
          await entries[0].getByTitle('已置顶').waitFor()
          const choose = (el) => (mobile ? el.tap() : el.click())
          const check = async (index) => {
            const [current, peer] = await Promise.all([inspect(entries[index]), inspect(entries[1 - index])])
            assert.ok(current.media && peer.media, 'forced-colors: active is unavailable on this browser')
            assert.ok(current.selected && !peer.selected)
            assert.equal(current.current, 'true')
            assert.equal(peer.current, null)
            assert.equal(await page.locator('.thread-row[aria-current=true]').count(), 1)
            assert.ok(current.visible)
            assert.equal(current.color, current.reference)
            assert.notEqual(current.color, peer.color)
          }
          await page.emulateMedia({ forcedColors: 'active' })
          assert.equal(
            await page.evaluate(() => matchMedia('(forced-colors: active)').matches),
            true,
            'forced-colors: active is unavailable on this browser',
          )
          for (const index of [0, 1, 0]) {
            await choose(entries[index].locator('.thread-row'))
            await ctx.controls.waitForLiveSelection(index ? 'west' : 'east', a.id)
            if (mobile) await choose(page.getByTitle('返回会话列表', { exact: true }))
            await entries[index].waitFor()
            await check(index)
            if (!mobile) {
              await entries[index].hover()
              await check(index)
              await page.mouse.move(0, 0)
            }
            await page.emulateMedia({ forcedColors: 'none' })
            const normal = await inspect(entries[index])
            assert.equal(normal.media, false)
            assert.match(normal.stripe, /inset/)
            await page.emulateMedia({ forcedColors: 'active' })
            await check(index)
          }
          assert.deepEqual(ctx.commandWrites, [])
          assert.deepEqual(preferences.east.data.pins, [a.id])
        },
        mobile ? { viewport: { width: 390, height: 820 }, hasTouch: true } : {},
      ),
  )
}
