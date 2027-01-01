<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useWorkspaceNotifications } from '../application/runtime/useWorkspaceNotifications'
import { useWorkspaceRuntime } from '../application/runtime/useWorkspaceRuntime'
import { useEnvironmentRuntime } from '../application/runtime/useEnvironmentRuntime'
import { workspaceRefresh } from '../application/queries/workspaceRefresh'
import { workspaceAccess } from '../application/queries/workspaceAccess'
import { useTranscriptSync } from './transcriptSync'
import { useTerminalWorkspace } from '../features/terminal'
import type { TerminalPort } from '../ports/terminal'
import { useTerminalEnabled } from '../shared/browser/deployment'
import type { WorkspaceAdapter } from '../ports/workspace'
import type { ProjectDirectory } from '../ports/projectFiles'
import type { PendingIndexSnapshot } from '../ports/interactions'
import {
  onlineManagedTarget,
  summarizeDeviceConnections,
  type DeviceConnectionState,
} from '../domain/environment'
import { scopeKey, sessionKey, identityKey, type IdentityContext, type SessionRef } from '../domain/scope'
import type { ConnectionIssue } from '../ports/realtime'
import WorkspaceTranscript from './WorkspaceTranscript.vue'
import { useTranscriptReader } from './transcriptStore'
import { useTranscriptSubscription } from '../application/realtime/useTranscriptSubscription'
import { useWorkspaceRealtime } from '../application/realtime/useWorkspaceRealtime'
import { readingPositions } from './readingPositions'
import { useSessionSelection } from './useSessionSelection'
import {
  ComposerInput,
  recentInputs,
  useSessionDrafts,
  useDraftRecovery,
  useAttachments,
} from '../features/composer'
import ComposerStatus from './ComposerStatus.vue'
import { usePlanMode } from '../application/commands/usePlanMode'
import AttachmentPreview from '../shared/ui/attachmentViewer'
import { SessionStatusBar } from '../features/models'
import { quotaRecoveryMessage, type SettingsCommand } from '../domain/usage'
import { useUsage } from '../features/usage'
import type { PromptLibrary } from '../application/queries/promptLibrary'
import { useCommands } from '../application/commands'
import {
  useOperationHistory,
  useOperationPanel,
  useOutgoingMessages,
  useDelivery,
  useInterrupt,
} from '../features/operations'
import { useAssetRefresh } from '../application/runtime/useAssetRefresh'
import { useWorkspaceRecovery } from '../application/runtime/useWorkspaceRecovery'
import { ApiError, definitelyNotSent } from '../shared/requestFailure'
import { SORT_OPTIONS, type SortMode } from '../domain/sessionSorting'
import SessionRow from '../SessionRow.vue'
import type { EnvironmentScope } from '../domain/scope'
import type { LifecycleRecord } from '../domain/lifecycle'
import { useLifecycle } from './lifecycleStore'
import { useWorkspacePanels } from './workspacePanels'
import { restoreLostFocus } from '../shared/accessibility/dialogFocus'
import { useSessionDialogs } from './sessionDialogs'
import { useWorkspaceInvalidation } from './runtime/workspaceInvalidation'
import { useWorkspaceLifetime } from './runtime/workspaceLifetime'
import { sessionQueries } from './runtime/sessionQueries'
import { useSessionInspector } from './sessionInspector'
import { operationSettled } from '../domain/operation'
import {
  ToolRail,
  WorkspaceListActions,
  WorkspaceListHeader,
  WorkspaceChatHeader,
  usePanelNavigation,
  useWorkspaceNavigation,
  useTaskNavigation,
  useChatFullscreen,
  listGestures,
  useListSearch,
} from '../features/navigation'
import { useWorkspaceAppearance, useServiceUpdates, UpdateProgress } from '../features/settings'
import { initials, statusText } from './sessionPresentation'
import { sessionStatusTone } from '../domain/sessionStatus'
import WorkspaceFrame from './WorkspaceFrame.vue'
import WorkspaceModal from '../shared/ui/WorkspaceModal.vue'
import WorkspaceSessionFilters from './WorkspaceSessionFilters.vue'
import {
  captureSessionAlerts,
  useCatalogCoordinator,
  useSessionList,
  useSessionReorder,
  useSessionQuickActions,
  useScopedPreferences,
  useCatalogActions,
  useCatalogScan,
  resultTarget,
  useSessionCatalog,
  rowKey,
} from '../features/catalog'
import { useSessionBatch, useSessionManagement } from '../features/lifecycle'
import { matchesSession } from '../appearance'
import { InteractionCenter, InteractionDock, useSessionInteractions } from '../features/interactions'
import { catalogFailure, messageTimeRetryDelay, workspaceReadReason } from '../shared/readFailure'

