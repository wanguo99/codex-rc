import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import test from 'node:test'
import { button, connectionPanel, field, saved, stub } from './connection-panel.mjs'

test('INT-016 W06-174/177 imported offline cards check status once, details recheck and manual verification clears the notice', () =>
  connectionPanel(
    async ({
      page,
      status,
      targets,
      reads,
      writes,
      open,
      card,
      details,
      credentials,
      hooks,
      verify,
      close,
    }) => {
      const hint = '导入后需验证此连接'
      const target = targets.find((row) => row.id === 'east')
      status.lastVerifiedAt = target.lastVerifiedAt = 1700000000
      status.errorCode = 'import_verification_required'
      credentials.savedPassword = saved
      await page.clock.install()
      await button(page, '连接管理').click()
      await card.getByText(hint, { exact: true }).waitFor({ timeout: 5000 })
      await page.clock.fastForward(31000)
      assert.deepEqual(reads, { status: 1, credentials: 0 })
      assert.deepEqual(writes, [])
      await Promise.all([page.waitForResponse('**/east/status'), open()])
      await details.getByText(hint, { exact: true }).waitFor()
      await button(details, '忘记密码').waitFor()
      assert.deepEqual(reads, { status: 2, credentials: 1 })
      assert.deepEqual(writes, [])
      hooks.write = ({ path, operationId }, body) => {
        assert.equal(path, '/connect')
        assert.equal(body.method, 'saved_password')
        assert.equal(body.revision, saved.revision)
        Object.assign(status, { state: 'online', errorCode: null, operationId, connectionEpoch: 'new-epoch' })
        target.connectionState = 'online'
        return { status: 202, json: status }
      }
      await verify.click()
      await details.locator('.connection-detail-state[data-state="online"]').waitFor()
      assert.equal(await details.getByText(hint).count(), 0)
      await close.click()
      assert.equal(await card.getByText(hint).count(), 0)
      assert.equal(writes.length, 1)
      assert.ok(writes[0].operationId)
    },
  ))

test('INT-016 a late offline hint cannot replace a new status or a manual disconnect', () =>
  connectionPanel(async ({ page, status, targets, writes, card, details, open, close }) => {
    status.lastVerifiedAt = targets.find((row) => row.id === 'east').lastVerifiedAt = 1700000000
    await page.evaluate((old) => {
      const fetch = window.fetch.bind(window)
      window.fetch = async (url, init) => {
        if (url === '/api/v2/targets/east/status' && !window.cardStatus) {
          window.cardStatus = init.signal
          await new Promise((resolve) => {
            window.releaseCard = resolve
          })
          return Response.json({ ...old, errorCode: 'import_verification_required' })
        }
        return fetch(url, init)
      }
    }, status)
    status.manuallyDisconnected = true
    await button(page, '连接管理').click()
    await page.waitForFunction(() => !!window.cardStatus)
    await open()
    const manual = details.getByText('已手动断开，请手动连接。')
    await manual.waitFor()
    assert.ok(await page.evaluate(() => window.cardStatus.aborted))
    await page.evaluate(() => window.releaseCard())
    await page.evaluate(() => new Promise(requestAnimationFrame))
    assert.ok(await manual.isVisible())
    await close.click()
    assert.equal(await card.getByText('导入后需验证此连接').count(), 0)
    assert.deepEqual(writes, [])
  }))

const failures = [
  ['ssh_host_identity', 'SSH 主机指纹不匹配'],
  ['ssh_authentication', 'SSH 认证失败'],
  ['ssh_connection', '无法连接 SSH 服务'],
  ['ssh_socket_unavailable', '无法打开 Codex Socket'],
  ['ssh_daemon_start_failed', '已尝试启动 Codex 共享后台'],
  ['ssh_windows_proxy_unavailable', 'Windows Codex 代理不可用'],
  ['ssh_windows_codex_unavailable', '无法运行 cmd.exe'],
  ['ssh_windows_daemon_unverified', '默认后台状态查询失败'],
  ['ssh_windows_daemon_start_failed', '已尝试启动 Windows Codex 共享后台'],
  ['ssh_windows_proxy_handshake', '通过 SSH 的代理握手失败'],
  ['codex_handshake', 'Codex Socket 握手失败'],
  ['codex_verification', '无法读取目标 Codex 会话目录'],
  ['codex_initialize_timeout', 'Codex 初始化超时'],
  ['codex_initialize_failed', 'Codex 初始化失败'],
  ['codex_catalog_timeout', '读取目录超时'],
  ['codex_catalog_rejected', '未接受会话目录查询'],
  ['codex_account_changed', '目标 Codex 账号已变化'],
  ['codex_connection_lost', 'Codex 连接已断开'],
  ['codex_recovery_exhausted', '自动重连后连接仍不稳定'],
  ['authorization_changed', '连接授权已变化'],
  ['unknown-fixture', '连接已结束，请重新验证'],
]

