// No network or installer. Drive the real monitor, v2 adapter and HTTP client against in-memory replies.
import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { effectScope, ref } from 'vue'
import { createServer } from 'vite'
import { useServiceUpdates } from '../../src/features/settings/useServiceUpdates.ts'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { updatesPort } = await vite.ssrLoadModule('/src/adapters/v2/updates.ts')
const http = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const prior = '00000000-0000-4000-8000-000000000003'
const other = '00000000-0000-4000-8000-000000000004'
const idle = {
  state: 'idle',
  managed: true,
  installable: true,
  source: 'github',
  latest: '0.1.0',
  channel: 'stable',
  operationId: null,
}
const settings = {
  channel: 'stable',
  period: 'daily',
  strategy: 'notify',
  revision: prior,
  confirmAutomatic: false,
}
const never = (_cmd, signal) =>
  new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason), { once: true }))
function monitor(t, receipt = '') {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  globalThis.window = globalThis
  const scope = effectScope()
  const allowed = ref(false)
  const calls = []
  const events = []
  const server = { ready: true, reply: () => idle }
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    events.push(init.method)
    const cmd = init.body && JSON.parse(init.body)
    calls.push({ url, method: init.method, cmd, signal: init.signal, device: init.headers['X-RC-Device'] })
    const view = await server.reply(cmd, init.signal)
    return view instanceof Response ? view : Response.json(view)
  })
  http.bindSessionDevice('fixture-device', true)
  http.bindMutationReadiness(() => server.ready)
  const ui = scope.run(() =>
    useServiceUpdates(
      {
        ...updatesPort,
        readReceipt() {
          events.push('receipt')
          return receipt
        },
        writeReceipt(id) {
          receipt = id
        },
      },
      () => allowed.value,
    ),
  )
  t.after(() => {
    scope.stop()
    http.bindSessionDevice(null)
    http.bindMutationReadiness(null)
    delete globalThis.window
  })
  const tick = async (ms) => {
    t.mock.timers.tick(ms)
    await setImmediate()
  }
  const nextRead = async (ms) => {
    const before = calls.length
    await tick(ms - 1)
    assert.equal(calls.length, before)
    await tick(1)
    assert.equal(calls.length, before + 1)
    assert.equal(calls.at(-1).method, 'GET')
  }
  return { ui, server, allowed, calls, events, scope, tick, nextRead, receipt: () => receipt }
}

test('W24-653..657 authorization changes cancel reads and retain only the tab receipt', async (t) => {
  const m = monitor(t, prior)
  const { ui, allowed, events, server, calls } = m
  for (const action of [undefined, 'install', 'check', 'configure']) await ui.refresh(action, settings)
  assert.deepEqual(events, [])
  const pending = Promise.withResolvers()
  server.reply = () => pending.promise
  allowed.value = true
  assert.deepEqual(events, ['receipt', 'GET'])
  assert.equal(calls[0].device, 'fixture-device')
  assert.equal(calls[0].url, '/api/v2/admin/updates')
  assert.ok(ui.installing.value && ui.progressOpen.value)
  allowed.value = false
  assert.ok(calls[0].signal.aborted)
  assert.equal(ui.active.value, false)
  assert.equal(ui.progressOpen.value, false)
  assert.equal(m.receipt(), prior)
  server.reply = () => ({ ...idle, state: 'verifying', operationId: prior })
  allowed.value = true
  await setImmediate()
  assert.deepEqual(events, ['receipt', 'GET', 'receipt', 'GET'])
  assert.equal(ui.status.value.state, 'verifying')
  pending.resolve({ ...idle, state: 'completed', operationId: prior })
  await setImmediate()
  assert.equal(ui.status.value.state, 'verifying')
  assert.equal(ui.outcome.value, '')
  http.bindSessionDevice('next-device')
  assert.equal(ui.status.value, undefined)
  assert.equal(m.receipt(), prior)
  await ui.refresh('install')
  await m.tick(300000)
  assert.equal(calls.length, 2)
})

test('W24-658 W24-659 only the newest snapshot may update or schedule another read', async (t) => {
  const { server, ui, calls, allowed, nextRead, scope, tick } = monitor(t)
  const late = Promise.withResolvers()
  server.reply = () => late.promise
  allowed.value = true
  server.reply = () => idle
  await ui.refresh()
  assert.ok(calls[0].signal.aborted)
  late.resolve({ ...idle, latest: '9.9.9' })
  await setImmediate()
  assert.equal(ui.status.value.latest, idle.latest)
  assert.equal(ui.error.value, '')
  server.reply = never
  await nextRead(300000)
  await tick(24999)
  assert.ok(!calls.at(-1).signal.aborted)
  await tick(1)
  assert.ok(calls.at(-1).signal.aborted)
  assert.match(ui.error.value, /网络连接异常/)
  await nextRead(30000)
  scope.stop()
  assert.ok(calls.at(-1).signal.aborted)
  await tick(300000)
  assert.equal(calls.length, 4)
})

