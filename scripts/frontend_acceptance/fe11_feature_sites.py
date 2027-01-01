"""Additional FE11 source and test anchors, never runtime verdicts."""

from fe11_locations import INDEPENDENT, independent_locations

# The frozen baseline retains its original index. For the current F review use
# one unambiguous implementation site in both the 1,442 and 166 item exports.
REFINED = {
    "F02-024": "src/adapters/http/client.ts#'X-RC-Device': expectedDevice",
    "F05-013": "src/features/connections/useEnrollment.ts#if (approval) await port.claim(approval, signal)",
    "F15-002": "src/features/interactions/useSessionInteractions.ts#function rowAttention(",
    "F16-032": "src/features/conversation/historySearch.ts#if (page.limitReached)",
    "F18-101 F18-102": "src/features/tasks/TaskProgress.vue#replaceIfIdle: true",
    "F21-090": "src/features/settings/useWorkspaceAppearance.ts#appearanceKeys(identity)",
    "F21-092": "src/features/settings/usePersonalPreferences.ts#function saveMenuActions(",
    "F23-019 F23-022": "src/adapters/v2/operations.ts#function submitOperation(",
    "F24-137": "vite.config.ts#if (owner && owner !== path)",
}


def independent_sites(features, independent, lines):
    original = independent_locations(features, independent, lines)
    markers = {k: ref for group, ref in INDEPENDENT.items() for k in group.split()}
    refined = set()
    for group, ref in REFINED.items():
        for key in group.split():
            if key not in original or key in refined:
                raise ValueError(f"Review refined F {key}")
            refined.add(key)
            markers[key] = ref
    sites = {}
    for key, ref in markers.items():
        path, text = ref.split("#", 1)
        path = "frontend/" + path
        hits = [i for i, line in enumerate(lines(path), 1) if text in line]
        if len(hits) != 1:
            raise ValueError(f"Expected one current site for {key} {ref}, got {hits}")
        sites[key] = {"path": path, "text": text, "lines": hits}
    return sites


