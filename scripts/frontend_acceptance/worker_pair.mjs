// Access only public fixture resources. Chromium exposes a service-worker target
// to Playwright. No real browser notification, focus transfer or new window is needed.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'
const { port, mode } = await json(process.stdin)
assert.ok(Number.isInteger(port) && port > 0 && port < 65536 && ['python', 'rust'].includes(mode))
const origin = 'https://127.0.0.1:' + port
const report = {
  engine,
  checks: [],
  limits: [
    '临时公开页面，无账号、通知或推送服务。通知点击、窗口聚焦和新建为合成事件，仅 Chromium 可直接观察工作线程。',
  ],
}
const viewport = { width: 1360, height: 840 }
const old = '/central/'
let browser,
  stage = 'start'
function check(id, ok, scope) {
  stage = id
  const source = new Error().stack.split('\n')[2].match(/(worker_(?:cache|pair)\.mjs:\d+):/)[1]
  assert.ok(ok)
  report.checks.push({
    id,
    scope,
    viewport,
    input: 'mouse',
    check: 'scripts/frontend_acceptance/' + source,
  })
}
async function run(base, fail = false) {
  stage = 'context'
  const context = await browser.newContext({
    ignoreHTTPSErrors: engine !== 'chromium',
    viewport,
    serviceWorkers: 'allow',
  })
  context.setDefaultTimeout(10000)
  let bad = 0,
    loss = 0,
    worker
  const network = []
  const safeReads = new Set([
    '/api/v2/auth/session',
    '/api/v2/deployment',
    '/api/v2/auth/session?capabilities=browser-login',
  ])
  context.on('serviceworker', (value) => {
    worker = value
  })
  await context.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (
      url.origin !== origin ||
      request.method() !== 'GET' ||
      (url.pathname.startsWith('/api/') && !safeReads.has(url.pathname + url.search))
    ) {
      bad++
      return route.abort()
    }
    if (
      url.pathname.startsWith('/assets/') &&
      url.pathname.endsWith('.js') &&
      !url.pathname.includes('fixture-missing')
    )
      return route.abort()
    if (fail && url.pathname === '/icons/icon-512.png') {
      loss++
      return route.abort()
    }
    network.push({ path: url.pathname + url.search, worker: !!request.serviceWorker() })
    return route.continue()
  })
  const page = await context.newPage()
  // Keep these public documents at their original bookmarks. Block only their
  // entry assets; allow all real shell, worker, icon and manifest responses.
  await page.goto(origin + '/login?worker=fixture')
  const path = base + 'sw.js'
  const get = (s) =>
    page.evaluate(async (s) => {
      const response = await fetch(s, { redirect: 'error' })
      return { status: response.status, body: await response.text() }
    }, s)
  const file = await get(path)
  if (base === old && mode === 'rust') {
    const responses = await Promise.all(['', 'login'].map((s) => get(base + s)))
    check(
      'central.blocked',
      file.status === 404 && responses.every((r) => r.status === 404),
      'Rust 旧工作线程、旧目录和旧登录入口均 404，历史安装路径阻塞',
    )
    await context.close()
    return
  }
  assert.equal(file.status, 200)
  assert.deepEqual(file.body, (await get('/sw.js')).body)
  stage = 'install'
  const phase = await page.evaluate(
    async ({ path, base }) => {
      const reg = await navigator.serviceWorker.register(path, { scope: base })
      const slot = reg.installing || reg.waiting || reg.active
      const done = () => ['activated', 'redundant'].includes(slot.state)
      if (!done())
        await new Promise((resolve, reject) => {
          const timeout = setTimeout(() => reject(new Error('worker install did not finish')), 10000)
          slot.addEventListener('statechange', () => {
            if (done()) {
              clearTimeout(timeout)
              resolve()
            }
          })
        })
      return { state: slot.state, scope: new URL(reg.scope).pathname }
    },
    { path, base },
  )
  if (fail) {
    check(
      'W24-357',
      loss === 1 &&
        phase.state === 'redundant' &&
        (await page.evaluate(
          async () => !(await navigator.serviceWorker.getRegistrations()).some((r) => r.active),
        )),
      '浏览器中断预存图标，真实工作线程未激活，注册未留下活动实例',
    )
    assert.equal(bad, 0)
    await context.close()
    return
  }
  assert.equal(phase.state, 'activated')
  assert.equal(phase.scope, base)
  const snapshot = () =>
    page.evaluate(async (base) => {
      const names = (await caches.keys()).filter((name) => name.startsWith('codex-rc-static-'))
      if (names.length !== 1) return null
      const cache = await caches.open(names[0]),
        response = await cache.match(base)
      const text = await response?.text()
      return {
        paths: (await cache.keys()).map((r) => new URL(r.url).pathname + new URL(r.url).search).sort(),
        html:
          response?.ok &&
          response.headers.get('content-type')?.includes('text/html') &&
          text?.includes('data-codex-startup') &&
          text?.includes('id="app"'),
      }
    }, base)
  const state = await snapshot()
  check(
    base === old ? 'W24-351' : 'W24-350',
    state?.html &&
      state.paths.includes(base) &&
      state.paths.length === 4 &&
      (!worker || network.some((r) => r.worker && r.path === base)),
    '真实工作线程按 ' + base + ' 范围预存通过启动标记和应用容器校验的 HTML，不另存登录页',
  )
  check(
    'W24-352.' + (base === old ? 'old' : 'root'),
    ['/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'].every((p) =>
      state.paths.includes(p),
    ),
    '安装缓存包含公开清单和两张图标',
  )
  for (const login of [false, true]) {
    stage = 'navigate'
    const route = base + (login ? 'login' : '') + '?keep=worker'
    await page.evaluate(async (base) => {
      const container = await caches.open(
        (await caches.keys()).find((name) => name.startsWith('codex-rc-static-')),
      )
      // A stale but valid shell must not be returned instead of a live navigation.
      await container.put(
        base,
        new Response('<div id="app" data-codex-startup>superseded fixture</div>', {
          headers: { 'content-type': 'text/html' },
        }),
      )
    }, base)
    const before = network.length
    const response = await page.goto(origin + route)
    const documentBody = await response.text()
    assert.ok(
      response.ok() &&
        documentBody.includes('data-codex-startup') &&
        !documentBody.includes('superseded fixture'),
    )
    await page.waitForFunction(() => !!navigator.serviceWorker.controller)
    await page.waitForFunction(async (base) => {
      const copy = await caches.match(base)
      return copy && !(await copy.text()).includes('superseded fixture')
    }, base)
    const next = await snapshot()
    const hit = network.slice(before).some((r) => r.path === route && (!worker || r.worker))
    check(
      base === old ? (login ? 'W24-371' : 'W24-370') : login ? 'W24-369' : 'W24-368',
      next.html &&
        !next.paths.some(
          (path) =>
            path.startsWith('/api/') || path.startsWith(base + '?') || path.startsWith(base + 'login'),
        ) &&
        next.paths.includes(base) &&
        !next.paths.includes(route) &&
        (!worker || (hit && response.fromServiceWorker())),
      '访问 ' + base + (login ? 'login' : '') + ' 并保留查询串，导航实际联网，公开缓存仍只有同一入口键',
    )
    if (base === old && worker) {
      await page.evaluate(() => {
        window.openedNotices = 0
        navigator.serviceWorker.addEventListener('message', (e) => {
          if (e.data?.type === 'rc-open-notice' && e.data.ticket === 'a'.repeat(32)) window.openedNotices++
        })
      })
      const observed = await click(worker)
      await page.waitForFunction(() => window.openedNotices === 1)
      check(
        login ? 'W24-428' : 'W24-427',
        observed.closed && observed.focused === route && observed.opened === null,
        '合成通知点击使用实际同源窗口集合，拦截焦点请求，原 ' +
          base +
          (login ? 'login' : '') +
          ' 页面收到真实消息，无新窗口',
      )
    }
  }
  stage = 'offline'
  await context.setOffline(true)
  try {
    const missing = await page.evaluate(async () => {
      try {
        await fetch('/assets/fixture-missing.js')
        return false
      } catch {
        return true
      }
    })
    check(
      'W24-392.' + (base === old ? 'old' : 'root'),
      missing && !(await snapshot()).paths.includes('/assets/fixture-missing.js'),
      '浏览器离线读取无缓存静态资源时请求失败，没有回退 HTML',
    )
  } finally {
    await context.setOffline(false)
  }
  if (base === old && worker) {
    await page.goto(origin + '/manifest.webmanifest')
    const observed = await click(worker)
    check(
      'W24-436',
      observed.closed && !observed.focused && observed.opened === origin + '/#notice=' + 'a'.repeat(32),
      '旧工作线程的实际窗口列表中无匹配书签，合成点击只请求根入口及当前合成票据，拦截新窗口',
    )
  }
  check(
    'FE2.worker.scope.' + (base === old ? 'old' : 'root'),
    !bad && network.every((r) => !r.path.startsWith('/api/') || safeReads.has(r.path)),
    '仅隔离来源的公开 GET 与匿名启动探测，没有账户登录或业务请求',
  )
  await context.close()
}