test('W06-056–058/062–082/143/144/147–150 distinct failure hints, SSH and daemon stages do not diagnose a conversation', () =>
  connectionPanel(async ({ page, status, open, details, reads, writes }) => {
    status.binding.sshPlatform = 'windows'
    status.errorCode = failures[0][0]
    await page.clock.install()
    await open()
    const diagnostics = details.locator('.connection-diagnostics')
    const summary = diagnostics.locator('summary')
    const values = diagnostics.locator('dd')
    await summary.click()
    assert.ok(await values.first().isVisible())
    assert.ok((await details.innerText()).includes('test@192.0.2.42 · 22 · Windows 原生'))
    assert.ok((await details.innerText()).includes('fixture-host'))
    for (const [offset, [code, hint]] of failures.entries()) {
      if (offset) {
        status.errorCode = code
        await page.clock.fastForward(10020)
      }
      await details.getByText(hint, { exact: false }).waitFor()
      assert.ok((await details.innerText()).includes(hint), code)
      const stages =
        offset < 3
          ? ['连接失败', '未检查']
          : offset < 16
            ? ['上次认证成功', '检查失败']
            : ['待核实', '连接不可用']
      assert.deepEqual(await values.allTextContents(), [...stages, '未监测', '未监测'], code)
    }
    await summary.click()
    assert.ok(await values.first().isHidden())
    for (const key of ['Enter', 'Space']) {
      await summary.press(key)
      assert.ok(await values.first().isVisible(), key)
      await summary.press(key)
      assert.ok(await values.first().isHidden(), key)
    }
    await page.setViewportSize({ width: 390, height: 710 })
    await summary.click()
    assert.ok(await values.first().isVisible())
    await summary.click()
    assert.ok(await values.first().isHidden())
    assert.ok(reads.status >= failures.length)
    assert.equal(writes.length, 0)
  }, 'failed'))

test('W06-059 conversation indicators require the currently selected target and connection epoch', () =>
  connectionPanel(async ({ page, sessionRow, open, details, status, close, writes }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.chat-heading').getByText('项目 A', { exact: true }).waitFor()
    await open()
    const diagnostics = details.locator('.connection-diagnostics')
    const values = diagnostics.locator('dd')
    await diagnostics.locator('summary').click()
    const current = await values.allTextContents()
    assert.deepEqual(current.slice(0, 2), ['已连接', '已就绪'])
    assert.match(current[2], /^(已收到实时快照|等待快照|核验中)$/)
    assert.match(current[3], /^(最近读取成功|读取中|未读取)$/)
    await close.click()
    status.connectionEpoch = 'replacement'
    status.binding.hostFingerprint = 'replacement-host'
    await open()
    await details.getByText('replacement-host').waitFor()
    await diagnostics.locator('summary').click()
    assert.deepEqual(await values.allTextContents(), ['已连接', '已就绪', '未监测', '未监测'])
    assert.equal(writes.length, 0)
  }, 'online'))

