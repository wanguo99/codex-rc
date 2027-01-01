"""Reviewed FE11 frontend locations. Anchors are static traceability, never execution evidence."""

# F definitions with frontend references but no active W. A client can only
# expose the entry or consume a response for a server-side invariant. Look up
# checks and backend locations separately in the F definition.
# Values are exact path + text anchors, relative to frontend/. Multiple F
# entries may share one integration point without sharing a test verdict.
INDEPENDENT = {
    "F01-034": "scripts/compress-assets.mjs#const brotli =",
    "F01-035": "scripts/retain-assets.mjs#const fingerprint =",
    "F01-054": "src/adapters/http/reply.ts#function decodeReply",
    "F01-055": "src/adapters/events.ts#service.updating",
    "F02-002": "src/adapters/v2/identity.ts#navigator.locks.request",
    "F02-003": "src/adapters/v2/identity.ts#publicRegistration:",
    "F02-012": "src/adapters/http/client.ts#X-RC-Login",
    "F02-014": "src/adapters/http/client.ts#credentials: 'same-origin'",
    "F02-024": "src/adapters/http/client.ts#X-RC-Device",
    "F02-032": "src/browserLogin.ts#function rememberDevice",
    "F02-041": "src/adapters/v2/identity.ts#async login(",
    "F03-007": "src/adapters/v2/identity.ts#initialPasswordPolicy",
    "F03-033": "src/adapters/v2/account.ts#async consume(",
    "F04-002": "src/adapters/v2/identity.ts#workspaceId:",
    "F04-006": "src/adapters/v2/identity.ts#platformAdmin:",
    "F04-007": "src/adapters/v2/workspace.ts#manageable:",
    "F04-008": "src/adapters/v2/lifecycle.ts#status.binding?.targetId",
    "F04-009": "src/features/connections/useEnrollment.ts#port.enroll(",
    "F04-010": "src/adapters/v2/lifecycle.ts#function readLifecyclePermissions",
    "F04-014": "src/adapters/v2/requests.ts#function checkThread",
    "F04-015": "src/features/administration/useAdministration.ts#function changeRole",
    "F05-009": "src/features/connections/useEnrollment.ts#port.register(",
    "F05-013": "src/features/connections/useEnrollment.ts#port.claim(",
    "F05-016 F05-022": "src/features/connections/useEnrollment.ts#port.directory(",
    "F05-035 F05-063": "src/features/connections/useHostConfirmation.ts#function inspect(",
    "F05-045": "src/features/connections/useEnrollment.ts#function direct(",
    "F05-047": "src/features/connections/useEnrollment.ts#if (result.ready)",
    "F05-061": "src/adapters/v2/connections.ts#async connect(",
    "F07-009": "src/features/connections/useConnectionStatus.ts#function operate",
    "F07-022": "src/features/connections/useConnectionStatus.ts#function refreshStatus",
    "F07-024": "src/adapters/v2/workspace.ts#subscribe(identity:",
    "F07-031": "src/features/connections/useConnectionStatus.ts#function publishStatus",
    "F08-004": "src/features/connections/useEnrollment.ts#function defaultSocket",
    "F08-005": "src/features/tutorial/ConnectionTutorial.vue#Windows 原生接入",
    "F08-008": "src/features/connections/useDiagnostics.ts#connectionStages(snapshot)",
    "F08-013": "src/features/connections/useDiagnostics.ts#ssh_daemon_start_failed:",
    "F08-016": "src/features/connections/useDiagnostics.ts#ssh_windows_daemon_start_failed:",
    "F08-014": "src/features/connections/useDiagnostics.ts#ssh_windows_proxy_handshake",
    "F08-035": "src/features/connections/useDiagnostics.ts#codex_account_changed:",
    "F09-014": "src/adapters/v2/catalog.ts#function readCatalogPage",
    "F10-007": "src/features/lifecycle/useSessionEntry.ts#kind: 'resume'",
    "F10-034": "src/adapters/operationReceipts.ts#function lifecycleRecord",
    "F11-002 F11-006": "src/adapters/v2/directories.ts#function readDirectories",
    "F11-008": "src/adapters/v2/directories.ts#function browseDirectories",
    "F11-018 F11-037": "src/features/lifecycle/useSessionCreation.ts#kind: 'create'",
    "F11-029 F11-034": "src/features/composer/projectFileUpload.ts#function send(",
    "F11-030 F11-031": "src/adapters/v2/commands.ts#function uploadProjectFile",
    "F12-004": "src/application/commands/commandStore.ts#function submit(",
    "F12-006": "src/adapters/v2/operations.ts#function submitOperation",
    "F12-030": "src/adapters/v2/commands.ts#serialMessages:",
    "F13-021 F13-022": "src/features/composer/prepareAttachments.ts#function prepareAttachments",
    "F13-029": "src/adapters/v2/transcript.ts#function readItemContent",
    "F14-002": "src/adapters/events.ts#new WebSocket(",
    "F14-003": "src/adapters/events.ts#function report(",
    "F14-005 F14-006": "src/adapters/v2/workspace.ts#targets.changed",
    "F14-007": "src/application/realtime/workspaceSync.ts#options.identityCurrent()",
    "F14-010": "src/adapters/events.ts#workbench.pong",
    "F14-021": "src/application/realtime/workspaceSync.ts#options.receiveTranscript(",
    "F15-002": "src/features/interactions/useSessionInteractions.ts#rowAttention",
    "F15-009 F15-050 F15-061": "src/adapters/v2/interactions.ts#function readInteractionRequests",
    "F15-010": "src/domain/interactionWindows.ts#function reusePendingRequests",
    "F15-028 F15-063": "src/application/interactions/details.ts#function verifyInteraction",
    "F15-029 F15-044 F15-065": "src/application/commands/commandStore.ts#function requireCurrentInteraction",
    "F15-045 F15-053": "src/application/interactions/responses.ts#function respondInteraction",
    "F15-049": "src/domain/interactionWindows.ts#function interactionCards",
    "F15-051 F15-066": "src/features/interactions/useDock.ts#function reconcile(",
    "F15-059 F15-060": "src/adapters/v2/commands.ts#function submitInteraction",
    "F16-003 F16-014": "src/adapters/v2/transcript.ts#function readTranscript",
    "F16-011": "src/workspace/transcriptStore.ts#function load(",
    "F16-013": "src/domain/liveTranscript.ts#function prependSegment",
    "F16-015": "src/adapters/v2/transcript.ts#function readActivity",
    "F16-016": "src/domain/liveTranscript.ts#const itemKey",
    "F16-017": "src/adapters/v2/sessions.ts#function normalizeHistoryPage",
    "F16-018": "src/domain/liveTranscript.ts#function retainLive",
    "F16-019": "src/domain/liveTranscript.ts#function reconcileTail",
    "F16-020": "src/workspace/transcriptStore.ts#page.prefetchOlder",
    "F16-029": "src/adapters/v2/transcript.ts#function searchHistory",
    "F16-032": "src/features/conversation/historySearch.ts#requestedCursor",
    "F16-045": "src/application/queries/readingSync.ts#async read(",
    "F16-070": "src/MessageTimestamp.vue#<time",
    "F18-005": "src/adapters/v2/tasks.ts#function readChildTranscript",
    "F18-021": "src/adapters/v2/tasks.ts#proposal: result.proposal",
    "F18-029 F18-047": "src/domain/goal.ts#function checkGoalChange",
    "F18-050": "src/domain/goal.ts#function goalStartBlock",
    "F18-063": "src/adapters/v2/planTool.ts#function read(",
    "F18-101 F18-102": "src/features/tasks/TaskProgress.vue#function submit(",
    "F19-007": "src/domain/modelSettings.ts#function modelOptions",
    "F19-008": "src/adapters/v2/usage.ts#function readModels",
    "F19-014": "src/domain/modelSettings.ts#function permissionOptions",
    "F19-016": "src/features/models/SessionStatusBar.vue#props.thread.model",
    "F20-007": "src/features/terminal/TerminalPane.vue#function connect(",
    "F20-017": "src/features/terminal/useTerminalPanes.ts#function show(",
    "F20-025": "src/domain/terminalStatus.ts#function mergeTerminals",
    "F20-043": "src/application/queries/useTerminalReports.ts#function remember(",
    "F20-044": "src/application/queries/useTerminalReports.ts#function refresh(",
    "F21-024 F21-025 F21-099 F21-104 F21-115": "src/adapters/v2/preferences.ts#function writePreferences",
    "F21-062 F21-063 F21-089": "src/adapters/v2/appearance.ts#async read(",
    "F21-087": "src/domain/appearance.ts#function isChoiceList",
    "F21-088 F21-106 F22-053": "src/adapters/v2/appearance.ts#async save(",
    "F21-090": "src/features/settings/usePersonalPreferences.ts#port.deviceLifetime()",
    "F21-092": "src/features/settings/usePersonalPreferences.ts#function apply(",
    "F21-108": "src/adapters/v2/appearance.ts#function snapshot(",
    "F21-110 F21-131": "src/adapters/v2/preferences.ts#manualRanks:",
    "F21-111 F21-119 F21-120 F21-127": "src/adapters/v2/preferences.ts#function writeSessionOrder",
    "F21-112": "src/features/catalog/preferencesStore.ts#function change(",
    "F21-114": "src/features/catalog/preferencesStore.ts#function pull(",
    "F21-130": "src/features/catalog/preferencesStore.ts#function reorder(",
    "F23-016 F23-023 F23-060": "src/adapters/v2/operations.ts#function submitOperation",
    "F23-017": "src/application/commands/operationJournal.ts#const pendingFor ",
    "F23-018": "src/adapters/operationReceipts.ts#function batchResults",
    "F23-019": "src/features/operations/OperationHistoryPanel.vue#item.reviewed",
    "F23-022 F23-027": "src/shared/requestFailure.ts#function definitelyNotSent",
    "F23-049 F23-050": "src/adapters/http/client.ts#function getWhenAvailable",
    "F23-051": "src/adapters/v2/interactions.ts#function readPendingIndex",
    "F23-053 F23-054": "src/adapters/http/client.ts#reserveRead(path",
    "F23-059": "src/adapters/v2/operations.ts#function reviewOperation",
    "F24-017": "src/features/settings/useServiceUpdates.ts#function reconcile(",
    "F24-097": 'package.json#"build":',
    "F24-098": "scripts/check-build-budget.mjs#const checks",
    "F24-099": "scripts/retain-assets.mjs#function retainAssets(",
    "F24-103": 'package.json#"quality:types":',
    "F24-104": "src/generated-api-v2.ts#export interface paths",
    "F24-107": "tests/browser-receipts.mjs#function login(",
    "F24-134": "vite.config.ts#function omitBareUrlMatcher",
    "F24-135": "vite.config.ts#function shareJavaScriptGrammar",
    "F24-136": "vite.config.ts#function compactMetrics",
    "F24-137": "vite.config.ts#const scopeOwners",
    "F24-138": "vite.config.ts#function budgetGraph",
    "F24-155": 'package-lock.json#"node_modules/vite":',
    "F24-161": "scripts/prepare-portable-release.mjs#previousIndexSha256:",
}


