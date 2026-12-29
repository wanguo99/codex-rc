// Only run through version_probe.py. The public pages are unchanged. Every API
// and event stream uses the pinned workbench fixture or the queue below.
import assert from 'node:assert/strict'
import { networkInterfaces } from 'node:os'
import { withWorkspaceFixture } from './tests/workspace/fixture.mjs'
import { loginWorkspace } from './tests/workspace/login.mjs'

assert.ok(
  Object.values(networkInterfaces())
    .flat()
    .every((v) => v.internal),
)
assert.equal(process.env.RC_VERSION_FIXTURE, '001')
const updates = '/api/v2/admin/updates'
const key = 'rc.pendingInstall'
const peer = '00000000-0000-4000-8000-000000000002'
const view = {
  channel: 'stable',
  period: 'daily',
  strategy: 'notify',
  revision: null,
  source: 'github',
  checkedAt: 1700000000,
  currentCommit: 'a'.repeat(40),
  latest: '0.1.0',
  localAvailable: false,
  localCommit: null,
  managed: true,
  configurable: true,
  installable: true,
  operationId: null,
  state: 'idle',
  installPhase: null,
  error: null,
  downloadedBytes: null,
  totalBytes: null,
}
const local = { ...view, source: 'local', localCommit: 'b'.repeat(40), localAvailable: true }
const error = (status) => ({ status, json: { detail: '模拟操作未被接受' } })
const malformed = { status: 202, contentType: 'text/plain', body: 'invalid fixture response' }
const snapshot = (data, status = 200) => ({ status, json: { ...view, ...data } })
const queued = (cmd) =>
  snapshot({ operationId: cmd.operationId, state: 'queued', installPhase: 'queued' }, 202)
const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const at = (panel, text) => panel.getByText(text, { exact: true })
const tab = (panel, name) => panel.getByRole('tab', { name, exact: true }).click()
const absent = (locator) => locator.waitFor({ state: 'detached' })
const visible = (locator) => locator.waitFor({ state: 'visible' })
const start = (panel) => button(panel, '开始更新')

async function open({ page }, settings = true) {
  const title = settings ? '系统设置' : '版本信息'
  if (settings) await button(page, title).click()
  else await page.getByRole('button', { name: /^Codex RC v/ }).click()
  const panel = page.getByRole('dialog', { name: title, exact: true })
  if (settings) await tab(panel, '更新')
  await visible(panel.getByText(/^当前版本 v/))
  return panel
}

async function reader(d) {
  const info = await open(d, false)
  assert.equal(await button(info, '检查更新').count(), 0)
  assert.equal(await start(info).count(), 0)
  assert.equal(
    await info.getByRole('link', { name: /GitHub 仓库/ }).getAttribute('href'),
    'https://github.com/wanguo99/codex-rc',
  )
  await button(info, '关闭版本信息').click()
  const panel = await open(d)
  await visible(panel.getByRole('group', { name: '项目与反馈' }))
  for (const name of ['立即检查', '保存更新策略', '保存设置', '恢复默认', '开始更新'])
    assert.equal(await button(panel, name).count(), 0)
  await d.page.clock.fastForward(310000)
  assert.equal(d.calls, '')
}

