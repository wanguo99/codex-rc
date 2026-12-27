# 源码索引

[返回总表](README.md) · [逐段记录](source-ledger.jsonl)

路径从 `frontend/` 起算。短名供分域清单查找，测试文件以完整路径为准。每个文件在核销记录里有一条 file，随后是职责分组和按原始坐标切出的移除区间。PNG 整体作为一个二进制区间。


## 运行实现（205）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `index` | `index.html` | 23 | 1 | 15 | 静态首屏、主题初值及公共资源入口<br>W01 W03 W24 |
| `boot` | `public/assets/boot.js` | 27 | 1 | 17 | 在指纹模块之前捕获入口加载失败与单次重载<br>W01 |
| `sw` | `public/sw.js` | 185 | 7 | 50 | 公共入口及静态文件类型校验<br>W01 W22 W24 |
| `AccountMenu` | `src/AccountMenu.vue` | 333 | 4 | 121 | 头像状态、菜单定位和导航语义<br>W02 W03 W06 W07 |
| `AccountProfile` | `src/AccountProfile.vue` | 139 | 1 | 48 | 资料、本人设置入口与清理当前工作区确认<br>W03 W24 |
| `AppearancePanel` | `src/AppearancePanel.vue` | 490 | 13 | 156 | 分类页签、部署能力与键盘焦点<br>W09 W12 W18 W20 W23 W24 |
| `ApprovalBody` | `src/ApprovalBody.vue` | 38 | 2 | 20 | 序列化网络、权限与附加上下文供审批者自行核对<br>W18 |
| `ApprovalText` | `src/ApprovalText.vue` | 17 | 1 | 9 | 单项审批正文按字数选择直接展示或只读长文本<br>W18 |
| `AttachmentPreview` | `src/AttachmentPreview.vue` | 161 | 7 | 56 | 草稿与历史图片的动态查看器、焦点和预估大小<br>W13 W16 |
| `ChatItem` | `src/ChatItem.vue` | 340 | 15 | 126 | 消息、操作项和本地发件内容的共享展示与加载回调<br>W12 W13 W14 W16 W17 W18 W19 W20 |
| `ComposerInput` | `src/ComposerInput.vue` | 951 | 22 | 343 | 草稿、提示词、历史、附件粘贴端口及事件<br>W15 W16 W17 W19 W24 |
| `DeleteCheck` | `src/DeleteCheck.vue` | 190 | 5 | 78 | 诊断状态、撤销、复查及响应检查<br>W10 |
| `EnvironmentConnection` | `src/EnvironmentConnection.vue` | 887 | 18 | 407 | 详情、敏感凭据与连接状态<br>W06 W19 W22 |
| `EnvironmentEnrollment` | `src/EnvironmentEnrollment.vue` | 682 | 10 | 306 | 登记策略、输入、核准记录与主机信任<br>W05 W06 |
| `FlowchartPreview` | `src/FlowchartPreview.vue` | 301 | 7 | 109 | 获取并核对流程图结果，按原因保留源码<br>W13 W19 |
| `GitHubIcon` | `src/GitHubIcon.vue` | 7 | 1 | 2 | 仓库链接的内嵌装饰图形，交互与无障碍名称由外层链接提供<br>W24 |
| `HistorySearchPanel` | `src/HistorySearchPanel.vue` | 221 | 6 | 84 | 历史结果窗口、执行词和独立预览状态<br>W12 W13 |
| `ImageViewer` | `src/ImageViewer.vue` | 186 | 8 | 69 | 图片预览状态、自动适配、关闭按钮焦点与清理<br>W16 W24 |
| `InteractionCloseButton` | `src/InteractionCloseButton.vue` | 45 | 3 | 24 | 独立区分仅本页关闭提示与关闭一个有版本的异步问题<br>W18 |
| `InteractionDock` | `src/InteractionDock.vue` | 1003 | 14 | 236 | 全局待办通知栈，按目标代次和会话组织读写与本页状态<br>W07 W12 W18 W19 |
| `InteractionOptions` | `src/InteractionOptions.vue` | 79 | 3 | 26 | 请求候选列表、焦点与当前选择的独立表示<br>W18 |
| `InteractionPanel` | `src/InteractionPanel.vue` | 399 | 8 | 133 | 浮窗与内嵌共享的选择、布局和键盘确认状态<br>W18 |
| `LifecycleDialog` | `src/LifecycleDialog.vue` | 155 | 5 | 70 | 单会话确认表单及提交互斥<br>W10 W21 W24 |
| `LogoutPending` | `src/LogoutPending.vue` | 29 | 1 | 19 | 退出后四种结果状态及三种选择<br>W02 |
| `MessageContent` | `src/MessageContent.vue` | 125 | 6 | 57 | Markdown 分块更新、动态组件与表格快照状态<br>W13 W19 |
| `MessageSearchPanel` | `src/MessageSearchPanel.vue` | 42 | 1 | 27 | 聊天已加载消息查找、索引、键盘与按钮切换<br>W07 W12 |
| `MessageTimestamp` | `src/MessageTimestamp.vue` | 64 | 2 | 28 | 消息和历史搜索的始末时间有效性及日期格式<br>W12 W13 |
| `ModelPermissionsDialog` | `src/ModelPermissionsDialog.vue` | 234 | 8 | 117 | 模型、强度、档位和命名权限选择状态<br>W20 W24 |
| `MoreDots` | `src/MoreDots.vue` | 15 | 1 | 4 | 会话行与聊天标题管理入口共用的省略号图形与尺寸<br>W07 W09 W10 |
| `NotificationPanel` | `src/NotificationPanel.vue` | 186 | 6 | 78 | 本机通知能力、加载状态和操作互斥<br>W24 |
| `OutputReview` | `src/OutputReview.vue` | 56 | 2 | 27 | 当前执行项输出或差异的原生模态阅读与关闭焦点<br>W14 |
| `PasswordChangeForm` | `src/PasswordChangeForm.vue` | 98 | 1 | 53 | 首次和主动改密的公用字段、校验和错误处理<br>W02 W03 W06 |
| `PendingCard` | `src/PendingCard.vue` | 342 | 8 | 122 | 卡片属性、回答事件和折叠状态<br>W18 |
| `ProjectFeedback` | `src/ProjectFeedback.vue` | 133 | 4 | 46 | 项目外链清单和图标<br>W24 |
| `QuotaDetailsDialog` | `src/QuotaDetailsDialog.vue` | 66 | 3 | 26 | 只读限额分组、剩余百分比计算和窗口单位格式<br>W20 |
| `QuotaResetStatus` | `src/QuotaResetStatus.vue` | 42 | 2 | 24 | 前台计时、可见性监听和清理<br>W20 |
| `ReleaseInstall` | `src/ReleaseInstall.vue` | 25 | 1 | 14 | 两个更新面板共用开始安装、重开进度和不可用原因<br>W24 |
| `SessionClock` | `src/SessionClock.vue` | 41 | 1 | 22 | 末次输入或消息时钟、格式与可见性上报<br>W08 W09 |
| `SessionRow` | `src/SessionRow.vue` | 323 | 8 | 147 | 会话列表行公共状态、待办和操作事件<br>W08 W09 W10 W18 |
| `SessionStatusBar` | `src/SessionStatusBar.vue` | 92 | 3 | 37 | 当前会话字段读取、主次行分组和重置字段合并<br>W19 W20 |
| `SessionStatusDot` | `src/SessionStatusDot.vue` | 15 | 1 | 9 | 列表和标题共用灯标和悬停说明<br>W08 |
| `SettingsDialog` | `src/SettingsDialog.vue` | 137 | 4 | 54 | 设置及版本面板的数据和事件接口<br>W24 |
| `StatusStrip` | `src/StatusStrip.vue` | 229 | 4 | 68 | 状态栏分组测宽和折叠判断<br>W13 W15 W16 W20 |
| `TableReader` | `src/TableReader.vue` | 99 | 3 | 37 | 宽表快照的焦点、复制、遮罩关闭和返回<br>W13 W19 W24 |
| `ThreadDetails` | `src/ThreadDetails.vue` | 158 | 5 | 55 | 会话详情载入和可选执行摘要轮次<br>W07 W12 W14 |
| `ToolRail` | `src/ToolRail.vue` | 456 | 4 | 130 | 导航、权限、徽标和按账户控制的底栏<br>W03 W04 W06 W07 W18 W19 W24 |
| `TranscriptBlock` | `src/TranscriptBlock.vue` | 115 | 2 | 34 | 测量真实块并保护焦点和文字选区<br>W12 |
| `TurnActivity` | `src/TurnActivity.vue` | 271 | 9 | 95 | 实时、历史及详情执行页的参数和状态<br>W12 W14 |
| `TurnCompletion` | `src/TurnCompletion.vue` | 36 | 1 | 20 | 原生轮次结束日期、用时与标签布局<br>W14 |
| `UpdatePolicy` | `src/UpdatePolicy.vue` | 216 | 5 | 96 | 更新策略草稿、通道变化、修订核对和保存<br>W24 |
| `WorkingIndicator` | `src/WorkingIndicator.vue` | 42 | 1 | 24 | 当前原生轮次的处理时长、重试进度和周期清理<br>W14 |
| `WorkspaceDialog` | `src/WorkspaceDialog.vue` | 562 | 19 | 235 | 新建表单与目录选择器共享当前设备、读写端口、焦点和关闭事件<br>W10 W11 W24 |
| `apiV2` | `src/adapters/apiV2.ts` | 768 | 26 | 254 | v2 适配器与各领域模型、回执及事件流的依赖<br>W02 W03 W04 W05 W06 W07 W08 W09 W10 W11 W12 W13 W14 W15 W16 W17 W18 W19 W20 W21 W22 W23 W24 |
| `deployment` | `src/adapters/deployment.ts` | 51 | 2 | 24 | 校验部署标记与终端开关，返回消息限制<br>W01 W02 W23 W24 |
| `events` | `src/adapters/events.ts` | 227 | 11 | 94 | 工作台设备通道和探测、建连、重试期限<br>W02 W06 W07 W08 W09 W12 W14 W18 W19 W22 W24 |
| `operationReceipts` | `src/adapters/operationReceipts.ts` | 94 | 3 | 15 | 校验回执所指的设备、会话、动作、编号和核对标志<br>W10 W17 W18 W19 W20 W21 |
| `planRelease` | `src/adapters/planRelease.ts` | 38 | 1 | 18 | 原会话按目标与代次预检、应用确认及原 ID 核对<br>W19 |
| `planTool` | `src/adapters/planTool.ts` | 65 | 2 | 22 | 计划工具按代次读取、有效值与对象修订校验<br>W06 W19 |
| `ports` | `src/adapters/ports.ts` | 225 | 8 | 32 | 工作台与适配器之间使用的领域结构<br>W02 W03 W04 W05 W06 W08 W09 W10 W11 W12 W13 W14 W15 W16 W17 W18 W19 W20 W21 W22 W23 |
| `api` | `src/api.ts` | 388 | 16 | 142 | API 错误、请求标识和提示<br>W02 W03 W04 W05 W06 W08 W09 W10 W11 W12 W16 W17 W18 W19 W20 W21 W22 W24 |
| `AccountTicketForm` | `src/app/AccountTicketForm.vue` | 176 | 3 | 104 | 注册、两类邀请和两种找回流程<br>W03 |
| `ConnectionTutorial` | `src/app/ConnectionTutorial.vue` | 396 | 7 | 119 | 四类页签、导语、平台选择和面板关联<br>W24 |
| `EnvironmentManager` | `src/app/EnvironmentManager.vue` | 445 | 5 | 142 | 注册和已管理设备面板装配<br>W05 W06 |
| `ManagementPanel` | `src/app/ManagementPanel.vue` | 758 | 14 | 395 | 用户及设备共用面板的能力与状态<br>W02 W03 W04 W05 W06 W22 |
| `RcApp` | `src/app/RcApp.vue` | 793 | 22 | 391 | 装配认证、异步工作台及账户面板<br>W01 W02 W03 W04 W05 W06 W07 W08 W10 W12 W15 W16 W18 W22 W24 |
| `RecoveryQuestionFields` | `src/app/RecoveryQuestionFields.vue` | 19 | 1 | 13 | 找回设置与验证共用的问题和答案<br>W03 |
| `RecoverySettings` | `src/app/RecoverySettings.vue` | 114 | 1 | 69 | 本人找回策略、口令式答案与一次性恢复码<br>W03 |
| `RemoteAccessTutorial` | `src/app/RemoteAccessTutorial.vue` | 262 | 8 | 88 | FRP 与私有 HTTPS 教程使用的静态配置示例<br>W24 |
| `ServiceNotice` | `src/app/ServiceNotice.vue` | 124 | 4 | 38 | 连接异常分类和提示定时器<br>W07 W22 W24 |
| `StartupShell` | `src/app/StartupShell.vue` | 11 | 1 | 8 | 身份未决与异步工作台共用的加载和失败界面<br>W01 |
| `TutorialCommand` | `src/app/TutorialCommand.vue` | 70 | 3 | 31 | 复制结果、计时器清理和卸载守卫<br>W24 |
| `TutorialPanel` | `src/app/TutorialPanel.vue` | 13 | 1 | 12 | 教程面板与桌面、移动关闭事件<br>W24 |
| `accountRecovery` | `src/app/accountRecovery.ts` | 24 | 1 | 20 | 找回选项、凭据表单类型与同源邀请链接<br>W03 W04 |
| `appearance` | `src/appearance.ts` | 157 | 5 | 51 | 会话范围、设备偏好、菜单枚举与缓存校验<br>W07 W09 W10 W12 W18 W19 W20 W23 W24 |
| `approvalPresentation` | `src/approvalPresentation.ts` | 53 | 2 | 9 | 识别三类原生审批及 MCP 工具调用确认<br>W18 |
| `attachmentViewer` | `src/attachmentViewer.ts` | 2 | 1 | 2 | 按需加载草稿和会话共用的附件预览<br>W16 |
| `sessionCoordinator` | `src/auth/sessionCoordinator.ts` | 185 | 4 | 60 | 共享身份请求、代次、授权视图和失效处理<br>W02 W10 W12 W16 W21 W22 W23 W24 |
| `backdropDismiss` | `src/backdropDismiss.ts` | 26 | 1 | 8 | 同一主指针在背景按下和抬起后点击才关闭弹窗<br>W03 W04 W05 W06 W07 W10 W11 W12 W13 W15 W16 W17 W18 W19 W20 W21 W23 W24 |
| `browserLogin` | `src/browserLogin.ts` | 43 | 1 | 23 | 同源登录通知与设备标记，广播及存储双路径<br>W02 |
| `browserStorage` | `src/browserStorage.ts` | 33 | 5 | 16 | 持久化键的作用域与历史格式<br>W02 W07 W12 W21 W24 |
| `clipboard` | `src/clipboard.ts` | 35 | 3 | 11 | 浏览器剪贴板写入，各调用方按不同场景反馈<br>W03 W04 W10 W13 W14 W15 W19 W24 |
| `composerClipboard` | `src/composerClipboard.ts` | 39 | 2 | 11 | 识别原生粘贴文件并避免重复<br>W15 W16 |
| `composerHistory` | `src/composerHistory.ts` | 60 | 2 | 15 | 从已确认纯文本与授权对话中提取最近十条输入<br>W15 |
| `connectionHealth` | `src/connectionHealth.ts` | 36 | 1 | 15 | 区分 SSH、后台通道与当前对话链路<br>W06 W22 |
| `connectionText` | `src/connectionText.ts` | 36 | 1 | 6 | 服务错误向页面连接用语的逐项转换<br>W05 W06 W08 W10 W16 W21 W22 |
| `dialogFocus` | `src/dialogFocus.ts` | 57 | 1 | 16 | 可见焦点查找、正反向循环及销毁后还原<br>W03 W04 W05 W06 W07 W10 W11 W12 W13 W16 W17 W18 W19 W20 W21 W23 W24 |
| `documentTheme` | `src/documentTheme.ts` | 52 | 2 | 23 | 主题枚举、系统深浅与页面元数据<br>W01 W02 W24 |
| `catalog` | `src/domain/catalog.ts` | 109 | 5 | 33 | 会话行、偏好、状态和筛选条件<br>W08 W09 |
| `composer` | `src/domain/composer.ts` | 78 | 5 | 26 | 部署下发的文本和文件限制，逐项只允许收紧<br>W01 W15 W16 W17 W19 |
| `environment` | `src/domain/environment.ts` | 63 | 2 | 18 | 设备连接概览和会话分页类型<br>W06 W08 W09 |
| `fileAttachments` | `src/domain/fileAttachments.ts` | 31 | 2 | 19 | 文本文件名、二进制扩展名和 UTF-8 内容校验<br>W16 |
| `lifecycle` | `src/domain/lifecycle.ts` | 126 | 7 | 41 | 单条、快捷与批量可用动作<br>W07 W10 W11 W19 W21 |
| `manualOrder` | `src/domain/manualOrder.ts` | 28 | 1 | 3 | 同一作用域内替换行次序，保留其他设备槽位<br>W09 |
| `operation` | `src/domain/operation.ts` | 99 | 3 | 24 | 回执状态、操作号识别、终态优先及未决阻挡<br>W10 W17 W18 W19 W20 W21 |
| `preferences` | `src/domain/preferences.ts` | 26 | 1 | 7 | 偏好读写端口、数据模型与空偏好<br>W09 W10 |
| `scope` | `src/domain/scope.ts` | 27 | 2 | 16 | 目标、连接代次、原始会话号、设备与工作区的作用域类型<br>W02 W05 W06 W08 W09 W10 W12 W17 W18 W19 W20 W21 W22 W23 |
| `session` | `src/domain/session.ts` | 206 | 7 | 21 | 消息时间和独立终端槽位摘要<br>W08 W09 W10 W12 W13 W14 W16 W17 W18 W19 W20 W23 |
| `sessionStatus` | `src/domain/sessionStatus.ts` | 16 | 1 | 9 | 按待办、已加载、工作和待卸载状态排序着色<br>W08 W09 W18 W19 |
| `usage` | `src/domain/usage.ts` | 122 | 6 | 31 | 限额组与主次窗口数据类型<br>W10 W19 W20 |
| `flowchart` | `src/flowchart.ts` | 119 | 2 | 32 | SVG 标签、属性、颜色和可访问名称限制<br>W13 W19 |
| `flowchartWorker` | `src/flowchartWorker.ts` | 27 | 1 | 12 | Pele 流程图解析和布局，限制节点、边、画布和输出，错误只回传分类<br>W13 W19 |
| `interactionFocus` | `src/interactionFocus.ts` | 39 | 2 | 6 | 只滚动当前交互区域，保证候选可见后再允许确认<br>W18 |
| `interactionTone` | `src/interactionTone.ts` | 82 | 2 | 17 | 提取目录和权限的可见范围，识别宽授权路径<br>W18 |
| `interactionWindows` | `src/interactionWindows.ts` | 209 | 4 | 54 | 交互来源、窗口状态、核验间隔、题目摘要及本页表单定义<br>W18 |
| `interruptShortcut` | `src/interruptShortcut.ts` | 30 | 2 | 4 | 仅在可见聊天处理未被占用的 Escape，保留输入法、交互栏、菜单和弹窗的按键优先权<br>W13 W15 W16 W17 |
| `liveTranscript` | `src/liveTranscript.ts` | 469 | 17 | 121 | 原生消息尾部、活动摘要和重置流位置类型<br>W12 W13 W14 W16 W17 W19 W20 W22 |
| `main` | `src/main.ts` | 27 | 1 | 17 | 加载首个动态模块、替换失败提示和重试标记<br>W01 W19 W24 |
| `markdown` | `src/markdown.ts` | 200 | 7 | 76 | Markdown 选项、语言及别名注册与高亮上限<br>W13 W19 |
| `mathRenderer` | `src/mathRenderer.ts` | 38 | 1 | 8 | 按需加载 KaTeX，限制解析展开，净化排版及无效公式降级<br>W13 W19 |
| `messageSearch` | `src/messageSearch.ts` | 28 | 1 | 11 | 按轮次加项目区分消息，规范化文字匹配<br>W12 |
| `observeVisibility` | `src/observeVisibility.ts` | 14 | 1 | 5 | 最后一次元素相交状态决定可见性<br>W08 W12 W13 W16 |
| `promptLibrary` | `src/promptLibrary.ts` | 108 | 3 | 34 | 账号提示词快照、修订校验和读取去重<br>W15 |
| `rowDrag` | `src/rowDrag.ts` | 172 | 3 | 48 | 会话行和提示词拖动共用的指针捕获与长按判定<br>W09 W15 |
| `sessionFilters` | `src/sessionFilters.ts` | 40 | 1 | 18 | 两层筛选的互斥转换、默认值与移除过期目标<br>W07 W09 W24 |
| `sessionGroups` | `src/sessionGroups.ts` | 14 | 1 | 3 | 跨平台目录路径与末级名称<br>W09 W11 |
| `sessionSelection` | `src/sessionSelection.ts` | 31 | 1 | 10 | 单次最多 100 个共享偏好、去重、容量与已读版本<br>W09 W10 |
| `sessionSorting` | `src/sessionSorting.ts` | 75 | 1 | 30 | 八种排序的名称和比较方式、时间缺失与异常状态<br>W09 |
| `sshKeyFile` | `src/sshKeyFile.ts` | 13 | 1 | 5 | 文件大小验证、选择器重置及读取错误<br>W05 W06 |
| `startApp` | `src/startApp.ts` | 53 | 2 | 35 | 清理旧入口、注册服务工作线程和装载 Vue 应用<br>W01 W02 W15 W16 W24 |
| `startupShell` | `src/startupShell.ts` | 25 | 1 | 13 | 维持或重建首屏和手动重载锚点<br>W01 |
| `tableClipboard` | `src/tableClipboard.ts` | 13 | 1 | 3 | 制表分隔、单元格换行合并和公式前缀文本化<br>W13 W19 |
| `terminalResume` | `src/terminalResume.ts` | 23 | 1 | 7 | 固定端点和原始 ID 的 Bash 与 PowerShell 参数格式<br>W07 W10 W23 |
| `transcript` | `src/transcript.ts` | 139 | 3 | 36 | 触发导出确认，生成已加载视图 JSON 并撤销临时 URL<br>W12 W14 W17 |
| `turnTiming` | `src/turnTiming.ts` | 31 | 2 | 6 | 运行时长、完成轮次和任务目标时间格式化<br>W14 W19 |
| `types` | `src/types.ts` | 109 | 5 | 21 | 消息页及轮次校验与缺省状态<br>W08 W09 W12 W13 W14 W16 W17 W18 W19 W20 W22 |
| `useLogout` | `src/useLogout.ts` | 102 | 1 | 47 | 退出时锁定页面，确认、读取和显式重试分离<br>W02 W03 |
| `viewport` | `src/viewport.ts` | 44 | 1 | 21 | 可视区快照、窗口滚动监听和逐帧合并工具<br>W03 W07 W10 W15 W18 W23 W24 |
| `ComposerStatus` | `src/workspace/ComposerStatus.vue` | 86 | 6 | 36 | 输入区显示当前执行时间、重试信息及 Plan 入口<br>W14 W17 W19 |
| `DirectoryBrowser` | `src/workspace/DirectoryBrowser.vue` | 317 | 9 | 147 | SFTP 浏览组件、隐藏项、面包屑和请求状态<br>W11 |
| `FullscreenIcon` | `src/workspace/FullscreenIcon.vue` | 17 | 1 | 6 | 全屏按钮两种状态图形<br>W07 |
| `InteractionCenter` | `src/workspace/InteractionCenter.vue` | 258 | 6 | 87 | 会话内交互的身份范围、可用状态与刷新生命周期<br>W18 |
| `OperationHistoryPanel` | `src/workspace/OperationHistoryPanel.vue` | 264 | 7 | 147 | 范围、状态和回执动作的中文说明<br>W21 W24 |
| `PlanActions` | `src/workspace/PlanActions.vue` | 87 | 3 | 43 | 阶段请求、应用和账号计划工具的互斥与侧滑保护<br>W17 W19 |
| `PlanModeSwitch` | `src/workspace/PlanModeSwitch.vue` | 67 | 2 | 23 | 输入区与工作计划浮窗共用的 Plan 模式开关、修订提示、半选和锁定状态<br>W19 |
| `PlanRelease` | `src/workspace/PlanRelease.vue` | 140 | 3 | 61 | 原会话卸载的状态、限制、确认和锁定生命周期<br>W19 |
| `PlanToolSettings` | `src/workspace/PlanToolSettings.vue` | 208 | 5 | 91 | 账号计划工具、配置读取和回执状态向任务窗口提供返回限制<br>W06 W19 |
| `PlanWindow` | `src/workspace/PlanWindow.vue` | 143 | 4 | 59 | 计划非模态浮窗初始焦点、拖动指针捕获、上报位置<br>W19 |
| `ReplyNavigation` | `src/workspace/ReplyNavigation.vue` | 175 | 3 | 61 | 以当前长回复内的相对阅读进度导航<br>W12 |
| `SessionManagement` | `src/workspace/SessionManagement.vue` | 416 | 11 | 186 | 会话菜单参数、异步载入、可用状态和共享设置端口<br>W07 W09 W10 W12 W19 W21 W23 W24 |
| `SessionMenuEditor` | `src/workspace/SessionMenuEditor.vue` | 359 | 5 | 132 | 选定的菜单、初始顺序和远端修改冲突判断<br>W07 W24 |
| `SessionMenuFrame` | `src/workspace/SessionMenuFrame.vue` | 191 | 4 | 66 | 菜单焦点、计划与目标返回时原按钮恢复及失效回退<br>W07 W10 W19 W24 |
| `SessionWorkspace` | `src/workspace/SessionWorkspace.vue` | 3679 | 133 | 1444 | 工作台入口依赖、领域状态与嵌套面板<br>W02 W03 W04 W05 W06 W07 W08 W09 W10 W11 W12 W13 W14 W15 W16 W17 W18 W19 W20 W21 W22 W23 W24 |
| `SshTerminal` | `src/workspace/SshTerminal.vue` | 206 | 7 | 79 | 会话作用域、终端面板及可见槽位<br>W23 W24 |
| `TaskGoal` | `src/workspace/TaskGoal.vue` | 416 | 10 | 158 | 目标详情、修改能力、启动结果和编辑状态<br>W13 W19 |
| `TaskPlan` | `src/workspace/TaskPlan.vue` | 232 | 6 | 79 | 当前会话工作计划、目标预览动作与共享开合记录<br>W13 W19 |
| `TaskProgress` | `src/workspace/TaskProgress.vue` | 720 | 17 | 253 | 分区上下文、会话权限、模式控制与返回回调<br>W19 |
| `TaskProposal` | `src/workspace/TaskProposal.vue` | 28 | 1 | 19 | 方案折叠、截断及复用消息正文的 Markdown 渲染<br>W13 W19 |
| `TerminalKeyboard` | `src/workspace/TerminalKeyboard.vue` | 233 | 10 | 93 | 按键组件的输入模式、修饰、禁用条件及切换和按下事件<br>W23 |
| `TerminalPane` | `src/workspace/TerminalPane.vue` | 1393 | 36 | 476 | 终端配置、槽位、替换条件、复制和粘贴状态<br>W23 W24 |
| `UpdateProgress` | `src/workspace/UpdateProgress.vue` | 92 | 4 | 29 | 安装子阶段与状态优先级<br>W24 |
| `WorkspaceChatHeader` | `src/workspace/WorkspaceChatHeader.vue` | 196 | 2 | 82 | 会话标题、状态、工作计划、终端和导航入口<br>W03 W07 W08 W18 W19 W23 |
| `WorkspaceFrame` | `src/workspace/WorkspaceFrame.vue` | 141 | 3 | 75 | 双栏、模态不可操作区和抽屉手势<br>W03 W07 W09 W12 W13 W14 W15 W16 W18 W19 W23 W24 |
| `WorkspaceListActions` | `src/workspace/WorkspaceListActions.vue` | 126 | 3 | 67 | 窄屏输入设备识别、快捷按钮位置和可访问名称<br>W08 W09 W10 |
| `WorkspaceListHeader` | `src/workspace/WorkspaceListHeader.vue` | 30 | 1 | 21 | 手机账户入口、列表标题、扫描状态和操作区<br>W03 W04 W06 W07 W08 W09 W19 W22 W24 |
| `WorkspaceModal` | `src/workspace/WorkspaceModal.vue` | 27 | 1 | 21 | 共用模态层的焦点循环、关闭和返回入口<br>W05 W06 W07 W10 W12 W13 W14 W15 W16 W17 W18 W19 W20 W21 W23 W24 |
| `WorkspacePanel` | `src/workspace/WorkspacePanel.vue` | 88 | 1 | 39 | 工作区面板遮罩、关闭锁、移动焦点和插槽<br>W04 W05 W06 W07 W21 W24 |
| `WorkspaceSessionFilters` | `src/workspace/WorkspaceSessionFilters.vue` | 47 | 1 | 29 | 选择筛选方式与动态选项<br>W09 |
| `WorkspaceTabs` | `src/workspace/WorkspaceTabs.vue` | 85 | 1 | 31 | 共享可循环标签栏，方向键、首尾跳转与受控焦点<br>W04 W07 W24 |
| `WorkspaceTranscript` | `src/workspace/WorkspaceTranscript.vue` | 307 | 11 | 137 | 共享阅读器、渲染项、活动记录及本地投递事件<br>W07 W12 W13 W14 W16 W17 W18 W19 |
| `appearanceStore` | `src/workspace/appearanceStore.ts` | 269 | 10 | 88 | 个人设置、勿扰和菜单共享修订，保存冲突及失败复核<br>W03 W07 W09 W12 W18 W20 W22 W23 W24 |
| `assetRefresh` | `src/workspace/assetRefresh.ts` | 53 | 3 | 25 | 断线恢复后的当前构建指纹及探测清理<br>W01 W15 W17 W18 W22 W24 |
| `catalogRefresh` | `src/workspace/catalogRefresh.ts` | 34 | 1 | 6 | 多设备队列、首选目标、按深度续页与游标推进<br>W08 |
| `chatFullscreen` | `src/workspace/chatFullscreen.ts` | 35 | 1 | 10 | 窗口内全屏和阅读锚点保留<br>W07 W12 W13 W14 W18 |
| `commandStore` | `src/workspace/commandStore.ts` | 629 | 14 | 143 | 命令类型与依赖接口、协作模式提示<br>W07 W15 W16 W17 W18 W19 W20 W21 W22 |
| `desktopRail` | `src/workspace/desktopRail.ts` | 58 | 1 | 22 | 悬停预览、账户菜单接续、固定与收起、布局切换清理<br>W07 |
| `draftsStore` | `src/workspace/draftsStore.ts` | 148 | 5 | 35 | 按目标、代次与原始会话号隔离本页文本和附件<br>W15 W16 W17 |
| `historyWindow` | `src/workspace/historyWindow.ts` | 74 | 2 | 22 | 消息时间线的顶部和中间收起状态<br>W12 W13 W14 W17 |
| `interactionSnapshotReads` | `src/workspace/interactionSnapshotReads.ts` | 89 | 3 | 19 | 同范围、同版本待办快照读取的共用与超时<br>W18 |
| `lifecycleStore` | `src/workspace/lifecycleStore.ts` | 405 | 8 | 82 | 生命周期写入、批次成员、定位日志与核对策略<br>W10 W21 |
| `openSessionHistory` | `src/workspace/openSessionHistory.ts` | 66 | 1 | 18 | 会话定位保存在当前页历史，身份验证及失效清理<br>W07 |
| `operationHistory` | `src/workspace/operationHistory.ts` | 84 | 3 | 18 | 汇总命令和生命周期两类本地记录<br>W10 W21 |
| `operationJournal` | `src/workspace/operationJournal.ts` | 157 | 4 | 37 | 仅匹配唯一的受限回执原始定位<br>W10 W17 W18 W19 W20 W21 |
| `outgoingMessages` | `src/workspace/outgoingMessages.ts` | 332 | 11 | 79 | 页面内发送预览、异步回答与队列显示的数据结构，关联真实操作和轮次<br>W15 W16 W17 W18 |
| `planMode` | `src/workspace/planMode.ts` | 189 | 4 | 43 | 进度更新资格、选择信号与模式提示生命周期<br>W17 W19 |
| `preferencesStore` | `src/workspace/preferencesStore.ts` | 283 | 9 | 66 | 工作区内按代次维护偏好、顺序、已读和账户作用域<br>W03 W07 W08 W09 W10 W12 W22 |
| `prepareAttachments` | `src/workspace/prepareAttachments.ts` | 102 | 5 | 48 | 串行解码光栅图，检查原图限制和允许类型<br>W16 |
| `projectFileUpload` | `src/workspace/projectFileUpload.ts` | 134 | 5 | 38 | 独立工程上传状态与原文件提议<br>W16 W17 |
| `readFailure` | `src/workspace/readFailure.ts` | 11 | 1 | 3 | 设备读取、限流、连接变化和超时的可见说明<br>W08 W18 |
| `readSlots` | `src/workspace/readSlots.ts` | 51 | 2 | 20 | 全局和分目标普通读取并发限制<br>W08 W11 W12 W18 W20 W22 |
| `readingPositions` | `src/workspace/readingPositions.ts` | 230 | 6 | 57 | 本标签页最近阅读位置和容量限制<br>W12 |
| `receiptChecks` | `src/workspace/receiptChecks.ts` | 72 | 3 | 30 | 每个操作号一个作业，显隐切换与取消<br>W10 W17 W18 W19 W20 W21 |
| `serviceUpdates` | `src/workspace/serviceUpdates.ts` | 195 | 5 | 49 | 更新状态、忙碌判定与检查文案<br>W24 |
| `sessionBatchStore` | `src/workspace/sessionBatchStore.ts` | 261 | 6 | 51 | 偏好与会话管理共享批量选区及结果类型<br>W09 W10 W21 |
| `sessionCatalogStore` | `src/workspace/sessionCatalogStore.ts` | 147 | 5 | 32 | 行投影与已验证定位<br>W07 W08 W09 W10 W18 W20 |
| `sessionDialogs` | `src/workspace/sessionDialogs.ts` | 74 | 4 | 29 | 会话详情、历史搜索、模型权限与额度面板的唯一当前范围<br>W07 W12 W20 |
| `sessionInspector` | `src/workspace/sessionInspector.ts` | 138 | 5 | 30 | 会话内匹配、已展开文字与阅读器共享状态<br>W07 W12 W13 W14 W16 |
| `sessionInteractionStore` | `src/workspace/sessionInteractionStore.ts` | 624 | 12 | 89 | 工作台持有的待办索引、工作区回调及读写权限依赖<br>W10 W12 W15 W17 W18 |
| `sessionListStore` | `src/workspace/sessionListStore.ts` | 143 | 6 | 56 | 目录状态、筛选维度与当前排序<br>W07 W08 W09 W10 W24 |
| `sessionManagementStore` | `src/workspace/sessionManagementStore.ts` | 403 | 9 | 100 | 菜单操作、连接可用性和生命周期端口<br>W07 W10 W11 W19 W20 W21 W22 W23 |
| `sessionMessageTimes` | `src/workspace/sessionMessageTimes.ts` | 174 | 4 | 38 | 过滤后会话缺失时间、排序与可见需求<br>W08 W09 |
| `sessionPaginationStore` | `src/workspace/sessionPaginationStore.ts` | 215 | 5 | 45 | 当前目录中的分页许可、游标和目标<br>W08 W09 |
| `sessionPresentation` | `src/workspace/sessionPresentation.ts` | 16 | 1 | 8 | 目录头像截取和状态文案<br>W08 W19 |
| `sessionReorderStore` | `src/workspace/sessionReorderStore.ts` | 110 | 5 | 41 | 同置顶层的可移动行、保存中状态和列表代次<br>W07 W09 |
| `sessionSearch` | `src/workspace/sessionSearch.ts` | 110 | 2 | 26 | 关键词规范化、当前目录字段匹配和候选集<br>W09 |
| `terminalSocket` | `src/workspace/terminalSocket.ts` | 69 | 3 | 27 | 独立设备认证的同源终端连接<br>W23 |
| `terminalStatus` | `src/workspace/terminalStatus.ts` | 145 | 6 | 41 | 终端状态中文名和槽位格式校验<br>W23 |
| `terminalWorkspace` | `src/workspace/terminalWorkspace.ts` | 157 | 6 | 52 | 目标、登录设备、终端开关及当前管理范围的依赖声明<br>W07 W23 |
| `timelineBudget` | `src/workspace/timelineBudget.ts` | 201 | 4 | 37 | 按不可变轮次的序列化大小统计当前聊天预算<br>W12 |
| `timelineCache` | `src/workspace/timelineCache.ts` | 141 | 3 | 31 | 暂存消息投影字段和独立视图容量限制<br>W12 |
| `touchNavigation` | `src/workspace/touchNavigation.ts` | 230 | 2 | 74 | 聊天菜单、任务窗口与导航单指识别、边缘和交互控件保护、动画及手势回弹<br>W07 W08 W09 W10 W19 W23 |
| `transcriptStore` | `src/workspace/transcriptStore.ts` | 984 | 18 | 204 | 选中会话阅读状态、有序历史段、失败边界和分段缺口<br>W07 W09 W12 W13 W14 W15 W16 W17 W20 W22 W24 |
| `transcriptSync` | `src/workspace/transcriptSync.ts` | 103 | 3 | 22 | 接入当前会话的历史和实时诊断<br>W06 W12 W17 W22 |
| `usageStore` | `src/workspace/usageStore.ts` | 59 | 2 | 22 | 工作台内按目标和代次缓存、失效与中止在途读取<br>W08 W20 |
| `workspaceSync` | `src/workspace/workspaceSync.ts` | 67 | 3 | 22 | 工作台事件分派及勿扰或菜单修订触发的个人设置复核<br>W07 W08 W09 W12 W15 W17 W18 W19 W20 W22 W24 |
| `workspaceViewport` | `src/workspace/workspaceViewport.ts` | 53 | 1 | 9 | 可视高度、键盘和缩放时抽屉适配<br>W07 |

