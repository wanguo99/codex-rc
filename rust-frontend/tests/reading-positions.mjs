import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate as drain } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { effectScope, ref } from 'vue'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { bindSessionDevice, bindMutationReadiness } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { readingPort } = await vite.ssrLoadModule('/src/adapters/v2/reading.ts')
const { readingPositions } = await vite.ssrLoadModule('/src/workspace/readingPositions.ts')
const scope = { target: 'east', threadId: 'shared', epoch: 'one' }
const mark = (block) => ({ turn: 't', item: 'i', width: 320, block, offset: 0, pages: 1, fraction: 0 })
const conflict = (code) => Response.json({ code }, { status: 409 })

function setup(
  t,
  responder,
  { account = () => 'account', ready = () => true, readingRevision = () => 0, settingsError } = {},
) {
  const events = []
  const history = {
    state: null,
    replaceState(next) {
      this.state = structuredClone(next)
    },
  }
  for (const [key, value] of Object.entries({
    history,
    window: Object.assign(new EventTarget(), { setTimeout }),
  })) {
    const saved = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, { configurable: true, value })
    t.after(() => (saved ? Object.defineProperty(globalThis, key, saved) : delete globalThis[key]))
  }
  bindSessionDevice('device')
  bindMutationReadiness(() => true)
  t.after(() => {
    bindSessionDevice(null)
    bindMutationReadiness(null)
  })
  const component = effectScope()
  t.after(() => component.stop())
  const reader = component.run(() =>
    readingPositions(
      readingPort,
      { principalId: 'user', workspaceId: 'workspace', deviceId: 'device' },
      account,
      () => 1,
      readingRevision,
      ready,
      settingsError,
    ),
  )
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const body = options.body && JSON.parse(options.body)
    events.push([options.method, body?.revision, body?.mark?.block])
    return responder(events.length, options.method, body)
  })
  return { reader, events, pending: () => !!history.state?.codexRcReadingPositions?.[0]?.pending }
}

for (const transient of [false, true]) {
  test('a position conflict never loses a newer scroll, transient reconciliation=' + transient, async (t) => {
    const first = Promise.withResolvers()
    let interrupted = transient
    const { reader, events, pending } = setup(t, (n, method, body) => {
      if (method === 'PATCH' && n > 1) return Response.json({ revision: body.revision + 1, mark: body.mark })
      if (n === 1) return first.promise
      if (interrupted) {
        interrupted = false
        return new Response('{}', { status: 503 })
      }
      return Response.json({ revision: 7, mark: mark(2) })
    })
    reader.write(scope, false, mark(1))
    reader.write(scope, false, mark(3))
    assert.deepEqual(events, [['PATCH', 0, 1]])
    first.resolve(conflict('READING_POSITION_CHANGED'))
    await drain()
    if (transient) {
      assert.equal(pending(), true)
      reader.retry()
      await drain()
    }
    assert.equal(pending(), false)
    reader.retry()
    await drain()
    assert.deepEqual(events, [
      ['PATCH', 0, 1],
      ['GET', undefined, undefined],
      ...(transient ? [['GET', undefined, undefined]] : []),
      ['PATCH', 7, 3],
    ])
  })
}

for (const code of ['READING_POSITION_CHANGED', 'STALE_SCOPE', 'READING_SYNC_DISABLED']) {
  test('a rejected reading position is not replayed on reconnect: ' + code, async (t) => {
    const { reader, events, pending } = setup(t, () => conflict(code))
    reader.write(scope, false, mark(1))
    await drain()
    reader.retry()
    if (code === 'READING_SYNC_DISABLED') reader.write(scope, false, mark(2))
    await drain()
    assert.deepEqual(
      events.filter(([method]) => method === 'PATCH'),
      [['PATCH', 0, 1]],
    )
    assert.equal(pending(), false)
  })
}

test('a throttled History API cannot repeat a confirmed PATCH in a loop', async (t) => {
  const first = Promise.withResolvers()
  const { reader, events } = setup(t, (n) => (n === 1 ? first.promise : new Response('{}', { status: 503 })))
  reader.write(scope, false, mark(1))
  history.replaceState = () => {
    throw new Error('History API throttled')
  }
  first.resolve(Response.json({ revision: 1, mark: mark(1) }))
  await drain()
  reader.write(scope, false, mark(2))
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 1]])
})

