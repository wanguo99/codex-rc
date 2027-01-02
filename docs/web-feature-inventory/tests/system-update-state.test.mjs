import { test, assert, component } from './harness.mjs'

// The real Vue composable and v2 request wrapper run with an isolated response queue.
// Only the timers for this polling cycle and its API deadline are advanced by hand.
async function monitor(t, options = {}) {
  const p = await component(t)
  await p.evaluate(async (options) => {
    const { useServiceUpdates } = await import('/src/workspace/serviceUpdates.ts')
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/api.ts')
    const settings = {
      period: 'daily',
      channel: 'stable',
      strategy: 'notify',
      revision: null,
      confirmAutomatic: false,
    }
    const candidate = {
      ...settings,
      currentCommit: 'a'.repeat(40),
      latest: '0.1.0',
      state: 'idle',
      managed: true,
      configurable: true,
      source: 'github',
      installable: true,
      installPhase: null,
      operationId: null,
    }
    const id = 'rc.pendingInstall'
    if (options.receipt) sessionStorage.setItem(id, options.receipt)
    if (options.locked)
      Object.defineProperty(window, 'sessionStorage', {
        get() {
          throw new Error('blocked')
        },
      })
    const oldTimer = window.setTimeout.bind(window)
    const clearTimer = window.clearTimeout.bind(window)
    const timers = new Map()
    let counter = 0
    window.setTimeout = (fn, ms, ...args) => {
      if (![500, 1200, 3000, 5000, 25000, 30000, 300000].includes(ms)) return oldTimer(fn, ms, ...args)
      const k = --counter
      timers.set(k, { ms, run: () => fn(...args) })
      return k
    }
    window.clearTimeout = (k) => timers.delete(k) || clearTimer(k)
    let data = options.initial ?? {}
    let pending,
      operationId = null,
      aborted = 0,
      ready = true
    const log = []
    window.fetch = async (path, init) => {
      if (path !== '/api/v2/admin/updates') throw new Error('Unexpected fixture request')
      const { method, signal, body, headers } = init
      const params = body ? JSON.parse(body) : null
      if (params) operationId = params.operationId
      log.push({ method, device: headers['X-RC-Device'], params })
      let next = data
      if (next.hold)
        next = await new Promise((resolve, reject) => {
          pending = resolve
          signal.addEventListener(
            'abort',
            () => {
              aborted++
              reject(new DOMException('Simulated timeout', 'AbortError'))
            },
            { once: true },
          )
        })
      if (next.offline) throw new Error('Simulated outage')
      return {
        status: next.code ?? (params ? 202 : 200),
        ok: !next.code,
        headers: new Headers(),
        async json() {
          if (next.invalid) throw new SyntaxError('Simulated invalid JSON')
          if (next.code) return { detail: '模拟更新失败' }
          return { ...candidate, operationId, ...next }
        },
      }
    }
    bindSessionDevice('fixture')
    bindMutationReadiness(() => ready)
    const allowed = window.Vue.ref(options.enabled ?? true)
    const source = window.Vue.effectScope()
    const u = source.run(() => useServiceUpdates(() => allowed.value))
    const report = () => ({
      active: u.active.value,
      installing: u.installing.value,
      pending: u.pending.value,
      message: u.checkMessage.value,
      open: u.progressOpen.value,
      outcome: u.outcome.value,
      reconnecting: u.reconnecting.value,
      error: u.error.value,
      latest: u.status.value?.latest ?? null,
      log,
      aborted,
      receipt: options.locked ? null : sessionStorage.getItem(id),
      timers: Array.from(timers.values(), ({ ms }) => ms).sort((a, b) => a - b),
    })
    window.act = async (kind, next) => {
      if (next && typeof next === 'object') data = next
      if (kind === 'enable') allowed.value = next
      else if (kind === 'ready') ready = next
      else if (kind === 'stop') source.stop()
      else if (kind === 'minimize') u.progressOpen.value = false
      else if (kind === 'open') u.progressOpen.value = true
      else if (kind === 'resolve') pending(next)
      else if (kind === 'read') void u.refresh()
      else if (['check', 'configure', 'install'].includes(kind))
        void u.refresh(kind, kind === 'configure' ? settings : undefined)
      else if (typeof kind === 'number') {
        const found = Array.from(timers).find(([, timer]) => timer.ms === kind)
        if (!found) throw new Error('Unexpected timer ' + kind + ' instead of ' + report().timers)
        timers.delete(found[0])
        found[1].run()
      }
      await new Promise((resolve) => oldTimer(resolve, 0))
      return report()
    }
  }, options)
  return (kind = 'state', next) => p.evaluate(([event, data]) => window.act(event, data), [kind, next])
}

