import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'

// Keep the page handler until fixture teardown. Removing the last one-shot
// handler while a context route is still running can continue that request twice.
export async function releasedParent(page, { base, raw, target, epoch, deviceId }, release) {
  const result = Promise.withResolvers()
  let claimed = false
  await page.route(base + '/threads?*', async (route) => {
    if (claimed) return route.fallback()
    claimed = true
    let failure = 'request'
    try {
      const request = route.request()
      assert.equal(request.method(), 'GET')
      assert.equal(request.headers()['x-rc-device'], deviceId)
      failure = 'release'
      await release()
      await wait(450)
      failure = 'fetch'
      const response = await route.fetch({ maxRedirects: 0 })
      assert.ok(response.ok() && !response.headers()['x-rc-stub'])
      failure = 'scope'
      const data = await response.json()
      assert.ok(data.targetId === target && data.epoch === epoch)
      failure = 'row'
      const row = data.threads.find((thread) => thread.id === raw)
      assert.equal(typeof row?.attached, 'boolean')
      failure = 'fulfill'
      await route.fulfill({ response })
      result.resolve({ row })
    } catch {
      // Route callbacks run outside pair(). Report a fixed stage, never the
      // raw Playwright error, which can contain the request headers.
      result.resolve({ failure })
      await route.abort().catch(() => {})
    }
  })
  const timer = setTimeout(() => result.resolve({ failure: 'timeout' }), 34000)
  try {
    return await result.promise
  } finally {
    clearTimeout(timer)
  }
}
