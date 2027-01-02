// Run via runtime_pair.py only. No external URL, browser profile or saved credentials.
import assert from 'node:assert/strict'
import { json } from 'node:stream/consumers'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'

const { port, password } = await json(process.stdin)
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
const origin = 'https://127.0.0.1:' + port
const api = origin + '/api/v2/'
const sessionURL = api + 'auth/session'
const loginURL = api + 'auth/login'
const logoutURL = api + 'auth/logout'
const capabilityURL = sessionURL + '?capabilities=browser-login'
const button = (page, name) => page.getByRole('button', { name, exact: true })
const heading = (page) => page.getByRole('heading', { name: '登录工作台' })
const menu = (page) => page.getByRole('button', { name: /用户账户菜单$/ })
const desktop = { width: 1360, height: 840 }
const narrow = { width: 390, height: 844 }
const report = {
  engine,
  viewports: [desktop, narrow],
  limits: [
    '编号只指向所列分支。服务端为临时空目录，无 SSH、会话正文、慢目标或多目标恢复。',
    '桌面与窄屏均为无头浏览器，同一合成账号的独立设备。未测真机、不同账号及长期资源泄漏。',
    '主动关闭原生 WSS 并派发 online，未模拟链路黑洞。旧历史标记、Cookie 缺失、退出回包丢失由夹具触发，未等待自然过期。',
    '核对公开资源、Brotli 与 gzip 副本，未验证离线缓存或安装包。',
  ],
  checks: [],
}
let stage = 'FE1-start'
let blocked = 0
let scriptErrors = 0

// W numbers denote the positive subcase noted here. No W is inferred complete.
function check(id, ok, scope) {
  stage = id
  const line = Number(new Error().stack.split('\n')[2].match(/runtime_pair\.mjs:(\d+):/)[1])
  assert.ok(ok && !report.checks.some((item) => item.id === id))
  report.checks.push({ id, scope, check: 'scripts/frontend_acceptance/runtime_pair.mjs:' + line })
}

// Observe native browser traffic without replacing the HTTP or WSS server.
// Retain booleans and counters only, never actual protocols, cookies or frames.
function instrument() {
  const Native = window.WebSocket
  let current
  const state = { streams: [], expired: 0, hints: 0, unsafeHint: false }
  // WebKit can hide Cookie from the protocol even on successful authenticated
  // reads. Check the fetch credential mode in addition to the public response.
  const nativeFetch = window.fetch
  window.fetch = function (input, options) {
    if (input === '/api/v2/auth/session?capabilities=browser-login')
      state.anonymousProbe = options?.credentials === 'omit'
    if (input === '/api/v2/auth/session') state.sameOrigin = options?.credentials === 'same-origin'
    return nativeFetch.apply(this, arguments)
  }
  window.addEventListener('codex-rc:auth-expired', () => state.expired++)
  const channel = new BroadcastChannel('codex-rc.login')
  channel.onmessage = (event) => {
    state.hints++
    state.unsafeHint ||= event.data !== 'check'
  }
  window.WebSocket = new Proxy(Native, {
    construct(target, args) {
      const [url, protocols] = args
      if (url !== 'wss://' + location.host + '/api/v2/events') throw new Error('unexpected socket')
      const socket = (current = new target(...args))
      const start = performance.now()
      const record = {
        bound:
          !!history.state?.rcDevice &&
          protocols?.length === 2 &&
          protocols[0] === 'codex-rc-v2' &&
          protocols[1] === 'device.' + history.state.rcDevice,
        first: null,
        visible: 0,
        pings: [],
        pongs: [],
        selections: 0,
      }
      state.streams.push(record)
      socket.addEventListener('open', () => (record.open = socket.protocol === 'codex-rc-v2'))
      socket.addEventListener('close', () => (record.closed = true))
      socket.addEventListener('message', (event) => {
        const msg = JSON.parse(event.data)
        if (msg.type === 'workbench.pong' && msg.schemaVersion === 2) record.pongs.push(msg.sequence)
        if (record.first === null) {
          record.first = performance.now() - start
          record.empty =
            msg.type === 'targets.changed' &&
            msg.schemaVersion === 2 &&
            msg.targets !== null &&
            typeof msg.targets === 'object' &&
            !Array.isArray(msg.targets) &&
            Object.keys(msg.targets).length === 0
        }
      })
      const send = socket.send.bind(socket)
      socket.send = (frame) => {
        const msg = JSON.parse(frame)
        if (msg.type === 'workbench.visibility' && msg.visible) record.visible++
        if (msg.type === 'workbench.ping') record.pings.push(msg.sequence)
        if (msg.type === 'transcript.subscribe') record.selections++
        return send(frame)
      }
      return socket
    },
  })
  window.runtimePair = {
    state,
    disconnect: () => current.close(),
    // Negative control, deliberately outside the frontend's own connection count.
    rejectDevice: (other) =>
      new Promise((resolve) => {
        const ws = new Native('wss://' + location.host + '/api/v2/events', ['codex-rc-v2', 'device.' + other])
        let exposed = false
        const timer = setTimeout(() => {
          ws.close()
          resolve(false)
        }, 4000)
        ws.onopen = ws.onmessage = () => {
          exposed = true
          ws.close()
        }
        ws.onclose = () => {
          clearTimeout(timer)
          resolve(!exposed)
        }
      }),
  }
}

