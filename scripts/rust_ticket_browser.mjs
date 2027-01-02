// Exercise only invitation fragment parsing on a disposable service.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

async function probe() {
  const { url, directed, open } = await json(stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port } = new URL(url)
  assert.ok(url === origin && Number(port) >= 1024 && port !== '7002')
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
      if (target.origin === origin && request.method() === 'GET' && !target.searchParams.has('code'))
        return route.continue()
      blocked = true
      return route.abort()
    })
    await context.routeWebSocket('**/*', (socket) => {
      blocked = true
      return socket.close()
    })
    for (const ticket of [directed, open]) {
      const page = await context.newPage()
      page.setDefaultTimeout(10000)
      const params = new URLSearchParams({ account: 'invite', code: ticket.code })
      if (ticket.username) params.set('username', ticket.username)
      await page.goto(url + '/#' + params)
      await page.getByRole('heading', { name: '接受注册邀请', exact: true }).waitFor()
      assert.ok(page.url() === url + '/login')
      const username = page.getByLabel('用户名', { exact: true })
      assert.ok((await username.inputValue()) === (ticket.username ?? ''))
      assert.equal(await username.isEditable(), !ticket.username)
      assert.ok((await page.getByLabel('一次性凭据').inputValue()) === ticket.code)
      await page.close()
    }
    assert.equal(blocked, false)
  } finally {
    await browser.close()
  }
}

// Never print a fragment, form input or browser diagnostics containing credentials.
probe().catch(() => (process.exitCode = 1))