async function offers(d) {
  const info = await open(d, false)
  await visible(info.getByText(/含预发布版 · aaaaaaaa.*尚未检查/))
  const portable = { ...view, managed: false, installable: false }
  d.post = (cmd) => snapshot({ ...portable, operationId: cmd.operationId, state: 'completed' }, 202)
  await button(info, '检查更新').click()
  const hint = '服务器尚未启用托管升级。'
  await visible(at(info, hint))
  assert.equal(await start(info).count(), 0)
  await button(info, '关闭版本信息').click()
  const panel = await open(d)
  await visible(at(panel, hint))
  assert.equal(await start(panel).count(), 0)
  assert.equal(await panel.getByText(/策略对整台服务器生效/).count(), 0)
  assert.ok(await panel.getByLabel('升级操作').locator('[value=auto]').isDisabled())
  await d.read(300000, snapshot({ ...local, configurable: false, installable: false }))
  await visible(at(panel, '请由服务所有者更新托管升级组件。'))
  await visible(panel.getByText(/自动检查 GitHub 和本地签名包.*策略对整台服务器生效/))
  await visible(panel.getByText(/本地构建 v0.1.0 · bbbbbbbb/))
  assert.equal(await at(panel, hint).count(), 0)
  for (const name of ['版本检测周期', '升级操作', '更新通道'])
    assert.equal(await panel.getByLabel(name).count(), 0)
  assert.equal(await button(panel, '保存更新策略').count(), 0)
  assert.ok(await button(panel, '立即检查').isEnabled())
}

async function checks(d) {
  const info = await open(d, false)
  await visible(info.getByText(/稳定版 · aaaaaaaa.*上次检查/))
  const date = await d.page.evaluate((sec) => new Date(sec * 1000).toLocaleString(), view.checkedAt)
  assert.ok((await info.innerText()).includes(date))
  const check = button(info, '检查更新')
  d.post = () => error(409)
  await check.click()
  await visible(info.getByRole('status').filter({ hasText: '模拟操作未被接受' }))
  assert.ok(await check.isEnabled())
  await d.page.clock.fastForward(501)
  assert.equal(d.calls, 'RC')
  for (const [i, response] of [error(503), malformed].entries()) {
    d.post = () => response
    await check.click()
    await visible(at(info, '正在核对检查结果…'))
    assert.ok(await check.isDisabled())
    assert.equal(await start(info).count(), 0)
    assert.equal(await info.getByText(/模拟操作未被接受/).count(), 0)
    const current = d.last().operationId
    assert.equal(d.last().target, null)
    await d.read(500, snapshot({ operationId: current, state: 'checking' }))
    await visible(at(info, '正在检查更新…'))
    const latest = i ? '0.3.0' : '0.2.0'
    await d.read(500, snapshot({ operationId: current, state: 'completed', latest }))
    await visible(info.getByRole('link', { name: '发现 v' + latest + ' · 更新说明 ↗' }))
    assert.ok(await check.isEnabled())
    assert.equal(await d.receipt(), null)
    assert.equal(await d.floating.count(), 0)
  }
}

async function policy(d) {
  const panel = await open(d)
  const period = panel.getByLabel('版本检测周期')
  const strategy = panel.getByLabel('升级操作')
  const accept = panel.getByRole('checkbox', { name: /允许服务器/ })
  const save = button(panel, '保存更新策略')
  const saved = at(panel, '更新策略已保存')
  const change = button(panel, '设置已变更，重新读取')
  const alert = panel.getByRole('alert').filter({ hasText: '模拟操作未被接受' })
  await period.selectOption('weekly')
  await strategy.selectOption('auto')
  await accept.check()
  await accept.uncheck()
  assert.ok(await save.isDisabled())
  await tab(panel, '外观')
  await tab(panel, '更新')
  assert.equal(await period.inputValue(), 'weekly')
  assert.equal(await strategy.inputValue(), 'auto')
  assert.ok(!(await accept.isChecked()))
  await accept.check()
  assert.equal(d.calls, 'R')
  const commit = (cmd) => snapshot({ ...cmd.settings, revision: cmd.operationId }, 202)
  d.post = commit
  await save.click()
  await visible(saved)
  assert.equal(d.last().settings.revision, null)
  assert.ok(d.last().settings.confirmAutomatic)
  const revision = d.last().operationId
  assert.ok(!(await accept.isChecked()))
  assert.ok(await save.isDisabled())
  await accept.check()
  assert.ok(await save.isEnabled())
  assert.ok(await saved.isVisible())
  assert.equal(d.calls, 'RS')
  d.post = () => error(409)
  await save.click()
  await visible(alert)
  assert.ok(await accept.isChecked())
  assert.equal(d.last().settings.revision, revision)
  assert.ok(d.last().settings.confirmAutomatic)
  d.oldSuccess = await saved.isVisible()
  await d.read(30000, snapshot({ period: 'monthly', strategy: 'auto', revision: peer }))
  await visible(change)
  assert.equal(await save.count(), 0)
  assert.equal(await saved.count(), 0)
  assert.equal(await period.inputValue(), 'weekly')
  assert.ok(await accept.isChecked())
  for (const item of [period, strategy, accept, panel.getByLabel('更新通道')])
    assert.ok(await item.isDisabled())
  await change.click()
  assert.equal(await period.inputValue(), 'monthly')
  assert.ok(await period.isEnabled())
  assert.ok(!(await accept.isChecked()))
  assert.ok(await save.isDisabled())
  assert.equal(await alert.count(), 0)
  assert.equal(d.calls, 'RSSR')
  d.post = commit
  await accept.check()
  await save.click()
  await visible(saved)
  assert.equal(d.last().settings.revision, peer)
  assert.equal(d.last().settings.period, 'monthly')
}

