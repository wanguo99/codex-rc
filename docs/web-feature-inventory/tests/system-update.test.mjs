import { test, assert, active, button } from './harness.mjs'
import { workbench, phone, gone } from './workbench.mjs'
import { terminal, openReady } from './terminal-fixture.mjs'

const version = (p) => button(p, /^Codex RC v/)
const panel = (p) => p.getByRole('dialog', { name: '版本信息' })
const updatesPath = '**/api/v2/admin/updates'
const synthetic = {
  state: 'idle',
  channel: 'stable',
  currentCommit: 'a'.repeat(40),
  source: 'github',
  latest: '0.1.0',
  checkedAt: 1700000000,
  managed: true,
  installable: true,
  configurable: true,
  period: 'daily',
  strategy: 'notify',
  revision: null,
  error: null,
  operationId: null,
}
const showSettings = async (p) => {
  await button(p, '系统设置').click()
  const settings = p.getByRole('dialog', { name: '系统设置' })
  await settings.getByRole('tab', { name: '更新' }).click()
  return settings
}
const external = async (link, path) => {
  assert.equal(await link.getAttribute('href'), 'https://github.com/wanguo99/codex-rc' + path)
  assert.equal(await link.getAttribute('target'), '_blank')
  assert.equal(await link.getAttribute('rel'), 'noopener noreferrer')
}

test('普通用户通过版本按钮查看版本和仓库地址，独立更新页只有版本及反馈', () =>
  workbench(async ({ page: p, reads }) => {
    await button(p, '固定侧栏').click()
    const trigger = version(p)
    const dialog = panel(p)
    await trigger.click()
    await dialog.getByText(/^当前版本 v/).waitFor()
    // CHECK update-panel-basic
    assert.equal(await trigger.getAttribute('aria-expanded'), 'true')
    assert.equal(await button(dialog, '检查更新').count(), 0)
    assert.equal(await button(dialog, '开始更新').count(), 0)
    // CHECK update-panel-repo
    await external(dialog.getByRole('link', { name: /GitHub 仓库/ }), '')
    await trigger.click()
    // CHECK update-panel-toggle
    await gone(dialog)
    await trigger.press('Enter')
    const close = button(dialog, '关闭版本信息')
    // CHECK update-panel-enter
    await active(close)
    await p.keyboard.press('Escape')
    // CHECK update-panel-esc
    await gone(dialog)
    await active(trigger)
    await trigger.click()
    await p.locator('.version-panel').click({ position: { x: 5, y: 5 } })
    // CHECK update-panel-mask
    await gone(dialog)
    await trigger.click()
    await close.click()
    // CHECK update-panel-close
    await active(trigger)
    const settings = await showSettings(p)
    // CHECK update-panel-user
    await settings.getByText(/^当前版本 v/).waitFor()
    assert.ok(await settings.getByRole('group', { name: '项目与反馈' }).isVisible())
    assert.equal(await button(settings, '立即检查').count(), 0)
    assert.equal(await button(settings, '保存设置').count(), 0)
    assert.equal(reads.filter((x) => x.endsWith('/admin/updates')).length, 0)
  }))

test('手机版本弹窗键盘循环，触摸遮罩、关闭按钮与侧栏焦点', () =>
  workbench(async ({ page: p }) => {
    const open = button(p, '展开导航侧栏')
    await open.tap()
    await version(p).tap()
    const dialog = panel(p)
    await dialog.waitFor()
    // CHECK update-panel-mobile
    assert.equal(await dialog.getAttribute('aria-modal'), 'true')
    const close = button(dialog, '关闭版本信息')
    await close.press('Shift+Tab')
    // CHECK update-panel-mobile-end
    await active(dialog.getByRole('link', { name: /GitHub 仓库/ }))
    await p.keyboard.press('Tab')
    // CHECK update-panel-mobile-start
    await active(close)
    await close.tap()
    await gone(dialog)
    // CHECK update-panel-mobile-close
    await active(open)
    await open.tap()
    await version(p).tap()
    await p.locator('.version-panel').tap({ position: { x: 5, y: 5 } })
    // CHECK update-panel-mobile-mask
    await gone(dialog)
  }, phone))

