import assert from 'node:assert/strict'
import test from 'node:test'
import { checkDestination, checkExpiryOwner, observeUpload } from './upload-observer.mjs'

const version = 'a'.repeat(64)
const changed = 'b'.repeat(64)

for (const late of [false, true]) {
  test('INT-067: attribute the actual 401 to ' + (late ? 'H101' : 'H086'), () => {
    const scope = ['east', 'epoch', 'same']
    const cwd = '/fixture/project'
    const refresh = { name: 'readCommandControl', scope, cwd }
    const directory = { name: 'readProjectDirectory', scope, start: 1, end: 2 }
    const failure = { error: 'expired', errorStatus: 401 }
    const calls = late
      ? [
          refresh,
          { ...directory, cwd, version, aborted: false },
          { name: 'uploadProjectFile', scope, start: 3, end: 4, version, ...failure },
        ]
      : [refresh, { ...directory, ...failure }]
    const reads = [200, late ? 200 : 401]
    const verify = (items, wire = reads) => checkExpiryOwner(items, wire, scope, cwd, late)
    assert.equal(verify(calls), 1)
    assert.throws(() => verify(calls, reads.slice(1)), assert.AssertionError)
    assert.throws(() => verify(calls, [...reads, 200]), assert.AssertionError)
    const rejected = [...calls.slice(0, -1), { ...calls.at(-1), errorStatus: 409 }]
    assert.throws(() => verify(rejected), assert.AssertionError)
    assert.throws(() => verify([{ ...refresh, ...failure }, ...rejected.slice(1)]), assert.AssertionError)
    assert.throws(() => verify([{ ...refresh, cwd: undefined }, ...calls.slice(1)]), assert.AssertionError)
    if (late) {
      const [, read, upload] = calls
      assert.throws(() => verify([refresh, read, { ...upload, version: changed }]), assert.AssertionError)
      assert.throws(
        () => verify([refresh, { ...read, version: undefined }, { ...upload, version: undefined }]),
        assert.AssertionError,
      )
    }
  })
}

for (const wait of ['neither', 'directory', 'receipt']) {
  test(
    'INT-056: check H086 and H101 completion even with identical requests · pending ' + wait,
    async (t) => {
      const wire = []
      const gate = Promise.withResolvers()
      const scope = { target: 'east', epoch: 'east-epoch', threadId: 'shared' }
      const file = { name: 'first.txt', size: 3 }
      const cwd = '/fixture/project'
      const port = {
        async readCommandControl() {
          wire.push('GET')
          return { thread: { cwd } }
        },
        async readProjectDirectory() {
          wire.push('GET')
          if (wait === 'directory') await gate.promise
          return { cwd, version }
        },
        async uploadProjectFile() {
          wire.push('POST ' + file.name)
          if (wait === 'receipt') await gate.promise
          return { ...file, projectDirectoryVersion: version }
        },
      }
      for (const [key, value] of Object.entries({
        window: {},
        document: { querySelector: () => ({ _vnode: { props: { adapter: port } } }) },
        XMLHttpRequest: class {
          send() {}
        },
      })) {
        const previous = Object.getOwnPropertyDescriptor(globalThis, key)
        Object.defineProperty(globalThis, key, { configurable: true, value })
        t.after(() => (previous ? Object.defineProperty(globalThis, key, previous) : delete globalThis[key]))
      }
      observeUpload(false)
      const { calls } = window.destination
      const read = { name: 'readProjectDirectory', cwd, version }
      const upload = {
        name: 'uploadProjectFile',
        file: [file.name, file.size],
        version,
        receipt: [file.name, file.size, version],
      }
      const expected = [read, upload, read]
      await port.readCommandControl(scope)
      checkDestination(calls, wire, [])
      assert.throws(() => checkDestination(calls, wire, [read]), assert.AssertionError)
      const { signal } = new AbortController()
      const first = port.readProjectDirectory(scope, signal)
      if (wait !== 'directory') await first
      const write = port.uploadProjectFile(scope, file, version, signal, () => {})
      if (wait !== 'receipt') await write
      const second = port.readProjectDirectory(scope, signal)
      gate.resolve()
      await Promise.all([first, write, second])
      assert.deepEqual(wire, ['GET', 'GET', 'POST first.txt', 'GET'])
      if (wait === 'neither') {
        checkDestination(calls, wire, expected)
        assert.throws(() => checkDestination(calls, wire.slice(1), expected), assert.AssertionError)
        assert.throws(() => checkDestination(calls, [...wire, 'GET'], expected), assert.AssertionError)
        for (const altered of [
          [{ ...read, version: changed }, upload, read],
          [read, { ...upload, version: changed }, read],
          [read, { ...upload, receipt: [file.name, file.size, changed] }, read],
        ])
          assert.throws(() => checkDestination(calls, wire, altered), assert.AssertionError)
      } else assert.throws(() => checkDestination(calls, wire, expected), assert.AssertionError)
    },
  )
}
