<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  useId,
  useTemplateRef,
  watch,
  type CSSProperties,
} from 'vue'
import { useTranscriptSync } from './transcriptSync'
import { useTerminalWorkspace } from './terminalWorkspace'
import { sshTerminalEnabled } from '../adapters/deployment'
import UpdateProgress from './UpdateProgress.vue'
import { useServiceUpdates } from './serviceUpdates'
import type { ConnectionIssue, WorkspaceAdapter, PendingIndexSnapshot } from '../adapters/ports'
import {
  mergeActiveCatalog,
  summarizeDeviceConnections,
  type CatalogPage,
  type DeviceConnectionState,
  type EnvironmentSummary,
} from '../domain/environment'
import {
  scopeKey,
  sessionKey,
  identityKey,
  type IdentityContext,
  type EnvironmentVersions,
  type SessionLink,
  type SessionRef,
} from '../domain/scope'
import { exportLoadedTranscript } from '../transcript'
import { connectionText } from '../connectionText'
import type { LiveActivity } from '../liveTranscript'
import WorkspaceTranscript from './WorkspaceTranscript.vue'
import { useTranscriptReader } from './transcriptStore'
import { createWorkspaceEventHandler } from './workspaceSync'
import { restoreLostFocus } from '../dialogFocus'
import { restoreControl } from '../interactionFocus'
import { fitViewport, workspaceViewport } from './workspaceViewport'
import { observeViewport } from '../viewport'
import { clearReadingPositions, readingPositions } from './readingPositions'
import { clearOpenSession, readOpenSession, saveOpenSession } from './openSessionHistory'
import ComposerInput from '../ComposerInput.vue'
import ComposerStatus from './ComposerStatus.vue'
import { usePlanMode, type PlanRequest } from './planMode'
import { formatFileAttachment } from '../domain/fileAttachments'
import AttachmentPreview from '../attachmentViewer'
import InteractionCenter from './InteractionCenter.vue'
import InteractionDock from '../InteractionDock.vue'
import SessionStatusBar from '../SessionStatusBar.vue'
import type { SettingsCommand } from '../domain/usage'
import { useUsage } from './usageStore'
import type { PromptLibrary } from '../promptLibrary'
import { useCommands } from './commandStore'
import { useOperationHistory } from './operationHistory'
import { useAssetRefresh } from './assetRefresh'
import { useSessionDrafts } from './draftsStore'
import { useOutgoingMessages } from './outgoingMessages'
import { composerText } from '../domain/composer'
import { recentInputs, extendInputs } from '../composerHistory'
import { ApiError, confirmReadConnection, READ_CONNECTION_LOST, READ_CONNECTION_RESTORED } from '../api'
import { SORT_OPTIONS, type SortMode } from '../sessionSorting'
import SessionRow from '../SessionRow.vue'
import { useScopedPreferences } from './preferencesStore'
import { isLifecycleBatch } from '../sessionSelection'
import type { EnvironmentScope } from '../domain/scope'
import type { Organization } from '../domain/preferences'
import type { LifecycleAction, LifecycleRecord } from '../domain/lifecycle'
import { useLifecycle } from './lifecycleStore'
import WorkspaceDialog from '../WorkspaceDialog.vue'
import LifecycleDialog from '../LifecycleDialog.vue'
import SessionManagement from './SessionManagement.vue'
import { useChatFullscreen } from './chatFullscreen'
import MessageSearchPanel from '../MessageSearchPanel.vue'
import { useSessionDialogs } from './sessionDialogs'
import { useSessionInspector } from './sessionInspector'
import { operationSettled } from '../domain/operation'
import ToolRail, { type RailAction } from '../ToolRail.vue'
import { useWorkspaceAppearance } from './appearanceStore'
import { useDesktopRail } from './desktopRail'
import { interruptShortcut } from '../interruptShortcut'
import { initials, statusText } from './sessionPresentation'
import { sessionStatusTone } from '../domain/sessionStatus'
import type { TaskSection } from '../domain/session'
import WorkspaceFrame from './WorkspaceFrame.vue'
import WorkspaceModal from './WorkspaceModal.vue'
import { chatSwipe, listGestures } from './touchNavigation'
import WorkspaceListActions from './WorkspaceListActions.vue'
import WorkspaceListHeader from './WorkspaceListHeader.vue'
import WorkspaceSessionFilters from './WorkspaceSessionFilters.vue'
import WorkspaceChatHeader from './WorkspaceChatHeader.vue'
import { runCatalogRefresh, continueCatalog } from './catalogRefresh'
import {
  captureSessionAlerts,
  loadedState,
  resultTarget,
  useSessionCatalog,
  rowKey,
  type SessionRowRef as Row,
} from './sessionCatalogStore'
import { useSessionList } from './sessionListStore'
import { useSessionPagination } from './sessionPaginationStore'
import { useSessionReorder } from './sessionReorderStore'
import { useSessionBatch, lifecycleBatchLabels, batchResultLabels } from './sessionBatchStore'
import { useSessionManagement } from './sessionManagementStore'
import { matchesSession } from '../appearance'
import { useSessionInteractions } from './sessionInteractionStore'
import { workspaceReadReason } from './readFailure'
import { useProjectFileUpload, type ProjectDirectory } from './projectFileUpload'

const ThreadDetails = defineAsyncComponent(() => import('../ThreadDetails.vue'))
const OperationHistoryPanel = defineAsyncComponent(() => import('./OperationHistoryPanel.vue'))
const SettingsDialog = defineAsyncComponent(() => import('../SettingsDialog.vue'))

