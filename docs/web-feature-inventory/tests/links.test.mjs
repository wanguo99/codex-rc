// Browser opens a real new tab. All HTTPS navigations in these HTTP fixtures are fulfilled locally.
import { test, assert, component, mount, button } from './harness.mjs'
import { workbench, phone } from './workbench.mjs'

async function intercept(p) {
  assert.match(p.url(), /^http:\/\/(localhost|127\.0\.0\.1):/)
  const observed = []
  await p.context().route('https://**/*', async (route) => {
    const r = route.request()
    if (!r.isNavigationRequest()) return route.abort()
    observed.push([r.url(), r.headers().referer ?? ''])
    return route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Fixture</title>' })
  })
  return async (link, how = 'click') => {
    const before = p.url()
    const href = await link.evaluate((a) => a.href)
    assert.ok(href.startsWith('https://'))
    const [child] = await Promise.all([
      p.context().waitForEvent('page', { timeout: 5000 }),
      how === 'tap' ? link.tap() : how === 'key' ? link.press('Enter') : link.click(),
    ])
    await child.waitForLoadState()
    assert.equal(await child.title(), 'Fixture')
    assert.equal(await child.evaluate(() => window.opener), null)
    assert.deepEqual(observed.shift(), [href.split('#')[0], ''])
    assert.equal(child.url(), href)
    assert.equal(p.url(), before)
    await child.close()
    return new URL(href).hostname
  }
}

test('四个教程页签的全部外链均在新页中打开，无来源页引用', async (t) => {
  const p = await component(t)
  const follow = await intercept(p)
  await mount(p, 'app/ConnectionTutorial.vue')
  for (const [name, count] of [
    ['Linux 平台', 3],
    ['Windows 平台', 4],
    ['FRP', 4],
    ['Tailscale', 5],
  ]) {
    await p.getByRole('tab', { name, exact: true }).click()
    const region = p.getByRole('tabpanel', { name, exact: true })
    await region.waitFor()
    const items = region.getByRole('link')
    await items.nth(count - 1).waitFor()
    assert.equal(await items.count(), count)
    for (const link of await items.all()) {
      const destination = await link.evaluate((a) => a.hostname)
      // CHECK guide-link-activated
      assert.equal(await follow(link), destination)
    }
  }
})

test('反馈四条链接支持分别点击与回车，预览保留在原页', async (t) => {
  const p = await component(t)
  const follow = await intercept(p)
  await mount(p, 'ProjectFeedback.vue')
  const links = await p.getByRole('link').all()
  assert.equal(links.length, 4)
  await p.locator('summary').click()
  for (const link of links) {
    // CHECK issue-link-activated
    assert.equal(await follow(link), 'github.com')
    // CHECK issue-link-enter
    assert.equal(await follow(link, 'key'), 'github.com')
    assert.ok(await p.locator('pre').isVisible())
  }
})

test('管理员从侧栏、版本面板与更新页分别进入仓库或指定版本', () =>
  workbench(
    async ({ page: p }) => {
      const follow = await intercept(p)
      await button(p, '固定侧栏').click()
      // CHECK rail-link-activated
      assert.equal(await follow(p.locator('.tool-rail').getByRole('link', { name: /GitHub/ })), 'github.com')
      const version = button(p, /^Codex RC v/)
      await version.getByTitle('有版本更新').waitFor()
      await version.click()
      const dialog = p.getByRole('dialog', { name: '版本信息' })
      // CHECK update-candidate-activated
      assert.equal(await follow(dialog.getByRole('link', { name: /发现 v0.1.0/ })), 'github.com')
      // CHECK update-repo-activated
      assert.equal(await follow(dialog.getByRole('link', { name: /GitHub 仓库/ })), 'github.com')
      await button(p, '系统设置').click()
      const settings = p.getByRole('dialog', { name: '系统设置' })
      await settings.getByRole('tab', { name: '更新' }).click()
      // CHECK update-latest-activated
      assert.equal(await follow(settings.getByRole('link', { name: /发现新版 v0.1.0/ })), 'github.com')
    },
    { updates: [] },
  ))

test('手机侧栏轻点项目仓库保持当前工作台', () =>
  workbench(async ({ page: p }) => {
    const follow = await intercept(p)
    await button(p, '展开导航侧栏').tap()
    // CHECK mobile-link-activated
    assert.equal(
      await follow(p.locator('.tool-rail').getByRole('link', { name: /GitHub/ }), 'tap'),
      'github.com',
    )
  }, phone))
