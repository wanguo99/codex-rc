// F24-006..012,018,019. Driven by test_rust_update_flows.py inside the offline worker.
import assert from 'node:assert/strict'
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
async function notify(event) {
  process.stdout.write(JSON.stringify(event) + '\n')
  assert.equal(await receive(), true)
}

const { url, password, name, stable, newer, preview, label } = await receive()
assert.ok(
  Object.values(networkInterfaces())
    .flat()
    .every((address) => address.internal),
)
const { origin, host, hostname, protocol } = new URL(url)
assert.equal(hostname, '127.0.0.1')
assert.equal(protocol, 'https:')
assert.equal(origin, url)
const endpoint = url + '/api/v2/admin/updates'
const button = (root, name) => root.getByRole('button', { name, exact: true })
const receipt = (page) => page.evaluate(() => sessionStorage.getItem('rc.pendingInstall'))
const version = (page) => page.getByRole('button', { name: /^Codex RC v/ })
const dot = (page) => version(page).getByTitle('有版本更新', { exact: true })
const browser = await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})
let stage = 'start'
let permit
const transitions = new Map()
let blocked = false
const posts = []
const assets = []
const devices = new Map()

async function session() {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport: { width: 1360, height: 850 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(9000)
  await context.routeWebSocket(
    (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
    (socket) => {
      blocked = true
      return socket.close()
    },
  )
  await context.route('**/*', async (route) => {
    const req = route.request()
    const target = new URL(req.url())
    if (target.origin === origin) {
      if (req.method() === 'GET') {
        // Hold each real asset response until it has been compared. Chromium
        // discards response bodies from a previous document on immediate reload.
        if (/^\/assets\/[\w./-]+\.(js|css)$/.test(target.pathname)) {
          const verified = (async () => {
            const response = await route.fetch({
              headers: { ...req.headers(), 'accept-encoding': 'identity' },
              maxRedirects: 0,
              maxRetries: 0,
            })
            const expected = await readFile('frontend/dist' + target.pathname)
            const valid = response.status() === 200 && (await response.body()).equals(expected)
            await route.fulfill({ response })
            return valid
          })().catch(() => false)
          assets.push(verified)
          if (!(await verified)) {
            blocked = true
            await route.abort().catch(() => {})
          }
          return
        }
        if (transitions.has(req)) {
          const step = transitions.get(req)
          transitions.delete(req)
          if (step === 'offline') return route.abort('failed')
          await notify({ step })
        }
        return route.continue()
      }
      if (req.method() === 'POST') {
        if (['/api/v2/auth/login', '/api/v2/auth/logout'].includes(target.pathname)) return route.continue()
        if (target.href === endpoint) {
          const body = req.postDataJSON()
          const device = req.headers()['x-rc-device']
          if (!device) blocked = true
          devices.set(page, device)
          posts.push(body.action)
          const ticket = permit
          if (ticket && ticket.page === page && ticket.action === body.action) {
            // Consume permission before forwarding. Any replay, including an
            // identical operationId during reload, fails the entire scenario.
            permit = undefined
            try {
              if (body.action === 'install') assert.equal(await receipt(page), body.operationId)
              if (!ticket.lost) return await route.continue()
              const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
              await evidence(body, response, 202)
              await route.abort('failed')
              ticket.resolve(body)
              return
            } catch (error) {
              blocked = true
              ticket.reject(error)
              return route.abort().catch(() => {})
            }
          }
        }
      }
    }
    blocked = true
    return route.abort()
  })
  return page
}

async function statusBody(response) {
  assert.equal(response.status(), 200)
  assert.ok(!('x-rc-stub' in response.headers()))
  return response.json()
}

async function readAfter(page, expected, action) {
  const [response] = await Promise.all([
    page.waitForResponse(async (r) => {
      if (r.url() !== endpoint || r.request().method() !== 'GET') return false
      const body = await statusBody(r)
      return Object.entries(expected).every(([key, value]) => body[key] === value)
    }),
    action?.(),
  ])
  return response.json()
}

async function reloadStatus(page, expected, step) {
  // A progress poll from the departing document can finish during reload.
  // Chromium may discard its body. Only the first GET issued by the new
  // document can prove that this tab restored the pending receipt.
  let navigation
  let committed = false
  let first
  const document = (res) => {
    const req = res.request()
    if (req.isNavigationRequest() && req.frame() === page.mainFrame()) navigation = req
  }
  const commit = (frame) => {
    if (navigation && frame === page.mainFrame()) committed = true
  }
  const request = (req) => {
    if (
      !committed ||
      first ||
      req.url() !== endpoint ||
      req.method() !== 'GET' ||
      req.frame() !== page.mainFrame()
    )
      return
    first = req
    // Neither an old poll nor another tab may consume a simulated failure
    // or trigger the terminal transition before this request is forwarded.
    if (step) transitions.set(first, step)
  }
  page.on('response', document)
  page.on('framenavigated', commit)
  page.on('request', request)
  try {
    const status =
      step === 'offline'
        ? page.waitForEvent('requestfailed', (req) => req === first)
        : page.waitForResponse((res) => res.request() === first)
    const [response, loaded] = await Promise.all([status, page.reload()])
    assert.ok(loaded && loaded.request() === navigation)
    assert.ok(first && !transitions.has(first))
    if (step === 'offline') {
      assert.ok(first.failure())
      return
    }
    const body = await statusBody(response)
    for (const [key, value] of Object.entries(expected)) assert.equal(body[key], value)
  } finally {
    page.off('response', document)
    page.off('framenavigated', commit)
    page.off('request', request)
  }
}

async function login(page, expected) {
  stage = 'stock login'
  const response = await page.goto(url + '/login')
  assert.ok((await response.body()).equals(await readFile('frontend/dist/index.html')))
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  const [auth, status] = await Promise.all([
    page.waitForResponse((r) => r.url() === url + '/api/v2/auth/login' && r.request().method() === 'POST'),
    readAfter(page, expected, () => page.locator('button[type=submit]').click()),
  ])
  assert.equal(auth.status(), 200)
  stage = 'authenticated workbench'
  const pin = button(page, '固定侧栏')
  await pin.or(version(page)).first().waitFor()
  if (await pin.isVisible()) await pin.click()
  await version(page).waitFor()
  assert.ok(status.managed && status.configurable)
  return status
}

async function settings(page) {
  stage = 'update settings'
  await button(page, '系统设置').click()
  const panel = page.getByRole('dialog', { name: '系统设置' })
  await panel.getByRole('tab', { name: '更新', exact: true }).click()
  const period = panel.getByLabel('版本检测周期')
  await period.waitFor()
  return {
    page,
    panel,
    period,
    strategy: panel.getByLabel('升级操作'),
    channel: panel.getByLabel('更新通道'),
    save: button(panel, '保存更新策略'),
    check: button(panel, '立即检查'),
    start: button(panel, '开始更新'),
  }
}

async function evidence(request, response, expected) {
  assert.ok(!('x-rc-stub' in response.headers()))
  const status = response.status()
  stage = 'H007 ' + request.action + ' HTTP ' + status + ' expected ' + expected
  assert.equal(status, expected)
  const text = await response.text()
  if (status === 202) {
    const result = JSON.parse(text)
    if (request.action === 'configure') assert.equal(result.revision, request.operationId)
    else {
      assert.equal(result.state, 'queued')
      assert.equal(result.operationId, request.operationId)
    }
  }
  await notify({ request, status, text })
}

async function submit(page, control, action, { lost = false, expected = 202 } = {}) {
  stage = 'submit ' + action
  const ticket = { ...Promise.withResolvers(), action, page, lost }
  assert.equal(permit, undefined)
  permit = ticket
  if (!lost) {
    page
      .waitForResponse((r) => r.url() === endpoint && r.request().method() === 'POST')
      .then(async (r) => {
        const body = r.request().postDataJSON()
        await evidence(body, r, expected)
        return body
      })
      .then(ticket.resolve, ticket.reject)
  }
  const [body] = await Promise.all([ticket.promise, control.click()])
  assert.equal(body.action, action)
  assert.match(body.operationId, /^[a-f0-9-]{36}$/)
  if (action !== 'install') assert.equal(body.target, null)
  if (action !== 'configure') assert.equal(body.settings, undefined)
  return body
}

async function save(ui, revision, { conflict = false } = {}) {
  const expected = {
    period: await ui.period.inputValue(),
    strategy: await ui.strategy.inputValue(),
    channel: await ui.channel.inputValue(),
    revision,
    confirmAutomatic: (await ui.strategy.inputValue()) === 'auto',
  }
  const body = await submit(ui.page, ui.save, 'configure', { expected: conflict ? 409 : 202 })
  assert.deepEqual(body.settings, expected)
  if (conflict)
    await ui.panel
      .getByRole('alert')
      .filter({ hasText: /变更|重新读取/ })
      .waitFor()
  else await ui.panel.getByText('更新策略已保存', { exact: true }).waitFor()
  return body.operationId
}

async function advance(page, id, step, expected) {
  stage = 'H006 ' + step
  return readAfter(page, { operationId: id, ...expected }, () => notify({ step }))
}

async function checkOnce(ui, latest, lost = false) {
  const { page, panel, check, start } = ui
  const { operationId } = await submit(page, check, 'check', { lost })
  stage = 'check acknowledgement'
  await panel.getByText(lost ? /正在核对检查结果/ : /正在检查更新/).waitFor()
  assert.ok(await check.isDisabled())
  assert.equal(await start.count(), 0)
  await advance(page, operationId, 'checking', { state: 'checking' })
  await panel.getByText(/正在检查更新/).waitFor()
  await advance(page, operationId, 'completed', { state: 'completed', latest })
  await panel
    .getByRole('link')
    .filter({ hasText: 'v' + latest })
    .waitFor()
  assert.ok(await check.isEnabled())
  assert.equal(posts.filter((x) => x === 'check').length, 1)
  assert.ok(!posts.includes('install'))
}

async function policy(page) {
  await dot(page).waitFor()
  const ui = await settings(page)
  assert.equal(await ui.period.inputValue(), 'daily')
  assert.equal(await ui.period.locator('[value=monthly]').textContent(), '每月（30 天）')
  await ui.period.selectOption('weekly')
  await ui.strategy.selectOption('ignore')
  const weekly = await save(ui, null)
  stage = 'ignore keeps release without red dot'
  await version(page).waitFor()
  assert.equal(await dot(page).count(), 0)
  await ui.panel.getByText('发现新版 v' + stable, { exact: false }).waitFor()
  await ui.start.waitFor()
  await ui.period.selectOption('monthly')
  await ui.strategy.selectOption('notify')
  const monthly = await save(ui, weekly)
  await dot(page).waitFor()
  await ui.period.selectOption('daily')
  const daily = await save(ui, monthly)
  await ui.period.selectOption('off')
  await save(ui, daily)
  assert.ok(await ui.strategy.locator('[value=auto]').isDisabled())
  await checkOnce(ui, newer)
  assert.equal(await ui.period.inputValue(), 'off')
  assert.deepEqual(posts, ['configure', 'configure', 'configure', 'configure', 'check'])
}

const initial = { channel: 'stable', period: 'daily', strategy: 'notify', revision: null, latest: stable }

async function conflict(page) {
  const second = await session()
  await login(second, initial)
  const writer = await settings(page)
  let stale = await settings(second)
  let revision = null
  for (const period of ['weekly', 'monthly']) {
    await writer.period.selectOption(period)
    await stale.period.selectOption('off')
    const winner = await save(writer, revision)
    await save(stale, revision, { conflict: true })
    assert.notEqual(devices.get(page), devices.get(second))
    stage = 'conflict retains winner on reload'
    await reloadStatus(second, { ...initial, period, revision: winner })
    stale = await settings(second)
    assert.equal(await stale.period.inputValue(), period)
    revision = winner
  }
  assert.deepEqual(posts, Array(4).fill('configure'))
}

async function consent(page) {
  let ui = await settings(page)
  stage = 'explicit consent'
  await ui.strategy.selectOption('auto')
  const accept = ui.panel.getByRole('checkbox', { name: /允许服务器/ })
  assert.ok(await ui.save.isDisabled())
  await accept.check()
  assert.ok(await ui.save.isEnabled())
  await ui.period.selectOption('weekly')
  assert.ok(!(await accept.isChecked()) && (await ui.save.isDisabled()))
  await accept.check()
  const revision = await save(ui, null)
  await dot(page).waitFor()
  stage = 'logout with server policy'
  await button(ui.panel, '关闭设置').click()
  await page.getByRole('button', { name: /用户账户菜单$/ }).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  await login(page, { ...initial, period: 'weekly', strategy: 'auto', revision })
  ui = await settings(page)
  assert.equal(await ui.strategy.inputValue(), 'auto')
  assert.ok(await ui.save.isDisabled())
  await ui.period.selectOption('off')
  assert.equal(await ui.strategy.inputValue(), 'notify')
  assert.ok(await ui.strategy.locator('[value=auto]').isDisabled())
  await save(ui, revision)
  assert.deepEqual(posts, ['configure', 'configure'])
}

async function versionPanel(page) {
  stage = 'version dialog'
  await dot(page).waitFor()
  await version(page).click()
  const panel = page.getByRole('dialog', { name: '版本信息' })
  const start = button(panel, '开始更新')
  await start.waitFor()
  return { page, panel, start, check: button(panel, '检查更新') }
}

async function install(ui, target, outcome, lost = false) {
  const { page, panel, start } = ui
  const floating = page.locator('.update-float')
  const progress = floating.locator('progress')
  const message = (pattern) => floating.getByRole('status').filter({ hasText: pattern }).waitFor()
  const { operationId: id, target: sent } = await submit(page, start, 'install', { lost })
  stage = 'installation receipt'
  assert.equal(sent, target)
  assert.equal(await receipt(page), id)
  await message(lost ? /正在重新连接/ : /正在准备更新/)
  assert.equal(await start.count(), 0)
  if (lost) {
    await advance(page, id, 'unknown', { installPhase: 'downloading', totalBytes: null })
    await message(/正在下载更新包/)
    assert.equal(await progress.getAttribute('value'), null)
    assert.equal(await floating.locator('small').count(), 0)
  }
  await advance(page, id, 'downloading', { installPhase: 'downloading', totalBytes: 2000000 })
  await floating.getByText(/0\.5 \/ 2\.0 MB · 25%/).waitFor()
  assert.equal(await progress.getAttribute('value'), '25')
  stage = 'minimize without resubmission'
  if (lost) await panel.getByRole('tab', { name: '外观' }).click()
  await button(floating, '收起更新进度').click()
  await floating.waitFor({ state: 'hidden' })
  if (lost) await panel.getByRole('tab', { name: '更新', exact: true }).click()
  await button(panel, '更新中').click()
  await floating.getByText(/25%/).waitFor()
  assert.equal(await receipt(page), id)

  if (outcome !== 'interrupted') {
    for (const [phase, label] of [
      ['verifying', /校验更新包/],
      ['installing', /备份并安装/],
      ['restarting', /重启服务/],
    ]) {
      await advance(page, id, phase, { installPhase: phase })
      await message(label)
      assert.equal(await progress.getAttribute('value'), null)
    }
  }
  assert.equal(await receipt(page), id)
  if (lost) {
    // A failed GET on the new document leaves the same receipt pending.
    stage = 'reload offline'
    await reloadStatus(page, null, 'offline')
    await message(/正在重新连接/)
    assert.equal(await receipt(page), id)
    await message(/重启服务/)
    await advance(page, id, outcome, { state: outcome, installPhase: null })
  } else {
    // The first status in the reloaded document is already terminal. Only
    // sessionStorage can associate it with this tab's earlier POST.
    stage = 'terminal receipt on reload'
    await reloadStatus(page, { operationId: id, state: outcome, installPhase: null }, outcome)
  }
  stage = 'outcome ' + outcome
  await message({ completed: /^升级成功$/, rolledBack: /^升级失败$/, interrupted: /^更新中断/ }[outcome])
  assert.equal(await progress.count(), 0)
  assert.equal(await receipt(page), null)
  assert.equal(posts.filter((x) => x === 'install').length, 1)
  assert.equal(
    await page
      .locator('.toast')
      .filter({ hasText: /升级成功/ })
      .count(),
    0,
  )
  stage = 'reload after receipt cleared'
  await page.setViewportSize({ width: 1360, height: 850 })
  await reloadStatus(page, { operationId: id, state: outcome })
  await settings(page)
  assert.equal(await floating.count(), 0)
  assert.equal(await receipt(page), null)
}

async function previewFlow(page) {
  const ui = await settings(page)
  await ui.start.waitFor()
  await ui.channel.selectOption('preview')
  assert.ok(await ui.check.isDisabled())
  assert.equal(await ui.start.count(), 0)
  await ui.panel.getByText(/请先保存更新通道/).waitFor()
  await save(ui, null)
  await ui.panel.getByText(/尚未检查/).waitFor()
  assert.equal(await dot(page).count(), 0)
  assert.equal(await ui.start.count(), 0)
  await checkOnce(ui, preview)
  await dot(page).waitFor()
  await install(ui, preview, 'completed')
  assert.deepEqual(posts, ['configure', 'check', 'install'])
}

async function loss(page) {
  const dialog = await versionPanel(page)
  await checkOnce(dialog, newer, true)
  await button(dialog.panel, '关闭版本信息').click()
  const ui = await settings(page)
  await page.setViewportSize({ width: 375, height: 650 })
  await install(ui, newer, 'completed', true)
  assert.deepEqual(posts, ['check', 'install'])
}

async function replaced(page) {
  // The observer's later completed check has a different id. Neither lost
  // response may be reconciled as a success using this other device's result.
  for (const action of ['check', 'install']) {
    const ui = await versionPanel(page)
    const [body, peer] = await Promise.all([
      submit(page, action === 'check' ? ui.check : ui.start, action, { lost: true }),
      readAfter(page, { state: 'completed', latest: newer }),
    ])
    stage = 'foreign receipt after ' + action
    assert.ok(peer.operationId && peer.operationId !== body.operationId)
    if (action === 'check') {
      await ui.panel.getByText(/未核对到本次检查/).waitFor()
      assert.equal(await ui.start.count(), 0)
      await reloadStatus(page, { operationId: peer.operationId })
    } else {
      assert.equal(body.target, newer)
      await page
        .locator('.update-float')
        .getByText(/未核对到本次更新/)
        .waitFor()
      assert.equal(await receipt(page), null)
      assert.equal(await page.getByText('升级成功', { exact: true }).count(), 0)
    }
  }
  assert.deepEqual(posts, ['check', 'install'])
}

async function recovery(page) {
  await install(await versionPanel(page), stable, name === 'rollback' ? 'rolledBack' : 'interrupted')
  assert.deepEqual(posts, ['install'])
}

const flows = {
  policy,
  conflict,
  consent,
  preview: previewFlow,
  loss,
  replaced,
  rollback: recovery,
  interrupted: recovery,
}
try {
  const page = await session()
  await login(page, initial)
  await flows[name](page)
  stage = 'no unexpected or repeated requests'
  assert.ok(!blocked && !permit && transitions.size === 0)
  stage = 'unmodified frontend assets'
  assert.ok(assets.length > 0 && (await Promise.all(assets)).every(Boolean))
} catch (error) {
  const location = error.stack?.match(/rust_update_flows\.mjs:(\d+)/)?.[1]
  console.error(label, name, stage, error.name, 'line', location, 'POSTs', posts.join(','))
  process.exitCode = 1
} finally {
  lines.close()
  await browser.close()
}
