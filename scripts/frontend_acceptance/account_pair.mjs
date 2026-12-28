import { requireRegistry } from './fe11_registry_contract.mjs'
import {
  auth,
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

async function openProfile(page) {
  await menu(page).click()
  await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  await profile(page).waitFor()
}
async function account(page, writes, activate) {
  await page.goto(origin)
  const first = await login(page, 'admin', password, activate)
  await openProfile(page)
  check(
    'W03-078',
    (await profile(page).locator('dd').allTextContents()).join('|') ===
      ['admin', '平台管理员', '用户名 / 密码', first.workspace.label].join('|') &&
      !(await profile(page).getByRole('textbox').count()),
    '本人用户名、角色、登录方式和工作区与身份响应相符，没有编辑入口',
  )
  if (requireRegistry) {
    const read = page.waitForResponse(auth + 'recovery-settings')
    await button(profile(page), '找回设置').click()
    const form = page.locator('.recovery-form')
    await form.getByText('当前方式 未设置', { exact: true }).waitFor()
    check(
      'W03-107',
      (await read).ok() && !(await form.locator('option[value="question"]').count()),
      '管理员没有仅问题选项，正确读取未设置',
    )
    const saved = page.waitForResponse(auth + 'recovery-settings')
    await button(form, '保存找回设置').click()
    const response = await saved
    const value = await field(form, '恢复码').inputValue()
    check(
      'W03-116',
      response.ok() &&
        (await response.json()).code === value &&
        !!value &&
        writes.filter((p) => p === auth + 'recovery-settings').length === 1,
      '仅恢复码设置提交一次，显示本次服务器返回的恢复码',
    )
    await button(page, '关闭找回设置').click()
    await openProfile(page)
    const again = page.waitForResponse(auth + 'recovery-settings')
    await button(profile(page), '找回设置').click()
    await form.getByText('当前方式 仅恢复码').waitFor()
    const state = await (await again).json()
    check(
      'W03-123',
      state.method === 'code' && !state.code && !(await field(form, '恢复码').count()),
      '关闭后重新打开，独立读回保存方式，不再返回或显示旧恢复码',
    )
    await button(page, '关闭找回设置').click()
    await openProfile(page)
  } else
    check(
      'FE3.recovery.unavailable',
      !first.accountRecovery && !(await button(profile(page), '找回设置').count()),
      '未声明找回设置时不展示入口',
    )
  await button(profile(page), '修改密码').click()
  await field(page, '当前密码').fill(password)
  const replacement = secret()
  await fillNew(page, replacement)
  const renewed = page.waitForResponse(auth + 'session')
  const response = page.waitForResponse(auth + 'password')
  await button(page, '修改密码').click()
  const second = await (await renewed).json()
  await menu(page).waitFor()
  check(
    'W03-097',
    (await response).ok() &&
      writes.filter((p) => p === auth + 'password').length === 1 &&
      second.authenticated &&
      first.user.id === second.user.id &&
      first.workspace.id === second.workspace.id &&
      !(await page.locator('.password-change-form').count()),
    '改密提交一次，重新核验同一身份和工作区，关闭原弹窗',
  )
  await menu(page).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await button(page, '登录').waitFor()
  const third = await login(page, 'admin', replacement, activate)
  check(
    'W03-097.readback',
    first.user.id === third.user.id && third.deviceId !== first.deviceId,
    '退出后使用新密码重新登录，身份一致且旧设备不复用',
  )
}
async function registration(page, writes, activate) {
  await page.goto(origin + '/?register=1')
  if (!requireRegistry) {
    await button(page, '登录').waitFor()
    check(
      'W03-163',
      new URL(page.url()).searchParams.get('register') === '1' &&
        !(await page.getByRole('link', { name: '注册账号' }).count()) &&
        !(await button(page, '创建账号').count()) &&
        !(await button(page, '忘记密码').count()) &&
        writes.length === 0,
      '未声明注册与凭据能力，保留参数，不提交注册或恢复请求',
    )
    return
  }
  await button(page, '创建账号').waitFor()
  const name = 'pair-user'
  await field(page, '用户名').fill(name)
  await fillNew(page, secret())
  const registered = page.waitForResponse(auth + 'register')
  await activate(button(page, '创建账号'))
  const result = await registered
  const code = await field(page, '恢复码').inputValue()
  check(
    'W03-015',
    result.status() === 201 && code.length > 0 && (await result.json()).code === code && writes.length === 1,
    '临时普通账号仅注册一次，页面展示与响应一致的单次恢复码',
  )
  await activate(button(page, '返回登录'))
  await button(page, '登录').waitFor()
  check(
    'W03-020',
    (await page.locator('#login-name').inputValue()) === name &&
      !(await field(page, '恢复码').count()) &&
      (await page.getByText('密码已设置，请登录。').isVisible()),
    '返回登录后保留用户名和成功提示并移除凭据',
  )
  async function recover(value) {
    await activate(button(page, '忘记密码'))
    await field(page, '用户名').fill(name)
    await field(page, '恢复码').fill(code)
    await fillNew(page, value)
    const response = page.waitForResponse(auth + 'recover')
    await activate(button(page, '设置密码'))
    return response
  }
  const next = secret()
  const recovered = await recover(next)
  await button(page, '登录').waitFor()
  check(
    'W03-033',
    recovered.ok() &&
      (await recovered.json()).accepted === true &&
      writes.length === 2 &&
      Object.keys(recovered.request().postDataJSON()).sort().join() === 'code,password,username',
    '仅凭恢复码完成一次找回，返回登录页，不自动登录',
  )
  const denied = await recover(secret())
  await page.getByRole('alert').waitFor()
  check(
    'W03-033.refusal',
    denied.status() === 403 &&
      !(await field(page, '新密码').inputValue()) &&
      !(await field(page, '确认新密码').inputValue()) &&
      writes.length === 3,
    '明确再次使用旧码被拒，清空两次密码输入，未自动重试',
  )
  await activate(button(page, '返回登录'))
  const identity = await login(page, name, next, activate)
  check(
    'W03-033.readback',
    identity.user.platformRole === 'user' && writes.length === 4,
    '一次性凭据失效，首次找回设置的新密码可登录普通账号',
  )
}
await pair(async () => {
  await fixture(false, account)
  await fixture(true, registration)
})
