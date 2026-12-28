import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRenderer, nextTick, ref } from 'vue'
import { createServer } from 'vite'

// Real command journal and local delivery projections. No API or browser.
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
const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
const here = { target: 'east', epoch: 'one', threadId: 'shared' }
const identity = { principalId: 'fixture', workspaceId: 'test', deviceId: 'fixture', generation: 1 }
const control = {
  permitted: true,
  targetRevision: 1,
  thread: { id: here.threadId, attached: true, canSend: true, status: 'idle', activeTurnId: null },
  operations: [],
}
const input = { kind: 'message', text: '同一原文', expectedTurnId: null }
const first = 'a'.repeat(32)
const receipt = (state, extra = {}) => ({ id: first, action: 'message', state, ...extra })

async function setup(t, inject = true) {
  const selected = ref(here),
    archived = ref(false),
    inputVerified = ref(true)
  const transcript = ref({ turns: [], nextCursor: null })
  const reader = { selected, transcript, inputVerified, chat: ref(null), historyRead: ref(true) }
  const io = { writes: 0, reads: 0, controls: 0, reply: receipt('rejected'), valid: true, allowed: true }
  let messages, commands
  const requests = []
  t.after(() =>
    assert.deepEqual(
      requests,
      Array.from({ length: io.reads }, () => [here, first]),
    ),
  )
  const port = {
    async readCommandControl() {
      io.controls++
      return control
    },
    async submitCommand(scope, command, submit) {
      const n = io.writes++
      const id = n ? n.toString(16).padStart(32, '0') : first
      submit(id)
      return n ? receipt('confirmed', { id }) : receipt('unknown', { reviewed: true })
    },
    async readCommand(scope, id) {
      io.reads++
      requests.push([{ ...scope }, id])
      return io.reply
    },
  }
  const app = renderer.createApp({
    setup() {
      messages = useOutgoingMessages(reader, archived)
      commands = useCommands(
        port,
        identity,
        selected,
        archived,
        () => true,
        () => io.valid,
        () => {},
        messages.updateMessage,
        () => io.allowed,
        undefined,
        undefined,
        inject ? messages.unknownMessage : undefined,
      )
      commands.control.value = control
      return () => null
    },
  })
  app.mount({})
  t.after(() => app.unmount())
  const preview = () => messages.previewMessage(here, input.text, { message: input, textOnly: true })
  async function send() {
    assert.equal(commands.canSend.value, true)
    await commands.submit(input, preview())
    await nextTick()
  }
  await send()
  const old = messages.visibleOutgoing.value[0]
  assert.equal(old.state, 'unknown')
  assert.equal(old.reviewed, true)
  assert.equal(commands.pendingOperations.value.length, 0)
  async function later(n) {
    for (let i = 0; i < n; i++) {
      await send()
      const id = messages.visibleOutgoing.value.at(-1).operationId
      const row = { id: 'user' + io.writes, type: 'userMessage', text: input.text, clientId: id }
      transcript.value = { turns: [{ id: 'turn' + io.writes, items: [row] }], nextCursor: 'older' }
      await nextTick()
      assert.equal(messages.visibleOutgoing.value.length, 1)
      assert.equal(messages.visibleOutgoing.value[0], old)
    }
  }
  const history = () => commands.operationHistory(here.target, here.threadId)
  const check = () => commands.checkMessage(here, first)
  return { commands, messages, reader, archived, preview, old, io, later, history, check }
}

for (const state of ['rejected', 'confirmed'])
  test(
    'W17-133,138–143: a reviewed message remains queryable after 100 later receipts · ' + state,
    async (t) => {
      const { io, later, history, old, check } = await setup(t)
      await later(99)
      assert.equal(history().length, 100)
      assert.ok(history().some((row) => row.id === first))
      io.reply = receipt('unknown', { reviewed: true })
      await check()
      assert.equal(io.reads, 1)
      await later(1)
      assert.equal(history().length, 100)
      assert.ok(!history().some((row) => row.id === first))
      assert.equal(old.message.text, input.text)
      for (const reply of [
        receipt('unknown', { reviewed: false }),
        receipt('confirmed', { id: 'b'.repeat(32) }),
        receipt('rejected', { action: 'interrupt' }),
      ]) {
        io.reply = reply
        await check()
        assert.equal(old.state, 'unknown')
        assert.equal(old.reviewed, true)
      }
      assert.equal(io.reads, 4)
      const before = io.controls
      io.reply = receipt(state)
      await check()
      assert.equal(io.reads, 5)
      assert.equal(io.controls, before + 1)
      assert.equal(old.state, state)
      assert.equal(old.message?.text, state === 'rejected' ? input.text : undefined)
      assert.equal(history().length, 100)
      assert.ok(!history().some((row) => row.id === first))
      assert.equal(io.writes, 101)
    },
  )

