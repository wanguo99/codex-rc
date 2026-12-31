// A loopback-only SFC fixture. It has no backend and rejects all API and third-party requests.
import { once } from 'node:events'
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
  let browser
  t.after(async () => {
    // Stop pending browser imports before tearing down their HTTP origin.
    try {
      await browser?.close()
    } finally {
      await server.close()
    }
  })
  // Give the document and all its modules the same real loopback origin.
  server.middlewares.use((request, response, next) => {
    if (request.url !== '/') return next()
    response.setHeader('Content-Type', 'text/html')
    response.end(
      '<!doctype html><meta charset="utf-8"><main id="app"></main><script type="module" src="/__component.js"></script>',
    )
  })
  // Vite 7 falls back to 5173 for server.listen(0). Its HTTP listener still
  // runs Vite initialization and lets the OS allocate an ephemeral port.
  const listening = once(server.httpServer, 'listening')
  server.httpServer.listen(0, '127.0.0.1')
  await listening
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await launchFixtureBrowser()
  const page = await browser.newPage({ viewport, hasTouch })
  const problems = []
  page.on('pageerror', (error) => problems.push(error.message))
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin !== origin || url.pathname.startsWith('/api/')) return route.abort()
    return route.continue()
  })
  await page.goto(origin)
  await page.waitForFunction(() => !!window.Vue, undefined, { timeout: 5000 })
  t.after(() => {
    if (problems.length) throw new Error('Page exceptions: ' + problems.join(', '))
  })
  return page
}
