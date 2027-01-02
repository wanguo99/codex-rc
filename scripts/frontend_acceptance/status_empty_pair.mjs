import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, button, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, closeSettings } from './status_controls_pair.mjs'
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const s = {}
async function signal(name) {
  assert.ok(socketPath?.endsWith('/plan.sock'))
  const socket = createConnection(socketPath)
  try {
    const done = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write(name + '\n')
    assert.equal((await done)[0].toString(), 'ok')
  } finally {
    socket.destroy()
  }
}
const active = (locator) => locator.evaluate((el) => el === document.activeElement)
const python = mode === 'python'
async function catalogs(entry) {
  const { settings, path, page, activate, upper, choice, effort, apply, applyPolicy, profile } = s
  assert.ok(await entry.isEnabled())
  const [models, profiles] = await Promise.all([
    page.waitForResponse(path + '/models'),
    page.waitForResponse(path + '/permission-profiles'),
    activate(entry),
  ])
  await settings.waitFor()
  await settings.getByText('读取原生配置…', { exact: true }).waitFor({ state: 'detached' })
  assert.ok(
    [models, profiles].every(
      (r) => r.ok() && r.request().method() === 'GET' && (r.headers()['x-rc-stub'] === 'true') !== python,
    ),
  )
  assert.ok(!(await models.json()).items.length && !(await profiles.json()).items.length)
  const locked =
    (await choice.isDisabled()) &&
    (await effort.isDisabled()) &&
    (await profile.isDisabled()) &&
    (await apply.isDisabled()) &&
    (await applyPolicy.isDisabled())
  if (entry === s.model) {
    if (python) {
      const option = choice.locator('option:checked')
      check(
        'W20-136',
        locked &&
          (await choice.inputValue()) === 'demo' &&
          (await option.isDisabled()) &&
          (await option.textContent()).trim() === 'demo（目录未提供）' &&
          !(await settings.locator('.error').count()),
        '两份真实目录均为空，不自动替换会话旧模型，模型、推理、权限和两组应用按钮全部禁用',
      )
    } else check('FE8.Rust.empty.blocked', locked, '双占位响应无有效条目，未当作正常空目录通过')
  }
  assert.ok(locked && (await active(upper)))
  return closeSettings(s, entry, () => activate(upper))
}
async function context() {
  const { secondary, page, path } = s
  const field = secondary.locator('.context-control')
  const sample = async (expected) => {
    const response = page.waitForResponse(async (r) => {
      if (r.url() !== path + '/control' || !r.ok()) return false
      const body = await r.json()
      return (
        body.epoch === s.epoch && body.thread.id === s.id && body.thread.contextRemainingPercent === expected
      )
    })
    await signal('usage')
    const data = await (await response).json()
    await field.filter({ hasText: '上下文 ' + expected + '%' }).waitFor()
    return data.thread.tokenUsage
  }
  const first = await sample(74)
  const short = await sample(0)
  check(
    'W20-006',
    first.modelContextWindow === 112000 &&
      first.last.totalTokens === 38500 &&
      first.total.totalTokens === 990000 &&
      short.modelContextWindow === 12000 &&
      short.last.totalTokens === 3000 &&
      (await field.textContent()).trim() === '上下文 0%',
    '最后用量按 12,000 预留折算 73.5% 显示 74%，与累计用量分离，再将模型窗口缩至预留量，显示 0%',
  )
}
async function quotaFocus() {
  const { page, activate, quota, view } = s
  const input = await page.getByLabel('会话消息输入', { exact: true }).elementHandle()
  await activate(quota)
  await view.waitFor()
  const close = button(view, '关闭额度详情')
  assert.ok(await active(close))
  await input.evaluate((el) => el.focus())
  await page.keyboard.press('Tab')
  check(
    'W20-101',
    (await active(close)) &&
      (await view.getAttribute('aria-modal')) === 'true' &&
      (await page.locator('main.chat').evaluate((el) => el.inert)) &&
      !s.writesOnly().length,
    '额度弹窗优先聚焦关闭，尝试聚焦聊天输入并按 Tab 仍在弹窗内，未启动终端',
  )
  await activate(close)
  await view.waitFor({ state: 'detached' })
}
async function run(page, writes, activate) {
  const initial = page.waitForResponse(api + 'targets')
  const read = page.waitForResponse((r) => r.url() === s.path + '/control')
  // Start the row's own 30s countdown between scheduled catalog reads.
  // Otherwise a simultaneous directory refresh can independently reread limits.
  await attach(s, page, writes, async (entry) => {
    if (python && (await entry.getAttribute('data-thread-id'))) await wait(2000)
    await activate(entry)
  })
  const view = await (await read).json()
  const target = (await (await initial).json()).items.find((item) => item.id === view.targetId)
  if (await s.fold.isVisible()) await activate(s.fold)
  await s.secondary.waitFor()
  const reset = s.secondary.locator('.reset-window')
  const windowStart = performance.now()
  if (python) {
    const [short, last] = s.usage.items[0].windows
    const now = await page.evaluate(() => Date.now() / 1000)
    check(
      'W20-091',
      Math.floor((short.resetsAt - now) / 60) === 3 &&
        (await reset.first().textContent()).endsWith('（剩余3m）'),
      '短窗口还剩三分多钟，仅显示三个整分钟',
    )
    check(
      'W20-092',
      last.resetsAt > now &&
        last.resetsAt < now + 60 &&
        (await reset.last().textContent()).endsWith('（剩余<1m）'),
      '第二窗未到期且不足一分钟，不显示零分钟',
    )
    await quotaFocus()
    await context()
  }
  const results = []
  for (const entry of [s.model, s.strength, s.policy]) results.push(await catalogs(entry))
  check(
    'W20-014',
    view.epoch === s.epoch &&
      view.thread.id === s.id &&
      view.thread.attached &&
      target.manageable &&
      target.connectionState === 'online' &&
      results.every(Boolean) &&
      !s.writesOnly().length,
    python
      ? '同一授权、在线、已接入会话，三处入口均能打开并关闭设置窗口'
      : '仅核对已接入会话的三处入口可达，Rust 占位窗口禁止应用',
  )
  if (python) {
    await reset.first().filter({ hasText: '（剩余2m）' }).waitFor({ timeout: 34000 })
    const elapsed = performance.now() - windowStart
    check(
      'W20-097',
      elapsed >= 26000 &&
        elapsed <= 35000 &&
        s.requests.filter((url) => url === s.base + '/limits').length === 1 &&
        (await page.evaluate(() => document.visibilityState === 'visible')),
      '保持前台约 30 秒，第一窗由剩余三分钟变为两分钟，无额外额度读取',
    )
  }
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
