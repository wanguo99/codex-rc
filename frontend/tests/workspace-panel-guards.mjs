import assert from 'node:assert/strict'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const settled = (page) =>
  page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
const active = (node) => node.evaluate((el) => el === document.activeElement)
function pass(id) {
  console.log(JSON.stringify({ engine, id }))
}
async function run(test, options = {}) {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const errors = []
    page.on('pageerror', (e) => errors.push(e.name))
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.evaluate(() => {
      window.panelEscapes = 0
      window.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') window.panelEscapes++
      })
    })
    await test(ctx, options)
    assert.equal(await page.evaluate(() => window.panelEscapes), 0)
    for (const key of [
      'commandWrites',
      'interactionWrites',
      'lifecycleWrites',
      'environmentWrites',
      'enrollmentAttempts',
    ])
      assert.equal(ctx[key].length, 0, key)
    assert.deepEqual(errors, [])
  }, options)
}

async function administration({ page, api }, options) {
  const methods = []
  const user = {
    id: 'fixture-user',
    username: 'fixture',
    platformRole: 'admin',
    enabled: true,
    mustChangePassword: false,
    departed: false,
    createdAt: 1,
  }
  // Synthetic administration responses only. No code or password may reach the DOM during verification.
  await page.route(
    /\/api\/v2\/admin\/(?:users(?:\/generated)?|open-invitations|account-tickets)$/,
    (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      methods.push(request.method() + ' ' + path.slice(api.length))
      if (request.method() === 'GET')
        return route.fulfill({ json: { items: path.endsWith('/users') ? [user] : [] } })
      if (path.endsWith('/users/generated'))
        return route.fulfill({
          json: {
            user: { ...user, id: 'test-only', username: 'test-only', platformRole: 'user' },
            initialPassword: 'x'.repeat(18),
          },
        })
      return route.fulfill({ status: 405, json: {} })
    },
  )
  const panel = dialog(page, '用户管理')
  const rail = page.locator('.tool-rail')
  const management = button(page, '用户管理')
  const other = await button(page, '连接管理').elementHandle()
  await management.click()
  await panel.getByRole('table').waitFor()
  await panel.getByRole('tab', { name: '创建用户' }).click()
  await panel.getByLabel('开户方式').selectOption('random')
  const field = panel.getByLabel('用户名', { exact: true })
  await field.fill('test-only')
  const gate = Promise.withResolvers()
  const outputAppeared = await panel.evaluateHandle((root) => {
    let appeared = false
    const observer = new MutationObserver((records) => {
      for (const record of records)
        for (const node of record.addedNodes) {
          if (
            node instanceof Element &&
            (node.matches('input[readonly]') || node.querySelector('input[readonly]'))
          )
            appeared = true
        }
    })
    observer.observe(root, { childList: true, subtree: true })
    return () => {
      observer.disconnect()
      return appeared
    }
  })
  let rechecks = 0
  await page.route('**/api/v2/auth/session', async (route) => {
    rechecks++
    await gate.promise
    await route.fallback()
  })
  try {
    await Promise.all([page.waitForRequest('**/api/v2/auth/session'), button(panel, '创建用户').click()])
    await field.press('Escape')
    await settled(page)
    assert.ok(await panel.isVisible())
    assert.ok(await button(panel, '关闭管理面板').isDisabled())
    assert.ok(await rail.evaluate((e) => e.inert))
    await other.evaluate((e) => {
      e.focus()
      e.click()
    })
    assert.ok(await active(field))
    assert.equal(await panel.locator('input[readonly]').count(), 0)
    assert.deepEqual(
      methods.filter((method) => method.startsWith('POST')),
      ['POST /admin/users/generated'],
    )
    pass('W04-006.locked')
    // Keep the same user, device and workspace. Only the synthetic account loses the admin role.
    options.updates = undefined
  } finally {
    gate.resolve()
  }
  await panel.waitFor({ state: 'detached' })
  await settled(page)
  assert.equal(await management.count(), 0)
  assert.equal(await page.locator('input[readonly]').count(), 0)
  assert.equal(await outputAppeared.evaluate((read) => read()), false)
  assert.equal(await rail.evaluate((e) => e.inert), false)
  assert.equal(rechecks, 1)
  assert.equal(methods.filter((m) => m === 'GET /admin/users').length, 1)
  assert.equal(await page.locator('.thread-row').count(), 3)
  await button(page, '连接管理').press('Enter')
  await dialog(page, '连接管理').waitFor()
  assert.equal(await management.count(), 0)
  pass('W04-006.revoked')
}

