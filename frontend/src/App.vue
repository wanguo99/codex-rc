<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import PendingCard from './PendingCard.vue'
import ToolRail, { type RailAction } from './ToolRail.vue'
import DevicesPanel from './DevicesPanel.vue'
import LifecycleDialog from './LifecycleDialog.vue'
import StatusBar from './StatusBar.vue'
import SessionRow from './SessionRow.vue'
import GroupHeader from './GroupHeader.vue'
import GroupDirectory from './GroupDirectory.vue'
import { buildSessionSections, groupDirectory, sessionGroupOf } from './sessionGroups'
import AppearancePanel from './AppearancePanel.vue'
import QueuePanel from './QueuePanel.vue'
import NotificationPanel from './NotificationPanel.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import ThreadDetails from './ThreadDetails.vue'
import OperationsPanel from './OperationsPanel.vue'
import TurnActivity from './TurnActivity.vue'
import TranscriptBlock from './TranscriptBlock.vue'
import { loadAppearance, saveAppearance, type Appearance, type ReadingMode } from './appearance'
import { usePreferencesSync } from './preferencesSync'
import { useSessionCatalog } from './sessionCatalog'
import { request, ApiError, clearOperations, setOperationScope, opaqueId, outstandingOperations } from './api'
import ChatItem from './ChatItem.vue'
import ComposerInput from './ComposerInput.vue'
import AttachmentPreview from './AttachmentPreview.vue'
import QuickActions from './QuickActions.vue'
import type { QuickActionId } from './quickActions'
import SessionLibrary from './SessionLibrary.vue'
import { applyBatch, type BatchAction } from './sessionSelection'
import { resetQuota } from './quotaStore'
import MessageSearchPanel from './MessageSearchPanel.vue'
import HistorySearchPanel from './HistorySearchPanel.vue'
import { findMessages, messageKey } from './messageSearch'
import { copyText } from './markdown'
import { loadPreferences, savePreferences, UNGROUPED } from './preferences'
import {
  mergeLive,
  mergePages,
  recordCount,
  splitLatest,
  transcriptBlocks,
  TRANSCRIPT_PAGE_SIZE,
  VIRTUALIZE_AFTER,
} from './transcript'
import type { Answer, HistoryPage, Pending, State, ThreadDetail, ThreadSummary, Turn } from './types'
import { normalizeState, normalizeDetail, normalizeThread, type WireState, type WireDetail } from './types'

const authLoading = ref(true),
  authenticated = ref(false),
  password = ref(''),
  loginBusy = ref(false),
  rememberLogin = ref(true)
const permissions = ref<string[]>([]),
  pairingLogin = ref(false),
  showDevices = ref(false)
const permitted = (permission: string) => permissions.value.includes(permission)
let authEpoch = 0
const state = ref<State>({ connected: false, revision: 0, restricted: false, threads: [] })
const selected = ref<string | null>(null),
  detail = ref<ThreadDetail | null>(null),
  search = ref(''),
  error = ref('')
// Read/synchronization failures are transient; never clear a write-operation error on reconnect.
const syncError = ref('')
let historyReadInterrupted = false
function isTransportReadError(e: unknown) {
  return e instanceof ApiError && !e.operationId && (e.status === 0 || e.status >= 500 || e.status === 200)
}
let draftGeneration = 0
const templates = ref<string[]>([])
const drafts = ref<Record<string, string>>({}),
  answering = ref(false),
  mobileChat = ref(false)
type OutgoingMessage = {
  id: string
  clientId?: string
  text: string
  plainText: string
  expectedTurnId: string | null
  baseline: string[]
  acceptedAt?: number
  startedAtMs: number
  error?: string
  recovery?: { text: string; images: string[]; uncertain: boolean }
}
const outgoing = ref<Record<string, OutgoingMessage[]>>({})
const fallbackClaims = new Map<string, Set<string>>()
const sendingThreads = ref(new Set<string>())
const sending = computed(() => !!selected.value && sendingThreads.value.has(selected.value))
const currentOutgoing = computed(() => outgoing.value[selected.value ?? ''] ?? [])
const wsOnline = ref(false),
  scroll = ref<HTMLElement | null>(null),
  transcriptContent = ref<HTMLElement | null>(null),
  followingLatest = ref(true)
const awayFromBottom = computed(() => !followingLatest.value)
const scanBusy = ref(false),
  scanNotice = ref(''),
  scanFailed = ref(false),
  toast = ref(''),
  showInfo = ref(false)
const isMobile = ref(window.innerWidth <= 760),
  prefs = ref(loadPreferences())
const preferenceSync = usePreferencesSync(prefs)
const readingOverrides = ref<Record<string, ReadingMode>>({})
const appearance = ref(loadAppearance()),
  showAppearance = ref(false)
const mobileRailOpen = ref(false),
  mobileRailTrigger = ref<HTMLButtonElement | null>(null)
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)')
function applyTheme() {
  document.documentElement.dataset.theme =
    appearance.value.theme === 'system' ? (systemTheme.matches ? 'dark' : 'light') : appearance.value.theme
  saveAppearance(appearance.value)
}
watch(appearance, applyTheme, { deep: true, immediate: true })
systemTheme.addEventListener('change', applyTheme)
function changeAppearance(value: Appearance) {
  appearance.value = value
  showAppearance.value = false
}
const filter = ref<'all' | 'attention' | 'running' | 'idle' | 'unread' | 'hidden' | 'history' | 'archived'>(
  'all',
)
const groupFilter = ref('')
const isSavedFilter = computed(() => filter.value === 'archived')
const showOperations = ref(false),
  showLibrary = ref(false)
const showQueue = ref(false),
  showNotifications = ref(false),
  showWorkspace = ref(false)
const imageDrafts = ref<Record<string, string[]>>({}),
  filePicker = ref<HTMLInputElement | null>(null)
const replaceImageIndex = ref<number | null>(null)
let notificationTarget: string | null = null
function notificationMessage(event: MessageEvent) {
  if (event.data?.type === 'open-thread' && typeof event.data.threadId === 'string') {
    notificationTarget = event.data.threadId
    scheduleRefresh()
  }
}
const lifecycleDialog = ref<{
  thread: ThreadSummary
  action: 'rename' | 'archive' | 'unarchive' | 'delete'
  archived: boolean
} | null>(null)
const savedThreads = ref<ThreadSummary[]>([]),
  savedCursor = ref<string | null>(null),
  savedLoading = ref(false),
  savedError = ref(''),
  resumeBusy = ref<string | null>(null)
let savedEpoch = 0,
  savedSearchTimer: number | undefined
const catalog = useSessionCatalog(api)
const {
  all: catalogRows,
  loading: catalogLoading,
  searching: catalogSearching,
  error: catalogError,
  searchError: catalogSearchError,
  more: catalogMore,
} = catalog
const liveIds = computed(() => new Set(state.value.threads.map((t) => t.id)))
let catalogLiveKey = ''
const allThreads = computed(() => {
  const rows = new Map(
    catalogRows.value.map((t) => [
      t.id,
      {
        ...t,
        status: 'notLoaded',
        attached: false,
        canSend: false,
        activeTurnId: null,
        needsAttention: false,
        pendingCount: 0,
        flags: [],
      } as ThreadSummary,
    ]),
  )
  for (const thread of state.value.threads) rows.set(thread.id, thread)
  return [...rows.values()]
})
const selectedCold = computed(() => !!selected.value && !liveIds.value.has(selected.value))
const rowMenu = ref<string | null>(null),
  groupEditor = ref<{ id?: string; target?: string; returnTo?: 'manage' | 'move' } | null>(null),
  groupName = ref(''),
  groupError = ref('')
const groupWindow = ref<{ mode: 'manage' | 'move'; target?: string } | null>(null)
let groupFocus: HTMLElement | null = null
const groupTarget = computed(() => allThreads.value.find((t) => t.id === groupWindow.value?.target) ?? null)
const quickThread = ref<string | null>(null),
  quickPending = ref<Pending[]>([]),
  quickNeedsAttention = ref(false),
  quickError = ref(''),
  quickLoading = ref(false)
const menuSummary = computed(() => allThreads.value.find((t) => t.id === rowMenu.value) ?? null)
const quickTitle = computed(
  () => state.value.threads.find((t) => t.id === quickThread.value)?.title ?? '待处理会话',
)
let scrollGeneration = 0,
  bottomFrame: number | undefined,
  transcriptObserver: ResizeObserver | undefined
let lastScrollGeometry: { el: HTMLElement; height: number; viewport: number } | undefined
const visibleTurns = ref<Turn[]>([]),
  historyPrefix = ref<Turn[]>([]),
  historyCursor = ref<string | null>(null),
  historyReady = ref(false),
  historyLoading = ref(false),
  historyError = ref(''),
  historyGap = ref(false)
let transcriptAbort = new AbortController()
let transcriptGeneration = 0,
  previousScrollTop = 0,
  adjustingHistory = false,
  touchStartY: number | null = null
const showHistorySearch = ref(false)
const showShortcuts = ref(false)
const messageSearchOpen = ref(false),
  messageQuery = ref(''),
  activeMatch = ref('')
const messageMatches = computed(() => findMessages(visibleTurns.value, messageQuery.value))
const matchIndex = computed(() => messageMatches.value.findIndex((m) => m.key === activeMatch.value))
const searchButton = ref<HTMLButtonElement | null>(null)
function shortcutsFromMenu() {
  closeMenu()
  showShortcuts.value = true
}
const shortcutIds = computed<QuickActionId[]>(() => {
  const ids: QuickActionId[] = ['search', 'copyId', 'resume', 'details', 'latest', 'operations']
  if (permitted('manage')) ids.push('pin', 'groups')
  if (!selectedCold.value && current.value?.needsAttention && state.value.connected) ids.push('pending')
  if (state.value.connected && !selectedCold.value && !draftImages.value.length) ids.push('queue')
  return ids
})
function executeShortcut(id: QuickActionId, event: MouseEvent) {
  const t = current.value
  if (!t || !shortcutIds.value.includes(id)) return
  showShortcuts.value = false
  switch (id) {
    case 'search':
      messageSearchOpen.value = true
      break
    case 'copyId':
      void copyThreadId(t.id)
      break
    case 'resume':
      void copyResume(t.id)
      break
    case 'details':
      showInfo.value = true
      break
    case 'pin':
      togglePin(t.id)
      break
    case 'groups':
      openRowMenu(t.id, event)
      break
    case 'pending':
      void openQuick(t.id, event)
      break
    case 'queue':
      showQueue.value = true
      break
    case 'latest':
      goBottom()
      break
    case 'operations':
      showOperations.value = true
      break
  }
}
function searchFromMenu() {
  closeMenu()
  messageSearchOpen.value = true
}
function closeMessageSearch(focus = true) {
  showHistorySearch.value = false
  messageSearchOpen.value = false
  messageQuery.value = ''
  activeMatch.value = ''
  if (focus) void nextTick(() => searchButton.value?.focus({ preventScroll: true }))
}
async function locateHistory(turnId: string, itemId: string, query: string) {
  const loaded = visibleTurns.value.some(
    (turn) => turn.id === turnId && turn.items.some((item) => item.id === itemId),
  )
  if (!loaded) {
    showToast('该消息尚未加载，请使用查看原消息。')
    return
  }
  messageQuery.value = query
  await nextTick()
  const index = messageMatches.value.findIndex((m) => m.key === messageKey(turnId, itemId))
  if (index < 0) {
    showToast('该消息只加载了节选，请使用查看原消息。')
    return
  }
  showHistorySearch.value = false
  void jumpMatch(index)
}
async function jumpMatch(index: number) {
  const matches = messageMatches.value
  if (!messageSearchOpen.value || !matches.length) return
  const target = matches[(index + matches.length) % matches.length]
  activeMatch.value = target.key
  followingLatest.value = false
  const generation = transcriptGeneration
  await nextTick()
  if (generation !== transcriptGeneration || activeMatch.value !== target.key || !messageSearchOpen.value)
    return
  const el = [...(scroll.value?.querySelectorAll<HTMLElement>('[data-message-key]') ?? [])].find(
    (node) => node.dataset.messageKey === target.key,
  )
  el?.scrollIntoView({ block: 'center', inline: 'nearest' })
}
watch(messageQuery, () => {
  activeMatch.value = ''
  if (messageMatches.value.length) void jumpMatch(messageMatches.value.length - 1)
})
watch(messageMatches, (matches) => {
  if (messageSearchOpen.value && matches.length && !matches.some((m) => m.key === activeMatch.value))
    void jumpMatch(matches.length - 1)
  else if (!matches.length) activeMatch.value = ''
})
function resetTranscript() {
  showShortcuts.value = false
  transcriptAbort.abort()
  transcriptAbort = new AbortController()
  closeMessageSearch(false)
  transcriptGeneration++
  visibleTurns.value = []
  historyPrefix.value = []
  historyCursor.value = null
  historyReady.value = false
  historyLoading.value = false
  historyError.value = ''
  historyReadInterrupted = false
  historyGap.value = false
  adjustingHistory = false
  previousScrollTop = 0
  touchStartY = null
  followingLatest.value = true
}
let socket: WebSocket | undefined,
  refreshTimer: number | undefined,
  poll: number | undefined,
  retry: number | undefined,
  toastTimer: number | undefined
let refreshing = false,
  rerun = false,
  destroyed = false,
  loadedOnce = false,
  quickFocus: HTMLElement | null = null,
  menuFocus: HTMLElement | null = null