for (const action of ['check', 'install', 'configure']) {
  test('W24-660..665 dispatch deadline and no double write ' + action, async (t) => {
    const m = monitor(t)
    const { server, ui, calls, allowed, tick } = m
    allowed.value = true
    await setImmediate()
    const held = Promise.withResolvers()
    server.reply = action === 'configure' ? () => held.promise : never
    const sent = ui.refresh(action, action === 'configure' ? settings : undefined)
    assert.equal(ui.pending.value, action)
    for (const extra of [undefined, 'check', 'install', 'configure']) await ui.refresh(extra)
    assert.equal(calls.length, 2)
    const { cmd, device, signal } = calls[1]
    assert.equal(device, 'fixture-device')
    assert.equal(cmd.action, action)
    assert.match(cmd.operationId, /^[0-9a-f-]{36}$/)
    assert.equal(cmd.target, action === 'install' ? idle.latest : null)
    assert.deepEqual(cmd.settings, action === 'configure' ? settings : undefined)
    assert.equal(m.receipt(), action === 'install' ? cmd.operationId : '')
    await tick(24999)
    assert.ok(!signal.aborted)
    await tick(1)
    if (action === 'configure') {
      assert.ok(!signal.aborted && ui.active.value)
      held.resolve({ ...idle, ...settings, revision: cmd.operationId })
      assert.ok(await sent)
      assert.equal(ui.status.value.revision, cmd.operationId)
      await m.nextRead(300000)
    } else {
      await sent
      assert.ok(signal.aborted && ui.active.value)
      assert.equal(ui.checkMessage.value, action === 'check' ? '正在核对检查结果…' : '')
      assert.equal(ui.reconnecting.value, action === 'install')
      assert.equal(m.receipt(), action === 'install' ? cmd.operationId : '')
      server.reply = () => ({ ...idle, operationId: cmd.operationId, state: 'completed' })
      await m.nextRead(500)
      assert.equal(ui.active.value, false)
      assert.equal(ui.outcome.value, action === 'install' ? '升级成功' : '')
    }
    assert.deepEqual(
      calls.map((c) => c.method),
      ['GET', 'POST', 'GET'],
    )
    assert.equal(m.receipt(), '')
  })
}

test('W24-662 a blocked device cannot dispatch an update or retain an unsent receipt', async (t) => {
  const m = monitor(t)
  m.allowed.value = true
  await setImmediate()
  m.server.ready = false
  for (const action of ['check', 'configure', 'install']) {
    await m.ui.refresh(action, action === 'configure' ? settings : undefined)
    if (action === 'install') assert.equal(m.ui.outcome.value, '升级失败')
    else assert.match(m.ui.error.value, /连接状态待核对/)
    assert.equal(m.ui.active.value, false)
    assert.equal(m.receipt(), '')
  }
  assert.deepEqual(m.events, ['receipt', 'GET'])
})

for (const action of ['check', 'install']) {
  test('W24-666 W24-688..693 poll cadence and expiry ' + action, async (t) => {
    const { server, ui, calls, allowed, nextRead, tick } = monitor(t)
    allowed.value = true
    await setImmediate()
    await nextRead(300000)
    let snapshot
    server.reply = (cmd) => {
      if (cmd) snapshot = { ...idle, state: 'queued', operationId: cmd.operationId }
      return snapshot
    }
    const install = action === 'install'
    await ui.refresh(action)
    assert.equal(ui.checkMessage.value, install ? '' : '正在检查更新…')
    assert.equal(ui.installing.value, install)
    for (let n = 0; n < 3; n++) {
      await ui.refresh('check')
      await ui.refresh('install')
      await ui.refresh('configure', settings)
      await nextRead(500)
    }
    ui.progressOpen.value = false
    await nextRead(install ? 1200 : 3000)
    snapshot.state = 'completed'
    await nextRead(3000)
    assert.equal(ui.progressOpen.value, install)
    assert.equal(ui.active.value, false)
    if (install) {
      await tick(4999)
      assert.ok(ui.progressOpen.value)
      await tick(1)
      assert.ok(!ui.progressOpen.value)
      assert.equal(ui.outcome.value, '升级成功')
    }
    server.reply = () => Response.json({ detail: '暂时不可用' }, { status: 503 })
    await nextRead(install ? 295000 : 300000)
    assert.equal(ui.error.value, '暂时不可用')
    server.reply = () => idle
    await nextRead(30000)
    assert.equal(ui.error.value, '')
    assert.equal(calls.filter((c) => c.method === 'POST').length, 1)
  })
}

