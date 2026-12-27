import { test, assert, shell, button, field, active } from './harness.mjs'
import { phone } from './workbench.mjs'

const user = (username, enabled = true, platformRole = 'user') => ({
  username,
  id: username,
  platformRole,
  enabled,
  mustChangePassword: false,
  departed: false,
})
const fixture = async (t, { touch = false, session = {}, seed = false } = {}) => {
  const {
    page: p,
    origin,
    calls,
  } = await shell(t, { user: 'fixture', admin: true, session }, touch ? phone : {})
  const people = [
    user('fixture', true, 'admin'),
    user('alternate', true, 'admin'),
    user('guest'),
    user('paused', false),
  ]
  const issued = seed
    ? [
        { id: 'named', purpose: 'invite', username: 'guest', expiresAt: 2000000900 },
        { id: 'later', purpose: 'recovery', username: 'late', expiresAt: 2000000600 },
        { id: 'early', purpose: 'recovery', username: 'soon', expiresAt: 2000000300 },
      ]
    : []
  const open = seed ? [{ id: 'open', expiresAt: 2000000150 }] : []
  const reads = [],
    writes = []
  await p.route('**/api/v2/admin/**', (r) => {
    const request = r.request(),
      path = new URL(request.url()).pathname.split('/admin/')[1]
    if (request.method() === 'GET') {
      reads.push(path)
      return r.fulfill({
        json: { items: path === 'users' ? people : path === 'account-tickets' ? issued : open },
      })
    }
    const data = request.method() === 'DELETE' ? null : request.postDataJSON()
    writes.push([path, data])
    if (data === null) {
      for (const list of [open, issued]) {
        const i = list.findIndex((x) => 'account-tickets/' + x.id === path)
        if (i >= 0) list.splice(i, 1)
      }
    }
    const json =
      path === 'users/generated'
        ? { initialPassword: 'synthetic-once' }
        : path === 'account-tickets'
          ? { code: 'synthetic-invitation', expiresAt: 2000000300 }
          : { accepted: true }
    return r.fulfill({ json })
  })
  await p.goto(origin)
  const trigger = button(p, '用户管理')
  if (touch) {
    await button(p, '展开导航侧栏').tap()
    await trigger.tap()
  } else await trigger.click()
  const panel = p.getByRole('dialog', { name: '用户管理', exact: true })
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const create = tab('创建用户'),
    list = tab('用户列表')
  const action = (user) => field(panel, user + ' 的操作')
  const ready = () => button(panel, '关闭管理面板').and(panel.locator(':enabled')).waitFor()
  await action('guest').waitFor()
  return {
    p,
    trigger,
    panel,
    action,
    ready,
    reads,
    writes,
    calls,
    create,
    list,
    mode: panel.getByLabel('开户方式'),
    role: panel.getByLabel('用户角色'),
    name: field(panel, '用户名'),
    pass: field(panel, '初始密码'),
    secret: panel.locator('input[readonly]'),
  }
}
const inputAttrs = (control) =>
  control.evaluate((e) => [e.type, e.required, e.minLength, e.maxLength, e.autocomplete])