const chatVisible = computed(() => !isMobile.value || mobileChat.value)
const current = computed(() => (detail.value?.id === selected.value ? detail.value : null))
// Prefer the official userMessage.clientId. An older snapshot can omit
// that field; only after a successful acknowledgement may a newly observed,
// same-turn, same-text user item remove a provisional bubble. Never remove
// or merge actual transcript items, including repeated terminal messages.
function reconcileOutgoing(thread: ThreadDetail, turns: Turn[]) {
  const pending = outgoing.value[thread.id]
  if (!pending?.length) return
  const confirmed = new Set(
    [...thread.turns, ...turns].flatMap((turn) =>
      turn.items.filter((item) => item.type === 'userMessage' && item.clientId).map((item) => item.clientId),
    ),
  )
  const claimed = fallbackClaims.get(thread.id) ?? new Set<string>()
  const remaining = pending.filter((row) => {
    if (row.clientId && confirmed.has(row.clientId)) return false
    if (!row.acceptedAt) return true
    const match = thread.turns
      .flatMap((turn) => turn.items.map((item) => ({ turn, item })))
      .find(({ turn, item }) => {
        const key = messageKey(turn.id, item.id)
        return (
          item.type === 'userMessage' &&
          !item.clientId &&
          (!row.expectedTurnId || turn.id === row.expectedTurnId) &&
          !row.baseline.includes(key) &&
          !claimed.has(key) &&
          (item.text === row.text || item.text === row.plainText)
        )
      })
    if (match) {
      claimed.add(messageKey(match.turn.id, match.item.id))
      return false
    }
    if (Date.now() - row.acceptedAt > 30000) {
      // A confirmed operation should never occupy the transcript indefinitely.
      // This does not retry, or assert that a missing transcript item failed.
      if (selected.value === thread.id) showToast('消息已提交，但记录尚未同步，请刷新核对。')
      return false
    }
    return true
  })
  if (claimed.size > 1000) claimed.delete(claimed.values().next().value!)
  if (claimed.size) fallbackClaims.set(thread.id, claimed)
  if (remaining.length !== pending.length) outgoing.value[thread.id] = remaining
}
watch([visibleTurns, current], ([turns, thread]) => {
  if (thread) reconcileOutgoing(thread, turns)
})
const readingMode = computed(
  () => (selected.value && readingOverrides.value[selected.value]) || appearance.value.readingMode,
)
function setReadingMode(event: Event) {
  const id = rowMenu.value
  if (!id) return
  const mode = (event.target as HTMLSelectElement).value
  if (mode === 'default') delete readingOverrides.value[id]
  else if (['text', 'summary', 'manual'].includes(mode)) {
    if (Object.keys(readingOverrides.value).length >= 200 && !readingOverrides.value[id]) {
      showToast('会话阅读覆盖项已达上限')
      return
    }
    readingOverrides.value[id] = mode as ReadingMode
  }
}
const isPinned = (id: string) => prefs.value.pins.includes(id)
const isHidden = (id: string) => prefs.value.hidden.includes(id)
const isUnread = (t: ThreadSummary) =>
  Boolean(t.lastAgentVersion && prefs.value.seen[t.id] !== t.lastAgentVersion)
const project = (cwd: string) => cwd.split('/').filter(Boolean).pop() ?? 'Codex'
const initials = (t: ThreadSummary) => project(t.cwd).slice(0, 2).toUpperCase()
const statusText = (t: ThreadSummary) =>
  t.needsAttention
    ? '等待交互'
    : t.status === 'active'
      ? '正在执行'
      : t.status === 'idle'
        ? '空闲'
        : t.status === 'notLoaded'
          ? '未加载'
          : t.status === 'systemError'
            ? '异常'
            : '不可用'
const attentionCount = computed(() => state.value.threads.filter((t) => t.needsAttention).length)
const hiddenAttentionCount = computed(
  () => state.value.threads.filter((t) => isHidden(t.id) && t.needsAttention).length,
)
const statusOptions = [
  { id: 'all', label: '全部状态' },
  { id: 'attention', label: '待处理' },
  { id: 'running', label: '运行中' },
  { id: 'unread', label: '未读' },
  { id: 'idle', label: '空闲' },
  { id: 'hidden', label: '隐藏' },
  { id: 'history', label: '未加载' },
  { id: 'archived', label: '归档' },
] as const
const groupOptions = computed(() => [{ id: UNGROUPED, label: '未分组' }, ...prefs.value.groups])
const groupLabels = computed(() => new Map(groupOptions.value.map((group) => [group.id, group.label])))
function groupOf(id: string) {
  return sessionGroupOf(id, prefs.value.groups, prefs.value.assignments)
}
function groupLabel(id: string) {
  return groupLabels.value.get(groupOf(id)) ?? '未分组'
}
function matchesGroup(id: string) {
  return !groupFilter.value || groupOf(id) === groupFilter.value
}
watch(groupOptions, (options) => {
  if (groupFilter.value && !options.some((group) => group.id === groupFilter.value)) groupFilter.value = ''
})
const savedVisible = computed(() => {
  const loaded = new Set(state.value.threads.map((t) => t.id))
  return savedThreads.value.filter((t) => !loaded.has(t.id) && matchesGroup(t.id))
})
const rankById = computed(() => new Map(prefs.value.manualOrder.map((id, index) => [id, index])))
function sessionTime(t: ThreadSummary) {
  return t.lastInputAt ?? (t.status === 'notLoaded' ? (t.recencyAt ?? 0) : 0)
}
function compareInput(a: ThreadSummary, b: ThreadSummary) {
  return sessionTime(b) - sessionTime(a) || a.id.localeCompare(b.id)
}
function compareSessions(a: ThreadSummary, b: ThreadSummary) {
  const attention = Number(b.needsAttention) - Number(a.needsAttention)
  if (attention) return attention
  if (a.needsAttention) return compareInput(a, b)
  const pinned = Number(isPinned(b.id)) - Number(isPinned(a.id))
  const rank = rankById.value
  return pinned || (rank.get(a.id) ?? 2000) - (rank.get(b.id) ?? 2000) || compareInput(a, b)
}
const filtered = computed(() =>
  allThreads.value
    .filter((t) => {
      const hidden = isHidden(t.id),
        kind = filter.value
      if (kind === 'archived' || !matchesGroup(t.id)) return false
      if (kind === 'hidden' ? !hidden : kind === 'attention' ? !t.needsAttention : hidden) return false
      if (
        (kind === 'history' && t.status !== 'notLoaded') ||
        (kind === 'running' && t.status !== 'active') ||
        (kind === 'idle' && t.status !== 'idle') ||
        (kind === 'unread' && !isUnread(t))
      )
        return false
      return `${t.title} ${t.cwd} ${t.id} ${t.lastMessage?.preview ?? ''} ${groupLabel(t.id)}`
        .toLowerCase()
        .includes(search.value.trim().toLowerCase())
    })
    .sort(compareSessions),
)
const foldableGroups = computed(() => filter.value === 'all' && !search.value.trim() && !groupFilter.value)
const sections = computed(() =>
  buildSessionSections(filtered.value, prefs.value.groups, prefs.value.assignments, foldableGroups.value),
)
// Drag only within a group and priority tier. Other views may be incomplete
// (hidden/search/filtered), so they cannot accidentally rewrite ordering.
const reorderEnabled = computed(() => permitted('manage') && filter.value === 'all' && !search.value.trim())
const sessionDrag = ref<{ source: string; pointer: number; target: string | null; after: boolean } | null>(
  null,
)
function sameReorderTier(a: ThreadSummary, b: ThreadSummary) {
  return (
    !a.needsAttention &&
    !b.needsAttention &&
    isPinned(a.id) === isPinned(b.id) &&
    groupOf(a.id) === groupOf(b.id)
  )
}
function reorderable(thread: ThreadSummary) {
  return (
    reorderEnabled.value &&
    !thread.needsAttention &&
    filtered.value.some((t) => t.id !== thread.id && sameReorderTier(t, thread))
  )
}
function validDrop(source: string, target: string) {
  if (!reorderEnabled.value || source === target) return false
  const a = filtered.value.find((t) => t.id === source)
  const b = filtered.value.find((t) => t.id === target)
  return !!a && !!b && sameReorderTier(a, b)
}
function reorderSession(source: string, target: string, after: boolean) {
  if (!validDrop(source, target)) return
  const order = [
    ...new Set([...prefs.value.manualOrder, ...[...allThreads.value].sort(compareInput).map((t) => t.id)]),
  ]
  if (order.length > 2000) {
    showToast('手动排序容量已满，请恢复自动排序后重试。')
    return
  }
  order.splice(order.indexOf(source), 1)
  order.splice(order.indexOf(target) + Number(after), 0, source)
  prefs.value.manualOrder = order
}
function startSessionDrag(id: string, event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0 || sessionDrag.value) return
  const thread = filtered.value.find((t) => t.id === id)
  if (!thread || !reorderable(thread)) return
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  sessionDrag.value = { source: id, pointer: event.pointerId, target: null, after: false }
}
function moveSessionDrag(event: PointerEvent) {
  const drag = sessionDrag.value
  if (!drag || drag.pointer !== event.pointerId) return
  const row = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('.thread-entry')
  const target = row?.dataset.threadId
  drag.target = target && validDrop(drag.source, target) ? target : null
  if (row && drag.target) {
    const rect = row.getBoundingClientRect()
    drag.after = event.clientY > rect.top + rect.height / 2
  }
  const list = (event.currentTarget as HTMLElement).closest('.thread-list')
  if (list) {
    const rect = list.getBoundingClientRect()
    if (event.clientY < rect.top + 24) list.scrollBy(0, -14)
    else if (event.clientY > rect.bottom - 24) list.scrollBy(0, 14)
  }
}
function endSessionDrag(event: PointerEvent, cancel = false) {
  const drag = sessionDrag.value
  if (!drag || drag.pointer !== event.pointerId) return
  sessionDrag.value = null
  if (!cancel && drag.target) reorderSession(drag.source, drag.target, drag.after)
}
function reorderByKey(id: string, delta: number) {
  const source = filtered.value.find((t) => t.id === id)
  if (!source) return
  const siblings = filtered.value.filter((t) => sameReorderTier(source, t))
  const target = siblings[siblings.findIndex((t) => t.id === id) + delta]
  if (target) reorderSession(id, target.id, delta > 0)
}
watch(reorderEnabled, (enabled) => {
  if (!enabled) sessionDrag.value = null
})
const directoryEntries = computed(() =>
  groupDirectory(prefs.value.groups, prefs.value.assignments, allThreads.value, prefs.value.hidden),
)
const isCollapsed = (id: string) => foldableGroups.value && prefs.value.collapsed.includes(id)
const allGroupsCollapsed = computed(
  () => sections.value.length > 0 && sections.value.every((group) => isCollapsed(group.id)),
)
function toggleAllGroups() {
  if (!foldableGroups.value) return
  const ids = new Set(sections.value.map((g) => g.id))
  if (allGroupsCollapsed.value) prefs.value.collapsed = prefs.value.collapsed.filter((id) => !ids.has(id))
  else prefs.value.collapsed = [...new Set([...prefs.value.collapsed, ...ids])]
}
const projects = computed(() =>
  [...new Set(allThreads.value.map((t) => t.cwd).filter(Boolean))].sort((a, b) => a.localeCompare(b)),
)
function projectLabel(path: string) {
  const name = project(path)
  if (projects.value.filter((p) => project(p) === name).length < 2) return name
  const parts = path.split('/').filter(Boolean)
  return parts.length > 1 ? parts.slice(-2).join('/') : path
}
const draft = computed({
  get: () => (selected.value ? (drafts.value[selected.value] ?? '') : ''),
  set: (v) => {
    if (selected.value) drafts.value[selected.value] = v
  },
})
const draftImages = computed(() => (selected.value ? (imageDrafts.value[selected.value] ?? []) : []))
const canSend = computed(() =>
  Boolean(
    permitted('message') &&
    current.value?.canSend &&
    state.value.connected &&
    !current.value.needsAttention &&
    !selectedCold.value &&
    !sending.value &&
    (current.value.status === 'idle' || (current.value.status === 'active' && current.value.activeTurnId)),
  ),
)
const canDraft = computed(() =>
  Boolean(permitted('message') && current.value?.canSend && !selectedCold.value && state.value.connected),
)
const hasOlder = computed(
  () => historyReady.value && Boolean(historyCursor.value || historyPrefix.value.length),
)
const loadedRecordCount = computed(() => recordCount(visibleTurns.value))
const blocks = computed(() => transcriptBlocks(visibleTurns.value))
const virtualize = computed(
  () => loadedRecordCount.value > VIRTUALIZE_AFTER && !appearance.value.renderAllMessages,
)

