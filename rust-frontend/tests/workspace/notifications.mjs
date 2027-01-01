import '../notification-worker.mjs'
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../fixture-browser.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

for (const width of [375, 1280])
  test('MCP consent shows native scopes and waits for an explicit answer ' + width, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, b, controls, windowWrites } = ctx
        const consent = {
          key: 'mcp-confirm',
          method: 'mcpServer/elicitation/request',
          approvalKind: 'mcpTool',
          title: 'MCP 工具审批 · fixture.run_demo',
          reason: 'Allow tool?\n{"project":"sample"}',
          submitted: false,
          options: ['accept', 'acceptForSession', 'acceptAlways', 'cancel'],
        }
        controls.windowFixtures = { west: [consent], east: [] }
        b.pendingKeys = [consent.key]
        b.pendingCount = 1
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').locator('.thread-row').click()
        await page.locator('.composer textarea').waitFor({ timeout: 5000 })
        await page.locator('.interaction-banner-main').first().click({ timeout: 4000 })
        const card = page.locator('.request-card').filter({ hasText: 'fixture.run_demo' }).first()
        await card.waitFor({ timeout: 5000 })
        await card
          .getByText(/sample/)
          .first()
          .waitFor({ timeout: 3000 })
        assert.equal(await card.locator('button.option:enabled').count(), 4)
        assert.equal(windowWrites.length, 0)
        // The card dismisses before submission finishes. Also wait for its exact receipt.
        const [receipt] = await Promise.all([
          page.waitForResponse('**/targets/west/threads/shared/interactions/mcp-confirm/responses'),
          card.getByRole('button', { name: '本会话内允许', exact: true }).click(),
        ])
        assert.equal(receipt.ok(), true)
        assert.equal((await receipt.json()).state, 'confirmed')
        await page.waitForFunction(
          () => !document.querySelector('.request-card button.option:enabled'),
          null,
          { timeout: 5000 },
        )
        assert.deepEqual(
          windowWrites.map((w) => [w.target, w.key, w.body.choice]),
          [['west', consent.key, 'acceptForSession']],
        )
      },
      { viewport: { width, height: 740 } },
    )
  })

for (const width of [375, 1280])
  test('notifications: opt-in, fallback, disable and shared event types ' + width, async () => {
    const personal = { revision: 0, settings: null }
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(6500)
        ctx.updateAttention(false, undefined, false)
        const state = { enabled: false, bark: false, publicKey: 'BAAA' }
        const changes = []
        await page.addInitScript(() => {
          Object.defineProperty(window, 'PushManager', { value: class {} })
          Object.defineProperty(window, 'Notification', {
            value: { permission: 'default', requestPermission: async () => 'granted' },
          })
          Object.defineProperty(navigator, 'serviceWorker', {
            value: {
              register: async () => {},
              controller: {
                postMessage: (message) => {
                  if (message === 'rc-clear') window.clearCount = (window.clearCount || 0) + 1
                },
              },
              getRegistration: async () => ({
                active: true,
                pushManager: {
                  getSubscription: async () => null,
                  subscribe: async () => ({
                    endpoint: 'https://web.push.apple.com/fixture',
                    toJSON: () => ({ keys: { auth: 'fixture', p256dh: 'fixture' } }),
                  }),
                },
              }),
            },
          })
        })
        await page.route('**/api/v2/notifications**', async (route) => {
          const req = route.request()
          if (req.method() === 'PUT') {
            const body = req.postDataJSON()
            changes.push(body)
            if ('subscription' in body) state.enabled = !!body.subscription
            if ('barkKey' in body) state.bark = !!body.barkKey
          }
          await route.fulfill({ json: req.method() === 'POST' ? { channel: 'web' } : state })
        })
        await loginWorkspace(ctx)
        await page.waitForFunction(() => window.clearCount > 0)
        await page.evaluate(() => {
          const count = window.clearCount
          for (const state of ['hidden', 'visible']) {
            Object.defineProperty(document, 'visibilityState', { configurable: true, value: state })
            document.dispatchEvent(new Event('visibilitychange'))
            if (window.clearCount !== count + Number(state === 'visible')) throw Error(state)
          }
          delete document.visibilityState
        })
        if (width < 760) await page.getByRole('button', { name: '展开导航侧栏' }).click()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '通知', exact: true }).click()
        const button = (name) => dialog.getByRole('button', { name, exact: true })
        await button('开启推送').waitFor()
        assert.equal(changes.length, 0)
        await button('开启推送').click()
        await button('发送测试通知').click()
        await dialog.getByText(/系统推送服务已接收/).waitFor()
        await dialog.getByLabel('Bark 设备密钥').fill('fixture-only')
        await button('启用 Bark').click()
        await button('移除 Bark').click()
        await button('关闭推送').click()
        await button('开启推送').waitFor()
        assert.equal(changes.length, 4)
        assert.deepEqual(changes.slice(1), [
          { barkKey: 'fixture-only' },
          { barkKey: null },
          { subscription: null },
        ])
        await dialog.getByLabel('任务完成').uncheck()
        await button('保存设置').click()
        await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
        await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
        await dialog.waitFor({ state: 'detached' })
        assert.deepEqual(personal.settings.notifications, ['approval', 'question', 'failure'])
      },
      { personal, viewport: { width, height: 740 }, hasTouch: width < 760 },
    )
  })

