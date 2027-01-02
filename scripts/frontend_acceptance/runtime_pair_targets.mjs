// Started by runtime_pair_targets.py. Only the private child pipe carries fixture credentials.
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { setTimeout as wait } from 'node:timers/promises'
import { engine, launchFixtureBrowser } from '../../frontend/tests/fixture-browser.mjs'

const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const receive = async () => JSON.parse((await lines.next()).value)
const { mode, port, password, narrow, targets, thread } = await receive()
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
const origin = 'https://127.0.0.1:' + port
const api = origin + '/api/v2/'
const workspace = '/api/v2/targets/'
const { alpha, beta } = targets
const viewport = narrow ? { width: 390, height: 844 } : { width: 1360, height: 840 }
const report = {
  engine,
  viewport,
  checks: [],
  limits: [
    '仅记录各编号所列子路径。两个回环合成 SSH/App Server 目标共享测试原生会话号，非真实设备。',
    '浏览器延迟一台目录和恢复身份请求，主动关闭 WSS、中断一次 H080 传输并清除临时登录 Cookie。未模拟链路黑洞或自然超时。',
    '切换凭据与撤权由同用户独立合成客户端触发。未检验连接管理表单、不同 Web 用户及长期资源泄漏。',
    '核对公开资源、Brotli 与 gzip 副本。未协商 transcriptRecoveryV1 时只验兼容快照与增量，不推断流序号校验。',
  ],
}
let browser, page
let stage = 'FE1-launch'
let blocked = 0,
  errors = 0,
  delayed = 0
const hold = Promise.withResolvers()
const resume = Promise.withResolvers()
let recovering = false,
  pendingChecks = 0,
  verified = 0
const streams = []
const latest = () => streams.at(-1)
const row = (label) =>
  page
    .locator('.thread-entry')
    .filter({ has: page.getByText(label + ' current', { exact: true }) })
    .locator('.thread-row')
const transcript = () => page.locator('.chat .transcript')
const message = (text) => transcript().getByText(text, { exact: true })
const button = (name) => page.getByRole('button', { name, exact: true })
const activate = (locator) => (narrow ? locator.tap() : locator.click())
const selected = (scope, item) =>
  scope?.target === item.target && scope.epoch === item.epoch && scope.threadId === thread
const validVersion = (map, t) =>
  map?.[t.target]?.epoch === t.epoch &&
  Number.isSafeInteger(map[t.target].revision) &&
  map[t.target].revision >= 0
async function step(name) {
  console.log(JSON.stringify({ step: name }))
  return receive()
}
async function until(ready) {
  const end = performance.now() + 18000
  while (performance.now() < end) {
    const value = await ready()
    if (value) return value
    await wait(25)
  }
  throw new Error('Condition timeout')
}
function check(id, ok, scope) {
  stage = id
  const line = Number(new Error().stack.split('\n')[2].match(/runtime_pair_targets\.mjs:(\d+):/)[1])
  assert.ok(ok && !report.checks.some((c) => c.id === id))
  report.checks.push({ id, scope, check: 'scripts/frontend_acceptance/runtime_pair_targets.mjs:' + line })
}
function watch(socket) {
  if (socket.url() !== origin.replace('https:', 'wss:') + '/api/v2/events') {
    errors++
    return
  }
  const stream = { subscriptions: [], frames: [], closed: false }
  streams.push(stream)
  socket.on('close', () => (stream.closed = true))
  socket.on('framesent', ({ payload }) => {
    const frame = JSON.parse(payload)
    if (frame.type === 'workbench.ping') stream.ping = frame.sequence
    if (frame.type === 'transcript.subscribe') stream.subscriptions.push(frame)
  })
  socket.on('framereceived', ({ payload }) => {
    const frame = JSON.parse(payload)
    if (frame.type === 'workbench.pong' && frame.schemaVersion === 2) stream.pong = frame.sequence
    if (frame.type === 'targets.changed') {
      stream.versions = frame.targets
      stream.recovery ??= frame.schemaVersion === 2 && frame.transcriptRecoveryV1 === true
    }
    if (frame.type === 'transcript.live') stream.frames.push(frame)
  })
}
function frameFor(scope, reset) {
  const stream = latest()
  const subscription = stream?.subscriptions.at(-1)
  if (!selected(subscription?.scope, scope)) return
  return stream.frames.find(
    (f) =>
      f.schemaVersion === 2 &&
      f.reset === reset &&
      f.subscription === subscription.subscription &&
      f.targetId === scope.target &&
      f.epoch === scope.epoch &&
      f.threadId === thread &&
      f.turns.some((t) => t.items.length),
  )
}
function item(frame) {
  return frame.turns.flatMap((t) => t.items).find((i) => i.type === 'agentMessage')
}

