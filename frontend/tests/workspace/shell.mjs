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
    initialBanner,
    interactionWrites,
    writes,
    batchToggle,
    assertCompactFilters,
    assertListActionRow,
  } = context
  const accountMenu = page.getByRole('button', { name: '展开导航侧栏', exact: true })
  const mobileRail = page.getByRole('dialog', { name: '导航侧栏' })
  const railAccount = page.getByRole('button', { name: /用户账户菜单$/ })
  async function openAccountMenu() {
    // Resizing resolves before Vue applies the matchMedia change.
    if (page.viewportSize().width <= 760) {
      await page.locator('.workspace.mobile-layout').waitFor()
      await accountMenu.click()
      await mobileRail.waitFor()
    } else await page.locator('.workspace:not(.mobile-layout)').waitFor()
    await railAccount.click()
  }
  const profile = page.getByRole('dialog', { name: '用户资料', exact: true })
  const rail = page.getByLabel('工作台工具', { exact: true })
  async function assertBrandDivider(sidebar) {
    assert.ok(
      await sidebar.locator('.rail-primary').evaluate((nav) => {
        const style = getComputedStyle(nav)
        const divider = nav.getBoundingClientRect().top
        const above = divider - nav.previousElementSibling.getBoundingClientRect().bottom
        const below = nav.firstElementChild.getBoundingClientRect().top - divider - nav.clientTop
        const footer = nav.parentElement.querySelector('.rail-account, .rail-account-footer')
        return (
          style.borderTopWidth === '1px' &&
          style.borderTopColor === getComputedStyle(footer).borderTopColor &&
          Math.abs(above - 16) < 1 &&
          Math.abs(below - 16) < 1
        )
      }),
    )
  }
  async function assertAccountPlacement(mobile = false) {
    const avatarButton = mobile ? accountMenu : railAccount
    assert.equal(await page.locator('.account-trigger').count(), 1)
    assert.equal(await page.locator('.chat-header .account-trigger').count(), 0)
    assert.equal(await page.locator('.list-header .account-trigger').count(), mobile ? 1 : 0)
    assert.equal(await rail.locator('.rail-account-footer .account-trigger').count(), mobile ? 0 : 1)
    if (!mobile) {
      await assertBrandDivider(rail)
      const brand = rail.getByRole('group', { name: 'Codex RC', exact: true })
      assert.ok(
        await brand.evaluate((node) => {
          const { top, bottom } = node.getBoundingClientRect()
          const rail = node.closest('.rail').getBoundingClientRect()
          const navigation = node.nextElementSibling.getBoundingClientRect()
          const heading = document.querySelector('.list-heading').getBoundingClientRect()
          return (
            top - rail.top >= 12 &&
            navigation.top - bottom >= 10 &&
            Math.abs((top + bottom) / 2 - (heading.top + heading.bottom) / 2) <= 1
          )
        }),
      )
    }
    await assertAccountConnection(page, 'online')
    assert.match(await avatarButton.getAttribute('title'), /有可用设备已连接/)
    assert.ok(
      await avatarButton.evaluate((button, mobile) => {
        const parent = button.closest(mobile ? '.list-header' : '.rail-account-footer')
        const bounds = button.getBoundingClientRect()
        const header = parent.getBoundingClientRect()
        const avatar = button
          .querySelector(mobile ? '.navigation-icon' : '.account-avatar')
          .getBoundingClientRect()
        const status = button.querySelector('.account-connection-dot').getBoundingClientRect()
        return (
          bounds.top >= header.top &&
          bounds.bottom <= header.bottom &&
          bounds.left < header.left + 25 &&
          (mobile
            ? bounds.right <= parent.querySelector('.list-heading').getBoundingClientRect().left
            : bounds.top > parent.previousElementSibling.getBoundingClientRect().bottom &&
              bounds.bottom >= button.closest('.rail').getBoundingClientRect().bottom - 20) &&
          Math.abs(status.right - avatar.right) <= 2 &&
          Math.abs(status.bottom - avatar.bottom) <= 2 &&
          status.width === 12
        )
      }, mobile),
    )
  }
  await assertAccountPlacement()
  assert.equal(await rail.locator('.rail-wordmark').count(), 0)
  const connections = rail
    .getByRole('navigation', { name: '会话导航', exact: true })
    .getByRole('button', { name: '连接管理', exact: true })
  const footerToggle = rail.locator('.rail-footer button.rail-toggle')
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'false')
  assert.equal(await footerToggle.getAttribute('aria-label'), '固定侧栏')
  const collapsedRail = await rail.boundingBox()
  const accountPopup = page.getByRole('menu', { name: '用户账户菜单', exact: true })
  await railAccount.press('Enter')
  await accountPopup.waitFor()
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'false')
  const popupBox = await accountPopup.boundingBox()
  const avatarBox = await railAccount.boundingBox()
  assert.ok(popupBox.width > collapsedRail.width && popupBox.y + popupBox.height < avatarBox.y)
  assert.ok(popupBox.x >= 0 && popupBox.x + popupBox.width < page.viewportSize().width)
  await accountPopup.getByRole('menuitem', { name: '用户资料' }).press('Escape')
  await accountPopup.waitFor({ state: 'detached' })
  assert.ok(await railAccount.evaluate((node) => node === document.activeElement))
  await footerToggle.press('Enter')
  await assertAccountPlacement()
  await rail.getByText('Codex RC', { exact: true }).waitFor()
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'true')
  assert.equal(await footerToggle.getAttribute('aria-label'), '取消固定')
  const expandedRail = await rail.boundingBox()
  const list = page.getByRole('complementary', { name: '会话列表', exact: true })
  const listBounds = await list.boundingBox()
  assert.ok(expandedRail.width > collapsedRail.width)
  assert.ok(Math.abs(expandedRail.x + expandedRail.width - listBounds.x) < 1)
  assert.equal(await mobileRail.count(), 0)
  assert.equal(await page.locator('.rail-scrim').count(), 0)
  assert.ok(await footerToggle.evaluate((node) => node === document.activeElement))
  await list.getByRole('button', { name: '全部会话', exact: true }).click()
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'true')
  await page.locator('.chat :is(.chat-empty, .transcript)').click({ position: { x: 5, y: 5 } })
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'true')
  assert.equal((await list.boundingBox()).x, listBounds.x)
  await footerToggle.press('Enter')
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'false')
  assert.ok(await footerToggle.evaluate((node) => node === document.activeElement))
  assert.equal(await connections.count(), 1)
  assert.equal(await page.getByRole('button', { name: '连接管理', exact: true }).count(), 1)
  assert.equal(await rail.getByRole('button', { name: '活跃会话', exact: true }).count(), 0)
  assert.equal(await rail.getByRole('button', { name: '用户管理', exact: true }).count(), 0)
  assert.ok(!reads.some((path) => path === api + '/admin/users'))
  const listViews = page.getByRole('navigation', { name: '会话列表视图', exact: true })
  assert.deepEqual(
    await listViews
      .getByRole('button')
      .allTextContents()
      .then((titles) => titles.map((title) => title.trim())),
    ['全部会话', '活跃会话', '目录列表'],
  )
  const activeView = listViews.getByRole('button', { name: '活跃会话', exact: true })
  await statusFilter.selectOption('all')
  assert.deepEqual(await page.getByLabel('筛选值', { exact: true }).locator('option').allTextContents(), [
    '全部',
    '待交互',
    '运行中',
    '未读',
    '异常',
    '未加载',
    '已归档',
  ])
  await activeView.click()
  assert.equal(await statusFilter.inputValue(), 'loaded')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).first().waitFor()
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).waitFor()
  assert.equal(await activeView.getAttribute('aria-pressed'), 'true')
  await listViews.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
  assert.equal(await rail.getByRole('button', { name: '通知设置', exact: true }).count(), 0)
  assert.equal(await rail.getByRole('button', { name: '界面设置', exact: true }).count(), 0)
  await footerToggle.click()
  await openAccountMenu()
  await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
  await profile.waitFor()
  assert.deepEqual(await profile.locator('dt').allTextContents(), ['登录账号', '身份', '登录方式', '工作区'])
  await profile.getByRole('button', { name: '修改密码', exact: true }).click()
  const changePassword = page.getByRole('dialog', { name: '修改密码', exact: true })
  await changePassword.getByRole('button', { name: '取消', exact: true }).click()
  assert.equal(await footerToggle.getAttribute('aria-expanded'), 'true')
  assert.equal(await rail.getByRole('button', { name: '操作记录', exact: true }).count(), 0)
  await openFullManagement('项目 A', 'east')
  for (const name of ['查看操作记录', '归档', '快捷动作'])
    assert.equal(await menu.getByRole('button', { name, exact: true }).count(), 0)
  await menu.getByLabel('关闭会话管理').click()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'light')
  const listWidth = () => list.evaluate((node) => node.offsetWidth)
  assert.equal(await listWidth(), 372)
  const separator = page.getByRole('separator', { name: '调整会话列表宽度' })
  const divider = await separator.boundingBox()
  const x = divider.x + divider.width / 2
  const y = divider.y + divider.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 36, y, { steps: 4 })
  assert.equal(await listWidth(), 408)
  await page.mouse.up()
  await separator.press('ArrowRight')
  assert.equal(await listWidth(), 420)
  assert.equal(await separator.getAttribute('aria-valuenow'), '420')
  await page.setViewportSize({ width: 800, height: 800 })
  assert.equal(await listWidth(), 294)
  await page.setViewportSize({ width: 1280, height: 800 })
  assert.equal(await listWidth(), 420)
  const appearance = page.getByRole('dialog', { name: '系统设置', exact: true })
  const editAppearance = () => rail.getByRole('button', { name: '系统设置', exact: true }).click()
  const saveAppearance = () => appearance.getByRole('button', { name: '保存设置', exact: true }).click()
  const margin = appearance.getByRole('slider', { name: '桌面正文宽度' })
  await editAppearance()
  await appearance.waitFor()
  const settingsEntry = rail.getByRole('button', { name: '系统设置', exact: true })
  assert.equal(await settingsEntry.getAttribute('aria-expanded'), 'true')
  const railBounds = await rail.boundingBox()
  const panelBounds = await appearance.boundingBox()
  assert.ok(panelBounds.x > railBounds.x + railBounds.width && panelBounds.width > 750)
  await appearance.getByLabel('主题', { exact: true }).selectOption('dark')
  assert.equal(await margin.inputValue(), '90')
  assert.equal(await margin.getAttribute('max'), '100')
  const percent = appearance.getByRole('spinbutton', { name: '正文宽度百分比' })
  await margin.fill('80')
  assert.equal(await percent.inputValue(), '80')
  await percent.fill('100')
  assert.equal(await margin.inputValue(), '100')
  await percent.fill('20')
  await percent.blur()
  assert.equal(await percent.inputValue(), '100')
  await percent.fill('')
  await percent.pressSequentially('60')
  assert.equal(await margin.inputValue(), '60')
  await appearance.getByRole('tab', { name: '交互', exact: true }).click()
  await appearance.getByLabel('待处理交互', { exact: true }).selectOption('false')
  await saveAppearance()
  await appearance.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  await appearance.getByRole('button', { name: '关闭设置', exact: true }).click()
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  assert.equal(await initialBanner.count(), 0)
  await page.locator('.thread-row').filter({ hasText: '项目 B' }).click()
  const transcript = page.locator('.chat .transcript')
  await transcript.waitFor()
  await page.setViewportSize({ width: 1600, height: 800 })
  for (const region of [transcript, page.locator('.chat .chat-header'), page.locator('.chat .composer')]) {
    const ratio = await region.evaluate((node) => {
      const style = getComputedStyle(node)
      return [style.paddingLeft, style.paddingRight].map(
        (side) => parseFloat(side) / node.parentElement.clientWidth,
      )
    })
    assert.ok(
      ratio.every((side) => Math.abs(side - 0.2) < 0.002),
      String(ratio),
    )
  }
  await page.setViewportSize({ width: 800, height: 800 })
  const narrowComposer = await page.locator('.chat .composer').evaluate((node) => {
    const style = getComputedStyle(node)
    return node.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
  })
  assert.ok(narrowComposer >= 263)
  // A short landscape window on a mouse-driven desktop is still a desktop.
  await page.setViewportSize({ width: 844, height: 390 })
  await separator.waitFor()
  assert.equal(await page.locator('.workspace.mobile-layout').count(), 0)
  assert.equal(await page.locator('.workspace > .rail').isVisible(), true)
  assert.equal(await list.isVisible(), true)
  assert.equal(await page.getByTitle('返回会话列表', { exact: true }).isVisible(), false)
  await page.setViewportSize({ width: 1280, height: 800 })
  assert.equal(await listWidth(), 420)
  assert.ok(
    await page.evaluate(() =>
      Object.keys(localStorage)
        .filter((key) => key.startsWith('codex-rc.workspace.appearance.v1:'))
        .some((key) => {
          const value = JSON.parse(localStorage.getItem(key))
          return value.width === 420 && value.chatWidth === 60
        }),
    ),
  )
  const inlineRequest = page.getByRole('group', { name: '待处理交互', exact: true })
  await inlineRequest.getByText('合成审批', { exact: true }).waitFor()
  assert.equal(interactionWrites.length, 0)
  await editAppearance()
  assert.equal(await margin.inputValue(), '60')
  await appearance.getByRole('tab', { name: '交互', exact: true }).click()
  await appearance.getByLabel('待处理交互', { exact: true }).selectOption('true')
  await saveAppearance()
  await appearance.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  await appearance.getByRole('button', { name: '关闭设置', exact: true }).click()
  await inlineRequest.waitFor({ state: 'detached' })
  // The same request was dismissed in the session list. Changing the global
  // preference must not reopen it or submit an answer.
  assert.equal(await initialBanner.count(), 0)
  await page.getByRole('button', { name: '查看待处理交互', exact: true }).click()
  await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
  await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  assert.equal(interactionWrites.length, 0)
  await editAppearance()
  await appearance.getByLabel('主题', { exact: true }).selectOption('light')
  assert.equal(await appearance.getByRole('tab').count(), 5)
  assert.equal(await appearance.getByRole('button', { name: '启用后台通知' }).count(), 0)
  const theme = appearance.getByLabel('主题', { exact: true })
  assert.equal(await theme.inputValue(), 'light')
  // Read native select options in one DOM operation. Firefox can crash in
  // allTextContents on this select (also reproduced on the unmodified baseline).
  assert.deepEqual(
    await theme.evaluate((select) => Array.from(select.options, (option) => option.textContent)),
    ['跟随系统', '浅色（备用）', '深色（默认）'],
  )
  assert.ok(
    await theme.evaluate(
      (select) => !!select.closest('label').nextElementSibling?.querySelector('input[type=range]'),
    ),
  )
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-settings.png' })
  await connections.click()
  const desktopConnections = page.getByRole('dialog', { name: '连接管理', exact: true })
  await desktopConnections.waitFor()
  await appearance.waitFor({ state: 'detached' })
  assert.equal(await connections.getAttribute('aria-expanded'), 'true')
  assert.equal(await desktopConnections.getByRole('tab', { name: '使用教程', exact: true }).count(), 0)
  const tutorialEntry = rail.getByRole('button', { name: '使用教程', exact: true })
  const writeCountBeforeTutorial = writes.length
  await tutorialEntry.click()
  const desktopTutorial = page.getByRole('dialog', { name: '使用教程', exact: true })
  await desktopTutorial.getByRole('heading', { name: /安装与启动 SSH/ }).waitFor()
  await desktopConnections.waitFor({ state: 'detached' })
  assert.equal(await tutorialEntry.getAttribute('aria-current'), 'page')
  const tutorial = desktopTutorial.locator('.connection-tutorial')
  const platformTabs = tutorial.getByRole('tablist', { name: '教程平台' })
  assert.equal(
    await platformTabs.getByRole('tab', { name: 'Linux 平台' }).getAttribute('aria-selected'),
    'true',
  )
  assert.ok((await tutorial.innerText()).includes('sudo apt install openssh-server'))
  assert.ok((await tutorial.innerText()).includes('codex app-server daemon start'))
  assert.ok((await tutorial.innerText()).includes('ssh_known_hosts'))
  assert.ok((await tutorial.innerText()).includes('运行 Codex RC 的主机'))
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
  assert.ok((await tutorial.innerText()).includes('Web 登录密码'))
  await platformTabs.getByRole('tab', { name: 'Windows 平台' }).press('ArrowRight')
  await tutorial.getByRole('heading', { name: /下载与安装 FRP/ }).waitFor()
  const frpText = await tutorial.innerText()
  for (const snippet of [
    'frps.toml',
    'frpc.toml',
    'allowPorts',
    'transport.tls.trustedCaFile',
    'https://rc.example.com:16202',
  ])
    assert.ok(frpText.includes(snippet))
  assert.equal(
    await tutorial.getByRole('link', { name: /FRP 官方下载/ }).getAttribute('href'),
    'https://github.com/fatedier/frp/releases',
  )
  await platformTabs.getByRole('tab', { name: 'FRP', exact: true }).press('ArrowRight')
  await tutorial.getByRole('heading', { name: /下载与安装 Tailscale/ }).waitFor()
  const tailscaleText = await tutorial.innerText()
  assert.ok(tailscaleText.includes('运行 Codex RC 的主机'))
  for (const snippet of [
    'sudo tailscale up',
    'sudo tailscale serve --bg https://127.0.0.1:6202',
    'https://rc-node.example.ts.net',
  ])
    assert.ok(tailscaleText.includes(snippet))
  assert.ok(!tailscaleText.includes('https+insecure'))
  assert.equal(
    await tutorial.getByRole('link', { name: /Tailscale 官方下载/ }).getAttribute('href'),
    'https://tailscale.com/download',
  )
  assert.equal(writes.length, writeCountBeforeTutorial)
  await connections.click()
  await desktopTutorial.waitFor({ state: 'detached' })
  await desktopConnections.getByRole('button', { name: '添加 Codex 设备', exact: true }).waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/workspace-connections.png' })
  await editAppearance()
  await desktopConnections.waitFor({ state: 'detached' })
  await page.keyboard.press('Escape')
  await appearance.waitFor({ state: 'detached' })
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
  await page.setViewportSize({ width: 390, height: 800 })
  await page.getByTitle('返回会话列表', { exact: true }).click()
  assert.equal(await separator.count(), 0)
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
  await assertListActionRow(true)
  await page.getByRole('button', { name: '目录列表', exact: true }).click()
  await assertListActionRow(true)
  await page.getByRole('button', { name: '全部会话', exact: true }).click()
  await page.setViewportSize({ width: 390, height: 800 })
  await assertListActionRow(true)
  const mobileCreate = page.locator('.list-header').getByRole('button', { name: '新建会话', exact: true })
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
  assert.equal(await accountMenu.locator('.account-avatar').count(), 0)
  await accountMenu.locator('.navigation-icon svg').waitFor()
  await accountMenu.click()
  await mobileRail.waitFor()
  await assertBrandDivider(mobileRail)
  const mobileBrand = mobileRail.getByRole('group', { name: 'Codex RC', exact: true })
  const brandBox = await mobileBrand.boundingBox()
  const drawerAccount = await mobileRail.locator('.rail-account').boundingBox()
  assert.ok(brandBox && drawerAccount && brandBox.y + brandBox.height <= drawerAccount.y)
  await page.mouse.click(365, 250)
  await mobileRail.waitFor({ state: 'detached' })
  assert.ok(await accountMenu.evaluate((node) => node === document.activeElement))
  await accountMenu.click()
  assert.ok(await mobileRail.locator('.rail-version').evaluate((node) => node === document.activeElement))
  assert.equal(await mobileRail.locator('.rail-account .account-avatar').count(), 1)
  await railAccount.click()
  const profileItem = mobileRail.getByRole('menuitem', { name: '用户资料' })
  await profileItem.waitFor()
  const itemBox = await profileItem.boundingBox()
  assert.ok(itemBox.y >= 0 && itemBox.y + itemBox.height <= drawerAccount.y)
  await page.keyboard.press('Escape')
  await mobileRail.locator('.rail-version').focus()
  assert.equal(await mobileRail.locator('.rail-toggle').count(), 0)
  const drawerToggleBox = await mobileRail.locator('.rail-repository').boundingBox()
  assert.ok(drawerAccount.y >= drawerToggleBox.y + drawerToggleBox.height)
  await page.keyboard.press('Shift+Tab')
  assert.ok(await railAccount.evaluate((node) => node === document.activeElement))
  await page.keyboard.press('Shift+Tab')
  const repositoryLink = mobileRail.locator('.rail-repository')
  assert.ok(await repositoryLink.evaluate((node) => node === document.activeElement))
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
  await mobileRail.getByRole('button', { name: '使用教程', exact: true }).click()
  const mobileTutorial = page.getByRole('dialog', { name: '使用教程', exact: true })
  await mobileTutorial.waitFor()
  await page.setViewportSize({ width: 320, height: 720 })
  for (const [tab, heading] of [
    ['Windows 平台', '安装与启动 SSH'],
    ['FRP', '下载与安装 FRP'],
    ['Tailscale', '下载与安装 Tailscale'],
  ]) {
    await mobileTutorial.getByRole('tab', { name: tab, exact: true }).click()
    await mobileTutorial.getByRole('heading', { name: new RegExp(heading) }).waitFor()
    assert.ok(
      await mobileTutorial
        .locator('.connection-tutorial')
        .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
    )
  }
  await page.setViewportSize({ width: 390, height: 800 })
  await mobileTutorial.getByRole('button', { name: '关闭使用教程' }).click()
  await page.getByRole('button', { name: '展开导航侧栏' }).click()
  await mobileRail.getByRole('button', { name: /^Codex RC v/ }).click()
  const versionPanel = page.getByRole('dialog', { name: '版本信息' })
  await versionPanel.getByText(/^当前版本 v/).waitFor()
  await versionPanel.getByRole('button', { name: '关闭版本信息' }).click()
  await accountMenu.click()
  await mobileRail.getByRole('button', { name: '系统设置', exact: true }).click()
  await appearance.getByLabel('主题', { exact: true }).waitFor()
  assert.equal(await appearance.getByRole('tab').count(), 5)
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
