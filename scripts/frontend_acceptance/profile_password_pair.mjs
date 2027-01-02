// All credentials live only in the temporary registry and isolated browser contexts.
// The paired service owns validation, identity renewal and request throttling.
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

const users = api + 'admin/users'
const name = 'temporary-member'
const initial = secret()
const H022 = auth + 'password'
const H027 = auth + 'session'
const python = mode === 'python'
const form = (page) => page.locator('.password-change-form')
const cleared = (page) =>
  form(page)
    .locator('input')
    .evaluateAll((inputs) => inputs.every((input) => input.value === ''))
const session = (page) => page.waitForResponse(H027)
const hidden = (locator) => locator.waitFor({ state: 'detached' })

async function create(page, writes, activate) {
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
  await activate(button(page, '用户管理'))
  await panel.getByRole('table').waitFor()
  await panel.getByRole('tab', { name: '创建用户', exact: true }).click()
  const username = field(panel, '用户名')
  await username.fill(name)
  await field(panel, '初始密码').fill(initial)
  const [reply] = await Promise.all([
    page.waitForResponse((r) => r.url() === users && r.request().method() === 'POST'),
    username.press('Enter'),
  ])
  const user = await reply.json()
  check(
    'W04-113',
    reply.status() === 201 &&
      user.mustChangePassword &&
      user.username === name &&
      user.platformRole === 'user' &&
      writes.filter((url) => url === users).length === 1,
    '在用户名栏按 Enter，仅创建一次指定初始密码的临时普通成员',
  )
}

async function signedInInvite(page, who, forced) {
  const hash = new URLSearchParams({ account: 'invite', username: 'another-member', code: secret() })
  const [reply] = await Promise.all([
    session(page),
    page.goto(origin + '/?pair=' + Number(forced) + '#' + hash),
  ])
  const renewed = await reply.json()
  assert.ok(renewed.authenticated && renewed.user.id === who.user.id && renewed.mustChangePassword === forced)
  const expected = forced ? form(page) : page.locator('.workspace')
  const absent = forced ? page.locator('.workspace') : form(page)
  await expected.waitFor()
  const accepted = async () =>
    (await expected.isVisible()) &&
    !(await absent.count()) &&
    !(await page.locator('#login-name').count()) &&
    !(await button(page, '创建账号').count()) &&
    !(await button(page, '设置密码').count()) &&
    !new URL(page.url()).hash
  check(
    forced ? 'W03-165' : 'W03-166',
    (await accepted()) && (!forced || (await button(form(page), '退出登录').isVisible())),
    forced
      ? '初次加载邀请后仍为原身份，仅展示首次改密与退出'
      : '初次加载邀请后仍为该成员工作台，未进入匿名账户表单',
  )
  await page.evaluate(
    (value) => {
      location.hash = value
    },
    new URLSearchParams({ account: 'invite', code: secret() }).toString(),
  )
  await page.waitForFunction(() => !location.hash)
  check(
    forced ? 'W03-167' : 'W03-168',
    await accepted(),
    '已登录页面再次收到合成邀请片段，清理片段并保持当前界面',
  )
}