async function newDevice(browser, viewport) {
  const context = await browser.newContext({
    viewport,
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
  })
  context.setDefaultTimeout(12000)
  await context.addInitScript(instrument)
  await context.route('**/*', (route) => {
    const req = route.request()
    if (
      new URL(req.url()).origin === origin &&
      (req.method() === 'GET' || (req.method() === 'POST' && [loginURL, logoutURL].includes(req.url())))
    )
      return route.continue()
    blocked++
    return route.abort()
  })
  return context
}

async function newTab(context) {
  const page = await context.newPage()
  const requests = { sessions: 0, logins: 0, logouts: 0, workspace: 0 }
  page.on('request', (request) => {
    const url = request.url()
    if (url === sessionURL) requests.sessions++
    if (url === loginURL) requests.logins++
    if (url === logoutURL) requests.logouts++
    if (/\/assets\/SessionWorkspace-[^/]+\.js$/.test(url)) requests.workspace++
  })
  page.on('pageerror', () => scriptErrors++)
  return { page, requests }
}

async function ready(page, count = 1) {
  await page.locator('.workspace').waitFor()
  await page.waitForFunction((total) => {
    const streams = window.runtimePair.state.streams
    return streams.length >= total && streams.at(-1).first !== null
  }, count)
  return page.evaluate(() => window.runtimePair.state.streams)
}

