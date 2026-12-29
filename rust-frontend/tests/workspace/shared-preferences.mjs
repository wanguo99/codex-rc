import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const swipeChoice = (dialog) => dialog.getByRole('combobox', { name: '手机会话左滑' })
const showButton = (dialog, name) => dialog.getByRole('switch', { name, exact: true })
const chatLabels = ['工作计划按钮', 'SSH 终端按钮', 'Plan 模式开关']

test('appearance: desktop and phone share settings without sharing window state', async () => {
  const personal = { revision: 1, settings: { planStageOrder: 'forward' } }
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      const { page } = ctx
      await loginWorkspace(ctx)
      const divider = page.getByRole('separator', { name: '调整会话列表宽度' })
      await divider.press('ArrowRight')
      const width = await divider.getAttribute('aria-valuenow')
      const open = page.getByRole('button', { name: '系统设置', exact: true })
      await open.hover()
      const expanded = page.locator('.workspace.rail-expanded')
      await expanded.waitFor()
      await open.click()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.waitFor()
      // While the pointer is still on the rail, the dialog must already be
      // at the same offset it will use when the pointer enters the panel.
      assert.equal(await expanded.count(), 0)
      await dialog.getByLabel('主题', { exact: true }).selectOption('dark')
      await dialog.getByRole('slider').fill('64')
      await dialog.getByRole('tab', { name: '交互', exact: true }).click()
      const order = dialog.getByRole('combobox', { name: '计划阶段顺序' })
      assert.equal(await order.count(), 0)
      assert.equal(await swipeChoice(dialog).inputValue(), 'plan')
      for (const name of chatLabels) assert.ok(await showButton(dialog, name).isChecked())
      await swipeChoice(dialog).selectOption({ label: '会话菜单' })
      await showButton(dialog, '工作计划按钮').uncheck()
      await showButton(dialog, 'Plan 模式开关').uncheck()
      await dialog.getByRole('tab', { name: '终端', exact: true }).click()
      await dialog.getByRole('switch', { name: '系统粘贴前提示' }).uncheck()
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
      await dialog.waitFor({ state: 'detached' })
      assert.deepEqual(Object.keys(personal.settings).sort(), [
        'autoInteractionPopup',
        'chatButtons',
        'chatSwipeLeft',
        'chatWidth',
        'confirmSystemPaste',
        'mutedSessions',
        'notifications',
        'planStageOrder',
        'pushFollowsPopup',
        'renderAllMessages',
        'sessionMenuActions',
        'sessionMenuOrder',
        'statusFields',
        'syncReading',
        'terminalPasteEnter',
        'theme',
      ])
      assert.equal(personal.settings.planStageOrder, 'forward')
      assert.equal(personal.settings.chatSwipeLeft, 'menu')
      assert.deepEqual(personal.settings.chatButtons, ['terminal'])
      await withWorkspaceFixture(
        async (phone) => {
          phone.updateAttention(false, undefined, false)
          await loginWorkspace(phone)
          const p = phone.page
          await p.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
          await p.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
          await p.getByRole('dialog', { name: '导航侧栏' }).getByRole('button', { name: '系统设置' }).click()
          const settings = p.getByRole('dialog', { name: '系统设置' })
          assert.equal(await settings.getByRole('slider').inputValue(), '64')
          await settings.getByLabel('主题', { exact: true }).selectOption('light')
          await settings.getByRole('tab', { name: '交互', exact: true }).click()
          assert.equal(await settings.getByRole('combobox', { name: '计划阶段顺序' }).count(), 0)
          assert.equal(await swipeChoice(settings).inputValue(), 'menu')
          for (const name of chatLabels)
            assert.equal(await showButton(settings, name).isChecked(), name === 'SSH 终端按钮')
          await showButton(settings, 'SSH 终端按钮').uncheck()
          assert.ok(
            await settings.getByRole('tabpanel').evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
          )
          await settings.getByRole('tab', { name: '终端', exact: true }).click()
          assert.equal(await settings.getByRole('switch', { name: '系统粘贴前提示' }).isChecked(), false)
          await settings.getByRole('button', { name: '保存设置' }).click()
          await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
          await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
          await settings.waitFor({ state: 'detached' })
        },
        { personal, terminal: true, viewport: { width: 375, height: 720 }, hasTouch: true },
      )
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await page.waitForFunction(() => document.documentElement.dataset.theme === 'light')
      assert.equal(await divider.getAttribute('aria-valuenow'), width)
      assert.equal(personal.settings.planStageOrder, 'forward')
      assert.deepEqual(personal.settings.chatButtons, [])
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      await dialog.getByRole('tab', { name: '交互', exact: true }).click()
      for (const name of chatLabels) assert.equal(await showButton(dialog, name).isChecked(), false)
      await dialog.getByRole('button', { name: '恢复默认' }).click()
      assert.equal(await swipeChoice(dialog).inputValue(), 'plan')
      for (const name of chatLabels) assert.ok(await showButton(dialog, name).isChecked())
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
      assert.equal(personal.settings.planStageOrder, 'forward')
      assert.equal(personal.settings.chatSwipeLeft, 'plan')
      assert.deepEqual(personal.settings.chatButtons, ['plan', 'terminal', 'planMode'])
      assert.equal(personal.revision, 4)
    },
    { personal, terminal: true },
  )
})

test('appearance: stale dialog cannot replace another device settings', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const { page } = ctx
      const open = () => page.getByRole('button', { name: '系统设置', exact: true }).click()
      await open()
      const dialog = page.getByRole('dialog', { name: '系统设置' })
      await dialog.getByRole('slider').fill('64')
      await dialog.getByRole('tab', { name: '交互', exact: true }).click()
      assert.equal(await showButton(dialog, 'SSH 终端按钮').count(), 0)
      await showButton(dialog, '工作计划按钮').uncheck()
      personal.revision = 1
      personal.settings = {
        theme: 'dark',
        chatWidth: 88,
        chatSwipeLeft: 'menu',
        chatButtons: ['plan'],
        statusFields: [],
        renderAllMessages: false,
        autoInteractionPopup: false,
        terminalPasteEnter: false,
        confirmSystemPaste: true,
      }
      await page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await dialog.getByRole('button', { name: '保存设置' }).click()
      await dialog.getByRole('alert').filter({ hasText: '其他设备已修改设置' }).waitFor()
      assert.equal(personal.revision, 1)
      assert.equal(personal.settings.chatWidth, 88)
      assert.deepEqual(personal.settings.chatButtons, ['plan'])
      await dialog.getByRole('button', { name: '关闭设置' }).click()
      await open()
      assert.equal(await dialog.getByRole('slider').inputValue(), '88')
      await dialog.getByRole('tab', { name: '交互', exact: true }).click()
      assert.equal(await swipeChoice(dialog).inputValue(), 'menu')
      assert.ok(await showButton(dialog, '工作计划按钮').isChecked())
      assert.equal(await showButton(dialog, 'Plan 模式开关').isChecked(), false)
    },
    { personal },
  )
})
