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

export function usePlanRequest(props: RequestContext, releasing: Ref<boolean>, recheck: () => void) {
  const sending = ref(false)
  const proposalSent = ref(false)
  const check = ref<ChecklistAttempt>()
  const result = ref('')
  const lifetime = new AbortController()
  onBeforeUnmount(() => lifetime.abort())
  const thread = computed(() => props.mode?.display ?? props.thread)
  const discussing = computed(() => thread.value.collaborationMode === 'plan')
  const locked = computed(() => props.busy || sending.value || releasing.value || props.mode?.changing)
  const report = computed(() => checklistReport(check.value, props.data))
  const waiting = computed(() => !!check.value && !check.value.ended && !check.value.expired && !report.value)
  const pendingReport = computed(() => waiting.value && !sending.value)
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
      if (props.data.planIssue) return '计划未更新。' + props.data.planIssue
      if (report.value) return report.value
      if (check.value?.ended) return '本轮已结束，未收到新的阶段清单。请检查计划工具设置。'
      if (check.value?.expired) return '已等待 60 秒，尚未收到新清单。可刷新核对或检查计划工具设置。'
    }
    if (props.busy || props.mode?.changing || releasing.value) return ''
    if (discussing.value && thread.value.activeTurnId) return '本轮结束后可请求方案'
    if (!props.writable || !props.requestPlan) return '请核对会话模式、待办和权限'
    return ''
  })
  // A clarification can end before the message receipt arrives. Do not
  // restore a wait which the corresponding turn or revision already released.
  let generation = 0
  let initialInput: string | null | undefined
  let initialReply: string | null | undefined
  function release() {
    generation++
    proposalSent.value = false
  }
  async function update(regenerate = false) {
    const send = request.value
    if (!send) return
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
        before: props.data.planReportId,
        turn,
        previous: props.data.plan ?? props.data.lastPlan,
      }
    const text = planPrompt(plan, props.hasPlan, !!turn, regenerate)
    try {
      result.value = await send(props.scope, text, lifetime.signal, plan ? 'proposal' : 'steps')
      proposalSent.value = plan && !result.value && before === generation
    } catch {
      result.value = '请核对发送结果。'
    } finally {
      if (result.value) check.value = undefined
      sending.value = false
    }
  }
  // A peer switching mode can be the reason the send failed. Keep that error visible.
  // A clarifying reply may also end the turn without publishing a new plan.
  watch(discussing, () => {
    check.value = undefined
    release()
  })
  watch(() => thread.value.proposalRevision, release)
  function ended() {
    if (!check.value || check.value.ended || report.value) return
    check.value.ended = true
    recheck()
  }
  // A new turn may start and end while its receipt is in flight. The
  // selected control then goes directly from idle to idle. Require both
  // a changed input version and a new reply on the verified idle control.
  watch(
    [
      proposalSent,
      () => pendingReport.value && !props.busy,
      () => props.mode?.idleInput,
      () => thread.value.lastAgentVersion,
    ],
    ([confirmed, pending, input, reply]) => {
      if (!initialInput || !input || input === initialInput || !reply || reply === initialReply) return
      if (confirmed) release()
      else if (pending && !check.value?.turn) ended()
    },
  )
  // Let a report already in flight settle before deciding it is missing.
  watch(
    [() => thread.value.activeTurnId, () => props.busy, pendingReport],
    ([turn, busy, pending], [prior]) => {
      if (!turn && prior) release()
      const attempt = check.value
      if (!attempt) return
      if (turn) {
        if (attempt.turn && attempt.turn !== turn) check.value = undefined
        else attempt.turn = turn
      } else if (attempt.turn && !busy && pending) ended()
    },
  )
  watch(pendingReport, (pending, _, cleanup) => {
    if (!pending) return
    const timer = window.setTimeout(() => {
      if (!check.value) return
      check.value.expired = true
      // A manual refresh or a plan notification may already own the read.
      if (!props.busy) recheck()
    }, 60000)
    cleanup(() => window.clearTimeout(timer))
  })

  return { sending, discussing, locked, request, hint, update }
}
