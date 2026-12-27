// A loopback-only SFC fixture. It has no backend and rejects all API and third-party requests.
import { createServer as createHttpServer } from 'node:http'
import { once } from 'node:events'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { launchFixtureBrowser } from '../fixture-browser.mjs'

export async function component(t, viewport = { width: 1280, height: 800 }) {
  const server = await createServer({
    root: fileURLToPath(new URL('../../', import.meta.url)),
    configFile: false,
    plugins: [
      vue(),
      {
        name: 'conversation-component',
        resolveId(id) {
          if (id === '/__component.js') return id
        },
        load(id) {
          if (id === '/__component.js') return "import * as Vue from 'vue'; window.Vue = Vue"
        },
      },
    ],
    server: { middlewareMode: true, watch: null, ws: false, hmr: false },
    optimizeDeps: { include: ['vue'] },
    logLevel: 'error',
    appType: 'custom',
  })
  const http = createHttpServer((req, res) => server.middlewares(req, res))
  t.after(async () => {
    http.close()
    http.closeAllConnections()
    await server.close()
  })
  http.listen(0, '127.0.0.1')
  await once(http, 'listening')
  const origin = 'http://127.0.0.1:' + http.address().port
  const browser = await launchFixtureBrowser()
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport })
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
