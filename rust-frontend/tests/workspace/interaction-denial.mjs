import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const catalog = (url) => /\/targets(?:\/west\/(?:active-threads|threads|pending))?$/.test(url.pathname)
const detail = '**/targets/west/threads/shared/interactions'
const tick = (page) =>
  page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))

for (const mobile of [false, true]) {
  for (const status of [403, 404]) {
    test(`W18-712 denies the selected chat before a new catalog arrives · ${status} · ${mobile ? 'phone' : 'desktop'}`, () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, controls, versions, sessionRow } = ctx
          page.setDefaultTimeout(7500)
          await loginWorkspace(ctx)
          const row = sessionRow('项目 B')
          await row.locator('.thread-row').click()
          const card = page.locator('.reader-inline-interaction .request-card')
          await card.waitFor()
          const text = page.locator('.chat').getByText('项目 B 最近消息', { exact: true })
          await text.waitFor()
          await controls.waitForLiveSelection('west', 'shared')
          const input = page.getByLabel('会话消息输入', { exact: true })
          await input.fill('未发送的合成草稿')
          const follow = Promise.withResolvers()
          let denied = false
          await page.route(catalog, async (route) => {
            if (denied && route.request().method() === 'GET') await follow.promise
            return route.fallback()
          })
          await page.route(detail, async (route) => {
            denied = true
            return route.fulfill({ status, json: { code: 'HTTP_' + status, detail: 'fixture' } })
          })
          try {
            const refused = page.waitForResponse(
              (r) => r.url().endsWith('/west/threads/shared/interactions') && r.status() === status,
            )
            versions.west.revision++
            ctx.publish()
            await refused
            const warning = page.getByText('会话授权已变化，正在重新核对目录。', { exact: true })
            await warning.waitFor({ state: 'attached' })
            await tick(page)
            assert.equal(await card.count(), 0)
            assert.equal(await row.count(), 0)
            assert.equal(await text.count(), 0, 'a denied transcript must be removed immediately')
            assert.equal(await input.count(), 0)
            assert.equal(await page.locator('button.send:enabled').count(), 0)
            assert.equal(await warning.isVisible(), true)
            assert.equal(await warning.evaluate((el) => !!el.closest('[inert]')), false)
            assert.equal(await page.evaluate(() => !!history.state?.codexRcOpenSession), false)
            assert.equal(controls.liveSelection?.scope ?? null, null)
            assert.deepEqual(
              [ctx.windowWrites, ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites],
              [[], [], [], []],
            )
          } finally {
            follow.resolve()
          }
        },
        {
          personal: { revision: 1, settings: { autoInteractionPopup: false } },
          ...(mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {}),
        },
      ))
  }
}

test('W18-652 a denial from the dock cannot reset the same thread ID on a different target', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls, sessionRow, versions } = ctx
    page.setDefaultTimeout(7500)
    await loginWorkspace(ctx)
    const dock = page.locator('.interaction-dock')
    await dock.waitFor()
    await sessionRow('项目 A').locator('.thread-row').click()
    const input = page.getByLabel('会话消息输入', { exact: true })
    await input.fill('保留甲的草稿')
    await controls.waitForLiveSelection('east', 'shared')
    await page.route(detail, (route) => route.fulfill({ status: 403, json: { detail: 'fixture' } }))
    const reply = page.waitForResponse(
      (r) => r.url().endsWith('/west/threads/shared/interactions') && r.status() === 403,
    )
    versions.west.revision++
    ctx.publish()
    await reply
    await dock.waitFor({ state: 'detached' })
    await tick(page)
    assert.equal(await input.inputValue(), '保留甲的草稿')
    assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession?.target), 'east')
    assert.equal(controls.liveSelection?.scope?.target, 'east')
    assert.equal(await page.locator('.chat').getByText('项目 A 最近消息', { exact: true }).isVisible(), true)
    assert.deepEqual([ctx.windowWrites, ctx.commandWrites, ctx.interactionWrites], [[], [], []])
  }))

