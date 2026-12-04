import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { READ_CONNECTION_RESTORED, request } from './api'

type Snapshot = { revision: number; items: string[] }
export function usePromptLibrary(
  endpoint: '/api/v1/prompts' | '/api/v2/prompts',
  scope: Readonly<Ref<string | null>>,
) {
  const items = ref<string[]>([])
  const ready = ref(false)
  const busy = ref(false)
  const error = ref('')
  let revision = 0
  let generation = 0
  let reader: AbortController | null = null
  let active = true

  function apply(value: Snapshot) {
    if (
      !Number.isInteger(value.revision) ||
      value.revision < 0 ||
      !Array.isArray(value.items) ||
      value.items.some((text) => typeof text !== 'string')
    )
      throw new Error('提示词格式不兼容。')
    revision = value.revision
    items.value = [...value.items]
    ready.value = true
    error.value = ''
  }
  async function refresh() {
    if (!active || !scope.value || busy.value || reader) return
    const started = generation
    const ctl = (reader = new AbortController())
    try {
      const value = await request<Snapshot>(
        endpoint,
        undefined,
        'GET',
        AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)]),
      )
      if (started === generation && !ctl.signal.aborted) apply(value)
    } catch {
      if (started === generation && !ctl.signal.aborted) {
        ready.value = false
        error.value = '提示词暂不可用，请重新读取。'
      }
    } finally {
      if (reader === ctl) reader = null
    }
  }
  async function save(next: string[]) {
    if (!active || !scope.value || busy.value || !ready.value) return false
    const started = generation
    reader?.abort()
    reader = null
    busy.value = true
    error.value = ''
    try {
      const value = await request<Snapshot>(endpoint, { revision, items: next }, 'PUT')
      if (started !== generation) return false
      apply(value)
      return true
    } catch {
      if (started !== generation) return false
      ready.value = false
      error.value = '保存结果待核对，请重新读取后再修改。'
      busy.value = false
      await refresh()
      if (started !== generation) return false
      const confirmed = ready.value && JSON.stringify(items.value) === JSON.stringify(next)
      if (!confirmed && ready.value) error.value = '提示词已更新，请核对列表后重新保存。'
      return confirmed
    } finally {
      if (started === generation) busy.value = false
    }
  }
  function reset() {
    generation++
    reader?.abort()
    reader = null
    ready.value = false
    busy.value = false
    error.value = ''
    items.value = []
    revision = 0
  }
  watch(
    scope,
    () => {
      reset()
      const started = generation
      queueMicrotask(() => {
        if (started === generation) void refresh()
      })
    },
    { immediate: true, flush: 'sync' },
  )
  onMounted(() => {
    window.addEventListener('online', refresh)
    window.addEventListener(READ_CONNECTION_RESTORED, refresh)
  })
  onBeforeUnmount(() => {
    active = false
    window.removeEventListener('online', refresh)
    window.removeEventListener(READ_CONNECTION_RESTORED, refresh)
    reset()
  })
  return { items, ready, busy, error, refresh, save }
}
export type PromptLibrary = ReturnType<typeof usePromptLibrary>
