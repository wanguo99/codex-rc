// Queue rendering uses the public operation module from FE6.5.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { effectScope, nextTick, ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useOutgoingMessages } = await vite.ssrLoadModule('/src/features/operations/index.ts')
const east = { target: 'east', threadId: 'shared', epoch: 'one' }
const west = { ...east, target: 'west' }
const question = (text = '问题', extra = {}) => ({
  key: 'key',
  method: 'agentMessage/asyncQuestion',
  questions: [{ id: 'q', question: text, ...extra }],
})
const reply = { answers: { q: ['保留原文'] } }
function setup(t) {
  const scope = effectScope()
  const reader = {
    selected: ref(east),
    transcript: ref({ turns: [], nextCursor: null }),
    chat: ref(null),
    inputVerified: ref(true),
    historyRead: ref(true),
  }
  const messages = scope.run(() => useOutgoingMessages(reader, ref(false)))
  t.after(() => scope.stop())
  return { ...messages, reader }
}

test('W17-101/106/108 rejected previews keep their order without retaining each subsequent echo', async (t) => {
  const h = setup(t)
  const preview = () => h.previewMessage(east, '相同内容', { textOnly: true })
  const id = (i) => i.toString(16).padStart(32, '0')
  const echo = (i) => ({
    id: 'native-' + i,
    type: 'userMessage',
    clientId: id(i),
    text: '相同内容',
  })
  for (let i = 1; i <= 16; i++) {
    const item = preview()
    item.submitted(id(i))
    h.updateMessage({ id: id(i), state: 'rejected' }, east)
  }
  const failed = [...h.visibleOutgoing.value]
  const discardQueued = h.previewQueued(east, question(), reply)
  for (let i = 17; i <= 144; i++) {
    const item = preview()
    item.submitted(id(i))
    h.updateMessage({ id: id(i), state: 'confirmed' }, east)
    h.reader.transcript.value = { turns: [{ id: 'turn', items: [echo(i)] }] }
    await nextTick()
  }
  assert.equal(h.visibleOutgoing.value.length, 17)
  assert.ok(h.visibleOutgoing.value.every((item) => item.before === JSON.stringify(['turn', 'native-17'])))
  assert.ok(h.visibleOutgoing.value.every((item) => item.baseline.size === 0))
  discardQueued()

  // Retry takes a fresh snapshot. Only its new echo can retire this attempt.
  const retry = h.attempt(failed[0])
  retry.submitted(id(145))
  assert.deepEqual([...failed[0].baseline], [JSON.stringify(['turn', 'native-144'])])
  h.updateMessage({ id: id(145), state: 'confirmed' }, east)
  assert.deepEqual(h.visibleOutgoing.value, failed)
  h.reader.transcript.value = { turns: [{ id: 'turn', items: [echo(144), echo(145)] }] }
  await nextTick()
  assert.deepEqual(h.visibleOutgoing.value, failed.slice(1))
  assert.ok(h.visibleOutgoing.value.every((item) => item.state === 'rejected' && item.baseline.size === 0))
})

test('W17-101/106 exact-only pending messages retain no unrelated historical IDs', async (t) => {
  const h = setup(t)
  const thread = (items) => ({ turns: [{ id: 'turn', items }] })
  const echo = (id) => ({ type: 'userMessage', id, clientId: id, text: '同文' })
  const attached = 'a'.repeat(32)
  const noAnchor = 'b'.repeat(32)
  h.reader.transcript.value = thread([echo('initial')])
  h.previewMessage(east, '同文', { textOnly: false }).submitted(attached)
  h.reader.transcript.value = { turns: [], nextCursor: 'earlier' }
  h.previewMessage(east, '同文', { textOnly: true }).submitted(noAnchor)
  for (const id of [attached, noAnchor]) h.updateMessage({ id, state: 'confirmed' }, east)
  for (let i = 1; i <= 24; i++) {
    const id = i.toString(16).padStart(32, '0')
    h.previewMessage(east, '同文', { textOnly: true }).submitted(id)
    h.updateMessage({ id, state: 'confirmed' }, east)
    h.reader.transcript.value = thread([echo(id)])
    await nextTick()
  }
  assert.deepEqual(
    h.visibleOutgoing.value.map((item) => [item.operationId, item.baseline.size]),
    [
      [attached, 0],
      [noAnchor, 0],
    ],
  )
  h.reader.transcript.value = thread([echo(attached), echo(noAnchor)])
  await nextTick()
  assert.deepEqual(h.visibleOutgoing.value, [])
})

