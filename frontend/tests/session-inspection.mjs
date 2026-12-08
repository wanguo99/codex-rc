import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

export async function openSessionMenu(page) {
  await page.getByRole('button', { name: '当前会话更多操作', exact: true }).click()
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  await menu.waitFor()
  return menu
}

export async function assertSessionInspection(page) {
  const menu = await openSessionMenu(page)
  await menu.getByRole('button', { name: '会话详情', exact: true }).click()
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
  await openSessionMenu(page)
  await menu.getByRole('button', { name: '查找消息', exact: true }).click()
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
