import assert from 'node:assert/strict'
import { commonSessionActions } from './session-inspection.mjs'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

await withWorkspaceFixture(async (context) => {
  const {
    page,
    openFullManagement,
    menu,
    sessionRow,
    versions,
    publish,
    commandWrites,
    interactionWrites,
    lifecycleWrites,
    preferences,
    controls,
    b,
  } = context
  const rawDirectory = 'D:/合成 Project/测试'
  controls.windowsDirectory = rawDirectory
  b.cwd = 'D:\\'
  await loginWorkspace(context)

  if (engine !== 'chromium') {
    await page.evaluate(() => {
      let text = ''
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (value) => (text = value), readText: async () => text },
      })
    })
  }
  await openFullManagement('项目 B')
  await menu.getByText('D:\\', { exact: true }).waitFor()
  await commonSessionActions(menu).getByRole('button', { name: '复制终端恢复命令', exact: true }).click()
  await menu.getByText('已复制终端恢复命令', { exact: true }).waitFor()
  assert.equal(
    await page.evaluate(() => navigator.clipboard.readText()),
    'codex resume --remote unix:// shared',
  )
  await menu.getByTitle('关闭会话管理').click()

  const input = page.getByRole('textbox', { name: '会话消息输入', exact: true })
  const restore = page.getByRole('button', { name: '恢复上次草稿', exact: true })
  const enter = async (title) => {
    await sessionRow(title).locator('.thread-row').click()
    await page.getByRole('heading', { name: title, exact: true }).waitFor()
    await input.waitFor()
  }
  async function newEpoch(target, suffix) {
    const preferencesRead = page.waitForResponse(
      (response) =>
        response.url().endsWith('/targets/' + target + '/preferences') &&
        response.request().method() === 'GET' &&
        response.ok(),
    )
    versions[target] = { epoch: target + '-' + suffix, revision: 1 }
    publish()
    await preferencesRead
  }

  await input.fill('仅保留在此标签页的草稿')
  await newEpoch('west', 'reconnected')
  await enter('项目 A')
  assert.equal(await input.inputValue(), '')
  assert.equal(await restore.count(), 0)
  await enter('项目 B')
  assert.equal(await input.inputValue(), '')
  const notice = page.locator('.composer').getByRole('alert').filter({ hasText: '恢复核验失败' })
  let deny = true
  await page.route('**/targets/west/preferences', async (route) => {
    if (!deny || route.request().method() !== 'GET') return route.fallback()
    deny = false
    await route.fulfill({ status: 422, json: { detail: '恢复核验失败' } })
  })
  await restore.click()
  await notice.waitFor()
  assert.ok(await restore.isEnabled())
  assert.equal(await input.inputValue(), '')
  await restore.click()
  await page.waitForFunction(
    () => document.querySelector('textarea[aria-label="会话消息输入"]').value === '仅保留在此标签页的草稿',
  )
  await restore.waitFor({ state: 'detached' })
  assert.equal(await notice.count(), 0)
  assert.equal(commandWrites.length, 0)
  assert.equal(interactionWrites.length, 0)

  preferences.west.scope = 'c'.repeat(64)
  await newEpoch('west', 'changed-account')
  await enter('项目 B')
  assert.equal(await input.inputValue(), '')
  assert.equal(await restore.count(), 0)
  preferences.west.scope = 'b'.repeat(64)
  await newEpoch('west', 'original-account')
  await enter('项目 B')
  assert.equal(await restore.count(), 0)

  await page.getByRole('button', { name: '新建会话', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await dialog.getByLabel('新建会话连接').selectOption('west')
  await dialog.getByRole('button', { name: '工作目录', exact: true }).click()
  await dialog.getByRole('radio', { name: /D:\\/ }).waitFor()
  await dialog.getByRole('button', { name: '加载更多目录', exact: true }).click()
  await dialog.getByRole('radio', { name: '测试 ' + rawDirectory, exact: true }).check()
  await dialog.getByRole('button', { name: '选择此目录', exact: true }).click()
  await dialog.getByRole('button', { name: '创建会话', exact: true }).click()
  await page.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
  assert.equal(lifecycleWrites.length, 1)
  assert.equal(lifecycleWrites[0].body.cwd, rawDirectory)
  assert.equal(commandWrites.length, 0)
  assert.equal(interactionWrites.length, 0)
  console.log('PASS Windows target workspace and scoped in-tab draft recovery (' + engine + ')')
})
