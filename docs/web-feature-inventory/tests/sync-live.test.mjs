import { assert, component, test } from './harness.mjs'

test('顺序恢复矩阵区分连续文字、元数据、重复、换流和完整重置', async (t) => {
  const p = await component(t)
  const got = await p.evaluate(async () => {
    const { nextLivePosition: next } = await import('/src/liveTranscript.ts')
    const streamId = 'a'.repeat(32),
      prev = { streamId, seq: 4 }
    const probe = (prev, wire, reset = true, text = true) => {
      const v = next(prev, { streamId, ...wire }, { reset, turns: text ? [{}] : [] })
      return typeof v === 'string' ? v : v.resetReason || v.seq
    }
    const reset = { seq: 1, resetReason: 'initial' }
    const invalid = [
      ...[
        { streamId: 'A'.repeat(32) },
        { streamId: 'f'.repeat(31) },
        { seq: 0 },
        { seq: 1.1 },
        { seq: Number.MAX_SAFE_INTEGER + 1 },
        { seq: '1' },
        { baseSeq: 0 },
        { resetReason: 'window' },
        { seq: 2 },
      ].map((bad) => probe(undefined, { ...reset, ...bad })),
      probe(undefined, { seq: 1, baseSeq: 0 }, false),
      probe(prev, { seq: 5, resetReason: 'initial' }),
      probe(prev, { seq: 5, resetReason: 'window', baseSeq: 4 }),
      ...[
        { seq: 5 },
        { baseSeq: 2, seq: 5 },
        { baseSeq: 4, seq: 6 },
        { seq: 5, baseSeq: 4, resetReason: 'gap' },
        { seq: 5, baseSeq: 4, streamId: 'c'.repeat(32) },
      ].map((w) => probe(prev, w, false)),
      probe(prev, { seq: 5, baseSeq: 4 }, false, false),
    ]
    return {
      invalid,
      accepted: [
        probe(undefined, reset),
        probe(prev, { seq: 5, resetReason: 'window' }),
        probe(prev, { seq: 5, resetReason: 'reattach' }),
        probe(prev, { seq: 5, resetReason: 'gap' }),
        probe(prev, { seq: 6, resetReason: 'window' }),
        probe(prev, { seq: 4, baseSeq: 3 }, false),
        probe(prev, { seq: 3 }, false, false),
        probe(prev, { seq: 5, baseSeq: 4 }, false),
        probe(prev, { seq: 4, baseSeq: 4 }, false, false),
      ],
    }
  })
  // CHECK sync-sequence
  assert.deepEqual(got.invalid, Array(18).fill('resubscribe'))
  // CHECK sync-increment
  assert.deepEqual(got.accepted, ['initial', 'window', 'reattach', 'gap', 'gap', 'skip', 'skip', 5, 4])
})

test('选中会话文本、图像行标、失败说明和执行摘要的边界逐项检验', async (t) => {
  const p = await component(t)
  const out = await p.evaluate(async () => {
    const { parseLiveTranscript } = await import('/src/liveTranscript.ts')
    const scope = { target: 'a', epoch: 'e', threadId: 't' }
    const frame = {
      type: 'transcript.live',
      schemaVersion: 2,
      targetId: 'a',
      epoch: 'e',
      threadId: 't',
      subscription: 1,
      reset: true,
    }
    const message = { id: 'i', type: 'agentMessage', text: '字' }
    const turn = { id: 'turn', status: 'inProgress', items: [message] }
    const tool = { id: 'tool', type: 'commandExecution', text: '读取' }
    const activity = { turnId: 'turn', items: [tool] }
    const ok = (fields = {}) => !!parseLiveTranscript({ ...frame, turns: [turn], ...fields }, 1, scope)
    const okTurn = (t) => ok({ turns: [{ ...turn, ...t }] })
    const okMessage = (m) => okTurn({ items: [{ ...message, ...m }] })
    const okTool = (x) => ok({ activity: { ...activity, items: [{ ...tool, ...x }] } })
    return {
      valid: [
        ok({ turns: [turn, { ...turn, items: Array(29).fill(message) }] }),
        okTurn({
          startedAt: 0,
          completedAt: null,
          durationMs: 51,
          actualModel: 'm',
          hasActivity: false,
          failureMessage: '😀'.repeat(4096),
          retryProgress: '12345/54321',
        }),
        okMessage({
          type: 'userMessage',
          clientId: 'local',
          imageLines: Array(10).fill(0),
          text: '😀'.repeat(30000),
        }),
        ok({
          reset: false,
          turns: [{ ...turn, items: [{ ...message, text: null, delta: 'x'.repeat(60000) }] }],
        }),
        ok({ activity: { ...activity, items: Array(8).fill(tool) } }),
        okTool({
          text: 'x'.repeat(6000),
          output: 'x'.repeat(6000),
          exitCode: -1,
          durationMs: 0,
          truncatedOutput: true,
          activityActions: ['read', 'search', 'listFiles', 'read', 'search', 'listFiles'].map((type) => ({
            type,
            text: '😀'.repeat(100),
          })),
        }),
        ...['fileChange', 'plan', 'mcpToolCall'].map((type) => okTool({ type })),
      ],
      badFrame: [
        { schemaVersion: 1 },
        { reset: null },
        { turns: null },
        { turns: [turn, turn, turn] },
        { turns: [turn, { ...turn, items: Array(30).fill(message) }] },
      ].map(ok),
      badTurn: [
        { id: null },
        { items: null },
        { status: false },
        { failureMessage: '😀'.repeat(4097) },
        { retryProgress: '123456/1' },
        { retryProgress: '3 of 4' },
        { actualModel: false },
        { hasActivity: null },
        { durationMs: 0.4 },
        { startedAt: '0' },
        { completedAt: '1' },
      ].map(okTurn),
      badMessage: [
        { id: 1 },
        { type: 'commandExecution' },
        { status: 0 },
        { imageLines: Array(11).fill(1) },
        { imageLines: [-1] },
        { imageLines: [0.3] },
        { clientId: 4 },
        { startedAtMs: '1' },
        { completedAtMs: 0.5 },
        { truncatedText: 1 },
        { text: '字'.repeat(60001) },
        { text: null, delta: 'a' },
        { delta: 'a' },
      ].map(okMessage),
      badTools: [
        ok({ activity: { ...activity, items: Array(9).fill(tool) } }),
        ok({ activity: { turnId: null, items: [] } }),
        ...[
          { type: 'userMessage' },
          { text: 'x'.repeat(6001) },
          { output: 'x'.repeat(6001) },
          { durationMs: 0.2 },
          { exitCode: '0' },
          { truncatedOutput: 'no' },
          { activityActions: Array(7).fill({ type: 'read', text: 'x' }) },
          { activityActions: [{ type: 'delete', text: 'x' }] },
          { activityActions: [{ type: 'read', text: '😀'.repeat(101) }] },
        ].map(okTool),
      ],
    }
  })
  // CHECK sync-limits
  assert.deepEqual(out.valid, Array(9).fill(true))
  // CHECK sync-turns
  assert.deepEqual(out.badFrame, Array(5).fill(false))
  // CHECK sync-turn-meta
  assert.deepEqual(out.badTurn, Array(11).fill(false))
  // CHECK sync-message
  assert.deepEqual(out.badMessage, Array(13).fill(false))
  // CHECK sync-tools
  assert.deepEqual(out.badTools, Array(11).fill(false))
})

