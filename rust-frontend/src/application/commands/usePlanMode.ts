import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { goalFields } from '../../domain/composer'
import type { SessionRef } from '../../domain/scope'
import type { GoalChange, ThreadSummary } from '../../domain/session'
import { planRequestKind, planThreadIdle } from '../../domain/planRequest'
import type { useCommands } from './index'

export type PlanCommands = Pick<
  ReturnType<typeof useCommands>,
  'control' | 'checking' | 'canSettings' | 'error' | 'submit' | 'refresh' | 'changeGoal'
>

const introduction = '这条会话的其他客户端也会切到 Plan。直接发消息讨论，确认方案后再开始开发。'

export type ModeSwitch = {
  enabled: boolean
  changing: boolean
  verifying?: boolean
  display?: ThreadSummary
  idleInput?: string | null
  toggle: () => void
}

// Only settings and the explicit goal write mutate the thread. The intervening
// control refresh must confirm the very same account, selection and proposal.
export function usePlanMode(
  commands: PlanCommands,
  selected: Ref<SessionRef | null | undefined>,
  ready: (scope: SessionRef, signal?: AbortSignal) => boolean,
) {
  const { control: checked } = commands
  const checkedThread = () => checked.value?.thread
  const changing = ref(false)
  const starting = ref(false)
  const notice = ref('')
  function dismissNotice() {
    notice.value = ''
  }
  let hinted = false
  let selection = new AbortController()
  onBeforeUnmount(() => selection.abort())
  watch(
    () => checkedThread()?.collaborationMode,
    (mode) => {
      if (mode !== 'plan' && notice.value === introduction) dismissNotice()
    },
  )
  watch(
    selected,
    () => {
      selection.abort()
      selection = new AbortController()
      dismissNotice()
    },
    { flush: 'sync' },
  )
  const idle = computed(() => {
    const t = checkedThread()
    return !!(
      selected.value &&
      ready(selected.value) &&
      commands.canSettings.value &&
      t?.modeRevision &&
      planThreadIdle(t) &&
      !t.pendingCount &&
      !t.flags.length
    )
  })
  const enabled = computed(() => idle.value && !changing.value && !starting.value)
  function requestKind(scope: SessionRef) {
    return !changing.value && ready(scope) ? planRequestKind(checked.value) : undefined
  }
  async function changeMode() {
    const thread = checkedThread()
    if (!enabled.value || !thread?.modeRevision) return
    const token = selection
    const mode = thread.collaborationMode === 'plan' ? 'default' : 'plan'
    changing.value = true
    dismissNotice()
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
      if (token.signal.aborted || !success) return
      if (checkedThread()?.collaborationMode !== mode) {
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
    const before = checked.value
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
    dismissNotice()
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
      const fresh = leaving ? checked.value : await commands.refresh(true)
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
  const control = computed<ModeSwitch & { signal: AbortSignal }>((previous) => {
    const scope = selected.value
    const { signal } = selection
    const verified = checked.value
    const thread = verified?.thread
    const verifying = !verified && commands.checking?.value
    return {
      // Only the two Plan controls may retain this selection's last checked
      // view during readback. The live control still owns every write guard.
      signal,
      display: verifying && previous?.signal === signal ? previous.display : thread,
      idleInput:
        verified?.permitted && thread?.attached && thread.canSend && planThreadIdle(thread)
          ? verified.inputVersion
          : undefined,
      verifying,
      enabled: enabled.value,
      changing: changing.value,
      toggle() {
        if (scope && !signal.aborted && ready(scope, signal)) void changeMode()
      },
    }
  })
  return { control, starting, notice, dismissNotice, startPlan, requestKind }
}
