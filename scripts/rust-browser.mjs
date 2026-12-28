// Live HTTP/WSS checks against scripts/test-rust-server.py's isolated binary.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { stdin } from 'node:process'
import { json } from 'node:stream/consumers'

// Use the workspace's locked Playwright without modifying any web source or tests.
const { chromium } = createRequire(new URL('../frontend/package.json', import.meta.url))('playwright')
const { url, password, mac } = await json(stdin)
assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ ignoreHTTPSErrors: true })
  page.setDefaultTimeout(10000)
  if (mac) await page.setViewportSize({ width: 390, height: 844 })
  const errors = []
  page.on('pageerror', (error) => errors.push(error.name))
  page.on('response', (res) => {
    if (res.status() >= 400) errors.push([res.status(), new URL(res.url()).pathname])
  })
  await page.goto(url + '/login')
  await page.fill('#login-name', 'admin')
  await page.fill('#login-password', password)
  await page.locator('button[type=submit]').click()
  await page.locator('#login-name').waitFor({ state: 'hidden', timeout: 10000 })
  if (mac) {
    await addMac(page)
    assert.deepEqual(errors, [])
    console.log(
      mac.verifyBoundary
        ? 'BLOCKED: macOS is a Rust extension. Mainline UI stopped at discovery without enrollment.'
        : 'PASS: stock mobile workspace, pre-pinned Mac, SFTP and new session',
    )
  } else {
    const limits = page.waitForResponse((r) => r.url().endsWith('/limits'))
    await page.locator('.thread-row').filter({ hasText: 'Live fixture' }).first().click({ timeout: 10000 })
    await page.getByText('Fixture reply appended', { exact: true }).first().waitFor({ timeout: 6000 })
    assert.equal((await limits).status(), 200)
    assert.equal((await (await limits).json()).available, false)
    await page.getByRole('button', { name: '工作计划', exact: true }).waitFor()
    const historyRow = page.locator('.thread-row').filter({ hasText: 'History fixture' }).first()
    await historyRow.waitFor()
    await page.getByRole('button', { name: '搜索会话', exact: true }).click()
    const search = page.getByRole('textbox', { name: '搜索会话' })
    await search.fill('Live fixture')
    await search.press('Enter')
    await historyRow.waitFor({ state: 'detached' })
    await page.locator('.thread-row').filter({ hasText: 'Live fixture' }).waitFor()
    const result = page.waitForResponse((r) => r.url().endsWith('/history-search'))
    await page.getByRole('button', { name: '搜索历史消息' }).click()
    assert.equal((await result).status(), 200)
    assert.equal((await result).headers()['x-rc-stub'], 'true')
    await page.getByText(/部分内容未能检查/).waitFor()
    await search.press('Escape')
    await historyRow.waitFor()
    const decline = page.getByRole('button', { name: '拒绝', exact: true }).first()
    const answer = page.waitForResponse((r) => r.url().endsWith('/responses'), { timeout: 8000 })
    await decline.click({ timeout: 6000 })
    assert.equal((await answer).status(), 200)
    const editor = page.getByRole('textbox', { name: '会话消息输入' })
    await editor.fill('Interactive fixture')
    const sent = page.waitForResponse((r) => r.url().endsWith('/messages'), { timeout: 10000 })
    await page.locator('.composer .send').click({ timeout: 8000 })
    assert.equal((await sent).status(), 200)
    assert.deepEqual(errors, [])
    console.log('PASS: Chromium chat, native human decision and follow-up')
  }
} finally {
  await browser.close()
}
async function addMac(page) {
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const button = (root, name) => root.getByRole('button', { name, exact: true })
  const panel = dialog('连接管理')
  const form = dialog('新增 SSH 连接')
  const requests = []
  page.on('request', (r) => {
    if (r.method() === 'POST') requests.push(new URL(r.url()).pathname)
  })
  await button(page, '展开导航侧栏').click()
  await button(page, '连接管理').click()
  await button(panel, '添加 Codex 设备').click()
  await form.getByLabel('主机 IP').fill(mac.address)
  await form.getByLabel('SSH 用户名').fill('bravo')
  await form.getByLabel('SSH 密码', { exact: true }).fill(mac.password)
  if (mac.verifyBoundary) {
    const path = '/api/v2/ssh-host-check'
    const [reply] = await Promise.all([
      page.waitForResponse((r) => new URL(r.url()).pathname === path),
      button(form, '验证并连接').click(),
    ])
    assert.ok(reply.ok())
    assert.equal((await reply.json()).sshPlatform, 'macos')
    const body = reply.request().postDataJSON()
    assert.deepEqual(Object.keys(body).sort(), ['address', 'linuxUser', 'port'])
    assert.ok(body.address === mac.address && body.linuxUser === 'bravo' && body.port === 22)
    const alert = form.getByRole('alert')
    await alert.waitFor()
    assert.ok((await alert.innerText()).trim() && !(await alert.innerText()).includes(mac.password))
    assert.ok(await button(form, '验证并连接').isEnabled())
    await button(form, '取消').click()
    await form.waitFor({ state: 'detached' })
    assert.deepEqual(requests, [path])
    return
  }
  const enrolled = page.waitForResponse((r) => r.url().endsWith('/enroll-ssh'))
  await button(form, '验证并连接').click()
  const { binding } = await (await enrolled).json()
  assert.equal(binding.sshPlatform, 'macos')
  assert.equal(binding.socketPath, 'macos-default')
  await panel.getByText('设备已就绪。', { exact: true }).waitFor()
  assert.equal(requests.filter((path) => path.endsWith('/enroll-ssh')).length, 1)
  const models = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith('/models'))
  await button(panel, '新建会话').click()
  const creation = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  await creation.waitFor()
  assert.equal((await (await models).json()).available, false)
  await button(creation, '工作目录').click()
  await button(creation, '浏览目录').click()
  await button(creation, 'work').click()
  await creation.getByLabel('当前目录').filter({ hasText: '/Users/bravo/work' }).waitFor()
  await button(creation, '选择此目录').click()
  assert.equal(
    requests.some((path) => path.endsWith('/threads')),
    false,
  )
  const posted = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/threads'))
  await button(creation, '创建会话').click()
  const response = await posted
  assert.ok(response.ok(), String(response.status()))
  assert.equal((await response.json()).state, 'confirmed')
  await creation.waitFor({ state: 'detached' })
  assert.equal(requests.filter((path) => path.endsWith('/threads')).length, 1)
}