const id = '12345678-0000-4000-8000-000000000000'
const other = '12345678-0000-4000-8000-000000000001'
const downloading = { state: 'downloading', installPhase: 'downloading' }
const queued = { state: 'queued', installPhase: 'queued' }
const posted = (r) => r.log.filter((entry) => entry.method === 'POST')

test('授权开关联动读取、设备绑定、撤销、重获及卸载后的轮询清理', async (t) => {
  const act = await monitor(t, { enabled: false, initial: { hold: true } })
  // CHECK update-panel-denied
  assert.equal((await act('check')).log.length, 0)
  const pending = await act('enable', true)
  // CHECK update-panel-bound
  assert.deepEqual(pending.log, [{ method: 'GET', device: 'fixture', params: null }])
  assert.deepEqual(pending.timers, [25000])
  const revoked = await act('enable', false)
  // CHECK update-panel-revoke
  assert.equal(revoked.aborted, 1)
  assert.deepEqual(revoked.timers, [])
  assert.equal(revoked.latest, null)
  assert.equal(revoked.error, '')
  await act('state', {})
  const allowed = await act('enable', true)
  // CHECK update-panel-idle
  assert.equal(allowed.latest, '0.1.0')
  assert.deepEqual(allowed.timers, [300000])
  assert.equal((await act(300000)).log.length, 3)
  // CHECK update-panel-unmount
  assert.deepEqual((await act('stop')).timers, [])
})

test('检查取消旧读取，阻止双击，三个快速读取后改为活动间隔', async (t) => {
  const act = await monitor(t, { initial: { hold: true } })
  const waiting = await act('check', { hold: true })
  // CHECK update-panel-cancel-read
  assert.equal(waiting.aborted, 1)
  assert.equal(waiting.pending, 'check')
  assert.deepEqual(waiting.timers, [25000])
  const again = await act('install')
  // CHECK update-panel-double
  assert.equal(posted(again).length, 1)
  assert.equal(again.message, '正在检查更新…')
  assert.equal(again.open, false)
  const accepted = await act('resolve', { state: 'queued' })
  // CHECK update-panel-queued-check
  assert.equal(accepted.message, '正在检查更新…')
  assert.deepEqual(accepted.timers, [500])
  assert.equal(accepted.installing, false)
  const checking = await act(500, { state: 'checking' })
  assert.deepEqual(checking.timers, [500])
  assert.deepEqual((await act(500)).timers, [500])
  // CHECK update-panel-fast-check
  assert.deepEqual((await act(500)).timers, [3000])
  const completed = await act(3000, { state: 'completed' })
  // CHECK update-panel-checked
  assert.deepEqual(completed.timers, [300000])
  assert.equal(completed.message, '')
  assert.equal(completed.outcome, '')
  assert.equal(posted(completed).length, 1)
})