for (const status of [403, 404]) {
  test(`W18-712 a pre-denial directory cannot reinstate the row before reauthorization · ${status}`, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, versions, sessionRow } = ctx
        page.setDefaultTimeout(9000)
        await loginWorkspace(ctx)
        const row = sessionRow('项目 B')
        await row.locator('.thread-row').click()
        const card = page.locator('.reader-inline-interaction .request-card')
        await card.waitFor()
        await controls.waitForLiveSelection('west', 'shared')
        const input = page.getByLabel('会话消息输入', { exact: true })
        await input.fill('此草稿必须随撤权清理')
        const stale = Promise.withResolvers()
        const fresh = Promise.withResolvers()
        let phase = 'setup'
        const directory = (url) => url.pathname === '/api/v2/targets'
        const historyPage = (url) => url.pathname.endsWith('/west/threads')
        await page.route(catalog, async (route) => {
          const url = new URL(route.request().url())
          if (phase === 'denied') await fresh.promise
          else if (phase === 'refresh' && directory(url)) phase = 'history'
          else if (phase === 'history' && historyPage(url)) await stale.promise
          return route.fallback()
        })
        try {
          // Let any earlier refresh finish. Only hold west history after
          // the new directory read, or we could block east's replacement.
          const oldRead = page.waitForRequest(
            (request) => phase === 'history' && historyPage(new URL(request.url())),
          )
          phase = 'refresh'
          versions.east.epoch = 'east-two'
          ctx.publish()
          const key = JSON.stringify(['east', versions.east.epoch, 'shared'])
          const peer = sessionRow('项目 A').and(page.locator(`[data-session-key='${key}']`))
          await Promise.all([oldRead, peer.waitFor()])
          await page.route(detail, (route) => {
            phase = 'denied'
            return route.fulfill({ status, json: { detail: 'denied' } })
          })
          const reread = page.waitForRequest(
            (request) => phase === 'denied' && directory(new URL(request.url())),
          )
          versions.west.revision++
          ctx.publish()
          const warning = page.getByText('会话授权已变化，正在重新核对目录。', { exact: true })
          await warning.waitFor()
          assert.equal(await row.count(), 0)
          stale.resolve()
          // A replacement refresh starts only after the old one has retired.
          // Its responses stay blocked while we inspect the old result.
          await reread
          await tick(page)
          assert.equal(await row.count(), 0)
          assert.equal(await card.count(), 0)
          assert.equal(await warning.isVisible(), true)
          assert.equal(await sessionRow('项目 A').count(), 1)
          assert.equal(await peer.count(), 1)
          await page.unroute(detail)
          fresh.resolve()
          await row.waitFor()
          await warning.waitFor({ state: 'detached' })
          assert.equal(await page.evaluate(() => !!history.state?.codexRcOpenSession), false)
          await row.locator('.thread-row').click()
          await card.waitFor()
          assert.equal(await input.inputValue(), '')
          assert.deepEqual([ctx.commandWrites, ctx.interactionWrites], [[], []])
        } finally {
          stale.resolve()
          fresh.resolve()
        }
      },
      { personal: { revision: 1, settings: { autoInteractionPopup: false } } },
    ))
}

for (const status of [403, 404]) {
  for (const dock of [false, true]) {
    test(`INT-081 W18-712 H091 answer preflight withdraws ${dock ? 'dock' : 'inline'} on ${status}`, () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, controls, sessionRow } = ctx
          page.setDefaultTimeout(7500)
          controls.questionMode = true
          if (dock) ctx.updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          const row = sessionRow('项目 B')
          await row.locator('.thread-row').click()
          const input = page.getByLabel('会话消息输入', { exact: true })
          await input.fill('未提交的合成草稿')
          await controls.waitForLiveSelection('west', 'shared')
          if (dock) ctx.updateAttention(true)
          const panel = page.locator(dock ? '.interaction-window-stack' : '.reader-inline-interaction')
          const card = panel.locator('.request-card')
          if (dock) await panel.locator('.interaction-banner-main').tap()
          const option = card.getByRole('button', { name: /^继续测试/ })
          await option.waitFor()
          const next = Promise.withResolvers()
          let checks = 0
          await page.route(catalog, async (route) => {
            if (checks) await next.promise
            await route.fallback()
          })
          await page.route(detail, (route) => {
            // Only the first H091 fails. A stale automatic reread would recover the old card.
            if (++checks > 1) return route.fallback()
            return route.fulfill({ status, json: { code: 'HTTP_' + status, detail: 'fixture' } })
          })
          try {
            await option.tap()
            await input.waitFor({ state: 'detached' })
            await tick(page)
            assert.equal(checks, 1)
            assert.equal(await card.count(), 0)
            assert.equal(await row.count(), 0)
            assert.equal(await page.locator('.chat').getByText('项目 B 最近消息', { exact: true }).count(), 0)
            assert.equal(await page.evaluate(() => !!history.state?.codexRcOpenSession), false)
            assert.equal(controls.liveSelection?.scope ?? null, null)
            assert.deepEqual([ctx.commandWrites, ctx.interactionWrites], [[], []])
          } finally {
            next.resolve()
          }
        },
        {
          personal: { revision: 1, settings: { autoInteractionPopup: dock } },
          hasTouch: true,
          viewport: { width: 390, height: 820 },
        },
      ))
  }
}