async function failed(d) {
  const panel = await open(d)
  d.post = () => error(503)
  await start(panel).click()
  const reconnect = '正在重新连接，核对更新进度…'
  await d.message(reconnect)
  const id = d.last().operationId
  assert.equal(d.last().target, local.localCommit)
  assert.equal(await d.receipt(), id)
  await d.read(500, error(503))
  await d.message(reconnect)
  assert.equal(await d.receipt(), id)
  await d.read(
    500,
    snapshot({
      ...local,
      operationId: id,
      state: 'downloading',
      installPhase: 'downloading',
      downloadedBytes: 1000000,
      totalBytes: 1000000,
    }),
  )
  await d.message('正在读取本地更新包')
  await visible(at(d.floating, '1.0 / 1.0 MB · 100%'))
  assert.equal(await d.meter.getAttribute('value'), '100')
  assert.equal(await d.receipt(), id)
  await d.minimize()
  await d.read(500, snapshot({ ...local, operationId: id, state: 'failed', error: '模拟安装终止' }))
  await d.message('升级失败')
  assert.equal(await d.meter.count(), 0)
  assert.equal(await d.receipt(), null)
  assert.equal(await at(panel, '模拟安装终止').count(), 0)
  await d.page.clock.fastForward(4999)
  await d.message('升级失败')
  await d.page.clock.fastForward(1)
  await absent(d.floating)
  assert.equal(await at(panel, '模拟安装终止').count(), 0)
}

async function restricted(d) {
  const panel = await open(d, false)
  d.post = () => malformed
  await start(panel).click()
  await d.message('正在重新连接，核对更新进度…')
  assert.equal(await d.page.evaluate((key) => Object.keys(sessionStorage).includes(key), key), false)
  const operationId = d.last().operationId
  await d.read(500, snapshot({ operationId, state: 'queued', installPhase: 'queued' }))
  await d.message('正在准备更新…')
  await d.minimize()
  await d.read(500, snapshot({ operationId, state: 'failed' }))
  await d.message('升级失败')
  assert.equal(await d.meter.count(), 0)
  const { reads, writes, clears } = await d.page.evaluate(() => window.fixtureStorage)
  assert.ok(reads && writes && clears)
}

async function replace(d) {
  const panel = await open(d)
  d.post = queued
  await start(panel).click()
  await d.message('正在准备更新…')
  assert.equal(await d.receipt(), d.last().operationId)
  const stage = { operationId: peer, state: 'verifying', installPhase: 'verifying' }
  await d.read(500, snapshot(stage))
  await d.message('正在校验更新包')
  assert.equal(await d.receipt(), peer)
  // A superseded operation's five-second dismiss must not hide the replacement.
  await d.read(500, snapshot(stage))
  await d.read(500, snapshot(stage))
  for (let i = 0; i < 4; i++) await d.read(1200, snapshot(stage))
  await d.message('正在校验更新包')
  assert.equal(await d.receipt(), peer)
  await d.read(1200, snapshot({ operationId: peer, state: 'completed' }))
  await d.message('升级成功')
  assert.equal(await d.receipt(), null)
}

