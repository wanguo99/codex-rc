<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, request } from './api'
import ChatItem from './ChatItem.vue'
import CentralControls from './CentralControls.vue'
import WorkingIndicator from './WorkingIndicator.vue'
import CentralStatusBar from './CentralStatusBar.vue'
import { recentInputs, extendInputs } from './composerHistory'
import type { PromptLibrary } from './promptLibrary'
import CentralInteractions from './CentralInteractions.vue'
import CentralLifecycle from './CentralLifecycle.vue'
import MoreDots from './MoreDots.vue'
import {
  useCentralDrafts,
  useCentralUsage,
  createPresentedInteractions,
  sessionKey,
  targetPath,
  type CentralRow,
  type TargetVersions,
} from './centralScope'
import {
  listRows,
  sections,
  sampleOrder,
  sectionKey,
  directoryKey,
  type ViewMode,
  type SortMode,
  type Filter,
} from './centralCatalog'
import { SORT_OPTIONS, isSortMode } from './sessionSorting'
import { useCentralPreferences } from './centralPreferences'
import CentralBatch from './CentralBatch.vue'
import TagEditor from './TagEditor.vue'
import TagDots from './TagDots.vue'
import { editTags, batchTags, tagsFor, tagFingerprint, matchesTag, type SessionTag } from './sessionTags'
import CentralOperationHistory from './CentralOperationHistory.vue'
import CentralNotificationPanel from './CentralNotificationPanel.vue'
import HistorySearchPanel from './HistorySearchPanel.vue'
import { loadAppearance, saveAppearance } from './appearance'
import { copyText } from './markdown'
import TurnActivity from './TurnActivity.vue'
import type { Turn } from './types'
import { mergePages, mergeLive } from './transcript'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Row = CentralRow
type Transcript = Omit<Schema<'TargetTranscript'>, 'turns'> & { turns: Turn[] }
type ResumePoint = { target: string; epoch: string; thread: string; anchor?: string; depth: number }
const props = defineProps<{
  deviceId: string
  templateLibrary: PromptLibrary
  openRef?: { target: string; thread: string | null } | null
}>()
const emit = defineEmits<{ fail: [error: unknown]; opened: [] }>()
const prefs = useCentralPreferences()
const groups = ref<Schema<'CatalogGroup'>[]>([]),
  selectedTarget = ref(''),
  search = ref(''),
  query = ref('')
const filter = ref<Filter>('all')
const tagFilter = ref('')
const tagEditor = ref<{
  target: string
  epoch: string
  thread?: string
  title: string
  baseline: string
} | null>(null)
const tagEditorBusy = ref(false),
  tagEditorError = ref('')
const viewMode = ref<ViewMode>('flat'),
  sortMode = ref<SortMode>('recent')
const mobileToolbarOpen = ref(false)
const folded = ref<string[]>([]),
  listPane = ref<HTMLElement | null>(null),
  searchOpen = ref(false),
  searchToggle = ref<HTMLButtonElement | null>(null),
  searchInput = ref<HTMLInputElement | null>(null)
const searchVisible = computed(() => searchOpen.value || !!search.value || !!query.value)
function closeSearch() {
  const applied = !!query.value
  search.value = ''
  searchOpen.value = false
  if (applied) find()
  void nextTick(() => searchToggle.value?.focus({ preventScroll: true }))
}
function toggleSearch() {
  if (searchVisible.value) closeSearch()
  else {
    searchOpen.value = true
    void nextTick(() => searchInput.value?.focus({ preventScroll: true }))
  }
}
function topList() {
  void nextTick(() => {
    if (listPane.value) listPane.value.scrollTop = 0
  })
}
function changeView() {
  if (sortMode.value === 'recent' || sortMode.value === 'directory')
    sortMode.value = viewMode.value === 'directory' ? 'directory' : 'recent'
  topList()
}
function toggleFolder(id: string) {
  const key = sectionKey(id)
  folded.value = folded.value.includes(key) ? folded.value.filter((k) => k !== key) : [...folded.value, key]
}
watch([viewMode, sortMode, folded], () => {
  try {
    localStorage.setItem(
      'codex-rc-central-layout-v1',
      JSON.stringify({ view: viewMode.value, sort: sortMode.value, folded: folded.value }),
    )
  } catch {}
})

const archived = computed(() => filter.value === 'archived')
const loading = ref(false),
  catalogError = ref(''),
  messageError = ref('')
const selected = ref<Row | null>(null),
  history = ref<Transcript | null>(null)
const historyBusy = ref(false),
  moreFor = ref(''),
  pane = ref<HTMLElement | null>(null)
const usage = useCentralUsage()
const limits = computed(() => usage.value(selected.value)?.value ?? null)
const quotaStale = computed(() => usage.value(selected.value)?.stale ?? false)
const modelCatalog = ref<Schema<'ModelsResponse'> | null>(null),
  modelsOpen = ref(false)
const historySearchOpen = ref(false)
const scanning = ref(false)
const detailsOpen = ref(false),
  details = ref<Schema<'TargetDetails'> | null>(null),
  detailsError = ref('')
const controlRevision = ref(0)
const autoInteractionPopup = ref(loadAppearance().autoInteractionPopup)
const interactionRow = ref<Row | null>(null)
const lifecycleOpen = ref(false)
const auxPanel = ref<'history' | 'notifications' | null>(null)
const showBatch = ref(false)
const batchPanel = ref<InstanceType<typeof CentralBatch> | null>(null)
const historyTarget = ref('')
const notificationNotice = ref('')
const copyNotice = ref('')
let copyTimer: number | undefined
function resumeCopied() {
  copyNotice.value = '已复制终端恢复命令，请在对应运行环境的终端执行。'
  clearTimeout(copyTimer)
  copyTimer = window.setTimeout(() => (copyNotice.value = ''), 2400)
}

function openHistory(target = selectedTarget.value) {
  historyTarget.value = target
  auxPanel.value = 'history'
}
async function batchPreference(
  target: string,
  epoch: string,
  ids: string[],
  action: 'tag-add' | 'tag-remove' | 'pin' | 'unpin' | 'read',
  tagId: string,
) {
  const scope = { target, epoch }
  if (reconnecting.value || lastTargets?.[target]?.epoch !== epoch || ids.length > 20) return false
  const candidates = rows.value.filter(
    (r) => r.target === target && r.epoch === epoch && ids.includes(r.thread.id),
  )
  if (
    candidates.length !== ids.length ||
    (action === 'read' && candidates.some((r) => !r.thread.lastAgentVersion))
  )
    return false
  return prefs.change(scope, (data) => {
    if (action === 'read') {
      for (const row of candidates) data.seen[row.thread.id] = row.thread.lastAgentVersion!
    } else if (action === 'tag-add' || action === 'tag-remove') {
      Object.assign(data, batchTags(data, ids, tagId, action === 'tag-add'))
    } else {
      data.pins =
        action === 'pin' ? [...new Set([...data.pins, ...ids])] : data.pins.filter((id) => !ids.includes(id))
    }
  })
}
function batchChanged() {
  controlRevision.value++
  scheduleCatalog()
}
function toggleBatch() {
  if (batchPanel.value?.busy) return
  showBatch.value = !showBatch.value
  if (showBatch.value && innerWidth <= 760 && selected.value) closeChat()
}
function selectCatalogRow(row: Row) {
  if (showBatch.value) {
    if (batchPanel.value && !batchPanel.value.rowDisabled(row))
      batchPanel.value.toggleRow(row, !batchPanel.value.rowChecked(row))
  } else void readMessages(row)
}
function batchHistory(target: string) {
  showBatch.value = false
  openHistory(target)
}

