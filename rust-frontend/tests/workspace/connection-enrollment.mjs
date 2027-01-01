import assert from 'node:assert/strict'
import test from 'node:test'
import { loggedIn } from './logged-in.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const field = (root, name) => root.getByLabel(name, { exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const endpoint = { address: '192.0.2.18', linuxUser: 'ssh-fixture', port: 22 }
const pending = { ...endpoint, label: 'sample', socketPath: '/fixture/control.sock', id: 'request' }
const proof = { confirmationId: 'fixture-confirmation', fingerprint: 'SHA256:' + 'a'.repeat(43) }
const stub = { headers: { 'X-RC-Stub': 'true' } }

async function manager(page, policy = { selfService: true, firstUseAvailable: true }) {
  page.setDefaultTimeout(8000)
  await page.route('**/api/v2/enrollment-policy', (route) => route.fulfill({ json: policy }))
  await button(page, '连接管理').click()
  const panel = dialog(page, '连接管理')
  const form = dialog(page, '新增 SSH 连接')
  const add = button(panel, '添加 Codex 设备')
  const host = dialog(page, '确认 SSH 主机')
  const connect = button(form, '验证并连接')
  async function fill() {
    await add.click()
    await field(form, '主机 IP').fill(endpoint.address)
    await field(form, 'SSH 用户名').fill(endpoint.linuxUser)
  }
  return { panel, form, host, add, fill, connect }
}
const enrollmentWrites = (page) => {
  const paths = []
  page.on('request', (request) => {
    const url = new URL(request.url()).pathname
    if (request.method() !== 'GET' && /\/enroll-(windows-)?ssh$/.test(url)) paths.push(url.split('/').at(-1))
  })
  return paths
}

test('W05-003–010/038–041: manual registration, pending cancellation and exact approval claim', () =>
  loggedIn(async ({ page }) => {
    const registrations = []
    const claims = []
    let requests = []
    await page.route('**/api/v2/approved-bindings', (route) =>
      route.fulfill({
        json: {
          items: [
            {
              ...pending,
              id: 'free',
              label: 'available',
              hostFingerprint: proof.fingerprint,
              targetId: null,
            },
            {
              ...pending,
              id: 'taken',
              label: 'claimed',
              hostFingerprint: proof.fingerprint,
              targetId: 'assigned',
            },
          ],
        },
      }),
    )
    await page.route('**/api/v2/environment-requests', (route) => {
      const request = route.request()
      if (request.method() === 'GET') return route.fulfill({ json: { items: requests } })
      registrations.push(request.postDataJSON())
      requests = [pending]
      return route.fulfill({
        json:
          registrations.length === 1
            ? { requestId: pending.id, approvalId: null }
            : { requestId: null, approvalId: 'selected' },
      })
    })
    await page.route('**/api/v2/environment-requests/request', (route) => {
      requests = []
      return route.fulfill({ json: { accepted: route.request().method() === 'DELETE' } })
    })
    await page.route('**/api/v2/targets', (route) => {
      const req = route.request()
      if (req.method() !== 'POST') return route.fallback()
      claims.push(req.postDataJSON())
      if (claims.length === 1) return route.fulfill({ json: { id: 'target' } })
      return route.fulfill({ json: {}, ...stub })
    })
    const writes = enrollmentWrites(page)
    const { panel, form, fill } = await manager(page, { selfService: false })
    await panel.getByText('available', { exact: true }).waitFor()
    assert.equal(await panel.getByText('claimed', { exact: true }).count(), 0)
    await fill()
    assert.equal(await field(form, 'SSH 密码').count(), 0)
    const label = field(form, '连接名称')
    const socket = field(form, 'Codex Socket 绝对路径')
    assert.equal(await label.inputValue(), endpoint.linuxUser + '@' + endpoint.address)
    assert.equal(
      await socket.inputValue(),
      '/home/ssh-fixture/.codex/app-server-control/app-server-control.sock',
    )
    await label.fill('sample')
    await socket.fill(pending.socketPath)
    await label.press('Enter')
    await button(panel, '取消登记').waitFor()
    assert.match(await panel.innerText(), /登记申请已提交/)
    assert.deepEqual(registrations, [{ ...endpoint, label: 'sample', socketPath: pending.socketPath }])
    assert.equal(claims.length, 0)
    await button(panel, '取消登记').click()
    await button(panel, '取消登记').waitFor({ state: 'detached' })
    await fill()
    await button(form, '提交登记').click()
    await form.waitFor({ state: 'detached' })
    assert.deepEqual(claims, [{ approvalId: 'selected' }])
    await button(panel, '添加已核准连接').click()
    await panel.getByRole('alert').filter({ hasText: '暂不支持' }).waitFor()
    assert.deepEqual(claims, [{ approvalId: 'selected' }, { approvalId: 'free' }])
    assert.deepEqual(writes, [])
  }))

