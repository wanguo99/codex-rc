"""Reviewed anchors in the migrated 2a6e7260 tree and FE13.4 exceptions.

The spans refer to complete Git blobs before FE13 product changes. They
supplement matches lost during extraction. None is an execution result.
"""

# FE11 often identified the containing component. These include the specific
# branch or extracted function when a historical block no longer survives.
SITES = {
    "W02-010 W02-011": "app/RcApp.vue:435-462",
    "W03-012 W03-021 W03-038": "features/account/AccountTicketForm.vue:75",
    "W03-013 W03-031 W03-040 W03-049 W03-050": "features/account/AccountTicketForm.vue:104",
    "W03-014 W03-032 W03-041 W03-051 W03-052": "features/account/AccountTicketForm.vue:115",
    "W03-094": "features/account/PasswordChangeForm.vue:50",
    "W03-122": "features/account/RecoverySettings.vue:83",
    "W03-174": "features/account/PasswordChangeForm.vue:75 features/account/useAccountForm.ts:36",
    "W04-037 W04-038": "features/administration/useAdministration.ts:216-222",
    "W04-091 W04-092 W04-093": "features/administration/useSecretDelivery.ts:49-52",
    "W04-096 W04-097": "features/administration/useSecretDelivery.ts:36-45",
    "W05-015 W05-016 W05-017 W05-018": "features/connections/useEnrollment.ts:90",
    "W05-034 W06-095": "features/connections/SshSecretFields.vue:20",
    "W05-036": "features/connections/useSshInput.ts:23-34",
    "W05-037 W06-097": "features/connections/SshSecretFields.vue:30",
    "W05-071 W05-072": "shared/ui/WorkspaceModal.vue:21",
    "W06-025 W06-026": "features/connections/useConnectionRecovery.ts:18-30",
    "W06-035": "features/connections/useConnectionRecovery.ts:62-70",
    "W06-090": "features/connections/SshSecretFields.vue:15",
    "W06-091 W06-092": "features/connections/useSshInput.ts:37-42",
    "W06-118": "features/connections/useCredentialEditor.ts:79-81",
    "W09-071": "features/catalog/useSessionQuickActions.ts:35-40",
    "W09-072 W09-073 W09-074 W09-160": (
        "workspace/SessionWorkspace.vue:477 features/catalog/useSessionQuickActions.ts:41"
    ),
    "W09-113": "shared/browser/rowDrag.ts:166",
    "W10-142 W10-187": "features/lifecycle/SessionBatchPanel.vue:52",
    "W11-044": "features/directories/useDirectoryPicker.ts:85-93",
    "W11-069": "features/directories/useDirectoryTree.ts:16-25",
    "W14-049": "application/queries/activityPages.ts:31-36",
    "W14-061": "application/queries/activityOutputs.ts:71-76",
    "W14-067": "application/queries/activityOutputs.ts:27-31",
    "W14-139": "OutputReview.vue:19-24",
    "W15-075": "features/composer/ComposerInput.vue:184-187",
    "W15-076": "features/composer/ComposerInput.vue:197-200",
    "W16-159": "workspace/SessionWorkspace.vue:480",
    "W16-195 W16-196 W16-197": "features/composer/projectFileUpload.ts:38-49",
    "W16-202": "adapters/http/reply.ts:48",
    "W16-217": "adapters/http/client.ts:325-329",
    "W19-105": "application/queries/taskDetails.ts:161-169",
    "W19-108": "adapters/v2/tasks.ts:37-38",
    "W19-349 W19-350 W19-356 W19-778": "application/commands/usePlanRequest.ts:58-95",
    "W19-358": "application/commands/usePlanRequest.ts:126-142",
    "W19-491 W19-495 W19-499 W19-503": "features/tasks/PlanWindow.vue:94-101",
    "W19-700": "application/queries/taskDetails.ts:110-117",
    "W20-126": "domain/usage.ts:129",
    "W20-127": "domain/usage.ts:130",
    "W20-128": "domain/usage.ts:131",
    "W20-174": "domain/modelSettings.ts:47-58",
    "W21-171": "features/operations/OperationHistoryPanel.vue:184-187",
    "W22-127": "workspace/runtime/workspaceLifetime.ts:49-55",
    "W22-162": "adapters/http/reply.ts:93",
    "W23-071 W23-072": "application/realtime/terminalChannel.ts:86",
    "W23-074": "application/realtime/terminalChannel.ts:142",
    "W23-189": "features/terminal/useTerminalInput.ts:343-349",
    "W23-204 W23-332": "features/terminal/TerminalPane.vue:361-364",
    "W23-231": "features/terminal/useTerminalInput.ts:376",
    "W23-331": "features/terminal/TerminalPane.vue:304-307",
    "W24-124": "shared/browser/documentTheme.ts:25-35",
    "W24-161": "application/runtime/useAssetRefresh.ts:25-36",
    "W24-229": "features/settings/NotificationPanel.vue:63-78",
    "W24-287": "features/settings/useDeviceNotifications.ts:83-92",
    "W24-461 W24-462 W24-463": "application/runtime/useWorkspaceNotifications.ts:38-47",
    "W24-464": "application/runtime/useWorkspaceNotifications.ts:54-55",
    "W24-601": "features/settings/VersionInfo.vue:52",
}

