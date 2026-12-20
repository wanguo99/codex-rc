import { computed, ref, watch } from 'vue'
import { ApiError, IdentityConfirmationCancelled, request, type ApiSchema } from '../api'

export function useServiceUpdates(enabled: () => boolean, notify: (message: string) => void) {
  const status = ref<ApiSchema<'UpdateStatus'>>()
  const error = ref('')
  const pending = ref(false)
  const active = computed(
    () =>
      pending.value ||
      ['queued', 'checking', 'downloading', 'verifying', 'switching'].includes(status.value?.state ?? ''),
  )
  const outcome = ref('')
  const receiptKey = 'rc.pendingInstall'
  let receipt = ''
  function remember(id: string) {
    receipt = id
    try {
      if (id) sessionStorage.setItem(receiptKey, id)
      else sessionStorage.removeItem(receiptKey)
    } catch {
      /* Private browsing can restrict storage. */
    }
  }
  function finish(success: boolean) {
    remember('')
    outcome.value = success ? '升级成功' : '升级失败'
    notify(outcome.value)
  }
  function reconcile(result: ApiSchema<'UpdateStatus'>) {
    if (result.operationId && ['downloading', 'verifying', 'switching'].includes(result.state))
      remember(result.operationId)
    if (!receipt || result.operationId !== receipt) return
    if (result.state === 'completed') finish(true)
    else if (result.state === 'failed' || result.state === 'rolledBack') finish(false)
    else if (result.state === 'interrupted') remember('')
  }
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
      if (action) outcome.value = ''
      if (action === 'install' && body) remember(body.operationId)
      const result = await request<ApiSchema<'UpdateStatus'>>(path, body, action ? 'POST' : 'GET', own.signal)
      if (!own.signal.aborted) {
        status.value = result
        reconcile(result)
        return true
      }
    } catch (e) {
      if (own.signal.aborted) return
      if (action === 'install' && e instanceof IdentityConfirmationCancelled) {
        remember('')
        return
      }
      if (action === 'install' && e instanceof ApiError && e.status >= 400 && e.status < 500) {
        finish(false)
        return
      }
      if (receipt && !action && active.value) return
      error.value = e instanceof Error ? e.message : '无法读取更新状态'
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
      outcome.value = ''
      receipt = ''
      if (!allowed) return
      try {
        receipt = sessionStorage.getItem(receiptKey) ?? ''
      } catch {
        /* Memory only. */
      }
      void refresh()
      cleanup(() => {
        clearTimeout(timer)
        controller?.abort()
      })
    },
    { immediate: true },
  )
  return { status, active, error, outcome, refresh }
}
