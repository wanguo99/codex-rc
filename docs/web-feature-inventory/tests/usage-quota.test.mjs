import { assert, button, component, mount, patch, test } from './harness.mjs'
import { phone, workbench } from './workbench.mjs'

const epoch = 2_000_000_000
const main = {
  id: 'first',
  label: '第一组',
  windows: [
    { kind: 'primary', durationMinutes: 90, resetsAt: epoch, usedPercent: -10 },
    { kind: 'secondary', durationMinutes: 2880, resetsAt: epoch + 86400, usedPercent: 101 },
  ],
}
const limits = {
  available: true,
  updatedAt: epoch - 100,
  items: [
    main,
    {
      id: 'second',
      label: '第二组',
      windows: [
        { kind: 'primary', durationMinutes: 300, resetsAt: null, usedPercent: 50.5 },
        { kind: 'secondary', resetsAt: epoch + 20, usedPercent: 30 },
      ],
    },
    { id: 'third', label: '第三组', windows: [{ kind: 'primary', resetsAt: 0, usedPercent: 0 }] },
  ],
}
const bar = {
  thread: { id: 'shared' },
  fields: ['quota', 'resetTime', 'resetCountdown'],
  limits,
  quotaStale: true,
}

test('状态栏百分比与重置时间均取第一组，独立项和合并项遵守次行排序', async (t) => {
  const p = await component(t)
  await mount(p, 'SessionStatusBar.vue', bar)
  const quota = button(p, /额度 100% · 0% · 旧/)
  // CHECK usage-first-group
  await quota.waitFor()
  await quota.hover()
  assert.equal(await quota.getAttribute('title'), '额度 100% · 0% · 上次读取')
  const times = p.locator('.quota-reset-control')
  // CHECK usage-both
  assert.equal(await times.count(), 1)
  assert.match(await times.innerText(), /90m .*（.*）· 2d .*（.*） · 旧/)
  await times.hover()
  // CHECK usage-stale-title
  assert.match(await times.getAttribute('title'), /浏览器本地时间.*90m .*2d .*上次读取/)
  await patch(p, { fields: ['resetCountdown', 'resetTime'] })
  // CHECK usage-reverse
  assert.equal(await times.count(), 2)
  assert.match(await times.first().innerText(), /剩余|待更新/)
  assert.match(await times.last().innerText(), /\d\d:\d\d/)
  await patch(p, { fields: ['resetTime', 'context', 'resetCountdown'] })
  assert.equal(await times.count(), 2)
  await patch(p, { fields: ['resetTime', 'model', 'resetCountdown'] })
  // CHECK usage-adjacency
  assert.equal(await times.count(), 1)
  await patch(p, {
    fields: bar.fields,
    limits: {
      ...limits,
      items: [{ ...main, windows: [...limits.items[2].windows, limits.items[1].windows[1]] }],
    },
  })
  // CHECK usage-missing-duration
  assert.match(await times.innerText(), /重置 主 —.*次 /)
  await patch(p, {
    fields: bar.fields,
    limits: { ...limits, items: [{ ...main, windows: [] }, limits.items[1]] },
  })
  // CHECK usage-no-first
  assert.equal(await p.locator('.quota-control').count(), 0)
  assert.match(await times.innerText(), /重置 —/)
})

test('额度详情显示各组窗口时间和数值，旧值与无可用信息分开处理', async (t) => {
  const p = await component(t, phone)
  await mount(p, 'QuotaDetailsDialog.vue', { limits, stale: true })
  const panel = p.getByRole('dialog', { name: '账户额度' })
  // CHECK usage-details-stale
  await panel.getByText(/显示上次有效额度/).waitFor()
  // CHECK usage-details-all
  assert.deepEqual(await panel.locator('strong').allTextContents(), ['第一组', '第二组', '第三组'])
  const progress = panel.getByRole('progressbar')
  // CHECK usage-details-remaining
  assert.deepEqual(
    await progress.evaluateAll((nodes) => nodes.map((el) => el.value)),
    [100, 0, 49.5, 70, 100],
  )
  // CHECK usage-details-duration
  assert.deepEqual(await progress.evaluateAll((nodes) => nodes.map((el) => el.getAttribute('aria-label'))), [
    '第一组 90 分钟 剩余额度',
    '第一组 2 天 剩余额度',
    '第二组 5 小时 剩余额度',
    '第二组 次额度 剩余额度',
    '第三组 主额度 剩余额度',
  ])
  // CHECK usage-details-missing
  assert.equal(await panel.getByText('重置时间：未知').count(), 2)
  await patch(p, { limits: null, stale: false })
  // CHECK usage-details-unavailable
  await panel.getByText(/并非无限额度/).waitFor()
  assert.equal(await progress.count(), 0)
  assert.equal(await panel.getByText(/更新于|上次有效额度/).count(), 0)
})