def independent_locations(features, independent, lines):
    """Index only independent items with a declared frontend integration point."""
    required = {key for key in independent if features[key]["frontend"]}
    result = {}
    for group, anchor in INDEPENDENT.items():
        path, marker = anchor.split("#", 1)
        path = "frontend/" + path
        number = next((n for n, row in enumerate(lines(path), 1) if marker in row), None)
        if number is None:
            raise ValueError(f"Missing FE11 anchor {anchor}")
        for key in group.split():
            if key in result:
                raise ValueError(f"Duplicate F mapping {key}")
            result[key] = f"{path}:{number}"
    if required != result.keys():
        raise ValueError(f"Review independent F mapping {sorted(required ^ result.keys())}")
    return result


# Keys are exact retired paths, not basename guesses. If another path disappears,
# stop and check its responsibility before accepting a new source mapping.
MOVED = {
    "AccountMenu.vue": "features/account/AccountMenu.vue",
    "ImageViewer.vue": "shared/ui/ImageViewer.vue",
    "InteractionDock.vue": "features/interactions/InteractionDock.vue",
    "features/tasks/useAgentView.ts": "features/tasks/useTaskView.ts",
    "StatusStrip.vue": "features/models/StatusStrip.vue",
    "api.ts": "adapters/http/client.ts adapters/http/reply.ts",
    "terminalResume.ts": "domain/terminalResume.ts",
    "types.ts": "adapters/v2/sessions.ts domain/session.ts",
    "workspace/PlanActions.vue": "features/tasks/PlanActions.vue",
    "workspace/TaskGoal.vue": "features/tasks/TaskGoal.vue",
    "workspace/TaskPlan.vue": "features/tasks/TaskPlan.vue",
    "workspace/TaskProposal.vue": "features/tasks/TaskProposal.vue",
    "workspace/TerminalPane.vue": "features/terminal/TerminalPane.vue",
    "workspace/operationJournal.ts": "application/commands/operationJournal.ts",
    "workspace/planMode.ts": "application/commands/usePlanMode.ts application/commands/usePlanRequest.ts",
    "workspace/readFailure.ts": "shared/readFailure.ts",
    "workspace/sessionInteractionStore.ts": "features/interactions/useSessionInteractions.ts",
    "workspace/sessionManagementStore.ts": "features/lifecycle/useSessionManagement.ts",
    "workspace/sessionReorderStore.ts": "features/catalog/sessionReorderStore.ts",
    "workspace/terminalWorkspace.ts": "features/terminal/useTerminalWorkspace.ts",
    "workspace/usageStore.ts": "features/usage/useUsage.ts",
}

