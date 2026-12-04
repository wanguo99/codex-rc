<script setup lang="ts">
import RememberLogin from './RememberLogin.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import PendingCard from './PendingCard.vue'
import WorkingIndicator from './WorkingIndicator.vue'
import { interruptShortcut } from './interruptShortcut'
import InteractionPanel from './InteractionPanel.vue'
import { focusPendingAction } from './interactionFocus'
import ToolRail, { type RailAction } from './ToolRail.vue'
import DevicesPanel from './DevicesPanel.vue'
import LifecycleDialog from './LifecycleDialog.vue'
import StatusBar from './StatusBar.vue'
import SessionRow from './SessionRow.vue'
import TagEditor from './TagEditor.vue'
import TagDots from './TagDots.vue'
import { editTags, matchesTag, tagFingerprint, tagsFor, type SessionTag } from './sessionTags'
import SessionClock from './SessionClock.vue'
import GroupHeader from './GroupHeader.vue'
import { SORT_OPTIONS, compareThreads, isSortMode, isAbnormal, isOtherSource } from './sessionSorting'
import { buildSessionSections, directoryGroups, directoryId, collapseKey } from './sessionGroups'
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
import {
  AUTH_EXPIRED,
  READ_CONNECTION_LOST,
  confirmReadConnection,
  resetReadConnection,
  reportReadConnectionLoss,
  isTransientReadError,
  request,
  ApiError,
  clearOperations,
  setOperationScope,
  opaqueId,
  outstandingOperations,
} from './api'
import ChatItem from './ChatItem.vue'
import ComposerInput from './ComposerInput.vue'
import { recentInputs, extendInputs } from './composerHistory'
import { usePromptLibrary } from './promptLibrary'
import PasswordChangeForm from './PasswordChangeForm.vue'
import AccountMenu from './AccountMenu.vue'
import AccountProfile from './AccountProfile.vue'
import AttachmentPreview from './AttachmentPreview.vue'
import QuickActions from './QuickActions.vue'
import type { QuickActionId } from './quickActions'
import SessionLibrary from './SessionLibrary.vue'
import { applyBatch, isLifecycleBatch, MAX_BATCH, type BatchAction } from './sessionSelection'
import {
  changeThread,
  lifecycleEligible,
  lifecycleFailure,
  type LifecycleAction,
  type BatchResult,
} from './threadLifecycle'
import { resetQuota } from './quotaStore'
import MessageSearchPanel from './MessageSearchPanel.vue'
import HistorySearchPanel from './HistorySearchPanel.vue'
import { findMessages, messageKey } from './messageSearch'
import { copyText } from './markdown'
import { terminalResumeCommand } from './terminalResume'
import { loadPreferences, savePreferences } from './preferences'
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
  username = ref('admin'),
  loginBusy = ref(false),
  rememberLogin = ref(true)
const authMode = ref<'token' | 'password' | 'ssh'>('token')
const permissions = ref<string[]>([]),
  pairingLogin = ref(false),
  showDevices = ref(false)
const mustChangePassword = ref(false),
  showPasswordChange = ref(false)
const showAccountProfile = ref(false)
const accountIdentity = ref<import('./api').ApiSchema<'SessionResponse'> | null>(null)
const accountName = computed(
  () =>
    accountIdentity.value?.username ||
    accountIdentity.value?.linuxUser ||
    (authMode.value === 'token' ? '受信设备' : '当前账户'),
)
const accountRoles: Record<string, string> = {
  owner: '所有者',
  read: '只读设备',
  message: '消息操作设备',
  interactive: '交互操作设备',
}
const accountRole = computed(() => accountRoles[accountIdentity.value?.role ?? ''] ?? '已认证用户')
const accountAuth = computed(() =>
  authMode.value === 'password'
    ? '用户名 / 密码'
    : authMode.value === 'ssh'
      ? 'SSH 私有通道'
      : '访问口令 / 设备认证',
)

const permitted = (permission: string) => permissions.value.includes(permission)
let authEpoch = 0
const state = ref<State>({ connected: false, revision: 0, restricted: false, threads: [] })
const selected = ref<string | null>(null),
  detail = ref<ThreadDetail | null>(null),
  search = ref(''),
  error = ref('')
// Read/synchronization failures are transient; never clear a write-operation error on reconnect.
const syncError = ref('')
const linkRecovering = ref(false)
let authRetryPending = false
let identityChecking = false
let reconnectThread: string | null = null
let linkFailureRevision = 0
let historyReadInterrupted = false
function isTransportReadError(e: unknown) {
  return isTransientReadError(e)
}
let draftGeneration = 0
const promptScope = computed(() =>
  authenticated.value && accountIdentity.value?.role === 'owner' && accountIdentity.value.deviceId
    ? accountIdentity.value.deviceId
    : null,
)
const promptLibrary = usePromptLibrary('/api/v1/prompts', promptScope)
const templates = promptLibrary.items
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
let scanTransportInterrupted = false
const scanBusy = ref(false),
  scanNotice = ref(''),
  scanFailed = ref(false),
  toast = ref(''),
  showInfo = ref(false)
const isMobile = ref(window.innerWidth <= 760),
  prefs = ref(loadPreferences())
const preferenceSync = usePreferencesSync(prefs)
const readingOverrides = ref<Record<string, ReadingMode>>({})
const appearance = ref(loadAppearance(prefs.value.manualOrder.length > 0)),
  showAppearance = ref(false)
const mobileRailOpen = ref(false),
  mobileRailTrigger = ref<HTMLButtonElement | null>(null)
const listSearchOpen = ref(false),
  listSearchTrigger = ref<HTMLButtonElement | null>(null),
  listSearchInput = ref<HTMLInputElement | null>(null)
const listSearchVisible = computed(() => listSearchOpen.value || !!search.value)
const connectionText = computed(() =>
  linkRecovering.value ? '后台自动重连中' : state.value.connected ? 'Codex 后台已连接' : 'Codex 后台未连接',
)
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
const filter = ref<
  | 'all'
  | 'attention'
  | 'running'
  | 'idle'
  | 'unread'
  | 'history'
  | 'archived'
  | 'pinned'
  | 'attached'
  | 'error'
  | 'source-cli'
  | 'source-other'
>('all')
const directoryFilter = ref('')
const tagFilter = ref('')
const tagEditor = ref<{ thread?: string; title: string; baseline: string } | null>(null)
const tagError = ref('')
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
const directoryRevision = computed(() =>
  JSON.stringify([
    state.value.epoch,
    state.value.catalogRevision ?? 0,
    state.value.threads.map((t) => [t.id, t.cwd, t.title]).sort((a, b) => a[0].localeCompare(b[0])),
  ]),
)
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
const rowMenu = ref<string | null>(null)
const menuSource = ref<'list' | 'chat'>('list')
const quickThread = ref<string | null>(null),
  quickPending = ref<Pending[]>([]),
  quickNeedsAttention = ref(false),
  quickError = ref(''),
  quickLoading = ref(false),
  quickAutomatic = ref(false)
