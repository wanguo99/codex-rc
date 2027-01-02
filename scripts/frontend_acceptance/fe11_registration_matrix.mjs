// All anonymous capabilities vary independently in the response schema. All writes hit only a rejecting route.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createFixtureAssetServer } from '../../frontend/tests/workspace/fixture-assets.mjs'
import { launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
import { fixtureDeployment } from '../../frontend/tests/fixture-deployment.mjs'

const titles = {
  login: '登录工作台',
  register: '注册普通账号',
  recover: '找回密码',
  admin: '管理员恢复码',
  invite: '接受注册邀请',
}
const button = (page, name) => page.getByRole('button', { name, exact: true })
const field = (page, name) => page.getByLabel(name, { exact: true })
const heading = (page, name) => page.getByRole('heading', { name, exact: true })
const user = 'fixture-user'
const first = 'synthetic-old-field'
const replacement = 'synthetic-new-field'
const token = 'q'.repeat(40)
const expectedPath = {
  register: 'register',
  recover: 'recover',
  admin: 'account-tickets/consume',
  invite: 'account-tickets/consume',
}

async function inspect(browser, origin, bits) {
  const accountTickets = !!(bits & 4),
    accountRecovery = !!(bits & 2),
    publicRegistration = !!(bits & 1)
  const policy = { accountTickets, accountRecovery, publicRegistration }
  const record = { flags: [accountTickets, accountRecovery, publicRegistration].map(Number).join('') }
  const problems = []
  const writes = []
  const errors = []
  const context = await browser.newContext({ serviceWorkers: 'block' })
  context.setDefaultTimeout(5000)
  try {
    await context.routeWebSocket('**/*', (socket) => socket.close())
    await context.route('**/*', async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin !== origin) return route.abort()
      if (request.method() !== 'GET') {
        const data = request.postDataJSON()
        writes.push({
          method: request.method(),
          path: url.pathname,
          fields: Object.keys(data).sort(),
          sameUser: data.username === user,
          oldPassword: data.password === first,
          newPassword: data.password === replacement,
          token: data.code === token,
          purpose: data.purpose,
        })
        return route.fulfill({ status: 422, json: { detail: '合成拒绝' } })
      }
      if (url.pathname === '/api/v2/auth/session')
        return route.fulfill({
          json: { authenticated: false, loginVersion: 'fixture', sharedLogin: true, ...policy },
        })
      if (url.pathname === '/api/v2/deployment') return route.fulfill({ json: fixtureDeployment() })
      if (url.pathname.startsWith('/api/')) return route.fulfill({ json: { items: [], revision: 0 } })
      return route.continue()
    })
    const page = await context.newPage()
    page.on('pageerror', (error) => errors.push(error.name))
    const register = page.getByRole('link', { name: '注册账号', exact: true })
    const recovery = button(page, '忘记密码')
    const admin = button(page, '使用管理员恢复码')
    const back = button(page, '返回登录')
    const login = button(page, '登录')
    async function open(suffix = '') {
      const before = writes.length
      await page.goto(origin + '/' + suffix)
      await page.getByRole('heading', { level: 1 }).waitFor()
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
      )
      assert.equal(writes.length, before, 'No automatic account writes')
    }
    async function loginFields() {
      await heading(page, titles.login).waitFor()
      await field(page, '用户名').fill(user)
      await field(page, '密码').fill(first)
      await button(page, '显示密码').click()
      assert.equal(await field(page, '密码').getAttribute('type'), 'text')
    }
    async function form(flow, label, { name = user, submit = true } = {}) {
      const started = writes.length
      await heading(page, titles[flow]).waitFor()
      const primary = button(page, flow === 'register' ? '创建账号' : '设置密码')
      const visible = await primary.isVisible()
      record[label] = { flow, visible, login: await login.isVisible(), back: await back.isVisible() }
      if (!visible || record[label].login || !record[label].back) {
        problems.push(label + ' heading disagrees with form')
        // Exercise the visible fallback only against the intercepted endpoint. Never retain input contents.
        if (!submit || !record[label].login) return
        const old = field(page, '密码')
        record[label].retained = (await old.inputValue()) === first
        record[label].revealed = (await old.getAttribute('type')) === 'text'
        if (record[label].retained) {
          await login.click()
          await page.getByRole('alert').waitFor()
          assert.equal(writes.length, started + 1)
          record[label].endpoint = writes.at(-1).path
          record[label].sentPriorValue = writes.at(-1).oldPassword
        }
        return
      }
      assert.equal(await field(page, '用户名').inputValue(), name)
      assert.equal(await field(page, '用户名').isEditable(), flow !== 'invite')
      assert.equal(await field(page, '新密码').inputValue(), '')
      assert.equal(await field(page, '确认新密码').inputValue(), '')
      assert.equal(await field(page, '密码').count(), 0)
      assert.equal(await admin.count(), Number(flow === 'recover' && accountTickets))
      assert.equal(await field(page, '恢复方式').count(), Number(flow === 'recover'))
      if (flow === 'recover') assert.equal(await field(page, '恢复方式').inputValue(), 'code')
      const codeName = { admin: '管理员恢复码', invite: '一次性凭据', recover: '恢复码' }[flow]
      if (codeName) {
        const code = field(page, codeName)
        assert.equal((await code.inputValue()) === (flow === 'invite' ? token : ''), true)
        if (flow !== 'invite') await code.fill(token)
      }
      if (submit) {
        await field(page, '新密码').fill(replacement)
        await field(page, '确认新密码').fill(replacement + '-different')
        await primary.click()
        await page.getByRole('alert').filter({ hasText: '两次新密码输入不一致' }).waitFor()
        assert.equal(writes.length, started)
        await field(page, '确认新密码').fill(replacement)
        await primary.click()
        await page.getByRole('alert').filter({ hasText: '合成拒绝' }).waitFor()
        assert.equal(writes.length, started + 1)
        const event = writes.at(-1)
        record[label].endpoint = event.path
        assert.deepEqual(event, {
          method: 'POST',
          path: '/api/v2/auth/' + expectedPath[flow],
          fields: [
            'username',
            'password',
            ...(codeName ? ['code'] : []),
            ...(['admin', 'invite'].includes(flow) ? ['purpose'] : []),
          ].sort(),
          sameUser: true,
          oldPassword: false,
          newPassword: true,
          token: !!codeName,
          purpose: { admin: 'recovery', invite: 'invite' }[flow],
        })
        assert.equal(await field(page, '新密码').inputValue(), '')
        assert.equal(await field(page, '确认新密码').inputValue(), '')
      }
      await back.click()
      await heading(page, titles.login).waitFor()
      assert.equal(await field(page, '密码').inputValue(), '')
      assert.equal(await field(page, '密码').getAttribute('type'), 'password')
      assert.equal(writes.length, started + Number(submit))
    }
    await open()
    const showRegister = await register.isVisible(),
      showRecovery = await recovery.isVisible()
    record.entries = { register: showRegister, recover: showRecovery }
    // Keep the current links. F03-037 describes the registration flag, while W03-001
    // names both capabilities. This tests the already-visible link in that mixed case.
    assert.equal(showRegister, publicRegistration)
    assert.equal(showRecovery, accountRecovery || accountTickets)
    if (showRegister) {
      assert.equal(await register.getAttribute('href'), '/?register=1')
      await loginFields()
      await register.click()
      await form('register', 'registration')
    }
    if (showRecovery) {
      await open()
      await loginFields()
      await recovery.click()
      await form(accountRecovery ? 'recover' : 'admin', 'recovery')
    }
    if (accountRecovery && accountTickets) {
      await open()
      await recovery.click()
      await field(page, '用户名').fill(' ' + user + ' ')
      await field(page, '恢复码').fill(token)
      await field(page, '新密码').fill(replacement)
      await admin.click()
      await form('admin', 'transfer')
    }
    await open('?keep=1&register=1')
    const query = new URL(page.url()).searchParams
    assert.equal(query.get('keep'), '1')
    assert.equal(query.has('register'), !showRegister)
    if (showRegister) await form('register', 'direct', { name: '', submit: false })
    else await heading(page, titles.login).waitFor()
    await open('?keep=1&register=1#account=invite&username=' + user + '&code=' + token)
    const invitation = new URL(page.url())
    assert.equal(invitation.hash, '')
    assert.equal(invitation.searchParams.get('register'), '1')
    if (accountTickets) await form('invite', 'invitation')
    else await heading(page, titles.login).waitFor()
    assert.deepEqual(errors, [])
    return { record, problems }
  } finally {
    await context.close()
  }
}

test('F02-003 and W02-019 anonymous policy controls, form contents, login-field reset and intercepted writes', async (t) => {
  const server = await createFixtureAssetServer(
    fileURLToPath(new URL('../../frontend/dist/', import.meta.url)),
  )
  t.after(() => server.close())
  const browser = await launchFixtureBrowser()
  const issues = []
  try {
    for (let bits = 0; bits < 8; bits++) {
      const { record, problems } = await inspect(browser, server.origin, bits)
      t.diagnostic(JSON.stringify(record))
      for (const problem of problems) issues.push(record.flags + ' ' + problem)
    }
  } finally {
    await browser.close()
  }
  assert.deepEqual(issues, [])
})
