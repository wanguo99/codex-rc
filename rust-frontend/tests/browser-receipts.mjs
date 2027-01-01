import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { launchFixtureBrowser } from './fixture-browser.mjs'
import { commonSessionActions, openSessionMenu, sessionActionList } from './session-inspection.mjs'

// The parent owns the temporary listener and injects events only in its in-memory Codex transport.
const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const { origin, password, target, otherTarget, thread, scenario } = JSON.parse((await lines.next()).value)
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const browser = await launchFixtureBrowser()
const button = (root, name) => root.getByRole('button', { name, exact: true })
const banner = (page) => page.getByRole('region', { name: '待处理交互', exact: true })
const sessions = []
let answered = 0
let dismissed = 0
async function login(mobile = false) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    ...(mobile && { viewport: { width: 390, height: 844 }, hasTouch: true }),
  })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  sessions.push(page)
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin !== origin && url.protocol !== 'data:') return route.abort()
    return route.continue()
  })
  page.on('request', (req) => {
    if (req.url().endsWith('/responses') && req.method() === 'POST') {
      if (req.postDataJSON().dismiss === true) dismissed++
      else answered++
    }
  })
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture-one')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await button(page, '登录').click()
  if (scenario === 'order-sync') {
    await page.locator('.thread-list .thread-row.row-reorderable').nth(1).waitFor()
    return page
  }
  await page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha', { exact: true }) })
    .first()
    .click()
  await page.getByRole('heading', { name: 'alpha', exact: true }).waitFor()
  await page.getByLabel('会话消息输入').waitFor()
  return page
}
async function menuSync(desktop, mobile) {
  const writes = []
  for (const page of [desktop, mobile]) {
    page.on('request', (request) => {
      if (request.url() === origin + '/api/v2/appearance' && request.method() === 'PUT')
        writes.push(request.postDataJSON())
    })
  }
  const [wide, phone] = await Promise.all([openSessionMenu(desktop), openSessionMenu(mobile)])
  const order = (section) =>
    section.locator('button[data-action]').evaluateAll((rows) => rows.map((r) => r.dataset.action))
  const original = await order(sessionActionList(wide))
  assert.deepEqual(original, ['pin', 'rename', 'mute', 'copyId'])
  const all = await order(sessionActionList(phone))
  assert.ok(all.length > original.length)
  assert.deepEqual(all.slice(0, original.length), original)
  await button(phone, '编辑常用操作').tap()
  await button(phone, '添加会话勿扰').tap()
  await button(phone, '移除工作计划').tap()
  await button(phone, '保存').tap()
  // Both menus stay open. No tab change, synthetic focus event, reload or manual refresh.
  await button(commonSessionActions(wide), '会话勿扰').waitFor()
  const custom = ['goal', 'children', 'copyResume', 'mute']
  assert.deepEqual(await order(commonSessionActions(wide)), custom)
  await button(wide, '排序全部操作').click()
  await button(wide, '下移置顶会话').click()
  await button(wide, '保存').click()
  await sessionActionList(phone).locator('.menu-grid > [data-action="rename"]:first-child').waitFor()
  assert.deepEqual(await order(commonSessionActions(phone)), custom)
  // Concurrent editors must not silently overwrite a newer order.
  await button(phone, '编辑常用操作').tap()
  await button(phone, '添加永久删除').tap()
  await button(wide, '编辑常用操作').click()
  await button(wide, '恢复默认').click()
  await button(wide, '保存').click()
  await phone.getByRole('alert').filter({ hasText: '草稿已保留' }).waitFor()
  assert.ok(await button(phone, '保存').isDisabled())
  await button(phone, '移除永久删除').waitFor()
  await button(phone, '取消').tap()
  assert.deepEqual(await order(commonSessionActions(phone)), ['plan', 'goal', 'children', 'copyResume'])
  assert.deepEqual(await order(sessionActionList(phone)), ['rename', 'pin', ...all.slice(2)])
  assert.deepEqual(await order(sessionActionList(wide)), ['rename', 'pin', 'mute', 'copyId'])
  assert.deepEqual(
    writes.map((write) => write.revision),
    [0, 1, 2],
  )
  assert.deepEqual(writes[1].settings.sessionMenuActions, custom)
  assert.deepEqual(writes[1].settings.sessionMenuOrder, writes[2].settings.sessionMenuOrder)
}