const props = defineProps<{
  adapter: WorkspaceAdapter
  identity: IdentityContext
  verifySensitive: (identity: IdentityContext, signal: AbortSignal) => Promise<boolean>
  identityCurrent: (identity: IdentityContext, signal?: AbortSignal) => boolean
  identityWriteReady: (identity: IdentityContext, signal?: AbortSignal) => boolean
  revalidateRecovery: (
    identity: IdentityContext,
    signal: AbortSignal,
    stage?: 'disconnected-environments',
  ) => Promise<boolean>
  manageThreads: boolean
  deleteThreads: boolean
  promptLibrary?: PromptLibrary
  manageUpdates?: boolean
  canManageUsers?: boolean
  tutorialOpen?: boolean
  usersOpen?: boolean
  connectionsOpen?: boolean
  connectionsLocked?: boolean
  shellModal?: boolean
}>()
const serviceUpdates = useServiceUpdates(() => props.manageUpdates === true)
const emit = defineEmits<{
  expired: []
  degraded: []
  connections: []
  users: []
  tutorial: []
  closeConnections: []
}>()
defineSlots<{
  connectionNotice(props: { issue: ConnectionIssue | null }): unknown
  account(props: {
    connectionState: DeviceConnectionState
    navigation?: { id: string; expanded: boolean; drawer: boolean }
    footer?: 'compact' | 'expanded'
    openNavigation?: () => void
    onMenuChange?: (open: boolean) => void
  }): unknown
  connections(props: { mobile: boolean; enroll: boolean }): unknown
}>()
const settingsPanel = ref<'settings' | 'version'>()
const loadingSettings = ref(false)
const {
  loaded: appearanceLoaded,
  isMuted,
  canNotify,
  preparePanel,
  refreshMutes,
  retryMutes,
  readingRevision,
  savePanel,
  stageSort,
  saveMenuActions,
  savePersonal,
  saving: savingSettings,
  syncError,
  appearance,
  theme: resolvedTheme,
  setTheme,
  clearDevice: clearAppearance,
} = useWorkspaceAppearance(
  props.identity,
  () => settingsPanel.value === 'settings',
  () => captureSessionAlerts(refs, pending),
  showToast,
)
let connectionEntry: HTMLButtonElement | null = null
const activePanel = computed(
  () =>
    settingsPanel.value ??
    (props.usersOpen
      ? 'users'
      : props.tutorialOpen
        ? 'tutorial'
        : props.connectionsOpen
          ? 'connections'
          : undefined),
)
function restoreRailFocus() {
  const trigger = connectionEntry
  connectionEntry = null
  restoreLostFocus(() => {
    if (trigger?.isConnected && trigger.getClientRects().length) trigger.focus({ preventScroll: true })
    else if (!trigger && mobile.value) listHeader.value?.focusRail()
  })
}
function restoreAccountFocus() {
  restoreLostFocus(() => {
    if (!mobile.value) toolRail.value?.focusAccount()
    else if (mobileChat.value) chatHeader.value?.focusBack()
    else listHeader.value?.focusRail()
  })
}
function closeSettings(restoreFocus = true) {
  settingsPanel.value = undefined
  if (restoreFocus) restoreRailFocus()
  return true
}
// A phone in landscape is wider than the portrait breakpoint but still has
// very little vertical space. Do not treat a short mouse-driven desktop or
// a full-size tablet as a phone.
const layoutMedia = window.matchMedia(
  '(max-width: 760px), (orientation: landscape) and (max-width: 1024px) and (max-height: 600px) and (pointer: coarse) and (hover: none)',
)
const mobile = ref(layoutMedia.matches)
const mobileChat = ref(false)
const drawerOpen = ref(false)
const pinned = computed({
  get: () => appearance.value.railPinned,
  set: (value: boolean) => (appearance.value.railPinned = value),
})
const desktopRail = useDesktopRail(pinned, mobile)
const railOpen = computed(() => (mobile.value ? drawerOpen.value : desktopRail.expanded.value))
const railId = useId()
const railNavigation = computed(() => ({ id: railId, expanded: drawerOpen.value, drawer: true }))
const railViewportStyle = ref<CSSProperties>()
const toolRail = ref<InstanceType<typeof ToolRail> | null>(null)
const chatHeader = ref<InstanceType<typeof WorkspaceChatHeader> | null>(null)
const listHeader = ref<InstanceType<typeof WorkspaceListHeader> | null>(null)
const headerActions = useTemplateRef<HTMLElement>('headerActions')
const listNotice = useTemplateRef<HTMLElement>('listNotice')
const listActions = ref<InstanceType<typeof WorkspaceListActions> | null>(null)
const listSearchInput = ref<HTMLInputElement | null>(null)
const listSearchOpen = ref(false)
const listSearchVisible = computed(() => listSearchOpen.value || !!search.value || !!query.value)
const connected = computed(() => environments.value.some((env) => env.connection === 'online'))
// The avatar describes the last verified device overview, not browser transport health.
const accountConnectionState = computed(() => summarizeDeviceConnections(environments.value))
let requestedNotification: SessionLink | null = null
let stopObservingViewport: (() => void) | undefined
const viewportFrame = workspaceViewport(mobile, drawerOpen, railViewportStyle)
function updateViewport() {
  mobile.value = layoutMedia.matches
  if (!mobile.value) closeDrawer(false)
  viewportFrame.schedule()
}
function openDrawer() {
  drawerOpen.value = true
  viewportFrame.schedule()
}
function closeDrawer(restoreFocus = true) {
  if (!drawerOpen.value) return
  drawerOpen.value = false
  railViewportStyle.value = undefined
  if (restoreFocus) restoreAccountFocus()
}
function dismissRail() {
  if (mobile.value) closeDrawer()
  else desktopRail.dismissPreview()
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
function showEnvironment(target: string, create = false) {
  dismissOpenSession()
  sessionFilters.showDevices(target)
  search.value = query.value = ''
  mobileChat.value = false
  if (create && props.manageThreads) {
    creationOpen.value = true
  }
  void refresh()
}
function openNotification(link: SessionLink) {
  const current = selected.value
  if (
    current &&
    current.target === link.target &&
    current.threadId === link.threadId &&
    currentRowScope(current) &&
    !archived.value
  ) {
    requestedNotification = null
    mobileChat.value = true
    saveLayout(current)
    return
  }
  dismissOpenSession()
  requestedNotification = link
  sessionFilters.showDevices()
  search.value = query.value = ''
  void refresh()
}
defineExpose({
  refresh,
  showEnvironment,
  openNotification,
  clearDeviceData,
  closeSettings,
  closeDrawer,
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
  if (props.connectionsLocked) return
  if (action === settingsPanel.value) {
    closeSettings()
    return
  }
  if (settingsPanel.value) closeSettings(false)
  const opensManagement = action === 'connections' || action === 'users' || action === 'tutorial'
  if (props.connectionsOpen && !opensManagement) emit('closeConnections')
  closeDrawer(action === 'sessions')
  // Panels are centered beside the rail. A delayed hover collapse must not
  // move a control between pointerdown and pointerup. A pinned rail stays open.
  if (!mobile.value && action !== 'sessions') desktopRail.dismissPreview()
  switch (action) {
    case 'sessions':
      if (mobile.value || rememberedSession) dismissOpenSession()
      sessionFilters.showDevices()
      mobileChat.value = false
      break
    case 'connections':
      emit('connections')
      break
    case 'users':
      if (props.canManageUsers) emit('users')
      break
    case 'tutorial':
      emit('tutorial')
      break
    case 'settings':
    case 'version':
      settingsPanel.value = action
      if (action === 'settings') {
        loadingSettings.value = true
        void preparePanel().finally(() => {
          loadingSettings.value = false
        })
      }
      break
  }
}
function configureConnections(event: MouseEvent) {
  if (props.connectionsOpen || props.connectionsLocked) return
  connectionEntry = event.currentTarget instanceof HTMLButtonElement ? event.currentTarget : null
  navigate('connections')
}
const environments = ref<EnvironmentSummary[]>([])
const onlineEnvironments = computed(() => environments.value.filter((env) => env.connection === 'online'))
const {
  catalog,
  refs,
  replaceCatalog,
  restoredRow,
  restoreRow,
  currentRowScope,
  currentRow,
  rememberInputTimes,
  inputTime,
} = useSessionCatalog(label)
const pending = ref<PendingIndexSnapshot[]>([])
const versions = ref<EnvironmentVersions | null>(null)
let rememberedSession = readOpenSession(props.identity)
const scanning = ref(false)
const scanResult = ref<'complete' | 'incomplete' | null>(null)
let scanTimer = 0
async function writeForTargets<T>(targets: EnvironmentScope[], send: () => Promise<T>) {
  if (!writeReady() || !targets.every(currentRowScope)) throw new Error('身份或连接已变化。')
  const result = await send()
  if (!identityCurrent() || !targets.every(currentRowScope)) throw new Error('身份或连接已变化。')
  return result
}
const prefs = useScopedPreferences({
  async readPreferences(scope, signal) {
    if (!identityCurrent(signal)) throw new Error('身份已变化，请重新登录。')
    const snapshot = await props.adapter.readPreferences(scope, signal)
    if (!identityCurrent(signal)) throw new Error('身份已变化，请重新登录。')
    if (
      scopeKey(snapshot) === scopeKey(scope) &&
      currentRowScope(scope) &&
      (!versions.value || versions.value[scope.target]?.epoch === scope.epoch)
    )
      observeInputAccount(scope, snapshot.scope)
    return snapshot
  },
  writePreferences: (current, data) =>
    writeForTargets([current], () => props.adapter.writePreferences(current, data)),
  writeSessionOrder: (pinned, order) =>
    writeForTargets([...order.keys()], () => props.adapter.writeSessionOrder(pinned, order)),
})
// Publish live data immediately, but wait for this account's first ordering
// before showing a new connection in the list. Failed reads fall back to the catalog.
const preparingTargets = computed(
  () =>
    new Set(
      catalog.value.flatMap((item) => {
        if (item.kind === 'loading') return [item.target]
        return item.kind === 'ready' && prefs.initialRead(item.page) ? [item.page.target] : []
      }),
    ),
)
const refreshing = ref(false)
const streamIssue = ref<ConnectionIssue | null>(null)
const updating = () => streamIssue.value === 'update'
const {
  search,
  query,
  scans,
  searchBusy,
  moreMessages,
  searchMessages,
  searchStatus,
  sessionFilters,
  filter,
  targetFilter,
  filterSelection,
  sort,
  list,
  archived,
  catalogQuery,
  selectedEnvironment,
  clockVisible,
  visibleRows,
  groups,
  reorderPeers,
  filterGroups,
  clearSearch,
  submitSearch,
  rowIsUnread,
} = useSessionList({
  canNotify,
  searchSource: {
    read: (row, terms, signal) => props.adapter.searchHistory(row, terms, signal),
    current: (row, signal) => identityCurrent(signal) && currentRowScope(row),
    expired: expire,
    forbidden: forgetForbidden,
  },
  appearance,
  environments,
  refs: computed(() =>
    preparingTargets.value.size
      ? refs.value.filter((row) => !preparingTargets.value.has(row.target))
      : refs.value,
  ),
  initialArchived: !!rememberedSession?.archived,
  preference: prefs.data,
  editable: prefs.editable,
  manualRank: prefs.manualRank,
  inputTime,
  timeSource: {
    updating,
    read: (row, isArchived, signal) => props.adapter.readMessageTime(row, isArchived, signal),
    current: (row, signal) => identityCurrent(signal) && currentRowScope(row),
    identityKey: () => identityKey(props.identity),
  },
})
const quickActionsRow = ref<string | null>(null)
function closeQuickActionsOutside(event: PointerEvent) {
  if (!(event.target instanceof Element && event.target.closest('.attachment-split')))
    projectFileOptions.value = false
  if (!quickActionsRow.value) return
  const entry = event.target instanceof Element ? event.target.closest<HTMLElement>('.thread-entry') : null
  if (entry?.dataset.sessionKey !== quickActionsRow.value) quickActionsRow.value = null
}
watch([filter, targetFilter, mobile], () => {
  quickActionsRow.value = null
})

let toastTimer = 0
const toast = ref('')
const preferenceError = ref('')
const loading = ref(true)
const probing = ref(false)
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
  updating,
  readingPositions(
    props.identity,
    prefs.accountScope,
    targetRevision,
    readingRevision,
    (scope) => appearanceLoaded.value && prefs.loaded(scope),
    () => !!syncError.value,
  ),
  () => !mobile.value || mobileChat.value,
  (scope) => {
    const revision = targetRevision(scope)
    const account = prefs.accountScope(scope)
    if (
      !archived.value &&
      account &&
      revision !== undefined &&
      identityCurrent() &&
      versions.value?.[scope.target]?.epoch === scope.epoch &&
      lifecycleScopeAvailable(scope) &&
      currentRow(scope)?.loaded === true
    )
      return { account, revision }
  },
)
const { selected, transcript, chat } = reader
const { fullscreen, toggleFullscreen, exitFullscreen } = useChatFullscreen(chat, reader.following)
const fullscreenInput = ref(true)
watch(fullscreen, () => (fullscreenInput.value = true))
watch(selected, (scope) => {
  if (!scope) exitFullscreen()
})
const reading = computed(() => fullscreen.value && (mobile.value || !fullscreenInput.value))
watch(mobileChat, (visible) => {
  if (!visible) exitFullscreen()
})
const dialogs = useSessionDialogs(selected, archived, showToast)
const {
  settingsRef,
  quotaRef,
  detailRef,
  historySearchRef,
  inspectionOrigin,
  openSessionDialog,
  closeSessionDialog,
  ModelPermissionsDialog,
  QuotaDetailsDialog,
  HistorySearchPanel,
} = dialogs
const {
  messageSearchOpen,
  messageQuery,
  messageMatch,
  messageMatches,
  messageIndex,
  closeMessageSearch,
  stepMessage,
  findLoaded,
  updateExpandedText,
  locateHistoryMessage,
  searchHistoryPage,
  historyItem,
  loadDetails,
  detailActivity,
  activityLoader,
  contentLoader,
  itemLoader,
} = useSessionInspector(props.adapter, reader, archived, dialogs)
const drafts = useSessionDrafts(prefs.accountScope)
const {
  outgoing,
  visibleOutgoing,
  visibleBubbles,
  attempt,
  previewMessage,
  previewAnswer,
  previewQueued,
  updateMessage,
} = useOutgoingMessages(reader, archived)
let active = true
const commands = useCommands(
  props.adapter,
  props.identity,
  selected,
  archived,
  writeReady,
  identityCurrent,
  (sent) => {
    if (!sent) schedule()
  },
  (record, subject) => {
    if (operationSettled(record)) resolveInteraction(record, subject)
    updateMessage(record, subject)
  },
  lifecycleScopeAvailable,
  previewAnswer,
  reader.forget,
)
const planMode = usePlanMode(
  commands,
  selected,
  (scope, signal) =>
    sameSelection(scope) &&
    lifecycleScopeAvailable(scope) &&
    writeReady(signal) &&
    targetRevision(scope) === commands.control.value?.targetRevision,
)
let checkedBinding: SessionRef | undefined
watch([commands.control, commands.checking], ([control, checking]) => {
  const scope = selected.value
  if (!scope || checking) return
  if (
    control?.permitted &&
    control.thread.attached &&
    control.thread.id === scope.threadId &&
    control.targetRevision === targetRevision(scope)
  )
    reader.restoreSnapshot(scope)
  else {
    reader.forget(scope)
    if (control?.targetRevision !== undefined && control.targetRevision !== targetRevision(scope)) {
      discardInputs(scope.target)
      if (checkedBinding !== scope) {
        checkedBinding = scope
        schedule()
      }
    }
  }
})
const {
  canSend,
  canInterrupt,
  blocked: commandBlocked,
  error: commandError,
  pending: commandPending,
  records: commandRecords,
  busy: commandBusy,
  sendingMessage,
} = commands
const sendingBubble = computed(
  () =>
    sendingMessage.value ||
    (commandBusy.value && visibleOutgoing.value.some((item) => item.state === 'submitting')),
)
const transcriptSync = useTranscriptSync({
  scope() {
    const scope = selected.value
    return scope && !archived.value && (!mobile.value || mobileChat.value) && currentRowScope(scope)
      ? scope
      : null
  },
  reader,
  visibleOutgoing,
  streamIssue,
  probing,
  versions,
})
function clearDeviceData() {
  reader.flushPosition()
  reader.clearCache()
  inputAccounts.clear()
  clearReadingPositions()
  dismissOpenSession()
  invalidateAttachmentReads()
  drafts.clear()
  outgoing.value = []
  picking.value = null
  clearAppearance()
  prefs.prune([])
  void refresh()
}
const inputScope = computed(() => (reader.inputVerified.value ? selected.value : null))
const checkingDraft = ref(false)
watch(selected, (scope) => (checkingDraft.value = !!drafts.draft(scope)), { flush: 'sync' })
const images = computed(() => drafts.attachments(inputScope.value))
const files = computed(() => drafts.fileAttachments(inputScope.value))
// Keep one selection object until either source changes. Moving away and back
// must not revive a picker or an overflow offer, even if a stale control arrives.
const projectDirectory = shallowRef<ProjectDirectory | null>(null)
watch(
  [
    () => selected.value && currentRow(selected.value)?.thread.cwd,
    () => commands.control.value?.thread.cwd,
    () => commands.control.value?.projectDirectoryVersion,
    () => commands.control.value?.thread.id === selected.value?.threadId,
  ],
  ([listed, cwd, version, matches]) => {
    projectDirectory.value =
      matches && cwd && cwd === listed && version && /^[0-9a-f]{64}$/.test(version) ? { cwd, version } : null
  },
  { immediate: true, flush: 'sync' },
)
const projectUploadAllowed = computed(
  () => !!selected.value && !archived.value && !!commands.control.value?.permitted && writeReady(),
)
const projectUploadReady = computed(() => projectUploadAllowed.value && !!projectDirectory.value)
const projectFilePicker = useTemplateRef<HTMLInputElement>('projectFilePicker')
const {
  options: projectFileOptions,
  fileName: projectFileName,
  progress: projectFileProgress,
  note: projectFileNote,
  error: projectFileError,
  choose: chooseProjectFile,
  selected: uploadProjectFile,
  stop: cancelProjectUpload,
  confirm: confirmUpload,
  offer: uploadOffer,
} = useProjectFileUpload(
  projectFilePicker,
  () => selected.value,
  () => projectUploadAllowed.value,
  () => projectDirectory.value,
  (...args) => props.adapter.readProjectDirectory(...args),
  (...args) => props.adapter.uploadProjectFile(...args),
)
const offerExpired = computed(
  () => !!uploadOffer.value && uploadOffer.value.directory !== projectDirectory.value,
)
const cancelOffer = useTemplateRef<HTMLButtonElement>('cancelOffer')
const confirmOffer = useTemplateRef<HTMLButtonElement>('confirmOffer')
watch(offerExpired, (expired) => {
  if (expired && document.activeElement === confirmOffer.value)
    cancelOffer.value?.focus({ preventScroll: true })
})

const picker = ref<HTMLInputElement | null>(null)
type AttachmentChoice = { scope: SessionRef; replace: number | null; directory: ProjectDirectory | null }
const picking = shallowRef<AttachmentChoice | null>(null)
const attachmentReading = ref(false)
const recordContext = ref<{ target: string; threadId?: string } | null>(null)
const fileError = ref('')
let attachmentGeneration = 0
function invalidateAttachmentReads() {
  attachmentGeneration++
  attachmentReading.value = false
  picking.value = null
}
// A rejected preview may still own its original upload and resend command.
// Retire the input together with the draft, never the operation journal.
const inputAccounts = new Map<string, string | null>()
function discardInputs(target: string) {
  forgetTerminalTarget(target)
  // An account can change before the next directory projection. Do not offer a
  // stale terminal instance during that interval, even if the epoch survives.
  for (const row of refs.value) if (row.target === target) delete row.thread.terminalSlots
  if (restoredRow.value?.target === target) delete restoredRow.value.thread.terminalSlots
  drafts.forgetTarget(target)
  outgoing.value = outgoing.value.filter((item) => item.scope.target !== target)
  if (selected.value?.target === target) {
    invalidateAttachmentReads()
    cancelProjectUpload()
    retryPrompt.value = null
  }
}
function observeInputAccount(scope: EnvironmentScope, account: string | null) {
  const { target } = scope
  if (inputAccounts.has(target) && inputAccounts.get(target) !== account) discardInputs(target)
  inputAccounts.set(target, account)
  drafts.observeAccount(scope, account)
}
watch([() => selected.value && rowKey(selected.value), archived], invalidateAttachmentReads, {
  flush: 'sync',
})
function chooseAttachment(replace: number | null = null) {
  if (!selected.value || attachmentReading.value || !canSend.value) return
  picking.value = { scope: selected.value, replace, directory: projectDirectory.value }
  if (picker.value) {
    picker.value.multiple = replace === null
    picker.value.accept = replace === null ? '' : 'image/png,image/jpeg,image/webp'
    picker.value.click()
  }
}
function sameSelection(scope: SessionRef) {
  return active && !!selected.value && rowKey(selected.value) === rowKey(scope) && !archived.value
}
function removeAttachment(index: number, image: boolean) {
  const scope = selected.value
  if (!scope || commandBusy.value || attachmentReading.value) return
  fileError.value = ''
  drafts.removeAttachment(scope, index, image)
}

async function attach(picked: Blob[], { scope, replace, directory }: AttachmentChoice) {
  if (
    !picked.length ||
    !sameSelection(scope) ||
    attachmentReading.value ||
    commandBusy.value ||
    !canSend.value ||
    uploadOffer.value
  )
    return
  const generation = attachmentGeneration
  const valid = () => generation === attachmentGeneration && sameSelection(scope) && canSend.value
  attachmentReading.value = true
  fileError.value = ''
  try {
    const { prepareAttachments } = await import('./prepareAttachments')
    const nextImages = [...drafts.attachments(scope)]
    const nextFiles = [...drafts.fileAttachments(scope)]
    const { overflow, error } = await prepareAttachments(picked, nextImages, nextFiles, replace, valid)
    if (!valid()) return
    drafts.updateImages(scope.target, scope.epoch, scope.threadId, nextImages)
    drafts.updateFiles(scope.target, scope.epoch, scope.threadId, nextFiles)
    fileError.value = error
    if (overflow.length) {
      if (directory && projectUploadReady.value && projectFileProgress.value === null)
        uploadOffer.value = { scope, items: overflow, directory }
      else fileError.value = overflow[0].reason + '，暂时无法上传到工程目录。'
    }
  } catch {
    if (valid()) fileError.value = '附件读取失败，请重新选择。'
  } finally {
    if (generation === attachmentGeneration) attachmentReading.value = false
  }
}
function addAttachments(event: Event) {
  const input = event.target as HTMLInputElement
  if (input !== picker.value) return
  const picked = [...(input.files ?? [])]
  input.value = ''
  const choice = picking.value
  picking.value = null
  if (choice) void attach(picked, choice)
}
function pasteFiles(files: Blob[]) {
  if (selected.value)
    void attach(files, { scope: selected.value, replace: null, directory: projectDirectory.value })
}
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
  recordContext.value = null
  picking.value = null
  fileError.value = ''
  draftError.value = ''
  restoringDraft.value = undefined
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
const operationTargets = computed(() => environments.value.filter((env) => env.manageable))
const authorizedOperationTarget = (id: string) =>
  active && operationTargets.value.some((env) => env.target === id)
const composerInput = ref<InstanceType<typeof ComposerInput> | null>(null)
const messageInput = computed(() => composerText(draft.value, images.value.length ? 'image' : 'message'))
const inputReady = computed(
  () =>
    !!inputScope.value &&
    canSend.value &&
    !planMode.starting.value &&
    !attachmentReading.value &&
    !composerInput.value?.composing,
)
async function requestPlan(scope: SessionRef, text: string, signal: AbortSignal, kind: PlanRequest) {
  if (kind !== planMode.requestKind(scope) || !inputReady.value || signal.aborted)
    return '会话已变化，请重新核对。'
  return (await send(text, signal, kind)) ? '' : commandError.value || '请核对发送结果。'
}
function send(template?: string, planSignal?: AbortSignal, planUpdate?: PlanRequest) {
  const scope = selected.value
  const thread = commands.control.value?.thread
  const { text, valid } = template === undefined ? messageInput.value : composerText(template, 'prompt')
  if (!scope || !thread || !inputReady.value || !valid) return
  const expectedTurnId = thread.activeTurnId
  const original = template === undefined ? drafts.freeze(scope) : undefined
  const attachments = original?.images ?? []
  const documents = original?.files ?? []
  if (original) fileError.value = ''
  const message = {
    kind: 'message' as const,
    // A plan request must stay on the turn the user inspected.
    followCurrent: (!planSignal && commands.control.value?.serialMessages) || undefined,
    inputVersion: commands.control.value?.inputVersion ?? undefined,
    text,
    expectedTurnId,
    ...(attachments.length ? { images: attachments } : {}),
    ...(documents.length ? { files: documents } : {}),
  }
  const preview = previewMessage(
    scope,
    [text, ...documents.map(formatFileAttachment), ...attachments.map(() => '[image]')]
      .filter(Boolean)
      .join('\n'),
    { expectedTurnId, textOnly: !attachments.length && !documents.length, message, planUpdate },
    original?.restore,
  )
  const result = commands.submit(message, preview, planSignal)
  if (commands.sendingMessage.value) reader.followReply()
  if (template === undefined && commands.sendingMessage.value) composerInput.value?.dismissKeyboard()
  return result
}
const retryPrompt = ref<{
  id: string
  origin: HTMLElement
  expectedTurnId: string | null
  inputVersion?: string
} | null>(null)
function deliveryAction(id: string, origin: HTMLElement) {
  const item = visibleOutgoing.value.find((entry) => entry.id === id)
  if (!item?.message) return
  if (item.state === 'unknown' && item.operationId) void commands.checkMessage(item.scope, item.operationId)
  else if (item.state === 'rejected') {
    const control = commands.control.value
    retryPrompt.value = {
      id,
      origin,
      expectedTurnId: control ? control.thread.activeTurnId : item.message.expectedTurnId,
      inputVersion: control ? (control.inputVersion ?? undefined) : item.message.inputVersion,
    }
  }
}
const retryItem = computed(() =>
  visibleOutgoing.value.find((item) => item.id === retryPrompt.value?.id && item.state === 'rejected'),
)
watch(retryItem, (item) => {
  if (!item) retryPrompt.value = null
})
function retryMessage() {
  const item = retryItem.value
  const prompt = retryPrompt.value
  retryPrompt.value = null
  if (!item?.message || !prompt) return
  if (!inputReady.value || !currentRowScope(item.scope) || (mobile.value && !mobileChat.value)) {
    commandError.value = '当前会话暂时无法发送，请稍后重试。'
    return
  }
  if (!item.textOnly && Date.now() - item.startedAtMs > 15 * 60_000) {
    commandError.value = '附件已过期，请重新选择。'
    return
  }
  const { expectedTurnId, inputVersion } = prompt
  if (
    item.planUpdate &&
    (item.planUpdate !== planMode.requestKind(item.scope) ||
      expectedTurnId !== item.message.expectedTurnId ||
      inputVersion !== item.message.inputVersion)
  ) {
    commandError.value = '会话已变化，请从工作计划重新发起。'
    return
  }
  void commands.submit(
    { ...item.message, expectedTurnId, inputVersion, followCurrent: undefined },
    attempt(item),
  )
  if (commands.sendingMessage.value) reader.followReply()
}
function composerKey(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.repeat) return
  if (event.key === 'Enter' && !event.shiftKey && inputReady.value && (draft.value || images.value.length)) {
    event.preventDefault()
    send()
  }
}
const interruptPrompt = ref<{
  scope: SessionRef
  turnId: string
  title: string
  returnTo: HTMLElement | null
} | null>(null)
const interruptCurrent = computed(() => {
  const prompt = interruptPrompt.value
  return (
    !!prompt &&
    canInterrupt.value &&
    sameSelection(prompt.scope) &&
    (!mobile.value || mobileChat.value) &&
    commands.control.value?.thread.activeTurnId === prompt.turnId
  )
})
function stopShortcut(event: KeyboardEvent) {
  if (
    messageSearchOpen.value ||
    (!fullscreen.value && !canInterrupt.value) ||
    !interruptShortcut(event, '.chat')
  )
    return
  event.preventDefault()
  if (fullscreen.value) return exitFullscreen()
  openInterrupt()
}
function openInterrupt(event?: MouseEvent) {
  const scope = selected.value
  const thread = commands.control.value?.thread
  if (!scope || !thread?.activeTurnId || !canInterrupt.value || interruptPrompt.value) return
  const origin = event?.currentTarget ?? document.activeElement
  interruptPrompt.value = {
    scope,
    turnId: thread.activeTurnId,
    title: thread.title,
    returnTo: origin instanceof HTMLElement ? origin : null,
  }
}
function closeInterrupt() {
  interruptPrompt.value = null
}
function confirmInterrupt() {
  const turn = interruptCurrent.value ? interruptPrompt.value?.turnId : undefined
  closeInterrupt()
  if (turn) void commands.submit({ kind: 'interrupt', expectedTurnId: turn })
}
watch(interruptCurrent, (valid) => {
  if (!valid) closeInterrupt()
})

