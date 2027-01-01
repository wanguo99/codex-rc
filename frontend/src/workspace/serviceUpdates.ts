import { computed, ref, watch } from 'vue'
import { ApiError, request, type ApiSchema } from '../api'

export function useServiceUpdates(enabled: () => boolean) {
  const status = ref<ApiSchema<'UpdateStatus'>>()
  const error = ref('')
  const saveError = ref('')
  const pending = ref<'check' | 'configure' | 'install'>()
  const unconfirmed = ref('')
  const progressOpen = ref(false)
  const reconnecting = ref(false)
  const receipt = ref('')
  let dismiss: ReturnType<typeof setTimeout>
  const installing = computed(
    () => pending.value === 'install' || !!receipt.value || !!status.value?.installPhase,
  )
  const checkMessage = computed(() => {
    if (unconfirmed.value) return '正在核对检查结果…'
    if (
      pending.value === 'check' ||
      status.value?.state === 'checking' ||
      (status.value?.state === 'queued' && !installing.value)
    )
      return '正在检查更新…'
    return ''
  })
  const active = computed(
    () =>
      installing.value ||
      !!pending.value ||
      !!unconfirmed.value ||
      ['queued', 'checking', 'downloading', 'verifying', 'switching'].includes(status.value?.state ?? ''),
  )
  const outcome = ref('')
  const receiptKey = 'rc.pendingInstall'
  function remember(id: string) {
    receipt.value = id
    try {
      if (id) sessionStorage.setItem(receiptKey, id)
      else sessionStorage.removeItem(receiptKey)
    } catch {
      /* Private browsing can restrict storage. */
    }
  }
  function finish(message: string) {
    remember('')
    outcome.value = message
    progressOpen.value = true
    clearTimeout(dismiss)
    dismiss = setTimeout(() => (progressOpen.value = false), 5000)
  }
  function reconcile(result: ApiSchema<'UpdateStatus'>) {
    if (receipt.value && result.operationId !== receipt.value) finish('未核对到本次更新，请确认版本')
    if (
      !receipt.value &&
      result.operationId &&
      (result.installPhase || ['downloading', 'verifying', 'switching'].includes(result.state))
    ) {
      clearTimeout(dismiss)
      outcome.value = ''
      progressOpen.value = true
      remember(result.operationId)
    }
    if (!receipt.value || result.operationId !== receipt.value) return
    if (result.state === 'completed') finish('升级成功')
    else if (result.state === 'failed' || result.state === 'rolledBack') finish('升级失败')
    else if (result.state === 'interrupted') finish('更新中断，请核对服务版本')
  }
  const path = '/api/v2/admin/updates'
  let quickReads = 0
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
            target:
              action === 'install'
                ? status.value?.source === 'local'
                  ? status.value.localCommit
                  : status.value?.latest
                : null,
          }
        : undefined
      if (action) {
        saveError.value = ''
        quickReads = action === 'configure' ? 0 : 3
        clearTimeout(dismiss)
        outcome.value = ''
        progressOpen.value = action === 'install'
      }
      if (action === 'install') remember(operationId)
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
        reconnecting.value = false
        // Reading the same policy revision cannot confirm a rejected save.
        if ((result.revision ?? null) !== (status.value?.revision ?? null)) saveError.value = ''
        status.value = result
        reconcile(result)
        return true
      }
    } catch (e) {
      if (own.signal.aborted) return
      if (action === 'check' && e instanceof ApiError && (e.status < 400 || e.status >= 500)) {
        unconfirmed.value = operationId
        return
      }
      if (action === 'install' && e instanceof ApiError && e.status >= 400 && e.status < 500) {
        finish('升级失败')
        return
      }
      if (receipt.value) {
        reconnecting.value = true
        return
      }
      const message = e instanceof Error ? e.message : '无法读取更新状态'
      if (action === 'configure') saveError.value = message
      else error.value = message
    } finally {
      if (!own.signal.aborted) {
        pending.value = undefined
        const fast = active.value && quickReads > 0
        if (fast) quickReads--
        timer = setTimeout(
          () => void refresh(),
          fast
            ? 500
            : installing.value && progressOpen.value
              ? 1200
              : active.value
                ? 3000
                : error.value || (action === 'configure' && saveError.value)
                  ? 30000
                  : 300000,
        )
      }
    }
  }
  watch(
    enabled,
    (allowed, _, cleanup) => {
      quickReads = 0
      unconfirmed.value = ''
      status.value = undefined
      error.value = ''
      saveError.value = ''
      pending.value = undefined
      outcome.value = ''
      progressOpen.value = false
      reconnecting.value = false
      receipt.value = ''
      if (!allowed) return
      try {
        receipt.value = sessionStorage.getItem(receiptKey) ?? ''
        progressOpen.value = !!receipt.value
      } catch {
        /* Memory only. */
      }
      void refresh()
      cleanup(() => {
        clearTimeout(timer)
        clearTimeout(dismiss)
        controller?.abort()
      })
    },
    { immediate: true },
  )
  return {
    status,
    active,
    installing,
    progressOpen,
    reconnecting,
    pending,
    checkMessage,
    error: computed(() => error.value || saveError.value),
    outcome,
    refresh,
  }
}
