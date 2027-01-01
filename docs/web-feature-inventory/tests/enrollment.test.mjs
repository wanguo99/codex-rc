import { test, assert, shell, button, field, active } from './harness.mjs'

const endpoint = {
  label: 'lab-machine',
  address: '192.0.2.44',
  port: 22,
  linuxUser: 'fixture',
  socketPath: '/fixture/control.sock',
}
const pending = { id: 'request-one', ...endpoint }
const approval = { id: 'approval-one', ...endpoint, hostFingerprint: 'fixture-only' }
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })

async function open(t, policy = {}, init = {}) {
  const fx = await shell(t, { user: 'fixture' })
  const { page, origin } = fx
  const data = { requests: [], bindings: [], result: { requestId: pending.id }, ...init }
  const writes = []
  await page.route(
    '**/api/v2/{enrollment-policy,approved-bindings,environment-requests,environment-requests/*,targets,ssh-host-check,enroll-ssh,enroll-windows-ssh}',
    async (route) => {
      const r = route.request()
      const path = new URL(r.url()).pathname.slice('/api/v2/'.length)
      const json = (body) => route.fulfill({ json: body })
      if (r.method() === 'GET') {
        if (path === 'enrollment-policy') return json(policy)
        if (path === 'approved-bindings') return json({ items: data.bindings })
        if (path === 'environment-requests') return json({ items: data.requests })
        return route.fallback()
      }
      const value = r.method() === 'DELETE' ? {} : r.postDataJSON()
      writes.push({ path, value })
      if (data.hold) await data.hold.promise
      if (data.error) return route.fulfill({ status: 409, json: { detail: '合成登记拒绝' } })
      if (path === 'environment-requests') {
        if (data.result.requestId) data.requests = [pending]
        return json(data.result)
      }
      if (path.startsWith('environment-requests/')) data.requests = []
      if (path === 'targets') data.bindings = []
      if (path === 'ssh-host-check')
        return json({
          sshPlatform: data.system || 'unknown',
          confirmationId: 'confirmation-one',
          fingerprint: 'example-fingerprint',
        })
      return json({ state: 'offline', targetId: 'fixture-registered' })
    },
  )
  await page.goto(origin)
  await button(page, '连接管理').click()
  const panel = dialog(page, '连接管理')
  const add = button(panel, '添加 Codex 设备')
  await panel.locator('.enrollment-toggle:enabled').waitFor()
  const form = dialog(page, '新增 SSH 连接')
  const inputs = async () => {
    await field(form, '主机 IP').fill(endpoint.address)
    await field(form, 'SSH 用户名').fill(endpoint.linuxUser)
  }
  return { ...fx, panel, add, form, inputs, data, writes }
}

test('application, wait for approval, cancel, claim, approved immediately, no secret input', async (t) => {
  const { panel, add, form, writes, inputs, data } = await open(
    t,
    { selfService: false },
    { bindings: [approval] },
  )
  await panel.getByText('fixture-only').waitFor()
  await button(panel, '添加已核准连接').click()
  await button(panel, '添加已核准连接').waitFor({ state: 'detached' })
  // CHECK enroll-request
  assert.deepEqual(writes.shift(), { path: 'targets', value: { approvalId: approval.id } })
  await add.click()
  assert.equal(await field(form, 'SSH 密码').count(), 0)
  await inputs()
  const socket = field(form, 'Codex Socket 绝对路径')
  const original = await socket.inputValue()
  assert.ok(original.includes('fixture') && original.endsWith('.sock'))
  await socket.fill(endpoint.socketPath)
  await field(form, 'SSH 用户名').fill('fixture2')
  assert.equal(await socket.inputValue(), endpoint.socketPath)
  await button(form, '使用默认路径').click()
  assert.ok((await socket.inputValue()).includes('fixture2'))
  await inputs()
  data.hold = Promise.withResolvers()
  await button(form, '提交登记').click()
  await form.getByText('正在连接设备…').waitFor()
  assert.ok(await button(form, '关闭新增连接').isDisabled())
  await form.press('Escape')
  assert.ok(await form.isVisible())
  data.hold.resolve()
  await panel.getByText(/登记申请已提交/).waitFor()
  assert.deepEqual(writes.shift(), {
    path: 'environment-requests',
    value: { ...endpoint, label: 'fixture@' + endpoint.address, socketPath: original },
  })
  await button(panel, '取消登记').click()
  await button(panel, '取消登记').waitFor({ state: 'detached' })
  assert.equal(writes.shift().path, 'environment-requests/request-one')
  data.result = { approvalId: 'from-request' }
  await add.click()
  await inputs()
  await field(form, 'SSH 用户名').press('Enter')
  await form.waitFor({ state: 'detached' })
  assert.deepEqual(
    writes.map((w) => w.path),
    ['environment-requests', 'targets'],
  )
  assert.equal(writes.at(-1).value.approvalId, 'from-request')
})

