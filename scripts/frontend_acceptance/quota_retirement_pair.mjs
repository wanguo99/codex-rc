import { setTimeout as wait } from 'node:timers/promises'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'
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
async function signOutFixture() {
  // This page runs solely on the ephemeral service. Retire its own session
  // while a real read is held inside the synthetic target. No identity or
  // cookie leaves this browser context.
  return s.page.evaluate(async () => {
    if (location.hostname !== '127.0.0.1' || location.protocol !== 'https:') throw Error('not a fixture')
    const session = await fetch('/api/v2/auth/session', { credentials: 'same-origin', cache: 'no-store' })
    const user = await session.json()
    if (!session.ok || !user.authenticated || user.user.username !== 'admin' || !user.deviceId) return false
    const out = await fetch('/api/v2/auth/logout', {
      method: 'POST',
      body: '{}',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'X-RC-Device': user.deviceId, 'Content-Type': 'application/json' },
    })
    return out.ok && (await out.json()).authenticated === false
  })
}
// Pause only the dispatch of the next authenticated limits GET. Wait for the
// app's own AbortSignal, then call fetch with that already-aborted signal.
// Do not insert a synthetic error, response, retry or browser clock.
async function timeout() {
  const { page, view, base, quota } = s
  const old = view.getByText('暂时无法更新，显示上次有效额度。', { exact: true })
  const attempted = await page.evaluate((url) => {
    const original = window.fetch
    if (new URL(url).origin !== location.origin) throw Error('not the fixture')
    const gate = (window.limitAttempt = {
      count: 0,
      reset() {
        window.fetch = original
      },
    })
    window.fetch = async (...args) => {
      if (args[1]?.method === 'GET' && new URL(args[0], location.origin).href === url) {
        gate.count++
        if (gate.count === 1) {
          const signal = args[1].signal
          gate.started = performance.now()
          if (!signal.aborted)
            await new Promise((resolve) => signal.addEventListener('abort', resolve, { once: true }))
          gate.elapsed = performance.now() - gate.started
          gate.timeout = signal.reason?.name === 'TimeoutError'
        }
      }
      return original(...args)
    }
    return true
  }, base + '/limits')
  assert.ok(attempted)
  await wait(32000)
  await signal('tick')
  await page.waitForFunction(() => window.limitAttempt.started !== undefined)
  await signal('tick')
  await page.locator('main.chat h2').filter({ hasText: 'alpha changed 2' }).waitFor()
  check(
    'W20-056',
    (await page.evaluate(() => window.limitAttempt.count === 1 && !window.limitAttempt.elapsed)) &&
      (await view.locator('progress').count()) === 2 &&
      !(await old.count()) &&
      (await quota.getAttribute('title')) === '额度 75% · 60%',
    '同代次刷新在途时，第二次目录变更已显示，额度仅一次尝试且仍显示旧值',
  )
  await old.waitFor({ timeout: 18000 })
  const result = await page.evaluate(() => {
    const { count, elapsed, timeout, started, reset } = window.limitAttempt
    reset()
    delete window.limitAttempt
    return { count, elapsed, timeout, age: performance.now() - started }
  })
  check(
    'W20-059',
    result.count === 1 &&
      result.timeout &&
      result.elapsed >= 11900 &&
      result.elapsed < 14500 &&
      (await quota.getAttribute('title')) === '额度 75% · 60% · 上次读取' &&
      (await old.isVisible()),
    '浏览器层暂缓一次 GET，真实约 12 秒后应用信号 TimeoutError，旧值被标记为上次读取',
  )
  return Math.max(0, 32000 - result.age)
}

async function expiry(delay) {
  const { page, quota, fold, secondary, view, base, writes } = s
  const url = base + '/limits'
  const reset = secondary.locator('.quota-reset-control')
  const panel = await view.elementHandle()
  const unavailable = view.getByText('账户额度不可用（并非无限额度）。', { exact: true })
  const response = page.waitForResponse(url, { timeout: 46000 })
  await wait(delay)
  await signal('tick')
  await signal('held')
  try {
    assert.ok(await signOutFixture())
  } finally {
    await signal('release')
  }
  const denied = await response
  assert.ok(
    denied.status() === 403 &&
      denied.request().method() === 'GET' &&
      (await denied.json()).detail === '授权已变化，请重新登录。',
  )
  await unavailable.waitFor({ timeout: 3500 })
  check(
    'W20-065',
    !(await quota.count()) &&
      !(await view.locator('progress').count()) &&
      !(await view.getByText('暂时无法更新，显示上次有效额度。', { exact: true }).count()),
    '在途额度读取因当前合成身份退出而收到真实 403，清除数值与旧值状态',
  )
  check(
    'W20-239',
    (await fold.getAttribute('aria-expanded')) === 'true' &&
      (await secondary.isVisible()) &&
      (await reset.textContent()).trim() === '重置 —' &&
      (await reset.getAttribute('title')) === '额度重置时间（浏览器本地时间）：未知',
    '百分比消失，重置摘要改为横线与未知，仍需折叠的长分支不重置已展开次行',
  )
  check(
    'W20-241',
    (await panel.evaluate((el) => el.isConnected)) &&
      (await unavailable.isVisible()) &&
      !(await view.locator('.quota-detail').count()) &&
      !(await view.getByText(/^更新于/).count()),
    '原窗口仍在，清除旧的分组、进度条和更新时间',
  )
  check(
    'W20-113',
    (await unavailable.isVisible()) &&
      !(await view.getByText(/^更新于/).count()) &&
      writes.filter((u) => u === api + 'auth/logout').length === 1 &&
      !s.writesOnly().length,
    '额度不可用不代表无限，合成浏览器仅注销自身，未发送任何目标命令',
  )
}
async function run(page, writes, activate) {
  await attach(s, page, writes, async (entry) => {
    if (mode === 'python' && (await entry.getAttribute('data-thread-id'))) await wait(2200)
    await activate(entry)
  })
  if (mode === 'rust') {
    check(
      'FE8.Rust.retirement.blocked',
      !s.usage.available && !(await s.quota.count()) && !s.writesOnly().length,
      '额度占位时没有可读数值，未进入额度退场路径',
    )
    return
  }
  await s.fold.waitFor()
  await activate(s.fold)
  await s.secondary.waitFor()
  await activate(s.quota)
  await s.view.waitFor()
  assert.ok((await s.view.locator('progress').count()) === 2)
  await expiry(await timeout())
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
