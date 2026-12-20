import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { launchFixtureBrowser } from './fixture-browser.mjs'

// The parent owns the temporary listener and injects events only in its in-memory Codex transport.
const input = createInterface({ input: process.stdin })
const { origin, password, target } = JSON.parse((await input[Symbol.asyncIterator]().next()).value)
input.close()
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
const browser = await launchFixtureBrowser()
const button = (root, name) => root.getByRole('button', { name, exact: true })
const banner = (page) => page.getByRole('region', { name: '待处理交互', exact: true })
const sessions = []
let answered = 0
async function login() {
  const context = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  sessions.push(page)
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin !== origin && url.protocol !== 'data:') return route.abort()
    return route.continue()
  })
  page.on('request', (req) => {
    if (req.url().endsWith('/responses') && req.method() === 'POST') answered++
  })
  await page.goto(origin)
  await page.getByLabel('用户名', { exact: true }).fill('fixture-one')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await button(page, '登录').click()
  await page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha', { exact: true }) })
    .first()
    .click()
  await page.getByRole('heading', { name: 'alpha', exact: true }).waitFor()
  await page.getByLabel('会话消息输入').waitFor()
  return page
}
try {
  const [first, second] = await Promise.all([login(), login()])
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
  await button(banner(first), '关闭待处理交互').click()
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
  async function childClosed(page) {
    await banner(page).waitFor({ state: 'detached' })
    await attention(page).waitFor({ state: 'detached' })
  }
  await Promise.all(sessions.map(childVisible))
  assert.equal(answered, 1)
  console.log('child-visible')
  await Promise.all(sessions.map(childClosed))
  assert.equal(answered, 1)
  console.log('child-closed')
  await Promise.all(sessions.map(childVisible))
  const decision = first.waitForResponse((r) => r.url().endsWith('/responses'))
  await button(banner(first), '拒绝').click()
  const response = await decision
  assert.equal(response.status(), 200)
  assert.equal((await response.json()).state, 'awaiting_confirmation')
  console.log('child-answered')
  await Promise.all(sessions.map(childClosed))
  assert.equal(answered, 2)
  assert.equal(await draft.inputValue(), 'isolated synthetic draft')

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
  console.log('update-notified')
} finally {
  await browser.close()
}