// A synthetic click lacks the browser's native user activation. Keep the real
// matchAll and postMessage; capture only the activation-gated platform calls.
async function click(worker) {
  return worker.evaluate(async () => {
    const state = { closed: false, focused: null, opened: null }
    const focus = WindowClient.prototype.focus,
      open = Clients.prototype.openWindow
    try {
      WindowClient.prototype.focus = async function () {
        const u = new URL(this.url)
        state.focused = u.pathname + u.search
        return this
      }
      Clients.prototype.openWindow = async function (url) {
        state.opened = url
        return null
      }
      const event = new Event('notificationclick')
      let finished
      event.notification = {
        data: { ticket: 'a'.repeat(32) },
        close() {
          state.closed = true
        },
      }
      event.waitUntil = (task) => {
        finished = task
      }
      self.dispatchEvent(event)
      await finished
      return state
    } finally {
      WindowClient.prototype.focus = focus
      Clients.prototype.openWindow = open
    }
  })
}
try {
  if (engine === 'chromium') {
    const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('playwright')
    const pin = process.env.FE_WORKER_FIXTURE_PIN
    assert.match(pin, /^[A-Za-z0-9+/]{43}=$/)
    const executablePath =
      process.env.PLAYWRIGHT_BROWSER_EXECUTABLE || process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    const env = { ...process.env }
    for (const key of ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'])
      delete env[key]
    env.NO_PROXY = env.no_proxy = '127.0.0.1,localhost,::1'
    browser = await chromium.launch({
      headless: true,
      env,
      executablePath,
      args: ['--ignore-certificate-errors-spki-list=' + pin],
    })
  } else browser = await launchFixtureBrowser()
  report.browserVersion = browser.version()
  await run('/')
  await run(old)
  if (engine === 'chromium') await run('/', true)
  const { verifyCache } = await import('./worker_cache.mjs')
  await verifyCache({ browser, engine, origin, viewport, check, report })
} catch (error) {
  report.failed = stage
  report.line = Number(error.stack?.match(/worker_(?:cache|pair)\.mjs:(\d+):/)?.[1] || 0)
  report.kind =
    error instanceof assert.AssertionError
      ? 'assertion'
      : error.name === 'TimeoutError'
        ? 'timeout'
        : 'exception'
  process.exitCode = 1
} finally {
  await browser?.close()
  console.log(JSON.stringify(report))
}
