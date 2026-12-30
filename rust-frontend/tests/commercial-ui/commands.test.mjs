import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { computed, createRenderer, nextTick, ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useCommands } = await vite.ssrLoadModule('/src/application/commands/index.ts')
const { useOutgoingMessages } = await vite.ssrLoadModule('/src/features/operations/outgoingMessages.ts')

// Mount the real Vue effects and disposal hooks without a browser or service.
const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
const subject = { target: 'east', epoch: 'current', threadId: 'shared' }
const identity = { principalId: 'fixture', workspaceId: 'test', deviceId: 'device', generation: 1 }
const control = {
  permitted: true,
  targetRevision: 1,
  thread: { id: 'shared', attached: true, canSend: true, status: 'idle', activeTurnId: null },
  operations: [],
}

function workspace(t, port = {}, held) {
  const reader = {
    selected: ref(subject),
    transcript: ref({ turns: [] }),
    inputVerified: ref(true),
    historyRead: ref(true),
    chat: ref(null),
  }
  const archived = ref(false)
  const writes = []
  let messages, commands
  const app = renderer.createApp({
    setup() {
      messages = useOutgoingMessages(reader, archived)
      commands = useCommands(
        {
          readCommandControl: async () => control,
          async submitCommand(scope, message, submit) {
            writes.push({ scope, message })
            const id = crypto.randomUUID()
            submit(id)
            return { id, action: message.kind, state: 'confirmed' }
          },
          ...port,
        },
        identity,
        held ? computed(() => (held.value ? null : reader.selected.value)) : reader.selected,
        archived,
        () => true,
        () => true,
        () => {},
        messages.updateMessage,
        undefined,
        { held },
      )
      commands.control.value = control
      return () => null
    },
  })
  app.mount({})
  let mounted = true
  function dispose() {
    if (mounted) app.unmount()
    mounted = false
  }
  t.after(dispose)
  return { reader, commands, messages, writes, dispose }
}

for (const previous of ['', '操作结果待核对。']) {
  test(
    'W21-007 a fresh control retires only its own read error · ' + (previous || 'no prior error'),
    async (t) => {
      const open = {
        ...control,
        operations: [{ id: crypto.randomUUID(), action: 'message', state: 'unknown' }],
      }
      let attempt = 0
      const { commands, writes, reader } = workspace(t, {
        async readCommandControl() {
          if (!attempt++) throw new Error('临时读取失败')
          return open
        },
      })
      commands.error.value = previous
      await commands.refresh(true)
      assert.equal(commands.error.value, '临时读取失败')
      assert.equal(commands.control.value, null)
      await commands.refresh(true)
      assert.equal(commands.error.value, previous)
      assert.equal(commands.blocked.value, true)
      assert.equal(commands.canSend.value, false)
      assert.equal(commands.records.value[0].id, open.operations[0].id)
      reader.selected.value = null
      await nextTick()
      assert.equal(commands.error.value, '')
      assert.deepEqual(writes, [])
    },
  )
}

test('W21-007 reading the control again does not retract a specific preflight refusal', async (t) => {
  let attempt = 0
  const { commands, writes } = workspace(t, {
    async readCommandControl() {
      attempt++
      if (attempt === 1) return { ...control, targetRevision: 2 }
      if (attempt === 2) throw new Error('临时读取失败')
      return control
    },
  })
  await commands.submit({ kind: 'message', expectedTurnId: null, text: '旧输入' })
  await nextTick()
  assert.equal(commands.error.value, '临时读取失败')
  await commands.refresh(true)
  assert.equal(commands.error.value, '连接或会话状态已变化，请重新操作。')
  assert.deepEqual(writes, [])
})

test('W21-007 neither the hidden operation error nor the read error follows an identical thread ID', async (t) => {
  const { reader, commands, writes } = workspace(t, {
    async readCommandControl(scope) {
      if (scope.target === 'east') throw new Error('原目标临时不可读')
      return { ...control, operations: [{ id: crypto.randomUUID(), action: 'message', state: 'unknown' }] }
    },
  })
  commands.error.value = '原操作待核对'
  await commands.refresh(true)
  assert.equal(commands.error.value, '原目标临时不可读')
  reader.selected.value = { ...subject, target: 'west' }
  await nextTick()
  await commands.refresh(true)
  assert.equal(commands.error.value, '')
  assert.equal(commands.blocked.value, true)
  assert.equal(commands.canSend.value, false)
  assert.deepEqual(writes, [])
})

