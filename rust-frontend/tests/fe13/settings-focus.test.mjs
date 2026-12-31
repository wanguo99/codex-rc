import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const panel = (root, name) => root.getByRole('dialog', { name, exact: true })
const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
const settled = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

for (const mobile of [false, true]) {
  const zoom = mobile && engine === 'chromium'
  const label = mobile ? 'W24-768' : 'W24-767'
  test(label + ' keyboard save, user input and Escape outside the panel' + (zoom ? ' at 2x' : ''), () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, api } = ctx
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        const launcher = button(page, mobile ? '展开导航侧栏' : '系统设置')
        await launcher.press('Enter')
        if (mobile) await button(panel(page, '导航侧栏'), '系统设置').press('Enter')
        const settings = panel(page, '系统设置')
        const save = button(settings, '保存设置')
        const width = settings.getByLabel('正文宽度百分比', { exact: true })
        await save.waitFor()
        const cdp = zoom && (await page.context().newCDPSession(page))
        const isSave = (req) => req.method() === 'PUT' && new URL(req.url()).pathname === api + '/appearance'
        const sent = []
        let release
        await page.route('**' + api + '/appearance', async (route) => {
          const req = route.request()
          if (isSave(req)) {
            sent.push(req.postDataJSON())
            await release.promise
          }
          await route.fallback()
        })
        try {
          if (cdp) {
            await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 2 })
            await page.waitForFunction(() => window.visualViewport?.scale > 1.95)
          }
          for (const editing of [false, true]) {
            const value = editing ? 76 : 74
            await width.fill(String(value))
            release = Promise.withResolvers()
            const [request] = await Promise.all([page.waitForRequest(isSave), save.press('Enter')])
            try {
              assert.ok(await save.isDisabled())
              if (editing) {
                await width.press('ArrowUp')
                assert.equal(await width.inputValue(), '77')
              }
            } finally {
              release.resolve()
            }
            const response = await request.response()
            assert.equal(response.status(), 200)
            assert.equal((await response.json()).settings.chatWidth, value)
            await save.and(settings.locator(':enabled')).waitFor()
            await settled(page)
            assert.ok(await focused(editing ? width : save))
            assert.equal(await width.inputValue(), String(value + Number(editing)))
            assert.equal(await settings.getByText('已保存', { exact: true }).isVisible(), !editing)
            if (cdp) assert.ok(await page.evaluate(() => window.visualViewport.scale > 1.95))
            if (!editing) {
              await save.blur()
              assert.ok(await settings.evaluate((el) => !el.contains(document.activeElement)))
              await page.keyboard.press('Escape')
              await settled(page)
              assert.ok(await settings.isVisible())
              assert.equal(sent.length, 1)
            }
          }
          await page.keyboard.press('Escape')
          await settings.waitFor({ state: 'detached' })
          await settled(page)
          assert.ok(await focused(launcher))
          assert.deepEqual(
            sent.map(({ settings }) => settings.chatWidth),
            [74, 76],
          )
          assert.equal(sent[1].revision, sent[0].revision + 1)
        } finally {
          if (cdp) {
            await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
            await cdp.detach()
          }
        }
      },
      mobile ? { hasTouch: true, viewport: { width: 390, height: 844 } } : {},
    ),
  )
}
