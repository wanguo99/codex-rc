// Independent F rows. A synthetic API supplies policy and identity data to the frozen build.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createFixtureAssetServer } from '../../frontend/tests/workspace/fixture-assets.mjs'
import { launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
import { fixtureDeployment } from '../../frontend/tests/fixture-deployment.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const heading = (page, name) => page.getByRole('heading', { name, exact: true })
const field = (page, name) => page.getByLabel(name, { exact: true })
const api = '/api/v2/'

function feature(name, run) {
  test(name, async (t) => {
    const server = await createFixtureAssetServer(
      fileURLToPath(new URL('../../frontend/dist/', import.meta.url)),
    )
    t.after(() => server.close())
    const browser = await launchFixtureBrowser()
    try {
      const context = await browser.newContext({ serviceWorkers: 'block' })
      context.setDefaultTimeout(6000)
      const session = { authenticated: false, loginVersion: 'fixture-version' }
      const changes = []
      const errors = []
      context.on('page', (page) => page.on('pageerror', (error) => errors.push(error.message)))
      await context.routeWebSocket('**/events', (ws) =>
        ws.send(JSON.stringify({ schemaVersion: 2, type: 'targets.changed', targets: {} })),
      )
      await context.route('**/api/**', (route) => {
        const request = route.request()
        const path = new URL(request.url()).pathname.slice(api.length)
        if (request.method() !== 'GET') {
          changes.push(path)
          return route.fulfill({ status: 422, json: { detail: '合成响应' } })
        }
        if (path === 'deployment') return route.fulfill({ json: fixtureDeployment() })
        if (path === 'auth/session' && new URL(request.url()).searchParams.has('capabilities'))
          return route.fulfill({ json: { authenticated: false, sharedLogin: true } })
        if (path === 'auth/session') return route.fulfill({ json: session })
        if (path === 'appearance') return route.fulfill({ json: { settings: null, revision: 0 } })
        return route.fulfill({ json: { items: [], revision: 0 } })
      })
      const page = await context.newPage()
      await run({ session, page, context, origin: server.origin })
      assert.deepEqual(changes, [])
      assert.deepEqual(errors, [])
    } finally {
      await browser.close()
    }
  })
}

feature('F02-002 two first pages share the initial login version', async ({ page, context, origin }) => {
  const peer = await context.newPage()
  const gate = Promise.withResolvers()
  const sessions = []
  const logins = []
  let version = ''
  await context.route('**/api/v2/auth/session', async (route) => {
    sessions.push(version)
    if (!version) await gate.promise
    version ||= 'fixture-ready'
    await route.fulfill({ json: { authenticated: false, loginVersion: version } })
  })
  await context.route('**/api/v2/auth/login', async (route) => {
    logins.push(route.request().headers()['x-rc-login'])
    await route.fulfill({ status: 422, json: { detail: '合成登录检查' } })
  })
  try {
    const read = page.waitForRequest('**/api/v2/auth/session')
    await page.goto(origin)
    await read
    await peer.goto(origin)
    await peer.waitForFunction(async () => {
      const { held, pending } = await navigator.locks.query()
      return held.length > 0 && pending.some((p) => held.some((h) => p.name === h.name))
    })
    assert.deepEqual(sessions, [''])
  } finally {
    gate.resolve()
  }
  await Promise.all(
    [page, peer].map(async (p) => {
      await heading(p, '登录工作台').waitFor()
      await field(p, '用户名').fill('fixture-user')
      await field(p, '密码').fill('synthetic-value')
      await button(p, '登录').click()
      await p.getByRole('alert').filter({ hasText: '合成登录检查' }).waitFor()
    }),
  )
  assert.deepEqual(sessions, ['', 'fixture-ready'])
  assert.deepEqual(logins, ['fixture-ready', 'fixture-ready'])
})

feature('F02-003 anonymous capabilities control offered actions', async ({ page, origin, session }) => {
  const register = page.getByRole('link', { name: '注册账号', exact: true })
  const recovery = button(page, '忘记密码')
  session.rememberDays = 0
  await page.goto(origin)
  await heading(page, '登录工作台').waitFor()
  assert.equal(await register.count(), 0)
  assert.equal(await recovery.count(), 0)
  assert.equal(await page.getByRole('checkbox').count(), 0)

  Object.assign(session, { rememberDays: 7, accountTickets: true })
  await page.reload()
  await heading(page, '登录工作台').waitFor()
  assert.equal(await register.count(), 0)
  assert.equal(await page.getByRole('checkbox', { name: /保持登录 7 天/ }).isVisible(), true)
  await recovery.click()
  assert.equal(await heading(page, '管理员恢复码').isVisible(), true)
  assert.equal(await field(page, '管理员恢复码').isVisible(), true)

  Object.assign(session, { accountRecovery: true, publicRegistration: true })
  await page.goto(origin)
  await heading(page, '登录工作台').waitFor()
  assert.equal(await register.getAttribute('href'), '/?register=1')
  await recovery.click()
  assert.equal(await heading(page, '找回密码').isVisible(), true)
  assert.equal(await field(page, '恢复方式').isVisible(), true)
  assert.equal(await button(page, '使用管理员恢复码').isVisible(), true)
  await button(page, '返回登录').click()
  await register.click()
  assert.equal(await heading(page, '注册普通账号').isVisible(), true)
  assert.equal(await field(page, '用户名').isVisible(), true)
})

function admin(id, initialPasswordPolicy = 'manual') {
  return {
    authenticated: true,
    accountTickets: true,
    initialPasswordPolicy,
    deviceId: id,
    user: { id, username: id, platformRole: 'admin' },
    workspace: { id: id + '-workspace', label: id },
  }
}

feature(
  'F02-032 a restored old page binds a new device only after explicit entry',
  async ({ page, origin, session }) => {
    Object.assign(session, admin('fixture-one'))
    await page.goto(origin)
    await page.locator('.workspace').waitFor()
    assert.equal(await page.evaluate(() => history.state?.rcDevice), 'fixture-one')
    await page.evaluate(() => history.replaceState({ ...history.state, codexRcThemePreference: 'light' }, ''))
    Object.assign(session, admin('fixture-two'))
    for (let reload = 0; reload < 2; reload++) {
      await page.reload()
      await heading(page, '登录已变更').waitFor()
      assert.equal(await page.locator('.workspace').count(), 0)
      assert.deepEqual(
        await page.evaluate(() => [
          history.state?.rcDevice,
          history.state?.codexRcThemePreference ?? null,
          document.documentElement.dataset.theme,
        ]),
        ['fixture-one', null, 'dark'],
      )
    }
    await button(page, '重新进入工作台').click()
    await page.locator('.workspace').waitFor()
    assert.equal(await page.evaluate(() => history.state?.rcDevice), 'fixture-two')
    assert.equal(await page.title(), 'fixture-two · Codex RC')
  },
)

feature(
  'F03-007 administrator creation respects the random-only policy',
  async ({ page, origin, session }) => {
    for (const policy of ['manual', 'random']) {
      Object.assign(session, admin('fixture-admin', policy))
      await page.goto(origin)
      await button(page, '用户管理').click()
      const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
      await panel.getByText('暂无用户。', { exact: true }).waitFor()
      await panel.getByRole('tab', { name: '创建用户', exact: true }).click()
      const mode = panel.getByRole('combobox', { name: '开户方式', exact: true })
      assert.equal(await mode.inputValue(), policy)
      assert.equal(await mode.locator('option[value="manual"]').count(), Number(policy === 'manual'))
      assert.equal(await field(panel, '初始密码').count(), Number(policy === 'manual'))
      assert.equal(await mode.locator('option[value="random"]').count(), 1)
    }
  },
)
