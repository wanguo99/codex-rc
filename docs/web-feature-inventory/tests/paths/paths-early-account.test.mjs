import { assert, button, field, focused, shell, test } from '../harness.mjs'
import { gone, phone, tick } from '../workbench.mjs'

const stateRead = '**/api/v2/auth/session'
const avatar = (p) => button(p, /用户账户菜单$/)
const trigger = (p) => button(p, '展开导航侧栏')
const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const menu = (p) => p.getByRole('menu', { name: '用户账户菜单' })
const account = (p, name) => menu(p).getByRole('menuitem', { name })
const mutations = (calls) => calls.filter((s) => !s.startsWith('GET '))
const trackEscape = (p) =>
  p.evaluate(() => {
    window.dialogEscapes = 0
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') window.dialogEscapes++
    })
  })
const escaped = (p) => p.evaluate(() => window.dialogEscapes)

test('the reload link replaces a blocked identity read with one fresh GET', async (t) => {
  const { page: p, origin, login } = await shell(t)
  const gate = Promise.withResolvers()
  const calls = []
  await p.route(stateRead, async (route) => {
    calls.push(route.request().method())
    if (calls.length === 1) {
      await gate.promise
      await route.abort()
    } else await route.fallback()
  })
  try {
    await Promise.all([p.waitForRequest(stateRead), p.goto(origin)])
    await Promise.all([p.waitForResponse(stateRead), p.getByRole('link', { name: '重新加载' }).click()])
    await login.waitFor()
    // CHECK path-early-identity-pending
    assert.deepEqual(calls, ['GET', 'GET'])
  } finally {
    gate.resolve()
  }
})

test('online rechecks an offline protected page and restores the same tab owner', async (t) => {
  const { page: p, origin, workspace } = await shell(t, { user: 'fixture' })
  await p.goto(origin)
  await workspace.waitFor()
  await p.route(stateRead, (r) => r.fulfill({ status: 400, json: { detail: 'fixture offline' } }), {
    times: 1,
  })
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await button(p, '重新连接').waitFor()
  assert.equal(await workspace.isVisible(), false)
  const [response] = await Promise.all([
    p.waitForResponse(stateRead),
    p.evaluate(() => window.dispatchEvent(new Event('online'))),
  ])
  await workspace.waitFor()
  // CHECK path-early-identity-online
  assert.equal(response.request().method(), 'GET')
  assert.equal(await p.evaluate(() => history.state.rcDevice), 'device-fixture')
  assert.equal(await button(p, '重新连接').count(), 0)
})

test('leaving registration with complete fields cannot issue a request or refill the login password', async (t) => {
  const { page: p, origin, calls, login } = await shell(t)
  await p.goto(origin + '/?register=1')
  await field(p, '用户名').fill('fixture-local')
  await field(p, '新密码').fill('fixture-registration')
  await field(p, '确认新密码').fill('fixture-registration')
  await button(p, '返回登录').click()
  await login.waitFor()
  // CHECK path-early-no-registration
  assert.deepEqual(mutations(calls), [])
  assert.equal(await field(p, '密码').inputValue(), '')
})

test('account menu outside pointer closes before release and moving focus does not pull it back', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture' })
  await p.goto(origin)
  const elsewhere = p.locator('.rail-primary button').first()
  await avatar(p).click()
  await menu(p).waitFor()
  await elsewhere.focus()
  await gone(menu(p))
  // CHECK path-early-account-leave
  assert.ok(await focused(elsewhere))
  await avatar(p).click()
  await menu(p).waitFor()
  await p.mouse.move(950, 480)
  await p.mouse.down()
  try {
    await tick(p)
    // CHECK path-early-account-press
    assert.equal(await menu(p).count(), 0)
    assert.equal(await focused(avatar(p)), false)
  } finally {
    await p.mouse.up()
  }
})

test('phone drawer, profile backdrop and logout keep the navigation and device boundaries', async (t) => {
  const { page: p, origin, login } = await shell(t, { user: 'fixture' }, phone)
  await p.goto(origin)
  const show = async () => {
    await trigger(p).tap()
    await avatar(p).tap()
    await menu(p).waitFor()
  }
  await show()
  await p.touchscreen.tap(385, 180)
  await gone(dialog(p, '导航侧栏'))
  await tick(p)
  // CHECK path-early-account-drawer
  assert.equal(await menu(p).count(), 0)
  assert.ok(await focused(trigger(p)))
  await show()
  await account(p, '用户资料').tap()
  const profile = dialog(p, '用户资料')
  await profile.waitFor()
  await p.touchscreen.tap(3, 3)
  await gone(profile)
  await tick(p)
  // CHECK path-early-account-profile
  assert.ok(await focused(trigger(p)))
  await show()
  const [request] = await Promise.all([p.waitForRequest('**/auth/logout'), account(p, '退出登录').tap()])
  await login.waitFor()
  // CHECK path-early-account-phone-logout
  assert.equal(request.method(), 'POST')
  assert.equal(request.headers()['x-rc-device'], 'device-fixture')
  assert.equal(await menu(p).count(), 0)
})

