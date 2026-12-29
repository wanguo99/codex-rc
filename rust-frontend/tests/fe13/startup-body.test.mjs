import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'

// Return valid headers immediately. Interrupt just the capability body, then
// hold the next real fixture response until the public failure state is checked.
for (const fault of ['deadline', 'offline']) {
  test('FE13.14 W01-020/021/022 capability body interrupted by ' + fault, () =>
    withWorkspaceFixture(async ({ page, origin, assetServer }) => {
      const sessions = []
      page.on('request', (req) => {
        if (req.url() === origin + '/api/v2/auth/session') sessions.push(req.method())
      })
      let disconnect
      assetServer.serveApi((route) => {
        route.beginPartialJson()
        disconnect = route.abort
      })
      await page.addInitScript(() => {
        const fetch = window.fetch
        const probe = (window.bodyProbe = { times: [] })
        window.fetch = async function (url, options) {
          if (!String(url).endsWith('/api/v2/auth/session?capabilities=browser-login'))
            return fetch.call(this, url, options)
          probe.times.push(performance.now())
          if (probe.times.length !== 1) return fetch.call(this, url, options)
          options.signal.addEventListener('abort', () => {
            probe.abortedAt = performance.now()
          })
          const response = await fetch.call(this, url, options)
          probe.firstStatus = response.status
          return response
        }
      })
      let first = true
      const recovery = Promise.withResolvers()
      await page.route('**/auth/session?capabilities=browser-login', async (route) => {
        if (first) {
          first = false
          return route.continue()
        }
        await recovery.promise
        await route.fallback()
      })
      try {
        await page.goto(origin, { waitUntil: 'commit' })
        await page.waitForFunction(() => window.bodyProbe.firstStatus === 200, null, { timeout: 5000 })
        assert.equal(typeof disconnect, 'function')
        if (fault === 'offline') await disconnect()
        const shell = page.locator('[data-codex-startup]')
        await shell.getByText(/暂时无法连接 Codex RC，正在自动重连/).waitFor({
          timeout: fault === 'deadline' ? 16500 : 5000,
        })
        await page.waitForFunction(() => window.bodyProbe.times.length === 2, null, { timeout: 3000 })
        const { abortedAt, times } = await page.evaluate(() => window.bodyProbe)
        assert.equal(typeof abortedAt, 'number')
        if (fault === 'deadline') assert.ok(abortedAt - times[0] >= 11900)
        assert.ok(times[1] - abortedAt >= 490)
        assert.equal(await shell.getByText(/无法识别部署/).count(), 0)
        assert.deepEqual(sessions, [])
        assert.equal(await page.getByRole('heading', { name: '登录工作台' }).count(), 0)
      } finally {
        recovery.resolve()
        await disconnect?.()
      }
      await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor({ timeout: 7000 })
      assert.deepEqual(sessions, ['GET'])
      assert.equal(await page.evaluate(() => window.bodyProbe.times.length), 2)
    }),
  )
}
