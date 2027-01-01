// Hold a real history reply so the page must abandon its old subscription.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'

let stage = 'input'

async function probe() {
  const { url, password, thread, operation } = await json(process.stdin)
  assert.match(url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { origin, port, host } = new URL(url)
  assert.ok(origin === url && Number(port) >= 1024 && port !== '7002')
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  let release
  const gate = new Promise((resolve) => {
    release = resolve
  })
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let blocked = false
    let held = 0
    let ready
    const received = new Promise((resolve) => {
      ready = resolve
    })
    await context.route('**/*', async (route) => {
      const request = route.request()
      const target = new URL(request.url())
      if (
        target.origin !== origin ||
        (request.method() !== 'GET' && target.pathname !== '/api/v2/auth/login')
      ) {
        blocked = true
        return route.abort()
      }
      if (!target.pathname.endsWith('/operation-history')) return route.continue()
      held++
      assert.equal(target.searchParams.get('threadId'), thread)
      const response = await route.fetch({ maxRedirects: 0 })
      assert.equal(response.status(), 200)
      const items = (await response.json()).items
      assert.ok(items.some((row) => row.operationId === operation && row.state === 'unknown'))
      ready()
      await gate
      await route.fulfill({ response }).catch(() => {})
    })
    await context.routeWebSocket(
      (target) => target.href !== 'wss://' + host + '/api/v2/events',
      (ws) => {
        blocked = true
        return ws.close()
      },
    )
    const page = await context.newPage()
    page.setDefaultTimeout(12000)
    stage = 'login'
    await page.goto(url + '/login')
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await page.locator('button[type=submit]').click()
    stage = 'first selection'
    const row = (n) =>
      page
        .locator('.thread-row')
        .filter({ hasText: 'Review fixture ' + n })
        .first()
    await row(0).click()
    stage = 'blocked message'
    const review = page.getByRole('button', { name: '核对上次操作', exact: true })
    await review.click()
    const panel = page.getByRole('dialog', { name: '会话操作记录', exact: true })
    await panel.waitFor()
    stage = 'outstanding history'
    await Promise.race([
      received,
      page.waitForTimeout(10000).then(() => {
        throw Error('no response')
      }),
    ])
    const abandoned = page.waitForEvent('requestfailed', {
      predicate: (r) => new URL(r.url()).pathname.endsWith('/operation-history'),
    })
    stage = 'selection change'
    // The dialog blocks a pointer click. Exercise the selection watcher by
    // activating the other row's real handler without mutating application state.
    await row(1).evaluate((element) => element.click())
    await panel.waitFor({ state: 'detached' })
    release()
    stage = 'aborted read'
    assert.equal((await abandoned).failure().errorText, 'net::ERR_ABORTED')
    await page.getByLabel('会话消息输入').waitFor()
    assert.equal(held, 1)
    assert.equal(await review.count(), 0)
    assert.ok(!(await page.locator('body').innerText()).includes(operation))
    assert.equal(blocked, false)
  } finally {
    release()
    await browser.close()
  }
}

probe().catch(() => {
  console.error('History browser failed at ' + stage)
  process.exitCode = 1
})