async function open() {
  stage = 'FE1-login'
  browser = await launchFixtureBrowser()
  report.browserVersion = browser.version()
  const context = await browser.newContext({
    viewport,
    hasTouch: narrow,
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
  })
  context.setDefaultTimeout(18000)
  context.on('page', (tab) => {
    tab.on('pageerror', () => errors++)
    tab.on('websocket', watch)
  })
  context.on('response', (r) => {
    if (recovering && r.url() === api + 'auth/session' && r.status() === 200) verified++
  })
  await context.addInitScript(() => {
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(target, args) {
        if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw new Error('unexpected socket')
        const socket = new target(...args)
        window.closeTestStream = () => socket.close()
        return socket
      },
    })
  })
  await context.route('**/*', async (route) => {
    const req = route.request()
    const { origin: host, pathname } = new URL(req.url())
    const allowed =
      req.method() === 'GET' ||
      (req.method() === 'POST' && req.url() === api + 'auth/login') ||
      (req.method() === 'PATCH' &&
        [alpha, beta].some(
          (t) =>
            pathname === workspace + t.target + '/threads/' + thread + '/reading' ||
            pathname === workspace + t.target + '/preferences',
        ))
    if (host !== origin || !allowed) {
      blocked++
      return route.abort()
    }
    if (recovering && req.url() === api + 'auth/session') {
      pendingChecks++
      await resume.promise
    }
    if (['active-threads', 'threads'].some((end) => pathname === workspace + beta.target + '/' + end)) {
      delayed++
      await hold.promise
    }
    return route.continue()
  })
  page = await context.newPage()
  if (mode === 'rust') {
    const paths = ['/central/', '/central/login', '/central/sw.js']
    const status = await Promise.all(
      paths.map(async (path) => (await page.request.get(origin + path, { maxRedirects: 0 })).status()),
    )
    check(
      'FE1-Rust-alias',
      status.every((code) => code === 404),
      '旧入口均明确返回 404。旧书签能力阻塞，不能计作 W01-003/004 通过',
    )
  }
  const entry = await page.goto(origin + (mode === 'python' ? '/central/login' : '/login'))
  if (mode === 'python') {
    await page.waitForURL(origin + '/login')
    check(
      'W01-004.a',
      entry.status() === 200 && page.url() === origin + '/login',
      '匿名旧登录书签返回应用并规整到 /login',
    )
  }
  await page.locator('#login-name').fill('admin')
  await page.locator('#login-password').fill(password)
  await activate(button('登录'))
  stage = 'FE1-slow'
  try {
    await row('alpha').waitFor()
    await until(() => delayed && latest()?.versions)
    check(
      'FE1-multi-slow',
      delayed > 0 && (await row('alpha').isVisible()) && !(await row('beta').count()),
      '暂停第二目标目录请求时，第一目标已发布会话',
    )
  } finally {
    hold.resolve()
  }
  await row('beta').waitFor()
  const { versions, recovery } = latest()
  check(
    'W22-004.a',
    Object.keys(versions).length === 2 &&
      validVersion(versions, alpha) &&
      validVersion(versions, beta) &&
      streams.length === 1,
    '两个独立有效的代次与非负修订，只建立一条 WSS',
  )
  report.transcriptRecoveryV1 = recovery
}