test('direct policy hides approvals but allows pending SSH enrollment', async (t) => {
  const { panel, form, writes } = await open(
    t,
    { selfService: true, directOnly: true },
    { bindings: [approval], requests: [pending] },
  )
  // CHECK enroll-policy
  assert.equal(await button(panel, '添加已核准连接').count(), 0)
  await button(panel, '使用 SSH 连接').click()
  assert.equal(await field(form, '主机 IP').inputValue(), endpoint.address)
  assert.equal(await field(form, 'SSH 用户名').inputValue(), endpoint.linuxUser)
  assert.equal(await field(form, 'SSH 密码').inputValue(), '')
  assert.equal(await field(form, /记住 SSH/).count(), 0)
  await form.getByText(/未初始化加密凭据库/).waitFor()
  assert.equal(writes.length, 0)
})

test('claim and cancellation failure remain on the panel', async (t) => {
  const { panel } = await open(t, {}, { bindings: [approval], requests: [pending], error: true })
  for (const action of ['取消登记', '添加已核准连接']) {
    await button(panel, action).click()
    // CHECK enroll-error
    await panel.getByRole('alert').filter({ hasText: '合成登记拒绝' }).waitFor()
    assert.ok(await button(panel, action).isEnabled())
  }
})

test('advanced fields, reset, focus cycle, input invalidation, backdrop and cancel', async (t) => {
  const { page, add, form, writes, inputs } = await open(t, { selfService: true, canRememberPassword: true })
  await add.click()
  const first = button(form, '关闭新增连接')
  const submit = button(form, '验证并连接')
  await first.press('Shift+Tab')
  await active(submit)
  await page.keyboard.press('Tab')
  await active(first)
  await inputs()
  const advanced = form.locator('summary')
  await advanced.click()
  const label = field(form, '连接名称')
  const port = field(form, 'SSH 端口')
  const password = field(form, 'SSH 密码')
  const remember = field(form, /记住 SSH/)
  // CHECK enroll-form
  assert.equal(await label.inputValue(), 'fixture@' + endpoint.address)
  await label.fill('fixture-custom')
  for (const [input, value] of [
    [port, '2200'],
    [field(form, 'SSH 用户名'), 'alternate'],
  ]) {
    await password.fill('fixture-value')
    await remember.check()
    await input.fill(value)
    assert.equal(await password.inputValue(), '')
    assert.ok(!(await remember.isChecked()))
    assert.equal(await label.inputValue(), 'fixture-custom')
  }
  await button(form, '使用默认名称').click()
  assert.equal(await label.inputValue(), 'alternate@' + endpoint.address)
  await advanced.click()
  assert.ok(!(await port.isVisible()))
  await button(form, '取消').click()
  await form.waitFor({ state: 'detached' })
  await add.click()
  await page.mouse.click(4, 4)
  await form.waitFor({ state: 'detached' })
  await add.click()
  await inputs()
  await password.fill('fixture-value')
  await remember.check()
  await remember.uncheck()
  await submit.click()
  await form.waitFor({ state: 'detached' })
  assert.equal(writes[0].value.credential.remember, false)
})

test('manually chosen Windows direct path, switch back to Linux and keyboard submit', async (t) => {
  const { panel, add, form, writes, inputs } = await open(t, { selfService: false, windowsAvailable: true })
  for (const via of ['click', 'enter']) {
    await add.click()
    await inputs()
    const type = field(form, '连接类型')
    await type.selectOption('windows')
    const pass = field(form, 'SSH 密码')
    await pass.fill('fixture-secret')
    await form.locator('summary').click()
    await type.selectOption('linux')
    assert.equal(await pass.count(), 0)
    await type.selectOption('windows')
    // CHECK enroll-platform
    assert.equal(await pass.inputValue(), '')
    await pass.fill('fixture-secret')
    if (via === 'click') await button(form, '验证并连接').click()
    else await pass.press('Enter')
    await form.waitFor({ state: 'detached' })
    await panel.getByText(/已添加连接/).waitFor()
    assert.equal(writes.at(-1).path, 'enroll-windows-ssh')
    assert.equal(writes.at(-1).value.windowsUser, endpoint.linuxUser)
  }
})