const sshTerminalEnabled = useTerminalEnabled()
const props = defineProps<{
  adapter: WorkspaceAdapter
  terminalPort: TerminalPort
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
const serviceUpdates = useServiceUpdates(props.adapter.updates, () => props.manageUpdates === true)
const emit = defineEmits<{
  expired: []
  degraded: []
  cancelNotice: []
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
const { toast, showToast, pollWorkspace, releaseWorkspace } = useWorkspaceLifetime(() => ({
  retryMutes,
  transcriptSync,
  schedule,
  quotaRecovery,
  commands,
  pullUsage,
  catalog,
  versions,
  prefs,
  cancelPendingReads,
  cancelPagination,
  usage,
  reader,
  realtime,
}))
const settingsPanel = ref<'settings' | 'version'>()
const {
  loaded: appearanceLoaded,
  isMuted,
  toggleMute,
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
  props.adapter.appearance,
  props.identity,
  () => settingsPanel.value === 'settings',
  () => captureSessionAlerts(refs, pending),
  showToast,
)
const { bindSelection, pendingSession, dismissOpenSession } = useSessionSelection(props.identity)
const {
  mobile,
  mobileChat,
  drawerOpen,
  railViewportStyle,
  observe: observeLayout,
  openDrawer,
  closeDrawer,
  showChat,
  showList,
  backToList,
} = useWorkspaceNavigation({
  restoreFocus: () => restoreAccountFocus(),
  leavePage() {
    // A notice may reset the archive selection itself before opening its target.
    if (selected.value) cancelNotice()
    reader.leavePage()
  },
  clearLocator: dismissOpenSession,
})
const pinned = computed({
  get: () => appearance.value.railPinned,
  set: (value: boolean) => (appearance.value.railPinned = value),
})
const {
  connectionEntry,
  loadingSettings,
  activePanel,
  restoreRailFocus,
  restoreAccountFocus,
  closeSettings,
  desktopRail,
  railOpen,
  railId,
  railNavigation,
  chatHeader,
  dismissRail,
  navigate,
  configureConnections,
} = usePanelNavigation(props, {
  mobile,
  mobileChat,
  drawerOpen,
  pinned,
  settingsPanel,
  closeDrawer,
  preparePanel,
  open: {
    connections: () => emit('connections'),
    users: () => emit('users'),
    tutorial: () => emit('tutorial'),
  },
  closeManagement: () => emit('closeConnections'),
  sessions() {
    cancelNotice()
    if (mobile.value || pendingSession()) dismissOpenSession()
    sessionFilters.showDevices()
    showList()
  },
})
const headerActions = useTemplateRef<HTMLElement>('headerActions')
const listNotice = useTemplateRef<HTMLElement>('listNotice')
// Refresh and invalidation must update the same selection and target projections.
const directoryOwners = () => ({
  environment,
  projection,
  reader,
  prefs,
  drafts,
  pending,
  error,
  pendingSession,
  dismissOpenSession,
  retainOutgoing,
})
const {
  editorGeneration,
  clearDeviceData,
  expire,
  discardInputs,
  clearDeniedTarget,
  denyLiveTarget,
  forgetForbidden,
  applyLifecycleResult,
} = useWorkspaceInvalidation(() => ({
  ...directoryOwners(),
  runtime,
  denyPendingTarget,
  forgetListState,
  revokePositions: positions.revoke,
  cancelDirectory(scope) {
    retireIndexReads(scope.target)
    cancelCatalogReads(scope, false, true)
  },
  forgetTerminal,
  forgetTerminalTarget,
  forgetUsage: usage.forget,
  invalidateAttachmentReads,
  cancelProjectUpload: attachments.clearProjectUpload,
  clearRetry: () => (retryPrompt.value = null),
  clearAppearance,
  clearInteractionPresentation,
  expired: () => emit('expired'),
  clearLocator,
}))
const environment = useEnvironmentRuntime(
  props,
  discardInputs,
  (target) => prefs.forgetTarget(target),
  () => !!streamIssue.value,
)
const { environments, onlineEnvironments, environmentLoaded, versions, targetRevision } = environment
const connected = computed(() => onlineEnvironments.value.length > 0)
// The avatar describes the last verified device overview, not browser transport health.
const accountConnectionState = computed(() => summarizeDeviceConnections(environments.value))
const runtime = useWorkspaceRuntime({
  mount: mountWorkspace,
  poll: pollWorkspace,
  release: releaseWorkspace,
  probing: () => probing.value,
  begin: () => pausePaginationForRefresh(),
  read: (signal) => readWorkspace(signal),
  finish: (success) => finishPaginationRefresh(success),
  defer: () => recovery.defer(),
  report,
})
const { refresh, schedule, loading, refreshing } = runtime

function showEnvironment(target: string, create = false) {
  cancelNotice()
  dismissOpenSession()
  sessionFilters.showDevices(target)
  search.value = query.value = ''
  showList()
  if (create && props.manageThreads) {
    creationOpen.value = true
  }
  void refresh()
}
const notifications = useWorkspaceNotifications({
  selected: () => selected.value,
  archived: () => archived.value,
  current: (row) => currentRowScope(row),
  reveal(row) {
    showChat()
    saveLayout(row)
  },
  refreshDevices() {
    dismissOpenSession()
    sessionFilters.showDevices()
    search.value = query.value = ''
    void refresh()
  },
  filter: (target) => (targetFilter.value = target),
  open: (row) => open(row),
})
// Only explicit navigation supersedes a pending ticket. Automatic restoration
// and a verified notice use the ordinary open path without cancelling each other.
function cancelNotice() {
  notifications.cancel()
  emit('cancelNotice')
}
function selectSession(row: SessionRef) {
  cancelNotice()
  return open(row)
}
defineExpose({
  refresh,
  showToast,
  showEnvironment,
  openNotification: notifications.openNotification,
  clearDeviceData,
  closeSettings,
  closeDrawer,
  restoreRailFocus,
  restoreAccountFocus,
})
function openCreate() {
  if (
    runtime.active &&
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
const source = props.adapter
const projection = useSessionCatalog(label, (scope, resetDepth) => cancelCatalogReads(scope, resetDepth))
const { catalog, refs, currentRowScope, currentRow, inputTime } = projection
const pending = ref<PendingIndexSnapshot[]>([])
const access = workspaceAccess(source, {
  identityCurrent,
  writeReady,
  currentRowScope,
  versions,
  observeInputAccount,
})
const prefs = useScopedPreferences(access.preferences, catalogFailure, access.preferenceRevision)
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
const recovery = useWorkspaceRecovery(props.adapter.recovery, {
  runtime,
  versions,
  selected: () => selected.value,
  writeReady: () => props.identityWriteReady(props.identity),
  degraded: () => emit('degraded'),
  invalidateControl: () => commands.invalidateControl(),
  refreshControl: () => void commands.refresh(true),
  disconnectPending: (keep) => disconnectPending(keep),
  refreshPending(scope) {
    if (interactionConnected(scope)) queuePendingRefresh(scope, 'frame')
  },
  interrupted(updating) {
    transcriptSync.disconnected(updating)
    transcriptSubscription.clearActivity()
    usage.disconnected()
  },
  reconnected() {
    void checkAssets()
    void refreshMutes()
  },
  connected: () => transcriptSync.connected(),
})
const { streamIssue, probing, recovering } = recovery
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
  forgetTarget: forgetListState,
  submitSearch,
  rowIsUnread,
} = useSessionList({
  canNotify,
  searchSource: {
    classify: catalogFailure,
    read: source.searchHistory.bind(source),
    current: access.current,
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
  initialArchived: !!pendingSession()?.archived,
  preference: prefs.data,
  editable: prefs.editable,
  manualRank: prefs.manualRank,
  inputTime,
  timeSource: {
    retryDelay: messageTimeRetryDelay,
    updating,
    read: source.readMessageTime.bind(source),
    current: access.current,
    identityKey: () => identityKey(props.identity),
  },
})
const { listActions, listSearchVisible, toggleListSearch } = useListSearch(search, query, submitSearch)
const threadPermissions = {
  canManage: () => props.manageThreads,
  canDelete: () => props.deleteThreads,
}
const rowActions = useSessionQuickActions([filter, targetFilter, mobile], archived, threadPermissions, prefs)
function closeOutsideMenus(event: PointerEvent) {
  const target = event.target instanceof Element ? event.target : null
  if (!target?.closest('.attachment-split')) projectFileOptions.value = false
  rowActions.close(target)
}

const { preferenceError, changePreference, markSeen, togglePin } = useCatalogActions(
  prefs,
  currentRow,
  () => runtime.active,
)
const error = ref('')
const chatVisible = () => !mobile.value || mobileChat.value
const positions = readingPositions(
  props.adapter.reading,
  props.identity,
  prefs.accountScope,
  targetRevision,
  readingRevision,
  (scope) => appearanceLoaded.value && prefs.loaded(scope),
  () => !!syncError.value,
)
const reader = useTranscriptReader(
  props.adapter,
  archived,
  identityCurrent,
  expire,
  forgetForbidden,
  markSeen,
  updating,
  positions,
  chatVisible,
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
  (scope) => lifecycleScopeAvailable(scope) && !!currentRow(scope) && prefs.loaded(scope),
)
const { selected, transcript, chat } = reader
// The directory may keep a locator while it rechecks a replacement binding.
// Only a verified selection owns controls, dialogs, searches and draft edits.
const activeSelection = computed(() => (reader.held.value ? null : selected.value))
const activeReader = { ...reader, selected: activeSelection }
const { fullscreen, toggleFullscreen, exitFullscreen } = useChatFullscreen(chat, reader.following)
const fullscreenInput = ref(true)
watch(fullscreen, () => (fullscreenInput.value = true))
watch(selected, (scope) => {
  if (!scope) exitFullscreen()
})
const { open, saveLayout, resetForReconnect, sameSelection, bindCatalog } = bindSelection({
  source: props.adapter,
  projection,
  prefs,
  reader,
  runtime,
  fullscreen,
  archived,
  targetRevision,
  identityCurrent,
  denyDirectory: ({ target }) => denyLiveTarget(target),
  report,
  showList,
  showChat,
  backToList,
})
const reading = computed(() => fullscreen.value && (mobile.value || !fullscreenInput.value))
watch(mobileChat, (visible) => {
  if (!visible) exitFullscreen()
})
const dialogs = useSessionDialogs(activeSelection, archived, showToast)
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
} = useSessionInspector(props.adapter, activeReader, archived, dialogs)
const drafts = useSessionDrafts(prefs.accountScope)
const previews = useOutgoingMessages(activeReader, archived)
const {
  outgoing,
  retainOutgoing,
  visibleOutgoing,
  visibleBubbles,
  previewAnswer,
  previewQueued,
  updateMessage,
} = previews
const commands = useCommands(
  props.adapter,
  props.identity,
  activeSelection,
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
  { previewAnswer, unverified: suspendInput, unknownMessage: previews.unknownMessage, held: reader.held },
)
function suspendInput(scope: SessionRef, denied?: boolean) {
  if (denied) denyLiveTarget(scope.target)
  else reader.forget(scope)
}
const planMode = usePlanMode(
  commands,
  activeSelection,
  (scope, signal) =>
    sameSelection(scope) &&
    lifecycleScopeAvailable(scope) &&
    writeReady(signal) &&
    targetRevision(scope) === commands.control.value?.targetRevision,
)
const changedBinding = ref<SessionRef>()
const selectedCatalogUnavailable = computed(() => {
  const target = selected.value?.target
  return catalog.value.some((r) => r.kind === 'unavailable' && r.target === target)
})
watch(
  [
    commands.control,
    commands.checking,
    () => {
      const scope = selected.value
      if (!scope || selectedCatalogUnavailable.value) return null
      return targetRevision(scope)
    },
  ],
  ([control, checking, revision], [, , previous]) => {
    const scope = activeSelection.value
    if (!scope) return
    // The directory or control read can see a replacement first. Do not
    // let an otherwise permitted control authorize actions across revisions.
    if (revision === null) commands.invalidateControl()
    else if (control?.targetRevision !== undefined && control.targetRevision !== revision) {
      commands.invalidateControl()
      if (changedBinding.value !== scope) {
        changedBinding.value = scope
        // A directory change already retired this target's inputs and is
        // refreshing its rows. Only a control-first mismatch needs a read.
        if (revision === previous) {
          discardInputs(scope.target)
          schedule()
        }
      }
    } else if (checking) return
    else if (
      control?.permitted &&
      control.thread.attached &&
      control.thread.id === scope.threadId &&
      control.targetRevision === revision
    ) {
      changedBinding.value = undefined
      return reader.restoreSnapshot(scope)
    }
    if (control && !control.permitted && !control.targetDenied) schedule()
    suspendInput(scope, control?.targetDenied)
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
    return scope && !archived.value && chatVisible() && currentRowScope(scope) ? scope : null
  },
  reader,
  visibleOutgoing,
  streamIssue,
  probing,
  versions,
})
const editor = useDraftRecovery(
  drafts,
  activeReader,
  props.adapter,
  lifecycleScopeAvailable,
  (scope, signal) => identityCurrent(signal) && sameSelection(scope) && !!currentRow(scope),
  observeInputAccount,
)
const {
  inputScope,
  checkingDraft,
  images,
  files,
  draft,
  draftError,
  restoringDraft,
  canRestoreDraft,
  restoreDraft,
} = editor

const projectUploadReady = computed(
  () => !!selected.value && !archived.value && !!commands.control.value?.permitted && writeReady(),
)
const current = computed(() => (selected.value ? currentRow(selected.value) : undefined))
// Keep identity through identical refreshes. A visible change, even a switch
// back to the same path and version, must retire every old file choice.
const projectDirectory = shallowRef<ProjectDirectory>()
watch(
  [
    () => current.value?.thread.cwd,
    () => commands.control.value?.thread.cwd,
    () => commands.control.value?.projectDirectoryVersion,
    () => commands.control.value?.thread.id === selected.value?.threadId,
  ],
  ([listed, cwd, version, matches]) => {
    projectDirectory.value = matches && cwd && cwd === listed && version ? { cwd, version } : undefined
  },
  { immediate: true, flush: 'sync' },
)

const attachments = useAttachments(
  drafts,
  props.adapter,
  activeSelection,
  archived,
  commands,
  projectUploadReady,
  sameSelection,
  () => projectDirectory.value,
)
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
  offerDisabled,

  attachmentReading,
  canAttach,
  pickerGeneration,
  fileError,
  invalidateAttachmentReads,
  chooseAttachment,
  removeAttachment,
  addAttachments,
} = attachments

function observeInputAccount(scope: EnvironmentScope, account: string | null) {
  if (environment.observeAccount(scope, account)) {
    // The authorized page may have arrived before the new account binding.
    // Read it again before using any of its input times for that account.
    recheckAccount(scope)
  }
  drafts.observeAccount(scope, account)
}
async function applySettings(command: SettingsCommand) {
  const scope = settingsRef.value
  if (!scope || !sameSelection(scope) || !(await commands.submit(command)))
    throw new Error(commandError.value || '设置操作未确认，请核对。')
}
const {
  composerInput,
  messageInput,
  inputReady,
  requestPlan,
  send,
  retryPrompt,
  deliveryAction,
  retryMessage,
  composerKey,
} = useDelivery(
  editor,
  drafts,
  attachments,
  commands,
  planMode,
  previews,
  reader.followReply,
  (scope) => currentRowScope(scope) && chatVisible(),
)
const { interruptPrompt, stopShortcut, openInterrupt, closeInterrupt, confirmInterrupt } = useInterrupt(
  commands,
  () => (chatVisible() ? activeSelection.value : null),
  messageSearchOpen,
  fullscreen,
  exitFullscreen,
)

const temporaryTemplates = ref<string[]>([])
const templates = computed({
  get: () => props.promptLibrary?.items.value ?? temporaryTemplates.value,
  set: (value) => {
    if (!props.promptLibrary) temporaryTemplates.value = value
  },
})
const inputHistory = computed(() =>
  recentInputs(
    transcript.value?.turns ?? [],
    visibleOutgoing.value
      .filter((item) => item.state === 'confirmed' && item.textOnly)
      .map((item) => item.text),
  ),
)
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
    runtime.active &&
    currentRowScope(scope) &&
    (!versions.value || versions.value[scope.target]?.epoch === scope.epoch) &&
    !!onlineManagedTarget(environments.value, scope)
  )
}
const lifecycleCurrent = (scope: EnvironmentScope) => props.manageThreads && lifecycleScopeAvailable(scope)
const batchController = useSessionBatch({
  refs,
  groups,
  archived,
  selectedEnvironment,
  query,
  filterSelection,
  lifecycle,
  prefs,
  ...threadPermissions,
  lifecycleBatchLimit: () => props.adapter.lifecycleBatchLimit,
  lifecycleScopeAvailable,
  changePreference,
  applyLifecycleResult,
  preferenceError,
  schedule,
  resetOn: [filter, targetFilter, query],
  closeQuickActions: rowActions.close,
})
const {
  batchMode,
  batch,
  batchBusy,
  batchTarget,
  batchDisabled,
  toggleBatch,
  changeArchiveMode,
  pruneSelection,
} = batchController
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
  ...threadPermissions,
  closeQuickActions: rowActions.close,
  identityCurrent,
  verifyClipboard,
  readResumeEndpoint: source.readResumeEndpoint.bind(source),
  readCreationModels: source.readCreationModels.bind(source),
  applyModel: (settings) => commands.submit({ kind: 'settings', ...settings }),
  notSent: definitelyNotSent,
  readDirectories: source.readDirectories.bind(source),
  createDirectory: source.createDirectory.bind(source),
  browseDirectories: source.browseDirectories.bind(source),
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
const {
  recordContext,
  operationTargets,
  authorizedOperationTarget,
  closeRecords,
  openCommandRecords,
  openCreationRecords,
  openManagementRecords,
  checkPendingManagement,
} = useOperationPanel({
  environments,
  active: () => runtime.active,
  selected: activeSelection,
  archived,
  refreshCommands: () => void commands.refresh(true),
  closeCreation: () => {
    creationOpen.value = false
  },
  management,
  closeManagement,
  checkManagement,
  managementPending,
})
const { knownOperations, loadOperationHistory, reviewHistoryOperation } = useOperationHistory({
  adapter: props.adapter,
  commands,
  lifecycle,
  selected: activeSelection,
  authorizedOperationTarget,
  identityCurrent,
  writeReady,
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
function exceptionTitle(scope: Pick<SessionRef, 'target' | 'threadId'>) {
  const row = refs.value.find(matchesSession(scope))
  return (row?.thread.title || scope.threadId) + ' · ' + label(scope.target)
}
const canViewPlan = computed(
  () => !!current.value && !archived.value && lifecycleScopeAvailable(current.value),
)
const {
  taskSection,
  floatingPlan,
  swipePreview,
  swipePlan,
  menuRow,
  preview: previewForward,
  backFromTask,
  closeSwipe,
  chatForward,
  viewPlan,
} = useTaskNavigation({
  mobile,
  mobileChat,
  current,
  managedRow,
  management,
  canViewPlan,
  sameSelection,
  openManagement,
  closeManagement,
  prefersPlan: () => appearance.value.chatSwipeLeft === 'plan',
  busy: () => lifecycleBusy.value || managementCopying.value,
  anchor: () => chatHeader.value?.menuButton() ?? null,
})
const menuSection = computed(() => (swipePreview.value && swipePlan.value ? 'plan' : taskSection.value))
type SearchPanel = typeof import('../MessageSearchPanel.vue').default
const {
  SettingsDialog,
  OperationHistoryPanel,
  SessionBatchPanel,
  WorkspaceDialog,
  LifecycleDialog,
  SessionManagement,
  MessageSearchPanel,
  SessionDetailsDialog,
  taskView,
  pendingLabel,
  cancelDialogLoad,
} = useWorkspacePanels({
  settingsPanel,
  closeSettings,
  recordContext,
  closeRecords,
  batchMode,
  creationOpen,
  closeCreate,
  managedRow,
  managementAction,
  closeManagementAction,
  menuRow,
  menuSection,
  managementAnchor,
  closeManagement,
  previewForward,
  showToast,
})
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
const messageSearchPanel = useTemplateRef<InstanceType<SearchPanel>>('messageSearchPanel')
function openMessageSearch() {
  messageSearchOpen.value = true
  void nextTick(() => messageSearchPanel.value?.focusInput())
}
function dismissMessageSearch() {
  const anchor = chatHeader.value?.menuButton()
  // Local search belongs to the current view, including a read-only archive.
  const scope = activeSelection.value
  const wasArchived = archived.value
  closeMessageSearch()
  void nextTick(() => {
    if (!scope || activeSelection.value !== scope || archived.value !== wasArchived) return
    if (identityCurrent() && !messageSearchOpen.value) restoreLostFocus(anchor)
  })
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
const { clearLocator, ...catalogSelection } = bindCatalog({
  versions,
  current,
  managedRow,
  releaseNote,
  closeManagement,
  showToast,
  consume: (target) => notifications.consume(target, catalogQuery.value, refs.value),
  refreshSelected() {
    const thread = current.value?.thread
    void commands.refresh(false, thread?.activeTurnId, thread?.cwd)
    pullUsage()
  },
})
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
const { drag, dragSignal, reorderable, move, startDrag, moveDrag, endDrag } = useSessionReorder({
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
// Keep drag feedback local to the affected row. Reading the drag ref in
// this template would rebuild every row on drag start and cancellation.
const dragSourceKey = computed(() => (drag.value ? rowKey(drag.value.source) : undefined))
const isDragging = (scope?: string) => !!scope && dragSourceKey.value === scope
const { scanScopes, scanDisabled, scanning, scanResult, scan } = useCatalogScan({
  catalog,
  selectedEnvironment,
  archived,
  refreshing,
  refresh,
  source: props.adapter,
  currentRowScope,
  identityCurrent,
  writeReady,
})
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
    !activePanel.value &&
    !props.shellModal &&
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
  () => rowActions.close() || openDrawer(),
  () => !scanDisabled.value,
  (key) => {
    if (!batchMode.value) rowActions.set(key)
  },
)
watch(
  [query, archived],
  () => {
    clearDepths()
    projection.resetCatalog()
    cancelPagination()
    runtime.cancel()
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
const quotaRecovery = computed(() => commands.control.value?.quotaRecovery)
const quotaMessage = computed(() => quotaRecoveryMessage(quotaRecovery.value, canSend.value))
const statusThread = computed(() => commands.control.value?.thread ?? current.value?.thread)
// Keep the connection indicator mounted across a failed directory read.
// Only the strip gets an empty presentation. Never restore a command snapshot.
const barThread = computed(() => {
  if (!selectedCatalogUnavailable.value) return statusThread.value
  const scope = activeSelection.value
  return scope && { id: scope.threadId }
})
// Both visible status indicators follow the same authorized catalog row.
// An independent control snapshot remains available for command eligibility,
// but must not override a newer catalog status in the header.
const headerThread = computed(() => current.value?.thread)
const selectedMuted = computed(() => !!selected.value && !canNotify(selected.value))
const headerStatusTone = computed(() =>
  current.value ? sessionStatusTone(current.value.thread, current.value.loaded, selectedMuted.value) : 'cold',
)
const usage = useUsage(access.readLimits)
const quota = computed(() => usage.value(selected.value))
function pullUsage() {
  const scope = selected.value
  if (scope && !archived.value && currentRowScope(scope)) void usage.pull(scope)
}
watch([selected, archived], pullUsage)
const {
  rowAttention,
  openRowInteraction,
  selectedPending,
  hasAnswerDraft,
  visiblePending,
  pendingNotice,
  pendingOutsideList,
  interactionDock,
  inlineTarget,
  globalPopup,
  dockInteractions,
  activeInteraction,
  presentationSources,
  chooseInteraction,
  closeInlineInteraction,
  interactionConnected,
  presentationStatus,
  readPresentation,
  respondInteraction,
  resolveInteraction,
  responseState,
  interactionDenied,
  queuePendingRefresh,
  readIndex,
  currentIndexRead,
  publishIndex,
  retireIndexReads,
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
  selected: activeSelection,
  environments,
  environmentLoaded,
  versions,
  label,
  commands,
  readInteractionPreview: source.readInteractionPreview.bind(source),
  readInteractions: source.readInteractions.bind(source),
  readPendingIndex: source.readPendingIndex.bind(source),
  isActive: () => runtime.active,
  identityCurrent,
  writeReady,
  expire,
  forgetForbidden,
  denyTarget: denyLiveTarget,
  openSession: selectSession,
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
function identityCurrent(signal?: AbortSignal) {
  return runtime.active && props.identityCurrent(props.identity, signal)
}
function writeReady(signal?: AbortSignal) {
  return (
    runtime.active && !probing.value && !recovering.value && props.identityWriteReady(props.identity, signal)
  )
}
async function verifyClipboard(signal: AbortSignal) {
  if (!runtime.active || signal.aborted) return false
  const verified = await props.verifySensitive(props.identity, signal)
  return verified && identityCurrent(signal)
}
function report(e: unknown) {
  if (e instanceof ApiError && e.status === 401) expire()
  else error.value = (e as Error).message
}
const {
  SshTerminal,
  terminalEntry,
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
  transport: props.terminalPort,
  sshTerminalEnabled,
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
const { readModels, readProfiles, loadInputHistory, inspectDeletion, readTerminalEndpoint } = sessionQueries(
  source,
  {
    reader: activeReader,
    terminal,
    settingsRef,
    managedRow,
    archived,
    identityCurrent,
    sameSelection,
    lifecycleScopeAvailable,
    canDelete: threadPermissions.canDelete,
  },
)
const {
  pageable,
  pageErrors,
  paginating,
  loadMore,
  listGesture,
  scrollSessionList,
  cancelPagination,
  pausePaginationForRefresh,
  finishPaginationRefresh,
  clearDepths,
  commitDepths,
  cancelDirectory: cancelCatalogReads,
  recheckAccount,
  readCatalog,
} = useCatalogCoordinator({
  projection,
  pending,
  catalogQuery,
  filter,
  targetFilter,
  list,
  identityCurrent,
  refreshInProgress: () => refreshing.value,
  source: props.adapter,
  report,
  classify: catalogFailure,
  denyTarget: denyLiveTarget,
  clearDeniedTarget,
  versions,
  loading,
  label,
  schedule,
  readIndex,
  currentIndexRead,
  publishIndex,
  reason: workspaceReadReason,
  auth: props,
  forgetIndex(target) {
    pending.value = pending.value.filter((index) => index.target !== target)
  },
  ...catalogSelection,
})
const readWorkspace = workspaceRefresh({
  ...directoryOwners(),
  recovery: props.adapter.recovery,
  notifications,
  usage,
  catalogQuery,
  targetFilter,
  readCatalog,
  commitDepths,
  identityCurrent,
  resetForReconnect,
  schedule,
  pruneSelection,
})
const transcriptSubscription = useTranscriptSubscription({
  selected,
  archived,
  held: reader.held,
  visible: chatVisible,
  acceptLive: reader.acceptLive,
  clearLive: reader.clearLive,
  syncMode(scope, hint) {
    if (!probing.value && document.visibilityState === 'visible') commands.syncMode(scope, hint)
  },
})
const { liveActivity, showExecution, toggleExecution } = transcriptSubscription

const realtime = useWorkspaceRealtime(props.adapter, props.identity, transcriptSubscription, {
  versions,
  catalog,
  selected,
  refreshMutes,
  identityCurrent,
  initialReadInFlight: () => !environmentLoaded.value && refreshing.value,
  resetSelection() {
    // A catalog started before the epoch change holds the old binding revision.
    runtime.cancel()
    resetForReconnect()
  },
  applyPendingVersions,
  ...recovery.events,
  pruneEnvironmentData(next, scopes) {
    retainOutgoing((item) => !next[item.target] || next[item.target].epoch === item.epoch)
    drafts.prune(next, environment.manageableTargets())
    prefs.prune(scopes)
    usage.prune(scopes)
  },
})
const checkAssets = useAssetRefresh(
  () =>
    Boolean(
      streamIssue.value ||
      recovering.value ||
      serviceUpdates.progressOpen.value ||
      serviceUpdates.active.value ||
      savingSettings.value ||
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
  props.adapter.recovery,
)
function mountWorkspace(signal: AbortSignal) {
  observeLayout(signal)
  window.addEventListener('keydown', stopShortcut, { signal })
  recovery.observe(signal, positions.retry)
  realtime.start()
}
onMounted(runtime.start)
onBeforeUnmount(runtime.stop)
</script>
<template>
  <WorkspaceFrame
    @pointerdown.capture="closeOutsideMenus"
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
    @preview-forward="previewForward"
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
      <p
        v-if="batchMode && !SessionBatchPanel"
        role="status"
        class="session-filters batch-loading muted small"
      >
        正在打开批量管理…
      </p>
      <SessionBatchPanel
        v-if="batchMode && SessionBatchPanel"
        :controller="batchController"
        :archived="archived"
        :manage-threads="manageThreads"
        :delete-threads="deleteThreads"
        :temporary-notice="batchTarget && prefs.temporary(batchTarget) ? temporaryPreferenceNotice : ''"
        @check="lifecycle.checkBatch"
      />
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
        @scroll.passive="scrollSessionList(pageErrors)"
        @scrollend="listGesture"
        @wheel.passive="listGesture"
        @touchstart="listGesture"
        @touchmove="listGesture"
        @touchcancel="listGesture"
        @pointerdown.self="listGesture"
        @keydown="listGesture"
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
              :archived="archived"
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
              :pinned="group.pinned"
              :quick-actions="batchMode ? undefined : rowActions.forRow(row, quickActionAllowed)"
              @actions-change="rowActions.set(rowKey(row), $event)"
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
              :drag-signal="dragSignal"
              :is-dragging="isDragging"
              @select="selectSession(row)"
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
          <p v-if="pageErrors.has(page)" class="error" role="alert">{{ pageErrors.get(page) }}</p>
          <button
            class="outline reader-row"
            :disabled="paginating.has(page.target)"
            :aria-busy="paginating.has(page.target)"
            @click="loadMore(page)"
          >
            {{ pageErrors.has(page) ? '重试加载更多会话' : '加载更多会话'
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
        :terminal="!!terminalEntry && appearance.chatButtons.includes('terminal')"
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
          <p v-if="quotaMessage" class="muted small" role="status">{{ quotaMessage }}</p>
          <AttachmentPreview
            v-if="images.length || files.length"
            :images="images"
            :files="files"
            :disabled="attachmentReading || commandBusy || (commandBlocked && !canSend)"
            @remove="removeAttachment($event, true)"
            @replace="chooseAttachment"
            @remove-file="removeAttachment($event, false)"
          />
          <input :key="pickerGeneration" ref="picker" type="file" hidden @change="addAttachments" />
          <input
            :key="'project-' + pickerGeneration"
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
          <p v-if="draftError" class="error small" role="alert">{{ draftError }}</p>
          <button v-if="canRestoreDraft" class="outline" :disabled="restoringDraft" @click="restoreDraft">
            恢复上次草稿
          </button>
          <ComposerStatus
            v-if="statusThread"
            :thread="statusThread"
            :buttons="appearance.chatButtons"
            :retry="transcript?.turns.find((turn) => turn.id === statusThread?.activeTurnId)?.retryProgress"
            :control="planMode.control.value"
            :notice="planMode.notice.value"
            @dismiss="planMode.dismissNotice"
            @plan="viewPlan"
          />
          <ComposerInput
            :key="rowKey(selected) + ':' + editorGeneration"
            ref="composerInput"
            v-model="draft"
            v-model:templates="templates"
            :template-library="promptLibrary"
            :disabled="
              !activeSelection ||
              changedBinding === selected ||
              drafts.hiddenInput(selected) ||
              (checkingDraft && !inputScope)
            "
            :placeholder="
              !canSend && (statusThread?.blockingAttention ?? statusThread?.needsAttention)
                ? selectedMuted
                  ? '暂不可发送 · Shift+Enter 换行'
                  : '等待交互后发送 · Shift+Enter 换行'
                : 'Enter 发送 · Shift+Enter 换行'
            "
            :can-send-template="inputReady"
            :message-state="messageInput"
            :paste-files="inputReady ? attachments.pasteFiles : undefined"
            :input-history="inputHistory"
            :has-older-inputs="!!transcript?.nextCursor"
            :load-input-history="loadInputHistory"
            @keydown="composerKey"
            @send-template="send"
          >
            <template #attachment>
              <div class="attachment-split" @keydown.esc.stop.prevent="projectFileOptions = false">
                <span v-if="attachmentReading" class="attachment-reading" role="status">正在处理附件…</span>
                <button
                  class="outline attach-button"
                  aria-label="添加附件"
                  title="添加图片或 UTF-8 文本文件"
                  :disabled="!canAttach || attachmentReading || projectFileProgress !== null"
                  @click="chooseAttachment()"
                >
                  <span class="composer-mark" aria-hidden="true">+</span> 附件
                </button>
                <button
                  class="outline attachment-upload-toggle"
                  aria-label="更多附件选项"
                  title="更多附件选项"
                  :aria-expanded="projectFileOptions"
                  :disabled="
                    !projectUploadReady ||
                    !projectDirectory ||
                    attachmentReading ||
                    projectFileProgress !== null
                  "
                  @click="projectFileOptions = !projectFileOptions"
                >
                  ▾
                </button>
                <div v-if="projectFileOptions && projectDirectory" class="attachment-upload-options">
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
          v-if="selected && !archived && barThread"
          :key="rowKey(selected)"
          :thread="barThread"
          :limits="selectedCatalogUnavailable ? null : quota.limits"
          :quota-stale="quota.stale"
          :fields="appearance.statusFields"
          :connected="currentRowScope(selected)"
          :can-open-settings="
            !selectedCatalogUnavailable &&
            !!commands.control.value?.settingsPermitted &&
            commands.control.value.thread.attached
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
    <WorkspaceModal
      v-if="uploadOffer"
      label="附件超限"
      :return-to="uploadOffer.returnTo"
      @close="uploadOffer = null"
    >
      <header class="dialog-header"><h2>改为上传到工程目录？</h2></header>
      <div class="dialog-body" style="overflow-wrap: anywhere">
        <p>以下原文件将写入 {{ label(uploadOffer.scope.target) }} 的工作目录，同名文件不会覆盖。</p>
        <code>{{ uploadOffer.directory.cwd }}</code>
        <ul>
          <li v-for="({ file, reason }, i) in uploadOffer.items" :key="i">{{ file.name }} · {{ reason }}</li>
        </ul>
        <p v-if="offerDisabled" role="alert" class="error">工作目录已变化，请取消并重新选择文件。</p>
        <p v-else>上传后可在消息中让 Codex 按文件名读取。不会自动发送消息。</p>
      </div>
      <footer class="dialog-footer">
        <button ref="cancelOffer" class="outline" @click="uploadOffer = null">取消</button>
        <button ref="confirmOffer" class="primary" :disabled="offerDisabled" @click="confirmUpload">
          上传原文件
        </button>
      </footer>
    </WorkspaceModal>
    <SessionDetailsDialog
      v-if="detailRef && statusThread"
      :key="rowKey(detailRef)"
      :return-to="inspectionOrigin"
      :environment="label(detailRef.target)"
      :thread="statusThread"
      :connected="currentRowScope(detailRef)"
      :read-only="archived || !statusThread.attached"
      :turns="transcript?.turns"
      :load-details="loadDetails"
      :activity-page="detailActivity"
      @close="closeSessionDialog"
    />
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
    <WorkspaceModal v-if="pendingLabel" :label="pendingLabel" @close="cancelDialogLoad">
      <div class="dialog-body" role="status">{{ pendingLabel }}…</div>
      <footer class="dialog-footer">
        <button class="outline" @click="cancelDialogLoad">取消</button>
      </footer>
    </WorkspaceModal>
    <WorkspaceDialog
      v-if="creationOpen && WorkspaceDialog"
      :scoped="directorySource"
      @records="openCreationRecords"
      @close="closeCreate"
    />
    <LifecycleDialog
      v-if="managedRow && managementAction && LifecycleDialog"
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
      v-else-if="SessionManagement && menuRow && !managementAction"
      :key="rowKey(menuRow) + ':' + Number(swipePreview)"
      :section="menuSection"
      :task-view="taskView"
      :show-toast="showToast"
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
              catalogThread: current?.thread,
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
      :sources="presentationSources"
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
      :status="presentationStatus"
      :can-notify="canNotify"
      :read="readPresentation"
      :respond="respondInteraction"
      :response-state="responseState"
      :preview-queued="previewQueued"
      :automatic="globalPopup"
      :busy="commandBusy"
      @denied="interactionDenied"
    />
    <Teleport v-if="activeInteraction && inlineTarget" :to="inlineTarget">
      <InteractionCenter
        :key="JSON.stringify([rowKey(activeInteraction), activeInteraction.preview])"
        :scope="activeInteraction"
        :title="activeInteraction.title"
        :environment="label(activeInteraction.target)"
        :revision="versions?.[activeInteraction.target]?.revision ?? 0"
        :pending-keys="activeInteraction.pendingKeys"
        :hidden-keys="activeInteraction.hiddenKeys"
        :complete="activeInteraction.complete"
        :preview="activeInteraction.preview"
        :connected="activeInteraction.preview || presentationStatus(activeInteraction) === 'ready'"
        :busy="commandBusy"
        :read="readPresentation"
        :response-state="responseState"
        :respond="respondInteraction"
        @denied="interactionDenied"
        @close="closeInlineInteraction"
      />
    </Teleport>
    <SettingsDialog
      :notifications="adapter.notifications"
      :updates="manageUpdates ? serviceUpdates : undefined"
      v-if="settingsPanel && SettingsDialog"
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
      v-if="recordContext && OperationHistoryPanel"
      :targets="operationTargets"
      :initial-target="recordContext.target"
      :initial-thread="recordContext.threadId"
      :load-page="loadOperationHistory"
      :known="knownOperations"
      :review="reviewHistoryOperation"
      @close="closeRecords"
    />
    <QuotaDetailsDialog
      v-if="quotaRef"
      :return-to="inspectionOrigin"
      :limits="quota.limits"
      :stale="quota.stale"
      :unsupported="quota.unsupported"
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
    :read-endpoint="readTerminalEndpoint"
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
.receipt-id {
  display: block;
  overflow-wrap: anywhere;
  user-select: all;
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