async function show(p, title) {
  await avatar(p).click()
  await account(p, '用户资料').click()
  if (title !== '用户资料') await button(dialog(p, '用户资料'), title).click()
  const box = dialog(p, title)
  await box.waitFor()
  return box
}
async function fillPassword(box) {
  for (const [label, v] of [
    ['当前密码', 'fixture-current'],
    ['新密码', 'fixture-new-value'],
    ['确认新密码', 'fixture-new-value'],
  ])
    await field(box, label).fill(v)
}

for (const title of ['用户资料', '修改密码', '找回设置']) {
  test(title + ' consumes Escape before the chat shortcut and never submits', async (t) => {
    const { page: p, origin, calls } = await shell(t, { user: 'fixture' })
    await p.goto(origin)
    const box = await show(p, title)
    if (title === '修改密码') await fillPassword(box)
    await trackEscape(p)
    await button(box, '关闭' + title).press('Escape')
    await gone(box)
    await tick(p)
    // CHECK path-early-account-esc
    assert.equal(await escaped(p), 0)
    assert.deepEqual(mutations(calls), [])
    if (title === '用户资料') {
      // CHECK path-early-account-focus
      assert.ok(await focused(avatar(p)))
    }
  })
}

test('a non-expiry password error stays visible, then explicit close clears the form without resubmission', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture' })
  await p.goto(origin)
  const box = await show(p, '修改密码')
  await fillPassword(box)
  let count = 0
  await p.route('**/auth/password', (r) => {
    count++
    return r.fulfill({ status: 409, json: { detail: 'fixture conflict' } })
  })
  await button(box, '修改密码').click()
  await box.getByRole('alert').filter({ hasText: 'fixture conflict' }).waitFor()
  // CHECK path-early-password-failed
  assert.ok(await button(box, '修改密码').isEnabled())
  assert.equal(await field(box, '当前密码').inputValue(), 'fixture-current')
  await button(box, '关闭修改密码').click()
  await gone(box)
  await show(p, '修改密码')
  // CHECK path-early-password-close
  assert.equal(count, 1)
  assert.equal(await box.getByRole('alert').count(), 0)
  assert.deepEqual(
    await Promise.all(['当前密码', '新密码', '确认新密码'].map((title) => field(box, title).inputValue())),
    ['', '', ''],
  )
})

test('re-enabling a suspended account patches only enabled, then reads the updated list', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture', admin: true })
  let enabled = false
  const trace = []
  const disabled = {
    username: 'paused',
    id: 'paused',
    platformRole: 'user',
    mustChangePassword: false,
    departed: false,
  }
  await p.route('**/admin/users', (r) => {
    trace.push('list')
    return r.fulfill({ json: { items: [{ ...disabled, enabled }] } })
  })
  await p.route('**/admin/users/paused', (r) => {
    const request = r.request()
    trace.push([request.method(), request.postDataJSON()])
    enabled = request.postDataJSON().enabled
    return r.fulfill({ json: { ...disabled, enabled } })
  })
  await p.goto(origin)
  await button(p, '用户管理').click()
  const row = dialog(p, '用户管理').getByRole('row').filter({ hasText: 'paused' })
  await row.getByText('已禁用', { exact: true }).waitFor()
  const messages = []
  p.once('dialog', (d) => {
    messages.push(d.message())
    return d.accept()
  })
  await field(row, 'paused 的操作').selectOption('toggle')
  await row.getByText('已启用', { exact: true }).waitFor()
  // CHECK path-early-admin-enable
  assert.deepEqual(messages, ['重新启用此账号？'])
  assert.deepEqual(trace, ['list', ['PATCH', { enabled: true }], 'list'])
  assert.equal(await field(row, 'paused 的操作').inputValue(), '')
})

