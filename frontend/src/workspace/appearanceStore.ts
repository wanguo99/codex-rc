import { request, ApiError, type ApiSchema } from '../api'
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { defaults, loadAppearance, saveAppearance, type Appearance } from '../appearance'
import { appearanceKeys } from '../browserStorage'
import { applyDocumentTheme, rememberDocumentTheme, resolveTheme, SYSTEM_THEME_QUERY } from '../documentTheme'
import type { IdentityContext } from '../domain/scope'
import { isSortMode } from '../sessionSorting'

type PersonalPatch = Partial<ApiSchema<'PersonalSettings'>>
type PersonalEdit = PersonalPatch | ((current: Appearance) => PersonalPatch)

function readFolded(value: unknown): string[] {
  return Array.isArray(value)
    ? value
        .filter((id): id is string => typeof id === 'string' && /^cwd:[0-9a-f]{16}$/.test(id))
        .slice(0, 2000)
    : []
}

function personal({
  theme,
  chatWidth,
  statusFields,
  renderAllMessages,
  autoInteractionPopup,
  popupExceptions,
  pushFollowsPopup,
  terminalPasteEnter,
  notifications,
  syncReading,
  confirmSystemPaste,
}: Appearance): ApiSchema<'PersonalSettings'> {
  return {
    theme,
    chatWidth,
    statusFields,
    renderAllMessages,
    autoInteractionPopup,
    popupExceptions,
    pushFollowsPopup,
    terminalPasteEnter,
    notifications,
    syncReading,
    confirmSystemPaste,
  }
}

export function useWorkspaceAppearance(identity: IdentityContext, editing: () => boolean) {
  // Identity is verified before the workspace mounts. Keep the layout through a
  // device rotation for the same principal, scoped to this origin and workspace.
  const { key, foldedKey, claimedKey, layoutKey } = appearanceKeys(identity)
  let initial = defaults()
  let folds: string[] = []
  try {
    if (localStorage.getItem(key)) {
      initial = loadAppearance(key)
      folds = readFolded(JSON.parse(localStorage.getItem(foldedKey) || '[]'))
    } else if (!localStorage.getItem(claimedKey)) {
      initial = loadAppearance()
      const layout = JSON.parse(localStorage.getItem(layoutKey) || '{}')
      if (layout.view === 'flat' || layout.view === 'directory') initial.sessionLayout = layout.view
      if (isSortMode(layout.sort)) initial.sessionSort = layout.sort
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
  const endpoint = '/api/v2/appearance'
  const syncError = ref('')
  const saving = ref(false)
  const loaded = ref(false)
  let revision = 0
  let disposed = false
  let pending: Promise<void> | undefined
  let writing: Promise<boolean> | undefined
  function apply(view: ApiSchema<'AppearanceView'>) {
    if (disposed) return
    revision = view.revision
    if (view.settings) appearance.value = { ...appearance.value, ...view.settings }
    syncError.value = ''
  }
  async function refresh() {
    // A newly opened panel copies the settings after refresh resolves. Never
    // give it an older snapshot paired with a just-committed revision.
    while (saving.value) await writing
    if (disposed) return
    pending ??= request<ApiSchema<'AppearanceView'>>(endpoint)
      .then(apply)
      .catch(() => {
        if (!disposed) syncError.value = '个人设置同步失败，正在沿用本机设置。'
      })
      .finally(() => {
        loaded.value = true
        pending = undefined
      })
    return pending
  }
  function foreground() {
    if (!document.hidden && !editing()) void refresh()
  }
  onMounted(() => {
    void refresh()
    window.addEventListener('focus', foreground)
    document.addEventListener('visibilitychange', foreground)
  })
  onBeforeUnmount(() => {
    disposed = true
    window.removeEventListener('focus', foreground)
    document.removeEventListener('visibilitychange', foreground)
  })
  function savePersonal(changes: PersonalEdit) {
    if (saving.value || disposed) return Promise.resolve(false)
    saving.value = true
    return (writing = commit(changes))
  }
  async function commit(changes: PersonalEdit) {
    try {
      await pending
      if (disposed) return false
      // Derive collection edits from the same snapshot as the revision in the PUT.
      const patch = typeof changes === 'function' ? changes(appearance.value) : changes
      const body: ApiSchema<'AppearanceChange'> = {
        revision,
        settings: { ...personal(appearance.value), ...patch },
      }
      apply(await request<ApiSchema<'AppearanceView'>>(endpoint, body, 'PUT'))
      return !disposed
    } catch (e) {
      if (!disposed)
        syncError.value =
          e instanceof ApiError && e.status === 409
            ? '其他设备已修改设置，请重新打开设置。'
            : '个人设置未确认保存，请重新打开设置核对。'
      return false
    } finally {
      saving.value = false
    }
  }
  function setTheme(theme: Appearance['theme']) {
    void savePersonal({ theme })
  }
  function savePanel(value: Appearance) {
    return savePersonal(personal(value))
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
    appearance.value = revision ? { ...defaults(), ...personal(appearance.value) } : defaults()
    collapsed.value = new Set()
    try {
      localStorage.removeItem(key)
      localStorage.removeItem(foldedKey)
    } catch {
      // The in-memory layout has already been cleared.
    }
  }
  return {
    appearance,
    collapsed,
    theme,
    setTheme,
    clearDevice,
    refresh,
    loaded,
    readingRevision: () =>
      !disposed && loaded.value && !syncError.value && appearance.value.syncReading ? revision : undefined,
    savePanel,
    savePersonal,
    saving,
    syncError,
  }
}
