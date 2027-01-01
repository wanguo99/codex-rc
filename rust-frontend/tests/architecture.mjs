import assert from 'node:assert/strict'
import { test } from 'node:test'
import { checkBudget, inspect } from '../scripts/check-architecture.mjs'

const scan = (files) => inspect(new Map(Object.entries(files)))

test('Vue script and template: aliased requests count separately, shadowed parameters do not', () => {
  const counts = scan({
    'adapters/http/client.ts': 'export const request = () => fetch("/")',
    'Dialog.vue': `<script setup lang="ts">
        import { request as send } from './adapters/http/client'
        const local = (send: () => void) => send()
        const run = () => send()
      </script>
      <template><button @click="send()">Run</button></template>`,
  })
  assert.deepEqual(counts, {
    'Dialog.vue :: concrete adapter adapters/http/client.ts': 1,
    'Dialog.vue :: imports request': 1,
    'Dialog.vue :: uses request': 2,
  })
  assert.throws(() => checkBudget(counts, { ...counts, 'Dialog.vue :: uses request': 1 }), /uses request/)
  assert.throws(() => checkBudget({ 'Elsewhere.vue :: uses request': 1 }, counts), /Elsewhere/)
  checkBudget({ 'Dialog.vue :: uses request': 1 }, counts)
})

test('implicit and explicit browser networking is restricted to transport adapters', () => {
  const counts = scan({
    'adapters/events.ts': 'new WebSocket(url)',
    'foo.ts': `fetch(url); window.fetch(url); globalThis['fetch'](url); navigator.sendBeacon(url)
      new WebSocket(url); new XMLHttpRequest(); new EventSource(url); const ws = WebSocket.OPEN`,
    'Widget.vue': '<template><button @click="fetch(url)"/></template>',
  })
  assert.deepEqual(counts, {
    'foo.ts :: network fetch': 3,
    'foo.ts :: network sendBeacon': 1,
    'foo.ts :: network WebSocket': 1,
    'foo.ts :: network XMLHttpRequest': 1,
    'foo.ts :: network EventSource': 1,
    'Widget.vue :: network fetch': 1,
  })
})

test('type dependencies cross layers but do not cause runtime cycles', () => {
  const counts = scan({
    'domain/session.ts': `import type { components } from '../generated-api-v2'
      import type { Ref } from 'vue'
      type Data=import('../ports/read').Data
      const seconds=data.map((window) => window.seconds)
      const dark=window.matchMedia("dark")
      const stored=localStorage.getItem('mode')`,
    'generated-api-v2.ts': '',
    'ports/read.ts': "import { type Session } from '../domain/session'",
    'adapters/http.ts': "export type { Row } from '../workspace/row'",
    'workspace/row.ts': 'export type Row = string',
  })
  assert.deepEqual(counts, {
    'domain/session.ts :: domain dependency generated-api-v2.ts': 1,
    'domain/session.ts :: domain imports Vue': 1,
    'domain/session.ts :: domain dependency ports/read.ts': 1,
    'domain/session.ts :: browser window': 1,
    'domain/session.ts :: browser localStorage': 1,
    'adapters/http.ts :: adapter dependency workspace/row.ts': 1,
  })
})

test('feature boundaries cover public barrels, nested private paths and lazy imports', () => {
  const counts = scan({
    'features/chat/index.ts': "export { default as Chat } from './Chat.vue'",
    'features/chat/Chat.vue': '<template><div/></template>',
    'features/input/index.ts': `import { Chat } from '../chat'
      export const load = () => import('../chat/Chat.vue?x')
      export type { Internal } from '@/features/chat/Chat.vue'`,
    'application/query.ts': "import { Chat } from '../features/chat/index'",
    'shared/ui.ts': "import '../application/query'",
  })
  assert.deepEqual(counts, {
    'features/input/index.ts :: private feature import features/chat/Chat.vue': 2,
    'application/query.ts :: upward dependency features/chat/index.ts': 1,
    'shared/ui.ts :: upward dependency application/query.ts': 1,
  })
})

test('cycles include side effects, SFCs, lazy imports and re-exports', () => {
  assert.throws(
    () =>
      scan({
        'a.ts': "import './Screen.vue'",
        'Screen.vue': "<script setup>const load=()=>import('./b')</script>",
        'b.ts': "export * from './a'",
      }),
    /Runtime cycle: a.ts -> Screen.vue -> b.ts -> a.ts/,
  )
  assert.deepEqual(
    scan({
      'a.ts': "import type { Data } from './b'",
      'b.ts': "export { type A } from './a'",
    }),
    {},
  )
})

