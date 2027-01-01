// Disposable test runner used by probe_order.py. All payloads stay on the private pipe.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('playwright')
const { url, password, mobile } = await json(stdin)
assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
const endpoint = url + '/api/v2/session-order'
const browser = await chromium.launch()
try {
  const page = await browser.newPage({
    viewport: mobile ? { width: 390, height: 844 } : { width: 1360, height: 840 },
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
  })
  page.setDefaultTimeout(18000)
  const writes = []
  const rereads = new Set()
  let unexpected = false
  await page.route('**/*', (route) => {
    const request = route.request()
    const target = new URL(request.url())
    if (target.origin !== url) return route.abort()
    if (target.href === endpoint && request.method() === 'PATCH') writes.push(request.postDataJSON())
    else if (
      request.method() !== 'GET' &&
      !(target.pathname === '/api/v2/auth/login' && request.method() === 'POST')
    ) {
      unexpected = true
      return route.abort()
    }
    return route.continue()
  })
  page.on('response', (r) => {
    if (
      writes.length &&
      r.ok() &&
      r.request().method() === 'GET' &&
      new URL(r.url()).pathname.endsWith('/preferences')
    )
      rereads.add(r.url())
  })
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  const rows = page.locator('.thread-list .thread-row.row-reorderable')
  await rows.nth(1).waitFor()
  const labels = () => rows.locator('.session-title-text').allTextContents()
  const before = await labels()
  assert.equal(new Set(before).size, 2)
  const sort = page.getByLabel('会话排序', { exact: true })
  const prior = await sort.inputValue()
  assert.equal(prior, 'recent')
  const [response] = await Promise.all([
    page.waitForResponse(endpoint),
    mobile ? rows.first().dragTo(rows.nth(1)) : rows.first().press('ArrowDown'),
  ])
  await response.finished()
  await page.waitForFunction(
    (prior) => document.querySelector('select[aria-label="会话排序"]')?.value === prior,
    prior,
  )
  await rows.nth(1).waitFor()
  assert.deepEqual(await labels(), before)
  assert.equal(unexpected, false)
  assert.equal(writes.length, 1)
  assert.equal(response.request().method(), 'PATCH')
  console.log(
    JSON.stringify({
      payload: writes[0],
      before: before.map((title) => title.trim()),
      status: response.status(),
      stub: response.headers()['x-rc-stub'] === 'true',
      rereads: rereads.size,
      restored: true,
    }),
  )
} finally {
  await browser.close()
}