## 公共样式（4）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `browser-chrome` | `src/browser-chrome.css` | 49 | 2 | 9 | 文档浅色与暗色背景、浏览器栏颜色变量<br>W01 W24 |
| `style` | `src/style.css` | 1617 | 16 | 314 | 原生按钮、输入框、通用状态色和未读提示<br>W01 W02 W03 W07 W08 W09 W10 W12 W13 W14 W15 W16 W17 W18 W24 |
| `theme` | `src/theme.css` | 1498 | 17 | 329 | 主题变量、控件和边框配色<br>W01 W07 W08 W09 W10 W12 W13 W14 W15 W16 W17 W18 W19 W24 |
| `workspace-ui` | `src/workspace-ui.css` | 613 | 14 | 196 | 目录标题、置顶和悬停样式，保持选中行原底色<br>W02 W03 W07 W08 W09 W10 W12 W13 W14 W15 W16 W17 W18 W19 W22 W24 |

## 静态资源（4）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `icon-192` | `public/icons/icon-192.png` | 1 | 1 | 1 | Apple 主屏幕、普通安装和系统通知所用 192 像素图标<br>W01 W24 |
| `icon-512` | `public/icons/icon-512.png` | 1 | 1 | 1 | 用于普通及可裁切安装场景的 512 像素图标<br>W24 |
| `icon` | `public/icons/icon.svg` | 1 | 1 | 1 | 图标路由允许的公开矢量文件，安装清单和通知未直接引用<br>W24 |
| `manifest` | `public/manifest.webmanifest` | 1 | 1 | 1 | 应用标识、安装名称、独立启动窗口范围、主题色及图标声明<br>W01 W24 |