test('W05-042/049/054: malformed host receipts, refusals and placeholders never dispatch credentials', () =>
  loggedIn(async ({ page }) => {
    const checks = []
    const replies = [
      { json: { sshPlatform: 'linux', confirmationId: 'without-fingerprint' } },
      { json: { sshPlatform: 'windows', fingerprint: 'without-id' } },
      { json: { sshPlatform: 'unknown' } },
      { json: { sshPlatform: 'linux' }, ...stub },
      { status: 403, json: { detail: '主机被拒绝' } },
    ]
    await page.route('**/api/v2/ssh-host-check', (route) => {
      checks.push(route.request().postDataJSON())
      return route.fulfill(replies[checks.length - 1])
    })
    const writes = enrollmentWrites(page)
    const { form, fill, host, connect } = await manager(page)
    await fill()
    for (const hint of ['核对', '核对', '核对', '暂不支持', '主机被拒绝']) {
      await field(form, 'SSH 密码').fill('synthetic-unsubmitted')
      const completed = page.waitForResponse('**/api/v2/ssh-host-check')
      await connect.click()
      await completed
      await form.getByRole('alert').filter({ hasText: hint }).waitFor()
      assert.equal(await host.count(), 0)
      assert.equal(await field(form, '主机 IP').inputValue(), endpoint.address)
    }
    assert.deepEqual(
      checks,
      replies.map(() => endpoint),
    )
    assert.deepEqual(writes, [])
  }))

test('W05-015/016/028–037/078: stale file reads and method changes cannot restore old credentials', () =>
  loggedIn(async ({ page }) => {
    const { form, fill } = await manager(page, { selfService: true, canRememberPassword: true })
    await fill()
    const mode = form.getByLabel('SSH 认证方式')
    const remember = field(form, '记住 SSH 密码（加密保存）')
    const password = field(form, 'SSH 密码')
    const file = field(form, '上传私钥文件')
    const key = field(form, 'OpenSSH Ed25519 私钥')
    await remember.check()
    await password.fill('synthetic-draft')
    await mode.selectOption('private_key')
    await page.evaluate(() => {
      const text = File.prototype.text
      File.prototype.text = function () {
        if (this.name !== 'late') return text.call(this)
        return new Promise((resolve) => {
          window.finishFile = () => resolve('late-key')
        })
      }
    })
    const choose = (name, buffer) => file.setInputFiles({ name, mimeType: 'text/plain', buffer })
    await choose('oversized', Buffer.alloc(16385))
    await form.getByRole('alert').filter({ hasText: '16 KB' }).waitFor()
    assert.ok(!(await file.inputValue()))
    await choose('late', Buffer.from('synthetic'))
    await key.fill('manual')
    await page.evaluate(() => window.finishFile())
    assert.ok((await key.inputValue()) === 'manual')
    await choose('fresh', Buffer.from('replacement'))
    await page.waitForFunction(
      () => document.querySelector('#ssh-enrollment textarea')?.value === 'replacement',
    )
    assert.ok((await key.inputValue()) === 'replacement')
    assert.equal(await form.getByRole('alert').count(), 0)
    await field(form, '私钥解密口令（可选）').fill('synthetic-passphrase')
    await mode.selectOption('password')
    assert.ok(!(await password.inputValue()))
    assert.equal(await remember.isChecked(), true)
    await mode.selectOption('private_key')
    assert.ok(!(await key.inputValue()))
    assert.ok(!(await field(form, '私钥解密口令（可选）').inputValue()))
    await mode.selectOption('password')
    for (const [name, value] of [
      ['主机 IP', '192.0.2.19'],
      ['SSH 用户名', 'changed'],
    ]) {
      await remember.check()
      await password.fill('synthetic-draft')
      await field(form, name).fill(value)
      assert.equal(await remember.isChecked(), false)
      assert.ok(!(await password.inputValue()))
    }
  }))

