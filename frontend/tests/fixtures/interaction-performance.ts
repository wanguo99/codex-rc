import { createApp, h, ref } from 'vue'
import InteractionDock from '../../src/InteractionDock.vue'
import InteractionCenter from '../../src/workspace/InteractionCenter.vue'
import type { Pending } from '../../src/domain/session'
import type { SessionRef } from '../../src/domain/scope'
import type { RequestSource, RequestWindowSnapshot } from '../../src/interactionWindows'
import '../../src/style.css'
import '../../src/theme.css'
import '../../src/workspace-ui.css'

const payload = ('fixture long synthetic approval text '.repeat(55) + '\n').repeat(110)
const requests: Pending[] = [
  {
    key: 'command',
    contextVersion: 'a'.repeat(64),
    method: 'item/commandExecution/requestApproval',
    title: 'fixture command',
    reason: '',
    command: payload,
    cwd: '/fixture',
    submitted: false,
    options: ['accept', 'decline'],
  },
  {
    key: 'files',
    contextVersion: 'b'.repeat(64),
    method: 'item/fileChange/requestApproval',
    title: 'fixture files',
    reason: '',
    fileChanges: payload.slice(0, 90_000),
    diff: 'fixture diff\n' + payload.slice(0, 140_000),
    submitted: false,
    options: ['accept', 'decline'],
  },
  {
    key: 'question',
    contextVersion: 'c'.repeat(64),
    method: 'item/tool/requestUserInput',
    title: 'fixture question',
    reason: '',
    submitted: false,
    options: [],
    questions: [{ id: 'q', header: 'fixture', question: 'fixture question', isOther: true }],
  },
]
const sources = ref<RequestSource[]>([])
const revision = ref(0)
const statusValue = ref<'ready' | 'waiting'>('ready')
const count = { reads: 0, responses: 0 }
const all = requests.map((request, i) => ({
  scope: { target: 't' + i, epoch: 'fixture-epoch', threadId: 'thread' + i },
  title: 'fixture ' + i,
  environment: 'fixture',
  keys: [request.key],
  revision: 0,
}))
const status = () => {
  void revision.value
  return statusValue.value
}
const read = async (scope: SessionRef): Promise<RequestWindowSnapshot> => {
  count.reads++
  const pending = [structuredClone(requests[Number(scope.target.slice(1))])]
  return {
    pending,
    needsAttention: true,
    permitted: true,
    messagePermitted: true,
    complete: true,
    blocked: false,
  }
}
const inlineMode = new URLSearchParams(location.search).has('inline')
const singleMode = new URLSearchParams(location.search).has('single')
const shortCommand = 'fixture short command with full exact context'
const short: Pending = {
  key: 'short',
  contextVersion: 'd'.repeat(64),
  method: 'item/commandExecution/requestApproval',
  title: 'fixture short approval',
  reason: 'fixture short reason',
  command: shortCommand,
  submitted: false,
  options: ['accept', 'decline'],
}
const inlineKeys = ['question', 'short']
async function readInline(): Promise<RequestWindowSnapshot> {
  count.reads++
  return {
    needsAttention: true,
    complete: true,
    blocked: false,
    permitted: true,
    messagePermitted: true,
    pending: structuredClone([requests[2], short]),
  }
}
const responseState = () => undefined
const respond = async () => {
  count.responses++
  throw new Error('Synthetic fixture must not submit responses')
}
createApp({
  setup() {
    return () =>
      h(
        'main',
        {
          class: 'chat',
          style: 'position:relative;height:100dvh;width:100%;display:flex;flex-direction:column',
        },
        [
          h(
            'div',
            { class: 'transcript', style: 'flex:1;overflow:auto' },
            Array.from({ length: 200 }, (_, i) =>
              h('p', { key: i }, 'fixture message ' + i + ' ' + (i === 199 ? revision.value : '')),
            ),
          ),
          h('div', { class: 'composer', style: 'flex:none' }, [
            h('div', { class: 'composer-input' }, [
              h('textarea', { 'aria-label': 'fixture composer', rows: 3 }),
            ]),
          ]),
          inlineMode
            ? sources.value.length &&
              h(InteractionCenter, {
                scope: all[2].scope,
                title: 'fixture inline',
                environment: 'fixture',
                revision: revision.value,
                pendingKeys: inlineKeys,
                complete: statusValue.value === 'ready',
                connected: statusValue.value === 'ready',
                busy: false,
                read: readInline,
                responseState,
                respond,
              })
            : h(InteractionDock, {
                sources: sources.value,
                status,
                read,
                respond,
                responseState,
                automatic: true,
                busy: false,
                hostClass: 'fixture-host',
                manualTitle: 'fixture',
                closeLabel: 'close fixture',
              }),
        ],
      )
  },
}).mount('#app')
Object.assign(window, {
  fixture: {
    start: () => {
      sources.value = singleMode ? [all[0]] : all
    },
    tick: () => {
      revision.value++
      sources.value = sources.value.map((source) => ({ ...source, revision: revision.value }))
    },
    setWaiting: (waiting: boolean) => {
      statusValue.value = waiting ? 'waiting' : 'ready'
    },
    count,
    payload,
    shortCommand,
  },
})
