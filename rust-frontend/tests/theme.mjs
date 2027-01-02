// Verify the public login shell always starts in the reference palette, and the shared
// semantic color pairs remain readable before any account preference loads.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
import { fixtureDeployment } from './fixture-deployment.mjs'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'
import { assertStartupLayout } from './startup-layout.mjs'

const server = await preview({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  preview: { host: '127.0.0.1', port: 0 },
  logLevel: 'silent',
})
let browser
try {
  browser = await launchFixtureBrowser()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  // The browser can sample the first HTML paint before the JS bundles load.
  const startup = await browser.newContext({
    javaScriptEnabled: false,
    colorScheme: 'light',
    serviceWorkers: 'block',
    viewport: { width: 390, height: 844 },
  })
  try {
    const page = await startup.newPage()
    await page.goto(origin)
    const firstPaint = await page.evaluate(() =>
      [document.documentElement, document.body].map((element) => getComputedStyle(element).backgroundColor),
    )
    assert.deepEqual(firstPaint, Array(2).fill('rgb(3, 10, 17)'))
    await assertStartupLayout(page)
  } finally {
    await startup.close()
  }
  for (const colorScheme of ['light', 'dark']) {
    const context = await browser.newContext({
      colorScheme,
      serviceWorkers: 'block',
      viewport: { width: 320, height: 720 },
    })
    let linksEnabled = true
    await context.route('**/api/**', (route) => {
      const path = new URL(route.request().url()).pathname
      if (path === '/api/v2/deployment') return route.fulfill({ json: fixtureDeployment() })
      if (path.endsWith('/auth/session'))
        return route.fulfill({
          json: {
            authenticated: false,
            sharedLogin: true,
            accountTickets: linksEnabled,
            accountRecovery: linksEnabled,
            publicRegistration: linksEnabled,
          },
        })
      return route.fulfill({ status: 404, json: {} })
    })
    const page = await context.newPage()
    await page.goto(origin)
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
    assert.equal(await page.locator('meta[name="theme-color"]').getAttribute('content'), '#030a11')
    assert.equal(await page.locator('meta[name="color-scheme"]').getAttribute('content'), 'dark')
    const manifest = await page.evaluate(() =>
      fetch('/manifest.webmanifest').then((response) => response.json()),
    )
    assert.equal(manifest.theme_color, '#030a11')
    assert.equal(manifest.background_color, '#03070d')
    const reference = await page.evaluate(() => {
      const style = getComputedStyle(document.documentElement)
      return Object.fromEntries(
        [
          'surface',
          'panel',
          'rail',
          'accent',
          'action-bg',
          'action-hover',
          'dialog-bg',
          'dialog-header-bg',
          'field-bg',
          'floating-bg',
          'text',
          'muted',
          'success',
          'warning',
          'danger',
          'status-running',
        ].map((role) => [role, style.getPropertyValue('--' + role).trim()]),
      )
    })
    assert.deepEqual(reference, {
      surface: '#03070d',
      panel: '#07121b',
      rail: '#030a11',
      accent: '#3ef4ff',
      'action-bg': '#3ef4ff',
      'action-hover': '#70f7ff',
      'dialog-bg': '#05121d',
      'dialog-header-bg': '#081f2c',
      'field-bg': '#030f19',
      'floating-bg': '#071621',
      text: '#f4fbff',
      muted: '#a9c4d2',
      success: '#56ffad',
      warning: '#ffd35c',
      danger: '#ff6074',
      'status-running': '#72a8ff',
    })
    const loginColors = await page.evaluate(() => {
      const card = getComputedStyle(document.querySelector('.login-card'))
      const field = getComputedStyle(document.querySelector('.login-card input'))
      const primary = getComputedStyle(document.querySelector('.login-card .primary'))
      return {
        card: card.backgroundColor,
        field: field.backgroundColor,
        primary: primary.backgroundColor,
        text: primary.color,
      }
    })
    assert.deepEqual(loginColors, {
      card: 'rgb(5, 18, 29)',
      field: 'rgb(3, 15, 25)',
      primary: 'rgb(62, 244, 255)',
      text: 'rgb(3, 18, 23)',
    })
    // Check the optional light palette too; actual preference selection is
    // exercised by the workspace browser fixture.
    if (colorScheme === 'light') await page.locator('html').evaluate((el) => (el.dataset.theme = 'light'))
    const results = await page.evaluate(() => {
      const root = getComputedStyle(document.documentElement)
      function token(role) {
        const probe = document.createElement('span')
        probe.style.color = root.getPropertyValue('--' + role).trim()
        document.body.append(probe)
        const color = getComputedStyle(probe).color
        probe.remove()
        return color
      }
      function luminance(value) {
        return value
          .match(/\d+(?:\.\d+)?/g)
          .slice(0, 3)
          .map((n) => Number(n) / 255)
          .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4))
          .reduce((sum, n, i) => sum + n * [0.2126, 0.7152, 0.0722][i], 0)
      }
      function contrast(a, b) {
        const values = [luminance(a), luminance(b)].sort((x, y) => y - x)
        return (values[0] + 0.05) / (values[1] + 0.05)
      }
      const pairs = [
        ['text', 'panel'],
        ['text', 'surface'],
        ['muted', 'panel'],
        ['muted', 'surface-soft'],
        ['text', 'field-bg'],
        ['chat-link', 'panel'],
        ['on-action', 'action-bg'],
        ['on-action', 'action-hover'],
        ['on-danger', 'danger-solid'],
        ['rail-text', 'rail'],
        ['rail-active-text', 'rail-active'],
        ['brand-text', 'brand-bg'],
        ['chat-agent-text', 'chat-agent-bg'],
        ['chat-user-text', 'chat-user-bg'],
        ['chat-heading', 'chat-agent-bg'],
        ['chat-code-text', 'chat-code-bg'],
        ['chat-code-muted', 'chat-code-header'],
        ['chat-diff-add-text', 'chat-diff-add-bg'],
        ['chat-diff-del-text', 'chat-diff-del-bg'],
        ['success', 'success-bg'],
        ['warning', 'warning-bg'],
        ['danger', 'danger-bg'],
        ['success', 'surface-soft'],
        ['warning', 'surface-soft'],
        ['danger', 'surface-soft'],
      ]
      const card = getComputedStyle(document.querySelector('.login-card'))
      const button = getComputedStyle(document.querySelector('.login-card .primary'))
      return {
        contrasts: pairs.map(([f, b]) => ({ pair: f + '/' + b, ratio: contrast(token(f), token(b)) })),
        card: contrast(card.color, card.backgroundColor),
        button: contrast(button.color, button.backgroundColor),
        agent: token('chat-agent-bg'),
        login: card.backgroundColor,
        rootBackground: root.backgroundColor,
        bodyBackground: getComputedStyle(document.body).backgroundColor,
        browserChrome: root.getPropertyValue('--browser-chrome').trim(),
        fits: document.documentElement.scrollWidth <= innerWidth + 1,
      }
    })
    for (const pair of results.contrasts) assert.ok(pair.ratio >= 4.5, JSON.stringify(pair))
    assert.ok(results.card >= 4.5 && results.button >= 4.5)
    assert.notEqual(results.agent, 'rgb(255, 255, 255)')
    assert.notEqual(results.login, 'rgb(255, 255, 255)')
    const expectedChrome = colorScheme === 'light' ? '#f5fbff' : '#030a11'
    const expectedBackground = colorScheme === 'light' ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)'
    assert.equal(results.browserChrome, expectedChrome)
    assert.equal(results.rootBackground, expectedBackground)
    assert.equal(results.bodyBackground, expectedBackground)
    assert.ok(results.fits)
    if (process.env.CODEX_RC_SCREENSHOT_DIR)
      await page.screenshot({
        path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-login-' + colorScheme + '.png',
      })
    for (const width of [320, 390, 1280]) {
      await page.setViewportSize({ width, height: 720 })
      const password = await page.getByLabel('密码', { exact: true }).boundingBox()
      const label = await page.locator('label[for="login-password"]').boundingBox()
      const recover = page.getByRole('button', { name: '忘记密码', exact: true })
      const forgot = await recover.boundingBox()
      const login = await page.getByRole('button', { name: '登录', exact: true }).boundingBox()
      const register = page.getByRole('link', { name: '注册账号', exact: true })
      const signup = await register.boundingBox()
      assert.ok(password && label && forgot && login && signup)
      assert.equal(await recover.getAttribute('type'), 'button')
      assert.equal(await register.getAttribute('href'), '/?register=1')
      assert.ok(label.x < forgot.x && Math.abs(forgot.x + forgot.width - password.x - password.width) < 2)
      assert.ok(forgot.y <= password.y && forgot.y + forgot.height <= password.y + 1)
      assert.ok(signup.y >= login.y + login.height && signup.width < login.width / 2)
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    }
    await page.getByLabel('用户名', { exact: true }).focus()
    await page.keyboard.press('Tab')
    assert.equal(
      await page.getByLabel('密码', { exact: true }).evaluate((node) => node === document.activeElement),
      true,
    )
    linksEnabled = false
    await page.reload()
    await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
    assert.equal(await page.getByRole('link', { name: '注册账号', exact: true }).count(), 0)
    assert.equal(await page.getByRole('button', { name: '忘记密码', exact: true }).count(), 0)
    await context.close()
  }
  console.log(
    'PASS light/dark login, responsive account links, capabilities, 25 semantic color pairs and reference palette: ' +
      engine,
  )
} finally {
  await browser?.close()
  await server.close()
}
