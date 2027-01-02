import { test, assert, shell, button, field, active } from './harness.mjs'

const user = (username, platformRole = 'user', enabled = true) => ({
  username,
  id: username,
  enabled,
  platformRole,
  mustChangePassword: false,
  departed: false,
})
const open = async (t) => {
  const fx = await shell(t, { user: 'fixture', admin: true })
  const { page, origin, state } = fx
  const writes = [],
    tickets = []
  const items = [
    user('fixture', 'admin'),
    user('other', 'admin'),
    user('guest'),
    user('disabled', 'user', false),
  ]
  await page.route('**/api/v2/admin/**', async (route) => {
    const r = route.request()
    const path = new URL(r.url()).pathname.split('/admin/')[1]
    const json = (body) => route.fulfill({ json: body })
    if (r.method() === 'GET') {
      if (state.deny) return route.fulfill({ status: 403, json: { detail: 'fixture denied' } })
      return json({
        items:
          path === 'users' ? items : tickets.filter((x) => (path === 'open-invitations') === !x.username),
      })
    }
    const value = r.method() === 'DELETE' ? {} : r.postDataJSON()
    writes.push({ path, value })
    if (state.hold) await state.hold.promise
    if (state.removeAdmin) state.admin = false
    if (state.expireSelf) state.user = null
    if (path === 'users/generated') return json({ initialPassword: 'synthetic-generated' })
    if (path === 'account-tickets' || path === 'open-invitations') {
      const ticket = {
        id: 't' + writes.length,
        username: value.username,
        purpose: value.purpose || 'invite',
        expiresAt: 2000000000,
      }
      tickets.push(ticket)
      return json({ ...ticket, code: 'synthetic-issued-code-for-inventory-tests' })
    }
    if (path.startsWith('account-tickets/'))
      tickets.splice(
        tickets.findIndex((x) => x.id === path.split('/')[1]),
        1,
      )
    return json({ accepted: true })
  })
  await page.goto(origin)
  const trigger = button(page, '用户管理')
  const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const act = (name) => field(panel, name + ' 的操作')
  const create = () => tab('创建用户').click()
  const mode = panel.getByLabel('开户方式')
  const role = panel.getByLabel('用户角色')
  const name = field(panel, '用户名')
  const ready = async () => panel.locator('.dialog-close:enabled').waitFor()
  const secret = panel.locator('input[readonly]')
  const accept = (val) => page.once('dialog', (d) => d.accept(val))
  const cancel = () => page.once('dialog', (d) => d.dismiss())
  await trigger.click()
  await act('guest').waitFor()
  return {
    ...fx,
    trigger,
    panel,
    tab,
    create,
    act,
    mode,
    role,
    name,
    ready,
    secret,
    writes,
    tickets,
    accept,
    cancel,
  }
}

test('administrator tabs, mobile focus bounds and policy default', async (t) => {
  const { page, panel, tab, act, trigger, state, create, mode } = await open(t)
  const close = button(panel, '关闭管理面板')
  for (const [key, target] of [
    ['End', '创建用户'],
    ['Home', '用户列表'],
    ['ArrowLeft', '创建用户'],
    ['ArrowRight', '用户列表'],
  ]) {
    await panel.locator('[role=tab][aria-selected=true]').press(key)
    // CHECK admin-panel
    await active(tab(target))
    assert.equal(await tab(target).getAttribute('aria-selected'), 'true')
  }
  await close.press('Escape')
  await panel.waitFor({ state: 'detached' })
  await trigger.click()
  await panel.waitFor()
  await page.locator('.workspace-panel-scrim').click({ position: { x: 3, y: 3 } })
  await panel.waitFor({ state: 'detached' })
  state.session = { initialPasswordPolicy: 'random' }
  await page.setViewportSize({ width: 390, height: 800 })
  await page.reload()
  await button(page, '展开导航侧栏').click()
  await trigger.click()
  await act('guest').waitFor()
  await close.press('Shift+Tab')
  // CHECK admin-trap
  await active(act('disabled'))
  await page.keyboard.press('Tab')
  await active(close)
  await create()
  assert.equal(await mode.inputValue(), 'random')
  assert.equal(await mode.locator('option[value=manual]').count(), 0)
})

