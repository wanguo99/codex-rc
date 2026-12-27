import { test, assert, shell, component } from './harness.mjs'

test('direct login URL, private identity gate, public bundle and obsolete slot cleanup', async (t) => {
  const { page, origin, state, login, workspace } = await shell(t)
  await page.addInitScript(() => {
    if (new URL(location.href).searchParams.has('account-slot'))
      history.replaceState({ codexRcAccountSlot: 'fixture', retain: 'scope' }, '', location.href)
    const fetch = window.fetch
    window.seen = []
    window.fetch = (url, opts) => {
      if (typeof url === 'string' && url.startsWith('/api/v2/'))
        window.seen.push({ url, credentials: opts?.credentials, cache: opts?.cache })
      return fetch(url, opts)
    }
  })
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  await page.route(
    '**/api/v2/deployment',
    async (route) => {
      seen.resolve()
      await release.promise
      return route.fulfill({ json: { apiVersion: 2 } })
    },
    { times: 1 },
  )
  try {
    await Promise.all([
      page.waitForResponse('**/assets/RcApp-*.js'),
      seen.promise,
      page.goto(origin + '/login?account-slot=stale&keep=1'),
    ])
    const current = await page.evaluate(() => [
      location.search,
      history.state.codexRcAccountSlot ?? null,
      history.state.retain,
    ])
    // CHECK proof-early-start-slot
    assert.deepEqual(current, ['?keep=1', null, 'scope'])
    const meta = await page.evaluate(() =>
      ['meta[name=viewport]', 'link[rel=manifest]', 'link[rel=apple-touch-icon]'].map((s) => {
        const el = document.querySelector(s)
        return el.content || el.getAttribute('href')
      }),
    )
    // CHECK proof-early-start-meta
    assert.deepEqual(meta, [
      'width=device-width, initial-scale=1.0, viewport-fit=cover',
      './manifest.webmanifest',
      '/icons/icon-192.png',
    ])
    // CHECK proof-early-start-probes
    assert.deepEqual(await page.evaluate(() => window.seen), [
      { url: '/api/v2/deployment', credentials: 'same-origin', cache: 'no-store' },
      { url: '/api/v2/auth/session?capabilities=browser-login', credentials: 'omit', cache: 'no-store' },
    ])
    // CHECK proof-early-start-parallel
    assert.equal(await login.count(), 0)
    assert.equal(await workspace.count(), 0)
    assert.ok(await page.locator('[data-codex-startup]').isVisible())
  } finally {
    release.resolve()
  }
  await login.waitFor()
  const anonymous = new URL(page.url()).pathname
  state.user = 'fixture'
  await page.goto(origin + '/login')
  await workspace.waitFor()
  // CHECK proof-early-login-direct
  assert.deepEqual([anonymous, new URL(page.url()).pathname], ['/login', '/'])
})

test('a parsing document defers entry failure until the startup message exists', async (t) => {
  const { page, origin } = await shell(t)
  // The normal build defers boot.js. Here a parser-blocking fixture runs the
  // same script early, isolating its defensive DOMContentLoaded branch.
  await page.route(origin + '/parse', (r) =>
    r.fulfill({
      contentType: 'text/html',
      body: `
    <!doctype html><meta charset="UTF-8">
    <script src="/assets/boot.js"></script>
    <script type="module" id="entry"></script>
    <script>
      window.atFailure=document.readyState
      sessionStorage.setItem('codex-rc.startup-retry','1')
      document.getElementById('entry').dispatchEvent(new Event('error'))
    </script>
    <main data-codex-startup><p role="status">pending</p></main>
    <script>window.beforeReady=document.querySelector('[role=status]').textContent</script>
  `,
    }),
  )
  await page.goto(origin + '/parse')
  // CHECK proof-early-dom-ready
  assert.deepEqual(
    await page.evaluate(() => [
      window.atFailure,
      window.beforeReady,
      document.querySelector('[role=status]').textContent,
    ]),
    ['loading', 'pending', '工作台入口加载失败，请重新加载。'],
  )
})

