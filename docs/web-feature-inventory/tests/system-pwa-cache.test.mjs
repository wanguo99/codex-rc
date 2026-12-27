import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { runInNewContext } from 'node:vm'
import { assert, root, shell, test } from './harness.mjs'
import { workbench } from './workbench.mjs'

const code = readFileSync(join(root, 'public/sw.js'), 'utf8')
const cacheName = 'codex-rc-static-shell-v4'
const base = 'https://fixture.invalid'
const response = (text, type = 'text/html', status = 200) =>
  new Response(text, { status, headers: { 'Content-Type': type } })
const html = () => response('<main id="app"><p data-codex-startup>public</p></main>')

// The pinned script runs unchanged with a synthetic cache and fetch transport.
function harness(path = '/') {
  const events = {},
    calls = [],
    stored = new Map()
  const key = (request) =>
    typeof request === 'string' ? request : new URL(request.url).pathname + new URL(request.url).search
  const stub = { reply: html }
  const self = {
    location: { origin: base },
    registration: { scope: base + path },
    addEventListener: (type, listener) => {
      events[type] = listener
    },
    clients: { claim: async () => calls.push('claim') },
    skipWaiting: async () => calls.push('skip'),
  }
  const cache = {
    put: async (request, res) => {
      calls.push(['put', key(request)])
      if (stub.rejectPut) throw new Error('quota')
      stored.set(key(request), res)
    },
    match: async (request) => stored.get(key(request))?.clone(),
    delete: async (request) => {
      calls.push(['delete', key(request)])
      return stored.delete(key(request))
    },
    addAll: async (urls) => {
      if (stub.rejectAdd) throw new Error('asset')
      calls.push(['add', ...urls])
    },
  }
  const caches = {
    open: async (name) => {
      assert.equal(name, cacheName)
      return cache
    },
    keys: async () => [cacheName, 'codex-rc-static-before', 'other', 'codex-rc-static-other'],
    delete: async (name) => calls.push(['retire', name]),
  }
  const fetch = async (request, init) => {
    calls.push(['fetch', key(request), init?.cache])
    return stub.reply(request)
  }
  runInNewContext(code, { URL, Response, self, caches, fetch })
  async function run(type, data = {}) {
    const pending = []
    let response
    events[type]({
      ...data,
      waitUntil: (promise) => pending.push(promise),
      respondWith: (promise) => {
        response = promise
      },
    })
    const result = await response
    await Promise.all(pending)
    return result
  }
  const get = (path, mode = 'navigate', method = 'GET') =>
    run('fetch', { request: { url: new URL(path, base).href, mode, method } })
  return { stub, calls, stored, run, get }
}