async function openPassword(page) {
  await menu(page).click()
  await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  await button(profile(page), '修改密码').click()
  await form(page).waitFor()
}
async function submit(page, writes, current, next, observe = false) {
  const start = writes.length
  await field(form(page), '当前密码').fill(current)
  await fillNew(form(page), next)
  // Drop the throwaway session immediately before dispatch. Earlier removal
  // can let a background catalogue read notice the expiry during typing.
  if (observe === 'expired') await page.context().clearCookies()
  const [reply, reread] = await Promise.all([
    page.waitForResponse(H022),
    observe ? session(page) : null,
    observe === 'expired'
      ? page.evaluate(() => document.querySelector('.password-change-form').requestSubmit())
      : field(form(page), '确认新密码').press('Enter'),
  ])
  assert.equal(reply.request().method(), 'POST')
  assert.deepEqual(writes.slice(start), [H022])
  return [reply, reread ? await reread.json() : null]
}
async function rejected(page, writes, current, forced) {
  const scope = forced ? '首次改密' : '本人改密'
  const alert = form(page).getByRole('alert')
  const [same] = await submit(page, writes, current, current)
  await alert.waitFor()
  check(
    forced ? 'W03-176' : 'W03-179',
    same.status() === 422 &&
      (python ? /新密码不能与当前密码或用户名相同/ : /请求参数无效/).test(await alert.innerText()) &&
      (await button(form(page), '修改密码').isEnabled()),
    scope + (python ? '拒绝重复现密，表单显示具体原因' : '拒绝重复现密，仅显示通用参数错误'),
  )
  // Exactly one typo in each form, both against the private member only.
  const [wrong, rechecked] = await submit(page, writes, secret(), secret(), !python)
  if (python) {
    await alert.filter({ hasText: '当前密码不正确' }).waitFor()
    check(
      forced ? 'W03-175' : 'W03-178',
      wrong.status() === 403 && (await button(form(page), '修改密码').isEnabled()),
      scope + '现密错误，服务拒绝并在原表单允许修正',
    )
  } else {
    if (forced) await form(page).waitFor()
    else {
      await menu(page).waitFor()
      await hidden(form(page))
      await openPassword(page)
    }
    check(
      forced ? 'W03-175.difference' : 'W03-178.difference',
      wrong.status() === 401 &&
        rechecked.authenticated &&
        rechecked.user.username === name &&
        (await cleared(page)),
      scope +
        '现密错误，Rust 返回 401，触发身份复核，仍为本人，' +
        (forced ? '重载后的首次改密内容已清空' : '原窗口关闭，重新打开后输入为空'),
    )
  }
}
async function expired(page, writes, current, forced) {
  const [reply, anonymized] = await submit(page, writes, current, secret(), 'expired')
  await page.locator('#login-name').waitFor()
  check(
    forced ? 'W03-169' : 'W03-100',
    reply.status() === 401 &&
      !anonymized.authenticated &&
      !(await form(page).count()) &&
      !(await page.locator('.workspace').count()),
    '表单打开后移除临时浏览器身份，真实 401 后复核为匿名，移除改密表单和工作台',
  )
}
async function changes(page, writes, activate) {
  await page.goto(origin)
  const member = await login(page, name, initial, activate)
  const first = secret(),
    second = secret()
  await signedInInvite(page, member, true)
  await rejected(page, writes, initial, true)
  const [forced, renewed] = await submit(page, writes, initial, first, true)
  await page.locator('.workspace').waitFor()
  check(
    'W03-093',
    forced.ok() &&
      renewed.authenticated &&
      !renewed.mustChangePassword &&
      renewed.user.id === member.user.id &&
      !(await form(page).count()),
    '首次改密回车提交一次，身份核对后进入本人工作台',
  )
  await signedInInvite(page, renewed, false)
  await openPassword(page)
  await rejected(page, writes, first, false)
  const [updated, next] = await submit(page, writes, first, second, true)
  await hidden(form(page))
  await menu(page).waitFor()
  check(
    'W03-098',
    updated.ok() &&
      next.authenticated &&
      next.user.id === member.user.id &&
      next.workspace.id === member.workspace.id,
    '主动改密回车提交一次，新密码校验成功后 H027 确认原账户和工作区',
  )
  await openPassword(page)
  // Two logins and six preceding form submissions consume the per-account
  // allowance. Use the already rejected equal-password case for this boundary.
  const count = writes.length
  const [limited] = await submit(page, writes, second, second)
  const alert = form(page).getByRole('alert')
  await alert.waitFor()
  check(
    'W03-180',
    limited.status() === 429 &&
      writes.length === count + 1 &&
      /稍|过多|限流|频繁/.test(await alert.innerText()) &&
      (await button(form(page), '修改密码').isEnabled()),
    '同一隔离账号的真实限流响应，保留表单，未自动重试',
  )
  await expired(page, writes, second, false)
  assert.equal(writes.length, count + 2)
}
async function logout(page, writes, activate) {
  await page.goto(origin)
  const current = await login(page, 'admin', password, activate)
  await activate(button(page, '展开导航侧栏'))
  await activate(menu(page))
  const [reply] = await Promise.all([
    page.waitForResponse(auth + 'logout'),
    activate(page.getByRole('menuitem', { name: '退出登录', exact: true })),
  ])
  await page.locator('#login-name').waitFor()
  check(
    'W03-077',
    reply.ok() &&
      (await reply.request().headerValue('x-rc-device')) === current.deviceId &&
      (await reply.json()).authenticated === false &&
      writes.filter((url) => url === auth + 'logout').length === 1,
    '手机从抽屉菜单触摸退出，唯一一次提交绑定当前设备，服务确认后回到登录页',
  )
}
await pair(async () => {
  await fixture(false, create, (req) => req.method() === 'POST' && req.url() === users)
  await fixture(true, async (page, writes, activate) => {
    await page.goto(origin)
    await login(page, name, initial, activate)
    await expired(page, writes, initial, true)
  })
  await fixture(false, changes)
  await fixture(true, logout)
})