test('synthetic key text, oversized file, stale read and private data cleared across method changes', async (t) => {
  const { page, panel, add, form, inputs, writes } = await open(t, { selfService: true })
  await add.click()
  await inputs()
  const method = form.getByLabel('SSH 认证方式')
  const key = field(form, 'OpenSSH Ed25519 私钥')
  const file = field(form, '上传私钥文件')
  const pass = field(form, '私钥解密口令（可选）')
  const upload = (buffer) => file.setInputFiles({ name: 'sample.txt', mimeType: 'text/plain', buffer })
  await method.selectOption('private_key')
  await upload(Buffer.alloc(16385))
  await form.getByRole('alert').filter({ hasText: /16 KB/ }).waitFor()
  await page.evaluate(() => {
    const original = File.prototype.text
    File.prototype.text = function () {
      File.prototype.text = original
      return new Promise((done) => {
        window.finishRead = () => done('fixture-old')
      })
    }
  })
  await upload(Buffer.from('fixture-delayed'))
  await method.selectOption('password')
  await method.selectOption('private_key')
  await page.evaluate(() => window.finishRead())
  // CHECK stale-enroll-key
  assert.equal(await key.inputValue(), '')
  await key.fill('fixture-temporary')
  await pass.fill('fixture-phrase')
  await upload(Buffer.from('fixture-test-content'))
  await page.waitForFunction(
    () => document.querySelector('#ssh-enrollment textarea').value === 'fixture-test-content',
  )
  assert.equal(await file.inputValue(), '')
  await pass.press('Enter')
  await panel.getByText(/已添加连接/).waitFor()
  // CHECK enroll-key
  assert.equal(writes[0].path, 'enroll-ssh')
  assert.equal(writes[0].value.credential.privateKey, 'fixture-test-content')
  assert.equal(writes[0].value.credential.passphrase, 'fixture-phrase')
  assert.equal(writes[0].value.credential.method, 'private_key')
})

test('host prompt keyboard, two automatic detections, and manual Linux choice', async (t) => {
  const { page, add, form, writes, data, inputs } = await open(t, {
    selfService: true,
    firstUseAvailable: true,
  })
  await add.click()
  await inputs()
  await field(form, 'SSH 密码').fill('fixture-value')
  const submit = button(form, '验证并连接')
  const prompt = dialog(page, '确认 SSH 主机')
  for (const detected of ['linux', 'windows']) {
    data.system = detected
    await submit.click()
    await prompt.getByText(detected === 'linux' ? /目标系统 · Linux/ : /目标系统 · Windows/).waitFor()
    const cancel = button(prompt, '取消')
    await cancel.press('Shift+Tab')
    await active(button(prompt, '信任并连接'))
    await page.keyboard.press('Tab')
    await active(cancel)
    if (detected === 'linux') await page.keyboard.press('Escape')
    else await page.mouse.click(5, 5)
    await prompt.waitFor({ state: 'detached' })
    assert.ok(await form.isVisible())
    assert.ok(writes.every((w) => w.path === 'ssh-host-check'))
  }
  data.system = 'unknown'
  await submit.click()
  await prompt.getByLabel('目标系统').selectOption('linux')
  await button(prompt, '信任并连接').click()
  await form.waitFor({ state: 'detached' })
  // CHECK enroll-host
  assert.equal(writes.at(-1).path, 'enroll-ssh')
  assert.equal(writes.at(-1).value.confirmationId, 'confirmation-one')
})

test('系统探测未知时仅保留禁用的占位选项，选择系统前不验证凭据', async (t) => {
  const { page, add, form, writes, data, inputs } = await open(t, {
    selfService: true,
    firstUseAvailable: true,
  })
  await add.click()
  await inputs()
  await field(form, 'SSH 密码').fill('synthetic-input')
  data.system = 'unknown'
  await button(form, '验证并连接').click()
  const prompt = dialog(page, '确认 SSH 主机')
  const system = prompt.getByLabel('目标系统')
  const trust = button(prompt, '信任并连接')
  await system.waitFor()
  // CHECK host-prompt-placeholder
  assert.deepEqual(
    await system.evaluate((el) => [el.value, el.selectedOptions[0].text, el.selectedOptions[0].disabled]),
    ['', '未识别，请选择', true],
  )
  assert.ok(await trust.isDisabled())
  await system.press('End')
  assert.equal(await system.inputValue(), 'windows')
  await system.press('Home')
  assert.equal(await system.inputValue(), 'linux')
  assert.ok(await trust.isEnabled())
  await button(prompt, '取消').click()
  assert.deepEqual(
    writes.map((item) => item.path),
    ['ssh-host-check'],
  )
})