async function publicEntry({ page, requests }) {
  stage = 'FE1-public'
  const pending = Promise.withResolvers()
  const entry = (url) => url.origin === origin && /^\/assets\/index-[^/]+\.js$/.test(url.pathname)
  await page.route(
    entry,
    async (route) => {
      await pending.promise
      assert.equal(route.request().method(), 'GET')
      await route.continue()
    },
    { times: 1 },
  )
  const deploy = page.waitForResponse(api + 'deployment').catch(() => null)
  const initial = page.waitForResponse(sessionURL).catch(() => null)
  try {
    await Promise.all([
      page.waitForRequest((req) => entry(new URL(req.url()))),
      page.goto(origin + '/?pair=1', { waitUntil: 'commit' }),
    ])
    const shell = page.locator('main[data-codex-startup]')
    stage = 'FE1-shell'
    await shell.waitFor()
    check(
      'W01-001.a',
      (await shell.locator('strong').textContent()) === 'Codex RC' &&
        (await shell.getByRole('status').innerText()).includes('正在加载') &&
        (await shell.getByRole('link', { name: '重新加载' }).isVisible()),
      '延迟入口脚本时首屏品牌、状态和恢复链接',
    )
  } finally {
    pending.resolve()
  }
  stage = 'FE1-heading'
  await heading(page).waitFor()
  const marker = await (await deploy).json()
  check(
    'W01-017.a',
    marker.apiVersion === 2 && marker.sshTerminal === false && !('mode' in marker) && !('modes' in marker),
    'v2 默认关闭终端的合法部署',
  )
  check(
    'W01-024.a',
    requests.workspace === 0 &&
      !(await menu(page).count()) &&
      (await page.evaluate(() => !window.runtimePair.state.streams.length)),
    '匿名表单可用前未请求工作台分包或事件流',
  )
  check('W02-002.a', page.url() === origin + '/login?pair=1', '匿名改写路径保留参数')
  const username = page.locator('#login-name')
  const secret = page.locator('#login-password')
  check(
    'W02-007.a',
    await username.evaluate(
      (e) => e.maxLength === 40 && e.getAttribute('autocomplete') === 'username' && e.required,
    ),
    '用户名长度、补全和必填属性',
  )
  check(
    'W02-008.a',
    await secret.evaluate(
      (e) => e.type === 'password' && e.getAttribute('autocomplete') === 'current-password' && e.required,
    ),
    '密码掩码、补全和必填属性',
  )
  return (await initial).json()
}

async function login(page, keyboard = false) {
  await page.locator('#login-name').fill('  admin  ')
  const secret = page.locator('#login-password')
  await secret.fill(password)
  const [posted, response, targets] = await Promise.all([
    page.waitForResponse(loginURL),
    page.waitForResponse(sessionURL),
    page.waitForResponse(api + 'targets'),
    keyboard ? secret.press('Enter') : button(page, '登录').click(),
  ])
  return { posted, session: await response.json(), targets, streams: await ready(page) }
}

async function firstLogin(tab, anonymous) {
  const { page, requests } = tab
  stage = 'FE1-login'
  const { posted, session, targets, streams } = await login(page)
  const headers = await posted.request().allHeaders()
  const body = posted.request().postDataJSON()
  check(
    'W22-141.a',
    !!anonymous.loginVersion &&
      headers['x-rc-login'] === anonymous.loginVersion &&
      !headers['x-rc-device'] &&
      headers.origin === origin &&
      headers['content-type'] === 'application/json',
    '登录携带同源登录版本与 JSON，无设备头',
  )
  check('W02-007.b', body.username === 'admin', '提交用户名去首尾空白')
  check('W02-008.b', body.password === password, '提交随机口令保持原值')
  check(
    'W02-017.a',
    posted.status() === 200 &&
      requests.logins === 1 &&
      session.authenticated &&
      session.user.username === 'admin' &&
      !!session.workspace.id &&
      !!session.deviceId &&
      (await menu(page).isVisible()),
    '按钮成功登录，随后读回身份并显示工作台',
  )
  check('W02-002.b', page.url() === origin + '/?pair=1', '认证后回根路径保留参数')
  check('W02-003.a', (await page.title()) === 'admin · Codex RC', '已认证标题含用户名')
  check('W01-024.b', requests.workspace === 1, '登录后工作台分包仅请求一次')
  check(
    'W22-141.b',
    targets.status() === 200 && (await targets.request().headerValue('x-rc-device')) === session.deviceId,
    '目录读取携带当前设备头',
  )
  const [first] = streams
  check(
    'W22-001.a',
    streams.length === 1 && first.open && first.bound && (await targets.json()).items.length === 0,
    '同源 WSS 唯一连接、设备双子协议及独立空目录',
  )
  check('W22-002.a', first.first < 10000 && first.empty, '连接起算 10 秒内首帧为 v2 空目标版本表')
  check('W22-021.a', first.visible === 1, '前台连接成功首次上报可见')
  return session
}