test('all account changes can be cancelled, reset also has a form and Enter', async (t) => {
  const { panel, act, writes, accept, cancel, ready } = await open(t)
  for (const [name, choice] of [
    ['guest', 'toggle'],
    ['disabled', 'toggle'],
    ['guest', 'recovery'],
    ['guest', 'delete'],
  ]) {
    cancel()
    await act(name).selectOption(choice)
  }
  cancel()
  await field(panel, 'other 的权限').selectOption('user')
  // CHECK admin-cancel
  assert.equal(writes.length, 0)
  assert.equal(await field(panel, 'other 的权限').inputValue(), 'admin')
  await act('guest').selectOption('reset')
  const pass = field(panel, '新临时密码')
  await pass.fill('synthetic-replacement')
  cancel()
  await pass.press('Enter')
  assert.equal(await pass.inputValue(), 'synthetic-replacement')
  assert.equal(writes.length, 0)
  await button(panel, '取消').click()
  assert.equal(await pass.count(), 0)
  await act('guest').selectOption('reset')
  assert.equal(await pass.inputValue(), '')
  await pass.fill('synthetic-replacement')
  accept()
  await pass.press('Enter')
  await pass.waitFor({ state: 'detached' })
  await ready()
  // CHECK admin-reset
  assert.deepEqual(
    writes.map((w) => w.path),
    ['users/guest/temporary-password'],
  )
})

async function inspectSecret(fx, copy = '复制凭据') {
  const { secret, page, panel } = fx
  await secret.focus()
  // CHECK admin-secrets
  assert.ok(
    await secret.evaluate(
      (el) => el.readOnly && el.selectionStart === 0 && el.selectionEnd === el.value.length,
    ),
  )
  const value = await secret.inputValue()
  await button(panel, copy).click()
  await button(panel, '已复制').waitFor()
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), value)
  await button(panel, '隐藏').click()
  await secret.waitFor({ state: 'detached' })
}

test('issue, read, copy and revoke the recovery ticket from the list', async (t) => {
  const fx = await open(t)
  const { panel, act, writes, accept, ready, tickets } = fx
  accept()
  await act('guest').selectOption('recovery')
  await panel.getByText('待使用恢复码').waitFor()
  await ready()
  // CHECK admin-recovery-issue
  assert.deepEqual(writes[0], { path: 'account-tickets', value: { username: 'guest', purpose: 'recovery' } })
  await inspectSecret(fx)
  assert.equal(tickets.length, 1)
  await button(panel, '撤销凭据').click()
  await panel.getByText('待使用恢复码').waitFor({ state: 'detached' })
  assert.equal(writes[1].path, 'account-tickets/t1')
  assert.equal(tickets.length, 0)
})

test('manual and generated users, including administrator confirmation', async (t) => {
  const fx = await open(t)
  const { panel, create, mode, role, name, writes, ready, accept, cancel, secret } = fx
  await create()
  const pass = field(panel, '初始密码')
  await pass.fill('synthetic-manual')
  await role.selectOption('admin')
  assert.equal(await pass.inputValue(), '')
  assert.ok(await mode.locator('option[value=invite]').isDisabled())
  await role.selectOption('user')
  await mode.selectOption('random')
  await mode.selectOption('manual')
  await name.fill('manual')
  await pass.fill('synthetic-manual')
  await pass.press('Enter')
  await panel.locator('input[autocomplete=off]:placeholder-shown').waitFor()
  await ready()
  assert.equal(writes[0].path, 'users')
  await mode.selectOption('random')
  for (const [target, via] of [
    ['user', 'click'],
    ['user', 'enter'],
    ['admin', 'click'],
  ]) {
    await role.selectOption(target)
    await name.fill('synthetic-generated')
    const submit = button(panel, '创建用户')
    if (target === 'admin') {
      const before = writes.length
      cancel()
      await submit.click()
      assert.equal(writes.length, before)
      accept()
    }
    if (via === 'click') await submit.click()
    else await name.press('Enter')
    await secret.waitFor()
    await ready()
    // CHECK admin-create
    assert.deepEqual(writes.at(-1), {
      path: 'users/generated',
      value: { username: 'synthetic-generated', platformRole: target },
    })
    assert.equal(await role.inputValue(), 'user')
    await inspectSecret(fx)
  }
})