test('本地倒计时定时器在后台不推进，前台立即重算，卸载后解除监听', async (t) => {
  const p = await component(t)
  await p.clock.setFixedTime(new Date((epoch - 155) * 1000))
  await p.evaluate(() => {
    const add = document.addEventListener.bind(document)
    const off = document.removeEventListener.bind(document)
    window.hiddenFlag = false
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => window.hiddenFlag })
    document.addEventListener = (name, cb, ...args) => {
      if (name === 'visibilitychange') window.watcher = cb
      return add(name, cb, ...args)
    }
    document.removeEventListener = (name, cb, ...args) => {
      if (name === 'visibilitychange' && cb === window.watcher) window.watcher = null
      return off(name, cb, ...args)
    }
    window.counter = (cb, ms) => {
      window.tick = cb
      window.interval = ms
      return 9999
    }
    window.setInterval = window.counter
    window.clearInterval = (id) => {
      if (id === 9999) window.tick = null
    }
  })
  await mount(p, 'QuotaResetStatus.vue', { limits, stale: false, mode: 'resetCountdown' })
  const field = p.locator('.quota-reset-control')
  assert.equal(await p.evaluate(() => window.interval), 30000)
  assert.match(await field.innerText(), /90m 剩余2m/)
  await p.clock.setFixedTime(new Date((epoch - 85) * 1000))
  await p.evaluate(() => window.tick())
  // CHECK usage-local-tick
  assert.match(await field.innerText(), /90m 剩余1m/)
  await p.clock.setFixedTime(new Date((epoch - 35) * 1000))
  await p.evaluate(() => {
    window.hiddenFlag = true
    window.tick()
  })
  // CHECK usage-hidden
  assert.match(await field.innerText(), /90m 剩余1m/)
  await p.evaluate(() => {
    window.hiddenFlag = false
    document.dispatchEvent(new Event('visibilitychange'))
  })
  assert.match(await field.innerText(), /90m 剩余<1m/)
  await p.evaluate(() => window.mountedApp.unmount())
  // CHECK usage-clear-clock
  assert.deepEqual(await p.evaluate(() => [window.tick, window.watcher]), [null, null])
})

