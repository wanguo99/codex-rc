// The stock connection panel talks to a real disposable HTTPS service.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'

let stage = 'input'
async function probe() {
  const { url, password, ssh, fingerprint, staleDisconnect } = await json(process.stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && port !== '7002')
  assert.equal(ssh.address, '127.0.0.1')
  assert.ok(ssh.port >= 1024 && ssh.port !== 7002)
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    const writes = []
    let blocked = false
    let target = ''
    await context.route('**/*', async (route) => {
      const request = route.request()
      const dest = new URL(request.url())
      const method = request.method()
      if (dest.origin === url) {
        if (method === 'GET') return route.continue()
        if (
          (method === 'POST' && ['/api/v2/auth/login', '/api/v2/enroll-ssh'].includes(dest.pathname)) ||
          (staleDisconnect && method === 'POST' && target && dest.pathname === '/api/v2/targets/' + target + '/disconnect') ||
          (target && ['DELETE', 'PATCH'].includes(method) && dest.pathname === '/api/v2/targets/' + target)
        ) {
          writes.push(method)
          return route.continue()
        }
      }
      blocked = true
      return route.abort()
    })
    await context.routeWebSocket(
      (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
      (ws) => {
        blocked = true
        return ws.close()
      },
    )
    const page = await context.newPage()
    const errors = []
    page.on('pageerror', (error) => errors.push(error.name))
    page.setDefaultTimeout(10000)
    const button = (scope, name) => scope.getByRole('button', { name, exact: true })
    const dialog = (name) => page.getByRole('dialog', { name, exact: true })
    const replied = (end, method) =>
      page.waitForResponse((r) => r.url().endsWith(end) && r.request().method() === method)
    stage = 'login'
    await page.goto(url + '/login')
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await page.locator('button[type=submit]').click()
    const panel = dialog('连接管理')
    const form = dialog('新增 SSH 连接')
    await button(page, '连接管理').click()
    stage = 'enrollment form'
    await button(panel, '添加 Codex 设备').click()
    await form.getByLabel('主机 IP').fill(ssh.address)
    await form.getByLabel('SSH 用户名').fill(ssh.linuxUser || ssh.macosUser)
    await form.getByText('高级设置', { exact: true }).click()
    const secret = form.getByLabel('SSH 密码', { exact: true })
    const remember = form.getByLabel(/记住 SSH 密码/)
    // Switching endpoints must clear both the previous secret and its consent.
    await secret.fill(ssh.credential.password)
    await remember.check()
    await form.getByLabel('SSH 端口').fill(String(ssh.port))
    assert.equal(await secret.inputValue(), '')
    assert.equal(await remember.isChecked(), false)
    await form.getByLabel('连接名称').fill('Fixture first')
    await secret.fill(ssh.credential.password)
    await remember.check()
    stage = 'enroll'
    const enrolled = replied('/enroll-ssh', 'POST')
    await button(form, '验证并连接').click()
    stage = 'enrollment response'
    const accepted = await enrolled
    assert.equal(accepted.status(), 201)
    const original = await accepted.json()
    target = original.targetId
    assert.equal(original.state, 'online')
    assert.equal(original.binding.hostFingerprint, fingerprint)
    const row = panel.locator('[data-environment-id="' + target + '"]')
    stage = 'refresh and view'
    await row.locator('.device-state[data-state=online]').waitFor()
    if (staleDisconnect) {
      stage = 'stale disconnect confirmation'
      const { staleConfirmation } = await import('./rust_disconnect_browser.mjs')
      await staleConfirmation({ page, url, row, ssh, accepted, original, writes, button, dialog, replied })
      assert.equal(blocked, false)
      assert.deepEqual(errors, [])
      return
    }
    const refresh = replied('/enrollment-policy', 'GET')
    await button(panel, '刷新连接列表').click()
    assert.ok((await refresh).ok())
    await button(row, '查看会话').click()
    await panel.waitFor({ state: 'detached' })
    await button(page, '连接管理').click()
    await button(row, '详情').click()
    const details = dialog('连接详情')
    await details.getByText(fingerprint).waitFor()
    await button(details, '忘记密码').waitFor()
    stage = 'rename'
    await button(details, '改名').click()
    await details.getByLabel('连接显示名').fill('Fixture second')
    const renamed = replied('/targets/' + target, 'PATCH')
    await button(details, '保存名称').click()
    assert.ok((await renamed).ok())
    await button(details, '关闭连接详情').click()
    await row.getByText('Fixture second', { exact: true }).first().waitFor()
    const read = replied('/targets/' + target + '/status', 'GET')
    await button(row, '详情').click()
    assert.equal((await (await read).json()).connectionEpoch, original.connectionEpoch)
    stage = 'cancel removal'
    const remove = button(details, '移除连接')
    page.once('dialog', (box) => box.dismiss())
    await remove.click()
    assert.ok(await details.isVisible())
    assert.deepEqual(writes, ['POST', 'POST', 'PATCH'])
    stage = 'confirm removal'
    const removed = replied('/targets/' + target, 'DELETE')
    page.once('dialog', (box) => box.accept())
    await remove.click()
    assert.ok((await removed).ok())
    await row.waitFor({ state: 'detached' })
    assert.deepEqual(writes, ['POST', 'POST', 'PATCH', 'DELETE'])
    assert.equal(blocked, false)
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}

probe().catch((error) => {
  console.error('Connection panel check failed at ' + stage + ' (' + error.name + ')')
  process.exitCode = 1
})
