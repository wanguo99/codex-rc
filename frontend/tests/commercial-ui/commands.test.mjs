import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRenderer, nextTick, ref } from 'vue'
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

function workspace(t, port = {}) {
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
        reader.selected,
        archived,
        () => true,
        () => true,
        () => {},
        messages.updateMessage,
      )
      commands.control.value = control
      return () => null
    },
  })
  app.mount({})
  t.after(() => app.unmount())
  return { reader, commands, messages, writes }
}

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
