// Run through tools/regress.sh only. Use the immutable fixture build or the isolated Vue sources.
import { after, test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { join, resolve } from 'node:path'
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'

const lab = resolve(process.env.RC_INVENTORY_LAB)
export const root = join(lab, 'run/frontend')
assert.equal(resolve(process.cwd()), join(lab, 'run'))
assert.match(readFileSync(join(lab, 'base'), 'utf8'), /^462e8e2207b156f41b6f9bef44c13a683e8217d3\n$/)
const load = createRequire(join(root, 'package.json'))
const fromProject = (path) => import(pathToFileURL(join(root, path)).href)
export const { launchFixtureBrowser } = await fromProject('tests/fixture-browser.mjs')
export const { fixtureDeployment } = await fromProject('tests/fixture-deployment.mjs')
export const { withWorkspaceFixture } = await fromProject('tests/workspace/fixture.mjs')
export const { loginWorkspace } = await fromProject('tests/workspace/login.mjs')
const { createFixtureAssetServer } = await fromProject('tests/workspace/fixture-assets.mjs')
export { assert, test, load, fromProject }
export const button = (page, name) => page.getByRole('button', { name, exact: typeof name === 'string' })
export const field = (page, name) => page.getByLabel(name, { exact: typeof name === 'string' })
export const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
export const active = async (locator) => {
  await locator.evaluate((el) => new Promise((done) => requestAnimationFrame(() => done())))
  assert.ok(await focused(locator))
}

let browser, server, vite
after(async () => {
  await browser?.close()
  await server?.close()
  await vite?.close()
})

async function contextFor(t, origin, options) {
  browser ??= await launchFixtureBrowser()
  const context = await browser.newContext({
    viewport: { width: 1280, height: 820 },
    permissions: ['clipboard-read', 'clipboard-write'],
    serviceWorkers: 'block',
    ...options,
  })
  t.after(() => context.close())
  // The test process never follows external feedback/tutorial links.
  await context.route('**/*', (route) =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort(),
  )
  const page = await context.newPage()
  page.setDefaultTimeout(5000)
  return page
}

// Minimal synthetic v2 surface for browser account and boot tests. Override individual
// calls through page.route. No session or credential is ever sent to a live service.
export async function shell(t, state = {}, options = {}) {
  server ??= await createFixtureAssetServer(join(root, 'dist'))
  const { origin } = server
  const page = await contextFor(t, origin, options)
  const calls = []
  const workspace = page.locator('.workspace')
  const login = page.getByRole('heading', { name: '登录工作台' })
  const session = () => ({
    accountTickets: true,
    accountRecovery: true,
    publicRegistration: true,
    rememberDays: 30,
    ...(state.user
      ? {
          authenticated: true,
          deviceId: 'device-' + state.user,
          mustChangePassword: !!state.initial,
          workspace: { id: 'space', label: '样例工作区' },
          user: { id: state.user, username: state.user, platformRole: state.admin ? 'admin' : 'user' },
          canOffboard: true,
        }
      : { authenticated: false, loginVersion: 'initial' }),
    ...state.session,
  })
  await page.context().route('**/api/**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const suffix = url.pathname.slice('/api/v2/'.length)
    const key = req.method() + ' ' + suffix
    calls.push(key)
    const json = (body) => route.fulfill({ json: body })
    if (suffix === 'deployment') return json(state.deployment ?? fixtureDeployment())
    if (suffix === 'auth/session' && url.searchParams.has('capabilities'))
      return json(state.capabilities ?? { authenticated: false, sharedLogin: true })
    if (suffix === 'auth/session') return state.offline ? route.abort() : json(session())
    if (suffix === 'auth/login') {
      state.user = req.postDataJSON().username
      state.remember = req.postDataJSON().remember
      return json({ authenticated: true })
    }
    if (suffix === 'auth/logout') {
      if (state.loseLogout) return route.abort()
      state.user = null
      return json({ authenticated: false })
    }
    if (suffix === 'auth/password') {
      state.initial = false
      return json({ authenticated: true })
    }
    if (suffix === 'auth/recovery-settings') {
      if (req.method() === 'POST') {
        const { method, question } = req.postDataJSON()
        state.method = method
        state.question = question
        return json({ method, code: method === 'question' ? null : 'synthetic-personal-code' })
      }
      return json({ method: state.method ?? null, question: state.question ?? null })
    }
    if (suffix === 'auth/register') return json({ code: 'synthetic-register-code' })
    if (['auth/account-tickets/consume', 'auth/recover'].includes(suffix)) return json({ accepted: true })
    if (suffix === 'appearance') return json({ revision: 0, settings: null })
    if (suffix === 'prompts') return json({ revision: 0, items: [] })
    if (suffix === 'targets' || suffix.startsWith('admin/')) return json({ items: [] })
    return route.fulfill({ status: 404, json: { detail: 'fixture unknown' } })
  })
  await page
    .context()
    .routeWebSocket('**/api/v2/events', (ws) =>
      ws.send(JSON.stringify({ schemaVersion: 2, type: 'targets.changed', targets: {} })),
    )
  return { page, origin, workspace, login, state, calls }
}

