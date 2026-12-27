import { test, assert, shell, button, field, active } from './harness.mjs'

const endpoint = { address: '192.0.2.33', port: 2222, linuxUser: 'fixture', label: 'fixture-label' }
const pending = { ...endpoint, id: 'p', label: '待办夹具' }
async function open(t, policy = {}, hold = false) {
  const { page: p, origin } = await shell(t, { user: 'fixture' })
  const sent = [],
    gated = Promise.withResolvers(),
    release = Promise.withResolvers()
  const data = { policy: { selfService: true, canRememberPassword: true, ...policy } }
  const reads = []
  await p.route(
    '**/api/v2/{enrollment-policy,approved-bindings,environment-requests,enroll-ssh}',
    async (r) => {
      const req = r.request()
      const name = new URL(req.url()).pathname.split('/').at(-1)
      if (req.method() === 'POST') {
        sent.push(req.postDataJSON())
        gated.resolve()
        if (hold) await release.promise
        return r.fulfill({ json: { state: 'offline', targetId: 'example' } })
      }
      reads.push(name)
      if (name === 'enrollment-policy') return r.fulfill({ json: data.policy })
      return r.fulfill({
        json: {
          items:
            name === 'environment-requests'
              ? [pending]
              : [
                  { ...endpoint, id: 'claimable', label: '核准夹具', hostFingerprint: 'synthetic-one' },
                  {
                    ...endpoint,
                    id: 'claimed',
                    label: '已绑定夹具',
                    hostFingerprint: 'synthetic-two',
                    targetId: 'bound',
                  },
                ],
        },
      })
    },
  )
  await p.goto(origin)
  await button(p, '连接管理').click()
  const panel = p.getByRole('dialog', { name: '连接管理' })
  const add = button(panel, '添加 Codex 设备')
  await panel.locator('.enrollment-toggle:enabled').waitFor()
  const form = p.getByRole('dialog', { name: '新增 SSH 连接' })
  return {
    p,
    panel,
    add,
    form,
    sent,
    reads,
    data,
    gated,
    release,
    address: field(form, '主机 IP'),
    user: field(form, 'SSH 用户名'),
    pass: field(form, 'SSH 密码'),
    port: field(form, 'SSH 端口'),
    label: field(form, '连接名称'),
    method: form.getByLabel('SSH 认证方式'),
    key: field(form, 'OpenSSH Ed25519 私钥'),
    phrase: field(form, '私钥解密口令（可选）'),
  }
}

test('approval filtering, pending row states and default Linux registration path', async (t) => {
  const { panel, form, add, reads, data, user, address } = await open(t, { selfService: false })
  const rows = panel.locator('.enrollment-row')
  // CHECK proof-early-enroll-reads
  assert.deepEqual([...reads].sort(), ['approved-bindings', 'enrollment-policy', 'environment-requests'])
  // CHECK proof-early-enroll-assigned
  assert.equal(await rows.count(), 2)
  assert.equal(await panel.getByText('已绑定夹具').count(), 0)
  assert.match(await rows.last().innerText(), /核准夹具\s+fixture@192\.0\.2\.33 · 2222\s+synthetic-one/)
  // CHECK proof-early-enroll-approval
  assert.match(await rows.first().innerText(), /待办夹具\s+待核准 · fixture@192\.0\.2\.33 · 2222/)
  await add.click()
  const socket = field(form, 'Codex Socket 绝对路径')
  // CHECK proof-early-enroll-socket
  assert.deepEqual(await socket.evaluate((el) => [el.required, el.maxLength, el.readOnly]), [
    true,
    107,
    false,
  ])
  assert.ok(await socket.isVisible())
  await address.fill(endpoint.address)
  await user.fill('invalid user')
  assert.equal(await socket.inputValue(), '')
  await user.fill('fixture')
  assert.ok((await socket.inputValue()).endsWith('/app-server-control.sock'))
  await button(form, '取消').click()
  data.policy = { selfService: true, directOnly: true }
  await button(panel, '刷新连接列表').click()
  await button(panel, '使用 SSH 连接').waitFor()
  // CHECK proof-early-enroll-ready
  assert.equal(await rows.count(), 1)
  assert.match(await rows.first().innerText(), /待办夹具\s+待连接 · fixture@192\.0\.2\.33 · 2222/)
})

