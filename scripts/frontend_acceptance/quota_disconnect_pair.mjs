import { setTimeout as wait } from 'node:timers/promises'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, button, login, password, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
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
let edit = false
const appearance = api + 'appearance'
function guard(req) {
  if (permit(s, req)) return true
  if (!edit || req.method() !== 'PUT' || req.url() !== appearance || mode !== 'python') return false
  const payload = req.postDataJSON()
  if (payload.revision !== 0 || payload.settings.statusFields.join() !== 'quota') return false
  edit = false
  return true
}
function stream() {
  const state = (window.testStream = { opened: 0, closed: 0 })
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(target, args) {
      if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw Error('unexpected socket')
      const ws = new target(...args)
      ws.addEventListener('open', () => state.opened++)
      ws.addEventListener('close', () => state.closed++)
      state.interrupt = () => ws.close()
      return ws
    },
  })
}
async function capture() {
  await s.page.evaluate((url) => {
    if (new URL(url).origin !== location.origin) throw Error('unexpected scope')
    const original = window.fetch
    const gates = [0, 1, 2].map(() => {
      let release
      const done = new Promise((resolve) => {
        release = resolve
      })
      return { done, release }
    })
    const state = (window.limitGate = {
      attempts: 0,
      resume: (i) => gates[i].release(),
      restore() {
        window.fetch = original
        gates[2].release()
      },
    })
    window.fetch = async (...args) => {
      if (args[1]?.method !== 'GET') return original(...args)
      if (new URL(args[0], location.origin).href !== url) {
        // Other catalog reads can overlap the cookie change. Deliver the
        // quota denial first, then release any other real 401 responses.
        const response = await original(...args)
        if (state.waiting && response.status === 401) await gates[2].done
        return response
      }
      const i = state.attempts++
      if (i === 0) {
        state.start = performance.now()
        state.first = args[1].signal
        const response = await original(...args)
        const payload = await response.clone().json()
        state.held =
          response.ok &&
          payload.items[0].label === 'Quota fixture late' &&
          payload.items[0].windows[0].usedPercent === 91
        await gates[0].done
        state.returned = true
        return response
      }
      if (i === 1) {
        state.second = args[1].signal
        state.waiting = true
        await gates[1].done
      }
      return original(...args)
    }
  }, s.base + '/limits')
}
async function reconnect() {
  const { page, quota, requests, base, view, activate } = s
  await activate(quota)
  await view.waitFor()
  const old = view.getByText('暂时无法更新，显示上次有效额度。', { exact: true })
  await wait(32000)
  await signal('tick')
  await page.waitForFunction(() => window.limitGate.held)
  await page.evaluate(() => window.testStream.interrupt())
  await page.waitForFunction(() => window.testStream.closed === 1 && window.limitGate.first.aborted)
  await old.waitFor()
  await page.evaluate(() => window.limitGate.resume(0))
  await page.waitForFunction(() => window.testStream.opened === 2 && window.limitGate.returned)
  await page.locator('main.chat h2').filter({ hasText: 'alpha refreshed' }).waitFor()
  const age = await page.evaluate(() => performance.now() - window.limitGate.start)
  check(
    'W20-066',
    requests.filter((u) => u === base + '/limits').length === 2 &&
      (await old.isVisible()) &&
      (await quota.getAttribute('title')) === '额度 75% · 60% · 上次读取' &&
      (await view.getByText('Quota fixture before', { exact: true }).isVisible()) &&
      !(await view.getByText('Quota fixture late', { exact: true }).count()),
    '在真实成功额度响应进入应用之前关闭本页 WSS，原信号取消。释放迟到响应并完成重连后，原窗口仍保留旧值和标记',
  )
  return Math.max(0, 32000 - age)
}
async function expire(delay) {
  const { page, view, strip, base, writes } = s
  await wait(delay)
  await signal('tick')
  await page.waitForFunction(() => window.limitGate.waiting)
  const [denied, recheck] = await Promise.all([
    page.waitForResponse(base + '/limits'),
    page.waitForResponse(api + 'auth/session'),
    (async () => {
      await page.context().clearCookies()
      await page.evaluate(() => window.limitGate.resume(1))
    })(),
  ])
  await page.getByRole('heading', { name: '登录工作台', exact: true }).waitFor()
  const state = await page.evaluate(() => {
    const gate = window.limitGate
    gate.restore()
    return {
      aborted: gate.second.aborted,
      count: gate.attempts,
      stored: [localStorage, sessionStorage].some((s) =>
        Object.values(s).some((v) => v.includes('Quota fixture')),
      ),
    }
  })
  check(
    'W20-064',
    denied.status() === 401 &&
      denied.request().method() === 'GET' &&
      recheck.ok() &&
      (await recheck.json()).authenticated === false &&
      !(await view.count()) &&
      !(await strip.count()),
    '仅清空当前隔离上下文 Cookie，额度 GET 真实 401，匿名复核后工作台整体移除，不再展示旧值',
  )
  check(
    'W20-070',
    state.aborted &&
      state.count === 2 &&
      !(await page.locator('.workspace').count()) &&
      !s.writesOnly().length &&
      writes.filter((u) => u === api + 'auth/login').length === 1,
    '身份失效引发工作台卸载，最后一次额度请求的合并信号已取消且没有重放',
  )
  assert.ok(!state.stored)
}
async function fresh() {
  const { page, activate, strip, base, fold, secondary, quota } = s
  const read = page.waitForResponse(base + '/limits')
  await login(page, 'admin', password, activate)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  if (!(await strip.isVisible())) await activate(row)
  const response = await read
  const data = await response.json()
  await strip.waitFor()
  if ((await fold.isVisible()) && (await fold.getAttribute('aria-expanded')) === 'false') await activate(fold)
  await secondary.waitFor()
  const reset = secondary.locator('.quota-reset-control')
  check(
    'W20-069',
    response.ok() &&
      data.available &&
      data.items.length === 2 &&
      data.items[0].id === 'empty' &&
      data.items[1].id === 'fresh' &&
      !(await page.getByText(/Quota fixture/).count()) &&
      (await page.evaluate(
        () =>
          ![localStorage, sessionStorage].some((s) =>
            Object.values(s).some((v) => v.includes('Quota fixture')),
          ),
      )),
    '同一合成账号重新登录必须重新查询额度，旧分组不再展示，Web Storage 未发现旧额度标记',
  )
  check(
    'W20-072',
    !data.items[0].windows.length &&
      data.items[1].windows[0].usedPercent === 7 &&
      !(await quota.count()) &&
      (await reset.textContent()) === '重置 —',
    '第一组无窗口且第二组有效，不借用第二组构造百分比入口，重置摘要回到横线',
  )
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  await activate(button(page, '系统设置'))
  const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
  await activate(settings.getByRole('tab', { name: '状态', exact: true }))
  for (const name of [
    '模型',
    '推理强度',
    'Git 分支',
    '上下文',
    '连接状态',
    '权限',
    '重置时间',
    '重置倒计时',
  ]) {
    const option = settings.getByRole('checkbox', { name, exact: true })
    assert.ok(await option.isChecked())
    await activate(option)
  }
  edit = true
  const [saved] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    activate(button(settings, '保存设置')),
  ])
  assert.ok(saved.ok() && !edit && (await saved.json()).settings.statusFields.join() === 'quota')
  await settings.getByText('已保存', { exact: true }).waitFor()
  await activate(button(settings, '关闭设置'))
  await settings.waitFor({ state: 'detached' })
  if (narrow) await activate(row)
  await strip.waitFor()
  await fold.waitFor({ state: 'detached' })
  check(
    'W20-242',
    (await strip.locator('.status-row').count()) === 2 &&
      !(await strip.textContent()).trim() &&
      !(await quota.count()) &&
      !(await fold.count()) &&
      !s.writesOnly().length,
    '仅保留账户额度字段且首组为空，两行分组存在，没有正文、额度按钮或折叠按钮',
  )
}
async function run(page, writes, activate) {
  await page.addInitScript(stream)
  await attach(s, page, writes, async (el) => {
    if (mode === 'python' && (await el.getAttribute('data-thread-id'))) await wait(2200)
    await activate(el)
  })
  if (mode === 'rust') {
    check(
      'FE8.Rust.quota_disconnect.blocked',
      !s.usage.available && !(await s.quota.count()) && !s.writesOnly().length,
      '占位额度无有效刷新对象，跳过依赖可用额度的链路',
    )
    return
  }
  await capture()
  await expire(await reconnect())
  await fresh()
}
await pair(() => fixture(narrow, run, guard))
