// Dedicated 6cf115d1 probes. Only the selected build's loopback workspace
// fixture is accepted. No origin, credentials or native target arguments.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const { values } = parseArgs({ options: { frontend: { type: 'string' } } })
assert.ok(values.frontend)
const load = (name) => import(pathToFileURL(resolve(values.frontend, 'tests', name + '.mjs')).href)
const { engine } = await load('fixture-browser')
const { withWorkspaceFixture, lastSessionTap } = await load('workspace/fixture')
const { loginWorkspace } = await load('workspace/login')
const emit = (probe, result) => console.log(JSON.stringify({ engine, probe, ...result }))

function observeReads() {
  const fetch = window.fetch.bind(window)
  const trace = (window.prefTrace = { east: [], west: [] })
  window.fetch = async (input, init) => {
    const path = new URL(input instanceof Request ? input.url : input, location.href).pathname
    const target = path.match(/^\/api\/v2\/targets\/(east|west)\/preferences$/)?.[1]
    if (!target || (init?.method ?? input.method ?? 'GET') !== 'GET') return fetch(input, init)
    const sample = { at: performance.now() }
    trace[target].push(sample)
    const signal = init?.signal ?? input.signal
    signal.addEventListener('abort', () => (sample.aborted = performance.now()), { once: true })
    const response = await fetch(input, init)
    sample.status = response.status
    return response
  }
}

function watchWrites(ctx) {
  const attempts = []
  ctx.page.on('request', (req) => {
    const path = new URL(req.url()).pathname
    if (
      req.method() !== 'GET' &&
      /\/(preferences|session-order|reading|messages|interrupt|interactions)(\/|$)/.test(path)
    )
      attempts.push(req.method() + ' ' + path.split('/').at(-1))
  })
  return () => {
    assert.deepEqual(attempts, [])
    for (const field of [
      'preferenceWrites',
      'sessionOrderWrites',
      'interactionWrites',
      'windowWrites',
      'commandWrites',
      'lifecycleWrites',
    ])
      assert.equal(ctx[field].length, 0, field)
    return attempts.length
  }
}

async function slowReads(ctx) {
  const { page, versions, preferences, a, b, sessionRow, controls } = ctx
  ctx.updateAttention(false, undefined, false)
  page.setDefaultTimeout(5000)
  versions.east.preferencesRevision = versions.west.preferencesRevision = 1
  preferences.east.data.pins = [a.id]
  preferences.west.data.pins = [b.id]
  const writes = watchWrites(ctx)
  const requests = { east: 0, west: 0 }
  const release = Promise.withResolvers()
  const late = Promise.withResolvers()
  await page.addInitScript(observeReads)
  await page.route('**/targets/*/preferences', async (route) => {
    const request = route.request()
    if (request.method() !== 'GET') return route.fallback()
    const target = new URL(request.url()).pathname.split('/')[4]
    const n = ++requests[target]
    if (target === 'east' && n === 2) await release.promise
    else if (target === 'east' || n > 1) await late.promise
    await route.fallback()
  })
  try {
    await loginWorkspace(ctx)
    const east = sessionRow('项目 A')
    const west = sessionRow('项目 B')
    const pin = (row) => row.getByTitle('已置顶')
    const errors = page.getByRole('status').filter({ hasText: '会话偏好读取超时' })
    await pin(west).waitFor()
    const row = await east.locator('.thread-row').elementHandle()
    const firstVisible = await page.evaluate(() => performance.now() - window.prefTrace.east[0].at)
    assert.equal(await pin(east).count(), 0)
    assert.deepEqual(requests, { east: 1, west: 1 })
    await west.locator('.thread-row').click()
    await controls.waitForLiveSelection('west', b.id)
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await page.evaluate(() => window.prefTrace.east[0].aborted), undefined)
    // A later west revision stalls twice while its confirmed pin stays visible.
    versions.west.revision++
    versions.west.preferencesRevision++
    preferences.west.data.pins = []
    ctx.publish()
    await page.waitForFunction(() => window.prefTrace.west.length === 2, null, { timeout: 12000 })
    await page.waitForFunction(
      () => window.prefTrace.east.length === 2 && window.prefTrace.west.length === 3,
      null,
      { timeout: 24000 },
    )
    assert.equal(await errors.count(), 0)
    assert.ok(await row.evaluate((el) => el.isConnected))
    assert.ok(await east.isVisible())
    assert.ok(await pin(west).isVisible())
    assert.equal(await pin(east).count(), 0)
    release.resolve()
    await pin(east).waitFor()
    await errors.waitFor({ timeout: 21000 })
    assert.deepEqual(await errors.allTextContents(), ['west · 会话偏好读取超时'])
    late.resolve()
    ctx.publish()
    // Cross another full retry interval, retaining real polling and timers.
    await page.waitForTimeout(2250)
    assert.deepEqual(requests, { east: 2, west: 3 })
    assert.ok(await pin(east).isVisible())
    assert.ok(await pin(west).isVisible())
    const timeoutNotices = await errors.count()
    assert.equal(timeoutNotices, 1)
    const confirmedPins = (await pin(east).count()) + (await pin(west).count())
    assert.equal(confirmedPins, 2)
    const trace = await page.evaluate(() => window.prefTrace)
    assert.deepEqual(
      trace.east.map((r) => r.status ?? 0),
      [0, 200],
    )
    assert.deepEqual(
      trace.west.map((r) => r.status ?? 0),
      [200, 0, 0],
    )
    const ms = (n) => Math.round(n)
    const delays = [trace.east[0], trace.west[1], trace.west[2]].map((r) => ms(r.aborted - r.at))
    const retries = [trace.east, trace.west.slice(1)].map(([first, second]) => ms(second.at - first.aborted))
    assert.ok(delays.every((v) => v > 0))
    assert.ok(retries.every((v) => v > 0))
    emit('H073', {
      visibleByMs: ms(firstVisible),
      delays,
      retries,
      requests,
      confirmedPins,
      timeoutNotices,
      writes: writes(),
    })
  } finally {
    release.resolve()
    late.resolve()
  }
}