async function initial() {
  stage = 'FE1-first-selection'
  await activate(row('alpha'))
  await message('alpha paired message').waitFor()
  const frame = await until(() => frameFor(alpha, true))
  const stream = latest()
  const first = stream.subscriptions.at(-1)
  check(
    'W22-007.a',
    stream.recovery
      ? first.transcriptRecoveryV1 === true
      : mode === 'rust' && !('transcriptRecoveryV1' in first),
    '在真实版本表上按协商能力发送恢复字段',
  )
  check(
    'W22-008.a',
    Number.isSafeInteger(first.subscription) &&
      first.subscription > 0 &&
      selected(first.scope, alpha) &&
      Object.keys(first.scope).sort().join() === 'epoch,target,threadId',
    '发出唯一会话范围，包含目标、代次及原生会话号',
  )
  const isolated =
    stream.subscriptions.filter((x) => selected(x.scope, alpha)).length === 1 &&
    !stream.frames.some((f) => f.targetId === beta.target) &&
    (await message('alpha paired message').isVisible())
  if (narrow) check('W22-118.a', isolated, '窄屏进入对话，已选择会话可见，未接收同号另一目标的正文')
  else check('W22-117.a', isolated, '桌面选中会话可见，未接收同号另一目标的正文')
  check(
    'W22-065.a',
    item(frame)?.text === 'alpha paired message' && item(frame).delta == null,
    '真实 v2 快照含合成助手完整文本，未混入 delta',
  )
  if (stream.recovery) {
    check(
      'W22-051.a',
      frame.resetReason === 'initial' &&
        frame.seq === 1 &&
        frame.baseSeq == null &&
        /^[0-9a-f]{32}$/.test(frame.streamId),
      '首次协商恢复的快照以 initial 和首序号建立基准',
    )
  }
  stage = 'FE1-live'
  await step('delta')
  const change = await until(() => frameFor(alpha, false))
  await message('alpha paired message first').waitFor()
  check(
    'W22-066.a',
    item(change)?.delta === ' first' && item(change).text == null,
    '真实增量含助手文本后缀，未混入完整文本',
  )
  if (stream.recovery) {
    check(
      'W22-056.a',
      change.streamId === frame.streamId && change.baseSeq === frame.seq && change.seq === frame.seq + 1,
      '同一流的正文增量以前一快照为前驱并连续递增',
    )
  }
  check(
    'W22-071.a',
    (await message('alpha paired message first').count()) === 1 &&
      !(await transcript().innerText()).includes('beta') &&
      stream.frames.every((f) => f.targetId === alpha.target),
    '双目标同号并发增量仅将所选目标后缀拼接一次',
  )
  return frame
}

async function foreground(input) {
  stage = 'FE1-foreground'
  const stream = latest()
  const prior = stream.subscriptions.length
  const controls = [],
    pending = []
  const observe = (response) => {
    if (response.status() !== 200) return
    const path = new URL(response.url()).pathname
    for (const target of [alpha, beta]) {
      if (path === workspace + target.target + '/threads/' + thread + '/control') controls.push(target)
      if (path === workspace + target.target + '/pending') pending.push(target)
    }
  }
  page.on('response', observe)
  try {
    // Resolve Vue's queued render in the same task, before the network can
    // deliver the real pong. Never fake the frame or click the send control.
    const pause = await page.evaluate(async () => {
      dispatchEvent(new Event('online'))
      await Promise.resolve()
      const status = document.querySelector('.reader-lifecycle')
      return (
        !!document.querySelector('.composer button.send:disabled') &&
        status?.textContent.includes('正在同步会话状态') &&
        !status.querySelector('button')
      )
    })
    check('W22-104.a', pause, '前台探测在真实应答前展示同步状态，隐藏接入按钮并阻止发送')
    await until(() => stream.pong && controls.length && pending.includes(alpha) && pending.includes(beta))
    check(
      'W22-030.a',
      stream.ping === stream.pong && stream === latest() && !stream.closed,
      '可见页面 online 唤起同通道探测并收到真实同序 v2 pong',
    )
    check(
      'W22-106.a',
      controls.every((t) => t === alpha) && stream.subscriptions.length === prior,
      '应答期间重读已选目标控制，无另一目标控制读取或额外订阅',
    )
    check('W22-107.a', new Set(pending).size === 2, '前台探测后两个在线目标均重读待办索引')
    await page.locator('.composer button.send:enabled').waitFor()
    check(
      'W22-105.a',
      (await input.inputValue()) === 'unsent test draft' &&
        !(await page.getByText('正在同步会话状态…').count()),
      '重读新控制后解除探测，保留草稿',
    )
  } finally {
    page.off('response', observe)
  }
}

