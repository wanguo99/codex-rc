import { ref, watch, type Ref, type WatchSource } from 'vue'
import type { QuickLifecycleAction } from '../../domain/lifecycle'
import { scopeKey } from '../../domain/scope'
import type { useScopedPreferences } from './preferencesStore'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

type Allowed = (row: Row, kind: QuickLifecycleAction) => boolean

/** One open row per list. Lifecycle operations still recheck the latest row before use. */
export function useSessionQuickActions(
  resetOn: WatchSource[],
  archived: Readonly<Ref<boolean>>,
  permissions: { canManage(): boolean; canDelete(): boolean },
  prefs: Pick<ReturnType<typeof useScopedPreferences>, 'editable' | 'busy'>,
) {
  const active = ref<string | null>(null)
  function close(origin?: Element | null) {
    const key = active.value
    if (!key || origin?.closest<HTMLElement>('.thread-entry')?.dataset.sessionKey === key) return false
    active.value = null
    return true
  }
  watch(resetOn, () => close())
  function set(key: string, open = true) {
    if (open) active.value = key
    // A late close from the previous row cannot dismiss its replacement.
    else if (active.value === key) close()
  }
  function forRow(row: Row, allowed: Allowed) {
    const history = archived.value
    const manage = permissions.canManage()
    if (history && !manage) return
    const open = active.value === rowKey(row)
    return {
      open,
      pin: history ? undefined : { disabled: !prefs.editable(row) || !!prefs.busy.value[scopeKey(row)] },
      rename: manage ? { disabled: !open || !allowed(row, 'rename') } : undefined,
      delete:
        !history && permissions.canDelete() ? { disabled: !open || !allowed(row, 'delete') } : undefined,
    }
  }
  return { set, close, forRow }
}