test('unknown local dependencies and indirect HTTP imports cannot bypass the guard', () => {
  assert.throws(() => scan({ 'a.ts': "import './missing'" }), /unresolved local module/)
  assert.deepEqual(
    scan({
      'adapters/http/client.ts': 'export function request() {}',
      'other.ts': "import * as api from './adapters/http/client'; const load=()=>import(path)",
    }),
    {
      'other.ts :: concrete adapter adapters/http/client.ts': 1,
      'other.ts :: indirect HTTP import': 1,
      'other.ts :: unresolved dynamic import': 1,
    },
  )
})

test('only the app root may wire a transport adapter into a view', () => {
  const counts = scan({
    'adapters/v2/workspace.ts': 'export const request = () => fetch("/")',
    'app/RcApp.vue': "<script setup>import { request } from '../adapters/v2/workspace'</script>",
    'workspace/View.vue': "<script setup>import { request } from '../adapters/v2/workspace'</script>",
    'domain/data.ts': "const data=globalThis.localStorage.getItem('state')",
  })
  assert.deepEqual(counts, {
    'workspace/View.vue :: concrete adapter adapters/v2/workspace.ts': 1,
    'domain/data.ts :: browser localStorage': 1,
  })
})

test('direct calls to the HTTP client count even outside views', () => {
  const counts = scan({
    'adapters/http/client.ts': 'export const request = () => fetch("/")',
    'panel.ts': "import { request as call } from './adapters/http/client'\ncall()",
    'auth/load.ts': "import { request } from '../adapters/http/client'\nrequest()",
  })
  assert.deepEqual(counts, {
    'panel.ts :: concrete adapter adapters/http/client.ts': 1,
    'panel.ts :: imports request': 1,
    'panel.ts :: uses request': 1,
    'auth/load.ts :: upward dependency adapters/http/client.ts': 1,
    'auth/load.ts :: imports request': 1,
    'auth/load.ts :: uses request': 1,
  })
})

test('the removed facades cannot reintroduce a transport, even under the former API entry', () => {
  for (const file of ['types.ts', 'adapters/apiV2.ts', 'adapters/ports.ts', 'workspace/readFailure.ts']) {
    assert.deepEqual(scan({ [file]: '' }), { [file + ' :: retired entry']: 1 })
  }
  assert.deepEqual(scan({ 'api.ts': 'fetch("/")' }), {
    'api.ts :: retired entry': 1,
    'api.ts :: network fetch': 1,
  })
})

test('only the schema adapter names generated DTOs and only composition imports concrete adapters', () => {
  const counts = scan({
    'generated-api-v2.ts': '',
    'adapters/v2/schema.ts': "export type { components } from '../../generated-api-v2'",
    'adapters/v2/usage.ts': "import type { components } from '../../generated-api-v2'",
    'adapters/deployment.ts': '',
    'adapters/terminal.ts': '',
    'app/SessionWorkspace.ts': "export { transport } from '../adapters/terminal'",
    'app/useManagement.ts': "import '../adapters/v2/usage'",
    'workspace/usage.ts': "import type { Usage } from '../adapters/v2/usage'",
    'startApp.ts': "import './adapters/deployment'; import './adapters/v2/usage'",
    'legacy.ts': "type Client = import('./adapters/terminal').Client",
  })
  assert.deepEqual(counts, {
    'adapters/v2/usage.ts :: generated DTO': 1,
    'workspace/usage.ts :: concrete adapter adapters/v2/usage.ts': 1,
    'startApp.ts :: concrete adapter adapters/v2/usage.ts': 1,
    'legacy.ts :: concrete adapter adapters/terminal.ts': 1,
  })
})

test('the CI architecture check rejects pure type cycles and mixed SFC cycles', () => {
  const audit = (files) => inspect(new Map(Object.entries(files)), { checkTypeCycles: true })
  assert.throws(
    () =>
      audit({
        'a.ts': "import type { Data } from './b'",
        'b.ts': "export { type A } from './a'",
      }),
    /Type dependency cycle: a.ts -> b.ts -> a.ts/,
  )
  assert.throws(
    () =>
      audit({
        'Screen.vue': "<script setup>import { edit } from './edit'</script>",
        'edit.ts': "export type Dialog = import('./Screen.vue').Dialog",
      }),
    /Type dependency cycle: Screen.vue -> edit.ts -> Screen.vue/,
  )
  assert.throws(
    () =>
      audit({
        'a.ts': "import './b'",
        'b.ts': "export * from './a'",
      }),
    /Runtime cycle: a.ts -> b.ts -> a.ts/,
  )
  assert.deepEqual(
    audit({
      'usage.ts': "export type Quota = 'ready' | 'waiting'",
      'command.ts': "type Control = import('./usage').Quota",
    }),
    {},
  )
})
