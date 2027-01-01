"""Locate frozen spans on a later candidate, keeping edited code visible for review."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import cache

from fe11_baseline import require, tree
from fe13_inventory import checkout_inventory
from fe13_mapping_sources import PRODUCT, contents, parts

# Each reviewed fragment must match a unique line. When a behavior spans
# several lines, keep its ordered checks together, including the final effect.
REQUEST = "rust-frontend/src/application/commands/usePlanRequest.ts"
DETAILS = "rust-frontend/src/application/queries/taskDetails.ts"
CATALOG = "rust-frontend/src/features/catalog/useCatalogCoordinator.ts"
WORKSPACE = "rust-frontend/src/workspace/SessionWorkspace.vue"
PREFERENCES = "rust-frontend/src/features/settings/usePersonalPreferences.ts"
APPEARANCE = "rust-frontend/src/features/settings/useWorkspaceAppearance.ts"
ORGANIZATION = "rust-frontend/src/features/catalog/preferencesStore.ts"
CONNECTION = "rust-frontend/src/features/connections/EnvironmentConnection.vue"
CHAT_ITEM = "rust-frontend/src/ChatItem.vue"
BUBBLE = '<template v-if="userText">{{ userText }}</template>'
IMAGE_SLOT = (
    'v-if="item.imageLines?.length || local?.length"',
    'ref="imageBox"',
    "min-width: 140px; min-height: 110px",
)
IMAGE_PREVIEW = (*IMAGE_SLOT, ':images="local?.length ? local : previews"', "history")
REORDER = "rust-frontend/src/features/catalog/sessionReorderStore.ts"
LIFECYCLE = "rust-frontend/src/workspace/lifecycleStore.ts"
INSPECTOR = "rust-frontend/src/workspace/sessionInspector.ts"
TRANSCRIPT = "rust-frontend/src/workspace/transcriptStore.ts"
NAVIGATION = "rust-frontend/src/workspace/ReplyNavigation.vue"
SEEK = "props.reader.seek(Math.min(100, Math.max(0, percent)))"
DRAG = (
    "if (!track.hasPointerCapture(e.pointerId)) return",
    "seek((100 * (e.clientY - rect.top - 7)) / Math.max(1, rect.height - 14))",
)
TERMINAL = "rust-frontend/src/features/terminal/useTerminalWorkspace.ts"
INSPECT = "rust-frontend/src/adapters/terminal/inspect.ts"
REPORTS = "rust-frontend/src/application/queries/useTerminalReports.ts"
HTTP = "rust-frontend/src/adapters/http/client.ts"
ATTACHMENTS = "rust-frontend/src/features/composer/useAttachments.ts"
PROFILE = "rust-frontend/src/features/account/AccountProfile.vue"
ACCOUNT_FORM = "rust-frontend/src/features/account/useAccountForm.ts"
PAGINATION = "rust-frontend/src/features/catalog/sessionPaginationStore.ts"
CLIPBOARD = "rust-frontend/src/features/composer/useComposerClipboard.ts"
PROJECT_FILE = "rust-frontend/src/features/composer/projectFileUpload.ts"
PROGRESS = "rust-frontend/src/features/tasks/TaskProgress.vue"
AUTH = "rust-frontend/src/auth/useWebSession.ts"
COORDINATOR = "rust-frontend/src/auth/sessionCoordinator.ts"
CREATION = "rust-frontend/src/features/lifecycle/WorkspaceDialog.vue"
CLOCK = "rust-frontend/src/SessionClock.vue"
ROW = "rust-frontend/src/SessionRow.vue"
PANEL = "rust-frontend/src/features/settings/AppearancePanel.vue"
POLICY = "rust-frontend/src/features/settings/UpdatePolicy.vue"
V2_REQUESTS = "rust-frontend/src/adapters/v2/requests.ts"
V2_USAGE = "rust-frontend/src/adapters/v2/usage.ts"
RECEIPTS = "rust-frontend/src/adapters/operationReceipts.ts"
REPLACEMENTS = {
    f"{COORDINATOR}:135-145": (
        COORDINATOR,
        "async function verifySensitive(",
        "const value = await restore(signal)",
        "function revalidateRecovery(",
        "if (offlineCheck.value || !isCurrent(identity, signal))",
        "if (stage === 'disconnected-environments')",
        "return phase.value === 'degraded' ? verifySensitive(identity, signal)",
    ),
    f"{PAGINATION}:132": (
        PAGINATION,
        "function scrollSessionList(errors:",
        "if (!scrolling || !down || refreshInProgress()",
        "!paginationReads.has(item.target) && !errors.has(item)",
        "if (next) void loadMore(next)",
    ),
    f"{WORKSPACE}:1688": (
        WORKSPACE,
        'v-on="pullEvents"',
        'class="thread-list"',
        '@scroll.passive="scrollSessionList(pageErrors)"',
        '@wheel.passive="listGesture"',
        '@touchmove="listGesture"',
        '@keydown="listGesture"',
    ),
    f"{RECEIPTS}:58-94": (
        RECEIPTS,
        "export function batchResults(",
        "result.targetId !== batch.target",
        "result.items.length !== items.length",
        "!sameOperationId(item.operationId, items[index].operationId)",
        "state === 'awaiting_confirmation'",
        "(item.reviewed && state !== 'unknown')",
        "throw new Error('批量回执状态无法核验。')",
        "id: items[index].operationId",
        "reviewed: item.reviewed",
    ),
    f"{V2_REQUESTS}:7": (
        V2_REQUESTS,
        "export const getWorkspace = <T>(",
        "getWhenAvailable<T>('/api/v2' + path, signal, onBusy, onFirstDispatch)",
    ),
    f"{V2_USAGE}:22": (
        V2_USAGE,
        "const result = await getWorkspace<Schema<'LimitsResponse'>>(",
        "targetPath(scope.target) + '/limits'",
        "onFirstDispatch,",
        "await this.readPendingIndex(scope, signal)",
    ),
    f"{POLICY}:50": (
        POLICY,
        'v-if="updates.error.value && updates.error.value !== updates.saveError.value"',
        "{{ updates.error.value }}",
        '<p v-if="updates.saveError.value" class="error" role="alert">{{ updates.saveError.value }}</p>',
    ),
    f"{CHAT_ITEM}:135-137": (CHAT_ITEM, BUBBLE, *IMAGE_SLOT),
    f"{CHAT_ITEM}:135-143": (CHAT_ITEM, BUBBLE, *IMAGE_PREVIEW),
    f"{CHAT_ITEM}:135-144": (CHAT_ITEM, BUBBLE, *IMAGE_PREVIEW, '@click="readImages"'),
    f"{CHAT_ITEM}:137": (CHAT_ITEM, *IMAGE_SLOT),
    f"{CHAT_ITEM}:137-143": (CHAT_ITEM, *IMAGE_PREVIEW),
    f"{CHAT_ITEM}:137-145": (CHAT_ITEM, *IMAGE_PREVIEW, "图片暂不可用 · 重试"),
    f"{CHAT_ITEM}:137-149": (CHAT_ITEM, *IMAGE_PREVIEW, "加载图片…"),
    f"{CONNECTION}:137": (
        CONNECTION,
        "status?.state === 'failed' && status.errorCode",
        "status?.errorCode === 'import_verification_required'",
        "!status.manuallyDisconnected",
    ),
    f"{NAVIGATION}:5": (
        NAVIGATION,
        "const roundedProgress = computed(() => Math.round(props.reader.progress.value ?? 0))",
        ':aria-valuenow="roundedProgress"',
        ":aria-valuetext=\"roundedProgress + '%'\"",
        '<output aria-hidden="true">{{ roundedProgress }}%</output>',
    ),
    f"{NAVIGATION}:7-19": (
        NAVIGATION,
        SEEK,
        "function scrub(e: PointerEvent)",
        "if (!e.isPrimary || e.button !== 0) return",
        "track.setPointerCapture(e.pointerId)",
        *DRAG,
    ),
    f"{NAVIGATION}:14-19": (NAVIGATION, SEEK, *DRAG),
    f"{NAVIGATION}:16": (NAVIGATION, SEEK, *DRAG),
    f"{NAVIGATION}:20-22": (
        NAVIGATION,
        SEEK,
        "seek((props.reader.progress.value ?? 0) + delta)",
        '@keydown.up.left.stop.prevent="step(-1)"',
        '@keydown.down.right.stop.prevent="step(1)"',
    ),
    f"{PAGINATION}:72": (PAGINATION, "async function loadMore(page: CatalogPage"),
    f"{PANEL}:324": (PANEL, ':disabled="saving" @click="saveSettings"'),
    # Active rows no longer need an intersection observer. All rows still
    # expose the same displayed time, selection and pending request state.
    f"{CLOCK}:28": (CLOCK, "observer ??= observeVisibility(element"),
    f"{CLOCK}:28-35": (CLOCK, "const trackVisibility: VNodeRef", ':ref="track ? trackVisibility'),
    f"{CLOCK}:32-35": (CLOCK, "observer.disconnect()", "emit('visible', false)"),
    f"{ROW}:186-195": (ROW, ':time="inputClock ?? thread.lastMessageAt"', ": '输入排序参考'"),
    f"{WORKSPACE}:1753-1757": (WORKSPACE, ':scoped-key="rowKey(row)"'),
    f"{WORKSPACE}:1753-1759": (WORKSPACE, ':attention="rowAttention(row)"'),
    f"{WORKSPACE}:1753-1766": (WORKSPACE, ':selected="!!selected && rowKey(selected) === rowKey(row)"'),
    f"{AUTH}:214": (AUTH, "if (retriedOnline || busy.value", "else void loadIdentity()"),
    f"{CREATION}:85": (
        CREATION,
        "models.value = modelOptions(result)",
        "if (!ctl.signal.aborted) loadingModels.value = false",
    ),
    f"{LIFECYCLE}:310": (
        LIFECYCLE,
        "if (!lifetime.signal.aborted && !receipt.unverifiable)",
        "receipt.error = '暂时无法核对原批次",
    ),
    f"{LIFECYCLE}:259-279": (
        LIFECYCLE,
        "if (receipt.checking) return",
        "const items = await adapter.readLifecycleBatch(batch, signal)",
        "receipt.checking = false",
    ),
    # Profile Esc is now handled by the same modal as other workspace panels.
    f"{PROFILE}:35": (PROFILE, '<WorkspaceModal label="用户资料"'),
    f"{PROFILE}:39": (PROFILE, 'aria-label="关闭用户资料"'),
    f"{PROFILE}:42": (PROFILE, '<div class="profile-identity">'),
    f"{PROFILE}:49": (PROFILE, '<dl class="profile-fields">'),
    f"{PROFILE}:62": (PROFILE, '<div v-if="workspace">'),
    f"{PROFILE}:68": (PROFILE, '<button v-if="canChangePassword"'),
    f"{PROFILE}:69": (PROFILE, '<button v-if="canRecover"'),
    f"{ACCOUNT_FORM}:36": (
        ACCOUNT_FORM,
        "keep = kind === 'password' && failure.rejected",
        "if (!keep) clear()",
    ),
    # The frozen line is shared by W08-066 (remove) and W08-119 (retry).
    f"{PAGINATION}:123": (
        PAGINATION,
        "denyTarget(page.target)",
        "report(signal.aborted ? new Error(pageTimeout)",
        "if (paginationReads.get(page.target) === request) {",
    ),
    f"{WORKSPACE}:885": (WORKSPACE, "const current = computed(() => (selected.value ? currentRow"),
    # The paste callback itself carries current selection and write readiness.
    f"{CLIPBOARD}:34": (CLIPBOARD, "if (!input || busy()) return"),
    f"{CLIPBOARD}:41": (CLIPBOARD, "await readComposerClipboard("),
    f"{ATTACHMENTS}:69": (ATTACHMENTS, "async function attach(picked:"),
    f"{ATTACHMENTS}:115": (ATTACHMENTS, "const pasteFiles = computed(", "if (scope) void attach(files,"),
    f"{WORKSPACE}:2008": (WORKSPACE, ':paste-files="inputReady ? attachments.pasteFiles'),
    f"{WORKSPACE}:2008-2009": (WORKSPACE, ':paste-files="inputReady ? attachments.pasteFiles'),
    # The offer captures the verified directory version before the user confirms.
    f"{PROJECT_FILE}:87": (
        PROJECT_FILE,
        "function confirm()",
        "if (current?.cwd !== original.cwd || current.version !== original.version)",
    ),
    f"{PROJECT_FILE}:97": (
        PROJECT_FILE,
        "async function send(",
        "const controller = (active = new AbortController())",
    ),
    f"{PROJECT_FILE}:123": (PROJECT_FILE, "await port.uploadProjectFile(", "progress.value = Math.min(100"),
    f"{PROJECT_FILE}:137": (PROJECT_FILE, "error.value = !signal.aborted", "'上传未确认，请核对目标目录。'"),
    f"{PROGRESS}:84": (PROGRESS, "result.goal?.status !== 'active'"),
    # W19-700: distinguish the accepted read from invalidation and editor resets.
    f"{DETAILS}:110-117": (
        DETAILS,
        "if (section.value === 'goal') goalRevision.value =",
        "if (quiet && (!canRefresh.value || goalStale.value || !result.hasGoals))",
        "version !== goalVersion(result.goal)",
        "        readError.value = ''",
        "options.accepted(result, prior)",
    ),
    # Media changes invalidate the computed value. A preference confirmation
    # also reads the live media state, even before the browser delivers change.
    f"{APPEARANCE}:39": (APPEARANCE, "const system = shallowRef(window.matchMedia(SYSTEM_THEME_QUERY))"),
    f"{APPEARANCE}:42": (APPEARANCE, "triggerRef(system)"),
    f"{APPEARANCE}:56": (APPEARANCE, "system.value.removeEventListener('change', systemChanged)"),
    # Account, editable and temporary indicators read the same scoped
    # snapshot. A receipt still requires the exact view used at dispatch.
    f"{ORGANIZATION}:47": (ORGANIZATION, "const accountScope = (scope: Scope) => snapshot(scope)?.scope"),
    f"{ORGANIZATION}:48": (ORGANIZATION, "function editable(scope: Scope)"),
    f"{ORGANIZATION}:50": (ORGANIZATION, "const temporary = (scope: Scope) => !!snapshot(scope)?.temporary"),
    f"{ORGANIZATION}:139": (ORGANIZATION, "const current = (v: View, i: number) => records[keys[i]] === v"),
    # A changed account or permission retires the optimistic ranks. A move
    # must still match all row keys and all captured target bindings.
    f"{ORGANIZATION}:84": (ORGANIZATION, "if (previous && !same) preview.clear()"),
    # The token now doubles as the busy flag, so earlier completions
    # still release only the scopes owned by their own write.
    f"{ORGANIZATION}:129": (ORGANIZATION, "async function save(views: View[], keys: string[]"),
    f"{ORGANIZATION}:137": (ORGANIZATION, "busy.value[k] = write"),
    f"{ORGANIZATION}:59": (
        ORGANIZATION,
        "async function pull({ target, epoch }: Scope, revision?: number, force = false)",
        "const scope = { target, epoch }",
    ),
    f"{ORGANIZATION}:61": (
        ORGANIZATION,
        "latest.set(k, revision)",
        "if (busy.value[k] || reads.has(k)) return",
    ),
    f"{ORGANIZATION}:102": (ORGANIZATION, "setTimeout(() => void pull(scope, undefined, true), 2000)"),
    f"{ORGANIZATION}:167": (
        ORGANIZATION,
        "const remaining = views.filter((_, i) => busy.value[keys[i]] === write)",
        "for (const view of remaining) delete busy.value[key(view)]",
    ),
    f"{ORGANIZATION}:230": (
        "rust-frontend/src/domain/sessionOrder.ts",
        "const views = [...order.keys()]",
        "return { order, visible, pinned, views, temporary }",
    ),
    f"{REORDER}:35": (
        REORDER,
        "function unchanged(row: Row, peers: ReturnType<typeof capture>)",
    ),
    # A body interruption keeps its response status. The surrounding scope,
    # explicit cancellation and private 401 checks are still independent.
    f"{HTTP}:207": (HTTP, "if (readOnly && (response.ok || response.status >= 500)) {"),
    # W22-164. Announce loss once after registering an interrupted GET, so
    # identity checks during backoff wait outside the browser login lock.
    f"{HTTP}:258": (HTTP, "          reportReadConnectionLoss()"),
    # Both upload actions require the catalog and current control to agree.
    f"{WORKSPACE}:2047": (WORKSPACE, ':disabled="!projectDirectory" @click="chooseProjectFile"'),
    # The offer remembers a lost launcher. The dialog still dismisses it
    # without affecting the inline attachments or uploading any file.
    f"{WORKSPACE}:2165": (WORKSPACE, '@close="uploadOffer = null"'),
    f"{WORKSPACE}:2165-2174": (WORKSPACE, 'v-if="uploadOffer"'),
    f"{ATTACHMENTS}:98": (ATTACHMENTS, "else fileError.value = overflow[0].reason"),
    # The offer still lists each original file. Cancel drops only that offer.
    f"{WORKSPACE}:2165-2176": (WORKSPACE, 'v-for="({ file, reason }, i) in uploadOffer.items"'),
    f"{WORKSPACE}:2176": (WORKSPACE, '@click="uploadOffer = null"'),
    # W16-178. The same button confirms the directory. Its disabled state
    # now also drives the pre-render focus handoff in useAttachments.
    f"{WORKSPACE}:2179": (WORKSPACE, ':disabled="offerDisabled" @click="confirmUpload"'),
    # The same strip routes model, effort, permission and quota controls.
    # An unavailable directory supplies no quota or settings authority.
    f"{WORKSPACE}:2116-2127": (WORKSPACE, '@open="openSessionDialog"'),
    f"{WORKSPACE}:2124-2127": (WORKSPACE, "!!commands.control.value?.settingsPermitted &&"),
    # The on-demand transport rechecks the selection before dialing and
    # sending. The same validator still gates the received inventory.
    f"{INSPECT}:5": (INSPECT, "export function inspectTerminal("),
    f"{REPORTS}:62": (REPORTS, "await inspectTerminal(scope, device, controller.signal, valid)"),
    # Target/account invalidation still drops the full observation. Only a
    # terminal-only restriction within the same binding can keep a label.
    f"{TERMINAL}:98": (TERMINAL, "function forgetTerminalTarget(target: string, retainSummary = false)"),
    f"{TERMINAL}:144": (TERMINAL, "const env = onlineManagedTarget(environments.value, row)"),
    # Scope checks still precede these calls. The same messages and fresh
    # errors now come from the shared scope module.
    f"{LIFECYCLE}:313-364": (LIFECYCLE, "async function submitBatch("),
    f"{LIFECYCLE}:320-344": (LIFECYCLE, "await adapter.readLifecyclePermissions(first, signal)"),
    f"{INSPECTOR}:18-24": (INSPECTOR, "adapter.searchHistory(scope,"),
    f"{INSPECTOR}:18-53": (INSPECTOR, "function searchHistoryPage("),
    f"{INSPECTOR}:25-29": (INSPECTOR, "function historyItem("),
    f"{INSPECTOR}:30-34": (INSPECTOR, "adapter.readSessionDetails(scope,"),
    f"{INSPECTOR}:35-46": (INSPECTOR, "adapter.readActivity(ref,"),
    f"{TRANSCRIPT}:789-804": (
        TRANSCRIPT,
        "if (!current(ref, scopedSignal)) throw sessionConnectionChanged()",
    ),
    f"{TRANSCRIPT}:789-805": (TRANSCRIPT, "async function scopedRead<T>("),
    # A hint may request disabled details. The authoritative index, badge and
    # response ports remain separate. The conflict message is now shared.
    f"{WORKSPACE}:2348-2351": (WORKSPACE, ':ref="bindInteractionDock"'),
    f"{WORKSPACE}:2351": (WORKSPACE, ':sources="presentationSources"'),
    f"{WORKSPACE}:2366-2374": (WORKSPACE, ':status="presentationStatus"'),
    f"{PREFERENCES}:172": (PREFERENCES, "syncError.value = conflict ? REVISION_CONFLICT"),
    # FE13.14 keeps these publications inside readTarget, under the session
    # guard. The outer read still checks target refusals after a row is gone.
    f"{CATALOG}:114": (CATALOG, "async function guardTarget(target: string)"),
    f"{CATALOG}:175": (CATALOG, "if (!requested.archived && !requested.search) {"),
    f"{CATALOG}:199": (CATALOG, "publishIndex(activity)"),
    f"{CATALOG}:200": (CATALOG, "const prior = current.value"),
    f"{CATALOG}:219": (CATALOG, "replaceCatalog(target, { kind: 'ready', page: lastProjection })"),
    f"{CATALOG}:232": (CATALOG, "if (!scopeValid(page)) {"),
    f"{CATALOG}:240": (CATALOG, "const count = requestedDepth(page)"),
    f"{CATALOG}:261": (
        CATALOG,
        "if (activePage && page && activePage !== page && activePage.epoch === page.epoch)",
    ),
    f"{CATALOG}:267": (
        CATALOG,
        "if (result && !currentIndexRead(result, !result.index || retainedHistory)) {",
    ),
    f"{CATALOG}:290": (CATALOG, "replaceCatalog(target, { kind: 'ready', page })"),
    f"{DETAILS}:161-169": (DETAILS, "if (!attached && was) invalidate()"),
    f"{DETAILS}:173": (DETAILS, "if (!writing.value) busy.value = false"),
    "rust-frontend/src/features/navigation/desktopRail.ts:10": (
        "rust-frontend/src/features/navigation/desktopRail.ts",
        "function cancelPending()",
    ),
    "rust-frontend/src/workspace/useSessionSelection.ts:112": (
        "rust-frontend/src/workspace/useSessionSelection.ts",
        "function locateSaved(",
    ),
    "rust-frontend/src/workspace/useSessionSelection.ts:151": (
        "rust-frontend/src/workspace/useSessionSelection.ts",
        "() => current() && !!matches(),",
    ),
    "rust-frontend/src/application/queries/promptLibrary.ts:16": (
        "rust-frontend/src/application/queries/promptLibrary.ts",
        "!Number.isSafeInteger(value.revision)",
    ),
    "rust-frontend/src/application/queries/promptLibrary.ts:28": (
        "rust-frontend/src/application/queries/promptLibrary.ts",
        "if (!active || !scope.value || reader) return",
    ),
    "rust-frontend/src/application/queries/promptLibrary.ts:62": (
        "rust-frontend/src/application/queries/promptLibrary.ts",
        "ready.value && revision >= expectedRevision && JSON.stringify(items.value) === expected",
    ),
    "rust-frontend/src/workspace/SessionWorkspace.vue:2017-2024": (
        "rust-frontend/src/workspace/SessionWorkspace.vue",
        'aria-label="添加附件"',
    ),
    "rust-frontend/src/workspace/SessionWorkspace.vue:2022": (
        "rust-frontend/src/workspace/SessionWorkspace.vue",
        "!canAttach || attachmentReading",
    ),
    "rust-frontend/src/MessageTimestamp.vue:28-47": (
        "rust-frontend/src/MessageTimestamp.vue",
        "const full = computed",
    ),
    "rust-frontend/src/MessageTimestamp.vue:5-14": ("rust-frontend/src/MessageTimestamp.vue", "'时间未知'"),
    "rust-frontend/src/MessageTimestamp.vue:5-17": (
        "rust-frontend/src/conversationTime.ts",
        "export function briefTime(",
    ),
    "rust-frontend/src/MessageTimestamp.vue:8-14": (
        "rust-frontend/src/MessageTimestamp.vue",
        "started.value ? props.startedAtMs",
    ),
    "rust-frontend/src/SessionClock.vue:9-27": (
        "rust-frontend/src/SessionClock.vue",
        "{{ briefTime(date) }}",
    ),
    "rust-frontend/src/application/runtime/useNoticeNavigation.ts:41": (
        "rust-frontend/src/application/runtime/useNoticeNavigation.ts",
        "if (!link.signal?.aborted) pane.openNotification(link)",
    ),
    "rust-frontend/src/application/runtime/useWorkspaceNotifications.ts:21": (
        "rust-frontend/src/application/runtime/useWorkspaceNotifications.ts",
        "function openNotification(link: NoticeLink)",
    ),
    "rust-frontend/src/application/runtime/useWorkspaceNotifications.ts:38-47": (
        "rust-frontend/src/application/runtime/useWorkspaceNotifications.ts",
        "function consume(target: string, query: CatalogQuery, rows: readonly Candidate[])",
    ),
    "rust-frontend/src/application/runtime/useWorkspaceNotifications.ts:54-55": (
        "rust-frontend/src/application/runtime/useWorkspaceNotifications.ts",
        "prune(manageable: ReadonlySet<string>)",
    ),
    "rust-frontend/src/features/catalog/useCatalogScan.ts:65": (
        "rust-frontend/src/features/catalog/useCatalogScan.ts",
        "scanResult.value = complete ?",
    ),
    "rust-frontend/src/workspace/SessionWorkspace.vue:1129-1142": (
        "rust-frontend/src/workspace/SessionWorkspace.vue",
        "function openMessageSearch()",
    ),
    "rust-frontend/src/workspace/SessionWorkspace.vue:1133-1136": (
        "rust-frontend/src/workspace/SessionWorkspace.vue",
        "!messageSearchOpen.value) restoreLostFocus(anchor)",
    ),
    "rust-frontend/src/workspace/sessionDialogs.ts:23-27": (
        "rust-frontend/src/workspace/sessionDialogs.ts",
        "function closeSessionDialog()",
    ),
    "rust-frontend/src/workspace/sessionDialogs.ts:27": (
        "rust-frontend/src/workspace/sessionDialogs.ts",
        "watch([selected, archived], closeSessionDialog,",
    ),
    "rust-frontend/src/workspace/sessionDialogs.ts:51": (
        "rust-frontend/src/workspace/sessionDialogs.ts",
        "if (current()) HistorySearchPanel.value = history.default",
    ),
    "rust-frontend/src/features/connections/useConnectionRecovery.ts:18-30": (
        "rust-frontend/src/features/connections/useConnectionRecovery.ts",
        "const canReconnect = computed(",
    ),
    "rust-frontend/src/features/connections/useConnectionRecovery.ts:30": (
        "rust-frontend/src/features/connections/useConnectionRecovery.ts",
        "failure?.needsCredentials && props.target.id === id",
    ),
    "rust-frontend/src/features/connections/useConnectionRecovery.ts:62-70": (
        "rust-frontend/src/features/connections/useConnectionRecovery.ts",
        "const wentOffline = connectionState.value === 'offline'",
    ),
    "rust-frontend/src/features/connections/useConnectionStatus.ts:138": (
        "rust-frontend/src/features/connections/useConnectionStatus.ts",
        "if (wasOpen) reset(true)",
    ),
    "rust-frontend/src/domain/sessionOrder.ts:58": (
        "rust-frontend/src/domain/sessionOrder.ts",
        "const positions = new Map(previous)",
    ),
    "rust-frontend/src/features/interactions/useDock.ts:107": (
        "rust-frontend/src/features/interactions/useDock.ts",
        "function hide(key: string, group?: Group, item?: Pending)",
    ),
    # INT-069: the compact status now announces a failed verification as
    # an alert. A changed revision and an unknown receipt remain distinct.
    "rust-frontend/src/features/interactions/InteractionPanel.vue:232": (
        "rust-frontend/src/features/interactions/InteractionPanel.vue",
        'v-if="dock && !expanded && statusText"',
        "statusAlert ? 'alert' : 'status'",
        "{{ statusText }}",
    ),
    "rust-frontend/src/features/interactions/useDockDelivery.ts:195": (
        "rust-frontend/src/features/interactions/useDockDelivery.ts",
        "if (error instanceof InteractionUnavailable) withdraw(group, error)",
        "else if (error instanceof InteractionChanged && props.responseState(scope, key) !== 'unknown')",
        "group.notices.set(key, error.message)",
        "else group.windowErrors.set(key, (error as Error).message)",
    ),
    "rust-frontend/src/features/interactions/useInlineInteractions.ts:150": (
        "rust-frontend/src/features/interactions/useInlineInteractions.ts",
        "props.pendingKeys.every((key) => props.responseState(props.scope, key) === 'confirmed')",
    ),
    "rust-frontend/src/features/composer/ComposerInput.vue:159": (
        "rust-frontend/src/features/composer/ComposerInput.vue",
        'class="composer-editor" @dragover="blockFileDrop"',
    ),
    "rust-frontend/src/features/operations/OperationHistoryPanel.vue:115": (
        "rust-frontend/src/features/operations/OperationHistoryPanel.vue",
        "requested.cursor === page.nextCursor || visited.has(page.nextCursor)",
    ),
    "rust-frontend/src/features/terminal/useTerminalWorkspace.ts:175": (
        "rust-frontend/src/features/terminal/useTerminalWorkspace.ts",
        "terminalReports.remember(scope, slots)",
    ),
    f"{REQUEST}:58-95": (
        REQUEST,
        "before: [data.planReportId, thread.value.planReportId, props.thread.planReportId]",
    ),
    f"{REQUEST}:126-142": (REQUEST, "watch([observedTurn, busy, pendingReport]"),
}


def compare_spans(before, after):
    matches = SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks()
    return {a + n + 1: b + n + 1 for a, b, count in matches for n in range(count)}


def span(path, start, end):
    return f"{path}:{start}" if start == end else f"{path}:{start}-{end}"


@cache
def positions(commit, path):
    before = contents(PRODUCT, path.removeprefix("rust-"))
    after = contents(commit, path)
    return compare_spans(before, after)


def locate(commit, ref):
    path, start, end = parts(ref)
    old = path.removeprefix("rust-")
    if path in tree(commit):
        if tree(commit)[path] == tree(PRODUCT)[old]:
            return "same", ref
        index = positions(commit, path)
        if start in index and all(index.get(i) == index[start] + i - start for i in range(start, end + 1)):
            return "aligned", span(path, index[start], index[end])
    if ref in REPLACEMENTS:
        new, *fragments = REPLACEMENTS[ref]
        body = contents(commit, new)
        # Before INT-040 the ownership check and release shared one line.
        if ref == f"{ORGANIZATION}:167" and tree(commit)[new] == "e173dd4ad3f8ab37305121ae0638dcd8abb53b13":
            fragments = ["if (busy.value[k] === write) delete busy.value[k]"]
        # H064 now stops at explicit errors, including interrupted 5xx bodies.
        if ref == f"{HTTP}:207" and tree(commit)[new] == "9ff9b28da4a22949be0354250355a5ff50671c4a":
            fragments = ["if (readOnly && (response.ok || (!quotaRead && response.status >= 500))) {"]
        anchors = []
        for fragment in fragments:
            matches = [i for i, value in enumerate(body, 1) if fragment in value]
            require(len(matches) == 1, f"Review replacement for {ref}: {fragment}")
            require(not anchors or anchors[-1] < matches[0], f"Review replacement order for {ref}")
            anchors.append(matches[0])
        return "reviewed", span(new, anchors[0], anchors[-1])
    return ("edited" if path in tree(commit) else "removed"), None


def reconcile(rows, commit):
    inventory = checkout_inventory(commit)
    targets = defaultdict(dict)
    unresolved = defaultdict(list)
    counts = Counter()
    changed = set()
    for key, row in rows.items():
        refs = set(row.get("rustCandidates", [])) | set(row.get("rustReviewed", []))
        require(refs or "stage" not in row, f"No Web entry for {key}")
        for ref in sorted(refs):
            status, target = locate(commit, ref)
            counts[status] += 1
            if status != "same":
                changed.add(key)
            targets[key][ref] = {"kind": status, "target": target}
            if not target:
                unresolved[ref].append(key)
    summary = dict(
        commit=commit,
        inventory=inventory,
        states=dict(counts),
        changedIds=len(changed),
        unresolved=dict(unresolved),
    )
    return targets, summary
