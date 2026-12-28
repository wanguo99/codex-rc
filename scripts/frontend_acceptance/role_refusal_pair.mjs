// No reply overrides or external accounts. The second administrator device
// disables only the synthetic member it reads from this temporary service.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  origin,
  password,
  login,
  field,
  button,
  secret,
  fillNew,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const users = api + 'admin/users'
const name = 'temporary-role-member'
const panel = (page) => page.getByRole('dialog', { name: '用户管理', exact: true })
const response = (page, url, method = 'GET') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)
const role = (dialog) => field(dialog, name + ' 的权限')
const accept = (page) => page.once('dialog', (d) => d.accept())
async function directory(page) {
  const [result] = await Promise.all([response(page, users), button(page, '用户管理').click()])
  assert.ok(result.ok())
  await panel(page).getByRole('table').waitFor()
  return (await result.json()).items.find((u) => u.username === name)
}
async function readyMember(initial, id) {
  await fixture(false, async (member, requests, activate) => {
    await member.goto(origin)
    const account = await login(member, name, initial, activate)
    assert.ok(account.mustChangePassword && account.user.id === id)
    await field(member, '当前密码').fill(initial)
    await fillNew(member, secret())
    const [change] = await Promise.all([
      response(member, auth + 'password', 'POST'),
      button(member, '修改密码').click(),
    ])
    await member.locator('.workspace').waitFor()
    assert.ok(change.ok() && requests.join() === [auth + 'login', auth + 'password'].join())
  })
}
async function disable(subject, id, admin) {
  await fixture(
    false,
    async (peer, requests, activate) => {
      await peer.goto(origin)
      const current = await login(peer, 'admin', password, activate)
      assert.ok(current.user.id === admin.user.id && current.deviceId !== admin.deviceId)
      const row = await directory(peer)
      assert.ok(row.id === id && row.enabled && row.platformRole === 'user' && !row.mustChangePassword)
      accept(peer)
      const [update] = await Promise.all([
        response(peer, subject, 'PATCH'),
        field(panel(peer), name + ' 的操作').selectOption('toggle'),
      ])
      const member = await update.json()
      assert.ok(
        update.ok() &&
          member.id === id &&
          !member.enabled &&
          member.platformRole === 'user' &&
          requests.join() === [auth + 'login', subject].join(),
      )
    },
    (r) => r.url() === subject && r.method() === 'PATCH' && r.postDataJSON().enabled === false,
  )
}
let promote
async function run(page, writes, activate) {
  await page.goto(origin)
  const admin = await login(page, 'admin', password, activate)
  const dialog = panel(page)
  assert.equal(await directory(page), undefined)
  const close = () => button(dialog, '关闭管理面板').click()
  const initial = secret()
  await dialog.getByRole('tab', { name: '创建用户' }).click()
  await field(dialog, '用户名').fill(name)
  await field(dialog, '初始密码').fill(initial)
  const [created] = await Promise.all([response(page, users, 'POST'), button(dialog, '创建用户').click()])
  const user = await created.json()
  assert.ok(
    created.status() === 201 &&
      user.username === name &&
      user.id &&
      user.id !== admin.user.id &&
      user.platformRole === 'user' &&
      user.mustChangePassword,
  )
  const subject = users + '/' + encodeURIComponent(user.id)
  promote = subject + '/role'
  await close()
  await readyMember(initial, user.id)
  const before = await directory(page)
  assert.ok(
    before.id === user.id &&
      before.enabled &&
      before.platformRole === 'user' &&
      !before.mustChangePassword &&
      (await role(dialog).isEnabled()),
  )
  await disable(subject, user.id, admin)
  accept(page)
  const [change] = await Promise.all([response(page, promote, 'PATCH'), role(dialog).selectOption('admin')])
  const alert = dialog.getByRole('alert')
  await alert.waitFor()
  const denial = await change.json()
  const python = mode === 'python'
  const expected = [auth + 'login', users, promote].join()
  check(
    'W04-026',
    change.status() === (python ? 409 : 422) &&
      change.request().postDataJSON().platformRole === 'admin' &&
      (await change.request().headerValue('x-rc-device')) === admin.deviceId &&
      (await role(dialog).inputValue()) === 'user' &&
      writes.join() === expected &&
      (python
        ? denial.detail === '仅可调整已启用且未离职的账号。' &&
          (await alert.textContent()).includes(denial.detail)
        : (await change.headerValue('x-rc-stub')) === 'true' &&
          (await alert.textContent()) === '当前服务暂不支持此操作。' &&
          denial.code === 'NOT_IMPLEMENTED' &&
          denial.phase === 'before_dispatch' &&
          denial.detail === 'Rust 试用版暂未实现此功能，未执行操作。'),
    python
      ? '另一临时设备先禁用成员，服务以 409 拒绝过期提权，显示真实错误并保留普通角色'
      : '同序禁用后 Rust 仍以 422 拒绝 H013，保留普通角色并显示错误，不计为角色写入成功',
  )
  await close()
  const after = await directory(page)
  check(
    'W04-026.readback',
    after.id === user.id &&
      !after.enabled &&
      after.platformRole === 'user' &&
      (await role(dialog).isDisabled()) &&
      (await role(dialog).inputValue()) === 'user' &&
      writes.join() === expected,
    '重新读取所选成员仍为已禁用普通账号，选择器不可用，未重试提权',
  )
  await close()
  const reads = []
  page.on('request', (request) => {
    if (request.method() === 'GET' && [users, auth + 'session'].includes(request.url()))
      reads.push(request.url())
  })
  await page.context().clearCookies()
  const [refused, renewed] = await Promise.all([
    response(page, users),
    response(page, auth + 'session'),
    button(page, '用户管理').click(),
  ])
  await button(page, '登录').waitFor()
  check(
    'W04-011.expiry',
    refused.status() === 401 &&
      (await refused.request().headerValue('x-rc-device')) === admin.deviceId &&
      reads.join() === [users, auth + 'session'].join() &&
      renewed.ok() &&
      !(await renewed.json()).authenticated &&
      !(await dialog.count()) &&
      !(await page.locator('.workspace,.user-table-wrap,.ticket-row').count()) &&
      writes.join() === expected,
    '仅移除临时设备 Cookie 后重开用户管理，目录真实返回 401，身份复核为匿名并撤下工作台，限 401 分支',
  )
}
await pair(() =>
  fixture(
    false,
    run,
    (r) =>
      (r.url() === users &&
        r.method() === 'POST' &&
        r.postDataJSON().username === name &&
        r.postDataJSON().platformRole === 'user') ||
      (r.url() === promote && r.method() === 'PATCH' && r.postDataJSON().platformRole === 'admin'),
  ),
)