test('W18-526–529 preserve complete UTF-8 code points through byte 512 and flatten CR and LF separately', (t) => {
  const h = setup(t)
  const prefix = '甲'.repeat(169) + '\r\n'
  const q = question(prefix + '乙丙后续')
  const queued = h.previewQueued(east, q, reply)
  const item = h.visibleOutgoing.value[0]
  assert.equal(item.text, '> ' + '甲'.repeat(169) + '  乙\n\n保留原文')
  assert.equal(new TextEncoder().encode(item.text.split('\n')[0].slice(2)).length, 512)
  assert.equal(item.state, 'queued')
  assert.equal(item.requestKey, q.key)
  assert.equal(item.operationId, undefined)
  queued()
  assert.equal(h.outgoing.value.length, 0)
  h.previewAnswer(east, question('甲'.repeat(170) + '乙'), reply)
  assert.equal(h.visibleOutgoing.value[0].text, '> ' + '甲'.repeat(170) + '\n\n保留原文')
})
for (const [n, request, value] of [
  [530, question('仅本人', { isSecret: true }), reply],
  [531, { ...question(), method: 'item/tool/requestUserInput' }, reply],
  [531, { key: 'approval', method: 'item/commandExecution/requestApproval' }, { choice: 'decline' }],
  [
    532,
    {
      ...question(),
      questions: [
        { id: 'q', question: '甲' },
        { id: 'other', question: '乙' },
      ],
    },
    reply,
  ],
  [533, question(), { answers: { q: ['甲', '乙'] } }],
  [534, question(), { answers: { q: [''] } }],
]) {
  test(
    'W18-' + n + ' non-previewable answers produce neither a queued nor a direct bubble · ' + request.method,
    (t) => {
      const h = setup(t)
      assert.equal(h.previewQueued(east, request, value), undefined)
      assert.equal(h.previewAnswer(east, request, value), undefined)
      assert.deepEqual(h.visibleBubbles.value, [])
      assert.deepEqual(h.outgoing.value, [])
    },
  )
}
test('W18-536–539 a real answer replaces only its own failed preview; an exact echo retires that preview', async (t) => {
  const h = setup(t)
  const q = question()
  h.previewAnswer(west, q, reply).refused()
  h.previewAnswer(east, { ...q, key: 'different' }, reply).refused()
  h.previewAnswer(east, q, reply).refused()
  assert.deepEqual(
    h.outgoing.value.map((r) => r.state),
    ['rejected', 'rejected', 'rejected'],
  )
  const current = h.previewAnswer(east, q, reply)
  assert.equal(h.outgoing.value.length, 3)
  assert.deepEqual(
    h.outgoing.value.map((r) => [r.scope.target, r.requestKey, r.state]),
    [
      ['west', 'key', 'rejected'],
      ['east', 'different', 'rejected'],
      ['east', 'key', 'submitting'],
    ],
  )
  assert.equal(h.visibleOutgoing.value.length, 2)
  const id = 'a'.repeat(32)
  current.submitted(id)
  h.updateMessage({ id, state: 'confirmed' }, west)
  assert.equal(h.visibleOutgoing.value.at(-1).state, 'submitting')
  h.updateMessage({ id, state: 'confirmed' }, east)
  assert.equal(h.visibleOutgoing.value.at(-1).state, 'confirmed')
  h.reader.transcript.value = {
    turns: [
      {
        id: 'turn',
        items: [{ type: 'userMessage', id: 'native', text: '> 问题\n\n保留原文', clientId: id }],
      },
    ],
  }
  await nextTick()
  assert.deepEqual(
    h.visibleOutgoing.value.map((r) => r.requestKey),
    ['different'],
  )
  assert.equal(h.reader.transcript.value.turns[0].items.length, 1)
})
