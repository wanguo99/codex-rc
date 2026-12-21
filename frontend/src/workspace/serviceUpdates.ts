import { computed, ref, watch } from 'vue'
import { ApiError, IdentityConfirmationCancelled, request, type ApiSchema } from '../api'

export function useServiceUpdates(enabled: () => boolean, notify: (message: string) => void) {
  const status = ref<ApiSchema<'UpdateStatus'>>()
  const error = ref('')
  const pending = ref<'check' | 'configure' | 'install'>()
  const unconfirmed = ref('')
  const checkMessage = computed(() => {
    if (unconfirmed.value) return '正在核对检查结果…'
    if (pending.value === 'check' || status.value?.state === 'checking') return '正在检查更新…'
    if (status.value?.state === 'queued' && !receipt) return '已排队，等待更新服务…'
    return ''
  })
  const active = computed(
    () =>
      !!pending.value ||
      !!unconfirmed.value ||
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
    pending.value = action
    error.value = ''
    const operationId = action ? crypto.randomUUID() : ''
    try {
      const body = action
        ? {
            action,
            settings,
            operationId,
            target: action === 'install' ? status.value?.latest : null,
          }
        : undefined
      if (action) outcome.value = ''
      if (action === 'install' && body) remember(body.operationId)
      const result = await request<ApiSchema<'UpdateStatus'>>(
        path,
        body,
        action ? 'POST' : 'GET',
        own.signal,
        false,
      )
      if (!own.signal.aborted) {
        if (unconfirmed.value && result.operationId !== unconfirmed.value)
          error.value = '未核对到本次检查，请稍后再试。'
        unconfirmed.value = ''
        status.value = result
        reconcile(result)
        return true
      }
    } catch (e) {
      if (own.signal.aborted) return
      if (action === 'check' && e instanceof IdentityConfirmationCancelled) return
      if (action === 'check' && e instanceof ApiError && (e.status < 400 || e.status >= 500)) {
        unconfirmed.value = operationId
        return
      }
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
        pending.value = undefined
        timer = setTimeout(() => void refresh(), active.value ? 3000 : error.value ? 30000 : 300000)
      }
    }
  }
  watch(
    enabled,
    (allowed, _, cleanup) => {
      unconfirmed.value = ''
      status.value = undefined
      error.value = ''
      pending.value = undefined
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
  return { status, active, checkMessage, error, outcome, refresh }
}
