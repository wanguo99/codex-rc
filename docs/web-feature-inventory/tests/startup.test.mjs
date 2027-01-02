import { test, assert, shell, component, button, field } from './harness.mjs'

const retry = 'codex-rc.startup-retry'
const readRetry = (page) => page.evaluate((k) => sessionStorage.getItem(k), retry)
const reloadLink = (page) => page.getByRole('link', { name: '重新加载' })

test('old bookmark and user reload while identity is pending', async (t) => {
  const { page, origin, login } = await shell(t)
  await page.goto(origin + '/central/')
  await login.waitFor()
  // CHECK old-shell
  assert.equal(new URL(page.url()).pathname, '/login')
  const session = '**/api/v2/auth/session'
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    session,
    async (route) => {
      seen.resolve()
      await release.promise
      await route.abort()
    },
    { times: 1 },
  )
  await Promise.all([seen.promise, page.reload()])
  await reloadLink(page).click()
  release.resolve()
  // CHECK identity-reload
  await login.waitFor()
})

for (const [pattern, label] of [
  ['**/assets/index-*.js', '入口'],
  ['**/assets/startApp-*.css', '资源'],
]) {
  test('one retry for ' + label + ', then manual recovery', async (t) => {
    const { page, origin, login } = await shell(t)
    let count = 0
    await page.route(pattern, (route) => {
      count++
      return route.abort()
    })
    await page.goto(origin)
    await page.getByRole('status').filter({ hasText: /重试/ }).waitFor()
    await page
      .getByRole('status')
      .filter({ hasText: /^(工作台入口加载失败，请重新加载。|工作台资源未加载。)$/ })
      .waitFor()
    // CHECK entry-reload
    assert.equal(count, 2)
    assert.equal(await readRetry(page), '1')
    await page.unroute(pattern)
    await reloadLink(page).click()
    // CHECK shell-link
    await login.waitFor()
    // CHECK chunk-reload
    assert.equal(await readRetry(page), null)
  })
}

test('blocked storage leaves the manual link', async (t) => {
  const { page, origin } = await shell(t)
  await page.addInitScript(() =>
    Object.defineProperty(window, 'sessionStorage', {
      get() {
        throw Error('fixture blocked')
      },
    }),
  )
  await page.route('**/assets/index-*.js', (r) => r.abort())
  await page.goto(origin)
  // CHECK entry-storage
  await page.getByText('工作台入口加载失败，请重新加载。', { exact: true }).waitFor()
  assert.ok(await reloadLink(page).isVisible())
})

test('error after the mount stripped the original shell, and tighter limits', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const mod = await import('/src/startupShell.ts')
    mod.updateStartupMessage('fixture-rebuild')
    const { configureLimits, limits } = await import('/src/domain/composer.ts')
    const start = limits.imageCount
    configureLimits({ imageCount: start + 1, messageChars: 27, fileCount: 0 })
    return [limits.imageCount === start, limits.messageChars, limits.fileCount > 0]
  })
  // CHECK deployment-limits
  assert.deepEqual(result, [true, 27, true])
  assert.ok(await page.getByText('fixture-rebuild').isVisible())
  await Promise.all([page.waitForEvent('framenavigated'), reloadLink(page).click()])
  // CHECK rebuilt-shell
  assert.equal(await reloadLink(page).count(), 0)
})

test('public service worker and capability gates precede personal requests', async (t) => {
  const { page, origin, state, login, calls } = await shell(t, {
    deployment: { apiVersion: 2, mode: 'obsolete' },
  })
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'serviceWorker', {
      value: {
        register(url) {
          window.workerUrl = url
          return Promise.reject(Error('fixture'))
        },
      },
    })
  })
  const incompatible = page.getByText(/无法识别部署/)
  await page.goto(origin)
  await incompatible.waitFor()
  // CHECK worker-start
  assert.equal(await page.evaluate(() => window.workerUrl), '/sw.js')
  assert.equal(calls.filter((x) => x === 'GET auth/session').length, 1)
  state.deployment = undefined
  state.capabilities = { authenticated: true, sharedLogin: true }
  await page.reload()
  await incompatible.waitFor()
  // CHECK deployment
  assert.equal(calls.filter((x) => x === 'GET auth/session').length, 2)
  state.capabilities = undefined
  await login.waitFor()
  assert.ok(calls.includes('GET deployment'))
})

test('deployment aborts after twelve seconds using the browser clock', async (t) => {
  const { page, origin, login } = await shell(t)
  await page.clock.install()
  const url = '**/api/v2/deployment'
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    url,
    async (route) => {
      seen.resolve()
      await release.promise
      await route.abort()
    },
    { times: 1 },
  )
  await Promise.all([seen.promise, page.goto(origin)])
  await page.clock.fastForward(12050)
  // CHECK deployment-timeout
  await page.getByText(/正在自动重连/).waitFor()
  release.resolve()
  await page.clock.fastForward(520)
  await login.waitFor()
})

test('workspace chunk failure has its own reload link', async (t) => {
  const { page, origin, workspace } = await shell(t, { user: 'fixture' })
  const pattern = '**/assets/SessionWorkspace-*.js'
  await page.route(pattern, (r) => r.abort())
  await page.goto(origin)
  await page.getByText('工作台资源未加载，请重新加载。').waitFor()
  await page.unroute(pattern)
  await reloadLink(page).click()
  // CHECK workspace-chunk
  await workspace.waitFor()
})
