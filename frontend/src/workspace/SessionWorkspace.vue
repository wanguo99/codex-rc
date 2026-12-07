<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import type { WorkspaceAdapter, PendingIndexSnapshot, WorkspaceEvent } from '../adapters/ports'
import {
  mergeActiveCatalog,
  type CatalogPage,
  type EnvironmentCatalogResult,
  type EnvironmentSummary,
} from '../domain/environment'
import {
  scopeKey,
  sessionKey,
  type IdentityContext,
  type EnvironmentVersions,
  type SessionLink,
  type SessionRef,
} from '../domain/scope'
import { exportLoadedTranscript } from '../transcript'
import WorkspaceTranscript from './WorkspaceTranscript.vue'
import { useTranscriptReader } from './transcriptStore'
import { clearOpenSession, readOpenSession, saveOpenSession } from './openSessionHistory'
import ComposerInput from '../ComposerInput.vue'
import {
  MAX_DRAFT_IMAGES,
  imageLimitMessage,
  imageTypeMessage,
  validDraftImage,
  readDraftImage,
} from '../composerImages'
import AttachmentPreview from '../AttachmentPreview.vue'
import InteractionCenter from './InteractionCenter.vue'
import InteractionDock from '../InteractionDock.vue'
import type { RequestScopeStatus, RequestSource, RequestWindowSnapshot } from '../interactionWindows'
import CentralStatusBar from '../CentralStatusBar.vue'
import CentralSettings from '../CentralSettings.vue'
import type { SettingsCommand } from '../domain/usage'
import { useUsage } from './usageStore'
import type { PromptLibrary } from '../promptLibrary'
import { useCommands } from './commandStore'
import { useSessionDrafts } from './draftsStore'
import { recentInputs, extendInputs } from '../composerHistory'
import { ApiError, confirmReadConnection, READ_CONNECTION_LOST, READ_CONNECTION_RESTORED } from '../api'
import { filterAndSortRows, sections, sectionKey, type Filter, type Section } from '../domain/catalog'
import { compareDirectories, SORT_OPTIONS, type SortMode } from '../sessionSorting'
import GroupHeader from '../GroupHeader.vue'
import SessionRow from '../SessionRow.vue'
import TagEditor from '../TagEditor.vue'
import {
  customTags,
  editTags,
  hasSessionMark,
  tagsFor,
  matchesTag,
  toggleSessionMark,
  type SessionQuickAction,
  type SessionTag,
} from '../sessionTags'
import { useScopedPreferences } from './preferencesStore'
import { applyBatch, isLifecycleBatch, type BatchAction, MAX_BATCH } from '../sessionSelection'
import type { EnvironmentScope } from '../domain/scope'
import type { Organization } from '../domain/preferences'
import {
  lifecycleEligible,
  type LifecycleAction,
  type LifecycleBatchResult,
  type LifecycleCommand,
  type LifecycleRecord,
} from '../domain/lifecycle'
import { PriorLifecycleOperationError, useLifecycle } from './lifecycleStore'
import WorkspaceDialog from '../WorkspaceDialog.vue'
import LifecycleDialog from '../LifecycleDialog.vue'
import SessionManagement from './SessionManagement.vue'
import { terminalResumeCommand } from '../terminalResume'
import { copyText } from '../clipboard'
import ThreadDetails from '../ThreadDetails.vue'
import MessageSearchPanel from '../MessageSearchPanel.vue'
import HistorySearchPanel from '../HistorySearchPanel.vue'
import { useSessionInspector } from './sessionInspector'
import OperationHistoryPanel from './OperationHistoryPanel.vue'
import type { OperationHistoryItem, OperationHistoryQuery } from '../domain/operation'
import ToolRail, { type RailAction, type RailConnectionState } from '../ToolRail.vue'
import SettingsDialog from '../SettingsDialog.vue'
import CentralNotificationPanel from '../CentralNotificationPanel.vue'
import { collapseKey, directoryId, directoryPath } from '../sessionGroups'
import { useWorkspaceAppearance } from './appearanceStore'
import type { Appearance } from '../appearance'
import QuickActions from '../QuickActions.vue'
import type { QuickActionId } from '../quickActions'
import { interruptShortcut } from '../interruptShortcut'
import { project, initials, statusText } from './sessionPresentation'
import type { Answer, Pending, ThreadSummary } from '../domain/session'
import WorkspaceFrame from './WorkspaceFrame.vue'
import WorkspaceListActions from './WorkspaceListActions.vue'
import WorkspaceListHeader from './WorkspaceListHeader.vue'
import WorkspaceSessionFilters from './WorkspaceSessionFilters.vue'
import { useSessionFilters, type SessionFilterGroup } from '../sessionFilters'
import WorkspaceSessionTabs from './WorkspaceSessionTabs.vue'
import WorkspaceChatHeader from './WorkspaceChatHeader.vue'

const props = defineProps<{
  adapter: WorkspaceAdapter
  identity: IdentityContext
  verifySensitive: (identity: IdentityContext, signal: AbortSignal) => Promise<boolean>
  identityCurrent: (identity: IdentityContext, signal?: AbortSignal) => boolean
  identityWriteReady: (identity: IdentityContext, signal?: AbortSignal) => boolean
  revalidateRecovery: (identity: IdentityContext, signal: AbortSignal) => Promise<boolean>
  manageThreads: boolean
  deleteThreads: boolean
  promptLibrary?: PromptLibrary
  canDevices: boolean
  canManageConnections?: boolean
  canManageUsers?: boolean
  canSupport?: boolean
  supportOpen?: boolean
  usersOpen?: boolean
  connectionsOpen?: boolean
  connectionsLocked?: boolean
  shellModal?: boolean
}>()
const emit = defineEmits<{
  expired: []
  degraded: []
  devices: []
  connections: []
  users: []
  support: []
  closeConnections: []
}>()
defineSlots<{
  account(props: { connectionState: RailConnectionState }): unknown
  connections(props: { mobile: boolean }): unknown
}>()
const { appearance, collapsed, clearDevice: clearAppearance } = useWorkspaceAppearance(props.identity)
const settingsOpen = ref(false)
const settingsBusy = ref(false)
const activePanel = computed(() =>
  settingsOpen.value
    ? 'settings'
    : props.usersOpen
      ? 'users'
      : props.supportOpen
        ? 'support'
        : props.connectionsOpen
          ? 'connections'
          : undefined,
)
function restoreRailFocus() {
  if (mobile.value) void nextTick(() => listHeader.value?.focusRail())
}
function restoreAccountFocus() {
  void nextTick(() =>
    (mobile.value && !mobileChat.value ? listHeader.value : chatHeader.value)?.focusAccount(),
  )
}
function closeSettings(restoreFocus = true) {
  if (settingsBusy.value) return false
  settingsOpen.value = false
  if (restoreFocus) restoreRailFocus()
  return true
}
function saveWorkspaceAppearance(value: Appearance) {
  appearance.value = value
  closeSettings()
}
const narrow = window.matchMedia('(max-width: 760px)')
const mobile = ref(narrow.matches)
const mobileChat = ref(false)
const mobileRailOpen = ref(false)
const chatHeader = ref<InstanceType<typeof WorkspaceChatHeader> | null>(null)
const listHeader = ref<InstanceType<typeof WorkspaceListHeader> | null>(null)
const listActions = ref<InstanceType<typeof WorkspaceListActions> | null>(null)
const listSearchInput = ref<HTMLInputElement | null>(null)
const listSearchOpen = ref(false)
const listSearchVisible = computed(() => listSearchOpen.value || !!search.value || !!query.value)
const connected = computed(() => environments.value.some((env) => env.connection === 'online'))
const accountConnectionState = computed<RailConnectionState>(() =>
  recovering.value || (refreshing.value && !environmentLoaded.value)
    ? 'reconnecting'
    : connected.value
      ? 'online'
      : 'offline',
)
const usableHeight = ref(0)
const usableTop = ref(0)
let requestedNotification: SessionLink | null = null
let viewportFrame = 0
function updateViewport() {
  mobile.value = narrow.matches
  if (!mobile.value) mobileRailOpen.value = false
  if (viewportFrame) return
  viewportFrame = requestAnimationFrame(() => {
    viewportFrame = 0
    const viewport = window.visualViewport
    const fit = viewport && Math.abs(viewport.scale - 1) < 0.01
    usableHeight.value = mobile.value && fit ? Math.round(viewport.height) : 0
    usableTop.value = mobile.value && fit ? Math.max(0, Math.round(viewport.offsetTop)) : 0
  })
}
function toggleRail() {
  if (!mobile.value) appearance.value.railExpanded = !appearance.value.railExpanded
  else if (mobileRailOpen.value) closeRail()
  else openRail()
}
function openRail() {
  mobileRailOpen.value = true
  void nextTick(() =>
    document.querySelector<HTMLElement>('.rail-drawer .rail-toggle')?.focus({ preventScroll: true }),
  )
}
function closeRail(restoreFocus = true) {
  if (!mobileRailOpen.value) return
  mobileRailOpen.value = false
  if (restoreFocus) void nextTick(() => listHeader.value?.focusRail())
}
function toggleListSearch() {
  if (listSearchVisible.value) {
    search.value = ''
    listSearchOpen.value = false
    submitSearch()
    void nextTick(() => listActions.value?.focusSearch())
  } else {
    listSearchOpen.value = true
    void nextTick(() => listSearchInput.value?.focus({ preventScroll: true }))
  }
}
function showEnvironment(target: string) {
  dismissOpenSession()
  filter.value = 'all'
  targetFilter.value = target
  mobileChat.value = false
  void refresh()
}
function openNotification(link: SessionLink) {
  dismissOpenSession()
  requestedNotification = link
  filter.value = 'all'
  search.value = query.value = ''
  tagFilter.value = directoryFilter.value = ''
  void refresh()
}
defineExpose({
  refresh,
  showEnvironment,
  openNotification,
  clearDeviceData,
  closeSettings,
  closeRail,
  restoreRailFocus,
  restoreAccountFocus,
})
function openCreate() {
  if (
    active &&
    createTargets.value.length &&
    !recovering.value &&
    !lifecycleBusy.value &&
    !batchBusy.value &&
    !props.connectionsLocked
  )
    creationOpen.value = true
}
function closeCreate() {
  creationOpen.value = false
  void nextTick(() => listActions.value?.focusCreate())
}
function navigate(action: RailAction) {
  if (settingsBusy.value || props.connectionsLocked) return
  if (action === 'settings' && settingsOpen.value) {
    closeSettings()
    return
  }
  if (settingsOpen.value) closeSettings(false)
  if (props.connectionsOpen && action !== 'connections' && action !== 'users' && action !== 'support')
    emit('closeConnections')
  closeRail(action !== 'settings' && action !== 'connections' && action !== 'users' && action !== 'support')
  switch (action) {
    case 'sessions':
      if (mobile.value || rememberedSession) dismissOpenSession()
      filter.value = 'all'
      mobileChat.value = false
      break
    case 'devices':
      emit('devices')
      break
    case 'connections':
      emit('connections')
      break
    case 'users':
      if (props.canManageUsers) emit('users')
      break
    case 'support':
      if (props.canSupport) emit('support')
      break
    case 'settings':
      settingsOpen.value = true
      break
  }
}
const environments = ref<EnvironmentSummary[]>([])
const catalog = ref<EnvironmentCatalogResult[]>([])
const pending = ref<PendingIndexSnapshot[]>([])
const versions = ref<EnvironmentVersions | null>(null)
const search = ref('')
const query = ref('')
let rememberedSession = readOpenSession(props.identity)
const sessionFilters = useSessionFilters<Filter>(rememberedSession?.archived ? 'archived' : 'all', 'all')
const {
  status: filter,
  device: targetFilter,
  directory: directoryFilter,
  tag: tagFilter,
  selection: filterSelection,
} = sessionFilters
const scanning = ref(false)
const scanNotice = ref('')
const sort = computed<SortMode>({
  get: () => appearance.value.sessionSort,
  set: (value) => (appearance.value.sessionSort = value),
})
const view = computed<Appearance['sessionLayout']>({
  get: () =>
    filter.value === 'attention' || filter.value === 'loaded' ? 'flat' : appearance.value.sessionLayout,
  set: (value) => {
    appearance.value.sessionLayout = value
    if (appearance.value.sessionSort === 'recent' || appearance.value.sessionSort === 'directory')
      sort.value = value === 'directory' ? 'directory' : 'recent'
  },
})
function sectionFoldKeys(group: Section<unknown>) {
  const key = sectionKey(group.id)
  return [key]
}
function isCollapsed(group: Section<unknown>) {
  return sectionFoldKeys(group).some((key) => collapsed.value.has(key))
}
function toggleSection(group: Section<unknown>) {
  const keys = sectionFoldKeys(group)
  if (keys.some((key) => collapsed.value.has(key))) for (const key of keys) collapsed.value.delete(key)
  else collapsed.value.add(keys[0])
}
const list = ref<HTMLElement | null>(null)
const pageCounts = new Map<string, number>()
const paginationReads = new Map<string, AbortController>()
const paginating = ref(new Set<string>())
let previousListTop = 0
const inputTimes = new Map<string, number>()
const prefs = useScopedPreferences({
  async readPreferences(scope, signal) {
    if (!identityCurrent(signal)) throw new Error('身份已变化，请重新登录。')
    const snapshot = await props.adapter.readPreferences(scope, signal)
    if (!identityCurrent(signal)) throw new Error('身份已变化，请重新登录。')
    return snapshot
  },
  async writePreferences(current, data) {
    if (!writeReady() || !currentRowScope(current)) throw new Error('身份或连接已变化。')
    const result = await props.adapter.writePreferences(current, data)
    if (!identityCurrent() || !currentRowScope(current)) throw new Error('身份或连接已变化。')
    return result
  },
})
const quickActionsRow = ref<string | null>(null)
function closeQuickActionsOutside(event: PointerEvent) {
  if (!quickActionsRow.value) return
  const entry = event.target instanceof Element ? event.target.closest<HTMLElement>('.thread-entry') : null
  if (entry?.dataset.sessionKey !== quickActionsRow.value) quickActionsRow.value = null
}
watch([filter, tagFilter, directoryFilter, targetFilter, mobile], () => {
  quickActionsRow.value = null
})