test('a disconnected control fails closed without submitting or reading until an explicit refresh', async (t) => {
  let reads = 0
  const { commands, writes } = workspace(t, {
    async readCommandControl() {
      reads++
      return control
    },
  })
  assert.equal(commands.canSend.value, true)
  commands.invalidateControl()
  await nextTick()
  assert.equal(commands.control.value, null)
  assert.equal(commands.canSend.value, false)
  assert.deepEqual([reads, writes], [0, []])
  await commands.refresh(true)
  assert.equal(commands.canSend.value, true)
  assert.deepEqual([reads, writes], [1, []])
})

for (const reason of ['reopened', 'discarded'])
  test('W17-052,120–126: an old send cannot outlive its input scope at preflight · ' + reason, async (t) => {
    const held = Promise.withResolvers()
    const { reader, commands, messages, writes } = workspace(t, {
      readCommandControl: () => held.promise,
    })
    const message = { kind: 'message', expectedTurnId: null, text: '旧输入' }
    const preview = messages.previewMessage(subject, message.text, { message, textOnly: true })
    const pending = commands.submit(message, preview)
    assert.equal(commands.sendingMessage.value, true)
    if (reason === 'reopened') {
      reader.selected.value = null
      reader.selected.value = { ...subject }
    } else messages.retainOutgoing()
    await nextTick()
    held.resolve(control)
    await pending
    assert.deepEqual(writes, [])
    assert.deepEqual(commands.pendingOperations.value, [])
  })

for (const reason of ['unverified', 'discarded'])
  test('W17-086,110,120,126: bound local images follow input visibility · ' + reason, async (t) => {
    const { reader, messages } = workspace(t)
    const id = crypto.randomUUID()
    const message = { kind: 'message', text: '', images: ['fixture'], expectedTurnId: null }
    messages.previewMessage(subject, '[image]', { message, textOnly: false }).submitted(id)
    const item = { type: 'userMessage', id: 'input', text: '[image]', clientId: id, imageLines: [0] }
    reader.transcript.value = { turns: [{ id: 'turn', items: [item] }] }
    await nextTick()
    assert.equal(messages.visibleOutgoing.value.length, 0)
    assert.deepEqual(messages.visibleBubbles.value[0].images, message.images)
    if (reason === 'unverified') reader.inputVerified.value = false
    else messages.retainOutgoing()
    assert.deepEqual(messages.visibleBubbles.value, [])
    reader.inputVerified.value = true
    assert.equal(messages.visibleBubbles.value.length, reason === 'unverified' ? 1 : 0)
  })

test('W17-053–055,060–061,063–067,165: follow only a verified active predecessor, preserve the original intent', async () => {
  const { prepareMessage, MessageInputChanged } = await vite.ssrLoadModule('/src/domain/commandPreflight.ts')
  const first = {
    kind: 'message',
    expectedTurnId: null,
    text: '开始',
    inputVersion: 'a',
    followCurrent: true,
  }
  const active = { ...first, expectedTurnId: 'turn' }
  const fresh = {
    ...control,
    serialMessages: true,
    inputVersion: 'b',
    thread: { ...control.thread, status: 'active', activeTurnId: 'turn' },
  }
  const updated = { ...active, inputVersion: 'b' }
  for (const intent of [first, active]) {
    assert.deepEqual(prepareMessage(intent, fresh, null), updated)
    assert.equal(intent.inputVersion, 'a')
    for (const stale of [
      { ...fresh, serialMessages: false },
      { ...fresh, inputVersion: undefined },
      { ...fresh, thread: control.thread },
    ])
      assert.throws(() => prepareMessage(intent, stale, null), MessageInputChanged)
  }
  assert.throws(
    () => prepareMessage({ ...active, expectedTurnId: 'other' }, fresh, null),
    MessageInputChanged,
  )
  assert.throws(
    () => prepareMessage({ ...first, followCurrent: undefined }, fresh, null),
    MessageInputChanged,
  )
  assert.throws(() => prepareMessage(first, fresh, 'plan'), MessageInputChanged)
  assert.throws(() => prepareMessage(first, fresh, null, 'proposal'), MessageInputChanged)
})

