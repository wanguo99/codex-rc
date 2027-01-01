// Observe the real UI, including the in-flight abort and the unmodified timer delays.
// No test submits more than one resume or sends a message.
import assert from 'node:assert/strict'
import {
  api,
  origin,
  password,
  narrow,
  button,
  menu,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { until } from './interaction_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const unsent = ['missing', 'schedule'].includes(variant)
let single
function permit(req) {
  if (
    !single ||
    req.method() !== 'POST' ||
    req.url() !== single.path ||
    req.headers()['x-rc-device'] !== single.device
  )
    return false
  const body = req.postDataJSON()
  if (!body.operationId || !body.connectionEpoch || Object.keys(body).length !== 2) return false
  single = null
  return true
}

function observe({ target, thread, base, path, targets, unsent, variant }) {
  const read = window.fetch,
    native = window.setTimeout
  const hold = Promise.withResolvers()
  const trace = (window.resumeReceipt = {
    target,
    thread,
    release: hold.resolve,
    mode: 'setup',
    manual: [],
    auto: [],
    posts: 0,
    pre: [],
  })
  const recent = base + '/operations?' + new URLSearchParams({ threadId: thread })
  const matches = (r) =>
    r?.operationId === trace.id &&
    r?.targetId === target &&
    r?.threadId === thread &&
    r.action === 'resume' &&
    r.state === 'confirmed' &&
    !r.reviewed
  const now = () => performance.now()
  const respond = (data, status = 200) =>
    new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
  if (variant === 'schedule') {
    // Track each timer's own 12s deadline, without accelerating it.
    let inside
    const time = new WeakMap()
    const timeout = AbortSignal.timeout,
      any = AbortSignal.any
    AbortSignal.timeout = function (ms) {
      const signal = Reflect.apply(timeout, this, arguments)
      time.set(signal, ms)
      return signal
    }
    AbortSignal.any = function (signals) {
      const signal = Reflect.apply(any, this, arguments)
      if (inside && signals.some((s) => time.get(s) === 12000)) trace.timer = { inside, signal }
      return signal
    }
    window.setTimeout = function (cb, ms, ...args) {
      if (typeof cb !== 'function' || ![1000, 3000, 8000, 20000].includes(ms))
        return Reflect.apply(native, this, arguments)
      return native(
        function (...args) {
          inside = ms
          try {
            return Reflect.apply(cb, this, args)
          } finally {
            inside = undefined
          }
        },
        ms,
        ...args,
      )
    }
  }
  window.fetch = async function (input, options) {
    const url = new URL(input, location.href).href
    const fetchNow = () => Reflect.apply(read, this, arguments)
    if (options?.method === 'POST' && url === path) {
      trace.posts++
      const body = JSON.parse(options.body)
      trace.id = body.operationId
      trace.epoch = body.connectionEpoch
      trace.mode = 'auto'
      if (!unsent) {
        const real = await fetchNow()
        trace.confirmed = real.ok && matches(await real.json())
      }
      trace.lost = now()
      throw new TypeError('Synthetic receipt loss')
    }
    if (options?.method !== 'GET') return fetchNow()
    const mode = trace.mode
    if (mode === 'setup' && [targets, base + '/pending', recent].includes(url)) {
      const real = await fetchNow()
      if (real.ok) {
        const data = await real.clone().json()
        if (
          url === targets &&
          data.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online')
        )
          trace.pre.push('auth')
        if (url === base + '/pending' && data.targetId === target && data.complete) {
          trace.verifiedEpoch = data.epoch
          trace.pre.push('index')
        }
        if (url === recent && !data.items.length) trace.pre.push('summary')
      }
      return real
    }
    if (!trace.id) return fetchNow()
    if (url === recent && mode.startsWith('manual') && !trace.manual.some((m) => m.mode === mode)) {
      const row = { mode, signal: options.signal }
      trace.manual.push(row)
      const real = await fetchNow()
      const data = await real.clone().json()
      row.valid = real.ok && (unsent ? !data.items.length : data.items.length === 1 && matches(data.items[0]))
      if (!row.valid) return real
      if (variant === 'logout') {
        await hold.promise
        row.delivered = true
        return respond(data)
      }
      if (mode !== 'manual-list' && !unsent) return respond({ ...data, items: [] })
      return real
    }
    if (url !== base + '/operations/' + trace.id) return fetchNow()
    const auto = mode === 'auto'
    const row = auto ? { at: now(), timer: trace.timer, signal: options.signal } : trace.manual.at(-1)
    if (auto) trace.auto.push(row)
    else if (!row || row.exact) {
      trace.extra = true
      return fetchNow()
    }
    const real = await fetchNow()
    const body = await real.clone().json()
    row.exact = unsent ? real.status === 404 : real.ok && matches(body)
    if (auto) {
      if (variant !== 'schedule') {
        await hold.promise
        row.delivered = true
      }
      row.finished = now()
      return respond(body, real.status)
    }
    if (mode === 'manual-action') return respond({ ...body, action: 'rename' })
    if (mode === 'manual-denied') return respond({ detail: '合成复核受限' }, 403)
    return real
  }
}

const settle = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
const pending = (page) =>
  page.evaluate(() => {
    const r = window.resumeReceipt
    const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.lifecycle.'))
    return (
      keys.length === 1 &&
      JSON.parse(sessionStorage.getItem(keys[0])).filter(
        (o) =>
          o.id === r.id &&
          o.epoch === r.epoch &&
          o.action === 'resume' &&
          o.target === r.target &&
          o.threadId === r.thread,
      ).length === 1
    )
  })

async function run(page, writes, activate) {
  const first = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const target = (await (await first).json()).items[0].id
  const saved = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha history', { exact: true }) })
  const thread = await saved.getAttribute('data-thread-id')
  const base = api + 'targets/' + encodeURIComponent(target)
  const path = base + '/threads/' + encodeURIComponent(thread) + '/resume'
  await activate(saved.locator('.thread-row'))
  const resume = button(page, '恢复会话')
  await resume.waitFor()
  const inspect = button(page, '核对恢复操作')
  await page.evaluate(observe, { target, thread, base, path, targets: api + 'targets', variant, unsent })
  if (!unsent) single = { path, device: session.deviceId }
  await armClick(resume, 'setup', activate)
  await inspect.waitFor()
  await until(() => inspect.isEnabled())
  const id = await page.evaluate(() => window.resumeReceipt.id)
  const locator = page.locator('.reader-lifecycle .receipt-id')
  const held = async () =>
    (await pending(page)) &&
    (await locator.innerText()) === id &&
    (await inspect.isEnabled()) &&
    (!(await resume.count()) || (await resume.isDisabled()))
  assert.ok(id && (await held()))
  assert.ok(
    await page.evaluate((unsent) => {
      const r = window.resumeReceipt
      return (
        r.posts === 1 &&
        r.epoch &&
        r.verifiedEpoch === r.epoch &&
        ['auth', 'index', 'summary'].every((k) => r.pre.includes(k)) &&
        (unsent ? !r.confirmed : r.confirmed)
      )
    }, unsent),
  )
  if (variant === 'schedule') {
    await page.waitForFunction(() => window.resumeReceipt.auto[3]?.finished, null, { timeout: 52000 })
    await settle(page)
    check(
      'W21-103',
      (await held()) &&
        (await page.evaluate(() => {
          const r = window.resumeReceipt
          const expected = [1000, 3000, 8000, 20000]
          return (
            r.auto.length === 4 &&
            r.auto.every(
              (s, i) =>
                s.exact &&
                s.timer?.inside === expected[i] &&
                s.timer.signal.aborted &&
                s.at - (i ? r.auto[i - 1].finished : r.lost) >= expected[i] - 15,
            )
          )
        })),
      '单次恢复派发在浏览器侧截断。真实 H068 都为 404，按 1、3、8、20 秒依次读取，四次均带 12 秒期限，第四次读后取消调度信号。无批量操作或重试写入',
    )
  } else {
    await page.waitForFunction(() => window.resumeReceipt.auto[0]?.exact)
    async function request(mode) {
      // Manual H067 and the automatic reader can overlap.
      await armClick(inspect, 'manual-' + mode, activate)
      await page.waitForFunction((m) => {
        const row = window.resumeReceipt.manual.at(-1)
        return row?.mode === 'manual-' + m && row.valid && (m === 'list' || row.exact)
      }, mode)
      if (variant !== 'logout') await settle(page)
    }
    const hint = page.locator('.reader-lifecycle [role="alert"]')
    if (variant === 'exceptions') {
      await request('action')
      check(
        'W21-117',
        (await held()) && !(await hint.count()),
        '真实确认的恢复记录仅在交付时从 H067 隐去，H068 同编号改为确认改名，仍保留原恢复日志与核对入口',
      )
      await request('denied')
      await hint.waitFor()
      check(
        'W21-118',
        (await held()) && (await hint.innerText()) === '合成复核受限',
        '真实 H068 交付时改为 403，显示本次错误，保留原编号再次核对',
      )
    }
    if (variant === 'logout') {
      await request('list')
      assert.ok(await inspect.isDisabled())
      if (narrow) {
        await activate(button(page, '返回会话列表'))
        await activate(button(page, '展开导航侧栏'))
      }
      await activate(menu(page))
      const reply = page.waitForResponse(api + 'auth/logout')
      await activate(page.getByRole('menuitem', { name: '退出登录', exact: true }))
      assert.ok((await reply).ok())
      await button(page, '登录').waitFor()
      check(
        'W21-122',
        (await page.evaluate(() => {
          const r = window.resumeReceipt
          return (
            r.manual.length === 1 &&
            r.manual[0].signal.aborted &&
            r.auto[0].signal.aborted &&
            !r.manual[0].delivered &&
            !r.auto[0].delivered
          )
        })) && !(await page.locator('.workspace').count()),
        '临时设备真实退出，工作台销毁，手动 H067 与自动 H068 两个已读取待交付的响应信号均中止',
      )
      await page.evaluate(() => window.resumeReceipt.release())
      await page.waitForFunction(
        () => window.resumeReceipt.manual[0].delivered && window.resumeReceipt.auto[0].delivered,
      )
      await settle(page)
      check(
        'W21-121',
        (await button(page, '登录').isVisible()) &&
          !(await page.locator('.workspace,.reader-lifecycle').count()) &&
          (await pending(page)),
        '退出后才送达原确认回执，不重开工作台，原会话恢复日志未被旧结果核销。仅测浏览器可见行为与本页存储',
      )
    } else {
      await request(variant === 'list' ? 'list' : 'exact')
      if (variant === 'missing') {
        check(
          'W21-116',
          (await held()) && !(await hint.count()),
          '截断唯一恢复 POST 后 H067 为空，按号 H068 真实返回 404。保留原编号、未决提示和禁用恢复按钮，不当作未派发或已确认',
        )
      } else {
        await inspect.waitFor({ state: 'detached' })
        await page.locator('.composer textarea:visible').first().waitFor()
        const rest =
          !(await pending(page)) &&
          !(await hint.count()) &&
          (await page.evaluate(() => {
            const r = window.resumeReceipt
            return r.auto.length === 1 && r.auto[0].signal.aborted && !r.auto[0].delivered && !r.extra
          }))
        if (variant === 'list')
          check(
            'W21-114',
            rest && (await page.evaluate(() => !window.resumeReceipt.manual[0].exact)),
            '单次合成恢复成功后仅丢失 POST 回执，H067 按原操作编号和动作直接核销，取消在途自动核对，无按号补读',
          )
        if (variant === 'exact')
          check(
            'W21-115',
            rest && (await page.evaluate(() => window.resumeReceipt.manual[0].exact)),
            '真实 H067 原有恢复记录仅在交付时去掉，随后以原编号实际读 H068 确认并核销，取消旧读取',
          )
        assert.ok(rest)
      }
      await page.evaluate(() => window.resumeReceipt.release())
      await page.waitForFunction(() => window.resumeReceipt.auto[0].delivered)
      await settle(page)
      assert.equal(await pending(page), unsent)
    }
  }
  if (variant === 'exact') {
    check(
      'W21-134',
      !single &&
        writes.filter((u) => u === path).length === 1 &&
        (await page.evaluate(() => {
          const r = window.resumeReceipt
          return r.confirmed && r.epoch === r.verifiedEpoch && r.pre.join(',').includes('auth,index,summary')
        })),
      '在真实恢复 POST 前按顺序核对 H045 的在线管理权、H070 的目标和代次以及 H067 的原会话近期记录。仅核验授予路径',
    )
  }
  assert.ok(await page.evaluate(() => window.resumeReceipt.posts === 1 && !window.resumeReceipt.extra))
  assert.ok(!single && writes.filter((u) => u === path).length === Number(!unsent))
}
await pair(() => fixture(narrow, run, permit))

// A scheduled command-control refresh may read the same H067. Scope the
// multi-step and exact probes to the signal created by the explicit click,
// including the device-lifetime signals composed from it. Never modify or
// disable the original timeout, abort, or network request.
async function armClick(el, mode, activate) {
  if (variant === 'exceptions' || variant === 'exact') {
    await el.evaluate((button, tag) => {
      const state = window.resumeReceipt
      if (!state.tagged) {
        state.tagged = true
        state.mode = 'auto'
        const timeout = AbortSignal.timeout,
          any = AbortSignal.any
        const add = AbortSignal.prototype.addEventListener
        const tags = new WeakMap()
        AbortSignal.timeout = function (ms) {
          const result = Reflect.apply(timeout, this, arguments)
          if (state.next && ms === 12000) {
            tags.set(result, state.next)
            state.next = null
          }
          return result
        }
        AbortSignal.any = function (signals) {
          const result = Reflect.apply(any, this, arguments)
          for (const signal of signals) if (tags.has(signal)) tags.set(result, tags.get(signal))
          return result
        }
        AbortSignal.prototype.addEventListener = function (event, cb, options) {
          const tag = tags.get(this)
          if (tag && event === 'abort' && options?.once) {
            state.mode = tag
            queueMicrotask(() => {
              if (state.mode === tag) state.mode = 'auto'
            })
          }
          return Reflect.apply(add, this, arguments)
        }
      }
      button.addEventListener(
        'click',
        () => {
          state.next = tag
        },
        { capture: true, once: true },
      )
    }, mode)
  } else if (mode !== 'setup') await el.evaluate((_, tag) => (window.resumeReceipt.mode = tag), mode)
  await activate(el)
}