async function connections({ page }) {
  assert.equal(await button(page, '用户管理').count(), 0)
  const open = button(page, '连接管理')
  const parent = page.locator('[role=dialog][aria-label="连接管理"]')
  const add = button(parent, '添加 Codex 设备')
  let reads = 0
  await page.route('**/api/v2/targets', (route) => {
    reads++
    return route.fulfill({ json: { items: [] } })
  })
  await open.press('Enter')
  await parent.getByText('还没有 SSH 连接', { exact: true }).waitFor()
  assert.equal(await parent.locator('.environment-card').count(), 0)
  assert.equal(reads, 1)
  pass('W06-006.empty')
  const other = await button(page, '系统设置').elementHandle()
  await add.click()
  const nested = dialog(page, '新增 SSH 连接')
  await nested.waitFor()
  await settled(page)
  assert.ok(await parent.evaluate((e) => e.inert))
  assert.ok(await other.evaluate((e) => !!e.closest('[inert]')))
  await other.evaluate((e) => {
    e.focus()
    e.click()
  })
  assert.ok(await nested.evaluate((e) => e.contains(document.activeElement)))
  await page.keyboard.press('Escape')
  await nested.waitFor({ state: 'detached' })
  await settled(page)
  assert.equal(await parent.evaluate((e) => e.inert), false)
  assert.ok(await active(add))
  assert.equal(await dialog(page, '系统设置').count(), 0)
  assert.equal(reads, 1)
  pass('W06-006.nested')
  await page.keyboard.press('Escape')
  await parent.waitFor({ state: 'detached' })
  await settled(page)
  assert.ok(await active(open))
  pass('W06-006.unlocked')
}

