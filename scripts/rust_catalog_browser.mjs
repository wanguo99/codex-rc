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
  let rereads = new Set()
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
        return {
          ...current,
          revision: current.revision + 1,
          manualRanks: positions,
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
  assert.equal(calls, 2)
  clean()
  await page.context().close()
  console.log(
    'H114 ' +
      (synthetic
        ? 'synthetic 200 (UI only)'
        : reject
          ? 'real 405 rollback (persistence unavailable)'
          : 'real 200'),
  )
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
        assert.equal(data.epoch, selected.epoch)
        assert.equal(data.thread.id, config.active)
        assert.equal(data.thread.attached, true)
        assert.equal(data.thread.canSend, true)
        control = true
        await gate
      } else if (isPending) {
        assert.ok(config.prefs.some((p) => p.targetId === data.targetId && p.epoch === data.epoch))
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
    if (config.case === 'foreground') return await foreground(browser, config)
    await order(browser, config)
    if (config.candidate) await order(browser, config, true)
  } finally {
    await browser.close()
  }
}
probe().catch(() => {
  console.error('Catalog browser failed at ' + stage)
  process.exitCode = 1
})