## 生成契约（1）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `generated-api-v2` | `src/generated-api-v2.ts` | 17621 | 5 | 777 | 从 v2 OpenAPI 生成的路径和方法映射，运行时不产生请求<br> |

## 许可声明（2）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `pele-license` | `public/assets/pele-license.txt` | 40 | 1 | 1 | 流程图依赖的随包许可，未提供业务操作<br>W13 |
| `xterm-license` | `public/assets/xterm-license.txt` | 41 | 1 | 1 | 终端组件的随包许可，未提供业务操作<br>W23 |

## 回归测试（91）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `auth-call-inventory` | `tests/auth-call-inventory.mjs` | 100 | 1 | 17 | 身份读写调用点与数量预算的静态校验<br>W02 |
| `auth-coordinator` | `tests/auth-coordinator.mjs` | 203 | 1 | 41 | 共享读取、独立取消、身份代次和过期调度<br>W02 |
| `auth-schedule-baseline` | `tests/auth-schedule-baseline.mjs` | 527 | 1 | 25 | 身份网络预算和各场景固定样本<br>W02 W08 W12 W18 W22 |
| `browser-receipts` | `tests/browser-receipts.mjs` | 538 | 1 | 52 | Python 回环双页联调，含菜单与排序同步、浏览器对账和合成事件<br>W02 W07 W09 W11 W17 W18 W19 W21 W22 W24 |
| `clipboard-images` | `tests/clipboard-images.mjs` | 84 | 1 | 16 | 合成剪贴板光栅图像和粘贴行为<br>W16 |
| `composer.test` | `tests/commercial-ui/composer.test.mjs` | 724 | 1 | 132 | 输入框自动折行、方向键、召回历史及退出编辑<br>W15 W16 W17 |
| `domain.test` | `tests/commercial-ui/domain.test.mjs` | 451 | 1 | 87 | 提交状态和操作日志单元用例<br>W10 W15 W17 W18 W19 W21 W22 |
| `interaction-version.test` | `tests/commercial-ui/interaction-version.test.mjs` | 403 | 1 | 63 | 请求版本为空、过期及不支持的决定<br>W18 W24 |
| `receipts.test` | `tests/commercial-ui/receipts.test.mjs` | 466 | 1 | 61 | 原操作和会话与回执一致性<br>W10 W17 W18 W19 W21 |
| `composer-geometry` | `tests/composer-geometry.mjs` | 69 | 1 | 7 | 长草稿、附件与编辑区几何断言<br>W15 W16 |
| `domain` | `tests/domain.mjs` | 1279 | 1 | 221 | 身份、目录、历史窗口及实时归并等领域断言<br>W01 W02 W06 W07 W08 W09 W10 W12 W14 W18 W19 W20 W21 W22 W24 |
| `feedback` | `tests/feedback.mjs` | 105 | 1 | 15 | 反馈外链、本地诊断、更新权限和窄屏<br>W24 |
| `fixture-assets` | `tests/fixture-assets.mjs` | 69 | 1 | 13 | 检查模拟部署内容及构建资源<br>W01 W02 |
| `interaction-latency` | `tests/interaction-latency.mjs` | 232 | 1 | 9 | 结构化交互响应时延专项<br>W18 |
| `interaction-performance` | `tests/interaction-performance.mjs` | 282 | 1 | 14 | 多卡片窗口渲染与更新专项<br>W18 |
| `katex-metrics` | `tests/katex-metrics.mjs` | 75 | 1 | 11 | KaTeX 字形及两种渲染结果一致性<br>W13 |
| `local-performance-budget` | `tests/local-performance-budget.mjs` | 54 | 1 | 17 | 身份基线调用预算与本机耗时汇总<br>W02 |
| `logout` | `tests/logout.mjs` | 93 | 1 | 27 | 多端登录状态退出及隔离<br>W02 |
| `measure-browser` | `tests/measure-browser.mjs` | 84 | 1 | 11 | Python 回环注入下的浏览器耗时测量<br>W02 W12 W17 W18 W22 |
| `notification-worker` | `tests/notification-worker.mjs` | 102 | 1 | 16 | 服务工作线程显示通知前的设备校验与安装定位<br>W02 W24 |
| `portable-upgrade` | `tests/portable-upgrade.mjs` | 93 | 1 | 21 | 部署切换和旧客户端升级路径<br>W01 W02 W07 W24 |
| `reading-positions` | `tests/reading-positions.mjs` | 253 | 1 | 48 | 阅读位置节流和写入确认的幂等性<br>W12 |
| `retained-assets` | `tests/retained-assets.mjs` | 178 | 1 | 28 | 保留旧指纹资源的预览、冲突及重复运行<br>W01 W24 |
| `session-list-store` | `tests/session-list-store.mjs` | 2427 | 1 | 332 | 列表投影、排序合并、已读与重排互斥、目录分页和偏好复核<br>W07 W08 W09 W10 W11 W12 W15 W18 W21 W22 W23 W24 |
| `shared-login-https` | `tests/shared-login-https.mjs` | 61 | 1 | 8 | 私有 HTTPS 登录共享验证<br>W02 |
| `startup-layout` | `tests/startup-layout.mjs` | 32 | 1 | 5 | 引导等待期与首屏布局断言<br>W01 W02 |
| `status-geometry` | `tests/status-geometry.mjs` | 26 | 1 | 3 | 状态提示与原生按钮几何断言<br>W06 W08 W18 W24 |
| `tab-sessions` | `tests/tab-sessions.mjs` | 405 | 1 | 81 | 多标签页设备身份同步与冲突<br>W01 W02 W06 W22 W24 |
| `terminal-https` | `tests/terminal-https.mjs` | 202 | 1 | 35 | 私有 HTTPS 上的独立终端回显验证<br>W23 |
| `theme` | `tests/theme.mjs` | 246 | 1 | 11 | 公共登录页和工作台切换主题<br>W01 W02 W24 |
| `timeline-performance` | `tests/timeline-performance.mjs` | 533 | 1 | 29 | 合成时间线性能基准<br>W12 W14 |
| `workspace-accessibility` | `tests/workspace-accessibility.mjs` | 85 | 1 | 15 | 本地浏览器无障碍扫描和键盘验证<br>W07 W15 W18 W24 |
| `workspace-domains` | `tests/workspace-domains.mjs` | 39 | 1 | 35 | 分域浏览器用例汇总入口<br>W07 W08 W12 W18 W22 |
| `workspace-landscape` | `tests/workspace-landscape.mjs` | 354 | 1 | 33 | 触屏横屏、视觉视口、键盘与滚动区<br>W07 W12 W15 W16 W18 W24 |
| `workspace-platform` | `tests/workspace-platform.mjs` | 105 | 1 | 11 | Windows 环境选择与当前标签页作用域内的草稿恢复<br>W05 W06 W08 W11 W15 |
| `workspace-read-samples` | `tests/workspace-read-samples.mjs` | 61 | 1 | 6 | 合成会话切换、实时消息及渲染帧采样<br>W08 W12 W22 |
| `workspace-read` | `tests/workspace-read.mjs` | 38 | 1 | 19 | 跨模块完整工作台浏览器旅程<br>W02 W03 W06 W07 W08 W09 W10 W12 W15 W17 W18 W20 W21 W22 |
| `accessible-controls` | `tests/workspace/accessible-controls.mjs` | 490 | 1 | 80 | 有名称控件、焦点和辅助操作<br>W07 W08 W12 W13 W15 W18 W20 W23 W24 |
| `account-devices` | `tests/workspace/account-devices.mjs` | 337 | 1 | 95 | 账户面板、设备登记及连接入口<br>W03 W04 W05 W06 W15 |
| `appearance` | `tests/workspace/appearance.mjs` | 249 | 1 | 10 | 系统与手工主题、浏览器栏和布局联动<br>W01 W07 W24 |
| `catalog-availability` | `tests/workspace/catalog-availability.mjs` | 183 | 1 | 45 | 目录受压、拒绝、待交互状态、跨端重试及历史可用性<br>W08 W09 W12 W18 W22 |
| `catalog-chat` | `tests/workspace/catalog-chat.mjs` | 354 | 1 | 60 | 目录进入聊天、历史展示和实时更新<br>W03 W07 W08 W09 W12 W13 W14 W15 W17 W18 W20 W22 W24 |
| `catalog-paging` | `tests/workspace/catalog-paging.mjs` | 84 | 1 | 11 | 刷新、追加目录、游标和滚动<br>W08 W09 W22 |
| `catalog-refresh` | `tests/workspace/catalog-refresh.mjs` | 96 | 1 | 15 | 待交互索引优先更新与目录合并<br>W08 W09 W18 W22 |
| `catalog-search` | `tests/workspace/catalog-search.mjs` | 109 | 1 | 19 | 名称、路径、设备、编号与消息检索<br>W08 W09 W12 |
| `chat-refresh` | `tests/workspace/chat-refresh.mjs` | 390 | 1 | 67 | 消息渲染、更新恢复、手机表头服务提示及布局切换<br>W06 W10 W12 W13 W15 W22 W24 |
| `connection-status` | `tests/workspace/connection-status.mjs` | 28 | 1 | 5 | 账号徽标连接状态与会话状态区分<br>W03 W06 W07 |
| `connections` | `tests/workspace/connections.mjs` | 787 | 1 | 133 | 连接检索、详情、凭据、操作确认及计划工具设置<br>W03 W05 W06 W07 W08 W10 W19 |
| `creation-name` | `tests/workspace/creation-name.mjs` | 184 | 1 | 29 | 新建时命名、确认和结果提示<br>W10 |
| `delivery` | `tests/workspace/delivery.mjs` | 357 | 1 | 62 | 即时预览、回显和多种交付状态<br>W13 W14 W16 W17 W20 W21 |
| `directory-browser` | `tests/workspace/directory-browser.mjs` | 276 | 1 | 46 | 不同平台目录浏览与新建<br>W10 W11 |
| `echo-identity` | `tests/workspace/echo-identity.mjs` | 350 | 1 | 44 | 原生回显归属及环境变化后的预览<br>W15 W16 W17 W21 |
| `execution-search` | `tests/workspace/execution-search.mjs` | 318 | 1 | 39 | 扩展执行项、查找和历史前插后的定位<br>W12 W14 W22 |
| `flowcharts` | `tests/workspace/flowcharts.mjs` | 294 | 1 | 41 | 流程图解析和渲染交互<br>W13 |
| `history-activity` | `tests/workspace/history-activity.mjs` | 230 | 1 | 26 | 历史会话与活动条目显示<br>W08 W12 W14 |
| `history-availability` | `tests/workspace/history-availability.mjs` | 332 | 1 | 51 | 加载失败、恢复、撤权和目标切换<br>W12 W22 |
| `history-window` | `tests/workspace/history-window.mjs` | 183 | 1 | 30 | 超长历史窗口、游标边界、断点与跳转<br>W12 W22 |
| `interaction-delivery` | `tests/workspace/interaction-delivery.mjs` | 452 | 1 | 54 | 手机附件、异步关闭问题与失败处置<br>W12 W16 W17 W18 |
| `interactions-settings` | `tests/workspace/interactions-settings.mjs` | 399 | 1 | 32 | 结构化请求、审批和后续执行设置<br>W18 W19 W20 W21 |
| `lifecycle` | `tests/workspace/lifecycle.mjs` | 306 | 1 | 76 | 目录中的会话生命周期<br>W07 W08 W09 W10 W11 W12 W15 W21 |
| `message-preflight` | `tests/workspace/message-preflight.mjs` | 24 | 1 | 2 | 消息发送前控件状态和当前轮次复核<br>W17 W19 W20 W21 |
| `mobile-creation` | `tests/workspace/mobile-creation.mjs` | 58 | 1 | 16 | 手机按设备或状态筛选后创建、返回和刷新<br>W07 W09 W10 W11 |
| `mobile-interactions` | `tests/workspace/mobile-interactions.mjs` | 363 | 1 | 61 | 手机菜单、待办、下拉扫描与返回会话核验后恢复草稿<br>W07 W08 W09 W10 W15 W18 |
| `multi-device` | `tests/workspace/multi-device.mjs` | 295 | 1 | 24 | 双端确认隔离和延迟<br>W08 W12 W15 W18 W21 W22 |
| `notifications` | `tests/workspace/notifications.mjs` | 238 | 1 | 32 | 授权通知票据、会话定位及清理<br>W02 W08 W18 W24 |
| `operation-receipts` | `tests/workspace/operation-receipts.mjs` | 171 | 1 | 39 | 操作回执、并发轮次和未知结果<br>W06 W17 W18 W21 |
| `outgoing` | `tests/workspace/outgoing.mjs` | 399 | 1 | 75 | 在途请求、乐观展示、异常与重试<br>W16 W17 W18 W21 |
| `personal-sync` | `tests/workspace/personal-sync.mjs` | 522 | 1 | 59 | 个人偏好和远端更新合并<br>W07 W09 W12 W22 W24 |
| `plan-mode` | `tests/workspace/plan-mode.mjs` | 1603 | 1 | 299 | 计划模式切换、方案采纳及目标启动<br>W08 W10 W17 W19 W20 W21 |
| `preferences-commands` | `tests/workspace/preferences-commands.mjs` | 293 | 1 | 44 | 偏好和指令操作旅程<br>W09 W14 W15 W16 W17 W18 W21 W24 |
| `prompt-library` | `tests/workspace/prompt-library.mjs` | 119 | 1 | 32 | 常用提示词顺序、键盘和持久化<br>W03 W15 |
| `question-cards` | `tests/workspace/question-cards.mjs` | 451 | 1 | 80 | 结构化问题卡和逐题作答<br>W08 W18 |
| `read-pressure` | `tests/workspace/read-pressure.mjs` | 194 | 1 | 35 | 临时压力下的读请求和恢复<br>W08 W12 W18 W22 |
| `read-recovery` | `tests/workspace/read-recovery.mjs` | 207 | 1 | 30 | 页面隐藏与恢复、位置和原生重连<br>W07 W08 W12 W14 W17 W18 W22 |
| `reading` | `tests/workspace/reading.mjs` | 1073 | 1 | 150 | 全屏、可读宽度和阅读时保留输入<br>W07 W10 W12 W13 W15 W17 W22 |
| `recovery-markers` | `tests/workspace/recovery-markers.mjs` | 235 | 1 | 18 | 重新打开操作结果与待核对标记<br>W10 W17 W21 |
| `registration` | `tests/workspace/registration.mjs` | 70 | 1 | 36 | 注册、找回和账户管理<br>W02 W03 W04 |
| `service-updates` | `tests/workspace/service-updates.mjs` | 270 | 1 | 53 | 服务版本选择、安装及更新状态<br>W06 W24 |
| `session-actions` | `tests/workspace/session-actions.mjs` | 287 | 1 | 58 | 新建、恢复和目录操作<br>W08 W09 W10 W11 W12 W17 W18 |
| `session-list` | `tests/workspace/session-list.mjs` | 178 | 1 | 5 | 目录筛选、排序、分组和选择<br>W08 W09 |
| `session-menu` | `tests/workspace/session-menu.mjs` | 251 | 1 | 62 | 自定义会话菜单、移动全屏及横屏、拖动与键盘、空配置和同值同步<br>W07 W10 W24 |
| `session-preferences` | `tests/workspace/session-preferences.mjs` | 371 | 1 | 55 | 会话偏好与跨端静音<br>W07 W09 W18 W20 W22 W24 |
| `session-scope` | `tests/workspace/session-scope.mjs` | 431 | 1 | 67 | 桌面菜单展开、内外焦点、同名会话隔离、置顶和查找<br>W07 W08 W09 W10 W12 W14 W24 |
| `session-selection` | `tests/workspace/session-selection.mjs` | 636 | 1 | 81 | 行选中与批量样式、触摸滚动、跨设备拖动、隐藏排名和已读同步<br>W07 W08 W09 W10 W12 W14 |
| `shared-preferences` | `tests/workspace/shared-preferences.mjs` | 102 | 1 | 19 | 跨设备共享账号字段及两份菜单设置，独立窗口状态<br>W07 W09 W22 W24 |
| `shell` | `tests/workspace/shell.mjs` | 525 | 1 | 59 | 登录后工作台外框、导航和布局<br>W02 W03 W04 W07 W08 W09 W10 W18 W24 |
| `target-changes` | `tests/workspace/target-changes.mjs` | 276 | 1 | 41 | 切换目标清除旧目录和模型选择<br>W05 W06 W08 W10 W11 W12 W14 W15 W20 W22 |
| `task-progress` | `tests/workspace/task-progress.mjs` | 1676 | 1 | 343 | 桌面和手机点击正文或空白收起计划，计划浮窗、检查项、子智能体、目标附件和回执<br>W07 W12 W16 W19 W21 |
| `terminal-keyboard` | `tests/workspace/terminal-keyboard.mjs` | 235 | 1 | 52 | 触控按键输出、输入模式与焦点、异步粘贴保护、输入法及视口变化<br>W23 |
| `terminal` | `tests/workspace/terminal.mjs` | 1222 | 1 | 179 | 持久实例、连接、错误和目标变更<br>W06 W23 |
| `timeline-cache` | `tests/workspace/timeline-cache.mjs` | 274 | 1 | 36 | 跨目标时间线缓存、恢复与回收<br>W07 W12 W22 |

