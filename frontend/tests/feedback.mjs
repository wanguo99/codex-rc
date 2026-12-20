import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

for (const admin of [false, true]) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(6500)
      const external = []
      page.on('request', (r) => {
        if (
          r.url().includes('github.com') ||
          r.url().includes('/support/tickets') ||
          (!admin && r.url().includes('/admin/updates'))
        )
          external.push(r.url())
      })
      await loginWorkspace(ctx)
      if (!admin) await page.getByRole('button', { name: '展开导航侧栏' }).click()
      assert.equal(await page.getByRole('button', { name: '工单系统' }).count(), 0)
      await page.getByRole('button', { name: '系统设置', exact: true }).click()
      const panel = page.getByRole('dialog', { name: '系统设置' })
      const tabs = panel.getByRole('tab')
      await tabs.first().waitFor()
      assert.equal(await tabs.count(), admin ? 4 : 5)
      for (const width of admin ? [1280] : [320, 375, 430]) {
        await page.setViewportSize({ width, height: 700 })
        const rows = await tabs.evaluateAll((items) =>
          items.map((el) => ({
            left: el.offsetLeft,
            title: el.innerText.trim(),
            icon: el.querySelector('svg').getBoundingClientRect().width,
            font: parseFloat(getComputedStyle(el).fontSize),
            fits: el.scrollWidth <= el.clientWidth + 1 && el.offsetHeight >= 44,
          })),
        )
        assert.equal(new Set(rows.map((row) => row.left)).size, 1)
        assert.ok(
          rows.every(
            (row) =>
              row.fits && row.title.length === 2 && row.icon === 16 && row.font <= (width <= 660 ? 11 : 13),
          ),
        )
      }
      await page.setViewportSize({ width: 320, height: 640 })
      assert.equal(await panel.getByRole('tablist').getAttribute('aria-orientation'), 'vertical')
      for (const tab of await tabs.all()) {
        await tab.click()
        const section = panel.getByRole('tabpanel')
        await section.waitFor()
        assert.ok(
          await section.evaluate(
            (el) =>
              el.scrollWidth <= el.clientWidth + 1 &&
              el.getBoundingClientRect().left >=
                el.parentElement.querySelector('[role=tablist]').getBoundingClientRect().right - 1,
          ),
          await tab.innerText(),
        )
      }
      await tabs.first().click()
      await tabs.first().press('End')
      await panel.getByRole('tab', { name: '更新', selected: true }).waitFor()
      const feedback = panel.getByRole('group', { name: '项目与反馈' })
      await feedback.waitFor()
      for (const [name, path] of [
        ['提交问题', '/issues/new/choose'],
        ['查看已有问题', '/issues'],
        ['更新日志', '/releases'],
        ['GitHub 仓库', ''],
      ]) {
        const link = feedback.getByRole('link', { name, exact: true })
        assert.equal(await link.getAttribute('href'), 'https://github.com/wanguo99/codex-rc' + path)
        assert.equal(await link.getAttribute('target'), '_blank')
        assert.match(await link.getAttribute('rel'), /noreferrer/)
        assert.equal(await link.locator('svg').count(), 1)
      }
      assert.equal(await panel.getByRole('button', { name: '立即检查' }).count(), Number(admin))
      assert.ok(await feedback.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
      await page.evaluate(() =>
        Object.defineProperty(navigator, 'clipboard', {
          value: {
            writeText: async (text) => {
              window.diagnostic = text
            },
          },
        }),
      )
      await feedback.getByRole('button', { name: '复制诊断信息' }).click()
      await feedback.getByText('已复制诊断信息').waitFor()
      const info = await page.evaluate(() => window.diagnostic)
      assert.match(
        info,
        /^Codex RC v[\d.rc-]+\n浏览器：(Chrome|Safari|Edge|Firefox|其他)\n系统：(Linux|Windows|Android|iOS|macOS|其他)$/,
      )
      assert.deepEqual(external, [])
    },
    admin ? { updates: [] } : { viewport: { width: 320, height: 640 }, hasTouch: true, terminal: true },
  )
}
console.log(
  'PASS public issue links, local-only diagnostics, scoped update controls and narrow layout: ' + engine,
)