test('W05-045/048/049/050/061: inspect fixed host, reject mismatched binding and allow explicit retry', () =>
  loggedIn(async ({ page }) => {
    const writes = enrollmentWrites(page)
    const shapes = []
    await page.route('**/api/v2/ssh-host-check', (route) =>
      route.fulfill({ json: { ...proof, sshPlatform: 'windows' } }),
    )
    await page.route('**/api/v2/enroll-windows-ssh', (route) => {
      const body = route.request().postDataJSON()
      shapes.push({
        keys: Object.keys(body).sort(),
        credential: Object.keys(body.credential).sort(),
        username: body.windowsUser,
        id: body.confirmationId,
      })
      const first = shapes.length === 1
      return route.fulfill({
        json: {
          targetId: 'confirmed',
          state: first ? 'online' : 'offline',
          operationId: body.credential.operationId,
          binding: {
            ...endpoint,
            targetId: 'confirmed',
            sshPlatform: 'windows',
            hostFingerprint: first ? 'mismatched' : proof.fingerprint,
          },
        },
      })
    })
    const { form, panel, host, fill, connect } = await manager(page)
    await fill()
    await form.getByLabel('SSH 认证方式').selectOption('private_key')
    for (let i = 0; i < 2; i++) {
      await field(form, 'OpenSSH Ed25519 私钥').fill('synthetic-key')
      await connect.click()
      await host.waitFor()
      assert.match(await host.innerText(), /Windows 原生/)
      assert.equal(await host.locator('.fingerprint').innerText(), proof.fingerprint)
      assert.equal(writes.length, i)
      await button(host, '信任并连接').click()
      if (!i) {
        await form.getByRole('alert').filter({ hasText: '核对' }).waitFor()
        assert.ok(!(await field(form, 'OpenSSH Ed25519 私钥').inputValue()))
      }
    }
    await form.waitFor({ state: 'detached' })
    assert.match(await panel.innerText(), /已添加连接，请在连接管理中查看状态/)
    assert.equal(await panel.getByText('设备已就绪。').count(), 0)
    assert.deepEqual(writes, ['enroll-windows-ssh', 'enroll-windows-ssh'])
    for (const shape of shapes)
      assert.deepEqual(shape, {
        keys: ['address', 'confirmationId', 'credential', 'label', 'port', 'windowsUser'],
        credential: ['method', 'operationId', 'passphrase', 'privateKey'],
        username: endpoint.linuxUser,
        id: proof.confirmationId,
      })
  }))

test('W05-005/074/077/101: placeholder requests and failed refresh do not replace a verified policy', () =>
  loggedIn(async ({ page }) => {
    await page.route('**/api/v2/environment-requests', (route) =>
      route.fulfill({ ...stub, json: { items: [] } }),
    )
    await page.route('**/api/v2/approved-bindings', (route) =>
      route.fulfill({
        json: { items: [{ ...pending, targetId: null, hostFingerprint: proof.fingerprint }] },
      }),
    )
    const { add, panel } = await manager(page, { selfService: true, directOnly: true })
    await panel.getByText('当前服务暂不支持读取登记申请。').waitFor()
    assert.equal(await add.isEnabled(), true)
    assert.equal(await button(panel, '添加已核准连接').count(), 0)
    await page.route('**/api/v2/enrollment-policy', (route) =>
      route.fulfill({ status: 403, json: { detail: '读取策略受限' } }),
    )
    await button(panel, '刷新连接列表').click()
    await panel.getByRole('alert').filter({ hasText: '读取策略受限' }).waitFor()
    assert.equal(await add.isEnabled(), true)
    assert.equal(await panel.getByText('当前服务暂不支持读取登记申请。').count(), 1)
  }))