async function unknown(d) {
  const panel = await open(d)
  d.post = queued
  await start(panel).click()
  await d.message('正在准备更新…')
  const operationId = d.last().operationId
  // Deliberately outside the current enum to exercise the display fallback.
  await d.read(500, snapshot({ operationId, state: 'switching', installPhase: 'fixture-future' }))
  await d.message('正在核对更新状态…')
  assert.equal(await d.meter.getAttribute('value'), null)
  assert.equal(await d.floating.locator('small').count(), 0)
  assert.equal(await d.receipt(), operationId)
  await d.read(500, snapshot({ operationId, state: 'switching' }))
  await d.message('正在安装并重启服务')
  await d.read(500, snapshot({ operationId, state: 'interrupted' }))
  await d.message('更新中断，请核对服务版本')
  assert.equal(await d.receipt(), null)
}

async function notice(d) {
  const panel = await open(d, false)
  const update = d.name === 'update'
  d.post = update ? () => error(503) : queued
  await start(panel).click()
  await d.message(update ? '正在重新连接，核对更新进度…' : '正在准备更新…')
  d.hold = true
  if (update) d.controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
  else await d.controls.eventSocket.close({ code: 1012 })
  const text = '正在重启服务，等待连接…'
  await d.message(text)
  const banner = d.page.locator('.service-notice')
  assert.equal(await banner.count(), 0)
  await d.minimize()
  await visible(banner)
  assert.equal(await banner.getAttribute('data-state'), d.name)
  await button(panel, '更新中').click()
  await d.message(text)
  await absent(banner)
  const operationId = d.last().operationId
  assert.equal(await d.receipt(), operationId)
  await d.read(500, snapshot({ operationId, state: 'failed' }))
  await d.message('升级失败')
  assert.equal(await d.receipt(), null)
  assert.equal(await d.meter.count(), 0)
  assert.equal(await banner.count(), 0)
}

// W24-662. Disconnect only the simulated event source. No update POST is
// accepted by this fixture, even after the workbench receives a new stream.
async function blockedWrite(d) {
  const panel = await open(d)
  const save = button(panel, '保存更新策略')
  const check = button(panel, '立即检查')
  const error = panel.getByRole('alert').filter({ hasText: '连接状态待核对' })
  const socket = d.controls.eventSocket
  await socket.close({ code: 1012 })
  await visible(d.page.locator('.service-notice[data-state="restart"]'))
  if (d.name === 'blocked-save') {
    await panel.getByLabel('版本检测周期').selectOption('weekly')
    await save.click()
    await visible(error)
    assert.equal(await panel.getByLabel('版本检测周期').inputValue(), 'weekly')
    assert.equal(await at(panel, '更新策略已保存').count(), 0)
  } else {
    await start(panel).click()
    await d.message('升级失败')
    assert.equal(await d.meter.count(), 0)
    assert.equal(await d.receipt(), null)
    await check.click()
    await visible(error)
    await absent(d.floating)
  }
  assert.equal(d.calls, 'R')
  await d.page.clock.fastForward(2000)
  await visible(d.page.locator('.service-notice[data-state="restored"]'))
  assert.notEqual(d.controls.eventSocket, socket)
  await d.page.clock.fastForward(2500)
  assert.equal(d.calls, 'R')
  assert.equal(await d.receipt(), null)
}

