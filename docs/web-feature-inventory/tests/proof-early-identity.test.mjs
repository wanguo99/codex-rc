import { test, assert, shell, button, field } from './harness.mjs'

test('a second tab waits for the same-origin browser lock while the first identity is pending', async (t) => {
  const { origin, page, workspace } = await shell(t, { user: 'fixture' })
  const peer = await page.context().newPage()
  const seen = Promise.withResolvers(),
    release = Promise.withResolvers()
  const reads = []
  const url = '**/api/v2/auth/session'
  await page.route(url, async (route) => {
    reads.push('first')
    seen.resolve()
    await release.promise
    await route.fulfill({
      json: {
        authenticated: true,
        deviceId: 'device-fixture',
        workspace: { id: 'space', label: '样例工作区' },
        user: { id: 'fixture', username: 'fixture', platformRole: 'user' },
      },
    })
  })
  await peer.route(url, (route) => {
    reads.push('peer')
    return route.fallback()
  })
  try {
    await Promise.all([seen.promise, page.goto(origin)])
    await peer.goto(origin)
    await peer.waitForFunction(async () =>
      (await navigator.locks.query()).pending.some((l) => l.name === 'codex-rc.browser'),
    )
    // CHECK proof-early-login-lock
    assert.deepEqual(reads, ['first'])
  } finally {
    release.resolve()
  }
  await Promise.all([workspace.waitFor(), peer.locator('.workspace').waitFor()])
  assert.deepEqual(reads, ['first', 'peer'])
  for (const p of [page, peer]) assert.equal(await p.evaluate(() => history.state.rcDevice), 'device-fixture')
})

test('visible login values, length, silent fill, URL, title and in-flight logout signal', async (t) => {
  const { origin, page, login, workspace, state } = await shell(t)
  await page.addInitScript(() => {
    window.hints = []
    const notify = BroadcastChannel.prototype.postMessage
    BroadcastChannel.prototype.postMessage = function (v) {
      if (this.name === 'codex-rc.login') window.hints.push(v)
      return notify.call(this, v)
    }
  })
  await page.goto(origin + '/?retain=1')
  await login.waitFor()
  const location = () =>
    page.evaluate(() => [window.location.pathname, window.location.search, history.length])
  const signedOut = await location()
  const username = field(page, '用户名'),
    secret = field(page, '密码')
  await username.fill('x'.repeat(44))
  // CHECK proof-early-login-max
  assert.equal(await username.inputValue(), 'x'.repeat(40))
  await username.fill('fixture-old')
  await secret.fill('fixture-old')
  await username.evaluate((e) => (e.value = '  fixture  '))
  await secret.evaluate((e) => (e.value = '  fixture-value  '))
  await button(page, '显示密码').click()
  // CHECK proof-early-login-silent
  assert.deepEqual(
    [await username.inputValue(), await secret.inputValue(), await secret.getAttribute('type')],
    ['  fixture  ', '  fixture-value  ', 'text'],
  )
  const [request] = await Promise.all([page.waitForRequest('**/auth/login'), button(page, '登录').click()])
  // CHECK proof-early-login-payload
  assert.deepEqual(request.postDataJSON(), {
    username: 'fixture',
    password: '  fixture-value  ',
    remember: false,
  })
  await workspace.waitFor()
  // CHECK proof-early-login-url
  assert.deepEqual(
    [signedOut, await location()],
    [
      ['/login', '?retain=1', signedOut[2]],
      ['/', '?retain=1', signedOut[2]],
    ],
  )
  assert.equal(await page.title(), 'fixture · Codex RC')
  const release = Promise.withResolvers(),
    seen = Promise.withResolvers()
  await page.route('**/auth/logout', async (r) => {
    seen.resolve()
    await release.promise
    state.user = null
    await r.fulfill({ json: { authenticated: false } })
  })
  try {
    await button(page, /用户账户菜单$/).click()
    await page.getByRole('menuitem', { name: '退出登录' }).click()
    await seen.promise
    await page.getByRole('heading', { name: '工作台已锁定' }).waitFor()
    // CHECK proof-early-login-immediate
    assert.equal(await workspace.count(), 0)
    // CHECK proof-early-login-hints
    assert.deepEqual(await page.evaluate(() => window.hints), ['check', 'check'])
  } finally {
    release.resolve()
  }
  await login.waitFor()
  // CHECK proof-early-login-title
  assert.equal(await page.title(), 'Codex RC')
  assert.deepEqual(await location(), signedOut)
  assert.deepEqual(await page.evaluate(() => window.hints), ['check', 'check', 'check'])
})

for (const authenticated of [false, true]) {
  test('initial identity clears stale history while signed out or restricted ' + authenticated, async (t) => {
    const { page, origin, login, calls } = await shell(
      t,
      authenticated ? { user: 'fixture', initial: true } : {},
    )
    await page.addInitScript(() =>
      history.replaceState(
        {
          codexRcOpenSession: { id: 'fixture' },
          codexRcReadingPositions: [{ id: 'reading' }],
          retain: true,
        },
        '',
      ),
    )
    await page.goto(origin)
    await (authenticated ? page.getByRole('heading', { name: '设置新密码' }) : login).waitFor()
    // CHECK proof-early-login-clear
    assert.deepEqual(
      await page.evaluate(() => [
        history.state.codexRcOpenSession,
        history.state.codexRcReadingPositions,
        history.state.retain,
      ]),
      [null, [], true],
    )
    assert.ok(!calls.includes('GET targets'))
  })
}

test('incomplete private identity cannot mount a workspace or retain admin controls', async (t) => {
  const { page, origin, login, state, calls, workspace } = await shell(t, { user: 'fixture', admin: true })
  for (const session of [
    { user: null },
    { user: { id: '' } },
    { workspace: { id: '' } },
    { workspace: null },
    { deviceId: '' },
    { deviceId: null },
  ]) {
    state.session = session
    await page.goto(origin)
    await login.waitFor()
    // CHECK proof-early-login-incomplete
    assert.equal(await workspace.count(), 0)
    assert.equal(await button(page, /用户账户菜单$/).count(), 0)
    assert.equal(await page.title(), 'Codex RC')
  }
  assert.ok(!calls.includes('GET targets'))
})