async function orderSync(desktop, mobile) {
  const endpoint = origin + '/api/v2/session-order'
  const writes = []
  const clients = [desktop, mobile]
  for (const page of clients) {
    page.on('request', (request) => {
      if (request.url() === endpoint) writes.push(page)
    })
  }
  const waitForOrder = (names, mode = 'manual') =>
    Promise.all(
      clients.map((page) =>
        page.waitForFunction(
          ([expected, sort]) => {
            const rows = document.querySelectorAll('.thread-list .thread-entry .session-title-text')
            return (
              document.querySelector('select[aria-label="会话排序"]')?.value === sort &&
              rows.length === expected.length &&
              expected.every((name, i) => rows[i].textContent.trim() === name)
            )
          },
          [names, mode],
        ),
      ),
    )
  const names = ['alpha', 'beta']
  await waitForOrder(names, 'recent')
  // The sort selector is local to each device. The mobile drag will select
  // manual for that device, while the desktop already displays manual order.
  await desktop.getByLabel('会话排序', { exact: true }).selectOption('manual')
  console.log('order-ready')
  assert.equal((await lines.next()).value, 'order-start')

  // Each target reports the same native ID. The receiving page stays on the
  // list and must update without a focus event, manual refresh or reselection.
  for (const [index, page] of [mobile, desktop].entries()) {
    const rows = page.locator('.thread-list .thread-row.row-reorderable')
    await rows.nth(1).waitFor()
    const [response] = await Promise.all([
      page.waitForResponse(endpoint),
      page === mobile ? rows.first().dragTo(rows.nth(1)) : rows.first().press('ArrowDown'),
    ])
    assert.equal(response.status(), 200)
    assert.equal(response.request().method(), 'PATCH')
    const { pinned, targets } = response.request().postDataJSON()
    assert.equal(pinned, false)
    const order = index ? [target, otherTarget] : [otherTarget, target]
    assert.equal(targets.length, 2)
    const expected = Object.fromEntries(order.map((id, rank) => [id, { [thread]: rank }]))
    assert.deepEqual(Object.fromEntries(targets.map((t) => [t.targetId, t.positions])), expected)
    assert.deepEqual(
      targets.map((t) => t.revision),
      [index, index],
    )
    const saved = await response.json()
    assert.deepEqual(Object.fromEntries(saved.map((v) => [v.targetId, v.manualRanks])), expected)
    names.reverse()
    await waitForOrder(names)
    // Check persistence of the non-default order as well as the return move.
    await Promise.all(clients.map((client) => client.reload()))
    await waitForOrder(names)
  }
  assert.equal(writes.length, 2)
  assert.ok(writes[0] === mobile && writes[1] === desktop)
}

async function goalSync(desktop, mobile) {
  const endpoint = origin + '/api/v2/targets/' + target + '/threads/' + thread + '/goal'
  const panels = await Promise.all(
    [desktop, mobile].map(async (page) => {
      const menu = await openSessionMenu(page)
      await button(commonSessionActions(menu), '任务目标').click()
      const panel = page.getByRole('dialog', { name: '任务目标', exact: true })
      await panel.getByText('Original', { exact: true }).waitFor()
      await panel.getByText('0', { exact: true }).waitFor()
      return panel
    }),
  )
  console.log('goal-ready')
  const [wide, phone] = panels
  for (const panel of panels) {
    await panel.getByText('955', { exact: true }).waitFor()
    await button(panel, '重新制定目标').click()
    const field = panel.getByLabel('目标内容', { exact: true })
    assert.equal(await field.inputValue(), 'Original')
    await field.fill(panel === phone ? 'Revised' : 'Desktop draft')
  }
  const [response] = await Promise.all([
    mobile.waitForResponse(endpoint),
    button(phone, '确认替换目标').tap(),
  ])
  assert.equal(response.request().postDataJSON().replaceIfIdle, true)
  assert.equal((await response.json()).state, 'confirmed')
  await phone.getByText('Revised', { exact: true }).waitFor()
  console.log('goal-edited')
  await wide
    .getByText(/目标已变化/)
    .first()
    .waitFor()
  assert.equal(await wide.getByLabel('目标内容', { exact: true }).inputValue(), 'Desktop draft')
  assert.ok(await button(wide, '确认替换目标').isDisabled())
  await button(wide, '取消').click()
  for (const panel of panels) {
    await panel.getByText('Revised', { exact: true }).waitFor()
    await panel.getByText('973', { exact: true }).waitFor()
  }
}

