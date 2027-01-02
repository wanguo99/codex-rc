// Only vary the deployment response in the negative cases. All static assets are the stock build.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const url = process.argv[2]
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
const { port, origin } = new URL(url)
assert.ok(url === origin && Number(port) >= 1024 && port !== '7002')
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
try {
  const endpoint = origin + '/api/v2/deployment'
  for (const change of [null, { mode: 'local' }, { modes: [] }, { apiVersion: 1 }, { sshTerminal: 'on' }]) {
    const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let blocked = false
    await ctx.route('**/*', async (route) => {
      const req = route.request()
      const path = new URL(req.url())
      if (path.origin !== origin || req.method() !== 'GET') {
        blocked = true
        return route.abort()
      }
      if (change && req.url() === endpoint) {
        const response = await route.fetch({ maxRedirects: 0 })
        assert.equal(response.status(), 200)
        return route.fulfill({ response, json: { ...(await response.json()), ...change } })
      }
      if (
        change &&
        path.pathname.startsWith('/api/') &&
        path.searchParams.get('capabilities') !== 'browser-login'
      ) {
        blocked = true
        return route.abort()
      }
      return route.continue()
    })
    await ctx.routeWebSocket('**/*', (socket) => {
      blocked = true
      return socket.close()
    })
    const page = await ctx.newPage()
    page.setDefaultTimeout(12000)
    await page.goto(origin + '/login')
    if (change) {
      await page.getByRole('status').filter({ hasText: '无法识别部署' }).waitFor()
      assert.equal(await page.locator('#login-name').count(), 0)
    } else {
      await page.locator('#login-name').waitFor()
    }
    await ctx.close()
    assert.equal(blocked, false)
  }
} finally {
  await browser.close()
}
