import { test, assert, shell, active } from './harness.mjs'

// The browser can read sessionStorage when quota prevents a new write.
// Bound the synthetic outage to two failures to check the resulting third navigation.
for (const pattern of ['**/assets/index-*.js', '**/assets/startApp-*.css']) {
  test('startup can retry again when flag writes alone fail ' + pattern, async (t) => {
    const { page, origin, login } = await shell(t)
    await page.addInitScript(() => {
      const original = Storage.prototype.setItem
      Storage.prototype.setItem = function (key, value) {
        if (key === 'codex-rc.startup-retry') throw new DOMException('Fixture', 'QuotaExceededError')
        return original.call(this, key, value)
      }
    })
    let hits = 0
    await page.route(pattern, (route) => (++hits <= 2 ? route.abort() : route.fallback()))
    await page.goto(origin)
    await login.waitFor({ timeout: 12000 })
    // CHECK early-retry-again
    assert.equal(hits, 3)
  })
}

test('deployment redetection preserves the manual link and its focus', async (t) => {
  const { page, origin, state, login } = await shell(t, { deployment: { apiVersion: 1 } })
  await page.clock.install()
  await page.goto(origin)
  await page.getByText(/无法识别部署/).waitFor()
  const link = page.getByRole('link', { name: '重新加载' })
  await link.focus()
  await page.route('**/api/v2/deployment', (route) => route.fulfill({ status: 503 }), { times: 1 })
  await page.clock.fastForward(550)
  await page.getByText(/正在自动重连/).waitFor()
  // CHECK early-redetection-focus
  await active(link)
  state.deployment = undefined
  await page.clock.fastForward(1100)
  await login.waitFor()
  const flag = await page.evaluate(() => {
    const script = document.createElement('script')
    script.type = 'module'
    document.body.append(script)
    script.dispatchEvent(new Event('error'))
    return sessionStorage.getItem('codex-rc.startup-retry')
  })
  // CHECK early-late-error
  assert.equal(flag, null)
  assert.ok(await login.isVisible())
})
