// The stock connection panel talks to a real disposable HTTPS service.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'

let stage = 'input'
async function probe() {
  const { url, password, ssh, fingerprint, staleDisconnect, connectDetails, cardReconnect, recoveryPolicy, approval } = await json(process.stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && port !== '7002')
  if (!approval) {
    assert.equal(ssh.address, '127.0.0.1')
    assert.ok(ssh.port >= 1024 && ssh.port !== 7002)
  }
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    const writes = []
    const recoveryHook = {}
    let blocked = false
    let target = ''
    await context.route('**/*', async (route) => {
      const request = route.request()
      const dest = new URL(request.url())
      const method = request.method()
      if (dest.origin === url) {
        if (method === 'GET') return route.continue()
        if (
          (method === 'POST' && dest.pathname === '/api/v2/auth/login') ||
          (method === 'POST' && !approval && dest.pathname === '/api/v2/enroll-ssh') ||
          (method === 'POST' && approval?.claim && dest.pathname === '/api/v2/targets') ||
          (method === 'POST' && approval?.claim === 'request' && dest.pathname === '/api/v2/environment-requests') ||
          (connectDetails && method === 'POST' && target && dest.pathname === '/api/v2/targets/' + target + '/connect') ||
          (cardReconnect && method === 'POST' && target && dest.pathname === '/api/v2/targets/' + target + '/reconnect') ||
          (cardReconnect && method === 'DELETE' && target && dest.pathname === '/api/v2/targets/' + target + '/saved-password') ||
          (recoveryPolicy && method === 'POST' && target && dest.pathname === '/api/v2/targets/' + target + '/recovery') ||
          ((staleDisconnect || connectDetails || cardReconnect || recoveryPolicy) && method === 'POST' && target && dest.pathname === '/api/v2/targets/' + target + '/disconnect') ||
          (target && ['DELETE', 'PATCH'].includes(method) && dest.pathname === '/api/v2/targets/' + target)
        ) {
          if (recoveryPolicy && dest.pathname.endsWith('/recovery')) await recoveryHook.beforeWrite?.()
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
    if (approval) {
      stage = 'read approved bindings'
      const read = replied('/approved-bindings', 'GET')
      const policy = replied('/enrollment-policy', 'GET')
      await button(page, '连接管理').click()
      const { items } = await (await read).json()
      assert.equal((await (await policy).json()).directOnly, approval.direct)
      assert.equal(items.length, 1)
      assert.equal(items[0].id, approval.id)
      assert.equal(items[0].hostFingerprint, fingerprint)
      assert.equal(items[0].targetId, null)
      await panel.locator('.enrollment-toggle:enabled').waitFor()
      stage = 'approval visibility'
      const add = button(panel, '添加已核准连接')
      if (approval.direct) {
        assert.equal(await add.count(), 0)
        assert.equal(await panel.getByText(fingerprint, { exact: true }).count(), 0)
      } else {
        await panel.getByText(fingerprint, { exact: true }).waitFor()
        await add.waitFor()
      }
      assert.deepEqual(writes, ['POST'])
      if (approval.claim) {
        stage = 'claim via ' + approval.claim
        const claim = replied('/api/v2/targets', 'POST')
        if (approval.claim === 'request') {
          await button(panel, '添加 Codex 设备').click()
          await form.getByLabel('主机 IP').fill(items[0].address)
          await form.getByLabel('SSH 用户名').fill(items[0].linuxUser)
          await form.getByLabel('SSH 端口').fill(String(items[0].port))
          await form.getByLabel('Codex Socket 绝对路径').fill(items[0].socketPath)
          const request = replied('/environment-requests', 'POST')
          await button(form, '提交登记').click()
          assert.equal((await (await request).json()).approvalId, approval.id)
        } else {
          await add.click()
        }
        stage = 'claim response'
        const response = await claim
        assert.deepEqual(response.request().postDataJSON(), { approvalId: approval.id })
        assert.equal(response.status(), 200)
        const result = await response.json()
        assert.equal(result.connectionState, 'offline')
        assert.equal(result.lastVerifiedAt, null)
        stage = 'claimed device appears offline'
        const card = panel.locator('[data-environment-id="' + result.id + '"]')
        await card.locator('.device-state[data-state=offline]').waitFor()
        await add.waitFor({ state: 'detached' })
        assert.equal(writes.length, approval.claim === 'request' ? 3 : 2)
      }
      assert.equal(blocked, false)
      assert.deepEqual(errors, [])
      return
    }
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
    stage = 'validate enrollment fields'
    assert.equal(await form.locator('input:invalid').count(), 0)
    assert.equal(await remember.isChecked(), true)
    assert.ok((await secret.inputValue()) === ssh.credential.password)
    stage = 'dispatch enrollment'
    const pending = page.waitForRequest((request) =>
      request.url().endsWith('/enroll-ssh') && request.method() === 'POST',
    )
    await button(form, '验证并连接').click()
    const sent = await pending
    stage = 'enrollment response'
    const accepted = await sent.response()
    assert.ok(accepted)
    assert.equal(accepted.status(), 201)
    const original = await accepted.json()
    target = original.targetId
    assert.equal(original.state, 'online')
    assert.equal(original.binding.hostFingerprint, fingerprint)
    const row = panel.locator('[data-environment-id="' + target + '"]')
    stage = 'refresh and view'
    await row.locator('.device-state[data-state=online]').waitFor()
    if (recoveryPolicy) {
      const { configureRecovery } = await import('./rust_recovery_policy_browser.mjs')
      await configureRecovery({ recoveryHook, row, original, writes, button, dialog, replied, step: (value) => { stage = value } })
      assert.equal(blocked, false)
      assert.deepEqual(errors, [])
      return
    }
    if (cardReconnect) {
      const { reconnectCard } = await import('./rust_reconnect_browser.mjs')
      await reconnectCard({ page, row, target, writes, button, dialog, replied, step: (value) => { stage = value } })
      assert.equal(blocked, false)
      assert.deepEqual(errors, [])
      return
    }
    if (connectDetails) {
      stage = 'detail connection'
      const { detailConnection } = await import('./rust_connect_browser.mjs')
      await detailConnection({ row, target, writes, button, dialog, replied, step: (value) => { stage = value } })
      assert.equal(blocked, false)
      assert.deepEqual(errors, [])
      return
    }
    if (staleDisconnect) {
      stage = 'stale disconnect confirmation'
      const { staleConfirmation } = await import('./rust_disconnect_browser.mjs')
      await staleConfirmation({ page, url, row, ssh, accepted, original, writes, button, dialog, replied, step: (value) => { stage = value } })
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
