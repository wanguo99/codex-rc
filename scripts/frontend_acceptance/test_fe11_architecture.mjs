import assert from 'node:assert/strict'
import test from 'node:test'
import { inspect } from '../../frontend/scripts/check-architecture.mjs'
import { inspectPaths } from './fe11_architecture.mjs'

const files = (source) => new Map(Object.entries(source))

function rejected(source, message) {
  const graph = files(source)
  assert.deepEqual(inspect(graph, { checkTypeCycles: true }), {})
  assert.throws(() => inspectPaths(graph), message)
}

test('a root barrel cannot forward an app binding to application code', () => {
  rejected(
    {
      'application/read.ts': "import { panel } from '../bridge'",
      'bridge.ts': "export { panel } from './app/panel'",
      'app/panel.ts': 'export const panel = 1',
    },
    /upward dependency app\/panel.ts via application\/read.ts -> bridge.ts -> app\/panel.ts/,
  )
})

test('type-only aliases, queries, namespace barrels and nested paths are transparent', () => {
  for (const entry of ["import type { Panel } from '@/bridge.js'", "type T = import('../bridge').Panel"]) {
    rejected(
      {
        'application/read.ts': entry,
        'bridge.ts': "export type * from '/src/utils/relay'",
        'utils/relay/index.ts': "export * as Panel from '../../workspace/view?lang=ts'",
        'workspace/view.ts': 'export type Data = string',
      },
      /via application\/read.ts -> bridge.ts -> utils\/relay\/index.ts -> workspace\/view.ts/,
    )
  }
})

test('a permitted intermediate layer must not hide a forbidden dependency', () => {
  rejected(
    {
      'shared/use.ts': "import '../auth/session'",
      'auth/session.ts': "export * from '../application/read'",
      'application/read.ts': 'export const read = 1',
    },
    /via shared\/use.ts -> auth\/session.ts -> application\/read.ts/,
  )
})

test('Vue scripts, templates, external scripts and lazy imports share the same rules', () => {
  for (const widget of [
    '<script setup>const load = () => import(`../../bridge`)</script>',
    '<script src="../../bridge.ts"></script>',
    '<template><button @click="import(\'../../bridge\')">open</button></template>',
  ]) {
    rejected(
      {
        'features/chat/Widget.vue': widget,
        'bridge.ts': "import './app/screen'",
        'app/screen.ts': '',
      },
      /via features\/chat\/Widget.vue -> bridge.ts -> app\/screen.ts/,
    )
  }
})

test('adapter imports may not lead through shared modules to Vue components', () => {
  rejected(
    {
      'adapters/log.ts': "import '../shared/format'",
      'shared/format.ts': "import './Widget.vue'",
      'shared/Widget.vue': '<template><p/></template>',
    },
    /adapter dependency shared\/Widget.vue via adapters\/log.ts -> shared\/format.ts -> shared\/Widget.vue/,
  )
})

test('feature public APIs are valid for other features, including through a barrel', () => {
  const publicApi = {
    'bridge.ts': "export * from './features/chat'",
    'features/chat/index.ts': "export { default as Chat } from './Chat.vue'",
    'features/chat/Chat.vue': '<template><p/></template>',
  }
  assert.equal(inspectPaths(files({ ...publicApi, 'features/send/launch.ts': "import '../../bridge'" })), 1)
  rejected(
    { ...publicApi, 'application/launch.ts': "import '../bridge'" },
    /upward dependency features\/chat\/index.ts/,
  )
})

test('existing composition, generated types, bootstrap and inert text are allowed', () => {
  assert.doesNotThrow(() =>
    inspectPaths(
      files({
        'main.ts': "import './startApp'",
        'startApp.ts': "import './adapters/deployment'",
        'adapters/deployment.ts': '',
        'adapters/v2/schema.ts': "export type { components } from '../../generated-api-v2'",
        'generated-api-v2.ts': '',
        'app/RcApp.vue': "<script setup>import '../adapters/v2/schema'</script>",
        'app/SessionWorkspace.ts': "export * from '../adapters/v2/schema'",
        'app/useManagement.ts': "import '../adapters/v2/schema'",
        'application/format.ts': "const sample = /import('..\\/bridge')/; // import('../bridge')",
        'bridge.ts': "export * from './app/useManagement'",
      }),
    ),
  )
})

test('existing direct checks and runtime and type cycles still fail', () => {
  assert.throws(
    () => inspectPaths(files({ 'application/read.ts': "import '../app/panel'", 'app/panel.ts': '' })),
    /upward dependency app\/panel.ts/,
  )
  assert.throws(
    () => inspectPaths(files({ 'a.ts': "import('./b')", 'b.ts': "export * from './a'" })),
    /Runtime cycle/,
  )
  assert.throws(
    () => inspectPaths(files({ 'a.ts': "export type * from './b'", 'b.ts': "import './a'" })),
    /Type dependency cycle/,
  )
  assert.throws(() => inspectPaths(files({ 'a.ts': 'import(path)' })), /unresolved dynamic import/)
})