# These are decisions about what to verify, not overrides of a Rust ledger item.
SCOPE = {
    "F01-002": "核对独立状态目录与默认目录的产品取舍，不隐式打开旧库。",
    "F02-016": "旧版仅随机口令的理由已过时。手动初始化、登录和改密均须核验，随机口令另测。",
    "F05-062": "单独核准是否迁移历史归属标记。新库隔离无法证明导入时的权限约束。",
    "F24-089": "旧源码迁移是特定部署的一次操作。全新安装不执行，后续接管须另行核准。",
    "F24-095": "原 Python 打包器注入 SQLite。Rust 单独核对依赖版本、来源及可复现性。",
    "F24-113": "历史 Windows 窗口配置不属于当前 CLI。Windows 原生目标仍单验。",
    "F24-114": "历史窗口启停不属于当前 CLI。进程生命周期另验。",
    "F24-115": "历史窗口区域已退役。CLI 一次性口令展示及退出仍需单验。",
    "F24-116": "图形安装器已退役。CLI 平台包和隔离状态目录另验。",
    "F24-126": "Python 冻结命令仅适用于 A/B。新候选应单验构建命令和诊断。",
    "F24-129": "原托管部署策略由运维核对。独立试用不代表具备接管能力。",
    "F24-130": "FRP 示例属于独立运维配置。核对默认监听与模板，禁止迁移正式入口。",
    "F24-131": "Python 启动器只用于原版服务，Rust CLI 的转参与入口另验。",
    "F24-156": "Python 依赖审计仍适用于 A/B。Rust 锁文件和依赖范围另验。",
    "F24-157": "Python 审计报告格式只用于原链路。Rust 也须核验冲突报告及错误退出。",
    "F24-158": "Pillow 例外只适用于指定 Python 依赖和期限，不延伸到其他构建。",
    "F24-159": "PyInstaller 排除项只适用于 Python 包，Rust 图像处理另按 F13-029 核对。",
    "F24-160": "Python 归档启动检查继续用于 A/B。Rust 二进制依赖另验。",
}

BOOTSTRAP = {
    "owner": "后端与前端联调",
    "priority": "P0",
    "input": "人工初始化默认管理员，分别经可信和非可信监听登录、强制改密。另测随机口令及普通用户。",
    "expected": "不可信入口的默认口令收到 403。改密失败留在原表单且可重试，不进入工作台。",
    "origin": ["backend/codex_rc/server/auth.py:136-137", "backend/codex_rc/server/auth.py:216-221"],
    "rust": [
        "rust/src/store/admin.rs:51-103",
        "rust/src/auth.rs:40-65",
        "rust/src/auth.rs:576-597",
        "rust/src/auth.rs:746-750",
    ],
    "checks": ["scripts/test_rust_login.py:139-206", "rust/src/auth.rs:997-1017"],
    "mock": "scripts/frontend_acceptance/case_groups/account.mjs:554-574",
}

GAPS = {
    "W11-044": "常用目录 H060 续读，分别制造相邻重复、多页回环和原生位置重复但公开值持续变化。",
    "W14-049": "执行页 H109 在实时和历史面板回到已访问页，区分相同公开游标与原生 30→60→30。",
    "W19-105": "已接入面板对同一内容再次上报，保持 planRevision，变更 planReportId。",
    "W19-108": "已确认清单后依次重报 101、500、501 项、单项 4096/4097 字、空表及非法状态。",
    "W19-349": "普通模式空闲时单发生成计划，消息回执后再到达本轮有效清单。",
    "W19-350": "普通模式运行时追加，取消并重新确认重新生成，检查活动轮绑定和替换时机。",
    "W19-356": "消息已确认但未上报时再次触发，随后提交同轮有效上报核对解锁。",
    "W19-358": "未上报实等 60 秒，再上报有效清单，核对单次重读、解除等待和零重发。",
    "W19-778": "方案与阶段修订分别变化，重报相同阶段内容，交错消息回执前后两种顺序。",
}

# Missing spans and the exact branches behind known definition disputes.
ORIGIN = {
    **{f"W19-{n}": "frontend/src/workspace/PlanWindow.vue:63-76" for n in (491, 495, 499, 503)},
    "W19-105": "frontend/src/workspace/TaskProgress.vue:222-232",
    "W19-700": "frontend/src/workspace/TaskProgress.vue:164-179",
    "W19-030": "frontend/src/workspace/PlanWindow.vue:50-54",
    "F18-005": "frontend/src/workspace/TaskProgress.vue:562-585",
    "F18-103": "frontend/src/workspace/TaskProgress.vue:402-410",
    "F21-088": "frontend/src/workspace/appearanceStore.ts:172",
}
