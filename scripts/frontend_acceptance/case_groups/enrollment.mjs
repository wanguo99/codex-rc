import { check } from './check.mjs'
const field = (root, name) => root.getByLabel(name, { exact: true })
const button = (root, name) => root.getByRole('button', { name, exact: true })
const active = (el) => el.evaluate((node) => document.activeElement === node)
const paths = (writes) => writes.map((item) => item.path)

export async function directPolicy(panel, writes) {
  check(
    'W05-005',
    [
      await button(panel, '添加已核准连接').count(),
      await button(panel, '使用 SSH 连接').isVisible(),
      writes.length,
    ],
    [0, true, 0],
  )
}

const pending = new WeakMap()
export async function watchClaim(panel) {
  const page = panel.page()
  let submitted = false
  const signals = ['targets', 'environment-requests', 'approved-bindings', 'enrollment-policy'].map((name) =>
    page
      .waitForRequest((req) => {
        const path = new URL(req.url()).pathname
        if (req.method() === 'POST' && path === '/api/v2/targets') submitted = true
        return submitted && req.method() === 'GET' && path === '/api/v2/' + name
      })
      .then(
        () => true,
        () => false,
      ),
  )
  pending.set(panel, Promise.all(signals))
}
export async function approved(panel, writes, id) {
  check(
    'W05-009',
    [writes.length, writes[0], await pending.get(panel), await button(panel, '添加已核准连接').count()],
    [1, { path: 'targets', value: { approvalId: id } }, [true, true, true, true], 0],
  )
}
export async function accepted(panel, writes, endpoint, socket) {
  check('W05-039', writes[0], {
    path: 'environment-requests',
    value: { ...endpoint, label: 'fixture@' + endpoint.address, socketPath: socket },
  })
  check(
    'W05-040',
    [paths(writes), writes[1].value, await pending.get(panel)],
    [['environment-requests', 'targets'], { approvalId: 'from-request' }, [true, true, true, true]],
  )
}

