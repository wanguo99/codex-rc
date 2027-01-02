import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'

const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const { url, username, password, allowed } = await json(process.stdin)
const { origin, host, hostname, protocol } = new URL(url)
assert.equal(hostname, '127.0.0.1')
assert.equal(protocol, 'https:')
const endpoint = '/api/v2/admin/updates'
const browser = await chromium.launch()
let stage = 'context'
try {
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  let blocked = false
  let reads = 0
  await context.route('**/*', (route) => {
    const target = new URL(route.request().url())
    const method = route.request().method()
    if (
      target.origin !== origin ||
      !(method === 'GET' || (method === 'POST' && target.pathname === '/api/v2/auth/login'))
    ) {
      blocked = true
      return route.abort()
    }
    if (target.pathname === endpoint) reads++
    return route.continue()
  })
  await context.routeWebSocket(
    (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', username)
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  stage = 'settings'
  await page.getByRole('button', { name: '系统设置', exact: true }).click()
  const panel = page.getByRole('dialog', { name: '系统设置' })
  await panel.getByRole('tab', { name: '更新', exact: true }).click()
  await panel.getByRole('group', { name: '项目与反馈' }).waitFor()
  stage = 'controls'
  const action = panel.getByRole('button', { name: '立即检查', exact: true })
  if (allowed) {
    await action.waitFor()
    await panel.getByText('尚未检查', { exact: false }).waitFor()
    assert.ok(await action.isEnabled())
  }
  assert.equal(await action.count(), Number(allowed))
  assert.equal(reads > 0, allowed)
  assert.equal(blocked, false)
  await context.close()
} catch {
  console.error('Update authorization failed at ' + stage)
  process.exitCode = 1
} finally {
  await browser.close()
}
