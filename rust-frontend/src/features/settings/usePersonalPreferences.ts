import { computed, onMounted, onBeforeUnmount, ref, shallowRef, type Ref } from 'vue'
import type { Appearance } from '../../appearance'
import {
  sharedSettings,
  matchesSession,
  type PersonalSettings,
  type SessionScope,
  type PlanStageOrder,
  type StageSort,
  type SessionMenuKey,
  type SessionAction,
} from '../../domain/appearance'
import type { SessionRef } from '../../domain/scope'
import type { AppearancePort, PersonalSnapshot } from '../../ports/appearance'

const REVISION_CONFLICT = '其他设备已修改设置，请重新打开设置。'
type PersonalPatch = Partial<PersonalSettings>
type PersonalEdit = PersonalPatch | ((current: Appearance) => PersonalPatch | 'unchanged' | undefined)
const sessionId = ({ target, threadId }: SessionScope) => JSON.stringify([target, threadId])

export function usePersonalPreferences(
  port: AppearancePort,
  appearance: Ref<Appearance>,
  editing: () => boolean,
  captureAlerts: () => (scope: SessionRef) => boolean,
  notify: (message: string) => void,
) {
  const syncError = ref('')
  const saving = ref(false)
  const loaded = ref(false)
  const muted = computed(() => new Set(appearance.value.mutedSessions.map(sessionId)))
  const isMuted = (scope: SessionScope) => !!muted.value.size && muted.value.has(sessionId(scope))
  const unchanged = shallowRef<(scope: SessionRef) => boolean>()
  const canNotify = (scope: SessionRef) =>
    loaded.value && !isMuted(scope) && (!unchanged.value || unchanged.value(scope))
  let revision = 0
  let muteRevision = 0
  let retryAt = 0
  let panelRevision = 0
  const controller = new AbortController()
  const lifetime = AbortSignal.any([controller.signal, port.deviceLifetime()])
  let pending: Promise<void> | undefined
  let writing: Promise<boolean> | undefined
  let reconciliations = 0
  // Reconnect has no revision. Only a read started after that reconnect can
  // confirm the list, even when a pending write or its recovery succeeds.
  let reconnect: symbol | undefined
  function apply(view: PersonalSnapshot) {
    if (lifetime.aborted || view.revision < muteRevision) return
    revision = view.revision
    if (view.settings) appearance.value = { ...appearance.value, ...view.settings }
    if (!reconnect) unchanged.value = undefined
    retryAt = 0
    syncError.value = ''
  }
  async function readPersonal(once = false) {
    try {
      while (!lifetime.aborted) {
        const requested = muteRevision
        const connection = reconnect
        const view = await port.read(lifetime, once)
        if (connection !== reconnect) continue
        // Do not publish an old list, even for a single render on first load.
        // Coalesce all mute changes received during this read into one retry.
        if (view.revision >= Math.max(muteRevision, revision)) {
          reconnect = undefined
          apply(view)
          return
        }
        if (once || requested === muteRevision) throw new Error('Stale appearance revision')
      }
    } catch (error) {
      const { retryAfterMs } = port.failure(error)
      if (retryAfterMs) retryAt = performance.now() + retryAfterMs
      if (!lifetime.aborted)
        syncError.value = unchanged.value
          ? '正在重新核对勿扰设置，暂缓新提醒。'
          : '个人设置同步失败，正在沿用本机设置。'
    } finally {
      if (once) reconciliations++
      pending = undefined
      if (!lifetime.aborted && !unchanged.value) loaded.value = true
    }
  }
  function refresh(): Promise<void> | undefined {
    if (lifetime.aborted || (unchanged.value && performance.now() < retryAt)) return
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
    if (lifetime.aborted || (next !== undefined && next <= revision)) return
    if (next !== undefined) muteRevision = Math.max(muteRevision, next)
    else reconnect = Symbol()
    unchanged.value ??= captureAlerts()
    if (writing) {
      const before = reconciliations
      await writing
      // An event received during the write shares its recovery read. A failed
      // read keeps alerts fenced until the regular retry, without a second GET.
      if (reconciliations !== before) return
    }
    if (lifetime.aborted || (next !== undefined && next <= revision)) return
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
    controller.abort()
    window.removeEventListener('focus', foreground)
    document.removeEventListener('visibilitychange', foreground)
  })
  function savePersonal(changes: PersonalEdit, expected?: number, confirm?: () => boolean) {
    if (saving.value || lifetime.aborted) return Promise.resolve(false)
    saving.value = true
    writing = writePersonal(changes, expected, confirm)
    return writing
  }
  async function writePersonal(changes: PersonalEdit, expected?: number, confirm?: () => boolean) {
    try {
      await pending
      if (lifetime.aborted) return false
      // A remote mute updates the workspace immediately, but an already open
      // settings editor must never save its old list against the new revision.
      if (revision < muteRevision || (expected !== undefined && expected !== revision)) {
        syncError.value = REVISION_CONFLICT
        return false
      }
      // Derive collection edits from the same snapshot as the revision in the PUT.
      const patch = typeof changes === 'function' ? changes(appearance.value) : changes
      if (patch === 'unchanged') return true
      if (!patch) {
        if (confirm) {
          await readPersonal(true)
          return confirm()
        }
        syncError.value = '会话菜单已在其他页面修改，请取消后重新编辑。'
        return false
      }
      const settings = { ...sharedSettings(appearance.value), ...patch }
      const view = await port.save(revision, settings)
      if (lifetime.aborted) return false
      if (view.revision < muteRevision) {
        await readPersonal(true)
        if (!lifetime.aborted) syncError.value = REVISION_CONFLICT
        return false
      }
      apply(view)
      if (expected !== undefined) panelRevision = revision
      return true
    } catch (error) {
      if (lifetime.aborted) return false
      const { conflict, skipRead } = port.failure(error)
      // Hold the write lock through the read, including when our own E08
      // arrives before the missing receipt. Never replay an unconfirmed PUT.
      if (!skipRead) {
        await readPersonal(true)
        if (confirm) return !lifetime.aborted && !syncError.value && confirm()
      }
      if (!lifetime.aborted)
        syncError.value = conflict ? REVISION_CONFLICT : '个人设置未确认保存，请重新打开设置核对。'
      return false
    } finally {
      writing = undefined
      saving.value = false
    }
  }
  async function toggleMute(row: SessionRef) {
    const { target, threadId } = row
    const matches = matchesSession(row)
    const enabled = !isMuted(row)
    const saved = await savePersonal((current) => {
      const mutedSessions = current.mutedSessions.filter((item) => !matches(item))
      if (enabled) mutedSessions.push({ target, threadId })
      return { mutedSessions }
    })
    if (!saved && !lifetime.aborted) notify(syncError.value)
  }
  function setTheme(theme: Appearance['theme']) {
    void savePersonal({ theme })
  }
  function savePanel(value: Appearance) {
    // Stage order is edited in the plan window, outside the Settings reset.
    return savePersonal(
      { ...sharedSettings(value), planStageOrder: appearance.value.planStageOrder },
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
    const saved = await savePersonal(
      { planStageOrder: order },
      undefined,
      () => appearance.value.planStageOrder === order,
    )
    pendingOrder.value = undefined
    if (!lifetime.aborted && (!saved || revision < muteRevision || appearance.value.planStageOrder !== order))
      notify('阶段排序未能保存，请重试。')
  }
  async function saveMenuActions(key: SessionMenuKey, actions: SessionAction[], original: SessionAction[]) {
    // Check again after an in-flight settings read, using the same snapshot
    // as the revision. Never submit a stale order on a newer revision.
    const match = (a: SessionAction[], b: SessionAction[]) =>
      a.length === b.length && a.every((id, i) => id === b[i])
    const confirmed = () =>
      !lifetime.aborted &&
      !syncError.value &&
      revision > 0 &&
      revision >= muteRevision &&
      match(appearance.value[key], actions)
    return savePersonal(
      (current) => {
        if (confirmed()) return 'unchanged'
        if (match(current[key], original)) return { [key]: [...actions] }
      },
      undefined,
      confirmed,
    )
  }
  return {
    hasRevision: () => revision > 0,
    setTheme,
    preparePanel,
    refreshMutes,
    retryMutes,
    loaded,
    isMuted,
    toggleMute,
    canNotify,
    readingRevision: () =>
      !lifetime.aborted && loaded.value && !syncError.value && appearance.value.syncReading
        ? revision
        : undefined,
    savePanel,
    stageSort,
    saveMenuActions,
    savePersonal,
    saving,
    syncError,
  }
}
