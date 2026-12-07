import assert from 'node:assert/strict'
import { assertAccountConnection } from './connection-status.mjs'

export async function runRecoveryMarkers(context) {
  const {
    state,
    versions,
    publish,
    page,
    a2,
    sessionRow,
    status,
    lifecycleWrites,
    api,
    created,
    row,
    openFullManagement,
    menu,
    managementRow,
    commandRecords,
    showSessionList,
    statusFilter,
    preferences,
    controls,
  } = context
  controls.interruptRead = true
  state.revision++
  versions.west.revision++
  publish()
  const recovery = page.getByText('连接异常，正在自动重连…', { exact: true })
  await recovery.waitFor()
  // Browser recovery is separate from the last confirmed device overview.
  await assertAccountConnection(page, 'online')
  controls.interruptRead = false
  await recovery.waitFor({ state: 'detached' })
  await assertAccountConnection(page, 'online')
  await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
  a2.attached = a2.canSend = false
  await sessionRow('辅助项目').locator('.thread-row').click()
  const attach = page.getByRole('button', { name: '接入会话', exact: true })
  await attach.waitFor()
  assert.equal(await page.getByRole('button', { name: '恢复会话', exact: true }).count(), 0)
  const modelOptions = status.getByRole('button', { name: /^模型与权限：.+/ })
  assert.equal(await modelOptions.isEnabled(), false)
  assert.equal(lifecycleWrites.length, 10)
  await attach.click()
  await attach.waitFor({ state: 'detached' })
  assert.equal(lifecycleWrites.length, 11)
  assert.equal(lifecycleWrites.at(-1).path, api + '/targets/east/threads/' + a2.id + '/resume')
  await modelOptions.click()
  await page.getByRole('dialog', { name: '模型与权限设置' }).waitFor()
  await page.getByRole('button', { name: '关闭模型与权限设置', exact: true }).click()
  created.push({ target: 'west', thread: row('delete-blocked', '占用测试会话') })
  versions.west.revision++
  publish()
  await openFullManagement('占用测试会话')
  await menu.getByRole('button', { name: '永久删除', exact: true }).click()
  const occupiedDelete = page.getByRole('dialog', { name: '永久删除会话', exact: true })
  await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
  await occupiedDelete
    .getByText('该会话仍在其他地方使用，暂不能删除。已核验活跃引用：2 个。', { exact: true })
    .waitFor()
  assert.equal(lifecycleWrites.length, 12)
  await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
  assert.equal(await menu.getByText('操作结果待核对', { exact: true }).count(), 0)
  await menu.getByTitle('关闭会话管理').click()
  await managementRow('占用测试会话').waitFor()
  // A previous browser's unknown deletion is persisted server-side, not in this tab.
  const oldDelete = {
    targetId: 'west',
    threadId: 'delete-blocked',
    operationId: '72c653a1-1fb0-466f-ad9e-d104dce19203',
    action: 'delete',
    state: 'unknown',
    reviewed: false,
    updatedAt: 123,
  }
  commandRecords.push(oldDelete)
  await openFullManagement('占用测试会话')
  await menu.getByRole('button', { name: '永久删除', exact: true }).click()
  await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
  await occupiedDelete.getByText('请先核对上次会话操作。', { exact: true }).waitFor()
  assert.equal(await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).isEnabled(), false)
  assert.equal(lifecycleWrites.length, 12)
  await occupiedDelete.getByRole('button', { name: '核对上次操作', exact: true }).click()
  const deletionHistory = page.getByRole('dialog', { name: '会话操作记录' })
  const previousDelete = deletionHistory
    .locator('.operation-history-item')
    .filter({ hasText: oldDelete.operationId })
  await previousDelete.getByText('结果未知', { exact: true }).waitFor()
  page.once('dialog', (dialog) => dialog.dismiss())
  await previousDelete.getByRole('button', { name: '已在原终端核对', exact: true }).click()
  assert.equal(oldDelete.reviewed, false)
  page.once('dialog', (dialog) => dialog.accept())
  await previousDelete.getByRole('button', { name: '已在原终端核对', exact: true }).click()
  await previousDelete.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
  assert.equal(oldDelete.reviewed, true)
  assert.equal(lifecycleWrites.length, 12)
  await deletionHistory.getByRole('button', { name: '关闭操作记录', exact: true }).click()
  await openFullManagement('占用测试会话')
  await menu.getByRole('button', { name: '永久删除', exact: true }).click()
  await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
  await occupiedDelete
    .getByText('该会话仍在其他地方使用，暂不能删除。已核验活跃引用：2 个。', { exact: true })
    .waitFor()
  assert.equal(lifecycleWrites.length, 13)
  await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
  await menu.getByTitle('关闭会话管理').click()
  // The list ellipsis reveals personal markers and a confirmed deletion shortcut; no touch gesture.
  await page.setViewportSize({ width: 390, height: 800 })
  await showSessionList()
  const quickFilter = statusFilter
  await quickFilter.selectOption('all')
  const quickEntry = sessionRow('占用测试会话')
  const quickRow = quickEntry.locator('.thread-row')
  const quickActions = quickEntry.locator('.row-quick-actions')
  const quickToggle = quickEntry.locator('.row-more')
  assert.equal(await quickActions.count(), 0)
  // A horizontal touch pointer gesture must not open the action panel.
  await quickRow.dispatchEvent('pointerdown', {
    pointerType: 'touch',
    pointerId: 41,
    isPrimary: true,
    clientX: 160,
    clientY: 100,
  })
  await quickRow.dispatchEvent('pointermove', {
    pointerType: 'touch',
    pointerId: 41,
    isPrimary: true,
    clientX: 30,
    clientY: 100,
  })
  await quickRow.dispatchEvent('pointerup', {
    pointerType: 'touch',
    pointerId: 41,
    isPrimary: true,
    clientX: 30,
    clientY: 100,
  })
  assert.equal(await quickActions.count(), 0)
  await quickToggle.click()
  assert.deepEqual(await quickActions.getByRole('button').allTextContents(), ['待办', '置顶', '隐藏', '删除'])
  await page.setViewportSize({ width: 320, height: 800 })
  assert.ok(
    await quickActions.evaluate((el) => {
      const row = el.closest('.thread-entry').getBoundingClientRect()
      const panel = el.getBoundingClientRect()
      return (
        panel.left >= row.left &&
        panel.right <= row.right &&
        [...el.querySelectorAll('button')].every((button) => {
          const r = button.getBoundingClientRect()
          return r.width > 0 && r.left >= row.left && r.right <= row.right
        })
      )
    }),
  )
  await page.setViewportSize({ width: 390, height: 800 })
  assert.equal(await menu.count(), 0)
  assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
  await quickToggle.click()
  await quickActions.waitFor({ state: 'detached' })
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '待办', exact: true }).click()
  await quickEntry.locator('.session-mark.todo').waitFor()
  assert.ok(preferences.west.data.tagAssignments['delete-blocked'].includes('rc-system-todo-v1'))
  await quickFilter.selectOption('todo')
  await quickEntry.waitFor()
  await quickFilter.selectOption('all')
  await page.reload()
  await showSessionList()
  await quickEntry.locator('.session-mark.todo').waitFor()
  // Custom label editing must not expose or remove built-in markers.
  await openFullManagement('占用测试会话')
  await menu.getByRole('button', { name: '编辑标签', exact: true }).click()
  const markerEditor = page.getByRole('dialog', { name: '管理会话标签' })
  assert.equal(await markerEditor.getByRole('checkbox', { name: '选择标签 待办' }).count(), 0)
  await markerEditor.getByRole('button', { name: '保存', exact: true }).click()
  await markerEditor.waitFor({ state: 'detached' })
  await showSessionList()
  await quickEntry.locator('.session-mark.todo').waitFor()
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '置顶', exact: true }).click()
  await quickEntry.getByTitle('已置顶').waitFor()
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '取消置顶', exact: true }).click()
  await quickEntry.getByTitle('已置顶').waitFor({ state: 'detached' })
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '隐藏', exact: true }).click()
  await quickEntry.waitFor({ state: 'detached' })
  assert.ok(preferences.west.data.tagAssignments['delete-blocked'].includes('rc-system-hidden-v1'))
  const markedThread = created.find((item) => item.thread.id === 'delete-blocked').thread
  markedThread.needsAttention = true
  versions.west.revision++
  publish()
  await quickEntry.locator('.red-dot').waitFor()
  await quickToggle.click()
  assert.equal(await quickActions.locator('.quick-delete').isDisabled(), true)
  await quickToggle.click()
  markedThread.needsAttention = false
  versions.west.revision++
  publish()
  await quickEntry.waitFor({ state: 'detached' })
  await quickFilter.selectOption('hidden')
  await quickEntry.locator('.session-mark.hidden').waitFor()
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '取消隐藏', exact: true }).click()
  await quickEntry.waitFor({ state: 'detached' })
  await quickFilter.selectOption('all')
  await quickEntry.waitFor()
  await quickToggle.click()
  await quickActions.getByRole('button', { name: '取消待办', exact: true }).click()
  await quickEntry.locator('.session-mark.todo').waitFor({ state: 'detached' })
  assert.equal(preferences.west.data.tagAssignments['delete-blocked'], undefined)
  assert.equal(lifecycleWrites.length, 13)
  await quickToggle.click()
  await quickActions.locator('.quick-delete').click()
  await occupiedDelete.getByText('delete-blocked', { exact: true }).waitFor()
  assert.equal(lifecycleWrites.length, 13, 'Opening shortcut must not submit deletion')
  assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
  await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
  await occupiedDelete.waitFor({ state: 'detached' })
  assert.equal(await menu.count(), 0)
  await quickEntry.waitFor()
  assert.equal(lifecycleWrites.length, 13)
  await quickToggle.click()
  await quickActions.locator('.quick-delete').click()
  await occupiedDelete.getByRole('button', { name: '确认删除', exact: true }).click()
  await occupiedDelete
    .getByText('该会话仍在其他地方使用，暂不能删除。已核验活跃引用：2 个。', { exact: true })
    .waitFor()
  assert.equal(lifecycleWrites.length, 14)
  await occupiedDelete.getByRole('button', { name: '取消', exact: true }).click()
  await quickEntry.waitFor()
  assert.equal(await menu.count(), 0)
  await page.setViewportSize({ width: 1280, height: 800 })
}
