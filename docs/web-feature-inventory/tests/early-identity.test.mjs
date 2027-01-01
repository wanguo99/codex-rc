import { test, assert, shell, button, field, active } from './harness.mjs'

const lock = 'codex-rc.logout.v1.central'
const stored = (page) => page.evaluate((k) => sessionStorage.getItem(k), lock)

test('login waits with the visible form, then retries a failed identity read only', async (t) => {
  const { page, origin, calls, workspace } = await shell(t)
  await page.goto(origin)
  const name = field(page, '用户名')
  const password = field(page, '密码')
  const submit = button(page, '登录')
  await submit.click()
  // CHECK early-blank-name
  await active(name)
  await name.fill('fixture')
  await submit.click()
  // CHECK early-blank-password
  await active(password)
  assert.ok(!calls.includes('POST auth/login'))
  await password.fill('fixture')
  await button(page, '显示密码').click()
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route('**/api/v2/auth/login', async (r) => {
    seen.resolve()
    await release.promise
    await r.fallback()
  })
  await page.route(
    '**/api/v2/auth/session',
    (r) => r.fulfill({ status: 400, json: { detail: 'fixture error' } }),
    { times: 1 },
  )
  await name.press('Enter')
  await seen.promise
  try {
    // CHECK early-login-username
    assert.ok(await submit.isDisabled())
    assert.equal(await password.getAttribute('type'), 'password')
    assert.ok(await password.isVisible())
    await submit.evaluate((b) => b.form.requestSubmit())
  } finally {
    release.resolve()
  }
  await button(page, '重新读取登录状态').click()
  await workspace.waitFor()
  // CHECK early-retry-after-login
  assert.equal(calls.filter((v) => v === 'POST auth/login').length, 1)
})

test('ignore invalid saved logout data and keep logout locked when storage cannot persist', async (t) => {
  const { page, origin, login, state, calls } = await shell(t, { user: 'fixture', initial: true })
  await page.addInitScript((key) => {
    sessionStorage.setItem(key, JSON.stringify({ mode: 'central', device: ' ' }))
    const original = Storage.prototype.setItem
    Storage.prototype.setItem = function (k, v) {
      if (k === key) throw new DOMException('Fixture', 'QuotaExceededError')
      return original.call(this, k, v)
    }
  }, lock)
  await page.goto(origin)
  // CHECK early-invalid-lock
  await button(page, '退出登录').waitFor()
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  let writes = 0
  await page.route('**/api/v2/auth/logout', async (r) => {
    writes++
    seen.resolve()
    await release.promise
    await r.fulfill({ json: { authenticated: true } })
  })
  const check = button(page, '核对登录状态')
  const retry = button(page, '重试退出')
  const reads = () => calls.filter((v) => v === 'GET auth/session').length
  const before = reads()
  await button(page, '退出登录').click()
  await seen.promise
  try {
    // CHECK early-lock-memory
    await page.getByText('正在退出原设备。').waitFor()
    assert.equal(JSON.parse(await stored(page)).device, ' ')
    assert.ok(await check.isDisabled())
    assert.ok(await retry.isDisabled())
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    // CHECK early-lock-busy
    assert.equal(reads(), before)
    state.session = { deviceId: null }
  } finally {
    release.resolve()
  }
  await page.getByText(/退出结果未确认/).waitFor()
  // CHECK early-lock-malformed
  assert.equal(reads(), before + 1)
  assert.ok(await check.isEnabled())
  assert.ok(await retry.isEnabled())
  state.session = {}
  await check.click()
  await page.getByText(/原设备仍已登录/).waitFor()
  // CHECK early-lock-still-active
  assert.equal(writes, 1)
  state.user = 'other'
  await check.click()
  await button(page, '继续使用当前身份').waitFor()
  // CHECK early-lock-replaced
  assert.equal(await retry.count(), 0)
  assert.equal(await check.count(), 0)
  state.user = null
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await login.waitFor()
  // CHECK early-lock-ended
  assert.equal(await stored(page), null)
  assert.equal(writes, 1)
})