async function reconnect(old) {
  stage = 'FE1-disconnect'
  const input = page.getByLabel('会话消息输入', { exact: true })
  const send = page.locator('.composer button.send')
  await input.fill('unsent test draft')
  await page.locator('.composer button.send:enabled').waitFor()
  await foreground(input)
  const before = performance.now()
  recovering = true
  await page.evaluate(() => window.closeTestStream())
  await until(() => streams[0].closed)
  await step('gap')
  const warning = page.getByText('正在恢复连接…', { exact: true })
  await warning.waitFor()
  check(
    'W22-131.a',
    performance.now() - before >= 650 && (await warning.isVisible()),
    '主动断开 WSS 后延时出现普通连接恢复提示',
  )
  await until(() => pendingChecks > 0)
  check(
    'FE1-disconnected-draft',
    verified === 0 && (await send.isDisabled()) && (await input.inputValue()) === 'unsent test draft',
    'WSS 断开且身份请求未返回期间禁止发送并保留未提交草稿',
  )
  resume.resolve()
  stage = 'FE1-reopen'
  await until(() => streams.length === 2)
  const recovered = await until(() => frameFor(alpha, true))
  await message('alpha paired message first gap').waitFor()
  const stream = latest()
  check(
    'W22-015.b',
    streams.length === 2 &&
      streams[0].closed &&
      !stream.closed &&
      validVersion(stream.versions, alpha) &&
      validVersion(stream.versions, beta),
    '同一页面自动重连，收回包含两个目标的新版本表',
  )
  check(
    'W22-007.b',
    stream.subscriptions.length === 1 &&
      stream.recovery === (stream.subscriptions[0].transcriptRecoveryV1 === true),
    '新连接按首次版本表重新协商，重新选择同一范围一次',
  )
  check(
    'FE1-snapshot',
    item(recovered)?.text === 'alpha paired message first gap' &&
      (!stream.recovery ||
        (recovered.seq === 1 && recovered.resetReason === 'initial' && recovered.streamId !== old.streamId)),
    '新通道完整快照覆盖断线期间的合成增量，支持恢复协议时流标识已更换',
  )
  await page.locator('.composer button.send:enabled').waitFor()
  check(
    'FE1-draft',
    verified > 0 && (await input.inputValue()) === 'unsent test draft' && !blocked,
    '连接恢复后草稿仍在，未自动发送',
  )
  await input.fill('')
}
async function list() {
  const back = button('返回会话列表')
  if (narrow && (await back.isVisible())) await activate(back)
  await row('beta').waitFor()
}

async function rotation() {
  stage = 'FE1-offline'
  const stream = latest()
  const first = stream.subscriptions.at(-1)
  await step('offline')
  await until(() => stream.versions && !stream.versions[alpha.target] && validVersion(stream.versions, beta))
  await until(() => !selected(stream.subscriptions.at(-1)?.scope, alpha))
  await list()
  await row('alpha').waitFor({ state: 'detached' })
  await message('alpha paired message first gap').waitFor({ state: 'detached' })
  check(
    'W22-090.a',
    (await row('beta').isVisible()) &&
      !(await row('alpha').count()) &&
      !selected(stream.subscriptions.at(-1)?.scope, alpha),
    '当前目标手动断开后原选择和正文清除，另一同号目标仍在目录',
  )
  stage = 'FE1-rotate'
  const { epoch } = await step('rotate')
  const renewed = { ...alpha, epoch }
  await until(() => validVersion(stream.versions, renewed))
  await until(
    async () => (await row('renewed').isVisible()) || (await message('renewed paired message').isVisible()),
  )
  await list()
  await row('renewed').waitFor()
  check(
    'FE1-new-directory',
    epoch !== alpha.epoch &&
      (await row('renewed').isVisible()) &&
      !(await row('alpha').count()) &&
      validVersion(stream.versions, beta),
    '同目标更换密码并重连后目录切至新代次，无旧行残留',
  )
  await activate(row('renewed'))
  await message('renewed paired message').waitFor()
  const snapshot = await until(() => frameFor(renewed, true))
  check(
    'W22-008.b',
    snapshot.subscription > first.subscription &&
      snapshot.epoch !== first.scope.epoch &&
      item(snapshot).text === 'renewed paired message' &&
      !(await transcript().innerText()).includes('alpha paired message'),
    '相同会话号切换连接代次，递增订阅并显示新快照',
  )
  stage = 'FE1-revoke'
  await step('revoke')
  await until(() => stream.versions && !stream.versions[alpha.target] && validVersion(stream.versions, beta))
  await until(() => !selected(stream.subscriptions.at(-1)?.scope, renewed))
  await list()
  await row('renewed').waitFor({ state: 'detached' })
  await message('renewed paired message').waitFor({ state: 'detached' })
  check(
    'W22-090.b',
    (await row('beta').isVisible()) && !selected(stream.subscriptions.at(-1)?.scope, renewed),
    '删除隔离目标授权后清理旧选择和正文，另一目标不受影响',
  )
  stage = 'FE1-survivor'
  await activate(row('beta'))
  const current = await until(() => frameFor(beta, true))
  await message('beta paired message side').waitFor()
  const index = stream.frames.length
  await step('survivor')
  await message('beta paired message side last').waitFor()
  await until(() => stream.frames.slice(index).some((frame) => item(frame)?.delta === ' last'))
  check(
    'FE1-survivor',
    item(current).text === 'beta paired message side' &&
      stream.frames.length > index &&
      stream.frames.slice(index).every((f) => f.targetId === beta.target) &&
      !(await transcript().innerText()).includes('renewed paired message'),
    '撤权后另一目标取回同原生号独立快照并继续接收后缀，未混入旧正文',
  )
  if (narrow) {
    await list()
    await until(() => stream.subscriptions.at(-1)?.scope === null)
    const empty = stream.subscriptions.at(-1)
    check(
      'W22-120.a',
      empty.subscription > current.subscription && !empty.activity && (await row('beta').isVisible()),
      '窄屏对话返回列表，发出新的空范围订阅',
    )
    check(
      'W22-012.a',
      empty.scope === null && !stream.closed && stream === latest(),
      '手机退订时保留同一事件连接',
    )
  }
}