const lifecycleRow = ref<Row | null>(null)
const lifecycleTargets = computed(() =>
  groups.value
    .filter((g) => g.available && g.page)
    .map((g) => ({ id: g.targetId, label: g.label, epoch: g.page!.epoch })),
)
const canCreateSession = computed(() =>
  Boolean(
    lifecycleTargets.value.length &&
    !reconnecting.value &&
    !lifecycleOpen.value &&
    !auxPanel.value &&
    !tagEditor.value &&
    !historySearchOpen.value,
  ),
)
function openCreateSession(event: MouseEvent) {
  if (canCreateSession.value) openLifecycle(null, event)
}
defineExpose({ canCreateSession, openCreateSession })
let lifecycleFocus: HTMLElement | null = null
function openLifecycle(row: Row | null, event: MouseEvent) {
  if (reconnecting.value || auxPanel.value || tagEditor.value) return
  lifecycleFocus = event.currentTarget as HTMLElement
  lifecycleRow.value = row
  lifecycleOpen.value = true
}
function closeLifecycle() {
  lifecycleOpen.value = false
  lifecycleRow.value = null
  const focus = lifecycleFocus
  lifecycleFocus = null
  void nextTick(() => focus?.isConnected && focus.focus({ preventScroll: true }))
}
async function lifecycleCompleted(operation: Schema<'OperationView'>) {
  closeLifecycle()
  if (operation.action === 'create' && operation.threadId) {
    selectedTarget.value = operation.targetId
    filter.value = 'all'
    search.value = ''
    await nextTick()
    find()
    const epoch = lastTargets?.[operation.targetId]?.epoch
    if (epoch) resumePoint = { target: operation.targetId, epoch, thread: operation.threadId, depth: 1 }
    scheduleCatalog()
  } else {
    if (
      operation.action !== 'rename' &&
      selected.value?.target === operation.targetId &&
      selected.value.thread.id === operation.threadId
    )
      closeChat()
    controlRevision.value++
    scheduleCatalog()
  }
}
const interactionAutomatic = ref(false)
const interactionPanel = ref<InstanceType<typeof CentralInteractions> | null>(null)
let interactionFocus: HTMLElement | null = null
const presentedInteractions = createPresentedInteractions()
const markPresented = presentedInteractions.mark
function rememberInteractionFocus(event: FocusEvent) {
  const previous = event.relatedTarget
  if (previous instanceof HTMLElement && !previous.closest('.central-interaction-dock'))
    interactionFocus = previous
}
function openInteraction(row: Row, event?: MouseEvent, automatic = false) {
  if (
    archived.value ||
    reconnecting.value ||
    lifecycleOpen.value ||
    auxPanel.value ||
    interactionPanel.value?.busy
  )
    return
  if (automatic && interactionRow.value) return
  if (lastTargets && lastTargets[row.target]?.epoch !== row.epoch) return
  interactionFocus = automatic
    ? null
    : ((event?.currentTarget as HTMLElement | null) ??
      (document.activeElement instanceof HTMLElement ? document.activeElement : null))
  interactionAutomatic.value = automatic
  const current = interactionRow.value
  if (
    current &&
    rowKey(current.target, current.epoch, current.thread.id) === rowKey(row.target, row.epoch, row.thread.id)
  ) {
    if (!automatic) void nextTick(() => interactionPanel.value?.focusForAction())
    return
  }
  interactionRow.value = row
}
function closeInteraction(restoreFocus = true) {
  const focus = interactionFocus
  const restore = restoreFocus && interactionPanel.value?.containsFocus()
  interactionRow.value = null
  interactionAutomatic.value = false
  interactionFocus = null
  if (restore)
    void nextTick(() => {
      if (
        !interactionRow.value &&
        focus?.isConnected &&
        (document.activeElement === document.body || document.activeElement === focus)
      )
        focus.focus({ preventScroll: true })
    })
}
watch(autoInteractionPopup, (value) => {
  saveAppearance({ ...loadAppearance(), autoInteractionPopup: value })
  if (!value) {
    presentedInteractions.clear()
    if (interactionAutomatic.value) closeInteraction()
  }
})
const draftStore = useCentralDrafts()
const templates = props.templateLibrary.items
const controlImages = computed(() => draftStore.attachments(selected.value))
const controlDraft = computed(() => draftStore.draft(selected.value))
function updateImages(target: string, epoch: string, thread: string, value: string[]) {
  if (!active || reconnecting.value || (lastTargets && lastTargets[target]?.epoch !== epoch)) return
  draftStore.updateImages(target, epoch, thread, value)
}
function updateDraft(target: string, epoch: string, thread: string, value: string) {
  if (!active || reconnecting.value || (lastTargets && lastTargets[target]?.epoch !== epoch)) return
  draftStore.updateDraft(target, epoch, thread, value)
}
type Preview = {
  id: string
  text: string
  startedAtMs: number
  expectedTurnId: string | null
  baseline: string[]
  state?: Schema<'OperationView'>['state']
  confirmedAt?: number
}
const optimistic = ref<Preview[]>([])
const inputHistory = computed(() =>
  recentInputs(
    history.value?.turns ?? [],
    optimistic.value.filter((row) => row.state === 'confirmed').map((row) => row.text),
  ),
)
async function loadInputHistory(initial: readonly string[], signal: AbortSignal) {
  const row = selected.value
  if (!row || reconnecting.value || archived.value) return [...initial]
  return extendInputs(
    initial,
    history.value?.nextCursor ?? null,
    async (cursor, pageSignal) => {
      const data = await request<Transcript>(
        targetPath(row.target) +
          '/threads/' +
          encodeURIComponent(row.thread.id) +
          '/transcript?' +
          new URLSearchParams({ archived: 'false', cursor }),
        undefined,
        'GET',
        pageSignal,
      )
      if (
        signal.aborted ||
        selected.value?.target !== row.target ||
        selected.value?.epoch !== row.epoch ||
        selected.value.thread.id !== row.thread.id ||
        data.targetId !== row.target ||
        data.epoch !== row.epoch ||
        data.threadId !== row.thread.id
      )
        throw new Error('会话已变化')
      return data
    },
    signal,
  )
}

const copied = ref(false)
const reconnecting = ref(false),
  latestPending = ref(false)
const orderTimes = ref(new Map<string, number>())
const pageErrors = ref<Record<string, string>>({})
const rowKey = sessionKey
const orderTime = (r: Row) => orderTimes.value.get(rowKey(r.target, r.epoch, r.thread.id)) ?? 0
const visible = computed(() =>
  groups.value.filter((g) => !selectedTarget.value || g.targetId === selectedTarget.value),
)
const tagOptions = computed(() =>
  visible.value.flatMap((g) =>
    g.page
      ? prefs.data({ target: g.targetId, epoch: g.page.epoch }).tags.map((tag) => ({
          key: JSON.stringify([g.targetId, tag.id]),
          target: g.targetId,
          id: tag.id,
          label: selectedTarget.value ? tag.label : tag.label + ' · ' + g.label,
        }))
      : [],
  ),
)
const tagTarget = computed(
  () =>
    lifecycleTargets.value.find((t) => t.id === selectedTarget.value) ??
    (lifecycleTargets.value.length === 1 ? lifecycleTargets.value[0] : undefined),
)
watch([tagOptions, loading], ([options, busy]) => {
  if (
    !busy &&
    groups.value.length &&
    tagFilter.value &&
    tagFilter.value !== 'untagged' &&
    !options.some((t) => t.key === tagFilter.value)
  )
    tagFilter.value = ''
})
function changeTagFilter(event: Event) {
  const select = event.target as HTMLSelectElement
  if (select.value === 'manage') {
    select.value = tagFilter.value
    void openTagEditor()
  } else tagFilter.value = select.value
  topList()
}
const rows = computed(() => {
  const choice = tagOptions.value.find((option) => option.key === tagFilter.value)
  return listRows(
    groups.value,
    filter.value,
    selectedTarget.value,
    prefs.data,
    orderTime,
    sortMode.value,
  ).filter(
    (row) =>
      !tagFilter.value ||
      (tagFilter.value === 'untagged'
        ? matchesTag(prefs.data(row), row.thread.id, 'untagged')
        : !!choice &&
          row.target === choice.target &&
          matchesTag(prefs.data(row), row.thread.id, 'tag:' + choice.id)),
  )
})
const rowSections = computed(() => sections(rows.value, viewMode.value, sortMode.value, orderTime))
const batchRows = computed(() =>
  rowSections.value.flatMap((section) =>
    viewMode.value === 'directory' && folded.value.includes(sectionKey(section.id)) ? [] : section.rows,
  ),
)
watch(archived, () => {
  if (!batchPanel.value?.busy) showBatch.value = false
})