test('notifications: click resolves an authorized session link and removes the ticket', async () => {
  await withWorkspaceFixture(async (ctx) => {
    ctx.updateAttention(false, undefined, false)
    const { page, origin } = ctx
    page.setDefaultTimeout(7000)
    await loginWorkspace(ctx)
    const token = 'a'.repeat(32)
    await page.route('**/api/v2/notifications/open/' + token, (route) =>
      route.fulfill({ json: { target: 'east', thread: 'auxiliary-id' } }),
    )
    await page.goto(origin + '/?notification-test#notice=' + token)
    await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
    assert.equal(new URL(page.url()).hash, '')
  })
})

// Playwright exposes the running Service Worker only in Chromium.
for (const path of ['/central/', '/central/login'])
  test(
    'notifications: reuse the workspace opened from ' + path,
    { skip: engine !== 'chromium' },
    async () => {
      await withWorkspaceFixture(
        async (ctx) => {
          const { page, origin } = ctx
          page.setDefaultTimeout(7000)
          ctx.updateAttention(false, undefined, false)
          await loginWorkspace({ ...ctx, origin: origin + path })
          await page.waitForFunction(() => !!navigator.serviceWorker.controller)
          assert.equal(new URL(page.url()).pathname, '/')
          const worker = page
            .context()
            .serviceWorkers()
            .find((w) => new URL(w.url()).pathname === '/sw.js')
          const ticket = 'c'.repeat(32)
          await page.route('**/api/v2/notifications/open/' + ticket, (route) =>
            route.fulfill({ json: { target: 'east', thread: 'auxiliary-id' } }),
          )
          const workspace = await page.locator('.workspace').elementHandle()
          await worker.evaluate(async (ticket) => {
            // Synthetic clicks lack user activation. Keep real window enumeration and messaging.
            WindowClient.prototype.focus = async function () {
              return this
            }
            self.clients.openWindow = async () => {
              throw new Error('Expected to reuse the existing workspace')
            }
            await openNotice(ticket)
          }, ticket)
          await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
          assert.ok(await workspace.evaluate((el) => el.isConnected))
          assert.equal(page.context().pages().length, 1)
        },
        { serviceWorkers: true },
      )
    },
  )

test('notifications: reuse the running workspace and preserve the active draft', async () => {
  await withWorkspaceFixture(async (ctx) => {
    ctx.updateAttention(false, undefined, false)
    const { page } = ctx
    page.setDefaultTimeout(7000)
    await loginWorkspace(ctx)
    const token = 'b'.repeat(32)
    const path = '/api/v2/notifications/open/' + token
    await page.route('**' + path, (route) =>
      route.fulfill({ json: { target: 'east', thread: 'auxiliary-id' } }),
    )
    const notify = async () => {
      const response = page.waitForResponse((r) => r.url().endsWith(path))
      await page.evaluate(
        (ticket) =>
          navigator.serviceWorker.dispatchEvent(
            new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
          ),
        token,
      )
      await response
    }
    const workspace = await page.locator('.workspace').elementHandle()
    await notify()
    await page.locator('.chat-header').filter({ hasText: '辅助项目' }).waitFor()
    const input = page.locator('main.chat textarea:visible').first()
    await input.fill('draft preserved')
    await notify()
    await page.waitForTimeout(150)
    assert.equal(await input.inputValue(), 'draft preserved')
    assert.ok(await workspace.evaluate((el) => el.isConnected))
    assert.equal(page.context().pages().length, 1)
  })
})
