// Real pinned Linux discovery on both services. Only the final browser-facing
// state is controlled in the second case, after the service has responded.
import assert from 'node:assert/strict'
import {
  api,
  button,
  field,
  fixture,
  pair,
  login,
  origin,
  password,
  check,
  secret,
  syntheticSSH,
} from './registry_fixture.mjs'
import { dialog, hidden, list, once } from './ssh_detail.mjs'
const enroll = api + 'enroll-ssh'
const discover = api + 'ssh-host-check'
const policy = api + 'enrollment-policy'
const attempts = new Set()
let allow

async function run(page, writes, activate) {
  await page.addInitScript(() => {
    const send = window.fetch
    window.fetch = async function (input, init) {
      const response = await send.call(this, input, init)
      if (String(input).endsWith('/enroll-ssh') && response.ok && window.delayState) {
        const value = await response.json()
        if (value.state !== 'online') throw new Error('Expected synthetic fixture online')
        window.transformed = true
        return Response.json({ ...value, state: 'connecting' }, { status: response.status })
      }
      return response
    }
  })
  await page.goto(origin)
  const initial = once(page, list)
  const who = await login(page, 'admin', password, activate)
  assert.ok(!(await (await initial).json()).items.length)
  const [settings] = await Promise.all([once(page, policy), activate(button(page, '添加 Codex 设备'))])
  const options = await settings.json()
  assert.ok(options.selfService && options.windowsAvailable && !options.firstUseAvailable)
  const panel = dialog(page, '连接管理')
  const form = dialog(page, '新增 SSH 连接')
  const address = field(form, '主机 IP')
  const user = field(form, 'SSH 用户名')
  const input = field(form, 'SSH 密码')
  const submit = button(form, '验证并连接')

  async function fill(target) {
    assert.ok(target.address === '127.0.0.1' && target.port > 1024 && target.password)
    await address.fill(target.address)
    await user.fill(target.user)
    await activate(form.locator('summary'))
    await field(form, 'SSH 端口').fill(String(target.port))
    await field(form, '连接名称').fill(target.label)
  }
  async function connect(target, valid, keyboard) {
    const value = valid ? target.password : secret()
    await input.fill(value)
    const start = writes.length
    let inspected = false,
      sent = false
    allow = (r) => {
      if (r.method() !== 'POST' || ![enroll, discover].includes(r.url())) return false
      const b = r.postDataJSON()
      if (b.address !== target.address || b.port !== target.port || b.linuxUser !== target.user) return false
      if (r.url() === discover) {
        if (inspected || Object.keys(b).length !== 3) return false
        inspected = true
        return true
      }
      const c = b.credential
      if (
        !inspected ||
        sent ||
        b.label !== target.label ||
        b.confirmationId ||
        c.method !== 'password' ||
        c.password !== value ||
        c.remember !== false ||
        !c.operationId ||
        attempts.has(c.operationId)
      )
        return false
      attempts.add(c.operationId)
      sent = true
      return true
    }
    const [probe, reply] = await Promise.all([
      once(page, discover, 'POST'),
      once(page, enroll, 'POST'),
      keyboard ? input.press('Enter') : activate(submit),
    ])
    const platform = await probe.json()
    check(
      'W05-042',
      probe.ok() &&
        inspected &&
        writes[start] === discover &&
        (await probe.request().headerValue('x-rc-device')) === who.deviceId,
      '已启用平台检查，只提交地址、端口与用户，检查中无凭据、名称和路径',
    )
    check(
      'W05-043',
      platform.sshPlatform === 'linux' &&
        !platform.confirmationId &&
        !platform.fingerprint &&
        sent &&
        writes[start + 1] === enroll &&
        !(await dialog(page, '确认 SSH 主机').count()),
      '预置回环主机返回 Linux，直接进入 Linux 验证，未请求首次信任',
    )
    return reply
  }
  const [first, second] = syntheticSSH
  await fill(first)
  const failure = await connect(first, false, false)
  await form.getByRole('alert').waitFor()
  assert.ok(
    !failure.ok() &&
      !(await input.inputValue()) &&
      (await user.inputValue()) === first.user &&
      (await address.inputValue()) === first.address &&
      !(await submit.isDisabled()),
  )
  const retry = await connect(first, true, true)
  await hidden(form)
  await panel.getByText('设备已就绪。').waitFor()
  check(
    'W05-049',
    retry.status() === 201 && (await retry.json()).state === 'online' && attempts.size === 2,
    '一次性隔离凭据被拒后保留端点并清空密码，重新填入本次正确凭据回车，使用新操作号成功',
  )
  await activate(button(panel, '添加 Codex 设备'))
  await fill(second)
  await page.evaluate(() => {
    window.delayState = true
  })
  const result = await connect(second, true, false)
  await hidden(form)
  await panel.getByText('已添加连接，请在连接管理中查看状态。').waitFor()
  check(
    'W05-050',
    result.status() === 201 &&
      (await result.json()).state === 'online' &&
      (await page.evaluate(() => window.transformed)) &&
      !(await panel.getByText('设备已就绪。').count()) &&
      attempts.size === 3,
    '受控浏览器分支。隔离服务真实返回在线后只在浏览器交付连接中状态，提示查看管理，不显示可用会话快捷入口',
  )
}
await pair(() => fixture(false, run, (r) => !!allow && allow(r)))