test('all eight durations and both kinds of share, including cancellation and copy fallback', async (t) => {
  const fx = await open(t)
  const { page, create, panel, mode, role, name, writes, secret, ready } = fx
  await create()
  await mode.selectOption('invite')
  assert.ok(await role.isDisabled())
  const ttl = panel.getByLabel('邀请有效时长')
  assert.equal(await ttl.inputValue(), '86400')
  const values = [300, 900, 3600, 21600, 86400, 259200, 604800, 2592000]
  assert.equal(await ttl.locator('option').count(), values.length)
  for (const [i, duration] of values.entries()) {
    await ttl.selectOption(String(duration))
    const directed = i % 2 === 0
    await name.fill(directed ? 'guest-new' : '')
    await name.press('Enter')
    await secret.waitFor()
    await ready()
    // CHECK admin-duration
    assert.deepEqual(writes.at(-1), {
      path: directed ? 'account-tickets' : 'open-invitations',
      value: {
        ...(directed ? { username: 'guest-new', purpose: 'invite' } : {}),
        expiresInSeconds: duration,
      },
    })
    const kind = ['ok', 'ok', 'cancel', 'reject', 'absent', 'copy', 'copy', 'copy'][i]
    if (kind === 'copy') {
      await inspectSecret(fx, '复制链接')
      continue
    }
    await page.evaluate(async (how) => {
      await navigator.clipboard.writeText('fixture-unchanged')
      window.shareResult = null
      const share = async (data) => {
        window.shareResult = data
        if (how === 'cancel') throw new DOMException('cancelled', 'AbortError')
        if (how === 'reject') throw Error('not supported')
      }
      Object.defineProperty(navigator, 'share', {
        configurable: true,
        value: how === 'absent' ? undefined : share,
      })
    }, kind)
    const expected = await secret.inputValue()
    await button(panel, '分享注册链接').click()
    if (kind === 'absent' || kind === 'reject') await button(panel, '已复制').waitFor()
    const result = await page.evaluate(async () => ({
      text: await navigator.clipboard.readText(),
      shared: window.shareResult,
    }))
    // CHECK admin-share
    if (kind !== 'absent') assert.deepEqual(result.shared, { title: 'Codex RC 注册邀请', url: expected })
    assert.equal(result.text, ['ok', 'cancel'].includes(kind) ? 'fixture-unchanged' : expected)
    await button(panel, '隐藏').click()
  }
})

test('busy and forbidden user data do not leave secrets or old rows behind', async (t) => {
  const { page, panel, act, state, accept, secret } = await open(t)
  state.hold = Promise.withResolvers()
  state.deny = true
  accept()
  await act('guest').selectOption('recovery')
  // CHECK admin-busy
  assert.ok(await button(panel, '关闭管理面板').isDisabled())
  assert.ok(await act('guest').isDisabled())
  await page.keyboard.press('Escape')
  assert.ok(await panel.isVisible())
  state.hold.resolve()
  await panel.getByRole('alert').filter({ hasText: 'fixture denied' }).waitFor()
  // CHECK admin-refused
  assert.equal(await secret.count(), 0)
  assert.equal(await act('guest').count(), 0)
})

test('role loss while verifying generated credential closes the panel', async (t) => {
  const { create, panel, trigger, mode, name, state, secret } = await open(t)
  state.removeAdmin = true
  await create()
  await mode.selectOption('random')
  await name.fill('fixture-new')
  await button(panel, '创建用户').click()
  await panel.waitFor({ state: 'detached' })
  // CHECK admin-change
  assert.equal(await trigger.count(), 0)
  assert.equal(await secret.count(), 0)
})

for (const how of ['role', 'toggle', 'delete', 'reset']) {
  test('revalidate current administrator after ' + how, async (t) => {
    const { panel, act, writes, accept, state, login } = await open(t)
    state.expireSelf = true
    if (how === 'role') {
      accept()
      await field(panel, 'fixture 的权限').selectOption('user')
    } else if (how === 'reset') {
      await act('fixture').selectOption(how)
      await field(panel, '新临时密码').fill('synthetic-reset-secret')
      accept()
      await button(panel, '重设密码').click()
    } else {
      accept(how === 'delete' ? 'fixture' : undefined)
      await act('fixture').selectOption(how)
    }
    await login.waitFor()
    // CHECK admin-self
    assert.equal(writes.length, 1)
    assert.equal(await panel.count(), 0)
  })
}