function formatTime(epoch?: number | null) {
  if (!epoch) return ''
  const d = new Date(epoch * 1000)
  return d.toDateString() === new Date().toDateString()
    ? d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' })
}
function turnTime(epoch?: number | null) {
  return epoch
    ? new Date(epoch * 1000).toLocaleString('zh-CN', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    : ''
}
function showToast(message: string) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => {
    toast.value = ''
  }, 2400)
}
const libraryThreads = computed(() => (isSavedFilter.value ? savedVisible.value : filtered.value))
function applyLibrary(ids: string[], action: BatchAction, group: string) {
  if (!permitted('manage')) return
  const currentIds = new Set(ids)
  const chosen = libraryThreads.value.filter((t) => currentIds.has(t.id))
  if (chosen.length !== currentIds.size) {
    showToast('会话范围已变化，请重新选择')
    return
  }
  try {
    prefs.value = applyBatch(prefs.value, chosen, action, group)
    showLibrary.value = false
    showToast('已应用到 ' + chosen.length + ' 个会话')
  } catch (e) {
    showToast((e as Error).message)
  }
}
function togglePin(id: string) {
  const pinned = isPinned(id)
  prefs.value.pins = pinned ? prefs.value.pins.filter((x) => x !== id) : [id, ...prefs.value.pins]
  closeMenu()
  showToast(pinned ? '已取消置顶' : '已置顶会话')
}
function toggleHide(id: string) {
  const hidden = isHidden(id)
  prefs.value.hidden = hidden ? prefs.value.hidden.filter((x) => x !== id) : [id, ...prefs.value.hidden]
  closeMenu()
  showToast(hidden ? '已恢复会话' : '已隐藏，可在“隐藏”中恢复')
}
function setGroup(id: string, group: string) {
  if (
    !allThreads.value.some((t) => t.id === id) ||
    (group !== UNGROUPED && !prefs.value.groups.some((g) => g.id === group))
  ) {
    showToast('会话或分组已变化，请重新选择')
    return
  }
  if (
    group !== UNGROUPED &&
    !prefs.value.assignments[id] &&
    Object.keys(prefs.value.assignments).length >= 2000
  ) {
    showToast('会话分组已达容量上限')
    return
  }
  if (group === UNGROUPED) delete prefs.value.assignments[id]
  else prefs.value.assignments[id] = group
  prefs.value.collapsed = prefs.value.collapsed.filter((x) => x !== group)
  closeMenu()
  showToast('已移动会话')
}
function toggleFold(id: string) {
  if (prefs.value.collapsed.includes(id))
    prefs.value.collapsed = prefs.value.collapsed.filter((x) => x !== id)
  else prefs.value.collapsed.push(id)
}
function openGroupManager(event: MouseEvent) {
  groupFocus = event.currentTarget as HTMLElement
  groupWindow.value = { mode: 'manage' }
}
function openMoveGroup() {
  const id = rowMenu.value
  if (!id) return
  groupFocus = menuFocus
  rowMenu.value = null
  menuFocus = null
  groupWindow.value = { mode: 'move', target: id }
}
function restoreGroupFocus(threadId?: string) {
  const prior = groupFocus
  void nextTick(() => {
    const row = threadId
      ? [...document.querySelectorAll<HTMLElement>('.thread-entry')].find(
          (el) => el.dataset.threadId === threadId,
        )
      : undefined
    const target = prior?.isConnected
      ? prior
      : (row?.querySelector<HTMLElement>('.row-more') ?? document.querySelector<HTMLElement>('.group-manage'))
    target?.focus({ preventScroll: true })
  })
}
function closeGroupWindow(restoreFocus = true) {
  groupWindow.value = null
  if (restoreFocus) restoreGroupFocus()
}
function moveFromDirectory(id: string) {
  const target = groupWindow.value?.target
  if (!target) return
  closeGroupWindow(false)
  setGroup(target, id)
  restoreGroupFocus(target)
}
function reorderGroup(id: string, direction: number) {
  const groups = [...prefs.value.groups]
  const i = groups.findIndex((g) => g.id === id),
    target = i + direction
  if (i < 0 || target < 0 || target >= groups.length) return
  ;[groups[i], groups[target]] = [groups[target], groups[i]]
  prefs.value.groups = groups
}
function createFromDirectory() {
  const mode = groupWindow.value?.mode
  const target = groupWindow.value?.target
  editGroup(undefined, target, mode)
}
function editGroup(id?: string, target?: string, returnTo?: 'manage' | 'move') {
  groupEditor.value = { id, target, returnTo }
  groupName.value = id ? (prefs.value.groups.find((g) => g.id === id)?.label ?? '') : ''
  groupError.value = ''
  rowMenu.value = null
  closeGroupWindow(false)
  void nextTick(() => document.querySelector<HTMLInputElement>('#group-name')?.focus())
}
function finishGroupEditor(saved = false) {
  const editor = groupEditor.value
  groupEditor.value = null
  if (editor?.returnTo === 'manage') groupWindow.value = { mode: 'manage' }
  else if (
    editor?.returnTo === 'move' &&
    !saved &&
    editor.target &&
    allThreads.value.some((t) => t.id === editor.target)
  )
    groupWindow.value = { mode: 'move', target: editor.target }
  else restoreGroupFocus(editor?.target)
}
function saveGroup() {
  const name = groupName.value.trim()
  const edit = groupEditor.value
  if (!edit || !name || name.length > 32) {
    groupError.value = '请输入 1–32 个字符的分组名'
    return
  }
  if (name === '未分组' || prefs.value.groups.some((g) => g.label === name && g.id !== edit.id)) {
    groupError.value = '分组名已存在'
    return
  }
  if (edit.target && !allThreads.value.some((t) => t.id === edit.target)) {
    groupError.value = '目标会话已不可用，请重新选择。'
    return
  }
  if (
    edit.target &&
    !prefs.value.assignments[edit.target] &&
    Object.keys(prefs.value.assignments).length >= 2000
  ) {
    groupError.value = '会话分组已达容量上限。'
    return
  }
  let id = edit.id
  if (id) {
    const g = prefs.value.groups.find((g) => g.id === id)
    if (!g) {
      groupError.value = '该分组已发生变化，请重新打开。'
      return
    }
    g.label = name
  } else {
    if (prefs.value.groups.length >= 50) {
      groupError.value = '最多支持 50 个自定义分组。'
      return
    }
    id = opaqueId()
    prefs.value.groups.push({ id, label: name })
  }
  if (edit.target) setGroup(edit.target, id)
  prefs.value.collapsed = prefs.value.collapsed.filter((x) => x !== id)
  finishGroupEditor(true)
  showToast(edit.id ? '分组已更新' : edit.target ? '分组已创建并移动会话' : '分组已创建')
}
function deleteGroup() {
  const id = groupEditor.value?.id
  if (!id) return
  if (!window.confirm('删除此分组？其中会话将移至未分组，不会关闭 Codex。')) return
  prefs.value.groups = prefs.value.groups.filter((g) => g.id !== id)
  for (const [thread, group] of Object.entries(prefs.value.assignments))
    if (group === id) delete prefs.value.assignments[thread]
  prefs.value.collapsed = prefs.value.collapsed.filter((x) => x !== id)
  finishGroupEditor(true)
  showToast('已移除分组，会话保留')
}