test('W17-086,125,140: only the original visible unknown message owns a read', async (t) => {
  const { messages, commands, old, reader, archived, io, check, preview } = await setup(t)
  const owner = messages.unknownMessage
  assert.equal(owner(here, first), old)
  for (const change of [{ target: 'west' }, { threadId: 'other' }, { epoch: 'two' }]) {
    const other = { ...here, ...change }
    assert.ok(!owner(other, first))
    await commands.checkMessage(other, first)
  }
  assert.ok(!owner(here, 'f'.repeat(32)))
  for (const [flag, hidden] of [
    [archived, true],
    [reader.inputVerified, false],
  ]) {
    flag.value = hidden
    assert.ok(!owner(here, first))
    await check()
    flag.value = !hidden
  }
  const id = 'b'.repeat(32)
  preview().submitted(id)
  messages.updateMessage(receipt('unknown', { id }), here)
  await commands.checkMessage(here, id)
  messages
    .previewAnswer(
      here,
      { method: 'agentMessage/asyncQuestion', key: 'q', questions: [{ id: 'q', question: '问题' }] },
      { answers: { q: ['答案'] } },
    )
    .submitted('c'.repeat(32))
  messages.updateMessage(receipt('unknown', { id: 'c'.repeat(32), reviewed: true }), here)
  assert.ok(!owner(here, 'c'.repeat(32)))
  await commands.checkMessage(here, 'c'.repeat(32))
  messages.retainOutgoing()
  await check()
  assert.equal(io.reads, 0)
  assert.equal(io.writes, 1)
})

for (const reason of ['identity', 'access', 'selection', 'reopen', 'hidden', 'replaced'])
  test('W17-138–142: discard a late result after losing the original preview · ' + reason, async (t) => {
    const { io, check, old, messages, reader, preview } = await setup(t)
    const gate = Promise.withResolvers()
    io.reply = gate.promise
    const pending = check()
    assert.equal(io.reads, 1)
    if (reason === 'identity') io.valid = false
    if (reason === 'access') io.allowed = false
    if (reason === 'selection') reader.selected.value = { ...here, target: 'west' }
    if (reason === 'reopen') reader.selected.value = { ...here }
    if (reason === 'hidden') reader.inputVerified.value = false
    if (reason === 'replaced') {
      messages.retainOutgoing()
      preview().submitted(first)
      messages.updateMessage(receipt('unknown', { reviewed: true }), here)
      assert.notEqual(messages.unknownMessage(here, first), old)
    }
    gate.resolve(receipt('rejected'))
    await pending
    assert.equal(old.state, 'unknown')
    assert.equal(messages.outgoing.value[0].state, 'unknown')
    assert.equal(io.writes, 1)
  })

test('Callers without the visibility callback still require a known journal entry', async (t) => {
  const { io, later, check, old } = await setup(t, false)
  io.reply = receipt('unknown', { reviewed: true })
  await check()
  assert.equal(io.reads, 1)
  await later(100)
  io.reply = receipt('rejected')
  await check()
  assert.equal(io.reads, 1)
  assert.equal(old.state, 'unknown')
  assert.equal(io.writes, 101)
})

test('W17-140,142: journal eviction during the read preserves the original owner', async (t) => {
  const { io, later, history, check, old } = await setup(t)
  await later(99)
  const gate = Promise.withResolvers()
  io.reply = gate.promise
  const pending = check()
  await later(1)
  assert.ok(!history().some((row) => row.id === first))
  gate.resolve(receipt('rejected'))
  await pending
  assert.equal(old.state, 'rejected')
  assert.deepEqual([io.writes, io.reads], [101, 1])
})

test('W17-141: a live error stays visible but an old error cannot cross a reopened selection', async (t) => {
  const { io, reader, commands, check, old } = await setup(t)
  for (const stale of [false, true]) {
    commands.error.value = ''
    const gate = Promise.withResolvers()
    io.reply = gate.promise
    const pending = check()
    if (stale) reader.selected.value = { ...here }
    gate.reject(new Error('复查未完成'))
    await pending
    assert.equal(commands.error.value, stale ? '' : '复查未完成')
    assert.equal(old.state, 'unknown')
  }
  assert.deepEqual([io.writes, io.reads], [1, 2])
})

test('W17-138,142: an older response cannot reverse a terminal receipt', async (t) => {
  const { io, check, old } = await setup(t)
  const gate = Promise.withResolvers()
  io.reply = gate.promise
  const pending = check()
  io.reply = receipt('rejected')
  await check()
  assert.equal(old.state, 'rejected')
  gate.resolve(receipt('confirmed'))
  await pending
  assert.equal(old.state, 'rejected')
  assert.deepEqual([io.writes, io.reads], [1, 2])
})