for (const resume of ['reopen', 'retry', 'scroll after disconnect']) {
  test('a lost reading receipt cannot consume a newer local scroll · ' + resume, async (t) => {
    const first = Promise.withResolvers()
    let server = { revision: 0, mark: null }
    const { reader, events, pending } = setup(t, (number, method, body) => {
      if (method === 'GET') return Response.json(server)
      if (body.revision !== server.revision) return conflict('READING_POSITION_CHANGED')
      server = { revision: server.revision + 1, mark: body.mark }
      return number === 1 ? first.promise : Response.json(server)
    })
    reader.write(scope, false, mark(1))
    if (resume !== 'scroll after disconnect') reader.write(scope, false, mark(3))
    assert.deepEqual(events, [['PATCH', 0, 1]])
    // The server committed the first mark. Only its response was lost.
    first.reject(new TypeError('Connection closed'))
    await drain()
    if (resume === 'scroll after disconnect') reader.write(scope, false, mark(3))
    else if (resume === 'retry') reader.retry()
    else await reader.read(scope, false, new AbortController().signal)
    await drain()
    assert.deepEqual(server, { revision: 2, mark: mark(3) })
    assert.equal(pending(), false)
    assert.deepEqual(events, [
      ['PATCH', 0, 1],
      ['GET', undefined, undefined],
      ['PATCH', 1, 3],
    ])
  })
}

test('scrolling during the opening GET reuses its revision without a second GET', async (t) => {
  const first = Promise.withResolvers()
  const { reader, events, pending } = setup(t, (number, method, body) => {
    if (number === 1) return first.promise
    if (method === 'GET') return Response.json({ revision: 4, mark: mark(1) })
    if (body.revision !== 4) return conflict('READING_POSITION_CHANGED')
    return Response.json({ revision: 5, mark: body.mark })
  })
  const opening = reader.read(scope, false, new AbortController().signal)
  reader.write(scope, false, mark(3))
  first.resolve(Response.json({ revision: 4, mark: mark(1) }))
  assert.deepEqual(await opening, mark(3))
  await drain()
  assert.deepEqual(events, [
    ['GET', undefined, undefined],
    ['PATCH', 4, 3],
  ])
  assert.equal(pending(), false)
})

test('failed settings restore only a matching tab-local position without a network read', async (t) => {
  const account = ref('original')
  const failed = ref(true)
  const { reader, events } = setup(t, () => Response.json({ revision: 0, mark: null }), {
    account: () => account.value,
    settingsError: () => failed.value,
    readingRevision: () => (failed.value ? undefined : 1),
  })
  assert.equal(reader.ready(scope, false), false)
  reader.write(scope, false, mark(3))
  assert.equal(reader.ready(scope, false), true)
  assert.deepEqual(await reader.read(scope, false, new AbortController().signal), mark(3))
  assert.equal(reader.ready(scope, true), false)
  account.value = 'replacement'
  assert.equal(reader.ready(scope, false), false)
  assert.deepEqual(events, [])
  failed.value = false
  assert.equal(reader.ready(scope, false), true)
})

test('a late settings response cannot rebind a scroll to a different account', async (t) => {
  const account = ref('original')
  const loaded = ref(false)
  const { reader, events } = setup(t, () => Response.json({ revision: 0, mark: null }), {
    account: () => account.value,
    ready: () => loaded.value,
  })
  reader.write(scope, false, mark(3))
  await drain()
  account.value = 'replacement'
  loaded.value = true
  await drain()
  reader.retry()
  assert.deepEqual(events, [])
  assert.equal(await reader.read(scope, false, new AbortController().signal), null)
})