const running = {
  ...control,
  thread: { ...control.thread, status: 'active', activeTurnId: 'turn' },
}
const interrupt = { kind: 'interrupt', expectedTurnId: 'turn' }

for (const sameTick of [true, false])
  test(
    'W08-032/W17-206 · abort even if a same-ID replacement reopens in this tick · ' + sameTick,
    async (t) => {
      const held = ref(false)
      const gate = Promise.withResolvers()
      let first
      const { reader, commands, writes } = workspace(
        t,
        {
          readCommandControl(_scope, signal) {
            if (first) return Promise.resolve(control)
            first = signal
            return gate.promise
          },
        },
        held,
      )
      commands.control.value = running
      const pending = commands.submit(interrupt)
      assert.equal(first.aborted, false)
      held.value = true
      assert.equal(first.aborted, true)
      assert.equal(commands.canInterrupt.value, false)
      assert.equal(commands.control.value, null)
      if (!sameTick) await nextTick()
      reader.selected.value = { ...subject }
      held.value = false
      gate.resolve(running)
      await pending
      await nextTick()
      assert.deepEqual(writes, [])
      assert.deepEqual(commands.pendingOperations.value, [])
      assert.equal(commands.control.value.thread.status, 'idle')
    },
  )

for (const late of ['success', 'failure'])
  test('W08-032/W16-154 · an ordinary late GET cannot reactivate a held editor · ' + late, async (t) => {
    const held = ref(false)
    const gate = Promise.withResolvers()
    let reads = 0
    const { reader, commands, writes } = workspace(
      t,
      {
        readCommandControl() {
          return ++reads === 1 ? gate.promise : Promise.resolve(control)
        },
      },
      held,
    )
    const old = commands.refresh()
    held.value = true
    await nextTick()
    await commands.refresh(true)
    assert.equal(reads, 1)
    if (late === 'success') gate.resolve(running)
    else gate.reject(new Error('old target'))
    await old
    assert.equal(commands.control.value, null)
    assert.equal(commands.error.value, '')
    assert.equal(commands.canSend.value, false)
    reader.selected.value = { ...subject }
    held.value = false
    await nextTick()
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(reads, 2)
    assert.equal(commands.control.value.thread.status, 'idle')
    assert.equal(commands.canSend.value, true)
    assert.deepEqual(writes, [])
  })

for (const reason of ['switched', 'unmounted', 'aborted'])
  test('W17-202,209–210: retire an unfinished interrupt preflight · ' + reason, async (t) => {
    const held = Promise.withResolvers()
    let preflight
    const { reader, commands, writes, dispose } = workspace(t, {
      readCommandControl(_scope, signal) {
        preflight ??= signal
        return held.promise
      },
    })
    commands.control.value = running
    const panel = new AbortController()
    const pending = commands.submit(interrupt, undefined, panel.signal)
    assert.equal(preflight.aborted, false)
    if (reason === 'switched') reader.selected.value = { ...subject, target: 'west' }
    else if (reason === 'unmounted') dispose()
    else panel.abort()
    await nextTick()
    const retired = preflight.aborted
    // Deliberately ignore cancellation as a late transport might.
    held.resolve(running)
    await pending
    assert.deepEqual(writes, [])
    assert.equal(retired, true)
    assert.deepEqual(commands.pendingOperations.value, [])
  })