// Hold one intercepted request open. Release it only AFTER observing the UI
// deadline, so an aborted route cannot be mistaken for a client-side timeout.
async function delayedWrite(d) {
  const panel = await open(d)
  const check = d.name === 'late-check'
  const save = d.name === 'late-save'
  const sent = Promise.withResolvers()
  const control = button(panel, save ? '保存更新策略' : check ? '立即检查' : '开始更新')
  if (save) await panel.getByLabel('版本检测周期').selectOption('weekly')
  d.post = () => (route) => sent.resolve(route)
  await control.click()
  const route = await sent.promise
  const { operationId, settings } = d.last()
  try {
    await d.page.clock.fastForward(24999)
    if (save) {
      await d.page.clock.fastForward(2)
      assert.ok(await control.isDisabled())
      assert.equal(await panel.getByRole('alert').count(), 0)
      assert.equal(await at(panel, '更新策略已保存').count(), 0)
      await route.fulfill(snapshot({ ...settings, revision: operationId }, 202))
      await visible(at(panel, '更新策略已保存'))
      assert.ok(await control.isEnabled())
      return
    }
    if (check) {
      await visible(at(panel, '正在检查更新…'))
      assert.ok(await control.isDisabled())
    } else {
      await d.message('正在提交更新…')
      assert.equal(await d.receipt(), operationId)
    }
    await d.page.clock.fastForward(1)
    if (check) {
      await visible(at(panel, '正在核对检查结果…'))
      assert.ok(await control.isDisabled())
    } else {
      await d.message('正在重新连接，核对更新进度…')
      assert.equal(await d.receipt(), operationId)
    }
  } finally {
    if (!save) await route.abort().catch(() => {})
  }
  await d.read(500, snapshot({ operationId, state: 'completed', latest: '0.2.0' }))
  if (check) {
    await visible(panel.getByText(/发现新版 v0\.2\.0/))
    assert.ok(await control.isEnabled())
    assert.equal(await d.floating.count(), 0)
  } else await d.message('升级成功')
  assert.equal(await d.receipt(), null)
}

async function delayedRead(d) {
  const panel = await open(d)
  d.post = queued
  await start(panel).click()
  await d.message('正在准备更新…')
  const operationId = d.last().operationId
  const sent = Promise.withResolvers()
  await d.read(500, (route) => sent.resolve(route))
  const route = await sent.promise
  try {
    await d.page.clock.fastForward(24999)
    await d.message('正在准备更新…')
    assert.equal(d.calls, 'RIR')
    await d.page.clock.fastForward(1)
    await d.message('正在重新连接，核对更新进度…')
    assert.equal(await d.receipt(), operationId)
    assert.equal(d.calls, 'RIR')
  } finally {
    await route.abort().catch(() => {})
  }
  await d.read(500, snapshot({ operationId, state: 'completed' }))
  await d.message('升级成功')
  assert.equal(await d.receipt(), null)
}

const scenarios = {
  'blocked-save': blockedWrite,
  'blocked-actions': blockedWrite,
  'late-check': delayedWrite,
  'late-install': delayedWrite,
  'late-save': delayedWrite,
  'late-read': delayedRead,
  reader,
  offers,
  checks,
  policy,
  failed,
  restricted,
  replace,
  unknown,
  update: notice,
  restart: notice,
}

