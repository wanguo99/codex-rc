import { test, assert, button, active, withWorkspaceFixture, loginWorkspace } from './harness.mjs'
import { connection, binding, getTarget } from './connection-fixture.mjs'

test('empty panel, toggle, escape and mobile keyboard bounds', async (t) => {
  const { page, panel, open } = await connection(t, { empty: true })
  await panel.getByText('还没有 SSH 连接').waitFor()
  await open.click()
  await panel.waitFor({ state: 'detached' })
  await open.click()
  await panel.waitFor()
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'detached' })
  await page.setViewportSize({ width: 390, height: 820 })
  await button(page, '展开导航侧栏').click()
  await open.click()
  const first = button(panel, '关闭管理面板')
  const last = panel.locator('.device-summary-tile').last()
  await first.press('Shift+Tab')
  await active(last)
  await page.keyboard.press('Tab')
  // CHECK connection-panel
  await active(first)
})

test('pending combines offline, connecting and disabled, skipped cards have no operations', async (t) => {
  const { panel } = await connection(t, {
    others: [
      { ...getTarget('disabled'), status: 'disabled' },
      getTarget('opening', 'connecting'),
      { ...getTarget('for-display', 'failed'), manageable: false, lastVerifiedAt: 1000 },
    ],
  })
  const cards = panel.locator('article.environment-card:visible')
  await cards.nth(3).waitFor()
  assert.deepEqual(await cards.evaluateAll((list) => list.map((x) => x.dataset.environmentId)), [
    'opening',
    'lab',
    'for-display',
    'disabled',
  ])
  assert.equal(await cards.nth(2).getByRole('button').count(), 0)
  await cards
    .nth(2)
    .getByText(/上次验证/)
    .waitFor()
  await panel.locator('.device-summary-tile[data-state=pending]').click()
  // CHECK connection-list
  assert.equal(await cards.count(), 3)
  assert.equal(await cards.last().getByRole('button').count(), 0)
  await cards.last().getByText('已停用').waitFor()
})

test('open session diagnostic stages and view only this device', async () => {
  await withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, commandWrites, lifecycleWrites } = ctx
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    await page.getByLabel('会话消息输入').waitFor()
    await page.route('**/targets/east/status', (r) =>
      r.fulfill({ json: { targetId: 'east', state: 'online', connectionEpoch: 'east-epoch', binding } }),
    )
    await button(page, '连接管理').click()
    const east = page.locator('[data-environment-id="east"]')
    await button(east, '详情').click()
    await page.locator('.connection-diagnostics summary').click()
    const dd = page.locator('.connection-diagnostics dd')
    // CHECK health-chat
    await dd
      .nth(3)
      .filter({ hasText: /最近读取成功/ })
      .waitFor({ timeout: 5000 })
    assert.match(await dd.nth(2).innerText(), /等待快照|已收到实时快照|核验中/)
    await button(page, '关闭连接详情').click()
    await button(east, '查看会话').click()
    await page.getByRole('dialog', { name: '连接管理' }).waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    // CHECK connection-view
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    assert.equal(commandWrites.length + lifecycleWrites.length, 0)
  })
})

test('disconnect confirmation boundary and changed status before first confirmation', async (t) => {
  const { page, row, status, writes } = await connection(t, { state: 'connecting' })
  const disconnect = button(row, '断开')
  const confirm = page.getByRole('dialog', { name: '断开连接' })
  await disconnect.click()
  await button(confirm, '取消').press('Shift+Tab')
  await active(button(confirm, '断开连接'))
  await page.keyboard.press('Tab')
  await active(button(confirm, '取消'))
  await page.keyboard.press('Escape')
  await confirm.waitFor({ state: 'detached' })
  await disconnect.click()
  await confirm.waitFor()
  await page.mouse.click(2, 2)
  await confirm.waitFor({ state: 'detached' })
  status.state = 'offline'
  await disconnect.click()
  await row
    .getByRole('alert')
    .filter({ hasText: /连接已变化/ })
    .waitFor()
  // CHECK connection-disconnect
  assert.equal(writes.length, 0)
})

test('policy revision, locked vault, disabled opt-in outside online state', async (t) => {
  const { box, details, writes } = await connection(t, {
    keys: { savedPassword: { revision: 'one' }, canRememberPassword: false },
  })
  await details()
  const policy = box.locator('.recovery-policy')
  await box.getByText(/凭据库当前不可用/).waitFor()
  assert.ok(await policy.locator('option[value=enabled]').isDisabled())
  await policy.selectOption('legacy')
  await box.locator('.recovery-policy option[value=legacy]:checked').waitFor({ state: 'attached' })
  // CHECK connection-policy
  assert.deepEqual(writes[0].body, { policy: 'legacy', expectedRevision: 7, connectionEpoch: 'e1' })
})

