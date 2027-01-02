// Temporary registry only. No notification transport, invitation, update or external service.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  password,
  origin,
  button,
  field,
  menu,
  profile,
  secret,
  login,
  fillNew,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const rust = mode === 'rust'
const users = api + 'admin/users'
const tab = (panel, name) => panel.getByRole('tab', { name, exact: true })
const wait = (page, url, method = 'GET') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)

function countRequests(page) {
  const seen = []
  page.on('request', (r) => {
    if (r.url().startsWith(api)) seen.push([r.method(), new URL(r.url()).pathname])
  })
  return (url) =>
    seen
      .filter(([, path]) => path === new URL(url).pathname)
      .map(([method]) => method)
      .join()
}

async function bookmarks(page, writes, activate) {
  const count = countRequests(page)
  const loginPath = origin + '/central/login'
  const entry = await page.goto(loginPath)
  if (rust) {
    check(
      'W01-004.blocked',
      entry.status() === 404 && entry.url() === loginPath && page.url() === loginPath && !writes.length,
      '匿名浏览器实际导航旧登录页返回 404，未恢复到登录页',
    )
    const anonymous = wait(page, auth + 'session')
    await page.goto(origin + '/?register=1')
    const state = await (await anonymous).json()
    await button(page, '登录').waitFor()
    check(
      'FE107.registration.blocked',
      state.authenticated === false &&
        !state.publicRegistration &&
        !(await button(page, '创建账号').count()) &&
        !(await page.getByRole('link', { name: '注册账号' }).count()) &&
        !count(auth + 'register'),
      'H027 未开放注册，指定注册查询也没有创建入口，H026 零请求',
    )
    check(
      'FE107.recovery.blocked',
      !state.accountRecovery &&
        !state.accountTickets &&
        !(await button(page, '忘记密码').count()) &&
        !count(auth + 'recover'),
      'H027 未声明凭据能力，无找回入口，H023 零请求',
    )
  } else {
    await page.waitForURL(origin + '/login')
    check(
      'W01-004',
      entry.status() === 200 && !writes.length && (await button(page, '登录').isVisible()),
      '匿名浏览器实际导航旧登录页后回到登录入口，未提交表单',
    )
  }
  const admin = await login(page, 'admin', password, activate)
  const oldPath = origin + '/central/'
  const refreshed = rust ? null : wait(page, auth + 'session')
  const workspace = await page.goto(oldPath)
  if (rust) {
    assert.ok(workspace.status() === 404 && workspace.url() === oldPath && page.url() === oldPath)
  }
  const actual = refreshed ?? wait(page, auth + 'session')
  if (rust) await page.goto(origin)
  const current = await (await actual).json()
  await page.locator('.workspace').waitFor()
  check(
    rust ? 'W01-003.blocked' : 'W01-003',
    current.authenticated &&
      current.user.id === admin.user.id &&
      current.deviceId === admin.deviceId &&
      writes.length === 1 &&
      writes[0] === auth + 'login' &&
      page.url() === origin + '/' &&
      (rust || workspace.ok()),
    rust
      ? '已登录实际导航旧工作台返回 404，明确打开根地址后同一账号和设备仍有效，未再登录'
      : '已登录实际导航旧工作台成功，规整到根地址，同一账号和设备仍有效',
  )
  if (rust) {
    await activate(menu(page))
    await activate(page.getByRole('menuitem', { name: '用户资料', exact: true }))
    await profile(page).waitFor()
    const missing = !(await button(profile(page), '找回设置').count())
    await page.reload()
    await page.locator('.workspace').waitFor()
    check(
      'FE107.recovery-settings.blocked',
      !current.accountRecovery && missing && !count(auth + 'recovery-settings'),
      'H027 未声明找回设置，打开资料并刷新后 H024 和 H025 均零请求',
    )
  }
}