const batchMode = ref(false)
const batch = ref(new Set<string>())
const batchAction = ref<BatchAction>('pin')
const batchTag = ref('')
const batchBusy = ref(false)
const batchOutcome = ref<{
  scope: EnvironmentScope
  items: (LifecycleBatchResult & { title: string })[]
} | null>(null)
const drag = ref<{ source: Row; pointer: number; target?: Row; after: boolean } | null>(null)
let searchTimer = 0
let toastTimer = 0
const toast = ref('')
const editor = ref<{ row: SessionRef; version: string } | null>(null)
const preferenceError = ref('')
const archived = computed(() => filter.value === 'archived')
const catalogQuery = computed(() => ({ search: query.value, archived: archived.value }))
const loading = ref(true)
const refreshing = ref(false)
const recovering = ref(false)
function connectionLost() {
  emit('degraded')
  recovering.value = true
}
function connectionRestored() {
  recovering.value = false
}
const environmentLoaded = ref(false)
const error = ref('')
const reader = useTranscriptReader(
  props.adapter,
  archived,
  identityCurrent,
  expire,
  forgetForbidden,
  markSeen,
)
const { selected, transcript, chat } = reader
const {
  detailRef,
  historySearchRef,
  messageSearchOpen,
  messageQuery,
  messageMatches,
  messageIndex,
  canSearchHistory,
  closeMessageSearch,
  stepMessage,
  canLocateMessage,
  locateHistoryMessage,
  searchHistoryPage,
  historyItem,
  loadDetails,
  detailActivity,
  activityLoader,
  contentLoader,
  itemLoader,
} = useSessionInspector(props.adapter, reader, archived)
const shortcutsOpen = ref(false)
watch([selected, archived], () => {
  shortcutsOpen.value = false
})
const drafts = useSessionDrafts()
const commands = useCommands(
  props.adapter,
  props.identity,
  selected,
  archived,
  writeReady,
  identityCurrent,
  schedule,
  (record, subject) => {
    const matches = (item: Outgoing) =>
      item.id === record.id &&
      item.scope.target === subject.target &&
      item.scope.threadId === subject.threadId
    if (record.state === 'rejected') {
      const item = outgoing.value.find(matches)
      if (item && currentRowScope(item.scope)) {
        if (item.originalDraft && !drafts.draft(item.scope))
          drafts.updateDraft(item.scope.target, item.scope.epoch, item.scope.threadId, item.originalDraft)
        if (item.originalImages?.length && !drafts.attachments(item.scope).length)
          drafts.updateImages(item.scope.target, item.scope.epoch, item.scope.threadId, item.originalImages)
      }
      outgoing.value = outgoing.value.filter((item) => !matches(item))
    }
    if (record.state === 'confirmed') {
      const item = outgoing.value.find(matches)
      if (item && !item.confirmedAt) item.confirmedAt = Date.now()
    }
  },
)
const {
  canSend,
  canInterrupt,
  blocked: commandBlocked,
  error: commandError,
  pending: commandPending,
  records: commandRecords,
  busy: commandBusy,
} = commands
type Outgoing = {
  id: string
  text: string
  startedAtMs: number
  baseline: string[]
  scope: SessionRef
  confirmedAt?: number
  originalDraft?: string
  originalImages?: string[]
}
const outgoing = ref<Outgoing[]>([])
const messageKeys = () =>
  (transcript.value?.turns ?? []).flatMap((turn) =>
    turn.items.map((item) => ({ key: JSON.stringify([turn.id, item.id]), item })),
  )
const visibleOutgoing = computed(() =>
  selected.value && !archived.value
    ? outgoing.value.filter((item) => rowKey(item.scope) === rowKey(selected.value!))
    : [],
)
watch(transcript, () => {
  const items = messageKeys()
  const scope = selected.value
  if (!scope) return
  const claimed = new Set<string>()
  outgoing.value = outgoing.value.filter((preview) => {
    if (rowKey(preview.scope) !== rowKey(scope)) return true
    const match = items.find(
      ({ key, item }) =>
        !claimed.has(key) &&
        item.type === 'userMessage' &&
        (item.clientId?.replaceAll('-', '') === preview.id.replaceAll('-', '') ||
          (!item.clientId && item.text === preview.text && !preview.baseline.includes(key))),
    )
    if (match) claimed.add(match.key)
    if (!match && preview.confirmedAt && Date.now() - preview.confirmedAt > 30000) {
      commandError.value = '消息已提交，历史尚未同步，请刷新会话核对。'
      return false
    }
    return !match
  })
})
let draftGeneration = 0
function clearDeviceData() {
  dismissOpenSession()
  draftGeneration++
  drafts.clear()
  outgoing.value = []
  picking.value = null
  clearAppearance()
  prefs.prune([])
  void refresh()
}
const images = computed(() => drafts.attachments(selected.value))
const picker = ref<HTMLInputElement | null>(null)
const picking = ref<{ scope: SessionRef; replace: number | null } | null>(null)
const imageReading = ref(false)
const recordContext = ref<{ target: string; threadId?: string } | null>(null)
const imageError = ref('')
function chooseImage(replace: number | null = null) {
  if (!selected.value || imageReading.value || !canSend.value) return
  picking.value = { scope: selected.value, replace }
  if (picker.value) {
    picker.value.multiple = replace === null
    picker.value.click()
  }
}
function sameSelection(scope: SessionRef) {
  return active && !!selected.value && rowKey(selected.value) === rowKey(scope) && !archived.value
}
function removeImage(index: number) {
  const scope = selected.value
  if (!scope || commandBusy.value || imageReading.value) return
  imageError.value = ''
  drafts.updateImages(
    scope.target,
    scope.epoch,
    scope.threadId,
    images.value.filter((_, i) => i !== index),
  )
}
async function attachImages(files: Blob[], choice: { scope: SessionRef; replace: number | null }) {
  const generation = draftGeneration
  if (
    !sameSelection(choice.scope) ||
    imageReading.value ||
    commandBusy.value ||
    !canSend.value ||
    !files.length
  )
    return
  const original = [...drafts.attachments(choice.scope)]
  const next = [...original]
  const valid = () =>
    generation === draftGeneration &&
    sameSelection(choice.scope) &&
    !commandBusy.value &&
    canSend.value &&
    JSON.stringify(original) === JSON.stringify(drafts.attachments(choice.scope))
  const capacity = choice.replace === null ? Math.max(0, MAX_DRAFT_IMAGES - original.length) : 1
  imageReading.value = true
  imageError.value = files.length > capacity ? imageLimitMessage : ''
  try {
    for (const file of files.slice(0, capacity)) {
      if (!validDraftImage(file)) {
        imageError.value = imageTypeMessage
        continue
      }
      const data = await readDraftImage(file)
      if (!valid()) return
      if (choice.replace === null) next.push(data)
      else if (original[choice.replace]) next[choice.replace] = data
    }
    if (valid()) drafts.updateImages(choice.scope.target, choice.scope.epoch, choice.scope.threadId, next)
  } catch (e) {
    if (valid()) imageError.value = (e as Error).message
  } finally {
    imageReading.value = false
  }
}
function addImages(event: Event) {
  const input = event.target as HTMLInputElement
  const files = [...(input.files ?? [])]
  input.value = ''
  const choice = picking.value
  picking.value = null
  if (choice) void attachImages(files, choice)
}
function pasteImages(files: Blob[]) {
  if (selected.value) void attachImages(files, { scope: selected.value, replace: null })
}
const settingsRef = ref<SessionRef | null>(null)
function readModels(signal: AbortSignal) {
  const scope = settingsRef.value
  if (!scope || !sameSelection(scope)) throw new Error('会话已切换。')
  return reader.scopedRead(scope, signal, (scoped) => props.adapter.readModels(scope, scoped))
}
function readProfiles(signal: AbortSignal) {
  const scope = settingsRef.value
  if (!scope || !sameSelection(scope)) throw new Error('会话已切换。')
  return reader.scopedRead(scope, signal, (scoped) => props.adapter.readProfiles(scope, scoped))
}
async function applySettings(command: SettingsCommand) {
  const scope = settingsRef.value
  if (!scope || !sameSelection(scope) || !(await commands.submit(command)))
    throw new Error(commandError.value || '设置操作未确认，请核对。')
}
watch([selected, archived], () => {
  settingsRef.value = null
  recordContext.value = null
  picking.value = null
  imageError.value = ''
})
function openCommandRecords() {
  const scope = selected.value
  if (!scope) return
  recordContext.value = { target: scope.target, threadId: scope.threadId }
  void commands.refresh(true)
}
function openCreationRecords(target?: string) {
  if (!target || !authorizedOperationTarget(target)) return
  creationOpen.value = false
  recordContext.value = { target }
}
function knownOperations(target: string, threadId?: string): OperationHistoryItem[] {
  const items = [
    ...commands.operationHistory(target, threadId),
    ...lifecycle.operationHistory(target, threadId),
  ]
  const scope = selected.value
  if (scope?.target === target && (!threadId || threadId === scope.threadId))
    items.push(...commandRecords.value.map((record) => ({ ...record, target, threadId: scope.threadId })))
  return items
}
const operationTargets = computed(() => environments.value.filter((env) => env.manageable))
const authorizedOperationTarget = (id: string) =>
  active && operationTargets.value.some((env) => env.target === id)
async function loadOperationHistory(target: string, query: OperationHistoryQuery, signal: AbortSignal) {
  if (!authorizedOperationTarget(target) || !identityCurrent(signal))
    throw new Error('运行环境或登录身份已变化。')
  const page = await props.adapter.readOperationHistory(target, query, signal)
  if (!identityCurrent(signal) || !authorizedOperationTarget(target))
    throw new Error('运行环境或登录身份已变化。')
  for (const item of page.items) {
    if (item.state !== 'confirmed' && item.state !== 'rejected' && !item.reviewed) continue
    lifecycle.reviewKnown(item, item)
    if (item.threadId !== null) commands.reviewKnown({ target: item.target, threadId: item.threadId }, item)
  }
  return page
}
async function reviewHistoryOperation(item: OperationHistoryItem, signal: AbortSignal) {
  if (!authorizedOperationTarget(item.target) || !writeReady(signal))
    throw new Error('运行环境或登录身份已变化。')
  const result = await props.adapter.reviewOperation(item, item.id, signal)
  if (!identityCurrent(signal) || !authorizedOperationTarget(item.target))
    throw new Error('运行环境或登录身份已变化。')
  lifecycle.reviewKnown(item, result)
  if (item.threadId !== null) commands.reviewKnown({ target: item.target, threadId: item.threadId }, result)
  void commands.refresh(true)
  schedule()
  return result
}
function send(template?: string) {
  const scope = selected.value
  const thread = commands.control.value?.thread
  const original = draft.value
  const text = (template ?? original).trim()
  const attachments = template === undefined ? [...images.value] : []
  if (!scope || !thread || !canSend.value || imageReading.value || !text || text.length > 16000) return
  const generation = draftGeneration
  let outgoingId: string | undefined
  const baseline = messageKeys().map((item) => item.key)
  const clear = (id: string) => {
    if (generation !== draftGeneration) return
    outgoingId = id
    outgoing.value = [
      ...outgoing.value,
      {
        id,
        text: text + '\n[image]'.repeat(attachments.length),
        startedAtMs: Date.now(),
        baseline,
        scope,
        ...(template === undefined ? { originalDraft: original, originalImages: attachments } : {}),
      },
    ].slice(-100)
    void nextTick(() => {
      if (selected.value && rowKey(selected.value) === rowKey(scope) && chat.value)
        chat.value.scrollTop = chat.value.scrollHeight
    })
    if (template === undefined && drafts.draft(scope) === original)
      drafts.updateDraft(scope.target, scope.epoch, scope.threadId, '')
    if (template === undefined && JSON.stringify(drafts.attachments(scope)) === JSON.stringify(attachments)) {
      if (sameSelection(scope)) imageError.value = ''
      drafts.updateImages(scope.target, scope.epoch, scope.threadId, [])
    }
  }
  const restore = () => {
    outgoing.value = outgoing.value.filter((item) => item.id !== outgoingId)
    if (generation !== draftGeneration || !currentRowScope(scope)) return
    if (template === undefined && !drafts.draft(scope))
      drafts.updateDraft(scope.target, scope.epoch, scope.threadId, original)
    if (template === undefined && !drafts.attachments(scope).length)
      drafts.updateImages(scope.target, scope.epoch, scope.threadId, attachments)
  }
  void commands.submit(
    {
      kind: 'message',
      text,
      expectedTurnId: thread.activeTurnId,
      ...(attachments.length ? { images: attachments } : {}),
    },
    clear,
    restore,
  )
}
function composerKey(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat) return
  if (event.key === 'Enter' && !event.shiftKey && canSend.value && draft.value.trim()) {
    event.preventDefault()
    send()
  }
}
function stopShortcut(event: KeyboardEvent) {
  if (messageSearchOpen.value || !canInterrupt.value || !interruptShortcut(event, '.chat')) return
  event.preventDefault()
  stop()
}
function stop() {
  const turn = commands.control.value?.thread.activeTurnId
  if (turn && canInterrupt.value && window.confirm('确认停止当前任务？'))
    void commands.submit({ kind: 'interrupt', expectedTurnId: turn })
}

