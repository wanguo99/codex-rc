import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const management = '**/assets/ManagementPanel-*.js'
const directoryRoute = /\/api\/v2\/admin\/(?:users|open-invitations|account-tickets)(?:[/?].*)?$/
const button = (page, name) => page.getByRole('button', { name, exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })

test('management views load on demand, cancel pending opens and reuse code without reusing authorization', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, api, controls } = ctx
      page.setDefaultTimeout(8000)
      const gate = Promise.withResolvers()
      const assets = []
      const entryRequests = []
      let changingPassword = false
      let users = 0
      await page.route(directoryRoute, (route) => {
        const directory = new URL(route.request().url()).pathname === api + '/admin/users'
        if (directory) {
          users++
          if (controls.expireOnRead) return route.fallback()
        }
        const items = directory
          ? [{ id: 'fixture-user', username: 'fixture', platformRole: 'admin', enabled: true, createdAt: 1 }]
          : []
        return route.fulfill({ json: { items } })
      })
      page.on('request', (request) => {
        const asset = new URL(request.url()).pathname
        if (request.method() === 'POST' && asset === api + '/auth/password') changingPassword = true
        const entry = /^\/assets\/(index|workspaceShared)-.*\.js$/.exec(asset)
        if (entry) entryRequests.push([entry[1], changingPassword])
        if (/\/assets\/(ManagementPanel|WorkspaceTabs|WorkspacePanel)-.*\.(js|css)$/.test(asset))
          assets.push(asset)
      })
      await page.route(management, async (route) => {
        await gate.promise
        await route.continue()
      })
      try {
        await loginWorkspace(ctx)
        assert.deepEqual(assets, [])
        // The old WebKit preload path went through startApp and requested
        // the HTML entry a second time when loading the private workspace.
        const initial = [
          ['index', false],
          ['workspaceShared', true],
        ]
        assert.deepEqual(entryRequests, initial)
        assert.equal(users, 0)
        const open = () => button(page, '用户管理').click()
        await Promise.all([page.waitForRequest(management), open()])
        await dialog(page, '正在打开管理面板').locator('button:focus').waitFor()
        await page.keyboard.press('Escape')
        await dialog(page, '正在打开管理面板').waitFor({ state: 'detached' })
        await button(page, '用户管理').and(page.locator(':focus')).waitFor()
        const loaded = page.waitForResponse(management)
        gate.resolve()
        await (await loaded).finished()
        await page.evaluate(() => new Promise(requestAnimationFrame))
        assert.equal(users, 0)
        const panel = dialog(page, '用户管理')
        assert.equal(await panel.count(), 0)
        await open()
        await panel.getByLabel('fixture 的权限', { exact: true }).waitFor()
        assert.equal(users, 1)
        assert.equal(
          assets.filter((asset) => asset.endsWith('.js') && asset.includes('/ManagementPanel-')).length,
          1,
        )
        const fetched = [...assets]
        await button(panel, '关闭管理面板').click()
        await panel.waitFor({ state: 'detached' })
        await button(page, '用户管理').and(page.locator(':focus')).waitFor()
        await button(page, '连接管理').click()
        const targets = dialog(page, '连接管理')
        await targets.locator('[data-environment-id="east"]').waitFor()
        await button(targets, '关闭管理面板').click()
        controls.expireOnRead = api + '/admin/users'
        await open()
        await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
        assert.equal(await panel.count(), 0)
        assert.equal(users, 2)
        assert.deepEqual(assets, fetched)
        assert.deepEqual(entryRequests, initial)
        assert.deepEqual(ctx.commandWrites, [])
        assert.deepEqual(ctx.environmentWrites, [])
      } finally {
        gate.resolve()
      }
    },
    { updates: [] },
  ))

test('a phone recovers navigation when the management module fails without starting a connection', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(8000)
      await page.route(management, (route) => route.abort())
      await loginWorkspace(ctx)
      const rail = button(page, '展开导航侧栏')
      await rail.click()
      await button(page, '连接管理').click()
      await page.getByText('管理面板加载失败，请刷新页面后重试。', { exact: true }).waitFor()
      assert.equal(await dialog(page, '连接管理').count(), 0)
      assert.equal(await dialog(page, '正在打开管理面板').count(), 0)
      assert.equal(await rail.evaluate((element) => document.activeElement === element), true)
      await rail.click()
      await button(page, '连接管理').waitFor()
      assert.deepEqual(ctx.environmentWrites, [])
      assert.deepEqual(ctx.enrollmentAttempts, [])
    },
    { viewport: { width: 390, height: 820 }, hasTouch: true },
  ))

test('an owner change during the first import never opens an old administration request', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls } = ctx
      page.setDefaultTimeout(8000)
      const gate = Promise.withResolvers()
      const users = []
      await page.route(management, async (route) => {
        await gate.promise
        await route.continue()
      })
      await page.route(directoryRoute, (route) => {
        users.push(route.request().method())
        return route.fulfill({ json: { items: [] } })
      })
      try {
        await loginWorkspace(ctx)
        await Promise.all([page.waitForRequest(management), button(page, '用户管理').click()])
        await dialog(page, '正在打开管理面板').waitFor()
        controls.secondAccount = true
        await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
        await page.getByText('登录已变更', { exact: true }).waitFor()
        const loaded = page.waitForResponse(management)
        gate.resolve()
        await (await loaded).finished()
        await page.evaluate(() => new Promise(requestAnimationFrame))
        assert.equal(await page.locator('.workspace').count(), 0)
        assert.equal(await dialog(page, '用户管理').count(), 0)
        assert.equal(await dialog(page, '正在打开管理面板').count(), 0)
        assert.deepEqual(users, [])
        assert.deepEqual(ctx.commandWrites, [])
        assert.deepEqual(ctx.environmentWrites, [])
      } finally {
        gate.resolve()
      }
    },
    { updates: [] },
  ))