async function promotion() {
  let endpoint
  const permit = (req) =>
    (req.method() === 'POST' && req.url() === users) ||
    (req.method() === 'PATCH' && req.url() === endpoint && req.postDataJSON().platformRole === 'admin')
  await fixture(
    false,
    async (page, writes, activate) => {
      const count = countRequests(page)
      await page.goto(origin)
      const admin = await login(page, 'admin', password, activate)
      const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
      const open = button(page, '用户管理')
      await activate(open)
      await panel.getByRole('table').waitFor()
      await activate(tab(panel, '创建用户'))
      if (rust) {
        check(
          'FE107.invites.blocked',
          !admin.accountTickets &&
            !(await field(panel, '开户方式').count()) &&
            !count(api + 'admin/account-tickets') &&
            !count(api + 'admin/open-invitations'),
          'H027 无账号票据，创建用户页未提供邀请方式，H001/H002/H004/H005 零请求',
        )
      }
      const name = 'gap-fixture-member'
      const initial = secret()
      await field(panel, '用户名').fill(name)
      await field(panel, '初始密码').fill(initial)
      const ready = wait(page, users, 'POST')
      await activate(button(panel, '创建用户'))
      const created = await ready
      const target = await created.json()
      assert.ok(
        created.status() === 201 &&
          target.id &&
          target.id !== admin.user.id &&
          target.username === name &&
          target.platformRole === 'user' &&
          target.mustChangePassword &&
          target.enabled,
      )
      await fixture(false, async (member, requests, click) => {
        await member.goto(origin)
        const identity = await login(member, name, initial, click)
        assert.ok(identity.user.id === target.id && identity.mustChangePassword)
        await field(member, '当前密码').fill(initial)
        await fillNew(member, secret())
        const changed = wait(member, auth + 'password', 'POST')
        await click(button(member, '修改密码'))
        await member.locator('.workspace').waitFor()
        assert.ok((await changed).ok() && requests.length === 2)
      })
      const role = field(panel, name + ' 的权限')
      const read = async () => {
        await activate(button(panel, '关闭管理面板'))
        const directory = wait(page, users)
        await activate(open)
        await role.waitFor()
        return (await (await directory).json()).items.find((u) => u.id === target.id)
      }
      const before = await read()
      assert.ok(
        before.enabled &&
          !before.mustChangePassword &&
          before.platformRole === 'user' &&
          (await role.isEnabled()),
      )
      endpoint = users + '/' + encodeURIComponent(target.id) + '/role'
      const sent = wait(page, endpoint, 'PATCH')
      let prompted = false
      page.once('dialog', async (dialog) => {
        prompted = dialog.type() === 'confirm' && dialog.message().includes('平台管理员')
        if (prompted) await dialog.accept()
        else await dialog.dismiss()
      })
      await role.selectOption('admin')
      const response = await sent
      const expected = rust ? 'user' : 'admin'
      if (rust) await panel.getByRole('alert').waitFor()
      else await role.locator('option[value="admin"]:checked').waitFor({ state: 'attached' })
      assert.equal(await role.inputValue(), expected)
      const after = await read()
      check(
        rust ? 'W04-022.blocked' : 'W04-022',
        prompted &&
          response.status() === (rust ? 422 : 200) &&
          after.enabled &&
          after.platformRole === expected &&
          (await role.inputValue()) === expected &&
          count(endpoint) === 'PATCH' &&
          writes.length === 3,
        rust
          ? '当前启用且已改密的普通账号确认提升，H013 一次返回 422，提示后重开 H008 和面板仍为普通角色'
          : '当前启用且已改密的普通账号确认提升，H013 一次成功，重开 H008 和面板均为管理员',
      )
    },
    permit,
  )
}

async function settings(page, writes, activate) {
  const count = countRequests(page)
  await page.goto(origin)
  const admin = await login(page, 'admin', password, activate)
  if (page.viewportSize().width === 390) await activate(button(page, '展开导航侧栏'))
  await activate(button(page, '系统设置'))
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const notices = api + 'notifications'
  const retry = button(panel, '重新读取')
  for (const control of [tab(panel, '通知'), retry]) {
    const pending = wait(page, notices)
    await activate(control)
    const read = await pending
    assert.ok(
      read.status() === 200 &&
        read.headers()['x-rc-stub'] === 'true' &&
        (await read.request().headerValue('x-rc-device')) === admin.deviceId,
    )
    await retry.waitFor()
  }
  check(
    'FE107.bark.blocked',
    count(notices) === 'GET,GET' &&
      !(await field(panel, 'Bark 设备密钥').count()) &&
      !(await button(panel, '启用 Bark').count()) &&
      !(await button(panel, '移除 Bark').count()),
    'H038 首读和手动重读均为带设备的占位响应，未显示密钥、启用或移除入口，无 H039 请求',
  )
  check(
    'FE107.notice-test.blocked',
    !(await button(panel, '发送测试通知').count()) && !count(notices + '/test'),
    'H038 占位未提供测试通知按钮，H041 零请求，没有服务接收或双通道失败回执',
  )
  await activate(tab(panel, '更新'))
  await panel.getByRole('group', { name: '项目与反馈' }).waitFor()
  check(
    'FE107.policy.blocked',
    admin.manageUpdates !== true &&
      !count(api + 'admin/updates') &&
      !(await field(panel, '版本检测周期').count()) &&
      !(await button(panel, '保存更新策略').count()) &&
      writes.length === 1,
    'H027 未授予更新能力，更新页无周期及保存控件，H006 和 H007 均零请求',
  )
}

await pair(async () => {
  await fixture(false, bookmarks)
  await promotion()
  if (rust) for (const touch of [false, true]) await fixture(touch, settings)
})
