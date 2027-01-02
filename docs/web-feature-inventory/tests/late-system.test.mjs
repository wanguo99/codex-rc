import { assert, button, field, test } from './harness.mjs'
import { workbench, tick } from './workbench.mjs'

const version = (p) => button(p, /^Codex RC v/)
const settings = (p) => p.getByRole('dialog', { name: '系统设置', exact: true })
const tab = (p, name) => settings(p).getByRole('tab', { name, exact: true })

test('展开侧栏分别悬停教程、设置、版本、更新红点、仓库与三种主题，不触发对应操作', () =>
  workbench(
    async ({ page: p }) => {
      await button(p, '固定侧栏').click()
      const rail = p.locator('.tool-rail')
      const hint = async (el, label) => {
        await el.hover()
        // CHECK late-system-hint
        assert.equal(await el.getAttribute('title'), label)
      }
      for (const name of ['使用教程', '系统设置']) await hint(button(p, name), name)
      await hint(version(p), '版本信息')
      await hint(version(p).locator('.rail-version-number i'), '有版本更新')
      await hint(rail.getByRole('link', { name: /GitHub 仓库/ }), 'GitHub 仓库')
      const picker = field(rail, '界面模式')
      for (const [mode, label] of [
        ['light', '浅色模式'],
        ['dark', '深色模式'],
        ['system', '跟随系统'],
      ]) {
        const write = p.waitForResponse(
          (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
        )
        await picker.selectOption(mode)
        await write
        const control = rail.locator('.rail-theme-picker')
        await p.waitForFunction(
          (label) => document.querySelector('.rail-theme-picker').title === label,
          label,
        )
        await hint(control, label)
      }
      assert.equal(await p.getByRole('dialog').count(), 0)
    },
    { updates: [], personal: { revision: 0, settings: null } },
  ))

test('侧栏设置和版本信息共用延迟下载的模块，使用教程另行按需获取，悬停页签不会请求本机通知', () =>
  workbench(
    async ({ page: p }) => {
      await button(p, '固定侧栏').click()
      const modules = []
      p.on('request', (r) => {
        const chunk = new URL(r.url()).pathname.match(
          /\/(SettingsDialog|NotificationPanel|TutorialPanel)-[^/]+\.js$/,
        )
        if (chunk) modules.push(chunk[1])
      })
      const number = () =>
        p.evaluate(
          () =>
            performance
              .getEntriesByType('resource')
              .filter((x) => /\/(SettingsDialog|NotificationPanel|TutorialPanel)-[^/]+\.js$/.test(x.name))
              .length,
        )
      assert.equal(await number(), 0)
      await button(p, '系统设置').click()
      await tab(p, '外观').waitFor()
      // CHECK late-system-load-settings
      assert.deepEqual(modules, ['SettingsDialog'])
      for (const name of ['外观', '交互', '终端', '状态', '通知', '更新']) {
        const item = tab(p, name)
        await item.hover()
        // CHECK late-system-tab-hint
        assert.equal(await item.getAttribute('title'), name)
        assert.equal(await tab(p, '外观').getAttribute('aria-selected'), 'true')
      }
      assert.deepEqual(modules, ['SettingsDialog'])
      await button(settings(p), '关闭设置').click()
      await version(p).click()
      await button(p, '关闭版本信息').waitFor()
      // CHECK late-system-load-version
      assert.deepEqual(modules, ['SettingsDialog'])
      await button(p, '关闭版本信息').click()
      await button(p, '使用教程').click()
      await button(p, '关闭使用教程').waitFor()
      // CHECK late-system-load-guide
      assert.deepEqual(modules, ['SettingsDialog', 'TutorialPanel'])
    },
    { terminal: true },
  ))

test('状态栏字段首项上移和末项下移的按钮均可点击且无副作用', () =>
  workbench(async ({ page: p }) => {
    await button(p, '系统设置').click()
    await tab(p, '状态').click()
    const live = settings(p)
      .locator('.status-preference')
      .filter({ has: p.locator('input:checked') })
    const labels = async () => (await live.locator('label').allTextContents()).map((s) => s.trim())
    const before = await labels()
    assert.ok(before.length >= 2)
    await button(settings(p), '上移' + before[0]).click()
    // CHECK late-system-field-first
    assert.deepEqual(await labels(), before)
    await button(settings(p), '下移' + before.at(-1)).click()
    // CHECK late-system-field-last
    assert.deepEqual(await labels(), before)
  }))

const block = async (p, chunk, trigger) => {
  await p.route('**/assets/' + chunk + '-*.js', (r) => r.abort('failed'))
  const failure = p.waitForEvent('requestfailed', {
    predicate: (r) => r.url().includes('/assets/' + chunk + '-'),
  })
  await trigger.click()
  await failure
  await tick(p)
  assert.equal(await p.evaluate(() => sessionStorage.getItem('codex-rc.startup-retry')), null)
}

for (const [name, chunk] of [
  ['系统设置', 'SettingsDialog'],
  ['版本信息', 'SettingsDialog'],
  ['使用教程', 'TutorialPanel'],
]) {
  test(name + '延迟分包不可用时没有挂载对应面板，工作台仍保留当前输入', () =>
    workbench(async ({ page: p, open, input }) => {
      await open()
      await input.fill('当前编辑')
      await button(p, '固定侧栏').click()
      const trigger = name === '版本信息' ? version(p) : button(p, name)
      await block(p, chunk, trigger)
      // CHECK late-system-load-missing
      assert.equal(await p.getByRole('dialog', { name, exact: true }).count(), 0)
      assert.equal(await input.inputValue(), '当前编辑')
    }),
  )
}

test('本机通知分包不可用时仍可独立调整和保存账号通知设置', () =>
  workbench(
    async ({ page: p }) => {
      await button(p, '系统设置').click()
      const panel = settings(p)
      const reads = []
      p.on('request', (r) => {
        if (r.url().includes('/notifications')) reads.push(r.url())
      })
      await block(p, 'NotificationPanel', tab(p, '通知'))
      const toggle = panel.getByRole('switch', { name: '系统推送跟随交互弹窗范围' })
      // CHECK late-system-load-notification
      assert.ok(await toggle.isVisible())
      assert.deepEqual(reads, [])
      const prior = await toggle.isChecked()
      await toggle.click()
      const write = p.waitForResponse(
        (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
      )
      await button(panel, '保存设置').click()
      const response = await write
      assert.equal(response.status(), 200)
      assert.equal(response.request().postDataJSON().settings.pushFollowsPopup, !prior)
    },
    { personal: { revision: 0, settings: null } },
  ))