async function planSync(desktop, mobile) {
  const base = origin + '/api/v2/targets/' + target + '/threads/' + thread
  const editor = (page) => page.getByLabel('会话消息输入')
  const mode = (checked) =>
    '.plan-mode' + (checked ? '.active input:checked:enabled' : ':not(.active) input:not(:checked):enabled')
  const gate = Promise.withResolvers()
  const writes = []
  const histories = []
  try {
    for (const page of [desktop, mobile]) {
      await page.locator(mode(false)).waitFor()
      await editor(page).fill(page === mobile ? 'phone draft' : 'desktop draft')
      // Both clients must converge even when catalog reads are slow.
      await page.route(
        (url) => url.pathname.endsWith('/threads'),
        async (route) => {
          await gate.promise
          await route.fallback()
        },
      )
      page.on('request', (req) => {
        if (req.url() === base + '/settings') writes.push(req.postDataJSON().collaborationMode)
        if (req.url().startsWith(base + '/transcript?')) histories.push(req.method())
      })
    }
    for (const page of [mobile, desktop]) {
      const checkbox = page.getByRole('checkbox', { name: 'Plan 模式' })
      const [reply] = await Promise.all([
        page.waitForResponse(base + '/settings'),
        page === mobile ? checkbox.tap() : checkbox.click(),
      ])
      assert.equal((await reply.json()).state, 'confirmed')
      await Promise.all(
        sessions.map((session) => session.locator(mode(page === mobile)).waitFor({ timeout: 3000 })),
      )
      await mobile.locator('.mode-note').waitFor({ state: page === mobile ? 'visible' : 'detached' })
      assert.equal(await editor(mobile).inputValue(), 'phone draft')
      assert.equal(await editor(desktop).inputValue(), 'desktop draft')
    }
    assert.deepEqual(writes, ['plan', 'default'])
    assert.deepEqual(histories, [])
  } finally {
    gate.resolve()
  }
}

// Observe only the submission started by this click. Keep network requests,
// responses and cancellation unchanged, including an earlier refresh.
function observePreflight(el, endpoint) {
  const steps = []
  el.addEventListener(
    'click',
    () => {
      const fetch = window.fetch
      window.fetch = function (input, options) {
        const url = new URL(input instanceof Request ? input.url : input, location.href).href
        if (url === endpoint + '/messages' && options?.method === 'POST') {
          steps.push('send')
          window.fetch = fetch
        }
        const result = Reflect.apply(fetch, this, arguments)
        if (url === endpoint + '/control' && options?.method === 'GET') {
          steps.push('read')
          result.then(
            (response) => steps.push(response.status),
            () => steps.push('failed'),
          )
        }
        return result
      }
    },
    { capture: true, once: true },
  )
  return steps
}