for (const reason of ['offline', 'late after unmount'])
  test('W17-210–212: one interrupt, then only the original receipt after remount · ' + reason, async (t) => {
    const storage = new Map()
    const sessionStorage = {
      getItem: (key) => storage.get(key),
      setItem: (key, value) => storage.set(key, value),
    }
    const document = Object.assign(new EventTarget(), { visibilityState: 'visible' })
    for (const [name, value] of Object.entries({ sessionStorage, window: { setTimeout }, document })) {
      const prior = Object.getOwnPropertyDescriptor(globalThis, name)
      Object.defineProperty(globalThis, name, { value, configurable: true })
      t.after(() => {
        if (prior) Object.defineProperty(globalThis, name, prior)
        else delete globalThis[name]
      })
    }
    const id = crypto.randomUUID()
    const receipt = { id, action: 'interrupt', state: 'confirmed' }
    const transport = Promise.withResolvers()
    const calls = []
    const port = {
      readCommandControl: async () => running,
      submitCommand(scope, command, submit) {
        calls.push(['write', scope, command])
        submit(id)
        return transport.promise
      },
      async readCommand(scope, key) {
        calls.push(['read', scope, key])
        return receipt
      },
    }
    const first = workspace(t, port)
    first.commands.control.value = running
    const pending = first.commands.submit(interrupt)
    await first.commands.submit(interrupt)
    assert.equal(first.commands.canInterrupt.value, false)
    assert.equal(calls.length, 1)
    if (reason === 'offline') {
      transport.reject(new TypeError('offline'))
      await pending
      assert.equal(first.commands.pendingOperations.value[0].id, id)
      first.dispose()
    } else {
      first.dispose()
      transport.resolve(receipt)
      await pending
    }
    assert.deepEqual(
      [...storage.values()].map((value) => JSON.parse(value)),
      [[{ ...subject, id, action: 'interrupt' }]],
    )
    const second = workspace(t, port)
    assert.equal(second.commands.canInterrupt.value, false)
    await second.commands.refresh(true)
    assert.deepEqual(calls, [
      ['write', subject, interrupt],
      ['read', subject, id],
    ])
    assert.deepEqual(second.commands.pendingOperations.value, [])
    assert.equal(second.commands.canInterrupt.value, true)
    second.dispose()
  })

test('W17-052,121,217: same-row rebind retains only the neutral scope warning, a new epoch drops it', async (t) => {
  const fresh = { ...control, targetRevision: 2 }
  const { reader, commands, writes } = workspace(t, { readCommandControl: async () => fresh })
  await commands.submit({ kind: 'message', expectedTurnId: null, text: '旧输入' })
  const changed = '连接或会话状态已变化，请重新操作。'
  assert.equal(commands.error.value, changed)
  reader.selected.value = null
  reader.selected.value = { ...subject }
  await nextTick()
  assert.equal(commands.error.value, changed)
  commands.error.value = '旧设备错误'
  reader.selected.value = { ...subject }
  await nextTick()
  assert.equal(commands.error.value, '')
  commands.error.value = changed
  reader.selected.value = { ...subject, epoch: 'replacement' }
  await nextTick()
  assert.equal(commands.error.value, '')
  assert.deepEqual(writes, [])
})

for (const next of ['same', 'peer', 'epoch', 'abandoned']) {
  test('W17-052/121/217 neutral warning through a held locator · ' + next, async (t) => {
    const held = ref(false)
    const { reader, commands, writes } = workspace(
      t,
      { readCommandControl: async () => ({ ...control, targetRevision: 2 }) },
      held,
    )
    await commands.submit({ kind: 'message', text: '旧输入', expectedTurnId: null })
    const warning = '连接或会话状态已变化，请重新操作。'
    assert.equal(commands.error.value, warning)
    held.value = true
    await nextTick()
    assert.equal(commands.error.value, warning)
    assert.equal(commands.control.value, null)
    if (next === 'abandoned') {
      reader.selected.value = null
      held.value = false
      await nextTick()
      assert.equal(commands.error.value, '')
    }
    const scope = { ...subject }
    if (next === 'peer') scope.target = 'west'
    if (next === 'epoch') scope.epoch = 'replacement'
    reader.selected.value = scope
    held.value = false
    await nextTick()
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(commands.error.value, next === 'same' ? warning : '')
    assert.deepEqual(writes, [])
  })
}

