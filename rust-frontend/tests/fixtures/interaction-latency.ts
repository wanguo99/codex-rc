import { createApp, h, ref } from 'vue'
import { identityPort } from '../../src/adapters/v2/identity'
import { ApiV2Adapter } from '../../src/adapters/v2/workspace'
import { type SessionRef } from '../../src/domain/scope'
import type { OperationState } from '../../src/domain/operation'
import { InteractionDock } from '../../src/features/interactions'
import { useCommands } from '../../src/application/commands'
import type { RequestSource } from '../../src/domain/interactionWindows'
import '../../src/style.css'
import '../../src/shared/styles/theme.css'
import '../../src/workspace-ui.css'
import { createSessionCoordinator } from '../../src/auth/sessionCoordinator'
import { ApiError, bindSessionDevice, bindMutationReadiness, request } from '../../src/adapters/http/client'

const adapter = new ApiV2Adapter()
const auth = createSessionCoordinator(identityPort, bindSessionDevice)
const identity = (await auth.restore(AbortSignal.timeout(10000)))!.identity!
const scope = { target: 'fixture', epoch: 'epoch', threadId: 'thread' }
const sources = ref<RequestSource[]>([])
const source = { scope, title: 'fixture', environment: 'east', keys: ['request'], revision: 1 }
const selected = ref<SessionRef | null>(null)
const archived = ref(false)
const writeReady = (signal?: AbortSignal) => auth.canWrite(identity, signal)
bindMutationReadiness(writeReady)
createApp({
  setup() {
    const response = ref<OperationState>()
    const commands = useCommands(
      adapter,
      identity,
      selected,
      archived,
      writeReady,
      (signal) => auth.isCurrent(identity, signal),
      () => {},
      () => {},
    )
    return () =>
      h(InteractionDock, {
        sources: sources.value,
        status: () => (sources.value.length ? 'ready' : 'done'),
        async read(ref, signal, current) {
          const view = await adapter.readInteractions(ref, signal)
          const blocked = await commands.inspectInteractions(ref, view.operations, signal, current)
          return { ...view, complete: !view.pendingUncertain, blocked }
        },
        async respond(scope, request, answer, current) {
          const result = await commands.respond(
            scope,
            request,
            answer,
            current,
            () => (response.value = 'unknown'),
          )
          response.value = result.state
          return result
        },
        responseState: () => response.value,
        automatic: () => true,
        canNotify: () => true,
        busy: commands.busy.value,
      })
  },
}).mount('#app')
Object.assign(window, {
  fixture: {
    start: () => (sources.value = [source]),
    finish: () => (sources.value = []),
    degrade: auth.degrade,
    async blockedWrite(cancel = false) {
      try {
        const ctl = new AbortController()
        if (cancel) ctl.abort()
        await request('/api/v2/prompts', { revision: 0, items: [] }, 'PUT', ctl.signal)
        throw new Error('Unexpected write')
      } catch (error) {
        return error instanceof ApiError ? error.code : null
      }
    },
  },
})