test('已授权通道、提交及发行说明从版本面板与设置页分别展示', () =>
  workbench(
    async ({ page: p, reads }) => {
      await button(p, '固定侧栏').click()
      const trigger = version(p)
      await trigger.getByTitle('有版本更新').waitFor()
      // CHECK update-panel-read
      assert.equal(reads.filter((path) => path.endsWith('/admin/updates')).length, 1)
      await trigger.click()
      const box = panel(p)
      // CHECK update-panel-stable
      await box.getByText(/稳定版 · aaaaaaaa.*上次检查/).waitFor()
      // CHECK update-panel-github
      await external(box.getByRole('link', { name: /发现 v0.1.0/ }), '/releases/tag/v0.1.0')
      const settings = await showSettings(p)
      await gone(box)
      // CHECK update-panel-policy-link
      await external(settings.getByRole('link', { name: /发现新版 v0.1.0/ }), '/releases/tag/v0.1.0')
      assert.equal(await button(settings, '保存设置').count(), 0)
      await trigger.click()
      // CHECK update-panel-switch
      await gone(settings)
      await box.waitFor()
    },
    { updates: [] },
  ))

test('版本面板的本地候选指向完整提交，用户资料覆盖进度但不会重放', () => {
  const writes = []
  return workbench(
    async ({ page: p }) => {
      await button(p, '固定侧栏').click()
      await version(p).click()
      const box = panel(p)
      // CHECK update-panel-local
      await box.getByText(/本地构建 v0.1.0 · bbbbbbbb/).waitFor()
      assert.equal(await box.locator('a[href*="releases/tag"]').count(), 0)
      await button(box, '开始更新').click()
      const progress = p.locator('.update-float')
      await progress.waitFor()
      // CHECK update-panel-local-start
      assert.equal(writes[0].target, 'b'.repeat(40))
      await button(box, '关闭版本信息').click()
      await button(p, /用户账户菜单$/).click()
      await p.getByRole('menuitem', { name: '用户资料' }).click()
      await p.getByRole('dialog', { name: '用户资料' }).waitFor()
      // CHECK update-panel-modal
      await gone(progress)
      await button(p, '关闭用户资料').click()
      await progress.waitFor()
      assert.equal(writes.length, 1)
    },
    { updates: writes, localSource: true },
  )
})

for (const reason of ['update', 'restart'])
  test('进度浮窗接管 WSS 提示，收起时恢复连接横幅 ' + reason, () => {
    let hold = false
    return workbench(
      async ({ page: p, controls }) => {
        await button(p, '固定侧栏').click()
        await version(p).click()
        await button(panel(p), '开始更新').click()
        const progress = p.locator('.update-float')
        await progress.getByText(/准备更新/).waitFor()
        hold = true
        if (reason === 'update')
          controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
        else await controls.eventSocket.close({ code: 1012 })
        // CHECK update-panel-restarting
        await progress.getByText(/正在重启服务/).waitFor()
        assert.equal(await p.locator('.service-notice').count(), 0)
        await button(progress, '收起更新进度').click()
        // CHECK update-panel-notice
        await p.locator('.service-notice[data-state="' + reason + '"]').waitFor()
      },
      { updates: [], holdVersions: () => hold },
    )
  })

