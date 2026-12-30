import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { openSessionActions, openSessionMenu } from '../session-inspection.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const menu = (page) => page.getByRole('dialog', { name: '会话管理', exact: true })

// Simulate a transient script failure while the corresponding stylesheet is still
// in flight. Only the first request fails, so an unintended retry could open a panel.
async function failFirstScript(page, name, trigger) {
  const style = '**/assets/' + name + '-*.css'
  const script = '**/assets/' + name + '-*.js'
  const release = Promise.withResolvers()
  const replay = Promise.withResolvers()
  const observation = { name, scripts: 0, preloaded: false }
  await page.route(style, async (route) => {
    await release.promise
    await route.continue()
  })
  await page.route(script, (route) => {
    if (++observation.scripts === 1) return route.abort()
    replay.resolve()
    return route.continue()
  })
  const failed = page.waitForEvent('requestfailed', (request) => {
    const path = new URL(request.url()).pathname
    return path.startsWith('/assets/' + name + '-') && path.endsWith('.js')
  })
  async function open() {
    try {
      await Promise.all([page.waitForRequest(style), trigger.press('Enter')])
      // A modulepreload can fail before CSS arrives. A normal import starts afterwards.
      const hint = page.locator('link[rel="modulepreload"][href*="/' + name + '-"][href$=".js"]')
      observation.preloaded = (await hint.count()) !== 0
      if (observation.preloaded) await failed
    } finally {
      release.resolve()
    }
  }
  await Promise.all([open(), failed])
  return { observation, replay: replay.promise }
}

for (const [name, label, message = '会话操作'] of [
  ['SessionManagement', '当前会话更多操作'],
  ['SessionBatchPanel', '批量管理'],
  ['TaskProgress', '工作计划'],
  ['WorkspaceDialog', '新建会话'],
  ['LifecycleDialog', '重命名'],
  ['SessionMenuEditor', '编辑常用操作'],
  ['OperationHistoryPanel', '核对上次操作'],
  ['SettingsDialog', '系统设置', '设置面板'],
  ['ManagementPanel', '连接管理', '管理面板'],
  ['TutorialPanel', '使用教程', '管理面板'],
]) {
  test(name + ' must not retry a failed script when its stylesheet arrives', (t) =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      if (name === 'OperationHistoryPanel')
        ctx.commandRecords.push({
          targetId: 'east',
          threadId: 'shared',
          reviewed: false,
          operationId: crypto.randomUUID(),
          action: 'settings',
          state: 'unknown',
        })
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const editor = page.getByLabel('会话消息输入')
      if (name !== 'OperationHistoryPanel') await editor.fill('保留草稿')
      const parent = ['LifecycleDialog', 'SessionMenuEditor'].includes(name)
        ? await openSessionMenu(page)
        : page
      const trigger = button(parent, label)
      await trigger.waitFor()
      const { observation, replay } = await failFirstScript(page, name, trigger)
      const error = page.getByText(message + '加载失败，请刷新页面后重试。', { exact: true })
      await Promise.race([error.waitFor(), replay])
      t.diagnostic(JSON.stringify(observation))
      assert.equal(observation.scripts, 1)
      assert.equal(await error.isVisible(), true)
      if (name !== 'OperationHistoryPanel') assert.equal(await editor.inputValue(), '保留草稿')
      if (name === 'SessionManagement') {
        await page
          .getByRole('dialog', { name: '正在加载会话操作', exact: true })
          .waitFor({ state: 'detached' })
        assert.equal(await menu(page).count(), 0)
        assert.equal(await trigger.evaluate((element) => document.activeElement === element), true)
        await page.reload()
        await openSessionMenu(page)
        assert.equal(observation.scripts, 2)
      }
      assert.deepEqual(
        [
          ctx.commandWrites,
          ctx.lifecycleWrites,
          ctx.interactionWrites,
          ctx.environmentWrites,
          ctx.preferenceWrites,
        ],
        [[], [], [], [], []],
      )
    }),
  )
}

test('W23-008 a late terminal stylesheet cannot retry the script or open a PTY after a failure', (t) =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      const closed = Promise.withResolvers()
      let connections = 0
      const frames = []
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        connections++
        ws.onClose(() => closed.resolve(true))
        ws.onMessage((data) => frames.push(typeof data === 'string' ? JSON.parse(data).type : 'input'))
      })
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('保留草稿')
      const { observation, replay } = await failFirstScript(page, 'SshTerminal', button(page, 'SSH 终端'))
      const error = page.getByText('终端加载失败，请刷新页面后重试。', { exact: true })
      await Promise.race([error.waitFor(), replay])
      t.diagnostic(JSON.stringify(observation))
      assert.equal(observation.scripts, 1)
      assert.ok(await error.isVisible())
      assert.ok(await Promise.race([closed.promise, delay(5000, false, { ref: false })]))
      await page.getByText('正在打开 SSH 终端…', { exact: true }).waitFor({ state: 'detached' })
      assert.equal(await page.getByRole('region', { name: 'SSH 终端', includeHidden: true }).count(), 0)
      assert.equal(await editor.inputValue(), '保留草稿')
      assert.equal(connections, 1)
      assert.deepEqual([frames, ctx.commandWrites, ctx.interactionWrites], [[], [], []])
    },
    { terminal: true },
  ))

for (const [name, message] of [
  ['HistorySearchPanel', '历史搜索'],
  ['QuotaDetailsDialog', '账户额度'],
  ['ModelPermissionsDialog', '模型与权限设置'],
]) {
  test(name + ' keeps the original focus and input when its first script fails before CSS', (t) =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('保留草稿')
      const query = page.getByLabel('查找已加载消息')
      const history = name === 'HistorySearchPanel'
      if (history) {
        await button(await openSessionActions(page), '查找消息').click()
        await query.fill('最近消息')
      }
      const trigger = history
        ? button(page, '搜索更早历史')
        : name === 'QuotaDetailsDialog'
          ? page.getByRole('button', { name: /额度 75% · 60%/ })
          : button(page, '模型与权限：fixture-model')
      await trigger.waitFor()
      const { observation, replay } = await failFirstScript(page, name, trigger)
      const error = page.getByText(message + '加载失败，请刷新页面后重试。', { exact: true })
      await Promise.race([error.waitFor(), replay])
      t.diagnostic(JSON.stringify(observation))
      assert.equal(observation.scripts, 1)
      assert.ok(await error.isVisible())
      assert.ok(await trigger.evaluate((node) => document.activeElement === node && !node.closest('[inert]')))
      assert.equal(await page.getByRole('dialog').count(), 0)
      assert.equal(await editor.inputValue(), '保留草稿')
      if (history) assert.equal(await query.inputValue(), '最近消息')
      assert.deepEqual([ctx.commandWrites, ctx.settingsWrites, ctx.interactionWrites], [[], [], []])
    }),
  )
}
