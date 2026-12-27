import assert from 'node:assert/strict'
import {
  allSessionActions,
  assertSessionInspection,
  commonSessionActions,
  openDeleteConfirmation,
  openSessionMenu,
  sessionActionList,
} from '../session-inspection.mjs'
import { engine, launchFixtureBrowser } from '../fixture-browser.mjs'

export async function runLifecycle(context) {
  const {
    page,
    lifecycleWrites,
    versions,
    publish,
    surfaceCreated,
    managePreference,
    sessionRow,
    showSessionList,
    openFullManagement,
    menu,
    managementRow,
    statusFilter,
    preferences,
    row,
    created,
    commandRecords,
    controls,
  } = context
  const createControl = page.getByRole('button', { name: '新建会话', exact: true })
  const directoryDialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const createBlank = directoryDialog.getByRole('button', { name: '创建会话', exact: true })
  const directoryTarget = directoryDialog.getByLabel('新建会话连接')
  const chosenDirectory = directoryDialog.getByRole('radio', {
    name: /west-page-two/,
  })
  const choose = async () => directoryDialog.getByRole('button', { name: '工作目录', exact: true }).click()
  const confirm = async () => directoryDialog.getByRole('button', { name: '选择此目录' }).click()
  async function pickDirectory() {
    await createControl.click()
    {
      await directoryTarget.selectOption('west')
      await choose()
      await directoryDialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
    }
    await chosenDirectory.check()
    await confirm()
  }
  await pickDirectory()
  assert.equal(lifecycleWrites.length, 0)
  {
    await directoryTarget.selectOption('east')
    await choose()
    await directoryDialog.getByRole('radio', { name: /east-project/ }).waitFor()
    assert.equal(await chosenDirectory.count(), 0)
    await page.keyboard.press('Escape')
    assert.equal(await createBlank.isEnabled(), false)
    await directoryTarget.selectOption('west')
    await choose()
    await directoryDialog.getByRole('radio', { name: /west-project/ }).check()
    versions.west = { ...versions.west, epoch: 'west-creation-epoch' }
    publish()
    await directoryDialog.getByRole('radio', { name: /west-project/ }).waitFor()
    await page.waitForFunction(() => !document.querySelector('.workspace-picker input[type=radio]:checked'))
    assert.equal(await directoryDialog.getByRole('button', { name: '选择此目录' }).isEnabled(), false)
    await directoryDialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
    await chosenDirectory.check()
    await confirm()
  }
  await createBlank.click()
  await directoryDialog.waitFor({ state: 'detached' })
  await page.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
  assert.equal(lifecycleWrites.length, 1)
  controls.loseCreation = true
  await pickDirectory()
  await createBlank.click()
  await directoryDialog.getByText('操作结果待核对', { exact: true }).waitFor()
  await directoryDialog.getByRole('button', { name: '查看操作记录', exact: true }).waitFor()
  assert.equal(await createBlank.isEnabled(), false)
  assert.equal(lifecycleWrites.length, 2)
  const unknownId = lifecycleWrites[1].body.operationId
  await directoryDialog.getByRole('button', { name: '查看操作记录', exact: true }).click()
  const creationHistory = page.getByRole('dialog', { name: '操作记录', exact: true })
  await creationHistory.locator('.operation-history-item').filter({ hasText: unknownId }).waitFor()
  assert.equal(lifecycleWrites.length, 2)
  await creationHistory.getByRole('button', { name: '关闭操作记录', exact: true }).click()
  await page.reload()
  await createControl.click()
  await directoryTarget.selectOption('west')
  await directoryDialog.getByText(unknownId, { exact: true }).waitFor()
  assert.equal(await createBlank.isEnabled(), false)
  const checkCreation = directoryDialog.getByRole('button', { name: '核对新建操作', exact: true })
  await checkCreation.click()
  await page.waitForFunction(() =>
    Array.from(document.querySelectorAll('.workspace-picker button')).some(
      (button) => button.textContent.trim() === '核对新建操作' && !button.disabled,
    ),
  )
  assert.equal(lifecycleWrites.length, 2)
  surfaceCreated(controls.pendingCreation)
  await checkCreation.click()
  await page.getByRole('heading', { name: '空白会话 2', exact: true }).waitFor()
  assert.equal(lifecycleWrites.length, 2)
  await page.getByRole('button', { name: '加载更多会话 · west', exact: true }).click()
  await page.locator('.thread-entry .thread-row').filter({ hasText: '历史项目' }).click()
  const restore = page.getByRole('button', { name: '恢复会话', exact: true })
  await restore.waitFor()
  assert.equal(lifecycleWrites.length, 2)
  await restore.click()
  await restore.waitFor({ state: 'detached' })
  await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
  assert.equal(lifecycleWrites.length, 3)
  assert.ok(lifecycleWrites[2].path.endsWith('/older-id/resume'))
  await assertSessionInspection(page)
  await managePreference('空白会话 1', 'west', '置顶会话')
  await sessionRow('空白会话 1').getByTitle('已置顶').waitFor()
  await page.setViewportSize({ width: 390, height: 760 })
  await showSessionList()
  await openFullManagement('空白会话 1')
  const bounds = await menu.boundingBox()
  assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= 390)
  async function prepareClipboard() {
    if (engine === 'chromium') return
    await page.evaluate(() => {
      let text = ''
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          writeText: async (value) => (text = value),
          readText: async () => text,
        },
      })
    })
  }
  await prepareClipboard()
  const actions = sessionActionList(menu)
  await actions.getByRole('button', { name: '复制会话 ID', exact: true }).click()
  await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'created-1')
  await commonSessionActions(menu).getByRole('button', { name: '复制终端恢复命令', exact: true }).click()
  await menu.getByText('已复制终端恢复命令', { exact: true }).waitFor()
  assert.equal(
    await page.evaluate(() => navigator.clipboard.readText()),
    "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' created-1",
  )
  if (engine !== 'chromium') await page.evaluate(() => delete navigator.clipboard)
  assert.equal(lifecycleWrites.length, 3)
  await actions.getByRole('button', { name: '重命名', exact: true }).click()
  const rename = page.getByRole('dialog', { name: '重命名会话', exact: true })
  await rename.getByLabel('新名称').fill('合成重命名')
  await rename.getByRole('button', { name: '重命名会话', exact: true }).click()
  await openFullManagement('合成重命名')
  await allSessionActions(menu)
  assert.equal(await menu.getByRole('button', { name: '归档', exact: true }).count(), 0)
  await menu.getByLabel('关闭会话管理').click()
  await showSessionList()
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  await page.getByLabel('批量操作', { exact: true }).selectOption('archive')
  await page.getByLabel('选择会话 合成重命名', { exact: true }).check()
  await page.getByRole('button', { name: '确认归档 1 项', exact: true }).click()
  await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
  await managementRow('合成重命名').waitFor({ state: 'detached' })
  await sessionRow('历史项目').locator('.thread-row').click()
  await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
  await showSessionList()
  await statusFilter.selectOption('archived')
  const archivedRow = sessionRow('合成重命名')
  await archivedRow.locator('.row-more').click()
  const archivedActions = archivedRow.locator('.row-quick-actions')
  assert.deepEqual(
    (await archivedActions.getByRole('button').allTextContents()).map((label) => label.trim()),
    ['重命名'],
  )
  await archivedActions.getByRole('button', { name: '重命名', exact: true }).click()
  assert.equal(await rename.getByLabel('新名称').inputValue(), '合成重命名')
  await rename.getByRole('button', { name: '取消', exact: true }).click()
  assert.equal(lifecycleWrites.length, 5)
  await archivedRow.locator('.thread-row').click()
  await page.reload()
  await page.getByRole('heading', { name: '合成重命名', exact: true }).waitFor()
  await showSessionList()
  assert.equal(await statusFilter.inputValue(), 'archived')
  await openFullManagement('合成重命名')
  const archivedActionsMenu = await allSessionActions(menu)
  assert.equal(await menu.getByRole('button', { name: '复制终端恢复命令', exact: true }).count(), 0)
  await prepareClipboard()
  await archivedActionsMenu.getByRole('button', { name: '复制会话 ID', exact: true }).click()
  await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'created-1')
  if (engine !== 'chromium') await page.evaluate(() => delete navigator.clipboard)
  await archivedActionsMenu.getByRole('button', { name: '恢复归档', exact: true }).click()
  const unarchive = page.getByRole('dialog', { name: '恢复归档', exact: true })
  await unarchive.getByRole('button', { name: '恢复归档', exact: true }).click()
  await managementRow('合成重命名').waitFor({ state: 'detached' })
  await statusFilter.selectOption('all')
  await sessionRow('合成重命名').getByTitle('已置顶').waitFor()
  await page.locator('.thread-entry .thread-row').filter({ hasText: '合成重命名' }).click()
  await openSessionMenu(page)
  await openDeleteConfirmation(menu)
  const remove = page.getByRole('dialog', { name: '永久删除会话', exact: true })
  await remove.getByRole('button', { name: '确认删除', exact: true }).waitFor()
  assert.deepEqual(
    lifecycleWrites.slice(3).map((item) => item.action),
    ['rename', 'archive', 'unarchive'],
  )
  await remove.getByRole('button', { name: '取消', exact: true }).click()
  await openDeleteConfirmation(menu)
  await remove.getByRole('button', { name: '确认删除', exact: true }).click()
  await managementRow('合成重命名').waitFor({ state: 'detached' })
  await page.locator('.workspace.mobile-chat').waitFor({ state: 'detached' })
  await page.getByRole('complementary', { name: '会话列表', exact: true }).waitFor()
  assert.deepEqual(
    lifecycleWrites.slice(3).map((item) => item.action),
    ['rename', 'archive', 'unarchive', 'delete'],
  )
  assert.ok(!preferences['west'].data.pins.includes('created-1'))
  await page.setViewportSize({ width: 1280, height: 800 })
  const fixtureTarget = 'west'
  const fixtures = [
    ['accepted', '批量成功'],
    ['rejected', '批量拒绝'],
    ['unknown', '批量未知'],
    ['skipped', '批量跳过'],
  ]
  for (const [id, title] of fixtures) {
    const thread = row('batch-' + id, title)
    created.push({ target: fixtureTarget, thread })
  }
  versions.west.revision++
  publish()
  await page.locator('.thread-entry .thread-row').filter({ hasText: '批量成功' }).waitFor()
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  const batchAction = page.getByLabel('批量操作', { exact: true })
  await batchAction.selectOption('archive')
  const resultRegion = page.getByRole('region', { name: '批量操作结果', exact: true })
  assert.equal(await page.locator('.thread-entry input:checked').count(), 0)
  for (const [, title] of fixtures) await page.getByLabel('选择会话 ' + title, { exact: true }).check()
  assert.equal(await page.getByLabel('选择会话 项目 A', { exact: true }).isEnabled(), false)
  assert.equal(lifecycleWrites.length, 7)
  await page.getByRole('button', { name: '确认归档 4 项', exact: true }).click()
  await resultRegion.getByText(/批量成功 · 已确认/).waitFor()
  await resultRegion.getByText(/批量拒绝 · 已拒绝/).waitFor()
  await resultRegion.getByText(/批量未知 · 结果未知/).waitFor()
  await resultRegion.getByText(/批量跳过 · 已跳过/).waitFor()
  assert.equal(lifecycleWrites.length, 8)
  assert.equal(await page.getByLabel('选择会话 批量未知', { exact: true }).isEnabled(), false)
  await statusFilter.selectOption('archived')
  assert.equal(await batchAction.inputValue(), 'unarchive')
  await page.getByLabel('选择会话 批量成功', { exact: true }).check()
  await page.getByRole('button', { name: '确认恢复归档 1 项', exact: true }).click()
  await resultRegion.getByText(/批量成功 · 已确认/).waitFor()
  await statusFilter.selectOption('all')
  await batchAction.selectOption('delete')
  await page.getByLabel('选择会话 批量成功', { exact: true }).check()
  const batchDelete = page.getByRole('button', { name: '确认永久删除 1 项', exact: true })
  assert.equal(lifecycleWrites.length, 9)
  await batchDelete.click()
  await resultRegion.getByText(/批量成功 · 已确认/).waitFor()
  assert.equal(lifecycleWrites.length, 10)
  const closeBatch = page.getByRole('button', { name: '关闭批量管理', exact: true })
  if (await closeBatch.count()) await closeBatch.click()
  await openFullManagement('批量未知')
  await menu.getByRole('button', { name: '核对管理操作', exact: true }).click()
  const scopedRecords = page.getByRole('dialog', { name: '会话操作记录', exact: true })
  const unknownIdFromBatch = commandRecords.find((item) => item.threadId === 'batch-unknown').operationId
  await scopedRecords.locator('.operation-history-item').filter({ hasText: unknownIdFromBatch }).waitFor()
  assert.equal(lifecycleWrites.length, 10)
  await scopedRecords.getByLabel('仅当前会话', { exact: true }).uncheck()
  const globalOperations = scopedRecords
  const batchUnknown = commandRecords.find((item) => item.threadId === 'batch-unknown')
  const pendingRecord = globalOperations
    .locator('.operation-history-item')
    .filter({ hasText: batchUnknown.operationId })
  await pendingRecord.getByText('结果未知', { exact: true }).waitFor()
  page.once('dialog', (dialog) => dialog.accept())
  await pendingRecord.getByRole('button', { name: '已在原终端核对', exact: true }).click()
  await pendingRecord.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
  assert.equal(lifecycleWrites.length, 10)
  {
    const legacy = {
      targetId: 'west',
      threadId: null,
      operationId: 'b6a53df7-f935-44c8-a2d6-944da03201cd',
      action: 'interaction',
      state: 'unknown',
      reviewed: false,
      updatedAt: 123,
      lookupOnly: true,
    }
    commandRecords.push(legacy)
    const row = globalOperations.locator('.operation-history-item').filter({ hasText: legacy.operationId })
    assert.equal(await row.count(), 0)
    await globalOperations.getByLabel('操作 ID', { exact: true }).fill(legacy.operationId)
    await globalOperations.getByRole('button', { name: '按 ID 查询', exact: true }).click()
    await row.getByText('结果未知', { exact: true }).waitFor()
    page.once('dialog', (dialog) => dialog.accept())
    await row.getByRole('button', { name: '已在原终端核对', exact: true }).click()
    await row.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
    await globalOperations.getByRole('button', { name: '返回列表', exact: true }).click()
    await row.waitFor({ state: 'detached' })
  }
  await globalOperations.getByRole('button', { name: '关闭操作记录', exact: true }).click()
  if (!(await closeBatch.count())) await page.getByRole('button', { name: '批量管理', exact: true }).click()
}