test('版本面板按顺序区分未查、最新、服务报错、前端报错和预发布候选', () => {
  let response = { ...synthetic, latest: null, checkedAt: null, channel: 'preview' }
  let status = 200
  const posts = []
  return workbench(
    async ({ page: p }) => {
      await button(p, '固定侧栏').click()
      await version(p).click()
      const box = panel(p)
      const check = button(box, '检查更新')
      // CHECK update-panel-preview
      await box.getByText(/含预发布版 · aaaaaaaa.*尚未检查/).waitFor()
      response.checkedAt = 1700000000
      await check.click()
      // CHECK update-panel-latest
      await box.getByText('已是最新版本').waitFor()
      response.error = '模拟版本状态错误'
      await check.click()
      // CHECK update-panel-error
      await box.getByRole('status').filter({ hasText: '模拟版本状态错误' }).waitFor()
      status = 409
      await check.click()
      // CHECK update-panel-check-reject
      await box.getByRole('status').filter({ hasText: '模拟检查被拒绝' }).waitFor()
      status = 200
      response.latest = '0.2.0-rc.1'
      response.error = null
      await check.click()
      // CHECK update-panel-clear
      await box.getByText(/发现 v0.2.0-rc.1/).waitFor()
      assert.equal(await box.getByRole('status').count(), 0)
      assert.equal(posts.length, 4)
      assert.ok(posts.every(({ action, target }) => action === 'check' && target === null))
      assert.equal(new Set(posts.map((r) => r.operationId)).size, 4)
    },
    { updates: [] },
    async ({ page: p }) => {
      await p.route(updatesPath, (route) => {
        const request = route.request()
        if (request.method() === 'POST') posts.push(request.postDataJSON())
        return route.fulfill({
          status,
          json:
            status === 200
              ? { ...response, operationId: posts.at(-1)?.operationId ?? null }
              : { detail: '模拟检查被拒绝' },
        })
      })
    },
  )
})

test('进度浮窗锁定合成终端，收起后输入恢复且不会自动发送', () =>
  terminal(
    async (ctx) => {
      const { p, panel: term, binary } = ctx
      await button(p, '固定侧栏').click()
      await openReady(ctx)
      await version(p).click()
      await button(panel(p), '开始更新').click()
      await p.locator('.update-float').waitFor()
      await button(panel(p), '关闭版本信息').click()
      await gone(panel(p))
      // CHECK update-panel-terminal
      assert.equal(await term.evaluate((el) => el.inert), true)
      await button(p, '收起更新进度').click()
      assert.equal(await term.evaluate((el) => el.inert), false)
      assert.deepEqual(binary, [])
    },
    { updates: [] },
  ))

test('显示进度时暂缓自动刷新静态资源，收起并空闲后恢复刷新', () =>
  workbench(
    async ({ page: p, controls }) => {
      await button(p, '固定侧栏').click()
      await version(p).click()
      await button(panel(p), '开始更新').click()
      const progress = p.locator('.update-float')
      await progress.waitFor()
      await button(panel(p), '关闭版本信息').click()
      const path = new URL(p.url())
      path.search = ''
      path.hash = ''
      await p.route(path.href, (route) =>
        route.request().resourceType() === 'fetch'
          ? route.fulfill({
              contentType: 'text/html',
              body: '<html data-codex-startup><script type="module" src="/assets/index-fixture-next.js"></script></html>',
            })
          : route.fallback(),
      )
      const read = p.waitForResponse((r) => r.url() === path.href && r.request().resourceType() === 'fetch')
      const changes = []
      const isReload = (req) => req.isNavigationRequest() && req.frame() === p.mainFrame()
      p.on('request', (req) => {
        if (isReload(req)) changes.push(req.method())
      })
      await controls.eventSocket.close({ code: 1001 })
      await read
      // The mainline waits 2.5 s after a new build is detected, then 2 s between idle checks.
      await p.waitForTimeout(2900)
      // CHECK update-panel-block-reload
      assert.equal(changes.length, 0)
      assert.ok(await progress.isVisible())
      const reload = p.waitForRequest(isReload)
      await button(progress, '收起更新进度').click()
      await reload
      assert.equal(changes.length, 1)
    },
    { updates: [] },
  ))