async function refresh(tab, identity) {
  const { page, requests } = tab
  stage = 'FE1-refresh'
  const [capability, restored] = await Promise.all([
    page.waitForResponse(capabilityURL),
    page.waitForResponse(sessionURL),
    page.reload(),
  ])
  const publicData = await capability.json()
  const same = await restored.json()
  const streams = await ready(page)
  check(
    'W01-018.a',
    publicData.sharedLogin === true &&
      publicData.authenticated === false &&
      !(await capability.request().headerValue('cookie')) &&
      same.authenticated &&
      (await page.evaluate(
        () => window.runtimePair.state.anonymousProbe && window.runtimePair.state.sameOrigin,
      )),
    '已登录刷新时能力读取使用 omit 且匿名，身份读取使用 same-origin 且已认证',
  )
  check(
    'W02-001.a',
    same.authenticated &&
      same.deviceId === identity.deviceId &&
      same.workspace.id === identity.workspace.id &&
      same.user.id === identity.user.id &&
      requests.logins === 1,
    '刷新保留设备、账号和工作区，不重复登录',
  )
  check(
    'W22-001.b',
    streams.length === 1 && streams[0].bound && streams[0].open && streams[0].empty,
    '刷新后的本页重建一个绑定设备的事件通道',
  )
}

async function business(tab, identity) {
  const { page, requests } = tab
  stage = 'FE1-business'
  const prior = requests.sessions
  const [response] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    button(page, '连接管理').click(),
  ])
  await page.getByRole('dialog', { name: '连接管理' }).waitFor()
  await button(page, '关闭管理面板').click()
  check(
    'FE1-ordinary',
    response.status() === 200 &&
      (await response.request().headerValue('x-rc-device')) === identity.deviceId &&
      requests.sessions === prior,
    '打开再关闭连接管理完成一次真实读取，区间内零额外身份查询',
  )
}

async function reconnect({ page, requests }) {
  stage = 'FE1-reconnect'
  await page.evaluate(() => window.runtimePair.disconnect())
  const streams = await ready(page, 2)
  check(
    'W22-015.a',
    streams.length === 2 &&
      streams[0].closed &&
      !streams[1].closed &&
      streams[1].open &&
      streams[1].bound &&
      streams[1].empty &&
      requests.logins === 1 &&
      !requests.logouts,
    '主动关闭本页原生 WSS 后自动重建一条，重收版本表',
  )
  for (const sequence of [1, 2]) {
    await page.evaluate(() => {
      dispatchEvent(new Event('online'))
      dispatchEvent(new Event('online'))
    })
    await page.waitForFunction((n) => window.runtimePair.state.streams.at(-1).pongs.length >= n, sequence)
  }
  const [first, second, ...extra] = await ready(page, 2)
  check(
    'W22-031.a',
    first.closed && !extra.length && second.pings.join(',') === '1,2' && second.selections === 0,
    '两轮同任务双 online 合并为递增存活探测，空目录不重放订阅',
  )
  check(
    'W22-032.a',
    second.pongs.join(',') === '1,2' && !second.closed,
    '真实 v2 pong 与探测同序，连接仍可用',
  )
}

async function peerTab(context, identity) {
  stage = 'FE1-peer'
  const peer = await newTab(context)
  const [response] = await Promise.all([
    peer.page.waitForResponse(sessionURL),
    peer.page.goto(origin + '/login'),
  ])
  const current = await response.json()
  const streams = await ready(peer.page)
  check(
    'W01-002.a',
    current.authenticated && peer.page.url() === origin + '/' && !peer.requests.logins,
    '已认证标签直接打开 /login，复用登录跳回根路径',
  )
  check(
    'W02-001.b',
    current.deviceId === identity.deviceId &&
      current.user.id === identity.user.id &&
      current.workspace.id === identity.workspace.id &&
      streams.length === 1 &&
      streams[0].bound,
    '共享 Cookie 下新标签恢复同一身份和单独设备通道',
  )
  return peer
}