test('hiding a generated password or a directed invitation only changes local display', async (t) => {
  const { page: p, origin } = await shell(t, { user: 'fixture', admin: true })
  const writes = []
  await p.route('**/api/v2/admin/**', (r) => {
    const req = r.request()
    if (req.method() === 'GET') return r.fulfill({ json: { items: [] } })
    const name = new URL(req.url()).pathname.split('/admin/')[1]
    writes.push([req.method(), name])
    return r.fulfill({
      json:
        name === 'users/generated'
          ? { initialPassword: 'synthetic-one-time' }
          : { code: 'fixture-only', username: 'fixture-invited', expiresAt: 2000000131 },
    })
  })
  await p.goto(origin)
  await button(p, '用户管理').click()
  const panel = dialog(p, '用户管理')
  await panel.getByRole('tab', { name: '创建用户' }).click()
  const mode = panel.getByLabel('开户方式')
  const secret = panel.locator('input[readonly]')
  for (const kind of ['random', 'invite']) {
    await mode.selectOption(kind)
    const name = field(panel, '用户名')
    await name.fill(kind === 'random' ? 'fixture-random' : 'fixture-invited')
    await name.press('Enter')
    await secret.waitFor()
    await button(panel, '隐藏').click()
    await gone(secret)
    await tick(p)
    if (kind === 'random') {
      // CHECK path-early-hide-initial
      assert.deepEqual(writes, [['POST', 'users/generated']])
    } else {
      // CHECK path-early-hide-invite
      assert.deepEqual(writes, [
        ['POST', 'users/generated'],
        ['POST', 'account-tickets'],
      ])
    }
  }
})

for (const title of ['用户管理', '连接管理']) {
  test(title + ' desktop toggle, contained Escape and user-panel backdrop boundaries', async (t) => {
    const { page: p, origin } = await shell(t, { user: 'fixture', admin: true })
    await p.goto(origin)
    const opener = button(p, title)
    const panel = dialog(p, title)
    await opener.click()
    await panel.waitFor()
    await opener.click()
    await gone(panel)
    // CHECK path-early-panel-toggle
    assert.ok(await focused(opener))
    await opener.click()
    const close = button(panel, '关闭管理面板')
    await trackEscape(p)
    await close.press('Escape')
    await gone(panel)
    // CHECK path-early-panel-esc
    assert.equal(await escaped(p), 0)
    if (title !== '用户管理') return
    await opener.click()
    await panel.waitFor()
    const bg = p.locator('.workspace-panel-scrim')
    const area = await bg.boundingBox()
    const inner = await panel.boundingBox()
    const inside = [inner.x + 25, inner.y + 16]
    const outside = [area.x + 3, area.y + 3]
    for (const [from, to] of [
      [inside, outside],
      [outside, inside],
    ]) {
      await p.mouse.move(...from)
      await p.mouse.down()
      await p.mouse.move(...to)
      await p.mouse.up()
      // CHECK path-early-panel-drag
      assert.ok(await panel.isVisible())
    }
    await p.mouse.click(...outside)
    await gone(panel)
    // CHECK path-early-panel-click
    assert.equal(await panel.count(), 0)
  })
  test(title + ' phone close and backdrop hand focus to the list drawer opener', async (t) => {
    const { page: p, origin } = await shell(t, { user: 'fixture', admin: true }, phone)
    await p.goto(origin)
    const panel = dialog(p, title)
    for (const how of ['close', 'backdrop']) {
      await trigger(p).tap()
      await button(p, title).tap()
      await panel.waitFor()
      if (how === 'close') await button(panel, '关闭管理面板').tap()
      else await p.touchscreen.tap(4, 4)
      await gone(panel)
      await tick(p)
      // CHECK path-early-panel-phone-return
      assert.ok(await focused(trigger(p)))
      assert.equal(await dialog(p, '导航侧栏').count(), 0)
      assert.equal(await p.locator('.sessions').evaluate((el) => el.inert), false)
    }
  })
}

test('desktop hover waits 150ms, ignores touch and cancels the 220ms collapse on re-entry', async (t) => {
  const { page: p, origin, workspace } = await shell(t, { user: 'fixture' })
  await p.goto(origin)
  await workspace.waitFor()
  await p.clock.install()
  await p.clock.pauseAt(new Date(Date.now() + 1000))
  const rail = p.locator('.tool-rail')
  const expanded = () => p.locator('.workspace.rail-expanded').count()
  const point = (type, pointerType = 'mouse') => rail.dispatchEvent(type, { pointerType })
  await point('pointerenter', 'touch')
  await p.clock.runFor(200)
  assert.equal(await expanded(), 0)
  await point('pointerenter')
  await p.clock.runFor(149)
  // CHECK path-early-rail-preview
  assert.equal(await expanded(), 0)
  await p.clock.runFor(1)
  assert.equal(await expanded(), 1)
  assert.equal(await button(p, '固定侧栏').count(), 1)
  await point('pointerleave')
  await p.clock.runFor(219)
  // CHECK path-early-rail-cancel
  assert.equal(await expanded(), 1)
  await point('pointerenter')
  await p.clock.runFor(250)
  assert.equal(await expanded(), 1)
  await point('pointerleave')
  await p.clock.runFor(220)
  // CHECK path-early-rail-close
  assert.equal(await expanded(), 0)
  assert.equal(await button(p, '取消固定').count(), 0)
})