test('W24-680..687 adopt a new active job, reject unrelated success and retire old timers', async (t) => {
  const m = monitor(t, prior)
  const { ui, server, allowed, tick, calls } = m
  server.reply = () => ({ ...idle, operationId: other, state: 'completed' })
  allowed.value = true
  await setImmediate()
  assert.equal(ui.outcome.value, '未核对到本次更新，请确认版本')
  assert.equal(m.receipt(), '')
  const read = async (operationId, state) => {
    server.reply = () => ({ ...idle, operationId, state })
    await ui.refresh()
  }
  await read(null, 'verifying')
  assert.equal(m.receipt(), '')
  await read(prior, 'downloading')
  assert.equal(m.receipt(), prior)
  assert.equal(ui.outcome.value, '')
  await read(other, 'switching')
  assert.equal(m.receipt(), other)
  assert.ok(ui.progressOpen.value)
  for (const [state, text] of [
    ['failed', '升级失败'],
    ['rolledBack', '升级失败'],
    ['interrupted', '更新中断，请核对服务版本'],
    ['completed', '升级成功'],
  ]) {
    await read(other, 'verifying')
    ui.progressOpen.value = false
    await read(other, state)
    assert.equal(m.receipt(), '')
    assert.equal(ui.outcome.value, text)
    assert.ok(ui.progressOpen.value)
  }
  await read(prior, 'verifying')
  await tick(5000)
  assert.equal(m.receipt(), prior)
  assert.ok(ui.progressOpen.value)
  assert.equal(ui.outcome.value, '')
  assert.ok(calls.every((c) => c.method === 'GET'))
})

test('W24-612 W24-613 an installable flag alone cannot bind missing or abbreviated targets', async (t) => {
  const m = monitor(t)
  m.allowed.value = true
  await setImmediate()
  for (const [source, localCommit, permitted] of [
    ['github', null, true],
    ['local', 'b'.repeat(40), true],
    ['local', 'b'.repeat(8), false],
    ['local', null, false],
    [undefined, null, false],
  ]) {
    m.server.reply = () => ({ ...idle, source, localCommit })
    await m.ui.refresh()
    assert.equal(m.ui.status.value.installable, permitted)
    assert.equal(m.ui.error.value, '')
  }
  for (const malformed of [{ currentCommit: 17 }, { localCommit: {} }, { latest: 42 }]) {
    m.server.reply = () => ({ ...idle, ...malformed })
    await m.ui.refresh()
    assert.match(m.ui.error.value, /未核对/)
  }
  assert.ok(m.calls.every((c) => c.method === 'GET'))
})

test('INT-104 an obsolete poll cannot retire a newer policy refusal or restore it after access is lost', async (t) => {
  const { ui, server, allowed, calls, nextRead, tick, receipt } = monitor(t)
  const policy = { ...idle, ...settings, configurable: true }
  server.reply = () => policy
  allowed.value = true
  await setImmediate()
  const deny = async (detail) => {
    server.reply = () => Response.json({ detail }, { status: 409 })
    await ui.refresh('configure', settings)
    const message = detail + '（操作 ID：' + calls.at(-1).cmd.operationId + '）'
    assert.equal(ui.saveError.value, message)
    return message
  }
  const first = await deny('第一次拒绝')
  const late = Promise.withResolvers()
  server.reply = () => late.promise
  await nextRead(30000)
  assert.equal(ui.saveError.value, first)
  const stale = calls.at(-1)
  const second = await deny('第二次拒绝')
  assert.ok(stale.signal.aborted)
  late.resolve({ ...policy, revision: other })
  await setImmediate()
  assert.equal(ui.status.value.revision, prior)
  assert.equal(ui.saveError.value, second)
  server.reply = () => Response.json({ detail: '读取失败' }, { status: 503 })
  await nextRead(30000)
  assert.equal(ui.error.value, '读取失败')
  assert.equal(ui.saveError.value, second)
  server.reply = () => policy
  await nextRead(30000)
  assert.equal(ui.error.value, '')
  assert.equal(ui.saveError.value, second)
  const lost = Promise.withResolvers()
  server.reply = () => lost.promise
  await nextRead(300000)
  allowed.value = false
  assert.equal(ui.saveError.value, '')
  assert.equal(ui.status.value, undefined)
  assert.ok(calls.at(-1).signal.aborted)
  lost.resolve(policy)
  await tick(300000)
  assert.equal(ui.status.value, undefined)
  assert.equal(ui.saveError.value, '')
  assert.deepEqual(
    calls.map((c) => c.cmd?.action ?? c.method),
    ['GET', 'configure', 'GET', 'configure', 'GET', 'GET', 'GET'],
  )
  assert.notEqual(calls[1].cmd.operationId, calls[3].cmd.operationId)
  assert.equal(receipt(), '')
})
