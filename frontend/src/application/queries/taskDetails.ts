import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import type { TaskReadPort } from '../../ports/tasks'
import type { SessionRef } from '../../domain/scope'
import type {
  GoalChange,
  HistoryPage,
  PlanProposal,
  SessionDetails,
  TaskSection,
  ThreadSummary,
} from '../../domain/session'
import { mergePages } from '../../domain/liveTranscript'

type Agent = SessionDetails['children'][number]
interface Reader {
  adapter: TaskReadPort
  scope: SessionRef
  thread: ThreadSummary
  preview?: boolean
  current: (signal: AbortSignal) => boolean
}
interface Options {
  change: Ref<GoalChange['change'] | undefined>
  draft: Ref<PlanProposal | undefined>
  review: Ref<string>
  writing: Ref<string>
  accepted: (result: SessionDetails, prior: SessionDetails['goal'] | undefined) => void
  reset: () => void
  restored: string
  temporary: (error: unknown) => boolean
}

export function useTaskDetails(props: Reader, section: Ref<TaskSection>, options: Options) {
  const { change, draft, review, writing } = options
  const readable = computed(() => props.thread.attached || section.value === 'plan')
  const data = ref<SessionDetails>()
  const child = ref<Agent>()
  const history = ref<HistoryPage>()
  const busy = ref(false)
  // Read and action failures can have identical messages. Only a successful
  // read can retire its own alert without acknowledging a separate action.
  const failure = ref<{ text: string; read?: boolean }>()
  const error = computed({
    get: () => failure.value?.text ?? '',
    set: (text: string) => {
      failure.value = { text }
    },
  })
  const goalRevision = ref(0)
  const goalStale = computed(
    () =>
      section.value === 'goal' &&
      props.thread.attached &&
      goalRevision.value !== (props.thread.goalRevision ?? 0),
  )
  const lifetime = new AbortController()
  const visible = ref(document.visibilityState === 'visible')
  const usagePending = ref(false)
  const canRefresh = computed(
    () =>
      visible.value && props.thread.attached && !change.value && !draft.value && !review.value && !busy.value,
  )
  function recheckUsage() {
    visible.value = document.visibilityState === 'visible'
    // The first read may still be in flight, or a peer may have resumed a
    // paused goal while this page was away. Remember the invalidation now.
    if (visible.value && section.value === 'goal' && props.thread.attached) usagePending.value = true
  }
  document.addEventListener('visibilitychange', recheckUsage, { signal: lifetime.signal })
  window.addEventListener(options.restored, recheckUsage, { signal: lifetime.signal })
  watch(
    () => props.thread.activeTurnId,
    (_, prior) => {
      if (prior && (!data.value || data.value.goal?.status === 'active')) recheckUsage()
    },
  )
  let request: AbortController | undefined
  watch(change, (editing) => {
    // A quiet read does not lock the editor. Its late result (even an error)
    // must not replace a draft started while that read was in flight.
    if (editing && !busy.value && request) {
      request.abort()
      usagePending.value = true
    }
  })
  onBeforeUnmount(() => {
    request?.abort()
    lifetime.abort()
  })
  function valid(signal = lifetime.signal) {
    return !signal.aborted && !lifetime.signal.aborted && props.current(signal)
  }
  async function read(cursor: string | null = null, quiet = false) {
    // Keep the header stable during a swipe. A preview never queries the
    // thread, even if a revision arrives while the finger is still down.
    if (props.preview || !readable.value) return
    request?.abort()
    request = new AbortController()
    const { signal } = request
    const agent = child.value
    if (!quiet) {
      busy.value = true
      error.value = ''
    }
    usagePending.value = false
    try {
      if (!valid(signal)) return
      if (!agent) {
        // A newer event during this read still needs checking, even if the read
        // lost a race with the native goal update and returned a conflict.
        if (section.value === 'goal') goalRevision.value = props.thread.goalRevision ?? 0
        const result = await props.adapter.readSessionDetails(props.scope, signal, section.value)
        if (!valid(signal)) return
        if (quiet && (!canRefresh.value || goalStale.value || !result.hasGoals)) return
        if (failure.value?.read) failure.value = undefined
        const prior = data.value?.goal
        data.value = result
        options.accepted(result, prior)
      } else {
        const result = await props.adapter.readChildTranscript(props.scope, agent.id, cursor, signal)
        if (!valid(signal)) return
        if (cursor && cursor === result.nextCursor) throw new Error('历史分页未推进。')
        history.value =
          cursor && history.value
            ? { ...result, turns: mergePages(result.turns, history.value.turns) }
            : result
      }
    } catch (e) {
      if (valid(signal)) {
        const temporary = options.temporary(e)
        if (quiet && temporary) return
        // Only retain pages for the same scoped child on a temporary read failure.
        // A changed scope, access denial or malformed reply must clear the view.
        if (!agent || !temporary) data.value = history.value = undefined
        if (!temporary) options.reset()
        failure.value = { read: true, text: (e as Error).message }
      }
    } finally {
      if (request?.signal === signal) request = undefined
      if (!signal.aborted && !quiet) busy.value = false
    }
  }
  onMounted(read)
  // Multiple goal notifications while the panel is open need only one read of
  // the latest state. Editing, submitting and receipt checks own their snapshot.
  const refreshGoal = computed(
    () => canRefresh.value && section.value === 'goal' && (goalStale.value || usagePending.value),
  )
  watch(refreshGoal, (needed, _, cleanup) => {
    if (!needed) return
    const timer = window.setTimeout(() => {
      if (refreshGoal.value && valid()) void read(null, !goalStale.value)
    }, 500)
    cleanup(() => window.clearTimeout(timer))
  })

  // An attachment and its plan revisions often arrive together. A single
  // observer avoids issuing a second snapshot for the same notification.
  watch(
    [
      section,
      () => props.thread.attached,
      () => props.thread.planRevision,
      () => props.thread.proposalRevision,
      () => props.thread.proposalPending,
    ],
    ([next, attached], [prior, was]) => {
      if (!attached && was) {
        request?.abort()
        data.value = history.value = child.value = undefined
        error.value = ''
        options.reset()
        if (!writing.value) busy.value = false
      }
      // The navigation trail owns the read when switching sections.
      if (next !== prior || writing.value) return
      if (next === 'plan' ? attached || was : attached && !was && !review.value) void read()
    },
  )
  function show(agent?: Agent) {
    request?.abort()
    child.value = agent
    history.value = undefined
    busy.value = false
    error.value = ''
    if (agent || !data.value) void read()
  }

  return { lifetime, valid, readable, read, show, data, child, history, busy, error, goalStale }
}