async function sendRace(first, second) {
  const endpoint =
    origin + '/api/v2/targets/' + encodeURIComponent(target) + '/threads/' + encodeURIComponent(thread)
  const path = endpoint + '/messages'
  const editor = first.getByLabel('会话消息输入')
  const peerEditor = second.getByLabel('会话消息输入')
  const originalText = 'synthetic first device intent'
  const draft = 'independent draft during preflight'
  const posts = []
  for (const page of sessions) {
    page.on('request', (request) => {
      if (request.url() === path && request.method() === 'POST') posts.push(request.postDataJSON())
    })
    await page.locator('.attach-button:enabled').waitFor()
  }
  async function receipt(response, state) {
    assert.equal(response.status(), 200)
    const body = response.request().postDataJSON()
    const result = await response.json()
    assert.equal(result.operationId, body.operationId)
    assert.equal(result.targetId, target)
    assert.equal(result.threadId, thread)
    assert.equal(result.action, 'message')
    assert.equal(result.state, state)
    assert.equal(body.expectedTurnId, null)
    assert.match(body.inputVersion, /^[a-f0-9]{64}$/)
    return body
  }

  // Delay only A's original request. Both devices and every subsequent
  // request still use the normal authenticated HTTPS routes.
  const gate = Promise.withResolvers()
  await first.route(path, async (route) => ((await gate.promise) ? route.fallback() : route.abort()), {
    times: 1,
  })
  await editor.fill(originalText)
  try {
    // A background GET can start while Playwright waits for the button to
    // become actionable. During submission the command store blocks refreshes.
    // Verify one successful control GET between the actual click and POST,
    // then inspect that final GET's transport and authoritative input version.
    const sequence = await button(first, '发送').evaluateHandle(observePreflight, endpoint)
    let control
    const track = (request) => {
      if (request.method() === 'GET' && request.url() === endpoint + '/control') control = request
      if (request.method() === 'POST' && request.url() === path) first.off('request', track)
    }
    let held
    first.on('request', track)
    try {
      ;[held] = await Promise.all([first.waitForRequest(path), button(first, '发送').click()])
      assert.deepEqual(await sequence.jsonValue(), ['read', 200, 'send'])
    } finally {
      first.off('request', track)
      await sequence.dispose()
    }
    assert.ok(control)
    const preflight = await control.response()
    assert.ok(preflight)
    assert.equal(await preflight.finished(), null)
    assert.equal(preflight.status(), 200)
    const snapshot = await preflight.json()
    const stale = held.postDataJSON()
    assert.equal(snapshot.targetId, target)
    assert.equal(snapshot.thread.id, thread)
    assert.equal(snapshot.thread.activeTurnId, null)
    assert.equal(stale.expectedTurnId, null)
    assert.equal(stale.text, originalText)
    assert.equal(stale.inputVersion, snapshot.inputVersion)
    await editor.fill(draft)
    await peerEditor.fill('synthetic peer turn')
    const [reply] = await Promise.all([second.waitForResponse(path), button(second, '发送').click()])
    const peer = await receipt(reply, 'confirmed')
    await second.locator('.composer-stop:enabled').waitFor()
    console.log(JSON.stringify({ stage: 'peer-started', peer: peer.operationId, stale: stale.operationId }))
    assert.equal((await lines.next()).value, 'peer-idle')
    const refused = first.waitForResponse(path)
    gate.resolve(true)
    const result = await receipt(await refused, 'rejected')
    assert.deepEqual(result, stale)
    const failed = button(first, '发送失败')
    await failed.waitFor()
    await first.locator('button.send:enabled').waitFor()
    assert.equal(await editor.inputValue(), draft)
    assert.equal(posts.length, 2)
    console.log('stale-rejected')
    assert.equal((await lines.next()).value, 'allow-retry')
    await failed.click()
    await first.getByText(/将用原消息和附件开始新一轮/).waitFor()
    const [retryReply] = await Promise.all([first.waitForResponse(path), button(first, '重新发送').click()])
    const retry = await receipt(retryReply, 'confirmed')
    assert.equal(retry.text, originalText)
    assert.notEqual(retry.inputVersion, stale.inputVersion)
    assert.notEqual(retry.operationId, stale.operationId)
    assert.equal(await editor.inputValue(), draft)
    assert.deepEqual(posts, [stale, peer, retry])
    console.log(JSON.stringify({ retry: retry.operationId }))
  } finally {
    gate.resolve(false)
  }
}

