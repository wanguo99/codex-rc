import { test, assert, button, field, shell, active } from './harness.mjs'

async function enrollment(t, mobile = false) {
  const { page: p, origin } = await shell(
    t,
    { user: 'fixture' },
    mobile ? { viewport: { width: 390, height: 800 }, hasTouch: true } : {},
  )
  const policy = { selfService: true, canRememberPassword: true, firstUseAvailable: true }
  const pending = {
    id: 'synthetic',
    label: 'fixture',
    linuxUser: 'fixture',
    address: '192.0.2.40',
    port: 22,
    socketPath: '/fixture/control.sock',
  }
  const writes = []
  await p.route(
    '**/api/v2/{enrollment-policy,approved-bindings,environment-requests,ssh-host-check,enroll-ssh}',
    async (r) => {
      const kind = new URL(r.request().url()).pathname.split('/').at(-1)
      if (r.request().method() === 'GET')
        return r.fulfill({
          json:
            kind === 'enrollment-policy'
              ? policy
              : { items: kind === 'environment-requests' ? [pending] : [] },
        })
      writes.push(kind)
      return r.fulfill({
        json:
          kind === 'ssh-host-check'
            ? {
                confirmationId: 'fixture-check',
                sshPlatform: 'linux',
                fingerprint: 'fixture',
              }
            : { state: 'offline', targetId: 'synthetic' },
      })
    },
  )
  await p.goto(origin)
  if (mobile) {
    await button(p, '展开导航侧栏').tap()
    await button(p, '连接管理').tap()
  } else await button(p, '连接管理').click()
  const panel = p.getByRole('dialog', { name: '连接管理', exact: true })
  const add = button(panel, '添加 Codex 设备')
  await panel.locator('.enrollment-toggle:enabled').waitFor()
  const form = p.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
  const method = form.getByLabel('SSH 认证方式')
  const remember = field(form, /记住 SSH 密码/)
  const pass = field(form, 'SSH 密码')
  const inputs = async () => {
    await field(form, '主机 IP').fill(pending.address)
    await field(form, 'SSH 用户名').fill(pending.linuxUser)
    await pass.fill('fixture-only')
  }
  return { p, panel, form, method, remember, pass, add, inputs, writes }
}

test('remember toggle and pending draft key method survive different scope changes', async (t) => {
  const { p, panel, form, method, remember, pass, add, writes, inputs } = await enrollment(t)
  await add.click()
  await inputs()
  await remember.check()
  await method.selectOption('private_key')
  assert.equal(await remember.count(), 0)
  await method.selectOption('password')
  // CHECK early-enroll-remember
  assert.ok(await remember.isChecked())
  assert.equal(await pass.inputValue(), '')
  await method.selectOption('private_key')
  const key = form.getByLabel(/OpenSSH Ed25519/)
  await key.fill('synthetic-placeholder')
  await key.press('Enter')
  // CHECK early-enroll-key-enter
  assert.ok((await key.inputValue()).includes('\n'))
  await button(form, '取消').click()
  await button(panel, '使用 SSH 连接').click()
  // CHECK early-enroll-pending
  assert.equal(await method.inputValue(), 'private_key')
  assert.equal(await key.inputValue(), '')
  await method.selectOption('password')
  assert.ok(!(await remember.isChecked()))
  await button(form, '取消').click()
  await active(add)
  assert.deepEqual(writes, [])
  const summary = form.locator('summary')
  await add.click()
  const port = field(form, 'SSH 端口')
  for (const key of ['Enter', 'Space']) {
    await summary.press(key)
    // CHECK early-enroll-advanced
    await port.waitFor()
    await summary.press(key)
    await port.waitFor({ state: 'hidden' })
  }
  await summary.press('Enter')
  await inputs()
  await port.fill('65536')
  await pass.fill('fixture-only')
  await button(form, '验证并连接').click()
  // CHECK early-enroll-port
  await active(port)
  assert.deepEqual(writes, [])
})

