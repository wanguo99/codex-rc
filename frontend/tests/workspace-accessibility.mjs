// Local automated accessibility baseline; does not replace real-device or manual review.
import assert from 'node:assert/strict'
import axe from 'axe-core'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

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
  await survey(page, 'desktop-session-list')
  await page.getByRole('button', { name: '固定侧栏', exact: true }).press('Enter')
  await page.locator('.workspace.rail-expanded').waitFor()
  await page.getByRole('button', { name: '连接管理', exact: true }).click()
  const connections = page.getByRole('dialog', { name: '连接管理', exact: true })
  await connections.locator('.environment-card').first().waitFor()
  await survey(page, 'desktop-connections')
  await connections.getByRole('button', { name: '关闭管理面板' }).click()
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await survey(page, 'desktop-session-chat')
  await page.setViewportSize({ width: 390, height: 844 })
  await survey(page, 'mobile-viewport-chat')
})
assert.ok(
  results.every(({ violations }) => violations.length === 0),
  JSON.stringify(results),
)