test('fast status polling continues while waiting, keys have a separate refresh interval', async (t) => {
  const { page, row, box, reads, writes, data, status } = await connection(t, {
    state: 'connecting',
    status: { progress: 'waiting' },
  })
  await page.clock.install()
  data.hold = Promise.withResolvers()
  await button(row, '详情').click()
  await box.getByText(/正在读取连接信息/).waitFor()
  data.hold.resolve()
  await box.getByText('等待设备上线').waitFor()
  const wait = () => page.waitForResponse('**/targets/lab/status')
  await button(box, '关闭连接详情').click()
  await Promise.all([wait(), page.clock.fastForward(800)])
  await button(row, '连接').click()
  await button(row, '详情').click()
  await box.getByText('等待设备上线').waitFor()
  assert.equal(writes[0].path, 'reconnect')
  status.state = 'offline'
  delete status.progress
  await Promise.all([wait(), page.waitForResponse('**/targets/lab/credentials'), page.clock.fastForward(850)])
  await box.locator('.connection-detail-state').getByText('未连接', { exact: true }).waitFor()
  const before = reads.filter((p) => p === 'credentials').length
  await Promise.all([page.waitForResponse('**/targets/lab/credentials'), page.clock.fastForward(31000)])
  // CHECK connection-poll
  assert.ok(reads.filter((p) => p === 'credentials').length > before)
})

test('stages, reconnection and manual disconnect use distinct labels', async (t) => {
  const { box, status, details } = await connection(t, { state: 'connecting' })
  const close = button(box, '关闭连接详情')
  for (const [progress, label] of [
    ['waiting', '等待设备上线'],
    ['checking', 'SSH 已连接，正在检查 Codex'],
    ['starting', '正在启动 Codex'],
    [null, '正在连接'],
  ]) {
    status.progress = progress
    await details()
    // CHECK connection-states
    await box.locator('.connection-detail-state').getByText(label, { exact: true }).waitFor()
    await close.click()
  }
  status.errorCode = 'ssh_connection'
  await details()
  await box.getByText('正在自动恢复', { exact: true }).waitFor()
  await box.getByText(/此前验证并保存/).waitFor()
  await close.click()
  status.manuallyDisconnected = true
  status.state = 'offline'
  await details()
  await box.getByText(/已手动断开/).waitFor()
})

const diagnoses = {
  ssh_host_identity: '指纹不匹配',
  ssh_authentication: '认证失败',
  ssh_connection: '无法连接 SSH',
  ssh_socket_unavailable: '无法打开 Codex Socket',
  ssh_daemon_start_failed: '默认 Socket 仍不可用',
  ssh_windows_proxy_unavailable: 'Windows Codex 代理不可用',
  ssh_windows_codex_unavailable: '无法运行 cmd.exe',
  ssh_windows_daemon_unverified: '默认后台状态查询失败',
  ssh_windows_daemon_start_failed: '非管理员 PowerShell',
  ssh_windows_proxy_handshake: '代理握手失败',
  codex_handshake: 'Codex Socket 握手失败',
  codex_verification: '无法读取目标 Codex 会话目录',
  codex_initialize_timeout: 'Codex 初始化超时',
  codex_initialize_failed: 'Codex 初始化失败',
  codex_catalog_timeout: '读取目录超时',
  codex_catalog_rejected: '未接受会话目录查询',
  codex_account_changed: '目标 Codex 账号已变化',
  codex_connection_lost: 'Codex 连接已断开',
  codex_recovery_exhausted: '自动重连后连接仍不稳定',
  authorization_changed: '连接授权已变化',
  fixture_unknown: '请重新验证',
}
test('20 individual service diagnoses plus fallback and localized read error', async (t) => {
  const { row, box, data, status, details } = await connection(t, { state: 'failed' })
  data.statusError = '环境连接已变化。'
  await button(row, '详情').click()
  await box.getByText('连接已变化。', { exact: true }).waitFor()
  data.statusError = null
  const close = button(box, '关闭连接详情')
  await close.click()
  for (const [i, [errorCode, text]] of Object.entries(diagnoses).entries()) {
    status.errorCode = errorCode
    await details()
    await box.getByText(text).first().waitFor()
    await box.locator('.connection-diagnostics summary').click()
    const cells = await box.locator('.connection-diagnostics dd').allTextContents()
    const expected =
      i <= 2 ? ['连接失败', '未检查'] : i < 16 ? ['上次认证成功', '检查失败'] : ['待核实', '连接不可用']
    // CHECK connection-errors
    assert.deepEqual(cells.slice(0, 2), expected, errorCode)
    await close.click()
  }
  await row
    .getByRole('alert')
    .filter({ hasText: /请打开详情/ })
    .waitFor()
})