test('direct enrollment reads only the current trimmed fields, drops the draft as soon as sent and locks the fieldset', async (t) => {
  const fx = await open(t, {}, true)
  const { p, add, form, panel, address, user, label, port, pass, key, phrase, method, sent, gated, release } =
    fx
  const advanced = form.locator('summary')
  const remember = field(form, /记住 SSH 密码/)
  await add.click()
  const attrs = (input) => input.evaluate((e) => [e.required, e.maxLength, e.autocapitalize, e.spellcheck])
  // CHECK proof-early-enroll-host-fields
  assert.deepEqual(await attrs(address), [true, 45, 'none', false])
  assert.deepEqual(await attrs(user), [true, 64, 'none', false])
  await address.fill('  ' + endpoint.address + '  ')
  await user.fill('  ' + endpoint.linuxUser + '  ')
  await advanced.click()
  // CHECK proof-early-enroll-settings
  assert.deepEqual(await port.evaluate((e) => [e.value, e.min, e.max]), ['22', '1', '65535'])
  await port.fill(String(endpoint.port))
  assert.deepEqual(await label.evaluate((e) => [e.required, e.maxLength]), [true, 120])
  await label.fill('  ' + endpoint.label + '  ')
  await advanced.click()
  await advanced.click()
  assert.equal(await label.inputValue(), endpoint.label)
  assert.equal(await port.inputValue(), String(endpoint.port))
  // CHECK proof-early-enroll-pass
  assert.deepEqual(await pass.evaluate((e) => [e.type, e.required, e.maxLength, e.autocomplete]), [
    'password',
    true,
    1024,
    'off',
  ])
  await remember.check()
  await method.selectOption('private_key')
  // CHECK proof-early-enroll-key
  assert.deepEqual(await key.evaluate((e) => [e.required, e.maxLength, e.autocomplete, e.spellcheck]), [
    true,
    16384,
    'off',
    false,
  ])
  assert.deepEqual(await phrase.evaluate((e) => [e.required, e.maxLength, e.autocomplete]), [
    false,
    1024,
    'off',
  ])
  assert.equal(await remember.count(), 0)
  await key.fill('synthetic-typed-placeholder')
  try {
    await button(form, '验证并连接').click()
    await gated.promise
    // CHECK proof-early-enroll-inflight
    assert.ok(await user.isDisabled())
    assert.ok(await button(form, '取消').isDisabled())
    assert.equal(await key.inputValue(), '')
    const { credential, ...body } = sent[0]
    // CHECK proof-early-enroll-body
    assert.deepEqual(body, endpoint)
    // CHECK proof-early-enroll-empty-phrase
    assert.deepEqual(
      { ...credential, operationId: !!credential.operationId },
      {
        privateKey: 'synthetic-typed-placeholder',
        method: 'private_key',
        operationId: true,
        passphrase: null,
      },
    )
  } finally {
    release.resolve()
  }
  await panel.getByText('已添加连接，请在连接管理中查看状态。').waitFor()
  await add.click()
  // CHECK proof-early-enroll-reset
  assert.deepEqual(
    await Promise.all([address, user, port, label, method, pass].map((el) => el.inputValue())),
    ['', '', '22', '', 'password', ''],
  )
  assert.ok(!(await remember.isChecked()))
  await button(form, '取消').click()
  await active(add)
  assert.equal(sent.length, 1)
})

test('a new endpoint clears all staged key inputs; repeated and superseded reads keep the latest selection', async (t) => {
  const { p, add, form, address, user, port, method, key, phrase, sent } = await open(t)
  await add.click()
  await form.locator('summary').click()
  await method.selectOption('private_key')
  for (const [input, v] of [
    [address, endpoint.address],
    [user, endpoint.linuxUser],
    [port, '2222'],
  ]) {
    await key.fill('synthetic-entry')
    await phrase.fill('synthetic-input')
    await input.fill(v)
    // CHECK proof-early-enroll-credentials-cleared
    assert.deepEqual([await key.inputValue(), await phrase.inputValue()], ['', ''])
  }
  const file = field(form, '上传私钥文件')
  const upload = (text) =>
    file.setInputFiles({ name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.from(text) })
  await p.evaluate(() => {
    const read = File.prototype.text
    File.prototype.text = function () {
      File.prototype.text = read
      return new Promise((resolve) => {
        window.finishOld = () => resolve('synthetic-old')
      })
    }
  })
  await upload('delayed')
  for (let i = 0; i < 2; i++) {
    await key.fill('synthetic-original')
    await upload('synthetic-current')
    await p.waitForFunction(
      () => document.querySelector('#ssh-enrollment textarea').value === 'synthetic-current',
    )
    // CHECK proof-early-enroll-reselect
    assert.equal(await file.inputValue(), '')
  }
  await p.evaluate(() => window.finishOld())
  // CHECK proof-early-enroll-old-file
  assert.equal(await key.inputValue(), 'synthetic-current')
  assert.deepEqual(sent, [])
})