## 隔离夹具（16）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `fixture-browser` | `tests/fixture-browser.mjs` | 24 | 1 | 6 | 切换浏览器内核及隔离运行参数<br>W01 |
| `fixture-deployment` | `tests/fixture-deployment.mjs` | 17 | 1 | 2 | 构造浏览器测试所需的 v2 部署响应<br>W01 W02 W23 |
| `auth-call-budget` | `tests/fixtures/auth-call-budget.json` | 19 | 1 | 1 | 固定身份调用点和允许次数<br>W02 |
| `browser-theme-sampling` | `tests/fixtures/browser-theme-sampling.html` | 140 | 1 | 1 | 独立主题取色对照页，未纳入生产入口<br>W24 |
| `interaction-latency` | `tests/fixtures/interaction-latency.html` | 11 | 1 | 1 | 待办时延采样的独立挂载页<br>W18 |
| `interaction-latency` | `tests/fixtures/interaction-latency.ts` | 80 | 1 | 25 | 构造待交互状态和提交响应以采样时延<br>W18 |
| `interaction-performance` | `tests/fixtures/interaction-performance.html` | 11 | 1 | 1 | 多交互窗口负载挂载页<br>W18 |
| `interaction-performance` | `tests/fixtures/interaction-performance.ts` | 171 | 1 | 29 | 构造多窗口请求与渲染计数<br>W18 |
| `live-transcript` | `tests/live-transcript.mjs` | 378 | 1 | 41 | 注入合成实时历史与增量帧<br>W12 W13 W14 W22 |
| `session-filter` | `tests/session-filter.mjs` | 16 | 1 | 2 | 封装两阶段筛选及归档视图测试操作<br>W08 W09 |
| `session-inspection` | `tests/session-inspection.mjs` | 101 | 1 | 31 | 全部操作和常用操作定位、手机全屏、删除确认及会话检查<br>W07 W09 W10 W12 |
| `fixture-assets` | `tests/workspace/fixture-assets.mjs` | 121 | 1 | 8 | 在单次测试内固定构建资源<br>W01 |
| `fixture` | `tests/workspace/fixture.mjs` | 1854 | 1 | 45 | 浏览器、目录、会话、接口和事件的本地模拟服务<br>W01 W02 W03 W04 W05 W06 W08 W10 W12 W17 W18 W21 W22 W23 W24 |
| `logged-in` | `tests/workspace/logged-in.mjs` | 11 | 1 | 5 | 完成模拟登录后传递上下文<br>W02 |
| `login` | `tests/workspace/login.mjs` | 30 | 1 | 6 | 构造新用户登录与首次强制改密流程并校验读取顺序<br>W02 W03 |
| `touch` | `tests/workspace/touch.mjs` | 38 | 1 | 5 | Chromium 真触摸事件流模拟和可取消的页面横滑测试辅助函数<br>W07 W09 W19 W23 |

