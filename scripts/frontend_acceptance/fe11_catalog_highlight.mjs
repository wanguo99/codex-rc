// Independent FE11 result check. Keep the historical no-highlight probe and its failed runs intact.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const row = (entry) => entry.locator('.thread-row')
const more = (entry) => entry.locator('.row-more')
const menu = (entry) => entry.locator('.row-quick-actions')

async function paint(entry) {
  return entry.evaluate((el) => {
    const root = document.documentElement
    const previous = root.dataset.theme
    try {
      return ['light', 'dark'].map((theme) => {
        root.dataset.theme = theme
        return [el, el.querySelector('.thread-row')].map((node) => {
          const { backgroundColor, borderColor, boxShadow } = getComputedStyle(node)
          return {
            backgroundColor,
            borderColor,
            boxShadow,
            before: getComputedStyle(node, '::before').content,
          }
        })
      })
    } finally {
      if (previous === undefined) delete root.dataset.theme
      else root.dataset.theme = previous
    }
  })
}

for (const mobile of [false, true]) {
  const profile = mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {}
  const activate = (locator) => (mobile ? locator.tap() : locator.click())
  const cases = mobile
    ? 'W08-072/132/133 W09-062/064/070/071'
    : 'W08-071/073/074/130/131 W09-061/063/068/069/071'
  test(cases + ' · quick actions and selected chat · ' + engine, { timeout: 40000 }, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow, controls, versions, preferences, a, b } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        assert.equal(a.id, b.id)
        await loginWorkspace(ctx)
        const pinned = sessionRow('项目 A')
        const plain = sessionRow('项目 B')
        const selected = page.locator('.thread-row[aria-current=true]')
        async function opened(entry) {
          await activate(more(entry))
          await menu(entry).waitFor()
          assert.equal(await page.locator('.row-quick-actions').count(), 1)
          assert.equal(await more(entry).getAttribute('aria-expanded'), 'true')
          const id = await menu(entry).getAttribute('id')
          assert.ok(id)
          assert.equal(await more(entry).getAttribute('aria-controls'), id)
        }
        async function closed(entry) {
          await menu(entry).waitFor({ state: 'detached' })
          assert.equal(await more(entry).getAttribute('aria-expanded'), 'false')
          assert.equal(await more(entry).getAttribute('aria-controls'), null)
        }

        // The second toggle or the exposed part of the same row closes actions without opening a chat.
        for (const close of [more, row]) {
          await opened(pinned)
          await activate(close(pinned))
          await closed(pinned)
          assert.equal(await selected.count(), 0)
          assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
        }
        for (const enabled of [true, false]) {
          await opened(pinned)
          const [res] = await Promise.all([
            page.waitForResponse((r) => r.request().method() === 'PUT' && r.url().endsWith('/appearance')),
            activate(menu(pinned).getByRole('button', { name: enabled ? '勿扰' : '取消勿扰', exact: true })),
          ])
          assert.ok(res.ok())
          assert.deepEqual(
            res.request().postDataJSON().settings.mutedSessions,
            enabled ? [{ target: 'east', threadId: a.id }] : [],
          )
          await closed(pinned)
          await pinned.getByLabel('已勿扰').waitFor({ state: enabled ? 'visible' : 'detached' })
          assert.equal(await plain.getByLabel('已勿扰').count(), 0)
          assert.equal(await selected.count(), 0)
        }
        await opened(pinned)
        const [saved] = await Promise.all([
          page.waitForResponse(
            (r) => r.request().method() === 'PATCH' && r.url().endsWith('/east/preferences'),
          ),
          activate(menu(pinned).getByRole('button', { name: '置顶', exact: true })),
        ])
        assert.ok(saved.ok())
        await pinned.getByTitle('已置顶').waitFor()
        await closed(pinned)
        assert.deepEqual(preferences.east.data.pins, [a.id])
        assert.deepEqual(preferences.west.data.pins, [])
        if (!mobile) await page.mouse.move(0, 0)
        const baseline = [await paint(plain), await paint(pinned)]
        for (const theme of [0, 1])
          assert.notEqual(baseline[0][theme][0].backgroundColor, baseline[1][theme][0].backgroundColor)

        // Publish the initially withheld target epochs once, before checking live subscriptions.
        ctx.publish()
        // The same thread ID on another target must not inherit the stripe or the open menu.
        for (const [i, method] of (mobile ? ['tap', 'tap', 'tap'] : ['click', 'Enter', 'Space']).entries()) {
          const index = i % 2
          const current = index ? pinned : plain
          const other = index ? plain : pinned
          const title = index ? '项目 A' : '项目 B'
          const target = index ? 'east' : 'west'
          const control = row(current)
          if (i === 0) await opened(other)
          if (method === 'Enter' || method === 'Space') {
            await page.keyboard.press('Tab')
            await control.focus()
            assert.ok(
              await control.evaluate(
                (el) => el.matches(':focus-visible') && getComputedStyle(el).outlineStyle !== 'none',
              ),
            )
            assert.equal(await row(other).getAttribute('aria-current'), 'true')
            await page.keyboard.press(method)
          } else await activate(control)
          await closed(other)
          await page.getByText(title + ' 最近消息', { exact: true }).waitFor()
          await controls.waitForLiveSelection(target, a.id)
          assert.equal(controls.liveSelection.scope.epoch, versions[target].epoch)
          assert.ok(await page.getByRole('heading', { name: title, exact: true }).isVisible())
          assert.equal(await selected.count(), 1)
          assert.equal(await control.getAttribute('aria-current'), 'true')
          if (mobile) {
            await page.getByTitle('返回会话列表', { exact: true }).tap()
            await control.waitFor()
          } else await page.mouse.move(0, 0)
          const active = await paint(current)
          for (const theme of [0, 1]) {
            const style = active[theme][0]
            for (const base of baseline)
              assert.notEqual(style.backgroundColor, base[theme][0].backgroundColor)
            assert.match(style.boxShadow, /\binset\b/)
            assert.match(style.boxShadow, /(?:^|\s)[1-9]\d*(?:\.\d+)?px 0px\b/)
          }
          assert.deepEqual(await paint(other), baseline[1 - index])
          if (!mobile) {
            await control.hover()
            assert.deepEqual(await paint(current), active)
          }
          await opened(other)
          await opened(current)
          await closed(other)
          if (mobile) await activate(control)
          else {
            await more(current).press('Escape')
            assert.ok(await more(current).evaluate((el) => document.activeElement === el))
          }
          await closed(current)
          if (!mobile) await page.mouse.move(0, 0)
          assert.equal(await selected.count(), 1)
          assert.equal(await control.getAttribute('aria-current'), 'true')
          assert.equal(await row(other).getAttribute('aria-current'), null)
          assert.ok(await control.isVisible())
          if (mobile) assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
          else assert.ok(await page.getByRole('heading', { name: title, exact: true }).isVisible())
          assert.deepEqual(await paint(current), active)
          assert.deepEqual(await paint(other), baseline[1 - index])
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
      { ...profile, holdVersions: () => true },
    ),
  )
}
