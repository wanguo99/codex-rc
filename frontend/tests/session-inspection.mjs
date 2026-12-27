import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

export async function openSessionMenu(page) {
  await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  await menu.waitFor()
  return menu
}

export function commonSessionActions(menu) {
  return menu.getByRole('region', { name: '常用操作', exact: true })
}

export function sessionActionList(menu) {
  return menu.getByRole('region', { name: '全部操作', exact: true })
}

export async function assertMobileMenuPosition(menu) {
  assert.ok(
    await menu.evaluate((node) => {
      const scrim = node.closest('.session-menu-scrim')
      const frame = scrim.getBoundingClientRect()
      const style = getComputedStyle(scrim)
      const rect = node.getBoundingClientRect()
      const bottom = parseFloat(style.paddingBottom)
      return (
        bottom >= 14 &&
        rect.left >= frame.left + 12 &&
        rect.right <= frame.right - 12 &&
        rect.top >= frame.top + parseFloat(style.paddingTop) - 1 &&
        Math.abs(rect.bottom - (frame.bottom - bottom)) < 2
      )
    }),
  )
  if (await sessionActionList(menu).getByRole('button', { name: '展开全部操作', exact: true }).isVisible()) {
    const centers = await commonSessionActions(menu)
      .locator('button.menu-action:not(.terminal-summary)')
      .evaluateAll((nodes) =>
        nodes.map((node) => {
          const rect = node.getBoundingClientRect()
          return (rect.top + rect.height / 2) / window.innerHeight
        }),
      )
    assert.equal(centers.length, 4)
    assert.ok(
      centers.every((center) => center >= 0.6 && center <= 0.84),
      JSON.stringify(centers),
    )
  }
}

// Both sections can contain the same action. Scope the locator to the
// expanded section and leave the default menu untouched for shortcut tests.
export async function allSessionActions(menu) {
  const actions = sessionActionList(menu)
  await actions.locator('button.menu-action').first().waitFor()
  const expand = actions.getByRole('button', { name: '展开全部操作', exact: true })
  if (await expand.isVisible()) {
    assert.equal(await expand.getAttribute('aria-expanded'), 'false')
    await expand.click()
    await actions.getByRole('button', { name: '收起全部操作', exact: true, expanded: true }).waitFor()
  }
  return actions
}

export async function openSessionActions(page) {
  return allSessionActions(await openSessionMenu(page))
}

export async function openDeleteConfirmation(menu) {
  const actions = await allSessionActions(menu)
  const remove = actions.getByRole('button', { name: '永久删除', exact: true })
  assert.ok(await remove.evaluate((node) => node.matches('button.menu-action.menu-danger')))
  await remove.click()
}

export async function assertSessionInspection(page) {
  const actions = await openSessionActions(page)
  await actions.getByRole('button', { name: '会话详情', exact: true }).click()
  const details = page.getByRole('dialog', { name: '会话详情', exact: true })
  await details.getByText('合成任务目标', { exact: true }).waitFor()
  await details.getByText(/合成子会话/).waitFor()
  const exportEvent = page.waitForEvent('download')
  page.once('dialog', (dialog) => dialog.accept())
  await details.getByRole('button', { name: '导出已加载消息', exact: true }).click()
  const file = await exportEvent
  assert.equal(file.suggestedFilename(), 'codex-rc-older-id.json')
  const exportData = JSON.parse(await readFile(await file.path(), 'utf8'))
  assert.equal(exportData.threadId, 'older-id')
  assert.equal(exportData.scope, 'loaded-view')
  await details.getByRole('button', { name: '关闭会话详情', exact: true }).click()
  await openSessionActions(page)
  await actions.getByRole('button', { name: '查找消息', exact: true }).click()
  await page.getByLabel('查找已加载消息', { exact: true }).fill('最近消息')
  await page
    .getByRole('region', { name: '会话内查找', exact: true })
    .getByText('1 / 1', { exact: true })
    .waitFor()
  await page.getByRole('button', { name: '搜索更早历史', exact: true }).click()
  const historyDialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
  await historyDialog.getByRole('button', { name: '开始搜索', exact: true }).click()
  await historyDialog.getByText('合成历史匹配', { exact: true }).waitFor()
  await historyDialog.getByRole('button', { name: '查看原消息', exact: true }).click()
  await historyDialog.getByText('合成历史原文', { exact: true }).waitFor()
  await historyDialog.getByRole('button', { name: '定位已加载消息', exact: true }).click()
  await historyDialog.waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '关闭消息查找', exact: true }).click()
}
