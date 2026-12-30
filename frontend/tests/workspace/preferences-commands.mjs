import assert from 'node:assert/strict'
import { assertClipboardImageDraft } from '../clipboard-images.mjs'

export async function runPreferencesCommands(context) {
  const {
    managePreference,
    sessionRow,
    preferences,
    a,
    page,
    promptDialog,
    initialBanner,
    preferenceWrites,
    sessionOrderWrites,
    a2,
    deviceFilter,
    statusFilter,
    writes,
    api,
    commandWrites,
    assertPresence,
    commandRecords,
    legacyOperation,
    reads,
    controls,
  } = context
  const target = 'east'
  await managePreference('项目 A', 'east', '置顶会话')
  await sessionRow('项目 A').getByTitle('已置顶').waitFor()
  assert.deepEqual(preferences[target].data.pins, [a.id])
  assert.deepEqual(preferences.west.data.pins, [])
  await page.reload()
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  await sessionRow('项目 A').getByTitle('已置顶').waitFor()
  await page.getByRole('button', { name: '常用提示词', exact: true }).click()
  await promptDialog.getByRole('button', { name: '新账号收藏', exact: true }).waitFor()
  await promptDialog.getByRole('button', { name: '关闭常用提示词' }).click()
  await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
  await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  await initialBanner.waitFor({ state: 'detached' })
  controls.conflict = true
  const count = preferenceWrites.length
  await managePreference('项目 A', 'east', '取消置顶')
  await page.getByText('east · 其他设备已更新偏好，已刷新，请重新应用本次修改。', { exact: true }).waitFor()
  assert.equal(preferenceWrites.length, count + 1)
  assert.deepEqual(preferences[target].data.pins, [a.id])
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  await page.getByLabel('选择会话 项目 A', { exact: true }).check()
  const batchAction = page.getByLabel('批量操作')
  assert.equal(await batchAction.locator('option[value^="tag-"]').count(), 0)
  await batchAction.selectOption('unpin')
  await page.getByRole('button', { name: '确认（1）' }).click()
  await page.getByRole('button', { name: '确认（0）' }).waitFor()
  assert.deepEqual(preferences[target].data.pins, [])
  await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
  await deviceFilter.selectOption('')
  const dragHandle = sessionRow('项目 A').locator('.thread-row')
  assert.equal(await dragHandle.locator('.reorder-avatar').count(), 0)
  assert.equal(await page.locator('.session-drag-handle').count(), 0)
  // The other account has a pending request and must stay outside the manual order.
  const [reordered] = await Promise.all([
    page.waitForResponse('**/session-order'),
    dragHandle.dragTo(sessionRow('辅助项目'), { targetPosition: { x: 30, y: 45 } }),
  ])
  assert.equal(reordered.status(), 200)
  assert.equal(sessionOrderWrites.length, 1)
  assert.deepEqual(
    sessionOrderWrites[0].targets.map((item) => item.targetId),
    [target],
  )
  assert.deepEqual(sessionOrderWrites[0].targets[0].positions, { [a2.id]: 0, [a.id]: 1 })
  await page.getByLabel('会话排序').waitFor()
  await page.waitForFunction(() => document.querySelector('select[aria-label="会话排序"]').value === 'manual')
  assert.ok(
    preferences[target].data.manualOrder.indexOf(a2.id) < preferences[target].data.manualOrder.indexOf(a.id),
  )
  await sessionRow('项目 A').locator('.row-reorderable').waitFor()
  const [reversed] = await Promise.all([
    page.waitForResponse('**/session-order'),
    dragHandle.press('ArrowUp'),
  ])
  assert.equal(reversed.status(), 200)
  assert.equal(sessionOrderWrites.length, 2)
  assert.deepEqual(
    sessionOrderWrites[1].targets.map((item) => item.targetId),
    [target],
  )
  assert.deepEqual(sessionOrderWrites[1].targets[0].positions, { [a.id]: 0, [a2.id]: 1 })
  await page.waitForFunction(() => {
    const rows = [...document.querySelectorAll('.thread-entry')].map((item) => item.textContent)
    return (
      rows.findIndex((text) => text.includes('项目 A')) < rows.findIndex((text) => text.includes('辅助项目'))
    )
  })
  await sessionRow('辅助项目').locator('.avatar').click()
  await page.getByRole('heading', { name: '辅助项目', exact: true }).waitFor()
  a.lastAgentVersion = 'f'.repeat(24)
  await page.reload()
  await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
  await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  await initialBanner.waitFor({ state: 'detached' })
  await sessionRow('项目 A').waitFor()
  await sessionRow('项目 A').getByTitle('已置顶').waitFor({ state: 'detached' })
  await statusFilter.selectOption('unread')
  const unreadA = page.locator('.thread-row').filter({ hasText: '项目 A' })
  await unreadA.click()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await unreadA.waitFor({ state: 'detached' })
  assert.equal(preferences[target].data.seen[a.id], a.lastAgentVersion)
  assert.deepEqual(preferences[target].manualRanks, { [a.id]: 0, [a2.id]: 1 })
  assert.equal(sessionOrderWrites.length, 2)
  await page
    .getByRole('region', { name: '待处理交互列表' })
    .getByText(/项目 B/)
    .waitFor()
  {
    controls.westUnavailable = true
    await statusFilter.selectOption('all')
    const refresh = page.waitForResponse((response) =>
      new URL(response.url()).pathname.endsWith('/targets/west/threads'),
    )
    await page.getByRole('button', { name: '扫描会话', exact: true }).click()
    await refresh
    await page.getByText(/历史目录暂不可用/).waitFor()
    await page.locator('.thread-row').filter({ hasText: '项目 A' }).waitFor()
  }
  assert.ok(
    writes.every(
      (path) =>
        [api + '/auth/login', api + '/auth/password', api + '/appearance', api + '/prompts'].includes(path) ||
        path === api + '/session-order' ||
        path.endsWith('/preferences'),
    ),
  )
  await statusFilter.selectOption('all')
  await page.locator('.thread-row').filter({ hasText: '项目 A' }).click()
  const sendButton = page.getByRole('button', { name: '发送', exact: true })
  await page.getByLabel('会话消息输入').fill('合成发送测试')
  await Promise.all([page.waitForResponse('**/targets/east/threads/shared/messages'), sendButton.click()])
  await page.getByText('合成发送测试', { exact: true }).waitFor()
  assert.equal(commandWrites.length, 1)
  assert.equal(commandWrites[0].body.expectedTurnId, null)
  const stopButton = page.getByRole('button', { name: '■ 停止', exact: true })
  const stopDialog = page.getByRole('dialog', { name: '停止当前任务？', exact: true })
  const confirmStop = stopDialog.getByRole('button', { name: '确认停止', exact: true })
  await stopButton.waitFor()
  await assertPresence('项目 A', 'running', 'rgb(255, 211, 92)', 'rgb(202, 147, 0)')
  await page.getByLabel('已运行时长', { exact: true }).waitFor()
  assert.match(await page.getByLabel('已运行时长', { exact: true }).innerText(), /^3m \d+s$/)
  const originalViewport = page.viewportSize()
  for (const width of [1280, 1600, 390]) {
    await page.setViewportSize({ width, height: 800 })
    await page.waitForFunction(() => {
      const indicator = document.querySelector('.working .processing-dot')?.getBoundingClientRect()
      const transcript = document.querySelector('.transcript-content')?.getBoundingClientRect()
      return !!indicator?.width && !!transcript?.width && Math.abs(indicator.left - transcript.left) < 1
    })
  }
  await page.setViewportSize(originalViewport)
  await stopButton.click()
  await confirmStop.click()
  await stopButton.waitFor({ state: 'detached' })
  assert.equal(commandWrites.length, 2)
  assert.equal(commandWrites[1].body.expectedTurnId, 'fixture-active')
  controls.loseNext = true
  await page.getByLabel('会话消息输入').fill('合成未知结果')
  await sendButton.click()
  await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
  assert.equal(commandWrites.length, 3)
  assert.ok(await sendButton.isDisabled())
  await page.getByRole('button', { name: '核对操作', exact: true }).click()
  assert.equal(commandWrites.length, 3)
  commandRecords.at(-1).state = 'confirmed'
  await page.getByRole('button', { name: '核对操作', exact: true }).waitFor({ state: 'detached' })
  assert.equal(commandWrites.length, 3)
  assert.equal(await page.getByText('合成发送测试', { exact: true }).count(), 1)
  controls.rejectNext = true
  await page.getByLabel('会话消息输入').fill('合成拒绝保留气泡')
  const denied = page.waitForResponse(
    (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 409,
  )
  await sendButton.click()
  await denied
  assert.equal(await page.getByLabel('会话消息输入').inputValue(), '')
  assert.equal(commandWrites.length, 4)
  const failed = page.locator('.message.user').filter({ hasText: '合成拒绝保留气泡' })
  await failed.getByRole('status', { name: '发送失败' }).waitFor()
  assert.equal(await failed.count(), 1)
  assert.equal(await page.locator('.composer .queue-button').count(), 0)
  assert.ok(![...reads, ...writes].some((path) => /\/queue(?:\/|$)/.test(path)))
  await page.getByLabel('会话消息输入').fill('独立上传草稿')
  const projectBody = Buffer.alloc(256 * 1024, 0xa5)
  // WebKit may omit a File-backed XHR body at interception. Check the bytes
  // that reach the loopback server, and never format a large binary diff.
  let upload
  context.assetServer.serveApi(async (route) => {
    upload = route.request()
    await route.fulfill({
      status: 201,
      json: {
        name: 'fixture.zip',
        size: upload.postDataBuffer().length,
        projectDirectoryVersion: 'a'.repeat(64),
      },
    })
  })
  await page.route(
    (url) => url.pathname.endsWith('/project-files'),
    (route) => route.continue(),
    { times: 1 },
  )
  await page.getByRole('button', { name: '更多附件选项', exact: true }).click()
  const projectPicker = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: '上传到工程目录', exact: true }).click()
  await (
    await projectPicker
  ).setFiles({ name: 'fixture.zip', mimeType: 'application/zip', buffer: projectBody })
  await page.getByText('已上传到工程目录 · fixture.zip', { exact: true }).waitFor()
  context.assetServer.serveApi(undefined)
  const uploadURL = new URL(upload.url())
  assert.equal(upload.method(), 'POST')
  assert.ok(uploadURL.pathname.endsWith('/targets/' + target + '/threads/' + a.id + '/project-files'))
  assert.equal(uploadURL.searchParams.get('connectionEpoch'), context.versions[target].epoch)
  assert.ok(upload.headers()['x-rc-device'])
  assert.equal(upload.headers()['x-rc-file-name'], 'fixture.zip')
  assert.equal(upload.headers()['x-rc-project-directory-version'], 'a'.repeat(64))
  assert.equal(upload.postDataBuffer().length, projectBody.length)
  assert.ok(
    upload.postDataBuffer().equals(projectBody),
    'Received project upload differs from the selected file',
  )
  assert.equal(await page.getByLabel('会话消息输入').inputValue(), '独立上传草稿')
  assert.equal(commandWrites.length, 4, 'Project uploads must not send a message')
  const picker = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: '添加附件', exact: true }).click()
  await (
    await picker
  ).setFiles({
    name: 'fixture.png',
    mimeType: 'image/png',
    buffer: Buffer.from(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
      'base64',
    ),
  })
  await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor()
  await page.locator('.attachment-preview').getByRole('button', { name: '移除', exact: true }).click()
  await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor({ state: 'detached' })
  await assertClipboardImageDraft(page)
  assert.equal(commandWrites.length, 4, 'Pasting images must not send')
  await page.getByLabel('会话消息输入').fill('合成图片发送')
  const sentImage = page.waitForResponse(
    (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 200,
  )
  await sendButton.click()
  await sentImage
  await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '查看会话图片 1', exact: true }).waitFor()
  assert.equal(commandWrites.at(-1).body.text, '合成图片发送')
  assert.equal(commandWrites.at(-1).body.images.length, 1)
  assert.ok(commandWrites.at(-1).body.images[0].startsWith('data:image/png;base64,'))
  controls.loseNext = true
  await stopButton.click()
  await confirmStop.click()
  await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
  const unknown = commandRecords.at(-1)
  assert.equal(unknown.state, 'unknown')
  const sentCount = commandWrites.length
  await page.reload()
  await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
  assert.equal(commandWrites.length, sentCount, 'Reload only reads the outstanding operation')
  assert.equal(await page.getByRole('button', { name: '会话操作记录', exact: true }).count(), 0)
  await page.getByRole('button', { name: '核对上次操作', exact: true }).click()
  const records = page.getByRole('dialog', { name: '会话操作记录' })
  const unknownRecord = records.locator('.operation-history-item').filter({ hasText: unknown.operationId })
  await unknownRecord.getByText('结果未知', { exact: true }).waitFor()
  page.once('dialog', (dialog) => dialog.accept())
  await unknownRecord.getByRole('button', { name: '已在原终端核对', exact: true }).click()
  await unknownRecord.getByText('结果未知 · 已人工核对', { exact: true }).waitFor()
  assert.equal(unknown.state, 'unknown')
  assert.equal(unknown.reviewed, true)
  assert.equal(commandWrites.length, sentCount)
  await records.getByLabel('仅当前会话', { exact: true }).uncheck()
  await records
    .locator('.operation-history-item')
    .filter({ hasText: legacyOperation })
    .getByText('结果未知', { exact: true })
    .waitFor()
  await records.getByRole('button', { name: '关闭操作记录', exact: true }).click()
  await page.getByRole('button', { name: '核对操作', exact: true }).waitFor({ state: 'detached' })
  await page.getByLabel('会话消息输入').fill('保留原草稿')
  await page.getByRole('button', { name: '常用提示词', exact: true }).click()
  const templateSent = page.waitForResponse(
    (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 200,
  )
  await promptDialog.getByRole('button', { name: '账号收藏', exact: true }).click()
  await templateSent
  assert.equal(commandWrites.at(-1).body.text, '账号收藏')
  assert.equal(await page.getByLabel('会话消息输入').inputValue(), '保留原草稿')
  assert.equal(commandWrites.at(-1).body.images, undefined)
}
