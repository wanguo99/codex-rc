// Verify each actual browser activation route with identical native IDs across targets.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

async function tabFromSearch(page, control) {
  await page.getByLabel('搜索会话', { exact: true }).click()
  const max = await page.locator('button, a[href], [tabindex], input, textarea, select').count()
  for (let n = 0; n < max; n++) {
    await page.keyboard.press('Tab')
    if (!(await control.evaluate((el) => el === document.activeElement))) continue
    assert.ok(
      await control.evaluate((el) => {
        const css = getComputedStyle(el)
        return (
          el.tagName === 'BUTTON' &&
          el.matches(':focus-visible') &&
          !['none', 'hidden'].includes(css.outlineStyle) &&
          parseFloat(css.outlineWidth) > 0
        )
      }),
    )
    return
  }
  assert.fail('Row was not reachable by Tab from search')
}

async function paint(entry) {
  return entry.evaluate((el) => {
    const { backgroundColor, boxShadow } = getComputedStyle(el)
    return { backgroundColor, boxShadow }
  })
}

for (const mobile of [false, true]) {
  const title = mobile
    ? 'W08-072 tap, batch and return to list'
    : 'W08-071/073/074 click, Tab and Enter or Space'
  test(title + ' · ' + engine, { timeout: 40000 }, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, a, b, preferences, controls, versions } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        preferences.east.data.pins = [a.id]
        assert.equal(a.id, b.id)
        await loginWorkspace(ctx)
        const entries = [sessionRow('项目 B'), sessionRow('项目 A')]
        const rows = entries.map((e) => e.locator('.thread-row'))
        const button = (name) => page.getByRole('button', { name, exact: true })
        const activate = (node) => (mobile ? node.tap() : node.click())
        const selected = page.locator('.thread-row[aria-current=true]')
        await entries[1].getByTitle('已置顶').waitFor()
        if (!mobile) await page.mouse.move(0, 0)
        const original = await Promise.all(entries.map(paint))
        assert.notEqual(original[0].backgroundColor, original[1].backgroundColor)
        await activate(entries[1].locator('.row-more'))
        await entries[1].locator('.row-quick-actions').waitFor()
        assert.equal(await selected.count(), 0)
        for (const [idx, key] of [null, 'Enter', 'Space'].entries()) {
          const i = idx % 2
          const side = i ? 'east' : 'west'
          const name = i ? '项目 A' : '项目 B'
          const previous = controls.liveSelection
          if (!mobile && key) {
            const before = await paint(entries[1 - i])
            await tabFromSearch(page, rows[i])
            await page.mouse.move(0, 0)
            assert.equal(controls.liveSelection, previous)
            assert.equal(await rows[1 - i].getAttribute('aria-current'), 'true')
            assert.equal(await rows[i].getAttribute('aria-current'), null)
            assert.deepEqual(await paint(entries[1 - i]), before)
            await page.keyboard.press(key)
          } else await activate(rows[i])
          await page.locator('.row-quick-actions').waitFor({ state: 'detached' })
          await page.getByText(name + ' 最近消息', { exact: true }).waitFor()
          await controls.waitForLiveSelection(side, a.id)
          const live = controls.liveSelection
          assert.equal(live.scope.epoch, versions[side].epoch)
          if (previous) assert.equal(live.subscription, previous.subscription + 1)
          assert.ok(await page.getByRole('heading', { name, exact: true }).isVisible())
          assert.equal(await selected.count(), 1)
          assert.equal(await rows[i].getAttribute('aria-current'), 'true')
          assert.equal(await rows[1 - i].getAttribute('aria-current'), null)
          if (mobile) {
            await page.locator('.workspace.mobile-chat').waitFor()
            await activate(button('返回会话列表'))
            await rows[i].waitFor()
            assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
          } else await page.mouse.move(0, 0)
          const style = await paint(entries[i])
          assert.match(style.boxShadow, /inset/)
          for (const base of original) assert.notEqual(style.backgroundColor, base.backgroundColor)
          assert.deepEqual(await paint(entries[1 - i]), original[1 - i])
          assert.equal(await rows[i].getAttribute('aria-current'), 'true')
        }
        await activate(button('批量管理'))
        const check = entries[1].getByRole('checkbox')
        await check.waitFor()
        const before = controls.liveSelection
        for (const value of [true, false]) {
          await activate(rows[1])
          assert.equal(await check.isChecked(), value)
          assert.equal(await rows[0].getAttribute('aria-current'), 'true')
          assert.equal(await selected.count(), 1)
          assert.equal(controls.liveSelection, before)
          if (mobile) assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
          else {
            assert.ok(await page.getByRole('heading', { name: '项目 B', exact: true }).isVisible())
            assert.ok(await page.getByText('项目 B 最近消息', { exact: true }).isVisible())
          }
        }
        await activate(button('关闭批量管理'))
        await check.waitFor({ state: 'detached' })
        if (mobile) {
          const old = controls.eventSocket
          await page.reload()
          await rows[0].waitFor()
          await entries[1].getByTitle('已置顶').waitFor()
          assert.notEqual(controls.eventSocket, old)
          assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
          assert.ok(await page.getByTitle('返回会话列表', { exact: true }).isHidden())
          assert.ok(await rows[0].isVisible())
          assert.ok(!controls.liveSelection?.scope)
        }
        for (const writes of [
          ctx.commandWrites,
          ctx.windowWrites,
          ctx.interactionWrites,
          ctx.lifecycleWrites,
          ctx.sessionOrderWrites,
        ])
          assert.deepEqual(writes, [])
      },
      mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
    ),
  )
}