async function network() {
  stage = 'FE1-read-retry'
  // Use a fresh page under the same browser login. This prevents a response
  // from the previous document satisfying a wait on the new directory.
  const context = page.context()
  await page.close()
  page = await context.newPage()
  const attempts = []
  const endpoint = (url) => url.origin === origin && url.pathname === workspace + beta.target + '/threads'
  await page.route(
    endpoint,
    async (route) => {
      const request = route.request()
      if (request.method() !== 'GET') {
        blocked++
        return route.abort()
      }
      attempts.push({
        time: performance.now(),
        url: request.url(),
        device: await request.headerValue('x-rc-device'),
      })
      if (attempts.length === 1) return route.abort('failed')
      return route.continue()
    },
    { times: 2 },
  )
  const [devices, response] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    page.waitForResponse((r) => endpoint(new URL(r.url()))),
    page.goto(origin + (mode === 'python' ? '/central/' : '/')),
  ])
  if (mode === 'python') {
    await page.waitForURL(origin + '/')
    check(
      'W01-003.a',
      page.url() === origin + '/' && (await page.locator('.workspace').isVisible()),
      '已认证旧工作台书签返回应用，恢复工作台并规整到根路径',
    )
  }
  const list = await devices.json()
  const directory = await response.json()
  report.retryDelayMs = Math.round(attempts.at(-1).time - attempts[0].time)
  check(
    'W22-158.a',
    attempts.length === 2 &&
      response.status() === 200 &&
      list.items.length === 1 &&
      list.items[0].id === beta.target &&
      directory.threads.some((t) => t.id === thread),
    '夹具中断新页面首次 H080 目录 GET，真实服务再次返回存活目标目录',
  )
  const [first, next] = attempts
  check(
    'W22-164.a',
    next.time - first.time >= 300 && first.url === next.url && !!first.device && first.device === next.device,
    '同设备同目录首读传输中断后退避再读，观测间隔不少于 300 毫秒',
  )
}

async function expirePending() {
  stage = 'FE1-expired-pending'
  await until(() => validVersion(latest()?.versions, beta))
  await list()
  await page.waitForLoadState('networkidle')
  const revision = latest().versions[beta.target].revision
  let firstDenied
  page.on('response', (r) => {
    if (r.status() === 401) firstDenied ??= r
  })
  await page.context().clearCookies({ name: '__Host-rc-login-' + port })
  const [pending, identity] = await Promise.all([
    page.waitForResponse(
      (r) => new URL(r.url()).pathname === workspace + beta.target + '/pending' && r.status() === 401,
    ),
    page.waitForResponse(api + 'auth/session'),
    step('pending'),
  ])
  await page.getByRole('heading', { name: '登录工作台' }).waitFor()
  check(
    'W22-096.a',
    latest().versions[beta.target].revision > revision && pending === firstDenied,
    '模拟 App Server 更改会话状态后，真实目标版本递增并优先触发该目标待办索引请求',
  )
  check(
    'W22-206.a',
    pending.status() === 401 &&
      (await identity.json()).authenticated === false &&
      !(await page.locator('.workspace').count()),
    '清除合成登录 Cookie 后待办索引真实拒绝，身份核实匿名并关闭工作台',
  )
}

try {
  await open()
  const frame = await initial()
  await reconnect(frame)
  await rotation()
  await network()
  await expirePending()
  check('FE1-bounds', !blocked, '仅访问回环，写入限定于登录、合成偏好与阅读位置')
  check('FE1-page', !errors, '无未捕获的页面异常或意外 WSS')
} catch (error) {
  report.failed = stage
  report.line = Number(error.stack?.match(/runtime_pair_targets\.mjs:(\d+):/)?.[1] || 0)
  report.kind =
    error instanceof assert.AssertionError
      ? 'assertion'
      : error.name === 'TimeoutError'
        ? 'timeout'
        : 'exception'
  process.exitCode = 1
} finally {
  hold.resolve()
  resume.resolve()
  await page?.unrouteAll({ behavior: 'wait' })
  await page?.context().unrouteAll({ behavior: 'wait' })
  await browser?.close()
  console.log(JSON.stringify(report))
  process.stdin.destroy()
}
