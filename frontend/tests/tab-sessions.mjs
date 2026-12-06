// Exercise two workspaces in the same browser context, with only synthetic data.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'

const server = await preview({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  preview: { host: '127.0.0.1', port: 0 },
  logLevel: 'silent',
})
let browser
try {
  browser = await launchFixtureBrowser()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  const context = await browser.newContext({ serviceWorkers: 'block' })
  const identities = new Map()
  const sockets = new Set()
  await context.route('**/api/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === '/api/deployment') return route.fulfill({ json: { mode: 'central', apiVersion: 2 } })
    const match = /^\/api\/v2\/(?:tabs\/([0-9a-f]{32})\/)?(.*)$/.exec(path)
    assert.ok(match, `unexpected API path: ${path}`)
    const [_, slot = 'default', suffix] = match
    assert.equal(new URL(request.frame().url()).searchParams.get('account-slot') ?? 'default', slot)
    const name = identities.get(slot)
    const device = `${slot}-${name}`
    if (suffix === 'auth/session')
      return route.fulfill({
        json: name
          ? {
              authenticated: true,
              tabSessions: true,
              deviceId: device,
              user: { id: name, username: name, platformRole: 'user' },
              workspace: { id: name + '-workspace', label: name },
            }
          : { authenticated: false, tabSessions: true },
      })
    if (suffix.endsWith('auth/login')) {
      assert.ok(!name)
      identities.set(slot, request.postDataJSON().username)
      return route.fulfill({ json: { authenticated: true } })
    }
    assert.ok(name)
    assert.equal(request.headers()['x-rc-device'], device)
    if (suffix === 'auth/logout') {
      identities.delete(slot)
      return route.fulfill({ json: { authenticated: false } })
    }
    if (suffix === 'targets') return route.fulfill({ json: { items: [] } })
    if (suffix === 'prompts') return route.fulfill({ json: { revision: 0, items: [] } })
    return route.fulfill({ status: 404, json: {} })
  })
  await context.routeWebSocket('**/events', (ws) => {
    const path = new URL(ws.url()).pathname
    const match = /^\/api\/v2\/(?:tabs\/([0-9a-f]{32})\/)?events$/.exec(path)
    assert.ok(match)
    assert.ok(identities.has(match[1] ?? 'default'))
    sockets.add(match[1] ?? 'default')
    ws.send(JSON.stringify({ schemaVersion: 2, type: 'targets.changed', targets: {} }))
  })
  async function login(page, name) {
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    await page.getByLabel('用户名').fill(name)
    await page.getByLabel('密码', { exact: true }).fill('fixture-password')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.getByText('尚未登记运行环境', { exact: true }).waitFor()
    await page.waitForFunction((value) => document.title === value + ' · Codex RC', name)
  }
  const first = await context.newPage()
  await first.goto(origin)
  await login(first, 'fixture-alice')
  await first.getByLabel('工作台工具', { exact: true }).getByRole('button', { name: '用户账户菜单' }).click()
  const opened = context.waitForEvent('page')
  await first.getByRole('menuitem', { name: '新标签页登录其他账号' }).click()
  const second = await opened
  await login(second, 'fixture-bob')
  assert.equal(await second.evaluate(() => window.opener), null)
  const slot = new URL(second.url()).searchParams.get('account-slot')
  assert.match(slot, /^[0-9a-f]{32}$/)
  await first.reload()
  await first.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  await second.reload()
  await second.waitForFunction(() => document.title === 'fixture-bob · Codex RC')
  await second.getByLabel('工作台工具', { exact: true }).getByRole('button', { name: '用户账户菜单' }).click()
  await second.getByRole('menuitem', { name: '退出登录' }).click()
  await second.getByRole('heading', { name: '登录工作台' }).waitFor()
  assert.equal(identities.get('default'), 'fixture-alice')
  assert.equal(identities.has(slot), false)
  await first.reload()
  await first.waitForFunction(() => document.title === 'fixture-alice · Codex RC')
  assert.ok(sockets.has('default') && sockets.has(slot))
  await context.close()
  console.log('PASS independent account tabs, scoped HTTP/events, reload and logout: ' + engine)
} finally {
  await browser?.close()
  await server.close()
}
