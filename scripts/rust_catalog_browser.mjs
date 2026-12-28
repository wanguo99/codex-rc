import assert from 'node:assert/strict'
import { access, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { json } from 'node:stream/consumers'
import { setTimeout as delay } from 'node:timers/promises'
import { sessionFilter } from '../frontend/tests/session-filter.mjs'

let stage = 'input'
const orderPath = '/api/v2/session-order'
const records = []

async function record(method, path, response) {
  assert.equal(response.headers()['x-rc-stub'] === 'true', false)
  records.push([method, path, response.status(), await response.text()])
}

async function until(check) {
  const end = Date.now() + 10000
  while (!(await check())) {
    if (Date.now() > end) throw Error('timeout')
    await delay(35)
  }
}
async function login(browser, config, handle, mobile = false, observe = () => {}) {
  const { url, password } = config
  const { origin, host } = new URL(url)
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 860 },
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  let blocked = false
  await context.route('**/*', async (route) => {
    const req = route.request()
    const target = new URL(req.url())
    if (
      target.origin !== origin ||
      !(
        req.method() === 'GET' ||
        (req.method() === 'POST' && target.pathname === '/api/v2/auth/login') ||
        (config.case !== 'foreground' && req.method() === 'PATCH' && target.pathname === orderPath)
      )
    ) {
      blocked = true
      return route.abort()
    }
    if (handle && (await handle(route, target.pathname))) return
    return route.continue()
  })
  await context.routeWebSocket(
    (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
    (ws) => {
      blocked = true
      return ws.close()
    },
  )
  observe(page)
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  return { page, clean: () => assert.equal(blocked, false) }
}

async function names(page, expected, sort = 'manual') {
  await page.waitForFunction(
    ([expected, sort]) => {
      const rows = document.querySelectorAll('.thread-list .thread-entry .session-title-text')
      return (
        document.querySelector('select[aria-label="会话排序"]')?.value === sort &&
        rows.length === expected.length &&
        expected.every((name, index) => rows[index].textContent.trim() === name)
      )
    },
    [expected, sort],
  )
}

async function move(page, config, positions, status, mobile = false) {
  const rows = page.locator('.thread-list .thread-row.row-reorderable')
  await rows.nth(1).waitFor()
  const first = positions.length - 1
  const [response] = await Promise.all([
    page.waitForResponse(config.url + orderPath),
    mobile ? rows.nth(first).dragTo(rows.nth(first + 1)) : rows.nth(first).press('ArrowDown'),
  ])
  assert.equal(response.status(), status)
  assert.equal(response.request().method(), 'PATCH')
  const { pinned, targets } = response.request().postDataJSON()
  assert.equal(pinned, false)
  assert.equal(targets.length, positions.length)
  for (const [i, pos] of positions.entries()) {
    const { targetId, epoch, revision, scope } = config.prefs[i]
    assert.deepEqual(
      targets.find((t) => t.targetId === targetId),
      { targetId, connectionEpoch: epoch, revision, scope, positions: pos },
    )
  }
  if (status === 200) {
    if (!config.candidate) await record('PATCH', orderPath, response)
    const result = await response.json()
    assert.equal(result.length, positions.length)
    for (const [index, pref] of config.prefs.slice(0, positions.length).entries()) {
      const saved = result.find((v) => v.targetId === pref.targetId)
      assert.equal(saved.revision, pref.revision + 1)
      assert.equal(saved.scope, pref.scope)
      assert.equal(saved.epoch, pref.epoch)
      assert.equal(saved.writable, true)
      config.prefs[index] = saved
    }
  }
}

async function order(browser, config, synthetic = false) {
  const { active, saved, prefs } = config
  let calls = 0
  const rereads = new Set()
  const { page, clean } = await login(browser, config, async (route, path) => {
    if (calls && path.endsWith('/preferences')) rereads.add(path)
    if (path !== orderPath) return false
    rereads.clear()
    calls++
    if (!synthetic) return false
    // H114 only. Never intercept the preference reads, catalog or event stream.
    const result = route
      .request()
      .postDataJSON()
      .targets.map(({ targetId, positions }) => {
        const current = prefs.find((p) => p.targetId === targetId)
        // A filtered write reuses this target's existing global slots (0,2).
        const slots = Object.values(current.manualRanks ?? {}).sort((a, b) => a - b)
        return {
          ...current,
          revision: current.revision + 1,
          manualRanks: Object.fromEntries(
            Object.entries(positions).map(([id, index]) => [id, slots[index] ?? index]),
          ),
          data: {
            ...current.data,
            manualOrder: Object.keys(positions).sort((a, b) => positions[a] - positions[b]),
          },
        }
      })
    await route.fulfill({ json: result })
    return true
  })
  const baseline = ['alpha', 'gamma', 'beta']
  stage = 'initial catalog'
  await names(page, baseline, 'recent')
  const reject = config.candidate && !synthetic
  const status = reject ? 405 : 200
  stage = 'cross-target order'
  await move(page, config, [{ [active]: 0, [saved]: 2 }, { [saved]: 1 }], status)
  stage = 'cross-target result'
  if (reject) await until(() => rereads.size === 2)
  const mode = reject ? 'recent' : 'manual'
  await names(page, reject ? baseline : ['alpha', 'beta', 'gamma'], mode)
  const filter = sessionFilter(page, 'device')
  stage = 'filter one target'
  await filter.selectOption(prefs[0].targetId)
  await names(page, ['alpha', 'gamma'], mode)
  stage = 'single-target order'
  await move(page, config, [{ [active]: 1, [saved]: 0 }], status)
  stage = 'single-target result'
  if (reject) await until(() => rereads.size === 1)
  await names(page, reject ? ['alpha', 'gamma'] : ['gamma', 'alpha'], mode)
  stage = 'restore hidden device and reload'
  if (!reject) {
    assert.deepEqual(prefs[0].manualRanks, { [saved]: 0, [active]: 2 })
    assert.equal(prefs[1].revision, 1)
    assert.deepEqual(prefs[1].manualRanks, { [saved]: 1 })
  }
  await filter.selectOption('')
  const visible = ['gamma', 'beta', 'alpha']
  await names(page, reject ? baseline : visible, mode)
  await page.reload()
  // Reopen against actual H073. A synthetic H114 success cannot persist any ranks.
  await names(page, config.candidate ? baseline : visible, mode)
  assert.equal(calls, 2)
  clean()
  await page.context().close()
  console.error(
    'H114 ' +
      (synthetic
        ? 'synthetic 200 (UI only)'
        : reject
          ? 'real 405 rollback (persistence unavailable)'
          : 'real 200'),
  )
}

// F09-078. The receiving browser keeps its own sort selector. Require both
// the real revision event and the matching readback before toggling the selector.
async function sync(browser, config) {
  const { active, saved, prefs, candidate } = config
  const writes = []
  async function device(mobile) {
    const hints = new Map(),
      reads = new Map()
    const client = await login(
      browser,
      config,
      async (_route, path) => {
        if (path === orderPath) writes.push(mobile)
        return false
      },
      mobile,
      (page) => {
        page.on('websocket', (ws) =>
          ws.on('framereceived', ({ payload }) => {
            const msg = JSON.parse(payload)
            if (msg.type !== 'targets.changed' || msg.schemaVersion !== 2) return
            for (const [id, v] of Object.entries(msg.targets)) {
              if (prefs.some((p) => p.targetId === id && p.epoch === v.epoch))
                hints.set(id, v.preferencesRevision)
            }
          }),
        )
        page.on('response', async (response) => {
          if (!new URL(response.url()).pathname.endsWith('/preferences') || response.status() !== 200) return
          const data = await response.json().catch(() => null)
          if (
            data &&
            prefs.some(
              (p) => p.targetId === data.targetId && p.scope === data.scope && p.epoch === data.epoch,
            )
          ) {
            reads.set(data.targetId, data)
          }
        })
      },
    )
    return {
      ...client,
      async revision(n) {
        await until(() =>
          prefs.every((p) => hints.get(p.targetId) === n && reads.get(p.targetId)?.revision === n),
        )
        for (const p of prefs) assert.deepEqual(reads.get(p.targetId).manualRanks, p.manualRanks)
      },
    }
  }
  const desktop = await device(false),
    phone = await device(true)
  const both = [desktop, phone]
  const together = (rows, mode) => Promise.all(both.map((d) => names(d.page, rows, mode)))
  const reload = () => Promise.all(both.map((d) => d.page.reload()))
  const baseline = ['alpha', 'gamma', 'beta'],
    changed = ['alpha', 'beta', 'gamma']
  stage = 'independent devices'
  await together(baseline, 'recent')
  stage = 'mobile cross-target drag'
  await move(phone.page, config, [{ [active]: 0, [saved]: 2 }, { [saved]: 1 }], candidate ? 405 : 200, true)
  const sort = desktop.page.getByLabel('会话排序', { exact: true })
  if (candidate) {
    stage = 'unavailable H114 cannot synchronize or persist'
    await together(baseline, 'recent')
    await sort.selectOption('manual')
    await names(desktop.page, baseline)
    await reload()
    await names(desktop.page, baseline)
    await names(phone.page, baseline, 'recent')
    assert.deepEqual(writes, [true])
    console.error('F09-078 blocked: mobile H114 real 405, independent display modes only')
  } else {
    stage = 'desktop revision and H073'
    await desktop.revision(1)
    await names(phone.page, changed)
    await names(desktop.page, baseline, 'recent')
    await sort.selectOption('manual')
    await together(changed)
    await reload()
    await together(changed)
    stage = 'desktop reverse move'
    await move(desktop.page, config, [{ [active]: 0, [saved]: 1 }, { [saved]: 2 }], 200)
    stage = 'mobile revision and H073'
    await phone.revision(2)
    await together(baseline)
    await reload()
    await together(baseline)
    assert.deepEqual(writes, [true, false])
    console.error('F09-078 real H114, targets.changed, H073 and reload in both directions')
  }
  for (const device of both) device.clean()
}

async function foreground(browser, config) {
  let phase = 'initial',
    changed = 0,
    control = false,
    catalog = false
  const pending = new Set(),
    ping = [],
    pong = []
  const [selected] = config.prefs
  const path = '/api/v2/targets/' + selected.targetId + '/threads/' + config.active + '/control'
  let release
  const gate = new Promise((resolve) => {
    release = resolve
  })
  let hiddenReads = 0
  const { page, clean } = await login(
    browser,
    config,
    async (route, target) => {
      const isPending = target.endsWith('/pending')
      const isCatalog = target.endsWith('/threads')
      if (target !== path && !isPending && !isCatalog) return false
      if (phase === 'hidden') hiddenReads++
      if (phase !== 'foreground') return false
      const response = await route.fetch({ maxRedirects: 0 })
      assert.equal(response.status(), 200)
      const data = await response.json()
      if (target === path) {
        await record('GET', target, response)
        assert.equal(data.epoch, selected.epoch)
        assert.equal(data.thread.id, config.active)
        assert.equal(data.thread.attached, true)
        assert.equal(data.thread.canSend, true)
        control = true
        await gate
      } else if (isPending) {
        assert.ok(config.prefs.some((p) => p.targetId === data.targetId && p.epoch === data.epoch))
        await record('GET', target, response)
        pending.add(data.targetId)
      } else catalog = true
      await route.fulfill({ response }).catch(() => {})
      return true
    },
    false,
    (page) => {
      page.on('websocket', (ws) => {
        ws.on('framesent', ({ payload }) => {
          const msg = JSON.parse(payload)
          if (msg.type === 'workbench.ping') ping.push(msg.sequence)
        })
        ws.on('framereceived', ({ payload }) => {
          const msg = JSON.parse(payload)
          if (msg.type === 'workbench.pong' && msg.schemaVersion === 2) pong.push(msg.sequence)
          if (msg.type === 'targets.changed' && phase === 'hidden') changed++
        })
      })
    },
  )
  const visible = (show) =>
    page.evaluate((show) => {
      Object.defineProperty(document, 'visibilityState', {
        value: show ? 'visible' : 'hidden',
        configurable: true,
      })
      document.dispatchEvent(new Event('visibilitychange'))
      if (show) {
        window.dispatchEvent(new Event('online'))
        window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
      }
    }, show)
  try {
    stage = 'loaded selection'
    await page.locator('.thread-list .thread-row').filter({ hasText: 'alpha' }).first().click()
    const draft = '未发送的测试草稿'
    const input = page.getByLabel('会话消息输入')
    await input.fill(draft)
    const enabled = page.locator('button.send:enabled')
    stage = 'verified initial control'
    await enabled.waitFor()
    await delay(500)
    await visible(false)
    phase = 'hidden'
    stage = 'hidden native updates'
    await writeFile(join(tmpdir(), 'catalog-hidden'), '', { flag: 'wx' })
    await until(() =>
      access(join(tmpdir(), 'catalog-ready')).then(
        () => true,
        () => false,
      ),
    )
    await until(() => changed >= 2)
    assert.equal(hiddenReads, 0)
    phase = 'foreground'
    stage = 'foreground ping/pong'
    await visible(true)
    await until(() => ping.length && pong.length)
    assert.ok(Number.isSafeInteger(ping[0]))
    assert.deepEqual(pong, ping)
    assert.equal(ping.length, 1)
    stage = 'fresh control'
    await until(() => control)
    stage = 'pending in both environments'
    await until(() => pending.size === 2)
    stage = 'missed catalog refresh'
    await until(() => catalog)
    assert.equal(await enabled.count(), 0)
    assert.equal(await input.inputValue(), draft)
    stage = 'revalidated input'
    release()
    await enabled.waitFor()
    assert.equal(await input.inputValue(), draft)
    stage = 'no unexpected writes'
    clean()
  } finally {
    release()
    await page.context().close()
  }
}

async function probe() {
  const config = await json(process.stdin)
  assert.match(config.url, /^https:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/)
  const { port } = new URL(config.url)
  assert.ok(Number(port) >= 1024 && port !== '7002')
  const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    if (config.case === 'sync') return await sync(browser, config)
    if (config.case === 'foreground') return await foreground(browser, config)
    await order(browser, config)
    if (config.candidate) await order(browser, config, true)
  } finally {
    await browser.close()
  }
}
probe()
  .then(() => process.stdout.write(JSON.stringify(records)))
  .catch(() => {
    console.error('Catalog browser failed at ' + stage)
    process.exitCode = 1
  })