test('读取失败延迟三十秒，仅由轮询重试，提交策略没有单独的检查超时', async (t) => {
  const act = await monitor(t, { initial: { code: 503 } })
  const error = await act()
  // CHECK update-panel-read-error
  assert.deepEqual(error.timers, [30000])
  assert.equal(error.error, '模拟更新失败')
  assert.equal(error.log.length, 1)
  const ok = await act(30000, {})
  assert.equal(ok.error, '')
  assert.deepEqual(ok.timers, [300000])
  const holding = await act('configure', { hold: true })
  // CHECK update-panel-configure-pending
  assert.deepEqual(holding.timers, [])
  assert.equal(holding.pending, 'configure')
  assert.equal(holding.active, true)
  assert.equal(holding.open, false)
  assert.equal(posted(holding)[0].params.settings.confirmAutomatic, false)
  const conflict = await act('resolve', { code: 409 })
  // CHECK update-panel-configure-reject
  assert.match(conflict.error, /模拟更新失败/)
  assert.deepEqual(conflict.timers, [30000])
  const end = await act('configure', {})
  assert.deepEqual(end.timers, [300000])
  assert.equal(end.error, '')
})

test('检查响应超时后只核对操作号，核对失败不重放', async (t) => {
  const act = await monitor(t)
  const pending = await act('check', { hold: true })
  // CHECK update-panel-check-timeout
  assert.deepEqual(pending.timers, [25000])
  const uncertain = await act(25000)
  assert.equal(uncertain.aborted, 1)
  assert.equal(uncertain.message, '正在核对检查结果…')
  assert.equal(uncertain.active, true)
  assert.deepEqual(uncertain.timers, [500])
  const mismatch = await act(500, { operationId: other, state: 'completed' })
  // CHECK update-panel-check-mismatch
  assert.equal(mismatch.error, '未核对到本次检查，请稍后再试。')
  assert.equal(mismatch.message, '')
  assert.equal(mismatch.active, false)
  assert.equal(posted(mismatch).length, 1)
  assert.deepEqual(mismatch.timers, [30000])
})

test('检查的服务端错误与非 JSON 响应转为待核对，明确拒绝直接报错', async (t) => {
  const act = await monitor(t)
  for (const issue of [{ code: 503 }, { invalid: true }, { offline: true }]) {
    const pending = await act('check', issue)
    // CHECK update-panel-check-lost
    assert.equal(pending.message, '正在核对检查结果…')
    const ok = await act(500, { state: 'completed' })
    assert.equal(ok.message, '')
    assert.equal(ok.error, '')
    assert.equal(ok.installing, false)
  }
  const denied = await act('check', { code: 403 })
  // CHECK update-panel-check-forbidden
  assert.equal(denied.error, '模拟更新失败')
  assert.deepEqual(denied.timers, [30000])
  assert.equal(posted(denied).length, 4)
})

test('安装保存回执，三次快速读取后按浮窗展开状态调速，结果保留五秒', async (t) => {
  const act = await monitor(t)
  const waiting = await act('install', { hold: true })
  const submission = posted(waiting)[0]
  // CHECK update-panel-receipt
  assert.equal(waiting.receipt, submission.params.operationId)
  assert.equal(submission.params.target, '0.1.0')
  assert.equal(submission.device, 'fixture')
  assert.equal(waiting.open, true)
  assert.equal(waiting.installing, true)
  assert.equal(waiting.pending, 'install')
  assert.deepEqual(waiting.timers, [25000])
  const started = await act('resolve', queued)
  assert.deepEqual(started.timers, [500])
  assert.equal(started.message, '')
  assert.deepEqual((await act(500, downloading)).timers, [500])
  assert.deepEqual((await act(500)).timers, [500])
  // CHECK update-panel-fast-install
  assert.deepEqual((await act(500)).timers, [1200])
  await act('minimize')
  const closed = await act(1200)
  // CHECK update-panel-slow-install
  assert.equal(closed.open, false)
  assert.deepEqual(closed.timers, [3000])
  assert.equal(closed.receipt, waiting.receipt)
  await act('open')
  assert.deepEqual((await act(3000)).timers, [1200])
  const done = await act(1200, { state: 'completed' })
  // CHECK update-panel-success
  assert.equal(done.outcome, '升级成功')
  assert.equal(done.receipt, null)
  assert.equal(done.open, true)
  assert.deepEqual(done.timers, [5000, 300000])
  const dismissed = await act(5000)
  // CHECK update-panel-dismiss
  assert.equal(dismissed.open, false)
  assert.equal(dismissed.outcome, '升级成功')
  assert.equal(posted(dismissed).length, 1)
})

