// All successful replies come from the temporary service. Gate only their
// delivery/decoding in this browser. Keep signals, credentials and values in
// the context; report only boolean observations or counts.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  button,
  menu,
  login,
  password,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const session = auth + 'session'
const targets = api + 'targets'
const click = (el) => el.click()
const empty = (page) => page.locator('.connections-empty')
function observe({ session, targets, mode }) {
  if (location.search === '?fixture=notice') return
  const state = (window.reads = { session: [], targets: [], events: [] })
  const later = window.setTimeout,
    cancel = window.clearTimeout,
    send = window.fetch
  const add = AbortSignal.prototype.addEventListener,
    remove = AbortSignal.prototype.removeEventListener
  let link, deadline
  const deadlines = new Map()
  window.addEventListener('codex-rc:read-connection-lost', () => state.events.push('lost'))
  window.addEventListener('codex-rc:read-connection-restored', () => state.events.push('restored'))
  AbortSignal.prototype.addEventListener = function (type, listener, options) {
    if (type === 'abort' && options?.once) link = { outer: this, listener }
    return add.call(this, type, listener, options)
  }
  AbortSignal.prototype.removeEventListener = function (type, listener, options) {
    if (type === 'abort')
      for (const row of [...state.targets, ...state.session]) {
        if (row.outer === this && row.listener === listener) row.removed = true
      }
    return remove.call(this, type, listener, options)
  }
  window.setTimeout = function (task, ms, ...args) {
    const id = later.call(window, task, ms, ...args)
    if (ms === 12000 || ms === 25000) deadline = { id, ms, ...link }
    link = undefined
    return id
  }
  window.clearTimeout = function (id) {
    const row = deadlines.get(id)
    if (row) {
      row.cleared = true
      deadlines.delete(id)
    }
    return cancel.call(window, id)
  }
  window.fetch = async function (path, options) {
    const url = new URL(path, location.href).href
    if (options?.method !== 'GET' || (url !== session && url !== targets))
      return send.call(window, path, options)
    const category = url === session ? 'session' : 'targets'
    const row = { ...deadline, inner: options.signal, started: performance.now() }
    deadline = undefined
    deadlines.set(row.id, row)
    state[category].push(row)
    state.events.push(category)
    const reply = await send.call(window, path, options)
    row.status = reply.status
    if (category === 'session') {
      if (mode === 'timeout' && state.session.length === 1) {
        await new Promise((_, reject) => {
          const stop = () => {
            row.elapsed = performance.now() - row.started
            reject(row.inner.reason)
          }
          if (row.inner.aborted) stop()
          else row.inner.addEventListener('abort', stop, { once: true })
        })
      }
      return reply
    }
    if (mode === 'lost' && state.targets.length === 2)
      reply.json = async () => {
        throw new SyntaxError('simulated parse failure')
      }
    if (mode === 'lost' && state.targets.length === 1) throw new TypeError('simulated delivery loss')
    const pending = state.pending
    state.pending = null
    if (pending === 'transport')
      await new Promise((resolve) => {
        row.release = resolve
      })
    if (mode === 'decode' || pending === 'decode') {
      const json = reply.json.bind(reply)
      reply.json = async () => {
        const value = await json()
        row.empty = Array.isArray(value?.items) && !value.items.length
        await new Promise((resolve) => {
          row.release = resolve
        })
        return value
      }
    }
    return reply
  }
}
async function start(page, mode) {
  await page.addInitScript(observe, { session, targets, mode })
  await page.goto(origin)
  return login(page, 'admin', password, click)
}
const released = (row) => row.cleared && row.removed
const held = (page, n = 0) => page.waitForFunction((i) => !!window.reads.targets[i]?.release, n)
const release = (page, n = 0) => page.evaluate((i) => window.reads.targets[i].release(), n)
const snapshot = (page) =>
  page.evaluate(() => {
    const row = ({ ms, status, cleared, removed, inner, outer, empty, elapsed }) => ({
      elapsed,
      ms,
      status,
      cleared,
      removed,
      aborted: inner?.aborted,
      empty,
      fromOuter: !!outer?.aborted && inner?.reason === outer.reason,
      expired: inner?.reason?.status === 409,
    })
    return {
      events: window.reads.events,
      targets: window.reads.targets.map(row),
      sessions: window.reads.session.map(row),
      unique: new Set(window.reads.targets.map((item) => item.inner)).size === window.reads.targets.length,
    }
  })
