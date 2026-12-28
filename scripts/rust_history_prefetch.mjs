// Original workbench, real cursors. Only the synthetic SSH host delays its older turns.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'

const input = createInterface({ input: process.stdin, terminal: false })[Symbol.asyncIterator]()
const next = async () => JSON.parse((await input.next()).value)
const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
let stage = 'launch'

async function signal(action) {
  process.stdout.write(action + '\n')
  assert.equal(await next(), action === 'wait' ? 'held' : 'released')
}

async function exercise(browser, { url, target, password, thread, other, scenario }) {
  const origin = new URL(url)
  assert.ok(url === origin.origin && origin.protocol === 'https:' && origin.hostname === '127.0.0.1')
  assert.ok(Number(origin.port) > 1023 && origin.port !== '7002')
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const base = '/api/v2/targets/' + target
  const path = (id) => base + '/threads/' + id
  const endpoint = path(thread) + '/transcript'
  const settings = [base + '/preferences', path(thread) + '/reading', path(other) + '/reading']
  let blocked = false,
    logins = 0,
    replacements = 0
  const reads = []
  await ctx.routeWebSocket(
    (dest) => dest.href !== 'wss://' + origin.host + '/api/v2/events',
    (ws) => {
      blocked = true
      return ws.close()
    },
  )
  await ctx.route('**/*', (route) => {
    const req = route.request()
    const dest = new URL(req.url())
    const p = dest.pathname
    if (dest.origin === url) {
      if (req.method() === 'GET') {
        if (p.endsWith('/transcript')) {
          if (dest.searchParams.get('archived') !== 'false') blocked = true
          if (p === endpoint) reads.push(dest.searchParams.get('cursor'))
          else if (p === path(other) + '/transcript') replacements++
          else blocked = true
        }
        return route.continue()
      }
      if (req.method() === 'POST' && p === '/api/v2/auth/login' && ++logins === 1) return route.continue()
      if (req.method() === 'PATCH' && settings.includes(p)) return route.continue()
    }
    blocked = true
    return route.abort()
  })
  const page = await ctx.newPage()
  page.setDefaultTimeout(11000)
  const pane = page.locator('.transcript')
  const row = (n, i) => pane.getByText('Turn ' + n + ' row ' + i, { exact: true })
  const older = pane.getByRole('button', { name: '加载更早消息', exact: true })
  const enabled = () => older.and(page.locator(':enabled')).waitFor()
  const select = (name) => page.locator('.thread-list .thread-row').filter({ hasText: name }).first().click()
  const response = () => page.waitForResponse((r) => new URL(r.url()).pathname === endpoint)
  const paint = () =>
    page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  const move = async (y) => {
    await pane.evaluate((el, top) => {
      el.scrollTop = top
    }, y)
    await paint()
  }
  const manual = async () => {
    // Preserve the viewport so Playwright cannot trigger the top-edge path
    // by scrolling this offscreen button into view before activation.
    await older.evaluate((el) => el.focus({ preventScroll: true }))
    await older.press('Enter')
  }
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  stage = 'opening turn'
  const [initial] = await Promise.all([response(), select('Live fixture')])
  const first = await initial.json()
  assert.equal(first.turns.length, 1)
  assert.equal(first.turns[0].id, 'turn-0')
  assert.ok(first.nextCursor)
  const newest = row(0, scenario === 'partial' ? 30 : 14)
  await newest.waitFor()
  await page.waitForFunction(() => document.querySelector('.transcript')?.scrollTop > 300)
  await paint()
  const original = await newest.elementHandle()

  if (scenario === 'partial') {
    stage = 'partial turn does not prefetch'
    assert.equal(first.turns[0].items.length, 30)
    assert.ok(!first.prefetchOlder)
    await enabled()
    await paint()
    assert.deepEqual(reads, [null])
    assert.equal(await row(0, 0).count(), 0)
    const [continued] = await Promise.all([response(), manual()])
    const second = await continued.json()
    assert.ok(second.nextCursor && second.nextCursor !== first.nextCursor && !second.prefetchOlder)
    await row(0, 0).waitFor()
    await enabled()
    await paint()
    assert.deepEqual(reads, [null, first.nextCursor])
    assert.equal(await row(1, 0).count(), 0)
    for (let i = 0; i <= 30; i++) assert.equal(await row(0, i).count(), 1)
    stage = 'explicit navigation after completing a partial turn'
    await manual()
    await row(1, 0).waitFor()
    await older.waitFor({ state: 'detached' })
    assert.deepEqual(reads, [null, first.nextCursor, second.nextCursor])
  } else {
    stage = 'first paint before prefetch reply'
    assert.equal(first.prefetchOlder, true)
    await signal('wait')
    assert.ok(await older.isDisabled())
    assert.equal(await row(1, 0).count(), 0)
    assert.deepEqual(reads, [null, first.nextCursor])
    assert.ok(
      await newest.evaluate((el) => {
        const parent = el.closest('.transcript').getBoundingClientRect()
        const box = el.getBoundingClientRect()
        return box.top < parent.bottom && box.bottom > parent.top
      }),
    )
    if (scenario === 'switch') {
      stage = 'switch cancels suspended prefetch'
      const aborted = page.waitForEvent('requestfailed', {
        predicate: (req) => new URL(req.url()).pathname === endpoint,
      })
      await select('History fixture')
      assert.equal((await aborted).failure().errorText, 'net::ERR_ABORTED')
      await signal('release')
      await pane.getByText('Other saved thread', { exact: true }).waitFor()
      await paint()
      assert.equal(await row(1, 0).count(), 0)
      assert.equal(await newest.count(), 0)
      assert.deepEqual(reads, [null, first.nextCursor])
    } else if (scenario === 'failed') {
      stage = 'failed prefetch remains manual'
      const [error] = await Promise.all([response(), signal('release')])
      assert.equal(error.status(), 503)
      await page.getByText(/更早记录暂未加载/).waitFor()
      await enabled()
      await move(0)
      assert.deepEqual(reads, [null, first.nextCursor])
      assert.ok(await newest.isVisible())
      const retry = page.getByRole('button', { name: '重试读取', exact: true })
      await retry.click()
      await row(2, 0).waitFor()
      await retry.waitFor({ state: 'detached' })
      assert.deepEqual(reads, [null, first.nextCursor, first.nextCursor])
    } else {
      stage = 'exactly one automatic continuation'
      const [prefetched] = await Promise.all([response(), signal('release')])
      const second = await prefetched.json()
      assert.ok(second.nextCursor && !second.prefetchOlder)
      await row(2, 2).waitFor()
      await enabled()
      await paint()
      stage = 'stop at 40 pixels'
      await move(72)
      await move(40)
      assert.equal(await pane.evaluate((el) => el.scrollTop), 40)
      assert.deepEqual(reads, [null, first.nextCursor])
      stage = 'cross 39 pixels and coalesce busy requests'
      await move(39)
      await signal('wait')
      await move(32)
      await move(28)
      assert.deepEqual(reads, [null, first.nextCursor, second.nextCursor])
      const marker = row(2, 2)
      const offset = () =>
        marker.evaluate(
          (el) => el.getBoundingClientRect().top - el.closest('.transcript').getBoundingClientRect().top,
        )
      const before = await offset()
      assert.ok(before > 0 && before < (await pane.evaluate((el) => el.clientHeight)))
      stage = 'preserve visible anchor across prepend'
      const [continued] = await Promise.all([response(), signal('release')])
      const third = await continued.json()
      assert.ok(third.nextCursor && third.nextCursor !== second.nextCursor)
      await row(4, 0).waitFor()
      await enabled()
      await paint()
      assert.ok(Math.abs((await offset()) - before) < 3)
      assert.equal(reads.length, 3)
      stage = 'manual continuation'
      await manual()
      await row(5, 0).waitFor()
      await older.waitFor({ state: 'detached' })
      await paint()
      assert.deepEqual(reads, [null, first.nextCursor, second.nextCursor, third.nextCursor])
      assert.ok(Math.abs((await offset()) - before) < 3)
    }
  }
  stage = 'isolated read-only client'
  assert.equal(await original.evaluate((el) => el.isConnected), scenario !== 'switch')
  assert.equal(replacements, scenario === 'switch' ? 1 : 0)
  assert.equal(logins, 1)
  assert.equal(blocked, false)
}

let browser
try {
  const config = await next()
  browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  await exercise(browser, config)
} catch {
  console.error('Chromium prefetch failed at ' + stage)
  process.exitCode = 1
} finally {
  await browser?.close()
  process.stdin.destroy()
}