test('额度读取按目标和代次合并，在途、断连、清理和授权变化时忽略迟到值', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async (limits) => {
    const { useUsage } = await import('/src/workspace/usageStore.ts')
    const { ApiError } = await import('/src/api.ts')
    const responses = []
    const read = (scope, signal) =>
      new Promise((resolve, reject) => responses.push({ scope, signal, resolve, reject }))
    const store = useUsage(read)
    const first = { target: 'east', epoch: 'one' }
    const next = { ...first, epoch: 'two' }
    const peer = { target: 'west', epoch: 'one' }
    let now = 0
    Date.now = () => now
    const waits = []
    const createTimeout = AbortSignal.timeout.bind(AbortSignal)
    AbortSignal.timeout = (ms) => {
      waits.push(ms)
      return createTimeout(ms)
    }
    const summary = () => [store.value(first).limits?.updatedAt ?? null, store.value(first).stale]
    const initial = store.pull(first)
    await store.pull({ ...first, threadId: 'other' })
    const inflight = responses.length
    responses.at(-1).resolve(limits)
    await initial
    now = 29999
    await store.pull(first)
    const gate = responses.length
    now++
    const older = store.pull(first)
    const during = summary()
    responses.at(-1).resolve({ available: false, items: [] })
    await older
    const afterEmpty = summary()
    const fail = async (status) => {
      now += 30000
      const request = store.pull(first)
      responses.at(-1).reject(new ApiError('合成失败', status))
      await request
      return summary()
    }
    const transient = await fail(503)
    const clear403 = await fail(403)
    now += 30000
    const fresh = store.pull(first)
    responses.at(-1).resolve(limits)
    await fresh
    const clear401 = await fail(401)
    now += 30000
    const restored = store.pull(first)
    responses.at(-1).resolve(limits)
    await restored
    now += 30000
    const latest = store.pull(first)
    const justStarted = responses.at(-1)
    store.disconnected()
    justStarted.resolve({ ...limits, updatedAt: 555 })
    await latest
    const afterDisconnect = [justStarted.signal.aborted, summary()]
    const other = store.pull(peer)
    const second = store.pull(next)
    const retired = responses.at(-2)
    const current = responses.at(-1)
    store.prune([next])
    retired.resolve(limits)
    current.resolve({ ...limits, updatedAt: 901 })
    await Promise.all([other, second])
    const kept = [
      retired.signal.aborted,
      summary(),
      store.value(peer).limits,
      store.value(next).limits?.updatedAt,
      store.value(next).stale,
    ]
    store.prune([])
    return {
      inflight,
      gate,
      during,
      afterEmpty,
      transient,
      clear403,
      clear401,
      afterDisconnect,
      kept,
      cleared: store.value(next).limits,
      waits,
    }
  }, limits)
  // CHECK usage-coalesce
  assert.deepEqual([result.inflight, result.gate, result.during], [1, 1, [limits.updatedAt, false]])
  // CHECK usage-timeout
  assert(result.waits.length > 2 && result.waits.every((ms) => ms === 12000))
  // CHECK usage-stale-retain
  assert.deepEqual(
    [result.afterEmpty, result.transient],
    [
      [limits.updatedAt, true],
      [limits.updatedAt, true],
    ],
  )
  // CHECK usage-unauthorized
  assert.deepEqual(
    [result.clear403, result.clear401],
    [
      [null, false],
      [null, false],
    ],
  )
  // CHECK usage-disconnected
  assert.deepEqual(result.afterDisconnect, [true, [limits.updatedAt, true]])
  // CHECK usage-prune
  assert.deepEqual(result.kept, [true, [null, false], null, 901, false])
  assert.equal(result.cleared, null)
})

test('额度首次为空、后续有效、服务暂不可读和恢复时保持状态一致', async (t) => {
  const p = await component(t)
  const snapshots = await p.evaluate(async (limits) => {
    const { useUsage } = await import('/src/workspace/usageStore.ts')
    const results = [
      { available: true, items: [{ windows: [] }] },
      limits,
      new Error('模拟超时'),
      { ...limits, updatedAt: 5 },
    ]
    let now = 1
    Date.now = () => now
    const store = useUsage(async () => {
      const value = results.shift()
      if (value instanceof Error) throw value
      return value
    })
    const scope = { target: 'demo', epoch: 'once' }
    const reads = []
    while (results.length) {
      await store.pull(scope)
      const value = store.value(scope)
      reads.push([value.limits?.updatedAt ?? null, value.stale])
      now += 30000
    }
    return reads
  }, limits)
  // CHECK usage-restored
  assert.deepEqual(snapshots, [
    [null, false],
    [limits.updatedAt, false],
    [limits.updatedAt, true],
    [5, false],
  ])
})

test('额度失败轮在前台周期核对，waiting、unavailable 和 ready 均不重发消息', () =>
  workbench(
    async ({ page: p, open, controls, commandWrites }) => {
      await open()
      const visible = (label) => p.locator('.composer').getByText(new RegExp(label)).first().waitFor()
      // CHECK usage-waiting
      await visible('当前额度已用完')
      for (const [status, text] of [
        ['unavailable', '暂时无法核对额度'],
        ['ready', '额度已恢复'],
      ]) {
        controls.controlStatusOverride = { status: 'systemError', quotaRecovery: status }
        const up = p.waitForResponse('**/targets/east/threads/shared/control')
        await p.evaluate(() => window.pollUsage())
        await up
        // CHECK usage-recovery
        await visible(text)
      }
      assert.deepEqual(commandWrites, [])
    },
    {},
    async ({ page: p, controls }) => {
      controls.controlStatusOverride = { status: 'systemError', quotaRecovery: 'waiting' }
      await p.addInitScript(() => {
        const install = setInterval.bind(window)
        window.setInterval = (cb, ms, ...rest) => {
          if (ms === 10000) window.pollUsage = cb
          return install(cb, ms, ...rest)
        }
      })
    },
  ))
