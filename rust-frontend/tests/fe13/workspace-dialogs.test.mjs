import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { effectScope, nextTick, ref } from 'vue'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  appType: 'custom',
  server: { middlewareMode: true, watch: null, ws: false },
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useDialogLoader } = await vite.ssrLoadModule('/src/shared/ui/dialogLoader.ts')

const flush = async () => {
  await nextTick()
  await new Promise((resolve) => setImmediate(resolve))
}
function harness(t, initial = null) {
  const scope = effectScope()
  t.after(() => scope.stop())
  const intent = ref(initial)
  const loads = []
  const events = []
  const component = scope.run(() =>
    useDialogLoader(
      () => intent.value,
      () => {
        const call = Promise.withResolvers()
        loads.push(call)
        return call.promise
      },
      () => {
        events.push(['close', intent.value])
        intent.value = null
      },
      (message) => events.push(['error', message]),
      (module) => events.push(['ready', module.default.name]),
    ),
  )
  return { intent, loads, events, component, scope }
}

test('a replaced dialog intent cannot cancel its successor, including a same-tick reopen', async (t) => {
  const { intent, loads, events, component } = harness(t)
  intent.value = 'first'
  await flush()
  assert.equal(loads.length, 1)
  intent.value = null
  intent.value = 'first'
  loads[0].reject(new Error('retired'))
  await flush()
  assert.deepEqual(events, [])
  assert.equal(loads.length, 2)
  intent.value = 'second'
  loads[1].resolve({ default: { name: 'old' } })
  await flush()
  assert.equal(component.value, undefined)
  assert.deepEqual(events, [])
  assert.equal(loads.length, 3)
  loads[2].resolve({ default: { name: 'current' } })
  await flush()
  assert.equal(component.value.name, 'current')
  assert.deepEqual(events, [['ready', 'current']])
  intent.value = null
  await flush()
  intent.value = 'third'
  await flush()
  assert.equal(loads.length, 3)
})

test('a mounted opening is observed and a failure closes just that intent once', async (t) => {
  const { intent, loads, events } = harness(t, 'initial')
  await flush()
  assert.equal(loads.length, 1)
  loads[0].reject(new Error('unavailable'))
  await flush()
  assert.equal(intent.value, null)
  assert.deepEqual(events, [
    ['close', 'initial'],
    ['error', '会话操作加载失败，请刷新页面后重试。'],
  ])
})

for (const mode of ['cancel', 'dispose']) {
  for (const outcome of ['resolve', 'reject']) {
    test('no stale publication on ' + mode + ' then ' + outcome, async (t) => {
      const { intent, loads, events, component, scope } = harness(t)
      intent.value = { target: 'demo', request: 'a' }
      await flush()
      if (mode === 'cancel') intent.value = null
      else scope.stop()
      if (outcome === 'resolve') loads[0].resolve({ default: { name: 'retired' } })
      else loads[0].reject(new Error('retired'))
      await flush()
      assert.deepEqual(events, [])
      assert.equal(component.value, undefined)
    })
  }
}