test('admin confirmation texts and cancelled menu actions retain the server values', async (t) => {
  const { p, panel, action, writes } = await fixture(t)
  const role = (name) => field(panel, name + ' 的权限')
  const guest = action('guest')
  const dialogs = []
  p.on('dialog', (d) => {
    dialogs.push([d.type(), d.message()])
    return d.dismiss()
  })
  await guest.evaluate((el) => el.dispatchEvent(new Event('change', { bubbles: true })))
  // CHECK proof-early-admin-empty
  assert.deepEqual(dialogs, [])
  assert.equal(await guest.inputValue(), '')
  for (const [who, old, choice, text] of [
    ['guest', 'user', 'admin', '平台管理员'],
    ['alternate', 'admin', 'user', '普通用户'],
  ]) {
    await role(who).selectOption(choice)
    // CHECK proof-early-admin-role-prompt
    assert.deepEqual(dialogs.pop(), [
      'confirm',
      '将 ' + who + ' 设为' + text + '？该账号需重新登录和设置找回方式，原邀请及恢复码将失效；连接归属不变。',
    ])
    assert.equal(await role(who).inputValue(), old)
  }
  for (const [who, text] of [
    ['guest', '禁用此账号并撤销其登录设备？'],
    ['paused', '重新启用此账号？'],
  ]) {
    await action(who).selectOption('toggle')
    // CHECK proof-early-admin-toggle-prompt
    assert.deepEqual(dialogs.pop(), ['confirm', text])
    assert.equal(await action(who).inputValue(), '')
  }
  await guest.selectOption('delete')
  // CHECK proof-early-admin-depart-prompt
  assert.deepEqual(dialogs.pop(), [
    'prompt',
    '删除账号将永久关闭账号、撤销设备与连接授权并移除已保存的目标凭据，不删除 Codex 会话历史。输入用户名确认。',
  ])
  await guest.selectOption('recovery')
  // CHECK proof-early-admin-recovery-prompt
  assert.deepEqual(dialogs.pop(), ['confirm', '为此账号签发 15 分钟有效的恢复码？'])
  await guest.selectOption('reset')
  const temp = field(panel, '新临时密码')
  // CHECK proof-early-admin-temporary
  assert.deepEqual(await inputAttrs(temp), ['password', true, 12, 256, 'new-password'])
  await temp.fill('fixture-temporary')
  for (const submit of [() => button(panel, '重设密码').click(), () => temp.press('Enter')]) {
    await submit()
    // CHECK proof-early-admin-reset-prompt
    assert.deepEqual(dialogs.pop(), ['confirm', '重设 guest 的密码并撤销其所有登录设备？'])
    assert.equal(await temp.inputValue(), 'fixture-temporary')
  }
  assert.deepEqual(writes, [])
})

test('policy-specific administrator options only expose supported actions', async (t) => {
  const { panel, action, create, mode, reads } = await fixture(t, {
    session: { canOffboard: false, accountRecovery: false, accountTickets: false },
  })
  // CHECK proof-early-admin-feature-gates
  assert.deepEqual(await action('guest').locator('option').allTextContents(), ['操作', '禁用'])
  await create.click()
  assert.equal(await mode.count(), 0)
  assert.equal(await field(panel, '初始密码').count(), 1)
  assert.deepEqual(reads, ['users'])
})

test('only the selected kind of ticket is listed, ordered by local expiry, and revoked by its own id', async (t) => {
  const { panel, p, create, reads, writes, ready } = await fixture(t, { seed: true })
  const rows = panel.locator('.ticket-row')
  const descriptions = async () => rows.locator('div').allInnerTexts()
  const when = (s) => p.evaluate((v) => new Date(v * 1000).toLocaleString(), s)
  // CHECK proof-early-admin-ticket-order
  assert.deepEqual(await descriptions(), [
    'soon · 恢复 · 有效至 ' + (await when(2000000300)),
    'late · 恢复 · 有效至 ' + (await when(2000000600)),
  ])
  await create.click()
  // CHECK proof-early-admin-invitation-order
  assert.deepEqual(await descriptions(), [
    '由受邀者设置用户名 · 邀请 · 有效至 ' + (await when(2000000150)),
    'guest · 邀请 · 有效至 ' + (await when(2000000900)),
  ])
  for (const [i, id] of ['open', 'named'].entries()) {
    await button(rows.first(), '撤销凭据').click()
    await ready()
    // CHECK proof-early-admin-ticket-id
    assert.deepEqual(writes.at(-1), ['account-tickets/' + id, null])
    assert.equal(await rows.count(), 1 - i)
    assert.deepEqual(reads.slice(-3), ['users', 'account-tickets', 'open-invitations'])
    assert.equal(reads.length, 3 * (i + 2))
  }
})

