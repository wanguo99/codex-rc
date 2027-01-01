import { check } from './check.mjs'

export function deadline({ pending }) {
  check(
    'W23-011',
    [
      pending[0],
      pending[1],
      pending[2],
      pending[3].join() === 'codex-rc-terminal-v1,device.device',
      pending[4],
    ],
    [true, 0, true, true, true],
  )
}

export async function scope(page, got) {
  const probe = await page.evaluate(async () => {
    const { useTerminalWorkspace } = await import('/src/features/terminal/index.ts')
    const { terminalPort } = await import('/src/adapters/terminal/index.ts')
    const { describeTerminals, terminalTime } = await import('/src/domain/terminalStatus.ts')
    const { terminalResumeCommand } = await import('/src/domain/terminalResume.ts')
    const { createApp, ref, h, nextTick } = window.Vue
    const old = {
      WebSocket: window.WebSocket,
      setTimeout: window.setTimeout,
      clearTimeout: window.clearTimeout,
    }
    const sockets = [],
      active = [],
      warnings = [],
      out = {}
    const row = (target, threadId) => ({ target, epoch: 'current', threadId, thread: {} })
    const a = row('east', 'one'),
      b = row('east', 'two'),
      peer = row('west', 'one')
    const slot = (n, state = 'active') => ({
      slot: n,
      state,
      confirmedAt: new Date(2001, 0, n, 3, 4).getTime(),
      instance: String(n).repeat(32),
    })
    const versions = ref({ east: { epoch: 'current' }, west: { epoch: 'current' } }),
      current = ref(a),
      inspection = ref(a)
    let host
    const app = createApp({
      setup() {
        host = useTerminalWorkspace({
          sshTerminalEnabled: true,
          transport: terminalPort,
          current,
          inspection,
          versions,
          environments: ref(
            ['east', 'west'].map((target) => ({ target, connection: 'online', manageable: true })),
          ),
          archived: ref(false),
          workspaceModalOpen: ref(false),
          device: () => 'sample',
          valid: () => true,
          showToast: (message) => warnings.push(message),
        })
        return () => h('div')
      },
    })
    const root = document.createElement('div')
    const latest = () => sockets.at(-1)
    const label = (row) => host.terminalLabel(row)
    const remembered = (row) => !!label(row)
    const put = (row) => host.rememberTerminal(row, [slot(1)])
    const cache = () => [a, b, peer].map(remembered)
    const isEmpty = (ws) => [ws.closed, ws.requests.length, host.terminal.value === null]
    let mounted = false
    try {
      // The test owns all handshakes from the first constructor onward. Only
      // a read-only inspection can send a frame in this fixture.
      window.WebSocket = class {
        closed = false
        requests = []
        constructor(url, protocols) {
          this.bound =
            url ===
              (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/v2/terminal' &&
            protocols.join() === 'codex-rc-terminal-v1,device.sample'
          sockets.push(this)
        }
        send(raw) {
          const f = JSON.parse(raw)
          if (f.type !== 'inspect') throw Error('Unexpected terminal write')
          this.requests.push([f.targetId, f.epoch, f.threadId])
        }
        close() {
          this.closed = true
        }
      }
      window.setTimeout = (fn, ms, ...args) => {
        if (ms !== 10000 && ms !== 16000) return old.setTimeout(fn, ms, ...args)
        const timer = { ms, fn }
        active.push(timer)
        return timer
      }
      window.clearTimeout = (id) => {
        const i = active.indexOf(id)
        if (i < 0) return old.clearTimeout(id)
        active.splice(i, 1)
      }
      app.mount(root)
      mounted = true
      host.openTerminal()
      const connection = latest()
      out.setup = [connection.bound, active.map((t) => t.ms), connection.requests.length]
      window.dispatchEvent(new PageTransitionEvent('pagehide'))
      out.hide = [...isEmpty(connection), active.length]
      host.openTerminal()
      const changed = latest()
      current.value = b
      await nextTick()
      out.changed = [...isEmpty(changed), active.length]
      current.value = a
      await nextTick()

      host.reportTerminal(a, '已连接')
      out.local = [label(a)?.text, label(a)?.refreshable, remembered(b), remembered(peer)]
      host.reportTerminal(a, '')
      out.deleted = [remembered(a)]
      host.reportTerminal(a, '已连接')
      host.reportTerminal(a, '已结束')
      out.deleted.push(remembered(a))
      put(a)
      put(b)
      put(peer)
      host.reportTerminal(a, '已连接')
      host.openTerminal()
      const forgotten = latest()
      host.forgetTerminal(a)
      out.forgot = [...isEmpty(forgotten), cache()]
      put(a)
      const first = host.refreshTerminal(),
        ws = latest(),
        count = sockets.length
      await host.refreshTerminal()
      out.same = [sockets.length === count, label(a)?.busy, ws.requests.length, active.map((t) => t.ms)]
      inspection.value = b
      await nextTick()
      await first
      out.redirect = [ws.closed, sockets.length === count, label(b)?.busy]
      const next = host.refreshTerminal()
      const nextWs = latest()
      nextWs.onopen()
      out.redirect.push(nextWs.requests)
      host.forgetTerminal(b)
      await next
      out.session = [nextWs.closed, cache(), active.length]
      put(b)
      const refresh = host.refreshTerminal()
      const timeout = latest()
      const before = timeout.requests.length
      timeout.onopen()
      const timer = active[0]
      timer.fn()
      await refresh
      timeout.onmessage({ data: JSON.stringify({ type: 'inventory', slots: [slot(2)] }) })
      out.timeout = [
        timer.ms,
        before,
        timeout.requests,
        timeout.closed,
        active.length,
        label(b)?.busy,
        label(b)?.text,
        warnings.length,
      ]

      const target = host.refreshTerminal(),
        targetWs = latest()
      host.forgetTerminalTarget('east')
      await target
      out.target = [targetWs.closed, cache(), active.length]
      put(a)
      put(b)
      const obsolete = host.refreshTerminal(),
        obsoleteWs = latest()
      versions.value = { ...versions.value, east: { epoch: 'next' } }
      await nextTick()
      await obsolete
      put(a)
      out.epoch = [obsoleteWs.closed, cache(), active.length]

      inspection.value = peer
      await nextTick()
      const final = host.refreshTerminal(),
        last = latest()
      app.unmount()
      mounted = false
      await final
      out.unmount = [last.closed, active.length, warnings.length]
    } finally {
      if (mounted) app.unmount()
      Object.assign(window, old)
    }

    const now = new Date()
    now.setHours(3, 4, 0, 0)
    out.today = terminalTime(now.getTime())
    out.mixed = describeTerminals([slot(1, 'idle'), slot(3, 'active'), slot(2, 'active'), slot(4, 'ended')])
    // Compare only strings produced by the pure formatter. No shell runs.
    const unix = terminalResumeCommand("-id's", { kind: 'unix', path: '/fixture/test socket' })
    const windows = terminalResumeCommand("-id's", { kind: 'windows-default' })
    out.unix =
      unix === ['codex', 'resume', '--remote', "'unix:///fixture/test socket'", '--', "'-id'\\''s'"].join(' ')
    out.windows = windows === ['codex', 'resume', '--remote', 'unix://', '--', "'-id''s'"].join(' ')
    return out
  })
  check('W23-009', probe.hide, [true, 0, true, 0])
  check('W23-010', probe.changed, [true, 0, true, 0])
  check('W23-011', probe.setup, [true, [10000], 0])
  check(
    'W23-012',
    [probe.local, probe.deleted],
    [
      ['终端 · 已连接', false, false, false],
      [false, false],
    ],
  )
  check('W23-013', probe.forgot, [true, 0, true, [false, true, true]])
  check('W23-019', probe.today, '03:04')
  check('W23-020', got.time[1], '1/2 03:04')
  check('W23-021', got.labels[0], '终端 ×3 · 运行中 · 上次确认 ' + got.dates[0])
  check(
    'W23-022',
    [got.labels[1], got.labels[3]],
    ['终端 ×2 · 状态未知 · 上次确认 ' + got.dates[1], '终端 ×2 · 状态未知 · 上次确认 ' + got.dates[0]],
  )
  check('W23-025', [probe.mixed, got.labels[2]], ['终端 ×3 · 运行中 · 上次确认 1/2 03:04', ''])
  check('W23-026', probe.local.slice(0, 2), ['终端 · 已连接', false])
  check('W23-030', probe.same, [true, true, 0, [16000]])
  check('W23-031', probe.redirect, [true, true, false, [['east', 'current', 'two']]])
  check('W23-036', probe.epoch, [true, [false, false, true], 0])
  check('W23-037', probe.session, [true, [true, false, true], 0])
  check('W23-038', probe.target, [true, [false, false, true], 0])
  check('W23-039', probe.unmount, [true, 0, 1])
  check('W23-195', probe.unix, true)
  check('W23-196', probe.windows, true)
  check('W23-329', probe.timeout, [
    16000,
    0,
    [['east', 'current', 'two']],
    true,
    0,
    false,
    '终端 ×1 · 状态未知 · 上次确认 1/1 03:04',
    1,
  ])
}
