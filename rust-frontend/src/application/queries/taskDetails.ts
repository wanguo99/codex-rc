import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import type { TaskPanelPort } from '../../ports/tasks'
import { sessionRefKey, type SessionRef } from '../../domain/scope'
import type {
  GoalChange,
  PlanProposal,
  SessionDetails,
  TaskSection,
  ThreadSummary,
} from '../../domain/session'
import { temporaryTranscriptFailure } from '../../shared/requestFailure'
import { useAgentHistory } from './agentHistory'

type Agent = SessionDetails['children'][number]
interface Reader {
  adapter: TaskPanelPort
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
  checkingDraft: Readonly<Ref<boolean>>
  accepted: (result: SessionDetails, prior: SessionDetails['goal'] | undefined) => void
  reset: () => void
}

// A missing goal can be verified too. Never keep its text across a denied read.
function goalVersion(goal: SessionDetails['goal'] | undefined) {
  if (goal === null) return null
  if (goal?.updatedAt != null)
    return JSON.stringify([goal.revision, goal.updatedAt, goal.status, goal.attachment])
}

export function useTaskDetails(props: Reader, section: Ref<TaskSection>, options: Options) {
  const { change, draft, review, writing } = options
  const readable = computed(() => props.thread.attached || section.value === 'plan')
  const data = ref<SessionDetails>()
  const child = ref<Agent>()
  const { history, clear, accept } = useAgentHistory()
  const busy = ref(false)
  // A quiet read can temporarily cover an action error. A later usage
  // update clears only the read error if the same goal is still current.
  const readError = ref('')
  const actionError = ref<{ text: string; version?: string | null; rejected?: boolean }>()
  function reportRejection(text: string, previous: SessionDetails['goal'] | undefined) {
    if (!actionError.value)
      actionError.value = {
        text,
        version: goalVersion(data.value ? data.value.goal : previous),
        rejected: true,
      }
  }
  const error = computed({
    get: () => readError.value || actionError.value?.text || '',
    set: (text: string) => {
      readError.value = ''
      actionError.value = text ? { text, version: goalVersion(data.value?.goal) } : undefined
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
  let retryPlan = false
  function recheckUsage() {
    visible.value = document.visibilityState === 'visible'
    // The first read may still be in flight, or a peer may have resumed a
    // paused goal while this page was away. Remember the invalidation now.
    if (visible.value && section.value === 'goal' && props.thread.attached) usagePending.value = true
  }
  function restored() {
    recheckUsage()
    // An unchanged revision will not trigger another detail read after
    // reconnection. Only retry a temporary failure in this open plan.
    if (retryPlan && section.value === 'plan' && canRefresh.value && valid()) void read()
  }
  document.addEventListener('visibilitychange', restored, { signal: lifetime.signal })
  props.adapter.recovery.observeReads(lifetime.signal, () => {}, restored)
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
  function invalidate() {
    request?.abort()
    data.value = child.value = undefined
    clear()
    error.value = ''
    options.reset()
    if (!writing.value) busy.value = false
  }
  watch(
    [() => sessionRefKey(props.scope), () => valid()],
    ([key, current], [prior]) => {
      if (!current || key !== prior) invalidate()
    },
    { flush: 'sync' },
  )
  onBeforeUnmount(() => {
    error.value = ''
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
      if (section.value !== 'goal') error.value = ''
    }
    usagePending.value = false
    retryPlan = false
    try {
      if (!valid(signal)) return
      if (!agent) {
        // A newer event during this read still needs checking, even if the read
        // lost a race with the native goal update and returned a conflict.
        if (section.value === 'goal') goalRevision.value = props.thread.goalRevision ?? 0
        const result = await props.adapter.readSessionDetails(props.scope, signal, section.value)
        if (!valid(signal)) return
        if (quiet && (!canRefresh.value || goalStale.value || !result.hasGoals)) return
        if (actionError.value) {
          // A failed refresh only covers the preflight warning. Quiet usage
          // reads cannot retire it, and no read confirms a rejected write.
          const { version, rejected } = actionError.value
          const refreshed = !quiet && !goalStale.value && !rejected
          if (refreshed || version === undefined || version !== goalVersion(result.goal))
            actionError.value = undefined
        }
        readError.value = ''
        const prior = data.value?.goal
        data.value = result
        options.accepted(result, prior)
      } else {
        const result = await props.adapter.readChildTranscript(props.scope, agent.id, cursor, signal)
        if (!valid(signal)) return
        accept(result, cursor)
      }
    } catch (e) {
      if (valid(signal)) {
        const temporary = temporaryTranscriptFailure(e)
        retryPlan = temporary && section.value === 'plan'
        if (quiet && temporary) return
        // Keep only the same scoped child or plan through transient failures.
        // A changed scope, access denial or malformed reply must clear the view.
        if ((!agent && section.value !== 'plan') || !temporary) {
          data.value = undefined
          clear()
        }
        if (!temporary) options.reset()
        readError.value = (e as Error).message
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
      () => props.thread.attached || options.checkingDraft.value,
      () => props.thread.planReportId,
      () => props.thread.planRevision,
      () => props.thread.proposalRevision,
      () => props.thread.proposalPending,
    ],
    ([next, attached], [prior, was]) => {
      if (!attached && was) invalidate()
      // Both parent and local navigation must retire the previous section
      // before the trail reads a replacement, including while it is pending.
      if (next !== prior) {
        error.value = ''
        data.value = undefined
        return
      }
      if (writing.value) return
      if (next === 'plan' ? attached || was : attached && !was && !review.value) void read()
    },
  )
  function show(agent?: Agent) {
    request?.abort()
    child.value = agent
    clear()
    busy.value = false
    error.value = ''
    if (agent || !data.value) void read()
  }

  return {
    lifetime,
    valid,
    readable,
    read,
    show,
    data,
    child,
    history,
    busy,
    error,
    goalStale,
    reportRejection,
  }
}
