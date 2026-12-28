import { computed, ref, onBeforeUnmount, watch, type Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { ThreadSummary } from '../../domain/session'
import type { PlanRequest } from '../../domain/planRequest'
import { planPrompt } from '../../domain/planPrompt'
import type { ModeSwitch } from './usePlanMode'

interface RequestContext {
  scope: SessionRef
  thread: ThreadSummary
  busy: boolean
  writable: boolean
  hasPlan: boolean
  mode?: ModeSwitch
  requestPlan?: (scope: SessionRef, text: string, signal: AbortSignal, kind: PlanRequest) => Promise<string>
}

export function usePlanRequest(props: RequestContext, releasing: Ref<boolean>) {
  const sending = ref(false)
  const sent = ref(false)
  const result = ref('')
  const lifetime = new AbortController()
  onBeforeUnmount(() => lifetime.abort())
  const thread = computed(() => props.mode?.display ?? props.thread)
  const discussing = computed(() => thread.value.collaborationMode === 'plan')
  const locked = computed(() => props.busy || sending.value || releasing.value || props.mode?.changing)
  const request = computed(() =>
    !props.writable || props.mode?.verifying || locked.value || sent.value ? undefined : props.requestPlan,
  )
  const revision = computed(() =>
    discussing.value ? thread.value.proposalRevision : thread.value.planRevision,
  )
  const hint = computed(() => {
    if (sending.value) return '正在发送计划请求'
    if (sent.value) return '已发送，等待 Codex 回复'
    if (result.value) return result.value
    if (props.busy || props.mode?.changing || releasing.value) return ''
    if (discussing.value && thread.value.activeTurnId) return '本轮结束后可请求计划'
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
    sent.value = false
  }
  async function update() {
    const send = request.value
    if (!send) return
    result.value = ''
    sending.value = true
    const before = generation
    initialInput = props.mode?.idleInput
    initialReply = thread.value.lastAgentVersion
    const plan = discussing.value
    const text = planPrompt(plan, props.hasPlan, !!props.thread.activeTurnId)
    try {
      result.value = await send(props.scope, text, lifetime.signal, plan ? 'proposal' : 'steps')
      sent.value = !result.value && before === generation
    } catch {
      result.value = '请核对发送结果。'
    } finally {
      sending.value = false
    }
  }
  // A peer switching mode can be the reason the send failed. Keep that error visible.
  // A clarifying reply may also end the turn without publishing a new plan.
  watch([discussing, revision], release)
  // A new turn may start and end while its receipt is in flight. The
  // selected control then goes directly from idle to idle. Require both
  // a changed input version and a new reply on the verified idle control.
  watch(
    [sent, () => props.mode?.idleInput, () => props.mode?.display?.lastAgentVersion],
    ([confirmed, input, reply]) => {
      if (confirmed && initialInput && input && input !== initialInput && reply && reply !== initialReply)
        release()
    },
  )
  watch(
    () => thread.value.activeTurnId,
    (turn) => {
      if (!turn) release()
    },
  )

  return { sending, discussing, locked, request, hint, update }
}
