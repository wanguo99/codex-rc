// Each browser gets an isolated origin and synthetic device identities.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'

const root = fileURLToPath(new URL('../', import.meta.url))
const server = await preview({
  root,
  configFile: false,
  preview: { host: '127.0.0.1', port: 0 },
  logLevel: 'silent',
})
let browser
try {
  browser = await launchFixtureBrowser()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  for (const mode of ['central']) {
    for (const failure of ['lost reply', 'never arrived', 'new login']) {
      const page = await browser.newPage({ serviceWorkers: 'block' })
      const version = mode === 'local' ? 'v1' : 'v2'
      const original = 'fixture-original'
      let device = original
      let offline = false
      let writes = 0
      await page.route('**/api/**', async (route) => {
        const url = new URL(route.request().url())
        const path = url.pathname.replace(/^\/api\/v2\/tabs\/[a-f0-9]{32}\//, '/api/v2/')
        if (path === '/api/v2/deployment')
          return route.fulfill({ json: { mode, apiVersion: mode === 'local' ? 1 : 2 } })
        if (path === '/api/' + version + '/auth/session') {
          if (url.searchParams.get('capabilities') === 'tab-sessions')
            return route.fulfill({ json: { authenticated: false, tabSessions: true } })
          if (offline) return route.abort()
          return route.fulfill({
            json: {
              authenticated: !!device,
              deviceId: device,
              authMode: 'password',
              mustChangePassword: !!device,
              username: 'fixture',
              role: 'owner',
              user: { id: 'fixture-user', username: 'fixture', platformRole: 'user' },
              workspace: { id: 'fixture-workspace', label: 'Fixture' },
            },
          })
        }
        if (path === '/api/' + version + '/auth/logout') {
          assert.equal(route.request().headers()['x-rc-device'], original)
          assert.equal(route.request().method(), 'POST')
          writes++
          if (writes === 1) {
            offline = true
            if (failure === 'lost reply') device = null
            return route.abort()
          }
          assert.equal(device, original)
          device = null
          return route.fulfill({ json: { authenticated: false } })
        }
        return route.fulfill({ status: 404, json: {} })
      })
      await page.goto(origin)
      await page.getByRole('button', { name: '退出登录' }).click()
      const locked = page.getByRole('heading', { name: '工作台已锁定' })
      await locked.waitFor()
      await page.getByText('退出结果未确认，请恢复连接后核对。').waitFor()
      await page.reload()
      await locked.waitFor()
      await page.getByText('退出结果未确认，请恢复连接后核对。').waitFor()
      assert.equal(await page.getByRole('button', { name: '退出登录', exact: true }).count(), 0)
      if (failure === 'new login') device = 'fixture-replacement'
      offline = false
      await page.evaluate(() => window.dispatchEvent(new Event('online')))
      if (failure === 'never arrived') {
        await page.getByText('原设备仍已登录，请重试退出。').waitFor()
        assert.equal(writes, 1)
        await page.getByRole('button', { name: '重试退出' }).click()
      }
      if (failure === 'new login') {
        const proceed = page.getByRole('button', { name: '继续使用当前身份' })
        await proceed.waitFor()
        assert.equal(writes, 1)
        await proceed.click()
        await page.getByRole('heading', { name: '设置新密码' }).waitFor()
        assert.equal(device, 'fixture-replacement')
      } else {
        await page
          .getByRole('heading', { name: mode === 'local' ? '随时接续你的工作' : '登录工作台' })
          .waitFor()
        assert.equal(device, null)
        assert.equal(writes, failure === 'lost reply' ? 1 : 2)
      }
      await page.close()
    }
  }
  console.log('PASS weak-network logout, reload, same-device retry and identity replacement: ' + engine)
} finally {
  await browser?.close()
  await server.close()
}
