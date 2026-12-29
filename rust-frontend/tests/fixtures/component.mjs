// A loopback-only SFC fixture. It has no backend and rejects all API and third-party requests.
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { launchFixtureBrowser } from '../fixture-browser.mjs'

export async function component(t, viewport = { width: 1280, height: 800 }, { hasTouch = false } = {}) {
  const server = await createServer({
    root: fileURLToPath(new URL('../../', import.meta.url)),
    configFile: false,
    // Other Node test workers can run with different dependency settings.
    // Never let a concurrent server invalidate this page's optimized imports.
    cacheDir: '.vite/component-' + process.pid,
    plugins: [
      vue(),
      {
        name: 'isolated-component',
        resolveId(id) {
          if (id === '/__component.js') return id
        },
        load(id) {
          if (id === '/__component.js') return "import * as Vue from 'vue'; window.Vue = Vue"
        },
      },
    ],
    server: { host: '127.0.0.1', port: 0, watch: null, hmr: false },
    optimizeDeps: {
      include: [
        'vue',
        'markdown-it',
        'dompurify',
        'katex',
        'highlight.js/lib/core',
        ...['python', 'javascript', 'typescript', 'bash', 'json', 'xml', 'css', 'sql'].map(
          (name) => 'highlight.js/lib/languages/' + name,
        ),
      ],
      noDiscovery: true,
    },
    logLevel: 'error',
    appType: 'custom',
  })
  t.after(() => server.close())
  await server.listen()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  const browser = await launchFixtureBrowser()
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport, hasTouch })
  const problems = []
  page.on('pageerror', (error) => problems.push(error.message))
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin !== origin || url.pathname.startsWith('/api/')) return route.abort()
    if (url.pathname === '/')
      return route.fulfill({
        contentType: 'text/html',
        body: '<!doctype html><meta charset="utf-8"><main id="app"></main><script type="module" src="/__component.js"></script>',
      })
    return route.continue()
  })
  await page.goto(origin)
  await page.waitForFunction(() => !!window.Vue, undefined, { timeout: 5000 })
  t.after(() => {
    if (problems.length) throw new Error('Page exceptions: ' + problems.join(', '))
  })
  return page
}
