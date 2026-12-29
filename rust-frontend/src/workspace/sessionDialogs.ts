import { computed, onScopeDispose, shallowRef, watch, type Ref } from 'vue'
import { loadQuotaDetails } from '../features/usage'
import { loadModelSettings } from '../features/models'
import type { SessionRef } from '../domain/scope'

type SessionDialog = {
  kind: 'details' | 'history' | 'settings' | 'quota'
  scope: SessionRef
  returnTo: HTMLElement | null
}

export function useSessionDialogs(
  selected: Readonly<Ref<SessionRef | null>>,
  archived: Readonly<Ref<boolean>>,
  showToast: (message: string) => void,
) {
  const sessionDialog = shallowRef<SessionDialog | null>(null)
  const ModelPermissionsDialog = shallowRef<Awaited<ReturnType<typeof loadModelSettings>>['default']>()
  const QuotaDetailsDialog = shallowRef<Awaited<ReturnType<typeof loadQuotaDetails>>['default']>()
  const HistorySearchPanel = shallowRef<typeof import('../HistorySearchPanel.vue').default>()
  let request = 0

  function closeSessionDialog() {
    request++
    sessionDialog.value = null
  }
  // Crossing a scope boundary even for one tick invalidates the initiating focus.
  watch([selected, archived], closeSessionDialog, { flush: 'sync' })
  onScopeDispose(closeSessionDialog)

  const scopeFor = (kind: SessionDialog['kind']) =>
    computed(() => (sessionDialog.value?.kind === kind ? sessionDialog.value.scope : null))

  async function openSessionDialog(kind: SessionDialog['kind'], origin: EventTarget | null) {
    const scope = selected.value
    if (!scope) return
    const returnTo = origin instanceof HTMLElement ? origin : null
    const id = ++request
    // Details open synchronously from a closing menu. Lazy panels must not steal focus
    // if a newer dialog has already opened and closed while the chunk was in flight.
    if (kind !== 'details') {
      if (!returnTo) return
      const focus = document.activeElement
      const current = () =>
        id === request &&
        selected.value === scope &&
        returnTo.isConnected &&
        !returnTo.closest('[inert]') &&
        document.activeElement === focus
      try {
        if (kind === 'settings' && !ModelPermissionsDialog.value) {
          const model = await loadModelSettings()
          if (current()) ModelPermissionsDialog.value = model.default
        } else if (kind === 'quota' && !QuotaDetailsDialog.value) {
          const quota = await loadQuotaDetails()
          if (current()) QuotaDetailsDialog.value = quota.default
        } else if (kind === 'history' && !HistorySearchPanel.value) {
          const history = await import('../HistorySearchPanel.vue')
          if (current()) HistorySearchPanel.value = history.default
        }
      } catch {
        const label = { settings: '模型与权限设置', quota: '账户额度', history: '历史搜索' }[kind]
        if (current()) showToast(label + '加载失败，请刷新页面后重试。')
        return
      }
      if (!current()) return
    }
    sessionDialog.value = { kind, scope, returnTo }
  }

  return {
    settingsRef: scopeFor('settings'),
    quotaRef: scopeFor('quota'),
    historySearchRef: scopeFor('history'),
    detailRef: scopeFor('details'),
    inspectionOrigin: computed(() => sessionDialog.value?.returnTo),
    openSessionDialog,
    closeSessionDialog,
    ModelPermissionsDialog,
    QuotaDetailsDialog,
    HistorySearchPanel,
  }
}
