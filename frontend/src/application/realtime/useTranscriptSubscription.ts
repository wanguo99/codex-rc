import { computed, ref, watch, type Ref } from 'vue'
import { sessionRefKey, type SessionRef } from '../../domain/scope'
import type { LiveActivity, LiveCollaboration, LiveTranscript } from '../../domain/liveTranscript'
import type { WorkspaceEvents } from '../../ports/realtime'

type Transcript = {
  selected: Readonly<Ref<SessionRef | null>>
  archived: Readonly<Ref<boolean>>
  held?: Readonly<Ref<boolean>>
  visible(): boolean
  acceptLive(frame: LiveTranscript): boolean
  clearLive(): void
  syncMode(scope: SessionRef, hint: LiveCollaboration): void
}

// A phone returning to the list keeps the workbench connected, but neither
// text nor execution details may follow the now hidden conversation.
export function useTranscriptSubscription(view: Transcript) {
  const executionSessions = ref(new Set<string>())
  const liveActivity = ref<LiveActivity | null>(null)
  let select: WorkspaceEvents['selectTranscript'] | undefined
  const selectedKey = computed(() => (view.selected.value ? sessionRefKey(view.selected.value) : ''))
  const showExecution = computed(() => !view.archived.value && executionSessions.value.has(selectedKey.value))
  const visibleKey = computed(() =>
    view.visible() && !view.archived.value && !view.held?.value ? selectedKey.value : '',
  )
  function toggleExecution() {
    const key = selectedKey.value
    if (!key || view.archived.value) return
    if (showExecution.value) executionSessions.value.delete(key)
    else executionSessions.value.add(key)
  }
  function clearActivity() {
    liveActivity.value = null
  }
  function sync(force = false) {
    const scope = visibleKey.value ? view.selected.value : null
    clearActivity()
    select?.(scope, !!scope && showExecution.value, force)
  }
  // Retire the wire subscription before the old first frame can arrive.
  // Reopening the same key in this tick still creates a new selection.
  if (view.held)
    watch(
      view.held,
      (held) => {
        if (held) sync()
      },
      { flush: 'sync' },
    )
  watch([visibleKey, showExecution, view.selected], () => sync())
  function receive(event: LiveTranscript) {
    if (!select || sessionRefKey(event.scope) !== visibleKey.value) return
    if (event.collaboration) view.syncMode(event.scope, event.collaboration)
    if (showExecution.value && event.activity !== undefined) liveActivity.value = event.activity
    if (!event.reset && !event.turns.length) return
    if (!view.acceptLive(event)) {
      view.clearLive()
      sync(true)
    }
  }
  function attach(subscribe?: WorkspaceEvents['selectTranscript']) {
    select = subscribe
    sync()
  }
  return { attach, receive, liveActivity, clearActivity, showExecution, toggleExecution }
}
