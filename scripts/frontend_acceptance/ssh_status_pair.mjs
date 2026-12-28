// Each scheduled read reaches the actual paired service. This isolated page
// controls the poll clock and selected *delivery* fields after an authenticated
// response. No control is installed in the server or another device.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { button, fixture, pair, check } from './registry_fixture.mjs'
import { connections, list, once } from './ssh_detail.mjs'

function install({ status, credentials }) {
  const state = (window.readTest = {
    next: {},
    reads: { status: 0, credentials: 0 },
    held: {},
    deadlines: [],
    timers: new Map(),
    clock: Date.now(),
  })
  const fetch = window.fetch
  const schedule = window.setTimeout
  const clear = window.clearTimeout
  const timeout = AbortSignal.timeout
  let id = 0
  Date.now = () => state.clock
  window.setTimeout = (fn, ms, ...args) => {
    if (ms !== 750 && ms !== 10000) return schedule(fn, ms, ...args)
    state.timers.set(--id, { delay: ms, fire: () => fn(...args) })
    return id
  }
  window.clearTimeout = (token) => {
    if (!state.timers.delete(token)) clear(token)
  }
  AbortSignal.timeout = (ms) => {
    if (ms !== 12000 || !state.capture) return timeout.call(AbortSignal, ms)
    const control = new AbortController()
    state.deadlines.push(control)
    return control.signal
  }
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    const name = url === status ? 'status' : url === credentials ? 'credentials' : null
    if (!name || options?.method !== 'GET') return fetch.call(this, input, options)
    const rule = state.next[name] ?? {}
    delete state.next[name]
    const response = await fetch.call(this, input, options)
    if (!response.ok) throw new Error('Paired read failed')
    state.reads[name]++
    if (rule.hold) {
      await new Promise((resolve) => (state.held[name] = { release: resolve, signal: options.signal }))
      if (options.signal.aborted) throw options.signal.reason
    }
    if (rule.error) return Response.json({ detail: '运行环境或登记记录不可用。' }, { status: rule.error })
    if (rule.fields) return Response.json({ ...(await response.json()), ...rule.fields })
    return response
  }
}

