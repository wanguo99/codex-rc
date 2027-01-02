import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  mode,
  password,
  check,
  button,
  menu,
  fixture,
  pair,
  login,
} from './registry_fixture.mjs'
const endpoint = api + 'admin/updates'
const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/
function install(endpoint) {
  const post = window.fetch
  const later = window.setTimeout
  const clear = window.clearTimeout
  const read = Storage.prototype.getItem
  const state = (window.monitor = { receipts: 0, requests: [], timers: [], mode: '' })
  let last,
    scheduled = false
  Storage.prototype.getItem = function (key) {
    if (this === sessionStorage && key === 'rc.pendingInstall') state.receipts++
    return read.call(this, key)
  }
  window.setTimeout = function (fn, delay, ...args) {
    const id = later.call(this, fn, delay, ...args)
    if (delay === 25000) {
      last = id
      queueMicrotask(() => (last = undefined))
    }
    if (scheduled && (delay === 300000 || delay === 30000)) {
      scheduled = false
      state.timers.push({ id, delay, run: () => fn(...args) })
    }
    return id
  }
  window.clearTimeout = function (id) {
    const row = state.timers.find((t) => t.id === id)
    if (row) row.cleared = true
    clear.call(this, id)
  }
  window.advance = (mode = '') => {
    const timer = state.timers.at(-1)
    if (!timer || timer.done || timer.cleared) throw new Error('Missing active monitor timer')
    timer.done = true
    clear(timer.id)
    state.mode = mode
    return timer.run()
  }
  window.fetch = async (input, init) => {
    if (new URL(input, location.href).href !== endpoint) return post(input, init)
    const row = { method: init.method, bounded: !!last, receipt: state.receipts, aborted: false }
    state.requests.push(row)
    const action = state.mode
    state.mode = ''
    const reply = await post(input, init)
    row.status = reply.status
    if (action === 'hold') {
      await reply.clone().arrayBuffer()
      await new Promise((resolve) => (window.releaseStatus = resolve))
      row.aborted = init.signal.aborted
    }
    if (!row.aborted) scheduled = true
    if (action === 'fail') {
      await reply.arrayBuffer()
      return Response.json({}, { status: 503 })
    }
    return reply
  }
}
async function device(touch, visit) {
  let expected
  const permit = (req) => {
    if (!expected || req.method() !== 'POST' || req.url() !== endpoint) return false
    const { action, operationId, target, settings } = req.postDataJSON()
    const period = expected
    expected = null
    return (
      action === 'configure' &&
      target === null &&
      uuid.test(operationId) &&
      settings.revision === null &&
      settings.period === period &&
      settings.strategy === 'notify' &&
      settings.confirmAutomatic === false &&
      settings.channel === 'stable'
    )
  }
  await fixture(
    touch,
    async (page, writes, activate) => {
      await page.addInitScript(install, endpoint)
      await page.goto(origin)
      const wait = (method) =>
        page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)
      const count = async () =>
        page.evaluate(() => ({
          requests: window.monitor.requests,
          timers: window.monitor.timers.map(({ delay, done, cleared }) => ({ delay, done, cleared })),
          receipts: window.monitor.receipts,
        }))
      const start = async () => {
        const before = await count()
        const answer = mode === 'python' ? wait('GET') : null
        const me = await login(page, 'admin', password, activate)
        if (!answer) return { me, before }
        const r = await answer
        const data = await r.json()
        assert.ok(
          me.manageUpdates === true &&
            r.ok() &&
            (await r.request().headerValue('x-rc-device')) === me.deviceId,
        )
        await page.waitForFunction((n) => window.monitor.timers.length === n + 1, before.timers.length)
        return { me, before, data }
      }
      const initial = await start()
      const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
      const open = async () => {
        if (touch) await activate(button(page, '展开导航侧栏'))
        await activate(button(page, '系统设置'))
        await activate(panel.getByRole('tab', { name: '更新', exact: true }))
      }
      await open()
      const period = panel.getByLabel('版本检测周期')
      const apply = button(panel, '保存更新策略')
      if (mode === 'rust') {
        await panel.getByRole('group', { name: '项目与反馈' }).waitFor()
        const state = await count()
        check(
          'W24-653.blocked',
          initial.me.manageUpdates !== true &&
            !state.receipts &&
            !state.requests.length &&
            !(await period.count()) &&
            !(await apply.count()),
          'Rust 未显式授权服务更新，未读安装回执，未访问 H006，不显示策略控件',
        )
        return
      }
      await period.waitFor()
      const initialView = await count()
      assert.ok(
        initialView.requests.length === 1 &&
          initialView.requests[0].receipt === 1 &&
          initialView.receipts === 1 &&
          initialView.timers[0].delay === 300000,
      )
      assert.ok(
        initial.data.state === 'idle' &&
          initial.data.configurable &&
          initial.data.revision === null &&
          (await period.inputValue()) === 'daily',
      )
      const save = async (value) => {
        await period.selectOption(value)
        expected = value
        const [r] = await Promise.all([wait('POST'), activate(apply)])
        assert.ok((await r.request().headerValue('x-rc-device')) === initial.me.deviceId)
        const id = r.request().postDataJSON().operationId
        assert.ok(uuid.test(id) && writes.filter((u) => u === endpoint).length === 1)
        return { id, r }
      }
      const advance = async (mode = '') => {
        const [reply] = await Promise.all([
          wait('GET'),
          page.evaluate((mode) => {
            window.advance(mode)
          }, mode),
        ])
        assert.ok((await reply.request().headerValue('x-rc-device')) === initial.me.deviceId && reply.ok())
        return reply.json()
      }
      const logout = async () => {
        await activate(button(panel, '关闭设置'))
        await activate(menu(page))
        const [r] = await Promise.all([
          page.waitForResponse(auth + 'logout'),
          activate(page.getByRole('menuitem', { name: '退出登录', exact: true })),
        ])
        assert.ok(r.ok())
        await button(page, '登录').waitFor()
      }
      const saved = panel.getByText('更新策略已保存', { exact: true })
      const error = panel.locator('.policy [role=alert]')
      await visit({
        page,
        initial,
        initialView,
        period,
        apply,
        save,
        saved,
        error,
        advance,
        count,
        logout,
        start,
        open,
      })
    },
    permit,
  )
}
async function run(a, b) {
  const { page, initial, initialView } = a
  check(
    'W24-653',
    initial.me.manageUpdates === true &&
      !initial.before.receipts &&
      !initial.before.requests.length &&
      initialView.requests[0].status === 200,
    '首次登录授权前无安装回执读取与 GET，授权后先读取本页回执，再以本机设备一次读取 H006',
  )
  const stored = await a.advance('hold')
  await page.waitForFunction(() => !!window.releaseStatus)
  check(
    'W24-693',
    initialView.timers[0].delay === 300000 &&
      stored.state === 'idle' &&
      (await a.count()).requests.length === 2,
    '空闲实包安排 300000 毫秒，仅提前触发原回调，真实 H006 回读仍为空闲',
  )
  const first = await a.save('weekly')
  const current = await first.r.json()
  await a.saved.waitFor()
  await page.evaluate(() => window.releaseStatus())
  await page.waitForFunction(() => window.monitor.requests[1].aborted)
  const after = await a.count()
  check(
    'W24-659',
    first.r.status() === 202 &&
      current.revision === first.id &&
      after.requests[1].aborted &&
      after.timers.length === 2 &&
      after.timers[1].delay === 300000 &&
      (await a.period.inputValue()) === 'weekly',
    '暂缓已完成的 H006，明确保存周策略。旧读取信号取消，迟到的日策略不能覆写新状态或追加轮询',
  )
  const stale = await b.save('monthly')
  await b.error.waitFor()
  check(
    'W24-650',
    stale.r.status() === 409 &&
      (await b.period.inputValue()) === 'monthly' &&
      !(await b.saved.count()) &&
      (await b.apply.isEnabled()),
    '两设备同时使用初始修订，另一台保存月策略真实 409，显示错误并保留草稿，不显示新成功标识',
  )
  check(
    'W24-661.configure',
    first.id !== stale.id && uuid.test(first.id) && uuid.test(stale.id),
    '两次配置的 UUID 独立，设备标头与参数逐项校验，仅验证配置分支',
  )
  check(
    'W24-665',
    !after.requests[2].bounded && !(await b.count()).requests[1].bounded,
    '保存配置的两次 H007 都没有启用检查或安装专用的 25 秒计时，未调用检查和安装',
  )
  await a.advance('fail')
  await a.error.waitFor()
  const fault = await a.count()
  check(
    'W24-658',
    after.requests.slice(0, 2).every((r) => r.bounded && r.status === 200) &&
      fault.requests.length === 4 &&
      fault.requests[3].bounded,
    'H006 的 GET 安排 25 秒限时，成功读取版本与策略。后续真实 200 交付前受控改为 503，未在传输层重试',
  )
  check(
    'W24-692',
    fault.timers.length === 3 && fault.timers[2].delay === 30000,
    '空闲状态受控读取失败，改按 30 秒安排下一次读取，未执行更新检查',
  )
  await a.logout()
  const again = await a.start()
  const state = await a.count()
  await a.open()
  await a.period.waitFor()
  check(
    'W24-654',
    again.me.deviceId !== initial.me.deviceId &&
      state.receipts === 2 &&
      state.timers[2].cleared &&
      state.requests.at(-1).receipt === 2 &&
      again.data.revision === first.id &&
      (await a.period.inputValue()) === 'weekly' &&
      !(await a.error.count()),
    '同页退出后再次登录，旧调度取消，按新设备授权再读本页回执、配置及修订。先前错误清除，真实状态保持周策略',
  )
}
await pair(() => device(false, (a) => device(true, (b) => run(a, b))))
