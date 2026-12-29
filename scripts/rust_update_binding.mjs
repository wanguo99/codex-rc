// F24-013..015. Driver for the unmodified distribution in test_rust_update_binding.py.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { networkInterfaces } from 'node:os'
import { createInterface } from 'node:readline'

const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const lines = createInterface({ input: process.stdin })
const input = lines[Symbol.asyncIterator]()
async function receive() {
  const line = await input.next()
  assert.ok(!line.done)
  return JSON.parse(line.value)
}
async function exchange(data) {
  process.stdout.write(JSON.stringify(data) + '\n')
  return receive()
}
const next = () => exchange({ step: 'next' })
const { url, name, label, logins, version, first, offers } = await receive()
assert.ok(
  Object.values(networkInterfaces())
    .flat()
    .every((address) => address.internal),
)
const origin = new URL(url)
assert.equal(origin.origin, url)
assert.equal(origin.hostname, '127.0.0.1')
assert.equal(origin.protocol, 'https:')
assert.ok(Number(origin.port) > 1023 && !['7002', '8001'].includes(origin.port))
const endpoint = url + '/api/v2/admin/updates'
const events = 'wss://' + origin.host + '/api/v2/events'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const rail = (page) => page.getByRole('button', { name: /^Codex RC v/ })
const receipt = (page) => page.evaluate(() => sessionStorage.getItem('rc.pendingInstall'))
const target = (view) => (view.source === 'local' ? view.localCommit : view.latest)
const signature = '暂无匹配当前构建的签名更新包。'
const unmanaged = '服务器尚未启用托管升级。'
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
let stage = 'start'
let blocked = false
let panels = 0
const assets = []
const operations = new Set()

async function routeRequest(peer, route) {
  const req = route.request()
  const dest = new URL(req.url())
  assert.equal(dest.origin, url)
  if (req.method() === 'GET') {
    if (dest.href === endpoint) {
      assert.ok(req.headers()['x-rc-device'])
      peer.gets++
    }
    if (/^\/assets\/[\w./-]+\.(js|css)$/.test(dest.pathname)) {
      const response = await route.fetch({
        headers: { ...req.headers(), 'accept-encoding': 'identity' },
        maxRedirects: 0,
        maxRetries: 0,
      })
      const bytes = await readFile('frontend/dist' + dest.pathname)
      assert.equal(response.status(), 200)
      assert.ok((await response.body()).equals(bytes))
      assets.push(dest.pathname)
      return route.fulfill({ response })
    }
    return route.continue()
  }
  assert.equal(req.method(), 'POST')
  if (dest.pathname === '/api/v2/auth/login' && peer.login) {
    peer.login = false
    return route.continue()
  }
  assert.equal(dest.href, endpoint)
  const gate = peer.gate
  assert.ok(gate)
  peer.gate = undefined
  const request = req.postDataJSON()
  const device = createHash('sha256').update(req.headers()['x-rc-device']).digest('hex')
  gate.pending.resolve({ request, device })
  // Keep the original request in Chromium. Only release it once the controller
  // has changed the candidate or both independent administrators have clicked.
  if (!(await gate.release.promise)) return route.abort()
  return route.continue()
}

async function read(peer, expected, trigger) {
  const { page } = peer
  const count = peer.gets
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'GET'),
    trigger(),
  ])
  assert.equal(response.status(), 200)
  assert.ok(!('x-rc-stub' in response.headers()))
  assert.deepEqual(await response.json(), expected)
  assert.equal(peer.gets, count + 1)
}

async function load(peer, expected, submitLogin = false) {
  const { page } = peer
  await read(peer, expected, () =>
    submitLogin ? page.locator('button[type=submit]').click() : page.reload(),
  )
  const pin = button(page, '固定侧栏')
  await pin.or(rail(page)).first().waitFor()
  if (await pin.isVisible()) await pin.click()
  await rail(page).waitFor()
}