async function deadline(page, writes) {
  await page.addInitScript(observe, { session, targets, mode: 'timeout' })
  await page.goto(origin)
  const retry = button(page, '重新读取登录状态')
  await retry.waitFor({ timeout: 24000 })
  const first = await snapshot(page)
  await retry.click()
  await button(page, '登录').waitFor()
  const obs = await snapshot(page)
  const [lost, restored] = obs.sessions
  check(
    'W22-148.timeout',
    first.sessions.length === 1 &&
      obs.sessions.length === 2 &&
      obs.sessions.every((row) => row.ms === 12000 && row.status === 200 && released(row)) &&
      lost.aborted &&
      lost.elapsed >= 11500 &&
      !restored.aborted &&
      obs.targets.length === 0 &&
      !writes.length,
    '浏览器保留首份真实匿名 H027 直至 12 秒期限触发，身份层也设相同期限。该控制器已撤销，手动再次读取后显示登录表单，无写入',
  )
}
async function recover(page, writes) {
  const actor = await start(page, 'lost')
  await empty(page).waitFor()
  const obs = await snapshot(page)
  check(
    'W22-148',
    obs.sessions.length === 3 &&
      obs.sessions.every((row) => row.ms === 12000 && row.status === 200 && released(row)),
    '正常读取时，首次匿名、登录后及读取恢复的三次真实身份请求分别设置 12 秒期限并在完成时清理',
  )
  check(
    'W02-025',
    obs.events.join() === 'session,session,targets,lost,targets,targets,session,restored' &&
      obs.targets.length === 3 &&
      obs.targets.every((row) => row.status === 200) &&
      writes.join() === auth + 'login',
    '浏览器先丢弃首份授权目录回复，再模拟第二次解析失败，第三次真实重读成功后只加一次 H027，恢复空目录，无重发登录',
  )
  check(
    'W22-166',
    obs.events.filter((e) => e === 'restored').length === 1 &&
      obs.events.at(-1) === 'restored' &&
      (await empty(page).isVisible()),
    '在空目录真实授权读取和身份再核验后只发一次恢复事件，未验证非空会话及阅读位置',
  )
  check(
    'W22-186.parse',
    obs.unique && obs.targets.every((row) => released(row) && row.ms === 25000 && !row.aborted),
    '真实授权目录的回复丢失、解析失败和正常完成三种结果，逐次核实三个独立控制器、超时清理和取消监听移除',
  )
  assert.ok(actor.deviceId)
  for (const decoding of [true, false]) await closeDirectory(page, writes, decoding)
  await staleNotice(page, writes, actor)
}
async function rebind(page, writes, same) {
  const actor = await start(page, 'decode')
  await held(page)
  const second = page.waitForResponse(targets)
  let after
  if (same) {
    const verified = page.waitForResponse(session)
    await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:auth-expired')))
    after = await (await verified).json()
  } else {
    await menu(page).click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    after = await login(page, 'admin', password, click)
  }
  const reply = await second
  await held(page, 1)
  await release(page)
  await page.waitForFunction(() => window.reads.targets[0].cleared)
  const old = await snapshot(page)
  const previous = old.targets[0]
  const hidden = !(await empty(page).isVisible())
  await release(page, 1)
  await empty(page).waitFor()
  const now = await snapshot(page)
  const fresh = now.targets[1]
  const expected = same ? [auth + 'login'] : [auth + 'login', auth + 'logout', auth + 'login']
  check(
    same ? 'W22-183' : 'W22-182',
    !!after.deviceId &&
      (after.deviceId === actor.deviceId) === same &&
      after.user.username === actor.user.username &&
      reply.ok() &&
      (await reply.request().headerValue('x-rc-device')) === after.deviceId &&
      previous.aborted &&
      previous.expired &&
      hidden &&
      !fresh.aborted &&
      fresh.empty &&
      writes.join() === expected.join(),
    (same ? '受控失效事件后真实复核并重新绑定同一设备' : '显式退出再登录同一合成账号并绑定新设备') +
      '，原设备读取已因身份变化取消，旧回复未显示空目录，新回复才生效',
  )
  if (same) return
  check(
    'W22-184',
    previous.status === 200 &&
      previous.empty &&
      previous.expired &&
      previous.fromOuter &&
      hidden &&
      now.targets.length === 2 &&
      (await empty(page).isVisible()),
    '真实 JSON 已解析但交付前切换设备，原请求持有 409 取消原因，释放其结果后保持未加载状态，无额外读取',
  )
  check(
    'W22-186',
    now.unique && now.targets.every((row) => released(row) && row.ms === 25000),
    '两轮目录读取各自创建控制器，撤销和正常完成后均撤下原监听并清理 25 秒期限',
  )
}
async function closeDirectory(page, writes, decoding) {
  const [index, identities] = await page.evaluate((decoding) => {
    window.reads.pending = decoding ? 'decode' : 'transport'
    return [window.reads.targets.length, window.reads.session.length]
  }, decoding)
  await empty(page).waitFor()
  const dialog = page.getByRole('dialog', { name: '连接管理', exact: true })
  const open = () => button(page, '连接管理').click()
  await open()
  await held(page, index)
  const hidden = !(await dialog.locator('.environment-empty').isVisible())
  await button(dialog, '关闭管理面板').click()
  await dialog.waitFor({ state: 'hidden' })
  await page.waitForFunction((i) => window.reads.targets[i].inner.aborted, index)
  await release(page, index)
  await page.waitForFunction((i) => window.reads.targets[i].cleared, index)
  const closed = await snapshot(page)
  const row = closed.targets[index]
  const stayed = !(await dialog.count())
  await open()
  await dialog.locator('.environment-empty').waitFor()
  const after = await snapshot(page)
  check(
    decoding ? 'W22-185' : 'W22-189',
    row.status === 200 &&
      !!row.empty === decoding &&
      row.aborted &&
      row.fromOuter &&
      !row.expired &&
      released(row) &&
      hidden &&
      stayed &&
      closed.targets.length === index + 1 &&
      after.targets.length === index + 2 &&
      after.sessions.length === identities &&
      after.targets[index + 1].status === 200 &&
      !after.targets[index + 1].aborted &&
      writes.join() === auth + 'login',
    (decoding ? '浏览器持有真实目录的解析结果时' : '已向服务派发目录读取，在浏览器交付前') +
      '关闭管理面板，传输保留外部撤销原因，旧响应不重开面板，再次明确打开才发新读取，无身份换代',
  )
  await button(dialog, '关闭管理面板').click()
  await dialog.waitFor({ state: 'hidden' })
}
async function staleNotice(page, writes, actor) {
  await empty(page).waitFor()
  let requested = 0
  page.on('request', (r) => {
    if (r.url().startsWith(targets + '/')) requested++
  })
  const [response] = await Promise.all([
    page.waitForResponse(targets),
    page.goto(origin + '/?fixture=notice#target=removed-target&thread=fixture'),
  ])
  await empty(page).waitFor()
  const url = new URL(page.url())
  check(
    'W24-464',
    response.ok() &&
      (await response.request().headerValue('x-rc-device')) === actor.deviceId &&
      (await response.json()).items.length === 0 &&
      url.search === '?fixture=notice' &&
      !url.hash &&
      requested === 0 &&
      writes.join() === auth + 'login',
    '同设备重新进入带合成定位片段的页面，真实空目录无匹配设备，保留查询、移除片段并显示空列表，未向目标发出读写。内部待定位引用按领域测试核对',
  )
}
await pair(async () => {
  await fixture(false, deadline)
  await fixture(false, recover)
  for (const same of [true, false]) await fixture(false, (page, writes) => rebind(page, writes, same))
  await fixture(true, async (page, writes, activate) => {
    await page.goto(origin)
    const actor = await login(page, 'admin', password, activate)
    await staleNotice(page, writes, actor)
  })
})
