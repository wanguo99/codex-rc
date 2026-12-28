// Only the explicitly synthetic fixture process can supply an endpoint.
import assert from 'node:assert/strict'
import {
  api,
  button,
  field,
  fixture,
  pair,
  mode,
  login,
  origin,
  password,
  check,
  syntheticSSH,
} from './registry_fixture.mjs'
import { dialog, hidden, once } from './ssh_detail.mjs'
const inspect = api + 'ssh-host-check'
const operations = new Set()
const confirmations = new Set()
const rust = mode === 'rust'

async function exercise(touch) {
  let allow
  await fixture(
    touch,
    async (page, writes, activate) => {
      const [linux, windows, preset] = syntheticSSH
      const target = touch || rust ? linux : windows
      const loginAsMobile = touch && !rust
      await page.goto(origin)
      const who = await login(
        page,
        loginAsMobile ? 'paired-mobile' : 'admin',
        loginAsMobile ? linux.temporaryLogin : password,
        activate,
      )
      await activate(button(page, '添加 Codex 设备'))
      const panel = dialog(page, '连接管理')
      const dialogForm = dialog(page, '新增 SSH 连接')
      const form = page.locator('#ssh-enrollment')
      const confirm = dialog(page, '确认 SSH 主机')
      const passwordField = field(form, 'SSH 密码')
      const verify = button(dialogForm, '验证并连接')
      const trust = button(confirm, '信任并连接')
      async function fill(item) {
        assert.ok(item.address && item.user && item.password)
        await field(form, '主机 IP').fill(item.address)
        await field(form, 'SSH 用户名').fill(item.user)
        if (item.port !== 22) {
          assert.ok(rust && item.address === '127.0.0.1' && item.port > 1024)
          await activate(form.locator('summary'))
          await field(form, 'SSH 端口').fill(String(item.port))
        }
        await passwordField.fill(item.password)
      }
      async function challenge(item, enter = false) {
        let seen = false
        allow = (r) => {
          if (seen || r.method() !== 'POST' || r.url() !== inspect) return false
          const body = r.postDataJSON()
          seen =
            Object.keys(body).length === 3 &&
            body.address === item.address &&
            body.port === item.port &&
            body.linuxUser === item.user
          return seen
        }
        const [res] = await Promise.all([
          once(page, inspect, 'POST'),
          enter ? passwordField.press('Enter') : activate(verify),
        ])
        const data = await res.json()
        assert.ok(seen && (await res.request().headerValue('x-rc-device')) === who.deviceId)
        if (rust) {
          await form.getByRole('alert').waitFor()
          check(
            touch ? 'W05-091' : 'W05-042',
            res.status() === 403 &&
              writes.length === 2 &&
              !(await confirm.count()) &&
              (await passwordField.inputValue()) === item.password,
            'Rust 仅收到端点核对并在非授权回环端口前拒绝，未发送凭据、登记或实际连接',
          )
          return
        }
        await confirm.waitFor()
        assert.ok(res.ok() && data.confirmationId && !confirmations.has(data.confirmationId))
        confirmations.add(data.confirmationId)
        const fingerprint = await confirm.locator('.fingerprint').innerText()
        check(
          touch ? 'W05-091' : 'W05-042',
          fingerprint === data.fingerprint && data.sshPlatform === item.platform && writes.at(-1) === inspect,
          '仅发送三项端点信息，服务返回独立确认号与核验指纹，等待明确选择',
        )
        check(
          'W05-054',
          fingerprint === item.fingerprint &&
            (await confirm.innerText()).includes(item.address + ':' + item.port) &&
            (await trust.isEnabled()),
          '主机确认框的地址、端口和 Ed25519 指纹与源夹具一致',
        )
        const isWindows = item.platform === 'windows'
        check(
          isWindows ? 'W05-056' : 'W05-055',
          (await confirm.innerText()).includes(isWindows ? 'Windows 原生' : 'Linux') &&
            !(await confirm.locator('select').count()),
          '服务根据合成版本标识识别平台，确认框无需手动选择',
        )
        return data.confirmationId
      }
      await fill(target)
      if (rust) return challenge(target)
      for (const gesture of touch ? ['cancel', 'mask'] : ['cancel', 'escape', 'mask']) {
        await challenge(target)
        const count = writes.length
        if (gesture === 'cancel') await activate(button(confirm, '取消'))
        else if (gesture === 'escape') await page.keyboard.press('Escape')
        else {
          const outside = page.locator('.modal-scrim').filter({ has: confirm })
          const position = { x: 2, y: 2 }
          if (touch) await outside.tap({ position })
          else await outside.click({ position })
        }
        await hidden(confirm)
        const id =
          gesture === 'cancel'
            ? touch
              ? 'W05-092'
              : 'W05-062'
            : gesture === 'escape'
              ? 'W05-063'
              : touch
                ? 'W05-093'
                : 'W05-064'
        check(
          id,
          (await dialogForm.isVisible()) &&
            writes.length === count &&
            (await passwordField.inputValue()) === target.password &&
            (await verify.isEnabled()),
          { cancel: '取消按钮', escape: 'Escape', mask: '触发遮罩' }[gesture] +
            '仅关闭本轮确认，保留表单输入，本轮未送出凭据',
        )
      }

      async function accept(item, token) {
        const isWindows = item.platform === 'windows'
        const url = api + (isWindows ? 'enroll-windows-ssh' : 'enroll-ssh')
        let seen = false,
          checked = !!token
        allow = (r) => {
          if (r.method() !== 'POST' || seen) return false
          if (r.url() === inspect && !checked) {
            const b = r.postDataJSON()
            checked =
              Object.keys(b).length === 3 &&
              b.address === item.address &&
              b.port === item.port &&
              b.linuxUser === item.user
            return checked
          }
          if (r.url() !== url || !checked) return false
          const b = r.postDataJSON()
          const proof = b.credential
          if (
            b.address !== item.address ||
            b.port !== item.port ||
            b.confirmationId !== token ||
            b[isWindows ? 'windowsUser' : 'linuxUser'] !== item.user ||
            b[isWindows ? 'linuxUser' : 'windowsUser'] !== undefined ||
            proof.method !== 'password' ||
            proof.password !== item.password ||
            proof.remember !== false ||
            !proof.operationId ||
            operations.has(proof.operationId)
          )
            return false
          operations.add(proof.operationId)
          seen = true
          return true
        }
        const [res] = await Promise.all([once(page, url, 'POST'), activate(token ? trust : verify)])
        const body = await res.json()
        await hidden(form)
        await panel.getByText('设备已就绪。').waitFor()
        const ok =
          seen &&
          res.status() === 201 &&
          body.state === 'online' &&
          body.binding.hostFingerprint === item.fingerprint &&
          body.binding.linuxUser === item.user &&
          (body.binding.sshPlatform ?? 'linux') === item.platform
        if (token)
          check(
            isWindows ? 'W05-061' : 'W05-060',
            ok && body.connectionEpoch,
            '仅对当次确认编号与平台提交本次凭据，服务核对后返回在线代次和匹配指纹',
          )
        check(
          touch ? 'W05-094' : token ? 'W05-047' : 'W05-045',
          ok &&
            (await res.request().headerValue('x-rc-device')) === who.deviceId &&
            !(await passwordField.count()),
          (touch
            ? '手机确认 Linux 主机'
            : token
              ? '口令回车后确认 Windows 主机'
              : '点击验证预置 Windows 端点') + '，仅发送对应平台用户名，用户明确提交后清除表单并提示已就绪',
        )
      }
      await accept(target, await challenge(target, !touch))
      if (!touch) {
        await activate(button(panel, '添加 Codex 设备'))
        await fill(preset)
        await accept(preset)
      }
    },
    (r) => !!allow && allow(r),
  )
}
await pair(async () => {
  await exercise(false)
  await exercise(true)
})
