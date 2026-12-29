import { ref, watch, type Ref, type WatchSource } from 'vue'
import type { QuickLifecycleAction } from '../../domain/lifecycle'
import { scopeKey } from '../../domain/scope'
import type { useScopedPreferences } from './preferencesStore'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

type Allowed = (row: Row, kind: QuickLifecycleAction) => boolean

// Closed rows share only immutable presentation state, never scopes or rights.
// Resolve permissions and busy state on each call before choosing a variant.
const disabled = Object.freeze({ disabled: true })
const enabled = Object.freeze({ disabled: false })
function closedVariants(manage: boolean, remove: boolean) {
  const rename = manage ? disabled : undefined
  const common = { open: false, rename, delete: remove ? disabled : undefined }
  return {
    pinnedAllowed: Object.freeze({ ...common, pin: enabled }),
    pinnedBlocked: Object.freeze({ ...common, pin: disabled }),
  }
}
const closed = {
  manage: { remove: closedVariants(true, true), keep: closedVariants(true, false) },
  view: { remove: closedVariants(false, true), keep: closedVariants(false, false) },
}
const archivedRow = Object.freeze({ open: false, pin: undefined, rename: disabled, delete: undefined })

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
    const open = active.value !== null && active.value === rowKey(row)
    const pinDisabled = history || !prefs.editable(row) || !!prefs.busy.value[scopeKey(row)]
    const remove = !history && permissions.canDelete()
    if (!open) {
      if (history) return archivedRow
      const variants = closed[manage ? 'manage' : 'view'][remove ? 'remove' : 'keep']
      return pinDisabled ? variants.pinnedBlocked : variants.pinnedAllowed
    }
    return {
      open,
      pin: history ? undefined : { disabled: pinDisabled },
      rename: manage ? { disabled: !allowed(row, 'rename') } : undefined,
      delete: remove ? { disabled: !allowed(row, 'delete') } : undefined,
    }
  }
  return { set, close, forRow }
}