SUPPLEMENTS = (
    (
        "F01-001",
        "沿用入口增加验收开关。合成冒烟测试不可替代正式启动核对。",
        ("scripts/test-rust-server.py#def smoke(executable, browser, verify_missing_order=False):",),
    ),
    (
        "F01-031 F01-032 F22-004",
        "仅为公开启动页及离线兜底。需另查服务的入口路由、缓存和身份限制。",
        (
            "frontend/public/sw.js#url.pathname === shellPath",
            "frontend/public/sw.js#new Response('Codex RC is offline'",
        ),
    ),
    (
        "F02-016 F02-018",
        "提交个人改密请求。可信入口及首次强制改密由服务另行验证。",
        (
            "frontend/src/adapters/v2/account.ts#/api/v2/auth/password",
            'frontend/src/app/RcApp.vue#v-if="auth?.mustChangePassword"',
        ),
    ),
    (
        "F02-024",
        "普通请求与文件上传都携带设备身份。认证检查在服务器。",
        (
            "frontend/src/adapters/http/client.ts#'X-RC-Device': expectedDevice",
            "frontend/src/adapters/http/client.ts#xhr.setRequestHeader('X-RC-Device'",
        ),
    ),
    (
        "F02-032",
        "必须同时核对历史设备变化、锁页和明确重新进入。历史浏览器条件本身不足以证明锁页成功。",
        (
            "frontend/src/browserLogin.ts#function detectReplacement",
            "frontend/src/auth/useWebSession.ts#function lockPage",
            "frontend/src/auth/useWebSession.ts#function enterCurrent",
            "frontend/tests/tab-sessions.mjs#const reenter = first.getByRole",
        ),
    ),
    (
        "F02-036",
        "核对显式退出和服务端撤销，切换页面本身不能证明撤销。",
        ("frontend/src/auth/useWebSession.ts#function logout()",),
    ),
    (
        "F02-041 F07-024",
        "登录和改密是认证入口。审计、自动尝试和限次数需在服务端单独观察。",
        (
            "frontend/src/adapters/v2/identity.ts#async login(",
            "frontend/src/auth/useWebSession.ts#function passwordChanged()",
        ),
    ),
    (
        "F03-007",
        "既需确认手动入口不可见，又需服务端拒绝手动初始口令。",
        (
            'frontend/src/features/administration/AdministrationView.vue#v-if="!access.randomPassword" value="manual"',
        ),
    ),
    (
        "F03-009 F03-011 F03-012 F03-013 F04-015",
        "停用或变更角色必须显式确认。保护最后一个管理员、撤权及审计原子性另核。",
        (
            "frontend/src/features/administration/useAdministration.ts#function changeUser(",
            "frontend/src/features/administration/useAdministration.ts#function changeRole(",
        ),
    ),
    (
        "F03-016",
        "离职关闭须核对服务端拒绝恢复及环境清理，页面确认只定位调用入口。",
        ("frontend/src/adapters/v2/administration.ts#async offboard(",),
    ),
    (
        "F03-024 F03-025 F03-026 F03-027",
        "分别核对定向票据、限时找回和开放邀请，创建与列表属于不同接口。",
        (
            "frontend/src/features/administration/useAdministration.ts#function issueTicket(",
            "frontend/src/features/administration/useAdministration.ts#function recovery(",
            "frontend/src/adapters/v2/administration.ts#async issue(",
            "frontend/src/adapters/v2/administration.ts#request<ApiSchema<'OpenInvitationList'>>",
        ),
    ),
    (
        "F03-038",
        "公开注册请求仍依赖服务开关及角色限制。",
        ("frontend/src/adapters/v2/account.ts#/api/v2/auth/register",),
    ),
    (
        "F04-007",
        "摘要管理能力、列表操作与当前对象撤权都需核对。服务端返回字段需独立查验。",
        (
            "frontend/src/application/runtime/useEnvironmentRuntime.ts#if (!replacement?.manageable",
            "frontend/src/domain/environment.ts#const usable = environments.filter",
        ),
    ),
    (
        "F04-009 F05-016 F05-022 F05-049",
        "前端消费登记结果。批准数量、所有者、目录是否为空以及连接限制需要相应隔离夹具。",
        (
            "frontend/src/features/connections/useEnrollment.ts#const result = await port.enroll",
            "frontend/src/features/connections/useEnrollment.ts#createFirst.value = result.createFirst",
        ),
    ),
    (
        "F05-011 F05-013 F05-015",
        "区分撤回、显式认领与登记中已有批准的自动认领。",
        (
            "frontend/src/features/connections/useEnrollment.ts#cancel: (id: string)",
            "frontend/src/features/connections/useEnrollment.ts#claim: (id: string)",
            "frontend/src/features/connections/useEnrollment.ts#if (approval) await port.claim",
        ),
    ),
    (
        "F05-036 F05-039 F05-041",
        "已核验平台与首次确认分流。服务端仍需核对设备、主机及两分钟时限。",
        (
            "frontend/src/features/connections/useHostConfirmation.ts#if (!('confirmationId' in result))",
            "frontend/src/features/connections/useHostConfirmation.ts#return { platform, confirmationId:",
        ),
    ),
    (
        "F05-052",
        "移除需当前目标确认，单看触发不能确认结果。",
        ("frontend/src/features/connections/EnvironmentConnection.vue#return operate(port.remove",),
    ),
    (
        "F06-006 F06-009 F06-012 F06-013",
        "区分临时认证、私钥及明确记住密码。凭据保存须核对认证成功后的服务端结果。",
        (
            "frontend/src/features/connections/useSshInput.ts#remember: canRemember",
            "frontend/src/features/connections/useSshInput.ts#passphrase: passphrase.value",
        ),
    ),
    (
        "F06-023",
        "核对候选验证失败时原凭据仍可用。",
        ("frontend/src/features/connections/useCredentialEditor.ts#function verifyCandidate()",),
    ),
    (
        "F07-005",
        "状态轮询和凭据刷新有不同间隔，卸载后应分别停止。",
        (
            "frontend/src/features/connections/useConnectionStatus.ts#timer = setTimeout(() => void refreshStatus(",
        ),
    ),
    (
        "F07-008 F07-016 F07-017",
        "手动验证与重连缺凭据分流。恢复任务接替与取消需另核。",
        (
            "frontend/src/features/connections/useCredentialEditor.ts#port.connect(id, input",
            "frontend/src/features/connections/useConnectionRecovery.ts#failure?.needsCredentials",
        ),
    ),
    (
        "F09-011 F09-013 F09-023",
        "扫描与分页分别定位。并发合并和旧响应处理需额外观察。",
        (
            "frontend/src/adapters/v2/catalog.ts#function scanCatalog(",
            "frontend/src/adapters/v2/catalog.ts#function readCatalogPage(",
            "frontend/src/features/catalog/catalogRefresh.ts#function runCatalogRefresh(",
        ),
    ),
    (
        "F10-003",
        "只在创建回执返回资源标识后处理新会话，原生元数据仍需服务核对。",
        ("frontend/src/features/lifecycle/useSessionCreation.ts#threadId: result.resourceId",),
    ),
    (
        "F10-016 F10-019",
        "删除前诊断与终端侧聊可选性分开核对。仅合成环境允许删除验证。",
        (
            "frontend/src/adapters/v2/lifecycle.ts#function readDeleteDiagnostics(",
            "frontend/src/features/lifecycle/DeleteCheck.vue#item.relation === 'attached' && item.canInclude",
        ),
    ),
    (
        "F10-026 F10-028",
        "批量动作需逐个回执核对，永久删除限定合成夹具。",
        (
            "frontend/src/adapters/v2/lifecycle.ts#function submitLifecycleBatch(",
            "frontend/src/features/lifecycle/useSessionBatch.ts#if (result.state === 'confirmed') applyLifecycleResult",
        ),
    ),
    (
        "F11-021 F11-022",
        "新建成功进入目录，结果不明时回读原父目录。",
        (
            "frontend/src/features/directories/useDirectoryTree.ts#const result = await props.mkdir",
            "frontend/src/features/directories/useDirectoryTree.ts#await load(parent)",
        ),
    ),
    (
        "F11-029 F11-033",
        "客户端上传入口不能证明并发名额、最终目录复核和不覆盖发布。",
        ("frontend/src/adapters/v2/commands.ts#function uploadProjectFile(",),
    ),
    (
        "F14-002 F14-003 F14-005",
        "前端握手、选择和通知解析只说明传输入口。容量释放、非法帧处置及事件筛选由服务核对。",
        (
            "frontend/src/adapters/events.ts#function connect()",
            "frontend/src/adapters/events/transcript.ts#function sendSelection()",
            "frontend/src/adapters/events.ts#function parseVersions(",
        ),
    ),
    (
        "F14-027 F14-029",
        "断开清理、订阅恢复与重置前丢弃增量独立核对。",
        (
            "frontend/src/adapters/events/transcript.ts#if (awaitingReset && !live.reset)",
            "frontend/src/adapters/events/transcript.ts#function disconnected()",
            "frontend/src/adapters/events.ts#window.removeEventListener('pagehide'",
        ),
    ),
    (
        "F15-002",
        "行提示与可操作卡片分开检查，未知状态不得产生可审批请求。",
        ("frontend/src/features/interactions/useSessionInteractions.ts#function rowAttention(",),
    ),
    (
        "F15-016",
        "核对上移、长内容滚动、答题及键盘出现后的操作区。模拟视口不能证明真实输入法表现。",
        (
            "frontend/src/workspace-ui.css#--interaction-lift: clamp(",
            "frontend/src/features/interactions/useDockLayout.ts#function keepAnswerVisible(",
            "frontend/src/features/interactions/questions/QuestionEditor.vue#function customInput(",
            "frontend/tests/workspace/mobile-interactions.mjs#mobile dock lift, list clearance and keyboard anchor",
        ),
    ),
    (
        "F16-002 F16-004",
        "归档正文查询需携带归档标志。游标校验与修订合并在服务端。",
        ("frontend/src/adapters/v2/transcript.ts#function readTranscript(",),
    ),
    (
        "F16-032",
        "需核对重复游标提示及达到 100 页时的非完整性提示。",
        (
            "frontend/src/features/conversation/historySearch.ts#page.nextCursor === requestedCursor",
            "frontend/src/features/conversation/historySearch.ts#if (page.limitReached)",
        ),
    ),
    (
        "F16-036 F16-037 F16-039",
        "按账号、目标、代次、线程、归档标志及修订核对读取和保存。",
        (
            "frontend/src/adapters/v2/reading.ts#function url(",
            "frontend/src/adapters/v2/reading.ts#async read(",
            "frontend/src/adapters/v2/reading.ts#async save(",
        ),
    ),
    (
        "F16-045",
        "远端有 1800 毫秒截止时间。分别观察新滚动、超时和跨代重新核验。",
        (
            "frontend/src/application/queries/readingSync.ts#const deadline = AbortSignal.any([lifetime, signal, AbortSignal.timeout(1800)",
            "frontend/src/application/queries/readingSync.ts#if (latest?.change !== local?.change)",
        ),
    ),
    (
        "F16-048",
        "书签续读还受已记深度、32 页上限、游标推进和授权约束。",
        (
            "frontend/src/application/queries/transcriptReads.ts#Math.min(mark.pages + 2, 32)",
            "frontend/src/workspace/transcriptStore.ts#const result = await readBookmark(",
        ),
    ),
    (
        "F17-035 F17-039 F17-041",
        "分开核对实时叠加、串行补齐与手动上滚后的滚动保护。",
        (
            "frontend/src/features/activity/turnActivity.ts#overlayActivity(items.value, recent.value)",
            "frontend/src/application/queries/activityOutputs.ts#function readOutput(",
            "frontend/src/features/activity/turnActivity.ts#view.scrollHeight - view.clientHeight - view.scrollTop > 16",
        ),
    ),
    (
        "F17-050",
        "详情弹窗确认后仅导出当前已加载的轮次。导出范围和下载结果见 W12-057 至 059。",
        (
            "frontend/src/workspace/SessionDetailsDialog.vue#turns && exportLoadedTranscript(thread, turns)",
            "frontend/src/workspace/SessionDetailsDialog.vue#if (!window.confirm(",
            "frontend/src/workspace/SessionDetailsDialog.vue#scope: 'loaded-view'",
            "frontend/tests/session-inspection.mjs#assert.equal(exportData.scope, 'loaded-view')",
        ),
    ),
    (
        "F18-008",
        "子会话读取入口不含服务端签名校验，需分别验证游标错误和重试。",
        ("frontend/src/adapters/v2/tasks.ts#function readChildTranscript(",),
    ),
    (
        "F18-013",
        "旧 U0535 把空表解释为清除。现需保留最近有效清单并排除旧轮迟到事件。",
        (
            "tests/test_plan_proposals.py#def test_buffered_empty_update_keeps_latest_valid_steps_and_rejects_older_turns(",
        ),
    ),
    (
        "F18-015 F18-018",
        "计划变更监听和后端读回分开核对，需覆盖换轮、旧值、重复和延迟通知。",
        (
            "frontend/src/application/queries/taskDetails.ts#() => props.thread.planRevision",
            "tests/test_plan_history.py#def test_current_wins_and_prior_plan_time_survives_turn_change(",
            "tests/test_plan_workflow.py#def test_loaded_catalog_preserves_the_same_mode_and_plan_revisions_as_control(",
        ),
    ),
    (
        "F18-016",
        "旧 U0529 清除空表的预期已失效。现在空表保留，删除会话仍禁止恢复。须另核冷重启、账户隔离及密文保存。",
        (
            "tests/test_plan_history.py#def test_empty_update_keeps_snapshot_but_deletion_still_forbids_resurrection(",
            "tests/test_plan_history.py#def test_cold_restart_retains_plan_until_valid_replacement(",
            "tests/test_plan_history.py#def test_accountless_history_stays_in_epoch_memory(",
        ),
    ),
    (
        "F18-066",
        "工具开关携带原文件修订。回执未确认时不得自动二次写入。",
        ("frontend/src/features/planTools/PlanToolSettings.vue#await api.change(scope, enable, revision",),
    ),
    (
        "F18-071",
        "前端检查当前已接入、待交互及活动轮次，可恢复记录仍依赖原生服务验证。",
        (
            "frontend/src/features/planTools/PlanRelease.vue#const blocked = computed(",
            "frontend/src/features/planTools/PlanRelease.vue#const view = await api.inspect",
        ),
    ),
    (
        "F18-090 F18-093",
        "用量和附件仅为前端展示，核对新旧读数成对选择及附件读取后的重新核验。",
        (
            "frontend/src/features/tasks/TaskGoal.vue#goal.attachment === 'file'",
            "frontend/src/features/tasks/useGoalProgress.ts#function useGoalProgress(",
        ),
    ),
    (
        "F18-101 F18-102 F18-103",
        "显式重拟需当前目标版本且无本地在途冲突。另核非法请求被拒并未触发原生写入。",
        (
            "frontend/src/features/tasks/TaskProgress.vue#const startBlocked = computed(",
            "frontend/src/features/tasks/TaskProgress.vue#expectedRevision: goal.revision",
            "frontend/src/features/tasks/TaskGoal.vue#const canRedraft = computed(",
        ),
    ),
    (
        "F19-003 F19-007 F19-014",
        "模型和权限目录请求分开核对，方法缺失、游标循环及原生分页上限另测。",
        (
            "frontend/src/features/models/useModelSettings.ts#read(props.readModels,",
            "frontend/src/features/models/useModelSettings.ts#read(props.readProfiles,",
        ),
    ),
    (
        "F19-010",
        "前端先按所选模型解析档位。另核显式清空和服务端拒绝未知 ID，开启 Fast 的单个断言不足以覆盖这些条件。",
        (
            "frontend/src/domain/modelSettings.ts#export const fastOption =",
            "frontend/src/domain/modelSettings.ts#serviceTier: tier || null",
            "frontend/src/features/models/useModelSettings.ts#if (fast.value) tier.value =",
            'backend/codex_rc/usage.py#and fields["serviceTier"] not in',
            "frontend/tests/workspace/interactions-settings.mjs#assert.equal(settingsWrites[0].serviceTier, 'fast')",
        ),
    ),
    (
        "F19-030 F19-031",
        "耗尽、恢复和未知三态的显示与前台重新核对分别观察。",
        (
            "frontend/src/domain/usage.ts#function quotaRecoveryMessage(",
            "frontend/src/workspace/runtime/workspaceLifetime.ts#if (owners.quotaRecovery.value)",
        ),
    ),
    (
        "F20-004 F20-013 F20-022",
        "分别检查首帧、就绪后发送尺寸和页面隐藏时脱离。页面关闭不证明服务端持久会话存续。",
        (
            "frontend/src/application/realtime/terminalChannel.ts#function sendOpen()",
            "frontend/src/application/realtime/terminalChannel.ts#function resize(",
            "frontend/src/features/terminal/TerminalPane.vue#'pagehide',",
        ),
    ),
    (
        "F21-005 F21-006 F21-090",
        "另核冲突、身份替换和修订变化后的旧编辑不会覆盖新账号设置。",
        (
            "frontend/src/adapters/v2/appearance.ts#async read(",
            "frontend/src/features/settings/usePersonalPreferences.ts#if (revision < muteRevision",
            "frontend/tests/session-list-store.mjs#settings: a late PUT after device replacement",
        ),
    ),
    (
        "F21-018",
        "普通身份合并读、写前复核、同一系统账号下不同 Web 所有者的偏好隔离需分开观察。",
        (
            "frontend/src/features/catalog/preferencesStore.ts#await port.readPreferences(scope, signal)",
            "backend/codex_rc/usage.py#async with self._identity_slots if fresh else self._identity_lock:",
            "backend/codex_rc/server/preferences.py#def scope_key(",
            "backend/codex_rc/server/preferences.py#async def recheck_write(",
            "tests/test_management.py#def test_preference_account_does_not_wait_for_quota_and_coalesces_reads(",
            "tests/test_self_enrollment.py#def test_same_ssh_owners_keep_independent_pins_during_shared_activity(",
        ),
    ),
    (
        "F21-021",
        "目录首次排序、普通读取超时后的一次补读和服务端等候自动恢复分属不同计时器。另核 429、连续超时和未重放写入。",
        (
            "frontend/src/features/catalog/preferencesStore.ts#const INITIAL_ORDER_WAIT_MS = 250",
            "frontend/src/features/catalog/preferencesStore.ts#const PREFERENCE_READ_MS = 15_000",
            "frontend/src/features/catalog/preferencesStore.ts#setTimeout(() => void pull({ target, epoch }, revision, true), 2000)",
            "frontend/tests/session-list-store.mjs#first H073 timeout never hides the visible rows again on retry",
            "frontend/tests/workspace/session-preferences.mjs#a response beyond five seconds still applies",
            "frontend/tests/workspace/session-preferences.mjs#transient read contention recovers",
            "backend/codex_rc/server/preferences.py#async with asyncio.timeout(1.5):",
            "tests/test_preference_slots.py#def test_only_preference_get_waits_for_existing_auto_restore(",
        ),
    ),
    (
        "F21-022",
        "准入、取消交接、撤权及慢读日志由服务核验。客户端等待时长无法证明排队上限或日志内容。",
        (
            "backend/codex_rc/server/preferences.py#async def acquire(self, user, target, *, readonly)",
            "backend/codex_rc/server/preferences.py#self._next_slow_log = now + 30",
            "tests/test_preference_slots.py#def test_global_limit_fifo_and_cancellation_at_handoff(",
            "tests/test_preference_slots.py#def test_queue_bounds_allow_another_user(",
            "tests/test_preference_slots.py#def test_queued_write_rechecks_revoked_device_before_native_read(",
            "tests/test_preference_slots.py#def test_slow_read_logs_only_timings_and_limits_repeats(",
        ),
    ),
    (
        "F21-032",
        "分别核对换账号清空预览、目标退场、编辑或新读取消超时补读，其他有效目标的偏好需保留。",
        (
            "frontend/src/features/catalog/preferencesStore.ts#previous.scope !== result.scope",
            "frontend/src/features/catalog/preferencesStore.ts#function cancelRetry(",
            "frontend/src/features/catalog/preferencesStore.ts#function removeWhere(",
            "frontend/tests/session-list-store.mjs#preference timeout keeps pins and allows one scoped background retry",
            "frontend/tests/session-list-store.mjs#cancels retries only for affected targets",
            "frontend/tests/session-list-store.mjs#retiring a target cancels its",
        ),
    ),
    (
        "F21-062 F21-089 F21-109",
        "旧版外观兼容用例增加了新偏好内容，建表原子性需单独核对。",
        (
            "tests/test_personal_sync.py#def test_previous_server_can_read_and_write_appearance_without_losing_new_preferences(",
            "tests/test_personal_sync.py#def test_interrupted_first_open_does_not_publish_a_partial_schema(",
        ),
    ),
    (
        "F21-087 F21-088 F21-106 F21-108",
        "完整顺序校验、兼容旧请求和故障回滚需分开验证。回滚不证明已覆盖损坏菜单的读写拒绝。",
        (
            "frontend/src/features/settings/usePersonalPreferences.ts#function saveMenuActions(",
            "tests/test_personal_sync.py#def test_session_menu_validates_both_lists_and_preserves_them_for_older_clients(",
            "tests/test_personal_sync.py#def test_failed_menu_storage_does_not_commit_any_part_of_the_settings_change(",
        ),
    ),
    (
        "F21-092",
        "前端排序保存与服务端提醒撤回分别检查。旧 U0161 的测试正文已改变。",
        (
            "frontend/src/features/settings/usePersonalPreferences.ts#function saveStageOrder(",
            "tests/test_commercial_runtime_events.py#def test_shortcut_order_syncs_to_both_devices_without_invalidating_reminders(",
        ),
    ),
    (
        "F22-006 F22-008 F22-012 F22-019",
        "读取渠道、订阅、测试通知和定位为独立操作。合成状态不能证明系统真实送达。",
        (
            "frontend/src/features/settings/useDeviceNotifications.ts#async function read()",
            "frontend/src/features/settings/useDeviceNotifications.ts#function togglePush()",
            "frontend/src/features/settings/useDeviceNotifications.ts#function test()",
            "frontend/public/sw.js#function openNotice(",
        ),
    ),
    (
        "F22-022",
        "全局弹窗需同时符合会话通知条件和设备设置。",
        ("frontend/src/features/interactions/useSessionInteractions.ts#const globalPopup =",),
    ),
    (
        "F22-037",
        "列表尾部与滚动定位都需让位，浮窗退场应撤下动态留白。34 像素安全区仅由 Chromium 模拟。",
        (
            "frontend/src/workspace-ui.css#--dock-space: calc(",
            "frontend/src/workspace-ui.css#scroll-padding-bottom: calc(8px + env(safe-area-inset-bottom) + var(--dock-space",
            "frontend/src/features/interactions/useDockLayout.ts#.style.setProperty('--list-dock-height'",
            "frontend/src/features/interactions/useDockLayout.ts#list?.style.removeProperty('--list-dock-height')",
            "frontend/tests/workspace/mobile-interactions.mjs#await lastSessionTap(page, inset, 18)",
            "frontend/tests/workspace/question-cards.mjs#export async function assertLastRowWithQuestions(",
        ),
    ),
    (
        "F22-053",
        "不能从同一文件上的旧行号推断静音保留行为。必须同时核对省略与显式清空。",
        (
            "tests/test_web_accounts.py#def test_personal_appearance_shared_across_devices(",
            "tests/test_web_accounts.py#def test_legacy_popup_exceptions_migrate_only_explicit_global_exclusions(",
        ),
    ),
    (
        "F23-019 F23-022 F23-027",
        "历史列表的人工核对标记不证明容量策略。仅明确写出前拒绝可视为未发送，核对 ID 冲突例外。",
        (
            "frontend/src/shared/requestFailure.ts#function definitelyNotSent(",
            "frontend/src/shared/requestFailure.ts#error.code !== 'OPERATION_ID_CONFLICT'",
        ),
    ),
    (
        "F23-055 F23-061",
        "前端仅分类和呈现受限错误。服务端采样、原生错误截断需分开查验。",
        (
            "frontend/src/shared/requestFailure.ts#public readonly requestId?",
            "frontend/src/shared/readFailure.ts#if (status === 401)",
        ),
    ),
    (
        "F24-005 F24-019",
        "只读跟踪更新状态和操作标识。合成回执不能证明具备正式更新条件。",
        (
            "frontend/src/features/settings/useServiceUpdates.ts#function remember(",
            "frontend/src/features/settings/useServiceUpdates.ts#function reconcile(",
        ),
    ),
    (
        "F24-111",
        "代理冒烟测试已新增平台条件参数。实际平台包须另验。",
        ("scripts/test-rust-server.py#async def proxy_smoke(",),
    ),
    (
        "F24-136",
        "历史 V5062 是测试入口。新用例需查度量、符号及渲染对比断言。",
        (
            "frontend/tests/katex-metrics.mjs#test('production KaTeX keeps every glyph, symbol registration and rendered result'",
            "frontend/tests/katex-metrics.mjs#assert.deepEqual(compact.fontMetricsData, original)",
            "frontend/tests/katex-metrics.mjs#assert.deepEqual(compact.symbols, stock.symbols)",
        ),
    ),
    (
        "F09-027 F09-056",
        "目标目录入口和活动摘要分开核对。相同线程编号仍需比较两个目标的主体和代次。",
        (
            "backend/codex_rc/server/catalog.py#async def threads(",
            "backend/codex_rc/server/catalog.py#async def active_threads(",
        ),
    ),
    (
        "F11-002 F11-006",
        "首屏目录和新建会话是不同入口。需另核刚创建、删除、换账号与空记录。",
        (
            "frontend/src/adapters/v2/directories.ts#function readDirectories(",
            "frontend/src/features/lifecycle/useSessionCreation.ts#lifecycle.submit({ kind: 'create'",
        ),
    ),
    (
        "F15-005 F23-051",
        "快照读取和待处理队列按不同资源核对。重置或权限变化后不得重用旧内容。",
        ("backend/codex_rc/server/catalog.py#async def pending_index(",),
    ),
    (
        "F16-003 F16-004 F16-060 F23-053 F23-054",
        "游标签名、服务端按修订共享及订阅者取消不可由浏览器本地合并调用证明。",
        (
            'backend/codex_rc/server/catalog.py#scope = ("transcript", scoped.context, m.revision, position)',
            "backend/codex_rc/server/catalog.py#async def shared_read(",
            "backend/codex_rc/server/catalog.py#async def read_while_connected(",
        ),
    ),
    (
        "F16-070 F18-092",
        "展示时间不证明重建正确。补查服务端快照重建及后续事件归并。",
        (
            "backend/codex_rc/domain.py#def hydrate(self, page: dict)",
            "backend/codex_rc/domain.py#def apply(self, msg: dict)",
        ),
    ),
    (
        "F17-034",
        "活动分页按授权、轮次与游标分别读取，失败不得清空已加载内容。",
        ("backend/codex_rc/server/catalog.py#async def activity(",),
    ),
    (
        "F21-119 F21-131",
        "跨目标排序需检查参与者、隐藏旧项及旧版顺序列表的实际读回。",
        (
            "backend/codex_rc/server/preferences.py#async def reorder_sessions(",
            "backend/codex_rc/server/session_order.py#async def write_session_order(",
        ),
    ),
    (
        "F23-019",
        "持久容量还要核对数据库中未接纳成员计数及旧回执读取。",
        ("backend/codex_rc/server/operation_capacity.py#def operation_usage(",),
    ),
    (
        "F24-098 F24-138",
        "检查构建依赖、首屏预算、终端资源与异步分包。生产构建和运行时网络观察分别验证。",
        (
            "frontend/vite.config.ts#manualChunks(id)",
            "frontend/scripts/check-build-budget.mjs#'Expected lazy ' + section",
            "frontend/scripts/check-build-budget.mjs#terminalRaw:",
            "frontend/scripts/build-dependencies.mjs#'Expected lazy workspace'",
        ),
    ),
    (
        "F24-103",
        "门禁调用入口只证明存在检查，仍需核对 CI 执行及结果。",
        ("scripts/container-job.sh#quality:architecture test:matrix",),
    ),
    (
        "F24-137",
        "开发与生产分支不同，正常构建不能证明碰撞时确会失败。",
        (
            "frontend/vite.config.ts#if (!production) return hash(path)",
            "frontend/vite.config.ts#if (owner && owner !== path)",
        ),
    ),
    (
        "F24-155",
        "同时核对工具声明、锁定包版本及完整性。省略开发依赖的审计不覆盖构建工具。",
        (
            'frontend/package-lock.json#"node_modules/terser":',
            'frontend/package.json#"terser":',
            'frontend/package.json#"vite":',
        ),
    ),
    (
        "F15-011",
        "按目标和会话重建待交互，不能把列表已读或同名请求当作处理完成。",
        (
            "frontend/src/application/interactions/pendingIndex.ts#function publishIndex(",
            "frontend/src/features/interactions/useDock.ts#function reconcile(poll: boolean)",
        ),
    ),
    (
        "F18-013",
        "现用例实际断言保留 a 轮有效步骤和非空修订，且不倒退到更早一轮。",
        (
            'tests/test_plan_proposals.py#self.assertEqual(self.state.task_plan, {"turnId": "a", "steps": steps("completed")})',
        ),
    ),
    (
        "F18-016",
        "空上报后的清单和确认时间都应保持。",
        (
            'tests/test_plan_history.py#self.assertEqual((await self.details())["plan"], before["plan"])',
            'tests/test_plan_history.py#self.assertEqual((await self.details())["planConfirmedAt"], before["planConfirmedAt"])',
        ),
    ),
    (
        "F19-007 F19-014",
        "W20-134/135 包含目录异常呈现断言。原生循环游标与方法缺失仍需隔离服务专项。",
        (
            "frontend/tests/usage/models.test.mjs#W20-134 a synchronous profile",
            "frontend/tests/usage/models.test.mjs#W20-135 both non-standard",
        ),
    ),
    (
        "F23-019",
        "按目标核对容量保留和跨月行为。",
        (
            "tests/test_commercial_writes_recovery.py#def test_no_time_based_reuse_after_31_days_or_clock_rollback(",
            "tests/test_commercial_writes_recovery.py#def test_capacity_reserves_pending_ids_and_never_clears_existing_receipts(",
        ),
    ),
    (
        "F24-136",
        "保留 HTML 与 MathML 参考结果逐项比对。",
        (
            "frontend/tests/katex-metrics.mjs#assert.equal(compact.renderToString(formula, options), katex.renderToString(formula, options))",
        ),
    ),
    (
        "F24-138",
        "依赖图测试能证明封装逻辑，不代替实际生产资源的加载观察。",
        (
            "frontend/tests/build-dependencies.mjs#test('login must not synchronously import",
            "frontend/tests/build-dependencies.mjs#test('fail closed when clean output",
        ),
    ),
)
