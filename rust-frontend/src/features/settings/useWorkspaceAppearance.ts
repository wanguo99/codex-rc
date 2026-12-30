import { computed, onBeforeUnmount, ref, shallowRef, triggerRef, watch } from 'vue'
import { defaults, loadAppearance, saveAppearance } from '../../appearance'
import { sharedSettings } from '../../domain/appearance'
import type { AppearancePort } from '../../ports/appearance'
import { usePersonalPreferences } from './usePersonalPreferences'
import { appearanceKeys } from '../../browserStorage'
import {
  applyDocumentTheme,
  rememberDocumentTheme,
  resolveTheme,
  SYSTEM_THEME_QUERY,
} from '../../shared/browser/documentTheme'
import type { IdentityContext, SessionRef } from '../../domain/scope'

type AlertCheck = (scope: SessionRef) => boolean

export function useWorkspaceAppearance(
  port: AppearancePort,
  identity: IdentityContext,
  editing: () => boolean,
  captureAlerts: () => AlertCheck,
  notify: (message: string) => void,
) {
  // Identity is verified before the workspace mounts. Keep the layout through a
  // device rotation for the same principal, scoped to this origin and workspace.
  const { key, claimedKey } = appearanceKeys(identity)
  let initial = defaults()
  try {
    if (localStorage.getItem(key)) {
      initial = loadAppearance(key)
    } else if (!localStorage.getItem(claimedKey)) {
      initial = loadAppearance()
      localStorage.setItem(claimedKey, '1')
    }
  } catch {
    // Invalid or unavailable device storage falls back to in-memory preferences.
  }
  const appearance = ref(initial)
  // A preference reply can arrive after the media value changed but before
  // its event. Read the current value on both preference and system changes.
  const system = shallowRef(window.matchMedia(SYSTEM_THEME_QUERY))
  const theme = computed(() => resolveTheme(appearance.value.theme, system.value.matches))
  function systemChanged() {
    triggerRef(system)
  }
  const { hasRevision, ...preferences } = usePersonalPreferences(
    port,
    appearance,
    editing,
    captureAlerts,
    notify,
  )
  system.value.addEventListener('change', systemChanged)
  watch(theme, applyDocumentTheme, { immediate: true, flush: 'sync' })
  watch(() => appearance.value.theme, rememberDocumentTheme, { immediate: true, flush: 'sync' })
  watch(appearance, (value) => saveAppearance(value, key), { deep: true, immediate: true, flush: 'sync' })
  onBeforeUnmount(() => system.value.removeEventListener('change', systemChanged))
  function clearDevice() {
    appearance.value = hasRevision() ? { ...defaults(), ...sharedSettings(appearance.value) } : defaults()
    try {
      localStorage.removeItem(key)
    } catch {
      // The in-memory layout has already been cleared.
    }
  }
  return { appearance, theme, clearDevice, ...preferences }
}