## 构建工具（5）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `check-build-budget` | `scripts/check-build-budget.mjs` | 212 | 1 | 56 | 分块、字体和压缩体积预算<br>W01 W13 W23 |
| `compress-assets` | `scripts/compress-assets.mjs` | 17 | 1 | 8 | 构建时压缩带指纹的静态脚本与样式<br>W01 |
| `prepare-portable-release` | `scripts/prepare-portable-release.mjs` | 53 | 1 | 20 | 核对便携版本前后构建并记录静态资源保留情况<br>W01 W24 |
| `retain-assets` | `scripts/retain-assets.mjs` | 261 | 1 | 30 | 筛选可保留的静态文件并验证历史来源<br>W01 W24 |
| `vite.config` | `vite.config.ts` | 205 | 6 | 21 | 注入首屏调色板和同步主题引导<br>W01 W07 W13 W24 |

## 工程配置（4）

| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |
|---|---|---:|---:|---:|---|
| `.prettierrc` | `.prettierrc.json` | 1 | 1 | 1 | 格式化约束，不随应用装载<br> |
| `package-lock` | `package-lock.json` | 2256 | 1 | 1 | npm 安装锁及依赖来源，不提供可操作页面<br> |
| `package` | `package.json` | 60 | 1 | 1 | 工程命令、依赖及开发工具版本<br> |
| `tsconfig` | `tsconfig.json` | 8 | 1 | 1 | 编译目标、严格模式和检查范围<br> |