test('W06-043/047/048/166–169 only settled status changes supersede pending credential reads', () =>
  connectionPanel(async ({ page, open, status, details, targets, method, credentials, reads, writes }) => {
    const [target] = targets
    status.operationId = randomUUID()
    await page.clock.install()
    await page.evaluate(() => {
      const fetch = window.fetch.bind(window)
      window.fetch = async (url, init) => {
        if (url === '/api/v2/targets/east/credentials' && !window.initialCredentials) {
          window.initialCredentials = init.signal
          await new Promise((resolve) => {
            window.releaseCredentials = resolve
          })
          return Response.json({
            active: null,
            candidate: null,
            canRememberPassword: true,
            savedPassword: { revision: 'old' },
          })
        }
        return fetch(url, init)
      }
    })
    await open()
    await details.locator('.connection-detail-state[data-state="connecting"]').waitFor()
    await page.waitForFunction(() => !!window.initialCredentials)
    const advance = async (ms) => {
      const response = page.waitForResponse('**/targets/east/status')
      await page.clock.fastForward(ms)
      await response
    }
    status.lastVerifiedAt = target.lastVerifiedAt = 100
    await advance(780)
    await details.getByText('尚未验证').waitFor({ state: 'hidden' })
    assert.equal(await page.evaluate(() => window.initialCredentials.aborted), false)
    assert.equal(reads.credentials, 0)
    status.operationId = randomUUID()
    status.progress = 'checking'
    await advance(780)
    await details.getByText('SSH 已连接，正在检查 Codex').waitFor()
    assert.equal(await page.evaluate(() => window.initialCredentials.aborted), false)
    assert.equal(reads.credentials, 0)
    status.state = target.connectionState = 'offline'
    status.progress = null
    credentials.canRememberPassword = false
    await advance(780)
    await details.getByText('服务未初始化加密凭据库，密码不会保存。').waitFor()
    assert.ok(await page.evaluate(() => window.initialCredentials.aborted))
    await page.evaluate(() => window.releaseCredentials())
    assert.equal(await method.inputValue(), 'password')
    assert.equal(reads.credentials, 1)
    credentials.canRememberPassword = true
    credentials.savedPassword = saved
    status.operationId = randomUUID()
    await advance(10050)
    await button(details, '忘记密码').waitFor()
    assert.equal(reads.credentials, 2)
    assert.equal(await method.inputValue(), 'password')
    assert.equal(writes.length, 0)
  }, 'connecting'))

test('W06-049/164/165/172 separate read errors, invalid bindings and placeholder responses never establish authority', () =>
  connectionPanel(async ({ page, open, details, reads, status, hooks, writes, card }) => {
    await page.clock.install()
    await button(page, '连接管理').click()
    await button(card, '详情').waitFor()
    // Use explicit HTTP failures here. The isolated auto-polling fixture
    // drives each actual twelve-second deadline independent of workspace timers.
    const release = Promise.withResolvers()
    hooks.status = async (count) => {
      if (count === 1) {
        await release.promise
        return { status: 408, json: { detail: '合成状态错误' } }
      }
      if (count === 2) return { json: { ...status, binding: { ...status.binding, targetId: 'west' } } }
      if (count === 3) return { ...stub, json: status }
      if (count === 5) return { status: 404, json: { detail: '状态不存在' } }
    }
    hooks.credentials = async (count) => {
      if (count === 1) {
        await release.promise
        return { status: 408, json: { detail: '合成凭据错误' } }
      }
      if (count === 3) return { status: 404, json: { detail: '凭据不存在' } }
    }
    let listReads = 0
    await page.route('**/api/v2/targets', (route) => {
      listReads++
      return route.fallback()
    })
    try {
      await Promise.all([
        page.waitForRequest('**/targets/east/credentials'),
        page.waitForRequest('**/targets/east/status'),
        open(),
      ])
      await details.getByText('正在读取连接信息…').waitFor()
      assert.equal(await details.locator('.connection-detail-state').count(), 0)
    } finally {
      release.resolve()
    }
    await details.getByText('合成状态错误', { exact: true }).waitFor()
    await details.getByText(/SSH 凭据状态暂不可用.*合成凭据错误/).waitFor()
    assert.equal(await details.locator('.connection-detail-state').count(), 0)
    for (const message of ['响应无效，请刷新核对。', '当前服务暂不支持此操作。']) {
      await page.clock.fastForward(10050)
      await details.getByText(message).waitFor()
      assert.equal(await details.locator('.connection-detail-state').count(), 0)
      assert.ok((await details.innerText()).includes('合成凭据错误'))
    }
    await page.clock.fastForward(10050)
    await field(details, '记住 SSH 密码（加密保存）').waitFor()
    assert.equal(await details.getByText(/合成状态错误|合成凭据错误|当前服务暂不支持/).count(), 0)
    assert.equal(reads.credentials, 2)
    const before = listReads
    await page.clock.fastForward(10050)
    await details.getByText('状态不存在', { exact: true }).waitFor()
    assert.ok(listReads > before)
    const previous = listReads
    status.operationId = randomUUID()
    await page.clock.fastForward(10050)
    await details.getByText(/SSH 凭据状态暂不可用.*凭据不存在/).waitFor()
    assert.ok(listReads > previous)
    assert.equal(await details.getByText('状态不存在', { exact: true }).count(), 0)
    assert.equal(writes.length, 0)
  }))
