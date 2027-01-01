import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })

test('W22-157 a device expiry retires late private reads before a new workspace administrator arrives', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, api, controls, reads, writes } = ctx
      page.setDefaultTimeout(6000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      await controls.waitForLiveSelection('east', 'shared')
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await page.locator('.quota-control').waitFor()
      const terminal = button(page, 'SSH 终端')
      await terminal.waitFor()
      assert.equal(await button(page, '用户管理').count(), 0)
      await page.evaluate(() => {
        const fetch = window.fetch.bind(window)
        window.fetch = (path, init) => {
          if (!String(path).endsWith('/targets/east/threads/shared/models')) return fetch(path, init)
          return new Promise((resolve) => {
            window.previousCatalog = {
              signal: init.signal,
              finish: () =>
                resolve(
                  Response.json({
                    available: true,
                    provider: 'fixture',
                    items: [
                      {
                        model: 'old-catalog',
                        displayName: '上一工作区模型',
                        supportedReasoningEfforts: [{ reasoningEffort: 'medium' }],
                      },
                    ],
                  }),
                ),
            }
          })
        }
      })
      const failedRead = api + '/targets/east/threads/shared/permission-profiles'
      controls.expireOnRead = failedRead
      const expired = page.waitForResponse(
        (response) => new URL(response.url()).pathname === failedRead && response.status() === 401,
      )
      const identityReads = () => reads.filter((path) => path === api + '/auth/session').length
      const before = identityReads()
      await page.getByRole('button', { name: /^模型与权限：.+/ }).click()
      await expired
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      assert.ok(identityReads() > before)
      assert.equal(await terminal.count(), 0)
      assert.equal(await page.locator('.quota-control,.thread-entry,.model-permissions-dialog').count(), 0)
      const offset = reads.length
      const writesBefore = writes.length
      controls.secondAccount = true
      await page.getByLabel('用户名', { exact: true }).fill('fixture')
      await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
      await button(page, '登录').click()
      await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
      await button(page, '用户管理').waitFor()
      assert.ok(
        await page.evaluate(async () => {
          const { signal, finish } = window.previousCatalog
          finish()
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
          return signal.aborted
        }),
      )
      assert.equal(await page.getByText(/项目 A 最近消息|上一工作区模型/).count(), 0)
      assert.equal(await page.locator('.quota-control,.thread-entry,.model-permissions-dialog').count(), 0)
      assert.equal(await terminal.count(), 0)
      assert.ok(!reads.slice(offset).some((p) => /\/targets\/(east|west)\//.test(p)))
      assert.deepEqual(writes.slice(writesBefore), [api + '/auth/login'])
      assert.deepEqual([ctx.settingsWrites, ctx.commandWrites, ctx.lifecycleWrites], [[], [], []])
    },
    { terminal: true },
  ))

test('INT-031 missing authentication stays locked through a single online retry until explicit recovery', () =>
  withWorkspaceFixture(async ({ page, origin, writes }) => {
    page.setDefaultTimeout(5000)
    const requests = []
    await page.route('**/api/v2/auth/session', (route) => {
      requests.push(route.request().method())
      return requests.length <= 2 ? route.fulfill({ json: { publicRegistration: true } }) : route.fallback()
    })
    await page.goto(origin + '/?register=1#account=invite&code=' + 'a'.repeat(48))
    const retry = button(page, '重新读取登录状态')
    const notice = page.getByRole('alert')
    await notice.waitFor()
    const online = () => page.evaluate(() => window.dispatchEvent(new Event('online')))
    assert.equal(new URL(page.url()).hash, '')
    assert.equal(await page.locator('form').count(), 0)
    await Promise.all([page.waitForResponse('**/api/v2/auth/session'), online()])
    await notice.waitFor()
    await online()
    await online()
    assert.equal(await notice.innerText(), '暂时无法核验登录')
    assert.equal(await page.locator('form').count(), 0)
    await retry.click()
    await button(page, '登录').waitFor()
    assert.deepEqual(requests, ['GET', 'GET', 'GET'])
    assert.equal(await page.locator('input[type=password]').count(), 1)
    assert.deepEqual(writes, [])
  }))

test('INT-031 a new outage lets a covered workspace recover after the previous online check failed', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      await loginWorkspace(ctx)
      page.setDefaultTimeout(5000)
      let checks = 0
      const path = '**/api/v2/auth/session'
      await page.route(path, (route) =>
        ++checks <= 2 ? route.fulfill({ status: 429, json: {} }) : route.fallback(),
      )
      const event = (type) => page.evaluate((name) => window.dispatchEvent(new Event(name)), type)
      const check = async (status, send) => {
        const [response] = await Promise.all([page.waitForResponse(path), send()])
        assert.equal(response.request().method(), 'GET')
        assert.equal(response.status(), status)
        await page.evaluate(() => new Promise(requestAnimationFrame))
      }
      await check(429, () => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))))
      const covered = page.locator('#app[inert]')
      await covered.waitFor({ state: 'attached' })
      await page.getByRole('heading', { name: '暂时无法核验登录' }).waitFor()
      await check(429, () => event('online'))
      await event('online')
      assert.equal(await covered.count(), 1)
      assert.equal(checks, 2)
      await event('offline')
      await check(200, () => event('online'))
      await covered.waitFor({ state: 'detached' })
      assert.equal(checks, 3)
    },
    // The initial targets.changed would schedule a directory refresh with its
    // own degraded-session check, independent of the online retry under test.
    { holdVersions: () => true },
  ))

test('INT-031: a covered workspace waits for a manual read after one online retry', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    await page.clock.install()
    await loginWorkspace(ctx)
    const path = '**/auth/session'
    let reads = 0
    let posts = 0
    page.on('request', (r) => {
      if (r.method() === 'POST') posts++
    })
    await page.route(path, (route) => {
      if (++reads > 2) return route.fallback()
      return route.fulfill({ json: {} })
    })
    const covered = page.getByRole('button', { name: '重新连接', exact: true })
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await covered.waitFor({ timeout: 4000 })
    await Promise.all([
      page.waitForResponse(path),
      page.evaluate(() => window.dispatchEvent(new Event('online'))),
    ])
    // Exercise two workspace poll cycles as well as repeat foreground events.
    await page.clock.runFor(10500)
    await page.evaluate(() => {
      window.dispatchEvent(new Event('online'))
      document.dispatchEvent(new Event('visibilitychange'))
      window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
    })
    await page.clock.runFor(10500)
    assert.equal(reads, 2)
    assert.equal(await page.locator('.workspace').isVisible(), false)
    assert.equal(await page.locator('#app').evaluate((el) => el.inert), true)
    await covered.click()
    await page.locator('.workspace').waitFor({ timeout: 4000 })
    assert.equal(reads, 3)
    assert.equal(posts, 0)
  }))