async function api<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  onOperationId?: (id: string) => void,
): Promise<T> {
  const started = authEpoch
  try {
    return await request<T>(path, body, undefined, signal, onOperationId)
  } catch (e) {
    if (
      started === authEpoch &&
      e instanceof ApiError &&
      e.status === 401 &&
      !['/api/login', '/api/v1/auth/pair'].includes(path)
    )
      setLoggedOut()
    throw e
  }
}
async function loadIdentity() {
  const identity = await api<{ authenticated: boolean; permissions?: string[]; deviceId?: string }>(
    '/api/session',
  )
  authenticated.value = identity.authenticated
  permissions.value = identity.permissions ?? []
  setOperationScope(identity.deviceId)
}
function setLoggedOut() {
  resetQuota()
  notificationTarget = null
  authEpoch++
  preferenceSync.reset()
  clearOperations()
  permissions.value = []
  showDevices.value = false
  showQueue.value = false
  showOperations.value = false
  showLibrary.value = false
  groupWindow.value = null
  groupEditor.value = null
  groupFocus = null
  showNotifications.value = false
  showWorkspace.value = false
  lifecycleDialog.value = null
  authenticated.value = false
  syncError.value = ''
  showAppearance.value = false
  mobileRailOpen.value = false
  state.value = { connected: false, revision: 0, restricted: false, threads: [] }
  detail.value = null
  selected.value = null
  draftGeneration++
  outgoing.value = {}
  fallbackClaims.clear()
  sendingThreads.value.clear()
  drafts.value = {}
  templates.value = []
  readingOverrides.value = {}
  imageDrafts.value = {}
  resetTranscript()
  scrollGeneration++
  followingLatest.value = true
  loadedOnce = false
  filter.value = 'all'
  groupFilter.value = ''
  sessionDrag.value = null
  catalog.reset()
  catalogLiveKey = ''
  savedEpoch++
  savedThreads.value = []
  savedCursor.value = null
  savedLoading.value = false
  savedError.value = ''
  resumeBusy.value = null
  scanNotice.value = ''
  closeQuick()
  rowMenu.value = null
  socket?.close()
  socket = undefined
  wsOnline.value = false
}
async function login() {
  loginBusy.value = true
  error.value = ''
  try {
    await api(
      pairingLogin.value ? '/api/v1/auth/pair' : '/api/login',
      pairingLogin.value
        ? { code: password.value, remember: rememberLogin.value }
        : { password: password.value, remember: rememberLogin.value },
    )
    password.value = ''
    await loadIdentity()
    connect()
    await refresh()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loginBusy.value = false
  }
}
async function logout() {
  try {
    await api('/api/logout', {})
  } finally {
    setLoggedOut()
  }
}
function connect() {
  if (
    !authenticated.value ||
    destroyed ||
    socket?.readyState === WebSocket.OPEN ||
    socket?.readyState === WebSocket.CONNECTING
  )
    return
  const s = new WebSocket(`wss://${location.host}/api/v1/events`)
  socket = s
  s.onopen = () => {
    wsOnline.value = true
    scheduleRefresh()
  }
  s.onmessage = (event) => {
    if (socket !== s || !authenticated.value) return
    try {
      const msg = JSON.parse(event.data)
      if (msg.schemaVersion === 1) applyStream(msg)
      else scheduleRefresh()
    } catch {
      scheduleRefresh()
    }
  }
  s.onclose = () => {
    if (socket === s) {
      socket = undefined
      wsOnline.value = false
      if (authenticated.value && !destroyed) retry = window.setTimeout(connect, 2000)
    }
  }
  s.onerror = () => s.close()
}
let refreshNeedsState = false
function scheduleRefresh(skipState = false) {
  if (!skipState) refreshNeedsState = true
  if (refreshTimer !== undefined) return
  refreshTimer = window.setTimeout(() => {
    refreshTimer = undefined
    const skip = !refreshNeedsState
    refreshNeedsState = false
    void refresh(skip)
  }, 140)
}
function applyStream(msg: {
  schemaVersion: number
  type: string
  epoch: string
  revision: number
  baseRevision?: number
  data: any
}) {
  if (msg.type === 'state.snapshot' && msg.data?.threads && Array.isArray(msg.data.threads)) {
    // A different generation is reconciled through the HTTP snapshot to clear all dependent caches.
    if (state.value.epoch && state.value.epoch !== msg.epoch) {
      scheduleRefresh()
      return
    }
    if (state.value.epoch === msg.epoch && msg.revision < state.value.revision) return
    state.value = normalizeState(msg.data as WireState)
    scheduleRefresh(true)
    return
  }
  if (
    msg.type !== 'state.delta' ||
    msg.epoch !== state.value.epoch ||
    msg.baseRevision !== state.value.revision ||
    !Array.isArray(msg.data?.threads) ||
    !Array.isArray(msg.data?.removed)
  ) {
    scheduleRefresh()
    return
  }
  const map = new Map(state.value.threads.map((t) => [t.id, t]))
  for (const id of msg.data.removed) map.delete(id)
  for (const t of msg.data.threads) map.set(t.id, normalizeThread(t))
  const order = Array.isArray(msg.data.order) ? msg.data.order : Array.from(map.keys())
  state.value = {
    ...state.value,
    revision: msg.revision,
    connected: msg.data.connected,
    restricted: msg.data.restricted,
    usageRevision: msg.data.usageRevision,
    preferencesRevision: msg.data.preferencesRevision,
    threads: order
      .map((id: string) => map.get(id))
      .filter((t: ThreadSummary | undefined): t is ThreadSummary => !!t),
  }
  scheduleRefresh(true)
}
function seedUnread(threads: ThreadSummary[]) {
  if (!threads.length) return
  for (const t of threads)
    if (!Object.prototype.hasOwnProperty.call(prefs.value.seen, t.id))
      prefs.value.seen[t.id] = loadedOnce ? null : (t.lastAgentVersion ?? null)
  loadedOnce = true
}
function markSeen() {
  const t = current.value
  const el = scroll.value
  if (
    t?.lastAgentVersion &&
    chatVisible.value &&
    document.visibilityState === 'visible' &&
    el?.clientHeight &&
    followingLatest.value &&
    !historyGap.value &&
    el.scrollHeight - el.scrollTop - el.clientHeight <= 140
  )
    prefs.value.seen[t.id] = t.lastAgentVersion
}
function onScroll() {
  const el = scroll.value
  if (!el || !chatVisible.value || !el.clientHeight) return
  const movedUp = el.scrollTop < previousScrollTop - 1
  previousScrollTop = el.scrollTop
  const near = el.scrollHeight - el.scrollTop - el.clientHeight <= 140
  const layoutChanged =
    lastScrollGeometry?.el !== el ||
    lastScrollGeometry.height !== el.scrollHeight ||
    lastScrollGeometry.viewport !== el.clientHeight
  // A content or viewport resize is not an intention to read history. In particular,
  // a streamed response can grow after Vue's render, and the browser may emit a scroll
  // event before ResizeObserver runs. Keep following until the reader actually scrolls away.
  if (followingLatest.value && !near && layoutChanged) {
    scheduleBottom()
    return
  }
  followingLatest.value = near && !messageSearchOpen.value
  lastScrollGeometry = { el, height: el.scrollHeight, viewport: el.clientHeight }
  markSeen()
  if (
    !messageSearchOpen.value &&
    movedUp &&
    !layoutChanged &&
    !near &&
    el.scrollTop <= 64 &&
    !adjustingHistory &&
    !historyError.value &&
    hasOlder.value
  )
    void loadOlder()
}
function pinBottom() {
  const el = scroll.value
  if (!el || !chatVisible.value || !el.clientHeight || !followingLatest.value) return
  el.scrollTop = el.scrollHeight
  previousScrollTop = el.scrollTop
  lastScrollGeometry = { el, height: el.scrollHeight, viewport: el.clientHeight }
  markSeen()
}
function scheduleBottom() {
  if (!followingLatest.value || bottomFrame !== undefined) return
  bottomFrame = window.requestAnimationFrame(() => {
    bottomFrame = undefined
    pinBottom()
  })
}
function goBottom() {
  if (messageSearchOpen.value) closeMessageSearch(false)
  if (historyGap.value && selected.value) {
    void selectThread(selected.value)
    return
  }
  scrollGeneration++
  followingLatest.value = true
  pinBottom()
  scheduleBottom()
}
// The first detail fetch may finish before the login screen is removed; watch the
// mounted elements, not just the network response. Observe real content and viewport
// dimensions so late layout, streaming and mobile viewport changes remain pinned.
watch(
  [scroll, transcriptContent, chatVisible],
  ([el, content, visible]) => {
    transcriptObserver?.disconnect()
    lastScrollGeometry = undefined
    previousScrollTop = el?.scrollTop ?? 0
    if (!el || !content || !visible) return
    transcriptObserver = new ResizeObserver(scheduleBottom)
    transcriptObserver.observe(el)
    transcriptObserver.observe(content)
    pinBottom()
    scheduleBottom()
  },
  { flush: 'post' },
)
function scrollWheel(event: WheelEvent) {
  if (
    !messageSearchOpen.value &&
    event.deltaY < 0 &&
    (scroll.value?.scrollTop ?? Infinity) <= 32 &&
    !historyError.value &&
    hasOlder.value
  )
    void loadOlder()
}
function scrollTouchStart(event: TouchEvent) {
  touchStartY = event.touches[0]?.clientY ?? null
}
function scrollTouchEnd(event: TouchEvent) {
  if (
    !messageSearchOpen.value &&
    touchStartY !== null &&
    (event.changedTouches[0]?.clientY ?? touchStartY) - touchStartY > 48 &&
    (scroll.value?.scrollTop ?? Infinity) <= 64 &&
    !historyError.value &&
    hasOlder.value
  )
    void loadOlder()
  touchStartY = null
}
function transcriptPath(id: string, cursor?: string, limit = TRANSCRIPT_PAGE_SIZE) {
  const params = new URLSearchParams({ limit: String(limit), view: 'messages' })
  if (cursor) params.set('cursor', cursor)
  return `/api/v1/threads/${encodeURIComponent(id)}/transcript?${params}`
}
function sameTranscript(id: string, generation: number) {
  return authenticated.value && selected.value === id && transcriptGeneration === generation
}
async function loadRecentTranscript(data: ThreadDetail, generation: number) {
  if (historyLoading.value || !sameTranscript(data.id, generation)) return
  historyLoading.value = true
  historyError.value = ''
  try {
    const page = await api<HistoryPage>(transcriptPath(data.id), undefined, transcriptAbort.signal)
    if (!sameTranscript(data.id, generation)) return
    const merged = mergeLive(page.turns, current.value?.turns ?? data.turns)
    // A live item can appear after the native page was captured. Preserve its
    // predecessor for the first older page, but keep the opening view at one page.
    const { older, latest } = splitLatest(merged ?? page.turns, TRANSCRIPT_PAGE_SIZE)
    historyPrefix.value = older
    visibleTurns.value = latest
    historyGap.value = merged === null
    historyCursor.value = page.nextCursor
    historyReady.value = true
    await nextTick()
    if (sameTranscript(data.id, generation)) {
      pinBottom()
      scheduleBottom()
    }
  } catch (e) {
    if (sameTranscript(data.id, generation)) {
      historyError.value = (e as Error).message
      historyReadInterrupted = isTransportReadError(e)
    }
  } finally {
    if (sameTranscript(data.id, generation)) historyLoading.value = false
  }
}
async function refresh(skipState = false) {
  if (!authenticated.value || destroyed) return
  if (refreshing) {
    rerun = true
    return
  }
  refreshing = true
  const epoch = authEpoch
  let stateConfirmed = false
  try {
    let next = skipState ? state.value : normalizeState(await api<WireState>('/api/v1/state'))
    if (next.epoch === state.value.epoch && next.revision < state.value.revision) next = state.value
    if (!authenticated.value || authEpoch !== epoch) return
    if (state.value.epoch && next.epoch && state.value.epoch !== next.epoch) {
      resetQuota()
      resetTranscript()
      showLibrary.value = false
      groupWindow.value = null
      groupEditor.value = null
      groupFocus = null
      groupFilter.value = ''
      sessionDrag.value = null
      detail.value = null
      preferenceSync.reset()
      catalog.reset()
      catalogLiveKey = ''
      resumeBusy.value = null
      selected.value = null
      savedEpoch++
      savedThreads.value = []
      savedCursor.value = null
      draftGeneration++
      outgoing.value = {}
      fallbackClaims.clear()
      sendingThreads.value.clear()
      drafts.value = {}
      templates.value = []
      readingOverrides.value = {}
      imageDrafts.value = {}
      if (isSavedFilter.value) void loadSaved(true)
    }
    if (next.connected) await preferenceSync.pull(next.preferencesRevision ?? 0)
    if (authEpoch !== epoch) return
    if (next.epoch === state.value.epoch && next.revision < state.value.revision) next = state.value
    seedUnread(next.threads)
    const recovered = next.connected && (!state.value.connected || !!syncError.value)
    state.value = next
    stateConfirmed = true
    if (next.connected) {
      syncError.value = ''
      if (historyReadInterrupted) {
        historyError.value = ''
        historyReadInterrupted = false
      }
      if (recovered && catalogSearchError.value && search.value.trim() && !isSavedFilter.value)
        void catalog.search(search.value)
      const key = JSON.stringify([...liveIds.value].sort())
      if (recovered || key !== catalogLiveKey) {
        catalogLiveKey = key
        void catalog.reload()
      } else catalog.ensure()
    }
    const knownIds = new Set(allThreads.value.map((t) => t.id))
    if (
      selected.value &&
      !knownIds.has(selected.value) &&
      resumeBusy.value !== selected.value &&
      !catalogLoading.value &&
      !(catalogMore.value && current.value?.id === selected.value)
    ) {
      selected.value = null
      detail.value = null
      resetTranscript()
    }
    if (notificationTarget && liveIds.value.has(notificationTarget)) {
      resetTranscript()
      selected.value = notificationTarget
      detail.value = null
      mobileChat.value = true
      goBottom()
      notificationTarget = null
      selectFilter('all', true)
    }
    const initialLive = filtered.value.find((thread) => liveIds.value.has(thread.id))
    if (!selected.value && !isMobile.value && initialLive) {
      resetTranscript()
      selected.value = initialLive.id
      goBottom()
    }
    if (quickThread.value) void refreshQuick()
    const id = selected.value
    if (id && chatVisible.value) {
      const cold = !liveIds.value.has(id)
      if (cold && current.value?.status === 'notLoaded' && historyReady.value) return
      const generation = transcriptGeneration
      const data = normalizeDetail(
        await api<WireDetail>(
          `/api/v1/threads/${encodeURIComponent(id)}?itemLimit=${TRANSCRIPT_PAGE_SIZE}&view=messages`,
          undefined,
          transcriptAbort.signal,
        ),
      )
      if (sameTranscript(id, generation) && authEpoch === epoch && state.value.epoch === next.epoch) {
        if (cold) {
          data.canSend = false
          data.activeTurnId = null
          data.needsAttention = false
          data.pendingCount = 0
          data.pending = []
          data.status = 'notLoaded'
        }
        detail.value = data
        if (!historyReady.value) {
          visibleTurns.value = mergeLive(visibleTurns.value, data.turns) ?? data.turns
          if (next.connected && !historyError.value) await loadRecentTranscript(data, generation)
        } else if (!historyGap.value) {
          const merged = mergeLive(visibleTurns.value, data.turns)
          if (merged) visibleTurns.value = merged
          else if (followingLatest.value && !historyLoading.value) {
            // A burst exceeded the live window. Rebase at the newest page rather
            // than silently concatenating disjoint histories.
            resetTranscript()
            visibleTurns.value = data.turns
            if (next.connected) await loadRecentTranscript(data, transcriptGeneration)
          } else historyGap.value = true
        }
        await nextTick()
        if (selected.value === id) {
          pinBottom()
          scheduleBottom()
        }
      }
    }
  } catch (e) {
    if (authenticated.value && authEpoch === epoch && (e as Error).name !== 'AbortError') {
      syncError.value = (e as Error).message
      if (!stateConfirmed || isTransportReadError(e)) state.value = { ...state.value, connected: false }
    }
  } finally {
    refreshing = false
    if (rerun) {
      rerun = false
      scheduleRefresh()
    }
  }
}
async function scan() {
  if (isSavedFilter.value) {
    await loadSaved(true)
    return
  }
  if (scanBusy.value || !state.value.connected) return
  scanBusy.value = true
  scanFailed.value = false
  scanNotice.value = '正在扫描活动与已保存会话…'
  try {
    const result = await api<{ total: number; added: number; removed: number; unreadable: number }>(
      '/api/scan',
      {},
    )
    await refresh()
    await catalog.reload()
    if (catalogError.value) throw new Error('活动会话已扫描，历史目录读取失败：' + catalogError.value)
    scanNotice.value = `扫描完成：${allThreads.value.length} 个已显示会话，${result.total} 个后台已加载${catalogMore.value ? '（还有更多历史）' : ''}${result.unreadable ? `，${result.unreadable} 个暂不可读` : ''}`
  } catch (e) {
    scanFailed.value = true
    scanNotice.value = (e as Error).message
  } finally {
    scanBusy.value = false
  }
}
async function loadSaved(reset: boolean) {
  if (!authenticated.value || (!reset && (savedLoading.value || !savedCursor.value))) return
  const epoch = ++savedEpoch
  if (reset) {
    savedThreads.value = []
    savedCursor.value = null
  }
  savedLoading.value = true
  savedError.value = ''
  try {
    const params = new URLSearchParams()
    if (search.value.trim()) params.set('search', search.value.trim())
    if (!reset && savedCursor.value) params.set('cursor', savedCursor.value)
    const page = await api<{ threads: ThreadSummary[]; nextCursor: string | null }>(
      `/api/v1/threads?kind=archived&${params.toString()}`,
    )
    if (savedEpoch !== epoch || !isSavedFilter.value) return
    const rows = new Map(savedThreads.value.map((t) => [t.id, t]))
    for (const thread of page.threads) rows.set(thread.id, thread)
    savedThreads.value = [...rows.values()]
    savedCursor.value = page.nextCursor
  } catch (e) {
    if (savedEpoch === epoch) savedError.value = (e as Error).message
  } finally {
    if (savedEpoch === epoch) savedLoading.value = false
  }
}
async function resumeSaved(id: string) {
  if (resumeBusy.value || !state.value.connected || !permitted('manage')) return
  const epoch = authEpoch
  const generation = draftGeneration
  const selection = selected.value
  resumeBusy.value = id
  error.value = ''
  try {
    const result = await api<{ thread: ThreadSummary }>(
      `/api/saved-threads/${encodeURIComponent(id)}/resume`,
      {},
    )
    if (epoch !== authEpoch || generation !== draftGeneration) return
    if (result.thread.id !== id) throw new Error('恢复后的会话 ID 不匹配，请重新扫描')
    if (!state.value.threads.some((t) => t.id === id)) state.value.threads.push(result.thread)
    savedThreads.value = savedThreads.value.filter((t) => t.id !== id)
    prefs.value.hidden = prefs.value.hidden.filter((x) => x !== id)
    prefs.value.collapsed = prefs.value.collapsed.filter((x) => x !== groupOf(id))
    if (selected.value === selection) {
      selectFilter('all', true)
      await selectThread(id)
    }
    await refresh()
    showToast('会话已在后台恢复')
  } catch (e) {
    if (epoch === authEpoch && generation === draftGeneration) error.value = (e as Error).message
  } finally {
    if (epoch === authEpoch && generation === draftGeneration) resumeBusy.value = null
  }
}
async function selectThread(id: string) {
  followingLatest.value = true
  const generation = ++scrollGeneration
  resetTranscript()
  selected.value = id
  detail.value = null
  mobileChat.value = true
  error.value = ''
  rowMenu.value = null
  showInfo.value = false
  await nextTick()
  if (selected.value === id && scrollGeneration === generation) {
    pinBottom()
    scheduleBottom()
  }
  scheduleRefresh()
}
function backToList() {
  mobileRailOpen.value = false
  showShortcuts.value = false
  closeMessageSearch(false)
  scrollGeneration++
  mobileChat.value = false
  showInfo.value = false
  rowMenu.value = null
}
async function loadOlder() {
  const t = current.value
  if (!t || historyLoading.value || !state.value.connected) return
  const id = t.id,
    generation = transcriptGeneration,
    view = scrollGeneration
  if (!historyReady.value) {
    await loadRecentTranscript(t, generation)
    return
  }
  const cursor = historyCursor.value
  const prefix = historyPrefix.value
  if (!cursor && !prefix.length) return
  historyLoading.value = true
  historyError.value = ''
  followingLatest.value = false
  let anchor: HTMLElement | null = null
  let previousAnchor = ''
  try {
    const remaining = TRANSCRIPT_PAGE_SIZE - recordCount(prefix)
    const page =
      cursor && remaining > 0
        ? await api<HistoryPage>(transcriptPath(id, cursor, remaining), undefined, transcriptAbort.signal)
        : { turns: [], nextCursor: cursor }
    if (!sameTranscript(id, generation)) return
    if (cursor && remaining > 0 && page.nextCursor === cursor)
      throw new Error('历史分页游标未推进，请重新打开会话。')
    const el = scroll.value,
      height = el?.scrollHeight ?? 0,
      top = el?.scrollTop ?? 0
    if (el) {
      // Disable native anchoring while applying our own height compensation.
      anchor = el
      previousAnchor = el.style.overflowAnchor
      el.style.overflowAnchor = 'none'
    }
    adjustingHistory = true
    visibleTurns.value = mergePages(mergePages(page.turns, prefix), visibleTurns.value)
    historyPrefix.value = []
    historyCursor.value = page.nextCursor
    await nextTick()
    if (sameTranscript(id, generation) && scroll.value === el && el && chatVisible.value) {
      if (scrollGeneration === view && !followingLatest.value) {
        el.scrollTop = top + el.scrollHeight - height
        previousScrollTop = el.scrollTop
        onScroll()
      } else pinBottom()
    }
  } catch (e) {
    if (sameTranscript(id, generation)) {
      historyError.value = (e as Error).message
      historyReadInterrupted = isTransportReadError(e)
    }
  } finally {
    if (anchor) anchor.style.overflowAnchor = previousAnchor
    if (sameTranscript(id, generation)) {
      adjustingHistory = false
      historyLoading.value = false
    }
  }
}
async function addImages(event: Event) {
  const input = event.target as HTMLInputElement,
    id = selected.value
  if (!id) return
  const epoch = draftGeneration
  const existing = imageDrafts.value[id] ?? []
  const replace = replaceImageIndex.value
  replaceImageIndex.value = null
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (replace === null && files.length + existing.length > 2) error.value = '每条提示词最多附带两张图片。'
  for (const file of files.slice(0, replace === null ? Math.max(0, 2 - existing.length) : 1)) {
    if (file.size > 1000000 || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      error.value = '仅支持不超过 1 MB 的 PNG/JPEG/WebP 图片。'
      continue
    }
    const data = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = reject
      reader.readAsDataURL(file)
    }).catch(() => null)
    if (data && authenticated.value && epoch === draftGeneration && permitted('message')) {
      const list = imageDrafts.value[id] ?? []
      if (replace !== null) {
        if (list[replace] === existing[replace])
          imageDrafts.value[id] = list.map((img, i) => (i === replace ? data : img))
        else error.value = '附件已变化，请重新选择。'
      } else if (list.length < 2) imageDrafts.value[id] = [...list, data]
    } else if (!data && epoch === draftGeneration) error.value = '图片读取失败，请重新选择。'
  }
}
function chooseImage(index: number | null = null) {
  replaceImageIndex.value = index
  filePicker.value?.click()
}
function removeImage(index: number) {
  if (selected.value)
    imageDrafts.value[selected.value] = (imageDrafts.value[selected.value] ?? []).filter(
      (_, i) => i !== index,
    )
}
async function createdThread(id: string | null) {
  showWorkspace.value = false
  selectFilter('all', true)
  // A concurrent stream refresh may still be processing the creation event.
  // Retain the intended selection until the confirmed thread appears in the snapshot.
  notificationTarget = id
  await refresh()
  if (id && state.value.threads.some((t) => t.id === id)) await selectThread(id)
  showToast('会话已创建，请输入消息')
}
function autoGroup() {
  let moved = 0
  for (const t of allThreads.value) {
    if (groupOf(t.id) !== UNGROUPED || !t.cwd) continue
    if (Object.keys(prefs.value.assignments).length >= 2000) break
    const label = projectLabel(t.cwd).slice(0, 32)
    let g = prefs.value.groups.find((x) => x.label === label)
    if (!g && prefs.value.groups.length < 50) {
      g = { id: opaqueId(), label }
      prefs.value.groups.push(g)
    }
    if (g) {
      prefs.value.assignments[t.id] = g.id
      moved++
    }
  }
  showToast(moved ? '已按项目整理 ' + moved + ' 个会话' : '没有可整理的未分组会话，或已达分组容量')
}
function exportVisible() {
  if (
    !current.value ||
    !window.confirm('导出当前已加载的会话内容？文件可能含敏感信息，将仅保存在此浏览器的下载目录。')
  )
    return
  const payload = {
    threadId: current.value.id,
    title: current.value.title,
    scope: 'loaded-view',
    turns: visibleTurns.value,
  }
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'codex-rc-' + current.value.id + '.json'
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
async function send() {
  const t = current.value,
    text = draft.value.trim()
  const priorDraft = draft.value,
    images = draftImages.value,
    epoch = draftGeneration
  if (!t || !canSend.value || !text || sending.value) return
  if (Object.values(outgoing.value).reduce((count, items) => count + items.length, 0) >= 100) {
    error.value = '待同步消息过多，请刷新核对。'
    return
  }
  const id = t.id
  const path = `/api/threads/${encodeURIComponent(id)}/message`
  const localId = opaqueId()
  const row: OutgoingMessage = {
    id: localId,
    text: text + '\n[image]'.repeat(images.length),
    plainText: text,
    expectedTurnId: t.activeTurnId,
    baseline: [
      ...new Set(
        [...t.turns, ...visibleTurns.value].flatMap((turn) =>
          turn.items.map((item) => messageKey(turn.id, item.id)),
        ),
      ),
    ].slice(-1000),
    startedAtMs: Date.now(),
  }
  const updateRow = (change: Partial<OutgoingMessage>) => {
    outgoing.value[id] = (outgoing.value[id] ?? []).map((item) =>
      item.id === localId ? { ...item, ...change } : item,
    )
  }
  outgoing.value[id] = [...(outgoing.value[id] ?? []), row]
  sendingThreads.value.add(id)
  drafts.value[id] = ''
  delete imageDrafts.value[id]
  error.value = ''
  goBottom()
  try {
    await api(
      path,
      {
        text,
        expectedTurnId: t.activeTurnId,
        ...(images.length ? { images } : {}),
      },
      undefined,
      (operationId) => {
        // The idempotency layer may reuse an unresolved operation ID.
        outgoing.value[id] = (outgoing.value[id] ?? []).filter(
          (item) => item.id === localId || item.clientId !== operationId,
        )
        updateRow({ clientId: operationId })
      },
    )
    if (epoch === draftGeneration) {
      updateRow({ acceptedAt: Date.now() })
      if (current.value?.id === id) reconcileOutgoing(current.value, visibleTurns.value)
      scheduleRefresh()
    }
  } catch (e) {
    if (epoch !== draftGeneration || !outgoing.value[id]?.some((item) => item.id === localId)) return
    const message = (e as Error).message
    const uncertain =
      outgoing.value[id].some((item) => item.id === localId && item.clientId) &&
      outstandingOperations().some((item) => item.path === path)
    // Restore only into an untouched composer; never overwrite a new draft.
    const canRestore = !drafts.value[id] && !imageDrafts.value[id]?.length
    if (canRestore) {
      drafts.value[id] = priorDraft
      if (images.length) imageDrafts.value[id] = images
    }
    if (!uncertain && canRestore) {
      outgoing.value[id] = outgoing.value[id].filter((item) => item.id !== localId)
      if (selected.value === id) error.value = message
      else showToast('会话消息未发送，请返回该会话检查草稿。')
    } else
      updateRow({
        error: message,
        ...(!canRestore ? { recovery: { text: priorDraft, images, uncertain } } : {}),
      })
    scheduleRefresh()
  } finally {
    if (epoch === draftGeneration) sendingThreads.value.delete(id)
  }
}
function restoreOutgoing(item: OutgoingMessage) {
  const id = selected.value
  if (!id || !item.recovery || draft.value || draftImages.value.length) return
  drafts.value[id] = item.recovery.text
  if (item.recovery.images.length) imageDrafts.value[id] = item.recovery.images
  if (item.recovery.uncertain) {
    delete item.recovery
  } else outgoing.value[id] = (outgoing.value[id] ?? []).filter((row) => row.id !== item.id)
}
async function answerFor(id: string, key: string, response: Answer) {
  if (answering.value || !permitted('approve') || !state.value.connected) return
  answering.value = true
  error.value = ''
  quickError.value = ''
  try {
    await api(`/api/threads/${encodeURIComponent(id)}/requests/${encodeURIComponent(key)}/answer`, response)
    scheduleRefresh()
    if (quickThread.value === id) await refreshQuick()
  } catch (e) {
    if (quickThread.value === id) quickError.value = (e as Error).message
    else error.value = (e as Error).message
  } finally {
    answering.value = false
  }
}
async function interrupt() {
  const t = current.value
  if (!permitted('message') || !t?.activeTurnId || !window.confirm('确认中断当前正在执行的任务？')) return
  error.value = ''
  try {
    await api(`/api/threads/${encodeURIComponent(t.id)}/interrupt`, { expectedTurnId: t.activeTurnId })
    scheduleRefresh()
  } catch (e) {
    error.value = (e as Error).message
  }
}
function composerKey(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && canSend.value) {
    e.preventDefault()
    void send()
  }
}
async function copyThreadId(id: string) {
  const copied = await copyText(id)
  closeMenu()
  if (copied) showToast('已复制会话 ID')
  else window.prompt('浏览器限制剪贴板，请手动复制会话 ID：', id)
}
async function copyId() {
  if (current.value) await copyThreadId(current.value.id)
}
async function openQuick(id: string, event: MouseEvent) {
  quickFocus = event.currentTarget as HTMLElement
  rowMenu.value = null
  quickThread.value = id
  quickPending.value = []
  quickNeedsAttention.value = true
  quickError.value = ''
  quickLoading.value = true
  await refreshQuick()
  if (quickThread.value !== id) return
  quickLoading.value = false
  await nextTick()
  const target = document.querySelector<HTMLElement>(
    '.quick-dialog .option-list,.quick-dialog .question,.quick-dialog .dialog-close',
  )
  target?.focus({ preventScroll: true })
}
let quickReadSeq = 0
async function refreshQuick() {
  const seq = ++quickReadSeq
  const id = quickThread.value
  if (!id) return
  try {
    const result = await api<{ pending: Pending[]; needsAttention: boolean }>(
      `/api/threads/${encodeURIComponent(id)}/requests`,
    )
    if (quickThread.value !== id || seq !== quickReadSeq) return
    quickPending.value = result.pending
    quickNeedsAttention.value = result.needsAttention
    quickError.value = ''
    if (state.value.connected && !result.needsAttention && !result.pending.length) {
      closeQuick()
      showToast('交互已处理')
    }
  } catch (e) {
    if (quickThread.value === id && seq === quickReadSeq) quickError.value = (e as Error).message
  }
}
function closeQuick() {
  quickReadSeq++
  const target = quickFocus
  quickThread.value = null
  quickPending.value = []
  quickError.value = ''
  quickLoading.value = false
  quickFocus = null
  void nextTick(() => {
    if (target?.isConnected) target.focus({ preventScroll: true })
  })
}
function closeMenu() {
  if (!rowMenu.value) return
  const target = menuFocus
  rowMenu.value = null
  menuFocus = null
  void nextTick(() => {
    if (target?.isConnected) target.focus({ preventScroll: true })
  })
}
function openLifecycle(
  thread: ThreadSummary,
  action: 'rename' | 'archive' | 'unarchive' | 'delete',
  archived = false,
) {
  closeMenu()
  lifecycleDialog.value = { thread, action, archived }
}
async function lifecycleDone() {
  const operation = lifecycleDialog.value
  lifecycleDialog.value = null
  if (operation && ['archive', 'delete'].includes(operation.action)) {
    catalog.remove(operation.thread.id)
    if (selected.value === operation.thread.id) {
      selected.value = null
      detail.value = null
      resetTranscript()
    }
  }
  if (operation?.action === 'delete') {
    const id = operation.thread.id
    delete prefs.value.assignments[id]
    delete prefs.value.seen[id]
    prefs.value.pins = prefs.value.pins.filter((x) => x !== id)
    prefs.value.manualOrder = prefs.value.manualOrder.filter((x) => x !== id)
    prefs.value.hidden = prefs.value.hidden.filter((x) => x !== id)
    delete drafts.value[id]
    if (selected.value === id) resetTranscript()
  }
  showToast('操作已由后台确认')
  await refresh()
  if (isSavedFilter.value) await loadSaved(true)
  await catalog.reload()
}
async function copyResume(id: string) {
  const ok = await copyText(`codex resume --remote unix:// ${id}`)
  closeMenu()
  showToast(ok ? '已复制恢复命令' : '复制失败')
}
function openRowMenu(id: string, event: MouseEvent) {
  if (rowMenu.value === id) {
    closeMenu()
    return
  }
  menuFocus = event.currentTarget as HTMLElement
  rowMenu.value = id
  void nextTick(() =>
    document.querySelector<HTMLElement>('.session-menu-dialog .menu-action')?.focus({ preventScroll: true }),
  )
}
function showMenuDetails() {
  const id = rowMenu.value
  if (!id) return
  if (current.value?.id === id) {
    showInfo.value = true
    closeMenu()
  } else {
    closeMenu()
    void selectThread(id).then(() => {
      showInfo.value = true
    })
  }
}