const temporaryTemplates = ref<string[]>([])
const templates = computed({
  get: () => props.promptLibrary?.items.value ?? temporaryTemplates.value,
  set: (value) => {
    if (!props.promptLibrary) temporaryTemplates.value = value
  },
})
const draft = computed({
  get: () => drafts.draft(selected.value),
  set: (value: string) => {
    const row = selected.value
    if (row) drafts.updateDraft(row.target, row.epoch, row.threadId, value)
  },
})
const inputHistory = computed(() => recentInputs(transcript.value?.turns ?? []))
function loadInputHistory(initial: readonly string[], signal: AbortSignal) {
  const row = selected.value
  if (!row) return Promise.resolve([...initial])
  const archivedView = archived.value
  return reader.scopedRead(row, signal, (scoped) =>
    extendInputs(
      initial,
      transcript.value?.nextCursor ?? null,
      (cursor, pageSignal) =>
        props.adapter.readTranscript(row, { archived: archivedView, cursor }, pageSignal),
      scoped,
    ),
  )
}
let active = true
let refreshScope: AbortController | undefined
let refreshTimer: number | undefined
let interval: number | undefined
let stream: ReturnType<typeof props.adapter.subscribe> | undefined
let refreshAgain = false
const refs = computed(() =>
  catalog.value.flatMap((result) =>
    result.kind === 'ready'
      ? result.page.rows.map((thread) => ({
          target: result.page.target,
          epoch: result.page.epoch,
          threadId: thread.id,
          thread,
          label: label(result.page.target),
          loaded: result.page.loadedIds.includes(thread.id)
            ? true
            : result.page.loadedComplete
              ? false
              : null,
        }))
      : [],
  ),
)
type Row = (typeof refs.value)[number]
const restoredRow = ref<Row | null>(null)
const rowKey = (row: SessionRef) => sessionKey(row.target, row.epoch, row.threadId)
function currentRowScope(scope: EnvironmentScope) {
  return catalog.value.some((r) => r.kind === 'ready' && scopeKey(r.page) === scopeKey(scope))
}
function currentRow(ref: SessionRef) {
  const fallback = restoredRow.value
  return (
    refs.value.find((row) => rowKey(row) === rowKey(ref)) ??
    (fallback && rowKey(fallback) === rowKey(ref) && currentRowScope(ref) ? fallback : undefined)
  )
}
const selectedEnvironment = computed(() => targetFilter.value || '')
const temporaryPreferenceNotice = '会话偏好仅在本次连接中保留。'
const preferenceNotices = computed(() =>
  catalog.value.flatMap((result) => {
    if (
      result.kind !== 'ready' ||
      (selectedEnvironment.value && result.page.target !== selectedEnvironment.value)
    )
      return []
    const key = scopeKey(result.page)
    const notice = prefs.notices.value[key]
    return notice ? [{ key, notice, label: label(result.page.target) }] : []
  }),
)
const creationOpen = ref(false)
const lifecycle = useLifecycle(props.adapter, props.identity, writeReady, identityCurrent)
const { busy: lifecycleBusy } = lifecycle
const lifecycleError = ref('')
const management = ref<{ scope: SessionRef; archived: boolean } | null>(null)
const managementAction = ref<LifecycleAction | null>(null)
const managementNotice = ref('')
const managementError = ref('')
const managementNeedsReview = ref(false)
const managementQuickDelete = ref(false)
const managementCopying = ref(false)
const lifecycleModal = computed(
  () =>
    creationOpen.value ||
    !!management.value ||
    !!detailRef.value ||
    !!historySearchRef.value ||
    !!recordContext.value,
)
let managementFocus: HTMLElement | null = null
const createTargets = computed(() =>
  catalog.value.flatMap((item) => {
    if (!props.manageThreads || item.kind !== 'ready') return []
    const { target, epoch } = item.page
    const env = environments.value.find((candidate) => candidate.target === target)
    return env?.manageable && env.connection === 'online' && !env.creationRestricted
      ? [{ target, epoch, label: env.label }]
      : []
  }),
)
function lifecycleScopeAvailable(scope: EnvironmentScope) {
  return (
    active &&
    currentRowScope(scope) &&
    (!versions.value || versions.value[scope.target]?.epoch === scope.epoch) &&
    environments.value.some(
      (env) => env.target === scope.target && env.manageable && env.connection === 'online',
    )
  )
}
const lifecycleCurrent = (scope: EnvironmentScope) => props.manageThreads && lifecycleScopeAvailable(scope)
const managedRow = computed(() =>
  management.value && archived.value === management.value.archived
    ? currentRow(management.value.scope)
    : undefined,
)
const managementActions = computed(() => {
  const row = managedRow.value
  if (!row) return []
  const actions: LifecycleAction[] = []
  if (props.manageThreads) actions.push('rename', archived.value ? 'unarchive' : 'archive')
  if (props.deleteThreads) actions.push('delete')
  return actions.map((kind) => ({
    kind,
    enabled: lifecycleScopeAvailable(row) && lifecycleEligible(row.thread, kind, archived.value),
  }))
})
const managementPending = computed(() =>
  managedRow.value ? lifecycle.pendingFor(managedRow.value).map((entry) => entry.id) : [],
)
function quickDeleteAllowed(row: Row) {
  const latest = currentRow(row)
  return (
    props.deleteThreads &&
    !archived.value &&
    !lifecycleBusy.value &&
    !batchBusy.value &&
    !!latest &&
    lifecycleScopeAvailable(latest) &&
    lifecycleEligible(latest.thread, 'delete', false)
  )
}
function openQuickDelete(row: Row, anchor: HTMLElement | null) {
  if (!quickDeleteAllowed(row)) return
  quickActionsRow.value = null
  openManagement(row, anchor)
  managementQuickDelete.value = true
  managementAction.value = 'delete'
  managementNeedsReview.value = managementPending.value.length > 0
}
function closeManagementAction() {
  if (managementQuickDelete.value) closeManagement()
  else managementAction.value = null
}
function openManagement(row: Row, event: MouseEvent | HTMLElement | null) {
  if (!lifecycleScopeAvailable(row)) return
  const anchor = event instanceof MouseEvent ? event.currentTarget : event
  managementFocus = anchor instanceof HTMLElement ? anchor : null
  management.value = { scope: row, archived: archived.value }
  managementAction.value = null
  managementNeedsReview.value = false
  managementQuickDelete.value = false
  managementError.value = ''
  managementNotice.value = ''
}
function editManagedPreference(action: SessionQuickAction | 'tags' | 'shortcuts') {
  const row = managedRow.value
  if (!row) return
  if (action === 'pin' || action === 'todo' || action === 'hidden') {
    void quickPreference(row, action)
    closeManagement()
  } else {
    closeManagement(false)
    if (action === 'tags') openTags(row)
    else shortcutsOpen.value = true
  }
}
function closeShortcuts() {
  shortcutsOpen.value = false
  void nextTick(() => chatHeader.value?.menuButton()?.focus({ preventScroll: true }))
}
function closeManagement(restoreFocus = true) {
  management.value = null
  managementAction.value = null
  managementNeedsReview.value = false
  managementQuickDelete.value = false
  managementError.value = ''
  managementNotice.value = ''
  const focus = managementFocus
  managementFocus = null
  if (restoreFocus) void nextTick(() => focus?.isConnected && focus.focus({ preventScroll: true }))
}
watch(managedRow, (row) => {
  if (!row && management.value) closeManagement()
})
function showToast(message: string) {
  clearTimeout(toastTimer)
  toast.value = message
  toastTimer = window.setTimeout(() => (toast.value = ''), 2400)
}
async function copyCurrentId() {
  const row = current.value
  if (!row || !lifecycleScopeAvailable(row)) return
  const isCurrent = () =>
    !!current.value && rowKey(current.value) === rowKey(row) && lifecycleScopeAvailable(row)
  try {
    if (!(await verifyClipboard(AbortSignal.timeout(12000))) || !isCurrent()) return
    const copied = await copyText(row.threadId)
    if (!isCurrent()) return
    if (!copied) {
      window.prompt('请手动复制会话 ID', row.threadId)
      return
    }
    showToast('已复制会话 ID')
  } catch (error) {
    if (isCurrent()) toast.value = (error as Error).message
  }
}
async function copyManaged(resume: boolean) {
  const entry = management.value
  if (!entry || managementCopying.value) return
  const scope = entry.scope
  const signal = AbortSignal.timeout(12000)
  const current = () => management.value === entry && lifecycleScopeAvailable(scope)
  managementCopying.value = true
  managementError.value = ''
  managementNotice.value = ''
  try {
    if (!current() || !identityCurrent(signal)) return
    const value = resume
      ? terminalResumeCommand(scope.threadId, await props.adapter.readResumeSocket(scope, signal))
      : scope.threadId
    if (!current() || !(await verifyClipboard(signal)) || !current()) return
    const copied = await copyText(value)
    if (!current()) return
    const label = resume ? '终端恢复命令' : '会话 ID'
    if (copied) managementNotice.value = '已复制' + label
    else window.prompt('请手动复制' + label, value)
  } catch (error) {
    if (current()) managementError.value = (error as Error).message
  } finally {
    managementCopying.value = false
  }
}
async function manageSession(name: string) {
  const entry = management.value
  const kind = managementAction.value
  if (!entry || !kind) return false
  const scope = entry.scope
  const current = () => management.value === entry && lifecycleScopeAvailable(scope)
  const eligible = () => managementActions.value.some((item) => item.kind === kind && item.enabled)
  const command: LifecycleCommand =
    kind === 'rename'
      ? { kind, scope, name, archived: entry.archived }
      : kind === 'delete'
        ? { kind, scope, archived: entry.archived, confirmId: scope.threadId }
        : { kind, scope }
  try {
    const result = await lifecycle.submit(command, current, eligible)
    if (!result) {
      schedule()
      return false
    }
    applyLifecycleResult(scope, kind)
    schedule()
    return true
  } catch (error) {
    if (
      management.value === entry &&
      (error instanceof PriorLifecycleOperationError || lifecycle.pendingFor(scope).length)
    ) {
      managementNeedsReview.value = true
      managementError.value = '操作结果待核对，请勿重复提交。'
    }
    throw error
  }
}
function applyLifecycleResult(scope: SessionRef, action: LifecycleAction) {
  if (action !== 'rename') {
    if (selected.value && rowKey(selected.value) === rowKey(scope)) reader.reset()
    catalog.value = catalog.value.map((item) =>
      item.kind === 'ready' && scopeKey(item.page) === scopeKey(scope)
        ? {
            ...item,
            page: { ...item.page, rows: item.page.rows.filter((thread) => thread.id !== scope.threadId) },
          }
        : item,
    )
  }
  if (action === 'delete') {
    drafts.updateDraft(scope.target, scope.epoch, scope.threadId, '')
    drafts.updateImages(scope.target, scope.epoch, scope.threadId, [])
    outgoing.value = outgoing.value.filter((item) => rowKey(item.scope) !== rowKey(scope))
    // Persisted preferences are pruned by the service in the confirmed deletion path.
    void prefs.pull(scope, 0, true)
  }
}
function openManagementRecords() {
  const entry = management.value
  if (!entry || !authorizedOperationTarget(entry.scope.target)) return
  const { target, threadId } = entry.scope
  closeManagement(false)
  recordContext.value = { target, threadId }
}
async function checkManagement() {
  const entry = management.value
  if (!entry) return
  const current = () => management.value === entry && lifecycleScopeAvailable(entry.scope)
  managementError.value = ''
  managementNotice.value = ''
  try {
    const records = await lifecycle.inspect(entry.scope, current)
    if (!current()) return
    if (!lifecycle.pendingFor(entry.scope).length) managementNeedsReview.value = false
    if (records.some((item) => item.state === 'confirmed')) managementNotice.value = '后台已确认操作。'
    if (records.some((item) => item.state === 'rejected')) managementError.value = '后台未执行该操作。'
    schedule()
  } catch (error) {
    if (current()) managementError.value = (error as Error).message
  }
}
const directorySource = computed(() => ({
  targets: createTargets.value,
  initialTarget: selectedEnvironment.value || selected.value?.target || '',
  showTarget: props.adapter.environmentLabels,
  async read(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) {
    const current = () => lifecycleCurrent(scope)
    if (!current() || !identityCurrent(signal)) throw new Error('运行环境或登录身份已变化。')
    const page = await props.adapter.readDirectories(scope, cursor, signal)
    if (!identityCurrent(signal) || !current()) throw new Error('运行环境或登录身份已变化。')
    return page
  },
  async create(scope: EnvironmentScope, directoryId: string, current: () => boolean) {
    const result = await lifecycle.submit(
      { kind: 'create', scope, directoryId },
      () => current() && lifecycleCurrent(scope),
    )
    if (result) openLifecycleResult(scope, result)
  },
  pending: (scope: EnvironmentScope) =>
    lifecycle.pendingFor({ target: scope.target, threadId: null }).map((entry) => entry.id),
  async check(scope: EnvironmentScope, current: () => boolean) {
    const results = await lifecycle.inspect(
      { target: scope.target, threadId: null },
      () => current() && lifecycleCurrent(scope),
    )
    const confirmed = results.find((item) => item.state === 'confirmed')
    if (confirmed) openLifecycleResult(scope, confirmed)
  },
}))
function openLifecycleResult(scope: EnvironmentScope, result: LifecycleRecord, threadId = result.resourceId) {
  if (!threadId || !lifecycleCurrent(scope)) return
  creationOpen.value = false
  const wasDevice = !!targetFilter.value
  filter.value = 'all'
  tagFilter.value = ''
  search.value = ''
  query.value = ''
  if (wasDevice) targetFilter.value = scope.target
  // The blank thread may be usable before the saved catalog first includes it.
  void open({ target: scope.target, epoch: scope.epoch, threadId })
  schedule()
}
const tagOptions = computed(() => {
  const tags = new Map<string, string>()
  for (const row of refs.value) {
    if (selectedEnvironment.value && row.target !== selectedEnvironment.value) continue
    for (const tag of customTags(prefs.data(row)))
      tags.set(
        JSON.stringify([row.target, tag.id]),
        (props.adapter.environmentLabels ? row.label + ' · ' : '') + tag.label,
      )
  }
  return [...tags].map(([id, label]) => ({ id, label }))
})
function tagMatches(row: Row) {
  if (!tagFilter.value) return true
  if (tagFilter.value === 'untagged') return matchesTag(prefs.data(row), row.threadId, 'untagged')
  const [target, tag] = JSON.parse(tagFilter.value) as [string, string]
  return row.target === target && matchesTag(prefs.data(row), row.threadId, 'tag:' + tag)
}
async function changePreference(row: SessionRef, apply: (data: Organization) => void) {
  preferenceError.value = ''
  if (!currentRow(row) || !prefs.editable(row) || !active) return false
  try {
    return await prefs.change(row, apply)
  } catch (e) {
    preferenceError.value = (e as Error).message
    return false
  }
}
function togglePin(row: Row) {
  void changePreference(row, (data) => {
    data.pins = data.pins.includes(row.threadId)
      ? data.pins.filter((id) => id !== row.threadId)
      : [...data.pins, row.threadId]
  })
}
async function quickPreference(row: Row, action: SessionQuickAction) {
  const actual = currentRow(row)
  if (!actual || !prefs.editable(row) || !active) return
  quickActionsRow.value = null
  if (action === 'pin') return togglePin(row)
  if (
    action === 'hidden' &&
    actual.thread.needsAttention &&
    !hasSessionMark(prefs.data(row), row.threadId, 'hidden')
  ) {
    showToast('该会话正在等待交互，暂不能隐藏')
    return
  }
  const marked = hasSessionMark(prefs.data(row), row.threadId, action)
  if (
    await changePreference(row, (data) => Object.assign(data, toggleSessionMark(data, row.threadId, action)))
  )
    showToast(
      action === 'todo'
        ? marked
          ? '已取消待办'
          : '已标记为待办'
        : marked
          ? '已取消隐藏'
          : '已隐藏会话，可在“已隐藏”中恢复',
    )
}
function openTags(row: Row) {
  if (!prefs.editable(row)) return
  editor.value = { row, version: prefs.version(row) }
}
async function saveTags(tags: SessionTag[], assigned: string[]) {
  const entry = editor.value
  if (!entry) return
  if (entry.version !== prefs.version(entry.row)) {
    preferenceError.value = '其他设备已更新标签，请重新打开标签编辑。'
    return
  }
  if (
    await changePreference(entry.row, (data) =>
      Object.assign(data, editTags(data, tags, entry.row.threadId, assigned)),
    )
  )
    editor.value = null
}
function toggleBatch(row: Row) {
  if (batchDisabled(row)) return
  if (batch.value.has(rowKey(row))) batch.value.delete(rowKey(row))
  else batch.value.add(rowKey(row))
}
const batchRows = computed(() => refs.value.filter((row) => batch.value.has(rowKey(row))))
const batchLimit = computed(() =>
  isLifecycleBatch(batchAction.value) ? props.adapter.lifecycleBatchLimit : MAX_BATCH,
)
const lifecycleBatchLabels = { archive: '归档', unarchive: '恢复归档', delete: '永久删除' } as const
const batchResultLabels = {
  confirmed: '已确认',
  rejected: '已拒绝',
  unknown: '结果未知',
  skipped: '已跳过',
  submitting: '提交中',
  awaiting_confirmation: '等待确认',
} as const
function eligibleForBatch(row: Row, action: BatchAction) {
  if (!isLifecycleBatch(action)) return prefs.editable(row)
  const permitted = action === 'delete' ? props.deleteThreads : props.manageThreads
  return (
    permitted &&
    lifecycleScopeAvailable(row) &&
    !lifecycle.pendingFor(row).length &&
    lifecycleEligible(row.thread, action, archived.value)
  )
}
function batchDisabled(row: Row) {
  return (
    batchBusy.value ||
    lifecycleBusy.value ||
    !eligibleForBatch(row, batchAction.value) ||
    (!!batchRows.value.length && scopeKey(batchRows.value[0]) !== scopeKey(row)) ||
    (!batch.value.has(rowKey(row)) && batch.value.size >= batchLimit.value)
  )
}
const batchCandidates = computed(() =>
  groups.value
    .flatMap((group) => (view.value === 'directory' && isCollapsed(group) ? [] : group.rows))
    .filter((row) => eligibleForBatch(row, batchAction.value)),
)
const batchTarget = computed(
  () => batchRows.value[0] ?? batchCandidates.value.find((row) => row.target === selectedEnvironment.value),
)
const selectableBatch = computed(() => {
  const target = batchTarget.value
  return target
    ? batchCandidates.value.filter((row) => scopeKey(row) === scopeKey(target)).slice(0, batchLimit.value)
    : []
})
function selectBatchRows() {
  if (!batchBusy.value) batch.value = new Set(selectableBatch.value.map(rowKey))
}
const availableBatchTags = computed(() =>
  batchRows.value.length ? customTags(prefs.data(batchRows.value[0])) : [],
)
const needsBatchTag = computed(() => batchAction.value === 'tag-add' || batchAction.value === 'tag-remove')
const cannotCommitBatch = computed(() => {
  const rows = batchRows.value
  const action = batchAction.value
  return (
    batchBusy.value ||
    lifecycleBusy.value ||
    !rows.length ||
    rows.some((row) => !eligibleForBatch(row, action)) ||
    (!isLifecycleBatch(action) &&
      ((needsBatchTag.value && !batchTag.value) || !!prefs.busy.value[scopeKey(rows[0])]))
  )
})
watch(availableBatchTags, (tags) => {
  if (!tags.some((tag) => tag.id === batchTag.value)) batchTag.value = ''
})
async function commitBatch() {
  const rows = batchRows.value
  const action = batchAction.value
  if (!rows.length || rows.some((row) => scopeKey(row) !== scopeKey(rows[0]))) return
  if (isLifecycleBatch(action)) {
    if (batchBusy.value || lifecycleBusy.value) return
    const scope = rows[0]
    const wasArchived = archived.value
    const selection = filterSelection.value
    const originalQuery = query.value
    const current = () =>
      batchMode.value &&
      batchAction.value === action &&
      lifecycleScopeAvailable(scope) &&
      filterSelection.value === selection &&
      query.value === originalQuery
    batchBusy.value = true
    batchOutcome.value = null
    preferenceError.value = ''
    try {
      const results = await lifecycle.submitBatch(rows, action, wasArchived, current, (ref) =>
        batchCandidates.value.some((candidate) => rowKey(candidate) === rowKey(ref)),
      )
      if (!current()) return
      const subjects = new Map(rows.map((row) => [row.threadId, row]))
      const items = results.map((result) => ({
        ...result,
        title: subjects.get(result.threadId)!.thread.title,
      }))
      for (const result of results) {
        if (result.state === 'confirmed') applyLifecycleResult(subjects.get(result.threadId)!, action)
      }
      batchOutcome.value = { scope: { target: scope.target, epoch: scope.epoch }, items }
    } catch (error) {
      if (current()) preferenceError.value = (error as Error).message
    } finally {
      batchBusy.value = false
      batch.value.clear()
      schedule()
    }
    return
  }
  if (
    await changePreference(rows[0], (data) => {
      const result = applyBatch(
        { ...data, collapsed: [] },
        rows.map((row) => row.thread),
        action,
        batchTag.value,
      )
      const { collapsed: _, ...updated } = result
      Object.assign(data, updated)
    })
  )
    batch.value.clear()
}
function reorderable(row: Row) {
  return (
    !batchMode.value &&
    !archived.value &&
    !row.thread.needsAttention &&
    prefs.editable(row) &&
    !prefs.busy.value[scopeKey(row)] &&
    siblingsOf(row).length > 1
  )
}
function siblingsOf(row: Row) {
  return reorderPeers.value.get(rowKey(row)) ?? []
}
async function reorder(row: Row, target: Row, after?: boolean) {
  if (!reorderable(row) || scopeKey(row) !== scopeKey(target)) return
  const siblings = siblingsOf(row)
  const from = siblings.findIndex((candidate) => rowKey(candidate) === rowKey(row))
  const to = siblings.findIndex((candidate) => rowKey(candidate) === rowKey(target))
  if (from < 0 || to < 0 || from === to) return
  const order = siblings.map((candidate) => candidate.threadId)
  order.splice(from, 1)
  const destination = after === undefined ? to : order.indexOf(target.threadId) + Number(after)
  order.splice(destination, 0, row.threadId)
  if (
    await changePreference(row, (data) => {
      data.manualOrder = [...order, ...data.manualOrder.filter((id) => !order.includes(id))]
    })
  ) {
    sort.value = 'manual'
    if (prefs.temporary(row)) showToast('手动排序仅在本次连接中保留。')
  }
}
function move(row: Row, offset: number) {
  const siblings = siblingsOf(row)
  const index = siblings.findIndex((candidate) => rowKey(candidate) === rowKey(row))
  if (index < 0 || !siblings[index + offset]) return
  void reorder(row, siblings[index + offset])
}
function startDrag(row: Row, event: PointerEvent) {
  if (!event.isPrimary || drag.value || !reorderable(row)) return
  drag.value = { source: row, pointer: event.pointerId, after: false }
}
function moveDrag(event: PointerEvent) {
  const state = drag.value
  if (!state || state.pointer !== event.pointerId) return
  const entry = document
    .elementFromPoint(event.clientX, event.clientY)
    ?.closest<HTMLElement>('.thread-entry[data-session-key]')
  state.target = siblingsOf(state.source).find(
    (row) => rowKey(row) !== rowKey(state.source) && rowKey(row) === entry?.dataset.sessionKey,
  )
  if (entry && state.target) {
    const bounds = entry.getBoundingClientRect()
    state.after = event.clientY > bounds.top + bounds.height / 2
  }
  const bounds = list.value?.getBoundingClientRect()
  if (bounds && event.clientY < bounds.top + 24) list.value?.scrollBy(0, -14)
  else if (bounds && event.clientY > bounds.bottom - 24) list.value?.scrollBy(0, 14)
}
function endDrag(event: PointerEvent, cancel = false) {
  const state = drag.value
  if (!state || state.pointer !== event.pointerId) return
  drag.value = null
  const row = currentRow(state.source)
  if (row && !cancel && state.target) void reorder(row, state.target, state.after)
}
async function lookupRowTime(thread: ThreadSummary) {
  return thread.lastMessageAt ?? null
}
function rowIsUnread(row: Row) {
  return !!row.thread.lastAgentVersion && prefs.data(row).seen[row.threadId] !== row.thread.lastAgentVersion
}
function openRowInteraction(row: Row, event: MouseEvent) {
  const item = visiblePending.value.find((item) => rowKey(item) === rowKey(row))
  if (item) chooseInteraction(item, event)
}
function inputTime(row: (typeof refs.value)[number]) {
  return (
    row.thread.lastInputAt ??
    inputTimes.get(sessionKey(row.target, row.epoch, row.threadId)) ??
    row.thread.recencyAt ??
    0
  )
}
const visibleRows = computed(() =>
  filterAndSortRows(
    refs.value.filter(
      (row) =>
        tagMatches(row) &&
        (!directoryFilter.value || directoryPath(row.thread.cwd) === directoryFilter.value),
    ),
    filter.value,
    selectedEnvironment.value,
    prefs.data,
    inputTime,
    sort.value,
  ),
)
const groups = computed(() => sections(visibleRows.value, view.value, sort.value, inputTime))
const reorderPeers = computed(() => {
  const peers = new Map<string, Row[]>()
  for (const group of groups.value) {
    const tiers = new Map<string, Row[]>()
    for (const row of group.rows) {
      if (row.thread.needsAttention) continue
      const key = JSON.stringify([scopeKey(row), prefs.data(row).pins.includes(row.threadId)])
      const tier = tiers.get(key) ?? []
      tier.push(row)
      tiers.set(key, tier)
    }
    for (const tier of tiers.values()) {
      for (const row of tier) peers.set(rowKey(row), tier)
    }
  }
  return peers
})
const directories = computed(() =>
  [
    ...new Set(
      refs.value
        .filter((row) => !selectedEnvironment.value || row.target === selectedEnvironment.value)
        .map((row) => directoryPath(row.thread.cwd))
        .filter(Boolean),
    ),
  ].sort(compareDirectories),
)
const filterGroups = computed<SessionFilterGroup[]>(() => [
  ...(props.adapter.environmentLabels
    ? [
        {
          kind: 'device' as const,
          label: '设备',
          options: [
            { value: '', label: '全部' },
            ...environments.value.map((env) => ({ value: env.target, label: env.label })),
          ],
        },
      ]
    : []),
  {
    kind: 'status',
    label: '状态',
    options: [
      { value: 'all', label: '全部' },
      { value: 'attention', label: '待交互' },
      { value: 'loaded', label: '活跃会话' },
      { value: 'active', label: '运行中' },
      { value: 'idle', label: '空闲' },
      { value: 'unloaded', label: '未加载' },
      { value: 'attached', label: '已连接' },
      { value: 'pinned', label: '已置顶' },
      { value: 'todo', label: '待办' },
      { value: 'hidden', label: '已隐藏' },
      { value: 'unread', label: '未读' },
      { value: 'error', label: '异常' },
      { value: 'source-cli', label: 'CLI' },
      { value: 'source-other', label: '其他来源' },
      { value: 'archived', label: '已归档' },
    ],
  },
  {
    kind: 'directory',
    label: '目录',
    options: [
      { value: '', label: '全部' },
      ...directories.value.map((directory) => ({ value: directory, label: directory })),
    ],
  },
  {
    kind: 'tag',
    label: '标签',
    options: [
      { value: '', label: '全部' },
      { value: 'untagged', label: '无标签' },
      ...tagOptions.value.map((tag) => ({ value: tag.id, label: tag.label })),
    ],
  },
])
function selectSessionTab(tab: 'all' | 'active' | 'directory') {
  if (batchBusy.value || lifecycleBusy.value) return
  if (tab !== 'active') view.value = tab === 'directory' ? 'directory' : 'flat'
  filter.value = tab === 'active' ? 'loaded' : 'all'
}
const allFolded = computed(() => groups.value.length > 0 && groups.value.every(isCollapsed))
function toggleAllSections() {
  const fold = !allFolded.value
  for (const group of groups.value) {
    if (isCollapsed(group) !== fold) toggleSection(group)
  }
}
const scanScopes = computed(() =>
  catalog.value.flatMap((result) =>
    result.kind === 'ready' &&
    (!selectedEnvironment.value || result.page.target === selectedEnvironment.value) &&
    currentRowScope(result.page)
      ? [result.page]
      : [],
  ),
)
async function scan() {
  if (scanning.value) return
  if (archived.value) {
    await refresh()
    return
  }
  const scopes = scanScopes.value
  if (!scopes.length) return
  scanning.value = true
  scanNotice.value = ''
  try {
    const results = await Promise.allSettled(
      scopes.map(async (scope) => {
        if (!writeReady() || !currentRowScope(scope)) throw new Error('当前登录或运行环境已变化。')
        await props.adapter.scanCatalog(scope)
      }),
    )
    if (!active) return
    scanNotice.value = results.some((result) => result.status === 'rejected')
      ? '部分环境扫描未确认，正在同步会话目录。'
      : '扫描完成'
    await refresh()
  } finally {
    scanning.value = false
  }
}
watch([batchCandidates, batchLimit], ([candidates, limit]) => {
  if (batchBusy.value) return
  const visible = new Set(candidates.map(rowKey))
  batch.value = new Set([...batch.value].filter((key) => visible.has(key)).slice(0, limit))
})
const pageable = computed(() =>
  filter.value === 'loaded'
    ? []
    : catalog.value.flatMap((r) =>
        r.kind === 'ready' &&
        r.page.nextCursor &&
        (!targetFilter.value || targetFilter.value === r.page.target)
          ? [r.page]
          : [],
      ),
)
function clearSearch() {
  search.value = ''
  submitSearch()
}
function submitSearch() {
  clearTimeout(searchTimer)
  query.value = search.value.trim()
}
watch(search, () => {
  clearTimeout(searchTimer)
  searchTimer = window.setTimeout(submitSearch, 300)
})
async function loadMore(page: CatalogPage) {
  if (refreshScope || !page.nextCursor || paginationReads.has(page.target) || !identityCurrent()) return
  const key = scopeKey(page)
  const cursor = page.nextCursor
  const requested = catalogQuery.value
  const ctl = new AbortController()
  paginationReads.set(page.target, ctl)
  paginating.value.add(page.target)
  const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)])
  const current = () =>
    identityCurrent(signal) &&
    requested.search === catalogQuery.value.search &&
    requested.archived === catalogQuery.value.archived &&
    currentRowScope(page)
  try {
    const next = await props.adapter.readCatalogPage(page, requested, cursor, signal)
    if (!current()) return
    const existing = catalog.value.find(
      (item) => item.kind === 'ready' && scopeKey(item.page) === key && item.page.nextCursor === cursor,
    )
    if (!existing || existing.kind !== 'ready' || next.target !== page.target || next.epoch !== page.epoch)
      return
    if (next.nextCursor === cursor) throw new Error('会话分页未推进。')
    catalog.value = catalog.value.map((item) =>
      item === existing
        ? {
            kind: 'ready',
            page: {
              ...existing.page,
              rows: [...new Map([...next.rows, ...existing.page.rows].map((row) => [row.id, row])).values()],
              nextCursor: next.nextCursor,
              loadedIds: [...new Set([...existing.page.loadedIds, ...next.loadedIds])],
              loadedComplete: existing.page.loadedComplete && next.loadedComplete,
            },
          }
        : item,
    )
    pageCounts.set(key, (pageCounts.get(key) ?? 1) + 1)
  } catch (e) {
    if (!current()) return
    if (e instanceof ApiError && [403, 404].includes(e.status)) {
      pendingDeniedTargets.value.add(page.target)
      pending.value = pending.value.filter((index) => index.target !== page.target)
      catalog.value = catalog.value.filter((item) =>
        item.kind === 'ready' ? item.page.target !== page.target : item.target !== page.target,
      )
      if (selected.value?.target === page.target) reader.reset()
      schedule()
    } else report(e)
  } finally {
    if (paginationReads.get(page.target) === ctl) {
      paginationReads.delete(page.target)
      paginating.value.delete(page.target)
    }
  }
}
function scrollSessionList() {
  const el = list.value
  if (!el) return
  const down = el.scrollTop > previousListTop
  previousListTop = el.scrollTop
  if (!down || refreshScope || el.scrollHeight - el.scrollTop - el.clientHeight > 120) return
  const next = pageable.value.find((item) => !paginationReads.has(item.target))
  if (next) void loadMore(next)
}
function cancelPagination() {
  for (const ctl of paginationReads.values()) ctl.abort()
  paginationReads.clear()
  paginating.value.clear()
}
watch(
  [query, archived],
  () => {
    pageCounts.clear()
    catalog.value = []
    cancelPagination()
    refreshScope?.abort()
    schedule()
  },
  { flush: 'sync' },
)
watch(
  archived,
  (isArchived) => {
    dismissOpenSession()
    reader.reset()
    if (batchAction.value === 'archive' && isArchived) batchAction.value = 'unarchive'
    if (batchAction.value === 'unarchive' && !isArchived) batchAction.value = 'archive'
  },
  { flush: 'sync' },
)
watch([view, sort, filterSelection], () => list.value?.scrollTo(0, 0))
watch([filter, targetFilter, query, tagFilter, directoryFilter], () => {
  batch.value.clear()
  batchOutcome.value = null
})
watch([filter, targetFilter, query, tagFilter, directoryFilter, view, batchMode], () => {
  drag.value = null
})
watch(batchMode, () => {
  quickActionsRow.value = null
  batch.value.clear()
  batchOutcome.value = null
})
watch(batchAction, () => {
  batchOutcome.value = null
})
watch(directories, (items) => {
  if (directoryFilter.value && !items.includes(directoryFilter.value)) directoryFilter.value = ''
})
const current = computed(() => (selected.value ? currentRow(selected.value) : undefined))
const selectedPending = computed(() =>
  visiblePending.value.find((row) => selected.value && rowKey(row) === rowKey(selected.value)),
)
const shortcutIds = computed<QuickActionId[]>(() => {
  const row = current.value
  if (!row) return []
  const ids: QuickActionId[] = ['search', 'details', 'latest', 'operations']
  if (lifecycleScopeAvailable(row)) ids.push('copyId', 'resume', 'manageSession')
  if (prefs.editable(row) && !archived.value) ids.push('pin')
  if (selectedPending.value && !archived.value) ids.push('pending')
  return ids
})
function executeShortcut(id: QuickActionId) {
  const row = current.value
  if (!row || !shortcutIds.value.includes(id)) return
  shortcutsOpen.value = false
  switch (id) {
    case 'search':
      messageSearchOpen.value = true
      break
    case 'details':
      detailRef.value = row
      break
    case 'operations':
      openCommandRecords()
      break
    case 'pin':
      void togglePin(row)
      break
    case 'pending':
      if (selectedPending.value) chooseInteraction(selectedPending.value)
      break
    case 'latest':
      reader.following.value = true
      if (chat.value) chat.value.scrollTop = chat.value.scrollHeight
      void open(row, true)
      break
    case 'manageSession':
    case 'copyId':
    case 'resume':
      openManagement(row, chatHeader.value?.menuButton() ?? null)
      if (id !== 'manageSession') void copyManaged(id === 'resume')
      break
  }
}
const statusThread = computed(() => commands.control.value?.thread ?? current.value?.thread)
const sessionEntry = computed(() => {
  const row = current.value
  if (!row || archived.value || !lifecycleCurrent(row)) return null
  if (row.loaded === true && commands.control.value?.thread.attached === false)
    return { row, action: 'attach' as const }
  if (row.loaded === false && lifecycleEligible(row.thread, 'resume', false))
    return { row, action: 'resume' as const }
  return null
})
const lifecyclePending = computed(() => (selected.value ? lifecycle.pendingFor(selected.value) : []))
watch([selected, archived], () => {
  lifecycleError.value = ''
})
async function enterSession() {
  const entry = sessionEntry.value
  if (!entry || lifecycleBusy.value || lifecyclePending.value.length) return
  const { row, action } = entry
  lifecycleError.value = ''
  const current = () => sameSelection(row) && lifecycleCurrent(row)
  const eligible = () => {
    const latest = sessionEntry.value
    return !!latest && latest.action === action && rowKey(latest.row) === rowKey(row)
  }
  try {
    const result = await lifecycle.submit({ kind: 'resume', scope: row }, current, eligible)
    if (result && action === 'attach') await commands.refresh(true)
    else if (result) openLifecycleResult(row, result, row.threadId)
  } catch (e) {
    if (sameSelection(row)) lifecycleError.value = (e as Error).message
  } finally {
    schedule()
  }
}
async function checkLifecycle() {
  const scope = selected.value
  if (!scope || lifecycleBusy.value) return
  lifecycleError.value = ''
  try {
    const results = await lifecycle.inspect(scope, () => sameSelection(scope) && lifecycleCurrent(scope))
    const confirmed = results.find((item) => item.state === 'confirmed')
    if (confirmed) openLifecycleResult(scope, confirmed, scope.threadId)
    else schedule()
  } catch (e) {
    if (sameSelection(scope)) lifecycleError.value = (e as Error).message
  }
}
const usage = useUsage(async (scope, signal) => {
  if (!identityCurrent(signal)) throw new Error('身份已变化。')
  const result = await props.adapter.readLimits(scope, signal)
  if (!identityCurrent(signal) || !currentRowScope(scope)) throw new Error('身份或运行环境已变化。')
  return result
})
const quota = computed(() => usage.value(selected.value))
function pullUsage() {
  const scope = selected.value
  if (scope && !archived.value && currentRowScope(scope)) void usage.pull(scope)
}
watch([selected, archived], pullUsage)
const visiblePending = computed(() =>
  pending.value.flatMap((index) =>
    index.items.map((item) => ({
      ...item,
      target: index.target,
      epoch: index.epoch,
      revision: index.revision,
      complete: index.complete,
    })),
  ),
)
const pendingOutsideList = computed(() => {
  const visible = new Set(visibleRows.value.map(rowKey))
  return visiblePending.value.filter((item) => !visible.has(rowKey(item)))
})
const interactionDock = ref<InstanceType<typeof InteractionDock> | null>(null)
const pendingDeniedTargets = ref(new Set<string>())
const inlinePresented = reactive(new Set<string>())
const inlineTarget = ref<HTMLElement | null>(null)
type PendingRow = (typeof visiblePending.value)[number]
const pendingIdentity = (row: PendingRow, request: string) =>
  JSON.stringify([row.target, row.epoch, row.threadId, request])
