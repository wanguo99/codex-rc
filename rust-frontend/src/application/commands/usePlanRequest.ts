import { computed, ref, onBeforeUnmount, watch, type Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { SessionDetails, ThreadSummary } from '../../domain/session'
import type { PlanRequest } from '../../domain/planRequest'
import { checklistReport, type ChecklistAttempt } from '../../domain/planStages'
import { planPrompt } from '../../domain/planPrompt'
import type { ModeSwitch } from './usePlanMode'

interface RequestContext {
  scope: SessionRef
  thread: ThreadSummary
  busy: boolean
  writable: boolean
  hasPlan: boolean
  data: SessionDetails
  mode?: ModeSwitch
  requestPlan?: (scope: SessionRef, text: string, signal: AbortSignal, kind: PlanRequest) => Promise<string>
}

// The same task window owns a receipt while the goal section is open.
// Only the plan section can supply a checklist or start a plan recheck.
export function usePlanReceipt(
  props: Pick<RequestContext, 'thread' | 'mode'>,
  busy: () => boolean,
  data: () => SessionDetails | undefined,
  recheck: () => void,
) {
  const sending = ref(false)
  const proposalSent = ref(false)
  const check = ref<ChecklistAttempt>()
  const result = ref('')
  const thread = computed(() => props.mode?.display ?? props.thread)
  const discussing = computed(() => thread.value.collaborationMode === 'plan')
  const report = computed<string>((prior) => {
    const attempt = check.value
    if (!attempt) return ''
    const current = data()
    return current ? checklistReport(attempt, current) : (prior ?? '')
  })
  // Once the native report has settled this attempt, a later snapshot
  // lacking its receipt ID must not start a second wait or timer.
  watch(report, (value) => {
    if (value && check.value) check.value.outcome = 'reported'
  })
  const waiting = computed(() => !!check.value && !check.value.outcome && !report.value)
  const pendingReport = computed(() => waiting.value && !sending.value)
  // A clarification can end before the message receipt arrives. Do not
  // restore a wait which the corresponding turn or revision already released.
  let generation = 0
  let initialInput: string | null | undefined
  let initialReply: string | null | undefined
  function release() {
    generation++
    proposalSent.value = false
  }
  let active: AbortController | undefined
  onBeforeUnmount(() => active?.abort())
  async function submit(
    context: RequestContext,
    send: NonNullable<RequestContext['requestPlan']>,
    regenerate: boolean,
  ) {
    const { scope, data, hasPlan } = context
    active = new AbortController()
    const { signal } = active
    result.value = ''
    sending.value = true
    const before = generation
    initialInput = props.mode?.idleInput
    initialReply = thread.value.lastAgentVersion
    const plan = discussing.value
    const turn = thread.value.activeTurnId
    // Capture before dispatch. A native event can precede the HTTP receipt.
    if (!plan)
      check.value = {
        // The latest detail read may have failed. A report already known
        // to the control or the panel cannot acknowledge this new message.
        before: [data.planReportId, thread.value.planReportId, props.thread.planReportId],
        turn,
        previous: data.plan ?? data.lastPlan,
      }
    const text = planPrompt(plan, hasPlan, !!turn, regenerate)
    let error: string
    try {
      error = await send(scope, text, signal, plan ? 'proposal' : 'steps')
    } catch {
      error = '请核对发送结果。'
    }
    if (signal.aborted) return
    active = undefined
    result.value = error
    if (error) check.value = undefined
    proposalSent.value = plan && !error && before === generation
    sending.value = false
  }
  function reset() {
    active?.abort()
    active = undefined
    release()
    check.value = undefined
    result.value = ''
    sending.value = false
  }
  // A peer switching mode can be the reason the send failed. Keep that error visible.
  // A clarifying reply may also end the turn without publishing a new plan.
  watch(discussing, () => {
    check.value = undefined
    release()
  })
  watch(() => thread.value.proposalRevision, release)
  function ended() {
    if (!check.value || check.value.outcome || report.value) return
    check.value.outcome = 'ended'
    recheck()
  }
  // A new turn may start and end while its receipt is in flight. The
  // selected control then goes directly from idle to idle. Require both
  // a changed input version and a new reply on the verified idle control.
  watch(
    [
      proposalSent,
      () => pendingReport.value && !busy(),
      () => props.mode?.idleInput,
      () => thread.value.lastAgentVersion,
    ],
    ([confirmed, pending, input, reply]) => {
      if (!initialInput || !input || input === initialInput || !reply || reply === initialReply) return
      if (confirmed) release()
      else if (pending && !check.value?.turn) ended()
    },
  )
  // An active or unverified snapshot can temporarily omit the turn ID.
  // Keep the observed turn until there is evidence it actually ended.
  const observedTurn = computed<string | null>((prior) => {
    const { activeTurnId, status } = thread.value
    if (props.mode?.verifying || (!activeTurnId && status !== 'idle' && status !== 'systemError'))
      return prior ?? null
    return activeTurnId
  })
  // Let a report already in flight settle before deciding it is missing.
  watch([observedTurn, busy, pendingReport], ([turn, busy, pending], [prior]) => {
    if (!turn && prior) release()
    const attempt = check.value
    if (!attempt) return
    if (turn) {
      if (attempt.turn && attempt.turn !== turn) check.value = undefined
      else attempt.turn = turn
    } else if (attempt.turn && !busy && pending) ended()
  })
  watch(pendingReport, (pending, _, cleanup) => {
    if (!pending) return
    const timer = window.setTimeout(() => {
      if (!check.value) return
      check.value.outcome = 'expired'
      // A manual refresh or a plan notification may already own the read.
      if (!busy()) recheck()
    }, 60000)
    cleanup(() => window.clearTimeout(timer))
  })

  return { sending, proposalSent, check, result, thread, discussing, report, waiting, submit, reset }
}

export function usePlanRequest(
  props: RequestContext,
  releasing: Ref<boolean>,
  recheck: () => void,
  receipt = usePlanReceipt(
    props,
    () => props.busy,
    () => props.data,
    recheck,
  ),
) {
  const { sending, proposalSent, check, result, thread, discussing, report, waiting } = receipt
  const locked = computed(() => props.busy || sending.value || releasing.value || props.mode?.changing)
  const request = computed(() =>
    !props.writable || props.mode?.verifying || locked.value || proposalSent.value || waiting.value
      ? undefined
      : props.requestPlan,
  )
  const hint = computed(() => {
    if (sending.value) return discussing.value ? '正在发送方案请求' : '正在发送计划请求'
    if (result.value) return result.value
    if (proposalSent.value) return '已发送，等待 Codex 回复'
    if (!discussing.value) {
      if (waiting.value) return '已发送，等待 Codex 上报阶段清单。'
      if (check.value?.outcome === 'ended') return '本轮已结束，未收到新的阶段清单。请检查计划工具设置。'
      if (check.value?.outcome === 'expired')
        return '已等待 60 秒，尚未收到新清单。可刷新核对或检查计划工具设置。'
      if (props.data.planIssue) return '计划未更新。' + props.data.planIssue
      if (report.value) return report.value
    }
    if (props.busy || props.mode?.changing || releasing.value) return ''
    if (discussing.value && thread.value.activeTurnId) return '本轮结束后可请求方案'
    if (!props.writable || !props.requestPlan) return '请核对会话模式、待办和权限'
    return ''
  })
  function update(regenerate = false) {
    const send = request.value
    if (send) return receipt.submit(props, send, regenerate)
  }
  return { sending, discussing, locked, request, hint, update }
}
