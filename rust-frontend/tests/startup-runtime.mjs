import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { createStartup } from '../src/application/runtime/startup.ts'
import { DeploymentIncompatible, probeDeployment } from '../src/adapters/deployment.ts'

test('two callers share preparation, abort timed out probes and publish only the accepted attempt', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const gates = [Promise.withResolvers(), Promise.withResolvers()]
  const calls = []
  const errors = []
  const mounts = []
  let preparations = 0
  const start = createStartup({
    prepare: async () => {
      preparations++
      return (deployment) => mounts.push(deployment)
    },
    probe: (signal) => gates[calls.push(signal) - 1].promise,
    unavailable: (error) => errors.push(error),
  })
  const result = start()
  assert.equal(start(), result)
  assert.equal(preparations, 1)
  assert.equal(calls.length, 1)
  t.mock.timers.tick(12000)
  assert.equal(calls[0].aborted, true)
  gates[0].resolve({ sshTerminal: true, messageLimits: { imageCount: 1 } })
  await setImmediate()
  assert.equal(errors.length, 1)
  assert.deepEqual(mounts, [])
  t.mock.timers.tick(499)
  assert.equal(calls.length, 1)
  t.mock.timers.tick(1)
  await setImmediate()
  assert.equal(calls.length, 2)
  assert.equal(calls[1].aborted, false)
  const accepted = { sshTerminal: false }
  gates[1].resolve(accepted)
  await result
  await start()
  assert.deepEqual(mounts, [accepted])
  assert.equal(calls[1].aborted, true)
  assert.equal(preparations, 1)
  assert.equal(calls.length, 2)
})

test('a failed UI import or mount does not re-probe or create a second app', async () => {
  for (const stage of ['import', 'mount']) {
    let probes = 0
    let preparations = 0
    const start = createStartup({
      prepare: async () => {
        preparations++
        if (stage === 'import') throw Error('fixture')
        return () => {
          throw Error('fixture')
        }
      },
      probe: async () => {
        probes++
        return { sshTerminal: false }
      },
      unavailable: assert.fail,
    })
    await assert.rejects(start(), /fixture/)
    await assert.rejects(start(), /fixture/)
    assert.deepEqual([preparations, probes], [1, 1])
  }
})

test('deployment and shared capability must agree and cannot be placeholders', async (t) => {
  let shared = true
  let stub
  const signal = new AbortController().signal
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const deployment = url === '/api/v2/deployment'
    assert.equal(options.signal, signal)
    assert.equal(options.cache, 'no-store')
    calls.push(options.credentials)
    return Response.json(
      deployment ? { apiVersion: 2, sshTerminal: true } : { authenticated: false, sharedLogin: shared },
      { headers: { 'X-RC-Stub': String(stub === (deployment ? 'deployment' : 'capability')) } },
    )
  })
  for (stub of ['deployment', 'capability']) {
    await assert.rejects(probeDeployment(signal), DeploymentIncompatible)
  }
  stub = null
  shared = false
  await assert.rejects(probeDeployment(signal), DeploymentIncompatible)
  shared = true
  assert.equal((await probeDeployment(signal)).sshTerminal, true)
  assert.deepEqual(calls, Array(4).fill(['same-origin', 'omit']).flat())
})

test('an interrupted capability body preserves the paired deployment deadline', async (t) => {
  const probe = new AbortController()
  const reading = Promise.withResolvers()
  const body = new ReadableStream({ pull: reading.resolve }, { highWaterMark: 0 })
  t.mock.method(globalThis, 'fetch', async (url, { signal }) => {
    assert.equal(signal, probe.signal)
    return url === '/api/v2/deployment'
      ? Response.json({ apiVersion: 2 })
      : new Response(body, { headers: { 'Content-Type': 'application/json' } })
  })
  const pending = probeDeployment(probe.signal)
  // Headers have arrived. Only response.json() can request the first chunk.
  const stream = await reading.promise
  const deadline = new DOMException('Probe deadline', 'TimeoutError')
  probe.abort(deadline)
  stream.error(new DOMException('Body interrupted', 'AbortError'))
  await assert.rejects(pending, (error) => error === deadline)
})

test('malformed JSON and an unrelated abort still indicate an incompatible deployment', async (t) => {
  const signal = new AbortController().signal
  const headers = { 'Content-Type': 'application/json' }
  let response = new Response('{', { headers })
  t.mock.method(globalThis, 'fetch', async (url) =>
    url === '/api/v2/deployment' ? Response.json({ apiVersion: 2 }) : response,
  )
  await assert.rejects(probeDeployment(signal), DeploymentIncompatible)
  const other = AbortSignal.abort()
  response = new Response(new ReadableStream({ start: (stream) => stream.error(other.reason) }), { headers })
  await assert.rejects(probeDeployment(signal), DeploymentIncompatible)
  assert.equal(signal.aborted, false)
})

test('a connection lost after the headers is retried as an outage before mounting', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const offline = new TypeError('Synthetic network failure')
  const invalid = new ReadableStream({ start: (stream) => stream.error(offline) })
  const attempts = []
  const errors = []
  const mounts = []
  t.mock.method(globalThis, 'fetch', async (url, { signal }) => {
    if (url === '/api/v2/deployment') {
      attempts.push(signal)
      if (attempts.length === 1)
        return new Response(invalid, { headers: { 'Content-Type': 'application/json' } })
      return Response.json({ apiVersion: 2, sshTerminal: true })
    }
    return Response.json({ authenticated: false, sharedLogin: true })
  })
  const start = createStartup({
    probe: probeDeployment,
    unavailable: (error) => errors.push(error),
    prepare: async () => (deployment) => mounts.push(deployment),
  })
  const ready = start()
  await setImmediate()
  assert.deepEqual(errors, [offline])
  assert.ok(attempts[0].aborted)
  assert.deepEqual(mounts, [])
  t.mock.timers.tick(499)
  await setImmediate()
  assert.equal(attempts.length, 1)
  t.mock.timers.tick(1)
  await ready
  assert.equal(attempts.length, 2)
  assert.deepEqual(
    mounts.map((deployment) => deployment.sshTerminal),
    [true],
  )
})
