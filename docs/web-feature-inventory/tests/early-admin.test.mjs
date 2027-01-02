import { test, assert, button, field, shell, component, emitted } from './harness.mjs'

const account = (username, patch = {}) => ({
  username,
  id: username,
  enabled: true,
  platformRole: 'user',
  mustChangePassword: false,
  departed: false,
  ...patch,
})
async function users(t, mobile = false) {
  const { page: p, origin } = await shell(
    t,
    { user: 'fixture', admin: true },
    mobile ? { viewport: { width: 390, height: 800 }, hasTouch: true } : {},
  )
  const items = [
    account('fixture', { platformRole: 'admin' }),
    account('pending', { mustChangePassword: true }),
    account('old', { enabled: false, departed: true }),
    account('paused', { enabled: false }),
    account('ready'),
  ]
  const writes = []
  await p.route('**/api/v2/admin/users', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: { items } })
    writes.push(r.request().postDataJSON())
    return r.fulfill({ json: { accepted: true } })
  })
  await p.goto(origin)
  if (mobile) {
    await button(p, '展开导航侧栏').tap()
    await button(p, '用户管理').tap()
  } else await button(p, '用户管理').click()
  const panel = p.getByRole('dialog', { name: '用户管理' })
  const tab = (name) => panel.getByRole('tab', { name })
  const action = (name) => field(panel, name + ' 的操作')
  const role = (name) => field(panel, name + ' 的权限')
  const name = field(panel, '用户名')
  const password = field(panel, '初始密码')
  const close = button(panel, '关闭管理面板')
  await action('ready').waitFor()
  return { p, panel, tab, action, role, name, password, close, writes }
}

test('account menu availability, phone table layout, touch tabs and exits', async (t) => {
  const { p, panel, tab, action, role, name, close } = await users(t, true)
  // CHECK early-admin-departed
  assert.ok(await action('old').isDisabled())
  assert.ok(await role('old').isDisabled())
  assert.match(await role('pending').getAttribute('title'), /须先完成/)
  // CHECK early-admin-pending
  assert.ok(await role('pending').isDisabled())
  assert.ok(await action('pending').locator('[value=recovery]').isEnabled())
  assert.ok(await action('pending').locator('[value=reset]').isEnabled())
  // CHECK early-admin-paused
  assert.ok(await role('paused').isDisabled())
  assert.ok(await action('paused').locator('[value=toggle]').isEnabled())
  assert.ok(await action('paused').locator('[value=delete]').isEnabled())
  for (const option of ['reset', 'recovery'])
    assert.ok(
      await action('paused')
        .locator('[value=' + option + ']')
        .isDisabled(),
    )
  const padding = () =>
    panel
      .locator('tbody td')
      .first()
      .evaluate((el) => getComputedStyle(el).paddingInlineStart)
  // CHECK early-admin-columns
  assert.equal(await padding(), '4px')
  await p.setViewportSize({ width: 600, height: 800 })
  assert.equal(await padding(), '10px')
  await tab('创建用户').tap()
  // CHECK early-admin-phone-create
  await name.waitFor()
  await name.fill('fixture-new')
  await tab('用户列表').tap()
  // CHECK early-admin-phone-list
  await action('ready').waitFor()
  await tab('创建用户').tap()
  assert.equal(await name.inputValue(), 'fixture-new')
  await close.tap()
  // CHECK early-admin-phone-close
  await panel.waitFor({ state: 'detached' })
  await button(p, '展开导航侧栏').tap()
  await button(p, '用户管理').tap()
  await panel.waitFor()
  await p.touchscreen.tap(4, 4)
  // CHECK early-admin-phone-scrim
  await panel.waitFor({ state: 'detached' })
})

test('switching temporary password form loses the previous draft without submitting', async (t) => {
  const { action, panel, tab, writes } = await users(t)
  const value = field(panel, '新临时密码')
  await action('ready').selectOption('reset')
  await value.fill('fixture-password')
  await action('pending').selectOption('reset')
  // CHECK early-admin-switch-reset
  assert.equal(await value.inputValue(), '')
  await value.fill('fixture-password')
  await tab('用户列表').click()
  // CHECK early-admin-same-tab
  assert.equal(await value.inputValue(), 'fixture-password')
  await tab('创建用户').click()
  await tab('用户列表').click()
  assert.equal(await value.count(), 0)
  assert.equal(writes.length, 0)
})

test('manual creation preserves the name on rejection and resets even newly typed names on success', async (t) => {
  const { p, tab, panel, name, password, close, writes } = await users(t)
  await tab('创建用户').click()
  await name.fill('fixture-create')
  await password.fill('fixture-password')
  await p.route(
    '**/api/v2/admin/users',
    (r) => r.fulfill({ status: 400, json: { detail: 'fixture refused' } }),
    { times: 1 },
  )
  await name.press('Enter')
  await panel.getByRole('alert').filter({ hasText: 'fixture refused' }).waitFor()
  // CHECK early-admin-refusal
  assert.equal(await name.inputValue(), 'fixture-create')
  assert.equal(await password.inputValue(), '')
  await password.fill('fixture-password')
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await p.route(
    '**/api/v2/admin/users',
    async (r) => {
      seen.resolve()
      await release.promise
      await r.fallback()
    },
    { times: 1 },
  )
  await name.press('Enter')
  await seen.promise
  try {
    assert.ok(await close.isDisabled())
    await name.fill('fixture-edited')
    await name.press('Escape')
    // CHECK early-admin-busy-edit
    assert.equal(await name.inputValue(), 'fixture-edited')
    assert.ok(await tab('用户列表').isDisabled())
  } finally {
    release.resolve()
  }
  await panel.locator('.dialog-close:enabled').waitFor()
  // CHECK early-admin-new-name
  assert.equal(writes[0].username, 'fixture-create')
  assert.equal(await name.inputValue(), '')
})

test('standalone users panel relays a current 401 to its parent without rendering a generic error', async (t) => {
  const p = await component(t)
  await p.route('**/api/v2/admin/users', (r) =>
    r.fulfill({ status: 401, json: { detail: 'fixture expired' } }),
  )
  await p.evaluate(async () => {
    const { bindSessionDevice } = await import('/src/api.ts')
    const identity = { principalId: 'fixture', workspaceId: 'lab', deviceId: 'device', generation: 0 }
    bindSessionDevice(identity.deviceId)
    await window.mount(
      'app/ManagementPanel.vue',
      {
        panel: 'users',
        mobile: false,
        identity,
        name: 'fixture',
        admin: true,
        accountTickets: true,
        accountRecovery: true,
        canOffboard: true,
        randomPassword: false,
        verifySensitive: async () => true,
        identityCurrent: () => true,
        identityWriteReady: () => true,
      },
      {},
      ['expired'],
    )
  })
  await p.waitForFunction(() => window.calls.length > 0)
  // CHECK early-admin-expired
  assert.deepEqual(await emitted(p), [['expired']])
  assert.equal(await p.getByRole('alert').count(), 0)
})

test('expired administrator list request leads back to login in the full application', async (t) => {
  const { page: p, origin, login, state } = await shell(t, { user: 'fixture', admin: true })
  await p.route('**/api/v2/admin/users', (r) => {
    state.user = null
    return r.fulfill({ status: 401, json: { detail: 'fixture expired' } })
  })
  await p.goto(origin)
  await button(p, '用户管理').click()
  // CHECK early-admin-recheck
  await login.waitFor()
  assert.equal(await p.getByRole('dialog', { name: '用户管理' }).count(), 0)
})
