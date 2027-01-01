import { test, assert, shell, button, field, active } from './harness.mjs'

const avatar = (page) => button(page, /用户账户菜单$/)
const menuItem = (page, name) => page.getByRole('menuitem', { name })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const showProfile = async (page) => {
  await avatar(page).click()
  await menuItem(page, '用户资料').click()
  await dialog(page, '用户资料').waitFor()
}
const show = async (page, name) => {
  await showProfile(page)
  if (name !== '用户资料') await button(page, name).click()
  const box = dialog(page, name)
  await box.waitFor()
  if (name === '找回设置') await box.locator('select:enabled').first().waitFor()
  return box
}
async function fillPass(page) {
  await field(page, '当前密码').fill('fixture-previous')
  await field(page, '新密码').fill('fixture-next-value')
  await field(page, '确认新密码').fill('fixture-next-value')
}

test('account menu moves, wraps, follows viewport and closes four ways', async (t) => {
  const { page, origin } = await shell(t, { user: 'fixture' })
  await page.goto(origin)
  const trigger = avatar(page)
  const menu = page.getByRole('menu', { name: '用户账户菜单' })
  await trigger.click()
  await active(menuItem(page, '用户资料'))
  for (const [key, name] of [
    ['ArrowUp', '退出登录'],
    ['ArrowDown', '用户资料'],
    ['End', '退出登录'],
    ['Home', '用户资料'],
  ]) {
    await page.keyboard.press(key)
    // CHECK account-menu
    await active(menuItem(page, name))
  }
  await page.setViewportSize({ width: 1024, height: 640 })
  await page.waitForFunction(
    () => document.querySelector('.account-popup').getBoundingClientRect().bottom < innerHeight,
  )
  for (const how of ['Shift+Tab', 'Tab', 'trigger', 'outside', 'other']) {
    if (how === 'trigger') await trigger.click()
    else if (how === 'outside') await page.mouse.click(950, 480)
    else if (how === 'other') await page.locator('.rail-primary button').first().focus()
    else await page.keyboard.press(how)
    await menu.waitFor({ state: 'detached' })
    if (!['outside', 'other'].includes(how)) await active(trigger)
    await trigger.click()
    await menu.waitFor()
  }
})

test('drawer profile and logout use real taps', async (t) => {
  const { page, origin, login } = await shell(
    t,
    { user: 'fixture' },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  )
  await page.goto(origin)
  for (const choice of ['用户资料', '退出登录']) {
    await button(page, '展开导航侧栏').tap()
    await avatar(page).tap()
    await menuItem(page, choice).tap()
    // CHECK mobile-profile
    if (choice === '用户资料') {
      await dialog(page, choice).waitFor()
      await button(page, '关闭用户资料').tap()
    } else await login.waitFor()
  }
})

for (const name of ['用户资料', '修改密码', '找回设置']) {
  test(name + ' focus boundary, genuine backdrop, escape and close', async (t) => {
    const { page, origin } = await shell(t, { user: 'fixture' })
    await page.goto(origin)
    const box = await show(page, name)
    if (name === '修改密码') await active(field(page, '当前密码'))
    const first = button(box, '关闭' + name)
    const last = button(
      box,
      { 用户资料: '清除本设备界面数据', 修改密码: '取消', 找回设置: '保存找回设置' }[name],
    )
    await first.focus()
    await page.keyboard.press('Shift+Tab')
    await active(last)
    await page.keyboard.press('Tab')
    await active(first)
    if (name === '用户资料') {
      page.once('dialog', (d) => d.dismiss())
      await last.click()
      // CHECK profile-dialog
      assert.equal(await box.getByRole('status').count(), 0)
    }
    await first.press('Escape')
    await box.waitFor({ state: 'detached' })
    await show(page, name)
    await first.click()
    await box.waitFor({ state: 'detached' })
    await show(page, name)
    const b = await box.boundingBox()
    await page.mouse.move(b.x + 16, b.y + 16)
    await page.mouse.down()
    await page.mouse.move(10, 10)
    await page.mouse.up()
    assert.ok(await box.isVisible())
    await page.mouse.click(10, 10)
    await box.waitFor({ state: 'detached' })
  })
}