const dockInteractions = computed(() => appearance.value.autoInteractionPopup)
watch(dockInteractions, () => inlinePresented.clear())
const activeInteraction = computed(() => {
  if (dockInteractions.value || archived.value || !selected.value) return undefined
  return visiblePending.value.find(
    (row) =>
      rowKey(row) === rowKey(selected.value!) &&
      row.pendingKeys.some((key) => !inlinePresented.has(pendingIdentity(row, key))),
  )
})
function pendingSource(row: PendingRow): RequestSource {
  return {
    scope: { target: row.target, epoch: row.epoch, threadId: row.threadId },
    title: row.title,
    environment: props.adapter.environmentLabels ? label(row.target) : undefined,
    keys: row.pendingKeys,
    revision: row.revision,
    uncertain: row.pendingUncertain,
  }
}
const pendingSources = computed(() => visiblePending.value.map(pendingSource))
function chooseInteraction(row: PendingRow, event?: MouseEvent) {
  if (dockInteractions.value)
    interactionDock.value?.open(pendingSource(row), event?.currentTarget as HTMLElement | null)
  else {
    for (const key of row.pendingKeys) inlinePresented.delete(pendingIdentity(row, key))
    void open(row)
  }
}
function closeInlineInteraction() {
  const row = activeInteraction.value
  if (row) for (const key of row.pendingKeys) inlinePresented.add(pendingIdentity(row, key))
  schedule()
}
function interactionConnected(row: EnvironmentScope) {
  return (
    environments.value.some(
      (env) => env.target === row.target && env.manageable && env.connection === 'online',
    ) &&
    (!versions.value || versions.value[row.target]?.epoch === row.epoch)
  )
}
function interactionStatus(scope: SessionRef): RequestScopeStatus {
  const env = environments.value.find(({ target }) => target === scope.target)
  const version = versions.value?.[scope.target]
  if (
    !active ||
    (environmentLoaded.value && !env?.manageable) ||
    pendingDeniedTargets.value.has(scope.target) ||
    (version && version.epoch !== scope.epoch)
  )
    return 'gone'
  const index = pending.value.find(({ target, epoch }) => target === scope.target && epoch === scope.epoch)
  if (!interactionConnected(scope) || !writeReady() || !index?.complete) return 'waiting'
  return index.items.some(({ threadId }) => threadId === scope.threadId) ? 'ready' : 'done'
}
async function readInteraction(
  scope: SessionRef,
  signal: AbortSignal,
  current: () => boolean,
): Promise<RequestWindowSnapshot> {
  const view = await props.adapter.readInteractions(scope, signal)
  const unsettled = await commands.inspectInteractions(scope, view.operations, signal, current)
  return {
    ...view,
    permitted: view.attached && view.permitted,
    complete: !view.pendingUncertain,
    blocked: unsettled || view.pendingUncertain,
  }
}
async function respondInteraction(
  scope: SessionRef,
  request: Pending,
  answer: Answer,
  current: () => boolean,
) {
  const result = await commands.respond(scope, request, answer, current)
  // A small, scoped pending-index read can confirm disappearance before
  // the next full catalog/detail refresh. It still checks the local identity,
  // epoch, completeness and the native revision in refreshChangedPending.
  void refreshChangedPending(scope)
  return result
}
function interactionDenied(scope: SessionRef, error: ApiError) {
  if (error.status === 401) expire()
  else forgetForbidden(scope)
}
watch(visiblePending, (rows) => {
  const live = new Set(rows.flatMap((row) => row.pendingKeys.map((key) => pendingIdentity(row, key))))
  for (const key of inlinePresented) if (!live.has(key)) inlinePresented.delete(key)
})
function label(target: string) {
  return environments.value.find((env) => env.target === target)?.label ?? target
}
function expire() {
  if (!active) return
  active = false
  for (const ctl of pendingReads.values()) ctl.abort()
  refreshScope?.abort()
  cancelPagination()
  reader.reset()
  stream?.close()
  prefs.prune([])
  usage.prune([])
  drafts.clear()
  outgoing.value = []
  interactionDock.value?.clear()
  inlinePresented.clear()
  emit('expired')
}
function identityCurrent(signal?: AbortSignal) {
  return active && props.identityCurrent(props.identity, signal)
}
function writeReady(signal?: AbortSignal) {
  return active && !recovering.value && props.identityWriteReady(props.identity, signal)
}
async function verifyClipboard(signal: AbortSignal) {
  if (!active || signal.aborted) return false
  const verified = await props.verifySensitive(props.identity, signal)
  return verified && identityCurrent(signal)
}
function report(e: unknown) {
  if (e instanceof ApiError && e.status === 401) expire()
  else error.value = (e as Error).message
}
function forgetForbidden(scope: SessionRef) {
  if (restoredRow.value && rowKey(restoredRow.value) === rowKey(scope)) restoredRow.value = null
  const sameEnvironment = (ref: EnvironmentScope) => scope.target === ref.target && scope.epoch === ref.epoch
  catalog.value = catalog.value.map((result) => {
    if (result.kind !== 'ready' || !sameEnvironment(result.page)) return result
    const page = result.page
    return {
      kind: 'ready',
      page: {
        ...page,
        rows: page.rows.filter((row) => row.id !== scope.threadId),
        loadedIds: page.loadedIds.filter((id) => id !== scope.threadId),
      },
    }
  })
  pending.value = pending.value.map((index) =>
    sameEnvironment(index)
      ? { ...index, items: index.items.filter((item) => item.threadId !== scope.threadId) }
      : index,
  )
  outgoing.value = outgoing.value.filter((item) => rowKey(item.scope) !== rowKey(scope))
  drafts.updateDraft(scope.target, scope.epoch, scope.threadId, '')
  drafts.updateImages(scope.target, scope.epoch, scope.threadId, [])
  error.value = '会话授权已变化，正在重新核对目录。'
  schedule()
}
function open(ref: SessionRef, keep = false) {
  if (!keep) {
    rememberedSession = null
    if (restoredRow.value && rowKey(restoredRow.value) !== rowKey(ref)) restoredRow.value = null
    mobileChat.value = true
    saveOpenSession(props.identity, ref, archived.value)
  }
  return reader.load(ref, keep ? 'latest' : 'open')
}
function dismissOpenSession() {
  rememberedSession = null
  clearOpenSession()
}
function backToList() {
  dismissOpenSession()
  mobileChat.value = false
}
watch(selected, (scope) => {
  if (!scope && active) {
    restoredRow.value = null
    backToList()
  }
})
async function restoreOpenSession(scope: EnvironmentScope, signal: AbortSignal) {
  const saved = rememberedSession
  if (!saved) return
  if (scope.epoch !== saved.epoch) {
    dismissOpenSession()
    return
  }
  try {
    let row = currentRow(saved)
    if (!row) {
      const page = await props.adapter.readCatalogPage(
        saved,
        { search: saved.threadId, archived: saved.archived },
        null,
        signal,
      )
      if (rememberedSession !== saved || !identityCurrent(signal)) return
      if (!currentRowScope(saved)) return
      const thread = page.rows.find((entry) => entry.id === saved.threadId)
      if (thread) {
        row = {
          ...saved,
          thread,
          label: label(saved.target),
          loaded: page.loadedIds.includes(saved.threadId) ? true : page.loadedComplete ? false : null,
        }
        restoredRow.value = row
      }
    }
    if (rememberedSession !== saved || !identityCurrent(signal) || !currentRowScope(saved)) return
    if (row) void open(row)
    else dismissOpenSession()
  } catch (e) {
    if (!active || signal.aborted || rememberedSession !== saved) return
    if (e instanceof ApiError && [403, 404].includes(e.status)) dismissOpenSession()
    else report(e)
  }
}
function markSeen(ref: SessionRef) {
  const row = currentRow(ref)
  if (
    active &&
    row &&
    document.visibilityState === 'visible' &&
    prefs.loaded(row) &&
    row.thread.lastAgentVersion &&
    prefs.data(row).seen[row.threadId] !== row.thread.lastAgentVersion
  ) {
    const version = row.thread.lastAgentVersion
    void changePreference(row, (data) => {
      data.seen[row.threadId] = version
    })
  }
}
async function refresh() {
  if (!active) return
  if (refreshScope) {
    refreshAgain = true
    return
  }
  cancelPagination()
  const ctl = (refreshScope = new AbortController())
  refreshing.value = true
  const requested = catalogQuery.value
  const initial = !environmentLoaded.value
  const currentRefresh = () =>
    identityCurrent(ctl.signal) &&
    requested.search === catalogQuery.value.search &&
    requested.archived === catalogQuery.value.archived
  const completedDepths = new Map<string, number>()
  const pageFailures: string[] = []
  const indexFailures = new Set<string>()
  const deniedTargets = new Set<string>()
  const resultTarget = (result: EnvironmentCatalogResult) =>
    result.kind === 'ready' ? result.page.target : result.target
  const replaceCatalog = (target: string, result: EnvironmentCatalogResult) => {
    catalog.value = [...catalog.value.filter((item) => resultTarget(item) !== target), result]
  }
  try {
    if (!(await props.revalidateRecovery(props.identity, ctl.signal)) || !currentRefresh()) return
    const env = await props.adapter.listEnvironments(ctl.signal)
    if (!(await props.revalidateRecovery(props.identity, ctl.signal)) || !currentRefresh()) return
    const allowed = new Set(env.filter((e) => e.manageable && e.connection === 'online').map((e) => e.target))
    if (
      initial &&
      Object.keys(versions.value ?? {}).some((target) => !env.some((item) => item.target === target))
    )
      refreshAgain = true
    environments.value = env
    environmentLoaded.value = true
    catalog.value = catalog.value.filter((item) => allowed.has(resultTarget(item)))
    pending.value = pending.value.filter((index) => allowed.has(index.target))
    const chosen = selected.value
    if (chosen && !allowed.has(chosen.target)) reader.reset()
    if (
      rememberedSession &&
      !env.some((item) => item.target === rememberedSession!.target && item.manageable)
    )
      dismissOpenSession()
    if (targetFilter.value && !env.some((item) => item.target === targetFilter.value)) targetFilter.value = ''
    for (const target of allowed) {
      if (!catalog.value.some((item) => resultTarget(item) === target))
        replaceCatalog(target, { kind: 'loading', target })
    }
    // A fresh authorized environment list confirms the Web connection. Device
    // failures are independent and never wait on a peer's native request.
    confirmReadConnection()
    const priority = rememberedSession?.target ?? requestedNotification?.target ?? selected.value?.target
    const queue = [...allowed].sort((a, b) => Number(b === priority) - Number(a === priority)).values()
    const settledIndex = async (scope: EnvironmentScope, signal: AbortSignal) => {
      try {
        return { index: await props.adapter.readPendingIndex(scope, signal), error: null }
      } catch (error) {
        return { index: null, error }
      }
    }
    const scopeValid = (scope: EnvironmentScope) =>
      allowed.has(scope.target) && (!versions.value || versions.value[scope.target]?.epoch === scope.epoch)
    function publishIndex(
      target: string,
      epoch: string | undefined,
      snapshot: PendingIndexSnapshot | null | undefined,
    ) {
      pendingDeniedTargets.value.delete(target)
      const previous = pending.value.find((item) => item.target === target && item.epoch === epoch)
      const version = versions.value?.[target]
      const index = snapshot
      const accepted =
        index?.complete &&
        previous?.complete &&
        previous.revision > index.revision &&
        (!version || previous.revision >= version.revision)
          ? previous
          : index?.complete && (!version || index.revision >= version.revision)
            ? index
            : previous
              ? { ...previous, complete: false }
              : null
      pending.value = [
        ...pending.value.filter((item) => item.target !== target),
        ...(accepted ? [accepted] : []),
      ]
    }
    function denyTarget(target: string) {
      deniedTargets.add(target)
      pendingDeniedTargets.value.add(target)
      pending.value = pending.value.filter((index) => index.target !== target)
      replaceCatalog(target, { kind: 'unavailable', target })
      if (selected.value?.target === target) reader.reset()
      if (rememberedSession?.target === target) dismissOpenSession()
      loading.value = false
    }
    async function readTarget(target: string) {
      const targetCtl = new AbortController()
      const signal = AbortSignal.any([ctl.signal, targetCtl.signal, AbortSignal.timeout(12000)])
      const known = versions.value?.[target]
      let indexScope = known ? { target, epoch: known.epoch } : null
      // Known epochs allow pending state and first page to be fetched in
      // parallel. Both endpoints independently authorize the current owner.
      let indexRead = indexScope ? settledIndex(indexScope, signal) : null
      let page: CatalogPage | null = null
      let activePage: CatalogPage | null = null
      let earlySelection: string | null = null
      let depth = 1
      // The loaded projection is independent of the native historical catalog.
      // Empty/search/archive views retain the authoritative native pagination.
      if (!requested.archived && !requested.search) {
        try {
          activePage = await props.adapter.readActiveCatalog(target, signal)
          if (!currentRefresh() || !scopeValid(activePage)) return
          if (!indexScope || indexScope.epoch !== activePage.epoch) {
            indexScope = { target, epoch: activePage.epoch }
            indexRead = settledIndex(indexScope, signal)
          }
          const activity = await indexRead
          if (!currentRefresh() || !scopeValid(activePage)) return
          if (activity?.error instanceof ApiError && [401, 403, 404].includes(activity.error.status))
            throw activity.error
          if (
            activity?.index &&
            activePage.rows.length &&
            (await props.revalidateRecovery(props.identity, ctl.signal)) &&
            currentRefresh() &&
            scopeValid(activePage)
          ) {
            publishIndex(target, activePage.epoch, activity.index)
            // Retain only prior passive history for this still-authorized epoch
            // until the new bounded native page arrives; do not keep stale live state.
            const old = catalog.value.find((item) => item.kind === 'ready' && resultTarget(item) === target)
            const passive =
              old?.kind === 'ready' && old.page.epoch === activePage.epoch
                ? old.page.rows.filter(
                    (row) => !old.page.loadedIds.includes(row.id) && !activePage!.loadedIds.includes(row.id),
                  )
                : []
            replaceCatalog(target, {
              kind: 'ready',
              page: { ...activePage, rows: [...activePage.rows, ...passive] },
            })
            loading.value = false
            void prefs.pull(activePage, versions.value?.[target]?.preferencesRevision ?? 0)
            if (
              rememberedSession?.target === target &&
              activePage.loadedIds.includes(rememberedSession.threadId)
            ) {
              await restoreOpenSession(activePage, signal)
              earlySelection = selected.value ? rowKey(selected.value) : null
            }
          }
        } catch (error) {
          if (!currentRefresh()) return
          if (error instanceof ApiError && error.status === 401) throw error
          if (error instanceof ApiError && [403, 404].includes(error.status)) {
            denyTarget(target)
            targetCtl.abort()
            return
          }
          activePage = null
        }
      }
      try {
        page = await props.adapter.readTargetCatalog(target, requested, signal)
        if (!currentRefresh()) return
        if (!scopeValid(page)) {
          schedule()
          return
        }
        if (!indexScope || indexScope.epoch !== page.epoch) {
          indexScope = { target, epoch: page.epoch }
          indexRead = settledIndex(indexScope, signal)
        }
        const count = pageCounts.get(scopeKey(page)) ?? 1
        const seen = new Set<string>()
        try {
          for (let i = 1; i < count && page.nextCursor; i++) {
            const cursor: string = page.nextCursor
            if (seen.has(cursor)) throw new Error('会话分页未推进')
            seen.add(cursor)
            const next = await props.adapter.readCatalogPage(page, requested, cursor, signal)
            if (next.target !== page.target || next.epoch !== page.epoch || next.nextCursor === cursor)
              throw new Error('会话分页已变化')
            page = {
              ...page,
              rows: [...new Map([...next.rows, ...page.rows].map((row) => [row.id, row])).values()],
              nextCursor: next.nextCursor,
              loadedIds: [...new Set([...page.loadedIds, ...next.loadedIds])],
              loadedComplete: page.loadedComplete && next.loadedComplete,
            }
            depth++
          }
        } catch (error) {
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) throw error
          pageFailures.push(label(target) + '：历史目录暂不可用')
        }
      } catch (error) {
        if (ctl.signal.aborted || !currentRefresh()) return
        if (error instanceof ApiError && error.status === 401) throw error
        if (error instanceof ApiError && [403, 404].includes(error.status)) {
          denyTarget(target)
          targetCtl.abort()
          return
        }
        if (activePage) pageFailures.push(label(target) + '：历史目录暂不可用')
        page = activePage
      }
      if (activePage && page && activePage !== page && activePage.epoch === page.epoch)
        page = mergeActiveCatalog(activePage, page)
      const result = indexRead ? await indexRead : null
      if (!currentRefresh()) return
      if (result?.error instanceof ApiError && result.error.status === 401) throw result.error
      if (result?.error || !result) {
        indexFailures.add(target)
        if (
          (result?.error instanceof ApiError && [403, 404].includes(result.error.status)) ||
          (initial && allowed.size > 1)
        )
          deniedTargets.add(target)
      }
      if (!(await props.revalidateRecovery(props.identity, ctl.signal)) || !currentRefresh()) return
      if (deniedTargets.has(target)) {
        denyTarget(target)
        return
      }
      if (page && !scopeValid(page)) {
        schedule()
        return
      }
      if (indexScope && !scopeValid(indexScope)) {
        schedule()
        return
      }
      publishIndex(target, indexScope?.epoch, result?.index)
      const before = selected.value
      if (!page) {
        replaceCatalog(target, { kind: 'unavailable', target })
        if (before?.target === target && !indexScope) reader.reset()
        loading.value = false
        return
      }
      replaceCatalog(target, { kind: 'ready', page })
      completedDepths.set(scopeKey(page), depth)
      loading.value = false
      void prefs.pull(page, versions.value?.[target]?.preferencesRevision ?? 0)
      confirmReadConnection()
      const notification = requestedNotification
      if (notification?.target === target && !requested.archived && !requested.search) {
        requestedNotification = null
        if (props.adapter.environmentLabels) targetFilter.value = target
        const row = refs.value.find(
          (entry) =>
            entry.target === target && entry.threadId === notification.threadId && entry.loaded === true,
        )
        if (row && currentRowScope(row)) {
          void open(row)
          return
        }
      }
      // Only the selected target's own authorized page/index is needed to
      // restore its history. A slow peer cannot hold this operation open.
      if (rememberedSession?.target === target) await restoreOpenSession(page, signal)
      if (!currentRefresh()) return
      if (
        before?.target === target &&
        selected.value &&
        rowKey(selected.value) === rowKey(before) &&
        rowKey(before) !== earlySelection
      ) {
        if (before.epoch !== page.epoch) reader.reset()
        else if (current.value) {
          void open(before, true)
          void commands.refresh()
          pullUsage()
        }
      }
    }
    const worker = async () => {
      for (const target of queue) {
        if (!currentRefresh()) return
        await readTarget(target)
      }
    }
    await Promise.all(Array.from({ length: Math.min(3, allowed.size) }, worker))
    if (!currentRefresh()) return
    for (const target of deniedTargets) allowed.delete(target)
    const preferenceScopes = catalog.value.flatMap((result) => (result.kind === 'ready' ? [result.page] : []))
    prefs.prune(preferenceScopes)
    usage.prune([...preferenceScopes, ...pending.value].filter(scopeValid))
    const authorizedVersions: EnvironmentVersions = Object.fromEntries(
      Object.entries(versions.value ?? {}).filter(([target]) => allowed.has(target)),
    )
    for (const scope of preferenceScopes)
      authorizedVersions[scope.target] = { epoch: scope.epoch, revision: 0 }
    outgoing.value = outgoing.value.filter(
      (item) =>
        allowed.has(item.scope.target) &&
        (!authorizedVersions[item.scope.target] ||
          authorizedVersions[item.scope.target].epoch === item.scope.epoch),
    )
    drafts.prune(
      authorizedVersions,
      new Set(
        env.filter((item) => item.manageable && !deniedTargets.has(item.target)).map((item) => item.target),
      ),
    )
    for (const key of batch.value) if (!refs.value.some((row) => rowKey(row) === key)) batch.value.delete(key)
    if (editor.value && !currentRow(editor.value.row)) editor.value = null
    const live = new Set(preferenceScopes.map(scopeKey))
    pageCounts.clear()
    for (const [key, depth] of completedDepths) if (live.has(key)) pageCounts.set(key, depth)
    for (const row of refs.value)
      inputTimes.set(sessionKey(row.target, row.epoch, row.threadId), inputTime(row))
    for (const key of inputTimes.keys()) {
      const [target, epoch] = JSON.parse(key) as [string, string, string]
      if (!live.has(scopeKey({ target, epoch }))) inputTimes.delete(key)
    }
    error.value = [...pageFailures, indexFailures.size ? '部分待办暂不可用' : ''].filter(Boolean).join(' · ')
    if (
      requestedNotification &&
      !env.some((item) => item.target === requestedNotification?.target && item.manageable)
    )
      requestedNotification = null
    if (
      chosen &&
      selected.value &&
      rowKey(chosen) === rowKey(selected.value) &&
      (!allowed.has(chosen.target) ||
        (authorizedVersions[chosen.target] && authorizedVersions[chosen.target].epoch !== chosen.epoch))
    )
      reader.reset()
  } catch (e) {
    if (active && !ctl.signal.aborted) report(e)
  } finally {
    if (refreshScope === ctl) {
      refreshScope = undefined
      refreshing.value = false
      loading.value = false
      if (refreshAgain) {
        refreshAgain = false
        schedule()
      }
    }
  }
}
function schedule() {
  if (!active || refreshTimer !== undefined) return
  refreshTimer = window.setTimeout(() => {
    refreshTimer = undefined
    void refresh()
  }, 250)
}
const pendingReads = new Map<string, AbortController>()
async function refreshChangedPending(scope: EnvironmentScope) {
  if (pendingReads.has(scope.target) || pendingReads.size >= 3) return
  const ctl = new AbortController()
  pendingReads.set(scope.target, ctl)
  const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(12000)])
  try {
    const index = await props.adapter.readPendingIndex(scope, signal)
    if (!identityCurrent(signal)) return
    const version = versions.value?.[scope.target]
    if (!version || version.epoch !== scope.epoch || version.revision > index.revision || !index.complete)
      return
    if (pendingDeniedTargets.value.has(scope.target) || !interactionConnected(scope)) return
    const existing = pending.value.find((item) => item.target === scope.target)
    if (existing && existing.epoch === scope.epoch && existing.revision > index.revision) return
    pending.value = [...pending.value.filter((item) => item.target !== scope.target), index]
  } catch (error) {
    if (!active || signal.aborted) return
    if (error instanceof ApiError && error.status === 401) expire()
    else if (
      error instanceof ApiError &&
      [403, 404].includes(error.status) &&
      versions.value?.[scope.target]?.epoch === scope.epoch
    ) {
      pendingDeniedTargets.value.add(scope.target)
      pending.value = pending.value.filter((item) => item.target !== scope.target)
    }
  } finally {
    pendingReads.delete(scope.target)
  }
}
function event(event: WorkspaceEvent) {
  if (!identityCurrent()) return
  if (event.kind === 'transcript') {
    if (!reader.acceptLive(event)) {
      reader.clearLive()
      stream?.selectTranscript(selected.value, true)
    }
    return
  }
  if (event.kind === 'versions') {
    const previous = versions.value
    const coveredByInitialRead = !previous && !environmentLoaded.value && !!refreshScope
    versions.value = event.versions
    outgoing.value = outgoing.value.filter(
      (item) =>
        !event.versions[item.scope.target] || event.versions[item.scope.target].epoch === item.scope.epoch,
    )
    const chosen = selected.value
    if (chosen && event.versions[chosen.target]?.epoch !== chosen.epoch) {
      reader.reset()
    }
    pending.value = pending.value.filter((index) => event.versions[index.target]?.epoch === index.epoch)
    catalog.value = catalog.value.filter(
      (r) => r.kind !== 'ready' || event.versions[r.page.target]?.epoch === r.page.epoch,
    )
    drafts.prune(
      event.versions,
      new Set(environments.value.filter((item) => item.manageable).map((item) => item.target)),
    )
    const scopes = Object.entries(event.versions).map(([target, version]) => ({
      target,
      epoch: version.epoch,
    }))
    prefs.prune(scopes)
    usage.prune(scopes)
    for (const scope of scopes) {
      const before = previous?.[scope.target]
      if (
        before?.epoch === scope.epoch &&
        before.revision < event.versions[scope.target].revision &&
        interactionConnected(scope)
      )
        void refreshChangedPending(scope)
    }
    if (coveredByInitialRead) return
  } else {
    for (const ctl of pendingReads.values()) ctl.abort()
    versions.value = null
    emit('degraded')
    usage.disconnected()
    pending.value = pending.value.map((index) => ({ ...index, complete: false }))
  }
  schedule()
}
function syncLiveSelection() {
  stream?.selectTranscript(!archived.value && (!mobile.value || mobileChat.value) ? selected.value : null)
}
watch([selected, archived, mobile, mobileChat], syncLiveSelection)
onMounted(() => {
  narrow.addEventListener('change', updateViewport)
  window.addEventListener('keydown', stopShortcut)
  window.addEventListener(READ_CONNECTION_LOST, connectionLost)
  window.addEventListener(READ_CONNECTION_RESTORED, connectionRestored)
  window.addEventListener('resize', updateViewport)
  window.visualViewport?.addEventListener('resize', updateViewport)
  window.visualViewport?.addEventListener('scroll', updateViewport)
  updateViewport()
  stream = props.adapter.subscribe(props.identity, event)
  syncLiveSelection()
  void refresh()
  interval = window.setInterval(() => {
    schedule()
    for (const result of catalog.value)
      if (result.kind === 'ready' && versions.value?.[result.page.target]?.preferencesRevision === undefined)
        void prefs.pull(result.page, 0, true)
  }, 10000)
})
onBeforeUnmount(() => {
  narrow.removeEventListener('change', updateViewport)
  window.removeEventListener('keydown', stopShortcut)
  window.removeEventListener(READ_CONNECTION_LOST, connectionLost)
  window.removeEventListener(READ_CONNECTION_RESTORED, connectionRestored)
  window.removeEventListener('resize', updateViewport)
  window.visualViewport?.removeEventListener('resize', updateViewport)
  window.visualViewport?.removeEventListener('scroll', updateViewport)
  cancelAnimationFrame(viewportFrame)
  active = false
  for (const ctl of pendingReads.values()) ctl.abort()
  refreshScope?.abort()
  cancelPagination()
  usage.prune([])
  reader.reset()
  stream?.close()
  clearTimeout(refreshTimer)
  clearTimeout(searchTimer)
  clearTimeout(toastTimer)
  clearInterval(interval)
})
</script>
<template>
  <WorkspaceFrame
    @pointerdown.capture="closeQuickActionsOutside"
    class="unified-reader"
    :inert="shellModal"
    :list-width="appearance.width"
    :rail-expanded="appearance.railExpanded"
    :mobile="mobile"
    :mobile-chat="mobileChat"
    :mobile-rail-open="mobileRailOpen"
    :content-inactive="lifecycleModal || !!activePanel || !!editor || shortcutsOpen"
    :style="{
      '--app-height': usableHeight ? usableHeight + 'px' : '100dvh',
      '--app-top': usableTop + 'px',
    }"
    @close-rail="closeRail"
  >
    <template #rail>
      <ToolRail
        :inert="lifecycleModal || settingsBusy || connectionsLocked || (mobile && !!activePanel)"
        :expanded="mobile ? mobileRailOpen : appearance.railExpanded"
        :drawer="mobile && mobileRailOpen"
        :mobile="mobile"
        :attention-count="visiblePending.length"
        :can-devices="canDevices"
        :can-manage-connections="canManageConnections"
        :can-manage-users="canManageUsers"
        :can-support="canSupport"
        :restricted="false"
        :preference-notice="''"
        :active-panel="activePanel"
        @toggle="toggleRail"
        @action="navigate"
      />
    </template>
    <template #sessions>
      <WorkspaceListHeader
        ref="listHeader"
        :title="
          filter === 'loaded'
            ? '活跃会话'
            : filter === 'attention'
              ? '待处理中心'
              : filter === 'archived'
                ? '归档会话'
                : filter === 'unloaded'
                  ? '未加载会话'
                  : '会话'
        "
        :mobile="mobile"
        :rail-open="mobileRailOpen"
        @open-rail="openRail"
      >
        <template v-if="mobile && !mobileChat" #account>
          <slot name="account" :connection-state="accountConnectionState" />
        </template>
      </WorkspaceListHeader>
      <form
        v-if="listSearchVisible"
        class="search"
        @submit.prevent="submitSearch"
        @keydown.esc.stop.prevent="toggleListSearch"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <circle cx="10.5" cy="10.5" r="6.5" />
          <path d="m15 15 5 5" />
        </svg>
        <input
          ref="listSearchInput"
          v-model="search"
          aria-label="搜索会话"
          placeholder="搜索会话、工作目录或消息"
        />
        <button v-if="search" type="button" title="清空搜索" @click="clearSearch">×</button>
      </form>
      <p v-if="recovering" class="scan-notice failed" role="status">连接异常，正在自动重连…</p>
      <p v-if="scanNotice && !archived" class="scan-notice" role="status">{{ scanNotice }}</p>
      <WorkspaceSessionFilters
        :groups="filterGroups"
        :selection="filterSelection"
        :disabled="batchBusy || lifecycleBusy"
        @kind="sessionFilters.chooseKind"
        @value="sessionFilters.chooseValue"
      />
      <WorkspaceListActions
        ref="listActions"
        :search-open="listSearchVisible"
        :scan-title="archived ? '刷新历史会话' : '扫描当前用户的活动及已保存会话'"
        :scan-label="archived ? '刷新历史' : scanning ? '扫描中' : '扫描会话'"
        :scanning="scanning || (archived && refreshing)"
        :scan-disabled="scanning || (archived ? refreshing : !scanScopes.length)"
        @toggle-search="toggleListSearch"
        @scan="scan"
        can-batch
        :can-create="!!createTargets.length"
        :create-disabled="batchBusy || lifecycleBusy || recovering || connectionsLocked"
        @create="openCreate"
        :batch-open="batchMode"
        :batch-busy="batchBusy || lifecycleBusy"
        :sort="sort"
        :sort-options="SORT_OPTIONS"
        :foldable="view === 'directory' && !!groups.length"
        :folded="allFolded"
        @batch="batchMode = !batchMode"
        @sort="sort = ($event.target as HTMLSelectElement).value as SortMode"
        @fold="toggleAllSections"
      />
      <div v-if="batchMode" class="session-filters">
        <select v-model="batchAction" aria-label="批量操作" :disabled="batchBusy">
          <option v-if="manageThreads && !archived" value="archive">归档</option>
          <option v-if="manageThreads && archived" value="unarchive">恢复归档</option>
          <option v-if="deleteThreads" value="delete">永久删除</option>
          <option value="pin">置顶</option>
          <option value="unpin">取消置顶</option>
          <option value="seen">标记已读</option>
          <option value="tag-add">添加标签</option>
          <option value="tag-remove">移除标签</option>
        </select>
        <select v-if="needsBatchTag" v-model="batchTag" aria-label="批量标签">
          <option value="">选择标签</option>
          <option v-for="tag in availableBatchTags" :key="tag.id" :value="tag.id">{{ tag.label }}</option>
        </select>
        <button
          class="outline"
          :class="{ 'danger-text': batchAction === 'delete' }"
          :disabled="cannotCommitBatch"
          @click="commitBatch"
        >
          {{
            isLifecycleBatch(batchAction)
              ? `确认${lifecycleBatchLabels[batchAction]} ${batchRows.length} 项`
              : `确认（${batchRows.length}）`
          }}
        </button>
        <button class="outline" :disabled="batchBusy || !selectableBatch.length" @click="selectBatchRows">
          全选
        </button>
        <button class="outline" :disabled="batchBusy || !batchRows.length" @click="batch.clear()">
          清空
        </button>
        <p v-if="batchAction === 'delete'" class="muted small reader-batch-wide">
          永久删除会话及其派生会话历史，操作不可撤销。
        </p>
        <p
          v-if="!isLifecycleBatch(batchAction) && batchTarget && prefs.temporary(batchTarget)"
          class="muted small reader-batch-wide"
        >
          {{ temporaryPreferenceNotice }}
        </p>
        <p v-if="batchBusy" class="muted small reader-batch-wide" role="status">正在处理所选会话…</p>
      </div>
      <section
        v-if="batchOutcome && lifecycleScopeAvailable(batchOutcome.scope)"
        role="region"
        aria-label="批量操作结果"
        class="reader-batch-results"
      >
        <strong>批量操作结果</strong>
        <ul>
          <li v-for="item in batchOutcome.items" :key="item.threadId">
            {{ item.title }} · {{ batchResultLabels[item.state] }}
            <code v-if="item.id && ['unknown', 'submitting', 'awaiting_confirmation'].includes(item.state)">{{
              item.id
            }}</code>
            <small v-if="item.message" class="muted">{{ item.message }}</small>
          </li>
        </ul>
      </section>
      <div ref="list" class="thread-list" @scroll.passive="scrollSessionList">
        <p v-if="loading" role="status">正在加载会话…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="preferenceError" class="error" role="alert">{{ preferenceError }}</p>
        <p v-for="item in preferenceNotices" :key="item.key" class="muted" role="status">
          {{ adapter.environmentLabels ? item.label + ' · ' : '' }}{{ item.notice }}
        </p>
        <p v-if="environmentLoaded && !environments.length">尚未登记运行环境</p>
        <div v-for="env in environments" :key="env.target">
          <template v-if="env.connection !== 'online'">
            <small>{{ env.label }}</small>
            <p>运行环境暂不可用</p>
          </template>
          <p v-else-if="catalog.some((r) => r.kind === 'loading' && r.target === env.target)" role="status">
            {{ env.label }} · 正在加载会话…
          </p>
          <p v-else-if="catalog.some((r) => r.kind === 'unavailable' && r.target === env.target)">
            会话暂不可用
          </p>
          <p
            v-else-if="
              catalog.some((r) => r.kind === 'ready' && r.page.target === env.target && !r.page.rows.length)
            "
          >
            没有匹配的会话
          </p>
        </div>
        <section v-if="pendingOutsideList.length" aria-label="待处理交互列表" class="reader-attention">
          <strong>待处理交互</strong>
          <button
            class="outline reader-pending"
            v-for="item in pendingOutsideList"
            :key="sessionKey(item.target, item.epoch, item.threadId)"
            @click="chooseInteraction(item, $event)"
          >
            {{ item.title }}<span v-if="adapter.environmentLabels"> · {{ label(item.target) }}</span> ·
            {{ item.pendingCount }} 条待处理<span v-if="!item.complete">（待核对）</span>
          </button>
        </section>
        <section
          v-for="group in groups"
          :key="group.id"
          class="thread-group"
          :class="view === 'directory' ? 'folder-section' : 'flat-section'"
        >
          <GroupHeader
            v-if="view === 'directory'"
            :label="(adapter.environmentLabels ? group.label + ' · ' : '') + (group.cwd || '未知目录')"
            :path="group.cwd"
            :count="group.rows.length"
            :pending="group.rows.filter((row) => row.thread.needsAttention).length"
            :collapsed="isCollapsed(group)"
            :selected="group.rows.some((row) => selected && rowKey(selected) === rowKey(row))"
            :foldable="true"
            @toggle="toggleSection(group)"
          />
          <div
            v-if="view === 'flat' || !isCollapsed(group)"
            :class="{ 'folder-children': view === 'directory' }"
          >
            <SessionRow
              v-for="row in group.rows"
              :key="rowKey(row)"
              :scoped-key="rowKey(row)"
              :thread="row.thread"
              :loaded="row.loaded"
              :selected="!!selected && rowKey(selected) === rowKey(row)"
              :batch="
                batchMode ? { checked: batch.has(rowKey(row)), disabled: batchDisabled(row) } : undefined
              "
              :pinned="prefs.data(row).pins.includes(row.threadId)"
              :todo="hasSessionMark(prefs.data(row), row.threadId, 'todo')"
              :hidden="hasSessionMark(prefs.data(row), row.threadId, 'hidden')"
              :quick-actions="
                !archived && !batchMode
                  ? {
                      open: quickActionsRow === rowKey(row),
                      disabled: !prefs.editable(row) || !!prefs.busy.value[scopeKey(row)],
                      delete: deleteThreads
                        ? { disabled: quickActionsRow !== rowKey(row) || !quickDeleteAllowed(row) }
                        : undefined,
                    }
                  : undefined
              "
              @actions-change="
                quickActionsRow = $event
                  ? rowKey(row)
                  : quickActionsRow === rowKey(row)
                    ? null
                    : quickActionsRow
              "
              @mark="quickPreference(row, $event)"
              @delete="openQuickDelete(row, $event)"
              :tags="tagsFor(prefs.data(row), row.threadId)"
              :unread="rowIsUnread(row)"
              :initials="initials(row.thread)"
              :project="project(row.thread.cwd) + (adapter.environmentLabels ? ' · ' + row.label : '')"
              :status-text="statusText(row.thread)"
              :clock-ready="currentRowScope(row)"
              :clock-scope="scopeKey(row)"
              :lookup-time="lookupRowTime"
              :actions-label="
                '快捷操作 ' + (adapter.environmentLabels ? row.label + ' · ' : '') + row.thread.title
              "
              :reorderable="reorderable(row)"
              :dragging="!!drag && rowKey(drag.source) === rowKey(row)"
              :drop-position="
                drag?.target && rowKey(drag.target) === rowKey(row)
                  ? drag.after
                    ? 'after'
                    : 'before'
                  : undefined
              "
              @select="open(row)"
              @batch-toggle="toggleBatch(row)"
              @quick="openRowInteraction(row, $event)"
              @drag-start="startDrag(row, $event)"
              @drag-move="moveDrag"
              @drag-end="endDrag"
              @drag-cancel="endDrag($event, true)"
              @reorder="move(row, $event)"
            />
          </div>
        </section>
        <button
          v-for="page in pageable"
          :key="scopeKey(page)"
          class="outline reader-row"
          :disabled="refreshing || paginating.has(page.target)"
          @click="loadMore(page)"
        >
          加载更多会话<span v-if="adapter.environmentLabels"> · {{ label(page.target) }}</span>
        </button>
      </div>
      <WorkspaceSessionTabs
        :disabled="batchBusy || lifecycleBusy"
        :view="filter === 'loaded' ? 'active' : view === 'directory' ? 'directory' : 'all'"
        :pending-count="visiblePending.length"
        @select="selectSessionTab"
      />
    </template>
    <template #chat>
      <WorkspaceChatHeader
        ref="chatHeader"
        :thread="statusThread"
        :initials="statusThread ? initials(statusThread) : ''"
        :status="statusThread ? statusText(statusThread) : ''"
        :quick="!!(dockInteractions && selectedPending)"
        :cold="archived || current?.loaded === false"
        :live="!!versions && connected"
        :search-open="messageSearchOpen"
        :info-open="!!detailRef"
        :menu-open="!!management"
        @back="backToList"
        @quick="selectedPending && chooseInteraction(selectedPending, $event)"
        @copy="copyCurrentId"
        @search="messageSearchOpen ? closeMessageSearch() : (messageSearchOpen = true)"
        @info="detailRef = detailRef ? null : selected"
        @menu="current && openManagement(current, $event)"
      >
        <template v-if="!mobile || mobileChat" #account>
          <slot name="account" :connection-state="accountConnectionState" />
        </template>
        <template v-if="current && adapter.environmentLabels" #source>
          <span class="divider">·</span><span class="path">{{ current.label }}</span>
        </template>
      </WorkspaceChatHeader>
      <div v-if="!selected" class="chat-empty">
        <div class="empty-symbol">&gt;_</div>
        <h2>{{ selected ? '正在同步会话…' : '你的远程工作台' }}</h2>
        <p class="muted">原终端继续运行；在这里随时查看进度。</p>
        <button v-if="!selected" class="outline" :disabled="scanning || !scanScopes.length" @click="scan">
          扫描活动会话
        </button>
      </div>
      <template v-else>
        <MessageSearchPanel
          v-if="messageSearchOpen"
          v-model="messageQuery"
          :count="messageMatches.length"
          :index="messageIndex"
          :history-available="canSearchHistory"
          @step="stepMessage"
          @close="closeMessageSearch"
          @history="historySearchRef = selected"
        />
        <WorkspaceTranscript
          :reader="reader"
          :scope="selected"
          :archived="archived"
          :connected="currentRowScope(selected)"
          :summary="appearance.readingMode === 'summary'"
          :render-all-messages="appearance.renderAllMessages"
          :outgoing="visibleOutgoing"
          :active-turn-id="statusThread?.activeTurnId"
          :active-turn-started-at="statusThread?.activeTurnStartedAt"
          :activity-loader="activityLoader"
          :content-loader="contentLoader"
          :item-loader="itemLoader"
        />
        <div v-if="sessionEntry || lifecyclePending.length || lifecycleError" class="reader-lifecycle">
          <button
            v-if="sessionEntry"
            class="outline"
            :disabled="lifecycleBusy || batchBusy || !!lifecyclePending.length"
            @click="enterSession"
          >
            {{ sessionEntry.action === 'attach' ? '接入会话' : '恢复会话' }}
          </button>
          <div v-if="lifecyclePending.length" role="status" class="muted small">
            操作结果待核对
            <button class="outline" :disabled="lifecycleBusy" @click="checkLifecycle">核对恢复操作</button>
            <p v-for="entry in lifecyclePending" :key="entry.id">{{ entry.id }}</p>
          </div>
          <p v-if="lifecycleError" class="error" role="alert">{{ lifecycleError }}</p>
        </div>
        <div v-if="selected && !archived && current?.loaded !== false" class="composer">
          <AttachmentPreview
            :images="images"
            :disabled="imageReading || commandBusy || commandBlocked"
            @remove="removeImage"
            @replace="chooseImage"
          />
          <input
            ref="picker"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            hidden
            @change="addImages"
          />
          <p v-if="imageError" class="error" role="alert">{{ imageError }}</p>
          <ComposerInput
            :key="rowKey(selected)"
            v-model="draft"
            v-model:templates="templates"
            :template-library="promptLibrary"
            :disabled="false"
            :placeholder="
              (statusThread?.blockingAttention ?? statusThread?.needsAttention)
                ? '等待交互后发送 · Shift+Enter 换行'
                : 'Enter 发送 · Shift+Enter 换行'
            "
            :can-send-template="canSend && !imageReading"
            :can-paste-images="canSend && !imageReading"
            @paste-images="pasteImages"
            :input-history="inputHistory"
            :has-older-inputs="!!transcript?.nextCursor"
            :load-input-history="loadInputHistory"
            @keydown="composerKey"
            @send-template="send"
          >
            <template #attachment>
              <button
                class="outline attach-button"
                aria-label="添加图片"
                :disabled="!canSend || imageReading || images.length >= 2"
                @click="chooseImage()"
              >
                <span class="composer-mark" aria-hidden="true">+</span> 图片
              </button>
            </template>
            <template #stop
              ><button
                v-if="commands.control.value?.thread.activeTurnId"
                class="outline composer-stop"
                :disabled="!canInterrupt"
                @click="stop"
              >
                ■ 停止
              </button></template
            >
            <template #send
              ><button
                class="primary send"
                :disabled="!canSend || imageReading || !draft.trim()"
                @click="send()"
              >
                发送
              </button></template
            >
          </ComposerInput>
          <p v-if="commandError" class="error" role="alert">{{ commandError }}</p>
          <div v-if="commandBlocked" class="muted small" role="status">
            操作结果待核对
            <button
              class="outline"
              :disabled="commandBusy || commands.checking.value"
              @click="commands.refresh(true)"
            >
              核对操作
            </button>
            <p v-for="entry in commandPending" :key="entry.id">{{ entry.id }}</p>
          </div>
        </div>
        <div v-else-if="promptLibrary" class="composer">
          <ComposerInput
            v-model="draft"
            v-model:templates="templates"
            :template-library="promptLibrary"
            library-only
            :disabled="false"
            placeholder=""
            :can-send-template="false"
            :input-history="[]"
          />
        </div>
        <div
          v-if="!dockInteractions && activeInteraction"
          ref="inlineTarget"
          class="reader-inline-interaction"
        />
        <CentralStatusBar
          v-if="selected && !archived && statusThread"
          :key="rowKey(selected)"
          :thread="statusThread"
          :limits="quota.limits"
          :quota-stale="quota.stale"
          :fields="appearance.statusFields"
          :connected="currentRowScope(selected)"
          :can-open-settings="
            !!commands.control.value?.settingsPermitted && commands.control.value.thread.attached
          "
          @settings="settingsRef = selected"
        />
      </template>
      <div v-if="!selected && promptLibrary" class="composer">
        <ComposerInput
          v-model="draft"
          v-model:templates="templates"
          :template-library="promptLibrary"
          library-only
          :disabled="false"
          placeholder=""
          :can-send-template="false"
          :input-history="[]"
        />
      </div>
    </template>
    <div v-if="toast" class="toast" role="status">{{ toast }}</div>
    <QuickActions
      v-if="shortcutsOpen && current"
      :allowed="shortcutIds"
      :title="current.thread.title"
      @close="closeShortcuts"
      @invoke="executeShortcut"
    />
    <HistorySearchPanel
      v-if="historySearchRef"
      :thread-id="historySearchRef.threadId"
      :initial-query="messageQuery"
      :connected="currentRowScope(historySearchRef)"
      :can-locate="canLocateMessage"
      :search-page="searchHistoryPage"
      :read-item="historyItem"
      @close="historySearchRef = null"
      @locate="locateHistoryMessage"
    />
    <div v-if="detailRef && statusThread" class="modal-scrim" @click.self="detailRef = null">
      <section
        class="dialog"
        role="dialog"
        aria-modal="true"
        aria-label="会话详情"
        @keydown.esc.stop="detailRef = null"
      >
        <header class="dialog-header">
          <h2>会话详情</h2>
          <button class="dialog-close icon-btn" aria-label="关闭会话详情" @click="detailRef = null">×</button>
        </header>
        <div class="dialog-body">
          <strong>{{ statusThread.title }}</strong>
          <p class="muted small">
            {{ adapter.environmentLabels ? label(detailRef.target) + ' · ' : '' }}{{ statusThread.cwd }}
          </p>
          <ThreadDetails
            :thread="statusThread"
            :connected="currentRowScope(detailRef)"
            :read-only="archived || !statusThread.attached"
            :turns="transcript?.turns"
            :load-details="loadDetails"
            :activity-page="detailActivity"
          />
          <button
            class="outline"
            :disabled="!transcript"
            @click="exportLoadedTranscript(statusThread, transcript?.turns ?? [])"
          >
            导出已加载消息
          </button>
        </div>
      </section>
    </div>
    <WorkspaceDialog
      v-if="creationOpen"
      :scoped="directorySource"
      :connected="!!createTargets.length"
      :revision="''"
      @records="openCreationRecords"
      @close="closeCreate"
    />
    <LifecycleDialog
      v-if="managedRow && managementAction"
      :thread="managedRow.thread"
      :action="managementAction"
      :archived="archived"
      :environment="adapter.environmentLabels ? managedRow.label : undefined"
      :blocked="
        !!managementPending.length ||
        !managementActions.some((action) => action.kind === managementAction && action.enabled)
      "
      :perform="manageSession"
      :review-required="managementNeedsReview"
      @records="openManagementRecords"
      @close="closeManagementAction"
      @done="closeManagement"
    />
    <SessionManagement
      v-else-if="managedRow"
      :thread="managedRow.thread"
      :environment="adapter.environmentLabels ? managedRow.label : undefined"
      :archived="archived"
      :actions="managementActions"
      :busy="lifecycleBusy || managementCopying"
      :notice="managementNotice"
      :error="managementError"
      :pending="managementPending"
      :can-view-records="authorizedOperationTarget(managedRow.target)"
      :preferences="
        prefs.editable(managedRow)
          ? {
              pinned: prefs.data(managedRow).pins.includes(managedRow.threadId),
              todo: hasSessionMark(prefs.data(managedRow), managedRow.threadId, 'todo'),
              hidden: hasSessionMark(prefs.data(managedRow), managedRow.threadId, 'hidden'),
              busy: !!prefs.busy.value[scopeKey(managedRow)],
              notice: prefs.temporary(managedRow) ? temporaryPreferenceNotice : undefined,
            }
          : undefined
      "
      :shortcuts="!!current && rowKey(current) === rowKey(managedRow) && !!shortcutIds.length"
      @pin="editManagedPreference('pin')"
      @todo="editManagedPreference('todo')"
      @hide="editManagedPreference('hidden')"
      @tags="editManagedPreference('tags')"
      @shortcuts="editManagedPreference('shortcuts')"
      @action="managementAction = $event"
      @copy-id="copyManaged(false)"
      @copy-resume="copyManaged(true)"
      @check="checkManagement"
      @records="openManagementRecords"
      @close="closeManagement"
    />
    <TagEditor
      v-if="editor"
      :title="'编辑标签'"
      :tags="prefs.data(editor.row).tags"
      :selected="prefs.data(editor.row).tagAssignments[editor.row.threadId] ?? []"
      :busy="prefs.busy.value[scopeKey(editor.row)]"
      :notice="prefs.temporary(editor.row) ? temporaryPreferenceNotice : undefined"
      :error="preferenceError || prefs.notices.value[scopeKey(editor.row)]"
      @close="editor = null"
      @save="saveTags"
    />
    <InteractionDock
      ref="interactionDock"
      :sources="pendingSources"
      :layout-key="
        [
          selected ? rowKey(selected) : '',
          archived,
          mobile,
          mobileChat,
          appearance.railExpanded,
          appearance.width,
        ].join(':')
      "
      :status="interactionStatus"
      :read="readInteraction"
      :respond="respondInteraction"
      :automatic="dockInteractions"
      :busy="commandBusy"
      host-class="central-interaction-dock"
      manual-title="待处理交互"
      close-label="关闭待处理交互"
      @denied="interactionDenied"
    />
    <Teleport v-if="activeInteraction && inlineTarget" :to="inlineTarget">
      <InteractionCenter
        :key="rowKey(activeInteraction)"
        :scope="activeInteraction"
        :title="activeInteraction.title"
        :environment="adapter.environmentLabels ? label(activeInteraction.target) : ''"
        :revision="versions?.[activeInteraction.target]?.revision ?? 0"
        :pending-keys="activeInteraction.pendingKeys"
        :complete="activeInteraction.complete"
        :connected="interactionConnected(activeInteraction)"
        :busy="commandBusy"
        :adapter="adapter"
        :inspect="commands.inspectInteractions"
        :respond="respondInteraction"
        @close="closeInlineInteraction"
      />
    </Teleport>
    <SettingsDialog
      v-if="settingsOpen"
      :appearance="appearance"
      :mobile="mobile"
      @busy="settingsBusy = $event"
      @save="saveWorkspaceAppearance"
      @close="closeSettings()"
    >
      <template #notifications="{ setBusy }">
        <CentralNotificationPanel :rows="refs" @busy="setBusy" />
      </template>
    </SettingsDialog>
    <slot name="connections" :mobile="mobile" />
    <OperationHistoryPanel
      v-if="recordContext"
      :targets="operationTargets"
      :show-target="adapter.environmentLabels"
      :initial-target="recordContext.target"
      :initial-thread="recordContext.threadId"
      :load-page="loadOperationHistory"
      :known="knownOperations"
      :review="reviewHistoryOperation"
      @close="recordContext = null"
    />
    <CentralSettings
      v-if="settingsRef && statusThread"
      :key="rowKey(settingsRef)"
      :thread="statusThread"
      :can-change="commands.canSettings.value"
      :read-models="readModels"
      :read-profiles="readProfiles"
      :apply-settings="applySettings"
      @close="settingsRef = null"
    />
  </WorkspaceFrame>
</template>
<style scoped>
.reader-row {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  width: 100%;
  margin: 5px 0;
  text-align: left;
}
.reader-batch-wide {
  grid-column: 1 / -1;
}
.reader-batch-results {
  padding: 8px 0;
  overflow-wrap: anywhere;
}
.reader-batch-results code,
.reader-batch-results small {
  display: block;
}
.reader-attention {
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.reader-inline-interaction {
  max-height: 33%;
  overflow: auto;
}
@media (max-width: 760px) {
  .unified-reader {
    position: fixed;
    inset: var(--app-top, 0px) 0 auto;
  }
}
</style>
