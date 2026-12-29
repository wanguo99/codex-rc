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