export async function endpointProof(address, label, body, endpoint, credential, key) {
  check(
    'W05-011',
    [
      await address.evaluate((el) => [el.required, el.maxLength, el.autocapitalize, el.spellcheck]),
      body.address,
    ],
    [[true, 45, 'none', false], endpoint.address],
  )
  check(
    'W05-024',
    [await label.evaluate((el) => [el.required, el.maxLength]), body.label],
    [[true, 120], endpoint.label],
  )
  check(
    'W05-034',
    [
      await key.evaluate((el) => [
        el.required,
        el.maxLength,
        el.autocomplete,
        el.spellcheck,
        el.value.length,
      ]),
      credential.method,
      credential.privateKey === 'synthetic-typed-placeholder',
    ],
    [[true, 16384, 'off', false, 0], 'private_key', true],
  )
}
const cleared = new WeakMap()
export async function credentialSet(form, input, port, password, remember) {
  cleared.set(form, [input === port, (await password.inputValue()).length > 0, await remember.isChecked()])
}
export async function changedEndpoint(form, input, port, password, remember, label) {
  const id = input === port ? 'W05-017' : 'W05-016'
  check(
    id,
    [
      cleared.get(form),
      (await password.inputValue()).length,
      await remember.isChecked(),
      await label.inputValue(),
    ],
    [[input === port, true, true], 0, false, 'fixture-custom'],
  )
}
export async function privateCleared(input, address, port, key, phrase, sent) {
  if (input === address) return
  const id = input === port ? 'W05-017' : 'W05-016'
  check(id, [(await key.inputValue()).length, (await phrase.inputValue()).length, sent.length], [0, 0, 0])
}
export async function automaticLabel(label, endpoint) {
  check('W05-013', await label.inputValue(), 'fixture@' + endpoint.address)
}
export async function platform(form, type, pass) {
  check(
    'W05-018',
    [await type.inputValue(), (await pass.inputValue()).length, await form.getByRole('alert').count()],
    ['windows', 0, 0],
  )
  check(
    'W05-022',
    [
      await type.inputValue(),
      await button(form, '验证并连接').isVisible(),
      await field(form, 'Codex Socket 绝对路径').count(),
    ],
    ['windows', true, 0],
  )
}
export async function windows(via, writes, endpoint) {
  const id = via === 'click' ? 'W05-045' : 'W05-047'
  const { path, value } = writes.at(-1)
  check(
    id,
    [
      path,
      value.windowsUser,
      value.address,
      value.port,
      'linuxUser' in value,
      'socketPath' in value,
      !!value.credential.operationId,
      writes.length,
    ],
    [
      'enroll-windows-ssh',
      endpoint.linuxUser,
      endpoint.address,
      22,
      false,
      false,
      true,
      via === 'click' ? 1 : 2,
    ],
  )
}
export async function linux(writes, endpoint) {
  const { path, value } = writes[0]
  check(
    'W05-046',
    [
      path,
      value.linuxUser,
      value.address,
      value.port,
      value.credential.method,
      !!value.credential.operationId,
      'windowsUser' in value,
      writes.length,
    ],
    ['enroll-ssh', endpoint.linuxUser, endpoint.address, 22, 'private_key', true, false, 1],
  )
}
export async function detectedHost(confirm, posts, i, endpoint) {
  const [id, label] = i === 0 ? ['W05-055', 'Linux'] : ['W05-056', 'Windows 原生']
  check(
    id,
    [
      await confirm.getByText('目标系统 · ' + label, { exact: true }).isVisible(),
      await confirm.getByRole('combobox').count(),
      await button(confirm, '信任并连接').isEnabled(),
      posts[i],
    ],
    [true, 0, true, ['ssh-host-check', endpoint]],
  )
}
export async function hostCycle(prompt, cancel, forward) {
  const id = forward ? 'W05-065' : 'W05-066'
  const target = forward ? cancel : button(prompt, '信任并连接')
  check(
    id,
    [
      await active(target),
      await target.isEnabled(),
      await prompt.evaluate((el) => el.contains(document.activeElement)),
    ],
    [true, true, true],
  )
}
export async function cancelledHost(detected, prompt, form, writes) {
  const id = detected === 'linux' ? 'W05-063' : 'W05-064'
  check(
    id,
    [
      await prompt.count(),
      await form.isVisible(),
      (await field(form, 'SSH 密码').inputValue()).length > 0,
      paths(writes),
    ],
    [0, true, true, Array(detected === 'linux' ? 1 : 2).fill('ssh-host-check')],
  )
}
export async function selectedPlatform(system, trust, writes, expected) {
  const id = expected === 'linux' ? 'W05-058' : 'W05-059'
  check(
    id,
    [await system.inputValue(), await trust.isEnabled(), paths(writes)],
    [expected, true, ['ssh-host-check']],
  )
}
export async function trustedLinux(writes, endpoint, form) {
  const { value } = writes.at(-1)
  check(
    'W05-060',
    [
      paths(writes),
      value.confirmationId,
      value.linuxUser,
      'windowsUser' in value,
      !!value.credential.operationId,
      await form.count(),
    ],
    [
      ['ssh-host-check', 'ssh-host-check', 'ssh-host-check', 'enroll-ssh'],
      'confirmation-one',
      endpoint.linuxUser,
      false,
      true,
      0,
    ],
  )
}
export async function escapeForm(add, form, inputs, pass, remember, writes) {
  await add.click()
  await inputs()
  await pass.fill('synthetic cleared on close')
  await remember.check()
  await button(form, '关闭新增连接').press('Escape')
  await form.waitFor({ state: 'detached' })
  const returned = await active(add)
  await add.click()
  await form.waitFor()
  check(
    'W05-069',
    [
      returned,
      (await pass.inputValue()).length,
      await remember.isChecked(),
      await field(form, '主机 IP').inputValue(),
      await field(form, 'SSH 用户名').inputValue(),
      writes.length,
    ],
    [true, 0, false, '', '', 0],
  )
  await button(form, '取消').click()
  await form.waitFor({ state: 'detached' })
}
export async function expiredPolicy(page, login, reads) {
  check(
    'W05-076',
    [
      reads,
      await login.isVisible(),
      await page.getByRole('dialog', { name: '连接管理' }).count(),
      await page.locator('.workspace').count(),
    ],
    [1, true, 0, 0],
  )
}
export async function policyRefused(page, alert, row, add) {
  check(
    'W05-101',
    [
      await alert.isVisible(),
      await row.isVisible(),
      await add.isEnabled(),
      await page.evaluate(() => received.filter((k) => k === 'GET enrollment-policy').length),
    ],
    [true, true, true, 2],
  )
}
export async function cancelledTouch(how, form, pass, prompt, writes) {
  const id = how === 'cancel' ? 'W05-092' : 'W05-093'
  check(
    id,
    [
      await prompt.count(),
      await form.isVisible(),
      await pass.isEnabled(),
      (await pass.inputValue()) === 'fixture-only',
      writes,
    ],
    [0, true, true, true, Array(how === 'cancel' ? 1 : 2).fill('ssh-host-check')],
  )
}
const reopened = new WeakMap()
export async function openEmpty(form, method) {
  const inputs = await Promise.all(
    ['主机 IP', 'SSH 用户名', 'SSH 密码'].map(
      async (label) => (await field(form, label).inputValue()).length,
    ),
  )
  reopened.set(form, [await method.inputValue(), inputs, await form.getByLabel(/记住 SSH 密码/).isChecked()])
}
export async function closedTouch(form, how, posts) {
  const id = { close: 'W05-095', cancel: 'W05-096', backdrop: 'W05-097' }[how]
  check(
    id,
    [
      reopened.get(form),
      (await field(form, 'OpenSSH Ed25519 私钥').inputValue()).length,
      (await form.getByLabel(/私钥解密口令/).inputValue()).length,
      posts.length,
    ],
    [['password', [0, 0, 0], false], 0, 0, 0],
  )
}
const closing = new WeakMap()
export async function checkingHost(form, close) {
  closing.set(form, [
    await close.isEnabled(),
    await button(form, '取消').isDisabled(),
    (await field(form, 'SSH 密码').inputValue()).length > 0,
  ])
}
export async function checkIgnored(page, form, how) {
  const id = { button: 'W05-098', escape: 'W05-099', backdrop: 'W05-100' }[how]
  check(
    id,
    [
      closing.get(form),
      await field(form, '主机 IP').inputValue(),
      (await field(form, 'SSH 密码').inputValue()).length,
      await page.getByRole('dialog', { name: '确认 SSH 主机' }).count(),
    ],
    [[true, true, true], '', 0, 0],
  )
}
