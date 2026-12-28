// Search a dormant thread. Playwright observes the original workbench and real server replies.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { json } from 'node:stream/consumers'
import { openSessionActions } from '../frontend/tests/session-inspection.mjs'

const button = (area, name) => area.getByRole('button', { name, exact: true })
const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
let stage = 'input'

async function exercise(browser, { url, password, target, thread, source }) {
  const origin = new URL(url)
  assert.equal(url, origin.origin)
  assert.equal(origin.protocol, 'https:')
  assert.equal(origin.hostname, '127.0.0.1')
  assert.ok(Number(origin.port) > 1023 && origin.port !== '7002')
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const page = await ctx.newPage()
  page.setDefaultTimeout(12000)
  const base = '/api/v2/targets/' + target
  const path = base + '/threads/' + thread
  const search = path + '/history-search'
  const item = path + '/items/hit'
  const transcript = path + '/transcript'
  const reading = path + '/reading'
  const reads = [],
    offsets = []
  let blocked = false,
    writes = 0,
    searches = 0,
    logins = 0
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
        if (p.endsWith('/transcript')) reads.push(p)
        if (p.includes('/items/')) {
          const params = dest.searchParams
          if (
            p !== item ||
            params.get('turnId') !== 'head' ||
            params.get('field') !== 'text' ||
            params.get('archived') !== 'false' ||
            params.has('images')
          )
            blocked = true
          offsets.push(params.get('offset'))
        }
        return route.continue()
      }
      if (req.method() === 'POST' && p === '/api/v2/auth/login' && ++logins === 1) return route.continue()
      if (req.method() === 'POST' && p === search && ++searches === 1) return route.continue()
      if (req.method() === 'PATCH' && p === reading) {
        writes++
        return route.continue()
      }
      if (req.method() === 'PATCH' && p === base + '/preferences') return route.continue()
    }
    blocked = true
    return route.abort()
  })
  const receive = (path, method = 'GET') =>
    page.waitForResponse((r) => new URL(r.url()).pathname === path && r.request().method() === method)
  stage = 'login'
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  stage = 'open saved thread'
  const [opened] = await Promise.all([
    receive(transcript),
    page.locator('.thread-list .thread-row').filter({ hasText: 'Live fixture' }).first().click(),
  ])
  const snapshot = await opened.json()
  const shown = snapshot.turns[0].items[0]
  assert.equal(shown.id, 'hit')
  assert.ok(shown.truncatedText && source.startsWith(shown.text) && !shown.text.includes('needle'))
  stage = 'scroll and save initial bookmark'
  const pane = page.locator('.transcript')
  const message = pane.locator('[data-message-key]')
  await message.waitFor()
  const original = await message.elementHandle()
  const position = () => pane.evaluate((el) => el.scrollTop)
  await pane.hover()
  const [saved] = await Promise.all([receive(reading, 'PATCH'), page.mouse.wheel(0, -680)])
  const { mark, revision } = await saved.json()
  assert.ok(mark?.turn === 'head' && mark.item === 'hit')
  const top = await position()
  assert.ok(top > 0 && (await pane.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop > 500)))
  const persisted = writes
  stage = 'find a match outside the chat preview'
  await button(await openSessionActions(page), '查找消息').click()
  await page.getByLabel('查找已加载消息').fill('needle')
  await page.locator('.message-search').getByText('无匹配', { exact: true }).waitFor()
  await button(page, '搜索更早历史').click()
  const panel = page.getByRole('dialog', { name: '搜索会话历史' })
  const [found] = await Promise.all([receive(search, 'POST'), button(panel, '开始搜索').click()])
  const { matches } = await found.json()
  assert.equal(matches.length, 1)
  assert.ok(
    matches[0].turnId === 'head' && matches[0].itemId === 'hit' && matches[0].excerpt.includes('needle'),
  )
  assert.ok(await button(panel, '当前聊天页无此匹配').isDisabled())
  const preview = panel.locator('.history-search-preview')
  const more = button(preview, '加载更多原文')
  const text = preview.locator('pre')
  const characters = Array.from(source)
  for (const offset of [0, 30000, 60000]) {
    stage = 'read detail at ' + offset
    const trigger = offset ? more : button(panel, '查看原消息')
    const [res] = await Promise.all([receive(item), trigger.click()])
    assert.equal(res.status(), 200)
    assert.ok(!res.headers()['x-rc-stub'])
    const part = await res.json()
    const end = offset + 30000
    assert.equal(part.totalLength, characters.length)
    assert.equal(part.nextOffset, end < characters.length ? end : null)
    assert.equal(part.text, characters.slice(offset, end).join(''))
    const accumulated = characters.slice(0, end).join('')
    await text.waitFor()
    await page.waitForFunction(({ element, length }) => element.textContent.length === length, {
      element: await text.elementHandle(),
      length: accumulated.length,
    })
    assert.equal(await text.textContent(), accumulated)
  }
  stage = 'close independent preview'
  assert.equal(await more.count(), 0)
  await button(preview, '关闭').click()
  await preview.waitFor({ state: 'detached' })
  await button(panel, '关闭历史搜索').click()
  await panel.waitFor({ state: 'detached' })
  await button(page, '关闭消息查找').click()
  await page.locator('.message-search').waitFor({ state: 'detached' })
  stage = 'same reading window'
  await message.waitFor()
  assert.ok(await original.evaluate((el) => el.isConnected && !el.textContent.includes('needle')))
  assert.ok(Math.abs((await position()) - top) < 3)
  assert.deepEqual(reads, [transcript])
  assert.equal(writes, persisted)
  assert.deepEqual(offsets, ['0', '30000', '60000'])
  assert.equal(searches, 1)
  assert.equal(logins, 1)
  assert.equal(blocked, false)
  process.stdout.write(JSON.stringify({ revision, mark }))
}

let browser
try {
  const config = await json(process.stdin)
  stage = 'launch'
  browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  await exercise(browser, config)
} catch {
  console.error('Chromium reader failure at ' + stage)
  process.exitCode = 1
} finally {
  await browser?.close()
}