test('增量滚动窗同时限制总条数、轮次和拼接后的 UTF-16 长度，拒绝不破坏原窗', async (t) => {
  const p = await component(t)
  const got = await p.evaluate(async () => {
    const { applyLivePatch } = await import('/src/liveTranscript.ts')
    const row = { id: 'a', type: 'userMessage', text: '字'.repeat(59999) }
    const turn = { id: 'a', items: [row], status: 'inProgress' }
    const baseline = [turn]
    const append = (delta) =>
      applyLivePatch(baseline, {
        reset: false,
        turns: [{ ...turn, items: [{ id: 'a', type: row.type, delta }] }],
      })
    const result = append('b')
    const extra = (n) => Array.from({ length: n }, (_, i) => ({ ...row, id: String(i), text: 't' }))
    const extend = (extra) => applyLivePatch(baseline, { reset: false, turns: extra })
    return [
      result[0].items[0].text.length,
      append('😀'),
      extend([
        { ...turn, id: 'b' },
        { ...turn, id: 'c' },
      ]),
      extend([{ ...turn, items: extra(30) }]),
      extend([{ ...turn, items: extra(29) }])[0].items.length,
      applyLivePatch(baseline, { reset: true, turns: [] }),
      baseline[0].items[0].text.length,
    ]
  })
  // CHECK sync-roll
  assert.deepEqual(got, [60000, null, null, null, 30, [], 59999])
})

test('实时估时、完成时间、活动标志、原生模型、缺口和三段消息的共同锚点', async (t) => {
  const p = await component(t)
  const got = await p.evaluate(async () => {
    const { mergePages, retainLive, reconcileOpen, prependSegment } = await import('/src/liveTranscript.ts')
    const turn = (id, more = {}) => ({
      id,
      status: 'completed',
      items: [{ id: 'one', type: 'agentMessage', text: '原文' }],
      ...more,
    })
    const old = turn('x', {
      startedAt: 1,
      completedAt: 2,
      durationMs: 1000,
      actualModel: 'a',
      hasActivity: true,
    })
    const correct = (update) => {
      const { startedAt, completedAt, durationMs, actualModel, hasActivity } = mergePages(
        [old],
        [turn('x', update)],
      )[0]
      return [startedAt, completedAt, durationMs, actualModel, hasActivity]
    }
    const page = (...ids) => ({ nextCursor: ids[0], turns: ids.map((id) => turn(id)) })
    const pages = [page('a'), page('c'), page('e')]
    const joined = prependSegment(pages, 2, page('a', 'b', 'c', 'd', 'e'))
    const bridge = retainLive([page('a'), page('c')], [turn('a'), turn('c')], true)
    const later = { turns: [turn('late', { startedAt: 12 })], nextCursor: 't' }
    const before = { turns: [turn('before', { completedAt: 11 })], nextCursor: 's' }
    const ids = (ps) => ps.flatMap((page) => page.turns.map((v) => v.id))
    return {
      partial: correct({ completedAt: 3, hasActivity: false }),
      full: correct({ startedAt: 2, completedAt: 5, durationMs: 3000, actualModel: 'b' }),
      joined: [joined.length, joined[0].nextCursor, ids(joined)],
      bridge: [bridge.length, ids(bridge)],
      order: [
        ids(reconcileOpen([before], later)),
        ids(reconcileOpen([later], before)),
        ids(retainLive([later], before.turns, true)),
      ],
    }
  })
  // CHECK sync-time
  assert.deepEqual(
    [got.partial, got.full],
    [
      [1, 2, 1000, 'a', true],
      [2, 5, 3000, 'b', true],
    ],
  )
  // CHECK sync-bridge
  assert.deepEqual(
    [got.joined, got.bridge],
    [
      [1, 'a', ['a', 'b', 'c', 'd', 'e']],
      [1, ['a', 'c']],
    ],
  )
  // CHECK sync-order
  assert.deepEqual(got.order, [['before', 'late'], ['before', 'late'], ['late']])
})