# Legacy apiV2.ts did many jobs. Restore specific transport entry points only
# for the W rows that actually referenced it. Do not use requires as calls.
DIRECT = {
    "H006": "updates",
    "H020 H027": "identity",
    "H045 E00 E04": "workspace",
    "H052 H080 H095": "catalog",
    "H053 H054 H079 H081 H082 H104 H105": "lifecycle",
    "H060 H061 H062 H065": "directories",
    "H064 H097 H098": "usage",
    "H066 H068 H069": "operations",
    "H070": "interactions",
    "H073 H114": "preferences",
    "H084": "tasks",
    "H086 H092 H093 H096 H101 H107": "commands",
    "H091": "commands interactions",
    "H102": "reading",
    "H108 H109": "transcript",
}
# A few references describe an unavailable entry or client-side preflight.
LOCAL = {
    "W02-014 W02-016 W03-075 W03-076 W24-602 W24-615": "identity",
    "W09-209 W09-210": "preferences",
    "W10-140 W23-005": "workspace",
    "W10-230 W23-195 W23-196": "lifecycle",
    "W12-066": "transcript",
    "W16-198 W16-199 W16-200 W17-003 W17-004 W17-005 W18-754": "commands",
    "W18-815": "interactions",
    "W21-161": "operations",
}


