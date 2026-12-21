import assert from 'node:assert/strict'
import { assertAccountConnection } from './connection-status.mjs'

export async function runAccountDevices(context) {
  const {
    openAccountMenu,
    page,
    writes,
    api,
    lifecycleWrites,
    queueWrites,
    reads,
    promptDialog,
    rail,
    appearance,
    showSessionList,
    enrollmentAttempts,
    connections,
    environmentWrites,
    ticketCode,
    openCode,
    profile,
    recoveryCode,
    controls,
  } = context
  await openAccountMenu()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.deepEqual(
    writes.filter(
      (path) =>
        !path.endsWith('/preferences') &&
        path !== api + '/prompts' &&
        !path.endsWith('/history-search') &&
        !/\/(messages|interrupt|settings)$/.test(path) &&
        !/\/queue(?:\/[^/]+)?$/.test(path) &&
        !/\/operations\/[^/]+\/review$/.test(path) &&
        !lifecycleWrites.some((item) => item.path === path) &&
        !/\/interactions\/[^/]+\/responses$/.test(path),
    ),
    [api + '/auth/login', api + '/auth/password', api + '/auth/logout'],
  )
  assert.equal(queueWrites.length, 0)
  assert.ok(!reads.some((path) => /\/queue(?:\/[^/]+)?$/.test(path)))
  controls.secondAccount = true
  await page.getByLabel('用户名', { exact: true }).fill('fixture')
  await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  {
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
    await assertAccountConnection(page, 'offline')
    assert.equal(await page.locator('.thread-entry').count(), 0)
  }
  await page.getByRole('button', { name: '常用提示词', exact: true }).click()
  await promptDialog.getByRole('button', { name: '另一账号收藏', exact: true }).waitFor()
  assert.equal(await promptDialog.getByRole('button', { name: '新账号收藏', exact: true }).count(), 0)
  await promptDialog.getByRole('button', { name: '关闭常用提示词' }).click()
  {
    const adminUsers = rail.getByRole('button', { name: '用户管理', exact: true })
    const adminPanel = page.getByRole('dialog', { name: '用户管理', exact: true })
    const settingsNav = rail.getByRole('button', { name: '系统设置', exact: true })
    await adminUsers.click()
    await adminPanel.waitFor()
    assert.equal(await adminUsers.getAttribute('aria-current'), 'page')
    assert.equal(await adminPanel.getByRole('tab').count(), 2)
    await settingsNav.click()
    await adminPanel.waitFor({ state: 'detached' })
    await appearance.waitFor()
    await adminUsers.click()
    await adminPanel.waitFor()
    await appearance.waitFor({ state: 'detached' })
    await adminUsers.click()
    await adminPanel.waitFor({ state: 'detached' })
    await page.setViewportSize({ width: 390, height: 800 })
    await showSessionList()
    await page.getByRole('button', { name: '展开导航侧栏' }).click()
    const adminMobileRail = page.getByRole('dialog', { name: '导航侧栏' })
    assert.equal(await adminMobileRail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
    await adminMobileRail.getByRole('button', { name: '用户管理', exact: true }).click()
    await adminPanel.waitFor()
    assert.equal(await adminPanel.getAttribute('aria-modal'), 'true')
    await adminPanel.getByRole('button', { name: '关闭管理面板' }).click()
    await page.setViewportSize({ width: 1280, height: 800 })
    assert.equal(enrollmentAttempts.length, 0)
    await page.getByRole('button', { name: '添加 Codex 设备', exact: true }).click()
    const environments = page.getByRole('dialog', { name: '连接管理', exact: true })
    const enrollment = page.getByRole('dialog', { name: '新增 SSH 连接', exact: true })
    await enrollment.waitFor()
    assert.equal(await environments.getByRole('tab', { name: '本机（Local）', exact: true }).count(), 0)
    assert.equal(await environments.getByRole('button', { name: '连接本机', exact: true }).count(), 0)
    await enrollment.getByRole('heading', { name: '新增 SSH 连接' }).waitFor()
    await enrollment.getByLabel('主机 IP', { exact: true }).fill('192.0.2.42')
    await enrollment.getByLabel('SSH 用户名', { exact: true }).fill('fixture-user')
    await enrollment.getByLabel('SSH 密码', { exact: true }).fill('synthetic-ssh-secret')
    await enrollment.getByLabel('记住 SSH 密码（加密保存）', { exact: true }).check()
    await enrollment.getByRole('button', { name: '验证并连接', exact: true }).click()
    const confirmIdentity = page.getByRole('dialog', { name: '确认 Web 账号身份', exact: true })
    await confirmIdentity.getByLabel('Web 账号密码', { exact: true }).fill('synthetic-fixture')
    assert.equal(enrollmentAttempts.length, 1)
    assert.equal(controls.enrolledTarget, undefined)
    await confirmIdentity.getByRole('button', { name: '验证并继续', exact: true }).click()
    await enrollment.waitFor({ state: 'detached' })
    await environments.getByText('还没有 SSH 连接', { exact: true }).waitFor({ state: 'hidden' })
    await environments.getByText('授权环境夹具', { exact: true }).waitFor()
    assert.equal(enrollmentAttempts.length, 2)
    assert.equal(enrollmentAttempts[0].credential.operationId, enrollmentAttempts[1].credential.operationId)
    const card = environments.locator('article').filter({ hasText: '授权环境夹具' })
    const details = card.getByRole('button', { name: '详情', exact: true })
    const connection = page.getByRole('dialog', { name: '连接详情', exact: true })
    const closeDetails = connection.getByRole('button', { name: '关闭连接详情' })
    await details.click()
    await connection.getByRole('heading', { name: '连接详情' }).waitFor()
    await connection.getByText('授权环境夹具', { exact: true }).waitFor()
    await connection.getByText('已加密保存 SSH 密码', { exact: true }).waitFor()
    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 800 })
      assert.ok(
        await connection.evaluate((el) => {
          const box = el.getBoundingClientRect()
          const body = el.querySelector('.dialog-body')
          return (
            !el.closest('.environment-card') &&
            box.left >= 0 &&
            box.right <= innerWidth &&
            box.top >= 0 &&
            box.bottom <= innerHeight &&
            body.scrollWidth <= body.clientWidth + 1 &&
            el.scrollWidth <= el.clientWidth + 1
          )
        }),
      )
      if (process.env.CODEX_RC_SCREENSHOT_DIR)
        await page.screenshot({
          path: process.env.CODEX_RC_SCREENSHOT_DIR + `/connection-detail-${width}.png`,
        })
    }
    await closeDetails.click()
    await page.setViewportSize({ width: 1280, height: 800 })
    const disconnect = card.getByRole('button', { name: '断开', exact: true })
    await disconnect.click()
    const confirm = page.getByRole('dialog', { name: '断开连接', exact: true })
    await confirm.getByText(/所有页面/).waitFor()
    await confirm.getByRole('button', { name: '取消' }).click()
    assert.equal(environmentWrites.includes('disconnect'), false)
    await disconnect.click()
    await confirm.getByRole('button', { name: '断开连接' }).click()
    await card.locator('.device-state[data-state="offline"]').waitFor()
    await details.click()
    await connection.getByText('使用服务端已加密保存的密码，无需重新输入。', { exact: true }).waitFor()
    assert.equal(await connection.getByLabel('SSH 密码', { exact: true }).count(), 0)
    await closeDetails.click()
    await card.getByRole('button', { name: '连接', exact: true }).click()
    await card.locator('.device-state[data-state="online"]').waitFor()
    await details.click()
    await connection.locator('.connection-detail-state[data-state="online"]').waitFor()
    await closeDetails.click()
    assert.equal(await confirmIdentity.count(), 0)
    assert.deepEqual(environmentWrites, ['disconnect', 'connect'])
    await environments.getByRole('button', { name: '添加 Codex 设备', exact: true }).click()
    await enrollment.getByText('高级设置', { exact: true }).click()
    assert.equal(await enrollment.getByLabel('连接类型', { exact: true }).count(), 0)
    assert.equal(await enrollment.getByLabel('Codex Socket 绝对路径', { exact: true }).count(), 0)
    await enrollment.getByLabel('主机 IP', { exact: true }).fill('192.0.2.79')
    await enrollment.getByLabel('SSH 用户名', { exact: true }).fill('WindowsFixture')
    await enrollment.getByLabel('连接名称', { exact: true }).fill('Windows 夹具')
    await enrollment.getByLabel('SSH 密码', { exact: true }).fill('synthetic-windows-secret')
    await enrollment.getByRole('button', { name: '验证并连接', exact: true }).click()
    const windowsRow = environments.locator('article').filter({ hasText: 'Windows 夹具' })
    await windowsRow.getByRole('button', { name: '详情', exact: true }).click()
    await connection.getByText('Windows 夹具', { exact: true }).waitFor()
    await connection.getByText(/· Windows 原生/).waitFor()
    await closeDetails.click()
    assert.equal(await environments.getByRole('tab', { name: '本机（Local）', exact: true }).count(), 0)
    assert.equal(await environments.getByRole('button', { name: '连接本机', exact: true }).count(), 0)
    assert.equal(await environments.getByRole('tab', { name: '用户管理', exact: true }).count(), 0)
    await adminUsers.click()
    const platform = page.getByRole('dialog', { name: '用户管理', exact: true })
    assert.equal(await platform.getByRole('tab', { name: '用户列表' }).getAttribute('aria-selected'), 'true')
    assert.equal(await platform.getByLabel('用户名', { exact: true }).count(), 0)
    await platform.getByRole('tab', { name: '创建用户' }).click()
    assert.equal(await platform.getByRole('tab', { name: '创建用户' }).getAttribute('aria-selected'), 'true')
    await platform.getByLabel('用户名', { exact: true }).fill('new-fixture')
    await platform.getByLabel('初始密码', { exact: true }).fill('synthetic-new-user')
    await platform.getByRole('button', { name: '创建用户', exact: true }).click()
    await platform.getByRole('tab', { name: '用户列表' }).click()
    await platform.getByText('new-fixture', { exact: true }).waitFor()
    const userTable = platform.getByRole('table')
    assert.deepEqual(await userTable.getByRole('columnheader').allTextContents(), ['用户名', '权限', '操作'])
    const newUserRow = userTable
      .getByRole('row')
      .filter({ has: page.getByText('new-fixture', { exact: true }) })
    const roleSelect = newUserRow.getByRole('combobox', { name: 'new-fixture 的权限' })
    assert.equal(await roleSelect.inputValue(), 'user')
    const beforeRoleRequests = controls.roleRequests
    page.once('dialog', (dialog) => dialog.dismiss())
    await roleSelect.selectOption('admin')
    assert.equal(await roleSelect.inputValue(), 'user')
    assert.equal(controls.roleRequests, beforeRoleRequests)
    controls.rejectRoleChange = true
    page.once('dialog', (dialog) => dialog.accept())
    await roleSelect.selectOption('admin')
    await platform.getByText('角色变更未完成。', { exact: true }).waitFor()
    assert.equal(await roleSelect.inputValue(), 'user')
    assert.equal(controls.newUserRole, 'user')
    page.once('dialog', (dialog) => dialog.accept())
    await roleSelect.selectOption('admin')
    await roleSelect.locator('option[value="admin"]:checked').waitFor({ state: 'attached' })
    assert.equal(await roleSelect.inputValue(), 'admin')
    const actionSelect = newUserRow.getByRole('combobox', { name: 'new-fixture 的操作', exact: true })
    assert.equal(await actionSelect.inputValue(), '')
    assert.equal((await actionSelect.locator('option[value="delete"]').textContent()).trim(), '删除账号')
    assert.equal(await actionSelect.locator('option[value="recovery"]').isDisabled(), true)
    assert.equal(await actionSelect.locator('option[value="reset"]').isDisabled(), false)
    page.once('dialog', (dialog) => dialog.accept())
    await roleSelect.selectOption('user')
    await roleSelect.locator('option[value="user"]:checked').waitFor({ state: 'attached' })
    assert.equal(await roleSelect.inputValue(), 'user')
    assert.equal(await actionSelect.locator('option[value="recovery"]').isDisabled(), false)
    assert.equal(
      await userTable.getByRole('combobox', { name: 'fixture 的权限', exact: true }).isDisabled(),
      true,
    )
    const desktopViewport = page.viewportSize()
    await page.setViewportSize({ width: 320, height: 700 })
    await userTable.waitFor()
    assert.equal(await userTable.evaluate((table) => table.scrollWidth <= table.clientWidth + 1), true)
    await page.setViewportSize(desktopViewport)
    await platform.getByRole('tab', { name: '创建用户' }).click()
    await platform.getByLabel('用户角色').selectOption('admin')
    await platform.getByLabel('用户名', { exact: true }).fill('new-admin-fixture')
    await platform.getByLabel('初始密码', { exact: true }).fill('synthetic-admin-user')
    page.once('dialog', (dialog) => dialog.accept())
    await platform.getByRole('button', { name: '创建用户', exact: true }).click()
    await platform.getByRole('tab', { name: '用户列表' }).click()
    await platform.getByText('new-admin-fixture', { exact: true }).waitFor()
    const protectedActions = userTable.getByRole('combobox', { name: 'fixture 的操作', exact: true })
    for (const action of ['toggle', 'delete', 'reset'])
      assert.equal(await protectedActions.locator('option[value="' + action + '"]').isDisabled(), true)
    const adminRow = userTable
      .getByRole('row')
      .filter({ has: page.getByText('new-admin-fixture', { exact: true }) })
    const adminActions = adminRow.getByRole('combobox', { name: 'new-admin-fixture 的操作', exact: true })
    for (const action of ['toggle', 'delete', 'reset'])
      assert.equal(await adminActions.locator('option[value="' + action + '"]').isDisabled(), false)
    page.once('dialog', (dialog) => dialog.accept())
    await adminActions.selectOption('toggle')
    await adminRow.getByText('已禁用', { exact: true }).waitFor()
    assert.equal(await adminActions.inputValue(), '')
    page.once('dialog', (dialog) => dialog.accept())
    await adminActions.selectOption('toggle')
    await adminRow.getByText(/已启用/).waitFor()
    await adminActions.selectOption('reset')
    await platform.getByLabel('新临时密码', { exact: true }).fill('synthetic-admin-temporary-password')
    page.once('dialog', (dialog) => dialog.accept())
    await platform.getByRole('button', { name: '重设密码', exact: true }).click()
    await platform.getByLabel('新临时密码', { exact: true }).waitFor({ state: 'detached' })
    assert.equal(controls.newAdminReset, true)
    page.once('dialog', (dialog) => dialog.accept('new-admin-fixture'))
    await adminActions.selectOption('delete')
    await adminRow.getByText('已离职', { exact: true }).waitFor()
    assert.equal(await adminActions.isDisabled(), true)
    await actionSelect.selectOption('reset')
    await platform.getByLabel('新临时密码', { exact: true }).fill('synthetic-temporary-password')
    page.once('dialog', (dialog) => dialog.accept())
    await platform.getByRole('button', { name: '重设密码', exact: true }).click()
    await newUserRow.getByText(/下次登录须改密/).waitFor()
    await platform.getByRole('tab', { name: '创建用户' }).click()
    await platform.getByLabel('开户方式').selectOption('invite')
    await platform.getByLabel('邀请有效时长').selectOption('3600')
    await platform.getByLabel('用户名', { exact: true }).fill('fixture-invited')
    await platform.getByRole('button', { name: '创建邀请' }).click()
    await platform.locator('input[readonly]').waitFor()
    const inviteLink = new URL(await platform.locator('input[readonly]').inputValue())
    assert.equal(inviteLink.pathname, '/central/')
    assert.equal(inviteLink.search, '')
    assert.deepEqual(Object.fromEntries(new URLSearchParams(inviteLink.hash.slice(1))), {
      account: 'invite',
      username: 'fixture-invited',
      code: ticketCode,
    })
    await platform.getByRole('button', { name: '撤销凭据' }).click()
    await platform.locator('input[readonly]').waitFor({ state: 'hidden' })
    await platform.getByLabel('用户名', { exact: true }).fill('')
    await platform.getByRole('button', { name: '创建邀请' }).click()
    await platform.locator('input[readonly]').waitFor()
    const openLink = new URL(await platform.locator('input[readonly]').inputValue())
    assert.deepEqual(Object.fromEntries(new URLSearchParams(openLink.hash.slice(1))), {
      account: 'invite',
      code: openCode,
    })
    await platform.getByText(/由受邀者设置用户名/).waitFor()
    await platform.getByRole('button', { name: '撤销凭据' }).click()
    await platform.locator('input[readonly]').waitFor({ state: 'hidden' })
    await platform.getByRole('tab', { name: '用户列表' }).click()
    page.once('dialog', (d) => d.accept('wrong'))
    await actionSelect.selectOption('delete')
    assert.equal(controls.departed, false)
    page.once('dialog', (d) => d.accept('new-fixture'))
    await actionSelect.selectOption('delete')
    await newUserRow.getByText(/已离职/).waitFor()
    assert.equal(await actionSelect.isDisabled(), true)
    await platform.getByRole('button', { name: '关闭管理面板', exact: true }).click()
    await openAccountMenu()
    await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
    page.once('dialog', (d) => d.accept())
    await profile.getByRole('button', { name: '清除本设备界面数据' }).click()
    await profile.getByRole('status').waitFor()
    const folds = await page.evaluate(() =>
      Object.keys(localStorage).filter((key) => key.startsWith('codex-rc.workspace.folded.v1:')),
    )
    assert.deepEqual(folds, [
      'codex-rc.workspace.folded.v1:' + JSON.stringify(['central', 'fixture-user', 'fixture-workspace']),
    ])
    await profile.getByRole('button', { name: '找回设置', exact: true }).click()
    const recovery = page.getByRole('dialog', { name: '找回设置', exact: true })
    assert.equal(await recovery.getByRole('option', { name: '仅辅助问题' }).count(), 0)
    await recovery.getByLabel('找回方式', { exact: true }).selectOption('both')
    await recovery.getByLabel('辅助问题', { exact: true }).selectOption('imaginary-place')
    await recovery.getByLabel('找回答案', { exact: true }).fill('synthetic memorable answer for testing')
    await recovery.getByRole('button', { name: '保存找回设置', exact: true }).click()
    await recovery.getByRole('status').waitFor()
    assert.equal(await recovery.locator('input[readonly]').inputValue(), recoveryCode)
    await recovery.getByRole('button', { name: '关闭找回设置', exact: true }).click()
    await openAccountMenu()
    await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
    assert.equal(await profile.getByRole('button', { name: '设备管理' }).count(), 0)
    await profile.getByRole('button', { name: '关闭用户资料' }).click()
    assert.ok(!reads.includes(api + '/devices'))
    assert.ok([...reads, ...writes].every((path) => !path.startsWith('/api/v1/')))
    controls.expireOnRead = api + '/admin/users'
    await adminUsers.click()
  }
  await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
}
