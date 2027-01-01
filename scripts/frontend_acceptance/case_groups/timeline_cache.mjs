import { check } from './check.mjs'

export async function restored(p) {
  const id = 'W12-186'
  check(
    id,
    await p.evaluate(() => [
      window.reader.selected.value.threadId,
      window.reader.transcript.value.turns.map((t) => t.id),
      window.reader.transcript.value.nextCursor,
      window.requests.map((request) => request.signal.aborted),
      window.reader.following.value,
    ]),
    ['thread', ['turn'], 'older', [true, true, false], true],
  )
}
export async function isolated(p, state) {
  const empty = 'W12-188',
    long = 'W12-189',
    other = 'W12-190',
    target = 'W12-192',
    epoch = 'W12-193',
    account = 'W12-194',
    revision = 'W12-195'
  check(target, state, [false, true, true, 0, 0])
  const { missing, changes, distinct } = await p.evaluate(async () => {
    const { createTimelineCache } = await import('/src/workspace/timelineCache.ts')
    const a = { target: 'east', epoch: 'active', threadId: 'same' },
      b = { ...a, target: 'west' },
      identity = { account: 'account', revision: 1 }
    const contents = (text, type = 'agentMessage') => ({
      depth: 1,
      anchor: null,
      pages: [
        {
          turns: [{ id: 'turn', status: 'completed', items: [{ id: 'text', type, text }] }],
          nextCursor: 'cursor',
        },
      ],
    })
    const pair = () => {
      const cache = createTimelineCache()
      cache.park(a, identity, contents('east copy'))
      cache.park(b, identity, contents('west copy'))
      return cache
    }
    const read = (cache, scope) => cache.take(scope, identity)?.pages[0].turns[0].items[0].text
    const missing = [
      contents(''),
      contents('x'.repeat(4 * 1024 * 1024 + 1)),
      contents('text', 'commandExecution'),
      contents('字'.repeat(1450000)),
    ].map((value) => {
      const cache = pair()
      cache.park(a, identity, value)
      return [cache.count, cache.select(a, identity), read(cache, b), cache.byteLength]
    })
    const changes = [
      [{ ...a, epoch: 'outdated' }, identity],
      [a, { ...identity, account: 'other' }],
      [a, { ...identity, revision: 2 }],
    ].map(([scope, binding]) => {
      const cache = pair()
      return [
        cache.select(scope, binding),
        cache.count,
        cache.select(a, identity),
        read(cache, b),
        cache.byteLength,
      ]
    })
    const cache = pair()
    return { missing, changes, distinct: [cache.count, read(cache, a), read(cache, b), cache.byteLength] }
  })
  const discarded = [1, false, 'west copy', 0],
    mismatch = [false, 1, false, 'west copy', 0]
  check(empty, missing[0], discarded)
  check(long, missing[1], discarded)
  check(long, missing[3], discarded)
  check(other, missing[2], discarded)
  check(target, distinct, [2, 'east copy', 'west copy', 0])
  check(epoch, changes[0], mismatch)
  check(account, changes[1], mismatch)
  check(revision, changes[2], mismatch)
}
export function archive(observed) {
  const id = 'W12-200'
  check(id, observed.state.slice(0, 2), [
    ['rename', []],
    ['archive', [['forget', { target: 'demo', epoch: 'one', threadId: 'sample' }]]],
  ])
}
export async function local(state, p) {
  const cap = 'W12-222',
    reconnect = 'W12-226',
    clear = 'W12-237'
  check(cap, state.slice(0, 2), [32, false])
  check(reconnect, state.slice(2, 5), [false, 'turn', false])
  check(clear, await p.evaluate(() => [history.state.unrelated, history.state.codexRcReadingPositions]), [
    true,
    [],
  ])
}
export function reading(held, calls) {
  const id = 'W12-227'
  const req = held[0].request(),
    url = new URL(req.url())
  check(
    id,
    [calls, url.pathname, Object.fromEntries(url.searchParams)],
    [
      ['GET'],
      '/api/v2/targets/demo/threads/book/reading',
      { epoch: 'one', scope: 'account', archived: 'false' },
    ],
  )
}
export async function sync(p, calls, held) {
  const read = 'W12-227',
    refused = 'W12-232',
    newer = 'W12-233'
  const saved = () =>
    p.evaluate(() => {
      const e = history.state.codexRcReadingPositions[0]
      return [e.version, e.mark?.item, e.pending]
    })
  check(read, await saved(), [7, 'newer', false])
  const routed = async () => {
    for (let i = 0; i < 100 && !held.length; i++) await new Promise((resolve) => setTimeout(resolve, 10))
    if (!held.length) throw Error('Missing synthetic reading request')
    return held[0].request()
  }
  await p.evaluate(() => {
    window.reading = window.readMark()
  })
  await routed()
  await p.evaluate(() => window.saveMark('scroll'))
  await held.shift().fulfill({ json: { revision: 10, mark: null } })
  const loaded = await p.evaluate(() => window.reading)
  const req = await routed(),
    body = req.postDataJSON()
  check(
    newer,
    [loaded.item, req.method(), body.mark.item, body.revision, calls],
    ['scroll', 'PATCH', 'scroll', 10, ['GET', 'PATCH', 'GET', 'PATCH']],
  )
  await p.evaluate(() => window.saveMark('new-scroll'))
  await held
    .shift()
    .fulfill({ status: 409, json: { detail: '本轮同步已停用', code: 'READING_SYNC_DISABLED' } })
  await p.waitForFunction(() => history.state.codexRcReadingPositions[0]?.pending === false)
  check(refused, await saved(), [null, 'new-scroll', false])
  await p.evaluate(() => window.saveMark('paused'))
  check(refused, [await saved(), calls.length], [[null, 'paused', false], 4])
  await p.evaluate(() => {
    window.syncVersion = 2
  })
  await p.evaluate(() => window.saveMark('active'))
  const next = await routed()
  check(refused, next.method(), 'GET')
  await held.shift().fulfill({ json: { revision: 11, mark: null } })
  const mark = (await routed()).postDataJSON()
  check(refused, [mark.revision, mark.mark.item, calls.slice(4)], [11, 'active', ['GET', 'PATCH']])
  await held.shift().fulfill({ json: { ...mark, revision: 12 } })
  await p.waitForFunction(() => history.state.codexRcReadingPositions[0]?.version === 12)
  check(refused, await saved(), [12, 'active', false])
}
