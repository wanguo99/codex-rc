// Inspect only the public policy of an isolated deployment.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const [url, days] = process.argv.slice(2)
assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
const { port, origin } = new URL(url)
assert.ok(url === origin && Number(port) >= 1024 && port !== '7002')
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
try {
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  let forbidden = false
  await context.route('**/*', (route) => {
    const req = route.request()
    if (new URL(req.url()).origin === origin && req.method() === 'GET') return route.continue()
    forbidden = true
    return route.abort()
  })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const [session] = await Promise.all([
    page.waitForResponse(url + '/api/v2/auth/session'),
    page.goto(url + '/login'),
  ])
  const policy = await session.json()
  await page.locator('#login-name').waitFor()
  const period = page.locator('.login-duration')
  assert.equal(await period.count(), Number(days) ? 1 : 0)
  if (Number(days)) assert.ok((await period.innerText()).includes(days + ' 天'))
  assert.equal(await page.getByRole('link', { name: '注册账号' }).count(), policy.publicRegistration ? 1 : 0)
  await page.getByRole('button', { name: '忘记密码' }).click()
  if (policy.accountRecovery)
    await page.getByRole('button', { name: '使用管理员恢复码', exact: true }).click()
  await page.getByRole('heading', { name: '管理员恢复码', exact: true }).waitFor()
  assert.equal(forbidden, false)
  await context.close()
} finally {
  await browser.close()
}