async function run(page, writes, activate) {
  const { targets, shortcut, detail, close } = await connections(page, activate)
  const [{ card, status, credentials, open }] = targets
  await activate(shortcut)
  const trigger = button(card, '详情')
  const method = detail.getByLabel('SSH 认证方式')
  const selected = () => method.inputValue()
  const saved = detail.getByText('使用服务端已加密保存的密码，无需重新输入。')
  const state = detail.locator('.connection-detail-state')
  const displayed = () => state.getAttribute('data-state')
  const count = () => page.evaluate(() => window.readTest.reads)
  const polls = () => page.evaluate(() => [...window.readTest.timers.values()].map((t) => t.delay))
  const schedule = (delay) =>
    page.waitForFunction((wanted) => {
      const times = [...window.readTest.timers.values()]
      return times.length === 1 && times[0].delay === wanted
    }, delay)
  const arm = (next) => page.evaluate((rules) => (window.readTest.next = rules), next)
  const paused = (key) => page.waitForFunction((name) => !!window.readTest.held[name], key)
  const held = async () => page.evaluate(() => !window.readTest.held.credentials.signal.aborted)
  const release = (name = 'credentials') =>
    page.evaluate((key) => {
      const x = window.readTest.held[key]
      x.release()
      delete window.readTest.held[key]
    }, name)
  const start = async (rules = {}) => {
    await arm(rules)
    await activate(trigger)
    if (rules.credentials?.hold) await paused('credentials')
    if (rules.status?.hold) await paused('status')
    else await schedule(10000)
  }
  const tick = async (delay, next = 10000, answers = {}) => {
    await schedule(delay)
    await arm(answers)
    const read = once(page, status)
    await page.evaluate(() => {
      const t = window.readTest
      const [id, poll] = [...t.timers][0]
      t.timers.delete(id)
      t.clock += poll.delay
      poll.fire()
    })
    assert.ok((await read).ok())
    if (next) await schedule(next)
  }
  const hold = { credentials: { hold: true } }
  await trigger.waitFor()
  await page.evaluate(install, { status, credentials })
  const original = await open()
  await saved.waitFor()
  await schedule(10000)
  check(
    'W06-043',
    original.live.manuallyDisconnected &&
      original.keys.savedPassword?.revision &&
      (await displayed()) === 'offline' &&
      (await selected()) === 'saved_password',
    '打开详情并发读取手动断开的实际状态与保存凭据，显示已保存方式',
  )
  for (let i = 0; i < 2; i++) await tick(10000)
  const early = await count()
  const fresh = once(page, credentials)
  await tick(10000, 10000, { credentials: { fields: { savedPassword: null } } })
  assert.ok((await fresh).ok())
  await detail.getByLabel('SSH 密码', { exact: true }).waitFor()
  const after = await count()
  check(
    'W06-047',
    early.status === 3 && early.credentials === 1 && after.status === 4 && after.credentials === 2,
    '受控时钟每十秒触发真实状态请求，仅满三十秒时常规复查凭据',
  )
  check(
    'W06-157',
    (await selected()) === 'password' && !(await method.locator('option[value=saved_password]').count()),
    '真实凭据回包后受控交付保存项缺失，移除保存选项并返回手动密码输入',
  )
  await close()
  check('W06-046', !(await polls()).length, '正常轮询使用十秒间隔，关闭后清除计时器')
  await start(hold)
  await method.selectOption('private_key')
  await release()
  await method.locator('option[value=saved_password]').waitFor({ state: 'attached' })
  check(
    'W06-156',
    (await selected()) === 'private_key',
    '先手动选择临时私钥，迟到的真实保存密码加入选项但不覆盖当前选择',
  )
  await close()

  await start(hold)
  const prior = await count()
  const changed = once(page, list)
  await tick(10000, 10000, {
    status: { fields: { lastVerifiedAt: (original.live.lastVerifiedAt ?? 0) + 1 } },
  })
  check(
    'W06-166',
    (await changed).ok() && (await held()) && (await count()).credentials === prior.credentials,
    '受控交付仅验证时间变化，触发清单重读，未抢占在途凭据请求',
  )
  const progress = {
    state: 'connecting',
    manuallyDisconnected: false,
    progress: 'checking',
    operationId: randomUUID(),
  }
  await tick(10000, 750, { status: { fields: progress } })
  progress.operationId = randomUUID()
  await tick(750, 750, { status: { fields: progress } })
  check(
    'W06-167',
    (await held()) &&
      (await count()).credentials === prior.credentials &&
      (await displayed()) === 'connecting',
    '受控连接中切换操作号，七百五十毫秒复查状态，原凭据读取仍在途',
  )
  await tick(750, 10000, { status: { fields: { operationId: progress.operationId } } })
  await saved.waitFor()
  check(
    'W06-168',
    !(await held()) &&
      (await count()).credentials === prior.credentials + 1 &&
      (await displayed()) === 'offline',
    '受控连接结束且操作号不变，旧凭据读取中止，新读取成功，恢复十秒调度',
  )
  await release()
  await close()
  await start({ ...hold, status: { fields: { operationId: progress.operationId } } })
  assert.ok(await held())
  const beforeOperation = await count()
  await tick(10000, 10000, { status: { fields: { operationId: randomUUID() } } })
  await saved.waitFor()
  check(
    'W06-169',
    !(await held()) &&
      (await count()).credentials === beforeOperation.credentials + 1 &&
      (await displayed()) === 'offline',
    '受控非连接中仅操作号变化，同样中止旧凭据并保持十秒调度',
  )
  await release()
  await close()

  // Freeze only the two per-read deadlines from this open. The component
  // starts the credential read before status and uses independent signals.
  await page.evaluate(() => (window.readTest.capture = true))
  await start({ credentials: { hold: true }, status: { hold: true } })
  const expire = (index, label) =>
    page.evaluate(
      ([i, notice]) => {
        const x = window.readTest
        x.capture = false
        if (x.deadlines.length !== 2) throw Error('Expected independent deadlines')
        x.deadlines[i].abort(new DOMException(notice, 'TimeoutError'))
      },
      [index, label],
    )
  await expire(0, '凭据读取到期')
  await release()
  const lostKeys = detail.getByText(/SSH 凭据状态暂不可用。.*凭据读取到期/)
  const lostStatus = detail.getByText('状态读取到期', { exact: true })
  await lostKeys.waitFor()
  check(
    'W06-170',
    (await displayed()) === 'offline' &&
      (await page.evaluate(() => !window.readTest.held.status.signal.aborted)),
    '真实两路应答暂缓，受控触发凭据十二秒截止，原状态保留，状态请求未中止',
  )
  await expire(1, '状态读取到期')
  await release('status')
  await lostStatus.waitFor()
  await schedule(10000)
  check(
    'W06-171',
    (await lostKeys.isVisible()) && (await lostStatus.isVisible()),
    '受控触发独立状态截止，两条提示并存并继续调度',
  )
  // Restore the actual operation after the previous synthetic one.
  await tick(10000, 10000, hold)
  await paused('credentials')
  assert.ok(!(await lostStatus.count()) && (await lostKeys.isVisible()))
  await release()
  await saved.waitFor()
  check(
    'W06-172',
    !(await lostKeys.count()) && (await selected()) === 'saved_password',
    '操作号切换先恢复状态，凭据实际读回后单独撤下错误并默认使用保存密码',
  )
  await close()

  for (const [name, code, id] of [
    ['credentials', 422, 'W06-049'],
    ['status', 404, 'W06-164'],
    ['credentials', 404, 'W06-165'],
  ]) {
    const reload = code === 404 ? once(page, list) : null
    await start({ [name]: { error: code } })
    const notice = detail.getByText(/连接或登记记录不可用。/)
    await notice.waitFor()
    check(
      id,
      (name === 'credentials'
        ? (await notice.innerText()).includes('SSH 凭据状态暂不可用') && (await displayed()) === 'offline'
        : (await selected()) === 'saved_password') &&
        (!reload || (await reload).ok()),
      (name === 'credentials' ? '凭据' : '状态') +
        '真实响应后受控交付 ' +
        code +
        '，只提示失败侧，使用连接术语' +
        (reload ? '且通知重查清单' : ''),
    )
    await close()
  }
  await start()
  await saved.waitFor()
  await tick(10000, 750, { status: { fields: progress } })
  await close()
  await tick(750, 0)
  await page.waitForFunction(() => window.readTest.timers.size === 0)
  check(
    'W06-045',
    !(await detail.count()) && writes.length === 1,
    '受控交付连接中后关闭详情仍以七百五十毫秒读取，真实状态恢复离线后停止',
  )
}
await pair(() => fixture(false, run))