async function secondDevice(browser, identity) {
  stage = 'FE1-second-device'
  const context = await newDevice(browser, narrow)
  const tab = await newTab(context)
  const { page } = tab
  await page.goto(origin + '/login')
  await heading(page).waitFor()
  check(
    'W01-002.b',
    page.url() === origin + '/login' && !tab.requests.workspace,
    '窄屏独立设备访问 /login 显示匿名登录页',
  )
  const { posted, session, streams } = await login(page, true)
  check(
    'W02-018.a',
    posted.status() === 200 &&
      tab.requests.logins === 1 &&
      posted.request().postDataJSON().remember === false &&
      session.authenticated,
    '密码字段 Enter 提交一次，保持登录默认关闭',
  )
  check(
    'FE1-independent',
    session.user.id === identity.user.id &&
      session.deviceId !== identity.deviceId &&
      streams.length === 1 &&
      streams[0].bound &&
      streams[0].open,
    '同一合成账号的两个独立浏览器上下文使用不同设备和 WSS',
  )
  return { ...tab, context, session }
}

// Negative controls use the real service with another synthetic device. They
// test server rejection, not the client's pre-dispatch error in W22-140.
async function directory(page, device) {
  return page.evaluate(async (id) => {
    const headers = id ? { 'X-RC-Device': id } : {}
    const response = await fetch('/api/v2/targets', { headers })
    const data = await response.json()
    return { status: response.status, items: 'items' in data }
  }, device)
}
async function wrongDevice({ page, session }, other) {
  stage = 'FE1-device'
  const missing = await directory(page, null)
  const wrong = await directory(page, other.deviceId)
  check(
    'FE1-HTTP-missing',
    missing.status === 401 && !missing.items,
    '有效 Cookie 缺设备头，真实目录拒绝且无数据',
  )
  check(
    'FE1-HTTP-other',
    wrong.status === 401 && !wrong.items,
    '有效 Cookie 配另一台合成设备头，真实目录拒绝且无数据',
  )
  const refused = await page.evaluate((id) => window.runtimePair.rejectDevice(id), other.deviceId)
  const working = await directory(page, session.deviceId)
  check(
    'FE1-WSS-other',
    refused &&
      working.status === 200 &&
      working.items &&
      (await page.evaluate(() => !window.runtimePair.state.streams[0].closed)),
    '同一 Cookie 配另一设备子协议未能打开第二条 WSS，原通道及 HTTP 仍可用',
  )
}

async function signedOut(page) {
  await heading(page).waitFor()
  await page.waitForFunction(() => {
    const state = window.runtimePair.state
    return (
      state.streams.length &&
      state.streams.every((item) => item.closed) &&
      !document.querySelector('.workspace')
    )
  })
  return page.evaluate(() => window.runtimePair.state)
}

async function logout(tab, peer, identity, second) {
  const { page, requests } = tab
  stage = 'FE1-logout'
  const prior = peer.requests.sessions
  const hints = await peer.page.evaluate(() => window.runtimePair.state.hints)
  await menu(page).click()
  const [posted] = await Promise.all([
    page.waitForResponse(logoutURL),
    page.getByRole('menuitem', { name: '退出登录' }).click(),
  ])
  const [local, remote] = await Promise.all([signedOut(page), signedOut(peer.page)])
  check(
    'W02-037.a',
    posted.status() === 200 &&
      (await posted.json()).authenticated === false &&
      requests.logouts === 1 &&
      (await posted.request().headerValue('x-rc-device')) === identity.deviceId,
    '菜单退出只提交当前设备一次，服务确认后回登录页',
  )
  check(
    'W02-033.a',
    remote.hints > hints &&
      !remote.unsafeHint &&
      peer.requests.sessions > prior &&
      peer.requests.logouts === 0 &&
      (await heading(peer.page).isVisible()),
    '同源标签只收到 check 广播、另读身份并退回匿名页',
  )
  check(
    'W22-020.a',
    local.streams.every((s) => s.closed) && remote.streams.every((s) => s.closed),
    '退出后共享登录的两页均卸载工作台并关闭原生通道',
  )
  check(
    'W02-003.b',
    (await page.title()) === 'Codex RC' && (await peer.page.title()) === 'Codex RC',
    '退出标签和共享标签均还原公共标题',
  )
  check(
    'W02-019.a',
    await page.locator('#login-password').evaluate((e) => !e.value && e.type === 'password'),
    '退出后登录表单口令为空且恢复掩码',
  )
  const ended = await directory(page, identity.deviceId)
  const unaffected = await directory(second.page, second.session.deviceId)
  check(
    'FE1-logout-scope',
    ended.status === 401 &&
      !ended.items &&
      unaffected.status === 200 &&
      unaffected.items &&
      (await second.page.locator('.workspace').isVisible()),
    '已退出设备不能再读，另一独立设备仍可读',
  )
}

