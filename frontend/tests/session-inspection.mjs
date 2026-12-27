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
  // The visual viewport and its layout can update a frame apart when rotating.
  await menu.page().waitForFunction(() => {
    const rect = document.querySelector('.mobile-layout .session-menu-dialog')?.getBoundingClientRect()
    return (
      rect &&
      Math.abs(rect.left) <= 1 &&
      Math.abs(rect.top) <= 1 &&
      Math.abs(innerWidth - rect.right) <= 1 &&
      Math.abs(innerHeight - rect.bottom) <= 1
    )
  })
  assert.equal(await menu.getByRole('button', { name: /展开全部操作|收起全部操作/ }).count(), 0)
  assert.ok(
    await menu.evaluate((node) => {
      const close = node.querySelector('.dialog-close')
      const rect = close.getBoundingClientRect()
      return (
        node.scrollWidth <= node.clientWidth + 1 &&
        rect.width >= 44 &&
        rect.height >= 44 &&
        close.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2))
      )
    }),
  )
}

// Both sections can contain the same action. Only desktop has a collapsed preview.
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