await withWorkspaceFixture(slowReads)

const touch = { hasTouch: true, viewport: { width: 390, height: 844 } }

async function mobileList(ctx) {
  const { page, sessionRow } = ctx
  const writes = watchWrites(ctx)
  page.setDefaultTimeout(5000)
  await loginWorkspace(ctx)
  await page.getByRole('button', { name: /加载更多会话/ }).click()
  await sessionRow('历史项目').waitFor()
  const cdp = engine === 'chromium' ? await page.context().newCDPSession(page) : null
  const inset = cdp ? 34 : 0
  await cdp?.send('Emulation.setSafeAreaInsetsOverride', { insets: { bottom: inset } })
  const stack = page.locator('.interaction-window-stack')
  await page.setViewportSize({ width: 320, height: 490 })
  const { x, y, title } = await lastSessionTap(page, inset, 18)
  const metrics = await stack.evaluate((el) => {
    const dock = el.getBoundingClientRect()
    const list = getComputedStyle(document.querySelector('.thread-list'))
    const action = el.querySelector('.interaction-banner-buttons .primary')
    const rect = action.getBoundingClientRect()
    return {
      gap: innerHeight - dock.bottom,
      padding: parseFloat(list.paddingBottom) - Math.ceil(dock.height),
      scroll: parseFloat(list.scrollPaddingBottom) - Math.ceil(dock.height),
      approval:
        !action.disabled &&
        [rect.top + 2, rect.bottom - 2].every((y) =>
          action.contains(document.elementFromPoint(rect.left + rect.width / 2, y)),
        ),
    }
  })
  assert.ok(metrics.approval)
  assert.ok(Math.abs(metrics.gap - Math.max(inset, 8) - 18) < 2)
  assert.deepEqual([metrics.padding, metrics.scroll], [16 + inset + 18, 8 + inset + 18])
  await page.touchscreen.tap(x, y)
  await page.locator('.chat-heading h2').getByText(title, { exact: true }).waitFor()
  await cdp?.detach()
  emit('list', { inset: cdp ? inset : null, ...metrics, tapped: true, writes: writes() })
}