async function replacement({ page, session, requests }, oldDevice) {
  stage = 'FE1-replacement'
  // Reproduce a history entry retained from a retired device, with a real,
  // independently authenticated browser cookie. No cookie injection.
  await page.evaluate((rcDevice) => history.replaceState({ ...history.state, rcDevice }, ''), oldDevice)
  const [response] = await Promise.all([page.waitForResponse(sessionURL), page.reload()])
  await page.getByRole('heading', { name: '登录已变更' }).waitFor()
  check(
    'W02-035.a',
    (await response.json()).deviceId === session.deviceId &&
      oldDevice !== session.deviceId &&
      (await page.evaluate(
        () => !window.runtimePair.state.streams.length && !document.querySelector('.workspace'),
      )),
    '注入旧历史设备标记，真实身份不符锁页，未打开 WSS',
  )
  const [restored] = await Promise.all([
    page.waitForResponse(sessionURL),
    button(page, '重新进入工作台').click(),
  ])
  const streams = await ready(page)
  check(
    'W02-036.a',
    (await restored.json()).deviceId === session.deviceId &&
      requests.logins === 1 &&
      streams.length === 1 &&
      streams[0].bound &&
      (await page.evaluate((id) => history.state.rcDevice === id, session.deviceId)),
    '明确重新进入后重新核验当前设备并重建工作台',
  )
}

async function expiry({ page, context, session, requests }) {
  stage = 'FE1-expiry'
  await button(page, '展开导航侧栏').click()
  await button(page, '用户管理').waitFor()
  // A first version table may queue a 250 ms directory refresh after the
  // replacement. Finish it with the old cookie before expiring admin/users.
  await page.waitForFunction((url) => {
    const last = performance.getEntriesByName(url).at(-1)
    return last && performance.now() - last.responseEnd >= 500
  }, api + 'targets')
  const initial = requests.sessions
  await context.clearCookies({ name: '__Host-rc-login-' + port })
  const [denied, rechecked] = await Promise.all([
    page.waitForResponse(api + 'admin/users'),
    page.waitForResponse(sessionURL),
    button(page, '用户管理').click(),
  ])
  const final = await signedOut(page)
  check(
    'W22-157.a',
    denied.status() === 401 &&
      (await denied.request().headerValue('x-rc-device')) === session.deviceId &&
      final.expired === 1 &&
      (await rechecked.json()).authenticated === false &&
      requests.sessions === initial + 1 &&
      requests.logouts === 0 &&
      requests.logins === 1,
    '清除测试登录 Cookie 后私有 GET 真实 401，派发一次过期、仅复核一次、关闭通道并回登录页',
  )
}

async function verifyReleased(tabs) {
  stage = 'FE1-release'
  const counts = await Promise.all(
    tabs.map(({ page }) =>
      page.evaluate(() => {
        const count = window.runtimePair.state.streams.length
        dispatchEvent(new Event('online'))
        return count
      }),
    ),
  )
  // Wait out the ordinary two-second reconnect cycle after unmount.
  await new Promise((resolve) => setTimeout(resolve, 2250))
  const quiet = await Promise.all(
    tabs.map(({ page }, index) =>
      page.evaluate((count) => {
        const streams = window.runtimePair.state.streams
        return streams.length === count && streams.every((s) => s.closed)
      }, counts[index]),
    ),
  )
  check('W22-020.b', quiet.every(Boolean), '三页卸载后派发 online 并等待 2.25 秒，均未重新打开 WSS')
}