for (const method of ['PATCH', 'GET']) {
  for (const when of ['before', 'after']) {
    test('a late disabled ' + method + ' respects a scroll ' + when + ' re-enabling sync', async (t) => {
      let settings = 1
      const first = Promise.withResolvers()
      const { reader, events, pending } = setup(
        t,
        (n, verb, body) => {
          if (n === 1) return first.promise
          if (verb === 'GET') return Response.json({ revision: 7, mark: mark(2) })
          return Response.json({ revision: 8, mark: body.mark })
        },
        { readingRevision: () => settings },
      )
      const opening =
        method === 'GET'
          ? reader.read(scope, false, new AbortController().signal)
          : reader.write(scope, false, mark(1))
      if (when === 'before') reader.write(scope, false, mark(3))
      settings = undefined
      reader.retry()
      settings = 3
      if (when === 'after') reader.write(scope, false, mark(3))
      first.resolve(conflict('READING_SYNC_DISABLED'))
      await opening
      await drain()
      assert.equal(pending(), false)
      reader.retry()
      await drain()
      const expected = [method === 'GET' ? ['GET', undefined, undefined] : ['PATCH', 0, 1]]
      if (when === 'after') expected.push(['GET', undefined, undefined], ['PATCH', 7, 3])
      assert.deepEqual(events, expected)
    })
  }
}

test('W12-222/227 · malformed reading envelopes never replace an authorized local mark', async (t) => {
  let enabled = false
  const malformed = [
    { revision: -1, mark: mark(1) },
    { revision: 3.25, mark: mark(1) },
    { revision: 1, mark: { ...mark(1), fraction: 2, text: 'not a location' } },
    { revision: 2, mark: { ...mark(1), pages: 0 } },
    { revision: 4 },
  ]
  const { reader, events } = setup(t, (n) => Response.json(malformed[n - 1]), {
    readingRevision: () => (enabled ? 1 : undefined),
  })
  reader.write(scope, false, mark(8))
  enabled = true
  for (const ignored of malformed) {
    assert.deepEqual(await reader.read(scope, false, new AbortController().signal), mark(8))
    assert.deepEqual(history.state.codexRcReadingPositions[0].mark, mark(8))
  }
  assert.equal(events.length, malformed.length)
})

test('W12-222/227 · server extension fields never enter browser history or the local bookmark', async (t) => {
  const { reader } = setup(t, () =>
    Response.json({ revision: 6, mark: { ...mark(2), body: 'not a location' } }),
  )
  assert.deepEqual(await reader.read(scope, false, new AbortController().signal), mark(2))
  assert.deepEqual(history.state.codexRcReadingPositions[0].mark, mark(2))
  assert.equal(history.state.codexRcReadingPositions[0].version, 6)
})

test('W12-228/233/235 · device replacement invalidates an in-flight write even after the same device rebinds', async (t) => {
  const gate = Promise.withResolvers()
  const { reader, events } = setup(t, () => gate.promise)
  reader.write(scope, false, mark(1))
  reader.write(scope, false, mark(2))
  const saved = structuredClone(history.state)
  bindSessionDevice('device', true)
  gate.resolve(Response.json({ revision: 1, mark: mark(1) }))
  await drain()
  reader.retry()
  reader.write(scope, false, mark(3))
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 1]])
  assert.deepEqual(history.state, saved)
})

test('W12-229/232 · delayed preferences cannot bind a pre-authentication scroll after device invalidation', async (t) => {
  const ready = ref(false)
  const { reader, events } = setup(t, () => Response.json({ revision: 1, mark: mark(3) }), {
    ready: () => ready.value,
  })
  reader.write(scope, false, mark(3))
  bindSessionDevice('device', true)
  ready.value = true
  await drain()
  assert.deepEqual(events, [])
  assert.equal(history.state.codexRcReadingPositions[0].pending, false)
})

test('W12-228/234 · a lost single PATCH receipt is not replayed when the link returns', async (t) => {
  const { reader, events } = setup(t, () => Promise.reject(new TypeError('closed')))
  reader.write(scope, false, mark(2))
  await drain()
  reader.retry()
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 2]])
  assert.deepEqual(history.state.codexRcReadingPositions[0].mark, mark(2))
})

