import { computed, ref, watch } from 'vue'
import { request, type ApiSchema } from '../api'

export function useServiceUpdates(enabled: () => boolean) {
  const status = ref<ApiSchema<'UpdateStatus'>>()
  const error = ref('')
  const pending = ref(false)
  const active = computed(
    () =>
      pending.value ||
      ['queued', 'checking', 'downloading', 'verifying', 'switching'].includes(status.value?.state ?? ''),
  )
  const path = '/api/v2/admin/updates'
  let timer: ReturnType<typeof setTimeout>
  let controller: AbortController | undefined
  async function refresh(
    action?: 'check' | 'install' | 'configure',
    settings?: ApiSchema<'UpdatePreferences'>,
  ) {
    if (!enabled() || (action && active.value)) return
    clearTimeout(timer)
    controller?.abort()
    const own = (controller = new AbortController())
    pending.value = !!action
    error.value = ''
    try {
      const body = action
        ? {
            action,
            settings,
            operationId: crypto.randomUUID(),
            target: action === 'install' ? status.value?.latest : null,
          }
        : undefined
      const result = await request<ApiSchema<'UpdateStatus'>>(path, body, action ? 'POST' : 'GET', own.signal)
      if (!own.signal.aborted) {
        status.value = result
        return true
      }
    } catch (e) {
      if (!own.signal.aborted) error.value = e instanceof Error ? e.message : '无法读取更新状态'
    } finally {
      if (!own.signal.aborted) {
        pending.value = false
        timer = setTimeout(() => void refresh(), active.value ? 3000 : error.value ? 30000 : 300000)
      }
    }
  }
  watch(
    enabled,
    (allowed, _, cleanup) => {
      status.value = undefined
      error.value = ''
      pending.value = false
      if (!allowed) return
      void refresh()
      cleanup(() => {
        clearTimeout(timer)
        controller?.abort()
      })
    },
    { immediate: true },
  )
  return { status, active, error, refresh }
}