test('narrow layout, phone host cancellation, local value retention and new connection actions', async (t) => {
  const { p, form, pass, add, inputs, writes } = await enrollment(t, true)
  // CHECK early-enroll-mobile-add
  assert.ok((await add.boundingBox()).width >= 44)
  await add.tap()
  await form.waitFor()
  const columns = async () =>
    Math.abs(
      (await field(form, '主机 IP').boundingBox()).x - (await field(form, 'SSH 用户名').boundingBox()).x,
    ) < 2
      ? 1
      : 2
  // CHECK early-enroll-columns
  assert.equal(await columns(), 1)
  await p.setViewportSize({ width: 680, height: 820 })
  assert.equal(await columns(), 2)
  await p.setViewportSize({ width: 390, height: 800 })
  const summary = form.locator('summary')
  const port = field(form, 'SSH 端口')
  await summary.tap()
  // CHECK early-enroll-mobile-advanced
  await port.waitFor()
  await summary.tap()
  await port.waitFor({ state: 'hidden' })
  await inputs()
  const prompt = p.getByRole('dialog', { name: '确认 SSH 主机' })
  const submit = button(form, '验证并连接')
  for (const how of ['cancel', 'outside']) {
    await submit.tap()
    // CHECK early-enroll-touch-check
    await prompt.waitFor()
    if (how === 'cancel') await button(prompt, '取消').tap()
    else await p.touchscreen.tap(3, 3)
    await prompt.waitFor({ state: 'detached' })
    await form.locator('fieldset:enabled').waitFor()
    // CHECK early-enroll-touch-cancel
    assert.equal(await pass.inputValue(), 'fixture-only')
    assert.ok(writes.every((v) => v === 'ssh-host-check'))
  }
  await submit.tap()
  await button(prompt, '信任并连接').tap()
  await form.waitFor({ state: 'detached' })
  // CHECK early-enroll-touch-confirm
  assert.equal(writes.at(-1), 'enroll-ssh')
  for (const how of ['close', 'cancel', 'outside']) {
    await add.tap()
    await form.waitFor()
    if (how === 'outside') await p.touchscreen.tap(3, 3)
    else await button(form, how === 'close' ? '关闭新增连接' : '取消').tap()
    // CHECK early-enroll-touch-exit
    await form.waitFor({ state: 'detached' })
  }
})

for (const how of ['button', 'escape', 'backdrop']) {
  test('leave a pending direct enrollment through ' + how, async (t) => {
    const { p, add, form, inputs } = await enrollment(t)
    const seen = Promise.withResolvers(),
      release = Promise.withResolvers()
    await p.route('**/api/v2/ssh-host-check', async (r) => {
      seen.resolve()
      await release.promise
      await r.fulfill({ json: { sshPlatform: 'linux', confirmationId: 'fixture', fingerprint: 'fixture' } })
    })
    await add.click()
    await inputs()
    await button(form, '验证并连接').click()
    await seen.promise
    try {
      const close = button(form, '关闭新增连接')
      assert.ok(await close.isEnabled())
      assert.ok(await button(form, '取消').isDisabled())
      if (how === 'escape') await close.press('Escape')
      else if (how === 'button') await close.click()
      else await p.mouse.click(3, 3)
      // CHECK early-enroll-inflight
      await form.waitFor({ state: 'detached' })
    } finally {
      release.resolve()
    }
    await add.click()
    await form.waitFor()
    assert.equal(await field(form, '主机 IP').inputValue(), '')
    assert.equal(await p.getByRole('dialog', { name: '确认 SSH 主机' }).count(), 0)
  })
}

for (const failure of [400, 404, 401]) {
  test('enrollment policy read failure ' + failure, async (t) => {
    const { page: p, origin, login, state } = await shell(t, { user: 'fixture' })
    let reads = 0
    const seen = Promise.withResolvers(),
      release = Promise.withResolvers()
    await p.route('**/api/v2/{enrollment-policy,approved-bindings,environment-requests}', async (r) => {
      if (!r.request().url().endsWith('enrollment-policy')) return r.fulfill({ json: { items: [] } })
      reads++
      if (reads === 1) {
        if (failure === 401) state.user = null
        seen.resolve()
        if (failure === 404) await release.promise
        return r.fulfill({ status: failure, json: { detail: 'fixture policy failure' } })
      }
      return r.fulfill({ json: { selfService: true } })
    })
    let loads = 0
    await p.route('**/api/v2/targets', (r) => {
      loads++
      return r.fulfill({ json: { items: [] } })
    })
    await p.goto(origin)
    const connect = button(p, '连接管理')
    await connect.waitFor()
    await connect.click()
    await seen.promise
    if (failure === 401) {
      // CHECK early-policy-expired
      await login.waitFor()
      return
    }
    const panel = p.getByRole('dialog', { name: '连接管理' })
    const add = button(panel, '添加 Codex 设备')
    const alert = panel.getByRole('alert')
    if (failure === 400) {
      await alert.filter({ hasText: 'fixture policy failure' }).waitFor()
      // CHECK early-policy-failed
      assert.ok(await add.isDisabled())
    } else {
      await panel.locator('.environment-refresh:enabled').waitFor()
      const before = loads
      const refreshed = p.waitForResponse('**/api/v2/targets')
      release.resolve()
      await refreshed
      await panel.locator('.environment-refresh:enabled').waitFor()
      // CHECK early-policy-missing
      assert.equal(await alert.count(), 0)
      assert.ok(await add.isDisabled())
      assert.ok(loads > before)
    }
    await button(panel, '刷新连接列表').click()
    await panel.locator('.enrollment-toggle:enabled').waitFor()
    // CHECK early-policy-retry
    assert.equal(reads, 2)
    assert.equal(await alert.count(), 0)
  })
}