test('W12-228/236 · History throttling after a successful PATCH cannot repeat the acknowledged change', async (t) => {
  const receipt = Promise.withResolvers()
  const { reader, events } = setup(t, () => receipt.promise)
  reader.write(scope, false, mark(3))
  const replace = history.replaceState
  history.replaceState = () => {
    throw new Error('throttled')
  }
  receipt.resolve(Response.json({ revision: 1, mark: mark(3) }))
  await drain()
  history.replaceState = replace
  reader.retry()
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 3]])
})

test('W12-228/232 · an explicit unsupported response cannot be replayed on retry', async (t) => {
  const { reader, events, pending } = setup(t, () => Response.json({ code: 'UNAVAILABLE' }, { status: 422 }))
  reader.write(scope, true, mark(1))
  await drain()
  reader.retry()
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 1]])
  assert.equal(pending(), false)
})

test('W12-228/234/235 · a locally refused mutation remains pending and retries once after identity verification', async (t) => {
  const { reader, events, pending } = setup(t, (_, method, body) =>
    Response.json({ revision: 1, mark: body.mark }),
  )
  bindMutationReadiness(() => false)
  reader.write(scope, false, mark(2))
  await drain()
  assert.equal(pending(), true)
  assert.deepEqual(events, [])
  bindMutationReadiness(() => true)
  reader.retry()
  await drain()
  reader.retry()
  assert.equal(pending(), false)
  assert.deepEqual(events, [['PATCH', 0, 2]])
})

test('W12-227/228/233 · a malformed or mismatched PATCH receipt cannot supply a revision for a newer change', async (t) => {
  const { reader, events } = setup(t, (n, method, body) => {
    if (n === 1) return Response.json({ revision: 1, mark: mark(7) })
    if (method === 'GET') return Response.json({ revision: 4, mark: null })
    return Response.json({ revision: 5, mark: body.mark })
  })
  reader.write(scope, false, mark(2))
  await drain()
  reader.retry()
  reader.write(scope, false, mark(3))
  await drain()
  assert.equal(history.state.codexRcReadingPositions[0].version, 5)
  assert.deepEqual(history.state.codexRcReadingPositions[0].mark, mark(3))
  assert.deepEqual(events, [
    ['PATCH', 0, 2],
    ['GET', undefined, undefined],
    ['PATCH', 4, 3],
  ])
})

test('W12-228/230 · accept a JSON round trip of fractional geometry only within floating-point precision', async (t) => {
  const { reader, events } = setup(t, (n, _, body) =>
    Response.json({
      revision: n,
      mark: {
        ...body.mark,
        fraction: n === 1 ? 0.20000000000000004 : 0.2000001,
        offset: -100.00000000000001,
      },
    }),
  )
  for (const number of [1, 2]) {
    reader.write(scope, false, { ...mark(number), fraction: 0.2, offset: -100 })
    await drain()
    const row = history.state.codexRcReadingPositions[0]
    assert.equal(row.version, number === 1 ? 1 : null)
    assert.equal(row.mark.fraction, 0.2)
    assert.equal(row.mark.offset, -100)
    assert.equal(row.pending, false)
  }
  assert.deepEqual(events, [
    ['PATCH', 0, 1],
    ['PATCH', 1, 2],
  ])
})

test('W12-227/229 · a late reading GET cannot publish a local mark after device invalidation', async (t) => {
  const reply = Promise.withResolvers()
  const { reader, events } = setup(t, () => reply.promise)
  const opening = reader.read(scope, false, new AbortController().signal)
  await drain()
  bindSessionDevice('device', true)
  reply.resolve(Response.json({ revision: 1, mark: mark(2) }))
  assert.equal(await opening, undefined)
  assert.equal(history.state, null)
  assert.deepEqual(events, [['GET', undefined, undefined]])
})