async function settings({ page, api }, { hasTouch, personal }) {
  const id = hasTouch ? 'W24-015' : 'W24-014'
  if (hasTouch) await page.setViewportSize({ width: 390, height: 844 })
  const activate = (node) => (hasTouch ? node.tap() : node.click())
  const panel = dialog(page, '系统设置')
  const opener = button(page, hasTouch ? '展开导航侧栏' : '系统设置')
  const trigger = button(dialog(page, '导航侧栏'), '系统设置')
  const close = button(panel, '关闭设置')
  const save = button(panel, '保存设置')
  const theme = panel.getByLabel('主题', { exact: true })
  const width = panel.getByLabel('正文宽度百分比', { exact: true })
  const root = page.locator('html')
  const writes = []
  const gate = Promise.withResolvers()
  const path = api + '/appearance'
  // Hold only the PUT response. Reads continue to use the same synthetic record.
  await page.route('**' + path, async (route) => {
    const request = route.request()
    if (request.method() !== 'PUT') return route.fallback()
    const { revision, settings } = request.postDataJSON()
    writes.push([revision, settings.theme, settings.chatWidth])
    if (revision !== personal.revision) return route.fulfill({ status: 409, json: { detail: '旧版本' } })
    const saved = { revision: revision + 1, settings }
    Object.assign(personal, saved)
    await gate.promise
    return route.fulfill({ json: saved })
  })
  const open = async () => {
    await activate(opener)
    if (hasTouch) await activate(trigger)
    await save.waitFor()
    await settled(page)
    return [await theme.inputValue(), await width.inputValue()]
  }
  const dismiss = async () => {
    await activate(close)
    await panel.waitFor({ state: 'detached' })
    await settled(page)
    assert.ok(await active(opener))
  }
  const before = await open()
  const previous = await root.getAttribute('data-theme')
  const next = previous === 'light' ? 'dark' : 'light'
  await theme.selectOption(next)
  await width.fill('73')
  await dismiss()
  assert.deepEqual(writes, [])
  assert.equal(personal.revision, 0)
  assert.deepEqual(await open(), before)
  assert.equal(await root.getAttribute('data-theme'), previous)
  pass(id + '.discard')
  let moved, applied
  try {
    await theme.selectOption(next)
    await width.fill('75')
    await Promise.all([
      page.waitForRequest((r) => new URL(r.url()).pathname === path && r.method() === 'PUT'),
      activate(save),
    ])
    await settled(page)
    assert.deepEqual(writes, [[0, next, 75]])
    assert.ok(await save.isDisabled())
    assert.ok(await close.isEnabled())
    await width.fill('79')
    if (hasTouch) {
      const inactive = panel.getByRole('tab', { name: '外观', exact: true })
      const selected = panel.getByRole('tab', { name: '交互', exact: true })
      await selected.press('Space')
      await close.press('Tab')
      assert.equal(await inactive.getAttribute('tabindex'), '-1')
      assert.ok(await active(selected))
      await close.press('Shift+Tab')
      assert.ok(await active(button(panel, '恢复默认')))
      pass('W24-192.disabled-cycle')
    }
    await dismiss()
    assert.equal(await root.getAttribute('data-theme'), previous)
    await page.keyboard.press('Tab')
    moved = await page.evaluateHandle(() => document.activeElement)
    assert.ok(
      await moved.evaluate(
        (e) => e !== document.body && !e.closest('[inert]') && e.getClientRects().length > 0,
      ),
    )
    assert.ok(!(await active(opener)))
    applied = page.waitForResponse(
      (r) => new URL(r.url()).pathname === path && r.request().method() === 'PUT',
    )
  } finally {
    gate.resolve()
  }
  assert.ok((await applied).ok())
  await page.waitForFunction((value) => document.documentElement.dataset.theme === value, next)
  await settled(page)
  assert.ok(await moved.evaluate((e) => e.isConnected && document.activeElement === e))
  assert.equal(await panel.count(), 0)
  assert.equal(await page.getByText('已保存', { exact: true }).count(), 0)
  assert.deepEqual(await open(), [next, '75'])
  assert.equal(personal.revision, 1)
  assert.deepEqual(writes, [[0, next, 75]])
  pass(id + '.late')
}
// Keep a valid launcher as the positive control. Invalidate only the original
// element in the other cases and observe focus events on the actual close path.
async function unavailableFocus({ page }) {
  const opener = button(page, '系统设置')
  const panel = dialog(page, '系统设置')
  const close = button(panel, '关闭设置')
  async function closeWith(state, moved) {
    await opener.press('Enter')
    await button(panel, '保存设置').waitFor()
    const target = await opener.elementHandle()
    const probe = await target.evaluateHandle((node, state) => {
      const saved = node.cloneNode(false)
      let focusCount = 0
      const onFocus = () => focusCount++
      node.addEventListener('focus', onFocus)
      if (state === 'disabled') node.disabled = true
      if (state === 'inert') node.inert = true
      if (state === 'hidden') node.style.display = 'none'
      if (state === 'negative') node.tabIndex = -1
      return () => {
        node.removeEventListener('focus', onFocus)
        const expectedState = {
          available: node.tabIndex >= 0 && !node.matches(':disabled') && !!node.getClientRects().length,
          disabled: node.matches(':disabled'),
          inert: node.inert,
          hidden: node.getClientRects().length === 0,
          negative: node.tabIndex === -1,
        }
        const result = [node.isConnected, expectedState[state], focusCount, document.activeElement === node]
        for (const key of ['disabled', 'inert', 'style', 'tabindex']) {
          const value = saved.getAttribute(key)
          if (value === null) node.removeAttribute(key)
          else node.setAttribute(key, value)
        }
        return result
      }
    }, state)
    const competitor = button(page, '使用教程')
    if (moved) {
      await close.evaluate(
        (e, other) => e.addEventListener('keydown', () => other.focus(), { once: true }),
        await competitor.elementHandle(),
      )
    }
    await close.press('Escape')
    await panel.waitFor({ state: 'detached' })
    await settled(page)
    const restore = state === 'available' && !moved
    assert.deepEqual(await probe.evaluate((read) => read()), [true, true, Number(restore), restore], state)
    if (moved) assert.ok(await active(competitor))
    pass(moved ? 'W24-192.' + state + '.moved' : 'W24-191.' + state)
  }
  for (const moved of [false, true])
    for (const state of ['available', 'disabled', 'inert', 'hidden', 'negative'])
      await closeWith(state, moved)
}
await run(administration, { updates: [] })
// Pause the unrelated opening version frame so it cannot initiate its own directory refresh.
await run(connections, { holdVersions: () => true })
for (const hasTouch of [false, true])
  await run(settings, { hasTouch, personal: { revision: 0, settings: null } })
await run(unavailableFocus)