async function anchors(ctx) {
  const { page, sessionRow } = ctx
  page.setDefaultTimeout(5000)
  const writes = watchWrites(ctx)
  await loginWorkspace(ctx)
  const gaps = []
  async function check(selector, expected = 64) {
    const value = await page.waitForFunction(
      ({ selector, expected }) => {
        const el = document.querySelector('.chat ' + selector)
        const dock = document.querySelector('.interaction-window-stack')
        if (!el?.getClientRects().length || !dock) return false
        const gap = el.getBoundingClientRect().top - dock.getBoundingClientRect().bottom
        return Math.abs(gap - expected) < 2 && gap
      },
      { selector, expected },
    )
    gaps.push(await value.jsonValue())
  }
  await page.getByRole('button', { name: /加载更多会话/ }).click()
  await sessionRow('历史项目').locator('.thread-row').tap()
  await page.getByRole('button', { name: '恢复会话', exact: true }).waitFor()
  await check('.reader-lifecycle')
  await page.getByRole('button', { name: '返回会话列表', exact: true }).tap()
  await sessionRow('项目 A').locator('.thread-row').tap()
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await check('.composer-input')
  async function pick(name, mimeType) {
    const [picker] = await Promise.all([
      page.waitForEvent('filechooser'),
      page.getByRole('button', { name: '添加附件', exact: true }).tap(),
    ])
    await picker.setFiles({ name, mimeType, buffer: Buffer.from('local') })
  }
  await pick('unsupported.gif', 'image/gif')
  const error = page.locator('.attachment-error')
  await error.waitFor()
  assert.equal(await error.innerText(), '图片仅支持 PNG、JPEG、WebP。')
  await check('.attachment-error')
  await pick('local.txt', 'text/plain')
  await error.waitFor({ state: 'detached' })
  await check('.attached-files')
  await page.getByRole('button', { name: '移除文件 local.txt', exact: true }).tap()
  await check('.composer-input')
  await page.setViewportSize({ width: 1280, height: 800 })
  await check('.composer-input', 8)
  emit('anchors', { gaps, writes: writes() })
}

await withWorkspaceFixture(mobileList, touch)
await withWorkspaceFixture(anchors, touch)

async function answer(ctx) {
  const { page } = ctx
  page.setDefaultTimeout(5000)
  const writes = watchWrites(ctx)
  const { presentQuestions } = await load('workspace/question-cards')
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  presentQuestions(
    ctx,
    [{ id: 'scope', header: '范围', question: '核对范围', isOther: true, options: [] }],
    false,
  )
  const stack = page.locator('.interaction-window-stack')
  const input = stack.getByPlaceholder('输入其他操作或答案')
  await stack.getByRole('button', { name: '输入', exact: true }).tap()
  await input.fill('本地作答')
  const edges = []
  for (const [width, height, available] of [
    [390, 844, 490],
    [667, 320, 206],
  ]) {
    await page.setViewportSize({ width, height })
    await page.evaluate((available) => {
      Object.defineProperty(window.visualViewport, 'height', { value: available, configurable: true })
      window.visualViewport.dispatchEvent(new Event('resize'))
    }, available)
    const edge = await page.waitForFunction(() => {
      const dock = document.querySelector('.interaction-answer-in-workspace')
      if (!dock || !document.documentElement.classList.contains('rc-keyboard-open')) return false
      const bound = window.visualViewport.height
      const gap = bound - dock.getBoundingClientRect().bottom
      const controls = [dock.querySelector('.question input'), dock.querySelector('.question-list > button')]
      const hit = controls.every((node) => {
        if (!node || node.disabled) return false
        const rect = node.getBoundingClientRect()
        const x = rect.left + rect.width / 2
        return (
          rect.bottom <= bound &&
          [rect.top + 2, rect.bottom - 2].every((y) => node.contains(document.elementFromPoint(x, y)))
        )
      })
      return hit && Math.abs(gap - 8) < 1 && gap
    })
    assert.equal(await input.inputValue(), '本地作答')
    edges.push(await edge.jsonValue())
  }
  emit('keyboard', { edges, writes: writes() })
}
await withWorkspaceFixture(answer, touch)
