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
