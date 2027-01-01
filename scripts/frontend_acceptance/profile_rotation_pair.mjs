// Two disposable members only. Replacement-session failure is injected in the
// Python fixture. Every password change and authorization decision is genuine.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  origin,
  button,
  menu,
  profile,
  password,
  secret,
  login,
  fillNew,
  field,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
const users = api + 'admin/users'
const session = auth + 'session'
const change = auth + 'password'
const python = mode === 'python'
const rotating = { name: 'rotating-member', value: secret() }
const limited = { name: 'simulation-limit', value: secret() }
const form = (page) => page.locator('.password-change-form')
async function setup(page, writes, activate) {
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
  await activate(button(page, '用户管理'))
  await panel.getByRole('table').waitFor()
  await panel.getByRole('tab', { name: '创建用户' }).click()
  for (const account of [rotating, limited]) {
    await field(panel, '用户名').fill(account.name)
    await field(panel, '初始密码').fill(account.value)
    const [reply, directory] = await Promise.all([
      page.waitForResponse((r) => r.url() === users && r.request().method() === 'POST'),
      page.waitForResponse((r) => r.url() === users && r.request().method() === 'GET'),
      button(panel, '创建用户').click(),
    ])
    const body = await reply.json()
    assert.ok(
      reply.status() === 201 &&
        body.username === account.name &&
        body.platformRole === 'user' &&
        body.mustChangePassword,
    )
    assert.ok((await directory.json()).items.some((row) => row.id === body.id))
    await panel.locator('.dialog-close:enabled').waitFor()
  }
  assert.equal(writes.filter((url) => url === users).length, 2)
}
async function rotate(page, writes, activate) {
  await page.goto(origin)
  let current = rotating.value
  const first = await login(page, rotating.name, current, activate)
  assert.ok(first.mustChangePassword)
  const reads = []
  page.on('request', (req) => {
    if ([session, change].includes(req.url())) reads.push(req.url())
  })
  for (const forced of [true, false]) {
    if (!forced) {
      await menu(page).click()
      await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
      await button(profile(page), '修改密码').click()
    }
    const start = writes.length
    await field(page, '当前密码').fill(current)
    current = secret()
    await fillNew(page, current)
    reads.length = 0
    const [reply] = await Promise.all([page.waitForResponse(change), button(form(page), '修改密码').click()])
    assert.deepEqual(writes.slice(start), [change])
    if (python) {
      await form(page).getByRole('alert').filter({ hasText: '请使用新密码重新登录' }).waitFor()
      check(
        forced ? 'W03-170' : 'W03-171',
        reply.status() === 409 && (await form(page).isVisible()) && reads.join() === change,
        '临时仓库已提交改密并撤销设备，只拒绝后续签发，真实 409 在原表单提示使用新密码登录，未启动成功复核',
      )
      const [recheck] = await Promise.all([page.waitForResponse(session), page.reload()])
      await button(page, '登录').waitFor()
      assert.ok(
        !(await recheck.json()).authenticated && !(await form(page).count()) && writes.length === start + 1,
      )
      const renewed = await login(page, rotating.name, current, activate)
      check(
        forced ? 'W03-172' : 'W03-173',
        renewed.user.id === first.user.id &&
          !renewed.mustChangePassword &&
          renewed.deviceId !== first.deviceId &&
          reads.filter((url) => url === change).length === 1,
        '重载后 H027 复核旧设备已撤销，不重放改密。新密码可重新签入相同成员',
      )
    } else {
      await form(page).waitFor({ state: 'detached' })
      await menu(page).waitFor()
      const [recheck] = await Promise.all([page.waitForResponse(session), page.reload()])
      const live = await recheck.json()
      await menu(page).waitFor()
      check(
        forced ? 'W03-092' : 'W03-097',
        reply.ok() &&
          live.authenticated &&
          live.user.id === first.user.id &&
          !live.mustChangePassword &&
          reads.filter((url) => url === change).length === 1,
        'Rust 正常改密后重载，重新核对成功，未模拟 Python 的分步签发失败',
      )
    }
  }
}
async function limit() {
  // One known valid credential per private browser. The eight successful
  // member logins exercise the documented 60s account limit without retries.
  for (let i = 0; i < 8; i++) {
    await fixture(false, async (page, writes, activate) => {
      await page.goto(origin)
      const user = await login(page, limited.name, limited.value, activate)
      assert.ok(user.mustChangePassword && writes.length === 1)
      if (i < 7) return
      await field(page, '当前密码').fill(limited.value)
      await fillNew(page, secret())
      const [response] = await Promise.all([
        page.waitForResponse(change),
        button(form(page), '修改密码').click(),
      ])
      const alert = form(page).getByRole('alert')
      await alert.waitFor()
      check(
        'W03-177',
        response.status() === 429 &&
          /稍|过多|频繁/.test(await alert.innerText()) &&
          (await button(form(page), '修改密码').isEnabled()) &&
          !(await page.locator('.workspace').count()) &&
          writes.filter((url) => url === change).length === 1,
        '临时成员达到真实登录频率上限后第一次提交改密，显示稍后重试，停留原表单且未重复提交',
      )
    })
  }
}
await pair(async () => {
  await fixture(false, setup, (r) => r.method() === 'POST' && r.url() === users)
  await fixture(false, rotate)
  await limit()
})