for (const level of ['thread', 'target']) {
  test('W08-035 W12-228/233 a late GET cannot revive a revoked reading change · ' + level, async (t) => {
    const held = Promise.withResolvers()
    const { reader, events } = setup(t, (_n, method, body) =>
      method === 'GET'
        ? held.promise.then(() => Response.json({ revision: 4, mark: null }))
        : Response.json({ revision: 5, mark: body.mark }),
    )
    const sibling = { ...scope, threadId: 'sibling' }
    const peer = { ...scope, target: 'west' }
    const paths = [scope, sibling, peer]
    const opening = paths.map((s) => reader.read(s, false, new AbortController().signal))
    paths.forEach((s, i) => reader.write(s, false, mark(i + 1)))
    await drain()
    assert.equal(events.length, 3)
    reader.revoke(level === 'target' ? { target: scope.target } : scope)
    held.resolve()
    await Promise.all(opening)
    await drain()
    reader.retry()
    await drain()
    assert.deepEqual(
      events.filter(([method]) => method === 'PATCH'),
      [...(level === 'thread' ? [['PATCH', 4, 2]] : []), ['PATCH', 4, 3]],
    )
    assert.equal(events.filter(([method]) => method === 'GET').length, 3)
    await reader.read(scope, false, new AbortController().signal)
    reader.write(scope, false, mark(4))
    await drain()
    assert.deepEqual(events.at(-1), ['PATCH', 4, 4])
  })
}

test('W12-229 an account arriving after revocation cannot adopt an old scroll', async (t) => {
  const ready = ref(false)
  const { reader, events } = setup(
    t,
    (_n, _method, body) => Response.json({ revision: 1, mark: body.mark }),
    {
      ready: () => ready.value,
    },
  )
  reader.write(scope, false, mark(1))
  await drain()
  reader.revoke(scope)
  ready.value = true
  await drain()
  reader.retry()
  await drain()
  assert.deepEqual(events, [])
})

test('W12-228/230 a previous PATCH cannot replay queued changes or unlock a replacement write early', async (t) => {
  const first = Promise.withResolvers()
  const { reader, events } = setup(t, (n, method, body) => {
    if (n === 1) return first.promise
    if (method === 'GET') return Response.json({ revision: 6, mark: null })
    return Response.json({ revision: 7, mark: body.mark })
  })
  reader.write(scope, false, mark(1))
  reader.write(scope, false, mark(2))
  reader.revoke(scope)
  reader.retry()
  reader.write(scope, false, mark(3))
  assert.deepEqual(events, [['PATCH', 0, 1]])
  first.resolve(conflict('READING_POSITION_CHANGED'))
  await drain()
  assert.deepEqual(events, [
    ['PATCH', 0, 1],
    ['GET', undefined, undefined],
    ['PATCH', 6, 3],
  ])
})

test('W08-035 W12-228 revocation survives History throttling without retiring other targets', async (t) => {
  const { reader, events } = setup(t, (_n, method, body) =>
    method === 'GET'
      ? Response.json({ revision: 5, mark: null })
      : Response.json({ revision: body.revision + 1, mark: body.mark }),
  )
  const peer = { ...scope, target: 'west' }
  bindMutationReadiness(() => false)
  reader.write(scope, false, mark(1))
  reader.write(peer, false, mark(2))
  await drain()
  assert.deepEqual(events, [])
  assert.equal(history.state.codexRcReadingPositions.filter((e) => e.pending).length, 2)
  const replace = history.replaceState
  history.replaceState = () => {
    throw new Error('throttled')
  }
  reader.revoke(scope)
  bindMutationReadiness(() => true)
  reader.retry()
  await drain()
  assert.deepEqual(events, [])
  history.replaceState = replace
  reader.retry()
  await drain()
  reader.retry()
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 2]])
  assert.equal(
    history.state.codexRcReadingPositions.some((entry) => entry.pending),
    false,
  )
  reader.write(scope, false, mark(3))
  await drain()
  assert.deepEqual(events, [
    ['PATCH', 0, 2],
    ['GET', undefined, undefined],
    ['PATCH', 5, 3],
  ])
})

test('W12-228 history throttling before a normal dispatch still permits one retry', async (t) => {
  const { reader, events, pending } = setup(t, (_n, _method, body) =>
    Response.json({ revision: 1, mark: body.mark }),
  )
  const replace = history.replaceState
  history.replaceState = function (next) {
    if (!next.codexRcReadingPositions[0].pending) throw new Error('throttled')
    replace.call(this, next)
  }
  reader.write(scope, false, mark(4))
  await drain()
  assert.equal(pending(), true)
  assert.deepEqual(events, [])
  history.replaceState = replace
  reader.retry()
  await drain()
  reader.retry()
  await drain()
  assert.deepEqual(events, [['PATCH', 0, 4]])
})

