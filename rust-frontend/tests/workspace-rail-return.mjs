import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const dialog = (root, name) => root.getByRole('dialog', { name, exact: true })
const action = (root, name) =>
  name === '版本信息' ? root.getByTitle(name, { exact: true }) : button(root, name)
const phone = { width: 390, height: 820 },
  wide = { width: 1024, height: 768 },
  short = { width: 1025, height: 300 }
const opener = '展开导航侧栏',
  back = '返回会话列表'
const closeLabels = {
  系统设置: '关闭设置',
  版本信息: '关闭版本信息',
  使用教程: '关闭使用教程',
  连接管理: '关闭管理面板',
  用户管理: '关闭管理面板',
}
const settled = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
async function resize(page, size) {
  await page.setViewportSize(size)
  await page.locator(size === phone ? '.workspace.mobile-layout' : '.workspace:not(.mobile-layout)').waitFor()
  await settled(page)
}

await withWorkspaceFixture(
  async (ctx) => {
    const { page, controls } = ctx
    const errors = [],
      lost = []
    page.on('pageerror', (e) => errors.push(e.name))
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.evaluate(() => {
      window.escapedPanels = 0
      window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') window.escapedPanels++
      })
    })
    async function returned(id, panel, expected) {
      await panel.waitFor({ state: 'detached' })
      await settled(page)
      const focused = await expected.evaluate((e) => {
        const r = e.getBoundingClientRect()
        return (
          document.activeElement === e &&
          r.width > 0 &&
          r.height > 0 &&
          !e.closest('[inert]') &&
          !e.matches(':disabled') &&
          e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
        )
      })
      if (!focused) lost.push(id)
      if (id.endsWith('.short')) assert.deepEqual(await page.evaluate(() => [scrollX, scrollY]), [0, 0])
      assert.equal(await page.evaluate(() => window.escapedPanels), 0, id)
      assert.equal(await dialog(page, '导航侧栏').count(), 0, id)
      console.log(JSON.stringify({ engine, id, focused }))
    }
    async function check(id, name, from, to, how, expected = name) {
      await resize(page, from)
      if (from === phone) await button(page, opener).press('Enter')
      const launch = action(from === phone ? dialog(page, '导航侧栏') : page, name)
      await launch.press('Enter')
      const panel = dialog(page, name)
      const close = button(panel, closeLabels[name])
      await close.waitFor()
      if (name === '系统设置') await button(panel, '保存设置').waitFor()
      await resize(page, to)
      const target = action(page, expected)
      const visibleLauncher = to === wide && expected !== '固定侧栏' ? action(page, name) : null
      if (visibleLauncher) {
        assert.equal(await visibleLauncher.getAttribute('aria-haspopup'), 'dialog', id)
        assert.equal(await visibleLauncher.getAttribute('aria-expanded'), 'true', id)
        if (name !== '版本信息') assert.equal(await visibleLauncher.getAttribute('aria-current'), 'page', id)
      }
      if (how === 'preserve') {
        // Another handler moves focus while the same Escape event is closing this panel.
        await close.evaluate(
          (node, other) => node.addEventListener('keydown', () => other.focus(), { once: true }),
          await target.elementHandle(),
        )
      }
      if (how === 'click') await close.click()
      else if (how === 'tap') await close.tap()
      else await close.press(how === 'preserve' ? 'Escape' : how)
      await returned(id, panel, target)
      if (visibleLauncher) assert.equal(await visibleLauncher.getAttribute('aria-expanded'), 'false', id)
    }
    const account = page.locator('.rail-footer .account-trigger')
    async function profile(id, to, target, from = wide) {
      await resize(page, from)
      if (from === phone) await button(page, opener).press('Enter')
      await account.press('Enter')
      await page.getByRole('menuitem', { name: '用户资料', exact: true }).press('Enter')
      const panel = dialog(page, '用户资料')
      await panel.waitFor()
      await resize(page, to)
      await button(panel, '关闭用户资料').click()
      await returned(id, panel, target)
      assert.equal(await page.getByRole('menu').count(), 0, id)
    }
    // The setting survives the layout change, but the drawer and desktop launchers do not.
    await check('W24-016', '系统设置', phone, wide, 'Escape')
    await check('W24-014', '系统设置', phone, wide, 'click')
    await check('W24-015', '系统设置', phone, phone, 'tap', opener)
    await check('W24-017.list', '系统设置', wide, phone, 'Escape', opener)
    await check('W24-206', '系统设置', wide, wide, 'Enter')
    await check('W24-192', '系统设置', wide, wide, 'preserve', '连接管理')
    await check('W06-005', '连接管理', phone, wide, 'click')
    await check('W06-006', '连接管理', phone, wide, 'Escape')
    await check('W24-470', '使用教程', phone, wide, 'click')
    await check('W24-471', '使用教程', wide, phone, 'tap', opener)
    await check('W24-472', '使用教程', phone, wide, 'Enter')
    await check('W24-596.collapsed', '版本信息', phone, wide, 'Escape', '固定侧栏')
    await check('W24-596.short', '版本信息', phone, short, 'Escape', '固定侧栏')
    await profile('W03-128.short', short, account, phone)
    await button(page, '固定侧栏').press('Enter')
    await page.locator('.workspace.rail-expanded').waitFor()
    await check('W24-594', '版本信息', phone, wide, 'click')
    await check('W24-595', '版本信息', wide, phone, 'tap', opener)
    await check('W24-596.pinned', '版本信息', phone, wide, 'Escape')
    await profile('W03-128', wide, account)
    await profile('W03-129', phone, button(page, opener))
    await resize(page, wide)
    await ctx.sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await check('W24-017.chat', '系统设置', wide, phone, 'Escape', back)
    await check('W24-473', '使用教程', wide, phone, 'Escape', back)
    await profile('W03-130', phone, button(page, back))
    await page.locator('.workspace.mobile-chat').waitFor()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()

    // The second synthetic account can manage users and starts without devices.
    await resize(page, wide)
    await account.click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await button(page, '登录').click()
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    await check('W04-005', '用户管理', phone, wide, 'click')
    await check('W04-006', '用户管理', phone, wide, 'Escape')
    await resize(page, phone)
    const add = button(page, '添加 Codex 设备')
    await add.tap()
    const connectionPanel = dialog(page, '连接管理'),
      form = dialog(page, '新增 SSH 连接')
    await button(form, '关闭新增连接').tap()
    await form.waitFor({ state: 'detached' })
    await button(connectionPanel, '关闭管理面板').tap()
    await returned('W05-102', connectionPanel, add)
    for (const key of [
      'commandWrites',
      'interactionWrites',
      'lifecycleWrites',
      'environmentWrites',
      'enrollmentAttempts',
    ])
      assert.equal(ctx[key].length, 0, key)
    assert.deepEqual(errors, [])
    assert.deepEqual(lost, [])
  },
  { hasTouch: true },
)
