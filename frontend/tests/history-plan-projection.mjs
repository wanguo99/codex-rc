// Exercise H108 through ApiV2Adapter and keep the sibling paths unchanged.
import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { bindSessionDevice, bindMutationReadiness } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { normalizeHistoryPage } = await vite.ssrLoadModule('/src/adapters/v2/sessions.ts')
const { parseLiveTranscript } = await vite.ssrLoadModule('/src/adapters/events/frames.ts')
const scope = { target: 'fixture', threadId: 'session', epoch: 'first' }
const address = { targetId: scope.target, threadId: scope.threadId, epoch: scope.epoch }
const item = Object.freeze({
  id: 'stable',
  type: 'plan',
  text: '## One step',
  status: 'completed',
  startedAtMs: 1000,
  completedAtMs: 2400,
  truncatedText: true,
  contentVersion: 'first-version',
})
const turn = Object.freeze({
  id: 'turn',
  status: 'completed',
  hasActivity: true,
  items: Object.freeze([item]),
})
const page = Object.freeze({
  ...address,
  turns: Object.freeze([turn]),
  nextCursor: 'safe-cursor',
  prefetchOlder: true,
})

test('only H108 maps plan text to an assistant reply without losing metadata, page identity or scope', async (t) => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout })
  bindSessionDevice('fixture-page', true)
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
    if (previous) Object.defineProperty(globalThis, 'window', previous)
    else delete globalThis.window
  })
  const calls = []
  let stale = false
  const base = '/api/v2/targets/fixture/threads/session'
  t.mock.method(globalThis, 'fetch', async (path, opts) => {
    assert.equal(opts.method, 'GET')
    calls.push(path)
    if (path === base + '/transcript?archived=false')
      return Response.json(stale ? { ...page, epoch: 'changed' } : page)
    if (path === base + '/children/child/transcript?epoch=first')
      return Response.json({ ...page, threadId: 'child' })
    if (path === base + '/turns/turn/activity?limit=30&archived=false')
      return Response.json({ items: [item], nextCursor: null })
    if (path === '/api/v2/targets/fixture/pending')
      return Response.json({ ...address, items: [], complete: true, revision: 0 })
    assert.fail('Unexpected read')
  })
  const adapter = new ApiV2Adapter()
  const { signal } = new AbortController()
  const read = () => adapter.readTranscript(scope, { archived: false }, signal)
  const normalized = await read()
  assert.deepEqual(normalized, {
    nextCursor: page.nextCursor,
    prefetchOlder: true,
    turns: [{ ...turn, items: [{ ...item, type: 'agentMessage' }] }],
  })
  assert.deepEqual((await adapter.readChildTranscript(scope, 'child', null, signal)).turns, [turn])
  assert.deepEqual((await adapter.readActivity(scope, turn.id, { archived: false }, signal)).items, [item])
  stale = true
  await assert.rejects(read(), /会话连接已变化/)
  assert.equal(calls.length, 5)
})

test('ordinary rows and nontextual plans stay on their original paths', () => {
  const passive = [
    { ...item, id: 'a', type: 'agentMessage' },
    { ...item, id: 'u', type: 'userMessage' },
    { ...item, id: 'tool', type: 'commandExecution' },
    ...['', null, undefined, '   ', 42].map((text, n) => ({ ...item, id: 'm' + n, text })),
  ]
  const original = Object.freeze({ ...page, turns: [{ ...turn, items: passive }] })
  assert.deepEqual(normalizeHistoryPage(original, true).turns[0].items, passive)
  const message = normalizeHistoryPage(page, true).turns[0].items[0]
  assert.equal(message.id, item.id)
  assert.equal(item.type, 'plan')
  assert.deepEqual(normalizeHistoryPage(page).turns, [turn])
})

test('live activity plans keep their original type and data', () => {
  const activity = { turnId: turn.id, items: [item] }
  const frame = {
    type: 'transcript.live',
    schemaVersion: 2,
    subscription: 3,
    reset: true,
    ...address,
    turns: [{ ...turn, items: [] }],
    activity,
  }
  assert.deepEqual(parseLiveTranscript(frame, 3, scope)?.activity, activity)
})

test('same-turn collisions remain intact while IDs shared across turns are independent', () => {
  const collision = [item, { ...item, type: 'agentMessage', text: 'different' }]
  const other = { ...item, id: 'distinct' }
  const noId = { ...item, id: '' }
  const wire = {
    ...page,
    turns: [
      { ...turn, items: [...collision, other, noId] },
      { ...turn, id: 'other' },
    ],
  }
  const [first, second] = normalizeHistoryPage(wire, true).turns
  assert.deepEqual(first.items, [...collision, { ...other, type: 'agentMessage' }, noId])
  assert.deepEqual(second.items, [{ ...item, type: 'agentMessage' }])
})

test('shadow fields never supply a plan body or override the declared text and metadata', () => {
  const extra = Object.freeze({
    preview: 'shadow',
    output: 'other',
    plan: Object.freeze({ text: 'nested' }),
    unknownField: 7,
  })
  const absent = Object.freeze({ id: 'unprojected', type: 'plan', ...extra })
  const declared = Object.freeze({ ...item, ...extra })
  const snapshot = Object.freeze({ ...turn, items: Object.freeze([absent, declared]) })
  const original = Object.freeze({ ...page, turns: Object.freeze([snapshot]) })
  const before = structuredClone(original)
  const shown = normalizeHistoryPage(original, true)
  assert.deepEqual(shown.turns[0].items, [absent, { ...declared, type: 'agentMessage' }])
  assert.deepEqual(original, before)
  assert.deepEqual(normalizeHistoryPage(shown, true), shown)
})

test('two plans sharing an ID are neither promoted nor merged, and a replay does not add a second reply', () => {
  const plans = [item, { ...item, text: 'Other revision' }]
  const source = { ...page, turns: [{ ...turn, items: plans }] }
  const result = normalizeHistoryPage(source, true)
  assert.deepEqual(result.turns[0].items, plans)
  const normalized = normalizeHistoryPage(page, true)
  assert.equal(normalized.turns[0].items.length, 1)
  assert.deepEqual(normalizeHistoryPage(normalized, true), normalized)
  for (const malformed of [
    { ...item, type: 7 },
    { ...item, id: null },
  ]) {
    assert.throws(
      () => normalizeHistoryPage({ ...page, turns: [{ ...turn, items: [malformed] }] }, true),
      /格式不兼容/,
    )
  }
})