const temporaryTemplates = ref<string[]>([])
const templates = computed({
  get: () => props.promptLibrary?.items.value ?? temporaryTemplates.value,
  set: (value) => {
    if (!props.promptLibrary) temporaryTemplates.value = value
  },
})
const draft = computed({
  get: () => drafts.draft(checkingDraft.value ? inputScope.value : selected.value),
  set: (value: string) => {
    const row = selected.value
    if (row) drafts.updateDraft(row.target, row.epoch, row.threadId, value)
  },
})
const restoringDraft = shallowRef<AbortSignal>()
const draftError = ref('')
const canRestoreDraft = computed(
  () => !!selected.value && lifecycleScopeAvailable(selected.value) && drafts.recoverable(selected.value),
)
async function restoreDraft() {
  const scope = selected.value
  if (!scope || !canRestoreDraft.value || restoringDraft.value) return
  const signal = AbortSignal.timeout(12000)
  restoringDraft.value = signal
  draftError.value = ''
  try {
    await reader.scopedRead(scope, signal, async (current) => {
      const verified = await props.adapter.readPreferences(scope, current)
      if (
        !identityCurrent(current) ||
        !sameSelection(scope) ||
        !currentRow(scope) ||
        !lifecycleScopeAvailable(scope) ||
        scopeKey(verified) !== scopeKey(scope)
      )
        return
      observeInputAccount(scope, verified.scope)
      drafts.recover(scope, verified.scope)
    })
  } catch (error) {
    if (restoringDraft.value === signal && sameSelection(scope)) report(error, draftError)
  } finally {
    if (restoringDraft.value === signal) restoringDraft.value = undefined
  }
}
const inputHistory = computed(() =>
  recentInputs(
    transcript.value?.turns ?? [],
    visibleOutgoing.value
      .filter((item) => item.state === 'confirmed' && item.textOnly)
      .map((item) => item.text),
  ),
)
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
let refreshScope: AbortController | undefined
let refreshTimer: number | undefined
let refreshDue = Infinity
let lastRefreshStarted = -Infinity
const LIVE_WORKSPACE_REFRESH_MS = 6000
const LIVE_REFRESH_PER_TARGET_MS = 1500
let interval: number | undefined
let stream: ReturnType<typeof props.adapter.subscribe> | undefined
let refreshAgain = false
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
const lifecycle = useLifecycle(
  props.adapter,
  props.identity,
  writeReady,
  identityCurrent,
  lifecycleScopeAvailable,
  schedule,
  (target) => {
    const current = catalog.value.find((item) => item.kind === 'ready' && item.page.target === target)
    return current?.kind === 'ready' ? { target, epoch: current.page.epoch } : undefined
  },
)
const { knownOperations, loadOperationHistory, reviewHistoryOperation } = useOperationHistory({
  adapter: props.adapter,
  commands,
  lifecycle,
  selected,
  authorizedOperationTarget,
  identityCurrent,
  writeReady,
  schedule,
})
const { busy: lifecycleBusy } = lifecycle
const createTargets = computed(() =>
  catalog.value.flatMap((item) => {
    if (!props.manageThreads || item.kind !== 'ready') return []
    const { target, epoch } = item.page
    if (versions.value && versions.value[target]?.epoch !== epoch) return []
    const env = environments.value.find((candidate) => candidate.target === target)
    return env?.manageable && env.connection === 'online' ? [{ target, epoch, label: env.label }] : []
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
const {
  batchMode,
  batch,
  batchAction,
  batchBusy,
  batchPanels,
  batchRows,
  batchTarget,
  selectableBatch,
  cannotCommitBatch,
  batchDisabled,
  toggleBatch,
  selectBatchRows,
  commitBatch,
  changeArchiveMode,
  pruneSelection,
} = useSessionBatch({
  refs,
  groups,
  archived,
  selectedEnvironment,
  query,
  filterSelection,
  lifecycle,
  prefs,
  canDelete: () => props.deleteThreads,
  canManage: () => props.manageThreads,
  lifecycleBatchLimit: () => props.adapter.lifecycleBatchLimit,
  lifecycleScopeAvailable,
  changePreference,
  applyLifecycleResult,
  preferenceError,
  schedule,
  resetOn: [filter, targetFilter, query],
  closeQuickActions: () => {
    quickActionsRow.value = null
  },
})
const current = computed(() => (selected.value ? currentRow(selected.value) : undefined))
const {
  lifecycleError,
  management,
  managementAnchor,
  managementAction,
  managementNotice,
  managementError,
  managementNeedsReview,
  managementCopying,
  managedRow,
  managementActions,
  actionsFor,
  managementPending,
  quickActionAllowed,
  openQuickAction,
  openManagement,
  closeManagementAction,
  closeManagement,
  copyManaged,
  manageSession,
  checkManagement,
  directorySource,
  sessionEntry,
  sessionSyncing,
  releaseNote,
  lifecyclePending,
  enterSession,
  checkLifecycle,
} = useSessionManagement({
  lifecycle,
  archived,
  batchBusy,
  selected,
  current,
  currentRow,
  lifecycleScopeAvailable,
  lifecycleCurrent,
  canManage: () => props.manageThreads,
  canDelete: () => props.deleteThreads,
  closeQuickActions: () => {
    quickActionsRow.value = null
  },
  identityCurrent,
  verifyClipboard,
  readResumeEndpoint: (scope, signal) => props.adapter.readResumeEndpoint(scope, signal),
  readCreationModels: (scope, signal) => props.adapter.readCreationModels(scope, signal),
  applyModel: (settings) => commands.submit({ kind: 'settings', ...settings }),
  readDirectories: (scope, cursor, signal) => props.adapter.readDirectories(scope, cursor, signal),
  createDirectory: (scope, input, signal) => props.adapter.createDirectory(scope, input, signal),
  browseDirectories: (scope, query, signal) => props.adapter.browseDirectories(scope, query, signal),
  createTargets,
  selectedEnvironment,
  applyLifecycleResult,
  openLifecycleResult,
  sameSelection,
  control: commands.control,
  refreshCommandControl: async (force) => {
    await commands.refresh(force)
  },
  schedule,
})
// A new authorized map or a completed scan can arrive while history (or an
// older read-only control response) is still in flight. Recheck just this
// selection once per version instead of waiting for the next catalogue poll.
watch(
  () => {
    const row = current.value
    if (!row || !sessionSyncing.value) return null
    const version = versions.value?.[row.target]
    if (version?.epoch !== row.epoch) return null
    return JSON.stringify([rowKey(row), version.catalogRevision, row.thread.attached])
  },
  (key) => {
    if (key && !probing.value && document.visibilityState === 'visible') void commands.refresh(true)
  },
)
const taskSection = ref<TaskSection>()
const floatingPlan = computed(() => taskSection.value === 'plan')
let directPlan = false
function backFromTask() {
  if (directPlan) closeManagement()
  else taskSection.value = undefined
}
const closeSwipe = chatSwipe(
  () =>
    mobile.value &&
    mobileChat.value &&
    managedRow.value &&
    (!taskSection.value || taskSection.value === 'children') &&
    !lifecycleBusy.value &&
    !managementCopying.value
      ? rowKey(managedRow.value)
      : undefined,
  () => closeManagement(),
)
const swipePreview = ref(false)
async function toggleMute(row: SessionRef) {
  const { target, threadId } = row
  const matches = matchesSession(row)
  const enabled = !isMuted(row)
  const saved = await savePersonal((current) => {
    const mutedSessions = current.mutedSessions.filter((item) => !matches(item))
    if (enabled) mutedSessions.push({ target, threadId })
    return { mutedSessions }
  })
  if (!saved) showToast(syncError.value)
}
function exceptionTitle(scope: Pick<SessionRef, 'target' | 'threadId'>) {
  const row = refs.value.find(matchesSession(scope))
  return (row?.thread.title || scope.threadId) + ' · ' + label(scope.target)
}
const menuRow = computed(() => managedRow.value ?? (swipePreview.value ? current.value : undefined))
const canViewPlan = computed(
  () => !!current.value && !archived.value && lifecycleScopeAvailable(current.value),
)
const swipePlan = computed(() => canViewPlan.value && appearance.value.chatSwipeLeft === 'plan')
function chatForward() {
  const anchor = chatHeader.value?.menuButton() ?? null
  if (swipePlan.value) viewPlan(anchor)
  else if (current.value) openManagement(current.value, anchor)
}
watch(
  management,
  () => {
    directPlan = false
    taskSection.value = undefined
  },
  { flush: 'sync' },
)
// A non-modal plan may stay open while the user navigates the workspace.
watch(
  () =>
    floatingPlan.value &&
    (!canViewPlan.value ||
      !managedRow.value ||
      !sameSelection(managedRow.value) ||
      (mobile.value && !mobileChat.value)),
  (invalid) => {
    if (invalid) closeManagement(false)
  },
)
function viewPlan(event: MouseEvent | HTMLElement | null) {
  if (!current.value || !canViewPlan.value || floatingPlan.value) return
  openManagement(current.value, event)
  if (management.value) {
    directPlan = true
    taskSection.value = 'plan'
  }
}
function tapWorkspace(event: MouseEvent) {
  const target = event.target
  if (event.defaultPrevented || !(target instanceof Element)) return
  const inTranscript = chat.value?.contains(target)
  if (!inTranscript && !(floatingPlan.value && target.closest('.chat,.sessions,.tool-rail'))) return
  if (
    target.closest(
      'button,a,input,textarea,select,label,summary,[contenteditable],[role=button],[role=switch],[role=link],[tabindex]:not(.transcript)',
    ) ||
    !window.getSelection()?.isCollapsed
  )
    return
  // One tap dismisses the plan without also changing the mobile reading layout.
  if (floatingPlan.value) {
    if (!workspaceModalOpen.value && !activePanel.value && !drawerOpen.value) closeManagement(false)
    return
  }
  if (!interactionDock.value?.dismissFront() && mobile.value) toggleFullscreen()
}
function discussPlan() {
  const row = managedRow.value
  closeManagement(false)
  void nextTick(() => {
    if (row && sameSelection(row)) composerInput.value?.focusInput()
  })
}
async function inspectDeletion(signal: AbortSignal) {
  const row = managedRow.value
  const current = () =>
    row &&
    props.deleteThreads &&
    identityCurrent(signal) &&
    lifecycleScopeAvailable(row) &&
    managedRow.value &&
    rowKey(managedRow.value) === rowKey(row)
  if (!row || !current()) throw new Error('会话或连接已变化。')
  const result = await props.adapter.readDeleteDiagnostics(row, archived.value, signal)
  if (!current()) throw new Error('会话或连接已变化。')
  return result
}
const workspaceModalOpen = computed(
  () =>
    !!(settingsRef.value && statusThread.value) ||
    !!quotaRef.value ||
    !!uploadOffer.value ||
    creationOpen.value ||
    (!!management.value && !floatingPlan.value) ||
    !!detailRef.value ||
    !!historySearchRef.value ||
    !!recordContext.value ||
    !!retryPrompt.value ||
    !!interruptPrompt.value,
)
const messageSearchPanel = ref<InstanceType<typeof MessageSearchPanel> | null>(null)
function openMessageSearch() {
  messageSearchOpen.value = true
  void nextTick(() => messageSearchPanel.value?.focusInput())
}
function dismissMessageSearch() {
  closeMessageSearch()
  void nextTick(() => chatHeader.value?.menuButton()?.focus({ preventScroll: true }))
}
function inspectManagedSession(kind: 'search' | 'details') {
  if (!current.value || !managedRow.value || rowKey(current.value) !== rowKey(managedRow.value)) return
  const anchor = managementAnchor.value
  closeManagement(false)
  if (kind === 'search') openMessageSearch()
  else void openSessionDialog('details', anchor)
}
function pinManagedSession() {
  const row = managedRow.value
  if (!row) return
  void togglePin(row)
  closeManagement()
}
async function checkPendingManagement() {
  const entry = management.value
  await checkManagement()
  if (entry && entry === management.value && managementPending.value.length) openManagementRecords()
}
function showToast(message: string) {
  clearTimeout(toastTimer)
  toast.value = message
  toastTimer = window.setTimeout(() => (toast.value = ''), 2400)
}
// The live page may drop the selected row before its saved page arrives.
// Keep only a locator during this gap, never the detached thread's authority.
let waitingKey = ''
let unloadedKey = ''
watch([selected, archived, current, releaseNote], ([ref, cold, row, note]) => {
  if (!ref || cold || rowKey(ref) !== waitingKey) waitingKey = ''
  if (row || !ref || cold || rowKey(ref) !== unloadedKey) unloadedKey = ''
  if (!row) return
  if (note) {
    waitingKey = rowKey(row)
    if (restoredRow.value && restoredRow.value !== row) restoredRow.value = null
    return
  }
  if (!waitingKey || rowKey(row) !== waitingKey) return
  if (row.loaded === false) {
    if (managedRow.value && sameSelection(managedRow.value)) closeManagement()
    showToast('原会话已卸载，请点击「恢复会话」。')
  } else if (row.thread.attached) {
    showToast('会话未卸载，RC 已恢复监控。请在其他终端退出这条会话后重试。')
  } else return
  waitingKey = ''
})
function applyLifecycleResult(scope: SessionRef, action: LifecycleAction) {
  if (action !== 'rename') {
    reader.forget(scope)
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
    drafts.forget(scope)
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
function openLifecycleResult(scope: EnvironmentScope, result: LifecycleRecord, threadId = result.resourceId) {
  if (!threadId || !lifecycleCurrent(scope)) return
  creationOpen.value = false
  if (result.action !== 'create' || archived.value) {
    if (filter.value !== 'loaded') sessionFilters.showDevices(targetFilter.value ? scope.target : '')
    search.value = ''
    query.value = ''
  }
  // The blank thread may be usable before the saved catalog first includes it.
  void open({ target: scope.target, epoch: scope.epoch, threadId })
  schedule()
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
const { drag, reorderable, move, startDrag, moveDrag, endDrag } = useSessionReorder({
  batchMode,
  archived,
  reorderPeers,
  list,
  sort,
  prefs,
  currentRow,
  showToast,
  resetOn: [filter, targetFilter, query, batchMode, sort],
})
// A verified pending index can arrive before the next catalogue page.
// Only project badges here. Keep command eligibility on the native snapshot.
const badgeIndex = computed(() => {
  const index = new Map<string, Set<string>>()
  if (!archived.value)
    for (const item of pending.value) {
      const version = versions.value?.[item.target]
      if (item.complete && version?.epoch === item.epoch && item.revision >= version.revision)
        index.set(scopeKey(item), new Set(item.items.map((row) => row.threadId)))
    }
  return index
})
function rowAttention(row: Row) {
  if (row.muted) return false
  // An unkeyed warning cannot be matched to a resolved request.
  const { needsAttention, pendingKeys, pendingUncertain } = row.thread
  if (needsAttention && (pendingUncertain || !pendingKeys?.length)) return true
  return badgeIndex.value.get(scopeKey(row))?.has(row.threadId) ?? row.thread.needsAttention
}
function openRowInteraction(row: Row, event: MouseEvent) {
  const item = visiblePending.value.find((item) => rowKey(item) === rowKey(row))
  if (item) chooseInteraction(item, event)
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
const scanDisabled = computed(
  () => scanning.value || (archived.value ? refreshing.value : !scanScopes.value.length),
)
const {
  events: pullEvents,
  distance: pullDistance,
  pending: pullPending,
  threshold: pullThreshold,
} = listGestures(
  () =>
    mobile.value &&
    !mobileChat.value &&
    !drawerOpen.value &&
    !workspaceModalOpen.value &&
    !batchBusy.value &&
    !lifecycleBusy.value &&
    !props.connectionsLocked
      ? JSON.stringify([
          archived.value,
          selectedEnvironment.value,
          scanScopes.value.map((s) => [s.target, s.epoch]),
        ])
      : undefined,
  scan,
  () => (quickActionsRow.value ? (quickActionsRow.value = null) : openDrawer()),
  () => !scanDisabled.value,
  (key) => {
    if (!batchMode.value) quickActionsRow.value = key
  },
)
async function scan() {
  if (scanDisabled.value) return
  if (archived.value) {
    await refresh()
    return
  }
  const scopes = scanScopes.value
  if (!scopes.length) return
  scanning.value = true
  clearTimeout(scanTimer)
  scanResult.value = null
  try {
    const results = await Promise.allSettled(
      scopes.map(async (scope) => {
        if (!writeReady() || !currentRowScope(scope)) throw new Error('当前登录或连接已变化。')
        await props.adapter.scanCatalog(scope)
      }),
    )
    if (!active) return
    scanResult.value = results.some((result) => result.status === 'rejected') ? 'incomplete' : 'complete'
    if (scanResult.value === 'complete') {
      scanTimer = window.setTimeout(() => {
        scanResult.value = null
      }, 3000)
    }
    await refresh()
  } finally {
    scanning.value = false
  }
}
const {
  pageable,
  pageError,
  paginating,
  loadMore,
  readContinuation,
  listGesture,
  scrollSessionList,
  cancelPagination,
  pausePaginationForRefresh,
  finishPaginationRefresh,
  completedDepth,
  requestedDepth,
  clearDepths,
  commitDepths,
} = useSessionPagination({
  catalog,
  catalogQuery,
  filter,
  targetFilter,
  list,
  readCatalogPage: (scope, query, cursor, signal) =>
    props.adapter.readCatalogPage(scope, query, cursor, signal),
  currentRowScope,
  identityCurrent,
  refreshInProgress: () => !!refreshScope,
  report,
  denyTarget: denyLiveTarget,
})
function clearDeniedTarget(target: string, manageable: Set<string>) {
  manageable.delete(target)
  inputAccounts.delete(target)
  discardInputs(target)
  drafts.prune({}, manageable)
  denyPendingTarget(target)
  replaceCatalog(target, { kind: 'unavailable', target })
  if (selected.value?.target === target) reader.reset()
  if (rememberedSession?.target === target) dismissOpenSession()
}
function denyLiveTarget(target: string) {
  // A refresh started before the denial may still hold an authorized projection.
  refreshScope?.abort()
  clearDeniedTarget(
    target,
    new Set(environments.value.filter((env) => env.manageable).map((env) => env.target)),
  )
  schedule()
}
watch(
  [query, archived],
  () => {
    clearDepths()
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
    reader.clearCache()
    reader.reset()
    changeArchiveMode(isArchived)
  },
  { flush: 'sync' },
)
const selectedPending = computed(() =>
  visiblePending.value.find((row) => selected.value && rowKey(row) === rowKey(selected.value)),
)
const quotaRecovery = computed(() => commands.control.value?.quotaRecovery)
const statusThread = computed(() => commands.control.value?.thread ?? current.value?.thread)
// Both visible status indicators follow the same authorized catalog row.
// An independent control snapshot remains available for command eligibility,
// but must not override a newer catalog status in the header.
const headerThread = computed(() => current.value?.thread)
const selectedMuted = computed(() => !!selected.value && !canNotify(selected.value))
const headerStatusTone = computed(() =>
  current.value ? sessionStatusTone(current.value.thread, current.value.loaded, selectedMuted.value) : 'cold',
)
const usage = useUsage(async (scope, signal) => {
  if (!identityCurrent(signal)) throw new Error('身份已变化。')
  const result = await props.adapter.readLimits(scope, signal)
  if (!identityCurrent(signal) || !currentRowScope(scope)) throw new Error('身份或连接已变化。')
  return result
})
const quota = computed(() => usage.value(selected.value))
function pullUsage() {
  const scope = selected.value
  if (scope && !archived.value && currentRowScope(scope)) void usage.pull(scope)
}
watch([selected, archived], pullUsage)
const {
  hasAnswerDraft,
  visiblePending,
  pendingNotice,
  pendingOutsideList,
  interactionDock,
  inlineTarget,
  globalPopup,
  dockInteractions,
  activeInteraction,
  pendingSources,
  chooseInteraction,
  closeInlineInteraction,
  interactionConnected,
  interactionStatus,
  readInteraction,
  respondInteraction,
  resolveInteraction,
  responseState,
  interactionDenied,
  queuePendingRefresh,
  readIndex,
  currentIndexRead,
  publishIndex,
  denyPendingTarget,
  cancelPendingReads,
  applyPendingVersions,
  disconnectPending,
  clearInteractionPresentation,
} = useSessionInteractions({
  canNotify,
  pending,
  visibleRows,
  appearance,
  archived,
  selected,
  environments,
  environmentLoaded,
  versions,
  label,
  commands,
  readInteractions: (scope, signal) => props.adapter.readInteractions(scope, signal),
  readPendingIndex: (scope, signal, onBusy) => props.adapter.readPendingIndex(scope, signal, onBusy),
  isActive: () => active,
  identityCurrent,
  writeReady,
  expire,
  forgetForbidden,
  denyTarget: denyLiveTarget,
  openSession: open,
  schedule,
})
const outsideAlerts = computed(() =>
  pendingOutsideList.value.filter((item) => !preparingTargets.value.has(item.target)),
)
const listSections = computed(() => {
  const sections = groups.value
  if (!outsideAlerts.value.length) return sections
  // Off-list requests get one section immediately after the last pinned group.
  return [...sections.filter((group) => group.pinned), null, ...sections.filter((group) => !group.pinned)]
})
// The pending index can return focus before the catalog moves the row.
// Moving an existing DOM node can blur its button even though it stays visible.
watch(listSections, () => {
  const button = document.activeElement
  if (button instanceof HTMLButtonElement && list.value?.contains(button) && button.closest('.thread-entry'))
    restoreLostFocus(() => restoreControl(button))
})
const sessionListEmpty = computed(() => {
  if (loading.value || error.value || visibleRows.value.length || pendingOutsideList.value.length)
    return false
  const scoped = catalog.value.filter(
    (item) => !selectedEnvironment.value || resultTarget(item) === selectedEnvironment.value,
  )
  return scoped.length > 0 && scoped.every((item) => item.kind === 'ready' && !prefs.initialRead(item.page))
})
function bindInteractionDock(node: unknown) {
  interactionDock.value = node as typeof interactionDock.value
}
function label(target: string) {
  return environments.value.find((env) => env.target === target)?.label ?? target
}
function expire() {
  if (!active) return
  active = false
  cancelPendingReads()
  refreshScope?.abort()
  cancelPagination()
  reader.clearCache()
  reader.reset()
  stream?.close()
  prefs.prune([])
  usage.prune([])
  drafts.clear()
  outgoing.value = []
  clearInteractionPresentation()
  emit('expired')
}
function identityCurrent(signal?: AbortSignal) {
  return active && props.identityCurrent(props.identity, signal)
}
function writeReady(signal?: AbortSignal) {
  return active && !probing.value && !recovering.value && props.identityWriteReady(props.identity, signal)
}
async function verifyClipboard(signal: AbortSignal) {
  if (!active || signal.aborted) return false
  const verified = await props.verifySensitive(props.identity, signal)
  return verified && identityCurrent(signal)
}
function report(e: unknown, output = error) {
  if (e instanceof ApiError && e.status === 401) expire()
  else output.value = (e as Error).message
}
const {
  SshTerminal,
  terminal,
  terminalWindow,
  terminalLabel,
  refreshTerminal,
  openTerminal,
  forgetTerminal,
  forgetTerminalTarget,
  reportTerminal,
  rememberTerminal,
} = useTerminalWorkspace({
  current,
  inspection: computed(() => {
    const row = managedRow.value
    return row && sameSelection(row) && !managementAction.value && !taskSection.value ? row : undefined
  }),
  versions,
  environments,
  archived,
  workspaceModalOpen,
  device: () => props.identity.deviceId,
  valid: (row) => writeReady() && !!currentRow(row),
  showToast,
})
function forgetForbidden(scope: SessionRef) {
  reader.forget(scope)
  if (selected.value && rowKey(selected.value) === rowKey(scope)) {
    waitingKey = unloadedKey = ''
    reader.reset(true)
  }
  forgetTerminal(scope)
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
  drafts.forget(scope)
  showToast('会话授权已变化，正在重新核对目录。')
  schedule()
}
function targetRevision(scope: EnvironmentScope) {
  return environments.value.find((item) => item.target === scope.target)?.configRevision
}
function saveLayout(scope: SessionRef) {
  saveOpenSession(props.identity, scope, archived.value, {
    account: prefs.accountScope(scope),
    revision: targetRevision(scope),
    fullscreen: fullscreen.value,
  })
}
watch(
  [
    fullscreen,
    () => selected.value && prefs.accountScope(selected.value),
    () => selected.value && targetRevision(selected.value),
  ],
  () => {
    const scope = selected.value
    if (!scope || rememberedSession || !active || !currentRowScope(scope)) return
    const saved = readOpenSession(props.identity)
    if (saved && rowKey(saved) === rowKey(scope)) saveLayout(scope)
  },
)
function resetForReconnect() {
  const saved = readOpenSession(props.identity)
  if (saved && selected.value && rowKey(saved) === rowKey(selected.value)) rememberedSession = saved
  reader.reset()
}
function open(ref: SessionRef, keep = false) {
  if (!keep) {
    rememberedSession = null
    if (restoredRow.value && rowKey(restoredRow.value) !== rowKey(ref)) restoredRow.value = null
    mobileChat.value = true
    saveLayout(ref)
  }
  return reader.load(ref, keep ? 'latest' : 'open')
}
function dismissOpenSession() {
  rememberedSession = null
  clearOpenSession()
}
function backToList() {
  reader.leavePage()
  dismissOpenSession()
  mobileChat.value = false
}
watch(selected, (scope) => {
  if (!scope && active) {
    restoredRow.value = null
    if (!rememberedSession) backToList()
    else mobileChat.value = false
  }
})
function locateSaved(ref: SessionRef, archived: boolean, signal: AbortSignal, current: () => boolean) {
  return restoreRow(
    ref,
    () => props.adapter.readCatalogPage(ref, { search: ref.threadId, archived }, null, signal),
    current,
  )
}
async function restoreOpenSession(scope: EnvironmentScope, signal: AbortSignal) {
  const locator = rememberedSession
  if (!locator || locator.target !== scope.target || !currentRowScope(scope)) return
  const current = () => rememberedSession === locator && identityCurrent(signal) && currentRowScope(scope)
  const matches = () =>
    scope.epoch === locator.epoch ||
    (locator.account &&
      prefs.accountScope(scope) === locator.account &&
      Number.isSafeInteger(locator.revision) &&
      locator.revision === targetRevision(scope))
  if (scope.epoch !== locator.epoch && !prefs.loaded(scope)) return
  if (!matches()) return dismissOpenSession()
  const saved = { ...locator, epoch: scope.epoch }
  try {
    const row = await locateSaved(saved, saved.archived, signal, () => current() && !!matches())
    if (!current()) return
    if (!matches() || row === null) return dismissOpenSession()
    if (row) {
      void open(row)
      if (saved.fullscreen) fullscreen.value = true
    }
  } catch (e) {
    if (!active || signal.aborted || rememberedSession !== locator) return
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
    void prefs.markSeen(ref, row.thread.lastAgentVersion, () => currentRow(ref)?.thread.lastAgentVersion)
  }
}
async function refresh() {
  if (!active) return
  if (refreshScope) {
    refreshAgain = true
    return
  }
  lastRefreshStarted = performance.now()
  pausePaginationForRefresh()
  const ctl = (refreshScope = new AbortController())
  refreshing.value = true
  const requested = catalogQuery.value
  const initial = !environmentLoaded.value
  const currentRefresh = () =>
    !ctl.signal.aborted &&
    identityCurrent(ctl.signal) &&
    requested.search === catalogQuery.value.search &&
    requested.archived === catalogQuery.value.archived
  const completedDepths = new Map<string, number>()
  let catalogRefreshSucceeded = false
  const pageFailures: string[] = []
  const deniedTargets = new Set<string>()
  try {
    const stage = streamIssue.value ? 'disconnected-environments' : undefined
    if (!(await props.revalidateRecovery(props.identity, ctl.signal, stage)) || !currentRefresh()) return
    const env = await props.adapter.listEnvironments(ctl.signal)
    if (!(await props.revalidateRecovery(props.identity, ctl.signal)) || !currentRefresh()) return
    const allowed = new Set(env.filter((e) => e.manageable && e.connection === 'online').map((e) => e.target))
    const manageable = new Set(env.filter((item) => item.manageable).map((item) => item.target))
    if (
      initial &&
      Object.keys(versions.value ?? {}).some((target) => !env.some((item) => item.target === target))
    )
      refreshAgain = true
    for (const previous of environments.value) {
      const replacement = env.find((item) => item.target === previous.target && item.manageable)
      if (!replacement || replacement.configRevision !== previous.configRevision) {
        inputAccounts.delete(previous.target)
        discardInputs(previous.target)
      }
    }
    environments.value = env
    drafts.prune({}, manageable)
    environmentLoaded.value = true
    catalog.value = catalog.value.filter((item) => allowed.has(resultTarget(item)))
    pending.value = pending.value.filter((index) => allowed.has(index.target))
    const chosen = selected.value
    if (
      chosen &&
      (!allowed.has(chosen.target) ||
        (versions.value?.[chosen.target] && versions.value[chosen.target].epoch !== chosen.epoch))
    )
      resetForReconnect()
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
    const scopeValid = (scope: EnvironmentScope) =>
      allowed.has(scope.target) && (!versions.value || versions.value[scope.target]?.epoch === scope.epoch)
    function denyTarget(target: string) {
      deniedTargets.add(target)
      clearDeniedTarget(target, manageable)
      loading.value = false
    }
    async function readTarget(target: string) {
      const targetCtl = new AbortController()
      const signal = AbortSignal.any([ctl.signal, targetCtl.signal, AbortSignal.timeout(12000)])
      const known = versions.value?.[target]
      let indexScope = known ? { target, epoch: known.epoch } : null
      // Known epochs allow pending state and first page to be fetched in
      // parallel. Both endpoints independently authorize the current owner.
      let indexRead = indexScope ? readIndex(indexScope, signal) : null
      let page: CatalogPage | null = null
      let activePage: CatalogPage | null = null
      let lastProjection: CatalogPage | null = null
      let retainedHistory = false
      let earlySelection: string | null = null
      let depth = 1
      function failedHistory(cause: unknown) {
        pageFailures.push(label(target) + ' · 历史目录暂不可用（' + workspaceReadReason(cause) + '）')
        // Only a transient failure can reuse passive history from this authorized
        // epoch and query. New pages win, and the next read starts at page one.
        const transient =
          cause instanceof ApiError
            ? cause.status === 0 || cause.status === 429 || cause.status >= 500
            : cause instanceof DOMException && cause.name === 'TimeoutError'
        if (
          transient &&
          lastProjection &&
          (!page || (scopeKey(page) === scopeKey(lastProjection) && completedDepth(lastProjection) > depth))
        ) {
          page = page ? { ...mergeActiveCatalog(lastProjection, page), nextCursor: null } : lastProjection
          depth = completedDepth(lastProjection)
          retainedHistory = true
        }
      }
      // The loaded projection is independent of the native historical catalog.
      // Empty/search/archive views retain the authoritative native pagination.
      if (!requested.archived && !requested.search) {
        try {
          activePage = await props.adapter.readActiveCatalog(target, signal)
          if (!currentRefresh() || !scopeValid(activePage)) return
          if (!indexScope || indexScope.epoch !== activePage.epoch) {
            indexScope = { target, epoch: activePage.epoch }
            indexRead = readIndex(indexScope, signal)
          }
          const activity = await indexRead
          if (!currentRefresh() || !scopeValid(activePage)) return
          if (activity && !currentIndexRead(activity, !activity.index)) {
            schedule()
            return
          }
          if (activity?.error instanceof ApiError && [401, 403, 404].includes(activity.error.status))
            throw activity.error
          if (
            activity?.index &&
            (activePage.rows.length || currentRowScope(activePage)) &&
            (await props.revalidateRecovery(props.identity, ctl.signal)) &&
            currentRefresh() &&
            scopeValid(activePage)
          ) {
            publishIndex(activity)
            // With zero unload delay (or a suspended phone) we can miss the
            // intermediate waiting state. A complete live list still tells
            // us when the selected ID has just left this exact connection.
            const prior = current.value
            if (
              prior?.loaded &&
              scopeKey(prior) === scopeKey(activePage) &&
              loadedState(activePage, prior.threadId) === false
            ) {
              unloadedKey = rowKey(prior)
              restoredRow.value = null
            }
            // Retain only prior passive history for this still-authorized epoch
            // until the new bounded native page arrives; do not keep stale live state.
            const old = catalog.value.find((item) => item.kind === 'ready' && resultTarget(item) === target)
            const passive =
              old?.kind === 'ready' && old.page.epoch === activePage.epoch
                ? old.page.rows.filter(
                    (row) =>
                      row.status === 'notLoaded' &&
                      !old.page.loadedIds.includes(row.id) &&
                      !activePage!.loadedIds.includes(row.id),
                  )
                : []
            lastProjection = { ...activePage, rows: [...activePage.rows, ...passive] }
            replaceCatalog(target, { kind: 'ready', page: lastProjection })
            loading.value = false
            const activePrefs = prefs.pull(activePage, versions.value?.[target]?.preferencesRevision ?? 0)
            if (
              rememberedSession?.target === target &&
              activePage.loadedIds.includes(rememberedSession.threadId)
            ) {
              if (rememberedSession.epoch !== activePage.epoch) await activePrefs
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
          indexRead = readIndex(indexScope, signal)
        }
        const count = requestedDepth(page)
        try {
          await continueCatalog(
            page,
            count,
            (scope, cursor) => readContinuation(scope, requested, cursor, signal, depth + 1),
            (next) => {
              page = next
              depth++
            },
            () => currentRefresh() && !!page && scopeValid(page),
          )
        } catch (error) {
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) throw error
          failedHistory(error)
        }
      } catch (error) {
        if (ctl.signal.aborted || !currentRefresh()) return
        if (error instanceof ApiError && error.status === 401) throw error
        if (error instanceof ApiError && [403, 404].includes(error.status)) {
          denyTarget(target)
          targetCtl.abort()
          return
        }
        if (activePage) failedHistory(error)
        page ??= activePage
      }
      if (activePage && page && activePage !== page && activePage.epoch === page.epoch)
        page = mergeActiveCatalog(activePage, page)
      const result = indexRead ? await indexRead : null
      if (!currentRefresh()) return
      // A history timeout can expire the shared deadline after the index was
      // verified. Keep the existing index and still check its authorization.
      if (result && !currentIndexRead(result, !result.index || retainedHistory)) {
        schedule()
        return
      }
      if (result?.error instanceof ApiError && result.error.status === 401) throw result.error
      if (result?.error instanceof ApiError && [403, 404].includes(result.error.status))
        deniedTargets.add(target)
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
      if (result) publishIndex(result)
      else pending.value = pending.value.filter((index) => index.target !== target)
      const before = selected.value
      if (!page) {
        replaceCatalog(target, { kind: 'unavailable', target })
        if (before?.target === target && !indexScope) resetForReconnect()
        loading.value = false
        return
      }
      replaceCatalog(target, { kind: 'ready', page })
      completedDepths.set(scopeKey(page), depth)
      loading.value = false
      const pagePrefs = prefs.pull(page, versions.value?.[target]?.preferencesRevision ?? 0)
      confirmReadConnection()
      const notification = requestedNotification
      if (notification?.target === target && !requested.archived && !requested.search) {
        requestedNotification = null
        targetFilter.value = target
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
      if (rememberedSession?.target === target) {
        if (rememberedSession.epoch !== page.epoch) await pagePrefs
        await restoreOpenSession(page, signal)
      }
      if (
        before?.target === target &&
        before.epoch === page.epoch &&
        !current.value &&
        (waitingKey || unloadedKey)
      ) {
        // A long-running session can fall well beyond the first saved page
        // the moment it leaves the active list. Read just that original ID.
        // Keep the locator across transient errors so the next ordinary
        // directory refresh can retry. Never carry it to another selection.
        const valid = () =>
          currentRefresh() && sameSelection(before) && (waitingKey || unloadedKey) === rowKey(before)
        try {
          const row = await locateSaved(before, false, signal, valid)
          if (row === null && valid()) waitingKey = unloadedKey = ''
        } catch (error) {
          if (valid()) {
            if (error instanceof ApiError && [403, 404].includes(error.status)) forgetForbidden(before)
            else failedHistory(error)
          }
        }
      }
      if (!currentRefresh()) return
      if (
        before?.target === target &&
        selected.value &&
        rowKey(selected.value) === rowKey(before) &&
        rowKey(before) !== earlySelection
      ) {
        if (before.epoch !== page.epoch) reader.reset()
        else if (current.value) {
          if (archived.value) void open(before, true)
          void commands.refresh()
          pullUsage()
        }
      }
    }
    await runCatalogRefresh(allowed, priority, currentRefresh, readTarget)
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
    drafts.prune(authorizedVersions, manageable)
    pruneSelection()
    const live = new Set(preferenceScopes.map(scopeKey))
    commitDepths(completedDepths, live)
    catalogRefreshSucceeded = pageFailures.length === 0
    rememberInputTimes(live)
    error.value = pageFailures.join(' · ')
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
    if (active && !ctl.signal.aborted) {
      ctl.abort()
      report(e)
    }
  } finally {
    if (refreshScope === ctl) {
      refreshScope = undefined
      refreshing.value = false
      finishPaginationRefresh(catalogRefreshSucceeded && currentRefresh())
      loading.value = false
      if (refreshAgain) {
        refreshAgain = false
        schedule()
      }
    }
  }
}
function schedule() {
  scheduleRefresh(250)
}
let missedRefresh = false
function scheduleRefresh(delay: number) {
  const due = performance.now() + delay
  if (!active || (refreshTimer !== undefined && refreshDue <= due)) return
  clearTimeout(refreshTimer)
  refreshDue = due
  refreshTimer = window.setTimeout(() => {
    refreshTimer = undefined
    refreshDue = Infinity
    if (document.visibilityState === 'hidden') {
      probing.value = true
      missedRefresh = true
      return
    }
    void refresh()
  }, delay)
}
const executionSessions = ref(new Set<string>())
const liveActivity = ref<LiveActivity | null>(null)
const selectedExecutionKey = computed(() => {
  const scope = selected.value
  return scope ? sessionKey(scope.target, scope.epoch, scope.threadId) : ''
})
const showExecution = computed(
  () => !archived.value && executionSessions.value.has(selectedExecutionKey.value),
)
function toggleExecution() {
  const key = selectedExecutionKey.value
  if (!key) return
  if (showExecution.value) executionSessions.value.delete(key)
  else executionSessions.value.add(key)
}

function verifyForeground() {
  // The authenticated pong establishes liveness, not the validity of an
  // earlier control snapshot. Preserve drafts and in-flight response locks.
  if (!probing.value || document.visibilityState === 'hidden') return
  disconnectPending(true)
  commands.control.value = null
  probing.value = false
  if (missedRefresh) {
    missedRefresh = false
    schedule()
  }
  const scope = selected.value
  if (scope && versions.value?.[scope.target]?.epoch === scope.epoch) void commands.refresh(true)
  for (const [target, { epoch }] of Object.entries(versions.value ?? {})) {
    if (interactionConnected({ target, epoch })) queuePendingRefresh({ target, epoch })
  }
}
const event = createWorkspaceEventHandler({
  versions,
  catalog,
  selected,
  refreshMutes,
  identityCurrent,
  initialReadInFlight: () => !environmentLoaded.value && !!refreshScope,
  resetSelection() {
    // A catalog started before the epoch change holds the old binding revision.
    refreshScope?.abort()
    resetForReconnect()
  },
  receiveTranscript(event) {
    if (event.collaboration && !probing.value && document.visibilityState === 'visible')
      commands.syncMode(event.scope, event.collaboration)
    if (showExecution.value && event.activity !== undefined) liveActivity.value = event.activity
    if (!event.reset && !event.turns.length) return
    if (!reader.acceptLive(event)) {
      reader.clearLive()
      syncLiveSelection(true)
    }
  },
  applyPendingVersions,
  refreshPending(scope) {
    if (document.visibilityState === 'visible' && interactionConnected(scope)) queuePendingRefresh(scope)
  },
  pruneEnvironmentData(next, scopes) {
    outgoing.value = outgoing.value.filter(
      (item) => !next[item.scope.target] || next[item.scope.target].epoch === item.scope.epoch,
    )
    drafts.prune(
      next,
      new Set(environments.value.filter((item) => item.manageable).map((item) => item.target)),
    )
    prefs.prune(scopes)
    usage.prune(scopes)
  },
  probing() {
    probing.value = true
  },
  connected() {
    if (probing.value) verifyForeground()
    if (streamIssue.value) {
      // A second disconnect can invalidate the identity while a slow catalog
      // is still loading. Let the scheduled recovery verify it without waiting.
      if (!props.identityWriteReady(props.identity)) refreshScope?.abort()
      void checkAssets()
      void refreshMutes()
    }
    streamIssue.value = null
    transcriptSync.connected()
  },
  disconnected(issue) {
    // A retry may fail before the replacement server has opened its listener.
    if (!streamIssue.value || issue === 'update') streamIssue.value = issue
    transcriptSync.disconnected(issue === 'update')
    disconnectPending(probing.value)
    liveActivity.value = null
    emit('degraded')
    usage.disconnected()
  },
  responsive: verifyForeground,
  schedule(connectionChanged) {
    if (document.visibilityState === 'hidden') {
      probing.value = true
      missedRefresh = true
      return
    }
    if (connectionChanged) {
      schedule()
      return
    }
    const targets = Object.keys(versions.value ?? {}).length
    const interval = Math.max(LIVE_WORKSPACE_REFRESH_MS, LIVE_REFRESH_PER_TARGET_MS * targets)
    scheduleRefresh(Math.max(250, lastRefreshStarted + interval - performance.now()))
  },
})
const checkAssets = useAssetRefresh(() =>
  Boolean(
    streamIssue.value ||
    recovering.value ||
    serviceUpdates.progressOpen.value ||
    props.shellModal ||
    props.connectionsLocked ||
    activePanel.value ||
    workspaceModalOpen.value ||
    batchMode.value ||
    messageSearchOpen.value ||
    commandBusy.value ||
    lifecycleBusy.value ||
    batchBusy.value ||
    projectFileProgress.value !== null ||
    attachmentReading.value ||
    composerInput.value?.composing ||
    drafts.hasDraft() ||
    hasAnswerDraft() ||
    outgoing.value.some((item) => item.state !== 'confirmed'),
  ),
)
function syncLiveSelection(force = false) {
  const scope = !archived.value && (!mobile.value || mobileChat.value) ? selected.value : null
  liveActivity.value = null
  stream?.selectTranscript(scope, !!scope && showExecution.value, force)
}
watch(
  [() => (!mobile.value || mobileChat.value ? selectedExecutionKey.value : ''), archived, showExecution],
  () => syncLiveSelection(),
)
onMounted(() => {
  layoutMedia.addEventListener('change', updateViewport)
  window.addEventListener('keydown', stopShortcut)
  window.addEventListener(READ_CONNECTION_LOST, connectionLost)
  window.addEventListener(READ_CONNECTION_RESTORED, connectionRestored)
  stopObservingViewport = observeViewport(updateViewport)
  updateViewport()
  stream = props.adapter.subscribe(props.identity, event)
  syncLiveSelection()
  void refresh()
  interval = window.setInterval(() => {
    if (document.visibilityState !== 'visible' || probing.value) return
    retryMutes()
    transcriptSync.poll()
    // The 10 s periodic poll must not restart a 12 s foreground read.
    // Event-driven authorization and revision refreshes still take priority.
    if (!paginating.value.size) schedule()
    if (quotaRecovery.value) {
      void commands.refresh()
      pullUsage()
    }
    for (const result of catalog.value)
      if (result.kind === 'ready' && versions.value?.[result.page.target]?.preferencesRevision === undefined)
        void prefs.pull(result.page, 0, true)
  }, 10000)
})
onBeforeUnmount(() => {
  layoutMedia.removeEventListener('change', updateViewport)
  window.removeEventListener('keydown', stopShortcut)
  window.removeEventListener(READ_CONNECTION_LOST, connectionLost)
  window.removeEventListener(READ_CONNECTION_RESTORED, connectionRestored)
  stopObservingViewport?.()
  viewportFrame.cancel()
  fitViewport()
  active = false
  cancelPendingReads()
  refreshScope?.abort()
  cancelPagination()
  usage.prune([])
  reader.reset()
  stream?.close()
  clearTimeout(refreshTimer)
  clearTimeout(scanTimer)
  clearTimeout(toastTimer)
  clearInterval(interval)
})
</script>
<template>
  <WorkspaceFrame
    @pointerdown.capture="closeQuickActionsOutside"
    @click="tapWorkspace"
    class="unified-reader"
    :class="{ 'chat-fullscreen': fullscreen, 'chat-reading': reading }"
    :inert="shellModal"
    :list-width="appearance.width"
    :chat-width="appearance.chatWidth"
    :mobile="mobile"
    :mobile-chat="mobileChat"
    :chat-scope="current ? rowKey(current) + (swipePlan ? 'plan' : 'menu') : undefined"
    @chat-back="backToList"
    @preview-forward="swipePreview = $event && !floatingPlan"
    @chat-forward="chatForward"
    :rail-open="railOpen"
    :content-inactive="workspaceModalOpen || !!activePanel"
    @close-rail="closeDrawer"
    @update:list-width="appearance.width = $event"
  >
    <template #rail>
      <ToolRail
        :inert="workspaceModalOpen || connectionsLocked || (mobile && !!activePanel)"
        v-if="!mobile || railOpen"
        :key="drawerOpen ? 'drawer' : 'desktop'"
        ref="toolRail"
        :id="railOpen ? railId : undefined"
        :expanded="railOpen"
        :pinned="pinned"
        :drawer="drawerOpen"
        :style="drawerOpen ? railViewportStyle : undefined"
        :mobile="mobile"
        :attention-count="visiblePending.length"
        :can-manage-users="canManageUsers"
        :update-available="
          !!serviceUpdates.status.value?.latest && serviceUpdates.status.value.strategy !== 'ignore'
        "
        :active-panel="activePanel"
        :theme="resolvedTheme"
        :theme-preference="appearance.theme"
        @toggle="desktopRail.togglePin"
        @dismiss="dismissRail"
        @pointerenter="desktopRail.enter"
        @pointerleave="desktopRail.leave"
        @select-theme="setTheme"
        @action="navigate"
      >
        <template #account>
          <slot
            name="account"
            :connection-state="accountConnectionState"
            :footer="mobile || railOpen ? 'expanded' : 'compact'"
            :on-menu-change="mobile ? undefined : desktopRail.accountMenuChanged"
          />
        </template>
      </ToolRail>
    </template>
    <template #sessions>
      <WorkspaceListHeader
        ref="listHeader"
        :scan-complete="scanResult === 'complete' && !archived"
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
      >
        <template v-if="mobile && !mobileChat" #account>
          <slot
            name="account"
            :connection-state="accountConnectionState"
            :navigation="railNavigation"
            :open-navigation="openDrawer"
          />
        </template>
        <template v-if="mobile" #actions>
          <div ref="listNotice" class="list-notice" />
          <div ref="headerActions" class="header-actions" />
        </template>
      </WorkspaceListHeader>
      <p v-if="scanResult === 'incomplete' && !archived" class="scan-notice failed" role="status">
        部分连接的扫描结果未确认，正在同步会话目录。
      </p>
      <WorkspaceSessionFilters
        :groups="filterGroups"
        :selection="filterSelection"
        :disabled="batchBusy || lifecycleBusy"
        @kind="sessionFilters.chooseKind"
        @value="sessionFilters.chooseValue"
      />
      <WorkspaceListActions
        :mobile="mobile"
        ref="listActions"
        :quick-target="headerActions"
        :search-open="listSearchVisible"
        :scan-title="archived ? '刷新历史会话' : '扫描当前用户的活动及已保存会话'"
        :scan-label="archived ? '刷新历史' : scanning ? '扫描中' : '扫描会话'"
        :scanning="scanning || (archived && refreshing)"
        :scan-disabled="scanDisabled"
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
        @batch="batchMode = !batchMode"
        @sort="sort = ($event.target as HTMLSelectElement).value as SortMode"
      >
        <template #search>
          <form
            v-if="mobile || listSearchVisible"
            class="search"
            @submit.prevent="submitSearch"
            @keydown.esc.stop.prevent="mobile ? clearSearch() : toggleListSearch()"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <circle cx="10.5" cy="10.5" r="6.5" />
              <path d="m15 15 5 5" />
            </svg>
            <input
              ref="listSearchInput"
              v-model="search"
              maxlength="160"
              aria-label="搜索会话"
              :placeholder="mobile ? '搜索' : '搜索会话、工作目录或消息'"
            />
            <button v-if="search" type="button" title="清空搜索" @click="clearSearch">×</button>
          </form>
        </template></WorkspaceListActions
      >
      <div v-if="batchMode" class="session-filters">
        <select v-model="batchAction" aria-label="批量操作" :disabled="batchBusy">
          <option v-if="manageThreads && !archived" value="archive">归档</option>
          <option v-if="manageThreads && archived" value="unarchive">恢复归档</option>
          <option v-if="deleteThreads" value="delete">永久删除</option>
          <option value="pin">置顶</option>
          <option value="unpin">取消置顶</option>
          <option value="seen">标记已读</option>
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
        v-for="receipt in batchPanels"
        :key="receipt.batchId"
        role="region"
        aria-label="批量操作结果"
        class="reader-batch-results"
      >
        <strong>批量操作结果</strong>
        <code>{{ receipt.batchId }}</code>
        <p v-if="!receipt.unverified" role="status">
          已确认 {{ receipt.confirmed }} · 已拒绝 {{ receipt.rejected }} · 已跳过 {{ receipt.skipped }} ·
          待核对 {{ receipt.waiting
          }}<span v-if="receipt.reviewed"> · 已人工核对 {{ receipt.reviewed }}</span>
        </p>
        <button
          v-if="receipt.waiting"
          class="outline"
          :disabled="batchBusy || receipt.checking"
          @click="lifecycle.checkBatch(receipt.batchId)"
        >
          核对批次
        </button>
        <p v-if="receipt.error" role="alert" class="error">{{ receipt.error }}</p>
        <ul v-if="!receipt.unverified">
          <li v-for="item in receipt.items" :key="item.threadId">
            {{ item.title }} · {{ batchResultLabels[item.state] }}
            <span v-if="item.reviewed"> · 已人工核对</span>
            <code
              v-if="
                !item.reviewed &&
                ['unknown', 'pending', 'submitting', 'awaiting_confirmation'].includes(item.state)
              "
              >{{ item.id }}</code
            >
            <small v-if="item.message" class="muted">{{ connectionText(item.message) }}</small>
          </li>
        </ul>
      </section>
      <div
        v-if="pullDistance || pullPending"
        role="status"
        class="pull-refresh"
        :style="{ height: (pullPending ? 36 : pullDistance / 2) + 'px' }"
      >
        <span :class="{ spinning: pullPending }" aria-hidden="true">{{
          pullPending ? '↻' : pullDistance >= pullThreshold ? '↑' : '↓'
        }}</span>
        {{ pullPending ? '正在刷新…' : pullDistance >= pullThreshold ? '松开刷新' : '下拉刷新' }}
      </div>
      <div
        ref="list"
        v-on="pullEvents"
        class="thread-list"
        @scrollend="listGesture"
        @wheel.passive="listGesture"
        @touchstart="listGesture"
        @touchmove="listGesture"
        @touchcancel="listGesture"
        @pointerdown.self="listGesture"
        @keydown="listGesture"
        @scroll.passive="scrollSessionList"
      >
        <p v-if="loading" role="status">正在加载会话…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="pendingNotice" class="error" role="alert">{{ pendingNotice }}</p>
        <p v-if="syncError && !settingsPanel" class="error" role="alert">{{ syncError }}</p>
        <p v-if="preferenceError" class="error" role="alert">{{ preferenceError }}</p>
        <p v-for="item in preferenceNotices" :key="item.key" class="muted" role="status">
          {{ item.label }} · {{ item.notice }}
        </p>
        <div v-if="environmentLoaded && !onlineEnvironments.length" class="connections-empty">
          <p class="muted" role="status">暂无连接可用，请前往连接管理配置。</p>
          <button type="button" class="outline" @click="configureConnections">
            {{ environments.length ? '前往连接管理' : '添加 Codex 设备' }}
          </button>
        </div>
        <template v-for="env in environments" :key="env.target">
          <p v-if="env.connection === 'online' && preparingTargets.has(env.target)" role="status">
            {{ env.label }} · 正在加载会话…
          </p>
          <p
            v-else-if="
              env.connection === 'online' &&
              catalog.some((r) => r.kind === 'unavailable' && r.target === env.target)
            "
          >
            {{ env.label }} · 会话暂不可用
          </p>
        </template>
        <div
          v-if="query && search.trim() === query && (moreMessages || searchStatus)"
          class="catalog-search-info"
        >
          <span class="muted small" role="status">{{ searchStatus || '查找当前范围内的消息正文' }}</span>
          <button
            v-if="moreMessages"
            type="button"
            class="outline"
            :disabled="searchBusy"
            @click="searchMessages"
          >
            {{ scans.size ? '继续搜索' : '搜索历史消息' }}
          </button>
        </div>
        <p v-if="sessionListEmpty && !searchBusy" role="status">没有匹配的会话</p>
        <section
          v-for="group in listSections"
          :key="group?.id ?? 'pending'"
          :aria-label="group ? undefined : '待处理交互列表'"
          :class="group ? ['thread-group', { 'pinned-section': group.pinned }] : 'reader-attention'"
        >
          <template v-if="!group">
            <strong>待处理交互</strong>
            <button
              class="outline reader-pending"
              v-for="item in outsideAlerts"
              :key="sessionKey(item.target, item.epoch, item.threadId)"
              @click="chooseInteraction(item, $event)"
            >
              {{ item.title }}<span> · {{ label(item.target) }}</span> · {{ item.pendingCount }} 条待处理<span
                v-if="!item.complete"
                >（待核对）</span
              >
            </button>
          </template>
          <div v-else>
            <SessionRow
              v-for="row in group.rows"
              :key="rowKey(row)"
              :scoped-key="rowKey(row)"
              :thread="row.thread"
              :search-excerpt="scans.get(rowKey(row))?.excerpt"
              :attention="rowAttention(row)"
              :input-clock="
                sort === 'recent' || sort === 'oldest' || sort === 'directory' ? inputTime(row) : undefined
              "
              :status-tone="sessionStatusTone(row.thread, row.loaded, row.muted)"
              :selected="!!selected && rowKey(selected) === rowKey(row)"
              :batch="
                batchMode ? { checked: batch.has(rowKey(row)), disabled: batchDisabled(row) } : undefined
              "
              :pinned="prefs.data(row).pins.includes(row.threadId)"
              :quick-actions="
                !batchMode && (!archived || manageThreads)
                  ? {
                      open: quickActionsRow === rowKey(row),
                      pin: !archived
                        ? { disabled: !prefs.editable(row) || !!prefs.busy.value[scopeKey(row)] }
                        : undefined,
                      rename: manageThreads
                        ? { disabled: quickActionsRow !== rowKey(row) || !quickActionAllowed(row, 'rename') }
                        : undefined,
                      delete:
                        !archived && deleteThreads
                          ? {
                              disabled: quickActionsRow !== rowKey(row) || !quickActionAllowed(row, 'delete'),
                            }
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
              :muted="archived || !appearanceLoaded ? undefined : isMuted(row)"
              :hide-preview="row.muted"
              :mute-busy="savingSettings"
              @mute="toggleMute(row)"
              @pin="togglePin(row)"
              @manage="(kind, anchor) => openQuickAction(row, kind, anchor)"
              :unread="rowIsUnread(row)"
              :initials="initials(row.thread)"
              :device="row.label"
              :status-text="statusText(row.thread, row.muted)"
              @clock-visible="clockVisible(row, $event)"
              :actions-label="'快捷操作 ' + row.label + ' · ' + row.thread.title"
              :reorderable="reorderable(row)"
              :dragging="!!drag && rowKey(drag.source) === rowKey(row)"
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
        <template v-for="page in pageable" :key="scopeKey(page)">
          <p v-if="pageError(page)" role="alert" class="error">{{ pageError(page) }}</p>
          <button
            class="outline reader-row"
            :disabled="paginating.has(page.target)"
            :aria-busy="paginating.has(page.target)"
            @click="loadMore(page)"
          >
            {{ pageError(page) ? '重试加载更多会话' : '加载更多会话'
            }}<span> · {{ label(page.target) }}</span>
          </button>
        </template>
      </div>
    </template>
    <template #chat>
      <WorkspaceChatHeader
        ref="chatHeader"
        :fullscreen="fullscreen"
        :mobile="mobile"
        @fullscreen="toggleFullscreen"
        :thread="headerThread"
        :plan="canViewPlan && appearance.chatButtons.includes('plan')"
        :plan-open="floatingPlan"
        @plan="floatingPlan ? closeManagement() : viewPlan($event)"
        :terminal="
          sshTerminalEnabled &&
          appearance.chatButtons.includes('terminal') &&
          !!current &&
          !archived &&
          current.loaded !== false
        "
        @terminal="openTerminal"
        :initials="headerThread ? initials(headerThread) : ''"
        :status="current ? statusText(current.thread, selectedMuted) : '正在核对任务状态'"
        :status-tone="headerStatusTone"
        :quick="!!(dockInteractions && selectedPending)"
        :cold="archived || current?.loaded === false"
        :live="!!versions && connected"
        :menu-open="!!management && !taskSection"
        @back="backToList"
        @quick="selectedPending && chooseInteraction(selectedPending, $event)"
        @menu="current && openManagement(current, $event)"
      >
        <template v-if="!mobile && fullscreen && !archived && current?.loaded !== false" #mode>
          <button
            type="button"
            class="header-more"
            :aria-expanded="fullscreenInput"
            :aria-label="reading ? '展开输入区' : '收起输入区'"
            :title="reading ? '展开输入区' : '收起输入区'"
            @click="fullscreenInput = !fullscreenInput"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <rect x="2" y="5" width="20" height="14" rx="2" />
              <path d="M6 9h.2M10 9h.2M14 9h.2M18 9h.2M6 12h.2M10 12h.2M14 12h.2M18 12h.2M8 15h8" />
            </svg>
          </button>
        </template>
        <template v-if="current" #source>
          <span v-if="headerStatusTone !== 'running'" class="divider">·</span
          ><span class="chat-device" :title="current.label">{{ current.label }}</span>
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
          ref="messageSearchPanel"
          v-model="messageQuery"
          :count="messageMatches.length"
          :index="messageIndex"
          @step="stepMessage"
          @close="dismissMessageSearch"
          @history="openSessionDialog('history', $event.currentTarget)"
        />
        <WorkspaceTranscript
          :key="rowKey(selected)"
          :reader="reader"
          :scope="selected"
          :archived="archived"
          :connected="currentRowScope(selected)"
          :show-execution="showExecution"
          :live-activity="liveActivity"
          :render-all-messages="appearance.renderAllMessages"
          :message-match="messageMatch"
          :outgoing="visibleBubbles"
          @delivery-action="deliveryAction"
          :active-turn-id="statusThread?.activeTurnId"
          :activity-loader="activityLoader"
          :content-loader="contentLoader"
          :item-loader="itemLoader"
          :update-expanded-text="updateExpandedText"
          @toggle-execution="toggleExecution"
        />
        <div
          v-if="
            releaseNote ||
            sessionEntry ||
            sessionSyncing ||
            probing ||
            lifecyclePending.length ||
            lifecycleError
          "
          class="reader-lifecycle"
        >
          <span v-if="releaseNote" role="status" class="muted small">{{ releaseNote }}</span>
          <span
            v-else-if="(sessionSyncing || probing) && !lifecyclePending.length"
            role="status"
            class="muted small"
          >
            正在同步会话状态…
          </span>
          <button
            v-if="sessionEntry && !probing"
            class="outline"
            :disabled="lifecycleBusy || batchBusy || !!lifecyclePending.length"
            @click="enterSession"
          >
            {{ sessionEntry.action === 'attach' ? '接入会话' : '恢复会话' }}
          </button>
          <div v-if="lifecyclePending.length" role="status" class="muted small">
            {{ lifecycleBusy ? '正在等待操作回执…' : '操作结果待核对' }}
            <button class="outline" :disabled="lifecycleBusy" @click="checkLifecycle">
              {{
                lifecyclePending.some((item) => item.action === 'rename') ? '核对命名操作' : '核对恢复操作'
              }}
            </button>
            <code v-for="entry in lifecyclePending" :key="entry.id" class="receipt-id">{{ entry.id }}</code>
          </div>
          <p v-if="lifecycleError" class="error" role="alert">{{ lifecycleError }}</p>
        </div>
        <div
          v-if="selected && !archived && current?.loaded !== false && !releaseNote"
          class="composer"
          :class="{ 'has-attachments': images.length || files.length }"
        >
          <p v-if="quotaRecovery === 'waiting'" class="muted small" role="status">
            当前额度已用完，发送新消息可能仍会失败。
          </p>
          <p v-else-if="quotaRecovery === 'unavailable'" class="muted small" role="status">
            暂时无法核对额度。
          </p>
          <p v-else-if="quotaRecovery === 'ready' && canSend" class="muted small" role="status">
            额度已恢复，发送新消息可继续此会话。
          </p>
          <AttachmentPreview
            v-if="images.length || files.length"
            :images="images"
            :files="files"
            :disabled="attachmentReading || commandBusy || (commandBlocked && !canSend)"
            @remove="removeAttachment($event, true)"
            @replace="chooseAttachment"
            @remove-file="removeAttachment($event, false)"
          />
          <input
            :key="'message-' + rowKey(selected)"
            ref="picker"
            type="file"
            hidden
            @change="addAttachments"
          />
          <input
            :key="'project-' + rowKey(selected)"
            ref="projectFilePicker"
            type="file"
            multiple
            hidden
            @change="uploadProjectFile"
          />
          <div v-if="projectFileProgress !== null" class="project-upload-progress">
            <span :title="projectFileName">{{ projectFileName }}</span>
            <progress :value="projectFileProgress" max="100" aria-label="工程文件上传进度" />
            <small>{{ projectFileProgress === 100 ? '正在确认' : projectFileProgress + '%' }}</small>
            <button class="outline" type="button" @click="cancelProjectUpload">取消</button>
          </div>
          <p v-if="projectFileNote" :class="{ error: projectFileError }" class="small" role="status">
            {{ projectFileNote }}
          </p>
          <p v-if="fileError" class="attachment-error error" role="alert">{{ fileError }}</p>
          <p v-if="draftError" class="error" role="alert">{{ draftError }}</p>
          <button v-if="canRestoreDraft" class="outline" :disabled="!!restoringDraft" @click="restoreDraft">
            恢复上次草稿
          </button>
          <ComposerStatus
            v-if="statusThread"
            :thread="statusThread"
            :buttons="appearance.chatButtons"
            :retry="transcript?.turns.find((turn) => turn.id === statusThread?.activeTurnId)?.retryProgress"
            :control="planMode.control.value"
            :notice="planMode.notice.value"
            @dismiss="planMode.notice.value = ''"
            @plan="viewPlan"
          />
          <ComposerInput
            :key="rowKey(selected)"
            ref="composerInput"
            v-model="draft"
            v-model:templates="templates"
            :template-library="promptLibrary"
            :disabled="checkingDraft && !inputScope"
            :placeholder="
              !canSend && (statusThread?.blockingAttention ?? statusThread?.needsAttention)
                ? selectedMuted
                  ? '暂不可发送 · Shift+Enter 换行'
                  : '等待交互后发送 · Shift+Enter 换行'
                : 'Enter 发送 · Shift+Enter 换行'
            "
            :can-send-template="inputReady"
            :message-state="messageInput"
            :can-paste-files="inputReady"
            @paste-files="pasteFiles"
            :input-history="inputHistory"
            :has-older-inputs="!!transcript?.nextCursor"
            :load-input-history="loadInputHistory"
            @keydown="composerKey"
            @send-template="send"
          >
            <template #attachment>
              <div class="attachment-split" @keydown.esc.stop.prevent="projectFileOptions = false">
                <button
                  class="outline attach-button"
                  aria-label="添加附件"
                  title="添加图片或 UTF-8 文本文件"
                  :disabled="!canSend || attachmentReading || projectFileProgress !== null"
                  @click="chooseAttachment()"
                >
                  <span class="composer-mark" aria-hidden="true">+</span> 附件
                </button>
                <button
                  class="outline attachment-upload-toggle"
                  aria-label="更多附件选项"
                  :title="projectDirectory ? '更多附件选项' : '无法核验工程目录，请更新或刷新后重试。'"
                  :aria-expanded="projectFileOptions"
                  :disabled="!projectUploadReady || attachmentReading || projectFileProgress !== null"
                  @click="projectFileOptions = !projectFileOptions"
                >
                  <svg
                    viewBox="0 0 16 16"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.7"
                    aria-hidden="true"
                    focusable="false"
                  >
                    <path d="m4 6 4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                </button>
                <!-- A short attachment read must not resize the transcript twice within a frame. -->
                <span v-if="attachmentReading" class="attachment-upload-options small" role="status">
                  正在处理附件…
                </span>
                <div v-else-if="projectFileOptions && projectDirectory" class="attachment-upload-options">
                  <code>{{ projectDirectory.cwd }}</code>
                  <button class="outline" @click="chooseProjectFile">上传到工程目录</button>
                </div>
              </div>
            </template>
            <template #stop
              ><button
                v-if="commands.control.value?.thread.activeTurnId"
                class="outline composer-stop"
                :disabled="!canInterrupt"
                @click="openInterrupt"
              >
                ■ 停止
              </button></template
            >
            <template #send
              ><button
                class="primary send"
                :aria-busy="sendingMessage"
                :disabled="!inputReady || !messageInput.valid"
                :title="messageInput.error || undefined"
                @click="send()"
              >
                {{ sendingMessage ? '发送中' : '发送' }}
              </button></template
            >
          </ComposerInput>
          <p v-if="commandError" class="error" role="alert">{{ commandError }}</p>
          <div v-if="commandBlocked && !canSend && !sendingBubble" class="muted small" role="status">
            {{
              commandBusy
                ? '正在等待操作回执…'
                : commandRecords.some((item) => item.state === 'awaiting_confirmation')
                  ? '已提交，等待原生确认。'
                  : '操作结果待核对'
            }}
            <button
              class="outline"
              :disabled="commandBusy || commands.checking.value"
              @click="commands.refresh(true)"
            >
              核对操作
            </button>
            <button
              v-if="commandRecords.some((item) => item.state === 'unknown' && !item.reviewed)"
              class="outline"
              @click="openCommandRecords"
            >
              核对上次操作
            </button>
            <code v-for="entry in commandPending" :key="entry.id" class="receipt-id">{{ entry.id }}</code>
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
        <SessionStatusBar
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
          @open="openSessionDialog"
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
    <!-- Move the same live status across panes without restarting its reconnect timers. -->
    <Teleport
      v-if="!serviceUpdates.progressOpen.value"
      :to="listNotice"
      :disabled="!listNotice || mobileChat || drawerOpen || workspaceModalOpen || !!activePanel"
    >
      <slot name="connectionNotice" :issue="streamIssue ?? (recovering ? 'network' : null)" />
    </Teleport>
    <div v-if="toast" class="toast" role="status">{{ toast }}</div>
    <div v-else-if="terminal && !terminalWindow" class="toast" role="status">正在打开 SSH 终端…</div>
    <HistorySearchPanel
      v-if="historySearchRef"
      :thread-id="historySearchRef.threadId"
      :initial-query="messageQuery"
      :return-to="inspectionOrigin"
      :connected="currentRowScope(historySearchRef)"
      :find-loaded="findLoaded"
      :search-page="searchHistoryPage"
      :read-item="historyItem"
      @close="closeSessionDialog"
      @locate="locateHistoryMessage"
    />
    <WorkspaceModal v-if="uploadOffer" label="附件超限" @close="uploadOffer = null">
      <header class="dialog-header"><h2>改为上传到工程目录？</h2></header>
      <div class="dialog-body" style="overflow-wrap: anywhere">
        <p>以下原文件将写入 {{ label(uploadOffer.scope.target) }} 的工作目录，同名文件不会覆盖。</p>
        <code>{{ uploadOffer.directory.cwd }}</code>
        <ul>
          <li v-for="({ file, reason }, i) in uploadOffer.items" :key="i">{{ file.name }} · {{ reason }}</li>
        </ul>
        <p v-if="offerExpired" role="alert" class="error">工作目录已变化，请取消并重新选择文件。</p>
        <p v-else>上传后可在消息中让 Codex 按文件名读取。不会自动发送消息。</p>
      </div>
      <footer class="dialog-footer">
        <button ref="cancelOffer" class="outline" @click="uploadOffer = null">取消</button>
        <button
          ref="confirmOffer"
          class="primary"
          :disabled="!projectUploadReady || offerExpired"
          @click="confirmUpload"
        >
          上传原文件
        </button>
      </footer>
    </WorkspaceModal>
    <WorkspaceModal
      v-if="detailRef && statusThread"
      label="会话详情"
      :return-to="inspectionOrigin"
      @close="closeSessionDialog"
    >
      <header class="dialog-header">
        <h2>会话详情</h2>
        <button class="dialog-close icon-btn" aria-label="关闭会话详情" @click="closeSessionDialog">×</button>
      </header>
      <div class="dialog-body">
        <strong>{{ statusThread.title }}</strong>
        <p class="muted small">{{ label(detailRef.target) }} · {{ statusThread.cwd }}</p>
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
    </WorkspaceModal>
    <WorkspaceModal
      v-if="retryPrompt"
      label="重新发送消息？"
      :return-to="retryPrompt.origin"
      @close="retryPrompt = null"
    >
      <header class="dialog-header"><h2>重新发送消息？</h2></header>
      <div class="dialog-body">
        {{ retryPrompt.expectedTurnId ? '将原消息和附件追加到当前轮次。' : '将用原消息和附件开始新一轮。' }}
        会话有新输入或轮次变化时将停止重发。
      </div>
      <footer class="dialog-footer">
        <button class="outline" @click="retryPrompt = null">取消</button
        ><button class="primary" @click="retryMessage">重新发送</button>
      </footer>
    </WorkspaceModal>
    <WorkspaceModal
      v-if="interruptPrompt"
      class="interrupt-scrim"
      label="停止当前任务？"
      :return-to="interruptPrompt.returnTo"
      @close="closeInterrupt"
    >
      <header class="dialog-header">
        <h2>停止当前任务？</h2>
      </header>
      <div class="dialog-body interrupt-description">
        <p>将中断「{{ interruptPrompt.title }}」正在执行的任务。已完成的操作会保留。</p>
      </div>
      <footer class="dialog-footer interrupt-actions">
        <button type="button" class="outline" @click="closeInterrupt">取消</button>
        <button type="button" class="primary interrupt-confirm" @click="confirmInterrupt">确认停止</button>
      </footer>
    </WorkspaceModal>
    <WorkspaceDialog
      v-if="creationOpen"
      :scoped="directorySource"
      @records="openCreationRecords"
      @close="closeCreate"
    />
    <LifecycleDialog
      v-if="managedRow && managementAction"
      :key="rowKey(managedRow)"
      :inspect="inspectDeletion"
      :thread="managedRow.thread"
      :action="managementAction"
      :archived="archived"
      :environment="managedRow.label"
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
      v-else-if="menuRow"
      :key="rowKey(menuRow) + ':' + Number(swipePreview)"
      :section="swipePreview && swipePlan ? 'plan' : taskSection"
      @update:section="taskSection = $event"
      v-on="closeSwipe"
      :inert="swipePreview || (floatingPlan && (workspaceModalOpen || !!activePanel || drawerOpen))"
      :aria-hidden="swipePreview || undefined"
      :mobile="mobile"
      :anchor="managementAnchor"
      :progress="
        !archived && lifecycleScopeAvailable(menuRow)
          ? {
              scope: menuRow,
              preview: swipePreview,
              adapter: props.adapter,
              current: identityCurrent,
              writable: writeReady,
              changeGoal: commands.changeGoal,
              reviewGoal: commands.reviewKnown,
              environment: menuRow.label,
              stageSort,
              requestPlan: inputReady && planMode.requestKind(menuRow) ? requestPlan : undefined,
              mode: sameSelection(menuRow) ? planMode.control.value : undefined,
              checkingExit:
                sameSelection(menuRow) &&
                planMode.starting.value &&
                !commands.control.value &&
                commands.checking.value &&
                !menuRow.thread.planReleasePending &&
                identityCurrent() &&
                writeReady(),
              back: mobile && mobileChat && !activePanel && !drawerOpen ? backFromTask : undefined,
              startPlan: planMode.startPlan,
            }
          : undefined
      "
      :thread="
        sameSelection(menuRow) && statusThread && !menuRow.thread.planReleasePending
          ? statusThread
          : menuRow.thread
      "
      :environment="menuRow.label"
      :archived="archived"
      :actions="swipePreview ? actionsFor(menuRow) : managementActions"
      :busy="lifecycleBusy || managementCopying"
      :notice="managementNotice"
      :error="managementError"
      :pending="managementPending"
      :can-copy="lifecycleScopeAvailable(menuRow)"
      :can-inspect="!!current && rowKey(current) === rowKey(menuRow)"
      :favorites="appearance.sessionMenuActions"
      :order="appearance.sessionMenuOrder"
      :save-menu="saveMenuActions"
      :settings-ready="appearanceLoaded"
      :settings-busy="savingSettings"
      :settings-error="syncError"
      :muted="appearanceLoaded && isMuted(menuRow)"
      @mute="toggleMute(menuRow)"
      :terminal-state="sameSelection(menuRow) ? terminalLabel(menuRow) : undefined"
      @refresh-terminal="refreshTerminal"
      :preferences="
        prefs.editable(menuRow)
          ? {
              pinned: prefs.data(menuRow).pins.includes(menuRow.threadId),
              busy: !!prefs.busy.value[scopeKey(menuRow)],
              notice: prefs.temporary(menuRow) ? temporaryPreferenceNotice : undefined,
            }
          : undefined
      "
      @inspect="inspectManagedSession"
      @pin="pinManagedSession"
      @action="managementAction = $event"
      @copy-id="copyManaged(false)"
      @copy-resume="copyManaged(true)"
      @check="checkPendingManagement"
      @discuss="discussPlan"
      @close="closeManagement"
    />
    <InteractionDock
      :ref="bindInteractionDock"
      :inert="drawerOpen || workspaceModalOpen || !!activePanel"
      :sources="pendingSources"
      :layout-key="
        [
          selected ? rowKey(selected) : '',
          archived,
          mobile,
          mobileChat,
          fullscreen,
          reading,
          railOpen,
          appearance.width,
          appearance.chatWidth,
          !!sessionEntry || sessionSyncing,
        ].join(':')
      "
      :status="interactionStatus"
      :can-notify="canNotify"
      :read="readInteraction"
      :respond="respondInteraction"
      :response-state="responseState"
      :preview-queued="previewQueued"
      :automatic="globalPopup"
      :busy="commandBusy"
      @denied="interactionDenied"
    />
    <Teleport v-if="activeInteraction && inlineTarget" :to="inlineTarget">
      <InteractionCenter
        :key="rowKey(activeInteraction)"
        :scope="activeInteraction"
        :title="activeInteraction.title"
        :environment="label(activeInteraction.target)"
        :revision="versions?.[activeInteraction.target]?.revision ?? 0"
        :pending-keys="activeInteraction.pendingKeys"
        :hidden-keys="activeInteraction.hiddenKeys"
        :complete="activeInteraction.complete"
        :connected="interactionStatus(activeInteraction) === 'ready'"
        :busy="commandBusy"
        :read="readInteraction"
        :response-state="responseState"
        :respond="respondInteraction"
        @denied="interactionDenied"
        @close="closeInlineInteraction"
      />
    </Teleport>
    <SettingsDialog
      :updates="manageUpdates ? serviceUpdates : undefined"
      v-if="settingsPanel"
      :key="settingsPanel"
      :panel="settingsPanel"
      :sync-error="syncError"
      :loading="loadingSettings"
      :saving="savingSettings"
      :appearance="appearance"
      :mobile="mobile"
      :save="savePanel"
      :exception-title="exceptionTitle"
      @close="closeSettings()"
    />
    <slot name="connections" :mobile="mobile" :enroll="!!connectionEntry && !environments.length" />
    <OperationHistoryPanel
      v-if="recordContext"
      :targets="operationTargets"
      :initial-target="recordContext.target"
      :initial-thread="recordContext.threadId"
      :load-page="loadOperationHistory"
      :known="knownOperations"
      :review="reviewHistoryOperation"
      @close="recordContext = null"
    />
    <QuotaDetailsDialog
      v-if="quotaRef"
      :return-to="inspectionOrigin"
      :limits="quota.limits"
      :stale="quota.stale"
      @close="closeSessionDialog"
    />
    <ModelPermissionsDialog
      v-if="settingsRef && statusThread"
      :key="rowKey(settingsRef)"
      :return-to="inspectionOrigin"
      :thread="statusThread"
      :can-change="commands.canSettings.value"
      :muted="!canNotify(settingsRef)"
      :read-models="readModels"
      :read-profiles="readProfiles"
      :apply-settings="applySettings"
      @close="closeSessionDialog"
    />
  </WorkspaceFrame>
  <Teleport to="body">
    <UpdateProgress
      v-if="serviceUpdates.progressOpen.value && !shellModal"
      :updates="serviceUpdates"
      :restarting="streamIssue === 'update' || streamIssue === 'restart'"
    />
  </Teleport>
  <SshTerminal
    v-if="terminal"
    ref="terminalWindow"
    :scope="terminal"
    :versions="versions"
    @status="reportTerminal"
    @inventory="rememberTerminal"
    :resume-id="
      !archived &&
      current?.target === terminal.target &&
      current.epoch === terminal.epoch &&
      current.threadId === terminal.threadId
        ? current.threadId
        : undefined
    "
    :read-endpoint="(signal) => adapter.readResumeEndpoint(terminal!, signal)"
    :verify-sensitive="verifyClipboard"
    :confirm-system-paste="appearance.confirmSystemPaste"
    @update:confirm-system-paste="savePersonal({ confirmSystemPaste: $event })"
    :preference-error="syncError"
    :terminal-paste-enter="appearance.terminalPasteEnter"
    :device="identity.deviceId"
    :blocked="
      workspaceModalOpen || !!shellModal || !!activePanel || drawerOpen || serviceUpdates.progressOpen.value
    "
    @close="terminal = null"
  />
</template>
<style scoped>
.interrupt-scrim :deep(.dialog) {
  width: min(100%, 380px);
}
.interrupt-description p {
  margin: 0;
  overflow-wrap: anywhere;
}
.interrupt-actions {
  justify-content: flex-end;
}
.interrupt-actions button {
  min-height: 44px;
}
.interrupt-confirm {
  background: var(--danger-solid);
  color: var(--on-danger);
}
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
  max-height: min(35vh, 240px);
  overflow: auto;
  overflow-wrap: anywhere;
}
.reader-batch-results code,
.receipt-id {
  display: block;
  overflow-wrap: anywhere;
  user-select: all;
}
.reader-batch-results small {
  display: block;
}
.reader-attention {
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.connections-empty {
  display: grid;
  justify-items: start;
  gap: 8px;
  padding: 8px;
}
.connections-empty p {
  margin: 0;
}
.reader-lifecycle {
  display: grid;
  gap: 8px;
  padding: 8px 12px;
}
.reader-lifecycle > button {
  justify-self: center;
  min-block-size: 36px;
  padding-inline: 16px;
}
.reader-inline-interaction {
  display: flex;
  flex-direction: column;
  max-height: 33%;
  min-height: 0;
}
.reader-inline-interaction:has(.request-approval-details[open]) {
  max-height: 50%;
}
.unified-reader.mobile-layout {
  position: fixed;
  inset: var(--app-top, 0px) 0 auto;
}
</style>

<style scoped>
.catalog-search-info {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 6px 10px;
  flex-wrap: wrap;
}
.catalog-search-info button {
  padding: 5px 9px;
  font-size: 13px;
  min-height: 36px;
}
.attachment-split {
  position: relative;
  display: inline-flex;
  flex: none;
}
.attachment-split .attach-button {
  border-top-right-radius: 0;
  border-bottom-right-radius: 0;
}
.attachment-split > .attachment-upload-toggle {
  min-width: 24px;
  padding-inline: 4px;
  border-inline-start: 0;
  border-top-left-radius: 0;
  border-bottom-left-radius: 0;
}
.attachment-upload-toggle svg {
  width: 12px;
  height: 12px;
}
.attachment-upload-options {
  position: absolute;
  bottom: calc(100% + 0.3rem);
  left: 0;
  z-index: 4;
  white-space: nowrap;
  background: var(--surface-soft);
  border-radius: 0.5rem;
}
.attachment-upload-options code {
  display: block;
  max-width: min(24rem, 65vw);
  max-height: 6rem;
  padding: 0.4rem;
  white-space: pre-wrap;
  overflow: auto;
  overflow-wrap: anywhere;
}
.project-upload-progress {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  min-width: 0;
}
.project-upload-progress span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.project-upload-progress progress {
  width: min(6rem, 24vw);
  flex: none;
}
.project-upload-progress small {
  white-space: nowrap;
}
</style>
