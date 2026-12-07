# codex-rc

Codex RC（Remote Control）是在 Linux 自托管的 Codex CLI Web 远程会话管理工具。Central 可通过 SSH 接入 Linux 运行环境以及受信的 Windows 原生 Codex 后台。

用户继续在 Linux 或 Windows 终端中运行 `codex`，并通过手机或电脑浏览器辅助管理已经运行的会话。Web 客户端提供会话列表、聊天和人工交互界面，原生 Codex CLI 继续执行会话。

> 当前为 1.0.0-rc.5 统一工作台开发验证版。已实现共享 App Server 接入、会话整理与历史恢复、消息分页、实时事件、文本输入、人工审批、结构化问题和 HTTPS 登录。指定真实会话和 Codex CLI 0.173.0 的基础能力已有验收记录，真实扩展写入仍须专项授权。正式发布按[候选验收清单](docs/release-checklist.md)执行。

当前维护的开发部署通过 `7002` 提供单一 Central HTTPS 入口，统一运维目录为 `/usr/local/codex-rc`。当前部署未启用本机 Local，远程 Linux 或 Windows 环境通过 SSH 接入；代码仍支持明确授权的管理员本机目标。原独立 `7003` 入口已退役。[当前交接](docs/frontend-unification-progress.md#当前交接)

## 核心目标

用户头像菜单固定于电脑主聊天区右上角；手机会话列表中位于右上角，导航抽屉按钮位于左侧，手机聊天页保留返回按钮及右上角头像。只显示一个头像。头像右下角圆点表示后台连接状态：绿色已连接、黄色自动重连中、灰色断开，无独立状态行；悬停可查看状态说明。电脑侧栏通过左下角独立按钮展开或收起，手机导航抽屉通过其底部独立按钮关闭；左上角 Logo 仅展示品牌。侧栏按权限显示「会话列表」「连接管理」「用户管理」「工单系统」「系统设置」；底部提供独立的 [GitHub 仓库](https://github.com/wanguo99/codex-rc) 链接，在新标签页打开。 会话列表的批量管理工具行右侧依次为新建会话「＋」、搜索、扫描/刷新；无创建权限时不显示「＋」，窄宽度时优先保持这些操作同一行，排序可换行。用户头像菜单内可查询当前已验证的登录账号和身份、访问适用的密码与设备管理功能，以及退出登录，不影响正在运行的 Codex 会话。

Central 支持在同一个浏览器的多个标签页同时登录不同 Web 账号：新建浏览器标签页直接访问服务地址即进入独立登录界面（包括复制当前工作台地址或通过收藏打开），原账号不退出，无需通过头像菜单操作。各标签页的标题显示当前用户名；刷新、记住登录和退出均限定在当前账号工作台。独立页地址携带非凭据的 `account-slot` 路由标识，只用于当前已建立的页面历史记录，不作为跨标签页复用登录的依据；每次新访问创建新工作台，已有工作台刷新按原记住登录期限保留原身份（已明确建立旧版默认账号登录的旧普通页刷新兼容其原登录）；未建立身份的新访问即使在入口脚本加载失败后自动刷新，仍创建新的独立工作台，能力检测异常继续重试而不回退到默认账号。独立页使用严格校验的 `/api/v2/tabs/{slot}/…` API 前缀、路径限定的 Secure/HttpOnly/SameSite Cookie 和同作用域 WebSocket；服务端继续执行原用户、设备、工作区和目标对象授权。不会把密码或 Cookie 令牌写入网页存储或 URL。独立页支持实时页内通知，不启用浏览器共享的 Web Push；Local 单用户入口保持原样。标签页便利隔离不替代浏览器安全边界，共享浏览器不适合彼此不信任的人员。

- 统一会话目录：默认合并共享 App Server 已加载的活动会话及当前账户的非归档已保存独立会话，每个原始 Thread ID 只显示一次。支持“扫描会话”重新枚举活动状态和历史目录，未加载会话可只读预览，无需唤醒。
- 实时显示消息、任务进度、工具执行和会话状态；运行中根据 Codex 原生 turn.startedAt 显示当前任务已运行时长，停止按钮与发送按钮左右并列（停止在左），运行中也统一显示“发送”，Esc 在会话内无其他弹窗或输入法冲突时可发起人工确认中断。
- 对等待人工审批或回答问题的会话显示红点；请求真正结束后才清除提示。列表中的 `↵` 按钮弹出实际请求和可用操作，不切换聊天窗口；直接点击明确的操作或使用方向键、Enter 确认；自动到达的交互以不占布局、不抢焦点的输入框正上方的浮动横幅通知展示，点击展开非模态浮窗，点击输入框可收回横幅；单个审批默认在横幅提供 ❌ 原生拒绝与 ✅ 本次同意（原始请求允许时），长内容和 Diff 可展开查看但无需强制展开；上下文缺失仍禁止同意，不显示虚构选项。横幅和浮窗按常规/提问（绿）、额外权限（黄）、明确广泛权限或高风险请求（红）区分，颜色提示并非命令安全性判定；人工打开时可聚焦默认的一次性允许选项，仍需主动确认。同时有多个待处理请求时，各请求在独立窗口中叠放，结束或取消一条时只关闭对应窗口。手动关闭后，会话列表仍保留待处理提示，可从同一入口重新打开。
- 支持发送文本消息、选择交互选项，以及使用上下方向键和 Enter 确认。审批有可用的一次性同意选项时默认选中该项，仍由用户主动按 Enter 或点击确认；结构化问题（阻塞与异步）与权限审批共用独立交互面板及选项按钮，交互卡在标题下标明真实来源会话（Central 另显示运行环境）：单题的简短原生选项可直接在横幅提交（实际同意/拒绝选项显示 ✅/❌），展开后点击或按 Enter 确认也可直接提交，多题须完整回答后提交；Codex 允许自定义答案时提供“其他操作或答案”输入框，严格选项及权限审批仅支持原始允许的操作。等待交互时可以继续编辑本地草稿；输入框空白时显示 Enter 发送、Shift+Enter 换行提示；底部采用同一行紧凑工具栏，依次显示粘贴、剪切、＋ 图片、提示词 ↑，发送靠右，窄屏优先隐藏字数统计以保留全部操作。“粘贴”按需读取文字或图片，不自动发送；输入框 Ctrl+V / ⌘V 或设备原生粘贴可直接添加剪贴板图片，复用最多两张、每张 1 MB 的 PNG/JPEG/WebP 校验及附件预览，原文字草稿不变。“剪切全部”复制整份文字草稿并仅在复制成功且草稿未变化时清空，保留图片附件。输入框在首行可按 ↑ 翻阅当前会话最近 10 条不同的文字输入，↓ 返回较新的输入直至恢复原草稿，Esc 退出翻阅；手机在输入框右侧提供对应的 ↑/↓ 触控按钮。翻阅到现有记录末尾时才有限读取更早文字历史，不改变聊天分页位置、不自动发送、不另存浏览器持久记录；多行编辑、选区及输入法组合按键保持原有行为。输入区在独立于聊天布局的测量区计算自动高度，长文本达到高度上限后保持聊天区域及滚动位置稳定。Codex 正在处理的蓝点常亮，不闪烁。常用提示词通过弹窗选择，点击提示词直接发送独立消息，保留正在编辑的草稿和附件（发送失败可在会话中核对或恢复）；弹窗底部可添加常用提示词，所有者的收藏由服务端按账号持久化。
- 支持会话搜索、状态/工作目录/标签筛选（含未读、置顶、已连接、异常及来源）、默认不分组平铺或按工作目录自动归组、排序下拉菜单、折叠、多标签管理；会话行时间显示最后一条用户消息或 Codex 回复的官方时间（与排序口径独立），工具执行和元数据更新不改变此时间。未读蓝点与待交互红点相互独立。标签不会隐藏会话或影响待处理提示。 手机与桌面端点击非归档会话行右侧三个点展开待办、置顶、隐藏及有删除权限时的红色删除快捷按钮，再点击三个点、会话行或其他区域收起，不接管滑动手势；删除直接打开原永久删除确认框，保留状态、活跃引用与上次操作核对保护；重命名、历史恢复、归档、永久删除等完整菜单从进入会话后的右上角三个点打开。待办是自己的整理标记，不是 Codex 待审批状态；隐藏仅改变普通列表，可从状态筛选「已隐藏」取消隐藏，等待人工交互的会话不能新隐藏，原已隐藏会话出现交互时自动显示。待办与隐藏使用现有账号/设备/环境作用域内受限标签存储中的内置标记，不占用独立的自定义标签筛选项，不修改原历史隐藏标签或 Codex 数据。
- 进入会话时只加载最近最多 30 条文字消息（用户输入及 Codex 的回复，含中间进度文字）；点击顶部按钮或向上滚动到顶部时再加载一页，保持当前阅读位置。命令、文件修改和计划等默认合并为每轮一个“查看本轮执行记录”按钮，首次展开才请求实际内容，收起按钮位于展开记录的最下方。支持 Markdown 排版、代码块复制、工具输出及 Diff 展示、会话详细信息，并可在聊天顶部或会话管理浮窗直接复制原始会话 ID，以便使用 `codex resume <会话ID>` 接回终端。
- 本地终端与 Web 客户端共享同一会话；用户可在两者间切换，而不重新启动任务。支持在主列表或“未加载”状态筛选中手动恢复已退出的会话，在共享后台继续聊天，无需启动终端。
- 常用提示词由 RC 服务端按登录账号保存，重新登录自动加载。Central 同一 Web 用户的不同 SSH 环境共用收藏，Local 所有者使用本机账号级收藏。保存、移除和清空经版本校验；每条提示词仍由用户点击直接发送。受限配对设备继续使用连接内提示词。
- Web 客户端关闭或网络断开不影响原有 Codex 会话的正常运行。读取/同步连接异常与写操作失败独立显示；连接和状态恢复后自动清除旧网络提示，不清除结果未知的操作提醒或自动重复发送。

独立 7002 部署的统一目录及去敏 systemd/FRPC 配置模板见 [部署交接与统一目录规划](docs/usr-local-deployment-handoff.md)。私有配置与密钥只在服务账号的受限目录内迁移。

运维账号可使用 `codex-rc monitor -c <部署配置.toml>` 获取受限的只读 JSON 诊断及告警（目标连接、事件流、备份时效、未核对操作、证书有效期和实例锁）。不增加公网指标接口，不自动重启或重放操作。详细阈值、隔离探针、负责人及恢复步骤见 [运行诊断与告警](docs/operational-monitoring.md)。

永久删除只经原生接口执行。每次提交删除前，在当前已授权环境和 Codex 账户范围内实时核对目标活动/等待交互状态、派生会话、隐藏关联会话和已加载的分支引用，按原始会话 ID 去重计算已核验活跃引用数；大于 0 时拒绝，不向 Codex 发送删除请求。已加载的相关会话即使暂时 idle 也视为活跃引用，普通网页浏览或 RC 自己的订阅不计入。零活跃引用只是必要条件：未加载的持久关联、原生跨进程写入锁或精确历史依赖仍会拒绝删除。官方接口没有独立的全进程写入锁和客户端订阅计数读取方法，跨进程占用由原生删除时的原子保护判定，不伪造计数。
Central 单项和批量拒绝响应可带 `deleteBlock`（固定原因、可核验的 `activeReferenceCount` 或 null 表示未知数量）；这是本次核验的诊断快照，有限内存保留供当前操作 ID 核对，非持久活跃计数、不会用于后续授权。每次新的确认删除重新读取原生状态。Central 将已识别的原生删除前置条件拒绝（例如其他进程占用写入、内部工作线程、关联会话或分支历史依赖）记录为「已拒绝」，而不是「结果未知」；会话保留，不自动重试或删除关联会话。无法证明结果的断线、超时、未识别错误或部分失败仍须人工核对，历史未知记录不批量清除。会话更多菜单的「查看操作记录」可直接打开该会话的记录；单项管理确认框在发现历史未决操作时也会提供「核对上次操作」入口并禁用重复确认。人工核对后重新显式确认操作，仍须通过实时占用检查。[Codex 0.174.0 删除协议与实现](https://github.com/openai/codex/blob/rust-v0.174.0/codex-rs/app-server/src/request_processors/thread_delete.rs)。

## 工单中心（Central）

侧栏「工单系统」提供「我的工单」「提交工单」及[GitHub Issue](https://github.com/wanguo99/codex-rc/issues/new/choose)外部反馈入口（新标签页打开，不自动提交工单内容）；普通用户和管理员均可提交问题（标题、分类、优先级、描述），查看自己的工单，以及补充说明、关闭和重新打开。管理员另外可访问「工单处理」，查看所有用户主动提交的工单，按状态、优先级和处理人筛选，受理或接手、回复、标记解决。状态为待受理、处理中、已解决、已关闭；每次状态变化与回复保留作者、角色及时间。工单不会自动附加 Codex 会话、SSH 凭证或环境数据；提交人请勿填写敏感内容。管理员的工单管理权限不授予其他用户的会话访问权限。当前只支持文字工单，不支持附件。详见[工单模块设计及 API](docs/support-tickets.md)。

## 统一工作台

界面默认采用 Smart Alarm 实际生效的深蓝黑底色和高亮青蓝色主按钮，使用其最终页面、面板、文字、字段、弹窗和语义状态色。系统设置 → 界面设置保留浅色备用和跟随系统选项；旧版自定义青绿色主题偏好一次性切换至 Smart Alarm 默认主题，其余布局及状态栏配置保持不变。登录页默认使用 Smart Alarm 配色，不使用外部字体或 UI 库。

Central 和旧 Local 共用侧栏布局。「系统设置」和「连接管理」在工作区内打开标签浮窗，桌面可以从侧栏直接切换，手机端从导航抽屉进入。Central 平台管理员另有同级「用户管理」入口，普通用户不显示；用户管理包含「用户列表」与「创建用户」两个子页；用户列表采用用户名、权限、操作三列，权限使用下拉框并在确认及后端成功后更新，创建页处理开户/邀请。设置内可切换界面设置与通知设置。在 Central 的「连接管理」添加远程（SSH）目标，并按环境筛选会话。部署启用本机支持后，配置绑定的管理员可以在同一浮窗连接「本机（Local）」目标。「可信设备」负责浏览器和手机的登录及撤销。 「使用教程」子页提供 Linux/Windows 原生的 OpenSSH 安装及认证、Codex 共享后台、可信主机核验、设备添加与常见问题的分步说明，可复制示例命令，不执行远程命令或写入配置；仅在 Central 连接管理显示。

桌面和手机的会话列表底部都可以切换「全部会话」「活跃会话」「目录列表」三栏；活跃会话仅显示已核验为当前加载的会话（含运行中、空闲及待交互），仍保留待交互红点，目录列表按完整工作目录归组。待交互会话仍可通过顶部状态筛选访问。历史会话通过列表内的状态筛选访问。 会话列表顶部仅保留筛选类型和值两个下拉框，类型包括设备、状态、目录、标签（Local 不显示设备）；切换类型清除之前条件，值默认为「全部」，搜索仍可与当前筛选组合。侧栏和聊天输入框下均不常驻操作记录按钮，可从会话更多菜单打开（取消「仅当前会话」即可查看当前授权环境的记录），创建会话结果待核对时也可从创建弹窗进入。未知操作核对与防重提示继续保留。

在聊天页刷新后，工作台核对当前登录及运行环境，再打开原会话并加载最新消息。浏览器只在当前页面的历史记录中保存会话定位信息。手机手动返回会话列表后，刷新仍停留在列表。若会话已移除、权限已变化或环境连接已更换，则回到列表。历史会话仍以只读方式打开。

工作台自动订阅远端共享后台中已加载、且经当前 Codex 账户目录和目标授权核验的会话；不必逐一点击「接入会话」。订阅尚未成功时仍可手动重试。未加载的历史会话使用「恢复会话」，只读预览不唤醒历史。

Central 按运行环境、Codex 账户和工作区保存置顶、标签与排序。若 `account/read` 未提供完整的 ChatGPT 身份信息，Central 会只读核对 Codex 当前活动托管登录及所选工作区。仍无法核验时，会话整理操作提示偏好仅在本次连接期间保留。

成功登录 Central（包括完成首次强制改密），或在 Web 登录仍有效时刷新页面、建立带当前设备身份的工作台 WSS，服务自动尝试连接当前所有者此前验证过的离线 SSH 环境。只使用已加密保存的 SSH 密码或专用私钥，继续核验当前 Web 设备、工作区、目标归属、主机指纹、固定 Socket、凭据版本及连接限流；在线连接不重复建立。只有新登录可自动恢复此前由授权管理员登记的本机目标。刷新恢复不要求重新输入 Web 或 SSH 密码，但不改变手动登记、修改凭据及显式连接的近期身份验证要求。未保存、失效或验证失败的凭据在「连接管理」处理；当前登录中主动断开或新验证失败后，刷新不会反复尝试，下次成功密码登录可再试。普通 HTTP GET/轮询无连接副作用。不自动恢复历史会话、发起任务或审批。

只运行 Central 且禁用 Local 时，也可以由部署者显式配置同服务账号 SSH 授权（`self_ssh_owner_user_id`、`self_ssh_endpoint`、`self_ssh_socket` 三项）。仅该 Web 所有者可通过已核验的本机 SSH 公钥、实际服务账号和固定 Socket 接入，仍需有效 SSH 凭据及原有目标授权；禁止与 Local 或 combined 并用，不放宽其他环境的访问限制。允许 CLI 自带的明确 Socket 别名，但连接实际固定于启动时核验的规范路径，别名变更或目录/Socket 权限不符时拒绝。默认不启用该策略。

本机选项仅对部署者明确配置的 Central 账号显示，使用服务进程自己的 Linux 身份连接已配置的 Unix Socket。配置、迁移、孤立验收与回退见 [统一工作台本机接入](docs/central-local-target.md)。

### Windows 原生 Codex

Windows 启用 OpenSSH Server，并使用实际运行 Codex 的本地账户。该账户的非交互 SSH 环境应能通过 CMD 执行 `codex`，支持 npm 的 `codex.cmd` 和独立安装的 `codex.exe`。Codex RC 安装和运行在 Linux，通过固定的 `cmd.exe /d /c codex app-server proxy` 连接 Windows 当前账户的默认控制 Socket。关闭 RC 连接时只关闭代理通道。[Codex 代理实现](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/cli/src/app_server_proxy.rs)

先从 Central 主机通过 LAN 或 VPN 验证 Windows SSH 可达。下面命令查询版本及默认后台状态，不会启动或重启后台。

```bash
ssh -T windows-user@windows-host 'cmd.exe /d /c codex --version'
ssh -T windows-user@windows-host 'cmd.exe /d /c codex app-server daemon version'
```

如果 npm 启动器报告缺少 `@openai/codex-win32-x64`，在 Windows 上用 `npm.cmd install -g "@openai/codex@<已安装版本>" --include=optional` 修复同版本安装，再执行 `codex --version`。

在 Central TOML 配置 `windows_ssh_known_hosts = "./windows-ssh-known-hosts"`，按 `known_hosts` 格式填写经独立核验的 Windows 主机 IP、SSH 端口和 Ed25519 公钥。加载配置后，在「连接管理 → 远程（SSH）→ 添加运行环境」选择「Windows 原生」，填写 SSH 地址和 Windows 本地账户，用密码或 Ed25519 私钥连接。每台经公钥识别的 Windows 主机只登记一个默认后台，避免同一主机的地址或账户别名造成重复归属。启用独立 Socket 归属清单的部署会隐藏 Windows 入口，直到归属策略支持这种后端。浏览器无需填写 Socket 路径或命令。

已经由共享后台加载的会话保留原 Thread ID。独立终端会话在当前账户的历史目录可查后，可以在网页中预览。Windows 新建会话只能选择已授权目录中可核验的本地盘符路径。已在 Windows 实机验证 npm 启动入口、共享后台接入、当前账户目录读取，以及后台登录和 SSH 重连后的会话与额度显示。写入和权限边界另有隔离测试记录。[Windows 验收交接](docs/enterprise-refactor-work-plan.md#交接记录)

如果 CLI 版本可读但默认控制 Socket 拒绝连接，可在 Windows 本机以运行 Codex 的账号打开普通 PowerShell，执行 `codex app-server daemon start`，再用 `codex app-server daemon version` 核验。启动命令会复用已有监听，独立后台中的运行中会话不会自动迁入。[Codex 后台命令](https://github.com/openai/codex/blob/rust-v0.168.0/codex-rs/app-server-daemon/README.md#lifecycle-semantics)

如果 SSH 认证通过但代理握手失败，RC 在同一 SSH 连接中查询 CLI 版本和默认后台状态。网页按阶段报告 SSH 环境无法运行 CLI、后台状态未核验或代理握手失败。远端命令输出只用于分类，网页和日志仅显示固定结果。

若 Windows 已连接但网页提示会话偏好仅在本次连接中保留，可在普通 PowerShell 中使用 `codex resume --remote 'unix://'` 检查同一个共享后台。出现 ChatGPT 登录界面时，由环境所有者在本机登录。进入会话选择器后可按 Esc 退出，再刷新网页。`codex login status` 检查 CLI 的登录状态，共享后台的应用状态通过它自己的账户接口核对。[Codex CLI 参考](https://learn.chatgpt.com/docs/cli/reference)

如果原生界面停在后台兼容性检查，可取消该界面，再由后台所有者用 Node.js 22 或更新版本运行 `node scripts/codex-daemon-sign-in.cjs`。脚本经默认控制 Socket 核对账户和登录方式，仅在后台需要 OpenAI 登录且尚无相关账户时发起官方浏览器授权。登录链接在 Windows 本机浏览器打开，最终核验状态显示在终端。[App Server 认证协议](https://learn.chatgpt.com/docs/app-server#authentication)

脚本返回 `OPENAI_LOGIN_NOT_REQUIRED` 时，表示当前共享后台的模型提供方无须 OpenAI 登录。该环境可以继续通过已授权的 SSH 连接使用。若后台未报告可核验的 Codex 账号与工作区，会话置顶、标签与手动排序只在本次连接中保留。模型提供方由原生 Codex 配置决定。[Codex 模型提供方认证](https://learn.chatgpt.com/docs/auth#alternative-model-providers)

若网页显示「额度 —」，可在 Windows 本机用后台所属账号和 Node.js 22 或更新版本运行 `node scripts/codex-daemon-limits-check.cjs`。脚本只输出共享后台的认证状态、错误分类和可读取的额度窗口数量。当结果为 `account-auth-required` 且 `requiresOpenaiAuth` 为 `true` 时，可用上述登录脚本给共享后台完成授权。后台账户变更后，Central 作废旧连接代次。到「连接管理」重新连接该 SSH 环境，选择「查看会话」，再打开会话查看目录和额度。登录和重连期间可保持共享 Codex Daemon 运行。

旧 Local 和 combined 配置继续用于迁移期兼容与回退。它们共用页面布局、会话行、列表工具、聊天页头和管理菜单，以及输入、消息与人工交互组件。旧 Local 保留本机直连、Token 和 SSH 认证能力。

设计、逐阶段验收及回退记录见 [前端统一架构实施计划](docs/frontend-unification-plan.md) 和 [阶段验证](docs/frontend-unification-progress.md)。正式发布按最终候选单独验收。

统一部署以 `--mode central` 启动，使用一套私有配置、认证和运行数据。启用运行环境前，须核验目标主机及用户，连接时使用已核准的固定 Codex 控制 Socket。历史部署与迁移记录见[中心服务化开发方案](docs/centralized-server-development-plan.md)和[阶段验证](docs/central-development-validation.md)。

## 架构

```mermaid
flowchart TB
    Browser["Codex RC 工作台"]
    Browser -->|"HTTPS / WSS · v2"| Central["Central · 独立 Web 身份"]
    Central -->|"已绑定的本机 Unix Socket"| LocalDaemon["本机共享 Codex App Server"]
    Central -->|"经核验的 SSH · 固定 Unix Socket"| RemoteDaemon["已授权环境的共享 Codex App Server"]
```

| 接口 | 数据和操作范围 |
| --- | --- |
| [旧 Local v1](docs/api-v1.json) | 迁移期兼容部署。当前本机 Codex 账号与设备权限范围内的原始 Thread ID |
| [Central v2](docs/api-v2.json) | 已授权工作区、运行环境、连接代次和原始 Thread ID，事件按已认证设备订阅 |

HTTP 契约标注公开路由、会话 Cookie、设备头、可信 Origin 及授权范围。请求失败可按 `requestId` 排查，写入结果未知时按原 `operationId` 核对。Central 单目标读取暂不可用时保留其他目标；连接代次失效时重新读取授权快照。CI 使用 `scripts/check-api-compat.py` 对比上次线上构建的路径、参数、请求体和响应字段，再核对当前生成物。

Local 的 WSS 首帧是完整快照，增量须匹配连接代次和基础修订号。Central 每次连接发送当前可用目标的完整版本表，删除缺席目标的缓存，代次改变时重新读取目标。协商 `codex-rc-v2` 的客户端同时发送设备子协议；原有无子协议的 Central 客户端仍接收原格式。[Local 事件契约](docs/events-v1.json) · [Central 事件契约](docs/events-v2.json)

Local 代理作为共享 App Server 的额外客户端，以运行 Codex CLI 的同一 Linux 用户身份接入现有控制 Socket：

```text
${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock
```

Unix Socket 上使用 WebSocket 承载 JSON-RPC 消息；代理对浏览器提供经过认证的 HTTP 和 WebSocket 接口，不直接暴露 Codex 内部协议。

第一阶段优先支持共享 Daemon 中的会话。其他独立 App Server 或 `--no-daemon` 进程不能假定可以实时接管；未来可考虑对已经纳入 tmux/PTY 管理的终端提供兼容模式。

## App Server 接入

| 功能 | 协议方法或事件 |
| --- | --- |
| 发现已加载会话 | `thread/loaded/list` |
| 查询当前账户的统一元数据目录 | `thread/list`（`currentAccountOnly`、`recency_at`、`useStateDbOnly`） |
| 获取会话信息与历史 | `thread/read`、`thread/turns/list`、`thread/items/list` |
| 接入会话实时事件及恢复未加载会话 | `thread/resume` |
| 运行状态变更 | `thread/status/changed` |
| 流式回复 | `item/agentMessage/delta` |
| 命令与文件修改审批 | `item/commandExecution/requestApproval`、`item/fileChange/requestApproval` |
| 权限审批与用户提问 | `item/permissions/requestApproval`、`item/tool/requestUserInput` |
| 交互完成 | `serverRequest/resolved` |
| 发送消息或补充指令 | `turn/start`、`turn/steer` |
| 中断当前任务 | `turn/interrupt` |

具体方法及字段以目标 Codex 版本的协议定义为准。当前已依据 0.173.0 生成的实验性协议 schema 实现；新会话尚无已持久化历史时会先显示元数据，随后自动重试实时订阅，不创建替代会话。后台实时缓存保留最近最多 24 个 turn（每轮最多 250 个展示项），用于事件和审批上下文；浏览器不直接下载整个缓存。聊天页面使用 `GET /api/v1/threads/{id}/transcript?limit=30&view=messages`，由官方跨 turn 的 `thread/items/list` 降序游标读取文字消息，随后按时间正序显示；早期分页仍使用同一官方游标。实时详情采用 `GET /api/v1/threads/{id}?itemLimit=30&view=messages`，仅传输文字、执行记录存在性标记及独立的待处理交互。目标版本原生项目列表没有按消息类型筛选参数，代理有界读取并过滤，工具日志/Diff 不随默认聊天投影发送到浏览器（待审批上下文除外）。首次点击“查看本轮执行记录”才调用 `GET /api/v1/threads/{id}/turns/{turnId}/activity`；每次最多 30 项，可刷新或继续分页。已打开时合并实时增量，重新打开时只显示最近一页，不重放已加载的旧页。极长或工具密集的历史经过有界扫描后可能返回少于 30 条文字，可继续向上分页。

审批使用独立于聊天历史的完整上下文（单个请求 JSON 预算 256 KiB）。命令使用原始审批请求提供的完整文本；常规命令缺少工作目录时，仅在同一 Thread、Turn 和 Item 的原生执行项与原始命令完全一致时补齐目录，不用历史文本替代审批命令。网络审批按 Codex 0.173.0 的原生请求显示目标主机、协议与申请原因，不强制要求命令和工作目录；仅提供原生支持的本次允许或拒绝选项。文件修改审批保留每个文件的操作类型、路径、移动目标和完整 Diff；缓存缺失时按请求范围只读补查 `thread/items/read`，不加载整段历史。真正缺少上下文、超过完整展示预算或不支持的审批仍禁止批准。local 与 central 共用这一处理流程，任何审批都必须由用户手动确认。

## 技术选型

| 模块 | 初始选型 |
| --- | --- |
| 后端代理 | Python、FastAPI |
| 前端 | Vue 3、TypeScript |
| 本地通信 | WebSocket over Unix Socket、JSON-RPC |
| 浏览器通信 | HTTP API、WebSocket |
| 持久化 | SQLite（应用自身状态，按需引入） |
| 部署 | 单一 Web 服务，前端静态资源由后端托管，支持 systemd |

会话状态栏的「权限模式」按该会话工作目录读取 Codex 提供的命名配置。所有者可以在已同步的空闲会话或无待处理交互的运行中会话里选择官方允许的命名配置并显式应用到后续轮次；不会改动正在执行的轮次或绕过当前审批。模式不可应用时显示具体原因。

## 开发验证端口

默认 Linux 开发验证监听地址为 local `127.0.0.1:6201`、central `127.0.0.1:6202`。FRP 公网映射分别使用 `6201`、`6202`；端口冲突时应明确报错，不自动切换端口。

local 模式的受认证 TCP 部署可显式设置 `CODEX_RC_LAN_HOST=<本机可信局域网IPv4>`：同一个服务同时监听 `127.0.0.1:6201`（供 FRP 使用）和指定的局域网地址（访问 `https://<局域网IPv4>:6201`），不监听其他网卡或通配地址。只接受 RFC1918 私有 IPv4；局域网 HTTPS 来源自动精确加入白名单，既有公网来源和鉴权规则保持不变。必须使用包含该 IP SAN 的证书；任一监听失败均停止启动，不默默降级。SSH-only 私有 Unix 通道不启用此选项；central 使用独立端口配置相同的 HTTPS 双监听机制。

旧双端口开发验证可使用共享 FRPC 用户服务 `frpc.service`。例如在 `~/.config/frp/conf.d/` 中添加 `codex-rc.toml`：

```toml
[[proxies]]
name = "codex-rc-6201"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6201
remotePort = 6201
```

central 对应独立的 `codex-rc-central.toml` 子配置：

```toml
[[proxies]]
name = "codex-rc-central-6202"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6202
remotePort = 6202
```

2026-12-02 已完成 6201 临时 HTTP 探针验证，随后使用真正的 HTTPS Web 服务替换探针。开发机 FRPC 断线后恢复注册，公网 HTTPS 健康检查、登录和指定测试会话查询均通过。

实际会话页面与控制接口必须启用认证，并通过可信私网或 HTTPS 访问。FRP 传输层 TLS 不等于浏览器端 HTTPS，不允许通过未加密的公网 HTTP 传输 Codex 会话和交互数据。

需要在隔离环境验证自定义端口时，在相应的私有 TOML 中设置 `port`，并更新精确的 HTTPS `origins`。FRPC 的 `localIP` 使用回环地址，`localPort` 指向该 HTTPS 监听，`remotePort` 与外部访问入口对应。局域网继续使用 `lan_host`，证书覆盖实际 LAN 和公网主机名或 IP。原部署迁移时沿用相应的 `config_dir` 和账号数据，浏览器偏好按 Origin 隔离。

使用独立配置文件时，可在项目检出目录之外保存 `.frpc.toml`，由 `auth.tokenSource.file.path` 引用私有 token 文件。使用支持文件 token 的 FRPC（v0.64.0 或更新版本），先运行 `frpc verify -c <私有配置路径>`，再通过现有用户服务加载。确认两种应用通过新端口提供受认证的 HTTPS 后验证 FRP 映射。 [FRP 文件认证说明](https://gofrp.org/en/docs/features/common/authentication/)

### 旧 combined 部署与回退

旧 combined 模式可在同一个 HTTPS 入口提供两种工作台。以下命令用于兼容与回退。升级到统一工作台时采用 [Central 本机运行环境迁移流程](docs/central-local-target.md)。

点击退出后，工作台立即清除当前视图。连接中断时显示“退出结果未确认”；恢复连接后会核对原设备。服务端已处理退出时回到登录页，原设备仍登录时可手动重试。若其他标签页已登录另一个设备，则提示身份已切换，需手动选择继续。v1/v2 退出接口均支持可选请求头 `X-RC-Device` 绑定原设备，后台在投递时复核该身份。

以两个独立的私有 TOML 启动共享入口。两个配置使用相同的端口、可信 LAN 监听、HTTPS Origin、TLS 证书和密钥以及 HSTS 设置。各自的配置目录沿用各模式的账号和数据。共享端口上的 Local 使用 Web 账号或访问口令。SSH 私有通道仍可独立运行。

```sh
codex-rc serve --mode combined --config local.toml --central-config central.toml --check
codex-rc serve --mode combined --config local.toml --central-config central.toml
```

需要共享登录时，为以上命令添加 `--local-owner-user-id "$central_account_id"`。使用拟授权账号的 `/api/v2/auth/session` 响应中的 `user.id`，并在服务启动配置中固定该 ID。Local 的账号管理权限只授予该 ID 对应的 Central 浏览器会话，仍遵守 Local 的会话允许列表与操作策略。Central 中的改密、退出和设备撤销会同步限制共享 Local 访问。未配置该参数的共享入口仍使用各自的登录。

systemd 用户服务可将第二条命令用作启动入口。将同一份配置和数据库用于共享部署之前，先停止使用它的旧单模式 RC 服务。FRPC 将一条 TCP 映射指向共享 HTTPS 入口的回环端口。Central 的工作台和浏览器通知使用 `/central/`，Local 链接为 `/?mode=local`。从旧 Central 端口迁移后，如需浏览器推送，在新入口重新开启。当前发布、回退点及隔离候选构建见[阶段验证](docs/frontend-unification-progress.md)。

### 管理共享入口的发布

新装共享入口可使用独立的 systemd 用户单元 `codex-rc-combined.service`。先按两种模式的步骤初始化私有配置、Web 账号和 TLS。在 `$XDG_CONFIG_HOME/codex-rc/combined.toml`（默认 `~/.config/codex-rc/combined.toml`）引用两个配置文件，设置为当前用户所有、权限 `0600`。相对路径基于这个文件的目录。用已核实的账号 UUID 替换示例最后一行的占位值；分开登录的部署可以省略这一行。

```toml
local = "shared-local.toml"
central = "shared-central.toml"
local_owner_user_id = "<已核实的 Central 账号 UUID>"
```

```sh
codex-rc install --mode combined
codex-rc start --mode combined
codex-rc doctor --mode combined
codex-rc update --mode combined
codex-rc rollback --mode combined
```

更新前按两个配置中的数据目录分别备份。运行中的共享入口切换发布后检查 Local 与 Central 两个 readiness；失败时恢复之前的发布和回退指针，再检查服务。Local readiness 依赖已配置的 Codex Socket 可用。诊断只读检查绑定、TLS、Central 数据库、凭据库密钥和两个 HTTP 探针。

已有自定义 combined 单元的首次升级沿用原单元及显式双配置启动参数。先确认所有使用这两份私有状态的旧 RC 实例和监听地址，构建候选并备份，再由原单元串行停止旧 RC、启动候选。不同端口上的旧版本可能仍在使用同一目录，升级前也需完成交接。升级后的三种启动模式在建库与操作恢复之前持有状态目录锁，HTTPS 先占用所有配置端口。隔离演练可运行 `scripts/verify-dual-mode.py --local-release . --central-release . --combined`，需使用已构建的工作树及项目 Python 环境。

### 只读盘点 Central Socket 归属

在服务账号下运行 `codex-rc check-socket-owners` 可检查现有有效绑定和待核准申请。输出包含记录 ID、类别、状态与原因，默认归类为待核验。对照已核验资产时指定 `--inventory owners.toml --known-hosts ssh_known_hosts`。主机公钥文件沿用自助登记的固定地址格式。归属清单由当前账号维护，权限为 `0600`，相应主机、账号及路径由部署者核实。以下值仅用于说明字段。

```toml
[[hosts]]
id = "build-node"
endpoints = ["192.0.2.10", "[192.0.2.11]:2222"]

[[sockets]]
id = "build-alice"
host = "build-node"
linux_user = "alice"
paths = ["/fixture/alice/control.sock", "/fixture/alias/control.sock"]
user_id = "00000000-0000-4000-8000-000000000001"
workspace_id = "00000000-0000-4000-8000-000000000002"
# combined 部署中，可声明与该环境对应的真实本机控制 Socket 路径。
# local_socket = "/fixture/local/control.sock"
```

同一主机可列出多个 Linux 用户的私有 Socket。每个主机和路径只能对应一份归属。已核准绑定可得到 `confirmed`、`conflict` 或 `unverified`；申请的地址、路径和所有者即使与清单吻合，仍保留待核准状态。命令在同一个 SQLite 只读快照中检查数据，无需 SSH 连接。

**在已授权的部署上启用严格归属。** 核对盘点结果并备份后，在使用该私有库的 RC 服务停止期间，运行 `codex-rc activate-socket-owners --inventory owners.toml --known-hosts ssh_known_hosts`。命令将已核验主机与归属清单写入该 Central 库。CLI 和 Web 共用同一策略。现有冲突绑定会被撤销；未能匹配的旧绑定保留待核验，待批准申请保留。使用新版清单再次执行可更新策略。同一已核验环境的别名共享一份有效绑定，所有者再次使用原有环境即可。启用后 combined 还会在启动时检查 `local_socket`、当前 Linux 用户和固定的 Local 所有者 UUID。

启用严格归属后，目录会保留原所有者可见的待核验环境标签，并将其标记为不可管理。账户或连接变化会使旧目录游标失效。通知投递前复核授权、订阅设备及连接代次，较早连接的离线通知在新连接开始后失效。

Socket 策略需要部署者显式启用。v12 引入策略和认领表，v13 增加 Central 操作日志的账户作用域、发起设备和连接代次。v14 把操作状态和审计写入同一事务，保存两个入口对同一原生待办的提交凭据。v15 为审计分配递增序号及事件 ID。v16 引入 SSH 凭据主密钥版本和 Web 会话摘要密钥清单。此版本启动时将 v11–v15 库事务升级至 v16，保留已有申请、策略和操作记录。上线前请先制作一致快照并演练恢复。回退构建必须能读取实际库版本，恢复较早快照前须核对新增撤权和未决操作。

Central 的操作历史按 Web 所有者、环境和 Codex 账户展示。同一 Codex 账户可在重连或更换已登录设备后查看记录。缺少稳定账户标识时仅展示当前连接的记录。旧库里的未知操作仍会阻止重复发送，原 Web 所有者可凭原操作 ID 在目标内核对状态。

在已核验 Local 与 Central 指向同一 Socket 的组合部署中，两个入口在发送审批或问题答案之前共同认领原生项目。首次提交和断线后的未知结果均可按原操作 ID 核对。历史终端请求缺少可跨连接识别的项目 ID 时，需在原终端处理。独立运行的 Local 仍只使用本机数据库。

**开户。** 平台管理员可在「用户管理」选择普通用户或平台管理员，通过指定或随机初始密码创建账号。初始密码开户必须先改密。定向邀请的单次注册链接支持 5 分钟至 30 天的有效期（默认 24 小时，网页提供常用预设），展示服务端实际截止时间，可复制或分享。指定用户名的邀请预留该名称；留空生成独立的单次邀请，受邀者自行选取尚未使用且未被其他邀请预留的用户名。邀请和公开注册仅创建普通账号，由收件人自行设密，不能通过注册链接取得管理员角色。部署者可在 Central TOML 设置 `public_registration = true` 开放公开注册；默认关闭。启用后登录页提供「注册账号」链接，也可直接访问 `/central/?register=1`，不需要邀请码或管理员审批。自助注册成功后保存一次性恢复码。所有新账号具有个人空工作区，平台管理员也不隐含他人环境或会话访问权。

**密码与找回。** 登录后，从「用户资料 → 修改密码」修改密码，或在「用户资料 → 找回设置」选择仅恢复码、仅辅助问题或两项同时验证。辅助问题需设置至少 20 个字符的私密短语。管理员账号的自助找回必须包含恢复码。忘记密码时，从登录页「忘记密码」选用先前设置的方式，自行设置新密码。成功后旧的自助找回凭据失效，可重新登录设置。管理员可以为已启用的普通账号或管理员账号设置临时密码并强制下次登录改密（管理员重设须保留另一名已完成设密的启用管理员），也可为普通账号签发 15 分钟有效的恢复码，让对方在登录页「忘记密码 → 使用管理员恢复码」中自行设密。邀请通过注册邀请链接进入，不在登录首页提供手动邀请凭据入口。重设密码会撤销该账号旧浏览器登录、关联推送与旧找回凭据。定向邀请和管理员恢复码可在管理面板撤销。常规密码登录会在验证成功后升级较旧的 Argon2id 哈希。

Central v20 新增自助找回凭据存储。恢复码以带密钥摘要保存，辅助问题答案使用 Argon2id，查询设置只返回方式及问题选项。备份恢复到新目录时清除所有待使用的开户及找回凭据。部署升级前制作并校验现有数据库备份，旧构建回退时使用同版本的数据库恢复点。

Central TOML 的 `initial_password_policy = "random"` 要求管理员开户时由服务端生成随机初始密码，仍可签发定向邀请；默认值为 `"manual"`。首次初始化管理员时，可在交互终端设置环境变量 `CODEX_RC_INITIAL_PASSWORD_POLICY=random` 后运行 `init-central`，随机密码仅在该终端显示一次。生成的初始密码须在首次登录后更换。`remember_days` 为 0–30，默认 30，设为 0 时新登录只使用会话 Cookie，服务端有效期最长八小时。以上设置同时适用于 combined 的 Central 身份。

**暂停、离职和管理员交接。** 用户列表的「操作」下拉菜单集中提供禁用/启用、删除账号、签发恢复码和重设临时密码。普通用户及管理员均支持禁用、删除和重设临时密码，管理员敏感操作须确保另一名已完成密码设置的启用管理员。禁用撤销账号现有设备并断开该用户的 RC 连接，仍可重新启用。删除账号采用既有不可逆离职关闭流程（保留账号墓碑和审计，不物理删除原始 Codex 会话），需确认用户名；直接绑定的本机账号须先由部署者调整配置。操作在一个事务内关闭账号、撤销绑定及目标权限、移除未完成的登记和已保存的 SSH 凭据，将在途会话操作标为待核对。重试可继续清理该用户的连接。新的接手人须在自己的工作区用新凭据重新登记；原操作记录保留在原工作区。Codex 会话继续由原 Daemon 执行。

在线角色调整：平台管理员可在用户管理将已启用、已完成密码设置的普通账号提升为管理员，或将管理员降为普通用户；必须保留至少一名已完成密码设置的启用管理员。直接绑定的本机管理员须先由部署者调整配置。操作需近期身份确认，在事务内记录审计、撤销受影响账号的登录设备及签发/接收的旧凭据、清除找回设置，随后断开该账号的 RC 连接。重新登录后按新角色工作，不改工作区、SSH 绑定或原生 Codex 会话。

离线平台管理员交接由部署者在 Central 数据目录所属 Linux 账号下进行。先备份，停止使用该库的 RC 服务，执行 `scripts/codex-rc transfer-platform-admin --from-user 原管理员 --to-user 接任用户`，再启动 RC。接任者须已设置自己的密码，双方设备会失效，工作区授权保持原归属。仅有一个管理员且无法登录时，可在独立交互终端执行 `scripts/codex-rc recover-platform-admin --new-user 新管理员`；使用一次性显示的初始密码登录并改密。应急账号有自己的空工作区。两个命令均支持通过 `CODEX_RC_CENTRAL_DIR` 指向已确认的私有数据目录，并要求实例锁。

**组合部署备份与恢复。** 已配置 combined 服务可运行 `scripts/codex-rc backup --mode combined`。程序短暂同时保留两个 RC 库的写锁，检查在途操作后取得同一时间点的双库快照，释放写锁后整包加密、校验并发布一个 `.rcb` 文件。在途提交或等待原生确认时备份会停止，可在核对后重试。归档含两库、运行所需的私有凭据材料、TLS 和配置引用。实际 Codex 历史及会话文件由原运行环境管理。用 `--backup-dir` 指定私有归档目录，`--recovery-key` 指定存放在该目录以外的独立恢复密钥。默认恢复密钥为 Central 私有目录下的 `combined-recovery.key`，异地保存时应与归档分别保管。

在部署账号的私有目录中执行下列操作。离机核验及暂存只需要归档和对应密钥。传入 `--compare-current` 时另会只读比对当前部署的撤权、未知操作及双入口提交记录。发现差异后须先对账，暂存不会覆盖它们。新目录保留原目标、所有者、提示词及未知操作，对原设备和浏览器会话执行撤销。配置引用保存在 `references/`，恢复后须核对目标归属、主机公钥、TLS、地址和恢复点以来的变更，再由部署者启用。已有 Central 私有目录快照仍用原 `--mode central` 命令恢复。

```bash
scripts/codex-rc verify-backup --mode combined --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY"
scripts/codex-rc stage-restore --mode combined --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY" --restore-dir "$NEW_PRIVATE_DIR"
```

Central 和 combined 新暂存副本均处于隔离状态。先核对原授权来源，combined 使用部署者受信的最新组合配置；独立 Central 使用 `CODEX_RC_CENTRAL_DIR` 指定最新权威库（v18 或更高）。缺少该来源时，仅可查看副本的隔离状态。使用以下命令预览并逐项处理冲突。

```sh
scripts/codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --inspect
scripts/codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --current-profile "$TRUSTED_COMBINED_TOML"
```

在已授权的切换窗口内停止原 RC 和使用暂存库的 RC，保持权威库静止，复核配置后为第二条命令加上 `--apply`。独立 Central 省略 `--current-profile`。工具收回快照后撤销的目标和授权，保留账号离职状态及旧设备撤销。账号角色或密码、Socket 所有权策略、关键密钥版本或操作结果存在未解差异时，会返回脱敏的冲突类别并保持隔离。应从受信来源补齐最新备份或解决冲突后重试。成功对账只解除该副本的启动限制，服务切换仍由部署者执行。切换前若原服务重新开放过写入，须再次对账。


报告给出快照时间、快照距今秒数、校验或暂存秒数。停机恢复时间还包括部署者对账和启用时间。可恢复的数据截至快照时刻，备份间隔与异地复制延迟需按业务可接受丢失窗口确定。

**密钥轮换。** 部署账号运行 `scripts/codex-rc key-status --database /private/central/central.sqlite3` 可只读查看主密钥版本、待迁移条数、旧密钥解密期限和 Web 会话密钥版本。以下操作只应针对已备份的目标实例，在授权维护窗口停止使用该库的 RC 服务后执行。

| 用途 | 操作与影响 |
| --- | --- |
| 目标 SSH 专用密钥 | Web 中准备候选公钥，在核准目标上安装并通过已固定的主机身份验证后晋升。已有目标及 Linux 账号的归属保持原样。 |
| SSH 凭据库主密钥 | `scripts/codex-rc rotate-vault --database /private/central/central.sqlite3 --from-version 1 --batch-size 100`。核验原绑定后分批重加密当前私钥、候选私钥与保存的目标口令，每批分别提交。用 `--one-batch` 可停在批次边界。重复原命令续做，完成后重复调用只报告已完成。中断期间暂停凭据库及其备份。旧版密钥仅在清单标记的 24 小时窗口内用于尚未转换的行，已核验的部署者可用 `--renew-window` 延长。最后一批持久化后切换私有密钥文件。恢复先前备份时使用该备份封装的对应版本密钥。 |
| Web 会话摘要密钥 | `scripts/codex-rc rotate-web-sessions --database /private/central/central.sqlite3 --from-version 1`。在单事务中登记新密钥、撤销全部 Central 设备与会话、移除关联 Central 推送订阅并记录审计。共享登录需要重新认证、设备重新订阅。操作、Web 账户、环境、偏好和推送公钥保留。新的摘要密钥由部署根密钥认证加密，原 `session-key` 仍参与持久数据保护，应连同备份妥善保管。部署根密钥泄露时须另行处置所有受保护数据及备份。 |
| 备份恢复密钥 | `backup-key` 用于解开备份的密钥封装。异地副本与其恢复密钥分开保管，退役旧恢复密钥前先核对所有仍在保留期的备份并演练恢复。 |

**Local 后台推送资料。** 已启用推送的新安装在私有状态目录创建独立的 `local-push.key`。VAPID 私钥与每台设备的订阅、静音设置分别使用带认证的加密保存。恢复到新目录时应同时恢复该库和原推送密钥。

旧安装已保存过推送订阅时，先备份私有目录，在维护窗口停止使用此库的 RC 实例，执行 `scripts/codex-rc migrate-local-push --database /private/state/remember-sessions.sqlite3`。命令获取实例锁，在库旁的 `push-migration-snapshots` 私有目录保存迁移前快照，核验 VAPID 与各设备订阅，再事务迁移。重复运行可复核密文并完成 WAL 截断。密钥缺失、内容损坏或部分迁移时先保全原件并从已核验备份恢复；应用的其余功能仍可用。原快照、旧备份及文件系统快照可能保留明文，仅由部署者在私有存储中按恢复期限保管，恢复演练完成后按既定留存策略清理。加密库回退须使用可读该格式的构建。该命令仅操作 RC 自身数据。

**审计导出。** 部署账号可用 `scripts/codex-rc export-audit --mode central --database "$CODEX_RC_CENTRAL_DIR/central.sqlite3" --after 0 --limit 100` 读取一个事件页。Local 使用 `--mode local` 和自己的 `remember-sessions.sqlite3` 路径。命令以只读方式打开当前 Linux 用户的私有目录和库。Web 用户和平台管理员的会话权限不提供此导出权限。主体、设备和对象仅导出库内稳定的脱敏标识。

消费端按 `stream` 和 `eventId` 去重，保存 `nextAfter` 及最后一个事件 ID。下次传入 `--stream`、`--after`、`--last-event` 校验检查点。出现 `retentionGap` 表示部分事件已超出保留范围，检查点冲突时需核对恢复点。每页的 `diagnostics` 列出审计容量、未核对数量和操作记录容量告警。Local 和 Central 均可在各自 TOML 中设置 `audit_retention_days`（默认 30）和 `audit_capacity`（默认 10000）。审计清理只作用于事件表，未知操作与跨模式的发送认领继续保留。Central 的操作记录面板支持按原操作 ID 核对。

## 中心模式（开发预览）

个人工作区、手动添加 SSH 环境、连接验证与会话隔离的目标规格见[账户与运行环境设计](docs/central-account-environments.md)。

中心模式必须显式指定 `--mode central` 或使用包含 `mode = "central"` 的 TOML 配置文件；无参数旧入口仍是 local。配置文件、`CODEX_RC_MODE` 与命令行模式冲突时拒绝启动。中心模式使用当前非 root 服务账户的独立私有目录（默认 `~/.config/codex-rc/central`，可通过 `CODEX_RC_CENTRAL_DIR` 指定），从本机以交互方式初始化首个管理员：

```bash
scripts/codex-rc init-central
```

首次初始化默认用户名和初始密码均为 `admin`（交互提示直接回车），也可以指定自定义用户名和至少 12 字符的初始密码。中心会话摘要密钥与 local 口令独立。使用受信任 HTTPS 证书及私有密钥文件（`CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY`，缺省为中心目录中的 `tls.crt`、`tls.key`），配置 `CODEX_RC_ORIGINS` 后，可在独立部署环境运行 `PYTHONPATH=backend .venv/bin/python -m codex_rc --mode central`。中心模式不接受 local 的 `CODEX_RC_AUTH_MODE` 配置，不自动导入旧登录设备或原生 Codex 数据。默认监听 `127.0.0.1:6202`，与 local 6201 并行；也可通过 `CODEX_RC_PORT` 显式指定端口，使用 `CODEX_RC_CENTRAL_DIR` 指定专属配置目录。设置 `CODEX_RC_LAN_HOST` 为明确的私有 IPv4 地址可在相同 HTTPS 端口提供局域网访问，同时保留回环监听。TLS 证书必须包含该 IP 的 SAN；FRP 可独立映射中心回环，公网入口需配置对应 HTTPS Origin。

中心账户使用 Argon2id 密码哈希、HTTPS Cookie、登录限流和可撤销的浏览器设备。初始管理员和新建账号必须先修改密码，才可访问工作区及管理设备；已有账户升级时保留其密码。登录后的页头提供“修改密码”。默认 `admin/admin` 的首次设置仅允许直连指定的可信局域网 HTTPS 监听地址（纯回环部署则仅开放回环）。FRP 公网入口不接受默认凭据，密码更新后才能通过该入口登录。新用户完成密码设置后可以在“运行环境 → 添加运行环境”填写主机 IP、端口和 Linux 用户，默认生成 `user@hostname` 环境名称及 `/home/<Linux用户>/.codex/app-server-control/app-server-control.sock`，两项均可手动修改并恢复默认值。启用可信 SSH 主机表后，用户直接选择密码或上传 OpenSSH Ed25519 私钥（可选解密口令，受限 bcrypt 参数），点击“验证并连接”。Central 对精确 IP/端口和已核验主机公钥进行约束，使用用户自己的 SSH 凭据打开该 Linux 用户的固定 Codex 控制 Socket，只读验证目录后才把运行环境登记到当前 Web 用户的工作区，并保持此次 SSH 连接。无需目标服务器额外安装 RC Client；目标 Linux 用户须能通过 SSH 访问已有的共享 Codex 后台。不同 Web 用户不能共享同一控制 Socket。密码默认不保存；显式勾选“记住 SSH 密码”时，仅在 SSH 和 Codex 验证成功后由服务端 AES-GCM 加密保存，绑定所属 Web 用户、环境、固定主机、Socket 和凭据版本。下次手动连接可选择已保存密码，不再次输入；上传私钥和解密口令仍仅用于本次验证。可随时忘记保存的密码（不影响已建立的连接），移除/撤销环境时清除对应的凭据；密码不返回网页，不写入浏览器存储。需预先初始化私有 vault-key，仍遵循近期 Web 身份确认及连接限流。运行环境页提供连接状态卡片、分步 SSH 登记表和就地错误提示，连接成功后可直接进入会话页。敏感环境/账号操作需要最近 15 分钟内的 Web 身份验证：超时后弹出独立的 Web 密码确认窗口，不退出当前工作台，也不改变聊天布局；仅在服务明确返回尚未执行的身份确认拒绝且用户点击“验证并继续”后重新提交一次原操作。取消则不执行，未知结果或普通失败不自动重试。初始化阶段若收到正常的 Codex 账号更新通知，在同一授权连接内有界重新查询当前账号目录，持续变化时停止验证。未启用可信主机表时保留原来的待核准申请流程，提交申请本身不联系目标地址。

#### SSH 自助登记的部署配置

Central 配置文件可指定：

```toml
# 只包含由部署者独立核验的可信主机公钥
ssh_known_hosts = "~/.config/codex-rc/central/ssh-known-hosts"
```

等价环境变量为 `CODEX_RC_SSH_KNOWN_HOSTS`。该文件采用 OpenSSH known_hosts 的精确地址格式：每行一个数字 IP（非 22 端口使用 `[IP]:port`），及对应 `ssh-ed25519` 公钥。文件必须由当前服务用户拥有且其他用户不可写。禁止通配符、网段、DNS 解析、未知主机和任意 Socket 转发。应从可信渠道核验公钥，不接受未经核验的网络扫描结果；配置后重启 Central。主机范围在部署级维护，同一主机可供各自拥有合法 SSH 账号的多个 Web 用户自助登记，不需要逐用户核准。在 Central 上添加多台可信服务器即可统一管理。以后移除该文件中的条目只停止新登记；已有环境的固定绑定需另行撤销。

#### 兼容的人工核准流程

未配置自助登记或需要非标准 Codex Socket 路径时，按以下方式进行部署者核准。

部署者从可信渠道核实目标主机公钥、登录用户和实际 Socket 归属，再以中心服务的系统账号运行以下命令。省略 `--label`、`--socket-path` 时使用和网页相同的默认值。参数中的 IP、账号和路径均为示例。输出的批准 ID 用于撤销。

```sh
scripts/codex-rc approve-target --user alice --label lab --address 192.0.2.10 --port 22 \
  --linux-user coder --socket-path /srv/codex/app-server-control/app-server-control.sock \
  --host-key-file ./verified-host-ed25519.pub
scripts/codex-rc revoke-target APPROVAL_ID
```

所有者刷新登记状态后点击“添加已核准环境”。已有精确匹配的登记会直接加入本人的环境列表。一个实际 Codex 控制 Socket 只分配给一名 RC 用户；部署者须核对路径别名和转发地址。同一地址或同一主机公钥下的相同 Socket 路径发生冲突时，数据库拒绝再次分配。旧 v3 库中的冲突绑定在升级后停用，需重新核实归属。环境接口见 [v2 OpenAPI](docs/api-v2.json)，传输和凭证库细节见 [M2 验证](docs/central-m2-transport.md) 和 [M3 实现记录](docs/central-m3-foundation.md)。

打开已登记环境的“管理连接”，核对 SSH 用户、地址和主机指纹，使用临时密码、临时私钥或环境专用密钥验证。专用密钥需要部署者先运行 `scripts/codex-rc init-vault`，再由用户在网页生成公钥并授权给目标 Linux 账号。请备份私有中心目录中的数据库、`session-key` 和 `vault-key`。验证依次完成固定主机身份检查、SSH 认证、控制 Socket 握手、App Server 初始化和当前账号目录查询。空目录也会显示“已连接”。更换密钥时，在离线环境中生成候选公钥并在目标机授权，点击“验证新密钥”。SSH、Socket 和目录查询全部成功后才替换中心活动凭证。验证失败可以继续使用旧密钥；成功后可在目标机移除旧公钥。页面可以取消验证、断开和移除本人的环境，重启中心服务后需要再次点击连接。管理动作需要近期身份确认，登录超过 15 分钟时可在工作台输入 RC 账号密码确认，已选的 30 天登录到期时间保持原定日期。

连接成功后打开工作台的“会话”，可以查看全部在线环境或选择一台设备，按标题搜索、查看待处理状态或切换到已归档记录。每条会话保留环境名和原始 ID。聊天默认读取最近一页文字，点“较早消息”向前翻页，点“查看本轮执行记录”按需读取工具记录。状态栏按目标读取模型和额度，额度在目标内缓存 30 秒。归档列表、搜索、消息和执行记录的游标分别绑定到用户、环境和连接代次。中心进程重启后需重新验证 SSH 环境。浏览器 WebSocket 短暂断线时保留待恢复的环境/会话标识，重新验权和读取目录后恢复原会话及已读取范围内的阅读位置；加载过更多会话或历史后仍继续刷新。独立环境读取错误只影响对应环境。中心模式支持在选定环境中复制原始会话 ID，并显式点击“接入会话”或“恢复原会话”。验证当前账号目录和目标连接后，使用现有会话发送纯文本、补充指令和中断当前任务，支持常用提示词点击直接发送。操作 ID、目标和会话范围持久保存。断线或后台重启时未确认的操作显示为结果未知，需在原终端人工核对后解除阻塞；不会自动重新发送。中心模式已支持人工审批与结构化问答：列表待处理快捷按钮打开实际请求且不切换当前聊天，已加载会话自动订阅；未订阅成功的会话需手动接入，未加载历史需手动恢复后才可操作。已接入会话的新请求默认自动弹窗，可在“交互设置”切到会话内处理；弹窗初始聚焦已经选中的允许本次按钮（无可安全预选的操作时保持中性焦点），打开或持续按住 Enter 不会触发审批；主动按回车或点击后才提交，原生 resolved 事件确认后关闭。中心模式支持显式选择已连接环境及已核验的工作目录新建空白会话、重命名、归档、恢复归档和永久删除确认；操作日志按环境与会话隔离，重放相同操作 ID 不会重复执行，未知结果须人工核对。创建只使用当前账号的已知目录和远端 fs/getMetadata 核验，不执行任意 Shell，不自动开启 turn。新建的未物化会话立即合入当前环境目录；归档/删除检查活动状态、待交互及派生会话。真实归档/删除未测试。已接入会话支持模型/推理强度/Fast 和官方命名权限模式设置；权限模式只影响后续轮次且不绕过待处理审批。队列按环境、连接代次和会话的原生快照核验，写入前重查变化。详情按需读取目标、派生会话及任务目标，状态区显示目标独立额度（30 秒缓存）、模型、权限和上下文估算。图片按目标/连接/会话保存内存草稿，仅允许最多两张不超过 1 MB 的 PNG/JPEG/WebP，服务端重新编码并核验原生模型图像能力，不接受 URL 或路径；仅消息接口允许已认证的大请求体。中心新增显式扫描、按目标的历史内容搜索/原文预览及账号/用量只读 API。未验证能力不伪造。中心共享偏好按 Web 用户、环境及已核验 Codex 账户独立保存，支持置顶、多标签、已读和单环境拖动排序；使用 CAS，不覆盖其他设备的新修改。批量管理限所选单一环境及当前筛选，最多 20 项，逐项确认并在结果未知时跳过剩余项；操作查询支持离线授权环境、状态筛选、分页及显式人工核对。中心 Web Push 默认关闭，只有配置 `CODEX_RC_CENTRAL_PUSH_CONTACT` 且设备主动订阅后才发送通用状态；静音规则包含目标和账户，订阅/VAPID 密文保存在私有数据库，撤销设备或目标权限清理记录。

双模式当前功能、模拟验收及真实环境待验收边界详见 [M5 功能迁移矩阵](docs/central-feature-matrix.md)。

中心工作台默认平铺会话，也可按完整工作目录和环境分组，通过下拉菜单按最近/最早输入、最近/最早消息、标题升降序、目录名称或手动排序。所有设备列表支持同一授权环境内的手动排序，跨环境排序位置保留自动顺序。待处理会话始终优先；同一环境连接代次内的草稿在临时断线后恢复。额度按环境缓存并节流至 30 秒，聊天中的状态信息可以折叠。窄屏显示紧凑侧栏及独立聊天区域。批量管理仅作用于明确选择的单一环境，支持归档、删除及标签、置顶、已读等偏好操作。

## 开发与运行

需要 Python 3.11+、Node.js 20.19+/22.12+ 和现有 Codex CLI 共享后台。安装依赖并构建前端：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

初始化独立私有配置（不会覆盖已有证书或签名密钥），再设置 local 的 Web 用户名和密码：

```bash
.venv/bin/python scripts/init-dev-config.py --public-host <浏览器访问的IP或域名>
scripts/codex-rc set-local-account
```

`set-local-account` 默认用户名和初始密码均为 `admin`。首次登录后必须设置至少 12 字符、不同于原密码及用户名的新密码，才可进入工作台。常规密码修改入口在“设备 → 修改密码”。local 与 central 均在修改成功后撤销此前全部浏览器登录，并重新签发当前浏览器凭证。密码以带随机盐的不可逆 Argon2id 哈希保存，不保存明文。默认凭据只可从实际直连的可信 LAN HTTPS 监听地址首次设置，纯回环且无外部 Origin 的部署可从回环设置；FRP 不支持使用默认密码首次登录。请立即完成首次设置，避免在不可信局域网暴露初始账号。

首次初始化时可重复指定 `--public-host`，将公网域名/IP 和局域网 IP 一并纳入证书 SAN；已有证书不会被覆盖。对已有部署启用局域网时，应使用原信任链签发包含所有访问地址的新证书，或明确向客户端分发新信任证书；通过 `CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY` 选择新文件。

内部随机会话签名密钥保存在 `~/.config/codex-rc/access-token`，用户账号及 Argon2id 密码哈希保存在私有 `local-account.json` 中。开发证书为同目录下的 `tls.crt`。请通过可信渠道获取并验证证书指纹或将证书导入受信任的客户端；正式部署应换成经过可信 CA 验证的证书。**开发证书为自签名，不应无条件忽略浏览器证书警告。**

启动开发服务（将 `PUBLIC_HOST` 和 `TEST_THREAD` 替换为相应值）：

```bash
export CODEX_RC_ORIGINS="https://127.0.0.1:6201,https://localhost:6201,https://${PUBLIC_HOST}:6201"
# 可选：在可信局域网中同时监听本机指定的私有 IPv4。
# export CODEX_RC_LAN_HOST="${LAN_IP}"
export CODEX_RC_THREAD_ALLOWLIST="${TEST_THREAD}"
PYTHONPATH=backend .venv/bin/python -m codex_rc --mode local
```

访问 `https://<浏览器访问的IP或域名>:6201/`，使用 local Web 用户名与密码登录。配置文件存在时自动选择密码认证模式，旧版口令登录与一次性配对在此模式中禁用。登录有效期默认选中“记住登录 30 天”，在同一浏览器、同一 HTTPS 主机使用持久化安全 Cookie（局域网 IP 与公网 IP 各自登录一次）；刷新、关闭浏览器或重启代理不需要重新输入密码（首次密码设置完成后）。主动退出、密码轮换或过期会使凭证失效。浏览器不在 LocalStorage 中保存密码，服务端只在私有 `remember-sessions.sqlite3`（0600）中保存登录凭证摘要和过期时间。

若要管理当前 Linux 用户的所有已加载独立会话，在明确授权后将 `CODEX_RC_THREAD_ALLOWLIST` 设为空。点击“扫描会话”会扫描共享 Daemon 的 `thread/loaded/list`（包含分页）并刷新统一元数据目录。已保存历史会加入主列表但保持未加载状态，绝不因为扫描自动订阅或恢复。子代理和附属线程不作为独立会话加入。测试允许列表仍然有效，扫描接口不能绕过它。代理不启动新的 Codex 后台，也不改变已加载会话的执行配置。

主列表采用原生 Agents Overview 的同类索引查询：`GET /api/v1/threads?kind=catalog` 按官方目录时间分页（每页最多 100 个元数据，初次自动加载两页，更多显式加载），与实时活动快照按 Thread ID 合并；同 ID 的实时状态优先。状态下拉“未加载”（手机“历史”快捷入口）筛选未加载会话。搜索本地已读取目录并补充服务器标题或完整 UUID 查询，工作目录匹配基于已读取目录。每 60 秒或活动会话集合变化时刷新目录，支持按工作目录归组和不分组平铺，保留置顶、标签、输入时间排序以及手动排序。点击未加载行即可通过受账户/授权范围约束的 `thread/list` 成员核验和官方项目分页只读查看最近消息、加载更早历史及按需执行记录，不加入后台活动状态，也不触发恢复。点击“恢复会话”才会通过 `thread/resume` 唤醒原 Thread、进入同一聊天并启用输入；仅恢复不会自动执行 `turn/start`，不指定新模型、工作目录、沙箱或审批策略。已经加载的同一 ID 不重复创建会话。历史卡片、会话管理菜单和聊天顶部均可复制原始 ID。电脑和手机客户端的列表右侧 `···` 展开待办、置顶、隐藏、删除快捷操作；删除需权限及明确确认，不进入聊天即可操作。聊天页右上角的 `···` 打开完整管理菜单，保留复制 ID、复制终端恢复命令、标签、重命名、按状态恢复、归档、永久删除、快捷动作及会话详情等功能；手机使用底部浮窗。恢复命令只复制，不自动执行；central 使用当前授权目标的实际 Socket 路径，请在对应运行环境的终端中执行。终端可使用：

列表时间使用 `ThreadSummary.lastMessageAt`（Unix 秒）。用户消息优先发送开始时间，Codex 回复优先完成时间、生成中使用已知开始时间。历史目录保持元数据查询；只有进入可视范围的未加载/归档会话才串行请求 `/api/v1/threads/{id}/message-time`（归档加 `archived=true`），仅返回时间，后端通过官方降序 item cursor 最多读取 3 页×20 项并忽略工具记录，不唤醒会话。原生协议未提供时间或有界读取无法找到聊天消息时显示 `—`，不以目录排序或工具活动时间冒充。

```bash
codex resume <会话ID>
# 显式接入与 Codex RC 相同的共享后台
codex resume --remote unix:// <会话ID>
```

恢复的是已保存的对话与运行配置，不保证重新启动已被取消的命令、已退出的工具进程或未保存的输入。归档会话不自动恢复；其他账户、未授权会话或由其他执行后台占用的会话不可强行接管。

界面整理（标签、置顶、手动排序及已读标记）在可验证账户作用域及所有者权限下同步至 RC SQLite；旧浏览器偏好首次迁移时过滤未验证的会话 ID。设备主题、列表宽度、工具侧栏展开状态、折叠和状态栏布局独立保存在本机。账号作用域未知或代理受限时保守降级为本地偏好，不覆盖完整账户设置。不会写入 Codex 会话数据。目录折叠和标签只调整界面，不关闭或归档会话。会话列表参考 CLI Agents Overview 的 Directory 模式，按照会话的完整 cwd 自动归组；最近/最早输入排序同时控制目录和目录内会话：目录按各组最新/最早已知输入时间排序，有待交互的目录优先，同时间按目录名及完整路径稳定排序；目录筛选项仍按目录名自然升序。手动切换时间排序或恢复自动排序后，会话列表回到顶部，不改变当前聊天会话。目录标题及筛选项显示完整路径，长目录标题在窄屏换行；缺失目录单独归组，按目录名称排序时置底。移除自定义分组、创建/编辑/删除、移动与批量移动入口，旧分组数据不再影响归组，仅保留旧 API 兼容记录；有权限时，点击搜索按钮左侧「＋」打开新建会话选择器。保留按需展开的会话搜索框及筛选类型和值两个下拉框（状态、工作目录、标签，Central 另有设备），搜索与筛选共享对齐边距；细分割线下方提供批量管理、统一排序下拉菜单和目录折叠按钮，目录显示切换已放入底部三栏。显示方式和所选排序规则保存在本机并在刷新后恢复。目录视图默认按目录名称，平铺默认按最近输入；切换视图时保留非默认排序。删除重复状态标签按钮；一次选择一个筛选类型，切换类型自动清除旧条件，搜索也可匹配工作目录、标题及摘要。活动列表各目录内（或筛选后的平铺列表）优先显示待交互会话，再尊重手动置顶，其他会话默认按最后一次用户输入时间倒序，可切换为最早输入优先，未知时间始终置底，并以 ID 稳定打破同时间并列；默认输入时间排序下，未读和 Codex 输出、任务结束、用量刷新均不改变排序。另可显式选择最近/最早消息（仅使用已有真实消息时间，未知置底，不为排序读取完整历史）、标题升降序、目录名或手动排序；目录视图采用组内最早/最新时间或相应方向的标题作为目录排序依据。全部状态且无搜索时，可拖动会话行（电脑全行、手机头像，或聚焦行后使用上下方向键）在同目录（目录模式）或全列表（不分组模式）、同置顶层级的非待交互会话之间手动排列；Central 的排序按授权设备、连接及置顶层级独立保存，不改变其他设备顺序；手动排序使用共享组织偏好（受限范围降级本机），不会改变待交互优先级或实际工作目录。新发现的会话按输入时间排在手动项之后；点击“恢复自动排序”回到默认规则。行尾时间显示最近用户输入；活动会话历史时间不完整时使用已知用户消息所在轮次的开始时间，无法确定则不显示；未加载会话可显示目录时间。全部状态/全部目录且无搜索时默认不分组平铺，“按目录”位于其后作为可选显示方式；筛选结果保持平铺。旧版本自动保存的目录布局在升级时一次性迁移为平铺，之后的显式切换正常记住。切换不清除目录折叠偏好，不受折叠状态影响。未加载/归档筛选作用于已读取的目录页，更多结果可继续加载。未加载会话在没有已知用户输入时间时使用官方 recencyAt 目录排序时间，不把 Codex 执行更新时间作为活动会话排序依据。目录折叠保留会话数与待交互红点，可一键全部展开/折叠。折叠偏好使用本机目录标识散列保存，不将原工作目录路径写入浏览器偏好。聊天内容和未发送草稿不写入浏览器持久存储。点击发送或补充指令后立即在对话区显示带时间的本地消息并清空本会话输入框，异步发送无成功提示；优先以官方 userMessage.clientId 对应的 clientUserMessageId 合并服务端回显；对于缺失标识的旧记录，仅在操作确认成功后，用新增的同轮同文用户项目撤销本地临时气泡，不删除任何正式记录。已确认但长期未同步的临时气泡不永久滞留。失败或结果未知保留提醒及幂等操作保护，不自动重试。

| 环境变量 | 用途 |
| --- | --- |
| `CODEX_RC_THREAD_ALLOWLIST` | 逗号分隔的可访问会话 ID；联调限定测试会话，明确授权后可设为空以扫描当前用户的全部已加载独立会话 |
| `CODEX_RC_ORIGINS` | 精确允许的 HTTPS 浏览器来源，逗号分隔 |
| `CODEX_RC_CONFIG_DIR` | 私有配置目录，默认 `~/.config/codex-rc` |
| `CODEX_RC_TOKEN_FILE` | 内部会话摘要密钥文件（0600）；仅在显式旧版 token 模式中用作访问口令 |
| `CODEX_RC_ACCOUNT_FILE` | local 用户名和密码哈希私有文件，默认配置目录中的 `local-account.json` |
| `CODEX_RC_AUTH_MODE` | `password`：Web 账号密码（存在账号文件时自动启用）；`ssh`：仅 SSH 私有 Unix 通道；`token`：兼容旧版部署 |
| `CODEX_RC_SSH_WEB_SOCKET` | SSH-only 模式的绝对私有 Web Socket 路径，默认配置目录的 `web-6201.sock` |
| `CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY` | TLS 证书及私钥文件 |
| `CODEX_RC_SOCKET` | 共享后台 Unix Socket；默认根据 `CODEX_HOME` 查找 |
| `CODEX_RC_PORT` | 服务监听端口，local 默认 6201，central 默认 6202 |
| `CODEX_RC_LAN_HOST` | local 受认证 TCP 模式额外监听的本机私有 IPv4，默认不启用；保留 FRP 本机回环端口 |
| `CODEX_RC_HSTS_SECONDS` | 默认为 0（开发证书不强制 HSTS）；正式可信 HTTPS 域名部署并确认信任链后按需设置，例如 `31536000` |

## TOML 启动配置

可像 FRP 一样通过 `-c`（`--config`）指定一份 TOML 配置文件。Local 和 Central 各自使用独立配置；文件中的 `mode` 必填，不再需要额外传入 `--mode`：

```bash
# 复制模板到用户私有配置目录，然后取消 mode 注释，并按需启用其他配置项
cp examples/local.toml ~/.config/codex-rc/local.toml
cp examples/central.toml ~/.config/codex-rc/central.toml
# 校验配置及证书/私钥是否能正常加载和匹配，不启动服务
scripts/codex-rc -c ~/.config/codex-rc/local.toml --check
scripts/codex-rc -c ~/.config/codex-rc/central.toml --check
# 前台启动（已安装时可直接使用 codex-rc）
scripts/codex-rc -c ~/.config/codex-rc/local.toml
scripts/codex-rc -c ~/.config/codex-rc/central.toml
```

完整模板：[local.toml](examples/local.toml)、[central.toml](examples/central.toml)。模板按用途分段，所有字段均默认注释，并提供默认值及中文说明；复制后首先取消必填的 `mode` 注释，其余字段按需启用。最小配置如下（使用现有私有配置与证书）：

```toml
mode = "local" # 或 "central"
# 省略 port 和 origins 时使用相应模式的默认端口及 HTTPS Origin。
# config_dir = "~/.config/codex-rc"
```

- 通用字段：`mode`、`port`、`config_dir`（对应各自的私有目录）、`origins`（字符串数组）、`lan_host`、`tls_cert`、`tls_key`、`hsts_seconds`、`push_contact`。
- Central 专属：`ssh_known_hosts`（自助登记的可信主机公钥文件）。
- Local 专属：`codex_home`、`socket`、`token_file`、`account_file`、`auth_mode`、`ssh_web_socket`、`thread_allowlist`、`workspaces`（后两项为字符串数组）。
- 普通配置的优先级为**显式环境变量 > TOML > 内置默认值**；模式必须一致，不采用覆盖规则。未知字段、模式不适用字段、格式错误及无效类型均拒绝启动。路径支持 `~`，文件中的相对路径以 TOML 文件所在目录为基准，不展开 shell 变量。
- TOML 仅接受凭据文件路径，不接受密码、令牌或私钥内容。继续使用现有独立私有账号及会话密钥；不改变 HTTPS、会话授权及认证约束。模板不能代替首次初始化。自定义私有目录时，初始化账户仍需使用相应的 `CODEX_RC_CONFIG_DIR` 或 `CODEX_RC_CENTRAL_DIR`。
- `python -m codex_rc -c 文件`、`codex-rc serve -c 文件` 与 `codex-rc -c 文件` 等价。`--check` 验证启动配置与 TLS 文件，不连接 Codex、初始化数据库或监听端口。已有启动参数及环境变量方式保持兼容。
- 自定义 systemd 用户服务可在 `ExecStart` 中直接使用绝对路径 `/path/to/codex-rc -c /path/to/local.toml`；修改配置后重启对应 RC 服务即可生效。现有安装/更新/备份等管理命令仍使用原环境变量配置体系，不将 `-c` 悄悄应用到不相关的已注册服务。已有服务不会被自动迁移，避免变更端口、凭据和数据目录。

## 验证

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
npm --prefix frontend run build
# 首次浏览器验证安装引擎：cd frontend && npx playwright install chromium firefox webkit
npm --prefix frontend run test:browser
```

浏览器回归使用独立的静态页面服务和模拟 API，不访问真实会话。可以通过 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指定已安装的 Chromium。

原入口的回退构建以已验收发布记录为准。验证归档产物时，向 `npm --prefix frontend run test:legacy` 提供 `CODEX_RC_LEGACY_DIST`，指向该产物的 `frontend/dist`。可通过 `PLAYWRIGHT_BROWSER` 选择 Chromium、Firefox 或 WebKit。

2026-12-02 验证记录：

- Python 单元、Unix Socket 模拟集成及 Web 认证测试通过（20 项）。Vue 类型检查和生产构建通过。
- 模拟多会话浏览器回归通过：手动扫描发现新会话、安全 Markdown/代码渲染、消息历史加载、已保存历史查询/搜索/分页/复制 ID/恢复原 ID、目录分组/折叠/标签及迁移、列表快捷操作无需切换会话、后台确认后自动关闭、未读标记、审批请求未确认前保留、键盘选择、结构化回答、置顶持久化和移动端切换。手动打开完整审批默认选中并聚焦允许本次选项，不因打开窗口自动批准；不完整审批不会预选允许。
- 在用户专门指定的真实测试会话上，验证已加载会话发现、`thread/resume`、历史记录、WebSocket 实时更新、网页发送消息和 Codex 回复；真实命令审批的红点和审批卡显示正常，通过方向键选择拒绝并中断、Enter 提交后，服务端解决请求，红点清除，输入恢复。未执行被拒绝的命令。
- 在真实命令审批等待期间，另一 App Server 客户端成功重新订阅同一会话并收到未处理请求重放。Web 拒绝后，该客户端同时收到 `serverRequest/resolved`，验证真实跨客户端请求解决同步。
- 主动扫描已在当前开发机只读验证，已发现的独立活动会话均正常订阅，未对非测试会话发送消息、审批或中断操作。
- 记住登录已通过持久化凭证、密码轮换、退出撤销及 Cookie 安全属性测试；公网真实浏览器刷新免登录、实际服务重启后的原登录凭证及主动退出撤销均已验证。
- 新增历史分页与快捷请求读取均已在真实指定测试会话验证；本轮尝试触发快捷审批时测试命令直接完成，未获得真实待审批请求，因此仅记录快捷界面及自动关闭的模拟浏览器验收，不宣称新增快捷入口的真实审批已通过。
- 历史会话后台恢复的 `notLoaded → idle` 和保持同一 ID 已通过隔离协议与浏览器测试。真实当前账户历史列表与指定测试会话恢复接口已验证，测试会话当时已处于 idle，不另行激活其他用户工作会话，因此真实未加载历史的首次冷恢复仍需用户指定或关闭测试终端后专项验收。
- 阻塞结构化提问仍需真实环境专项验收。已在 Codex CLI 0.173.0 当前会话只读核实异步提问 `agentMessage.delivery = "async"` 及 `questions` 元数据，并补充独立非阻塞待答队列。答复采用目标版本 [原生问答文本格式](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/context-fragments/src/answered_question.rs)，明确人工操作后依最新会话状态通过 turn/steer 或 turn/start 提交；不会伪造审批 RPC。实时收到的未答问题保持可处理，重连/启动从最近两轮恢复问题并从近期历史识别原生答复，避免无限复活旧问答。普通聊天输入不因异步提问禁用；存在阻塞审批时必须先处理。已在指定当前会话由使用者手动完成真实异步提问选项答复与旧提问恢复验收，选项答复与自定义文字答复均可在会话回放中确认，且不再待答。未知请求类型只提示到原终端处理，不自动答复。

## 会话生命周期、模型与状态栏（0.3.0）

会话列表及聊天页管理浮窗提供复制终端恢复命令、重命名、归档、永久删除，历史和归档页面提供相应整理操作。归档可取消，永久删除通过官方 `thread/delete` 删除会话历史（包括派生会话），不回滚文件修改，必须在不可撤销提示中明确点击“确认删除”。正在执行、待审批、目标状态未知或派生会话超出授权范围时拒绝，绝不自动中断。未验证的上游能力会拒绝操作而非直接操作历史文件。

“批量管理”基于当前状态、目录和搜索筛选，支持批量添加/移除标签、置顶、标记已读，以及归档、取消归档和永久删除（最多 100 个明确选中的会话）。Local 和 Central 点击“批量管理”进入列表选择模式，使用原列表左侧复选框及现有筛选条件，不再弹出重复会话目录。批量管理下方显示操作下拉菜单、紧凑的“确认”按钮、全选/清空、计数及危险操作提示；拥有删除权限时默认选择永久删除，但不自动勾选会话或提交操作；切换操作、筛选或折叠目录时仅保留当前可见且仍符合条件的已选会话；Central 一批仅允许一个授权环境，可由首次勾选确定环境。危险操作使用单会话规范 API 逐一检查权限、当前账户、最新状态和派生会话，不提供未经校验的批量 RPC；删除需选定会话并明确点击显示数量的“确认删除”按钮。独立展示每项确认、拒绝、未知和跳过结果；出现未知结果、认证/连接变化或限流时停止后续写入，不自动重试、不保证整组事务回滚。详情见[数据一致性与 API 契约审计](docs/data-consistency-audit.md)。

聊天底部状态栏显示配置模型和推理强度、权限模式、记录的 Git 分支、上下文估算及账户额度；按对话区域实际可用宽度自动排版：空间足够时单行展示，空间不足时第一行保留模型与额度，第二行（上下文、权限及其他启用信息）默认收起，点击第一行右侧箭头展开或收起；恢复足够宽度时自动单行展示。Local 与 Central 共用紧凑布局及统一文字基线。手机布局或触屏设备按 Enter 提交非空消息后自动收起软键盘；输入法选词确认与 Shift+Enter 换行不会触发发送或收起键盘。点击模型可读取当前提供商目录，通过模型、推理强度和 Fast 开关明确更新后续轮次，保留安全策略；Fast 按目录支持情况启用，关闭清除 Fast 配置。状态栏额度仅显示剩余百分比（按时间窗顺序排列），额度重置时间直接显示在状态栏中，与剩余额度对应（按浏览器本地时区，非当天显示日期；窄屏展开第二行查看，未知时显示 —）；点击额度仍可查看完整时间窗及重置时间；点击上下文查看实时报告和累计 Token。上下文剩余比例按照 Codex CLI 0.173.0 的最近 Token 用量与固定基线计算（与目标版本源码口径一致，仍属于用量估算），无数据标记未知。账户额度按后端共享缓存刷新且不消耗使用权益。

## 模块化与跨设备同步（0.4.0）

FRP 或局域网入口的主脚本首次加载失败时，页面保留恢复链接并自动重试一次。已安装的 Web App 会检查首页标记和静态资源类型，网关即使以 HTTP 200 返回空白 HTML，也不会覆盖有效首页或写入脚本缓存。恢复过程保留原有登录 Cookie。

网络重连：启动阶段自动重试模式识别和只读身份查询；运行中网络或网关异常触发自动恢复提示、HTTP 状态重新核对及 WebSocket 重连。可取消的只读请求在页面仍有效时自动退避重试，恢复后清除连接提示；发送、审批、删除与其他写请求绝不自动重放，未知结果继续保留核对记录。

前端会话行、设备管理、生命周期、状态栏和界面设置独立组件化，后端抽离会话领域模型、生命周期、用量、偏好与事件层。`/api/v1/events` 提供带 epoch/revision 的初始快照和可合并会话摘要增量；浏览器遇到间隙或代次变化重新读取快照，聊天详情仍按需刷新。会话列表的待处理中心独立于隐藏/折叠状态。设置支持深浅色、系统主题、列表宽度和状态栏项排序；手机使用底部导航。共享偏好通过版本检查避免覆盖其他设备的更新。

## 原生队列、PWA 与通知（0.5.0）

聊天输入区和会话快捷动作已移除“队列”入口，现有 Codex 原生队列数据不改变。原队列 API 与授权及核对机制保留以兼容已有客户端；RC 不建立独立自动执行队列。普通发送和补充指令不变。新增代码高亮、工具耗时和截断提示，长内容可通过已授权 Thread 的 `thread/items/read` 分段加载。

Manifest 和 Service Worker 支持安装为 Web App；仅缓存公共壳及静态资源，不缓存 API 或排队离线执行操作。后台 Web Push 可选开启：为 RC 服务配置 `CODEX_RC_PUSH_CONTACT`（有效的 `mailto:` 或 HTTPS 联系 URI），通过可信 HTTPS 浏览器在通知设置中明确订阅。VAPID 私钥及订阅仅存 RC 私有数据库；通知不含会话正文，支持免打扰、单会话静音、撤销设备/退出后停止通知。仅支持明确允许的浏览器推送服务；未配置、浏览器不支持时正常降级。实际外部推送和手机安装仍需专项验证，不默认发送任何通知。

## 扩展会话能力及运维（0.6.0）

所有者可从当前已授权的活动及非归档已保存会话的现有工作目录选择项目，新建空白 Thread，不自动创建任务或改变安全配置。兼容 CLI 0.173.0 首次消息前尚未落盘的空白历史：创建成功后直接展示可输入的空聊天，不会把历史尚未持久化误报为创建失败；配置 `CODEX_RC_WORKSPACES`（Linux 以冒号分隔的绝对目录）时仅允许配置目录。目录在打开选择器、会话目录变更、每 60 秒及手动“刷新目录”时重新获取，创建时服务端重新核对；历史目录通过同账户官方索引分页，最多 20 页及 500 个目录，达到预算时明确显示不完整，受限会话范围禁用新建。会话列表可通过搜索和工作目录筛选定位项目，按工作目录自动归组；聊天支持最多两张各 1 MB 的 PNG/JPEG/WebP 图片（服务端验证、重新编码并移除元数据，只提供内存图片输入，不接受任意 URL 或路径）。模型必须声明支持图片；队列仍为文本管理。会话详情展示目标及已授权子会话、按需载入本轮较早内容和明确导出已加载消息，不独立接管子 Agent。额度详情展示后台提供的近期 Token 统计。

正式用户服务管理命令（安装使用已提交的源码、原子版本指针与锁定依赖，在干净构建后注册独立 `codex-rc.service`）：

```bash
./scripts/codex-rc version
./scripts/codex-rc doctor
./scripts/codex-rc install --dry-run
./scripts/codex-rc install --build-only
./scripts/codex-rc install
codex-rc start
codex-rc status
codex-rc update --source <本地源码仓库>
codex-rc rollback
```

安装工具支持显式 `--mode local` 和 `--mode central`（后者独立服务 codex-rc-central.service、6202、独立发布目录和配置），对应命令参见 [双模式运维与安全](docs/central-m7-operations.md)。中心提供私有加密备份、独立恢复密钥、隔离恢复演练及仅本用户可见的脱敏诊断。

安装不会停止现有开发服务、共享 Codex Daemon 或 FRPC；若 6201 已占用，`start` 明确失败。配置仍由私有目录及可选 `~/.config/codex-rc/service.env` 管理。构建版本在 `$XDG_DATA_HOME/codex-rc/releases`（默认 XDG 用户路径），更新前备份 RC 私有数据库，切换失败尽可能还原旧版本。`uninstall --yes` 只移除受管理的 RC 服务注册，保留私有数据。实际安装及生产迁移需另行明确进行，不与当前开发服务同时争抢端口。

## 候选版本（1.0.0-rc.3）

新增有界会话缓存、事件驱动扫描、操作 ID 跨刷新核对及离线导出的 [API v1 契约](docs/api-v1.json)，前端生成类型与 CI 契约校验。上下文剩余量参考 [0.173.0 协议源码](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/protocol/src/protocol.rs) 及 [CLI 使用口径](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/chatwidget.rs)。操作记录只保存待核对 ID，不保存消息、权限答案或附件；人工核对后可解除当前浏览器的重复操作阻止，不篡改后台结果。

Codex 输出使用柔和的浅灰蓝/深蓝灰气泡，保持深浅色文字对比度；进入或重新打开会话默认定位最新消息，手动向上阅读时不被实时刷新拉回。完整候选版测试及尚未关闭的正式发布门槛见 [发布验收清单](docs/release-checklist.md)。永久删除按照用户指示仅进行模拟验收，未删除真实会话。长期稳定性、真实设备以及可信公网正式部署未验收前不发布稳定的 `v1.0.0` 标签。

rc.3 默认文字分页及执行记录惰性加载；超过 120 条已加载消息才虚拟化已实际测量的视口外内容，界面设置可选择完整渲染。支持手机视觉视口高度及纵向偏移同步，软键盘弹出时输入框与工具栏保持可见、无需等到输入事件；保留主动缩放、键盘横向阅读表格和模态焦点返回。生产构建预压缩公共内容指纹 JS/CSS，支持 Brotli/gzip 协商及不可变缓存，认证、HTML、API 和聊天数据始终 no-store。三浏览器合成回归及选定无障碍规则检查不等同真机或完整 WCAG 认证。

## 扩展候选（1.0.0-rc.4）

rc.4 之后的开发 UI 改进：按工作目录自动归组、统一搜索及独立状态/工作目录下拉筛选；桌面工具侧栏可展开文字标题；桌面和手机统一将新建会话及设备管理移入侧栏、顶部使用搜索放大镜及扫描快捷键，搜索框按需展开并支持 Esc 清除筛选，扫描成功使用短暂提示，去除重复会话数量与底栏；桌面连接状态位于侧栏，手机标题保留连接提示及底部会话、待处理、历史导航。聊天底部状态栏可展开/收起上下文、额度等信息，手机默认折叠并保留模型与权限入口；移动端标题、消息和输入区采用更紧凑的边距；输入区粘贴按钮只把剪贴板文字插入草稿，受浏览器权限限制时引导手动粘贴；原 rc.4 不可变候选快照及长稳验证保持不变。

Local/Central 工作台的待交互默认显示在输入框上方的独立非模态交互区（未打开聊天时显示在可见区域底部），不抢占输入焦点、不遮挡输入框、不限制其他界面操作。关闭后可通过会话快捷按钮再次查看；在“界面设置 → 待处理交互”可切换为会话内处理。独立交互区按实际请求 ID 去重，只有人工选择才提交，不会因收到请求自动确认。会话内模式使用独立滚动区域，避免输入框遮挡审批或问答选项。 横幅折叠时不渲染完整交互表单，文件 Diff 展开后才渲染正文；同一请求的背景状态更新合并至约 3 秒间隔，无关消息或额度变化不触发立即重读详情。新请求、待处理 ID 变化及重连仍立即核对，所有人工响应提交前重新读取并验证最新完整请求。

R5 增加按需公式渲染、当前草稿图片放大与替换、会话快捷动作中心。常规消息不下载公式运行时；不默认保存附件、执行快捷 Shell 或自动批准。

R4 新增限单会话的手动历史搜索和分区详情；历史搜索逐页、可停止、按项目 ID 读取原消息，不维护全文索引。分叉和上下文压缩目前仅模拟契约，运行时禁用，等待真实隔离验收。

R3 优化长消息页面字节预算、宽表格阅读及设备阅读偏好；额度数值按 30 秒自动更新，切换会话复用账户级缓存，暂时读取失败保留上次有效数值并提示过时。

R2 新增非破坏性会话库批量整理、原生队列快照核对与拖拽/复制到草稿、上下文详细口径及工作目录搜索。新建空白会话保持原生共享后台和权限策略。

R1 在既有候选版基础上增加会话内已加载消息查找、逐条提示词/回复的官方时间戳（缺失显示未知）、多请求编号/折叠、自适应输入与手动收藏常用提示词。模板与草稿只在当前页面内存维护，用户点击模板时明确发送；消息时间不使用浏览器接收时间冒充。扩展源码阶段与原候选发布快照独立；验收进度见[扩展验证记录](docs/extension-validation.md)。

## 开发计划

完整的商用级优化方案及分阶段实施清单见：

- [设计方案](docs/design.md)：产品功能、交互、会话生命周期、模型与额度状态栏、前后端架构、API、数据一致性、安全和发布验收。
- [开发计划](docs/development-plan.md)：版本路线、任务编号、优先级、依赖、测试与验收条件。
- [同类项目参考](docs/reference-projects.md)：四个本地参考源码快照、架构/功能对照、安全边界与采用优先级。
- [详细功能借鉴分析](docs/reference-feature-analysis.md)：逐项目功能证据、RC 差距、后续功能设计及分批开发验收建议。
- [扩展验证记录](docs/extension-validation.md)：各阶段基线、能力矩阵、模拟测试及未验证事项。
- [参考功能扩展开发计划](docs/extension-development-plan.md)：17 项需求的 R0～R6 详细实施、接口、安全与验收任务；与原正式发布验收分开管理。
- [安全发布复核](docs/security-review.md)：威胁模型、ASVS 控制方向、目前开发侧证据及正式部署门槛。

以下为原基础能力的进度记录；参考功能扩展以扩展计划和验证记录的逐项状态为准，未实施或未验证的功能不视为已上线。

- [x] App Server 连接、自动会话发现、重试及实时订阅。
- [x] 会话列表、聊天窗口、会话搜索、实时状态及移动端布局。
- [x] 命令审批、结构化提问组件、文本输入和键盘交互。
- [x] HTTPS、登录、来源校验、会话访问范围及自动化测试。
- [x] 历史分页、未读提示、会话分组与折叠、视图标签添加/移除、置顶和列表快捷交互。
- [x] 已保存历史会话浏览、搜索、手动后台恢复及 ID 复制。
- [ ] 更多请求类型、跨设备界面偏好同步及长期运行可靠性验证。
- [ ] 验证更多真实结构化提问及不同 Codex 版本的兼容性。

## SSH 私网连接

支持显式 `CODEX_RC_AUTH_MODE=ssh` 的 SSH-only 模式：SSH 通过服务器原有密码或密钥策略认证，随后经同 UID 的私有 Unix Web Socket 直接打开 HTTPS 页面，不需要网页口令、一次性挑战或配对码，不上传私钥。该模式不监听服务器 TCP 6201，核验 Linux 内核 peer UID 与 Codex Socket 所有权；旧认证 API 及旧 Cookie 在此模式不可用。详见 [SSH-only 认证与访问](docs/ssh-access.md)。既有 `token` 部署保留原有安全认证，不会在升级时自动切换或开放未认证的公网入口。

## 安全设计

0.2.0 增加设备身份、一次性配对、只读/消息/人工交互权限、独立撤销、最小审计和操作 ID 去重。设置入口在会话列表底部“设备”，主口令登录为所有者；低权限设备使用配对登录。旧记住登录 Cookie 经成功验证后迁移为所有者设备。新增 `/api/v1` 接口兼容旧路径，`/api/v1/health/ready` 表示后台连接及同步状态；操作结果未知时应查询操作状态或在原终端核对，不自动重放。活动发现同时核对当前账户的已保存会话目录，因此首次尚未持久化的会话可能延迟显示。超长或缺少关键上下文的审批不提供远程允许。

当前仍属开发验证，不宣称已通过生产级安全审计；可信公网入口、完整协议兼容、更多真实双客户端并发及长稳测试仍需专项验证。详见 [验证记录](docs/validation.md)。

- 保留 Codex 原有沙箱、权限及审批策略，不自动批准任何交互请求。
- 不需要将 Codex 的登录凭证传输到浏览器或另一个服务器。
- 默认限制服务的监听范围；远程访问通过可信私网、SSH 隧道或启用认证的 HTTPS。
- 不读取或修改 Codex 私有数据库作为控制手段，不因代理启停而擅自重启共享 Daemon。

## 参考

- [Codex App Server API](https://developers.openai.com/codex/app-server)
- [Codex App Server 双客户端接入测试](https://github.com/openai/codex/blob/main/codex-rs/app-server-test-client/README.md#testing-thread-rejoin-behavior)
- [Codex 开源仓库](https://github.com/openai/codex)


## 双模式候选（1.0.0-rc.5）

中心模式已实现个人工作区、多环境授权管理、历史检索、会话原生控制、模型与权限、队列、图片、通知、操作查询及批量偏好。旧 Local 和 Central 可以在隔离候选环境分别测试，默认验证端口为 Local `6201`、Central `6202`，各自使用独立私有配置、发布目录和登录体系。

Central 同时连接多个环境时，先返回目录的环境先显示会话。审批通知可以在其他环境仍在加载时出现。多台设备同时读取同一目录时，服务合并相同的在途读取，每台设备仍单独核验权限。三轮慢目标对照的负载和结果见[隔离工作台性能测量](docs/enterprise-performance.md)。

候选验收依据 [rc.5 双模式验收记录](docs/central-m8-candidate.md) 与 [M7 运维手册](docs/central-m7-operations.md)。当前仅开发部署，不创建稳定标签；24 小时基准、72 小时候选长稳、独立安全复核及明确授权的真实环境专项仍需完成。永久删除只做模拟验收。


### 会话标签与统一工作台界面

- “用户资料”中的“清除本设备界面数据”会清除当前工作区的浏览器界面缓存和内存草稿。服务端已同步的标签、置顶和已读标记可再次读取，待核对操作仍可按原操作 ID 查询。Local 使用已验证设备及上游账号区分缓存，旧浏览器数据只在已有账号标记匹配时迁入。
- 原隐藏入口由标签管理取代。每个会话最多 16 个标签；账户/授权环境最多 64 个标签定义。支持八种颜色圆点、自定义名称及文本符号，列表以紧凑标记展示；标签筛选可和状态、目录或环境组合使用。
- Local 使用账户作用域偏好 CAS，Central 使用 Web 用户、目标环境、连接代次及已核验 Codex 账户作用域。标签定义与会话映射一起校验、同步；旧客户端省略新字段时不覆盖标签。旧隐藏记录在界面转为「原隐藏」标签，所有会话正常显示；下一次偏好写入持久化转换。
- 行管理中的「编辑标签」支持创建、重命名、修改颜色/符号和多选。筛选菜单中的「管理标签」可维护定义；Central 按选定运行环境维护。删除标签只移除标记，不删除会话；批量管理可添加/移除指定标签。
- 桌面、窄屏及深浅主题采用独立的石墨/灰蓝视觉语言；助手消息使用低干扰阅读面，用户消息与工具记录清楚区分，输入区统一为紧凑卡片，状态栏及交互区不遮挡编辑框。Central 增加设备侧主题切换并跟随系统。
