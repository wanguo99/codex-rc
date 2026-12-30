import assert from 'node:assert/strict'
import test from 'node:test'
import { checkDestination, observeUpload } from './upload-observer.mjs'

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
          return cwd
        },
        async uploadProjectFile() {
          wire.push('POST ' + file.name)
          if (wait === 'receipt') await gate.promise
          return file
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
      const read = { name: 'readProjectDirectory', cwd }
      const expected = [read, { name: 'uploadProjectFile', receipt: [file.name, 3, file.name, 3] }, read]
      await port.readCommandControl(scope)
      checkDestination(calls, wire, [])
      assert.throws(() => checkDestination(calls, wire, [read]), assert.AssertionError)
      const first = port.readProjectDirectory(scope)
      if (wait !== 'directory') await first
      const write = port.uploadProjectFile(scope, file)
      if (wait !== 'receipt') await write
      const second = port.readProjectDirectory(scope)
      gate.resolve()
      await Promise.all([first, write, second])
      assert.deepEqual(wire, ['GET', 'GET', 'POST first.txt', 'GET'])
      if (wait === 'neither') {
        checkDestination(calls, wire, expected)
        assert.throws(() => checkDestination(calls, wire.slice(1), expected), assert.AssertionError)
        assert.throws(() => checkDestination(calls, [...wire, 'GET'], expected), assert.AssertionError)
      } else assert.throws(() => checkDestination(calls, wire, expected), assert.AssertionError)
    },
  )
}
