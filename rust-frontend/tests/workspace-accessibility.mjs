// Local automated accessibility baseline; does not replace real-device or manual review.
import assert from 'node:assert/strict'
import axe from 'axe-core'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
import { checkAccessibleControls } from './workspace/accessible-controls.mjs'
import { presentQuestions } from './workspace/question-cards.mjs'

const results = []
async function survey(page, name) {
  await page.evaluate(axe.source)
  const result = await page.evaluate(() =>
    window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    }),
  )
  const violations = result.violations.map(({ id, nodes }) => ({ id, targets: nodes.map((n) => n.target) }))
  console.log(
    JSON.stringify({
      name,
      passes: result.passes.length,
      incomplete: result.incomplete.map(({ id, nodes }) => ({ id, nodes: nodes.length })),
      violations,
    }),
  )
  results.push({ name, violations })
}

await withWorkspaceFixture(async (context) => {
  const { page, origin, sessionRow } = context
  await page.goto(origin)
  await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  await survey(page, 'desktop-login')
  await loginWorkspace(context)
  await page.mouse.move(500, 250)
  await page.locator('.workspace.rail-expanded').waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '扫描会话', exact: true }).waitFor()
  await page.getByRole('button', { name: '快捷处理 项目 B', exact: true }).waitFor()
  await survey(page, 'desktop-session-list')
  await page.getByRole('button', { name: '固定侧栏', exact: true }).press('Enter')
  await page.locator('.workspace.rail-expanded').waitFor()
  await page.getByRole('button', { name: '连接管理', exact: true }).click()
  const connections = page.getByRole('dialog', { name: '连接管理', exact: true })
  await connections.locator('.environment-card').first().waitFor()
  await connections.getByRole('button', { name: '添加 Codex 设备', exact: true }).waitFor()
  await survey(page, 'desktop-connections')
  await connections.getByRole('button', { name: '关闭管理面板' }).click()
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await survey(page, 'desktop-session-chat')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '返回会话列表', exact: true }).waitFor()
  await survey(page, 'mobile-viewport-chat')
  // Inspect the underlying message controls without the floating request.
  const banner = page.getByRole('region', { name: '待处理交互', exact: true })
  await banner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  await banner.waitFor({ state: 'detached' })
  assert.equal(context.interactionWrites.length, 0)
  await survey(page, 'mobile-chat-uncovered')
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.getByText('项目 A 最近消息', { exact: true }).scrollIntoViewIfNeeded()
  await survey(page, 'desktop-chat-uncovered')
  await page.locator('.rail-footer .rail-theme-picker select').selectOption('dark')
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  await survey(page, 'desktop-chat-dark')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '返回会话列表', exact: true }).waitFor()
  await survey(page, 'mobile-chat-dark')
  await page.getByRole('button', { name: '返回会话列表', exact: true }).click()
  context.updateAttention(false, undefined, false)
  presentQuestions(
    context,
    [{ id: 'q1', header: '范围', question: '请确认范围', isOther: true }],
    false,
    true,
  )
  await page.getByRole('button', { name: '关闭异步提问', exact: true }).waitFor()
  await survey(page, 'mobile-async-question')
})
await withWorkspaceFixture(
  async (ctx) => {
    const { page, sessionRow } = ctx
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    const trigger = page.getByRole('button', { name: '展开导航侧栏', exact: true })
    await trigger.press('Enter')
    const rail = page.getByRole('dialog', { name: '导航侧栏', exact: true })
    await rail.waitFor()
    await survey(page, 'mobile-navigation-drawer')
    await rail.getByRole('button', { name: '系统设置', exact: true }).press('Enter')
    const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
    const save = panel.getByRole('button', { name: '保存设置', exact: true })
    await save.waitFor()
    await survey(page, 'mobile-settings')
    if (engine === 'chromium') {
      const session = await page.context().newCDPSession(page)
      try {
        await session.send('Emulation.setPageScaleFactor', { pageScaleFactor: 2 })
        await page.waitForFunction(() => window.visualViewport?.scale > 1.95)
        await save.press('Enter')
        await panel.getByText('已保存', { exact: true }).waitFor()
        await page.waitForFunction(() => document.activeElement?.textContent === '保存设置')
        assert.ok(await save.evaluate((el) => el === document.activeElement && !el.disabled))
        assert.ok(await page.evaluate(() => window.visualViewport.scale > 1.95))
      } finally {
        await session.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
        await session.detach()
      }
    }
    await page.keyboard.press('Escape')
    await panel.waitFor({ state: 'detached' })
    assert.ok(await trigger.evaluate((el) => el === document.activeElement))
    await sessionRow('项目 A').locator('.thread-row').tap()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const more = page.getByRole('button', { name: '当前会话更多操作', exact: true })
    await more.press('Enter')
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    await menu.waitFor()
    await survey(page, 'mobile-session-menu')
    await page.keyboard.press('Escape')
    await menu.waitFor({ state: 'detached' })
    assert.ok(await more.evaluate((el) => el === document.activeElement))
    assert.equal(ctx.commandWrites.length, 0)
    assert.equal(ctx.interactionWrites.length, 0)
  },
  { hasTouch: true, viewport: { width: 390, height: 844 } },
)
assert.ok(
  results.every(({ violations }) => violations.length === 0),
  JSON.stringify(results),
)

await checkAccessibleControls()