test('W05-098–100: closing a host inspection prevents the late identity from opening any dialog', () =>
  loggedIn(async ({ page }) => {
    const writes = enrollmentWrites(page)
    const { form, host, fill, connect, add } = await manager(page)
    await page.evaluate(() => {
      const fetch = window.fetch.bind(window)
      window.fetch = (url, init) => {
        if (!String(url).endsWith('/ssh-host-check')) return fetch(url, init)
        return new Promise((resolve) => {
          window.heldInspection = {
            signal: init.signal,
            release: () =>
              resolve(Response.json({ sshPlatform: 'linux', confirmationId: 'late', fingerprint: 'late' })),
          }
        })
      }
    })
    for (const exit of ['button', 'keyboard', 'backdrop']) {
      await fill()
      await field(form, 'SSH 密码').fill('synthetic-unsubmitted')
      await connect.click()
      await page.waitForFunction(() => !!window.heldInspection)
      assert.equal(await button(form, '取消').isDisabled(), true)
      const close = button(form, '关闭新增连接')
      if (exit === 'button') await close.click()
      else if (exit === 'keyboard') await close.press('Escape')
      else
        await page
          .locator('.modal-scrim')
          .filter({ has: form })
          .click({ position: { x: 2, y: 2 } })
      await form.waitFor({ state: 'detached' })
      assert.equal(await page.evaluate(() => window.heldInspection.signal.aborted), true)
      assert.equal(await page.locator('.enrollment-notice').count(), 0)
      await add.click()
      await page.evaluate(async () => {
        window.heldInspection.release()
        window.heldInspection = null
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      assert.equal(await host.count(), 0)
      assert.equal(await field(form, '主机 IP').inputValue(), '')
      assert.ok(!(await field(form, 'SSH 密码').inputValue()))
      assert.equal(await field(form, 'SSH 用户名').isEnabled(), true)
      await button(form, '取消').click()
    }
    assert.deepEqual(writes, [])
  }))

test('W05-074/075/077: a missing initial policy refreshes targets before manual policy retries', () =>
  loggedIn(async ({ page }) => {
    let policies = 0
    let targets = 0
    await page.route('**/api/v2/enrollment-policy', (route) => {
      policies++
      if (policies === 1) return route.fulfill({ status: 404, json: { detail: '策略不可用' } })
      if (policies === 2) return route.fulfill({ status: 403, json: { detail: '读取受限' } })
      return route.fulfill({ json: { selfService: true } })
    })
    await page.route('**/api/v2/targets', (route) => {
      targets++
      return route.fallback()
    })
    await button(page, '连接管理').click()
    const panel = dialog(page, '连接管理')
    const add = button(panel, '添加 Codex 设备')
    const refresh = button(panel, '刷新连接列表')
    await add.waitFor()
    await panel.getByRole('article').first().waitFor()
    assert.equal(policies, 1)
    assert.ok(targets >= 2)
    assert.equal(await panel.getByRole('alert').count(), 0)
    assert.equal(await add.isDisabled(), true)
    await refresh.click()
    await panel.getByRole('alert').filter({ hasText: '读取受限' }).waitFor()
    assert.equal(await add.isDisabled(), true)
    await refresh.click()
    await panel.getByRole('heading', { name: 'SSH 连接', exact: true }).waitFor()
    assert.equal(await add.isEnabled(), true)
    assert.equal(policies, 3)
  }))

test('W05-051: an online status without a verified binding never publishes a ready device', () =>
  loggedIn(async ({ page }) => {
    const writes = enrollmentWrites(page)
    const { form, panel, fill, connect } = await manager(page, { selfService: true })
    await page.route('**/api/v2/enroll-ssh', (route) => {
      const { credential } = route.request().postDataJSON()
      return route.fulfill({
        status: 201,
        json: {
          state: 'online',
          targetId: 'unverified',
          operationId: credential.operationId,
          catalogEmpty: true,
        },
      })
    })
    await fill()
    await field(form, 'SSH 密码').fill('synthetic-once')
    await connect.click()
    const alert = form.getByRole('alert')
    const ready = panel.getByText('设备已就绪。')
    await alert.or(ready).waitFor()
    assert.equal(await ready.count(), 0)
    assert.match(await alert.innerText(), /核对/)
    assert.equal(await field(form, 'SSH 密码').inputValue(), '')
    assert.equal(await field(form, '主机 IP').inputValue(), endpoint.address)
    assert.deepEqual(writes, ['enroll-ssh'])
  }))

test('W05-051: canonical IPv6 may differ in spelling, never in host, platform or request owner', () =>
  loggedIn(async ({ page }) => {
    const { form, panel, fill, connect } = await manager(page, { selfService: true })
    let attempts = 0
    await page.route('**/api/v2/enroll-ssh', (route) => {
      const { credential } = route.request().postDataJSON()
      attempts++
      return route.fulfill({
        status: 201,
        json: {
          state: 'online',
          targetId: 'ipv6',
          operationId: attempts === 3 ? 'unexpected' : credential.operationId,
          binding: {
            ...endpoint,
            targetId: 'ipv6',
            address: attempts === 1 ? '2001:db8::2' : '2001:db8::1',
            sshPlatform: attempts === 2 ? 'windows' : 'linux',
            hostFingerprint: 'test-pin',
          },
        },
      })
    })
    await fill()
    await field(form, '主机 IP').fill('2001:0db8:0:0:0:0:0:1')
    for (let i = 1; i <= 4; i++) {
      await field(form, 'SSH 密码').fill('synthetic-once')
      const response = page.waitForResponse('**/api/v2/enroll-ssh')
      await connect.click()
      await response
      if (i < 4) {
        await form.getByRole('alert').filter({ hasText: '核对' }).waitFor()
        assert.equal(await panel.getByText('设备已就绪。').count(), 0)
      } else await panel.getByText('设备已就绪。').waitFor()
      assert.equal(attempts, i)
    }
  }))