def adapter_locations(key, transport):
    if key == "W21-161":
        yield "shared/browser/opaqueId.ts"
    if not transport:
        transport = [key]
        lookup = LOCAL
    else:
        lookup = DIRECT
    for op in transport:
        if op == "H067":
            # The two collection readers filter by different subjects.
            names = "lifecycle" if key.startswith(("W10-", "W11-")) else "commands"
        elif op == "T12":
            yield "application/realtime/terminalChannel.ts"
            continue
        else:
            names = next((v for group, v in lookup.items() if op in group.split()), None)
        if not names:
            raise ValueError(f"Review retired adapter mapping {key} {op}")
        for name in names.split():
            yield f"adapters/v2/{name}.ts"


def interaction_locations(key, transport, locations, files):
    """Return traceable paths. Matching blobs/paths never upgrades a historical status."""
    result = set()
    prefix = "frontend/src/"
    for path in locations:
        path = path.split(":", 1)[0]
        if path in files:
            result.add(path)
            continue
        old = path.removeprefix(prefix)
        if old == "adapters/apiV2.ts":
            replacements = adapter_locations(key, transport)
        elif path.startswith(prefix) and old in MOVED:
            replacements = MOVED[old].split()
        else:
            raise ValueError(f"Review missing location {key} {path}")
        result.update(prefix + item for item in replacements)
    if not result or not result <= files:
        raise ValueError(f"Unresolved location {key} {sorted(result - files)}")
    return sorted(result)
