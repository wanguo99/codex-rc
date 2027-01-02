// A missing panel must leave the preserved editor usable, including after a
// phone drawer closes. The original W24 cases also require no startup retry.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const phone = { hasTouch: true, viewport: { width: 390, height: 820 } }
const settings = '系统设置'
const tutorial = '使用教程'
const version = '版本信息'
const draft = '等待分包的未发送草稿'

async function scenario(ctx, mobile, name, cancel) {
  const { page, controls, sessionRow, commandWrites } = ctx
  page.setDefaultTimeout(5000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const click = (target) => (mobile ? target.tap() : target.click())
  const open = async () => {
    await click(sessionRow('项目 A').locator('.thread-row'))
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await page.locator('.attach-button:enabled').waitFor()
  }
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const rail = button(page, '展开导航侧栏')
  await open()
  await editor.fill(draft)
  if (mobile) {
    await button(page, '返回会话列表').tap()
    await rail.tap()
  } else await button(page, '固定侧栏').click()

  const entry = name === version ? page.getByTitle(version, { exact: true }) : button(page, name)
  const chunk = name === tutorial ? 'TutorialPanel' : 'SettingsDialog'
  const script = '**/assets/' + chunk + '-*.js'
  const workspace = await page.locator('.workspace').elementHandle()
  const writes = []
  page.on('request', (request) => {
    if (request.method() !== 'GET' && request.url().endsWith('/appearance')) writes.push(request.method())
  })
  const release = Promise.withResolvers()
  await page.route(script, async (route) => {
    assert.equal(route.request().method(), 'GET')
    if (cancel) {
      await release.promise
      return route.fallback()
    }
    return route.abort('failed')
  })
  try {
    const [loaded, fetched] = await Promise.all([
      cancel
        ? page.waitForRequest(script)
        : page.waitForEvent('requestfailed', (request) => request.url().includes('/assets/' + chunk + '-')),
      name === settings ? page.waitForResponse('**/api/v2/appearance') : null,
      click(entry),
    ])
    assert.equal(loaded.method(), 'GET')
    if (fetched) assert.ok(fetched.ok() && fetched.request().method() === 'GET')
    if (cancel) {
      await page.getByRole('dialog').locator('button:focus').waitFor()
      await page.keyboard.press('Escape')
      await rail.and(page.locator(':focus')).waitFor()
      const pending = page.waitForResponse(script)
      release.resolve()
      assert.ok((await pending).ok())
    }
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
    assert.equal(await page.getByRole('dialog', { name, exact: true }).count(), 0)
    assert.equal(await editor.inputValue(), draft)
    assert.ok(
      await workspace.evaluate((el) => el.isConnected && !sessionStorage.getItem('codex-rc.startup-retry')),
    )
    // A disabled subtree can still satisfy inputValue(). Check focus, then
    // use real pointer and keyboard actions through the restored controls.
    const trigger = mobile ? rail : entry
    await trigger.and(page.locator(':focus')).waitFor()
    const failure = page.getByText(/加载失败.*刷新/)
    if (cancel) assert.equal(await failure.count(), 0)
    else await failure.waitFor()
    if (mobile) {
      await rail.tap()
      await button(page, '会话列表').tap()
      await open()
    }
    await click(editor)
    assert.equal(await editor.inputValue(), draft)
    await page.keyboard.press('End')
    await page.keyboard.insertText('继续')
    assert.equal(await editor.inputValue(), draft + '继续')
    assert.equal(await page.getByRole('dialog').count(), 0)
    assert.deepEqual(writes, [])
    assert.deepEqual(commandWrites, [])
    assert.deepEqual(ctx.environmentWrites, [])
  } finally {
    release.resolve()
  }
}

for (const [id, name] of [
  ['W24-736', settings],
  ['W24-737', version],
  ['W24-738', tutorial],
]) {
  for (const mobile of [true, false])
    test(`${id} ${name} chunk failure restores navigation and editing · mobile=${mobile}`, () =>
      withWorkspaceFixture((ctx) => scenario(ctx, mobile, name, false), mobile ? phone : {}))
  if (name !== version)
    test(`${id} cancelling a delayed ${name} does not reopen or refocus it`, () =>
      withWorkspaceFixture((ctx) => scenario(ctx, true, name, true), phone))
}