test('合成安装阶段只在入口有效并预存公共图标和清单后跳过等待', async () => {
  for (const path of ['/', '/central/']) {
    const { run, calls, stored } = harness(path)
    await run('install')
    // CHECK pwa-install
    assert.deepEqual(calls, [
      ['fetch', path, 'no-store'],
      ['put', path],
      ['add', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'],
      'skip',
    ])
    assert.deepEqual([...stored.keys()], [path])
  }
  for (const invalid of [
    () => response('no shell'),
    () => response('<div data-codex-startup>'),
    () => response('<main id="app">'),
    () => response('wrong', 'text/plain'),
    () => response('maintenance', 'text/html', 503),
  ]) {
    const { run, stub, calls, stored } = harness()
    stub.reply = invalid
    // CHECK pwa-install-reject
    await assert.rejects(run('install'), /Public application shell unavailable/)
    assert.equal(stored.size, 0)
    assert(!calls.includes('skip'))
  }
  const { run, stub, calls } = harness()
  stub.rejectAdd = true
  // CHECK pwa-install-assets-fail
  await assert.rejects(run('install'), /asset/)
  assert(!calls.includes('skip'))
})

test('激活只移除同项目前缀的旧版本，再接管窗口', async () => {
  const { run, calls } = harness()
  await run('activate')
  // CHECK pwa-activate
  assert.deepEqual(calls, [
    ['retire', 'codex-rc-static-before'],
    ['retire', 'codex-rc-static-other'],
    'claim',
  ])
})

test('跨域、非 GET、API、非入口导航、引导脚本和清单请求不经工作线程响应', async () => {
  const { get, calls } = harness()
  for (const [path, mode, method] of [
    ['https://other.invalid/assets/module.js', 'cors', 'GET'],
    ['/assets/file.js', 'cors', 'POST'],
    ['/api/v2/notifications', 'cors', 'GET'],
    ['/api/v2/auth/session', 'navigate', 'GET'],
    ['/other', 'navigate', 'GET'],
    ['/login', 'cors', 'GET'],
    ['/central/', 'navigate', 'GET'],
    ['/manifest.webmanifest', 'cors', 'GET'],
    ['/sw.js', 'cors', 'GET'],
    ['/assets/boot.js?rev=1', 'cors', 'GET'],
  ]) {
    // CHECK pwa-bypass
    assert.equal(await get(path, mode, method), undefined)
  }
  assert.deepEqual(calls, [])
})

test('页面壳优先网络，入口和登录共享同一个缓存键，离线和无效上游回退', async () => {
  for (const path of ['/', '/central/']) {
    const { get, calls, stored, stub } = harness(path)
    for (const suffix of ['', 'login?register=1']) {
      const res = await get(path + suffix)
      // CHECK pwa-network
      assert.match(await res.text(), /data-codex-startup/)
      assert.deepEqual(calls.at(-1), ['put', path])
      assert.deepEqual([...stored.keys()], [path])
    }
    for (const fail of [
      () => response('backend down', 'text/html', 503),
      () => response('<p>gateway page</p>'),
      () => response('{"json":true}', 'application/json'),
      () => {
        throw new Error('offline')
      },
    ]) {
      stub.reply = fail
      const cached = await get(path + 'login')
      // CHECK pwa-fallback
      assert.equal(cached.status, 200)
      assert.match(await cached.text(), /data-codex-startup/)
      assert.deepEqual(calls.at(-1), ['fetch', path + 'login', undefined])
    }
    stub.reply = () => response('not found', 'text/plain', 404)
    // CHECK pwa-client-error
    assert.equal((await get(path)).status, 404)
    stub.reply = html
    stub.rejectPut = true
    // CHECK pwa-shell-write-fail
    assert.match(await (await get(path)).text(), /data-codex-startup/)
  }
})

test('缺少入口缓存时区分在线资源无效与断网的 503 文案', async () => {
  const { get, stub } = harness()
  stub.reply = () => response('not the login')
  const upstream = await get('/')
  // CHECK pwa-no-shell
  assert.equal(upstream.status, 503)
  assert.equal(await upstream.text(), '工作台入口暂时不可用，请刷新重试。')
  stub.reply = () => {
    throw new Error('offline')
  }
  const offline = await get('/login')
  // CHECK pwa-offline
  assert.equal(offline.status, 503)
  assert.equal(await offline.text(), 'Codex RC is offline')
})

test('JS、CSS、图片字体按内容类型缓存，不复用异常内容或不同查询参数', async () => {
  const { get, stub, calls, stored } = harness()
  for (const [path, type] of [
    ['/assets/a.js', 'application/javascript'],
    ['/assets/a.js?v=2', 'text/javascript'],
    ['/assets/b.js', 'application/x-javascript'],
    ['/assets/c.js', 'text/ecmascript'],
    ['/assets/d.js', 'application/ecmascript'],
    ['/assets/a.css', 'TEXT/CSS; charset=utf-8'],
    ['/icons/icon.svg', 'image/svg+xml'],
    ['/assets/font.woff2', 'font/woff2'],
  ]) {
    stub.reply = () => response(path, type)
    const network = await get(path, 'cors')
    // CHECK pwa-asset-accept
    assert.equal(await network.text(), path)
    assert.deepEqual(calls.at(-1), ['put', path])
    const count = calls.length
    const hit = await get(path, 'cors')
    // CHECK pwa-asset-hit
    assert.equal(await hit.text(), path)
    assert.equal(calls.length, count)
    assert(stored.has(path))
  }
})

test('错误静态缓存先删除再取网络，错误内容类型转 502，服务错误和写缓存故障另行处理', async () => {
  const { get, stub, calls, stored } = harness()
  for (const [path, type] of [
    ['/assets/a.js', 'text/plain'],
    ['/assets/b.css', 'text/javascript'],
    ['/icons/icon.svg', 'text/html'],
    ['/assets/font.woff', ''],
  ]) {
    stored.set(path, response('old', type))
    stub.reply = () => response('gateway', type)
    const result = await get(path, 'cors')
    // CHECK pwa-asset-delete
    assert.deepEqual(calls.slice(-2), [
      ['delete', path],
      ['fetch', path, undefined],
    ])
    // CHECK pwa-asset-invalid
    assert.equal(result.status, 502)
    assert.equal(result.headers.get('Cache-Control'), 'no-store')
    assert(!stored.has(path))
  }
  stub.reply = () => response('unavailable', 'text/plain', 503)
  // CHECK pwa-asset-http
  assert.equal((await get('/assets/a.js', 'cors')).status, 503)
  stub.reply = () => response('valid', 'application/javascript')
  stub.rejectPut = true
  // CHECK pwa-asset-write-fail
  assert.equal(await (await get('/assets/a.js', 'cors')).text(), 'valid')
  assert(!stored.has('/assets/a.js'))
  stub.reply = () => {
    throw new Error('offline')
  }
  // CHECK pwa-asset-offline
  await assert.rejects(get('/assets/a.js', 'cors'), /offline/)
})

test('非安全上下文或缺少 API 时跳过服务工作线程注册，不妨碍登录页', async (t) => {
  for (const mode of ['insecure', 'missing']) {
    const { page: p, origin, login } = await shell(t)
    await p.addInitScript((mode) => {
      if (mode === 'insecure') {
        Object.defineProperty(window, 'isSecureContext', { value: false })
        Object.defineProperty(navigator, 'serviceWorker', {
          value: {
            register() {
              window.tried = true
              return Promise.resolve()
            },
          },
        })
      } else delete Navigator.prototype.serviceWorker
    }, mode)
    await p.goto(origin)
    await login.waitFor()
    // CHECK pwa-register-unsupported
    assert(!(await p.evaluate(() => window.tried)))
  }
})

test('浏览器读取安装清单、品牌颜色、启动 URL、主屏幕图标及备用矢量图', async (t) => {
  const { page: p, origin, login } = await shell(t)
  await p.goto(origin)
  await login.waitFor()
  const data = await p.evaluate(async () => {
    const manifest = document.querySelector('link[rel="manifest"]')
    const result = await fetch(manifest.href)
    const app = await result.json()
    const images = []
    for (const icon of app.icons) {
      const image = new Image()
      image.src = icon.src
      await image.decode()
      images.push([icon.src, image.naturalWidth, image.naturalHeight, icon.type, icon.purpose, icon.sizes])
    }
    const svg = await fetch('/icons/icon.svg')
    return {
      path: new URL(manifest.href).pathname,
      mime: result.headers.get('Content-Type'),
      app,
      images,
      apple: new URL(document.querySelector('link[rel="apple-touch-icon"]').href).pathname,
      svg: [svg.status, svg.headers.get('Content-Type')],
    }
  })
  // CHECK pwa-manifest
  assert.deepEqual(
    [data.path, data.mime, data.app.name, data.app.short_name],
    ['/manifest.webmanifest', 'application/manifest+json', 'Codex RC', 'Codex RC'],
  )
  // CHECK pwa-standalone
  assert.deepEqual(
    [data.app.id, data.app.start_url, data.app.scope, data.app.display],
    ['/', '/', '/', 'standalone'],
  )
  // CHECK pwa-colors
  assert.deepEqual([data.app.background_color, data.app.theme_color], ['#03070d', '#030a11'])
  // CHECK pwa-icons
  assert.deepEqual(data.images, [
    ['/icons/icon-192.png', 192, 192, 'image/png', 'any', '192x192'],
    ['/icons/icon-512.png', 512, 512, 'image/png', 'any maskable', '512x512'],
  ])
  assert.equal(data.apple, '/icons/icon-192.png')
  // CHECK pwa-svg
  assert.deepEqual(data.svg, [200, 'image/svg+xml'])
})

test('真实 Chromium 工作线程在隔离登录和读取流程中只缓存公共文件，离线能返回入口 HTML', () =>
  workbench(
    async ({ page: p, open, origin }) => {
      await p.waitForFunction(() => !!navigator.serviceWorker?.controller)
      await open()
      const cached = await p.evaluate(async () => {
        const worker = await navigator.serviceWorker.ready
        const cache = await caches.open('codex-rc-static-shell-v4')
        const script = document.querySelector('script[type=module]').src
        await fetch(script).then((r) => r.text())
        const read = async () => Array.from(await cache.keys(), (r) => new URL(r.url).pathname)
        for (let i = 0; i < 50 && !(await cache.match(script)); i++)
          await new Promise((r) => setTimeout(r, 20))
        return { scope: worker.scope, files: await read(), script: new URL(script).pathname }
      })
      // CHECK pwa-real-cache
      assert.equal(cached.scope, origin + '/')
      for (const path of [
        '/',
        '/manifest.webmanifest',
        '/icons/icon-192.png',
        '/icons/icon-512.png',
        cached.script,
      ])
        assert(cached.files.includes(path))
      assert(!cached.files.some((path) => path.startsWith('/api/') || path === '/assets/boot.js'))
      const context = p.context()
      await context.setOffline(true)
      try {
        const page = await context.newPage()
        const cachedShell = await page.goto(origin + '/login?offline=1', {
          waitUntil: 'commit',
          timeout: 5000,
        })
        // CHECK pwa-real-offline
        assert(cachedShell.fromServiceWorker())
        assert.match(await cachedShell.text(), /data-codex-startup/)
        await page.close()
      } finally {
        await context.setOffline(false)
      }
    },
    { serviceWorkers: true },
  ))