const quickPanel = ref<InstanceType<typeof InteractionPanel> | null>(null)
const quickDialogElement = computed(() => quickPanel.value?.element ?? null)
let quickFocusRequest: { id: string; origin: HTMLElement | null; previous: Element | null } | null = null
let quickFocusFrame = 0
const presentedInteractions = new Set<string>()
const interactionKey = (threadId: string, key: string) => JSON.stringify([threadId, key])
function markInteractionPresented(threadId: string, key: string) {
  presentedInteractions.add(interactionKey(threadId, key))
  // Keys are unique per upstream request. Keep the recent history bounded,
  // including during reconnects where an older snapshot may arrive.
  if (presentedInteractions.size > 8192) {
    const oldest = presentedInteractions.values().next().value
    if (oldest !== undefined) presentedInteractions.delete(oldest)
  }
}
const menuSummary = computed(() => allThreads.value.find((t) => t.id === rowMenu.value) ?? null)
const quickTitle = computed(
  () => allThreads.value.find((t) => t.id === quickThread.value)?.title ?? quickThread.value ?? '待处理会话',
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
  if (permitted('manage')) ids.push('pin', 'manageSession')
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
    case 'manageSession':
      openRowMenu(t.id, event, 'chat')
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
let snapshotGeneration = 0
let refreshing = false,
  rerun = false,
  destroyed = false,
  loadedOnce = false,
  quickFocus: HTMLElement | null = null,
  menuFocus: HTMLElement | null = null

const chatVisible = computed(() => !isMobile.value || mobileChat.value)
const current = computed(() => {
  const data = detail.value
  if (!data || data.id !== selected.value) return null
  const summary = allThreads.value.find((thread) => thread.id === data.id)
  return summary
    ? { ...data, ...summary, ...(selectedCold.value || !summary.needsAttention ? { pending: [] } : {}) }
    : data
})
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
const threadTags = (id: string) => tagsFor(prefs.value, id)
watch(
  () => prefs.value.tags,
  (tags) => {
    if (
      tagFilter.value &&
      tagFilter.value !== 'untagged' &&
      !tags.some((tag) => 'tag:' + tag.id === tagFilter.value)
    )
      tagFilter.value = ''
  },
)
const isUnread = (t: ThreadSummary) =>
  Boolean(t.lastAgentVersion && prefs.value.seen[t.id] !== t.lastAgentVersion)
const project = (cwd: string) => cwd.split('/').filter(Boolean).pop() ?? 'Codex'
const initials = (t: ThreadSummary) => project(t.cwd).slice(0, 2).toUpperCase()
const statusText = (t: ThreadSummary) =>
  t.needsAttention
    ? t.blockingAttention === false
      ? '异步提问'
      : '等待交互'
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
const statusOptions = [
  { id: 'all', label: '全部状态' },
  { id: 'attention', label: '待处理' },
  { id: 'running', label: '运行中' },
  { id: 'unread', label: '未读' },
  { id: 'idle', label: '空闲' },
  { id: 'history', label: '未加载' },
  { id: 'archived', label: '归档' },
  { id: 'pinned', label: '已置顶' },
  { id: 'attached', label: '已连接' },
  { id: 'error', label: '异常 / 未知' },
  { id: 'source-cli', label: '终端来源' },
  { id: 'source-other', label: '其他来源' },
] as const
const directoryEntries = computed(() =>
  directoryGroups(isSavedFilter.value ? [...allThreads.value, ...savedThreads.value] : allThreads.value),
)
const directoryLabels = computed(
  () => new Map(directoryEntries.value.map((directory) => [directory.id, directory.label])),
)
function directoryLabel(cwd: string) {
  return directoryLabels.value.get(directoryId(cwd)) ?? project(cwd)
}
function matchesDirectory(cwd: string) {
  return !directoryFilter.value || directoryId(cwd) === directoryFilter.value
}
watch(directoryEntries, (options) => {
  if (directoryFilter.value && !options.some((directory) => directory.id === directoryFilter.value))
    directoryFilter.value = ''
})
const savedVisible = computed(() => {
  const loaded = new Set(state.value.threads.map((t) => t.id))
  return savedThreads.value
    .filter(
      (t) => !loaded.has(t.id) && matchesDirectory(t.cwd) && matchesTag(prefs.value, t.id, tagFilter.value),
    )
    .sort(compareSessions)
})
const rankById = computed(() => new Map(prefs.value.manualOrder.map((id, index) => [id, index])))
function sessionTime(t: ThreadSummary) {
  return t.lastInputAt ?? (t.status === 'notLoaded' ? (t.recencyAt ?? 0) : 0)
}
// Looking up historical timestamps is lazy, serial and scoped. No transcript
// text is fetched by the browser merely to decorate the session directory.
const messageTimes = new Map<string, Promise<number | null>>()
const resolvedMessageTimes = ref(new Map<string, number>())
function messageTimeKey(thread: ThreadSummary, archived: boolean) {
  return JSON.stringify([thread.id, archived, thread.updatedAt, thread.recencyAt])
}
function sessionMessageTime(thread: ThreadSummary) {
  return thread.lastMessageAt ?? resolvedMessageTimes.value.get(messageTimeKey(thread, isSavedFilter.value))
}
let messageTimeTail = Promise.resolve()
let messageTimeAbort = new AbortController()
function resetMessageTimes() {
  messageTimeAbort.abort()
  messageTimeAbort = new AbortController()
  messageTimes.clear()
  resolvedMessageTimes.value.clear()
  messageTimeTail = Promise.resolve()
}
watch(() => state.value.epoch, resetMessageTimes)
function lookupMessageTime(thread: ThreadSummary, archived = false): Promise<number | null> {
  if (!authenticated.value || !state.value.connected) return Promise.resolve(null)
  const key = messageTimeKey(thread, archived)
  const previous = messageTimes.get(key)
  if (previous) return previous
  const started = authEpoch,
    epoch = state.value.epoch,
    signal = messageTimeAbort.signal
  const job = messageTimeTail.then(async () => {
    if (signal.aborted || started !== authEpoch || epoch !== state.value.epoch || !state.value.connected) {
      if (!signal.aborted && started === authEpoch && epoch === state.value.epoch) messageTimes.delete(key)
      return null
    }
    try {
      const result = await api<import('./api').ApiSchema<'MessageTimeResponse'>>(
        `/api/v1/threads/${encodeURIComponent(thread.id)}/message-time${archived ? '?archived=true' : ''}`,
        undefined,
        signal,
      )
      if (signal.aborted || started !== authEpoch || epoch !== state.value.epoch) return null
      const time = result.lastMessageAt ?? null
      if (time != null && messageTimes.has(key)) resolvedMessageTimes.value.set(key, time)
      return time
    } catch {
      if (!signal.aborted) messageTimes.delete(key)
      return null
    }
  })
  messageTimeTail = job.then(() => {})
  messageTimes.set(key, job)
  if (messageTimes.size > 512) {
    const oldest = messageTimes.keys().next().value!
    messageTimes.delete(oldest)
    resolvedMessageTimes.value.delete(oldest)
  }
  return job
}
function compareSelected(a: ThreadSummary, b: ThreadSummary) {
  return (
    compareThreads(a, b, appearance.value.sessionSort, (t) => t, sessionTime, sessionMessageTime) ||
    a.id.localeCompare(b.id)
  )
}
function compareSessions(a: ThreadSummary, b: ThreadSummary) {
  const attention = Number(b.needsAttention) - Number(a.needsAttention)
  if (attention) return attention
  if (a.needsAttention) return compareSelected(a, b)
  const pinned = Number(isPinned(b.id)) - Number(isPinned(a.id))
  const rank = rankById.value
  const manual =
    appearance.value.sessionSort === 'manual' ? (rank.get(a.id) ?? 2000) - (rank.get(b.id) ?? 2000) : 0
  return pinned || manual || compareSelected(a, b)
}
const filtered = computed(() =>
  allThreads.value
    .filter((t) => {
      const kind = filter.value
      if (kind === 'archived' || !matchesDirectory(t.cwd) || !matchesTag(prefs.value, t.id, tagFilter.value))
        return false
      if (kind === 'attention' && !t.needsAttention) return false
      if (
        (kind === 'history' && t.status !== 'notLoaded') ||
        (kind === 'running' && t.status !== 'active') ||
        (kind === 'idle' && t.status !== 'idle') ||
        (kind === 'unread' && !isUnread(t)) ||
        (kind === 'pinned' && !isPinned(t.id)) ||
        (kind === 'attached' && !t.attached) ||
        (kind === 'error' && !isAbnormal(t.status)) ||
        (kind === 'source-cli' && t.source !== 'cli') ||
        (kind === 'source-other' && !isOtherSource(t.source))
      )
        return false
      return `${t.title} ${t.cwd} ${t.id} ${t.lastMessage?.preview ?? ''} ${directoryLabel(t.cwd)}`
        .toLowerCase()
        .includes(search.value.trim().toLowerCase())
    })
    .sort(compareSessions),
)
const layoutChoiceVisible = computed(
  () => filter.value === 'all' && !search.value.trim() && !directoryFilter.value && !tagFilter.value,
)
const foldableGroups = computed(
  () => layoutChoiceVisible.value && appearance.value.sessionLayout === 'directory',
)
const sections = computed(() =>
  buildSessionSections(
    filtered.value,
    directoryEntries.value,
    foldableGroups.value,
    appearance.value.sessionSort,
    sessionTime,
    sessionMessageTime,
  ),
)
const sessionListScroll = ref<HTMLElement | null>(null)
async function scrollSessionListToTop() {
  // Wait for Vue to finish reordering the rows (and removing the manual-sort
  // control) before resetting the list's own scroll position.
  await nextTick()
  if (sessionListScroll.value) sessionListScroll.value.scrollTop = 0
}
function changeSessionSort(event: Event) {
  const mode = (event.target as HTMLSelectElement).value
  if (mode === 'reset' && permitted('manage')) {
    prefs.value.manualOrder = []
    appearance.value.sessionSort = appearance.value.sessionLayout === 'directory' ? 'directory' : 'recent'
  } else if (isSortMode(mode)) appearance.value.sessionSort = mode
  ;(event.target as HTMLSelectElement).value = appearance.value.sessionSort
  void scrollSessionListToTop()
}
function changeSessionLayout(layout: Appearance['sessionLayout']) {
  if (appearance.value.sessionLayout === layout) return
  appearance.value.sessionLayout = layout
  if (appearance.value.sessionSort === 'recent' || appearance.value.sessionSort === 'directory')
    appearance.value.sessionSort = layout === 'directory' ? 'directory' : 'recent'
  void scrollSessionListToTop()
}
// Directory mode limits ordering to a directory; flat mode can order the
// full visible list within a priority tier. Neither changes the actual cwd.
const reorderEnabled = computed(() => permitted('manage') && filter.value === 'all' && !search.value.trim())
const sessionDrag = ref<{ source: string; pointer: number; target: string | null; after: boolean } | null>(
  null,
)
function sameReorderTier(a: ThreadSummary, b: ThreadSummary) {
  return (
    !a.needsAttention &&
    !b.needsAttention &&
    isPinned(a.id) === isPinned(b.id) &&
    (appearance.value.sessionLayout === 'flat' || directoryId(a.cwd) === directoryId(b.cwd))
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
    ...new Set([...[...allThreads.value].sort(compareSessions).map((t) => t.id), ...prefs.value.manualOrder]),
  ]
  if (order.length > 2000) {
    showToast('手动排序容量已满，请恢复自动排序后重试。')
    return
  }
  order.splice(order.indexOf(source), 1)
  order.splice(order.indexOf(target) + Number(after), 0, source)
  prefs.value.manualOrder = order
  appearance.value.sessionSort = 'manual'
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
watch(
  () => appearance.value.sessionLayout,
  () => {
    sessionDrag.value = null
  },
)
const isCollapsed = (id: string) => foldableGroups.value && prefs.value.collapsed.includes(collapseKey(id))
const allGroupsCollapsed = computed(
  () => sections.value.length > 0 && sections.value.every((group) => isCollapsed(group.id)),
)
function toggleAllGroups() {
  if (!foldableGroups.value) return
  const ids = new Set(sections.value.map((g) => collapseKey(g.id)))
  if (allGroupsCollapsed.value) prefs.value.collapsed = prefs.value.collapsed.filter((id) => !ids.has(id))
  else prefs.value.collapsed = [...new Set([...prefs.value.collapsed, ...ids])]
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
    !linkRecovering.value &&
    !(current.value.blockingAttention ?? current.value.needsAttention) &&
    !selectedCold.value &&
    !sending.value &&
    (current.value.status === 'idle' || (current.value.status === 'active' && current.value.activeTurnId)),
  ),
)
const interrupting = ref(false)
const canInterrupt = computed(() =>
  Boolean(
    !selectedCold.value &&
    current.value?.status === 'active' &&
    current.value.activeTurnId &&
    !current.value.pendingUncertain &&
    permitted('message') &&
    state.value.connected &&
    !linkRecovering.value &&
    !interrupting.value,
  ),
)
const canDraft = computed(() =>
  Boolean(
    permitted('message') &&
    current.value?.canSend &&
    !selectedCold.value &&
    state.value.connected &&
    !linkRecovering.value,
  ),
)
const inputHistory = computed(() =>
  recentInputs(
    [
      ...historyPrefix.value,
      ...(visibleTurns.value.length ? visibleTurns.value : (current.value?.turns ?? [])),
    ],
    currentOutgoing.value.filter((row) => row.acceptedAt && !row.error).map((row) => row.plainText),
  ),
)
async function loadInputHistory(initial: readonly string[], signal: AbortSignal) {
  const id = selected.value,
    generation = transcriptGeneration
  if (!id || !sameTranscript(id, generation)) return [...initial]
  return extendInputs(
    initial,
    historyCursor.value,
    async (cursor, pageSignal) => {
      const page = await api<HistoryPage>(transcriptPath(id, cursor), undefined, pageSignal)
      if (!sameTranscript(id, generation)) throw new Error('会话已变化')
      return page
    },
    signal,
  )
}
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
const libraryPanel = ref<InstanceType<typeof SessionLibrary> | null>(null)
const libraryThreads = computed(() =>
  isSavedFilter.value
    ? savedVisible.value
    : sections.value.flatMap((group) =>
        group.kind === 'folder' && isCollapsed(group.id) ? [] : group.threads,
      ),
)
function libraryRow(id: string) {
  return showLibrary.value
    ? {
        checked: libraryPanel.value?.rowChecked(id) ?? false,
        disabled: libraryPanel.value?.rowDisabled(id) ?? true,
      }
    : undefined
}
function toggleLibraryRow(id: string, checked: boolean) {
  libraryPanel.value?.toggleRow(id, checked)
}

const libraryBusy = ref(false),
  libraryResults = ref<BatchResult[]>([]),
  libraryError = ref('')
let libraryGeneration = 0
function openLibrary() {
  if (libraryBusy.value) return
  if (showLibrary.value) {
    resetLibrary()
    return
  }
  rowMenu.value = null
  libraryResults.value = []
  libraryError.value = ''
  showLibrary.value = true
}
function resetLibrary() {
  libraryGeneration++
  libraryBusy.value = false
  libraryResults.value = []
  libraryError.value = ''
  showLibrary.value = false
}
watch(isSavedFilter, () => {
  if (showLibrary.value && !libraryBusy.value) resetLibrary()
})
async function applyLibrary(ids: string[], action: BatchAction, tagId: string) {
  if (libraryBusy.value || !permitted('manage')) return
  libraryError.value = ''
  const currentIds = new Set(ids)
  const chosen = libraryThreads.value.filter((t) => currentIds.has(t.id))
  if (!chosen.length || chosen.length > MAX_BATCH || chosen.length !== currentIds.size) {
    libraryError.value = '会话范围已变化，请重新选择'
    return
  }
  if (!isLifecycleBatch(action)) {
    try {
      prefs.value = applyBatch(prefs.value, chosen, action, tagId)
      showLibrary.value = false
      showToast('已应用到 ' + chosen.length + ' 个会话')
    } catch (e) {
      libraryError.value = (e as Error).message
    }
    return
  }
  const archived = isSavedFilter.value
  if (
    !state.value.connected ||
    (action === 'delete' && !permitted('delete')) ||
    chosen.some((t) => !lifecycleEligible(t, action, archived))
  ) {
    libraryError.value = '会话状态或权限已变化，请重新选择。'
    return
  }
  const epoch = authEpoch,
    daemon = state.value.epoch,
    generation = ++libraryGeneration
  libraryResults.value = []
  libraryBusy.value = true
  let stop = false
  const valid = () => authEpoch === epoch && state.value.epoch === daemon && libraryGeneration === generation
  try {
    for (const thread of chosen) {
      if (!valid()) return
      const latest = (archived ? savedThreads.value : allThreads.value).find((t) => t.id === thread.id)
      if (
        stop ||
        !state.value.connected ||
        !permitted(action === 'delete' ? 'delete' : 'manage') ||
        !latest ||
        !lifecycleEligible(latest, action, archived)
      ) {
        libraryResults.value.push({
          id: thread.id,
          title: thread.title,
          state: 'skipped',
          message: '状态已变化或此前操作需要核对。',
        })
        continue
      }
      try {
        await changeThread(latest, action, archived)
        if (!valid()) return
        applyLifecycleResult(latest.id, action)
        libraryResults.value.push({ id: thread.id, title: thread.title, state: 'confirmed', message: '' })
      } catch (e) {
        if (!valid()) return
        const result = lifecycleFailure(e)
        libraryResults.value.push({
          id: thread.id,
          title: thread.title,
          state: result.state,
          message: result.message,
        })
        stop = result.stop
      }
    }
    if (valid()) await reconcileLifecycle()
  } finally {
    if (valid()) libraryBusy.value = false
  }
}
function togglePin(id: string) {
  const pinned = isPinned(id)
  prefs.value.pins = pinned ? prefs.value.pins.filter((x) => x !== id) : [id, ...prefs.value.pins]
  closeMenu()
  showToast(pinned ? '已取消置顶' : '已置顶会话')
}
function openTagEditor(thread?: ThreadSummary) {
  if (!permitted('manage')) return
  closeMenu()
  tagError.value = ''
  tagEditor.value = {
    thread: thread?.id,
    title: thread?.title ?? '当前账户标签',
    baseline: tagFingerprint(prefs.value),
  }
}
function changeTagFilter(event: Event) {
  const select = event.target as HTMLSelectElement
  if (select.value === 'manage') {
    select.value = tagFilter.value
    openTagEditor()
  } else tagFilter.value = select.value
  void scrollSessionListToTop()
}
function saveTagEditor(tags: SessionTag[], selected: string[]) {
  const editor = tagEditor.value
  if (!editor || !permitted('manage')) return
  if (editor.baseline !== tagFingerprint(prefs.value)) {
    tagError.value = '标签已由其他设备更新，请关闭后重试。'
    return
  }
  if (editor.thread && ![...allThreads.value, ...savedThreads.value].some((t) => t.id === editor.thread)) {
    tagError.value = '会话范围已变化，请重新选择。'
    return
  }
  try {
    prefs.value = { ...prefs.value, ...editTags(prefs.value, tags, editor.thread, selected) }
    tagEditor.value = null
    showToast('标签已更新')
  } catch (e) {
    tagError.value = (e as Error).message
  }
}
function toggleFold(id: string) {
  const key = collapseKey(id)
  if (prefs.value.collapsed.includes(key))
    prefs.value.collapsed = prefs.value.collapsed.filter((x) => x !== key)
  else prefs.value.collapsed.push(key)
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
      authenticated.value &&
      started === authEpoch &&
      e instanceof ApiError &&
      e.status === 401 &&
      !['/api/v1/auth/login', '/api/v1/auth/pair'].includes(path)
    )
      setLoggedOut()
    throw e
  }
}
async function loadIdentity() {
  let identity = await api<import('./api').ApiSchema<'SessionResponse'>>('/api/v1/auth/session')
  authMode.value = identity.authMode ?? 'token'
  if (authMode.value !== 'token') pairingLogin.value = false
  if (!identity.authenticated && authMode.value === 'ssh') {
    // No password, key or challenge: the server accepts this only via its
    // same-user SSH-protected Unix transport.
    await api('/api/v1/auth/ssh', {})
    identity = await api<import('./api').ApiSchema<'SessionResponse'>>('/api/v1/auth/session')
  }
  accountIdentity.value = identity.authenticated ? identity : null
  mustChangePassword.value = identity.authenticated && !!identity.mustChangePassword
  authenticated.value = identity.authenticated && !mustChangePassword.value
  permissions.value = mustChangePassword.value ? [] : (identity.permissions ?? [])
  setOperationScope(authenticated.value ? (identity.deviceId ?? undefined) : undefined)
}
async function reconnectSSH() {
  if (loginBusy.value || authMode.value !== 'ssh') return
  loginBusy.value = true
  error.value = ''
  try {
    await loadIdentity()
    if (!authenticated.value) throw new Error('SSH 通道身份尚不可用。')
    connect()
    await refresh()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loginBusy.value = false
  }
}
function authExpired() {
  if (authenticated.value) setLoggedOut()
}
function setLoggedOut() {
  mustChangePassword.value = false
  showPasswordChange.value = false
  showAccountProfile.value = false
  accountIdentity.value = null
  resetQuota()
  notificationTarget = null
  authEpoch++
  resetMessageTimes()
  preferenceSync.reset()
  clearOperations()
  permissions.value = []
  showDevices.value = false
  showQueue.value = false
  showOperations.value = false
  resetLibrary()
  showNotifications.value = false
  showWorkspace.value = false
  lifecycleDialog.value = null
  authenticated.value = false
  syncError.value = ''
  linkRecovering.value = false
  authRetryPending = false
  reconnectThread = null
  resetReadConnection()
  showAppearance.value = false
  mobileRailOpen.value = false
  listSearchOpen.value = false
  search.value = ''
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
  directoryFilter.value = ''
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
  scanTransportInterrupted = false
  closeQuick()
  tagEditor.value = null
  tagFilter.value = ''
  presentedInteractions.clear()
  rowMenu.value = null
  socket?.close()
  socket = undefined
  wsOnline.value = false
}
async function login() {
  loginBusy.value = true
  error.value = ''
  let accepted = false
  try {
    await api(
      pairingLogin.value ? '/api/v1/auth/pair' : '/api/v1/auth/login',
      pairingLogin.value
        ? { code: password.value, remember: rememberLogin.value }
        : {
            ...(authMode.value === 'password' ? { username: username.value.trim() } : {}),
            password: password.value,
            remember: rememberLogin.value,
          },
    )
    accepted = true
    password.value = ''
    await loadIdentity()
    connect()
    await refresh()
  } catch (e) {
    if (accepted && isTransportReadError(e)) authRetryPending = true
    else error.value = (e as Error).message
  } finally {
    loginBusy.value = false
  }
}
function openAccountProfile() {
  if (!authenticated.value) return
  if (mobileRailOpen.value) closeMobileRail(false)
  showAccountProfile.value = true
}
function openAccountDevices() {
  showAccountProfile.value = false
  if (permitted('devices')) showDevices.value = true
}
function openPasswordChange() {
  showAccountProfile.value = false
  showDevices.value = false
  showPasswordChange.value = true
}
async function passwordChanged() {
  setLoggedOut()
  authLoading.value = true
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
}
async function logout() {
  try {
    await api('/api/v1/auth/logout', {})
  } finally {
    setLoggedOut()
  }
}
function onReadConnectionLost() {
  linkFailureRevision++
  linkRecovering.value = true
  if (!authenticated.value) {
    if (authLoading.value) authRetryPending = true
    return
  }
  reconnectThread ??= selected.value
  syncError.value = '网络连接异常。'
  state.value = { ...state.value, connected: false }
  scheduleRefresh()
}
function connectionReady() {
  syncError.value = ''
  linkRecovering.value = false
  confirmReadConnection()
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
    if (socket !== s || !authenticated.value) return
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
      if (authenticated.value && !destroyed) {
        clearTimeout(retry)
        retry = window.setTimeout(connect, 2000)
        scheduleRefresh()
      }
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
  // A stream event alone must not clear a failed HTTP read or re-enable writes.
  if (linkRecovering.value) {
    scheduleRefresh()
    return
  }
  if (msg.type === 'state.snapshot' && msg.data?.threads && Array.isArray(msg.data.threads)) {
    // A different generation is reconciled through the HTTP snapshot to clear all dependent caches.
    if (state.value.epoch && state.value.epoch !== msg.epoch) {
      state.value = { ...state.value, connected: false }
      resetLibrary()
      showWorkspace.value = false
      scheduleRefresh()
      return
    }
    if (state.value.epoch === msg.epoch && msg.revision < state.value.revision) return
    if (msg.data.epoch !== msg.epoch || msg.data.revision !== msg.revision) {
      scheduleRefresh()
      return
    }
    state.value = normalizeState(msg.data as WireState)
    scheduleRefresh(true)
    return
  }
  if (state.value.epoch && msg.epoch !== state.value.epoch) {
    state.value = { ...state.value, connected: false }
    resetLibrary()
    showWorkspace.value = false
    scheduleRefresh()
    return
  }
  if (
    msg.type !== 'state.delta' ||
    msg.epoch !== state.value.epoch ||
    msg.baseRevision !== state.value.revision ||
    msg.revision <= state.value.revision ||
    !Array.isArray(msg.data?.threads) ||
    !Array.isArray(msg.data?.removed) ||
    typeof msg.data.connected !== 'boolean' ||
    typeof msg.data.restricted !== 'boolean'
  ) {
    scheduleRefresh()
    return
  }
  const map = new Map(state.value.threads.map((t) => [t.id, t]))
  for (const id of msg.data.removed) map.delete(id)
  for (const t of msg.data.threads) map.set(t.id, normalizeThread(t))
  const order = Array.isArray(msg.data.order) ? msg.data.order : Array.from(map.keys())
  if (
    order.length !== map.size ||
    new Set(order).size !== map.size ||
    order.some((id: string) => !map.has(id))
  ) {
    scheduleRefresh()
    return
  }
  state.value = {
    ...state.value,
    revision: msg.revision,
    connected: msg.data.connected,
    restricted: msg.data.restricted,
    usageRevision: msg.data.usageRevision,
    preferencesRevision: msg.data.preferencesRevision,
    catalogRevision: msg.data.catalogRevision ?? 0,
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
  const generationAtStart = snapshotGeneration
  let stateConfirmed = false
  let healthy = false
  let healthyRevision = linkFailureRevision
  let readingThread: string | null = null
  try {
    let next =
      skipState && !linkRecovering.value ? state.value : normalizeState(await api<WireState>('/api/v1/state'))
    healthyRevision = linkFailureRevision
    if (next.epoch === state.value.epoch && next.revision < state.value.revision) next = state.value
    if (!authenticated.value || authEpoch !== epoch || generationAtStart !== snapshotGeneration) return
    if (state.value.epoch && next.epoch && state.value.epoch !== next.epoch) {
      reconnectThread ??= selected.value
      resetQuota()
      resetTranscript()
      resetLibrary()
      showWorkspace.value = false
      lifecycleDialog.value = null
      closeQuick()
      tagEditor.value = null
      tagFilter.value = ''
      closeMenu()
      showQueue.value = false
      showInfo.value = false
      showShortcuts.value = false
      showNotifications.value = false
      directoryFilter.value = ''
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
      if (!promptScope.value) templates.value = []
      readingOverrides.value = {}
      imageDrafts.value = {}
      if (isSavedFilter.value) void loadSaved(true)
    }
    if (next.connected) await preferenceSync.pull(next.preferencesRevision ?? 0)
    if (authEpoch !== epoch || generationAtStart !== snapshotGeneration) return
    if (next.epoch === state.value.epoch && next.revision < state.value.revision) next = state.value
    seedUnread(next.threads)
    const recovered = next.connected && (!state.value.connected || linkRecovering.value || !!syncError.value)
    state.value = next
    stateConfirmed = true
    if (next.connected) {
      if (historyReadInterrupted) {
        historyError.value = ''
        historyReadInterrupted = false
      }
      if (recovered && catalogSearchError.value && search.value.trim() && !isSavedFilter.value)
        void catalog.search(search.value)
      const key = directoryRevision.value
      if (recovered || key !== catalogLiveKey) {
        catalogLiveKey = key
        void catalog.reload(true)
        if (isSavedFilter.value) void loadSaved(true)
      } else catalog.ensure()
    }
    const knownIds = new Set(allThreads.value.map((t) => t.id))
    // Restore only an ID proven by the new authorized directory; old detail
    // and account-scoped caches have already been cleared on epoch change.
    if (next.connected && reconnectThread && knownIds.has(reconnectThread)) {
      if (!selected.value) {
        selected.value = reconnectThread
        mobileChat.value = true
        goBottom()
      }
      reconnectThread = null
    }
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
      if (cold && current.value?.status === 'notLoaded' && historyReady.value && knownIds.has(id)) {
        healthy = next.connected
        return
      }
      readingThread = id
      const generation = transcriptGeneration
      const data = normalizeDetail(
        await api<WireDetail>(
          `/api/v1/threads/${encodeURIComponent(id)}?itemLimit=${TRANSCRIPT_PAGE_SIZE}&view=messages`,
          undefined,
          transcriptAbort.signal,
        ),
      )
      if (
        sameTranscript(id, generation) &&
        authEpoch === epoch &&
        state.value.epoch === next.epoch &&
        generationAtStart === snapshotGeneration
      ) {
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
    healthy = next.connected && !historyReadInterrupted
  } catch (e) {
    if (
      authenticated.value &&
      authEpoch === epoch &&
      generationAtStart === snapshotGeneration &&
      (e as Error).name !== 'AbortError'
    ) {
      if (
        stateConfirmed &&
        readingThread &&
        selected.value === readingThread &&
        e instanceof ApiError &&
        e.status === 404
      ) {
        catalog.remove(readingThread)
        selected.value = null
        detail.value = null
        resetTranscript()
        showToast('会话已不在当前可访问目录。')
        void catalog.reload(true)
        return
      }
      syncError.value = (e as Error).message
      if (!stateConfirmed || isTransportReadError(e)) state.value = { ...state.value, connected: false }
    }
  } finally {
    if (
      healthy &&
      healthyRevision === linkFailureRevision &&
      authenticated.value &&
      authEpoch === epoch &&
      generationAtStart === snapshotGeneration
    )
      connectionReady()
    refreshing = false
    if (rerun || generationAtStart !== snapshotGeneration) {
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
  scanTransportInterrupted = false
  scanNotice.value = '正在扫描活动与已保存会话…'
  try {
    const result = await api<import('./api').ApiSchema<'ScanResponse'>>('/api/v1/threads/scan', {})
    await refresh()
    await catalog.reload()
    if (catalogError.value) throw new Error('活动会话已扫描，历史目录读取失败：' + catalogError.value)
    scanNotice.value = ''
    showToast(result.unreadable ? '扫描完成，部分会话暂不可读' : '扫描完成')
  } catch (e) {
    scanFailed.value = true
    scanTransportInterrupted = e instanceof ApiError && !e.operationId && (e.status === 0 || e.status >= 500)
    scanNotice.value = scanTransportInterrupted ? '网络连接异常，正在自动同步目录…' : (e as Error).message
    if (scanTransportInterrupted) reportReadConnectionLoss()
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
    const page = await api<import('./api').ApiSchema<'SavedPage'>>(
      `/api/v1/threads?kind=archived&${params.toString()}`,
    )
    if (savedEpoch !== epoch || !isSavedFilter.value) return
    const rows = new Map(savedThreads.value.map((t) => [t.id, t]))
    for (const thread of page.threads) rows.set(thread.id, normalizeThread(thread))
    savedThreads.value = [...rows.values()]
    savedCursor.value = page.nextCursor ?? null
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
    const result = await api<import('./api').ApiSchema<'ResumeResponse'>>(
      `/api/v1/threads/${encodeURIComponent(id)}/resume`,
      {},
    )
    if (epoch !== authEpoch || generation !== draftGeneration) return
    if (result.thread.id !== id || result.resourceId !== id)
      throw new Error('恢复后的会话 ID 不匹配，请重新扫描')
    if (!state.value.threads.some((t) => t.id === id))
      state.value.threads.push(normalizeThread(result.thread))
    savedThreads.value = savedThreads.value.filter((t) => t.id !== id)
    delete prefs.value.tagAssignments[id]
    prefs.value.hidden = prefs.value.hidden.filter((x) => x !== id)
    prefs.value.collapsed = prefs.value.collapsed.filter(
      (x) => x !== collapseKey(directoryId(result.thread.cwd)),
    )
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
  reconnectThread = null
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
  reconnectThread = null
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
async function createdThread(id: string) {
  showWorkspace.value = false
  selectFilter('all', true)
  // A concurrent stream refresh may still be processing the creation event.
  // Retain the intended selection until the confirmed thread appears in the snapshot.
  notificationTarget = id
  await refresh()
  void catalog.reload(true)
  if (state.value.threads.some((t) => t.id === id)) await selectThread(id)
  showToast('会话已创建，请输入消息')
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
async function send(template?: string) {
  const t = current.value,
    text = (template ?? draft.value).trim()
  const priorDraft = template ?? draft.value,
    images = template === undefined ? draftImages.value : [],
    epoch = draftGeneration
  if (!t || !canSend.value || !text || sending.value) return
  if (Object.values(outgoing.value).reduce((count, items) => count + items.length, 0) >= 100) {
    error.value = '待同步消息过多，请刷新核对。'
    return
  }
  const id = t.id
  const path = `/api/v1/threads/${encodeURIComponent(id)}/messages`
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
  if (template === undefined) {
    drafts.value[id] = ''
    delete imageDrafts.value[id]
  }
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
    const canRestore = template === undefined && !drafts.value[id] && !imageDrafts.value[id]?.length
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
    await api(
      `/api/v1/threads/${encodeURIComponent(id)}/interactions/${encodeURIComponent(key)}/responses`,
      response,
    )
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
  if (!canInterrupt.value || !t?.activeTurnId || !window.confirm('确认中断当前正在执行的任务？')) return
  interrupting.value = true
  error.value = ''
  try {
    await api(`/api/v1/threads/${encodeURIComponent(t.id)}/interrupt`, { expectedTurnId: t.activeTurnId })
    scheduleRefresh()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    interrupting.value = false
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
function maybeOpenInteractionPopup() {
  if (!appearance.value.autoInteractionPopup) {
    presentedInteractions.clear()
    if (quickAutomatic.value) closeQuick()
    return
  }
  if (!authenticated.value || !state.value.connected || linkRecovering.value || !permitted('approve')) return
  // Do not replace another dialog, open a second approval, or act in a background tab.
  if (quickThread.value || answering.value || document.visibilityState !== 'visible') return
  if (
    Array.from(document.querySelectorAll<HTMLElement>('.modal-scrim, .rail-drawer')).some(
      (element) => element.getClientRects().length,
    )
  )
    return
  const candidates = state.value.threads.filter(
    (thread) =>
      thread.needsAttention &&
      thread.pendingKeys?.some((key) => !presentedInteractions.has(interactionKey(thread.id, key))),
  )
  const candidate =
    candidates.find((t) => t.blockingAttention !== false) ??
    candidates.find((t) => t.id === selected.value) ??
    candidates[0]
  if (!candidate) return
  for (const key of candidate.pendingKeys ?? []) markInteractionPresented(candidate.id, key)
  void openQuick(candidate.id, undefined, true)
}
function rememberQuickFocus(event: FocusEvent) {
  const previous = event.relatedTarget
  if (previous instanceof HTMLElement && !quickDialogElement.value?.contains(previous)) quickFocus = previous
}
// Let native click focus settle before moving focus into a manually opened
// panel. A refresh or automatic notification never initiates this request.
function scheduleQuickFocus(id: string) {
  const request = quickFocusRequest
  if (!request || request.id !== id) return
  cancelAnimationFrame(quickFocusFrame)
  quickFocusFrame = requestAnimationFrame(() => {
    if (quickFocusRequest !== request || quickThread.value !== id || quickAutomatic.value) return
    const dialog = quickDialogElement.value
    if (!dialog) return
    const active = document.activeElement
    if (
      active &&
      active !== document.body &&
      active !== request.origin &&
      active !== request.previous &&
      !dialog.contains(active)
    ) {
      quickFocusRequest = null
      return
    }
    if (quickLoading.value || !quickPending.value.length) dialog.focus({ preventScroll: true })
    else {
      focusPendingAction(dialog)
      quickFocusRequest = null
    }
  })
}
async function openQuick(id: string, event?: MouseEvent, automatic = false) {
  if (answering.value && quickThread.value !== id) return
  if (!automatic) {
    const previous = document.activeElement
    quickFocus =
      (event?.currentTarget as HTMLElement | null) ?? (previous instanceof HTMLElement ? previous : null)
    quickFocusRequest = { id, origin: quickFocus, previous }
    rowMenu.value = null
    if (quickThread.value === id) {
      quickAutomatic.value = false
      await nextTick()
      await quickPanel.value?.expand(false)
      scheduleQuickFocus(id)
      return
    }
  } else {
    quickFocus = null
    quickFocusRequest = null
  }
  quickAutomatic.value = automatic
  quickThread.value = id
  quickPending.value = []
  quickNeedsAttention.value = true
  quickError.value = ''
  quickLoading.value = true
  if (!automatic) {
    await nextTick()
    if (quickThread.value !== id) return
    scheduleQuickFocus(id)
  }
  await refreshQuick()
  if (quickThread.value !== id) return
  quickLoading.value = false
  await nextTick()
  scheduleQuickFocus(id)
}
let quickReadSeq = 0
async function refreshQuick() {
  const seq = ++quickReadSeq
  const id = quickThread.value
  if (!id) return
  try {
    const result = await api<{ pending: Pending[]; needsAttention: boolean }>(
      `/api/v1/threads/${encodeURIComponent(id)}/interactions`,
    )
    if (quickThread.value !== id || seq !== quickReadSeq) return
    quickPending.value = result.pending
    for (const pending of result.pending) markInteractionPresented(id, pending.key)
    quickNeedsAttention.value = result.needsAttention
    quickError.value = ''
    if (!quickLoading.value && result.pending.length) {
      await nextTick()
      const dialog = quickDialogElement.value
      if (quickThread.value === id && seq === quickReadSeq) {
        if (quickFocusRequest) scheduleQuickFocus(id)
        else if (dialog && dialog === document.activeElement) focusPendingAction(dialog)
      }
    }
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
  quickFocusRequest = null
  cancelAnimationFrame(quickFocusFrame)
  const target = quickFocus
  const restore = !!quickDialogElement.value?.contains(document.activeElement)
  quickThread.value = null
  quickPending.value = []
  quickError.value = ''
  quickLoading.value = false
  quickAutomatic.value = false
  quickFocus = null
  if (restore)
    void nextTick(() => {
      if (
        !quickThread.value &&
        target?.isConnected &&
        (document.activeElement === document.body || document.activeElement === target)
      )
        target.focus({ preventScroll: true })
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
function applyLifecycleResult(id: string, action: LifecycleAction) {
  snapshotGeneration++
  if (['archive', 'delete', 'unarchive'].includes(action)) {
    catalog.remove(id)
    savedEpoch++
    savedThreads.value = savedThreads.value.filter((t) => t.id !== id)
    savedLoading.value = false
    state.value = { ...state.value, threads: state.value.threads.filter((t) => t.id !== id) }
    if (selected.value === id) {
      selected.value = null
      detail.value = null
      resetTranscript()
    }
  }
  if (action === 'delete') {
    delete prefs.value.seen[id]
    prefs.value.pins = prefs.value.pins.filter((x) => x !== id)
    prefs.value.manualOrder = prefs.value.manualOrder.filter((x) => x !== id)
    delete prefs.value.tagAssignments[id]
    prefs.value.hidden = prefs.value.hidden.filter((x) => x !== id)
    delete drafts.value[id]
    delete imageDrafts.value[id]
    delete readingOverrides.value[id]
    delete outgoing.value[id]
    fallbackClaims.delete(id)
  }
}
async function reconcileLifecycle() {
  await refresh()
  if (isSavedFilter.value) await loadSaved(true)
  await catalog.reload(true)
}
async function lifecycleDone() {
  const operation = lifecycleDialog.value
  lifecycleDialog.value = null
  if (operation) applyLifecycleResult(operation.thread.id, operation.action)
  showToast('操作已由后台确认')
  await reconcileLifecycle()
}
async function copyResume(id: string) {
  try {
    const command = terminalResumeCommand(id)
    const ok = await copyText(command)
    closeMenu()
    if (ok) showToast('已复制终端恢复命令')
    else window.prompt('浏览器限制剪贴板，请手动复制恢复命令：', command)
  } catch (e) {
    showToast(e instanceof Error ? e.message : '复制失败')
  }
}
function openRowMenu(id: string, event: MouseEvent, source: 'list' | 'chat' = 'list') {
  if (rowMenu.value === id && menuSource.value === source) {
    closeMenu()
    return
  }
  menuFocus = event.currentTarget as HTMLElement
  menuSource.value = source
  rowMenu.value = id
  void nextTick(() =>
    document.querySelector<HTMLElement>('.session-menu-dialog .menu-action')?.focus({ preventScroll: true }),
  )
}
function showMenuDetails() {
  if (rowMenu.value !== current.value?.id) return
  closeMenu()
  showInfo.value = true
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
  } else if (showLibrary.value && document.activeElement?.closest('.sessions')) {
    if (!libraryBusy.value) resetLibrary()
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
  } else if (showAccountProfile.value) {
    showAccountProfile.value = false
    event.preventDefault()
  } else if (showAppearance.value) {
    showAppearance.value = false
    event.preventDefault()
  } else if (showDevices.value) {
    showDevices.value = false
    event.preventDefault()
  } else if (quickThread.value && quickDialogElement.value?.contains(document.activeElement)) {
    closeQuick()
    event.preventDefault()
  } else if (rowMenu.value) {
    closeMenu()
    event.preventDefault()
  } else if (
    listSearchVisible.value &&
    (!isMobile.value || !mobileChat.value) &&
    document.activeElement?.closest('.sessions')
  ) {
    closeListSearch()
    event.preventDefault()
  } else if (
    chatVisible.value &&
    !messageSearchOpen.value &&
    canInterrupt.value &&
    interruptShortcut(event, '.chat')
  ) {
    event.preventDefault()
    void interrupt()
  }
}
// On mobile the on-screen keyboard can shrink AND pan the visual viewport
// without resizing the layout viewport. Anchor the workspace to both values.
let viewportFrame: number | undefined
let viewportTimers: number[] = []
function updateViewport() {
  const viewport = window.visualViewport
  const root = document.documentElement
  const normal = isMobile.value && viewport && Math.abs(viewport.scale - 1) < 0.01 && viewport.height > 0
  if (normal && viewport) {
    const height = `${Math.round(viewport.height)}px`
    const top = `${Math.max(0, Math.round(viewport.offsetTop))}px`
    if (root.style.getPropertyValue('--app-height') !== height) root.style.setProperty('--app-height', height)
    if (root.style.getPropertyValue('--app-top') !== top) root.style.setProperty('--app-top', top)
  } else {
    root.style.removeProperty('--app-height')
    root.style.removeProperty('--app-top')
  }
  // Only lock the authenticated workspace. Login screens remain scrollable,
  // and deliberate pinch zoom always retains native browser behavior.
  root.classList.toggle('rc-mobile-viewport', Boolean(normal && authenticated.value && !authLoading.value))
}
function cancelViewportSettling() {
  if (viewportFrame !== undefined) window.cancelAnimationFrame(viewportFrame)
  viewportFrame = undefined
  for (const timer of viewportTimers) clearTimeout(timer)
  viewportTimers = []
}
function settleComposerViewport(event?: FocusEvent) {
  if (
    !isMobile.value ||
    (event &&
      !(
        event.target instanceof HTMLElement &&
        event.target.matches('.composer textarea, .template-dialog textarea')
      ))
  )
    return
  cancelViewportSettling()
  updateViewport()
  viewportFrame = window.requestAnimationFrame(() => {
    viewportFrame = undefined
    updateViewport()
  })
  // Safari sometimes publishes the final offset after the focus event and
  // keyboard animation. Recheck briefly without forcing page or chat scroll.
  viewportTimers = [80, 180, 350, 550].map((delay) => window.setTimeout(updateViewport, delay))
}
watch([authenticated, authLoading, isMobile], updateViewport, { flush: 'post' })
function resize() {
  const mobile = window.innerWidth <= 760
  isMobile.value = mobile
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
watch([catalogLoading, catalogError, () => state.value.connected], ([loading, failure, connected]) => {
  if (scanTransportInterrupted && connected && !loading && !failure) {
    scanTransportInterrupted = false
    scanFailed.value = false
    scanNotice.value = ''
  }
})
watch(selectedCold, (cold) => {
  if (cold) showQueue.value = false
})
watch(
  [
    state,
    authenticated,
    linkRecovering,
    quickThread,
    answering,
    showAppearance,
    mobileRailOpen,
    () => appearance.value.autoInteractionPopup,
  ],
  maybeOpenInteractionPopup,
  { flush: 'post' },
)
watch([() => current.value?.pending[0]?.key, mobileChat], async ([key]) => {
  if (!key || quickThread.value || appearance.value.autoInteractionPopup) return
  await nextTick()
  const el = document.activeElement
  if (el?.matches('input,textarea:not(:disabled),.request-card button')) return
  const target = document.querySelector<HTMLElement>(
    '.chat .request-card .option-list:not([tabindex="-1"]),.chat .request-card .question input:not(:disabled)',
  )
  if (target && target.getClientRects().length) target.focus({ preventScroll: true })
})
async function checkInitialIdentity() {
  if (identityChecking || loginBusy.value || destroyed) return
  identityChecking = true
  try {
    await loadIdentity()
    authRetryPending = false
    if (authenticated.value) {
      connect()
      await refresh()
    } else connectionReady()
  } catch (e) {
    authRetryPending = isTransportReadError(e)
    if (!authRetryPending) error.value = (e as Error).message
  } finally {
    identityChecking = false
    authLoading.value = false
  }
}
function networkOnline() {
  if (authenticated.value) {
    connect()
    scheduleRefresh()
  } else if (authRetryPending) void checkInitialIdentity()
}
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
  window.visualViewport?.addEventListener('scroll', updateViewport)
  document.addEventListener('focusin', settleComposerViewport)
  document.addEventListener('focusout', settleComposerViewport)
  updateViewport()
  document.addEventListener('visibilitychange', visibility)
  document.addEventListener('keydown', escapeKey)
  window.addEventListener(AUTH_EXPIRED, authExpired)
  window.addEventListener(READ_CONNECTION_LOST, onReadConnectionLost)
  window.addEventListener('online', networkOnline)
  void checkInitialIdentity()
  poll = window.setInterval(networkOnline, 5000)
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
  cancelAnimationFrame(quickFocusFrame)
  window.removeEventListener('resize', resize)
  window.visualViewport?.removeEventListener('resize', updateViewport)
  window.visualViewport?.removeEventListener('scroll', updateViewport)
  document.removeEventListener('focusin', settleComposerViewport)
  document.removeEventListener('focusout', settleComposerViewport)
  cancelViewportSettling()
  document.documentElement.style.removeProperty('--app-height')
  document.documentElement.style.removeProperty('--app-top')
  document.documentElement.classList.remove('rc-mobile-viewport')
  document.removeEventListener('visibilitychange', visibility)
  document.removeEventListener('keydown', escapeKey)
  window.removeEventListener(AUTH_EXPIRED, authExpired)
  window.removeEventListener(READ_CONNECTION_LOST, onReadConnectionLost)
  window.removeEventListener('online', networkOnline)
})
function togglePairing() {
  if (authMode.value !== 'token') return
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
function closeListSearch() {
  search.value = ''
  listSearchOpen.value = false
  void nextTick(() => listSearchTrigger.value?.focus({ preventScroll: true }))
}
function toggleListSearch() {
  if (listSearchVisible.value) closeListSearch()
  else {
    listSearchOpen.value = true
    void nextTick(() => listSearchInput.value?.focus({ preventScroll: true }))
  }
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
    case 'create':
      if (permitted('manage') && !state.value.restricted && state.value.connected && !linkRecovering.value)
        showWorkspace.value = true
      break
    case 'devices':
      if (permitted('devices')) showDevices.value = true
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
  }
}
function showAttention() {
  selectFilter('attention', true)
  backToList()
}
function selectFilter(value: typeof filter.value, resetScope = false) {
  if (libraryBusy.value) return
  if (resetScope) {
    directoryFilter.value = ''
    tagFilter.value = ''
    search.value = ''
    listSearchOpen.value = false
  }
  filter.value = value
  rowMenu.value = null
}
function changeStatusFilter(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  const option = statusOptions.find((item) => item.id === value)
  if (option) selectFilter(option.id)
}
watch(directoryFilter, () => {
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
    <p class="muted" role="status">{{ linkRecovering ? '连接异常，正在自动重连…' : '正在连接 Codex RC…' }}</p>
  </div>
  <div v-else-if="mustChangePassword" class="login-shell">
    <section class="login-card">
      <h1>设置新密码</h1>
      <PasswordChangeForm
        endpoint="/api/v1/auth/password"
        :initial="true"
        @changed="passwordChanged"
        @logout="logout"
        @expired="setLoggedOut"
      />
    </section>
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
      <p v-if="linkRecovering" class="muted" role="status">连接异常，正在自动重连…</p>
      <div v-if="authMode === 'ssh'" class="ssh-reconnect">
        <p class="muted">
          此服务仅接受 SSH 私有通道。Linux 身份由 SSH 完成认证，无需网页登录口令、配对码或密钥上传。
        </p>
        <button class="primary" :disabled="loginBusy" @click="reconnectSSH">
          {{ loginBusy ? '正在连接…' : '重新连接工作台' }}
        </button>
        <p class="muted small">结束 SSH 隧道即可断开访问。</p>
      </div>
      <form v-else @submit.prevent="login">
        <template v-if="authMode === 'password'">
          <label for="local-username">用户名</label>
          <input
            id="local-username"
            v-model.trim="username"
            autocomplete="username"
            maxlength="40"
            required
          />
        </template>
        <label for="password">{{
          authMode === 'password' ? '密码' : pairingLogin ? '一次性配对码' : '访问口令'
        }}</label><input
          id="password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          :placeholder="authMode === 'password' ? '输入密码' : pairingLogin ? '输入配对码' : '输入访问口令'"
          required
        /><RememberLogin v-model="rememberLogin" />
        <button
          class="primary"
          :disabled="loginBusy || !password || (authMode === 'password' && !username.trim())"
        >
          {{ loginBusy ? '登录中…' : '进入工作台' }}
        </button>
      </form>
      <button v-if="authMode === 'token'" class="outline" @click="togglePairing">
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
      :mobile="isMobile"
      :attention-count="attentionCount"
      :connected="state.connected && !linkRecovering"
      :recovering="linkRecovering"
      :can-create="permitted('manage') && !state.restricted"
      :can-devices="permitted('devices')"
      :restricted="state.restricted"
      :preference-notice="preferenceSync.notice.value"
      :attention-active="filter === 'attention'"
      @toggle="toggleRail"
      @action="railAction"
    >
      <template #account>
        <AccountMenu
          :name="accountName"
          :role-label="accountRole"
          variant="rail"
          :expanded="isMobile ? mobileRailOpen : appearance.railExpanded"
          @profile="openAccountProfile"
          @logout="logout"
        />
      </template>
    </ToolRail>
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
          <h2>
            {{
              filter === 'attention'
                ? '待处理中心'
                : filter === 'archived'
                  ? '归档会话'
                  : filter === 'history'
                    ? '未加载会话'
                    : '会话'
            }}
          </h2>
          <span v-if="isMobile" class="mobile-list-status" role="status" :title="connectionText">
            <span
              class="status-light"
              :class="{ online: state.connected && !linkRecovering, waiting: linkRecovering }"
            ></span>
            <span>{{ linkRecovering ? '重连中' : state.connected ? '已连接' : '未连接' }}</span>
          </span>
        </div>
        <button
          ref="listSearchTrigger"
          type="button"
          class="outline list-search-toggle"
          :class="{ active: listSearchVisible }"
          :aria-expanded="listSearchVisible"
          :aria-label="listSearchVisible ? '关闭会话搜索' : '搜索会话'"
          :title="listSearchVisible ? '关闭会话搜索' : '搜索会话'"
          @click="toggleListSearch"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <template v-if="!listSearchVisible">
              <circle cx="10.5" cy="10.5" r="6.5" />
              <path d="m15.5 15.5 4.5 4.5" stroke-linecap="round" />
            </template>
            <path v-else d="m6 6 12 12M18 6 6 18" stroke-linecap="round" />
          </svg>
        </button>
        <button
          class="scan-button"
          :title="isSavedFilter ? '刷新历史会话' : '扫描当前用户的活动及已保存会话'"
          :aria-label="
            isSavedFilter ? (savedLoading ? '加载中' : '刷新历史') : scanBusy ? '扫描中' : '扫描会话'
          "
          :disabled="scanBusy || savedLoading || !state.connected"
          @click="scan"
        >
          <span :class="{ spinning: scanBusy || savedLoading }" aria-hidden="true">↻</span>
        </button>
        <AccountMenu
          v-if="isMobile && !mobileRailOpen"
          :name="accountName"
          :role-label="accountRole"
          variant="header"
          @profile="openAccountProfile"
          @logout="logout"
        />
      </header>
      <p
        v-if="!isMobile && (state.restricted || preferenceSync.notice.value)"
        class="list-scope-notice muted small"
        role="status"
      >
        <span v-if="state.restricted">测试范围</span>
        <span v-if="preferenceSync.notice.value">{{ preferenceSync.notice.value }}</span>
      </p>
      <div v-if="listSearchVisible" class="search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <circle cx="10" cy="10" r="6" />
          <path d="m15 15 5 5" /></svg
        ><input
          ref="listSearchInput"
          v-model="search"
          :placeholder="isSavedFilter ? '搜索历史标题或会话 ID' : '搜索会话、工作目录或消息'"
          aria-label="搜索会话"
        /><button v-if="search" title="清空搜索" @click="search = ''">×</button>
      </div>
      <p
        v-if="scanNotice && !isSavedFilter && scanFailed"
        class="scan-notice"
        :class="{ failed: scanFailed }"
        role="status"
      >
        {{ scanNotice }}<button title="关闭提示" @click="scanNotice = ''">×</button>
      </p>
      <div class="session-filters" role="group" aria-label="会话筛选">
        <select
          aria-label="按状态筛选"
          :disabled="libraryBusy"
          :value="filter"
          :class="{ 'filter-selected': filter !== 'all' }"
          @change="changeStatusFilter"
        >
          <option v-for="option in statusOptions" :key="option.id" :value="option.id">
            {{ option.label }}
          </option>
        </select>
        <select
          aria-label="按工作目录筛选"
          :title="directoryLabels.get(directoryFilter) ?? '全部目录'"
          v-model="directoryFilter"
          :class="{ 'filter-selected': !!directoryFilter }"
        >
          <option value="">全部目录</option>
          <option v-for="group in directoryEntries" :key="group.id" :value="group.id" :title="group.path">
            {{ group.label }}
          </option>
        </select>
        <select
          aria-label="按标签筛选"
          :value="tagFilter"
          :class="{ 'filter-selected': !!tagFilter }"
          @change="changeTagFilter"
        >
          <option value="">全部标签</option>
          <option value="untagged">无标签</option>
          <option v-for="tag in prefs.tags" :key="tag.id" :value="'tag:' + tag.id">{{ tag.label }}</option>
          <option v-if="permitted('manage')" value="manage">管理标签…</option>
        </select>
      </div>
      <div class="list-meta group-toolbar">
        <span v-if="isSavedFilter && !isMobile">{{
          filter === 'archived' ? '已归档' : '已保存 · 未加载'
        }}</span>
        <div class="list-actions" role="group" aria-label="会话整理操作">
          <button
            v-if="permitted('manage')"
            class="group-add"
            :class="{ 'batch-mode-active': showLibrary }"
            :aria-pressed="showLibrary"
            :aria-label="showLibrary ? '关闭批量管理' : '批量管理'"
            :disabled="libraryBusy"
            @click="openLibrary"
          >
            {{ showLibrary ? '退出批量' : '批量管理' }}
          </button>
          <div v-if="layoutChoiceVisible" class="session-view-toggle" role="group" aria-label="会话显示方式">
            <button
              type="button"
              :aria-pressed="appearance.sessionLayout === 'flat'"
              title="不分组，平铺全部会话"
              @click="changeSessionLayout('flat')"
            >
              不分组
            </button>
            <button
              type="button"
              :aria-pressed="appearance.sessionLayout === 'directory'"
              title="按工作目录显示"
              @click="changeSessionLayout('directory')"
            >
              按目录
            </button>
          </div>
          <select
            class="session-sort"
            aria-label="会话排序"
            :value="appearance.sessionSort"
            @change="changeSessionSort"
          >
            <option v-for="option in SORT_OPTIONS" :key="option.id" :value="option.id">
              {{ option.label }}
            </option>
            <option v-if="prefs.manualOrder.length && permitted('manage')" value="reset">恢复自动排序</option>
          </select>
          <button
            v-if="foldableGroups && sections.length"
            class="outline fold-all"
            :title="allGroupsCollapsed ? '展开全部目录' : '折叠全部目录'"
            :aria-label="allGroupsCollapsed ? '展开全部目录' : '折叠全部目录'"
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
      <SessionLibrary
        v-if="showLibrary"
        ref="libraryPanel"
        :threads="libraryThreads"
        :tags="prefs.tags"
        :archived="isSavedFilter"
        :connected="state.connected"
        :can-delete="permitted('delete')"
        :busy="libraryBusy"
        :results="libraryResults"
        :error="libraryError"
        @apply="applyLibrary"
      />
      <div v-if="isSavedFilter" class="thread-list saved-list">
        <p class="saved-intro">已归档的会话可以取消归档或永久删除。取消归档不会自动开始任务。</p>
        <p v-if="directoryFilter && savedCursor" class="muted small saved-group-notice">
          目录筛选基于当前归档页，可继续加载更多。
        </p>
        <p v-if="savedError" class="saved-error" role="alert">{{ savedError }}</p>
        <div v-for="t in savedVisible" :key="t.id" class="saved-entry" :data-saved-thread-id="t.id">
          <div class="saved-heading" :class="{ 'batch-selected': libraryRow(t.id)?.checked }">
            <label v-if="showLibrary" class="batch-row-check">
              <input
                type="checkbox"
                :aria-label="'选择会话 ' + t.title"
                :checked="libraryRow(t.id)?.checked"
                :disabled="libraryRow(t.id)?.disabled"
                @change="toggleLibraryRow(t.id, ($event.target as HTMLInputElement).checked)"
              />
            </label>
            <span class="avatar saved-avatar">{{ initials(t) }}</span>
            <div class="saved-text">
              <strong class="session-title-line" :title="t.title"
                ><span class="session-title-text">{{ t.title }}</span>
                <TagDots :tags="threadTags(t.id)" /></strong
              ><small :title="t.cwd"
                >{{ project(t.cwd) }} ·
                <SessionClock
                  :thread="t"
                  :ready="state.connected"
                  :scope="state.epoch ?? ''"
                  :archived="filter === 'archived'"
                  :lookup="lookupMessageTime" /></small
              ><span class="saved-state">已归档</span>
            </div>
          </div>
          <div v-if="!showLibrary" class="saved-actions">
            <button class="outline saved-copy" @click="copyThreadId(t.id)">复制 ID</button>
            <button v-if="permitted('manage')" class="outline" @click="openTagEditor(t)">标签</button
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
      <div v-else ref="sessionListScroll" class="thread-list" @click.self="rowMenu = null">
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
            :path="group.path"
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
              :batch="libraryRow(t.id)"
              @batch-toggle="toggleLibraryRow(t.id, $event)"
              :pinned="isPinned(t.id)"
              :tags="threadTags(t.id)"
              :unread="isUnread(t)"
              :initials="initials(t)"
              :project="directoryLabel(t.cwd)"
              :status-text="statusText(t)"
              :clock-ready="state.connected"
              :clock-scope="state.epoch ?? ''"
              :lookup-time="lookupMessageTime"
              :menu-open="rowMenu === t.id && menuSource === 'list'"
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
            ['all', 'history', 'unread', 'pinned', 'source-cli', 'source-other'].includes(filter)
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
            ><button
              v-if="appearance.autoInteractionPopup && !selectedCold && current.needsAttention"
              type="button"
              class="header-interaction-link"
              title="查看待处理交互"
              aria-label="查看待处理交互"
              @click="openQuick(current.id, $event)"
            >
              {{ statusText(current) }}
            </button>
            <span v-else>{{ statusText(current) }}</span><span class="divider">·</span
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
          ><button
            v-if="current"
            class="header-more"
            title="当前会话更多操作"
            aria-label="当前会话更多操作"
            aria-haspopup="dialog"
            :aria-expanded="rowMenu === current.id && menuSource === 'chat'"
            @click="openRowMenu(current.id, $event, 'chat')"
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
          <span>会话标签</span
          ><strong
            ><TagDots :tags="threadTags(current.id)" full /><span v-if="!threadTags(current.id).length"
              >无标签</span
            ></strong
          >
        </div>
        <div class="info-actions">
          <button class="outline" @click="togglePin(current.id)">
            {{ isPinned(current.id) ? '取消置顶' : '置顶会话' }}</button><button
            class="outline"
            v-if="permitted('manage')"
            @click="openTagEditor(current)"
          >
            编辑标签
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
        {{ syncError }} 正在自动重连…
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
                ><template v-else>已显示全部可用历史</template><span></span>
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
                <div
                  v-if="block.last && (block.turn.status === 'interrupted' || block.turn.status === 'failed')"
                  class="turn-ended"
                >
                  {{ block.turn.status === 'interrupted' ? '本轮任务已中断' : '本轮任务失败' }}
                </div>
              </TranscriptBlock>
              <WorkingIndicator
                v-if="!selectedCold && current.status === 'active' && current.activeTurnId"
                :key="current.activeTurnId"
                :started-at="
                  current.activeTurnStartedAt ??
                  visibleTurns.find((turn) => turn.id === current?.activeTurnId)?.startedAt
                "
              />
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
        <template v-if="!selectedCold && current.needsAttention && !appearance.autoInteractionPopup">
          <div class="interaction-panel">
            <div class="interaction-label">
              <span class="red-dot"></span> 待处理交互 <span>{{ current.pendingCount || '等待同步' }}</span>
            </div>
            <div class="interaction-content">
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
          </div>
        </template>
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
            :key="JSON.stringify([state.epoch, current.id])"
            v-model="draft"
            v-model:templates="templates"
            :template-library="promptScope ? promptLibrary : undefined"
            :disabled="!canDraft"
            :can-send-template="canSend"
            :input-history="inputHistory"
            :has-older-inputs="!!historyCursor"
            :load-input-history="loadInputHistory"
            @send-template="send"
            :placeholder="
              (current.blockingAttention ?? current.needsAttention)
                ? '等待交互后发送 · Shift+Enter 换行'
                : 'Enter 发送 · Shift+Enter 换行'
            "
            @keydown="composerKey"
          >
            <template #attachment>
              <button
                v-if="permitted('message')"
                type="button"
                class="outline attach-button"
                :disabled="!canDraft || draftImages.length >= 2"
                @click="chooseImage()"
                title="添加图片"
                aria-label="添加图片"
              >
                <span class="composer-mark" aria-hidden="true">+</span> 图片
              </button>
            </template>
            <template #tools>
              <button
                type="button"
                class="outline queue-button"
                :disabled="!state.connected || draftImages.length > 0"
                :title="draftImages.length ? '图片请直接发送' : '原生消息队列'"
                @click="showQueue = true"
              >
                队列 <span class="composer-mark" aria-hidden="true">↑</span>
              </button>
            </template>
            <template #send>
              <button
                type="button"
                class="primary send"
                :disabled="!canSend || !draft.trim() || sending"
                aria-label="发送"
                title="发送消息"
                @click="send()"
              >
                发送
              </button>
            </template>
            <template #stop>
              <button
                v-if="current.status === 'active' && current.activeTurnId && permitted('message')"
                type="button"
                class="outline composer-stop"
                :disabled="!canInterrupt"
                aria-label="停止当前任务"
                title="停止当前任务（Esc）"
                @click="interrupt"
              >
                ■ 停止
              </button>
            </template>
          </ComposerInput>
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
          <div class="menu-heading">
            <h2 id="session-menu-title">会话管理</h2>
            <p class="menu-session-title" :title="menuSummary.title">{{ menuSummary.title }}</p>
          </div>
          <button class="dialog-close icon-btn" title="关闭会话管理" @click="closeMenu">×</button>
        </header>
        <div class="dialog-body session-menu-body">
          <div class="menu-action-list">
            <button class="menu-action" @click="copyThreadId(menuSummary.id)">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <rect x="8" y="8" width="12" height="12" rx="2" />
                <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
              </svg>
              <span>复制会话 ID</span>
            </button>
            <button
              class="menu-action"
              aria-label="复制终端恢复命令"
              title="复制命令，在对应终端手动执行"
              @click="copyResume(menuSummary.id)"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <rect x="3" y="5" width="18" height="14" rx="3" />
                <path d="m7 9 3 3-3 3m5 0h5" stroke-linecap="round" stroke-linejoin="round" /></svg
              ><span>复制恢复命令</span>
            </button>
            <button class="menu-action" @click="togglePin(menuSummary.id)">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <path
                  d="m15 3 6 6-4 1-3 6-3-3-6 6m6-6-3-3 6-3 1-4Z"
                  stroke-linejoin="round"
                  stroke-linecap="round"
                />
              </svg>
              <span>{{ isPinned(menuSummary.id) ? '取消置顶' : '置顶会话' }}</span>
            </button>
            <button v-if="permitted('manage')" class="menu-action" @click="openTagEditor(menuSummary)">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <path d="M3 4h9l9 9-8 8-10-10Z" />
                <circle cx="8" cy="8" r="1.4" />
              </svg>
              <span>编辑标签</span>
            </button>
            <button
              v-if="permitted('manage')"
              class="menu-action"
              @click="openLifecycle(menuSummary, 'rename')"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <path d="m15 5 4 4M5 15l-1 5 5-1L20 8a2.8 2.8 0 0 0-4-4Z" stroke-linejoin="round" />
              </svg>
              <span>重命名会话</span>
            </button>
            <button
              v-if="menuSummary.status === 'notLoaded' && permitted('manage')"
              class="menu-action"
              :disabled="!state.connected || !!resumeBusy"
              @click="resumeSaved(menuSummary.id)"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <path d="M4 10a8 8 0 1 1 2 8M4 4v6h6" stroke-linejoin="round" stroke-linecap="round" />
              </svg>
              <span>恢复会话</span>
            </button>
          </div>
          <template v-if="menuSource === 'chat' && menuSummary.id === current?.id">
            <div class="menu-action-list menu-section">
              <button class="menu-action" @click="showMenuDetails">查看会话详情</button>
              <button class="menu-action" @click="shortcutsFromMenu">快捷动作</button>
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
          </template>
          <div v-if="permitted('manage') || permitted('delete')" class="menu-action-list menu-section">
            <button
              v-if="permitted('manage')"
              class="menu-action"
              :disabled="!lifecycleEligible(menuSummary, 'archive', false) || !state.connected"
              @click="openLifecycle(menuSummary, 'archive')"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <path d="M5 9v11h14V9M9 13h6" stroke-linejoin="round" stroke-linecap="round" />
                <rect x="3" y="4" width="18" height="5" rx="1" />
              </svg>
              <span>归档会话</span>
            </button>
            <button
              v-if="permitted('delete')"
              class="menu-action danger-text"
              :disabled="!lifecycleEligible(menuSummary, 'delete', false) || !state.connected"
              @click="openLifecycle(menuSummary, 'delete')"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                aria-hidden="true"
              >
                <path
                  d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </svg>
              <span>永久删除会话</span>
            </button>
          </div>
        </div>
      </section>
    </div>
    <InteractionPanel
      v-if="quickThread"
      :key="quickThread"
      ref="quickPanel"
      :automatic="quickAutomatic"
      :notification-title="quickPending[0]?.submitted ? '已提交，等待确认' : quickPending[0]?.title"
      :notification-source="quickTitle"
      :notification-count="quickPending.length"
      :quick-request="quickPending.length === 1 ? quickPending[0] : undefined"
      :requests="quickPending"
      :quick-answer-disabled="answering || !state.connected || !permitted('approve')"
      @quick-answer="(key, answer) => quickThread && answerFor(quickThread, key, answer)"
      host-class="local-interaction-dock"
      panel-class="quick-dialog"
      :title="quickAutomatic ? '待处理交互' : '快捷处理'"
      :subtitle="quickTitle + ' · 不切换当前聊天'"
      close-label="关闭快捷处理"
      @close="closeQuick"
      @focusin="rememberQuickFocus"
    >
      <p v-if="quickError" class="error">{{ quickError }}</p>
      <p v-if="quickLoading" class="muted">正在获取实际交互请求…</p>
      <PendingCard
        v-for="(p, index) in quickPending"
        :key="p.key"
        :request="p"
        :index="index"
        :total="quickPending.length"
        :source-session="quickTitle"
        :source-thread-id="quickThread ?? undefined"
        :disabled="answering || !state.connected || !permitted('approve')"
        @answer="answerFor(quickThread!, p.key, $event)"
      />
      <p v-if="!quickLoading && !quickPending.length" class="dialog-empty">
        {{
          quickNeedsAttention ? '后台尚未提供可响应请求，请稍候或在原终端处理。' : '✓ 该会话已无待处理请求'
        }}
      </p>
    </InteractionPanel>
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
    <TagEditor
      v-if="tagEditor"
      :tags="prefs.tags"
      :selected="tagEditor.thread ? (prefs.tagAssignments[tagEditor.thread] ?? []) : undefined"
      :title="tagEditor.title"
      :error="tagError"
      @close="tagEditor = null"
      @save="saveTagEditor"
    />

    <OperationsPanel v-if="showOperations" @close="showOperations = false" />
    <WorkspaceDialog
      v-if="showWorkspace"
      :connected="state.connected"
      :revision="directoryRevision"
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
      :idle="current.status === 'idle' && !(current.blockingAttention ?? current.needsAttention)"
      :needs-attention="current.blockingAttention ?? current.needsAttention"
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
    <AccountProfile
      v-if="showAccountProfile"
      :name="accountName"
      :role-label="accountRole"
      :auth-label="accountAuth"
      mode-label="本机直连"
      :can-change-password="authMode === 'password' && permitted('devices')"
      :can-devices="permitted('devices')"
      @close="showAccountProfile = false"
      @password="openPasswordChange"
      @devices="openAccountDevices"
    />
    <div v-if="showPasswordChange" class="modal-scrim" @click.self="showPasswordChange = false">
      <section class="dialog" role="dialog" aria-modal="true" aria-label="修改密码">
        <header class="dialog-header">
          <h2>修改密码</h2>
          <button class="dialog-close icon-btn" title="关闭" @click="showPasswordChange = false">×</button>
        </header>
        <div class="dialog-body">
          <PasswordChangeForm
            endpoint="/api/v1/auth/password"
            :initial="false"
            @changed="passwordChanged"
            @cancel="showPasswordChange = false"
            @expired="setLoggedOut"
          />
        </div>
      </section>
    </div>
    <DevicesPanel
      v-if="showDevices"
      :ssh-only="authMode === 'ssh'"
      :pairing-enabled="authMode === 'token'"
      :password-mode="authMode === 'password'"
      @change-password="openPasswordChange"
      @close="showDevices = false"
    />
    <div v-if="toast" class="toast" role="status">{{ toast }}</div>
  </div>
</template>