async function verifyReceipts(first, second) {
  const draft = second.getByLabel('会话消息输入')
  await draft.fill('isolated synthetic draft')
  console.log('subscribed')
  const attention = (page) => page.locator('.session-header-status.waiting')
  const stack = (page) => page.locator('.interaction-window-stack')
  const preview = (page) => stack(page).locator('.interaction-stack-preview')
  await Promise.all(sessions.map((page) => preview(page).filter({ hasText: 'Choose a shape' }).waitFor()))
  await Promise.all(sessions.map((page) => attention(page).waitFor()))
  await button(stack(first), '输入').click()
  const input = stack(first).getByPlaceholder('输入其他操作或答案')
  await input.fill('colour draft')
  assert.equal(await stack(first).locator('.question').count(), 1)
  await preview(first).click()
  await button(stack(first), '输入').click()
  assert.equal(await input.inputValue(), '')
  await preview(first).click()
  await button(stack(first), '输入').click()
  assert.equal(await input.inputValue(), 'colour draft')
  console.log('batch-visible')
  await Promise.all(sessions.map((page) => preview(page).waitFor({ state: 'detached' })))
  await button(banner(second), '输入').waitFor()
  await banner(first).getByText('Choose a colour', { exact: true }).waitFor()
  assert.equal(await input.inputValue(), 'colour draft')
  assert.equal(answered, 0)
  console.log('question-visible')
  await Promise.all(
    sessions.map(async (page) => {
      await page.locator('.message.user .bubble').filter({ hasText: 'Use green instead' }).waitFor()
      await attention(page).waitFor()
      await banner(page).waitFor()
    }),
  )
  assert.equal(await input.inputValue(), 'colour draft')
  await button(banner(first), '关闭异步提问').waitFor()
  await button(banner(first), '收起异步提问').click()
  await banner(first).waitFor({ state: 'detached' })
  await attention(first).waitFor()
  await button(banner(second), '输入').waitFor()
  await button(first, '快捷处理 alpha').click()
  await button(banner(first), '输入').click()
  assert.equal(await input.inputValue(), 'colour draft')
  assert.equal(answered, 0)
  console.log('manually-reopened')
  await Promise.all(
    sessions.map(async (page) => {
      await banner(page).waitFor({ state: 'detached' })
      await attention(page).waitFor({ state: 'detached' })
    }),
  )
  assert.equal(answered, 0)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')
  console.log('question-closed')
  await Promise.all(sessions.map((page) => button(banner(page), '拒绝').waitFor()))
  assert.equal(answered, 0)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')
  assert.ok(await draft.evaluate((input) => document.activeElement === input))
  const sent = first.waitForResponse((r) => r.url().endsWith('/responses'))
  await button(banner(first), '拒绝').click()
  const reply = await sent
  assert.equal(reply.status(), 200)
  assert.equal((await reply.json()).state, 'awaiting_confirmation')
  assert.match(reply.request().postDataJSON().contextVersion, /^[a-f0-9]{64}$/)
  console.log('answered')
  await Promise.all(sessions.map((page) => banner(page).waitFor({ state: 'detached' })))
  assert.equal(answered, 1)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')
  await second.setViewportSize({ width: 390, height: 844 })
  console.log('root-closed')
  async function childVisible(page) {
    await attention(page).waitFor()
    await banner(page).locator('.interaction-banner-title').filter({ hasText: '子代理 · alpha' }).waitFor()
    await button(banner(page), '拒绝').waitFor()
    await button(banner(page), '同意本次').waitFor()
    const box = await button(banner(page), '同意本次').boundingBox()
    const viewport = page.viewportSize()
    assert.ok(
      box && box.y >= 0 && box.y + box.height <= viewport.height && box.x + box.width <= viewport.width,
    )
  }
  async function attentionCleared(page) {
    await banner(page).waitFor({ state: 'detached' })
    await attention(page).waitFor({ state: 'detached' })
  }
  await Promise.all(sessions.map(childVisible))
  assert.equal(answered, 1)
  console.log('child-visible')
  await Promise.all(sessions.map(attentionCleared))
  assert.equal(answered, 1)
  console.log('child-closed')
  await Promise.all(sessions.map(childVisible))
  const decision = first.waitForResponse((r) => r.url().endsWith('/responses'))
  await button(banner(first), '拒绝').click()
  const response = await decision
  assert.equal(response.status(), 200)
  assert.equal((await response.json()).state, 'awaiting_confirmation')
  console.log('child-answered')
  await Promise.all(sessions.map(attentionCleared))
  assert.equal(answered, 2)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')

  // The mobile client closes only the first question. Both devices must
  // keep the sibling pending until the desktop closes it independently.
  async function dismiss(page) {
    const [reply] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/responses')),
      button(stack(page), '关闭异步提问').click(),
    ])
    assert.equal(reply.request().postDataJSON().dismiss, true)
    assert.equal((await reply.json()).state, 'confirmed')
  }
  console.log('dismiss-ready')
  await Promise.all(sessions.map((page) => preview(page).filter({ hasText: 'Choose a shape' }).waitFor()))
  await dismiss(second)
  await Promise.all(
    sessions.map(async (page) => {
      await banner(page).getByText('Choose a shape', { exact: true }).waitFor()
      await attention(page).waitFor()
    }),
  )
  await dismiss(first)
  await Promise.all(sessions.map(attentionCleared))
  assert.equal(dismissed, 2)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')
  console.log('dismissed')

  // Lose only the response at the browser boundary. The real server and DB complete the operation.
  const base = '/targets/' + target
  await first.bringToFront()
  let creates = 0
  let receipt
  await first.route(
    (url) => url.origin === origin && url.pathname.endsWith(base + '/threads'),
    async (route) => {
      if (route.request().method() !== 'POST') return route.fallback()
      assert.equal(++creates, 1)
      const body = route.request().postDataJSON()
      assert.ok(body.directoryToken)
      const response = await route.fetch({ maxRetries: 0 })
      assert.equal(response.status(), 200)
      receipt = await response.json()
      assert.equal(receipt.operationId, body.operationId)
      assert.equal(receipt.state, 'confirmed')
      return route.fulfill({ status: 404, json: { detail: 'Synthetic blocked receipt' } })
    },
  )
  await button(first, '新建会话').click()
  const dialog = first.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await dialog.getByLabel('新建会话连接').selectOption(target)
  await dialog.getByRole('button', { name: '工作目录', exact: true }).click()
  await button(dialog, '浏览目录').click()
  await dialog.getByLabel('已选工作目录').waitFor()
  await dialog.getByRole('button', { name: '选择此目录', exact: true }).click()
  const checked = first.waitForResponse(
    (r) =>
      receipt &&
      r.url().endsWith(base + '/operations/' + receipt.operationId) &&
      r.request().method() === 'GET',
  )
  await button(dialog, '创建会话').click()
  const resolved = await checked
  assert.equal(resolved.status(), 200)
  const result = await resolved.json()
  for (const field of ['operationId', 'targetId', 'threadId', 'action', 'state'])
    assert.equal(result[field], receipt[field])
  await first.getByRole('heading', { name: 'New fixture', exact: true }).waitFor()
  assert.equal(creates, 1)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')
  await second.bringToFront()
  await draft.focus()
  console.log('reconciled')
  await Promise.all(
    sessions.map((page) => page.getByText('服务更新中，正在自动重连…', { exact: true }).waitFor()),
  )
  assert.equal(await draft.evaluate((el) => el === document.activeElement), true)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')
  assert.equal(creates, 1)
  assert.equal(answered, 2)
  assert.equal(dismissed, 2)
  console.log('update-notified')
}

try {
  const [first, second] = await Promise.all([
    login(),
    login(['plan-sync', 'menu-sync', 'goal-sync', 'order-sync'].includes(scenario)),
  ])
  if (scenario === 'plan-sync') await planSync(first, second)
  else if (scenario === 'goal-sync') await goalSync(first, second)
  else if (scenario === 'menu-sync') await menuSync(first, second)
  else if (scenario === 'order-sync') await orderSync(first, second)
  else if (scenario === 'send-race') await sendRace(first, second)
  else {
    assert.equal(scenario, 'receipts')
    await verifyReceipts(first, second)
  }
} finally {
  input.close()
  await browser.close()
}