test('W08-035 W12-228 an entire target is retired in one bounded update across remounts', async (t) => {
  const { reader, events } = setup(t, () => assert.fail('retired marks must not trigger requests'))
  bindMutationReadiness(() => false)
  for (let i = 0; i < 40; i++) {
    reader.write({ ...scope, threadId: String(i) }, i % 2 === 0, mark(i))
    await drain()
  }
  const rows = () => history.state.codexRcReadingPositions
  const before = structuredClone(rows())
  assert.equal(before.length, 32)
  assert.ok(before.every((entry) => entry.pending))
  const replace = history.replaceState
  let attempts = 0
  history.replaceState = () => {
    attempts++
    throw new Error('throttled')
  }
  reader.revoke({ target: scope.target })
  assert.equal(attempts, 1)
  history.state = structuredClone({ ...history.state, unrelated: 42 })
  const component = effectScope()
  t.after(() => component.stop())
  const remount = component.run(() =>
    readingPositions(
      readingPort,
      { principalId: 'user', workspaceId: 'workspace', deviceId: 'device' },
      () => 'account',
      () => 1,
      () => 0,
      () => true,
    ),
  )
  bindMutationReadiness(() => true)
  remount.retry()
  assert.equal(attempts, 2)
  history.replaceState = replace
  remount.retry()
  await drain()
  assert.deepEqual(events, [])
  assert.equal(history.state.unrelated, 42)
  assert.deepEqual(
    rows(),
    before.map((entry) => ({ ...entry, pending: false, version: null })),
  )
})

test('W12-228 a late denied GET cannot revive a scroll when History refuses the update', async (t) => {
  const denied = Promise.withResolvers()
  const { reader, events } = setup(t, (n, method, body) => {
    if (n === 1) return denied.promise
    if (method === 'GET') return Response.json({ revision: 5, mark: null })
    return Response.json({ revision: 6, mark: body.mark })
  })
  const opening = reader.read(scope, false, new AbortController().signal)
  reader.write(scope, false, mark(1))
  const replace = history.replaceState
  history.replaceState = () => {
    throw new Error('throttled')
  }
  denied.resolve(Response.json({}, { status: 403 }))
  await opening
  history.replaceState = replace
  reader.retry()
  await drain()
  assert.deepEqual(events, [['GET', undefined, undefined]])
  reader.write(scope, false, mark(3))
  await drain()
  assert.deepEqual(events.slice(1), [
    ['GET', undefined, undefined],
    ['PATCH', 5, 3],
  ])
})

function tabStorage(t, blocked = false) {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage')
  const items = new Map()
  const value = {
    setItem(key, item) {
      if (blocked) throw new Error('storage disabled')
      items.set(key, item)
    },
    removeItem(key) {
      if (blocked) throw new Error('storage disabled')
      items.delete(key)
    },
    getItem(key) {
      if (blocked) throw new Error('storage disabled')
      return items.get(key) ?? null
    },
  }
  Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, value })
  t.after(() =>
    descriptor
      ? Object.defineProperty(globalThis, 'sessionStorage', descriptor)
      : delete globalThis.sessionStorage,
  )
  return items
}