test('安装断网或超时保留操作号，只用 GET 核对，失败、回滚和中断独立收尾', async (t) => {
  const act = await monitor(t)
  for (const [problem, state, outcome] of [
    [{ offline: true }, 'failed', '升级失败'],
    [{ code: 502 }, 'rolledBack', '升级失败'],
    [{ hold: true }, 'interrupted', '更新中断，请核对服务版本'],
  ]) {
    const previous = await act('install', problem)
    assert.equal(previous.outcome, '')
    const interrupted = problem.hold ? await act(25000) : previous
    // CHECK update-panel-install-lost
    assert.equal(interrupted.reconnecting, true)
    assert.ok(interrupted.receipt)
    assert.equal(interrupted.open, true)
    const poll = await act(500, { offline: true })
    assert.equal(poll.receipt, interrupted.receipt)
    const result = await act(500, { state })
    // CHECK update-panel-finished
    assert.equal(result.outcome, outcome)
    assert.equal(result.receipt, null)
    assert.equal(result.reconnecting, false)
    assert.equal(result.open, true)
  }
  const reject = await act('install', { code: 409 })
  // CHECK update-panel-reject
  assert.equal(reject.outcome, '升级失败')
  assert.equal(reject.receipt, null)
  assert.deepEqual(reject.timers, [5000, 300000])
  assert.equal(posted(reject).length, 4)
})

test('页面恢复已有安装回执，权限撤销只重置内存，回执不匹配需人工核对', async (t) => {
  const act = await monitor(t, { receipt: id, initial: { ...downloading, operationId: id } })
  const resumed = await act()
  // CHECK update-panel-resume
  assert.equal(resumed.receipt, id)
  assert.equal(resumed.installing, true)
  assert.equal(resumed.open, true)
  assert.deepEqual(resumed.timers, [1200])
  const denied = await act('enable', false)
  // CHECK update-panel-keep
  assert.equal(denied.open, false)
  assert.equal(denied.receipt, id)
  assert.equal(denied.installing, false)
  assert.equal(denied.outcome, '')
  assert.deepEqual(denied.timers, [])
  await act('state', { operationId: other, state: 'completed' })
  const mismatch = await act('enable', true)
  // CHECK update-panel-mismatch
  assert.equal(mismatch.outcome, '未核对到本次更新，请确认版本')
  assert.equal(mismatch.open, true)
  assert.equal(mismatch.receipt, null)
  assert.equal(posted(mismatch).length, 0)
})

test('缺少本页回执时接入已在进行的安装，新操作号替代旧回执', async (t) => {
  const act = await monitor(t, { initial: { ...queued, operationId: id } })
  const first = await act()
  // CHECK update-panel-adopt
  assert.equal(first.receipt, id)
  assert.equal(first.open, true)
  await act('minimize')
  const newer = await act(1200, { state: 'switching', operationId: other })
  // CHECK update-panel-new-id
  assert.equal(newer.receipt, other)
  assert.equal(newer.outcome, '')
  assert.equal(newer.open, true)
  assert.deepEqual(newer.timers, [1200])
  const done = await act(1200, { state: 'completed', operationId: other })
  assert.equal(done.outcome, '升级成功')
  assert.equal(posted(done).length, 0)
})

test('无法持久化时仍能在内存核对当前提交，写权限未就绪不发送', async (t) => {
  const act = await monitor(t, { locked: true })
  const first = await act('install', queued)
  // CHECK update-panel-memory
  assert.equal(first.installing, true)
  assert.equal(first.receipt, null)
  const result = await act(500, { state: 'completed' })
  assert.equal(result.outcome, '升级成功')
  await act('ready', false)
  const denied = await act('install')
  // CHECK update-panel-disabled
  assert.equal(denied.outcome, '升级失败')
  assert.equal(posted(denied).length, 1)
  const deniedCheck = await act('check')
  assert.match(deniedCheck.error, /连接状态待核对/)
  assert.equal(posted(deniedCheck).length, 1)
})
