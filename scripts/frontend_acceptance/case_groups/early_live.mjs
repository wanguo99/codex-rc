import { check } from './check.mjs'

export function sequence({ invalid, accepted }) {
  const invalidWire = 'W22-047'
  check(invalidWire, invalid.slice(0, 6), Array(6).fill('resubscribe'))
  const stream = 'W22-048'
  check(stream, invalid[16], 'resubscribe')
  const stale = 'W22-049'
  check(stale, accepted[6], 'skip')
  const repeated = 'W22-050'
  check(repeated, accepted[5], 'skip')
  const initial = 'W22-051'
  check(initial, [accepted[0], invalid.slice(6, 11)], ['initial', Array(5).fill('resubscribe')])
  const window = 'W22-052'
  check(window, [accepted[1], invalid[11]], ['window', 'resubscribe'])
  const gap = 'W22-053'
  check(gap, accepted[3], 'gap')
  const reattach = 'W22-054'
  check(reattach, accepted[2], 'reattach')
  const text = 'W22-056'
  check(text, [accepted[7], invalid.slice(12, 16)], [5, Array(4).fill('resubscribe')])
  const metadata = 'W22-057'
  check(metadata, [accepted[8], invalid[17]], [4, 'resubscribe'])
}
export async function parse(p, { valid, badFrame, badTurn, badMessage, badTools }) {
  const parsed = await p.evaluate(async () => {
    const { parseLiveTranscript } = await import('/src/adapters/events/frames.ts')
    const scope = { target: 'a', epoch: 'e', threadId: 't' }
    const wire = {
      type: 'transcript.live',
      schemaVersion: 2,
      targetId: scope.target,
      epoch: scope.epoch,
      threadId: scope.threadId,
      subscription: 4,
      reset: false,
    }
    const item = { id: 'message', type: 'agentMessage', text: '样例' }
    const turn = { id: 'turn', status: 'inProgress', items: [item] }
    const read = (values = {}) => parseLiveTranscript({ ...wire, turns: [turn], ...values }, 4, scope)
    const line = (patch) => read({ turns: [{ ...turn, items: [{ ...item, ...patch }] }] })?.turns[0].items[0]
    const failureMessage = '😀'.repeat(4096)
    const progress = [null, '', '0/0', '12345/54321', '1/123456', false].map(
      (retryProgress) => !!read({ turns: [{ ...turn, retryProgress }] }),
    )
    const report = read({ turns: [{ ...turn, failureMessage }] })?.turns[0]
    const hints = [
      { mode: 'plan', revision: 'a'.repeat(32) },
      { mode: 'default', revision: null },
      { mode: null, revision: null },
      { mode: 'other', revision: null },
      { mode: 'plan', revision: 'A'.repeat(32) },
      { mode: 'default', revision: 'a'.repeat(31) },
    ].map((collaboration) => {
      const result = read({ collaboration })
      return [
        result?.collaboration?.mode,
        result?.collaboration?.revision?.length,
        result?.turns[0].items[0].text,
      ]
    })
    return {
      failure: report?.failureMessage === failureMessage,
      progress,
      hints,
      exact: line({ text: 'x'.repeat(60000), delta: null })?.text.length,
      delta: line({ text: null, delta: 'x'.repeat(60000) })?.delta.length,
      tooLong: !!line({ text: null, delta: 'x'.repeat(60001) }),
      invalidPair: !!line({ text: '字', delta: '字' }),
      lines: line({ imageLines: [0, 1, 5] })?.imageLines,
      unsafe: !!line({ imageLines: [Number.MAX_SAFE_INTEGER + 1] }),
      nullable: !!line({
        status: null,
        clientId: null,
        startedAtMs: null,
        completedAtMs: null,
        truncatedText: null,
      }),
    }
  })
  const turns = 'W22-058'
  check(
    turns,
    [valid[0], badFrame.slice(0, 4), badTurn.slice(0, 3)],
    [true, Array(4).fill(false), Array(3).fill(false)],
  )
  const model = 'W22-059'
  check(model, [valid[1], badTurn.slice(6)], [true, Array(5).fill(false)])
  const failure = 'W22-060'
  check(failure, [parsed.failure, badTurn[3]], [true, false])
  const progress = 'W22-061'
  check(
    progress,
    [parsed.progress, badTurn.slice(4, 6)],
    [
      [true, true, true, true, false, false],
      [false, false],
    ],
  )
  const items = 'W22-062'
  check(items, [valid[0], valid[2], badFrame[4], badMessage[1]], [true, true, false, false])
  const properties = 'W22-063'
  check(
    properties,
    [parsed.nullable, badMessage[0], badMessage[2], badMessage.slice(6, 10)],
    [true, false, false, Array(4).fill(false)],
  )
  const images = 'W22-064'
  check(
    images,
    [valid[2], parsed.lines, parsed.unsafe, badMessage.slice(3, 6)],
    [true, [0, 1, 5], false, Array(3).fill(false)],
  )
  const text = 'W22-065'
  check(text, [parsed.exact, valid[2], badMessage[10], badMessage[12]], [60000, true, false, false])
  const delta = 'W22-066'
  check(
    delta,
    [parsed.delta, valid[3], badMessage[11], parsed.tooLong, parsed.invalidPair],
    [60000, true, false, false, false],
  )
  const summaries = 'W22-067'
  check(summaries, [valid.slice(4), badTools.slice(0, 8)], [Array(5).fill(true), Array(8).fill(false)])
  const actions = 'W22-068'
  check(actions, [valid[5], badTools.slice(8)], [true, [false, false, false]])
  const collaboration = 'W22-069'
  check(collaboration, parsed.hints, [
    ['plan', 32, '样例'],
    ['default', undefined, '样例'],
    [null, undefined, '样例'],
    ...Array(3).fill([undefined, undefined, '样例']),
  ])
}
export function rolling([limit, long, turns, items, total, reset, before]) {
  const baseline = 'W22-070'
  check(baseline, [reset, before], [[], 59999])
  const bounds = 'W22-072'
  check(bounds, [limit, long, turns, items, total, before], [60000, null, null, null, 30, 59999])
}
export async function merge(p, { joined, bridge, order }) {
  const result = await p.evaluate(async () => {
    const { mergeLive, mergePages, retainLive } = await import('/src/domain/liveTranscript.ts')
    const item = (id) => ({ id, type: 'agentMessage', text: '原文' })
    const turn = (id, items = ['a']) => ({ id, status: 'inProgress', items: items.map(item) })
    const old = turn('thread', ['a', 'held', 'c'])
    const incoming = turn('thread', ['a', 'b', 'b', 'c'])
    const messages = mergePages([old], [incoming])
    const turns = mergePages(
      ['a', 'held', 'c'].map((id) => turn(id)),
      ['a', 'b', 'b', 'c'].map((id) => turn(id)),
    )
    const end = ['completed', 'failed', 'interrupted'].map((status) => {
      const final = { ...old, status, failureMessage: status === 'failed' ? '保留说明' : null }
      const prefix = { ...turn('thread'), items: [{ ...item('a'), text: '原' }] }
      const late = mergePages([final], [prefix])[0]
      return [late.status, late.failureMessage, late.items.length, late.items[0].text]
    })
    const links = [
      turn('thread', ['held']),
      turn('thread', ['other']),
      turn('other', ['held']),
      turn('thread', []),
      turn('other', []),
    ].map((t) => !!mergeLive([old], [t]))
    const pages = [
      { nextCursor: 'first', turns: [turn('a')] },
      { nextCursor: 'second', turns: [turn('c')] },
    ]
    const earlier = retainLive(pages, [turn('a')], true)
    const connected = retainLive(pages, [turn('a'), turn('c')], true)
    return {
      messages: messages[0].items.map((i) => i.id),
      turns: turns.map((t) => t.id),
      end,
      links,
      earlier: earlier.flatMap((x) => x.turns.map((t) => t.id)),
      cursor: connected[0].nextCursor,
    }
  })
  const message = 'W22-073'
  check(message, result.messages, ['a', 'held', 'b', 'c'])
  const turn = 'W22-074'
  check(turn, result.turns, ['a', 'held', 'b', 'c'])
  const terminal = 'W22-077'
  check(terminal, result.end, [
    ['completed', null, 3, '原文'],
    ['failed', '保留说明', 3, '原文'],
    ['interrupted', null, 3, '原文'],
  ])
  const anchor = 'W22-080'
  check(anchor, result.links, [true, false, false, true, false])
  const skip = 'W22-081'
  check(skip, [order[2], result.earlier], [['late'], ['a', 'c']])
  const covered = 'W22-083'
  check(covered, [bridge, result.cursor], [[1, ['a', 'c']], 'first'])
  const earlier = 'W22-084'
  check(earlier, order.slice(0, 2), [
    ['before', 'late'],
    ['before', 'late'],
  ])
  const many = 'W22-087'
  check(many, joined, [1, 'a', ['a', 'b', 'c', 'd', 'e']])
}