test('W08-035 W12-228 only bounded random change IDs survive a failed retirement in this tab', async (t) => {
  const items = tabStorage(t)
  const { reader, events } = setup(t, () => assert.fail('retired scrolls cannot be sent'))
  bindMutationReadiness(() => false)
  for (let i = 0; i < 40; i++) {
    reader.write({ ...scope, threadId: String(i) }, false, mark(i))
    await drain()
  }
  const rows = history.state.codexRcReadingPositions
  rows[0].change = 'a'.repeat(32) // opaqueId fallback without randomUUID
  const replace = history.replaceState
  history.replaceState = () => {
    throw new Error('throttled')
  }
  reader.revoke({ target: scope.target })
  assert.equal(items.size, 1)
  const changes = () => JSON.parse(items.get('codex-rc.retired-reading.v1'))
  assert.equal(changes().length, 32)
  assert.deepEqual(
    changes(),
    rows.map((item) => item.change),
  )
  rows[2].change = 'untrusted-location'
  reader.revoke({ target: scope.target })
  assert.deepEqual(
    changes(),
    rows.filter((_, i) => i !== 2).map((item) => item.change),
  )
  history.replaceState = replace
  bindMutationReadiness(() => true)
  reader.retry()
  await drain()
  assert.equal(items.size, 0)
  assert.deepEqual(events, [])
  assert.ok(history.state.codexRcReadingPositions.every((entry) => !entry.pending))
})

test('W12-228 blocked session storage keeps the current document protected', async (t) => {
  tabStorage(t, true)
  const { reader, events, pending } = setup(t, () => assert.fail('the retired change must stay local'))
  bindMutationReadiness(() => false)
  reader.write(scope, false, mark(1))
  await drain()
  assert.equal(pending(), true)
  const replace = history.replaceState
  history.replaceState = () => {
    throw new Error('throttled')
  }
  reader.revoke(scope)
  history.replaceState = replace
  bindMutationReadiness(() => true)
  reader.retry()
  await drain()
  assert.equal(pending(), false)
  assert.deepEqual(events, [])
})

for (const refusal of ['thread', 'reading', 'none']) {
  test('W12-228/233 the next epoch may adopt only a still-authorized scroll · ' + refusal, async (t) => {
    const { reader, events, pending } = setup(t, (n, method, body) =>
      method === 'GET'
        ? n === 1 && refusal === 'reading'
          ? Response.json({}, { status: 403 })
          : Response.json({ revision: 0, mark: null })
        : Response.json({ revision: 1, mark: body.mark }),
    )
    bindMutationReadiness(() => false)
    reader.write(scope, false, mark(1))
    await drain()
    assert.equal(pending(), true)
    bindMutationReadiness(() => true)
    const second = { ...scope, epoch: 'two' }
    if (refusal === 'thread') reader.revoke(second)
    if (refusal === 'reading') await reader.read(second, false, new AbortController().signal)
    assert.equal(pending(), refusal === 'none')
    const third = { ...scope, epoch: 'three' }
    await reader.read(third, false, new AbortController().signal)
    await drain()
    assert.deepEqual(
      events.filter(([method]) => method === 'PATCH'),
      refusal === 'none' ? [['PATCH', 0, 1]] : [],
    )
    if (refusal !== 'none') {
      reader.write(third, false, mark(3))
      await drain()
      assert.deepEqual(events.at(-1), ['PATCH', 0, 3])
    }
  })
}

test('W12-229 cross-epoch denials preserve unrelated accounts and archived locators', async (t) => {
  const { reader, events } = setup(t, () => assert.fail('retired scrolls cannot be sent'), {
    account: ({ epoch }) => (epoch === 'other' ? 'another-user' : 'account'),
  })
  bindMutationReadiness(() => false)
  reader.write(scope, false, mark(1))
  reader.write({ ...scope, threadId: 'other' }, true, mark(2))
  await drain()
  const flags = () => history.state.codexRcReadingPositions.map((row) => row.pending)
  reader.revoke({ ...scope, epoch: 'other' })
  assert.deepEqual(flags(), [true, true])
  reader.revoke({ ...scope, epoch: 'two' })
  assert.deepEqual(flags(), [true, false])
  assert.deepEqual(events, [])
})

test('W12-228/233 a late rejected opening read cannot retire a new epoch’s different scroll', async (t) => {
  const first = Promise.withResolvers()
  const { reader, pending } = setup(t, () => first.promise)
  const opening = reader.read(scope, false, new AbortController().signal)
  bindMutationReadiness(() => false)
  reader.write({ ...scope, epoch: 'two' }, false, mark(2))
  await drain()
  assert.equal(pending(), true)
  first.resolve(Response.json({}, { status: 403 }))
  await opening
  assert.equal(pending(), true)
})
