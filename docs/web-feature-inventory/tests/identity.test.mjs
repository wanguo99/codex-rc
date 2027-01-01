import { test, assert, shell, button, field } from './harness.mjs'

const failRead = (page) =>
  page.route(
    '**/api/v2/auth/session',
    (r) => r.fulfill({ status: 400, json: { detail: 'fixture read rejected' } }),
    { times: 1 },
  )
const online = (page) => page.evaluate(() => window.dispatchEvent(new Event('online')))

for (const method of ['click', 'online']) {
  test('anonymous identity retry by ' + method, async (t) => {
    const { page, origin, login } = await shell(t)
    await failRead(page)
    await page.goto(origin)
    const retry = button(page, '重新读取登录状态')
    await retry.waitFor()
    if (method === 'online') await online(page)
    else await retry.click()
    // CHECK auth-retry auth-online
    await login.waitFor()
    assert.equal(await retry.count(), 0)
  })
}

test('leaving sign in clears the secret, then Tab and Enter submit the visible choice', async (t) => {
  const { page, origin, state, workspace } = await shell(t)
  await page.goto(origin)
  const pass = field(page, '密码')
  await pass.fill('fixture-previous')
  await button(page, '显示密码').click()
  await button(page, '忘记密码').click()
  await button(page, '返回登录').click()
  // CHECK password-reset
  assert.equal(await pass.inputValue(), '')
  assert.equal(await pass.getAttribute('type'), 'password')
  await field(page, '用户名').fill('  fixture-user ')
  await pass.fill('fixture-next')
  await field(page, /保持登录/).check()
  await field(page, /保持登录/).uncheck()
  await pass.press('Enter')
  await workspace.waitFor()
  // CHECK auth-enter
  assert.equal(state.user, 'fixture-user')
  assert.equal(state.remember, false)
})

test('bfcache cover and explicit reconnect after failed foreground validation', async (t) => {
  const { page, origin, workspace } = await shell(t, { user: 'fixture' })
  await page.goto(origin)
  await workspace.waitFor()
  const cover = () => page.locator('#app').evaluate((el) => [el.inert, el.style.visibility])
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true })))
  // CHECK page-cache
  assert.deepEqual(await cover(), [true, 'hidden'])
  const checked = page.waitForResponse('**/api/v2/auth/session')
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })))
  await checked
  await workspace.waitFor()
  assert.deepEqual(await cover(), [false, ''])
  await failRead(page)
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await button(page, '重新连接').click()
  // CHECK recheck
  await workspace.waitFor()
  assert.deepEqual(await cover(), [false, ''])
  assert.equal(await button(page, '重新连接').count(), 0)
})

test('storage fallback broadcasts invalidation across pages', async (t) => {
  const { page, origin, workspace, login } = await shell(t, { user: 'fixture' })
  await page
    .context()
    .addInitScript(() => Object.defineProperty(window, 'BroadcastChannel', { value: undefined }))
  const peer = await page.context().newPage()
  await page.goto(origin)
  await workspace.waitFor()
  await peer.goto(origin)
  await button(peer, /用户账户菜单$/).click()
  await peer.getByRole('menuitem', { name: '退出登录' }).click()
  // CHECK storage-login
  await login.waitFor()
  assert.equal(await workspace.count(), 0)
  assert.ok(await peer.evaluate(() => localStorage.getItem('codex-rc.login') !== null))
})

test('manual logout status check is read only', async (t) => {
  const { page, origin, calls, state, login } = await shell(t, {
    user: 'fixture',
    initial: true,
    loseLogout: true,
  })
  await page.goto(origin)
  await button(page, '退出登录').click()
  await page.getByText(/原设备仍已登录/).waitFor()
  state.user = null
  await button(page, '核对登录状态').click()
  await login.waitFor()
  // CHECK logout-check
  assert.equal(calls.filter((k) => k === 'POST auth/logout').length, 1)
})
