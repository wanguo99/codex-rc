// No API response replacement. Change only the isolated upstream, using a fixed sequence of fixture events.
import assert from 'node:assert/strict'
import { setTimeout as delay } from 'node:timers/promises'
import { writeFileSync } from 'node:fs'
import { api, narrow, origin, password, login, button, check, fixture, pair } from './registry_fixture.mjs'
import { reader, signal } from './plan_fixture.mjs'

const variant = process.env.RC_FE13_BLANK_CASE
const eventsPath = process.env.RC_FE13_BLANK_EVENTS
const cancelReload = process.env.RC_FE13_CANCEL_RELOAD === '1'
const holdBody = process.env.RC_FE13_LIMITS_BODY === '1'
const reconnect = process.env.RC_FE13_QUOTA_RECONNECT === '1'
delete process.env.RC_FE13_QUOTA_RECONNECT
delete process.env.RC_FE13_BLANK_CASE
delete process.env.RC_FE13_BLANK_EVENTS
delete process.env.RC_FE13_CANCEL_RELOAD
delete process.env.RC_FE13_LIMITS_BODY
assert.ok(eventsPath && ['immediate', 'rendered'].includes(variant))

// Observe only fixed categories. The registry fixture's pageerror gate remains independent.
const events = {
  installed: 0,
  pagehide: 0,
  scriptError: 0,
  resourceError: 0,
  unhandledRejection: 0,
  pagePendingAccess: 0,
  pageOther: 0,
  consolePendingAccess: 0,
  consoleCancelled: 0,
  console503: 0,
  consoleOther: 0,
  requestCancelled: 0,
  requestFailed: 0,
  duringReloadPendingAccess: 0,
  confirmedSend: 0,
  reloadStarted: 0,
  reloadHistoryRequests: 0,
  reloadHistoryReceived: 0,
  reloadFailedScript: 0,
  reloadFailedStylesheet: 0,
  reloadFailedHistory: 0,
  reloadFailedOther: 0,
}
// A startup asset retry can replace the initial document before login.
// Keep the cumulative gate and record when each installation was observed.
function captureDocumentCounts(stage) {
  events[stage + 'Installed'] = events.installed
  events[stage + 'Pagehide'] = events.pagehide
  events[stage + 'ResourceErrors'] = events.resourceError
}
let reloading = false
let cancelling = false
async function observe(page) {
  if (holdBody) {
    let held
    page.on('websocket', (ws) => {
      if (!ws.url().endsWith('/events')) return
      ws.once('framereceived', () => {
        if (!events.reloadStarted) events.connections = (events.connections ?? 0) + 1
      })
      ws.once('close', () => {
        if (cancelling) events.disconnected = (events.disconnected ?? 0) + 1
      })
    })
    page.on('request', (req) => {
      if (events.reloadStarted || !req.url().endsWith('/limits')) return
      const index = (events.quotaReads ?? 0) + 1
      events.quotaReads = index
      events['quotaAt' + index] = Math.round(performance.now())
    })
    page.on('response', (r) => {
      const q = r.request()
      if (!held && q.method() === 'GET' && r.url() === base + '/limits' && !events.confirmedSend) {
        held = q
        events.limitsHeaders = r.status()
      }
    })
    page.on('requestfinished', (q) => {
      if (q === held) events.limitsFinished = 1
    })
    page.on('requestfailed', (q) => {
      if (q === held) events.limitsInterrupted = 1
    })
  }
  const access = (text) => text.includes('/pending') && text.includes('due to access control checks')
  const cancelled = (text) => /cancel|abort|NS_BINDING_ABORTED/i.test(text)
  page.on('pageerror', (e) => {
    // Only fixed categories leave this process. The pageerror gate still
    // sees every event, including the abandoned navigation and the real one.
    const path = e.message.match(
      /\/(session|pending|targets|operations|limits|control|transcript)(?:[?'\s]|$)/,
    )
    const phase = cancelling ? 'cancel' : reloading ? 'reload' : 'other'
    const key = [phase, path?.[1] ?? 'unknown', 'errors'].join('_')
    events[key] = (events[key] ?? 0) + 1
    if (!access(e.message)) events.pageOther++
    else {
      events.pagePendingAccess++
      if (reloading) events.duringReloadPendingAccess++
    }
  })
  page.on('requestfailed', (q) => {
    if (cancelled(q.failure()?.errorText ?? '')) events.requestCancelled++
    else {
      events.requestFailed++
      if (!reloading) return
      if (q.resourceType() === 'script') events.reloadFailedScript++
      else if (q.resourceType() === 'stylesheet') events.reloadFailedStylesheet++
      else if (new URL(q.url()).pathname.endsWith('/transcript')) events.reloadFailedHistory++
      else events.reloadFailedOther++
    }
  })
  page.on('console', (msg) => {
    const value = msg.text()
    if (value.startsWith('blank-event:')) {
      const tag = value.slice('blank-event:'.length)
      if (['installed', 'pagehide', 'scriptError', 'resourceError', 'unhandledRejection'].includes(tag))
        events[tag]++
    } else if (msg.type() === 'error') {
      if (access(value)) events.consolePendingAccess++
      else if (cancelled(value)) events.consoleCancelled++
      else if (/\b503\b/.test(value)) events.console503++
      else events.consoleOther++
    }
  })
  await page.addInitScript(() => {
    if (window !== top) return
    const mark = (tag) => console.debug('blank-event:' + tag)
    window.addEventListener('error', (e) => mark(e instanceof ErrorEvent ? 'scriptError' : 'resourceError'), {
      capture: true,
      passive: true,
    })
    window.addEventListener('unhandledrejection', () => mark('unhandledRejection'), { passive: true })
    window.addEventListener('pagehide', () => mark('pagehide'), { passive: true })
    mark('installed')
  })
}

const example = '/workspace/example'
const text = 'first saved fixture message'
let device, base, epoch, token, messages
let cwd = example
const permit = (q) => {
  if (!device || !epoch || q.headers()['x-rc-device'] !== device) return false
  if (q.method() === 'PATCH') return reader.permit(q)
  if (q.method() !== 'POST') return false
  const b = q.postDataJSON()
  if (b.connectionEpoch !== epoch) return false
  if (q.url() === base + '/directory-tree') return true
  if (!b.operationId) return false
  if (q.url() === base + '/threads') return b.cwd === cwd && b.directoryToken === token
  return q.url() === messages && b.text === text && !b.files && !b.images && b.expectedTurnId === null
}

async function cancelFirstReload(page, thread, targetId, count) {
  captureDocumentCounts('beforeCancel')
  cancelling = true
  const urls = [
    thread.path + '/control',
    base + '/operations?' + new URLSearchParams({ threadId: thread.id }),
    api + 'targets',
    base + '/limits',
  ]
  const fresh = new Set()
  let started = false
  const collect = (q) => {
    if (q.isNavigationRequest() && q.frame() === page.mainFrame()) started = true
    if (started && q.method() === 'GET' && urls.includes(q.url())) fresh.add(q)
  }
  page.on('request', collect)
  try {
    const freshRead = (url) => page.waitForResponse((r) => r.url() === url && fresh.has(r.request()))
    // Keep all four original 10 s checks unless running the independent disconnect control.
    const pending = (reconnect ? urls.slice(0, 3) : urls).map(freshRead)
    const [responses] = await Promise.all([
      Promise.all(pending),
      page.evaluate(() => window.location.reload()),
    ])
    if (reconnect) {
      await delay(events.quotaAt1 + 29500 - performance.now())
      check(
        'W20-057/066',
        events.connections === 2 &&
          events.disconnected === 1 &&
          events.quotaReads === 1 &&
          events.limitsInterrupted === 1 &&
          events.installed === 1 &&
          !events.pagehide &&
          count(messages) === 1,
        '首次导航取消且实时连接断开后，原文档已重连，29.5 秒内没有第二次额度读取或消息写入',
      )
      responses.push(await freshRead(urls[3]))
      events.quotaInterval = events.quotaAt2 - events.quotaAt1
      assert.ok(events.quotaReads === 2 && events.quotaInterval >= 30000)
    }
    assert.ok(
      responses.every(
        (r) => r.ok() && !r.headers()['x-rc-stub'] && r.request().headers()['x-rc-device'] === device,
      ),
    )
    const [control, operations, targets, limits] = await Promise.all(responses.map((r) => r.json()))
    captureDocumentCounts('afterCancel')
    check(
      'F16-011.cancel',
      started &&
        (!holdBody || (events.limitsInterrupted === 1 && !events.limitsFinished)) &&
        control.targetId === targetId &&
        control.epoch === epoch &&
        control.thread.id === thread.id &&
        Array.isArray(operations.items) &&
        targets.items.some((item) => item.id === targetId) &&
        typeof limits.available === 'boolean' &&
        Array.isArray(limits.items) &&
        Number.isSafeInteger(limits.updatedAt) &&
        events.installed === 1 &&
        !events.pagehide &&
        count(messages) === 1,
      '首次导航被取消，原页面重新获取当前目标、会话控制、操作列表和额度，没有重发消息',
    )
  } finally {
    cancelling = false
    page.off('request', collect)
  }
}

async function run(page, writes, activate) {
  await observe(page)
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  captureDocumentCounts('login')
  const target = (await (await initial).json()).items[0]
  base = api + 'targets/' + encodeURIComponent(target.id)
  let freshDocument = false
  const pending = new Set()
  page.on('request', (q) => {
    if (q.method() !== 'GET' || q.url() !== base + '/pending') return
    if (freshDocument) pending.add(q)
    else events.priorPendingRequests = (events.priorPendingRequests ?? 0) + 1
  })
  const create = base + '/threads',
    dirs = base + '/directories',
    tree = base + '/directory-tree'
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const choose = button(dialog, '选择此目录'),
    submit = button(dialog, '创建会话')
  const input = page.getByLabel('会话消息输入', { exact: true })
  const history = page.getByRole('region', { name: '会话消息' })
  const error = history.getByRole('alert')
  const radio = dialog.getByRole('radio', { name: /workspace\/example/ })
  const count = (url) => writes.filter((w) => w === url).length
  const distinct = new Set()
  async function read(url, action, method = 'GET') {
    const [r] = await Promise.all([
      page.waitForResponse(
        (r) =>
          (typeof url === 'string' ? r.url() === url : url(r.url(), r.request())) &&
          r.request().method() === method,
      ),
      action(),
    ])
    const q = r.request()
    assert.ok(!r.headers()['x-rc-stub'] && q.headers()['x-rc-device'] === device)
    return { r, data: await r.json(), body: method === 'POST' ? q.postDataJSON() : undefined }
  }
  async function picker(open = true) {
    if (open) {
      if (narrow && distinct.size) await activate(button(page, '返回会话列表'))
      await activate(button(page, '新建会话'))
    }
    const { r, data } = await read(dirs, () => activate(button(dialog, '工作目录')))
    epoch ??= data.epoch
    assert.ok(r.ok() && epoch && data.epoch === epoch && data.targetId === target.id)
    return data
  }
  const post = async () => {
    const { r, data, body } = await read(create, () => activate(submit), 'POST')
    assert.ok(
      r.ok() &&
        data.action === 'create' &&
        data.operationId === body.operationId &&
        data.targetId === target.id &&
        !distinct.has(data.operationId),
    )
    distinct.add(data.operationId)
    assert.equal(distinct.size, count(create))
    return data
  }
  async function reject(n) {
    const denial = await post()
    const warning = dialog.getByRole('alert')
    await warning.waitFor()
    return (
      denial.state === 'rejected' &&
      !denial.threadId &&
      !!(await warning.innerText()).trim() &&
      (await button(dialog, '工作目录').innerText()).includes(example) &&
      (await submit.isEnabled()) &&
      count(create) === n
    )
  }
  const same = (data, id) => data.epoch === epoch && data.targetId === target.id && data.threadId === id
  const blank = (data, id) => same(data, id) && data.turns.length === 0 && !data.nextCursor
  async function openBlank(n) {
    const heading = page.getByRole('heading', { name: 'Blank fixture ' + n, exact: true })
    const snapshots = []
    const record = (r) => {
      if (
        r.request().method() === 'GET' &&
        r.url().startsWith(create + '/') &&
        r.url().includes('/transcript?')
      )
        snapshots.push(r)
    }
    page.on('response', record)
    const result = await post()
    assert.ok(result.state === 'confirmed' && result.threadId)
    const id = result.threadId,
      path = reader.select(base, id)
    const isHistory = (url) => url.startsWith(path + '/transcript?')
    const response =
      snapshots.find((r) => isHistory(r.url())) ?? (await page.waitForResponse((r) => isHistory(r.url())))
    page.off('response', record)
    await heading.waitFor()
    assert.ok(!response.headers()['x-rc-stub'] && response.request().headers()['x-rc-device'] === device)
    return { id, path, isHistory, response, data: await response.json(), heading }
  }
  async function empty(snapshot) {
    await input.waitFor()
    await history.getByText('正在读取消息…', { exact: true }).waitFor({ state: 'hidden' })
    return (
      snapshot.response.ok() &&
      blank(snapshot.data, snapshot.id) &&
      (await history.isVisible()) &&
      !(await error.count()) &&
      !(await history.locator('.message').count()) &&
      (await input.isEnabled())
    )
  }

  await page.getByText('alpha current', { exact: true }).first().waitFor()
  const before = await picker()
  const browse = async (name) => read(tree, () => activate(button(dialog, name)), 'POST')
  const root = await browse('浏览目录'),
    parent = await browse('workspace'),
    child = await browse('example')
  token = child.data.selectionToken
  await activate(choose)
  check(
    'F11-018.selection',
    !before.paths.includes(example) &&
      root.r.ok() &&
      parent.r.ok() &&
      child.r.ok() &&
      parent.body.directory === root.data.items.find((i) => i.name === 'workspace').token &&
      child.body.directory === parent.data.items.find((i) => i.name === 'example').token &&
      child.data.cwd === example &&
      !!token &&
      count(tree) === 3 &&
      count(create) === 0,
    '常用目录原先无该项。逐层浏览合成 SFTP 子目录获得签名，尚未提交创建',
  )
  check(
    'F11-018.link',
    await reject(1),
    '已选签名目录的最终核验返回链接。浏览器收到拒绝、保留目录并允许用户重试',
  )
  await signal('first')
  const first = await openBlank(1)
  check(
    'F16-011.empty',
    (await empty(first)) && count(create) === 2,
    '用户再次确认后打开新空会话，未落盘的首屏返回 200、无消息和游标，允许输入且无读取错误',
  )
  token = undefined
  const recent = await picker()
  await radio.waitFor()
  check(
    'F11-002.first',
    recent.paths.filter((p) => p === example).length === 1 &&
      !!recent.nextCursor &&
      (await radio.isEnabled()) &&
      count(create) === 2,
    '从未发送消息的空会话目录已在常用目录首屏出现一次，可选且可继续翻页',
  )
  const next = await read(
    (url) => url.startsWith(dirs + '?'),
    () => activate(button(dialog, '加载更多目录')),
  )
  await button(dialog, '加载更多目录').waitFor({ state: 'hidden' })
  check(
    'F11-002.tail',
    next.r.ok() &&
      new URL(next.r.url()).searchParams.get('cursor') === recent.nextCursor &&
      next.data.targetId === target.id &&
      next.data.epoch === epoch &&
      !next.data.nextCursor &&
      !next.data.paths.includes(example) &&
      !(await button(dialog, '加载更多目录').count()) &&
      (await radio.count()) === 1 &&
      (await radio.isEnabled()),
    '同目标代次按首屏游标加载的末页不重复补入空会话目录，原选项仍只有一个',
  )
  await activate(radio)
  await activate(choose)
  await signal('file')
  check(
    'F11-018.file',
    await reject(3),
    '改走常用目录，不带浏览签名。原生元数据改为普通文件后同样收到拒绝且保留选项',
  )
  await signal('reuse')
  const second = await openBlank(2)
  check(
    'F11-006.reuse',
    (await empty(second)) && second.id !== first.id && count(create) === 4,
    '重新核验后从第一条空会话目录创建另一条可输入的空会话，原生编号不同',
  )
  const both = await picker()
  await activate(radio)
  await activate(choose)
  await signal('gone')
  const stale = await reject(5)
  const after = await picker(false)
  await dialog.getByRole('radio', { name: /workspace/ }).waitFor()
  check(
    'F11-006.deleted',
    stale &&
      both.paths.filter((p) => p === example).length === 1 &&
      !after.paths.includes(example) &&
      !(await radio.count()) &&
      count(create) === 5,
    '保留原选择期间，两条证明目录的空会话均被合成删除。旧选择提交被拒，再次打开不再列出该目录',
  )

  await activate(dialog.getByRole('radio', { name: /workspace/ }))
  await activate(choose)
  await signal('ordinary')
  cwd = '/workspace'
  const third = await openBlank(3)
  messages = third.path + '/messages'
  await error.filter({ hasText: '历史暂时无法读取' }).waitFor()
  const retry = button(history, '重试读取')
  check(
    'F16-011.ordinary',
    third.response.status() === 503 &&
      !third.data.turns &&
      (await retry.isEnabled()) &&
      !count(messages) &&
      count(create) === 6,
    '普通原生读取异常未转成成功空页，历史返回 503，页面显示读取失败与重试入口',
  )
  await signal('ready')
  const recovered = await read(third.isHistory, () => activate(retry))
  await error.waitFor({ state: 'hidden' })
  check(
    'F16-011.retry',
    recovered.r.ok() && blank(recovered.data, third.id) && (await input.isEnabled()) && !count(messages),
    '明确重试后按同一未落盘会话返回正常空页，错误消失且没有发消息',
  )
  await input.fill(text)
  const ack = await read(messages, () => activate(page.locator('button.send:enabled')), 'POST')
  check(
    'F16-011.send',
    ack.r.ok() &&
      ack.data.state === 'confirmed' &&
      ack.data.action === 'message' &&
      ack.data.threadId === third.id &&
      ack.data.targetId === target.id &&
      ack.data.operationId === ack.body.operationId &&
      !!ack.body.inputVersion &&
      count(messages) === 1,
    '在第三条空会话中明确发送一次，原编号和当前目标、会话的回执一致',
  )
  events.confirmedSend++
  if (holdBody) assert.ok(events.limitsHeaders === 200 && !events.limitsFinished && !events.limitsInterrupted)
  if (variant === 'rendered') {
    const echo = history.locator('.message.user[data-message-key*="first-item"]').filter({ hasText: text })
    await echo.waitFor()
    await page.waitForFunction(() => document.querySelector('[aria-label="会话消息输入"]')?.value === '')
    check(
      'F16-011.rendered',
      (await echo.count()) === 1 &&
        (await input.inputValue()) === '' &&
        !(await error.count()) &&
        count(messages) === 1,
      '重载前原生条目已显示一次且草稿已清空，没有额外提交',
    )
  }
  if (cancelReload) await cancelFirstReload(page, third, target.id, count)
  // An in-flight sync from the previous document cannot satisfy the reload assertion.
  const afterReload = new Set()
  const collect = (q) => {
    if (third.isHistory(q.url())) {
      afterReload.add(q)
      events.reloadHistoryRequests++
    }
  }
  page.once('framenavigated', () => {
    freshDocument = true
    page.on('request', collect)
  })
  reloading = true
  events.reloadStarted++
  const [loaded, index] = await Promise.all([
    read(
      (url, q) => third.isHistory(url) && afterReload.has(q),
      () => page.reload(),
    ).then((result) => {
      events.reloadHistoryReceived++
      return result
    }),
    page.waitForResponse((r) => pending.has(r.request())),
  ])
  const snapshot = await index.json()
  events.freshPendingRequests = pending.size
  check(
    'INT-035.pending',
    events.priorPendingRequests > 0 &&
      index.ok() &&
      !index.headers()['x-rc-stub'] &&
      index.request().headers()['x-rc-device'] === device &&
      snapshot.targetId === target.id &&
      snapshot.epoch === epoch &&
      snapshot.complete &&
      snapshot.items.length === 0,
    '刷新后新文档独立读取授权待办索引，设备、目标和代次匹配，未借用旧页面在途响应',
  )
  reloading = false
  page.off('request', collect)
  await third.heading.waitFor()
  const row = history.locator('.message.user').filter({ hasText: text })
  await row.waitFor()
  const turn = loaded.data.turns[0],
    item = turn?.items[0]
  check(
    'F16-011.read',
    loaded.r.ok() &&
      events.installed >= 2 &&
      !events.scriptError &&
      !events.unhandledRejection &&
      same(loaded.data, third.id) &&
      loaded.data.turns.length === 1 &&
      turn.id === 'blank-first-turn' &&
      turn.items.length === 1 &&
      item?.id === 'first-item' &&
      item.type === 'userMessage' &&
      item.clientId === ack.body.operationId &&
      item.text === text &&
      (await row.count()) === 1 &&
      !(await error.count()) &&
      count(messages) === 1 &&
      count(create) === 6 &&
      count(tree) === 3 &&
      !distinct.has(ack.body.operationId),
    '刷新后同号原生轮次和首条消息由历史接口读回，正文只显示一次，未重复发送或新建',
  )
}
await pair(() => fixture(narrow, run, permit))
writeFileSync(eventsPath, JSON.stringify(events), { flag: 'wx', mode: 0o600 })