test('switching role and creation mode clears passwords, cancel retains admin form, names trim on submit', async (t) => {
  const { p, panel, role, pass, name, mode, secret, writes, ready, create } = await fixture(t)
  const submit = button(panel, '创建用户')
  await create.click()
  // CHECK proof-early-admin-initial
  assert.deepEqual(await inputAttrs(pass), ['password', true, 12, 256, 'new-password'])
  await role.selectOption('admin')
  await pass.fill('fixture-password')
  await role.selectOption('user')
  // CHECK proof-early-admin-role-reset
  assert.equal(await pass.inputValue(), '')
  await pass.fill('fixture-password')
  await mode.selectOption('random')
  await mode.selectOption('manual')
  // CHECK proof-early-admin-mode-reset
  assert.equal(await pass.inputValue(), '')
  const prompts = []
  p.on('dialog', (d) => {
    prompts.push(d.message())
    return d.dismiss()
  })
  for (const selected of ['manual', 'random', 'invite']) {
    await mode.selectOption(selected)
    // CHECK proof-early-admin-name-limit
    assert.deepEqual(await inputAttrs(name), ['text', selected !== 'invite', -1, 40, 'off'])
    await name.fill('  fixture-name  ')
    if (selected !== 'invite') {
      await role.selectOption('admin')
      if (selected === 'manual') await pass.fill('fixture-password')
      const n = writes.length
      await submit.click()
      // CHECK proof-early-admin-cancel-create
      assert.equal(prompts.pop(), '创建新的平台管理员？该账号可管理 Web 用户，但不会获得他人的连接权限。')
      assert.equal(await name.inputValue(), '  fixture-name  ')
      if (selected === 'manual') assert.equal(await pass.inputValue(), 'fixture-password')
      assert.equal(writes.length, n)
      await role.selectOption('user')
    }
    if (selected === 'manual') await pass.fill('fixture-password')
    await (selected === 'invite' ? button(panel, '创建邀请') : submit).click()
    await ready()
    // CHECK proof-early-admin-trim
    assert.equal(writes.at(-1)[1].username, 'fixture-name')
    if (selected === 'manual') assert.equal(await pass.inputValue(), '')
    else await secret.waitFor()
  }
})

test('switch tabs clears drafts and credentials, fresh open resets policy and restores navigation focus', async (t) => {
  const { p, panel, action, mode, pass, name, secret, create, list, trigger, ready } = await fixture(t)
  await action('guest').selectOption('reset')
  await field(panel, '新临时密码').fill('fixture-password')
  await create.click()
  await pass.fill('fixture-password')
  await list.click()
  // CHECK proof-early-admin-reset-tab
  assert.equal(await field(panel, '新临时密码').count(), 0)
  await create.click()
  assert.equal(await pass.inputValue(), '')
  await mode.selectOption('random')
  await name.fill('fixture-name')
  await button(panel, '创建用户').click()
  await secret.waitFor()
  await ready()
  await list.click()
  // CHECK proof-early-admin-credential-tab
  await secret.waitFor({ state: 'detached' })
  await create.click()
  assert.equal(await secret.count(), 0)
  await name.fill('fixture-next')
  await button(panel, '关闭管理面板').click()
  await panel.waitFor({ state: 'detached' })
  // CHECK proof-early-admin-close-focus
  await active(trigger)
  await trigger.click()
  await action('guest').waitFor()
  // CHECK proof-early-admin-open-reset
  assert.equal(await list.getAttribute('aria-selected'), 'true')
  await create.click()
  assert.deepEqual([await name.inputValue(), await mode.inputValue()], ['', 'manual'])
})

test('narrow administrator table retains its controls at 320 px and uses the wider columns above 520', async (t) => {
  const { p, panel, action } = await fixture(t, { touch: true })
  const columns = () =>
    panel
      .locator('thead th')
      .evaluateAll((cells) =>
        cells.map((el) =>
          Math.round(
            (100 * el.getBoundingClientRect().width) / el.closest('table').getBoundingClientRect().width,
          ),
        ),
      )
  for (const width of [320, 520, 521]) {
    await p.setViewportSize({ width, height: 810 })
    // CHECK proof-early-admin-column-width
    assert.deepEqual((await columns()).slice(0, 2), width <= 520 ? [29, 34] : [27, 27])
    const bounds = await action('guest').boundingBox()
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width)
  }
})
