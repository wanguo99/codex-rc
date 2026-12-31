// Only the disposable B test process starts this HTTPS origin, inside its loopback namespace.
// Every inbound request gets at most one upstream request. No routing or fulfillment in Playwright.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createServer, request } from 'node:https'
import { createRequire } from 'node:module'
import { networkInterfaces } from 'node:os'
import { json } from 'node:stream/consumers'

assert.equal(process.cwd(), '/lab')
assert.deepEqual(Object.keys(networkInterfaces()), ['lo'])
const { chromium } = createRequire(new URL('./frontend/package.json', import.meta.url))('playwright')
const { port, edge, folder, password, base, version: bootstrap, epoch, thread } = await json(process.stdin)
let version
assert.ok(Number.isInteger(edge) && edge > 1024 && ![port, 6202, 7002, 8001].includes(edge))
assert.ok(Number.isInteger(port) && port > 1024 && ![6202, 7002, 8001].includes(port))
assert.match(folder, /^\/r\/[a-zA-Z0-9_-]+\/state$/)
assert.match(base, /^targets\/[a-z0-9-]+\/threads\/[a-z0-9-]+$/)
assert.equal(base.split('/').at(-1), thread)
const cert = readFileSync(folder + '/tls.crt')
const host = '127.0.0.1'
const root = '/api/v2/' + base
const upload = root + '/project-files'
const names = ['first.bin', 'held.bin', 'never.bin']
const file = (i) => ({
  name: names[i],
  mimeType: 'application/octet-stream',
  buffer: Buffer.alloc(i === 1 ? 131072 : (i + 1) * 11, 65 + i),
})
const result = {
  step: 'init',
  login: 0,
  selected: 0,
  distinctLoginVersion: false,
  controls: [],
  browser: '',
  posts: [],
  xhr: [],
  network: [],
  errors: 0,
  blocked: 0,
  faults: 0,
  progress: false,
  stopped: false,
  draft: false,
  drop: false,
  notice: 'unknown',
}
const held = Promise.withResolvers()
const release = Promise.withResolvers()
const sockets = new Map()
const open = new Set()
let web
function send(req, receive) {
  assert.equal(req.headers.host, web)
  assert.equal(req.socket.remoteAddress, host)
  assert.match(req.url, /^\/(?!\/)/)
  return request(
    { hostname: host, port, ca: cert, method: req.method, path: req.url, headers: req.headers },
    receive,
  )
}
function route(req, res) {
  const path = new URL(req.url, 'https://' + web).pathname
  const post = req.method === 'POST' && path === upload
  const login = req.method === 'POST' && path === '/api/v2/auth/login'
  const prefs = req.method === 'PATCH' && path === '/api/v2/' + base.split('/threads/')[0] + '/preferences'
  if (!(post || login || prefs || req.method === 'GET')) {
    result.blocked++
    res.writeHead(403).end()
    return
  }
  if (!post) {
    const up = send(req, (response) => {
      res.writeHead(response.statusCode, response.headers)
      response.pipe(res)
    })
    up.on('error', () => {
      result.faults++
      res.destroy()
    })
    req.pipe(up)
    return
  }
  receive(req, res).catch(() => {
    result.faults++
    res.destroy()
  })
}
async function receive(req, res) {
  const nth = result.posts.length
  assert.ok(nth < 3)
  const i = nth === 0 ? 0 : 1
  const row = { socket: sockets.get(req.socket), size: 0, matched: false, status: 0, receipt: false }
  result.posts.push(row)
  const bytes = []
  for await (const part of req) {
    row.size += part.length
    assert.ok(row.size <= 131072)
    bytes.push(part)
  }
  const body = Buffer.concat(bytes)
  assert.equal(req.headers['x-rc-file-name'], names[i])
  assert.equal(req.headers['x-rc-project-directory-version'], version)
  assert.equal(new URL(req.url, 'https://' + web).searchParams.get('connectionEpoch'), String(epoch))
  assert.ok(req.headers['x-rc-device'] && body.equals(file(i).buffer))
  row.matched = true
  const response = await new Promise((resolve, reject) => {
    const up = send(req, resolve)
    up.on('error', reject)
    up.end(body)
  })
  row.status = response.statusCode
  const chunks = []
  for await (const part of response) chunks.push(part)
  const data = Buffer.concat(chunks)
  const receipt = JSON.parse(data)
  row.receipt =
    row.status === 201
      ? receipt.name === names[i] && receipt.size === row.size && receipt.projectDirectoryVersion === version
      : receipt.code === 'HTTP_' + row.status
  if (nth === 1 && row.status === 201 && row.receipt) {
    held.resolve()
    await release.promise
    assert.ok(!res.headersSent && !res.destroyed)
    result.drop = true
    res.socket.destroy()
    return
  }
  res.writeHead(row.status, response.headers).end(data)
}
const service = createServer({ cert, key: readFileSync(folder + '/tls.key') }, route)
service.on('secureConnection', (s) => {
  sockets.set(s, sockets.size + 1)
  open.add(s)
  s.once('close', () => open.delete(s))
})
service.on('upgrade', (req, socket, head) => {
  if (req.url !== '/api/v2/events' || req.method !== 'GET') {
    result.blocked++
    socket.destroy()
    return
  }
  const up = send(req)
  up.on('error', () => {
    result.faults++
    socket.destroy()
  })
  up.on('upgrade', (response, remote, extra) => {
    assert.equal(response.statusCode, 101)
    const fields = response.rawHeaders
    socket.write('HTTP/1.1 101 Switching Protocols\r\n')
    for (let i = 0; i < fields.length; i += 2) socket.write(fields[i] + ': ' + fields[i + 1] + '\r\n')
    socket.write('\r\n')
    if (extra.length) socket.write(extra)
    if (head.length) remote.write(head)
    socket.on('error', () => remote.destroy())
    remote.on('error', () => socket.destroy())
    socket.once('close', () => remote.destroy())
    remote.once('close', () => socket.destroy())
    socket.pipe(remote).pipe(socket)
  })
  up.end()
})
await new Promise((resolve) => service.listen(edge, host, resolve))
const listener = service.address().port
assert.ok(listener > 1024 && ![6202, 7002, 8001].includes(listener))
web = host + ':' + listener
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
result.browser = browser.version()
const page = await browser.newPage({
  ignoreHTTPSErrors: true,
  serviceWorkers: 'block',
  viewport: { width: 1280, height: 800 },
})
const button = (name) => page.getByRole('button', { name, exact: true })
const posts = new Map()
page.on('pageerror', () => result.errors++)
page.on('request', (request) => {
  if (new URL(request.url()).pathname !== upload) return
  posts.set(request, result.network.length)
  result.network.push(-1)
})
page.on('response', (res) => {
  if (new URL(res.url()).pathname === root + '/control') result.controls.push(res.status())
  if (posts.has(res.request())) result.network[posts.get(res.request())] = res.status()
})
page.on('requestfailed', (req) => {
  if (posts.has(req)) result.network[posts.get(req)] = 0
})
try {
  await page.addInitScript(() => {
    window.sentSizes = []
    const send = XMLHttpRequest.prototype.send
    XMLHttpRequest.prototype.send = function (body) {
      if (body instanceof File) window.sentSizes.push(body.size)
      return Reflect.apply(send, this, arguments)
    }
  })
  result.step = 'login'
  await page.goto('https://' + web + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const [login] = await Promise.all([
    page.waitForResponse((r) => new URL(r.url()).pathname === '/api/v2/auth/login'),
    page.locator('button[type=submit]').click(),
  ])
  result.login = login.status()
  assert.equal(result.login, 200)
  result.step = 'select'
  const entry = page.locator('.thread-entry[data-thread-id="' + thread + '"] .thread-row')
  const [selection] = await Promise.all([
    page.waitForResponse((r) => new URL(r.url()).pathname === root + '/control'),
    entry.click(),
  ])
  result.selected = selection.status()
  assert.equal(result.selected, 200)
  const control = await selection.json()
  assert.equal(control.thread.id, thread)
  assert.equal(control.targetId, base.split('/')[1])
  assert.equal(control.epoch, epoch)
  // The browser and the fixture's enrollment client have separate logins.
  version = control.projectDirectoryVersion
  assert.match(version, /^[0-9a-f]{64}$/)
  result.distinctLoginVersion = version !== bootstrap
  assert.ok(result.distinctLoginVersion)
  result.step = 'draft'
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.fill('保留测试草稿')
  await button('更多附件选项').click()
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), button('上传到工程目录').click()])
  result.step = 'upload'
  await picker.setFiles([0, 1, 2].map(file))
  const progress = page.locator('.project-upload-progress')
  const timer = AbortSignal.timeout(30000)
  timer.addEventListener('abort', () => held.reject(), { once: true })
  await Promise.all([held.promise, progress.filter({ hasText: 'held.bin' }).waitFor()])
  result.progress = true
  result.step = 'release'
  release.resolve()
  const stopped = page.getByRole('status').filter({ hasText: /已完成 1\/3，已停止 · held\.bin/ })
  await stopped.waitFor()
  await progress.waitFor({ state: 'detached' })
  result.stopped = true
  const text = await stopped.innerText()
  result.notice = text.includes('同名') ? 'conflict' : text.includes('上传连接异常') ? 'network' : 'other'
  result.draft = (await input.inputValue()) === '保留测试草稿'
  result.step = 'complete'
} catch {
  process.exitCode = 1
} finally {
  release.resolve()
  result.xhr = await page.evaluate(() => window.sentSizes ?? []).catch(() => [])
  await browser.close()
  service.close()
  for (const s of open) s.destroy()
  process.stdout.write(JSON.stringify(result))
}
