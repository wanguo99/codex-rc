// The handoff gate controls timing only. No response, status or body is replaced.
import assert from 'node:assert/strict'
import { api, origin, password, login, narrow, fixture, pair, check, button } from './registry_fixture.mjs'
import { stage, until, one } from './interaction_pair.mjs'
const variant = process.env.RC_TASK_SCENARIO
function observe() {
  const read = window.fetch,
    details = Promise.withResolvers(),
    index = Promise.withResolvers()
  const state = (window.openGate = { release: details.resolve, show: index.resolve, calls: 0 })
  window.fetch = async function (input, options) {
    const path = new URL(input, location.href).pathname
    if (options?.method === 'GET' && path.endsWith('/interactions')) {
      state.calls++
      await details.promise
    }
    const response = await Reflect.apply(read, this, arguments)
    if (options?.method === 'GET' && path.endsWith('/pending') && response.ok && state.waitEmpty) {
      const data = await response.clone().json()
      if (data.complete && !data.items.length) {
        state.retired = true
        await index.promise
      }
    }
    return response
  }
}
const focused = (el) => el.evaluate((node) => document.activeElement === node)
async function run(page, writes, activate, ready) {
  await page.addInitScript(observe)
  const initial = page.waitForResponse(api + 'targets')
  const current = page.waitForResponse(async (r) => {
    if (!r.ok() || !r.url().endsWith('/pending')) return false
    const data = await r.json().catch(() => null)
    return data?.complete && data.items.length === 1 && data.items[0].pendingKeys.length === 1
  })
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const target = one((await (await initial).json()).items)
  const source = await current
  const exact = await source.json()
  const item = one(exact.items)
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const details = base + '/threads/' + encodeURIComponent(item.threadId) + '/interactions'
  assert.ok(
    source.url() === base + '/pending' &&
      source.request().headers()['x-rc-device'] === session.deviceId &&
      exact.epoch &&
      exact.targetId === target.id,
  )
  const owner = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha current', { exact: true }) })
  const row = owner.locator('.thread-row')
  const trigger = button(owner, '快捷处理 alpha current')
  const dock = page.locator('.interaction-dock')
  const expand = dock.locator('.interaction-banner-main')
  const dot = owner.locator('.red-dot.big')
  await trigger.waitFor({ state: 'attached' })
  await page.waitForFunction(() => window.openGate.calls > 0)
  assert.ok(!(await dock.count()) && (await owner.getAttribute('data-thread-id')) === item.threadId)
  await trigger.focus()
  assert.ok(await focused(trigger))
  await trigger.press('Enter')
  await expand.waitFor()
  await until(() => focused(expand))
  await dock
    .getByText(/正在核对请求/)
    .first()
    .waitFor()
  assert.ok(!(await dock.locator('.option:enabled').count()))
  if (variant === 'move') {
    await row.focus()
    assert.ok(await focused(row))
  }
  if (variant === 'empty') {
    await page.evaluate(() => (window.openGate.waitEmpty = true))
    await stage('retire')
    await page.waitForFunction(() => window.openGate.retired)
  }
  const detail = page.waitForResponse(
    async (r) => r.ok() && r.url() === details && !!(await r.json().catch(() => null)),
  )
  await page.evaluate(() => window.openGate.release())
  const response = await detail
  const data = await response.json()
  assert.ok(
    data.targetId === target.id &&
      data.threadId === item.threadId &&
      data.epoch === exact.epoch &&
      response.request().headers()['x-rc-device'] === session.deviceId,
  )
  const quiet = () => !writes.some((u) => u.endsWith('/responses') || u.endsWith('/messages'))
  if (variant === 'empty') {
    await dock
      .getByText(/正在核对请求/)
      .first()
      .waitFor({ state: 'hidden' })
    check(
      'W18-654',
      !data.pending.length &&
        !data.needsAttention &&
        !data.pendingUncertain &&
        quiet() &&
        (await dot.isVisible()) &&
        !(await button(dock, '拒绝').count()) &&
        !(await dock.locator('.interaction-banner-actions,.request-card').count()),
      '旧摘要仍在时，实读详情已无原生请求。未生成默认决定或发出答复，随后放行完整空索引',
    )
    await page.evaluate(() => window.openGate.show())
  } else {
    const deny = button(dock, '拒绝')
    await deny.waitFor()
    await until(() => deny.isEnabled())
    const request = one(data.pending)
    const same =
      request.key === one(item.pendingKeys) &&
      request.method === 'item/commandExecution/requestApproval' &&
      !request.submitted
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    if (variant === 'move') {
      check(
        'W18-567',
        same && quiet() && (await focused(row)) && !(await focused(expand)),
        '快捷处理预览尚无详情时把焦点移到原会话行。真实详情回包并开启控件后焦点仍在该行，未打开会话或提交决定',
      )
    } else {
      if (ready) await ready(dock)
      check(
        'W18-566',
        same && quiet() && (await focused(expand)) && (await dot.isVisible()),
        ready
          ? '原详情暂缓时键盘前置核对提示，真实详情就绪后同意本次获焦，Shift+Tab 回到展开按钮，未提交决定'
          : '原详情暂缓时键盘从会话快捷处理前置核对提示，焦点先到展开，再由实读完整详情替换占位，当前展开按钮仍获焦。未触发决定',
      )
    }
    await stage('retire')
  }
  await dot.waitFor({ state: 'detached' })
  await dock.waitFor({ state: 'detached' })
  assert.ok(quiet() && (await row.isVisible()))
}
export { run }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run))
