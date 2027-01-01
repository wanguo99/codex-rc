import { assert, component, mount, patch, test } from './harness.mjs'
import { tick } from './workbench.mjs'

test('control reader cancels stale selection, archive and deselection reads', async (t) => {
  const p = await component(t)
  const seen = await p.evaluate(async () => {
    const { useCommands } = await import('/src/workspace/commandStore.ts')
    const owner = { principalId: 'case', workspaceId: 'sample', deviceId: 'demo' }
    const yes = () => true
    const none = () => {}
    const selected = Vue.ref(null)
    const archived = Vue.ref(false)
    let commands
    const reads = [],
      changes = []
    const adapter = {
      readCommandControl: ({ threadId }, signal) =>
        new Promise((resolve) => {
          reads.push({
            threadId,
            signal,
            done: () => resolve({ permitted: true, operations: [], thread: { id: threadId } }),
          })
        }),
    }
    const mount = Vue.createApp({
      setup() {
        commands = useCommands(adapter, owner, selected, archived, yes, yes, none, none)
        return () => null
      },
    })
    mount.mount('#app')
    const state = async () => {
      await new Promise((resolve) => setTimeout(resolve))
      changes.push([
        reads.map((row) => row.threadId + (row.signal.aborted ? '-' : '+')).join(' '),
        commands.checking.value,
        commands.control.value?.thread.id ?? null,
        commands.error.value,
      ])
    }
    const choose = (threadId) =>
      (selected.value = threadId ? { target: 'demo', threadId, epoch: 'now' } : null)
    choose('first')
    await state()
    choose('second')
    await state()
    reads[0].done()
    await state()
    reads[1].done()
    await state()
    commands.error.value = 'fixture'
    choose('third')
    await state()
    archived.value = true
    await state()
    reads[2].done()
    await state()
    archived.value = false
    await state()
    choose(null)
    await state()
    reads[3].done()
    await state()
    choose('fourth')
    await state()
    mount.unmount()
    reads[4].done()
    await state()
    return changes
  })
  // CHECK auto-control-switch
  assert.deepEqual(seen.slice(0, 5), [
    ['first+', true, null, ''],
    ['first- second+', true, null, ''],
    ['first- second+', true, null, ''],
    ['first- second+', false, 'second', ''],
    ['first- second+ third+', true, null, ''],
  ])
  // CHECK auto-control-archive
  assert.deepEqual(seen.slice(5, 8), [
    ['first- second+ third-', false, null, ''],
    ['first- second+ third-', false, null, ''],
    ['first- second+ third- third+', true, null, ''],
  ])
  // CHECK auto-control-deselect
  assert.deepEqual(seen.slice(8, 10), [
    ['first- second+ third- third-', false, null, ''],
    ['first- second+ third- third-', false, null, ''],
  ])
  // CHECK auto-control-retire
  assert.deepEqual(seen.slice(10), [
    ['first- second+ third- third- fourth+', true, null, ''],
    ['first- second+ third- third- fourth-', false, null, ''],
  ])
})

async function details(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const api = await import('/src/api.ts')
    api.bindSessionDevice('fixture-device')
    window.steps = []
    window.clocks = []
    window.delays = []
    window.poll = () => delays.shift().fn()
    window.events = []
    const timer = window.setTimeout.bind(window)
    window.setTimeout = (fn, delay, ...rest) =>
      [750, 10000].includes(delay) ? delays.push({ delay, fn }) : timer(fn, delay, ...rest)
    AbortSignal.timeout = (ms) => {
      const clock = new AbortController()
      clocks.push({ ms, clock })
      return clock.signal
    }
    const load = window.fetch
    window.snapshot = {
      targetId: 'example',
      state: 'offline',
      operationId: 'first',
      binding: { linuxUser: 'synthetic', address: '192.0.2.87', port: 22 },
    }
    window.credentials = []
    window.holdStatus = false
    window.fetch = (path, options) => {
      if (typeof path !== 'string' || !path.startsWith('/api/v2/targets/example/')) return load(path, options)
      const key = path.split('/').at(-1)
      steps.push(key)
      const signal = options.signal
      if (key === 'status' && !holdStatus) return Promise.resolve(Response.json(snapshot))
      return new Promise((resolve, reject) => {
        signal.addEventListener(
          'abort',
          () => {
            events.push(key)
            reject(signal.reason)
          },
          { once: true },
        )
        if (key === 'credentials')
          credentials.push(() =>
            resolve(
              Response.json({
                canRememberPassword: true,
                savedPassword: { id: 'fixture' },
                active: null,
                candidate: null,
              }),
            ),
          )
      })
    }
    window.advance = (status) => {
      Object.assign(snapshot, status)
      poll()
    }
  })
  const target = {
    id: 'example',
    label: 'example',
    manageable: true,
    status: 'unconfigured',
    role: 'owner',
    kind: 'ssh',
    connectionState: 'offline',
    configRevision: 4,
  }
  await mount(p, 'EnvironmentConnection.vue', { target, locked: false, open: false })
  await patch(p, { open: true })
  await p.waitForFunction(() => window.delays.length > 0)
  return p
}