async function login([username, password]) {
  stage = 'login and H006'
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    reducedMotion: 'reduce',
    viewport: { width: 1360, height: 850 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const peer = { page, login: true, gets: 0 }
  await context.routeWebSocket(
    (dest) => dest.href !== events,
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  await context.route('**/*', async (route) => {
    try {
      await routeRequest(peer, route)
    } catch {
      blocked = true
      await route.abort().catch(() => {})
    }
  })
  page.on('pageerror', () => {
    blocked = true
  })
  // Timers stay paused while the two real browser requests wait at the barrier.
  await page.clock.install()
  await page.clock.pauseAt(new Date(Date.now() + 60000))
  const response = await page.goto(url + '/login')
  assert.ok((await response.body()).equals(await readFile('frontend/dist/index.html')))
  await page.fill('#login-name', username)
  await page.fill('#login-password', password)
  const [auth] = await Promise.all([
    page.waitForResponse((r) => r.url() === url + '/api/v2/auth/login' && r.request().method() === 'POST'),
    load(peer, first, true),
  ])
  assert.equal(auth.status(), 200)
  return peer
}

async function panel(peer, view, settings) {
  const { page } = peer
  const title = settings ? '系统设置' : '版本信息'
  stage = title + ' ' + view.source + ' ' + (view.latest ?? 'none')
  await (settings ? button(page, title) : rail(page)).click()
  const dialog = page.getByRole('dialog', { name: title, exact: true })
  if (settings) await dialog.getByRole('tab', { name: '更新', exact: true }).click()
  await button(dialog, settings ? '立即检查' : '检查更新').waitFor()
  await dialog.getByText('当前版本 v' + version, { exact: true }).waitFor()
  const links = dialog.locator('a[href*="/releases/tag/"]')
  const local = dialog.getByText(/本地构建 v/)
  const start = button(dialog, '开始更新')
  const offered = !!view.latest && !view.error
  const installable = offered && view.managed && view.installable
  if (view.error) await dialog.getByText(view.error, { exact: true }).waitFor()
  if (!view.checkedAt)
    await dialog
      .getByText(/尚未检查/)
      .first()
      .waitFor()
  if (view.checkedAt && !view.latest && !view.error)
    await dialog.getByText('已是最新版本', { exact: true }).waitFor()
  if (offered && view.source === 'local') {
    assert.equal(view.latest, version)
    assert.match(view.localCommit, /^[a-f0-9]{40}$/)
    assert.notEqual(view.localCommit, view.currentCommit)
    await dialog
      .getByText('本地构建 v' + version + ' · ' + view.localCommit.slice(0, 8), { exact: true })
      .waitFor()
    assert.ok(!(await dialog.innerText()).includes(view.localCommit.slice(0, 9)))
    assert.equal(await links.count(), 0)
  } else {
    assert.equal(await local.count(), 0)
    if (offered) {
      const text = settings ? '发现新版 v' + view.latest + ' ↗' : '发现 v' + view.latest + ' · 更新说明 ↗'
      await dialog.getByRole('link', { name: text, exact: true }).waitFor()
      assert.equal(await links.count(), 1)
      assert.equal(
        await links.getAttribute('href'),
        'https://github.com/wanguo99/codex-rc/releases/tag/v' + view.latest,
      )
      assert.equal(await links.getAttribute('target'), '_blank')
      assert.match(await links.getAttribute('rel'), /\bnoopener\b/)
    } else assert.equal(await links.count(), 0)
  }
  for (const [text, visible] of [
    [unmanaged, offered && !view.managed],
    [signature, offered && view.managed && !view.installable],
  ]) {
    const hint = dialog.getByText(text, { exact: true })
    if (visible) await hint.waitFor()
    else assert.equal(await hint.count(), 0)
  }
  if (installable) {
    await start.waitFor()
    assert.ok(await start.isEnabled())
  } else assert.equal(await start.count(), 0)
  assert.equal(await button(dialog, '更新中').count(), 0)
  if (settings) {
    assert.equal(await dialog.getByLabel('软件源').count(), 0)
    const channel = dialog.getByLabel('更新通道')
    assert.equal(await channel.inputValue(), view.channel)
    if (installable) {
      await channel.selectOption(view.channel === 'stable' ? 'preview' : 'stable')
      await dialog.getByText('请先保存更新通道。', { exact: true }).waitFor()
      assert.equal(await start.count(), 0)
      assert.equal(await links.count(), 0)
      assert.equal(await local.count(), 0)
      await channel.selectOption(view.channel)
      await start.waitFor()
    }
  }
  panels++
  return { start, close: () => button(dialog, settings ? '关闭设置' : '关闭版本信息').click() }
}

async function inspectBoth(peer, view) {
  for (const settings of [false, true]) {
    const ui = await panel(peer, view, settings)
    await ui.close()
  }
  assert.equal(await receipt(peer.page), null)
}

async function click(peers, view, settings, replace = false) {
  const panels = await Promise.all(peers.map((peer) => panel(peer, view, settings)))
  const gates = peers.map((peer) => {
    assert.ok(!peer.gate)
    const gate = { pending: Promise.withResolvers(), release: Promise.withResolvers() }
    peer.gate = gate
    return gate
  })
  stage = 'submit from ' + (settings ? 'settings' : 'version') + ' ' + view.source
  const timeout = AbortSignal.timeout(15000)
  try {
    const clicks = await Promise.race([
      Promise.all(
        gates.map(async (gate, i) => {
          await panels[i].start.click()
          const click = await gate.pending.promise
          const { request } = click
          assert.deepEqual(Object.keys(request).sort(), ['action', 'operationId', 'target'])
          assert.equal(request.action, 'install')
          assert.equal(request.target, target(view))
          assert.match(
            request.operationId,
            /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
          )
          assert.ok(!operations.has(request.operationId))
          operations.add(request.operationId)
          const { page } = peers[i]
          assert.equal(await receipt(page), request.operationId)
          await page.locator('.update-float').getByText('正在提交更新…', { exact: true }).waitFor()
          assert.equal(await button(page, '开始更新').count(), 0)
          return click
        }),
      ),
      new Promise((_, reject) =>
        timeout.addEventListener('abort', () => reject(timeout.reason), { once: true }),
      ),
    ])
    assert.equal(new Set(clicks.map((c) => c.device)).size, peers.length)
    const current = replace ? await next() : view
    if (replace) assert.ok(!current.installable || target(current) !== target(view))
    stage = replace ? 'stale candidate' : 'deliver install'
    const responses = peers.map(({ page }) =>
      page.waitForResponse((r) => r.url() === endpoint && r.request().method() === 'POST'),
    )
    for (const gate of gates) gate.release.resolve(true)
    const replies = await Promise.all(
      responses.map(async (pending, i) => {
        const response = await pending
        const status = response.status()
        const text = await response.text()
        const body = JSON.parse(text)
        assert.ok(!('x-rc-stub' in response.headers()))
        assert.deepEqual(response.request().postDataJSON(), clicks[i].request)
        if (status === 409) {
          assert.equal(body.code, 'HTTP_409')
          assert.ok(body.requestId)
          assert.match(body.detail, replace ? /候选版本已变化/ : /已有更新任务/)
        } else {
          assert.equal(status, 202)
          assert.equal(body.operationId, clicks[i].request.operationId)
          assert.equal(target(body), clicks[i].request.target)
        }
        return { ...clicks[i], status, text }
      }),
    )
    stage = 'H007 ' + replies.map((r) => r.status).join('/')
    const status = await exchange({ replies })
    if (replace) assert.deepEqual(status, current)
    else {
      assert.equal(status.operationId, replies.find((r) => r.status === 202).request.operationId)
      if (peers.length === 2) assert.notEqual(target(status), target(view))
    }
    for (const [index, reply] of replies.entries()) {
      const { page } = peers[index]
      const accepted = reply.status === 202
      const text = accepted ? '正在准备更新…' : '升级失败'
      await page.locator('.update-float').getByText(text, { exact: true }).waitFor()
      assert.equal(await receipt(page), accepted ? reply.request.operationId : null)
    }
    return status
  } finally {
    for (const gate of gates) gate.release.resolve(false)
  }
}

async function reattach(peer, queued) {
  stage = 'reload and recover one active receipt'
  await load(peer, queued)
  const { page } = peer
  const floating = page.locator('.update-float')
  await floating.getByText('正在准备更新…', { exact: true }).waitFor()
  assert.equal(await receipt(page), queued.operationId)
  await button(floating, '收起更新进度').click()
  await floating.waitFor({ state: 'detached' })
  await rail(page).click()
  const dialog = page.getByRole('dialog', { name: '版本信息' })
  await button(dialog, '更新中').waitFor()
  assert.equal(await button(dialog, '开始更新').count(), 0)
  assert.ok(await button(dialog, '检查更新').isDisabled())
  await button(dialog, '更新中').click()
  await floating.getByText('正在准备更新…', { exact: true }).waitFor()
  await read(peer, queued, () => page.clock.fastForward(3000))
  assert.equal(await receipt(page), queued.operationId)
}

async function changed(peer) {
  // Change the actual mailbox after capture, before dispatch. The two local
  // builds deliberately share both the product version and visible prefix.
  const updated = await click([peer], first, false, true)
  if (name === 'local') {
    assert.equal(updated.latest, first.latest)
    assert.equal(updated.localCommit.slice(0, 8), first.localCommit.slice(0, 8))
    assert.notEqual(updated.localCommit, first.localCommit)
  } else assert.notEqual(updated.latest, first.latest)
  await load(peer, updated)
  const denied = await click([peer], updated, true, true)
  assert.ok(!denied.installable)
  await load(peer, denied)
  await inspectBoth(peer, denied)
  const restored = await next()
  assert.equal(target(restored), target(updated))
  await load(peer, restored)
  const queued = await click([peer], restored, false)
  await reattach(peer, queued)
}

async function race(peers) {
  await Promise.all(peers.map((peer) => inspectBoth(peer, first)))
  const switched = await click([peers[0]], first, false, true)
  assert.notEqual(first.source, switched.source)
  assert.equal(switched.source, name.split('-')[0])
  await Promise.all(peers.map((peer) => load(peer, switched)))
  const queued = await click(peers, switched, true)
  await Promise.all(peers.map((peer) => reattach(peer, queued)))
}

async function exercise() {
  const peers = await Promise.all(logins.map(login))
  const [peer] = peers
  if (name === 'visibility' || name === 'portable') {
    await inspectBoth(peer, first)
    if (name === 'visibility') {
      for (let i = 1; i < offers; i++) {
        const view = await next()
        await load(peer, view)
        await inspectBoth(peer, view)
      }
    }
  } else if (name.endsWith('-race')) await race(peers)
  else await changed(peer)
  stage = 'request and asset audit'
  assert.ok(!blocked && assets.length && peers.every((p) => !p.gate && !p.login))
  const summary = { panels, gets: peers.map((p) => p.gets), posts: operations.size }
  if (name === 'portable') summary.portableOffer = !!first.latest
  process.stdout.write(JSON.stringify({ summary }) + '\n')
}

try {
  await exercise()
} catch (error) {
  const line = error.stack?.match(/rust_update_binding\.mjs:(\d+)/)?.[1]
  console.error('FAIL', label, name, stage, error.name, line, 'panels', panels, 'operations', operations.size)
  process.exitCode = 1
} finally {
  lines.close()
  await browser.close()
}