// Vite compiles the real SFCs and TypeScript helpers. A virtual entry exposes only a
// test mount point and reactive props so events can be asserted without a live workspace.
async function componentServer() {
  if (!vite) {
    const { createServer } = load('vite')
    const vue = load('@vitejs/plugin-vue').default
    const entry = join(root, '__inventory.js')
    vite = await createServer({
      configFile: false,
      root,
      logLevel: 'error',
      cacheDir: join(lab, 'vite', process.env.RC_INVENTORY_CACHE ?? 'default'),
      plugins: [
        ...(process.env.RC_INVENTORY_OBSERVE === '1'
          ? [(await import('../tools/probe.mjs')).markControls()]
          : []),
        vue(),
        {
          name: 'inventory-fixture',
          resolveId(id) {
            if (id === '/__inventory.js') return entry
          },
          load(id) {
            if (id !== entry) return
            return [
              "import * as Vue from 'vue'",
              "import './src/style.css'",
              "import './src/theme.css'",
              "import './src/workspace-ui.css'",
              'window.Vue = Vue',
              'window.mount = async (path, props={}, slots={}, events=[]) => {',
              '  window.mountedApp?.unmount()',
              "  const mod = await import(/* @vite-ignore */ '/src/'+path)",
              '  window.props=Vue.reactive(props)',
              '  window.calls=[]',
              "  const handlers = Object.fromEntries(events.map(k => ['on'+k[0].toUpperCase()+k.slice(1), (...args)=>window.calls.push([k,...args])]))",
              '  window.mountedApp=Vue.createApp({render:()=>Vue.h(mod.default,{...window.props,...handlers},slots)})',
              "  window.mountedApp.mount('#app')",
              '  await Vue.nextTick()',
              '}',
            ].join('\n')
          },
        },
      ],
      optimizeDeps: {
        include: [
          'vue',
          'highlight.js/lib/core',
          ...['python', 'javascript', 'typescript', 'bash', 'json', 'xml', 'css', 'sql'].map(
            (name) => 'highlight.js/lib/languages/' + name,
          ),
          'markdown-it',
          'katex',
          'dompurify',
        ],
        noDiscovery: true,
      },
      server: {
        host: '127.0.0.1',
        port: 0,
        hmr: false,
        watch: null,
        fs: { allow: [root, join(lab, 'vite')] },
      },
    })
    await vite.listen()
  }
  return 'http://127.0.0.1:' + vite.httpServer.address().port
}

export async function component(t, options = {}) {
  const origin = await componentServer()
  const page = await contextFor(t, origin, options)
  await page.route(origin + '/__screen', (route) =>
    route.fulfill({
      contentType: 'text/html',
      body: '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__inventory.js"></script></body></html>',
    }),
  )
  await page.route('**/api/**', (route) =>
    route.fulfill({ status: 404, json: { detail: 'fixture unknown' } }),
  )
  await page.goto(origin + '/__screen')
  await page.waitForFunction(() => !!window.mount)
  return page
}
export const mount = (page, path, props = {}, events = []) =>
  page.evaluate(([path, props, events]) => window.mount(path, props, {}, events), [path, props, events])
export const emitted = (page) => page.evaluate(() => window.calls)
export const patch = (page, props) => page.evaluate((values) => Object.assign(window.props, values), props)
