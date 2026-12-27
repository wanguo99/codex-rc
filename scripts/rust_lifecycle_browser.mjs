// The caller supplies a random password by stdin for its own ephemeral HTTPS server.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

let stage = 'input'
async function probe() {
  const { url, password } = await json(stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && port !== '7002')
  stage = 'chromium'
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let blocked = false
    await context.route('**/*', (route) => {
      const request = route.request()
      const target = new URL(request.url())
      if (target.origin === origin) {
        if (request.method() === 'GET') return route.continue()
        if (request.method() === 'POST' && target.href === url + '/api/v2/auth/login') return route.continue()
      }
      blocked = true
      return route.abort()
    })
    await context.routeWebSocket(
      (target) => target.href !== 'wss://' + host + '/api/v2/events',
      (socket) => {
        blocked = true
        return socket.close()
      },
    )
    const page = await context.newPage()
    page.setDefaultTimeout(15000)
    stage = 'login'
    await page.goto(url + '/login')
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await page.locator('button[type=submit]').click()
    stage = 'accounts'
    await page.getByRole('button', { name: '用户管理', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
    const dialogs = []
    stage = 'offboard'
    page.once('dialog', (dialog) => {
      dialogs.push(dialog.type())
      return dialog.accept('wrong-name')
    })
    const actions = panel.getByRole('combobox', { name: 'extra-admin 的操作', exact: true })
    await actions.selectOption('delete')
    assert.equal(await actions.inputValue(), '')
    assert.deepEqual(dialogs, ['prompt'])
    stage = 'create'
    await panel.getByRole('tab', { name: '创建用户' }).click()
    await panel.getByLabel('用户角色').selectOption('admin')
    await panel.getByLabel('用户名', { exact: true }).fill('cancelled-admin')
    assert.equal(await panel.getByLabel('初始密码', { exact: true }).count(), 0)
    page.once('dialog', (dialog) => {
      dialogs.push(dialog.type())
      return dialog.dismiss()
    })
    await panel.getByRole('button', { name: '创建用户', exact: true }).click()
    assert.deepEqual(dialogs, ['prompt', 'confirm'])
    await panel.getByRole('tab', { name: '用户列表' }).click()
    await actions.waitFor()
    stage = 'unexpected request'
    assert.equal(blocked, false)
  } finally {
    await browser.close()
  }
}

try {
  await probe()
} catch {
  // Playwright output could contain credentials and private paths.
  console.log(stage)
  process.exitCode = 1
}