test('deployment object, terminal and shared capability validation matrix', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const mod = await import('/src/adapters/deployment.ts')
    const signal = new AbortController().signal
    const check = async (fn, response) => {
      const original = window.fetch
      window.fetch = async () => response
      try {
        const value = await fn(signal)
        return fn === mod.discoverDeployment ? mod.sshTerminalEnabled : value
      } catch (e) {
        return e instanceof mod.DeploymentIncompatible ? 'incompatible' : 'offline'
      } finally {
        window.fetch = original
      }
    }
    const matrix = async (fn, values) => {
      const out = []
      for (const x of values) out.push(await check(fn, x instanceof Response ? x : Response.json(x)))
      return out
    }
    return [
      await matrix(mod.discoverDeployment, [
        { apiVersion: 2, sshTerminal: true },
        { apiVersion: 2 },
        { apiVersion: 2, sshTerminal: false },
        { apiVersion: 2, sshTerminal: 1 },
        { apiVersion: '2' },
        { apiVersion: 2, modes: [] },
        { apiVersion: 2, mode: null },
        new Response('', { status: 404 }),
        new Response('{}'),
        new Response('[', { headers: { 'Content-Type': 'application/json' } }),
        [],
        null,
        3,
        new Response('', { status: 502 }),
        new Response('', { status: 503 }),
        new Response('', { status: 504 }),
      ]),
      await matrix(mod.supportsSharedLogin, [
        { authenticated: false, sharedLogin: true },
        { authenticated: false },
        { authenticated: false, sharedLogin: false },
        { authenticated: true, sharedLogin: true },
        { sharedLogin: true },
        { authenticated: false, sharedLogin: 'yes' },
        new Response('', { status: 404 }),
      ]),
    ]
  })
  // CHECK proof-early-deployment-types
  assert.deepEqual(result[0], [
    true,
    false,
    false,
    ...Array(10).fill('incompatible'),
    ...Array(3).fill('offline'),
  ])
  // CHECK proof-early-shared-types
  assert.deepEqual(result[1], [true, false, false, ...Array(4).fill('incompatible')])
})

test('deployment backs off to the five-second cap and disposes each pair of probes', async (t) => {
  const { page, origin, login } = await shell(t)
  await page.addInitScript(() => {
    const fetch = window.fetch,
      set = window.setTimeout
    window.probes = []
    window.delays = []
    window.fetch = (url, init) => {
      if (url === '/api/v2/deployment') {
        window.probes.push(init.signal)
        if (window.probes.length <= 6) return Promise.resolve(new Response('', { status: 503 }))
      }
      if (url === '/api/v2/auth/session?capabilities=browser-login') {
        if (window.probes.at(-1) !== init.signal) window.split = true
        if (window.probes.length <= 6)
          return Promise.resolve(Response.json({ authenticated: false, sharedLogin: true }))
      }
      return fetch(url, init)
    }
    window.setTimeout = (fn, ms, ...args) => {
      if (window.probes.length > 0 && window.probes.length <= 6 && ms >= 500 && ms < 12000) {
        window.delays.push(ms)
        return set(fn, 0, ...args)
      }
      return set(fn, ms, ...args)
    }
  })
  await page.goto(origin)
  await login.waitFor()
  // CHECK proof-early-backoff
  assert.deepEqual(await page.evaluate(() => window.delays), [500, 1000, 2000, 4000, 5000, 5000])
  // CHECK proof-early-probe-abort
  assert.deepEqual(await page.evaluate(() => [!!window.split, window.probes.map((s) => s.aborted)]), [
    false,
    Array(7).fill(true),
  ])
})

test('the workbench link also works before the delayed session chunk finishes', async (t) => {
  const { origin, page, workspace, calls } = await shell(t, { user: 'fixture' })
  const pending = Promise.withResolvers(),
    release = Promise.withResolvers()
  let attempts = 0
  await page.route('**/assets/SessionWorkspace-*.js', async (route) => {
    if (++attempts !== 1) return route.fallback()
    pending.resolve()
    await release.promise
    await route.abort()
  })
  try {
    await Promise.all([pending.promise, page.goto(origin + '/?retain=1', { waitUntil: 'domcontentloaded' })])
    const link = page.getByRole('link', { name: '重新加载' })
    await page
      .getByRole('status')
      .filter({ hasText: /正在加载工作台/ })
      .waitFor()
    assert.equal(await workspace.count(), 0)
    await Promise.all([page.waitForEvent('framenavigated'), link.click()])
  } finally {
    release.resolve()
  }
  await workspace.waitFor()
  // CHECK proof-early-start-loading-reload
  assert.equal(attempts, 2)
  assert.equal(calls.filter((k) => k === 'GET deployment').length, 2)
  assert.equal(new URL(page.url()).search, '?retain=1')
})
