// Empty temporary registries only. Close the isolated browser's own workbench
// stream; never send application commands. Alter shell *checks* only, never a
// navigation, executable resource, identity response or workspace stream.
import assert from 'node:assert/strict'
import {
  auth,
  origin,
  button,
  field,
  menu,
  login,
  password,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

function observe() {
  const state = (window.shellChecks = { streams: 0, frames: 0, probes: [], reload: [], timers: new Set() })
  const later = window.setTimeout
  const cancel = window.clearTimeout
  window.setTimeout = function (task, ms, ...args) {
    const id = later.call(window, task, ms, ...args)
    if (ms === 8000) state.lastDeadline = id
    if (ms === 2500) state.reload.push(performance.now())
    state.timers.add(id)
    return id
  }
  window.clearTimeout = function (id) {
    state.timers.delete(id)
    return cancel.call(window, id)
  }
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(target, args) {
      if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw new Error('not a fixture workspace')
      const socket = (state.socket = new target(...args))
      socket.addEventListener('open', () => state.streams++)
      socket.addEventListener('message', () => state.frames++)
      return socket
    },
  })
  const send = window.fetch
  window.fetch = async function (path, options) {
    if (!state.mode || new URL(path, location.href).href !== location.origin + '/')
      return send.call(window, path, options)
    const { signal } = options
    const item = {
      kind: state.mode,
      deadline: state.lastDeadline,
      start: performance.now(),
      signal,
      options:
        path === location.pathname &&
        options.credentials === 'omit' &&
        options.cache === 'no-store' &&
        options.redirect === 'error' &&
        options.referrerPolicy === 'no-referrer',
    }
    state.probes.push(item)
    signal.addEventListener(
      'abort',
      () => {
        item.aborted = performance.now()
        item.release?.()
      },
      { once: true },
    )
    const response = await send.call(window, path, options)
    const body = await response.clone().text()
    const entry = document.querySelector('script[type=module][src]').getAttribute('src')
    item.real =
      response.ok &&
      response.headers.get('content-type').includes('text/html') &&
      body.includes('data-codex-startup') &&
      /^\/assets\/index-[\w-]+\.js$/.test(entry) &&
      body.includes(entry)
    item.received = true
    if (item.kind === 'hold')
      await new Promise((resolve) => {
        item.release = resolve
      })
    item.released = performance.now()
    if (item.kind === 'same') return response
    if (item.kind === 'offline') throw new TypeError('simulated shell loss')
    // A changed marker is visible to the read-only checker only. The browser
    // always loads the original distribution on a subsequent navigation.
    let copy = body.replace(
      entry,
      item.kind === 'script' ? '/assets/other-fixture.js' : '/assets/index-fixture.js',
    )
    if (item.kind === 'marker') copy = copy.replaceAll('data-codex-startup', 'removed-marker')
    return new Response(copy, {
      status: item.kind === 'status' ? 503 : 200,
      headers: { 'content-type': item.kind === 'type' ? 'text/plain' : 'text/html' },
    })
  }
}
const address = origin + '/?shell=fixture#local'
async function open(page, activate) {
  const navigations = []
  page.on('request', (request) => {
    if (request.isNavigationRequest()) navigations.push(performance.now())
  })
  await page.addInitScript(observe)
  await page.goto(address)
  await login(page, 'admin', password, activate)
  await page.locator('.connections-empty').waitFor()
  await page.waitForFunction(() => window.shellChecks.frames > 0)
  return navigations
}
async function reconnect(page, mode) {
  const current = await page.evaluate((kind) => {
    const state = window.shellChecks
    state.mode = kind
    state.socket.close()
    return { n: state.probes.length, opened: state.streams }
  }, mode)
  const request = await page.waitForRequest((r) => r.url() === origin + '/' && !r.isNavigationRequest())
  await page.waitForFunction((n) => {
    const s = window.shellChecks,
      p = s.probes[n]
    return p?.received && (p.kind === 'hold' || !s.timers.has(p.deadline))
  }, current.n)
  const real = await page.evaluate(({ n, opened }) => {
    const s = window.shellChecks,
      p = s.probes[n]
    return p.options && p.real && p.kind === s.mode && s.streams === opened + 1 && s.probes.length === n + 1
  }, current)
  assert.ok(
    request.method() === 'GET' &&
      !(await request.headerValue('cookie')) &&
      !(await request.headerValue('referer')) &&
      !(await request.headerValue('x-rc-device')) &&
      real,
  )
  return current.n
}
async function retained(page, writes, activate) {
  const navigations = await open(page, activate)
  const unchanged = async () =>
    navigations.length === 1 &&
    writes.join() === auth + 'login' &&
    (await page.locator('.workspace').isVisible()) &&
    (await page.evaluate(() => !window.shellChecks.reload.length))
  const first = await reconnect(page, 'same')
  check(
    'W24-150',
    first === 0 && (await unchanged()),
    '真实空目录工作台流首次恢复后才读取标准构建入口，原页面继续可见',
  )
  check(
    'W24-151',
    page.url() === address && (await unchanged()),
    '仅 GET 当前 pathname，无查询、片段、凭据、设备头和来源，禁用缓存且拒绝重定向',
  )
  check('W24-155', await unchanged(), '真实入口指纹未变化，没有安排重载')
  for (const [mode, id, condition] of [
    ['status', 'W24-152', '模拟 HTTP 503'],
    ['type', 'W24-153', '模拟非 HTML 媒体类型'],
    ['marker', 'W24-154', '模拟缺少启动标记'],
    ['script', 'W24-156', '模拟不合规的构建脚本地址'],
    ['offline', 'W24-157', '模拟回包丢失'],
  ]) {
    await reconnect(page, mode)
    check(
      id,
      await unchanged(),
      '实际重连并读取真实外壳，浏览器核对时' + condition + '，工作台保留且未安排重载',
    )
  }
  const old = await reconnect(page, 'hold')
  const next = await reconnect(page, 'same')
  check(
    'W24-158',
    (await page.evaluate(
      ([old, next]) => {
        const s = window.shellChecks,
          a = s.probes[old],
          b = s.probes[next]
        return a.aborted && a.signal !== b.signal && !b.signal.aborted && !s.timers.has(a.deadline)
      },
      [old, next],
    )) && (await unchanged()),
    '暂缓交付上一轮响应，再断开并重连以撤销前次检查，后一次使用独立信号且正常完成',
  )
  const stalled = await reconnect(page, 'hold')
  await page.waitForFunction((n) => window.shellChecks.probes[n].aborted, stalled, { timeout: 12000 })
  check(
    'W24-159',
    (await page.evaluate((n) => {
      const probe = window.shellChecks.probes[n]
      return probe.aborted - probe.start >= 7900 && probe.signal.aborted
    }, stalled)) && (await unchanged()),
    '真实时钟等待 8 秒，尚未交付的外壳读取被中止，未安排重载',
  )
  const last = await reconnect(page, 'hold')
  await menu(page).click()
  const [end] = await Promise.all([
    page.waitForResponse(auth + 'logout'),
    page.getByRole('menuitem', { name: '退出登录' }).click(),
  ])
  await button(page, '登录').waitFor()
  check(
    'W24-160',
    end.ok() &&
      writes.join() === [auth + 'login', auth + 'logout'].join() &&
      navigations.length === 1 &&
      (await page.evaluate((n) => {
        const state = window.shellChecks,
          probe = state.probes[n]
        return probe.signal.aborted && !state.timers.has(probe.deadline) && !state.reload.length
      }, last)),
    '本次临时账号明确退出，工作台卸载中止外壳读取并清理定时器，没有继续刷新',
  )
}
async function idle(page, writes, activate) {
  const navigations = await open(page, activate)
  const search = field(page, '搜索会话')
  await search.focus()
  await reconnect(page, 'changed')
  await page.waitForFunction(() => window.shellChecks.reload.length === 1)
  const timestamp = await page.evaluate(() => window.shellChecks.reload[0])
  await page.waitForFunction((start) => performance.now() - start > 2800, timestamp)
  check(
    'W24-166',
    navigations.length === 1 && (await search.evaluate((el) => el === document.activeElement)),
    '仅浏览器核对时模拟新入口指纹，首次 2.5 秒期限到达时实际聚焦的单行搜索框阻止刷新',
  )
  const begin = performance.now()
  const [reloaded] = await Promise.all([
    page.waitForEvent('framenavigated', (frame) => frame === page.mainFrame() && frame.url() === address),
    search.blur(),
  ])
  await page.locator('.connections-empty').waitFor()
  check(
    'W24-161',
    reloaded.url() === address &&
      navigations.length === 2 &&
      navigations[1] - begin >= 1000 &&
      writes.join() === auth + 'login' &&
      (await page.locator('.workspace').isVisible()),
    '解除焦点后等待下一次空闲复查，才从真实入口重载一次并恢复原临时账号，未替换执行脚本',
  )
}
await pair(async () => {
  await fixture(false, retained)
  await fixture(true, idle)
})
