import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { SessionDetails, ThreadSummary, Turn } from '../../domain/session'

type Props = {
  thread: Pick<ThreadSummary, 'id'>
  connected: boolean
  readOnly?: boolean
  turns?: Turn[]
  loadDetails(signal: AbortSignal): Promise<SessionDetails>
}

export function useThreadDetails(props: Props) {
  const children = ref<SessionDetails['children']>([]),
    goal = ref<SessionDetails['goal']>(null),
    error = ref(''),
    loading = ref(false)
  const tab = ref<'goal' | 'overview' | 'usage' | 'activity'>('goal')
  const activityTurns = computed(() =>
    (props.turns ?? [])
      .filter((turn) => turn.hasActivity)
      .slice(-10)
      .reverse(),
  )
  const selectedTurn = ref('')
  const activityTurn = computed(
    () => activityTurns.value.find((turn) => turn.id === selectedTurn.value) ?? activityTurns.value[0],
  )
  const activityKey = computed(() => JSON.stringify([props.thread.id, activityTurn.value?.id]))
  let controller: AbortController | null = null
  onBeforeUnmount(() => controller?.abort())
  async function load() {
    if (!props.connected || props.readOnly) return
    controller?.abort()
    const active = new AbortController()
    controller = active
    loading.value = true
    error.value = ''
    try {
      const result = await props.loadDetails(active.signal)
      if (active.signal.aborted) return
      children.value = result.children
      goal.value = result.goal
      if (result.unavailable) error.value = '部分详情在当前后台不可用。'
    } catch (e) {
      if (!active.signal.aborted) error.value = (e as Error).message
    } finally {
      if (!active.signal.aborted) loading.value = false
    }
  }
  watch(
    [() => props.thread.id, () => props.connected, () => props.readOnly],
    ([id], [previous]) => {
      controller?.abort()
      if (id !== previous) selectedTurn.value = ''
      loading.value = false
      error.value = ''
      children.value = []
      goal.value = null
      void load()
    },
    { immediate: true },
  )
  return { children, goal, error, loading, tab, activityTurns, selectedTurn, activityTurn, activityKey, load }
}
