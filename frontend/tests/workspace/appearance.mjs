import assert from 'node:assert/strict'
import test from 'node:test'
import pkg from '../../package.json' with { type: 'json' }
import { loggedIn } from './logged-in.mjs'

test('appearance: browser chrome follows actual light, dark and system theme changes', async () => {
  await loggedIn(async ({ page, sessionRow, commandWrites }) => {
    async function assertEdges(theme, top, bottom) {
      const edges = await page.evaluate(
        ([top, bottom]) => {
          const workspace = document.querySelector('.workspace').getBoundingClientRect()
          return [top, bottom].map((selector, i) => {
            const element = document.querySelector(selector)
            const style = getComputedStyle(element)
            const rect = element.getBoundingClientRect()
            return {
              layout:
                selector === '.thread-list' && style.position !== 'sticky' ? style.overflowY : style.position,
              color: style.backgroundColor,
              fillsWidth: Math.abs(rect.width - workspace.width) < 2,
              touchesEdge: Math.abs(i === 0 ? rect.top - workspace.top : rect.bottom - workspace.bottom) < 2,
            }
          })
        },
        [top, bottom],
      )
      const expected = {
        color: theme === 'light' ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)',
        fillsWidth: true,
        touchesEdge: true,
      }
      assert.deepEqual(edges, [
        { ...expected, layout: 'sticky' },
        { ...expected, layout: bottom === '.thread-list' ? 'auto' : 'sticky' },
      ])
      assert.equal(await page.locator('.browser-chrome-edge').count(), 0)
    }
    async function assertTheme(theme) {
      await page.waitForFunction((value) => document.documentElement.dataset.theme === value, theme)
      const actual = await page.evaluate(() => {
        const rail = document.querySelector('.tool-rail')
        const active = rail?.querySelector('.rail-tool.active')
        return {
          tint: document.querySelector('meta[name="theme-color"]').content,
          scheme: document.querySelector('meta[name="color-scheme"]').content,
          cssScheme: getComputedStyle(document.documentElement).colorScheme,
          root: getComputedStyle(document.documentElement).backgroundColor,
          body: getComputedStyle(document.body).backgroundColor,
          rail:
            rail?.getClientRects().length && active
              ? [
                  getComputedStyle(rail).backgroundColor,
                  getComputedStyle(active).backgroundColor,
                  getComputedStyle(active).color,
                ]
              : null,
        }
      })
      const light = theme === 'light'
      const background = light ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)'
      assert.deepEqual(actual, {
        tint: light ? '#f5fbff' : '#030a11',
        scheme: theme,
        cssScheme: theme,
        root: background,
        body: background,
        rail: (await page.locator('.tool-rail').isVisible())
          ? light
            ? ['rgb(231, 240, 246)', 'rgb(185, 216, 229)', 'rgb(21, 63, 77)']
            : ['rgb(3, 10, 17)', 'rgb(15, 41, 54)', 'rgb(244, 251, 255)']
          : null,
      })
    }
    async function checkAppearance(settings) {
      const groups = settings.locator('.appearance-group')
      await groups.first().waitFor()
      const opened = () =>
        groups.evaluateAll((items) => items.map((item) => item.getClientRects().length > 0))
      assert.deepEqual(await opened(), [true, false, false, false])
      const layout = settings.getByRole('tab', { name: '外观', exact: true })
      const reading = settings.getByRole('tab', { name: '交互', exact: true })
      await layout.click()
      await reading.click()
      const full = settings.getByLabel('完整渲染已加载消息（辅助阅读）')
      const initial = await full.isChecked()
      await full.setChecked(!initial)
      await reading.click()
      await reading.press('ArrowDown')
      assert.deepEqual(await opened(), [false, false, true, false])
      await reading.click()
      assert.equal(await full.isChecked(), !initial)
      await full.setChecked(initial)
      await layout.click()
      assert.deepEqual(await opened(), [true, false, false, false])
      assert.equal(await settings.getByRole('tab').count(), 5)
    }
    async function selectTheme(value) {
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
      await checkAppearance(settings)
      await settings.getByLabel('主题', { exact: true }).selectOption(value)
      await settings.getByRole('button', { name: '保存设置', exact: true }).click()
      await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
      await settings.waitFor({ state: 'detached' })
    }
    await assertTheme('light')
    const rail = page.getByRole('complementary', { name: '工作台工具', exact: true })
    const picker = rail.locator('.rail-footer .rail-theme-picker')
    const select = picker.getByRole('combobox')
    await select.waitFor()
    assert.equal(await picker.locator('.rail-theme-sun').count(), 1)
    assert.deepEqual(await select.locator('option').allTextContents(), ['深色模式', '浅色模式', '跟随系统'])
    assert.equal(await select.inputValue(), 'light')
    await select.selectOption('dark')
    await assertTheme('dark')
    assert.equal(await picker.locator('.rail-theme-moon').count(), 1)
    await rail.getByRole('button', { name: '固定侧栏', exact: true }).click()
    const desktopLabel = picker.locator('.rail-label')
    await desktopLabel.filter({ hasText: /^深色模式$/ }).waitFor()
    await rail.getByRole('button', { name: 'Codex RC v' + pkg.version, exact: true }).click()
    const versionPanel = page.getByRole('dialog', { name: '版本信息' })
    await versionPanel.getByText('当前版本 v' + pkg.version, { exact: true }).waitFor()
    assert.equal(await versionPanel.getByText('检查更新').count(), 0)
    await versionPanel.getByRole('button', { name: '关闭版本信息' }).click()
    await select.selectOption('light')
    await desktopLabel.filter({ hasText: /^浅色模式$/ }).waitFor()
    await assertTheme('light')
    await rail.getByRole('button', { name: '取消固定', exact: true }).click()
    await selectTheme('dark')
    await assertTheme('dark')
    await selectTheme('light')
    await assertTheme('light')
    await page.reload()
    await sessionRow('项目 A').waitFor()
    await assertTheme('light')
    await page.emulateMedia({ colorScheme: 'dark' })
    await select.selectOption('system')
    await assertTheme('dark')
    await page.emulateMedia({ colorScheme: 'light' })
    await assertTheme('light')
    await page.setViewportSize({ width: 390, height: 844 })
    await page.locator('.workspace.mobile-layout').waitFor()
    await assertTheme('light')
    await assertEdges('light', '.list-header', '.thread-list')
    await page.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
    const drawer = page.getByRole('dialog', { name: '导航侧栏', exact: true })
    await drawer
      .locator('.rail-theme-picker .rail-label')
      .filter({ hasText: /^跟随系统$/ })
      .waitFor()
    const mobilePicker = drawer.locator('.rail-theme-picker').getByRole('combobox')
    assert.equal(await mobilePicker.inputValue(), 'system')
    await mobilePicker.selectOption('dark')
    await assertTheme('dark')
    await assertEdges('dark', '.list-header', '.thread-list')
    assert.equal(await mobilePicker.inputValue(), 'dark')
    await mobilePicker.selectOption('light')
    await assertTheme('light')
    await mobilePicker.selectOption('system')
    await page.emulateMedia({ colorScheme: 'dark' })
    await assertTheme('dark')
    await page.emulateMedia({ colorScheme: 'light' })
    await assertTheme('light')
    await mobilePicker.selectOption('dark')
    await assertTheme('dark')
    await drawer.getByRole('button', { name: '系统设置', exact: true }).click()
    const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
    await checkAppearance(settings)
    assert.equal(await settings.getByLabel('主题', { exact: true }).inputValue(), 'dark')
    await settings.getByLabel('主题', { exact: true }).selectOption('system')
    await settings.getByRole('button', { name: '保存设置', exact: true }).click()
    await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
    await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
    await settings.waitFor({ state: 'detached' })
    await sessionRow('项目 A').locator('.thread-row').click()
    const composer = page.locator('.chat .composer textarea')
    await composer.fill('保留的合成草稿')
    assert.equal(await page.locator('.account-trigger').count(), 0)
    for (const [width, height, theme] of [
      [390, 844, 'light'],
      [320, 720, 'dark'],
      [650, 390, 'light'],
      [390, 420, 'dark'],
    ]) {
      await page.setViewportSize({ width, height })
      await page.emulateMedia({ colorScheme: theme })
      await assertTheme(theme)
      await page.waitForFunction((value) => {
        const height = document.querySelector('.workspace').getBoundingClientRect().height
        return Math.abs(height - value) < 2
      }, height)
      await assertEdges(theme, '.chat-header', '.status-strip')
      assert.equal(await composer.inputValue(), '保留的合成草稿')
      assert.ok(
        await composer.evaluate((node) => {
          const bounds = node.getBoundingClientRect()
          const visible = window.visualViewport
          return (
            node === document.activeElement &&
            bounds.top >= (visible?.offsetTop ?? 0) &&
            bounds.bottom <= (visible?.offsetTop ?? 0) + (visible?.height ?? innerHeight)
          )
        }),
      )
    }
    await page.getByRole('button', { name: '返回会话列表', exact: true }).click()
    const account = page.locator('.list-header .account-trigger')
    await account.click()
    const navigationDrawer = page.getByRole('dialog', { name: '导航侧栏', exact: true })
    const railAccount = navigationDrawer.getByRole('button', { name: /用户账户菜单$/ })
    await railAccount.click()
    const menu = navigationDrawer.getByRole('menu', { name: '用户账户菜单', exact: true })
    await menu.waitFor()
    await page.evaluate(() => {
      const viewport = window.visualViewport
      Object.defineProperties(viewport, {
        scale: { value: 1.25, configurable: true },
        width: { value: 290, configurable: true },
        height: { value: 350, configurable: true },
        offsetLeft: { value: 24, configurable: true },
        offsetTop: { value: 16, configurable: true },
      })
      viewport.dispatchEvent(new Event('resize'))
      viewport.dispatchEvent(new Event('scroll'))
    })
    await page.waitForFunction(() => {
      const menu = document.querySelector('.account-popup')?.getBoundingClientRect()
      const rail = document.querySelector('.rail-drawer')?.getBoundingClientRect()
      return (
        menu &&
        rail &&
        rail.left >= 24 &&
        rail.right <= 314 &&
        rail.top >= 16 &&
        rail.bottom <= 366 &&
        menu.left >= rail.left &&
        menu.right <= rail.right
      )
    })
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
    assert.ok(await railAccount.evaluate((node) => node === document.activeElement))
    await page.keyboard.press('Escape')
    await navigationDrawer.waitFor({ state: 'detached' })
    assert.ok(await account.evaluate((node) => node === document.activeElement))
    assert.equal(commandWrites.length, 0)
  })
})
