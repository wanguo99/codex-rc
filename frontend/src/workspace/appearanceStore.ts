import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { defaults, loadAppearance, saveAppearance, type Appearance } from '../appearance'
import { applyDocumentTheme, rememberDocumentTheme, resolveTheme, SYSTEM_THEME_QUERY } from '../documentTheme'
import type { IdentityContext } from '../domain/scope'
import { isSortMode } from '../sessionSorting'

function readFolded(value: unknown): string[] {
  return Array.isArray(value)
    ? value
        .filter((id): id is string => typeof id === 'string' && /^cwd:[0-9a-f]{16}$/.test(id))
        .slice(0, 2000)
    : []
}

export function useWorkspaceAppearance(identity: IdentityContext) {
  // Identity is verified before the workspace mounts. Keep the layout through a
  // device rotation for the same principal, scoped to this origin and workspace.
  const scope = JSON.stringify([identity.mode, identity.principalId, identity.workspaceId])
  const key = 'codex-rc.workspace.appearance.v1:' + scope
  const foldedKey = 'codex-rc.workspace.folded.v1:' + scope
  const claimedKey = 'codex-rc.workspace.appearance-migrated.v1:' + identity.mode
  let initial = defaults()
  let folds: string[] = []
  try {
    if (localStorage.getItem(key)) {
      initial = loadAppearance(false, key)
      folds = readFolded(JSON.parse(localStorage.getItem(foldedKey) || '[]'))
    } else if (!localStorage.getItem(claimedKey)) {
      initial = loadAppearance()
      if (identity.mode === 'central') {
        const layout = JSON.parse(localStorage.getItem('codex-rc-central-layout-v1') || '{}')
        if (layout.view === 'flat' || layout.view === 'directory') initial.sessionLayout = layout.view
        if (isSortMode(layout.sort)) initial.sessionSort = layout.sort
      }
      localStorage.setItem(claimedKey, '1')
    }
  } catch {
    // Invalid or unavailable device storage falls back to in-memory preferences.
  }
  const appearance = ref(initial)
  const collapsed = ref(new Set(folds))
  const system = window.matchMedia(SYSTEM_THEME_QUERY)
  const systemDark = ref(system.matches)
  const theme = computed(() => resolveTheme(appearance.value.theme, systemDark.value))
  function systemChanged(event: MediaQueryListEvent) {
    systemDark.value = event.matches
  }
  function setTheme(value: Appearance['theme']) {
    appearance.value.theme = value
  }
  system.addEventListener('change', systemChanged)
  watch(theme, applyDocumentTheme, { immediate: true, flush: 'sync' })
  watch(() => appearance.value.theme, rememberDocumentTheme, { immediate: true, flush: 'sync' })
  watch(appearance, (value) => saveAppearance(value, key), { deep: true, immediate: true, flush: 'sync' })
  watch(
    () => [...collapsed.value],
    (values) => {
      try {
        localStorage.setItem(foldedKey, JSON.stringify(values.slice(-2000)))
      } catch {
        // Persistence is optional for device-only preferences.
      }
    },
    { immediate: true, flush: 'sync' },
  )
  onBeforeUnmount(() => system.removeEventListener('change', systemChanged))
  function clearDevice() {
    appearance.value = defaults()
    collapsed.value = new Set()
    try {
      localStorage.removeItem(key)
      localStorage.removeItem(foldedKey)
    } catch {
      // The in-memory layout has already been cleared.
    }
  }
  return { appearance, collapsed, theme, setTheme, clearDevice }
}
