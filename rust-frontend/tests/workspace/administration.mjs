import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const field = (root, name) => root.getByLabel(name, { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
const tab = (panel, name) => panel.getByRole('tab', { name, exact: true })
const user = (username, extra = {}) => ({
  id: username,
  username,
  platformRole: 'user',
  enabled: true,
  mustChangePassword: false,
  departed: false,
  createdAt: 1,
  ...extra,
})
const users = [
  user('fixture', { id: 'fixture-user', platformRole: 'admin' }),
  user('active'),
  user('initial', { mustChangePassword: true }),
  user('disabled', { enabled: false }),
  user('departed', { enabled: false, departed: true }),
]
const routes = ['users', 'account-tickets', 'open-invitations']
const stub = { headers: { 'X-RC-Stub': 'true' } }
const secret = 'synthetic-generated-fixture'

function adminTest(name, run) {
  test(name, () =>
    withWorkspaceFixture(
      async (ctx) => {
        await loginWorkspace(ctx)
        const { page } = ctx
        const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
        const open = () => button(page, '用户管理').click()
        const reads = []
        const handlers = {}
        const writes = []
        for (const path of [...routes, 'users/generated']) {
          await page.route('**/api/v2/admin/' + path, async (route) => {
            const request = route.request()
            if (request.method() === 'GET') {
              reads.push(path)
              const response = await handlers[path]?.()
              return route.fulfill(response ?? { json: { items: path === 'users' ? users : [] } })
            }
            writes.push(path)
            const body = request.postDataJSON()
            const response = await handlers['write:' + path]?.(body)
            return route.fulfill(response ?? { status: 405, json: {} })
          })
        }
        await run({ page, panel, open, handlers, reads, writes })
      },
      { updates: [] },
    ),
  )
}

adminTest(
  'W04-011/012/028/108–112: role controls, reset editing and refusal cleanup',
  async ({ page, panel, open, handlers }) => {
    await open()
    const action = (name) => field(panel, name + ' 的操作')
    const permission = (name) => field(panel, name + ' 的权限')
    const disabled = (name, key) =>
      action(name)
        .locator('option[value="' + key + '"]')
        .isDisabled()
    assert.equal(await permission('fixture').isDisabled(), true)
    assert.equal(await disabled('fixture', 'toggle'), true)
    assert.equal(await disabled('fixture', 'reset'), true)
    assert.equal(await permission('departed').isDisabled(), true)
    assert.equal(await action('departed').isDisabled(), true)
    assert.equal(await permission('initial').isDisabled(), true)
    assert.equal(await disabled('initial', 'recovery'), false)
    assert.equal(await permission('disabled').isDisabled(), true)
    assert.equal(await disabled('disabled', 'toggle'), false)
    assert.equal(await disabled('disabled', 'recovery'), true)
    assert.equal(await disabled('disabled', 'reset'), true)
    await action('initial').selectOption('reset')
    const input = field(panel, '新临时密码')
    await input.fill('synthetic-draft')
    await tab(panel, '用户列表').click()
    assert.ok((await input.inputValue()) === 'synthetic-draft')
    await action('active').selectOption('reset')
    assert.ok(!(await input.inputValue()))
    await input.fill('synthetic-replacement')
    page.once('dialog', (dialog) => dialog.dismiss())
    await button(panel, '重设密码').click()
    assert.ok((await input.inputValue()) === 'synthetic-replacement')
    await page.route('**/api/v2/admin/users/active/temporary-password', (route) =>
      route.fulfill({ json: { accepted: true } }),
    )
    handlers['users'] = () => ({ status: 403, json: { detail: '权限已撤销' } })
    page.once('dialog', (dialog) => dialog.accept())
    await button(panel, '重设密码').click()
    await panel.getByRole('alert').filter({ hasText: '权限已撤销' }).waitFor()
    assert.equal(await panel.getByRole('table').count(), 0)
    assert.equal(await input.count(), 0)
  },
)

adminTest(
  'W04-071/113–115: manual creation locks navigation, captures name once and clears it on success',
  async ({ page, panel, open, handlers, reads, writes }) => {
    const release = Promise.withResolvers()
    const names = []
    handlers['write:users'] = async (body) => {
      names.push(body.username)
      if (names.length === 1) return { status: 422, json: { detail: '用户名不可用' } }
      await release.promise
      return { status: 201, json: user(body.username, { platformRole: body.platformRole }) }
    }
    await open()
    await panel.getByRole('table').waitFor()
    await tab(panel, '创建用户').click()
    const name = field(panel, '用户名')
    const password = field(panel, '初始密码')
    await name.fill('fixture-issued')
    await password.fill('synthetic-manual')
    await name.press('Enter')
    await panel.getByRole('alert').filter({ hasText: '用户名不可用' }).waitFor()
    assert.ok(!(await password.inputValue()))
    assert.equal(await name.inputValue(), 'fixture-issued')
    await password.fill('synthetic-manual')
    const submitted = page.waitForRequest('**/api/v2/admin/users')
    await name.press('Enter')
    await submitted
    await name.fill('edited-during-write')
    await name.press('Escape')
    assert.equal(await panel.isVisible(), true)
    assert.equal(await button(panel, '关闭管理面板').isDisabled(), true)
    assert.equal(await tab(panel, '用户列表').isDisabled(), true)
    assert.equal(await name.inputValue(), 'edited-during-write')
    await name.evaluate((node) => node.form.requestSubmit())
    release.resolve()
    await panel.locator('[role=tab]:enabled').first().waitFor()
    assert.deepEqual(names, ['fixture-issued', 'fixture-issued'])
    assert.deepEqual(writes, ['users', 'users'])
    assert.deepEqual(reads, [...routes, ...routes])
    assert.equal(await name.inputValue(), '')
    assert.equal(await panel.getByLabel('用户角色').inputValue(), 'user')
  },
)

adminTest(
  'W04-072/084/091: verify administrator before displaying a one-time generated password',
  async ({ page, panel, open, handlers, writes }) => {
    await open()
    await panel.getByRole('table').waitFor()
    await tab(panel, '创建用户').click()
    await panel.getByLabel('开户方式').selectOption('random')
    const name = field(panel, '用户名')
    const output = panel.locator('input[readonly]')
    handlers['write:users/generated'] = (body) => ({
      json: { user: user(body.username), initialPassword: secret },
    })
    let verified = 0
    const release = Promise.withResolvers()
    await page.route('**/api/v2/auth/session', async (route) => {
      verified++
      await release.promise
      return route.fallback()
    })
    await name.fill('fixture-issued')
    const verifying = page.waitForRequest('**/api/v2/auth/session')
    await button(panel, '创建用户').click()
    await verifying
    assert.equal(await output.count(), 0)
    release.resolve()
    await output.waitFor()
    assert.ok((await output.inputValue()) === secret)
    assert.equal(verified, 1)
    await button(panel, '隐藏').click()
    assert.equal(await output.count(), 0)
    assert.deepEqual(writes, ['users/generated'])
    assert.ok(
      await page.evaluate(
        (value) => ![localStorage, sessionStorage].some((storage) => JSON.stringify(storage).includes(value)),
        secret,
      ),
    )
    await page.route('**/api/v2/auth/session', (route) => route.fulfill({ json: { authenticated: false } }))
    await name.fill('fixture-revoked')
    await button(panel, '创建用户').click()
    await button(page, '登录').waitFor()
    assert.equal(await panel.count(), 0)
    assert.equal(await output.count(), 0)
    assert.deepEqual(writes, ['users/generated', 'users/generated'])
  },
)

adminTest(
  'W04-080/081/098: placeholders and mismatched invitations cannot become successful credentials',
  async ({ panel, open, handlers, writes }) => {
    handlers['account-tickets'] = handlers['open-invitations'] = () => ({ ...stub, json: { items: [] } })
    await open()
    await panel.getByRole('table').waitFor()
    assert.match(await panel.innerText(), /暂不支持读取定向邀请及恢复码、开放邀请/)
    await tab(panel, '创建用户').click()
    await panel.getByLabel('开户方式').selectOption('invite')
    handlers['write:account-tickets'] = () => ({
      json: {
        username: 'someone-else',
        id: 'other',
        purpose: 'invite',
        expiresAt: 2e9,
        code: 'x'.repeat(43),
      },
    })
    const name = field(panel, '用户名')
    await name.fill('fixture-invited')
    await button(panel, '创建邀请').click()
    await panel.getByRole('alert').filter({ hasText: '核对' }).waitFor()
    assert.equal(await name.inputValue(), 'fixture-invited')
    assert.equal(await panel.locator('input[readonly]').count(), 0)
    handlers['write:open-invitations'] = () => ({
      ...stub,
      json: { id: 'ticket', code: 'x'.repeat(43), expiresAt: 2e9 },
    })
    await name.fill('')
    await button(panel, '创建邀请').click()
    await panel.getByRole('alert').filter({ hasText: '暂不支持' }).waitFor()
    assert.equal(await panel.locator('input[readonly]').count(), 0)
    assert.deepEqual(writes, ['account-tickets', 'open-invitations'])
  },
)

adminTest(
  'W04-098/099/117/119: publish complete, sorted ticket reads for the current panel only',
  async ({ panel, open, handlers, reads }) => {
    const old = Promise.withResolvers()
    const current = Promise.withResolvers()
    const started = Promise.withResolvers()
    const next = Promise.withResolvers()
    const finished = Promise.withResolvers()
    const base = { id: 'offer', purpose: 'invite', username: 'named-fixture', expiresAt: 2e9 }
    handlers['account-tickets'] = () => ({
      json: { items: [base, { ...base, id: 'reset', purpose: 'recovery', username: 'active' }] },
    })
    handlers['open-invitations'] = async () => {
      if (reads.length === 3) {
        started.resolve()
        await old.promise
        finished.resolve()
        return { json: { items: [] } }
      }
      next.resolve()
      await current.promise
      return { json: { items: [{ id: 'open', expiresAt: 2e9 - 60 }] } }
    }
    await open()
    await started.promise
    assert.equal(await panel.getByRole('table').count(), 0)
    await button(panel, '关闭管理面板').click()
    await open()
    await next.promise
    old.resolve()
    await finished.promise
    assert.equal(await panel.getByRole('table').count(), 0)
    assert.match(await panel.innerText(), /正在读取/)
    current.resolve()
    await panel.getByRole('table').waitFor()
    assert.deepEqual(reads, [...routes, ...routes])
    const rows = panel.locator('.ticket-row')
    assert.equal(await rows.count(), 1)
    assert.match(await rows.first().innerText(), /active · 恢复/)
    await tab(panel, '创建用户').click()
    assert.equal(await rows.count(), 2)
    assert.match(await rows.first().innerText(), /由受邀者设置用户名/)
    assert.match(await rows.last().innerText(), /named-fixture/)
  },
)

adminTest(
  'W04-084/093/095–097: share cancellation and dismissal never disclose a hidden link',
  async ({ page, panel, open, handlers }) => {
    await page.evaluate(() => {
      window.disclosures = { shared: 0, copies: 0, valid: false }
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async () => {
            window.disclosures.copies++
          },
        },
      })
      Object.defineProperty(navigator, 'share', {
        value: async (payload) => {
          window.disclosures.shared++
          const url = new URL(payload.url)
          window.disclosures.valid =
            Object.keys(payload).length === 2 &&
            payload.title === 'Codex RC 注册邀请' &&
            url.origin === location.origin &&
            !url.search &&
            url.hash.startsWith('#account=invite&code=')
          if (window.disclosures.shared === 1) throw new DOMException('test', 'AbortError')
          if (window.disclosures.shared === 2)
            await new Promise((resolve) => {
              window.finishShare = resolve
            })
          throw new Error('Unavailable')
        },
      })
    })
    handlers['write:open-invitations'] = () => ({
      json: { id: 'created', code: 's'.repeat(43), expiresAt: 2e9 },
    })
    await open()
    await panel.getByRole('table').waitFor()
    await tab(panel, '创建用户').click()
    await panel.getByLabel('开户方式').selectOption('invite')
    await button(panel, '创建邀请').click()
    const share = button(panel, '分享注册链接')
    await share.click()
    assert.deepEqual(await page.evaluate(() => window.disclosures), { shared: 1, copies: 0, valid: true })
    await share.click()
    await button(panel, '隐藏').click()
    await page.evaluate(() => window.finishShare())
    assert.equal(await panel.locator('input[readonly]').count(), 0)
    assert.equal(await page.evaluate(() => window.disclosures.copies), 0)
    await button(panel, '创建邀请').click()
    await share.click()
    await button(panel, '已复制').waitFor()
    assert.equal(await page.evaluate(() => window.disclosures.copies), 1)
  },
)

