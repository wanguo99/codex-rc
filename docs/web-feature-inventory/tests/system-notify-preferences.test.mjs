import { assert, button, component, test } from './harness.mjs'
import { gone, phone, workbench } from './workbench.mjs'

const types = ['待审批', '待回答', '任务完成', '执行异常']
const keys = ['approval', 'question', 'complete', 'failure']
async function show(p, handheld) {
  if (handheld && !(await button(p, '系统设置').isVisible())) await button(p, '展开导航侧栏').tap()
  await button(p, '系统设置').click()
  const panel = p.getByRole('dialog', { name: '系统设置' })
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const notify = tab('通知')
  await notify.click()
  const follow = panel.getByRole('switch', { name: '系统推送跟随交互弹窗范围' })
  const categories = types.map((name) => panel.getByRole('checkbox', { name, exact: true }))
  await button(panel, '开启推送').waitFor()
  return {
    follow,
    categories,
    panel,
    tab,
    notify,
    save: async () => {
      await button(panel, '保存设置').click()
      await panel.getByText('已保存', { exact: true }).waitFor()
    },
    dismiss: async () => {
      await button(panel, '关闭设置').click()
      await gone(panel)
    },
  }
}

for (const mobile of [false, true])
  test((mobile ? '手机' : '桌面') + '通知页逐项勾选和取消、标签文字、空格、保存及恢复默认', () => {
    const personal = { revision: 0, settings: null }
    return workbench(
      async ({ page: p }) => {
        const { follow, categories, panel, tab, save, dismiss } = await show(p, mobile)
        // CHECK notify-panel-defaults
        assert(!(await follow.isChecked()))
        assert.deepEqual(await Promise.all(categories.map((c) => c.isChecked())), [true, true, true, true])
        await panel.getByText('勿扰会话始终不推送。').waitFor()
        const activate = (el, key) =>
          key === 'tap'
            ? el.tap()
            : key === 'click'
              ? el.click()
              : key === 'label'
                ? el.locator('..').click({ position: { x: 45, y: 10 } })
                : el.press('Space')
        for (const key of mobile ? ['tap'] : ['click', 'label', 'Space']) {
          for (const next of [true, false]) {
            await activate(follow, key)
            // CHECK notify-panel-follow
            assert.equal(await follow.isChecked(), next)
            for (const category of categories) {
              await activate(category, key)
              // CHECK notify-panel-checks
              assert.equal(await category.isChecked(), !next)
            }
          }
        }
        assert.equal(personal.settings, null)
        await follow.check()
        for (const category of categories) await category.uncheck()
        await tab('交互').click()
        await panel.getByLabel('待处理交互', { exact: true }).selectOption({ label: '会话内' })
        await tab('通知').click()
        // CHECK notify-panel-return
        assert(await follow.isChecked())
        assert.deepEqual(await Promise.all(categories.map((c) => c.isChecked())), [
          false,
          false,
          false,
          false,
        ])
        await save()
        // CHECK notify-panel-empty-saved
        assert.deepEqual(personal.settings.notifications, [])
        assert.equal(personal.settings.pushFollowsPopup, true)
        assert.equal(personal.settings.autoInteractionPopup, false)
        await button(panel, '恢复默认').click()
        // CHECK notify-panel-reset
        assert(!(await follow.isChecked()))
        assert.deepEqual(await Promise.all(categories.map((c) => c.isChecked())), [true, true, true, true])
        assert.deepEqual(personal.settings.notifications, [])
        await save()
        // CHECK notify-panel-saved
        assert.deepEqual(personal.settings.notifications, keys)
        assert.equal(personal.settings.pushFollowsPopup, false)
        await dismiss()
      },
      { personal, ...(mobile ? phone : {}) },
    )
  })

test('关闭未保存的账号偏好不会撤销本机即时 Bark 配置，重回通知页读取新状态', () => {
  const personal = { revision: 0, settings: null }
  const local = { enabled: false, bark: false, publicKey: 'BAAA' }
  const requests = []
  return workbench(
    async ({ page: p }) => {
      const { panel, tab, categories, follow, dismiss } = await show(p, false)
      await categories[1].uncheck()
      await follow.check()
      await panel.getByLabel('Bark 设备密钥').fill('demo-only')
      await button(panel, '启用 Bark').click()
      await button(panel, '移除 Bark').waitFor()
      await tab('外观').click()
      await gone(panel.locator('.channels'))
      await tab('通知').click()
      // CHECK notify-panel-remount
      await button(panel, '移除 Bark').waitFor()
      assert(await follow.isChecked())
      assert(!(await categories[1].isChecked()))
      await dismiss()
      const opened = await show(p, false)
      // CHECK notify-panel-cancel
      assert(await opened.categories[1].isChecked())
      assert(!(await opened.follow.isChecked()))
      assert(await button(opened.panel, '移除 Bark').isVisible())
      await button(opened.panel, '恢复默认').click()
      assert(await button(opened.panel, '移除 Bark').isVisible())
      assert.deepEqual(requests, ['GET', 'PUT', 'GET', 'GET'])
      assert.equal(personal.settings, null)
    },
    { personal },
    async ({ page: p }) => {
      await p.route('**/api/v2/notifications', (route) => {
        const request = route.request()
        requests.push(request.method())
        if (request.method() === 'PUT') local.bark = !!request.postDataJSON().barkKey
        return route.fulfill({ json: local })
      })
    },
  )
})

test('恢复本地通知类型仅接纳已知项并采用规范顺序', async (t) => {
  const p = await component(t)
  const values = await p.evaluate(async () => {
    const { loadAppearance } = await import('/src/appearance.ts')
    const read = (notifications, pushFollowsPopup) => {
      localStorage.setItem('local', JSON.stringify({ notifications, pushFollowsPopup }))
      const a = loadAppearance('local')
      return [a.notifications, a.pushFollowsPopup]
    }
    return [read(['failure', 'approval', 'other', 'failure'], true), read([], false), read('approval', 1)]
  })
  // CHECK notify-panel-load
  assert.deepEqual(values, [
    [['approval', 'failure'], true],
    [[], false],
    [keys, false],
  ])
})

test('账号通知偏好带修订号，旧面板不能覆盖新设置', () => {
  const personal = { revision: 0, settings: null }
  return workbench(
    async ({ page: p }) => {
      const { panel, categories } = await show(p, false)
      await categories[0].uncheck()
      personal.revision = 1
      personal.settings = { notifications: ['approval', 'complete'] }
      await button(panel, '保存设置').click()
      // CHECK notify-panel-conflict
      await panel
        .getByRole('alert')
        .getByText(/其他设备已修改设置/)
        .waitFor()
      assert.deepEqual(personal.settings.notifications, ['approval', 'complete'])
      assert(!(await categories[0].isChecked()))
      assert.equal(personal.revision, 1)
    },
    { personal },
  )
})
