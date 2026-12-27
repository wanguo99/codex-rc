import { assert, component, test } from './harness.mjs'

test('观测字段、状态优先级、已结束实例不可复活、同刻不替换、观测年龄择取', async (t) => {
  const p = await component(t)
  const got = await p.evaluate(async () => {
    const {
      readTerminalSlots: read,
      mergeTerminals: merge,
      terminalTime,
      describeTerminals: describe,
    } = await import('/src/workspace/terminalStatus.ts')
    const active = { slot: 2, state: 'active', confirmedAt: 1700000000000, instance: 'a'.repeat(32) }
    const stale = { ...active, confirmedAt: active.confirmedAt - 120000 }
    const ended = { ...active, state: 'ended' }
    const next = { ...active, instance: 'b'.repeat(32) }
    const current = new Date()
    const old = new Date(2001, 0, 2, 3, 4)
    return {
      valid: read(
        ['active', 'idle', 'ended', 'unknown'].map((state, i) => ({ ...active, slot: i + 1, state })),
      ).length,
      invalid: [
        read([active, active]),
        read(null),
        read(Array(5).fill(active)),
        ...[
          { slot: 0 },
          { slot: 5 },
          { slot: 1.2 },
          { state: 'waiting' },
          { instance: 'xyz' },
          { confirmedAt: 0 },
          { confirmedAt: 0.5 },
          { confirmedAt: 8640000000000001 },
        ].map((values) => read([{ ...active, ...values }])),
      ],
      merge: [
        merge([active], [{ ...stale, state: 'idle' }])[0].state,
        merge([ended], [{ ...active, confirmedAt: active.confirmedAt + 1 }])[0].state,
        merge([ended], [next])[0].state,
        merge([ended], [{ ...next, confirmedAt: active.confirmedAt + 1 }])[0].state,
      ],
      time: [terminalTime(current.getTime()), terminalTime(old.getTime())],
      labels: [
        describe([{ ...stale, slot: 1 }, active, { ...active, state: 'unknown', slot: 3 }]),
        describe([{ ...stale, slot: 1, state: 'idle' }, active], '状态未知'),
        describe([ended, { ...stale, state: 'ended', slot: 1 }]),
        describe([
          { ...active, state: 'idle' },
          { ...stale, slot: 1, state: 'unknown' },
        ]),
        describe([]),
      ],
      dates: [terminalTime(stale.confirmedAt), terminalTime(active.confirmedAt)],
    }
  })
  // CHECK term-validate
  assert.deepEqual([got.valid, got.invalid], [4, Array(11).fill(null)])
  // CHECK term-merge
  assert.deepEqual(got.merge, ['active', 'ended', 'ended', 'active'])
  // CHECK term-time
  assert.match(got.time[0], /^\d\d:\d\d$/)
  assert.equal(got.time[1], '1/2 03:04')
  const [a, b] = got.dates
  // CHECK term-label
  assert.deepEqual(got.labels, [
    '终端 ×3 · 运行中 · 上次确认 ' + a,
    '终端 ×2 · 状态未知 · 上次确认 ' + b,
    '终端 · 已结束 · 上次确认 ' + b,
    '终端 ×2 · 状态未知 · 上次确认 ' + a,
    '',
  ])
})

test('缓存限额、只读观测撤销与空结果，不持有终端输出', async (t) => {
  const p = await component(t)
  const got = await p.evaluate(async () => {
    const { useTerminalReports } = await import('/src/workspace/terminalStatus.ts')
    const { prepareTerminal } = await import('/src/workspace/terminalSocket.ts')
    const { ref, createApp, nextTick, h } = window.Vue
    const instances = [],
      timers = new Map()
    let id = 0
    window.WebSocket = class {
      sent = []
      closed = false
      constructor(url, protocols) {
        instances.push(this)
        this.protocols = protocols
        this.url = url
      }
      close() {
        this.closed = true
      }
      send(data) {
        this.sent.push(JSON.parse(data))
      }
    }
    const old = window.setTimeout
    window.setTimeout = (fn, ms, ...args) => {
      if (ms !== 10000 && ms !== 16000) return old(fn, ms, ...args)
      timers.set(++id, { fn, ms })
      return id
    }
    const clear = window.clearTimeout
    window.clearTimeout = (timer) => (timers.has(timer) ? timers.delete(timer) : clear(timer))
    const fire = (ms) => [...timers.values()].find((e) => e.ms === ms).fn()
    const pending = prepareTerminal('device')
    const ws0 = instances.at(-1)
    fire(10000)
    const taken = pending.take()
    const versions = ref({ a: { epoch: 'one' }, b: { epoch: 'same' } })
    let reports
    const app = createApp({
      setup() {
        reports = useTerminalReports(versions)
        return () => h('div')
      },
    })
    app.mount('#app')
    const row = (n) => ({ target: 'a', epoch: 'one', threadId: String(n), thread: {} })
    const observed = { slot: 1, state: 'active', instance: 'a'.repeat(32), confirmedAt: 7 }
    for (let i = 0; i < 129; i++) reports.remember(row(i), [observed])
    const limit = [reports.read(row(0)).length, reports.read(row(128)).length]
    const check = (n) => reports.refresh(row(n), 'device', () => true)
    const request = check(120)
    const current = instances.at(-1)
    current.onopen()
    await check(120)
    const single = instances.length
    current.onmessage({ data: JSON.stringify({ type: 'inventory', slots: [] }) })
    const invalid = [await request, current.closed, reports.failed(row(120)), reports.read(row(120)).length]
    const late = check(120)
    reports.remember(row(120), [{ ...observed, confirmedAt: 8 }])
    fire(16000)
    const timeout = [await late, reports.failed(row(120)), instances.at(-1).closed]
    const a = check(110)
    const first = instances.at(-1)
    const b = check(111)
    const second = instances.at(-1)
    reports.forget(row(111))
    await Promise.all([a, b])
    const c = check(112)
    const third = instances.at(-1)
    versions.value = null
    await nextTick()
    await c
    const n = reports.read(row(120)).length
    versions.value = { a: { epoch: 'two' } }
    await nextTick()
    reports.remember(row(120), [observed])
    const after = reports.read(row(120)).length
    const other = { target: 'b', epoch: 'same', threadId: 't', thread: {} }
    versions.value = { b: { epoch: 'same' } }
    await nextTick()
    reports.remember(other, [observed])
    reports.forgetTarget('b')
    const d = reports.refresh(other, 'device', () => true)
    const last = instances.at(-1)
    app.unmount()
    await d
    return {
      pending: [
        ws0.closed,
        ws0.sent.length,
        taken !== ws0,
        taken.protocols,
        taken.url.endsWith('/api/v2/terminal'),
      ],
      limit,
      invalid,
      timeout,
      single,
      states: [first.closed, second.closed, third.closed, last.closed, n, after, reports.read(other).length],
    }
  })
  // CHECK term-timeout
  assert.deepEqual(got.pending, [true, 0, true, ['codex-rc-terminal-v1', 'device.device'], true])
  // CHECK term-cache
  assert.deepEqual(got.limit, [0, 1])
  // CHECK term-refresh
  assert.deepEqual([got.single, got.invalid, got.timeout], [3, [false, true, true, 1], [false, false, true]])
  // CHECK term-cancel
  assert.deepEqual(got.states, [true, true, true, true, 1, 0, 0])
})
