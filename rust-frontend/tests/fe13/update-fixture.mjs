import assert from 'node:assert/strict'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

export const endpoint = '**/api/v2/admin/updates'
const uuid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/
export const repo = 'https://github.com/wanguo99/codex-rc'
export const key = 'rc.pendingInstall'
export const prior = '00000000-0000-4000-8000-000000000005'
export const current = '00000000-0000-4000-8000-000000000006'
export const view = {
  configurable: true,
  managed: true,
  revision: prior,
  state: 'idle',
  operationId: null,
  channel: 'stable',
  period: 'daily',
  strategy: 'notify',
  source: 'github',
  currentCommit: 'a'.repeat(40),
  checkedAt: 1700000000,
  latest: '0.1.0',
  localAvailable: true,
  installable: true,
  error: null,
}
export const button = (panel, name) => panel.getByRole('button', { name, exact: true })
export const visible = async (locator) => {
  await locator.waitFor()
  assert.ok(await locator.isVisible())
}
export const start = (panel) => button(panel, '开始更新')
export const receipt = (page) => page.evaluate((key) => sessionStorage.getItem(key), key)
export const submit = async (button) => {
  // Both DOM events run before Vue's next patch. Only one POST may leave this device.
  await button.evaluate((node) => {
    node.click()
    node.click()
  })
}
export async function open(page, settings = false) {
  await button(page, settings ? '系统设置' : /^Codex RC v/).click()
  const dialog = page.getByRole('dialog', { name: settings ? '系统设置' : '版本信息' })
  if (settings) await dialog.getByRole('tab', { name: '更新' }).click()
  return dialog
}
export function workspace(run, { initial = view, before, enabled = true, holdVersions } = {}) {
  return withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(6000)
      const calls = []
      const model = { reply: async () => ({ json: await initial }) }
      if (before) await before(page)
      await page.route(endpoint, async (route) => {
        const req = route.request()
        const cmd = req.method() === 'POST' ? req.postDataJSON() : undefined
        calls.push({ method: req.method(), device: req.headers()['x-rc-device'], cmd })
        const response = await model.reply(cmd)
        if (response) await route.fulfill(response)
        else await route.abort()
      })
      await loginWorkspace(ctx)
      await button(page, '固定侧栏').click()
      const writes = () => calls.flatMap(({ cmd }) => (cmd ? [cmd] : []))
      await run({ ...ctx, calls, writes, model, progress: page.locator('.update-float') })
      for (const item of calls) {
        assert.equal(item.device, 'fixture-device')
        if (item.cmd) assert.match(item.cmd.operationId, uuid)
      }
      assert.equal(new Set(writes().map((x) => x.operationId)).size, writes().length)
    },
    enabled ? { updates: [], holdVersions } : {},
  )
}