async function setup(d, ctx) {
  const { page, origin } = ctx
  assert.equal(new URL(origin).hostname, '127.0.0.1')
  assert.ok(!['7002', '8001'].includes(new URL(origin).port))
  page.setDefaultTimeout(4500)
  const url = origin + updates
  const floating = page.locator('.update-float')
  const meter = floating.locator('progress')
  const posts = []
  const message = (text) => visible(floating.getByRole('status').filter({ hasText: text }))
  const receipt = () => page.evaluate((key) => sessionStorage.getItem(key), key)
  const minimize = async () => {
    await button(floating, '收起更新进度').click()
    await absent(floating)
  }
  let next = snapshot(
    d.name === 'failed'
      ? local
      : d.name === 'offers'
        ? { channel: 'preview', checkedAt: null, latest: null, installable: false }
        : view,
  )
  const read = async (ms, response) => {
    assert.equal(next, null)
    next = response
    if (typeof response === 'function') return page.clock.fastForward(ms)
    const [result] = await Promise.all([
      page.waitForResponse((r) => r.url() === url && r.request().method() === 'GET'),
      page.clock.fastForward(ms),
    ])
    assert.equal(result.status(), response.status)
    await result.finished()
    await page.evaluate(() => 0)
  }
  Object.assign(d, {
    page,
    controls: ctx.controls,
    floating,
    meter,
    receipt,
    message,
    minimize,
    read,
    last: () => posts.at(-1),
  })
  let blocked = false
  page.on('pageerror', () => {
    blocked = true
  })
  await page.route('**/*', async (route) => {
    const req = route.request()
    if (new URL(req.url()).origin !== origin) {
      blocked = true
      return route.abort()
    }
    if (req.url() !== url) return route.fallback()
    try {
      assert.ok(req.headers()['x-rc-device'])
      if (req.method() === 'GET') {
        d.calls += 'R'
        assert.ok(next)
        const response = next
        next = null
        if (typeof response === 'function') return response(route)
        return await route.fulfill(response)
      }
      assert.equal(req.method(), 'POST')
      const cmd = req.postDataJSON()
      const code = { install: 'I', check: 'C', configure: 'S' }[cmd.action]
      assert.ok(code)
      d.calls += code
      assert.match(cmd.operationId, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
      assert.ok(!posts.some((p) => p.operationId === cmd.operationId))
      assert.equal(cmd.settings !== undefined, cmd.action === 'configure')
      if (cmd.action !== 'install') assert.equal(cmd.target, null)
      posts.push(cmd)
      const response = d.post(cmd)
      d.post = undefined
      if (typeof response === 'function') return response(route)
      return await route.fulfill(response)
    } catch {
      blocked = true
      return route.abort().catch(() => {})
    }
  })
  if (d.name === 'restricted')
    await page.addInitScript((key) => {
      const audit = (window.fixtureStorage = { reads: 0, writes: 0, clears: 0 })
      for (const [method, part] of [
        ['getItem', 'reads'],
        ['setItem', 'writes'],
        ['removeItem', 'clears'],
      ]) {
        const original = Storage.prototype[method]
        Storage.prototype[method] = function (k, ...args) {
          if (this === sessionStorage && k === key) {
            audit[part]++
            throw new Error('synthetic restricted storage')
          }
          return original.call(this, k, ...args)
        }
      }
    }, key)
  await page.clock.install()
  await page.clock.pauseAt(new Date(Date.now() + 60000))
  await loginWorkspace(ctx)
  // Finish workspace startup transitions before interacting with the rail.
  await page.clock.runFor(1000)
  const pin = button(page, '固定侧栏')
  if (await pin.isVisible()) await pin.click()
  await visible(page.getByRole('button', { name: /^Codex RC v/ }))
  assert.ok(ctx.controls.eventSocket)
  await scenarios[d.name](d)
  assert.ok(!blocked && !d.post && (d.name === 'reader' || !next))
}

for (const name of process.argv.slice(2)) {
  assert.ok(Object.hasOwn(scenarios, name))
  const d = { name, calls: '', oldSuccess: null }
  let line = null
  try {
    await withWorkspaceFixture((ctx) => setup(d, ctx), {
      updates: name === 'reader' ? undefined : [],
      holdVersions: () => !!d.hold,
    })
  } catch (e) {
    line = Number(e.stack?.match(/version_probe\.mjs:(\d+)/)?.[1] ?? 0)
    process.exitCode = 1
  }
  process.stdout.write(
    'PROBE ' + JSON.stringify({ name, calls: d.calls, oldSuccess: d.oldSuccess, line }) + '\n',
  )
}