for (const [direction, delayed, catalogTurn, expected] of [
  ['start', null, 'second', 2],
  ['finish', 'first', null, 2],
  ['replace', 'first', 'second', 2],
  ['current', 'second', 'second', 1],
  ['already idle', null, null, 1],
]) {
  test('H086 a control read overtaken by the selected directory · ' + direction, async (t) => {
    const first = Promise.withResolvers()
    const at = (activeTurnId) => ({
      ...control,
      thread: { ...control.thread, status: activeTurnId ? 'active' : 'idle', activeTurnId },
    })
    let reads = 0
    const { commands, writes } = workspace(t, {
      readCommandControl: (scope) => {
        assert.deepEqual(scope, subject)
        return ++reads === 1 ? first.promise : Promise.resolve(at(catalogTurn))
      },
    })
    const inFlight = commands.refresh()
    await commands.refresh(false, 'transient')
    await commands.refresh(false, catalogTurn)
    await commands.refresh()
    assert.equal(reads, 1)
    first.resolve(at(delayed))
    const result = await inFlight
    assert.equal(reads, expected)
    assert.equal(result.thread.activeTurnId, catalogTurn)
    assert.equal(commands.control.value.thread.activeTurnId, catalogTurn)
    assert.equal(commands.checking.value, false)
    assert.deepEqual(writes, [])
  })
}

test('A stale catalog hint cannot override the next H086 or cause a poll loop', async (t) => {
  const first = Promise.withResolvers()
  let reads = 0
  const { commands, writes } = workspace(t, {
    async readCommandControl() {
      reads++
      return reads === 1 ? first.promise : control
    },
  })
  const before = commands.refresh()
  await commands.refresh(false, 'finished-before-recheck')
  first.resolve(control)
  assert.equal((await before).thread.activeTurnId, null)
  assert.equal(reads, 2)
  assert.equal(commands.control.value.thread.status, 'idle')
  assert.deepEqual(writes, [])
})

for (const turn of [null, 'same-turn']) {
  test('W16-179 a new working directory supersedes a late control on ' + (turn ?? 'idle'), async (t) => {
    const first = Promise.withResolvers()
    const second = Promise.withResolvers()
    const rechecking = Promise.withResolvers()
    const at = (cwd) => ({ ...control, thread: { ...control.thread, cwd, activeTurnId: turn } })
    let reads = 0
    const { commands, writes } = workspace(t, {
      readCommandControl() {
        if (++reads === 1) return first.promise
        rechecking.resolve()
        return second.promise
      },
    })
    const original = commands.control.value
    const pending = commands.refresh()
    await commands.refresh(false, turn, '/first')
    await commands.refresh(false, turn, '/next')
    first.resolve(at('/first'))
    await Promise.race([rechecking.promise, pending])
    assert.equal(reads, 2)
    assert.equal(commands.control.value, original)
    assert.equal(commands.checking.value, true)
    // The new control remains authoritative even if the directory changed
    // a second time. Do not copy a hint into it or start a polling loop.
    second.resolve(at('/last'))
    assert.equal((await pending).thread.cwd, '/last')
    assert.equal(commands.control.value.thread.cwd, '/last')
    assert.equal(commands.checking.value, false)
    assert.equal(reads, 2)
    assert.deepEqual(writes, [])
  })
}

test('H086 switching rows retires the old control hint before a late reply', async (t) => {
  const first = Promise.withResolvers()
  const reads = []
  const { reader, commands, writes } = workspace(t, {
    readCommandControl(scope) {
      reads.push(scope.target)
      if (scope.target === 'east') return first.promise
      return Promise.resolve({ ...control, targetRevision: 2 })
    },
  })
  const previous = commands.refresh()
  await commands.refresh(false, 'old-turn')
  reader.selected.value = { ...subject, target: 'west' }
  await nextTick()
  first.resolve(control)
  assert.equal(await previous, undefined)
  assert.deepEqual(reads, ['east', 'west'])
  assert.equal(commands.control.value.targetRevision, 2)
  assert.deepEqual(writes, [])
})
