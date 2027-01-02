// Exercise the packaged worker in new public-only profiles. Browser faults
// affect public fixture reads only. No OS install, credentials or push delivery.
import assert from 'node:assert/strict'

function observeRegistration() {
  const seen = (window.seenRegistration = { calls: 0 })
  const register = ServiceWorkerContainer.prototype.register
  ServiceWorkerContainer.prototype.register = function (script, ...rest) {
    seen.calls++
    seen.path = new URL(script, location.href).pathname
    const result = register.call(this, script, ...rest)
    result
      .then((reg) => {
        const slot = reg.installing ?? reg.waiting ?? reg.active
        const record = () => {
          seen.phase = slot?.state ?? 'absent'
        }
        record()
        slot?.addEventListener('statechange', record)
      })
      .catch(() => {
        seen.phase = 'rejected'
      })
    return result
  }
  const send = window.fetch
  window.fetch = function (path, options) {
    if (new URL(path, location.href).pathname === '/api/v2/deployment') seen.early = seen.calls === 1
    return send.call(window, path, options)
  }
}
const publicAPI = new Set([
  '/api/v2/deployment',
  '/api/v2/auth/session',
  '/api/v2/auth/session?capabilities=browser-login',
])
// Route.fetch uses its own TLS client. A separate public-only page keeps
// these original reads inside Chromium's ephemeral, pinned browser process.
async function publicSource(browser, origin) {
  const page = await browser.newPage({ serviceWorkers: 'block' })
  await page.route('**/*', (route) => {
    const request = route.request(),
      url = new URL(request.url())
    if (
      url.origin !== origin ||
      request.method() !== 'GET' ||
      (!['/', '/login'].includes(url.pathname) && !/^\/(icons|assets)\//.test(url.pathname))
    )
      return route.abort()
    return route.continue()
  })
  await page.goto(origin + '/icons/icon.svg')
  return page
}
async function create({ browser, engine, origin, viewport, source }, install = '') {
  const context = await browser.newContext({
    ignoreHTTPSErrors: engine !== 'chromium',
    viewport,
    serviceWorkers: 'allow',
  })
  context.setDefaultTimeout(12000)
  const status = { blocked: 0, changed: 0, errors: 0 }
  let worker
  context.on('serviceworker', (w) => {
    worker = w
  })
  await context.route('**/*', async (route) => {
    const req = route.request(),
      url = new URL(req.url())
    if (
      req.method() !== 'GET' ||
      url.origin !== origin ||
      (url.pathname.startsWith('/api/') && !publicAPI.has(url.pathname + url.search))
    ) {
      status.blocked++
      return route.abort()
    }
    if (!req.serviceWorker()) return route.continue()
    const shell = ['/', '/login'].includes(url.pathname)
    const fault = install && shell ? install : url.searchParams.get('fault')
    if (!fault) return route.continue()
    try {
      if (fault === 'offline') {
        status.changed++
        return await route.abort()
      }
      // Start with the actual response for the selected file. Only return
      // controlled failures to the worker in this browser.
      const { ok, body, type } = await source.evaluate(async (path) => {
        const response = await fetch(path, { cache: 'no-store', credentials: 'omit', redirect: 'error' })
        return {
          ok: response.ok,
          body: path.endsWith('.png') ? '' : await response.text(),
          type: response.headers.get('content-type'),
        }
      }, url.pathname)
      assert.ok(ok)
      let options = { body, contentType: type, status: 200 }
      if (fault === 'http') options.status = 503
      else if (fault === 'denied')
        options = { status: 403, contentType: 'text/plain', body: 'fixture access refused' }
      else if (fault === 'marker') options.body = body.replaceAll('data-codex-startup', 'removed')
      else if (fault === 'root') options.body = body.replaceAll('id="app"', 'id="removed"')
      else if (fault === 'type') options.contentType = 'text/plain'
      else if (fault === 'html') options = { contentType: 'text/html', body: '<p>fixture</p>', status: 200 }
      else if (fault === 'missing') options = { body, headers: { 'content-type': '' }, status: 200 }
      else throw new Error('unknown browser fault')
      status.changed++
      await route.fulfill(options)
    } catch {
      status.errors++
      await route.abort().catch(() => {})
    }
  })
  const page = await context.newPage()
  await page.addInitScript(observeRegistration)
  await page.goto(origin + '/login?worker=public')
  await page.locator('#login-name').waitFor()
  await page.waitForFunction(() =>
    ['activated', 'redundant', 'rejected', 'absent'].includes(window.seenRegistration.phase),
  )
  const registration = await page.evaluate(() => window.seenRegistration)
  const close = async () => {
    await context.close()
    assert.equal(status.blocked + status.errors, 0)
  }
  return { page, worker, registration, status, close }
}
async function cached(page, path, kind = 'present') {
  return page.evaluate(
    async ({ path, kind }) => {
      const names = (await caches.keys()).filter((k) => k.startsWith('codex-rc-static-'))
      if (names.length !== 1) return false
      const cache = await caches.open(names[0])
      if (kind === 'remove') return cache.delete(path)
      if (kind === 'invalid') {
        await cache.put(path, new Response('<p>fixture</p>', { headers: { 'content-type': 'text/html' } }))
        return true
      }
      const reply = await cache.match(path)
      if (kind === 'absent') return !reply
      if (kind === 'shell') return reply?.ok && (await reply.text()).includes('data-codex-startup')
      return (
        reply?.ok &&
        reply.headers.get('content-type')?.startsWith('image/svg+xml') &&
        (await reply.text()).includes('<svg')
      )
    },
    { path, kind },
  )
}
async function waitCache(page, path) {
  await page.waitForFunction(async (key) => {
    const res = await caches.match(key)
    return res?.ok && res.headers.get('content-type')?.startsWith('image/svg+xml')
  }, path)
}
async function read(page, path) {
  return page.evaluate(async (key) => {
    const reply = await fetch(key, { credentials: 'omit', cache: 'no-store' })
    return {
      status: reply.status,
      valid:
        reply.headers.get('content-type')?.startsWith('image/svg+xml') &&
        (await reply.clone().text()).includes('<svg'),
      noStore: reply.headers.get('cache-control') === 'no-store',
    }
  }, path)
}
async function assets({ page, registration }, check) {
  await page.waitForFunction(() => !!navigator.serviceWorker.controller)
  check(
    'W01-015',
    registration.calls === 1 &&
      registration.path === '/sw.js' &&
      registration.early &&
      registration.phase === 'activated' &&
      (await page.evaluate(() => isSecureContext)),
    '新隔离配置中产品自身在部署请求前注册根工作线程，正式脚本已激活，匿名登录仍可用。未执行系统安装',
  )
  const first = '/icons/icon.svg?worker=first'
  const next = '/icons/icon.svg?worker=next'
  assert.ok(await cached(page, first, 'absent'))
  const loaded = await read(page, first)
  await waitCache(page, first)
  check(
    'W24-383',
    loaded.status === 200 && loaded.valid && (await cached(page, first)),
    '首次请求查询串唯一的真实矢量图标，成功返回且写入浏览器工作线程缓存',
  )
  const second = await read(page, next)
  await waitCache(page, next)
  check(
    'W24-384',
    second.valid &&
      (await cached(page, first, 'remove')) &&
      (await cached(page, first, 'absent')) &&
      (await cached(page, next)),
    '同一图标按查询串分开缓存，只移除第一份，第二份仍可独立命中',
  )
  assert.ok(await cached(page, first, 'invalid'))
  const repaired = await read(page, first)
  await waitCache(page, first)
  check(
    'W24-385',
    repaired.valid && (await cached(page, first)),
    '仅在临时配置注入 HTML 类型的错误静态副本，重新请求丢弃副本并以真实图标修复',
  )
  const missing = '/assets/fixture-missing.js?worker=status'
  const reply = await read(page, missing)
  check(
    'W24-390',
    reply.status === 404 && (await cached(page, missing, 'absent')),
    '真实服务不存在的静态资源保留 404，不写入静态缓存',
  )
}
async function installation(env, fault, id, note) {
  const { page, registration, status, close } = await create(env, fault)
  env.check(
    id,
    registration.phase === 'redundant' &&
      status.changed === 1 &&
      (await page.evaluate(async () => {
        const regs = await navigator.serviceWorker.getRegistrations()
        return !regs.some((r) => r.active) && !(await caches.match('/'))
      })),
    '仅在 Chromium 工作线程预存公共入口时' + note + '，安装冗余失效，无活动实例或错误入口副本，登录页可用',
  )
  await close()
}
async function malformed({ page, status }, check) {
  const [script, style] = await page.evaluate(() => [
    document.querySelector('script[type=module][src]').getAttribute('src'),
    [...document.querySelectorAll('link[rel=stylesheet]')]
      .map((el) => new URL(el.href).pathname)
      .find((s) => s.endsWith('.css')),
  ])
  assert.ok(script?.startsWith('/assets/') && style?.startsWith('/assets/'))
  for (const [id, path, note] of [
    ['W24-386', script + '?fault=type', '脚本改为非脚本类型'],
    ['W24-387', style + '?fault=type', '样式改为非 CSS 类型'],
    ['W24-388', '/icons/icon-192.png?fault=html', '图片响应改成 HTML'],
    ['W24-389', '/icons/icon.svg?fault=missing', '静态响应类型为空'],
  ]) {
    const n = status.changed
    const result = await read(page, path)
    check(
      id,
      status.changed === n + 1 &&
        result.status === 502 &&
        result.noStore &&
        (await cached(page, path, 'absent')),
      '浏览器受控故障，' + note + '，工作线程返回 502 与 no-store，不缓存错误响应',
    )
  }
}
// Only this fresh worker realm receives a failed write. Restore the prototype
// before the next fault so that the normal browser cache still verifies output.
async function denyPut(worker, path, run) {
  await worker.evaluate((expected) => {
    self.cacheFailures = 0
    self.normalPut = Cache.prototype.put
    Cache.prototype.put = function (input, body) {
      const url = new URL(input.url ?? input, self.location.origin)
      if (url.pathname + url.search === expected) {
        self.cacheFailures++
        return Promise.reject(new Error('Controlled cache write failure'))
      }
      return self.normalPut.call(this, input, body)
    }
  }, path)
  try {
    await run()
  } finally {
    const count = await worker.evaluate(() => {
      Cache.prototype.put = self.normalPut
      delete self.normalPut
      return self.cacheFailures
    })
    assert.equal(count, 1)
  }
}
async function navigation({ page, worker, status }, origin, check) {
  const icon = '/icons/icon.svg?worker=no-store'
  await denyPut(worker, icon, async () => {
    const delivered = await read(page, icon)
    check(
      'W24-391',
      delivered.status === 200 && delivered.valid && (await cached(page, icon, 'absent')),
      '受控拒绝本次图标的缓存写入，仍收到真实静态资源，缓存未新增键',
    )
  })
  const navigate = async (path) => {
    const result = await page.goto(origin + path, { waitUntil: 'commit' })
    assert.ok(result.fromServiceWorker())
    const body = await result.text()
    return {
      status: result.status(),
      body,
      valid: body.includes('data-codex-startup') && body.includes('id="app"'),
    }
  }
  assert.ok(await cached(page, '/', 'remove'))
  await denyPut(worker, '/', async () => {
    const loaded = await navigate('/?worker=replace')
    check(
      'W24-372',
      loaded.status === 200 && loaded.valid && (await cached(page, '/', 'absent')),
      '仅工作线程的入口缓存更新受控失败，当次仍展示真实有效页面',
    )
  })
  await navigate('/?worker=normal')
  await page.waitForFunction(async () => !!(await caches.match('/')))
  assert.ok(await cached(page, '/', 'shell'))
  for (const [id, path, code, valid, note] of [
    ['W24-373', '/?fault=denied', 403, false, '模拟 403 时原样返回，不借用缓存入口'],
    ['W24-374', '/?fault=http', 200, true, '模拟 503 时返回同范围已缓存入口'],
    ['W24-375', '/?fault=marker', 200, true, '模拟缺失启动标记的错误页时返回已校验副本'],
    ['W24-376', '/login?fault=offline', 200, true, '中断登录页上游读取，返回同范围有效公开页面'],
  ]) {
    const before = status.changed
    const result = await navigate(path)
    check(
      id,
      status.changed === before + 1 &&
        result.status === code &&
        result.valid === valid &&
        (await cached(page, '/', 'shell')),
      'Chromium 受控入口读取，' + note,
    )
  }
  assert.ok(await cached(page, '/', 'remove'))
  const failed = await navigate('/?fault=http')
  check(
    'W24-377',
    failed.status === 503 && failed.body === '工作台入口暂时不可用，请刷新重试。',
    '清空本次入口副本再模拟 503，真实工作线程返回中文重试提示',
  )
  const offline = await navigate('/login?fault=offline')
  check(
    'W24-378',
    offline.status === 503 && offline.body === 'Codex RC is offline',
    '入口无副本且登录页上游读取中断，真实工作线程返回离线提示',
  )
}
export async function verifyCache(env) {
  const { check, engine, origin, report } = env
  report.limits.push(
    '工作线程正常注册与图标缓存实测。预存异常、媒体类型、写入失败和导航回退仅 Chromium 的隔离浏览器受控，未做系统安装。',
  )
  if (engine === 'chromium') env.source = await publicSource(env.browser, origin)
  const active = await create(env)
  await assets(active, check)
  if (engine === 'chromium') {
    await malformed(active, check)
    await navigation(active, origin, check)
    await noticeDelivery(active, origin, check)
  }
  await active.close()
  if (engine === 'chromium') {
    for (const [fault, id, note] of [
      ['http', 'W24-353', '模拟 503'],
      ['marker', 'W24-354', '移除启动标记'],
      ['root', 'W24-355', '移除应用容器标识'],
      ['type', 'W24-356', '改为非 HTML 类型'],
    ])
      await installation(env, fault, id, note)
  }
  await env.source?.close()
}

// Real installed script and matchAll. Intercept the OS-gated focus and new
// window calls, and throw only on the synthetic undeliverable notice branch.
async function noticeDelivery({ worker, page }, origin, check) {
  const click = (kind) =>
    worker.evaluate(async (kind) => {
      const ticket = kind === 'test' ? '' : 'q'.repeat(32)
      const state = { closed: false, focus: 0, send: 0, open: 0, destination: false }
      const focus = WindowClient.prototype.focus
      const post = Client.prototype.postMessage
      const open = Clients.prototype.openWindow
      try {
        WindowClient.prototype.focus = async function () {
          state.focus++
          return this
        }
        Client.prototype.postMessage = function (message) {
          if (message.type === 'rc-open-notice' && message.ticket === ticket) state.send++
          throw new Error('controlled delivery failure')
        }
        Clients.prototype.openWindow = async (url) => {
          state.open++
          const expected = new URL('/', self.registration.scope)
          if (ticket) expected.hash = 'notice=' + ticket
          state.destination = url === expected.href
          return null
        }
        const event = new Event('notificationclick')
        event.notification = {
          data: { ticket },
          close() {
            state.closed = true
          },
        }
        let completion
        event.waitUntil = (task) => {
          completion = task
        }
        self.dispatchEvent(event)
        await completion
        return state
      } finally {
        WindowClient.prototype.focus = focus
        Client.prototype.postMessage = post
        Clients.prototype.openWindow = open
      }
    }, kind)
  await page.goto(origin + '/login?worker=notice')
  await page.locator('#login-name').waitFor()
  const failed = await click('blocked')
  check(
    'W24-779',
    failed.closed && failed.focus === 1 && failed.send === 1 && failed.open === 1 && failed.destination,
    '真实工作线程收到合成点击，拦截焦点并模拟现有窗口消息交付失败，只请求一次根路径加有效片段，未打开真实窗口',
  )
  await page.goto(origin + '/manifest.webmanifest')
  for (const [kind, id] of [
    ['ticket', 'W24-434'],
    ['test', 'W24-435'],
  ]) {
    const task = await click(kind)
    check(
      id,
      task.closed && !task.focus && !task.send && task.open === 1 && task.destination,
      '实际窗口列表没有可用入口，合成点击仅请求根路径' +
        (kind === 'test' ? '且无参数' : '及有效通知片段') +
        '，已拦截新窗口，无实际通知',
    )
  }
}
