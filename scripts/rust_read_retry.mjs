// Use the stock workspace fixture and its built assets on an isolated loopback server.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const frontend = resolve(process.argv[2] ?? 'frontend')
const { loggedIn } = await import(pathToFileURL(resolve(frontend, 'tests/workspace/logged-in.mjs')))

for (const [hint, count] of [
  ['1', 3],
  ['5', 1],
  [null, 1],
  ['date', 2],
]) {
  await loggedIn(async ({ page, sessionRow, interactionWrites, lifecycleWrites }) => {
    await sessionRow('项目 B').waitFor()
    // Login and the first workspace event can each refresh the catalog. Let the
    // initial fetches settle before starting one user pagination request.
    await page.waitForFunction(() => {
      const reads = performance.getEntriesByType('resource').filter((item) => item.name.includes('/targets/'))
      return reads.length > 0 && reads.every((item) => performance.now() - item.responseEnd > 600)
    })
    const more = page.getByRole('button', { name: '加载更多会话 · west', exact: true })
    const attempts = []
    await page.route('**/targets/west/threads?*cursor=older', (route) => {
      const request = route.request()
      attempts.push({
        start: performance.now(),
        device: request.headers()['x-rc-device'],
        method: request.method(),
      })
      // UTC dates have whole-second precision. Leave 1.2–2.2 s until the
      // first retry, then omit the hint to terminate the retry sequence.
      const value =
        hint === 'date' ? (attempts.length === 1 ? new Date(Date.now() + 2200).toUTCString() : null) : hint
      return route.fulfill({
        status: 429,
        headers: value ? { 'Retry-After': value } : {},
        json: { code: 'HTTP_429', detail: '合成读取繁忙。' },
      })
    })
    // A concurrent workspace refresh may clear the alert again. Observe each
    // rendered frame from before the click, without changing the refresh loop.
    const warning = page.waitForFunction(
      () =>
        Array.from(document.querySelectorAll('[role=alert]')).some(
          (node) => node.textContent.trim() === '合成读取繁忙。' && node.checkVisibility(),
        ),
      undefined,
      { polling: 'raf', timeout: 8000 },
    )
    try {
      await Promise.all([warning, more.click()])
    } catch (error) {
      console.error('Retry-After', hint ?? 'absent', 'observed GETs', attempts.length)
      throw error
    }
    assert.equal(attempts.length, count)
    assert.ok(attempts[0].device)
    for (const [index, attempt] of attempts.entries()) {
      assert.equal(attempt.method, 'GET')
      assert.equal(attempt.device, attempts[0].device)
      if (index) assert.ok(attempt.start - attempts[index - 1].start >= 950)
    }
    assert.equal(interactionWrites.length, 0)
    assert.equal(lifecycleWrites.length, 0)
    assert.ok(await sessionRow('项目 B').isVisible())
    console.log('PASS Chromium Retry-After', hint ?? 'absent', 'GETs', attempts.length)
  })
}
