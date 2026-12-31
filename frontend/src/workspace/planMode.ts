import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { goalFields } from '../domain/composer'
import type { SessionRef } from '../domain/scope'
import type { GoalChange } from '../domain/session'
import type { CommandControl } from '../domain/operation'
import type { useCommands } from './commandStore'

const introduction = '这条会话的其他客户端也会切到 Plan。直接发消息讨论，确认方案后再开始开发。'

export type ModeSwitch = {
  snapshot: CommandControl | null
  enabled: boolean
  changing: boolean
  toggle: () => void
}

export type PlanRequest = 'steps' | 'proposal'

// Keep a discussion request separate from a progress check, including on retry.
export function planRequestKind(control: CommandControl | null): PlanRequest | undefined {
  const t = control?.thread
  if (!control?.inputVersion || !t || t.needsAttention || t.pendingCount) return
  const idle = t.status === 'idle' && !t.activeTurnId
  if (t.collaborationMode === 'plan')
    return idle && t.modeRevision && !t.proposalPending && !t.flags.length ? 'proposal' : undefined
  // New RC threads may have a verified revision before the first mode notification.
  if (
    (t.collaborationMode === 'default' || (!t.collaborationMode && t.modeRevision)) &&
    (idle || (t.status === 'active' && t.activeTurnId))
  )
    return 'steps'
}

// Only settings and the explicit goal write mutate the thread. The intervening
// control refresh must confirm the very same account, selection and proposal.
export function usePlanMode(
  commands: ReturnType<typeof useCommands>,
  selected: Ref<SessionRef | null | undefined>,
  ready: (scope: SessionRef, signal?: AbortSignal) => boolean,
) {
  const changing = ref(false)
  const starting = ref(false)
  const notice = ref('')
  let hinted = false
  let selection = new AbortController()
  onBeforeUnmount(() => selection.abort())
  watch(
    () => commands.control.value?.thread.collaborationMode,
    (mode) => {
      if (mode !== 'plan' && notice.value === introduction) notice.value = ''
    },
  )
  watch(
    selected,
    () => {
      selection.abort()
      selection = new AbortController()
      notice.value = ''
    },
    { flush: 'sync' },
  )
  const idle = computed(() => {
    const t = commands.control.value?.thread
    return !!(
      selected.value &&
      ready(selected.value) &&
      commands.canSettings.value &&
      t?.modeRevision &&
      t.status === 'idle' &&
      !t.activeTurnId &&
      !t.pendingCount &&
      !t.flags.length
    )
  })
  const enabled = computed(() => idle.value && !changing.value && !starting.value)
  function requestKind(scope: SessionRef) {
    return !changing.value && ready(scope) ? planRequestKind(commands.control.value) : undefined
  }
  async function changeMode() {
    const thread = commands.control.value?.thread
    if (!enabled.value || !thread?.modeRevision) return
    const token = selection
    const mode = thread.collaborationMode === 'plan' ? 'default' : 'plan'
    changing.value = true
    notice.value = ''
    try {
      const success = await commands.submit(
        {
          kind: 'settings',
          collaborationMode: mode,
          expectedModeRevision: thread.modeRevision,
        },
        undefined,
        token.signal,
      )
      if (token !== selection || !success) return
      if (commands.control.value?.thread.collaborationMode !== mode) {
        notice.value = '模式已变化，请核对当前状态后再发消息。'
      } else if (mode === 'plan' && !hinted) {
        hinted = true
        notice.value = introduction
      }
    } finally {
      changing.value = false
    }
  }
  async function startPlan(
    proposalRevision: string,
    objective: string,
    onGoalId: (id: string) => void,
    lifetime: AbortSignal,
    attachmentSupported = false,
    creationMode?: GoalChange['creationMode'],
  ) {
    const fields = goalFields(objective, attachmentSupported)
    const signal = AbortSignal.any([lifetime, selection.signal])
    const scope = selected.value
    const before = commands.control.value
    const original = before?.thread
    if (
      !scope ||
      !enabled.value ||
      signal.aborted ||
      !original?.modeRevision ||
      !original.collaborationMode ||
      original.proposalPending ||
      original.proposalRevision !== proposalRevision
    )
      throw new Error('方案或模式已变化，请重新核对。')
    const token = selection
    const leaving = original.collaborationMode === 'plan'
    starting.value = true
    notice.value = ''
    try {
      if (leaving) {
        const ok = await commands.submit(
          {
            kind: 'settings',
            collaborationMode: 'default',
            expectedModeRevision: original.modeRevision,
            expectedProposalRevision: proposalRevision,
          },
          undefined,
          signal,
        )
        if (!ok) throw new Error(commands.error.value || '未确认退出 Plan，未创建目标。请核对操作记录。')
      }
      const fresh = leaving ? commands.control.value : await commands.refresh(true)
      const thread = fresh?.thread
      if (
        token !== selection ||
        signal.aborted ||
        !ready(scope, signal) ||
        !idle.value ||
        fresh?.targetRevision !== before?.targetRevision ||
        thread?.id !== scope.threadId ||
        thread.collaborationMode !== 'default' ||
        thread.goalRevision !== original.goalRevision ||
        !thread.modeRevision ||
        (!leaving && thread.modeRevision !== original.modeRevision) ||
        thread.proposalPending ||
        thread.proposalRevision !== proposalRevision
      )
        throw new Error((leaving ? '已退出 Plan。' : '') + '会话状态或方案已变化，未创建目标。')
      // The server owns any explicitly requested start. A browser retry or
      // receipt lookup must never create a second message.
      return await commands.changeGoal(
        scope,
        {
          change: 'create',
          ...(creationMode ? { creationMode } : {}),
          ...fields,
          expectedModeRevision: thread.modeRevision,
          expectedProposalRevision: proposalRevision,
          ...(leaving ? { expectedSwitchRevision: original.modeRevision } : {}),
        },
        onGoalId,
        signal,
      )
    } finally {
      starting.value = false
    }
  }
  // Both switches share one in-flight write. A detached control must not
  // carry a gesture over to the next session.
  const control = computed<ModeSwitch>(() => {
    const scope = selected.value
    return {
      snapshot: commands.control.value,
      enabled: enabled.value,
      changing: changing.value,
      toggle() {
        if (scope && ready(scope)) void changeMode()
      },
    }
  })
  return { control, starting, notice, startPlan, requestKind }
}
