"""Branch fixture overrides. Retain original paths and line numbers for auditing."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import management_fixtures
from current_controls import PLAN_CONTROLS
from revisions import revise

# Explicitly opt into the menu behaviour that was the default in older builds.
MENU = "{ personal: { revision: 1, settings: { chatSwipeLeft: 'menu' } }, ...phone }"
UPDATES = {
    # Stabilize the clock origin of archived scan counters without touching the
    # original assertion lines or the case probes used to verify old run logs.
    "catalog": [
        (
            "from './workbench.mjs'",
            "from './workbench.mjs'; import { afterCatalog } from '../tools/catalog-startup.mjs'",
        ),
        (
            "workbench(async ({ page: p, api, scanWrites, deviceFilter }) =>",
            "afterCatalog(workbench, async ({ page: p, api, scanWrites, deviceFilter }) =>",
        ),
        (
            "workbench(async ({ page: p, sessionRow, input, commandWrites }) =>",
            "afterCatalog(workbench, async ({ page: p, sessionRow, input, commandWrites }, {quota}) =>",
        ),
        (
            "// CHECK scan-body",
            "await p.getByRole('button',{name:'扫描会话',exact:true,disabled:false}).waitFor() // CHECK scan-body",
        ),
        (
            "workbench(async ({ page: p, sessionRow, versions }) =>",
            "afterCatalog(workbench, async ({ page: p, sessionRow, versions }, {pagination}) =>",
        ),
        ("// CHECK catalog-page-deny", "pagination() // CHECK catalog-page-deny"),
        ("let usageReads = 0", "await quota(1); let usageReads = 0"),
        ("// CHECK catalog-current", "await quota(2) // CHECK catalog-current"),
    ],
    # The toolbar's disclosure precedes the rich text in the current slot.
    **{
        name: [("p.locator('details').first()", "p.locator('details:not(.plan-tool)').first()")]
        for name in ("proof-mid-render", "render-charts", "render-markup")
    },
    "planning-tools": [("/可用性尚未核实/", "/尚未收到阶段清单，无法确认工具是否生效/")],
    "review-plan-dismiss": [("touch ? phone : {}", "touch ? " + MENU + " : {}")],
    # WebKit can report scrollTop = 71 on its way to 72. The next assertion
    # requires the last preview to be fully visible, so wait for the exact end.
    "review-late": [
        (
            "stack.scrollTop + stack.clientHeight >= stack.scrollHeight - 1",
            "stack.scrollTop + stack.clientHeight >= stack.scrollHeight",
        ),
    ],
    # The new top action would auto-scroll into view before a pointer click.
    # Focus first, scroll to the end, then activate with Enter so that the
    # original assertions still exercise an actual non-zero restore.
    "review-mid": [
        ("button(p, '查看' + name)", "button(p, name === '任务目标' ? '创建或执行' : '查看' + name)"),
        (
            "const planTop = (await scrollDown()",
            "await action('任务目标').focus(); const planTop = (await scrollDown()",
        ),
        ("await action('任务目标').click()", "await p.keyboard.press('Enter')"),
    ],
    "refresh-plan-return": [
        # The mode toggle is now a button. Continue checking input and label
        # gesture boundaries alongside the existing synthetic select/textarea.
        ("'.dialog-header', 'input', 'label', 'summary'", "'.dialog-header', 'summary'"),
        ("'<select></select><textarea>", "'<input><label>模式</label><select></select><textarea>"),
    ],
    "refresh-terminal-guards": [("    phone,\n    (ws, frame)", "    " + MENU + ",\n    (ws, frame)")],
    # The browser hides <details> before the Vue toggle handler has unmounted
    # the conditional content. Wait for the latter before checking the label.
    "decisions-approval": [
        ("await gone(content)", "await content.waitFor({ state: 'detached' })"),
        # W18-851/854. A signed incomplete command may be refused. Oversize
        # content must stay disabled even when a backend supplied a version.
        ("reason === 'unsupported' ? 0 : 2", "reason === 'missing' ? 2 : 0"),
    ],
    "refresh-menu-frame": [("}, phone))", "}, " + MENU + "))")],
    "probes-plans": [("    phone,\n    details,", "    " + MENU + ",\n    details,")],
    "planning-stages": [
        (
            "'已完成',\n    '进行中',\n    '待开始',\n    '上次进行中',\n    '未知',",
            "'未知',\n    '上次进行中',\n    '待开始',\n    '进行中',\n    '已完成',",
        ),
        ("'设置任务目标'", "'创建目标'"),
    ],
    **PLAN_CONTROLS,
    "paths-early-navigation": [
        ("const compact = { ...phone,", "const compact = { ..." + MENU + ","),
    ],
    "auto-gestures": [
        ("'chatMenu'", "'chatForward'"),
        ("'previewMenu'", "'previewForward'"),
    ],
    "early-navigation": [
        ("const handset = { ...phone, ...desk }", "const handset = { ..." + MENU + ", ...desk }")
    ],
    "navigation": [("}, phone))", "}, " + MENU + "))")],
    "planning-mode": [
        (
            "await p.getByText(/新开一轮核对进度/).waitFor()",
            "assert.equal(await action.getAttribute('title'), '发消息整理阶段清单')",
        ),
        (
            "await p.getByText(/向当前轮发送进度请求/).waitFor()",
            "assert.equal(await action.getAttribute('title'), '追加消息核对进度')",
        ),
        ("已发送，等待 Codex 上报", "已发送，等待 Codex 回复"),
    ],
}


def recovery_callbacks(text: str, navigation: bool, scan: bool, online: bool) -> str:
    # Keep the archived call recorder and 12 assertion anchors. Replace the
    # retired SFC-only bootstrap with composition of the extracted functions.
    lines = text.splitlines(keepends=True)
    if "workspaceSync()" not in lines[8] or "compileFunction(" not in lines[137]:
        raise ValueError("Review changed proof-late-sync setup")
    lines[:15] = [
        "import { assert, test } from './harness.mjs'\n",
        "import { bindRuntime } from './recovery-fixture.mjs'\n",
    ] + ["\n"] * 13
    lines[137:143] = [
        "  const { event, touch, holdRead } = bindRuntime(t, context, events)\n",
        "  mount()\n",
        "  await Promise.resolve()\n",
    ] + ["\n"] * 3
    text = "".join(lines)
    text = text.replace("function fixture() {", "async function fixture(t) {")
    text = text.replace("    touch,", "    touch, holdRead,")
    text = text.replace("', () => {\n  const { event,", "', async (t) => {\n  const { event, holdRead,")
    text = text.replace("= fixture()", "= await fixture(t)")
    text = text.replace("  fire()\n", "  await fire()\n").replace("  touch()\n", "  await touch()\n")
    text = text.replace("c.showExecution.value = true", "c.toggleExecution()")
    # The new scheduler aborts only a real pending read. Keep one pending
    # for the two original abort assertions during reconnect and teardown.
    text = text.replace("  flush()\n  event.connected()", "  holdRead(); flush()\n  event.connected()", 1)
    text = text.replace("  event.schedule(true)\n  flush()", "  holdRead(); event.schedule(true)\n  flush()")
    # From FE2 the viewport frame and fit are owned by the signal listener.
    # They must finish before the runtime cancels the outstanding HTTP read.
    cleanup = (
        "    ['frame'],\n    ['fitViewport'],\n    ['abort'],\n    ['clear', 2],"
        if navigation
        else "    ['abort'],\n    ['clear', 2],\n    ['frame'],\n    ['fitViewport'],"
    )
    text = text.replace(
        "    ['frame'],\n    ['fitViewport'],\n    ['cancelPendingReads'],\n    ['abort'],",
        cleanup,
    ).replace("    ['cancelPagination'],", "    ['cancelPendingReads'], ['cancelPagination'],")
    if online:
        text = text.replace("intervals.size], [4, 1, 1]", "intervals.size], [5, 1, 1]")
    if scan:
        # The scan timer now belongs to useCatalogScan. Its own disposal
        # and the still-mounted completion text are checked in refresh-visibility.
        text = text.replace("    ['clear', 17],", "")
    return text.replace("    ['close'],\n    ['clear', 2],", "    ['close'],\n")


def session_modules(source: Path):
    """Adapt only modules already moved at the selected FE4 snapshot."""
    changes = []
    for name in (
        "sessionCatalogStore",
        "sessionListStore",
        "sessionSearch",
        "sessionMessageTimes",
        "preferencesStore",
        "sessionReorderStore",
    ):
        new = f"features/catalog/{name}.ts"
        if (source / new).is_file():
            changes.append((f"/src/workspace/{name}.ts", f"/src/{new}"))
    for old, new in (
        ("workspace/sessionManagementStore.ts", "features/lifecycle/useSessionManagement.ts"),
        ("rowDrag.ts", "shared/browser/rowDrag.ts"),
        ("sessionSelection.ts", "domain/sessionSelection.ts"),
        ("workspace/DirectoryBrowser.vue", "features/directories/DirectoryBrowser.vue"),
        ("DeleteCheck.vue", "features/lifecycle/DeleteCheck.vue"),
        ("WorkspaceDialog.vue", "features/lifecycle/WorkspaceDialog.vue"),
        ("LifecycleDialog.vue", "features/lifecycle/LifecycleDialog.vue"),
    ):
        if (source / new).is_file():
            changes.append(
                (f"'{old}'", f"'{new}'") if old.endswith(".vue") else (f"/src/{old}", f"/src/{new}")
            )
            if old in {"WorkspaceDialog.vue", "LifecycleDialog.vue"}:
                # The backdrop test appends .vue to the component name.
                changes.append((f"'{old[:-4]}'", f"'{new[:-4]}'"))

    # Supply exactly the same classifiers that SessionWorkspace now injects.
    # Keep the entire import and binding on the original fixture source line.
    for method, module, parameters, arguments in (
        ("useScopedPreferences", "preferencesStore", "port", "port, policy.catalogFailure"),
        ("useSessionSearch", "sessionSearch", "rows,q,a,s", "rows,q,a,{...s,classify:policy.catalogFailure}"),
        (
            "useSessionMessageTimes",
            "sessionMessageTimes",
            "rows,a,m,s",
            "rows,a,m,{...s,retryDelay:policy.messageTimeRetryDelay}",
        ),
    ):
        specifier = f"await import('/src/features/catalog/{module}.ts')"
        changes.append(
            (
                f"const {{ {method} }} = {specifier}",
                f"const {{ {method}: makeStore }} = {specifier}; "
                "const policy = await import('/src/workspace/readFailure.ts'); "
                f"const {method} = ({parameters}) => makeStore({arguments})",
            )
        )
    return changes


def composer_modules(src: Path, text: str) -> str:
    """Redirect only the private mounts. Preserve the historical test line numbers."""
    if (src / "features/composer/ComposerInput.vue").exists():
        text = text.replace("ComposerInput.vue", "features/composer/ComposerInput.vue").replace(
            "/src/composerHistory.ts", "/src/features/composer/composerHistory.ts"
        )
        text = text.replace(
            "const { usePromptLibrary } = await import('/src/promptLibrary.ts')",
            "const { usePromptLibrary } = await import('/src/application/queries/promptLibrary.ts'); "
            "const { promptPort } = await import('/src/adapters/v2/prompts.ts')",
        ).replace("usePromptLibrary('/api/v2/prompts',", "usePromptLibrary(promptPort,")
    if (src / "features/composer/draftsStore.ts").exists():
        text = text.replace("/src/workspace/draftsStore.ts", "/src/features/composer/draftsStore.ts")
    # The original mounts name their SessionRef before creating the draft.
    # Adapt only those calls, leaving each intermediate observation in place.
    store = src / "features/composer/draftsStore.ts"
    if ".updateDraft(" in text and store.is_file() and "function updateAttachments(" in store.read_text():
        for fields, scope in (
            ("'a', 'epoch', 't'", "ref"),
            ("'a', 'new', 't'", "next"),
            ("s.target, s.epoch, s.threadId", "s"),
            ("'sample', 'prior', 'deleted'", "{ ...sample, epoch: 'prior' }"),
            ("'sample', 'next', 'deleted'", "sample"),
            ("'sample', 'next', 'sibling'", "{ ...sample, threadId: 'sibling' }"),
            ("'other', 'next', 'deleted'", "other"),
        ):
            text = text.replace(f".updateDraft({fields},", f".updateDraft({scope},")
        for old, new in (
            (
                "drafts.updateImages('a', 'new', 't', ['合成'])",
                "drafts.updateAttachments(next, ['合成'], [])",
            ),
            (
                "drafts.updateFiles('a', 'new', 't',",
                "drafts.updateAttachments(next, drafts.attachments(next),",
            ),
            (
                "d.updateImages('sample', 'next', 'deleted', ['合成图像'])",
                "d.updateAttachments(sample, ['合成图像'], [])",
            ),
            (
                "d.updateFiles('sample', 'next', 'deleted',",
                "d.updateAttachments(sample, d.attachments(sample),",
            ),
        ):
            text = text.replace(old, new)
    if (src / "features/composer/useAttachments.ts").exists():
        for old, new in (
            ("'AttachmentPreview.vue'", "'shared/ui/AttachmentPreview.vue'"),
            ("'ImageViewer.vue'", "'shared/ui/ImageViewer.vue'"),
            ("/src/workspace/projectFileUpload.ts", "/src/features/composer/projectFileUpload.ts"),
            ("/src/workspace/prepareAttachments.ts", "/src/features/composer/prepareAttachments.ts"),
            ("/src/composerClipboard.ts", "/src/features/composer/composerClipboard.ts"),
        ):
            text = text.replace(old, new)
    if (src / "application/commands/index.ts").exists():
        for module in ("operationJournal", "receiptChecks", "commandStore"):
            text = text.replace(f"/src/workspace/{module}.ts", "/src/application/commands/index.ts")
        text = text.replace("workspace/OperationHistoryPanel", "features/operations/OperationHistoryPanel")
    if (src / "features/operations/outgoingMessages.ts").exists():
        text = text.replace("/src/workspace/outgoingMessages.ts", "/src/features/operations/index.ts")
    if (src / "features/operations/interruptShortcut.ts").exists():
        text = text.replace("/src/interruptShortcut.ts", "/src/features/operations/index.ts")
    return text


def project_upload_ports(text: str) -> str:
    """Translate frozen H101 fixtures only. Preserve source lines and all original assertions."""
    changes = (
        (
            ".uploadProjectFile(ref, file, controller.signal,",
            ".uploadProjectFile(ref, file, 'a'.repeat(64), controller.signal,",
        ),
        (
            "return r.fulfill({ status: 201, json: { name, size: 24 } })",
            "assert.equal(headers['x-rc-project-directory-version'], 'a'.repeat(64)); "
            "return r.fulfill({ status: 201, json: { name, size: 24, projectDirectoryVersion: 'a'.repeat(64) } })",
        ),
        (
            "this.response = { name: this.file.name, size: this.file.size }",
            "this.response = { name: this.file.name, size: this.file.size, "
            "projectDirectoryVersion: this.headers['X-RC-Project-Directory-Version'] }",
        ),
        # Invalid name, size and HTTP status must fail on their own, with a valid version.
        (
            "return r.fulfill({ status, json })",
            "return r.fulfill({ status, json: status >= 400 ? json : { ...json, projectDirectoryVersion: 'a'.repeat(64) } })",
        ),
        # The controller now consumes the originally selected directory plus a per-file read.
        (
            "const allowed = Vue.ref(true)",
            "const allowed = Vue.ref(true), original = { cwd: '/fixture/source', version: 'a'.repeat(64) }; "
            "let directory = original",
        ),
        (
            "(ref, file, signal, progress) =>",
            "{ readProjectDirectory: async () => directory, uploadProjectFile: (ref, file, version, signal, progress) =>",
        ),
        (
            "new Promise((resolve, reject) => records.push({ ref, file, signal, progress, resolve, reject })),",
            "new Promise((resolve, reject) => records.push({ ref, file, signal, progress, resolve, reject })) }, "
            "() => directory, () => false,",
        ),
        ("        cwd: '/fixture/source',", "        directory: original,"),
        ("panel.confirm('/fixture/source')", "panel.confirm()"),
        (
            "panel.confirm(path)",
            "directory = path && { ...original, cwd: path }; panel.confirm(); directory = original",
        ),
        (
            "    log.push([records.length, clicks,",
            "    await Vue.nextTick(); log.push([records.length, clicks,",
        ),
        ("    records.at(-1).reject(null)", "    await Vue.nextTick(); records.at(-1).reject(null)"),
        ("    app.unmount()", "    await Vue.nextTick(); app.unmount()"),
    )
    # The progress row starts at preflight. Wait for actual XHR dispatch before driving it.
    dispatch = (
        ("await panel.getByText('1/3 · 第一项.bin').waitFor()", 1),
        ("await panel.getByText('2/3 · 第二项.bin').waitFor()", 2),
        ("await panel.getByText('第二项.bin').waitFor()", 3),
        ("await p.locator('.project-upload-progress').waitFor()", 1),
        ("await panel.waitFor()", 1),
    )
    changes += tuple(
        (wait, wait + f"; await p.waitForFunction(() => window.records.length === {count})")
        for wait, count in dispatch
    )
    for old, new in changes:
        if text.count(old) != 1:
            raise ValueError("Review project upload version fixture " + old)
        text = text.replace(old, new)
    return text


def source_modules(source: Path, text: str) -> str:
    """Keep historical imports and line numbers intact outside this private replay."""
    if (source / "adapters/v2/operations.ts").is_file():
        for method in ("submitOperation", "reviewOperation"):
            prefix = f"{{ {method} }} = await import("
            text = text.replace(
                prefix + "'/src/adapters/apiV2.ts')", prefix + "'/src/adapters/v2/operations.ts')"
            )
    for original, replacement in (
        ("api.ts", "adapters/http/client.ts"),
        ("adapters/apiV2.ts", "adapters/v2/workspace.ts"),
        ("workspace/readFailure.ts", "shared/readFailure.ts"),
        ("types.ts", "adapters/v2/sessions.ts"),
    ):
        if not (source / original).is_file() and (source / replacement).is_file():
            text = text.replace(f"/src/{original}", f"/src/{replacement}")
    return text


def session_row_setup(source: Path) -> str:
    """A standalone row has no enclosing list to supply the drag lifetime."""
    row = (source / "SessionRow.vue").read_text()
    if "dragSignal" not in row:
        return ""
    if row.count("dragSignal: () => AbortSignal") != 1 or row.count("props.dragSignal()") != 1:
        raise ValueError("Review the SessionRow drag lifetime")
    # Keep explicit callbacks and the component's own unmount signal. Do not
    # synthesize pointer events or substitute any drag implementation.
    return """
        if (path === "SessionRow.vue" && !("dragSignal" in props)) {
            const drag = new AbortController();
            props.dragSignal = () => drag.signal;
        }
    """


# Frozen FE13 labs must reproduce the exact setup of their original mounts.
EARLY_FIXTURES = "0e6ca7b69c6101af603961849713b662a3675b21c588820362c52f8c6b58b198"
PREVIEWLESS_FIXTURES = "be54c66ca0e9d3d62430feb61c69ceb15beb2c2d4f8c7ee571d30276161523de"


def fixture_ports(frontend: Path) -> dict[str, bool]:
    """Select ports without importing code from the candidate."""
    if not (frontend.parent / "fe13-source.json").is_file():
        return {}
    generator = frontend.parent / "scripts/frontend_acceptance/fixtures.py"
    content = generator.read_bytes()
    digest = sha256(content).hexdigest()
    if digest == EARLY_FIXTURES:
        return {}
    if digest == PREVIEWLESS_FIXTURES:
        return {"drag_lifetime": True}
    if content != Path(__file__).read_bytes():
        raise ValueError("Review historical workspace adapter")
    return {"drag_lifetime": True, "interaction_preview": True}


def adapt(tests: Path, *, original_reviews=False, drag_lifetime=False, interaction_preview=False):
    changes = {}
    # Older isolated mounts lack the stage order supplied by the workspace.
    harness = tests / "harness.mjs"
    entry = "window.props=Vue.reactive(props)"
    content = harness.read_text()
    # Firefox and WebKit reject Chrome's permission names before newPage().
    # Clipboard cases supply their own success and denial implementations.
    permissions = "permissions: ['clipboard-read', 'clipboard-write'],"
    if content.count(permissions) != 1:
        raise ValueError("Review harness clipboard permissions")
    content = content.replace(
        permissions,
        "permissions: browser.browserType().name() === 'chromium' ? ['clipboard-read', 'clipboard-write'] : [],",
    )
    setup = """
        if (path.endsWith("ComposerStatus.vue")) props.buttons ??= ["plan","terminal","planMode"];
        if (path.endsWith("TaskProgress.vue")) props.stageSort ??= {value:"reverse"};
        if (path.endsWith("TaskPlan.vue")) {
            props.sort ??= {value:"reverse"};
            const actions = (await import("/src/workspace/PlanActions.vue")).default;
            slots.default = args => Vue.h(actions, {
                ...args, thread: window.props.thread, writable: true, busy: window.props.busy,
                scope: { target:"fixture", epoch:"current", threadId:"fixture" },
                environment:"fixture", onGoal: value => window.calls.push(["goal", value])
            });
        }
    """
    # Three historical tests mount the workspace with their own partial adapter.
    # Bind missing production ports in the isolated mount only. Keep any fixture
    # override and leave all original test code and assertion locations intact.
    for name, module in (
        ("recovery", "http/recovery"),
        ("appearance", "v2/appearance"),
        ("updates", "v2/updates"),
        ("reading", "v2/reading"),
    ):
        source = f"src/adapters/{module}.ts"
        if (tests.parent / "run/frontend" / source).is_file():
            setup += (
                'if (path === "workspace/SessionWorkspace.vue" && props.adapter) '
                f'props.adapter.{name} ??= (await import("/{source}")).{name}Port;'
            )
    updates = (tests.parent / "run/frontend/src/features/settings/UpdatePolicy.vue").exists()
    notify = (tests.parent / "run/frontend/src/features/settings/NotificationPanel.vue").exists()
    if notify:
        setup += (
            'if (path === "workspace/SessionWorkspace.vue" && props.adapter) '
            'props.adapter.notifications ??= (await import("/src/adapters/v2/notifications.ts")).notificationPort;'
            'if (path === "features/settings/NotificationPanel.vue") '
            'props.port ??= (await import("/src/adapters/v2/notifications.ts")).notificationPort;'
        )
    source = tests.parent / "run/frontend/src"
    if drag_lifetime:
        setup += session_row_setup(source)
    workspace = source / "adapters/v2/workspace.ts"
    if workspace.is_file():
        # Older cache probes inject a partial adapter. SFC setup now binds
        # methods even when the fixture deliberately has no online targets.
        # Keep every explicit override and supply only the missing ports.
        setup += """
            if (path === "workspace/SessionWorkspace.vue" && props.adapter) {
                const { ApiV2Adapter } = await import("/src/adapters/v2/workspace.ts");
                const source = new ApiV2Adapter();
                for (const name of ["searchHistory", "readMessageTime", "readResumeEndpoint",
                    "readCreationModels", "readDirectories", "createDirectory", "browseDirectories",
                    "readInteractions", "readPendingIndex", "readModels", "readProfiles"])
                    props.adapter[name] ??= source[name].bind(source);
        """
        # FE13 added a read-only preview port. Older adapters do not expose it.
        if interaction_preview and "readInteractionPreview" in workspace.read_text():
            setup += """
                if (typeof source.readInteractionPreview === "function")
                    props.adapter.readInteractionPreview ??= source.readInteractionPreview.bind(source);
            """
        setup += "} "
    setup += management_fixtures.setup(source)
    content = management_fixtures.adapt(source, harness, content)
    # A shared historical helper also mounts TaskPlan. Translate the SFC
    # before the dynamic import so helper and test files retain all line numbers.
    if (tests.parent / "run/frontend/src/features/tasks/TaskPlan.vue").is_file():
        content = content.replace(
            "window.mountedApp?.unmount()",
            "window.mountedApp?.unmount(); "
            'if (["workspace/TaskPlan.vue","workspace/PlanWindow.vue","workspace/TaskGoal.vue"].includes(path)) '
            'path = path.replace("workspace/", "features/tasks/")',
        )
    if (tests.parent / "run/frontend/src/adapters/v2/planTools.ts").is_file():
        # Mirror the app-level provider in the isolated historical mounts. A
        # direct TaskProgress mount also needs the real recovery observer.
        content = content.replace(
            "window.mountedApp?.unmount()",
            'window.mountedApp?.unmount(); if (["workspace/TaskProgress.vue","workspace/PlanActions.vue"].includes(path)) '
            'path = path.replace("workspace/", "features/tasks/"); '
            'if (["workspace/PlanToolSettings.vue","workspace/PlanRelease.vue"].includes(path)) '
            'path = path.replace("workspace/", "features/planTools/")',
        ).replace(
            "window.mountedApp.mount(",
            "if (['features/tasks/', 'features/planTools/', 'workspace/Session', 'EnvironmentConnection']"
            ".some(prefix => path.startsWith(prefix))) "
            "window.mountedApp.provide((await import('/src/ports/planTools.ts')).planToolsKey, "
            "(await import('/src/adapters/v2/planTools.ts')).planToolsPort); window.mountedApp.mount(",
        )
        setup = setup.replace("/src/workspace/PlanActions.vue", "/src/features/tasks/PlanActions.vue")
        setup += (
            'if (path.endsWith("TaskProgress.vue")) props.adapter.recovery ??= '
            '(await import("/src/adapters/http/recovery.ts")).recoveryPort;'
        )
    # A mounted FE11 PlanActions receives SessionDetails from TaskProgress.
    # These direct component probes have no parent to supply it.
    session = source / "domain/session.ts"
    if session.is_file() and "planReportId?" in session.read_text():
        setup = setup.replace(
            "...args, thread: window.props.thread,",
            "...args, thread: window.props.thread, data: window.props.data,",
        )
        setup += 'if (path.endsWith("PlanActions.vue")) props.data ??= { thread: props.thread };'
    if (tests.parent / "run/frontend/src/features/models/index.ts").is_file():
        content = content.replace(
            "window.mountedApp?.unmount()",
            'window.mountedApp?.unmount(); if (["ModelPermissionsDialog.vue","SessionStatusBar.vue"].includes(path)) '
            'path = "features/models/" + path',
        ).replace(
            "window.mountedApp.mount(",
            "if (path === 'features/models/ModelPermissionsDialog.vue') "
            "window.mountedApp.provide((await import('/src/ports/models.ts')).standaloneCatalogKey, "
            "(await import('/src/adapters/v2/modelCatalogs.ts')).standaloneCatalogs); window.mountedApp.mount(",
        )
    quota_feature = (tests.parent / "run/frontend/src/features/usage/index.ts").is_file()
    if quota_feature:
        content = content.replace(
            "window.mountedApp?.unmount()",
            'window.mountedApp?.unmount(); if (["QuotaDetailsDialog.vue","QuotaResetStatus.vue"].includes(path)) '
            'path = "features/usage/" + path',
        )
    task_mode = (tests.parent / "run/frontend/src/application/commands/usePlanMode.ts").is_file()
    shared = (source / "shared/ui/WorkspacePanel.vue").exists()
    if shared:
        content = content.replace("./src/theme.css", "./src/shared/styles/theme.css")
    session_changes = session_modules(source)
    terminal = (source / "adapters/terminal/index.ts").exists()
    if terminal:
        setup += """
            if (path === "workspace/SessionWorkspace.vue")
                props.terminalPort ??= (await import("/src/adapters/terminal/index.ts")).terminalPort;
        """
    if (source / "features/directories/useDirectoryTree.ts").is_file():
        setup += """
            if (path.endsWith("DirectoryBrowser.vue") || path.endsWith("WorkspaceDialog.vue")) {
                (props.scoped ?? props).notSent ??= (await import("/src/api.ts")).definitelyNotSent;
            }
        """
    harness.write_text(source_modules(source, content.replace(entry, " ".join(setup.split()) + entry)))
    scoped_deployment = (tests.parent / "run/frontend/src/ports/deployment.ts").exists()
    http_adapter = (tests.parent / "run/frontend/src/adapters/http/readSlots.ts").exists()
    recovery = (tests.parent / "run/frontend/src/application/runtime/useWorkspaceRecovery.ts").exists()
    realtime = (tests.parent / "run/frontend/src/adapters/events/transcript.ts").exists()
    navigation = (tests.parent / "run/frontend/src/features/navigation/index.ts").exists()
    reading = (source / "ports/reading.ts").is_file()
    helper = tests.parent / "tools/catalog-startup.mjs"
    shutil.copyfile(Path(__file__).with_name(helper.name), helper)
    for path in sorted(
        [
            *tests.rglob("*.test.mjs"),
            *tests.glob("connection-fixture.mjs"),
            *tests.glob("refresh-plan-progress.mjs"),
            *tests.glob("terminal-fixture.mjs"),
        ]
    ):
        original = path.read_text()
        text = revise(tests, path, original, original_reviews=original_reviews)
        if quota_feature:
            text = text.replace("/src/workspace/usageStore.ts", "/src/features/usage/index.ts")
        if task_mode:
            text = text.replace("/src/workspace/planMode.ts", "/src/application/commands/usePlanMode.ts")
        src = tests.parent / "run/frontend/src"
        if path.name == "decisions-validity.test.mjs" and (src / "adapters/v2/interactions.ts").exists():
            text = text.replace("import('/src/types.ts')", "import('/src/adapters/v2/interactions.ts')")
        if (src / "features/interactions/InteractionDock.vue").exists():
            for name in ("PendingCard", "InteractionPanel", "InteractionDock", "workspace/InteractionCenter"):
                local = "features/interactions/" + name.split("/")[-1] + ".vue"
                text = text.replace(f"'{name}.vue'", f"'{local}'")
                text = text.replace(f"'/src/{name}.vue'", f"'/src/{local}'")
        if (src / "features/interactions/approvals/ApprovalSection.vue").exists():
            for old, new in (
                ("/src/interactionTone.ts", "/src/features/interactions/approvals/interactionTone.ts"),
                (
                    "/src/approvalPresentation.ts",
                    "/src/features/interactions/approvals/approvalPresentation.ts",
                ),
                ("/src/interactionFocus.ts", "/src/features/interactions/interactionFocus.ts"),
                ("'InteractionOptions.vue'", "'features/interactions/InteractionOptions.vue'"),
            ):
                text = text.replace(old, new)
        if (src / "features/interactions/useSessionInteractions.ts").exists():
            for old, new in (
                ("/src/interactionWindows.ts", "/src/domain/interactionWindows.ts"),
                (
                    "/src/workspace/sessionInteractionStore.ts",
                    "/src/features/interactions/useSessionInteractions.ts",
                ),
                (
                    "/src/workspace/interactionSnapshotReads.ts",
                    "/src/application/interactions/snapshotReads.ts",
                ),
            ):
                text = text.replace(old, new)

        text = management_fixtures.adapt(source, path, text)
        engine = os.environ.get("PLAYWRIGHT_BROWSER")
        if path.name == "proof-mid-prompts.test.mjs":
            # rowDrag coalesces neighboring layout changes in an animation frame.
            move = "await p.mouse.move(end.x + 10, end.y + 10)"
            if text.count(move) != 1:
                raise ValueError("Review prompt drag example")
            text = text.replace(move, move + "; await tick(p)")
            if engine == "webkit":
                wheel = "await p.mouse.wheel(0, 160)"
                if text.count(wheel) != 1:
                    raise ValueError("Review prompt scrolling example")
                text = text.replace(
                    wheel,
                    "await list.evaluate(el=>el.addEventListener('scrollend',"
                    "()=>window.rcPromptScrollEnd=true,{once:true}));"
                    + wheel
                    + ";await p.waitForFunction(()=>window.rcPromptScrollEnd);await tick(p)",
                )
        if path.name == "composer-prompts.test.mjs" and engine == "webkit":
            # Some WebKit builds lack a native handle. Keep the real drag. Only
            # report a limitation if a blank document fails it too. The separate
            # composer-editor test exercises denied reads on all engines.
            native = (
                "test('the prompt textarea resizes vertically within the dialog "
                "and a denied read can be retried', () =>"
            )
            measured = "const [, actual] = await geometry()"
            if text.count(native) != 1 or text.count(measured) != 1:
                raise ValueError("Review native prompt resize example")
            helper = tests.parent / "tools/native-resize.mjs"
            shutil.copyfile(Path(__file__).with_name(helper.name), helper)
            text = text.replace(native, native.replace("() =>", "(t) =>")).replace(
                measured,
                measured + "; if (height === actual && !(await (await import('../tools/native-resize.mjs'))"
                ".nativeResize(p))) return t.skip('No native textarea resize in an unstyled control document')",
            )
        if path.name == "refresh-plan-switch.test.mjs" and engine == "firefox":
            start = "test('浮窗缺少当前会话控制时隐藏开关，模式未定或连接只读时保留明确状态', async (t) => {"
            if text.count(start) != 1:
                raise ValueError("Review task swipe fixture")
            before, after = text.split(start)
            text = (
                before
                + start
                + after.replace("await component(t)", "await component(t, { hasTouch: true })", 1)
            )
        if path.name == "review-plan-dismiss.test.mjs" and engine in ("webkit", "firefox"):
            # Preserve the exact requestfailed check and source line on each engine.
            if text.count("'net::ERR_ABORTED'") != 2:
                raise ValueError("Review plan request cancellation fixture")
            reason = "NS_BINDING_ABORTED" if engine == "firefox" else "Load request cancelled"
            text = text.replace("'net::ERR_ABORTED'", repr(reason))
            helper = tests.parent / "tools/held-pointer.mjs"
            shutil.copyfile(Path(__file__).with_name(helper.name), helper)
        if (
            path.name == "reading-motion.test.mjs"
            and (source / "application/runtime/useWorkspaceRecovery.ts").is_file()
        ):
            # SessionWorkspace now owns both listeners. Mount its production
            # observer with the same positions port and an unmount signal.
            # Preserve the original event dispatch, counts and line numbers.
            reader = "const { useTranscriptReader } = await import('/src/workspace/transcriptStore.ts')"
            mount = "window.reader = r\n"
            if text.count(reader) != 2 or text.count(mount) != 1:
                raise ValueError("Review read recovery fixture")
            text = text.replace(
                reader,
                reader
                + "; const { useWorkspaceRecovery } = await import('/src/application/runtime/useWorkspaceRecovery.ts')"
                + "; const { recoveryPort } = await import('/src/adapters/http/recovery.ts')",
                1,
            ).replace(
                mount,
                "const lifetime = new AbortController(); window.Vue.onBeforeUnmount(() => lifetime.abort()); "
                "useWorkspaceRecovery(recoveryPort, {}).observe(lifetime.signal, positions.retry); " + mount,
            )
        if path.name == "reading-motion.test.mjs" and engine == "firefox":
            # Only the intent test constructs a TouchEvent. Firefox exposes
            # that constructor in a touch context. Keep all native events.
            scenario = "test('intent comes from container wheel"
            if text.count(scenario) != 1:
                raise ValueError("Review touch intent fixture")
            before, after = text.split(scenario)
            before = before.replace("timeline(t, count = 30)", "timeline(t, count = 30, hasTouch = false)")
            before = before.replace("await component(t)", "await component(t, { hasTouch })", 1)
            text = before + scenario + after.replace("await timeline(t)", "await timeline(t, 30, true)", 1)
        if path.name == "proof-mid-motion.test.mjs":
            if engine == "firefox":
                # Firefox has a fractional native maximum. The integer height
                # difference can be off by a pixel even after End has settled.
                text = text.replace("el.scrollHeight - el.clientHeight,", "el.scrollTopMax,", 1)
            if engine == "webkit":
                # Let the real wheel finish before measuring secondary pointer
                # presses. Momentum must not change the value being compared.
                wheel = "await p.mouse.wheel(0, -400)"
                if text.count(wheel) != 1:
                    raise ValueError("Review seek wheel fixture")
                text = text.replace(
                    wheel,
                    "await chat.evaluate(el=>el.addEventListener('scrollend',"
                    "()=>window.rcWheelEnd=true,{once:true}));"
                    + wheel
                    + ";await p.waitForFunction(()=>window.rcWheelEnd);await tick(p)",
                )
        if path.name in {"operation-reconcile.test.mjs", "proof-early-batch.test.mjs"}:
            # These old single-batch fixtures used the wire ID as a map key.
            # Resolve the sole matching receipt and keep every original
            # assertion on its native ID, ordered manifest and authorization.
            def scoped_key(match):
                store, method, batch = match.groups()
                return (
                    f"{store}.{method}((() => {{const rows = [...{store}.batches.value]"
                    f".filter(([, r]) => r.batch.batchId === '{batch}');"
                    "if (rows.length !== 1) throw Error('Expected one original batch');"
                    "return rows[0][0]})())"
                )

            text, count = re.subn(
                r"(historyStore|store)\.(batches\.value\.get|checkBatch)\('(batch|b)'\)",
                scoped_key,
                text,
            )
            if count != (8 if path.name == "operation-reconcile.test.mjs" else 3):
                raise ValueError("Review scoped batch lookup")
        if path.name == "review-order-transitions.test.mjs":
            # The slot can be present a frame before order is painted.
            wait = "await slot.waitFor()"
            leave = "await p.mouse.move(p.viewportSize().width - 40, 300)"
            if text.count(wait) != 1 or text.count(leave) != 1:
                raise ValueError("Review row drag slot wait")
            # rowDrag schedules subsequent placements on the next animation
            # frame. Let it render before measuring, regardless of the value.
            text = text.replace(leave, leave + "; await tick(p)")
            text = text.replace(
                wait,
                wait + "; await p.waitForFunction(() => "
                "document.querySelector('.session-dragging[data-drag-slot]')?.style.order === '1')",
            )
            if engine in ("webkit", "firefox"):
                original_driver = "await p.context().newCDPSession(p)"
                if text.count(original_driver) != 1:
                    raise ValueError("Review held pointer driver")
                helper = tests.parent / "tools/held-pointer.mjs"
                shutil.copyfile(Path(__file__).with_name(helper.name), helper)
                text = text.replace(
                    original_driver, "await (await import('../../tools/held-pointer.mjs')).heldPointer(p)"
                )
        if path.name == "uploads-project.test.mjs":
            port = src / "ports/projectFiles.ts"
            if port.is_file() and "projectDirectoryVersion" in port.read_text():
                text = project_upload_ports(text)
            # WebKit's intercepted XHR can omit the File body. For this wire
            # check use the fixture's actual loopback HTTP receiver in all engines.
            receiver_changes = [
                (
                    "page: p, open, input, versions, commandWrites",
                    "page: p, open, input, versions, commandWrites, assetServer",
                ),
                ("const received = []", "const received = [], bodies = []"),
                (
                    "await p.route('**/project-files?*', (r) => {\n      const q = r.request(),",
                    "await p.route('**/project-files?*', r => r.continue()); assetServer.serveApi((r) => {\n      const q = r.request(),",
                ),
                ("received.push([", "bodies.push(q.postDataBuffer()); received.push(["),
                # Keep Playwright's file chooser interception enabled during
                # all eleven attempts. Gecko can miss a new chooser between
                # disabling and re-enabling the per-click event subscription.
                ("let count = 0", "let count = 0, choices = 0; p.on('filechooser', () => choices++)"),
            ]
            for old, new in receiver_changes:
                if text.count(old) != 1:
                    raise ValueError("Review project upload receiver " + old)
                text = text.replace(old, new)
        if path.name == "uploads-history.test.mjs" and engine == "firefox":
            # Avoid subtracting two rounded coordinates far below the fold.
            old = "const box = await loading.boundingBox()"
            if text.count(old) != 1:
                raise ValueError("Review offscreen placeholder dimensions")
            text = text.replace(
                old, "const box = await loading.evaluate(el => el.getBoundingClientRect().toJSON())"
            )
        if engine == "firefox":
            # Repeated touch or click selections have the same interception
            # race as the upload loop. Retain one listener for the fixture page
            # after its first picker, while still awaiting each actual event.
            text = text.replace(
                "p.waitForEvent('filechooser')",
                "(p.listenerCount('filechooser') ? p : p.on('filechooser', () => {})).waitForEvent('filechooser')",
            )
            # Gecko ignores clipboardData in synthetic paste events. Keep
            # native Ctrl+V, undo, and real DataTransfer contents unchanged.
            events = {
                "proof-mid-editor": "clipboardData: data, cancelable: true, bubbles: true",
                "proof-mid-image-paths": "clipboardData: data, cancelable: true, bubbles: true",
                "proof-mid-attachment-scope": "clipboardData: data, bubbles: true, cancelable: true",
                "uploads-project": "clipboardData: data, bubbles: true, cancelable: true",
                "uploads-attachments": "clipboardData, bubbles: true, cancelable: true",
            }
            if opts := events.get(path.name.removesuffix(".test.mjs")):
                event = "new ClipboardEvent('paste', { " + opts + " })"
                value = "data" if "clipboardData:" in opts else "clipboardData"
                if text.count(event) != 1:
                    raise ValueError("Review synthetic paste in " + path.name)
                text = text.replace(
                    event, f"Object.defineProperty({event}, 'clipboardData', {{ value: {value} }})"
                )
        if path.name == "refresh-menu-frame.test.mjs" and engine == "firefox":
            # Gecko quantizes dynamic viewport lengths to layout units. Use
            # an independent CSS ruler in this engine, retaining both 0.01px
            # limits and all five viewport sizes from the baseline.
            reference = "const grid = css('.all-actions .menu-grid')"
            if text.count(reference) != 1:
                raise ValueError("Review menu viewport measurements")
            text = text.replace(
                reference,
                reference + "; const ruler = document.createElement('div'); "
                "ruler.style.cssText='all:initial;position:fixed;display:grid;"
                "gap:clamp(4px,1dvh,9px);min-height:clamp(44px,6.6dvh,60px)';"
                "document.body.append(ruler);const measure=getComputedStyle(ruler);"
                "const unitGap=parseFloat(measure.gap),unitButton=parseFloat(measure.minHeight);ruler.remove()",
            ).replace("gap: parseFloat(grid.gap)", "unitGap,unitButton,gap: parseFloat(grid.gap)")
            text = text.replace("Math.min(9, Math.max(4, height * 0.01))", "metrics.unitGap")
            text = text.replace("Math.min(60, Math.max(44, height * 0.066))", "metrics.unitButton")
        if path.name == "usage-models.test.mjs":
            preflight = "controls.controlStatusOverride = { needsAttention: true }"
            if text.count(preflight) != 1:
                raise ValueError("Review permission command preflight")
            text = text.replace(
                preflight,
                "await (await import('../tools/settings_change.mjs')).changeOnApply("
                "p, applyProfile, controls, { needsAttention: true })",
            )
        if (
            path.name in ("proof-early-account.test.mjs", "proof-early-admin.test.mjs")
            and engine == "firefox"
        ):
            # Headless Gecko can expose an empty autocomplete IDL property even
            # though the input declares a valid token. Check the exact markup.
            field = "e.maxLength, e.autocomplete]"
            if text.count(field) != 1:
                raise ValueError("Review account autocomplete probe")
            text = text.replace(field, "e.maxLength, e.getAttribute('autocomplete')]")
        if path.name == "proof-early-admin.test.mjs" and engine == "firefox":
            # Read the selected control's options in the page itself, preserving
            # their order and exact contents without passing option handles.
            options = "action('guest').locator('option').allTextContents()"
            if text.count(options) != 1:
                raise ValueError("Review administrator options probe")
            text = text.replace(
                options, "action('guest').evaluate(el => Array.from(el.options, o => o.textContent))"
            )
        # Keep synthetic account secrets in the page. Browsers such as
        # WebKit also reject a second clipboard read outside the user gesture.
        account_clipboard = {
            "admin.test.mjs": "const trigger = button(page, '用户管理')",
            "profile.test.mjs": "await button(box, '复制恢复码').click()",
            "ticket.test.mjs": "await button(page, '复制恢复码').click()",
        }
        if setup := account_clipboard.get(path.name):
            if text.count(setup) != 1:
                raise ValueError("Review account clipboard probe")
            text = text.replace(
                setup,
                "await page.evaluate(() => { let last; Object.defineProperty(navigator,'clipboard',"
                "{configurable:true,value:{writeText:async value=>{last=value},readText:async()=>last}}) }); "
                + setup,
            )
        if path.name == "refresh-menu-drag.test.mjs" and engine == "webkit":
            # Pointer capture can deliver the preceding 3px move before
            # the full-pitch move. Wait for the real event, then check all
            # three exact transforms and focus with the original assertions.
            move = "await p.mouse.move(x, y + pitch)"
            if text.count(move) != 1:
                raise ValueError("Review captured menu drag")
            text = text.replace(
                move,
                move + "; await p.waitForFunction(() => [...document.querySelectorAll('.dragging')]"
                ".some(el => el.style.transform && el.style.transform !== 'translateY(3px)'))",
            )
        if path.name == "refresh-menu-frame.test.mjs" and engine in ("webkit", "firefox"):
            # The isolated non-Chromium contexts cannot grant clipboard-read.
            # Keep the actual copy click and check the last value written on
            # this page, without reading from the machine's clipboard.
            copy = "await button(upper, '复制会话 ID').click()"
            if text.count(copy) != 1:
                raise ValueError("Review session menu clipboard probe")
            text = text.replace(
                copy,
                "await p.evaluate(() => { let last; Object.defineProperty(navigator,'clipboard',"
                "{configurable:true,value:{writeText:async value=>{last=value},readText:async()=>last}}) }); "
                + copy,
            )
        if path.name == "review-menu-keys.test.mjs" and engine == "webkit":
            # WebKit sends a compatibility mouse click after a real touch. Record
            # the trusted pointerdown on the exact same button, retaining the
            # click's isTrusted, target, detail and all keyboard assertions.
            setup = "window.activated = []"
            kind = "event.detail === 0 ? 'keyboard' : event.pointerType"
            if text.count(setup) != 1 or text.count(kind) != 1:
                raise ValueError("Review menu pointer observation")
            text = text.replace(
                setup,
                setup + "; let pointer; el.addEventListener('pointerdown', "
                "e => { if (e.isTrusted) pointer = e.pointerType }, { once: true })",
            ).replace(kind, "event.detail === 0 ? 'keyboard' : pointer")
        if path.name == "refresh-terminal-native.test.mjs" and engine == "chromium":
            # Touch can leave :active painted after tap() has returned. Check both
            # the toggle and its settled color once this press has been released.
            press = "await shift.tap()"
            if text.count(press) != 1:
                raise ValueError("Review terminal key release")
            text = text.replace(
                press,
                press + "; await p.waitForFunction(el => !el.matches(':active'), "
                "await shift.elementHandle()); await tick(p)",
            )
        if path.name == "probes-terminal.test.mjs" and engine == "firefox":
            # W23-352 specifies Chromium. During title selection Gecko sends
            # the trusted click to the dialog. Check that it stays open with
            # no input, then cancel explicitly before the reverse drag.
            start = "await prompt.locator('strong').hover()"
            finish = "// CHECK probe-terminal-drag-to-backdrop\n    await gone(prompt)"
            if text.count(start) != 1 or text.count(finish) != 1:
                raise ValueError("Review terminal drag targets")
            text = text.replace(
                start,
                start + "; await prompt.evaluate(el => el.addEventListener('click', "
                "e => { el.geckoDrop = e.isTrusted && e.target === el }, {once:true}))",
            ).replace(
                finish,
                "// CHECK probe-terminal-drag-to-backdrop\n    "
                "assert.ok(await prompt.evaluate(el => el.geckoDrop)); "
                "assert.ok(await prompt.isVisible()); assert.deepEqual(binary, []); "
                "await button(prompt, '取消').click(); await gone(prompt)",
            )
        if path.name == "terminal-events.test.mjs" and engine == "firefox":
            # Gecko constructs a DataTransfer even for clipboardData: null.
            # W23-336 needs the absent object, with all valid copies untouched.
            dispatch = "start.dispatchEvent(event)"
            if text.count(dispatch) != 1 or "clipboardData: kind === 'no-data' ? null" not in text:
                raise ValueError("Review terminal copy fixture")
            text = text.replace(
                dispatch,
                "if (kind === 'no-data') Object.defineProperty(event, 'clipboardData', {value:null}); "
                + dispatch,
            )
        if path.name == "terminal-fixture.mjs" and engine == "firefox":
            # Firefox discards DataTransfer from a constructed ClipboardEvent.
            # Give the isolated synthetic paste the same bytes as other engines.
            dispatch = "node.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }))"
            if text.count(dispatch) != 1:
                raise ValueError("Review terminal paste fixture")
            text = text.replace(
                dispatch,
                "const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }); "
                "Object.defineProperty(event, 'clipboardData', { value: clipboardData }); node.dispatchEvent(event)",
            )
        if path.name == "review-editor-keys.test.mjs" and os.environ.get("PLAYWRIGHT_BROWSER") in (
            "firefox",
            "webkit",
        ):
            old = "await fromProject('tests/workspace/touch.mjs')"
            if text.count(old) != 1:
                raise ValueError("Review menu drag driver")
            helper = tests.parent / "tools/pointer-gesture.mjs"
            shutil.copyfile(Path(__file__).with_name(helper.name), helper)
            text = text.replace(old, "await import('../../tools/pointer-gesture.mjs')")
        if updates:
            for old, new in (
                ("'UpdatePolicy.vue'", "'features/settings/UpdatePolicy.vue'"),
                ("'workspace/UpdateProgress.vue'", "'features/settings/UpdateProgress.vue'"),
                ("'workspace/WorkspaceTabs.vue'", "'shared/ui/WorkspaceTabs.vue'"),
                ("'ProjectFeedback.vue'", "'features/settings/ProjectFeedback.vue'"),
                ("'app/ConnectionTutorial.vue'", "'features/tutorial/ConnectionTutorial.vue'"),
                ("'app/TutorialCommand.vue'", "'features/tutorial/TutorialCommand.vue'"),
            ):
                text = text.replace(old, new)
            if path.name == "system-update-state.test.mjs":
                text = text.replace(
                    "const { useServiceUpdates } = await import('/src/workspace/serviceUpdates.ts')",
                    "const { updatesPort } = await import('/src/adapters/v2/updates.ts'); "
                    "const { useServiceUpdates } = await import('/src/features/settings/useServiceUpdates.ts')",
                ).replace(
                    "useServiceUpdates(() => allowed.value)",
                    "useServiceUpdates(updatesPort, () => allowed.value)",
                )
            if path.name == "system-assets.test.mjs":
                # Exercise the two new reload fences with the same callback.
                text = text.replace(
                    "'serviceUpdates',", "'serviceUpdates', 'installing', 'savingSettings',"
                ).replace(
                    "{ progressOpen: { value } }",
                    "{ progressOpen: { value }, active: { value: active === 'installing' } }",
                )
        if notify:
            text = text.replace("'NotificationPanel.vue'", "'features/settings/NotificationPanel.vue'")
            if path.name in {"probes-notices.test.mjs", "system-notify-links.test.mjs"}:
                # Deliver the delayed HTTP 200 even after cancellation, so the
                # original reverse-order assertions still exercise late replies.
                for before, key in (
                    ("const first = p.waitForResponse('**/notifications/open/' + earlier)", "earlier"),
                    ("const requested = viaNotice(p, earlier)", "earlier"),
                    ("const flight = viaNotice(p)", "ticket"),
                ):
                    uncancellable = (
                        "await p.evaluate(id=>{const read=window.fetch.bind(window);"
                        "window.fetch=(url,init)=>read(url,String(url).endsWith('/notifications/open/'+id)"
                        "?{...init,signal:undefined}:init)}, " + key + "); "
                    )
                    text = text.replace(before, uncancellable + before)
        text = composer_modules(tests.parent / "run/frontend/src", text)
        if terminal and path.name == "terminal-status.test.mjs":
            text = (
                text.replace(
                    "const { useTerminalReports } = await import('/src/workspace/terminalStatus.ts')",
                    "const { useTerminalReports } = await import('/src/application/queries/useTerminalReports.ts')",
                )
                .replace("/src/workspace/terminalStatus.ts", "/src/domain/terminalStatus.ts")
                .replace(
                    "const { prepareTerminal } = await import('/src/workspace/terminalSocket.ts')",
                    "const { prepare: prepareTerminal, inspect: inspectTerminal } = (await import('/src/adapters/terminal/index.ts')).terminalPort",
                )
                .replace("useTerminalReports(versions)", "useTerminalReports(versions, inspectTerminal)")
            )
        if shared:
            for old, new in (
                ("workspace/WorkspaceModal", "shared/ui/WorkspaceModal"),
                ("workspace/WorkspacePanel", "shared/ui/WorkspacePanel"),
                ("/src/dialogFocus.ts", "/src/shared/accessibility/dialogFocus.ts"),
                ("/src/backdropDismiss.ts", "/src/shared/browser/backdropDismiss.ts"),
                ("/src/documentTheme.ts", "/src/shared/browser/documentTheme.ts"),
                ("/src/workspace/appearanceStore.ts", "/src/features/settings/useWorkspaceAppearance.ts"),
            ):
                text = text.replace(old, new)
        if reading and path.name in ("reading-reader.test.mjs", "proof-mid-read-state.test.mjs"):
            # Inject the real port in direct mounts. Supply the required echoed
            # mark on PATCH without moving the original assertion locations.
            text = text.replace(
                "= readingPositions(",
                "= readingPositions((await import('/src/adapters/v2/reading.ts')).readingPort,",
            ).replace(
                "held.shift().fulfill({ json: { revision: 7 } })",
                "held.shift().fulfill({ json: { revision: 7, mark: (await written).postDataJSON().mark } })",
            )
        for old, new in session_changes:
            text = text.replace(old, new)
        if (tests.parent / "run/frontend/src/features/navigation/touchNavigation.ts").exists():
            text = (
                text.replace(
                    "/src/workspace/touchNavigation.ts", "/src/features/navigation/touchNavigation.ts"
                )
                .replace("/src/workspace/chatFullscreen.ts", "/src/features/navigation/chatFullscreen.ts")
                .replace("/src/workspace/openSessionHistory.ts", "/src/shared/browser/openSessionHistory.ts")
            )
        if navigation:
            text = text.replace("'ToolRail.vue'", "'features/navigation/ToolRail.vue'")
            for component in (
                "SessionMenuFrame",
                "SessionMenuEditor",
                "WorkspaceChatHeader",
                "WorkspaceListHeader",
                "WorkspaceListActions",
            ):
                text = text.replace(f"workspace/{component}", f"features/navigation/{component}")
        if (
            path.name == "system-storage.test.mjs"
            and (tests.parent / "run/frontend/src/ports/appearance.ts").exists()
        ):
            # Explicit port injection. Keep original assertion lines. The new PUT
            # reader requires a complete layout receipt, as returned by Python.
            text = (
                text.replace(
                    "window.state = useWorkspaceAppearance(",
                    "window.state = useWorkspaceAppearance(appearancePort,",
                )
                .replace(
                    "const { useWorkspaceAppearance } =",
                    "const {appearancePort} = await import('/src/adapters/v2/appearance.ts'); const { useWorkspaceAppearance } =",
                )
                .replace("resume(4, { theme: 'light', chatWidth: 85 })", "resume(4, records[3][1].settings)")
            )
        if recovery and path.name == "proof-late-sync.test.mjs":
            helper = "recovery-fixture.mjs"
            (tests / helper).write_bytes(Path(__file__).with_name(helper).read_bytes())
            text = recovery_callbacks(
                text,
                (source / "features/navigation/useWorkspaceNavigation.ts").is_file(),
                (source / "features/catalog/useCatalogScan.ts").is_file(),
                "addEventListener('online'"
                in (source / "application/runtime/useWorkspaceRecovery.ts").read_text(),
            )
        if recovery and path.name == "system-assets.test.mjs":
            text = text.replace(
                "await import('/src/workspace/assetRefresh.ts')",
                "await import('/src/application/runtime/useAssetRefresh.ts'); "
                "const { recoveryPort } = await import('/src/adapters/http/recovery.ts')",
            ).replace(
                "useAssetRefresh(() => !!window.busy)", "useAssetRefresh(() => !!window.busy, recoveryPort)"
            )
        if realtime:
            # Subscription downgrade needs an authorized target on both
            # handshakes. Removed and replaced targets have separate recovery tests.
            if path.name == "sync.test.mjs":
                text = text.replace(
                    "current.frame({ type: 'targets.changed', targets: {} })",
                    "current.frame({ type: 'targets.changed', targets: versions.targets })",
                )
            text = text.replace(
                "/src/workspace/workspaceSync.ts", "/src/application/realtime/workspaceSync.ts"
            )
            if "/src/liveTranscript.ts" in text:
                text = "".join(
                    line.replace(
                        "/src/liveTranscript.ts",
                        "/src/adapters/events/frames.ts"
                        if "nextLivePosition" in line or "parseLiveTranscript" in line
                        else "/src/domain/liveTranscript.ts",
                    )
                    for line in text.splitlines(keepends=True)
                )
        if scoped_deployment and path.name == "proof-early-startup.test.mjs":
            text = text.replace("mod.sshTerminalEnabled", "value.sshTerminal")
        if http_adapter and path.name == "sync-reads.test.mjs":
            # Preserve the calls and assertions, supply valid v2 session and login envelopes.
            text = text.replace("/src/workspace/readSlots.ts", "/src/adapters/http/readSlots.ts")
            # H079 uses /status. Adapt the isolated copy without shifting historical line references.
            text = text.replace("basePath + '/state'", "basePath + '/status'")
            # Both servers emit hyphenated UUIDs in error responses.
            text = text.replace(
                "const requestId = '0'.repeat(36)",
                "const requestId = '00000000-0000-4000-8000-000000000000'",
            )
            text = text.replace(
                "{ body: { loginVersion: 'v' } },\n      {},",
                "{ body: { loginVersion: 'v', authenticated: false } },\n      { body: { authenticated: true } },",
            )
        if http_adapter and path.name == "late-sync.test.mjs":
            # Supply the target envelope and Fetch headers. Reads now attach
            # their listener to the caller/device composite. Observe both
            # signals with the same counters, preserving every assertion.
            text = text.replace("ok: true,", "ok: true, headers: new Headers(),", 1)
            text = text.replace("return { value: mode }", "return { value: mode, items: [] }")
            text = text.replace("'invalid' : '{}'", """'invalid' : '{"items":[]}'""")
            text = (
                text.replace(
                    "const add = signal.addEventListener.bind(signal),",
                    "function observe(signal) { const add = signal.addEventListener.bind(signal),",
                )
                .replace(
                    "let before,",
                    "} observe(signal); const any = AbortSignal.any; AbortSignal.any = signals => { "
                    "const combined = any.call(AbortSignal, signals); "
                    "if (signals.includes(signal)) observe(combined); return combined }; let before,",
                    1,
                )
                .replace(
                    "report.push({ before, after:",
                    "AbortSignal.any = any; report.push({ before, after:",
                )
            )
        for old, new in UPDATES.get(path.name.removesuffix(".test.mjs"), []):
            if old not in text:
                raise ValueError(f"Review obsolete fixture override in {path.name}")
            text = text.replace(old, new)
        # PlanActions now distinguishes initial generation and subsequent updates.
        text = text.replace("'更新工作计划'", "/^(生成计划|更新计划)$/")
        text = text.replace("'设置任务目标'", "/^(创建或执行|创建目标)$/")
        text = text.replace("'查看任务目标'", "'创建或执行'")
        text = source_modules(source, text)
        if text != original:
            changes[str(path.relative_to(tests))] = [
                n
                for n, (before, after) in enumerate(
                    zip(original.splitlines(), text.splitlines(), strict=True), 1
                )
                if before != after
            ]
            path.write_text(text)
    return changes
