import { computed, ref, watch } from 'vue'
import type { UpdatePort, UpdatePreferences, UpdateStatus, UpdateCommand } from '../../ports/updates'

export function useServiceUpdates(port: UpdatePort, enabled: () => boolean) {
  const status = ref<UpdateStatus>()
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
  function remember(id: string) {
    receipt.value = id
    port.writeReceipt(id)
  }
  function finish(message: string) {
    remember('')
    outcome.value = message
    progressOpen.value = true
    clearTimeout(dismiss)
    dismiss = setTimeout(() => (progressOpen.value = false), 5000)
  }
  function reconcile(result: UpdateStatus) {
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
  const device = port.deviceLifetime()
  let quickReads = 0
  let timer: ReturnType<typeof setTimeout>
  let controller: AbortController | undefined
  async function refresh(action?: UpdateCommand['action'], settings?: UpdatePreferences) {
    if (device.aborted || !enabled() || pending.value || (action && active.value)) return
    clearTimeout(timer)
    controller?.abort()
    const own = (controller = new AbortController())
    const signal = AbortSignal.any([own.signal, device])
    pending.value = action
    if (action) {
      error.value = ''
      saveError.value = ''
    }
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
        quickReads = action === 'configure' ? 0 : 3
        clearTimeout(dismiss)
        outcome.value = ''
        progressOpen.value = action === 'install'
      }
      if (action === 'install') remember(operationId)
      const result = await port.exchange(body, signal)
      if (!signal.aborted) {
        // A status poll can refresh check results, but it cannot confirm a rejected save.
        if (result.revision !== status.value?.revision || !result.configurable) saveError.value = ''
        error.value = ''
        if (unconfirmed.value && result.operationId !== unconfirmed.value)
          error.value = '未核对到本次检查，请稍后再试。'
        unconfirmed.value = ''
        reconnecting.value = false
        status.value = result
        reconcile(result)
        return true
      }
    } catch (e) {
      if (signal.aborted) return
      if (action === 'check' && port.failure(e) === 'unknown') {
        unconfirmed.value = operationId
        return
      }
      if (action === 'install' && port.failure(e) === 'rejected') {
        finish('升级失败')
        return
      }
      if (receipt.value) {
        reconnecting.value = true
        return
      }
      error.value = e instanceof Error ? e.message : '无法读取更新状态'
      if (action === 'configure') saveError.value = error.value
    } finally {
      if (!signal.aborted) {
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
                : error.value
                  ? 30000
                  : 300000,
        )
      }
    }
  }
  function clear() {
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
  }
  watch(
    enabled,
    (allowed, _, cleanup) => {
      clear()
      if (!allowed || device.aborted) return
      receipt.value = port.readReceipt()
      progressOpen.value = !!receipt.value
      void refresh()
      const dispose = () => {
        clearTimeout(timer)
        clearTimeout(dismiss)
        controller?.abort()
        clear()
      }
      device.addEventListener('abort', dispose, { once: true })
      cleanup(() => {
        device.removeEventListener('abort', dispose)
        dispose()
      })
    },
    { immediate: true, flush: 'sync' },
  )
  return {
    status,
    active,
    installing,
    progressOpen,
    reconnecting,
    pending,
    checkMessage,
    error,
    saveError,
    outcome,
    refresh,
  }
}
