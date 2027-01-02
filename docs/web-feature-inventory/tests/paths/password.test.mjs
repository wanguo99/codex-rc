import { test, assert, shell, button, field } from '../harness.mjs'
import { tick } from '../workbench.mjs'

// Only emulate the documented status responses, with a private shell and local browser routes.
async function form(t, initial) {
  const fixture = await shell(t, { user: 'fixture', initial })
  const { page: p, origin } = fixture
  await p.goto(origin)
  if (!initial) {
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '用户资料' }).click()
    await button(p, '修改密码').click()
  }
  const panel = p.locator('.password-change-form')
  await field(panel, '当前密码').fill('fixture-previous')
  await field(panel, '新密码').fill('fixture-next-value')
  await field(panel, '确认新密码').fill('fixture-next-value')
  return { ...fixture, panel }
}

for (const initial of [true, false]) {
  const name = initial ? '首次改密' : '本人改密'
  test(name + '收到 401 后重新核验身份，撤下表单，未再次提交改密', async (t) => {
    const { page, state, login, calls, panel } = await form(t, initial)
    const check = () => calls.filter((s) => s === 'GET auth/session').length
    const before = check()
    let count = 0
    await page.route('**/auth/password', (r) => {
      count++
      state.user = null
      return r.fulfill({ status: 401, json: { detail: 'fixture expired' } })
    })
    await button(panel, '修改密码').click()
    await login.waitFor()
    // CHECK path-password-expired
    assert.equal(await panel.count(), 0)
    assert.ok(check() > before)
    assert.equal(count, 1)
  })
  test(name + '按服务端响应展示受限、旧密码错误、新密码不合规和限流原因', async (t) => {
    const { page, login, calls, panel } = await form(t, initial)
    const check = () => calls.filter((s) => s === 'GET auth/session').length
    const choices = [
      ...(initial ? [[403, '请在直连可信局域网完成初始密码设置。']] : []),
      [403, '当前密码不正确。'],
      [422, '新密码不能与当前密码或用户名相同。'],
      [429, '登录尝试过多，请稍候。'],
    ]
    let index = 0
    await page.route('**/auth/password', (r) => {
      const [status, detail] = choices[index++]
      return r.fulfill({ status, json: { detail } })
    })
    for (const [, detail] of choices) {
      const old = check()
      const n = index
      await field(panel, '确认新密码').press('Enter')
      await panel.getByRole('alert').filter({ hasText: detail }).waitFor()
      await tick(page)
      // CHECK path-password-refused
      assert.equal(await panel.getByRole('alert').innerText(), detail)
      assert.ok(await button(panel, '修改密码').isEnabled())
      assert.equal(await login.count(), 0)
      assert.equal(check(), old)
      assert.equal(index, n + 1)
    }
  })
  test(name + '已更新但新登录未签发时保留服务端提示，再次加载才使用最新登录结果', async (t) => {
    const { page, state, login, panel } = await form(t, initial)
    let count = 0
    const detail = '密码已更新，请使用新密码重新登录。'
    await page.route('**/auth/password', (r) => {
      count++
      state.user = null
      return r.fulfill({ status: 409, json: { detail } })
    })
    await button(panel, '修改密码').click()
    await panel.getByRole('alert').waitFor()
    // CHECK path-password-issued
    assert.equal(await panel.getByRole('alert').innerText(), detail)
    assert.equal(await login.count(), 0)
    await page.reload()
    await login.waitFor()
    // CHECK path-password-again
    assert.equal(count, 1)
    assert.equal(await panel.count(), 0)
    assert.equal(await field(page, '密码').inputValue(), '')
  })
}