function messageTimeLabel(row: Row) {
  return row.thread.lastMessageAt == null
    ? '—'
    : new Date(row.thread.lastMessageAt * 1000).toLocaleString(undefined, {
        month: 'numeric',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
}
const hasManualOrder = computed(() =>
  visible.value.some(
    (g) => g.page && prefs.data({ target: g.targetId, epoch: g.page.epoch }).manualOrder.length,
  ),
)
function changeSort(event: Event) {
  const mode = (event.target as HTMLSelectElement).value
  if (mode === 'reset') {
    ;(event.target as HTMLSelectElement).value = sortMode.value
    void resetOrder()
  } else if (isSortMode(mode)) {
    sortMode.value = mode
    topList()
  }
}
async function resetOrder() {
  for (const g of visible.value)
    if (g.page && g.available && prefs.data({ target: g.targetId, epoch: g.page.epoch }).manualOrder.length)
      await prefs.change({ target: g.targetId, epoch: g.page.epoch }, (d) => {
        d.manualOrder = []
      })
  sortMode.value = viewMode.value === 'directory' ? 'directory' : 'recent'
  topList()
}
const dragged = ref<Row | null>(null)
function isPinned(row: Row) {
  return prefs.data(row).pins.includes(row.thread.id)
}
const rowTags = (row: Row) => tagsFor(prefs.data(row), row.thread.id)
async function openTagEditor(row?: Row) {
  const target = row
    ? lifecycleTargets.value.find((t) => t.id === row.target && t.epoch === row.epoch)
    : tagTarget.value
  if (!target || reconnecting.value) return
  const scope = { target: target.id, epoch: target.epoch }
  if (!prefs.loaded(scope)) await prefs.pull(scope, 0, true)
  if (
    !prefs.loaded(scope) ||
    !lifecycleTargets.value.some((t) => t.id === target.id && t.epoch === target.epoch) ||
    (lastTargets && lastTargets[target.id]?.epoch !== target.epoch)
  )
    return
  if (row) closeLifecycle()
  tagEditorError.value = ''
  tagEditor.value = {
    ...scope,
    thread: row?.thread.id,
    title: target.label + (row ? ' · ' + row.thread.title : ''),
    baseline: tagFingerprint(prefs.data(scope)),
  }
}
async function saveTagEditor(tags: SessionTag[], selected: string[]) {
  const editor = tagEditor.value
  if (!editor || tagEditorBusy.value || reconnecting.value) return
  if (
    !lifecycleTargets.value.some((t) => t.id === editor.target && t.epoch === editor.epoch) ||
    (lastTargets && lastTargets[editor.target]?.epoch !== editor.epoch) ||
    editor.baseline !== tagFingerprint(prefs.data(editor))
  ) {
    tagEditorError.value = '环境或标签已变化，请关闭后重新打开。'
    return
  }
  tagEditorBusy.value = true
  try {
    const ok = await prefs.change(editor, (data) => {
      Object.assign(data, editTags(data, tags, editor.thread, selected))
    })
    if (tagEditor.value !== editor) return
    if (ok) tagEditor.value = null
    else tagEditorError.value = prefs.notices.value[prefs.key(editor)] || '标签尚未保存，请重试。'
  } catch (e) {
    tagEditorError.value = (e as Error).message
  } finally {
    tagEditorBusy.value = false
  }
}
function isUnread(row: Row) {
  return !!row.thread.lastAgentVersion && prefs.data(row).seen[row.thread.id] !== row.thread.lastAgentVersion
}
async function togglePreference(kind: 'pins') {
  const row = lifecycleRow.value
  if (!row) return
  if (
    await prefs.change(row, (data) => {
      const values = data[kind]
      data[kind] = values.includes(row.thread.id)
        ? values.filter((id) => id !== row.thread.id)
        : [...values, row.thread.id]
    })
  )
    closeLifecycle()
}
async function dropOrder(row: Row) {
  const source = dragged.value
  dragged.value = null
  if (
    !source ||
    source.target !== row.target ||
    source.epoch !== row.epoch ||
    source.thread.id === row.thread.id ||
    (viewMode.value === 'directory' && directoryKey(source) !== directoryKey(row)) ||
    !selectedTarget.value
  )
    return
  const order = rows.value.filter((item) => item.target === row.target).map((item) => item.thread.id)
  const from = order.indexOf(source.thread.id),
    to = order.indexOf(row.thread.id)
  if (from < 0 || to < 0) return
  order.splice(from, 1)
  order.splice(to, 0, source.thread.id)
  if (
    await prefs.change(row, (data) => {
      data.manualOrder = [...order, ...data.manualOrder.filter((id) => !order.includes(id))]
    })
  )
    sortMode.value = 'manual'
}
async function markSeen(row: Row) {
  const version = row.thread.lastAgentVersion
  if (version && prefs.data(row).seen[row.thread.id] !== version)
    await prefs.change(row, (data) => {
      data.seen[row.thread.id] = version
    })
}
const preferenceNotices = computed(() =>
  visible.value.flatMap((g) =>
    g.page && prefs.notices.value[prefs.key({ target: g.targetId, epoch: g.page.epoch })]
      ? [g.label + ' · ' + prefs.notices.value[prefs.key({ target: g.targetId, epoch: g.page.epoch })]]
      : [],
  ),
)
const pendingRows = computed(() =>
  groups.value.flatMap((g) =>
    (g.page?.threads ?? [])
      .filter(
        (thread) =>
          thread.attached && !thread.pendingUncertain && thread.needsAttention && thread.pendingKeys?.length,
      )
      .map((thread) => ({
        target: g.targetId,
        label: g.label,
        epoch: g.page!.epoch,
        thread,
        loaded: true,
      })),
  ),
)
watch(
  [
    pendingRows,
    autoInteractionPopup,
    interactionRow,
    reconnecting,
    archived,
    lifecycleOpen,
    tagEditor,
    auxPanel,
    historySearchOpen,
  ],
  () => {
    if (
      lifecycleOpen.value ||
      tagEditor.value ||
      auxPanel.value ||
      historySearchOpen.value ||
      !autoInteractionPopup.value ||
      interactionRow.value ||
      reconnecting.value ||
      archived.value ||
      document.visibilityState !== 'visible' ||
      Array.from(document.querySelectorAll<HTMLElement>('.modal-scrim')).some(
        (el) => el.getClientRects().length,
      )
    )
      return
    const candidates = pendingRows.value.filter((r) =>
      r.thread.pendingKeys?.some((key) => !presentedInteractions.has(r, key)),
    )
    const row =
      candidates.find((r) => r.thread.blockingAttention !== false) ??
      candidates.find(
        (r) => r.target === selected.value?.target && r.thread.id === selected.value?.thread.id,
      ) ??
      candidates[0]
    if (row) {
      markPresented(row, row.thread.pendingKeys ?? [])
      openInteraction(row, undefined, true)
    }
  },
  { flush: 'post' },
)
const threadBase = computed(() =>
  selected.value
    ? path(selected.value.target) + '/threads/' + encodeURIComponent(selected.value.thread.id)
    : '',
)
const pageDepth = new Map<string, number>()
let historyDepth = 1
let lastTranscriptRead = 0
let lastTargets: TargetVersions | null = null
let resumePoint: ResumePoint | null = null
let catalogRequest: AbortController | undefined,
  chatRequest: AbortController | undefined,
  chatScope: AbortController | undefined
let socket: WebSocket | undefined
let timer: number | undefined,
  retry: number | undefined,
  catalogTimer: number | undefined,
  messageTimer: number | undefined
let refreshPending = false,
  active = true
function report(e: unknown, chat = false) {
  if (e instanceof ApiError && e.status === 401) emit('fail', e)
  const field = chat ? messageError : catalogError
  field.value = e instanceof Error ? e.message : '读取失败。'
}
function closeChat() {
  mobileToolbarOpen.value = false
  resumePoint = null
  chatRequest?.abort()
  chatScope?.abort()
  chatRequest = chatScope = undefined
  clearTimeout(messageTimer)
  messageTimer = undefined
  selected.value = null
  history.value = null
  optimistic.value = []
  copied.value = false
  modelCatalog.value = null
  modelsOpen.value = false
  detailsOpen.value = false
  historySearchOpen.value = false
  details.value = null
  detailsError.value = ''
  historyBusy.value = false
  historyDepth = 1
  latestPending.value = false
  messageError.value = ''
}
const path = targetPath
function mergeCatalog(a: Schema<'TargetPage'>, b: Schema<'TargetPage'>): Schema<'TargetPage'> {
  if (a.epoch !== b.epoch || a.targetId !== b.targetId) throw new Error('运行环境连接已变化。')
  if (a.nextCursor && a.nextCursor === b.nextCursor) throw new Error('会话分页游标未推进。')
  return {
    ...b,
    threads: [...new Map([...a.threads, ...b.threads].map((t) => [t.id, t])).values()],
    loadedIds: [...new Set([...a.loadedIds, ...b.loadedIds])],
    loadedComplete: a.loadedComplete && b.loadedComplete,
  }
}
function rememberOrder(items: Schema<'CatalogGroup'>[]) {
  orderTimes.value = sampleOrder(items, orderTimes.value, lastTargets)
}
function pageUrl(target: string, cursor: string, search: string, archivedView: boolean) {
  return path(target) + '/threads?' + new URLSearchParams({ search, archived: String(archivedView), cursor })
}
function scheduleCatalog() {
  if (!active) return
  refreshPending = true
  if (loading.value || moreFor.value || catalogTimer !== undefined) return
  catalogTimer = window.setTimeout(() => {
    catalogTimer = undefined
    if (refreshPending) void refresh()
  }, 1500)
}
function finishCatalog(ctl: AbortController) {
  if (ctl.signal.aborted) return
  loading.value = false
  moreFor.value = ''
  if (refreshPending) scheduleCatalog()
}
async function openNotification() {
  const ref = props.openRef
  if (!ref || !active || reconnecting.value) return
  const group = groups.value.find((g) => g.targetId === ref.target && g.page)
  if (!group) {
    if (lastTargets && !lastTargets[ref.target]) {
      notificationNotice.value = '通知对应运行环境当前不可用，请连接已授权环境后重新打开。'
      emit('opened')
    }
    return
  }
  notificationNotice.value = ''
  emit('opened')
  selectedTarget.value = ref.target
  filter.value = 'all'
  query.value = ''
  search.value = ref.thread ?? ''
  await nextTick()
  if (!active) return
  find()
  if (ref.thread) {
    resumePoint = { target: ref.target, epoch: group.page!.epoch, thread: ref.thread, depth: 1 }
    scheduleCatalog()
  }
}
watch(
  () => props.openRef,
  () => void openNotification(),
)
async function refresh() {
  if (!active || (reconnecting.value && !lastTargets)) return
  if (loading.value || moreFor.value) {
    scheduleCatalog()
    return
  }
  clearTimeout(catalogTimer)
  catalogTimer = undefined
  refreshPending = false
  catalogRequest?.abort()
  const ctl = (catalogRequest = new AbortController())
  const searchText = query.value,
    archivedView = archived.value
  loading.value = true
  pageErrors.value = {}
  try {
    const data = await request<Schema<'CatalogView'>>(
      '/api/v2/threads?' + new URLSearchParams({ search: searchText, archived: String(archivedView) }),
      undefined,
      'GET',
      ctl.signal,
    )
    if (ctl.signal.aborted) return
    const items = await Promise.all(
      data.items.map(async (g) => {
        // Re-read the window the user has explicitly loaded, using fresh cursors.
        let page = g.page
        try {
          const depth = pageDepth.get(g.targetId) ?? 1
          for (let i = 1; i < depth && page?.nextCursor; i++) {
            const next = await request<Schema<'TargetPage'>>(
              pageUrl(g.targetId, page.nextCursor, searchText, archivedView),
              undefined,
              'GET',
              ctl.signal,
            )
            if (ctl.signal.aborted) return g
            page = mergeCatalog(page, next)
          }
        } catch (e) {
          if (ctl.signal.aborted) return g
          if (e instanceof ApiError && e.status === 401) throw e
          if (e instanceof ApiError && [403, 404, 409].includes(e.status))
            return { ...g, page: null, available: false }
          pageErrors.value[g.targetId] = e instanceof Error ? e.message : '分页读取失败。'
        }
        return { ...g, page }
      }),
    )
    if (ctl.signal.aborted) return
    // The newest WS snapshot is authoritative for connection membership.
    const current = items.filter(
      (g) =>
        !lastTargets ||
        (lastTargets[g.targetId] && (!g.page || g.page.epoch === lastTargets[g.targetId].epoch)),
    )
    rememberOrder(current)
    groups.value = current
    if (props.openRef) void openNotification()
    for (const group of current)
      if (group.page)
        void prefs.pull(
          { target: group.targetId, epoch: group.page.epoch },
          lastTargets?.[group.targetId]?.preferencesRevision ?? 0,
        )
    const quick = interactionRow.value
    if (quick && !current.some((g) => g.targetId === quick.target && g.page?.epoch === quick.epoch))
      closeInteraction(false)
    catalogError.value = ''
    const selectedRow = selected.value
    if (selectedRow) {
      const peer = current.find((g) => g.targetId === selectedRow.target)
      if (!peer || !peer.page || peer.page.epoch !== selectedRow.epoch) closeChat()
      else {
        const next = rows.value.find(
          (r) => r.target === selectedRow.target && r.thread.id === selectedRow.thread.id,
        )
        if (next) selected.value = next
      }
    }
    if (resumePoint) {
      const point = resumePoint
      const row = rows.value.find(
        (r) => r.target === point.target && r.epoch === point.epoch && r.thread.id === point.thread,
      )
      if (row) {
        resumePoint = null
        void readMessages(row, false, false, point)
      } else if (lastTargets && lastTargets[point.target]?.epoch !== point.epoch) resumePoint = null
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      groups.value = []
      closeInteraction(false)
      closeChat()
      report(e)
    }
  } finally {
    finishCatalog(ctl)
  }
}
function cancelCatalog() {
  catalogRequest?.abort()
  clearTimeout(catalogTimer)
  catalogTimer = undefined
  refreshPending = false
  loading.value = false
  moreFor.value = ''
}
function find() {
  if (batchPanel.value?.busy) return
  cancelCatalog()
  pageDepth.clear()
  query.value = search.value.trim()
  groups.value = []
  orderTimes.value.clear()
  closeChat()
  closeInteraction(false)
  void refresh()
}
watch(selectedTarget, () => {
  tagFilter.value = ''
  tagEditor.value = null
  if (!selectedTarget.value && sortMode.value === 'manual') sortMode.value = 'recent'
  closeChat()
  closeInteraction(false)
})
watch(filter, find)
watch(lifecycleTargets, (targets) => {
  if (
    tagEditor.value &&
    !targets.some((t) => t.id === tagEditor.value!.target && t.epoch === tagEditor.value!.epoch)
  )
    tagEditor.value = null
})
async function more(g: Schema<'CatalogGroup'>) {
  if (!g.page?.nextCursor || moreFor.value || loading.value || !catalogRequest) return
  const ctl = catalogRequest
  moreFor.value = g.targetId
  delete pageErrors.value[g.targetId]
  try {
    const page = await request<Schema<'TargetPage'>>(
      pageUrl(g.targetId, g.page.nextCursor, query.value, archived.value),
      undefined,
      'GET',
      ctl.signal,
    )
    if (ctl.signal.aborted) return
    g.page = mergeCatalog(g.page, page)
    pageDepth.set(g.targetId, (pageDepth.get(g.targetId) ?? 1) + 1)
    rememberOrder(groups.value)
  } catch (e) {
    if (!ctl.signal.aborted) {
      if (e instanceof ApiError && e.status === 401) report(e)
      else if (e instanceof ApiError && [403, 404, 409].includes(e.status)) {
        groups.value = groups.value.filter((item) => item.targetId !== g.targetId)
        if (selected.value?.target === g.targetId) closeChat()
        if (interactionRow.value?.target === g.targetId) closeInteraction(false)
        scheduleCatalog()
      } else pageErrors.value[g.targetId] = e instanceof Error ? e.message : '分页读取失败。'
    }
  } finally {
    finishCatalog(ctl)
  }
}
function followingLatest() {
  const box = pane.value
  return !!box && box.scrollHeight - box.scrollTop - box.clientHeight < 60
}
function messageKey(turn: string, item: string) {
  return JSON.stringify([turn, item])
}
function captureReading(): ResumePoint | null {
  const row = selected.value
  if (!row) return resumePoint
  const box = pane.value
  const top = box?.getBoundingClientRect().top ?? 0
  const anchor =
    box && !followingLatest()
      ? [...box.querySelectorAll<HTMLElement>('[data-message-key]')].find(
          (el) => el.getBoundingClientRect().bottom > top,
        )?.dataset.messageKey
      : undefined
  return { target: row.target, epoch: row.epoch, thread: row.thread.id, anchor, depth: historyDepth }
}
async function quota() {
  const row = selected.value
  if (!row) return
  try {
    await usage.pull(row)
  } catch (e) {
    if (active && e instanceof ApiError && e.status === 401) report(e, true)
  }
}
// A confirmed outgoing message must reconcile even when the composer changes
// height during control refresh; layout changes are not a request to read history.
const awaitingOwnEcho = () =>
  optimistic.value.some((item) => item.state === 'confirmed' || item.state === undefined)
function shouldReadLatest() {
  return followingLatest() || awaitingOwnEcho()
}
function scheduleMessages() {
  if (!selected.value || !active) return
  latestPending.value = true
  if (!shouldReadLatest() || historyBusy.value || messageTimer !== undefined) return
  messageTimer = window.setTimeout(
    () => {
      messageTimer = undefined
      if (selected.value && latestPending.value && shouldReadLatest())
        void readMessages(selected.value, false, true)
    },
    Math.max(0, 3000 - (Date.now() - lastTranscriptRead)),
  )
}
function scrollMessages() {
  if (latestPending.value && shouldReadLatest()) scheduleMessages()
}
function jumpLatest() {
  const row = selected.value
  if (!row || historyBusy.value) return
  void readMessages(row)
}
async function readMessages(row: Row, older = false, updating = false, restore?: ResumePoint) {
  if (older && (historyBusy.value || !history.value?.nextCursor)) return
  if (updating && (historyBusy.value || !shouldReadLatest())) {
    scheduleMessages()
    return
  }
  if (!older && !updating) {
    closeChat()
    selected.value = row
    chatScope = new AbortController()
    void quota()
  }
  chatRequest?.abort()
  const ctl = (chatRequest = new AbortController())
  const archivedView = archived.value
  const box = pane.value
  const before = box?.scrollHeight ?? 0,
    top = box?.scrollTop ?? 0
  historyBusy.value = true
  if (!older) latestPending.value = false
  lastTranscriptRead = Date.now()
  async function read(cursor?: string) {
    const data = await request<Transcript>(
      path(row.target) +
        '/threads/' +
        encodeURIComponent(row.thread.id) +
        '/transcript?' +
        new URLSearchParams({
          archived: String(archivedView),
          ...(cursor ? { cursor } : {}),
        }),
      undefined,
      'GET',
      ctl.signal,
    )
    if (data.targetId !== row.target || data.threadId !== row.thread.id || data.epoch !== row.epoch)
      throw new ApiError('运行环境连接已变化，请重新打开会话。', 409)
    if (cursor && data.nextCursor === cursor) throw new Error('历史分页游标未推进。')
    return data
  }
  try {
    const cursor = older ? history.value!.nextCursor! : undefined
    let data = await read(cursor)
    if (ctl.signal.aborted) return
    if (updating && !shouldReadLatest()) {
      latestPending.value = true
      return
    }
    if (older && history.value) {
      historyDepth++
      data = { ...data, turns: mergePages(data.turns, history.value.turns) }
    } else if (updating && history.value) {
      const merged = data.turns.length ? mergeLive(history.value.turns, data.turns) : null
      if (merged) data = { ...data, turns: merged, nextCursor: history.value.nextCursor }
      else historyDepth = 1
    } else if (restore?.anchor) {
      // Restore only as many historical pages as the reader had explicitly opened.
      const contains = () =>
        data.turns.some((t) => t.items.some((i) => messageKey(t.id, i.id) === restore.anchor))
      while (!contains() && data.nextCursor && historyDepth < restore.depth) {
        const earlier = await read(data.nextCursor)
        if (ctl.signal.aborted) return
        historyDepth++
        data = { ...earlier, turns: mergePages(earlier.turns, data.turns) }
      }
    }
    history.value = data
    if (!older) void markSeen(row)
    messageError.value = ''
    reconcilePreview(data.turns)
    const lastInput = data.turns
      .flatMap((t) => t.items)
      .reverse()
      .find((i) => i.type === 'userMessage')
    const timestamp = lastInput?.startedAtMs ?? lastInput?.completedAtMs
    if (typeof timestamp === 'number' && Number.isFinite(timestamp) && !older) {
      const key = rowKey(row.target, row.epoch, row.thread.id)
      orderTimes.value.set(key, timestamp / 1000)
    }
    await nextTick()
    if (!ctl.signal.aborted && pane.value) {
      const target = restore?.anchor
        ? [...pane.value.querySelectorAll<HTMLElement>('[data-message-key]')].find(
            (el) => el.dataset.messageKey === restore.anchor,
          )
        : undefined
      if (target)
        pane.value.scrollTop += target.getBoundingClientRect().top - pane.value.getBoundingClientRect().top
      else if (older) pane.value.scrollTop = top + pane.value.scrollHeight - before
      else pane.value.scrollTop = pane.value.scrollHeight
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      if (e instanceof ApiError && [401, 403, 404, 409].includes(e.status)) closeChat()
      report(e, true)
    }
  } finally {
    if (!ctl.signal.aborted) {
      historyBusy.value = false
      if (latestPending.value && shouldReadLatest()) scheduleMessages()
    }
  }
}
async function copyId() {
  const row = selected.value
  if (!row) return
  const result = await copyText(row.thread.id)
  if (selected.value !== row) return
  if (result) copied.value = true
  else window.prompt('复制会话 ID', row.thread.id)
}
function reconcilePreview(turns: Turn[]) {
  const items = turns.flatMap((t) =>
    t.items.map((i) => ({ turn: t.id, item: i, key: messageKey(t.id, i.id) })),
  )
  const claimed = new Set<string>()
  optimistic.value = optimistic.value.filter((row) => {
    if (items.some(({ item }) => item.clientId?.replaceAll('-', '') === row.id.replaceAll('-', '')))
      return false
    if (row.state === 'confirmed') {
      const match = items.find(
        ({ item, key, turn }) =>
          item.type === 'userMessage' &&
          !item.clientId &&
          item.text === row.text &&
          (!row.expectedTurnId || row.expectedTurnId === turn) &&
          !row.baseline.includes(key) &&
          !claimed.has(key) &&
          typeof item.startedAtMs === 'number' &&
          item.startedAtMs >= row.startedAtMs - 10000,
      )
      if (match) {
        claimed.add(match.key)
        return false
      }
      if (row.confirmedAt && Date.now() - row.confirmedAt > 30000) {
        messageError.value = '消息已提交，但记录尚未同步，请刷新核对。'
        return false
      }
    }
    return true
  })
}
function preview(item: { id: string; text: string; startedAtMs: number; expectedTurnId: string | null }) {
  optimistic.value = [
    ...optimistic.value,
    {
      ...item,
      baseline: (history.value?.turns ?? [])
        .flatMap((t) => t.items.map((i) => messageKey(t.id, i.id)))
        .slice(-1000),
    },
  ]
  void nextTick(() => {
    if (pane.value) pane.value.scrollTop = pane.value.scrollHeight
  })
}
function operationResult(id: string, state: Schema<'OperationView'>['state']) {
  if (state === 'rejected') optimistic.value = optimistic.value.filter((item) => item.id !== id)
  else
    optimistic.value = optimistic.value.map((item) =>
      item.id === id
        ? { ...item, state, ...(state === 'confirmed' ? { confirmedAt: Date.now() } : {}) }
        : item,
    )
  if (history.value) reconcilePreview(history.value.turns)
}
function reviewed(id: string) {
  optimistic.value = optimistic.value.filter((item) => item.id.replaceAll('-', '') !== id.replaceAll('-', ''))
}
function controlChanged() {
  controlRevision.value++
  if (pane.value) pane.value.scrollTop = pane.value.scrollHeight
  void nextTick(() => {
    if (awaitingOwnEcho() && pane.value) pane.value.scrollTop = pane.value.scrollHeight
    scheduleMessages()
  })
  scheduleCatalog()
}
function interactionChanged(row: Row) {
  controlRevision.value++
  scheduleCatalog()
  if (selected.value?.target === row.target && selected.value.thread.id === row.thread.id) scheduleMessages()
}
function canLocate(turnId: string, itemId: string) {
  return !!history.value?.turns.some((t) => t.id === turnId && t.items.some((i) => i.id === itemId))
}
async function locateHistory(turnId: string, itemId: string) {
  if (!canLocate(turnId, itemId)) return
  historySearchOpen.value = false
  await nextTick()
  const anchor = messageKey(turnId, itemId)
  const node = [...(pane.value?.querySelectorAll<HTMLElement>('[data-message-key]') ?? [])].find(
    (el) => el.dataset.messageKey === anchor,
  )
  node?.scrollIntoView({ block: 'center', inline: 'nearest' })
}
async function scanTargets() {
  if (scanning.value || reconnecting.value) return
  const candidates = visible.value.filter((g) => g.page && g.available)
  if (!candidates.length) return
  scanning.value = true
  try {
    await Promise.all(
      candidates.map(async (g) => {
        try {
          const data = await request<Schema<'TargetScan'>>(path(g.targetId) + '/scan', {})
          if (!active || data.targetId !== g.targetId || data.epoch !== g.page?.epoch) return
        } catch (e) {
          if (active) pageErrors.value[g.targetId] = e instanceof Error ? e.message : '扫描暂不可用'
        }
      }),
    )
    scheduleCatalog()
  } finally {
    scanning.value = false
  }
}
async function showDetails() {
  detailsOpen.value = !detailsOpen.value
  if (!detailsOpen.value || !selected.value || !chatScope) return
  const row = selected.value,
    scope = chatScope
  details.value = null
  detailsError.value = ''
  try {
    const result = await request<Schema<'TargetDetails'>>(
      threadBase.value + '/details?archived=' + archived.value,
      undefined,
      'GET',
      scope.signal,
    )
    if (scope.signal.aborted || !detailsOpen.value) return
    if (result.targetId !== row.target || result.threadId !== row.thread.id || result.epoch !== row.epoch)
      throw new Error('运行环境连接已变化。')
    details.value = result
  } catch (e) {
    if (!scope.signal.aborted) detailsError.value = e instanceof Error ? e.message : '读取详情失败。'
  }
}
async function showModels() {
  modelsOpen.value = !modelsOpen.value
  if (!modelsOpen.value || modelCatalog.value || !selected.value || !chatScope) return
  const ctl = chatScope
  try {
    const data = await request<Schema<'ModelsResponse'>>(
      threadBase.value + '/models?archived=' + archived.value,
      undefined,
      'GET',
      ctl.signal,
    )
    if (!ctl.signal.aborted) modelCatalog.value = data
  } catch (e) {
    if (!ctl.signal.aborted) report(e, true)
  }
}
function listen() {
  if (!active) return
  const stream = (socket = new WebSocket(
    (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/v2/events',
    ['codex-rc-v2', 'device.' + props.deviceId],
  ))
  stream.onmessage = (event) => {
    if (!active || socket !== stream) return
    try {
      const data = JSON.parse(event.data)
      if (data.type !== 'targets.changed' || !data.targets) return
      const versions = data.targets as TargetVersions
      const previous = lastTargets
      const membershipChanged =
        !previous ||
        Object.keys(previous).some((t) => versions[t]?.epoch !== previous[t].epoch) ||
        Object.keys(versions).some((t) => versions[t].epoch !== previous[t]?.epoch)
      const current = selected.value
      const quick = interactionRow.value
      lastTargets = versions
      prefs.prune(Object.entries(versions).map(([target, value]) => ({ target, epoch: value.epoch })))
      for (const [target, value] of Object.entries(versions))
        void prefs.pull({ target, epoch: value.epoch }, value.preferencesRevision ?? 0)
      reconnecting.value = false
      if (membershipChanged) {
        cancelCatalog()
        if (current && versions[current.target]?.epoch !== current.epoch) closeChat()
        if (quick && versions[quick.target]?.epoch !== quick.epoch) closeInteraction(false)
        groups.value = groups.value.filter(
          (g) => versions[g.targetId] && (!g.page || g.page.epoch === versions[g.targetId].epoch),
        )
        for (const target of pageDepth.keys()) {
          if (previous && previous[target]?.epoch !== versions[target]?.epoch) pageDepth.delete(target)
        }
        draftStore.prune(versions)
        usage.prune(versions)
        presentedInteractions.prune(versions)
        orderTimes.value = new Map(
          [...orderTimes.value].filter(([key]) => {
            const [target, epoch] = JSON.parse(key) as [string, string, string]
            return versions[target]?.epoch === epoch
          }),
        )
        if (resumePoint && versions[resumePoint.target]?.epoch !== resumePoint.epoch) resumePoint = null
        if (selectedTarget.value && !versions[selectedTarget.value]) selectedTarget.value = ''
        void refresh()
      } else {
        if (quick && previous?.[quick.target]?.revision !== versions[quick.target]?.revision)
          controlRevision.value++
        if (current && previous?.[current.target]?.revision !== versions[current.target]?.revision) {
          controlRevision.value++
          scheduleMessages()
        }
        scheduleCatalog()
      }
    } catch {}
  }
  stream.onclose = (event) => {
    if (!active || socket !== stream) return
    const point = captureReading()
    cancelCatalog()
    groups.value = []
    lastTargets = null
    closeChat()
    closeInteraction(false)
    if (event.code === 1008) {
      draftStore.clear()
      usage.prune({})
      orderTimes.value.clear()
      presentedInteractions.clear()
      pageDepth.clear()
      reconnecting.value = false
      emit('fail', new ApiError('会话授权已变化，请重新登录。', 401))
      return
    }
    resumePoint = point
    reconnecting.value = true
    retry = window.setTimeout(listen, 5000)
  }
}
onMounted(() => {
  try {
    const layout = JSON.parse(localStorage.getItem('codex-rc-central-layout-v1') ?? '{}')
    if (['flat', 'directory'].includes(layout.view)) viewMode.value = layout.view
    if (isSortMode(layout.sort))
      sortMode.value = layout.sort === 'manual' && !selectedTarget.value ? 'recent' : layout.sort
    if (Array.isArray(layout.folded))
      folded.value = layout.folded
        .filter((v: unknown) => typeof v === 'string' && /^cwd:[0-9a-f]{16}$/.test(v))
        .slice(0, 2000)
  } catch {}
  void refresh()
  listen()
  timer = window.setInterval(() => {
    if (selected.value) {
      scheduleMessages()
      void quota()
    }
    scheduleCatalog()
  }, 30000)
})
onBeforeUnmount(() => {
  clearTimeout(copyTimer)
  active = false
  clearTimeout(retry)
  clearInterval(timer)
  socket?.close()
  cancelCatalog()
  closeChat()
  closeInteraction(false)
  presentedInteractions.clear()
})
</script>
<template>
  <div
    class="central-session-workspace"
    :class="{ 'central-reading': !!selected, 'central-toolbar-open': mobileToolbarOpen }"
  >
    <div class="central-session-toolbar">
      <div class="central-catalog-heading" :inert="lifecycleOpen || !!auxPanel || !!tagEditor">
        <h2>会话</h2>
        <button
          ref="searchToggle"
          type="button"
          class="outline central-search-toggle"
          :class="{ active: searchVisible }"
          :aria-label="searchVisible ? '关闭会话搜索' : '搜索会话'"
          :title="searchVisible ? '关闭会话搜索' : '搜索会话'"
          :aria-expanded="searchVisible"
          @click="toggleSearch"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <template v-if="!searchVisible">
              <circle cx="10.5" cy="10.5" r="6.5" />
              <path d="m15.5 15.5 4.5 4.5" stroke-linecap="round" />
            </template>
            <path v-else d="m6 6 12 12M18 6 6 18" stroke-linecap="round" />
          </svg>
        </button>
        <button
          type="button"
          class="outline central-scan-toggle"
          :disabled="scanning || reconnecting || !lifecycleTargets.length"
          :aria-label="scanning ? '正在扫描…' : '扫描会话'"
          :title="scanning ? '正在扫描…' : '扫描会话'"
          @click="scanTargets"
        >
          <span aria-hidden="true">↻</span>
        </button>
      </div>
      <div class="central-aux-tools" :inert="lifecycleOpen || !!auxPanel || !!tagEditor">
        <button
          class="outline"
          :disabled="!!batchPanel?.busy || (!showBatch && (!lifecycleTargets.length || reconnecting))"
          :class="{ 'batch-mode-active': showBatch }"
          :aria-pressed="showBatch"
          :aria-label="showBatch ? '关闭批量管理' : '批量管理'"
          @click="toggleBatch"
        >
          {{ showBatch ? '退出批量' : '批量管理' }}
        </button>
        <button class="outline" @click="openHistory()">操作查询</button>
        <button class="outline" @click="auxPanel = 'notifications'">通知设置</button>
      </div>
      <form
        class="catalog-tools"
        :inert="lifecycleOpen || !!auxPanel || !!tagEditor || !!batchPanel?.busy"
        @submit.prevent="find"
      >
        <label
          >运行环境<select v-model="selectedTarget">
            <option value="">全部已连接环境</option>
            <option v-for="g in groups" :key="g.targetId" :value="g.targetId">{{ g.label }}</option>
          </select></label
        >
        <label
          >会话状态<select v-model="filter">
            <option value="all">全部</option>
            <option value="attention">待处理</option>
            <option value="archived">已归档</option>
            <option value="active">运行中</option>
            <option value="idle">空闲</option>
            <option value="unloaded">历史会话</option>
            <option value="unread">未读</option>
            <option value="pinned">已置顶</option>
            <option value="attached">已连接</option>
            <option value="error">异常 / 未知</option>
            <option value="source-cli">终端来源</option>
            <option value="source-other">其他来源</option>
          </select></label
        >
        <label
          >会话标签<select aria-label="按标签筛选" :value="tagFilter" @change="changeTagFilter">
            <option value="">全部标签</option>
            <option value="untagged">无标签</option>
            <option v-for="option in tagOptions" :key="option.key" :value="option.key">
              {{ option.label }}
            </option>
            <option value="manage" :disabled="!tagTarget">
              管理标签…{{ tagTarget ? '' : '（先选环境）' }}
            </option>
          </select></label
        >
        <label class="central-view"
          >显示方式<select aria-label="显示方式" v-model="viewMode" @change="changeView">
            <option value="flat">全部会话</option>
            <option value="directory">按目录</option>
          </select></label
        >
        <label class="central-sort"
          >排序<select aria-label="排序" :value="sortMode" @change="changeSort">
            <option
              v-for="option in SORT_OPTIONS"
              :key="option.id"
              :value="option.id"
              :disabled="option.id === 'manual' && !selectedTarget"
            >
              {{ option.label }}
            </option>
            <option v-if="hasManualOrder" value="reset">恢复自动排序</option>
          </select></label
        >
        <div v-if="searchVisible" class="central-search-row">
          <input
            ref="searchInput"
            v-model="search"
            type="search"
            maxlength="160"
            aria-label="搜索会话"
            placeholder="搜索会话标题或 ID"
            @keydown.esc.stop.prevent="closeSearch"
          />
          <button class="outline" type="submit">查询</button>
        </div>
      </form>
      <details class="central-interaction-setting" :inert="lifecycleOpen || !!auxPanel || !!tagEditor">
        <summary>交互设置</summary>
        <label>
          待处理交互
          <select v-model="autoInteractionPopup" aria-label="待处理交互方式">
            <option :value="true">独立交互区（默认）</option>
            <option :value="false">在会话内处理</option>
          </select>
        </label>
      </details>
    </div>
    <p v-if="reconnecting" class="muted" role="status">会话连接断开，正在自动恢复…</p>
    <p v-if="catalogError" role="alert">{{ catalogError }}</p>
    <p v-if="notificationNotice" class="muted small" role="status">{{ notificationNotice }}</p>
    <p v-for="notice in preferenceNotices" :key="notice" class="muted small" role="status">{{ notice }}</p>
    <p v-if="!groups.length && !catalogError" class="muted">
      {{ loading ? '正在读取会话…' : '请先在运行环境中验证并连接设备。' }}
    </p>
    <div v-if="groups.length || interactionRow || showBatch" class="central-dock-layout">
      <div
        v-if="groups.length || showBatch"
        class="catalog-layout"
        :class="{ reading: selected }"
        :inert="lifecycleOpen || !!auxPanel || !!tagEditor"
      >
        <aside ref="listPane">
          <CentralBatch
            v-if="showBatch"
            ref="batchPanel"
            :targets="lifecycleTargets"
            :rows="batchRows"
            :apply-preference="batchPreference"
            :tags-for="(target) => prefs.data({ target: target.id, epoch: target.epoch }).tags"
            :initial-target="selectedTarget"
            :archived="archived"
            :connected="!reconnecting"
            @changed="batchChanged"
            @history="batchHistory"
          />
          <template v-for="section in rowSections" :key="section.id">
            <button
              v-if="viewMode === 'directory'"
              class="central-directory outline"
              :aria-expanded="!folded.includes(sectionKey(section.id))"
              @click="toggleFolder(section.id)"
            >
              <span
                >{{ folded.includes(sectionKey(section.id)) ? '▸' : '▾' }}
                {{ section.cwd || '未知目录' }}</span
              ><small
                >{{ section.label }} · {{ section.rows.length
                }}<i v-if="section.attention" class="red-dot"></i
              ></small>
            </button>
            <div
              v-for="r in viewMode === 'flat' || !folded.includes(sectionKey(section.id)) ? section.rows : []"
              :key="rowKey(r.target, r.epoch, r.thread.id)"
              class="central-catalog-entry"
              :class="{
                'batch-selecting': showBatch,
                'batch-selected': showBatch && batchPanel?.rowChecked(r),
              }"
              :draggable="!showBatch && !!selectedTarget && !archived && !reconnecting"
              @dragstart="dragged = r"
              @dragend="dragged = null"
              @dragover.prevent
              @drop.prevent="dropOrder(r)"
            >
              <label v-if="showBatch" class="batch-row-check">
                <input
                  type="checkbox"
                  :aria-label="'选择会话 ' + r.label + ' · ' + r.thread.title"
                  :checked="batchPanel?.rowChecked(r)"
                  :disabled="!batchPanel || batchPanel.rowDisabled(r)"
                  @change="batchPanel?.toggleRow(r, ($event.target as HTMLInputElement).checked)"
                />
              </label>
              <button
                class="catalog-row"
                :aria-current="selected?.target === r.target && selected?.thread.id === r.thread.id"
                :aria-pressed="showBatch ? !!batchPanel?.rowChecked(r) : undefined"
                :aria-disabled="showBatch && (!batchPanel || batchPanel.rowDisabled(r)) ? true : undefined"
                @click="selectCatalogRow(r)"
              >
                <strong
                  ><span v-if="isPinned(r)" class="muted" aria-label="已置顶">◆ </span>{{ r.thread.title }}
                  <TagDots :tags="rowTags(r)" /><span
                    v-if="isUnread(r) && !r.thread.needsAttention"
                    class="central-unread"
                    aria-label="未读"
                  ></span></strong
                ><small
                  >{{ r.label }} ·
                  {{
                    r.thread.needsAttention
                      ? r.thread.blockingAttention === false
                        ? '异步提问'
                        : '待处理'
                      : archived
                        ? '已归档'
                        : r.loaded === true
                          ? '已加载'
                          : r.loaded === false
                            ? '历史会话'
                            : '状态待核对'
                  }}
                  · {{ messageTimeLabel(r) }}</small
                >
              </button>
              <button
                v-if="!archived && r.thread.needsAttention"
                type="button"
                class="outline central-quick-key"
                :title="'快捷处理 ' + r.label + ' · ' + r.thread.title"
                :aria-label="'快捷处理 ' + r.label + ' · ' + r.thread.title"
                @click="openInteraction(r, $event)"
              >
                ↵<span class="red-dot" aria-hidden="true"></span>
              </button>
              <button
                type="button"
                v-if="!showBatch"
                class="outline central-row-more"
                title="会话管理"
                aria-haspopup="dialog"
                :aria-label="'管理 ' + r.label + ' · ' + r.thread.title"
                @click="openLifecycle(r, $event)"
              >
                <MoreDots />
              </button>
            </div>
          </template>
          <p v-if="!rows.length" class="muted">暂无匹配会话</p>
          <template v-for="g in visible" :key="g.targetId">
            <p v-if="pageErrors[g.targetId]" role="status">{{ g.label }} · {{ pageErrors[g.targetId] }}</p>
            <p v-if="!g.available" role="status">{{ g.label }} 暂时无法读取</p>
            <button
              v-if="g.page?.nextCursor"
              class="outline"
              :disabled="!!moreFor || loading"
              @click="more(g)"
            >
              加载更多 · {{ g.label }}
            </button>
          </template>
        </aside>
        <section v-if="selected" class="catalog-chat">
          <header>
            <button class="outline" @click="closeChat">返回列表</button>
            <h3>{{ selected.thread.title }}</h3>
            <button class="outline" @click="copyId">{{ copied ? '已复制' : '复制 ID' }}</button><button
              class="outline mobile-chat-options"
              :aria-expanded="mobileToolbarOpen"
              aria-label="会话设置"
              @click="mobileToolbarOpen = !mobileToolbarOpen"
            >
              ···
            </button>
            <component
              :is="autoInteractionPopup && selected.thread.needsAttention && !archived ? 'button' : 'small'"
              class="central-chat-identity"
              :class="{
                'header-interaction-link':
                  autoInteractionPopup && selected.thread.needsAttention && !archived,
              }"
              :type="
                autoInteractionPopup && selected.thread.needsAttention && !archived ? 'button' : undefined
              "
              :title="
                autoInteractionPopup && selected.thread.needsAttention && !archived
                  ? '查看待处理交互'
                  : undefined
              "
              :aria-label="
                autoInteractionPopup && selected.thread.needsAttention && !archived
                  ? '查看待处理交互'
                  : undefined
              "
              @click="
                autoInteractionPopup &&
                selected.thread.needsAttention &&
                !archived &&
                openInteraction(selected, $event)
              "
              >{{ selected.label }} · {{ selected.thread.cwd || '未知目录'
              }}<template v-if="selected.thread.model">· {{ selected.thread.model }}</template></component
            >
          </header>
          <div class="central-chat-tools">
            <button class="outline" :aria-expanded="modelsOpen" @click="showModels">可用模型</button>
            <button class="outline" :aria-expanded="detailsOpen" @click="showDetails">会话详情</button>
            <button class="outline" @click="historySearchOpen = true">查找历史消息</button>
          </div>
          <div v-if="detailsOpen" class="central-details">
            <p v-if="detailsError" role="alert">{{ detailsError }}</p>
            <p v-else-if="!details" class="small muted">正在读取目标详情…</p>
            <template v-else>
              <p class="small mono">{{ details.thread.id }}</p>
              <p class="small">{{ details.thread.cwd }}</p>
              <p class="small">权限模式：{{ details.thread.permissionProfile ?? '未知' }}</p>
              <p class="small">
                任务目标：{{
                  details.goal?.goal?.objective ?? (details.goal ? '未设置' : '不可用或尚未接入')
                }}
              </p>
              <p class="small">
                派生会话：{{ details.children ? details.children.items.length : '不可用或尚未接入' }}
              </p>
              <ul v-if="details.children">
                <li v-for="child in details.children.items" :key="child.id">
                  {{ child.title }} · {{ child.status ?? '未知' }}
                </li>
              </ul>
            </template>
          </div>
          <p v-if="modelsOpen && modelCatalog">
            {{
              modelCatalog.items.map((m) => m.displayName || m.model).join('、') || '当前环境未返回可用模型'
            }}
          </p>
          <div ref="pane" class="catalog-messages" @scroll.passive="scrollMessages">
            <button
              v-if="history?.nextCursor"
              class="outline"
              :disabled="historyBusy"
              @click="readMessages(selected, true)"
            >
              较早消息
            </button>
            <template v-for="turn in history?.turns" :key="threadBase + '/' + history?.epoch + '/' + turn.id">
              <ChatItem
                v-for="item in turn.items"
                :key="item.id"
                :archived="archived"
                :thread-api-base="threadBase"
                :thread-id="selected.thread.id"
                :turn-id="turn.id"
                :item="item"
                :message-anchor="messageKey(turn.id, item.id)"
                :actual-model="turn.actualModel"
              />
              <TurnActivity
                v-if="turn.hasActivity"
                :archived="archived"
                :thread-api-base="threadBase"
                :thread-id="selected.thread.id"
                :turn-id="turn.id"
                :connected="true"
                :cached-count="turn.cachedActivityCount"
              />
            </template>
            <WorkingIndicator
              v-if="!archived && selected.thread.status === 'active' && selected.thread.activeTurnId"
              :key="selected.thread.activeTurnId"
              :started-at="
                selected.thread.activeTurnStartedAt ??
                history?.turns.find((turn) => turn.id === selected?.thread.activeTurnId)?.startedAt
              "
            />
            <div v-for="item in optimistic" :key="item.id" class="outgoing-message">
              <ChatItem
                :item="{ id: item.id, text: item.text, startedAtMs: item.startedAtMs, type: 'userMessage' }"
              />
              <small v-if="item.state === 'unknown'" class="muted">发送结果待核对</small>
            </div>
            <p v-if="!history?.turns.length && !optimistic.length && !messageError" class="muted">
              {{ historyBusy ? '正在读取消息…' : '暂无文字消息' }}
            </p>
          </div>
          <button v-if="latestPending && !historyBusy" class="outline" @click="jumpLatest">
            查看最新消息
          </button>
          <CentralInteractions
            v-if="!archived && !autoInteractionPopup && selected.thread.needsAttention && !interactionRow"
            :key="'inline-' + rowKey(selected.target, selected.epoch, selected.thread.id)"
            :target-id="selected.target"
            :thread-id="selected.thread.id"
            :epoch="selected.epoch"
            :target-label="selected.label"
            :title="selected.thread.title"
            :revision="controlRevision"
            :dock="false"
            @changed="selected && interactionChanged(selected)"
            @shown="selected && markPresented(selected, $event)"
            @fail="report($event, true)"
          />
          <CentralControls
            v-if="!archived"
            :key="rowKey(selected.target, selected.epoch, selected.thread.id)"
            :target-id="selected.target"
            :thread-id="selected.thread.id"
            :epoch="selected.epoch"
            :revision="controlRevision"
            :loaded="selected.loaded"
            :draft="controlDraft"
            :input-history="inputHistory"
            :has-older-inputs="!!history?.nextCursor"
            :load-input-history="loadInputHistory"
            :images="controlImages"
            @update-images="updateImages"
            @update-draft="updateDraft"
            v-model:templates="templates"
            :template-library="templateLibrary"
            @changed="controlChanged"
            @fail="report($event, true)"
            @outgoing="preview"
            @result="operationResult"
            @reviewed="reviewed"
          >
            <template #status="{ thread, canOpenSettings, openSettings }">
              <CentralStatusBar
                :thread="thread ?? selected.thread"
                :limits="limits"
                :quota-stale="quotaStale"
                :can-open-settings="canOpenSettings"
                @settings="openSettings"
              />
            </template>
          </CentralControls>
          <CentralStatusBar
            v-else
            :key="rowKey(selected.target, selected.epoch, selected.thread.id)"
            :thread="selected.thread"
            :limits="limits"
            :quota-stale="quotaStale"
          />
        </section>
      </div>
      <CentralInteractions
        v-if="interactionRow"
        ref="interactionPanel"
        :inert="lifecycleOpen || !!auxPanel || !!tagEditor || historySearchOpen"
        @focusin="rememberInteractionFocus"
        :key="'dock-' + rowKey(interactionRow.target, interactionRow.epoch, interactionRow.thread.id)"
        :target-id="interactionRow.target"
        :thread-id="interactionRow.thread.id"
        :epoch="interactionRow.epoch"
        :target-label="interactionRow.label"
        :title="interactionRow.thread.title"
        :revision="controlRevision"
        :dock="true"
        :automatic="interactionAutomatic"
        @changed="interactionRow && interactionChanged(interactionRow)"
        @shown="interactionRow && markPresented(interactionRow, $event)"
        @fail="report($event)"
        @close="closeInteraction()"
      />
    </div>
    <p v-if="messageError" role="alert">{{ messageError }}</p>
  </div>
  <HistorySearchPanel
    v-if="historySearchOpen && selected"
    :key="rowKey(selected.target, selected.epoch, selected.thread.id)"
    :thread-id="selected.thread.id"
    :thread-api-base="threadBase"
    :archived="archived"
    :initial-query="''"
    :connected="!reconnecting"
    :can-locate="canLocate"
    @close="historySearchOpen = false"
    @locate="locateHistory"
  />
  <TagEditor
    v-if="tagEditor"
    :tags="prefs.data(tagEditor).tags"
    :selected="tagEditor.thread ? (prefs.data(tagEditor).tagAssignments[tagEditor.thread] ?? []) : undefined"
    :title="tagEditor.title"
    :busy="tagEditorBusy"
    :error="tagEditorError"
    @close="!tagEditorBusy && (tagEditor = null)"
    @save="saveTagEditor"
  />

  <CentralOperationHistory
    v-if="auxPanel === 'history'"
    :initial-target="historyTarget"
    @close="auxPanel = null"
  />
  <CentralNotificationPanel v-if="auxPanel === 'notifications'" :rows="rows" @close="auxPanel = null" />
  <div v-if="copyNotice" class="toast" role="status">{{ copyNotice }}</div>
  <CentralLifecycle
    v-if="lifecycleOpen"
    :targets="lifecycleTargets"
    :initial-target="selectedTarget"
    :row="lifecycleRow"
    :archived="archived"
    :pinned="!!lifecycleRow && isPinned(lifecycleRow)"
    :preference-busy="!!lifecycleRow && !!prefs.busy.value[prefs.key(lifecycleRow)]"
    @copied="resumeCopied"
    @pin="togglePreference('pins')"
    @tags="lifecycleRow && openTagEditor(lifecycleRow)"
    @close="closeLifecycle"
    @completed="lifecycleCompleted"
    @fail="report($event)"
  />
</template>
<style scoped>
.catalog-tools,
.catalog-chat header {
  display: flex;
  gap: 0.6rem;
  align-items: center;
  flex-wrap: wrap;
}
.catalog-tools label {
  display: grid;
  gap: 0.25rem;
  min-width: 0;
}
.catalog-tools input,
.catalog-tools select {
  font-size: 1rem;
  max-width: 100%;
}
.central-details {
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.central-aux-tools {
  display: inline-flex;
  gap: 6px;
  flex-wrap: wrap;
  margin: 5px;
}
.central-interaction-setting {
  font-size: 13px;
  color: var(--muted);
}
.central-interaction-setting summary {
  cursor: pointer;
}
.central-interaction-setting label {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.central-interaction-setting select {
  max-width: 100%;
  font-size: 16px;
}
.catalog-layout {
  display: grid;
  grid-template-columns: minmax(12rem, 1fr) minmax(0, 2fr);
  gap: 1rem;
  margin-top: 1rem;
}
.catalog-layout aside,
.catalog-messages {
  overflow: auto;
  max-height: 60dvh;
  min-width: 0;
}
.catalog-row {
  width: 100%;
  display: grid;
  gap: 0.2rem;
  padding: 0.65rem;
  text-align: left;
  background: transparent;
  color: inherit;
  border: 0;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}
.central-unread {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent, #467beb);
  margin-left: 6px;
}
.central-catalog-entry {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 4px;
  border-bottom: 1px solid var(--border);
}
.central-catalog-entry .catalog-row {
  flex: 1;
  min-width: 0;
  border-bottom: 0;
}
.central-quick-key {
  position: relative;
  flex: none;
  width: 38px;
  min-height: 38px;
  padding: 4px;
}
.central-row-more {
  display: grid;
  place-items: center;
  flex: none;
  width: 26px;
  height: 26px;
  min-height: 26px;
  min-width: 26px;
  padding: 0;
  border-radius: 6px;
}
@media (max-width: 760px) {
  .central-row-more {
    width: 28px;
    height: 28px;
    min-width: 28px;
    min-height: 28px;
  }
}
.central-quick-key .red-dot {
  position: absolute;
  right: 3px;
  top: 3px;
}
.catalog-row[aria-current='true'] {
  box-shadow: inset 3px 0 var(--accent);
  background: var(--surface);
}
.catalog-chat {
  min-width: 0;
}
.catalog-chat header {
  overflow-wrap: anywhere;
}
.catalog-chat article {
  padding: 0.7rem 0;
  border-bottom: 1px solid var(--border);
}
.catalog-chat small,
.catalog-row small,
.catalog-chat footer {
  color: var(--muted);
}
@media (max-width: 680px) {
  .catalog-layout {
    display: block;
  }
  .reading aside {
    display: none;
  }
}

.central-session-workspace {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  overflow: hidden;
}
.central-session-toolbar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.central-session-toolbar h2 {
  margin: 0;
  font-size: 1.1rem;
}
.central-session-toolbar .catalog-tools {
  flex-basis: 100%;
  gap: 5px;
}
.central-session-toolbar button {
  font-size: 13px;
  padding: 5px 8px;
}
.central-interaction-setting {
  margin-left: auto;
}
.central-session-workspace > p {
  margin: 2px 0;
  flex: none;
}
.central-dock-layout {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  gap: 8px;
}
@media (max-width: 1199px) {
  .central-dock-layout {
    flex-direction: column;
    gap: 4px;
  }
}
.catalog-layout {
  flex: 1;
  min-height: 0;
  min-width: 0;
  margin-top: 0;
  gap: 8px;
  grid-template-columns: minmax(220px, 32%) minmax(0, 1fr);
}
.catalog-layout aside,
.catalog-messages {
  max-height: none;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
}
.catalog-layout aside {
  border-right: 1px solid var(--border);
  padding-right: 5px;
}
.catalog-chat {
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  overflow: auto;
}
.catalog-chat header {
  gap: 6px;
  flex: none;
}
.catalog-chat h3 {
  margin: 0;
  flex: 1;
  min-width: 0;
  font-size: 1rem;
}
.central-chat-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.central-chat-tools button,
.catalog-chat header button {
  font-size: 12px;
  padding: 4px 7px;
}
.central-chat-identity {
  flex-basis: 100%;
  font-size: 11px;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.catalog-messages {
  flex: 1;
  min-height: 70px;
}
.catalog-row {
  padding: 6px;
  border-radius: 6px;
}
.catalog-row small {
  font-size: 11px;
}
.central-directory {
  width: 100%;
  text-align: left;
  display: grid;
  gap: 3px;
  overflow-wrap: anywhere;
  padding: 6px;
  font-size: 13px;
  margin-block: 4px;
}
.central-directory small {
  font-size: 11px;
  color: var(--muted);
}
.mobile-chat-options {
  display: none;
}
.central-catalog-heading {
  display: flex;
  gap: 5px;
  align-items: center;
}
.central-catalog-heading h2 {
  margin-right: 4px;
}
.central-catalog-heading > button {
  width: 36px;
  height: 36px;
  display: grid;
  place-items: center;
  padding: 0;
  flex: none;
}
.central-search-toggle svg {
  width: 20px;
  height: 20px;
}
.central-search-toggle.active {
  background: var(--accent-bg);
  color: var(--accent);
}
.central-scan-toggle span {
  font-size: 23px;
}
.central-search-row {
  display: flex;
  flex-basis: 100%;
  align-items: center;
  gap: 6px;
}
.central-search-row input {
  flex: 1;
  min-width: 0;
  font-size: 16px;
}

@media (max-width: 760px) {
  .central-session-toolbar {
    gap: 4px;
  }
  .central-session-toolbar h2 {
    display: none;
  }
  .central-session-toolbar .central-aux-tools {
    margin: 0;
    gap: 4px;
  }
  .catalog-tools label {
    font-size: 11px;
    gap: 2px;
  }
  .catalog-tools select,
  .catalog-tools input {
    font-size: 16px;
    width: 100%;
    min-width: 0;
  }
  .catalog-tools > label {
    flex: 1;
    min-width: 65px;
  }
  .mobile-chat-options {
    display: inline-flex;
  }
  .catalog-layout {
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .catalog-layout aside {
    flex: 1;
    border: 0;
    padding: 0;
  }
  .central-reading:not(.central-toolbar-open) .central-session-toolbar {
    display: none;
  }
  .catalog-chat {
    flex: 1;
    min-height: 0;
  }
  .reading aside {
    display: none;
  }
  .catalog-chat .central-details {
    max-height: 25dvh;
    overflow: auto;
  }
}
</style>