function escapeKey(event: KeyboardEvent) {
  if (event.key === 'Tab') {
    const dialogs = Array.from(
      document.querySelectorAll<HTMLElement>(
        '.rail-drawer[role="dialog"], .modal-scrim .dialog[role="dialog"]',
      ),
    ).filter((el) => el.getClientRects().length)
    const dialog = dialogs.at(-1)
    const nodes = Array.from(
      dialog?.querySelectorAll<HTMLElement>(
        'button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href],[tabindex="0"]',
      ) ?? [],
    ).filter((el) => el.getClientRects().length)
    if (nodes.length) {
      const first = nodes[0],
        last = nodes[nodes.length - 1]
      if (event.shiftKey && (document.activeElement === first || !dialog?.contains(document.activeElement))) {
        event.preventDefault()
        last.focus()
      } else if (
        !event.shiftKey &&
        (document.activeElement === last || !dialog?.contains(document.activeElement))
      ) {
        event.preventDefault()
        first.focus()
      }
    }
    return
  }
  if (event.key !== 'Escape') return
  if (mobileRailOpen.value) {
    closeMobileRail()
    event.preventDefault()
  } else if (showShortcuts.value) {
    showShortcuts.value = false
    event.preventDefault()
  } else if (showHistorySearch.value) {
    showHistorySearch.value = false
    event.preventDefault()
  } else if (showLibrary.value) {
    showLibrary.value = false
    event.preventDefault()
  } else if (showOperations.value) {
    showOperations.value = false
    event.preventDefault()
  } else if (showWorkspace.value) {
    showWorkspace.value = false
    event.preventDefault()
  } else if (showNotifications.value) {
    showNotifications.value = false
    event.preventDefault()
  } else if (showQueue.value) {
    showQueue.value = false
    event.preventDefault()
  } else if (showAppearance.value) {
    showAppearance.value = false
    event.preventDefault()
  } else if (showDevices.value) {
    showDevices.value = false
    event.preventDefault()
  } else if (groupEditor.value) {
    finishGroupEditor()
    event.preventDefault()
  } else if (groupWindow.value) {
    closeGroupWindow()
    event.preventDefault()
  } else if (quickThread.value) {
    closeQuick()
    event.preventDefault()
  } else if (rowMenu.value) {
    closeMenu()
    event.preventDefault()
  }
}
function updateViewport() {
  const viewport = window.visualViewport
  if (isMobile.value && viewport && Math.abs(viewport.scale - 1) < 0.01 && viewport.height > 0)
    document.documentElement.style.setProperty('--app-height', `${Math.round(viewport.height)}px`)
  else document.documentElement.style.removeProperty('--app-height')
}
function resize() {
  isMobile.value = window.innerWidth <= 760
  if (!isMobile.value) mobileRailOpen.value = false
  updateViewport()
  if (!isMobile.value) scheduleRefresh()
}
function visibility() {
  if (document.visibilityState === 'visible') {
    scheduleRefresh()
    markSeen()
  }
}
watch(selected, () => {
  error.value = ''
  scheduleRefresh()
})
watch(groupTarget, (value) => {
  if (groupWindow.value?.mode === 'move' && !value) closeGroupWindow()
})
watch(menuSummary, (value) => {
  if (rowMenu.value && !value) closeMenu()
})
watch(filter, (value) => {
  clearTimeout(savedSearchTimer)
  if (value === 'archived') {
    void catalog.search('')
    void loadSaved(true)
  } else {
    savedEpoch++
    savedLoading.value = false
    if (state.value.connected) void catalog.search(search.value)
  }
})
watch(search, () => {
  clearTimeout(savedSearchTimer)
  if (isSavedFilter.value) {
    savedSearchTimer = window.setTimeout(() => {
      void loadSaved(true)
    }, 300)
  } else {
    // Local matches remain instantaneous; server title/ID search extends partial pages.
    savedSearchTimer = window.setTimeout(() => {
      if (authenticated.value && state.value.connected) void catalog.search(search.value)
    }, 300)
  }
})
watch(catalogRows, () => scheduleRefresh())
watch(selectedCold, (cold) => {
  if (cold) showQueue.value = false
})
watch([() => current.value?.pending[0]?.key, mobileChat], async ([key]) => {
  if (!key || quickThread.value) return
  await nextTick()
  const el = document.activeElement
  if (el?.matches('input,textarea:not(:disabled),.request-card button')) return
  const target = document.querySelector<HTMLElement>(
    '.chat .request-card .option-list,.chat .request-card .question',
  )
  if (target && target.getClientRects().length) target.focus({ preventScroll: true })
})
onMounted(async () => {
  if ('serviceWorker' in navigator) navigator.serviceWorker.addEventListener('message', notificationMessage)
  if (location.hash.startsWith('#thread=')) {
    try {
      notificationTarget = decodeURIComponent(location.hash.slice(8))
    } catch {}
    history.replaceState(null, '', location.pathname + location.search)
  }
  window.addEventListener('resize', resize)
  window.visualViewport?.addEventListener('resize', updateViewport)
  updateViewport()
  document.addEventListener('visibilitychange', visibility)
  document.addEventListener('keydown', escapeKey)
  try {
    await loadIdentity()
    if (authenticated.value) {
      connect()
      await refresh()
    }
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    authLoading.value = false
  }
  poll = window.setInterval(() => {
    if (authenticated.value) {
      connect()
      void refresh()
    }
  }, 5000)
})
onBeforeUnmount(() => {
  if ('serviceWorker' in navigator)
    navigator.serviceWorker.removeEventListener('message', notificationMessage)
  systemTheme.removeEventListener('change', applyTheme)
  destroyed = true
  transcriptAbort.abort()
  preferenceSync.reset()
  catalog.reset()
  socket?.close()
  clearTimeout(retry)
  clearTimeout(refreshTimer)
  clearInterval(poll)
  clearTimeout(toastTimer)
  clearTimeout(savedSearchTimer)
  if (bottomFrame !== undefined) window.cancelAnimationFrame(bottomFrame)
  transcriptObserver?.disconnect()
  window.removeEventListener('resize', resize)
  window.visualViewport?.removeEventListener('resize', updateViewport)
  document.documentElement.style.removeProperty('--app-height')
  document.removeEventListener('visibilitychange', visibility)
  document.removeEventListener('keydown', escapeKey)
})
function togglePairing() {
  pairingLogin.value = !pairingLogin.value
  password.value = ''
  error.value = ''
}
function closeMobileRail(restoreFocus = true) {
  mobileRailOpen.value = false
  if (restoreFocus) void nextTick(() => mobileRailTrigger.value?.focus({ preventScroll: true }))
}
function openMobileRail() {
  mobileRailOpen.value = true
  void nextTick(() =>
    document.querySelector<HTMLElement>('.rail-drawer .rail-toggle')?.focus({ preventScroll: true }),
  )
}
function toggleRail() {
  if (isMobile.value) closeMobileRail()
  else appearance.value.railExpanded = !appearance.value.railExpanded
}
function railAction(action: RailAction) {
  if (mobileRailOpen.value) closeMobileRail(action === 'sessions' || action === 'attention')
  switch (action) {
    case 'sessions':
      selectFilter('all', true)
      backToList()
      break
    case 'attention':
      showAttention()
      break
    case 'operations':
      showOperations.value = true
      break
    case 'notifications':
      showNotifications.value = true
      break
    case 'appearance':
      showAppearance.value = true
      break
    case 'logout':
      void logout()
      break
  }
}
function showAttention() {
  selectFilter('attention', true)
  backToList()
}
function selectFilter(value: typeof filter.value, resetScope = false) {
  if (resetScope) {
    groupFilter.value = ''
    search.value = ''
  }
  filter.value = value
  rowMenu.value = null
}
function changeStatusFilter(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  const option = statusOptions.find((item) => item.id === value)
  if (option) selectFilter(option.id)
}
watch(groupFilter, () => {
  sessionDrag.value = null
  rowMenu.value = null
})

