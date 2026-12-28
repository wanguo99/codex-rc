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