test('authenticated password changes validate and reload via either control', async (t) => {
  const { page, origin, workspace, calls } = await shell(t, { user: 'fixture' })
  await page.goto(origin)
  for (const how of ['click', 'enter']) {
    const box = await show(page, '修改密码')
    await fillPass(page)
    const confirm = field(page, '确认新密码')
    await confirm.fill('fixture-other-long')
    await confirm.press('Enter')
    await box
      .getByRole('alert')
      .filter({ hasText: /不一致/ })
      .waitFor()
    const before = calls.filter((c) => c === 'POST auth/password').length
    await confirm.fill('fixture-next-value')
    if (how === 'click') await button(box, '修改密码').click()
    else await confirm.press('Enter')
    await box.waitFor({ state: 'detached' })
    await workspace.waitFor()
    // CHECK password-dialog
    assert.equal(calls.filter((c) => c === 'POST auth/password').length, before + 1)
  }
})

test('mandatory change supports Enter, including original remember choice', async (t) => {
  const { page, origin, workspace } = await shell(t, { initial: true })
  await page.goto(origin)
  await field(page, '用户名').fill('fixture')
  await field(page, '密码').fill('fixture-previous')
  await field(page, /保持登录/).check()
  await button(page, '登录').click()
  await fillPass(page)
  const sent = page.waitForRequest('**/auth/password')
  await field(page, '确认新密码').press('Enter')
  // CHECK first-password
  assert.equal((await sent).postDataJSON().remember, true)
  await workspace.waitFor()
})

test('password change expires without binding stale identity', async (t) => {
  const { page, origin, state, login } = await shell(t, { user: 'fixture' })
  await page.goto(origin)
  await show(page, '修改密码')
  await fillPass(page)
  await page.route('**/auth/password', (r) => {
    state.user = null
    return r.fulfill({ status: 401, json: { detail: 'fixture expired' } })
  })
  await field(page, '确认新密码').press('Enter')
  // CHECK password-expired
  await login.waitFor()
})

test('user recovery choices, credential replacement, select, copy and rejection', async (t) => {
  const { page, origin, state } = await shell(t, { user: 'fixture' })
  await page.goto(origin)
  const box = await show(page, '找回设置')
  const how = field(box, '找回方式')
  const answer = field(box, '找回答案')
  const save = button(box, '保存找回设置')
  await box.getByText(/当前方式 未设置/).waitFor()
  for (const mode of ['question', 'both', 'code']) {
    await how.selectOption(mode)
    if (mode !== 'code') {
      const question = field(box, '辅助问题')
      assert.ok(await question.locator('option').first().isDisabled())
      for (const value of ['imaginary-place', 'imaginary-character', 'personal-phrase']) {
        await question.selectOption(value)
        assert.equal(await question.inputValue(), value)
      }
      await answer.fill('synthetic memorable phrase')
    }
    const sent = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/recovery-settings'))
    if (mode === 'both') await answer.press('Enter')
    else await save.click()
    const body = (await sent).postDataJSON()
    // CHECK recovery-settings
    assert.equal(body.method, mode)
    assert.equal('answer' in body, mode !== 'code')
    await box.getByRole('status').waitFor()
    assert.equal(state.method, mode)
    if (mode !== 'code') assert.equal(await answer.inputValue(), '')
    if (mode === 'question') assert.equal(await field(box, '恢复码').count(), 0)
    else {
      const out = field(box, '恢复码')
      await out.focus()
      assert.ok(await out.evaluate((el) => el.selectionStart === 0 && el.selectionEnd === el.value.length))
      await button(box, '复制恢复码').click()
      await button(box, '已复制').waitFor()
      assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'synthetic-personal-code')
    }
  }
  await how.selectOption('question')
  await answer.fill('synthetic memorable phrase')
  await page.route('**/auth/recovery-settings', (r) =>
    r.fulfill({ status: 400, json: { detail: 'fixture refused' } }),
  )
  await save.click()
  await box.getByRole('alert').filter({ hasText: 'fixture refused' }).waitFor()
  // CHECK recovery-errors
  assert.equal(await answer.inputValue(), '')
  assert.equal(await field(box, '恢复码').count(), 0)
})