function copyQueueToDraft(text: string) {
  if (draft.value.trim() && !window.confirm('替换当前未发送草稿？')) return
  draft.value = text
  showQueue.value = false
}
function queueOperations() {
  showQueue.value = false
  showOperations.value = true
}
function queuedDone(text: string) {
  if (draft.value.trim() === text.trim()) draft.value = ''
  scheduleRefresh()
}
</script>
<template>
  <div v-if="authLoading" class="login-shell">
    <div class="brandmark">&gt;_</div>
    <p class="muted">正在连接 Codex RC…</p>
  </div>
  <div v-else-if="!authenticated" class="login-shell">
    <section class="login-card">
      <div class="login-brand">
        <div class="brandmark">&gt;_</div>
        <div><strong>Codex RC</strong><small>REMOTE COMPANION</small></div>
      </div>
      <p class="eyebrow">PRIVATE WORKSPACE</p>
      <h1>随时接续你的工作</h1>
      <p class="muted">登录后查看进度、管理会话，或快速处理等待你的交互。</p>
      <form @submit.prevent="login">
        <label for="password">{{ pairingLogin ? '一次性配对码' : '访问口令' }}</label><input
          id="password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          :placeholder="pairingLogin ? '输入配对码' : '输入访问口令'"
          required
        /><label class="remember-field"
          ><input v-model="rememberLogin" type="checkbox" />记住登录
          <span class="muted">（30 天，仅在可信设备上）</span></label
        ><button class="primary" :disabled="loginBusy || !password">
          {{ loginBusy ? '登录中…' : '进入工作台' }}
        </button>
      </form>
      <button class="outline" @click="togglePairing">
        {{ pairingLogin ? '使用访问口令' : '使用设备配对码' }}
      </button>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="login-footer"><span class="status-light online"></span> HTTPS 连接 · 人工审批保留</div>
    </section>
  </div>
  <div
    v-else
    class="workspace"
    :style="{ '--list-width': appearance.width + 'px' }"
    :class="{
      'mobile-chat': mobileChat,
      'rail-expanded': !isMobile && appearance.railExpanded,
      'rail-open-mobile': isMobile && mobileRailOpen,
    }"
  >
    <button
      v-if="isMobile && mobileRailOpen"
      class="rail-scrim"
      type="button"
      aria-label="关闭导航侧栏"
      tabindex="-1"
      @click="closeMobileRail()"
    />
    <ToolRail
      :expanded="isMobile ? mobileRailOpen : appearance.railExpanded"
      :drawer="isMobile && mobileRailOpen"
      :attention-count="attentionCount"
      :connected="state.connected"
      :attention-active="filter === 'attention'"
      @toggle="toggleRail"
      @action="railAction"
    />
    <aside class="sessions" aria-label="会话列表">
      <header class="list-header">
        <button
          v-if="isMobile"
          ref="mobileRailTrigger"
          type="button"
          class="outline mobile-rail-trigger"
          aria-label="展开导航侧栏"
          :aria-expanded="mobileRailOpen"
          @click="openMobileRail"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M4 6h16M4 12h16M4 18h16" stroke-linecap="round" />
          </svg>
        </button>
        <div class="list-heading">
          <p class="eyebrow">CODEX RC · WORKSPACE</p>
          <h2>
            {{
              filter === 'attention'
                ? '待处理中心'
                : filter === 'archived'
                  ? '归档会话'
                  : filter === 'history'
                    ? '未加载会话'
                    : '会话'
            }}<span class="count">{{ isSavedFilter ? savedVisible.length : filtered.length }}</span>
          </h2>
        </div>
        <button
          class="scan-button"
          :title="isSavedFilter ? '刷新历史会话' : '扫描当前用户的活动及已保存会话'"
          :disabled="scanBusy || savedLoading || !state.connected"
          @click="scan"
        >
          <span :class="{ spinning: scanBusy || savedLoading }">↻</span>
          {{ isSavedFilter ? (savedLoading ? '加载中' : '刷新历史') : scanBusy ? '扫描中' : '扫描会话' }}
        </button>
      </header>
      <button
        v-if="permitted('manage') && !state.restricted"
        class="new-session-action"
        :disabled="!state.connected"
        @click="showWorkspace = true"
      >
        ＋ 新会话
      </button>
      <div class="search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="10" cy="10" r="6" />
          <path d="m15 15 5 5" /></svg
        ><input
          v-model="search"
          :placeholder="isSavedFilter ? '搜索历史标题或会话 ID' : '搜索会话、分组、项目或消息'"
          aria-label="搜索会话"
        /><button v-if="search" title="清空搜索" @click="search = ''">×</button>
      </div>
      <p
        v-if="scanNotice && !isSavedFilter"
        class="scan-notice"
        :class="{ failed: scanFailed }"
        role="status"
      >
        {{ scanNotice }}<button title="关闭提示" @click="scanNotice = ''">×</button>
      </p>
      <div class="session-filters" role="group" aria-label="会话筛选">
        <select
          aria-label="按状态筛选"
          :value="filter"
          :class="{ 'filter-selected': filter !== 'all' }"
          @change="changeStatusFilter"
        >
          <option v-for="option in statusOptions" :key="option.id" :value="option.id">
            {{ option.label }}
          </option>
        </select>
        <select aria-label="按分组筛选" v-model="groupFilter" :class="{ 'filter-selected': !!groupFilter }">
          <option value="">全部分组</option>
          <option v-for="group in directoryEntries" :key="group.id" :value="group.id">
            {{ group.label }}
          </option>
        </select>
      </div>
      <div class="list-meta group-toolbar">
        <span v-if="isSavedFilter">{{ filter === 'archived' ? '已归档' : '已保存 · 未加载' }}</span>
        <div class="list-actions" role="group" aria-label="会话整理操作">
          <button v-if="!isSavedFilter" class="group-add group-manage" @click="openGroupManager">
            分组管理
          </button>
          <button v-if="permitted('manage')" class="group-add" @click="showLibrary = true">批量整理</button>
          <button
            v-if="!isSavedFilter && prefs.manualOrder.length && permitted('manage')"
            class="group-add reset-order"
            @click="prefs.manualOrder = []"
            title="按最后一次输入时间恢复自动排序"
          >
            恢复自动排序
          </button>
          <button
            v-if="foldableGroups && sections.length"
            class="outline fold-all"
            :title="allGroupsCollapsed ? '展开全部分组' : '折叠全部分组'"
            :aria-label="allGroupsCollapsed ? '展开全部分组' : '折叠全部分组'"
            @click="toggleAllGroups"
          >
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
              <path
                :d="allGroupsCollapsed ? 'M5 5l5 5 5-5M5 10l5 5 5-5' : 'M5 10l5-5 5 5M5 15l5-5 5 5'"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>
      </div>
      <button v-if="hiddenAttentionCount && filter === 'all'" class="hidden-alert" @click="showAttention()">
        <span class="red-dot"></span> {{ hiddenAttentionCount }} 个隐藏会话需要处理 <span>›</span>
      </button>
      <div v-if="isSavedFilter" class="thread-list saved-list">
        <p class="saved-intro">已归档的会话可以取消归档或永久删除。取消归档不会自动开始任务。</p>
        <p v-if="groupFilter && savedCursor" class="muted small saved-group-notice">
          分组筛选基于当前归档页，可继续加载更多。
        </p>
        <p v-if="savedError" class="saved-error" role="alert">{{ savedError }}</p>
        <div v-for="t in savedVisible" :key="t.id" class="saved-entry" :data-saved-thread-id="t.id">
          <div class="saved-heading">
            <span class="avatar saved-avatar">{{ initials(t) }}</span>
            <div class="saved-text">
              <strong :title="t.title">{{ t.title }}</strong><small :title="t.cwd"
                >{{ project(t.cwd) }} · {{ formatTime(t.updatedAt) }}</small
              ><span class="saved-state">已归档</span>
            </div>
          </div>
          <div class="saved-actions">
            <button class="outline saved-copy" @click="copyThreadId(t.id)">复制 ID</button
            ><button
              v-if="permitted('manage')"
              class="outline"
              @click="
                openLifecycle(t, filter === 'archived' ? 'unarchive' : 'archive', filter === 'archived')
              "
            >
              取消归档</button
            ><button
              v-if="permitted('delete')"
              class="outline danger-text"
              @click="openLifecycle(t, 'delete', true)"
            >
              删除
            </button>
          </div>
        </div>
        <div v-if="savedLoading" class="list-empty">正在查询已保存的会话…</div>
        <div v-else-if="!savedVisible.length && !savedCursor && !savedError" class="list-empty">
          没有符合条件的归档会话
        </div>
        <button v-if="savedCursor && !savedLoading" class="saved-more" @click="loadSaved(false)">
          加载更多归档会话 ↓
        </button>
      </div>
      <div v-else class="thread-list" @click.self="rowMenu = null">
        <section
          v-for="group in sections"
          :key="group.kind + ':' + group.id"
          class="thread-group"
          :class="{ 'folder-section': group.kind === 'folder', 'flat-section': group.kind !== 'folder' }"
        >
          <GroupHeader
            v-if="group.kind === 'folder'"
            :label="group.label"
            :count="group.threads.length"
            :pending="group.threads.filter((t) => t.needsAttention).length"
            :collapsed="isCollapsed(group.id)"
            :foldable="foldableGroups"
            :selected="group.threads.some((t) => t.id === selected)"
            :ungrouped="group.id === UNGROUPED"
            @toggle="toggleFold(group.id)"
          />
          <div
            v-if="group.kind !== 'folder' || !isCollapsed(group.id)"
            :class="{ 'folder-children': group.kind === 'folder' }"
          >
            <SessionRow
              v-for="t in group.threads"
              :key="t.id"
              :thread="t"
              :selected="t.id === selected"
              :pinned="isPinned(t.id)"
              :hidden="isHidden(t.id)"
              :unread="isUnread(t)"
              :initials="initials(t)"
              :project="project(t.cwd)"
              :group-label="
                group.kind !== 'folder' && !groupFilter && groupOf(t.id) !== UNGROUPED
                  ? groupLabel(t.id)
                  : undefined
              "
              :status-text="statusText(t)"
              :time="formatTime(sessionTime(t))"
              :menu-open="rowMenu === t.id"
              :reorderable="reorderable(t)"
              :dragging="sessionDrag?.source === t.id"
              :drop-position="
                sessionDrag?.target === t.id ? (sessionDrag.after ? 'after' : 'before') : undefined
              "
              @drag-start="startSessionDrag(t.id, $event)"
              @drag-move="moveSessionDrag"
              @drag-end="endSessionDrag"
              @drag-cancel="endSessionDrag($event, true)"
              @reorder="reorderByKey(t.id, $event)"
              @select="selectThread(t.id)"
              @quick="openQuick(t.id, $event)"
              @menu="openRowMenu(t.id, $event)"
            />
          </div>
        </section>
        <p v-if="catalogError || catalogSearchError" class="saved-error" role="alert">
          {{ catalogError || catalogSearchError }}
          <button
            class="outline"
            :disabled="catalogLoading || catalogSearching || !state.connected"
            @click="catalogError ? catalog.reload() : catalog.search(search)"
          >
            重试目录
          </button>
        </p>
        <div v-if="catalogLoading || catalogSearching" class="list-empty">正在读取已保存会话…</div>
        <div v-else-if="!filtered.length && !sections.length" class="list-empty">
          {{ state.connected ? '没有符合条件的会话' : '正在等待 App Server 连接…' }}
        </div>
        <button
          v-if="
            catalogMore &&
            !catalogLoading &&
            !catalogSearching &&
            state.connected &&
            ['all', 'history', 'hidden', 'unread'].includes(filter)
          "
          class="saved-more"
          @click="catalog.loadMore()"
        >
          加载更多会话 ↓
        </button>
      </div>
      <nav class="mobile-nav" aria-label="移动端导航">
        <button :aria-pressed="filter === 'all'" @click="selectFilter('all', true)">会话</button
        ><button :aria-pressed="filter === 'attention'" @click="selectFilter('attention', true)">
          待处理{{ attentionCount ? ` (${attentionCount})` : '' }}</button
        ><button :aria-pressed="filter === 'history'" @click="selectFilter('history', true)">历史</button>
      </nav>
      <footer class="list-footer">
        <button v-if="permitted('devices')" class="outline" title="管理设备" @click="showDevices = true">
          设备</button
        ><span class="status-light" :class="{ online: state.connected }"></span
        >{{ state.connected ? 'Codex 后台已连接' : 'Codex 后台未连接'
        }}<span v-if="preferenceSync.notice.value" class="badge" :title="preferenceSync.notice.value">{{
          preferenceSync.notice.value
        }}</span
        ><span v-if="state.restricted" class="badge">测试范围</span
        ><span v-else class="badge">{{ allThreads.length }} 个会话</span>
      </footer>
    </aside>
    <main class="chat" aria-label="会话聊天" @click.self="rowMenu = null">
      <header class="chat-header">
        <button class="back icon-btn" title="返回会话列表" @click="backToList">‹</button>
        <div v-if="current" class="chat-avatar avatar">{{ initials(current) }}</div>
        <div class="chat-heading">
          <h2>{{ current?.title ?? 'Codex RC' }}</h2>
          <div v-if="current" class="chat-sub">
            <span
              class="status-light"
              :class="{ online: current.status === 'active', waiting: current.needsAttention }"
            ></span
            >{{ statusText(current) }}<span class="divider">·</span
            ><span class="path" :title="current.cwd">{{ current.cwd }}</span>
          </div>
          <div v-else class="muted small">选择一个会话开始辅助管理</div>
        </div>
        <div class="header-actions">
          <span class="live-label"
            ><span class="status-light" :class="{ online: wsOnline && !selectedCold }"></span
            >{{ selectedCold ? '历史' : wsOnline ? '实时' : '重连中' }}</span
          ><button
            v-if="current"
            class="outline header-copy-id"
            title="复制当前会话 ID"
            aria-label="复制当前会话 ID"
            @click="copyId"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <rect x="8" y="8" width="12" height="12" rx="2" />
              <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
            </svg>
            <span>复制 ID</span></button
          ><button
            v-if="current"
            ref="searchButton"
            class="outline header-search"
            title="查找消息"
            aria-label="查找消息"
            :aria-expanded="messageSearchOpen"
            @click="messageSearchOpen ? closeMessageSearch() : (messageSearchOpen = true)"
          >
            查找</button
          ><button
            v-if="current"
            class="outline header-info"
            :aria-expanded="showInfo"
            @click="showInfo = !showInfo"
          >
            详情</button
          ><button v-if="!selectedCold && current?.activeTurnId" class="outline stop" @click="interrupt">
            中断</button
          ><button
            v-if="current"
            class="header-more"
            title="当前会话更多操作"
            aria-label="当前会话更多操作"
            aria-haspopup="dialog"
            :aria-expanded="rowMenu === current.id"
            @click="openRowMenu(current.id, $event)"
          >
            ···
          </button>
        </div>
      </header>
      <div v-if="current && showInfo" class="session-info">
        <div>
          <span>会话 ID</span><code>{{ current.id }}</code
          ><button @click="copyId">复制</button>
        </div>
        <div>
          <span>模型 · 来源</span><strong>{{ current.model ?? '默认' }} · {{ current.source }}</strong>
        </div>
        <div>
          <span>工作目录</span><strong>{{ current.cwd }}</strong>
        </div>
        <div>
          <span>分组 · 显示</span
          ><strong
            >{{ groupOptions.find((g) => g.id === groupOf(current!.id))?.label }} ·
            {{ isHidden(current.id) ? '隐藏' : '显示' }}</strong
          >
        </div>
        <div class="info-actions">
          <button class="outline" @click="togglePin(current.id)">
            {{ isPinned(current.id) ? '取消置顶' : '置顶会话' }}</button><button
            class="outline"
            @click="toggleHide(current.id)"
          >
            {{ isHidden(current.id) ? '恢复显示' : '隐藏会话' }}
          </button>
        </div>
        <ThreadDetails
          :thread="current"
          :connected="state.connected"
          :read-only="selectedCold"
          :turns="visibleTurns"
        /><button class="outline" @click="exportVisible">导出已加载消息</button>
      </div>
      <div v-if="error" class="error-strip" role="alert">
        {{ error }}<button @click="error = ''" aria-label="关闭">×</button>
      </div>
      <div v-if="syncError" class="error-strip sync-error-strip" role="status">
        {{ syncError }} 正在重新同步…
        <button @click="syncError = ''" aria-label="关闭连接提示">×</button>
      </div>
      <div v-else-if="!state.connected" class="notice">
        后台暂时断开，正在重新连接；不会自动提交任何操作。
      </div>
      <div v-if="current?.attachNote" class="notice">{{ current.attachNote }}</div>
      <div v-if="!current" class="chat-empty">
        <div class="empty-symbol">&gt;_</div>
        <h2>{{ selected ? '正在同步会话…' : '你的远程工作台' }}</h2>
        <p class="muted">原终端继续运行；在这里随时查看进度。</p>
        <button
          v-if="!selected && permitted('manage') && !state.restricted"
          class="primary"
          :disabled="!state.connected"
          @click="showWorkspace = true"
        >
          新建空白会话
        </button>
        <button v-if="!selected" class="outline" :disabled="scanBusy || !state.connected" @click="scan">
          扫描活动会话
        </button>
      </div>
      <template v-else>
        <MessageSearchPanel
          v-if="messageSearchOpen"
          v-model="messageQuery"
          :count="messageMatches.length"
          :index="matchIndex"
          @step="jumpMatch(matchIndex + $event)"
          @close="closeMessageSearch()"
          @history="showHistorySearch = true"
        />
        <div :key="current.id" class="transcript-wrap">
          <div
            ref="scroll"
            class="transcript"
            role="region"
            aria-label="会话消息"
            tabindex="0"
            :data-loaded-count="loadedRecordCount"
            :class="{ 'follow-latest': followingLatest }"
            @scroll.passive="onScroll"
            @wheel.passive="scrollWheel"
            @touchstart.passive="scrollTouchStart"
            @touchend.passive="scrollTouchEnd"
            @touchcancel.passive="touchStartY = null"
          >
            <div ref="transcriptContent" class="transcript-content">
              <div class="history-label">
                <span></span
                ><button
                  v-if="hasOlder || !historyReady"
                  class="history-more"
                  :disabled="historyLoading || !state.connected"
                  @click="loadOlder"
                >
                  {{
                    historyLoading
                      ? '正在加载…'
                      : historyError
                        ? '重试加载历史'
                        : `↑ 加载更早消息（${TRANSCRIPT_PAGE_SIZE} 条）`
                  }}</button
                ><template v-else>已显示全部可用历史</template> ><span></span>
              </div>
              <p v-if="historyError" class="error small" role="alert">{{ historyError }}</p>
              <div v-if="!visibleTurns.length && !currentOutgoing.length" class="chat-empty compact">
                <p class="muted">
                  {{ historyLoading ? '正在加载最近的记录…' : '暂无记录，发送一条消息开始。' }}
                </p>
              </div>
              <TranscriptBlock
                v-for="block in blocks"
                :key="block.key"
                :root="scroll"
                :enabled="
                  virtualize &&
                  !block.items.some((item) => activeMatch === messageKey(block.turn.id, item.id))
                "
                :signature="block.signature"
              >
                <div v-if="block.first && block.turn.startedAt" class="turn-time">
                  {{ turnTime(block.turn.startedAt) }}
                </div>
                <ChatItem
                  v-for="item in block.items"
                  :key="item.id"
                  :item="item"
                  :thread-id="current.id"
                  :turn-id="block.turn.id"
                  :actual-model="block.turn.actualModel"
                  :message-anchor="messageKey(block.turn.id, item.id)"
                  :match="activeMatch === messageKey(block.turn.id, item.id)"
                />
                <TurnActivity
                  v-if="block.last && block.turn.hasActivity"
                  :thread-id="current.id"
                  :turn-id="block.turn.id"
                  :time="formatTime(block.turn.startedAt)"
                  :connected="state.connected"
                  :summary="readingMode === 'summary'"
                  :cached-count="block.turn.cachedActivityCount"
                />
                <div v-if="block.last && block.turn.status === 'inProgress'" class="working">
                  <span class="pulse"></span> Codex 正在处理…
                </div>
                <div
                  v-else-if="
                    block.last && (block.turn.status === 'interrupted' || block.turn.status === 'failed')
                  "
                  class="turn-ended"
                >
                  {{ block.turn.status === 'interrupted' ? '本轮任务已中断' : '本轮任务失败' }}
                </div>
              </TranscriptBlock>
              <div v-for="item in currentOutgoing" :key="item.id" class="outgoing-message">
                <ChatItem
                  :item="{ id: item.id, text: item.text, startedAtMs: item.startedAtMs, type: 'userMessage' }"
                />
                <div v-if="item.error" class="outgoing-error">
                  <span role="alert">{{ item.error }}</span>
                  <button
                    v-if="item.recovery"
                    class="outline"
                    :disabled="!!draft || !!draftImages.length"
                    @click="restoreOutgoing(item)"
                  >
                    恢复草稿
                  </button>
                </div>
              </div>
            </div>
          </div>
          <button
            v-if="awayFromBottom || historyGap"
            class="jump-bottom"
            title="跳到最新消息"
            @click="goBottom"
          >
            {{ historyGap ? '↓ 重新加载最新消息' : '↓ 最新消息' }}
          </button>
        </div>
        <div v-if="!selectedCold && current.needsAttention" class="interaction-panel">
          <div class="interaction-label">
            <span class="red-dot"></span> 待处理交互 <span>{{ current.pendingCount || '等待同步' }}</span>
          </div>
          <PendingCard
            v-for="(p, index) in current.pending"
            :key="p.key"
            :request="p"
            :index="index"
            :total="current.pending.length"
            :disabled="!state.connected || answering || !permitted('approve')"
            @answer="answerFor(current!.id, p.key, $event)"
          />
          <p v-if="!current.pending.length" class="muted small">
            后台报告正在等待交互，尚未收到可响应的请求。请稍候或在原终端处理。
          </p>
        </div>
        <div v-if="selectedCold" class="cold-composer">
          <div>
            <strong>此会话尚未加载</strong>
            <p class="muted small">当前为历史预览。恢复原会话后即可继续聊天，不会自动执行任务。</p>
          </div>
          <button
            v-if="permitted('manage')"
            class="primary"
            :disabled="!state.connected || !!resumeBusy"
            @click="resumeSaved(current.id)"
          >
            {{ resumeBusy === current.id ? '正在恢复…' : '恢复会话' }}
          </button>
        </div>
        <div v-else class="composer">
          <small v-if="draftImages.length" class="muted">{{ draftImages.length }} / 2 张图片</small>
          <AttachmentPreview
            :key="current.id"
            :images="draftImages"
            :disabled="!canDraft"
            @remove="removeImage"
            @replace="chooseImage"
          />
          <input
            ref="filePicker"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            :multiple="replaceImageIndex === null"
            hidden
            @change="addImages"
          /><ComposerInput
            :key="current.id"
            v-model="draft"
            v-model:templates="templates"
            :disabled="!canDraft"
            :placeholder="
              current.needsAttention
                ? '等待交互，可先编辑草稿…'
                : current.status === 'active'
                  ? '补充指令给正在工作的 Codex…'
                  : '输入消息，继续当前会话…'
            "
            @keydown="composerKey"
          />
          <div class="composer-bottom">
            <span class="muted small"
              >{{ current.needsAttention ? '先处理交互再发送' : 'Enter 发送 · Shift+Enter 换行'
              }}<span v-if="draft.length" class="draft-count"> · {{ draft.length }} 字</span></span
            ><button
              v-if="permitted('message')"
              class="outline attach-button"
              :disabled="!canDraft || draftImages.length >= 2"
              @click="chooseImage()"
              title="添加图片"
              aria-label="添加图片"
            >
              ＋ 图片</button
            ><button
              class="outline queue-button"
              :disabled="!state.connected || draftImages.length > 0"
              :title="draftImages.length ? '图片请直接发送' : '原生消息队列'"
              @click="showQueue = true"
            >
              队列</button
            ><button class="primary send" :disabled="!canSend || !draft.trim() || sending" @click="send">
              {{ current.status === 'active' ? '补充指令' : '发送' }} <span>↗</span>
            </button>
          </div>
        </div>
        <StatusBar
          :thread="current"
          :connected="state.connected"
          :can-change="permitted('model') && !selectedCold"
          :read-only="selectedCold"
          :epoch="state.epoch"
          :usage-revision="state.usageRevision"
          :fields="appearance.statusFields"
          @changed="scheduleRefresh"
        />
      </template>
    </main>
    <div v-if="rowMenu && menuSummary" class="modal-scrim session-menu-scrim" @click.self="closeMenu">
      <section
        class="dialog session-menu-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="session-menu-title"
      >
        <header class="dialog-header">
          <div>
            <p class="eyebrow">SESSION ACTIONS</p>
            <h2 id="session-menu-title">会话管理</h2>
            <p class="muted small menu-session-title">{{ menuSummary.title }}</p>
          </div>
          <button class="dialog-close icon-btn" title="关闭会话管理" @click="closeMenu">×</button>
        </header>
        <div class="dialog-body session-menu-body">
          <div class="menu-id">
            <span class="muted small">会话 ID</span><code>{{ menuSummary.id }}</code>
          </div>
          <label class="menu-reading"
            >本会话阅读模式<select
              :value="readingOverrides[menuSummary.id] ?? 'default'"
              @change="setReadingMode"
            >
              <option value="default">跟随设备默认</option>
              <option value="text">文字优先</option>
              <option value="summary">文字和执行摘要</option>
              <option value="manual">手动查看执行详情</option>
            </select></label
          >
          <div class="menu-action-list">
            <button v-if="menuSummary.id === current?.id" class="menu-action" @click="shortcutsFromMenu">
              快捷动作
            </button>
            <button class="menu-action" @click="copyThreadId(menuSummary.id)">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
                <rect x="8" y="8" width="12" height="12" rx="2" />
                <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></svg
              ><span>复制会话 ID</span><span class="menu-arrow" aria-hidden="true">›</span>
            </button>
            <button class="menu-action" @click="togglePin(menuSummary.id)">
              <span class="menu-icon" aria-hidden="true">◆</span
              ><span>{{ isPinned(menuSummary.id) ? '取消置顶' : '置顶会话' }}</span
              ><span class="menu-arrow" aria-hidden="true">›</span>
            </button>
            <button class="menu-action" @click="toggleHide(menuSummary.id)">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
                <path d="M3 12s3-6 9-6 9 6 9 6-3 6-9 6-9-6-9-6Z" />
                <circle cx="12" cy="12" r="2.5" /></svg
              ><span>{{ isHidden(menuSummary.id) ? '恢复显示' : '隐藏会话' }}</span
              ><span class="menu-arrow" aria-hidden="true">›</span>
            </button>
            <button v-if="menuSummary.id === current?.id" class="menu-action" @click="searchFromMenu">
              查找已加载消息
            </button>
            <button class="menu-action" @click="showMenuDetails">
              <span class="menu-icon" aria-hidden="true">ⓘ</span><span>查看会话详情</span
              ><span class="menu-arrow" aria-hidden="true">›</span>
            </button>
          </div>
          <div class="menu-actions lifecycle-menu">
            <button
              v-if="menuSummary.status === 'notLoaded' && permitted('manage')"
              class="menu-action"
              :disabled="!state.connected || !!resumeBusy"
              @click="resumeSaved(menuSummary.id)"
            >
              恢复会话
            </button>
            <button class="menu-action" @click="copyResume(menuSummary.id)">复制终端恢复命令</button
            ><button
              v-if="permitted('manage')"
              class="menu-action"
              @click="openLifecycle(menuSummary, 'rename')"
            >
              重命名会话</button
            ><button
              v-if="permitted('manage')"
              class="menu-action"
              :disabled="
                !['idle', 'notLoaded'].includes(menuSummary.status) ||
                menuSummary.needsAttention ||
                !state.connected
              "
              @click="openLifecycle(menuSummary, 'archive')"
            >
              归档会话</button
            ><button
              v-if="permitted('delete')"
              class="menu-action danger-text"
              :disabled="
                !['idle', 'notLoaded'].includes(menuSummary.status) ||
                menuSummary.needsAttention ||
                !state.connected
              "
              @click="openLifecycle(menuSummary, 'delete')"
            >
              永久删除会话
            </button>
          </div>
          <button class="menu-action move-group-action" @click="openMoveGroup">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
              <path
                d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"
                stroke-linejoin="round"
              />
            </svg>
            <span>移动分组</span>
            <span
              class="move-group-current"
              :title="groupOptions.find((g) => g.id === groupOf(menuSummary!.id))?.label"
              >{{ groupOptions.find((g) => g.id === groupOf(menuSummary!.id))?.label }}</span
            >
            <span class="menu-arrow" aria-hidden="true">›</span>
          </button>
        </div>
      </section>
    </div>
    <div v-if="quickThread" class="modal-scrim" @click.self="closeQuick">
      <section class="dialog quick-dialog" role="dialog" aria-modal="true" aria-labelledby="quick-title">
        <header class="dialog-header">
          <div>
            <p class="eyebrow">QUICK ACTION</p>
            <h2 id="quick-title">快捷处理</h2>
            <p class="muted small">{{ quickTitle }} · 不切换当前聊天</p>
          </div>
          <button class="dialog-close icon-btn" title="关闭快捷处理" @click="closeQuick">×</button>
        </header>
        <div class="dialog-body">
          <p v-if="quickError" class="error">{{ quickError }}</p>
          <p v-if="quickLoading" class="muted">正在获取实际交互请求…</p>
          <PendingCard
            v-for="(p, index) in quickPending"
            :key="p.key"
            :request="p"
            :index="index"
            :total="quickPending.length"
            :disabled="answering || !state.connected || !permitted('approve')"
            @answer="answerFor(quickThread!, p.key, $event)"
          />
          <p v-if="!quickLoading && !quickPending.length" class="dialog-empty">
            {{
              quickNeedsAttention
                ? '后台尚未提供可响应请求，请稍候或在原终端处理。'
                : '✓ 该会话已无待处理请求'
            }}
          </p>
        </div>
        <footer class="dialog-footer">
          <span class="muted small">选择实际操作后确认 · Esc 关闭</span
          ><button class="outline" @click="closeQuick">关闭</button>
        </footer>
      </section>
    </div>
    <QuickActions
      v-if="showShortcuts && current"
      :allowed="shortcutIds"
      :title="current.title"
      @close="showShortcuts = false"
      @invoke="executeShortcut"
    />
    <HistorySearchPanel
      v-if="showHistorySearch && current"
      :key="current.id"
      :thread-id="current.id"
      :initial-query="messageQuery"
      :connected="state.connected"
      @close="showHistorySearch = false"
      @locate="locateHistory"
    />
    <SessionLibrary
      v-if="showLibrary"
      :threads="libraryThreads"
      :groups="groupOptions"
      :scope="isSavedFilter ? '当前归档页' : '当前会话筛选'"
      :restricted="state.restricted"
      @close="showLibrary = false"
      @apply="applyLibrary"
    />
    <OperationsPanel v-if="showOperations" @close="showOperations = false" />
    <WorkspaceDialog
      v-if="showWorkspace"
      :connected="state.connected"
      @close="showWorkspace = false"
      @created="createdThread"
    />
    <NotificationPanel v-if="showNotifications" :threads="state.threads" @close="showNotifications = false" />
    <QueuePanel
      v-if="showQueue && current"
      :key="current.id"
      :thread-id="current.id"
      :connected="state.connected"
      :can-change="permitted('message')"
      :idle="current.status === 'idle' && !current.needsAttention"
      :needs-attention="current.needsAttention"
      :revision="state.revision"
      :draft="draft"
      @close="showQueue = false"
      @queued="queuedDone"
      @copy="copyQueueToDraft"
      @operations="queueOperations"
    />
    <AppearancePanel
      v-if="showAppearance"
      :appearance="appearance"
      @save="changeAppearance"
      @close="showAppearance = false"
    />
    <LifecycleDialog
      v-if="lifecycleDialog"
      v-bind="lifecycleDialog"
      @close="lifecycleDialog = null"
      @done="lifecycleDone"
    />
    <DevicesPanel v-if="showDevices" @close="showDevices = false" />
    <GroupDirectory
      v-if="groupWindow && (groupWindow.mode === 'manage' || groupTarget)"
      :entries="directoryEntries"
      :mode="groupWindow.mode"
      :target-title="groupTarget?.title"
      :current-group="groupTarget ? groupOf(groupTarget.id) : undefined"
      :can-create="prefs.groups.length < 50"
      @close="closeGroupWindow()"
      @create="createFromDirectory"
      @edit="editGroup($event, undefined, 'manage')"
      @reorder="reorderGroup"
      @move="moveFromDirectory"
      @auto-group="autoGroup"
    />
    <div v-if="groupEditor" class="modal-scrim" @click.self="finishGroupEditor()">
      <section class="dialog group-dialog" role="dialog" aria-modal="true" aria-labelledby="group-title">
        <header class="dialog-header">
          <h2 id="group-title">{{ groupEditor.id ? '编辑分组' : '新建分组' }}</h2>
          <button class="dialog-close icon-btn" @click="finishGroupEditor()" title="关闭">×</button>
        </header>
        <form class="dialog-body group-form" @submit.prevent="saveGroup">
          <label for="group-name">分组名称</label
          ><input id="group-name" v-model="groupName" maxlength="32" placeholder="例如：正在开发、待跟进" />
          <p v-if="groupError" class="error">{{ groupError }}</p>
          <div class="group-form-actions">
            <button v-if="groupEditor.id" type="button" class="outline stop" @click="deleteGroup">
              删除分组</button
            ><button type="submit" class="primary">保存分组</button>
          </div>
        </form>
      </section>
    </div>
    <div v-if="toast" class="toast" role="status">{{ toast }}</div>
  </div>
</template>