adminTest(
  'W04-116: expired directory read dismisses user management and revalidates once',
  async ({ page, panel, open, handlers, reads }) => {
    let identities = 0
    await page.route('**/api/v2/auth/session', (route) => {
      identities++
      return route.fulfill({ json: { authenticated: false } })
    })
    handlers.users = () => ({ status: 401, json: { detail: '已过期' } })
    await open()
    await button(page, '登录').waitFor()
    assert.equal(await panel.count(), 0)
    assert.equal(identities, 1)
    assert.deepEqual(reads, ['users'])
  },
)

adminTest(
  'W04-118: a single deadline discards partial directory results',
  async ({ page, panel, open, handlers, reads }) => {
    await page.evaluate(() => {
      const original = AbortSignal.timeout.bind(AbortSignal)
      AbortSignal.timeout = (ms) => {
        if (ms !== 15000) return original(ms)
        const deadline = new AbortController()
        window.stopDirectory = () => deadline.abort()
        return deadline.signal
      }
    })
    const release = Promise.withResolvers()
    handlers['account-tickets'] = async () => {
      await release.promise
      return { json: { items: [] } }
    }
    const reading = page.waitForRequest('**/api/v2/admin/account-tickets')
    await open()
    await reading
    await page.evaluate(() => window.stopDirectory())
    release.resolve()
    await panel.getByText('暂无用户。').waitFor()
    assert.equal(await panel.getByRole('alert').count(), 0)
    assert.equal(await panel.getByRole('table').count(), 0)
    assert.deepEqual(reads, ['users', 'account-tickets'])
  },
)

adminTest(
  'W04-093/096: hiding a link invalidates even a delayed clipboard fallback',
  async ({ page, panel, open, handlers, writes }) => {
    await page.evaluate(() => {
      window.delivery = { copies: 0, fallback: 0 }
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText() {
            window.delivery.copies++
            return new Promise((_, reject) => {
              window.failCopy = () => reject(new Error('Not available'))
            })
          },
        },
      })
      document.execCommand = () => {
        window.delivery.fallback++
        return true
      }
    })
    handlers['write:open-invitations'] = () => ({
      json: { id: 'created', code: 's'.repeat(43), expiresAt: 2e9 },
    })
    await open()
    await panel.getByRole('table').waitFor()
    await tab(panel, '创建用户').click()
    await panel.getByLabel('开户方式').selectOption('invite')
    await button(panel, '创建邀请').click()
    await button(panel, '复制链接').click()
    await button(panel, '隐藏').click()
    await page.evaluate(async () => {
      window.failCopy()
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    assert.deepEqual(await page.evaluate(() => window.delivery), { copies: 1, fallback: 0 })
    assert.deepEqual(writes, ['open-invitations'])
    assert.equal(await panel.locator('input[readonly]').count(), 0)
  },
)
