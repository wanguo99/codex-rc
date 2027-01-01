import { computed, ref, watch, type Ref } from 'vue'
import type { SessionDetails } from '../../domain/session'
import { formatDuration } from '../../turnTiming'
export function useGoalProgress(goal: Readonly<Ref<SessionDetails['goal']>>) {
  const elapsed = ref(0)
  // Only time can advance between native reports. Re-reading an unchanged
  // snapshot must not keep resetting the clock to zero.
  watch(
    [
      () => goal.value?.status,
      () => goal.value?.timeUsedSeconds,
      () => goal.value?.revision ?? goal.value?.objective,
    ],
    ([status, seconds], _, cleanup) => {
      elapsed.value = 0
      if (status !== 'active' || seconds == null) return
      const observed = Date.now()
      const timer = window.setInterval(() => {
        if (!document.hidden) elapsed.value = Math.max(0, Math.floor((Date.now() - observed) / 1000))
      }, 1000)
      cleanup(() => window.clearInterval(timer))
    },
    { immediate: true },
  )
  return computed(() => {
    const { tokensUsed, tokenBudget, timeUsedSeconds } = goal.value ?? {}
    const rows = [
      ['已用 Token', tokensUsed?.toLocaleString()],
      ['Token 预算', tokenBudget?.toLocaleString()],
      ['累计用时', timeUsedSeconds == null ? null : formatDuration(timeUsedSeconds + elapsed.value)],
    ] as const
    return rows.filter(([, value]) => value != null)
  })
}