async function lostLogout({ page, requests }, peer) {
  stage = 'FE1-lost-logout'
  const { session } = await login(page)
  const before = { ...requests }
  const gate = Promise.withResolvers()
  let confirmed = false
  const pending = () => Object.keys(sessionStorage).some((key) => key.startsWith('codex-rc.logout.v1.'))
  // Commit one real logout on the fixture. Only its return path is dropped.
  await page.route(
    logoutURL,
    async (route) => {
      await gate.promise
      try {
        const req = route.request()
        if (req.method() === 'POST' && (await req.headerValue('x-rc-device')) === session.deviceId) {
          const response = await route.fetch({ maxRedirects: 0, timeout: 8000 })
          confirmed = response.status() === 200 && (await response.json()).authenticated === false
          await response.dispose()
        }
      } finally {
        await route.abort('failed')
      }
    },
    { times: 1 },
  )
  await menu(page).click()
  let remoteHints, recheck
  try {
    await Promise.all([
      page.waitForRequest(logoutURL),
      page.getByRole('menuitem', { name: '退出登录' }).click(),
    ])
    await page.locator('.workspace').waitFor({ state: 'detached' })
    check(
      'W02-037.b',
      (await page.evaluate(pending)) && !(await heading(page).isVisible()),
      '退出请求仍在途时已记录本页待核对状态并卸载工作台',
    )
    remoteHints = await peer.page.evaluate(() => window.runtimePair.state.hints)
    recheck = page.waitForResponse(sessionURL)
  } finally {
    gate.resolve()
  }
  const response = await recheck
  await signedOut(page)
  check(
    'W02-040.a',
    confirmed && requests.logouts === before.logouts + 1 && (await response.json()).authenticated === false,
    '真实服务已退出，夹具丢弃回包后只读核对，不重发退出',
  )
  await peer.page.waitForFunction((prior) => window.runtimePair.state.hints > prior, remoteHints)
  check(
    'W02-055.a',
    !(await page.evaluate(pending)) &&
      requests.sessions === before.sessions + 2 &&
      (await heading(page).isVisible()),
    '确认退出、清理本页记录、通知其他标签并再次读取身份',
  )
}

let browser
try {
  browser = await launchFixtureBrowser()
  report.browserVersion = browser.version()
  const primary = await newDevice(browser, desktop)
  const tab = await newTab(primary)
  const anonymous = await publicEntry(tab)
  const identity = await firstLogin(tab, anonymous)
  await refresh(tab, identity)
  await business(tab, identity)
  await reconnect(tab)
  const peer = await peerTab(primary, identity)
  const second = await secondDevice(browser, identity)
  await wrongDevice(second, identity)
  await logout(tab, peer, identity, second)
  await replacement(second, identity.deviceId)
  await expiry(second)
  await verifyReleased([tab, peer, second])
  await lostLogout(tab, peer)
  check('FE1-guard', !blocked && !scriptErrors, '仅回环 GET 与登录退出 POST，页面无未捕获错误')
} catch (error) {
  report.failed = stage
  report.line = Number(error.stack?.match(/runtime_pair\.mjs:(\d+):/)?.[1] || 0)
  report.kind =
    error instanceof assert.AssertionError
      ? 'assertion'
      : error.name === 'TimeoutError'
        ? 'timeout'
        : 'exception'
  process.exitCode = 1
} finally {
  for (const context of browser?.contexts() ?? []) {
    await context.unrouteAll({ behavior: 'wait' })
    await context.close()
  }
  await browser?.close()
  console.log(JSON.stringify(report))
}