for (const change of ['operation', 'state']) {
  test(`target credential refresh replaces in-flight read after ${change} change`, async (t) => {
    const p = await details(t)
    const step = async (record) => {
      await p.evaluate((value) => window.advance(value), record)
      await p.waitForFunction(() => window.delays.length > 0)
    }
    await step({ lastVerifiedAt: 'stamp' })
    // CHECK auto-poll-verification
    assert.deepEqual(await p.evaluate(() => [steps, events, delays[0].delay]), [
      ['credentials', 'status', 'status'],
      [],
      10000,
    ])
    if (change === 'state') {
      await step({ state: 'connecting', operationId: 'second' })
      // CHECK auto-poll-connecting
      assert.deepEqual(await p.evaluate(() => [steps, events, delays[0].delay]), [
        ['credentials', 'status', 'status', 'status'],
        [],
        750,
      ])
    }
    await step({ state: 'offline', operationId: 'second' })
    // CHECK auto-poll-replace
    assert.deepEqual(await p.evaluate(() => [steps.slice(-2), events, delays[0].delay]), [
      ['status', 'credentials'],
      ['credentials'],
      10000,
    ])
    await p.evaluate(() => window.credentials[1]())
    await tick(p)
    assert.equal(await p.locator('.connection-auth-form select').inputValue(), 'saved_password')
    assert.equal(await p.getByText(/SSH 凭据状态暂不可用/).count(), 0)
  })
}

test('target details independently time out credential and status reads and continue polling', async (t) => {
  const p = await details(t)
  await p.evaluate(() => {
    window.holdStatus = true
    window.poll()
  })
  assert.deepEqual(await p.evaluate(() => clocks.map(({ ms }) => ms)), [12000, 12000, 12000])
  await p.evaluate(() => clocks[0].clock.abort(new DOMException('fixture-credential', 'TimeoutError')))
  await p.getByText(/SSH 凭据状态暂不可用/).waitFor()
  // CHECK auto-poll-credential-deadline
  assert.deepEqual(await p.evaluate(() => [events, delays.length]), [['credentials'], 0])
  assert.equal(await p.locator('.connection-detail-state').getAttribute('data-state'), 'offline')
  await p.evaluate(() => clocks[2].clock.abort(new DOMException('fixture-status', 'TimeoutError')))
  await p.getByText(/fixture-status/).waitFor()
  // CHECK auto-poll-status-deadline
  assert.deepEqual(await p.evaluate(() => [events, delays[0].delay]), [['credentials', 'status'], 10000])
  assert.equal(await p.getByText(/SSH 凭据状态暂不可用/).count(), 1)
  await p.evaluate(() => {
    window.holdStatus = false
    window.advance({ operationId: 'after-error' })
  })
  await p.waitForFunction(() => window.credentials.length === 2)
  await p.evaluate(() => window.credentials[1]())
  await tick(p)
  // CHECK auto-poll-recover
  assert.equal(await p.getByText(/fixture-status|SSH 凭据状态暂不可用/).count(), 0)
  assert.equal(await p.locator('.connection-auth-form select').inputValue(), 'saved_password')
})
