import assert from 'node:assert/strict'
import { assertAccountConnection } from './connection-status.mjs'

export async function runShell(context) {
  const {
    page,
    reads,
    api,
    statusFilter,
    openFullManagement,
    menu,
    legacyOperation,
    initialBanner,
    interactionWrites,
    writes,
    batchToggle,
    assertCompactFilters,
    assertListActionRow,
  } = context
  const accountMenu = page.getByRole('button', { name: '展开导航侧栏', exact: true })
  const mobileRail = page.getByRole('dialog', { name: '导航侧栏' })
  const railAccount = page.getByRole('button', { name: '用户账户菜单', exact: true })
  async function openAccountMenu() {
    await accountMenu.click()
    await railAccount.click()
  }
  const profile = page.getByRole('dialog', { name: '用户资料', exact: true })
  const rail = page.getByLabel('工作台工具', { exact: true })
  async function assertAccountPlacement(mobile = false) {
    assert.equal(await page.locator('.account-trigger').count(), 1)
    assert.equal(await page.locator('.chat-header .account-trigger').count(), 0)
    assert.equal(await page.locator('.list-header .account-trigger').count(), mobile ? 1 : 0)
    assert.equal(await rail.locator('.rail-head .account-trigger').count(), mobile ? 0 : 1)
    assert.equal(await rail.locator('.brandmark').count(), 0)
    await assertAccountConnection(page, 'online')
    assert.match(await accountMenu.getAttribute('title'), /有可用设备已连接/)
    assert.ok(
      await accountMenu.evaluate((button, mobile) => {
        const parent = button.closest(mobile ? '.list-header' : '.rail-head')
        const bounds = button.getBoundingClientRect()
        const header = parent.getBoundingClientRect()
        const avatar = button.querySelector('.account-avatar').getBoundingClientRect()
        const status = button.querySelector('.account-connection-dot').getBoundingClientRect()
        return (
          bounds.top >= header.top &&
          bounds.bottom <= header.bottom &&
          bounds.left < header.left + 25 &&
          (mobile
            ? bounds.right <= parent.querySelector('.list-heading').getBoundingClientRect().left
            : bounds.bottom <= parent.nextElementSibling.getBoundingClientRect().top) &&
          Math.abs(status.right - avatar.right) <= 2 &&
          Math.abs(status.bottom - avatar.bottom) <= 2 &&
          status.width === 12
        )
      }, mobile),
    )
  }
  await assertAccountPlacement()
  const connections = rail
    .getByRole('navigation', { name: '会话导航', exact: true })
    .getByRole('button', { name: '连接管理', exact: true })
  const footerToggle = rail.locator('.rail-footer button.rail-toggle')
  assert.ok(
    await footerToggle.evaluate(
      (node) =>
        node.getBoundingClientRect().bottom > node.closest('.rail').getBoundingClientRect().bottom - 30,
    ),
  )
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'false')
  const collapsedRail = await rail.boundingBox()
  await accountMenu.press('Enter')
  await railAccount.locator('.account-connection-dot[data-state="online"]').waitFor()
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'true')
  const expandedRail = await rail.boundingBox()
  const list = page.getByRole('complementary', { name: '会话列表', exact: true })
  const listBounds = await list.boundingBox()
  assert.ok(expandedRail.width > collapsedRail.width)
  assert.ok(Math.abs(expandedRail.x + expandedRail.width - listBounds.x) < 1)
  assert.equal(await mobileRail.count(), 0)
  assert.equal(await page.locator('.rail-scrim').count(), 0)
  assert.ok(await railAccount.evaluate((node) => node === document.activeElement))
  await list.getByRole('button', { name: '全部会话', exact: true }).click()
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'true')
  await page.locator('.chat :is(.chat-empty, .transcript)').click({ position: { x: 5, y: 5 } })
  await accountMenu.waitFor()
  assert.ok(await accountMenu.evaluate((node) => node === document.activeElement))
  assert.equal(await connections.count(), 1)
  assert.equal(await page.getByRole('button', { name: '连接管理', exact: true }).count(), 1)
  assert.equal(await rail.getByRole('button', { name: /^活跃会话(?: \d+\+?)?$/ }).count(), 0)
  assert.equal(await rail.getByRole('button', { name: '用户管理', exact: true }).count(), 0)
  assert.ok(!reads.some((path) => path === api + '/admin/users'))
  const listViews = page.getByRole('navigation', { name: '会话列表视图', exact: true })
  assert.deepEqual(
    await listViews
      .getByRole('button')
      .evaluateAll((buttons) =>
        buttons.map((button) => button.getAttribute('aria-label') || button.textContent.trim()),
      ),
    ['全部会话', '活跃会话 1', '目录列表'],
  )
  await listViews.getByRole('button', { name: /^活跃会话(?: \d+\+?)?$/ }).click()
  assert.equal(await statusFilter.inputValue(), 'loaded')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).first().waitFor()
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor()
  assert.equal(
    await listViews.getByRole('button', { name: /^活跃会话(?: \d+\+?)?$/ }).getAttribute('aria-pressed'),
    'true',
  )
  await listViews.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
  assert.equal(await rail.getByRole('button', { name: '通知设置', exact: true }).count(), 0)
  assert.equal(await rail.getByRole('button', { name: '界面设置', exact: true }).count(), 0)
  await openAccountMenu()
  await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  await profile.getByText('中心服务', { exact: true }).waitFor()
  await profile.getByRole('button', { name: '修改密码', exact: true }).click()
  const changePassword = page.getByRole('dialog', { name: '修改密码', exact: true })
  await changePassword.getByRole('button', { name: '取消', exact: true }).click()
  assert.equal(await rail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
  await openFullManagement('项目 A', 'east')
  await menu.getByRole('button', { name: '查看操作记录', exact: true }).click()
  const legacyHistory = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  await legacyHistory.getByLabel('仅当前会话', { exact: true }).uncheck()
  await legacyHistory
    .locator('.operation-history-item')
    .filter({ hasText: legacyOperation })
    .getByText('结果未知', { exact: true })
    .waitFor()
  await legacyHistory.getByRole('button', { name: '关闭操作记录', exact: true }).click()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'light')
  assert.equal(await page.locator('.sessions').evaluate((node) => node.offsetWidth), 372)
  const appearance = page.getByRole('dialog', { name: '系统设置', exact: true })
  const editAppearance = () => rail.getByRole('button', { name: '系统设置', exact: true }).click()
  const saveAppearance = () => appearance.getByRole('button', { name: '保存设置', exact: true }).click()
  await editAppearance()
  await appearance.waitFor()
  const settingsEntry = rail.getByRole('button', { name: '系统设置', exact: true })
  assert.equal(await settingsEntry.getAttribute('aria-expanded'), 'true')
  const railBounds = await rail.boundingBox()
  const panelBounds = await appearance.boundingBox()
  assert.ok(panelBounds.x > railBounds.x + railBounds.width && panelBounds.width > 750)
  await appearance.getByLabel('主题', { exact: true }).selectOption('dark')
  await appearance.getByLabel('默认阅读模式', { exact: true }).selectOption('summary')
  await appearance.getByLabel('待处理交互', { exact: true }).selectOption('false')
  await saveAppearance()
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  assert.equal(await initialBanner.count(), 0)
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
  const inlineRequest = page.getByRole('group', { name: '待处理交互', exact: true })
  await inlineRequest.getByText('合成审批', { exact: true }).waitFor()
  assert.equal(interactionWrites.length, 0)
  await editAppearance()
  await appearance.getByLabel('待处理交互', { exact: true }).selectOption('true')
  await saveAppearance()
  await inlineRequest.waitFor({ state: 'detached' })
  await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
  await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  await editAppearance()
  await appearance.getByLabel('主题', { exact: true }).selectOption('light')
  await appearance.getByRole('tab', { name: '界面设置', exact: true }).press('ArrowRight')
  assert.equal(
    await appearance.getByRole('tab', { name: '通知设置', exact: true }).getAttribute('aria-selected'),
    'true',
  )
  await appearance.getByText(/尚未配置/).waitFor()
  assert.equal(await appearance.getByRole('button', { name: '启用后台通知' }).count(), 0)
  assert.equal(await appearance.getByLabel('主题', { exact: true }).isVisible(), false)
  await appearance.getByRole('tab', { name: '界面设置', exact: true }).click()
  assert.equal(await appearance.getByLabel('主题', { exact: true }).inputValue(), 'light')
  assert.equal(
    await appearance.getByLabel('主题', { exact: true }).locator('option[value=dark]').textContent(),
    '深色（默认）',
  )
  assert.equal(await appearance.locator('.theme-preview-dark strong').textContent(), '深色（默认）')
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-settings.png' })
  await connections.click()
  const desktopConnections = page.getByRole('dialog', { name: '连接管理', exact: true })
  await desktopConnections.waitFor()
  await appearance.waitFor({ state: 'detached' })
  assert.equal(await connections.getAttribute('aria-expanded'), 'true')
  const tutorialTab = desktopConnections.getByRole('tab', { name: '使用教程', exact: true })
  const writeCountBeforeTutorial = writes.length
  await tutorialTab.click()
  await desktopConnections.getByRole('heading', { name: /安装与启动 SSH/ }).waitFor()
  const tutorial = desktopConnections.locator('.connection-tutorial')
  const platformTabs = tutorial.getByRole('tablist', { name: '教程平台' })
  assert.equal(
    await platformTabs.getByRole('tab', { name: 'Linux 平台' }).getAttribute('aria-selected'),
    'true',
  )
  assert.ok((await tutorial.innerText()).includes('sudo apt install openssh-server'))
  assert.ok((await tutorial.innerText()).includes('codex app-server daemon start'))
  assert.ok((await tutorial.innerText()).includes('ssh_known_hosts'))
  const installCommand = tutorial.locator('.tutorial-command').filter({ hasText: 'Ubuntu / Debian' })
  assert.equal(
    await installCommand.locator('pre').textContent(),
    'sudo apt update\nsudo apt install openssh-server\nsudo systemctl enable --now ssh\nsystemctl status ssh',
  )
  // Clipboard uses a synthetic browser stub, never executes the command.
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async (text) => {
          window.__tutorialCopied = text
        },
      },
    })
  })
  await installCommand.getByRole('button', { name: '复制Ubuntu / Debian命令' }).click()
  assert.equal(
    await page.evaluate(() => window.__tutorialCopied),
    await installCommand.locator('pre').textContent(),
  )
  await page.evaluate(() => {
    delete navigator.clipboard
    delete window.__tutorialCopied
  })
  await platformTabs.getByRole('tab', { name: 'Linux 平台' }).press('ArrowRight')
  await tutorial.getByText('管理员 PowerShell', { exact: true }).waitFor()
  assert.ok((await tutorial.innerText()).includes('OpenSSH.Server~~~~0.0.1.0'))
  assert.ok((await tutorial.innerText()).includes('windows_ssh_known_hosts'))
  assert.ok((await tutorial.innerText()).includes('cmd.exe /d /c codex --version'))
  assert.equal(await desktopConnections.getByRole('button', { name: '添加运行环境', exact: true }).count(), 0)
  assert.equal(writes.length, writeCountBeforeTutorial)
  await desktopConnections.getByRole('tab', { name: '运行环境', exact: true }).click()
  await desktopConnections.getByRole('button', { name: '添加运行环境', exact: true }).waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-connections.png' })
  await editAppearance()
  await desktopConnections.waitFor({ state: 'detached' })
  await page.keyboard.press('Escape')
  await appearance.waitFor({ state: 'detached' })
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
  await page.setViewportSize({ width: 390, height: 800 })
  await page.getByTitle('返回会话列表', { exact: true }).click()
  await page.mouse.move(0, 0)
  assert.ok(
    await batchToggle.evaluate((button) => {
      const background = getComputedStyle(button).backgroundColor
      return (
        background !== 'rgba(0, 0, 0, 0)' &&
        background ===
          getComputedStyle(button.closest('.group-toolbar').querySelector('.session-sort')).backgroundColor
      )
    }),
  )
  await assertCompactFilters()
  await page.setViewportSize({ width: 320, height: 800 })
  await assertCompactFilters()
  await assertListActionRow()
  await page.getByRole('button', { name: '目录列表', exact: true }).click()
  await assertListActionRow()
  await page.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.setViewportSize({ width: 390, height: 800 })
  await assertListActionRow()
  const mobileCreate = page.locator('.group-toolbar').getByRole('button', { name: '新建会话', exact: true })
  await mobileCreate.click()
  const mobileCreationDialog = page.getByRole('dialog', { name: '新建会话', exact: true })
  await mobileCreationDialog.getByRole('button', { name: '关闭新建会话', exact: true }).click()
  await mobileCreationDialog.waitFor({ state: 'detached' })
  assert.equal(await mobileCreate.evaluate((el) => el === document.activeElement), true)
  assert.equal(await page.locator('.rail-drawer').count(), 0)
  assert.equal(await page.locator('.list-header').getByRole('button', { name: '连接管理' }).count(), 0)
  assert.equal(await page.locator('.list-header .account-trigger').count(), 1)
  assert.equal(await page.locator('.account-trigger').count(), 1)
  assert.equal(await accountMenu.count(), 1)
  await assertAccountPlacement(true)
  await accountMenu.click()
  await mobileRail.waitFor()
  await page.mouse.click(365, 250)
  await mobileRail.waitFor({ state: 'detached' })
  assert.ok(await accountMenu.evaluate((node) => node === document.activeElement))
  await accountMenu.click()
  assert.ok(await railAccount.evaluate((node) => node === document.activeElement))
  assert.equal(await mobileRail.locator('.rail-account .account-trigger').count(), 1)
  await page.keyboard.press('Shift+Tab')
  const closeDrawer = mobileRail.getByRole('button', { name: '收起侧栏', exact: true })
  assert.ok(await closeDrawer.evaluate((node) => node === document.activeElement))
  await page.keyboard.press('Escape')
  await mobileRail.waitFor({ state: 'detached' })
  assert.equal(
    await page
      .getByRole('button', { name: '展开导航侧栏' })
      .evaluate((node) => node === document.activeElement),
    true,
  )
  await page.getByRole('button', { name: '展开导航侧栏' }).click()
  assert.equal(await mobileRail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
  await mobileRail.getByRole('button', { name: '连接管理', exact: true }).click()
  const mobileConnections = page.getByRole('dialog', { name: '连接管理', exact: true })
  await mobileConnections.getByRole('tab', { name: '使用教程', exact: true }).click()
  await mobileConnections.getByRole('tab', { name: 'Windows 平台', exact: true }).click()
  await mobileConnections.getByText('管理员 PowerShell', { exact: true }).waitFor()
  await page.setViewportSize({ width: 320, height: 720 })
  assert.ok(
    await mobileConnections
      .locator('.connection-tutorial')
      .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
  )
  await page.setViewportSize({ width: 390, height: 800 })
  await mobileConnections.getByRole('button', { name: '关闭管理面板' }).click()
  await page.getByRole('button', { name: '展开导航侧栏' }).click()
  await mobileRail.getByRole('button', { name: '系统设置', exact: true }).click()
  await appearance.getByRole('tab', { name: '通知设置', exact: true }).click()
  await appearance.getByText(/尚未配置/).waitFor()
  assert.equal(await appearance.getAttribute('aria-modal'), 'true')
  assert.equal(await listViews.evaluate((el) => !!el.closest('[inert]')), true)
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-settings-mobile.png' })
  await appearance.getByRole('button', { name: '关闭设置', exact: true }).click()
  await page.setViewportSize({ width: 1280, height: 800 })
  Object.assign(context, {
    accountMenu,
    openAccountMenu,
    profile,
    rail,
    connections,
    listViews,
    appearance,
    mobileRail,
  })
}
