import { request, ApiError, type ApiSchema } from '../api'
import { computed, onMounted, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import {
  defaults,
  loadAppearance,
  personalDefaults,
  saveAppearance,
  type Appearance,
  type PlanStageOrder,
  type StageSort,
  type SessionAction,
  type SessionMenuKey,
  type SessionScope,
} from '../appearance'
import { appearanceKeys } from '../browserStorage'
import { applyDocumentTheme, rememberDocumentTheme, resolveTheme, SYSTEM_THEME_QUERY } from '../documentTheme'
import type { IdentityContext, SessionRef } from '../domain/scope'

type Personal = ApiSchema<'PersonalSettings'>
type PersonalKey = keyof ReturnType<typeof personalDefaults>
type PersonalPatch = Partial<Personal>
type PersonalEdit = PersonalPatch | ((current: Appearance) => PersonalPatch | 'unchanged' | undefined)

const sessionId = ({ target, threadId }: SessionScope) => JSON.stringify([target, threadId])

const personalKeys = Object.keys(personalDefaults() satisfies Personal) as PersonalKey[]
function personal(value: Appearance): Personal {
  return Object.fromEntries(personalKeys.map((key) => [key, value[key]])) as Personal
}

type AlertCheck = (scope: SessionRef) => boolean

export function useWorkspaceAppearance(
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
  const muted = computed(() => new Set(appearance.value.mutedSessions.map(sessionId)))
  const isMuted = (scope: SessionScope) => !!muted.value.size && muted.value.has(sessionId(scope))
  const unchanged = shallowRef<AlertCheck>()
  const canNotify = (scope: SessionRef) =>
    loaded.value && !isMuted(scope) && (!unchanged.value || unchanged.value(scope))
  let revision = 0
  let muteRevision = 0
  let retryAt = 0
  let panelRevision = 0
  let disposed = false
  let pending: Promise<void> | undefined
  let writing: Promise<boolean> | undefined
  function apply(view: ApiSchema<'AppearanceView'>) {
    if (disposed || view.revision < muteRevision) return
    revision = view.revision
    if (view.settings) appearance.value = { ...appearance.value, ...view.settings }
    unchanged.value = undefined
    retryAt = 0
    syncError.value = ''
  }
  async function readPersonal() {
    try {
      while (!disposed) {
        const requested = muteRevision
        const view = await request<ApiSchema<'AppearanceView'>>(endpoint)
        // Do not publish an old list, even for a single render on first load.
        // Coalesce all mute changes received during this read into one retry.
        if (view.revision >= muteRevision) {
          apply(view)
          return
        }
        if (requested === muteRevision) throw new Error('Stale appearance revision')
      }
    } catch (error) {
      if (error instanceof ApiError && error.retryAfterMs) retryAt = performance.now() + error.retryAfterMs
      if (!disposed)
        syncError.value = unchanged.value
          ? '正在重新核对勿扰设置，暂缓新提醒。'
          : '个人设置同步失败，正在沿用本机设置。'
    } finally {
      pending = undefined
      if (!disposed && !unchanged.value) loaded.value = true
    }
  }
  function refresh(): Promise<void> | undefined {
    if (disposed || (unchanged.value && performance.now() < retryAt)) return
    // Opening Settings during a quick action must not seed the editor with a
    // pre-save copy that could later overwrite the just-confirmed mute list.
    if (writing) return writing.then(() => refresh())
    pending ??= readPersonal()
    return pending
  }
  async function preparePanel() {
    await refresh()
    panelRevision = revision
  }
  async function refreshMutes(next?: number) {
    // A new settings revision can arrive before our own PUT response, or
    // while a GET still holds an older snapshot. On reconnect we can also
    // have missed the event entirely, so verify before allowing new alerts.
    if (disposed || (next !== undefined && next <= revision)) return
    if (next !== undefined) muteRevision = Math.max(muteRevision, next)
    unchanged.value ??= captureAlerts()
    if (writing) await writing
    if (disposed || (next !== undefined && next <= revision)) return
    await refresh()
  }
  function retryMutes() {
    if (unchanged.value && !pending && !writing) void refresh()
  }
  function foreground() {
    if (!document.hidden && (!editing() || unchanged.value)) void refresh()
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
  function savePersonal(changes: PersonalEdit, expected?: number) {
    if (saving.value || disposed) return Promise.resolve(false)
    saving.value = true
    writing = writePersonal(changes, expected)
    return writing
  }
  async function writePersonal(changes: PersonalEdit, expected?: number) {
    try {
      await pending
      if (disposed) return false
      // A remote mute updates the workspace immediately, but an already open
      // settings editor must never save its old list against the new revision.
      if (revision < muteRevision || (expected !== undefined && expected !== revision)) {
        syncError.value = '其他设备已修改设置，请重新打开设置。'
        return false
      }
      // Derive collection edits from the same snapshot as the revision in the PUT.
      const patch = typeof changes === 'function' ? changes(appearance.value) : changes
      if (patch === 'unchanged') return true
      if (!patch) {
        syncError.value = '会话菜单已在其他页面修改，请取消后重新编辑。'
        return false
      }
      const body: ApiSchema<'AppearanceChange'> = {
        revision,
        settings: { ...personal(appearance.value), ...patch },
      }
      apply(await request<ApiSchema<'AppearanceView'>>(endpoint, body, 'PUT'))
      if (expected !== undefined) panelRevision = revision
      return !disposed
    } catch (e) {
      if (!disposed)
        syncError.value =
          e instanceof ApiError && e.status === 409
            ? '其他设备已修改设置，请重新打开设置。'
            : '个人设置未确认保存，请重新打开设置核对。'
      return false
    } finally {
      writing = undefined
      saving.value = false
    }
  }
  function setTheme(theme: Appearance['theme']) {
    void savePersonal({ theme })
  }
  function savePanel(value: Appearance) {
    // Stage order is edited in the plan window, outside the Settings reset.
    return savePersonal(
      { ...personal(value), planStageOrder: appearance.value.planStageOrder },
      panelRevision,
    )
  }
  const pendingOrder = ref<PlanStageOrder>()
  const stageSort = computed<StageSort>(() => ({
    value: pendingOrder.value ?? appearance.value.planStageOrder,
    change: loaded.value && !saving.value && !pendingOrder.value ? saveStageOrder : undefined,
  }))
  async function saveStageOrder(order: PlanStageOrder) {
    // Preview immediately, cache only confirmed values. Reconcile a rejected
    // or lost response once without replaying the write.
    pendingOrder.value = order
    if (!(await savePersonal({ planStageOrder: order }))) await refresh()
    pendingOrder.value = undefined
    if (
      !disposed &&
      (syncError.value || revision < muteRevision || appearance.value.planStageOrder !== order)
    )
      notify('阶段排序未能保存，请重试。')
  }
  async function saveMenuActions(key: SessionMenuKey, actions: SessionAction[], original: SessionAction[]) {
    // Check again after an in-flight settings read, using the same snapshot
    // as the revision. Never submit a stale order on a newer revision.
    const match = (a: SessionAction[], b: SessionAction[]) =>
      a.length === b.length && a.every((id, i) => id === b[i])
    const confirmed = () =>
      !disposed &&
      !syncError.value &&
      revision > 0 &&
      revision >= muteRevision &&
      match(appearance.value[key], actions)
    const saved = await savePersonal((current) => {
      if (confirmed()) return 'unchanged'
      if (match(current[key], original)) return { [key]: [...actions] }
    })
    if (saved || disposed) return saved
    // A peer may already have committed this exact draft. Reconcile once,
    // including after a lost response, without issuing another write.
    await refresh()
    return confirmed()
  }
  system.addEventListener('change', systemChanged)
  watch(theme, applyDocumentTheme, { immediate: true, flush: 'sync' })
  watch(() => appearance.value.theme, rememberDocumentTheme, { immediate: true, flush: 'sync' })
  watch(appearance, (value) => saveAppearance(value, key), { deep: true, immediate: true, flush: 'sync' })
  onBeforeUnmount(() => system.removeEventListener('change', systemChanged))
  function clearDevice() {
    appearance.value = revision ? { ...defaults(), ...personal(appearance.value) } : defaults()
    try {
      localStorage.removeItem(key)
    } catch {
      // The in-memory layout has already been cleared.
    }
  }
  return {
    appearance,
    theme,
    setTheme,
    clearDevice,
    preparePanel,
    refreshMutes,
    retryMutes,
    loaded,
    isMuted,
    canNotify,
    readingRevision: () =>
      !disposed && loaded.value && !syncError.value && appearance.value.syncReading ? revision : undefined,
    savePanel,
    stageSort,
    saveMenuActions,
    savePersonal,
    saving,
    syncError,
  }
}
