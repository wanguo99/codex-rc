# Codex RC 逐项方案对照

[离线交互清单](../index.html#review) · [逐项建议 CSV](recommendations.csv) · [证据与反查 CSV](evidence.csv) · [统计数据](stats.json) · [原差距报告](../gaps.md)

**建议先让 Rust 对齐现有工作台，在会改变用户任务的地方单独核对原生语义。** 多设备与终端并行是 RC 的关键约束。先确保“谁能看、谁能写、发到了哪一轮、结果能否核对”，再考虑改前端或引入后台任务。当前建议保留共享工作台、官方 App Server 和按所有者独立认证的 SSH 连接。

本次比较以主线 `d2af81d9`、Rust `f4d78516` 和下表固定版本为准。1,424 项逐项评审中，1,291 项引用外部实现，133 项独立判断。参考项目中标作“测试”的内容指源码中的用例或断言。本次没有运行这些项目，没有对其性能、兼容性或生产可靠性作实测背书。RC 原先的[验证记录与限制](../crosscheck.md)单独保留。

## 建议先看的四个问题

1. **发送和追加**　已加载不一定允许直接输入。终端先开轮时，原生启动也可能落入正在执行的轮次。先处理 [F12-005](by-domain/F12.md#f12-005) 与 [F12-001](by-domain/F12.md#f12-001)。[原生能力字段](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread_data.rs#L277-L282) · [活动轮竞争用例](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/turn_start.rs#L752-L771)
2. **Mac 共享会话**　借用 Gateway 的双用户协作与移除一方主机测试，分别验证 Web 授权和服务账号例外。参见 [F05-029](by-domain/F05.md#f05-029) 和 [F24-107](by-domain/F24.md#f24-107)。[双账号接入](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L24-L46) · [移除一方后的连续输出](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L69-L87)
3. **主线自身的差异**　[F19-030](by-domain/F19.md#f19-030) 不能只凭百分比判断额度恢复。[F18-034](by-domain/F18.md#f18-034) 应区分保存目标与启动任务。[额度许可字段](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/account.rs#L392-L399) · [新目标缺省状态](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/thread_goal_processor.rs#L138-L168)
4. **原版前端兼容**　[F21-030](by-domain/F21.md#f21-030) 和 [F21-031](by-domain/F21.md#f21-031) 统一调用的排序方法在 Rust 返回 405。核对 [F21-128](by-domain/F21.md#f21-128) 的整组事务、[F21-129](by-domain/F21.md#f21-129) 的隐藏位置与 [F21-133](by-domain/F21.md#f21-133) 的通知时机。[F21-001](by-domain/F21.md#f21-001) 的外观保存仍返回 422，还需兼容完整菜单请求和字段省略。见[主线增量与复现结果](../updates/d2af81d9.md)、[提交后再发布配置](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/user-config-mutation-service.ts#L16-L51)及[按用户通知](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/pinned-thread-events.ts#L6-L29)。
5. **空闲重拟与跨端协作**　[F18-106](by-domain/F18.md#f18-106) 需要在最后写入前复查原生事件，[F18-107](by-domain/F18.md#f18-107) 仅提交一次目标编辑。[F18-090](by-domain/F18.md#f18-090) 的目标统计独立于普通消息和页面计时。针对菜单、目标和回执的跨端用例见 [F24-107](by-domain/F24.md#f24-107)。

## 24 个功能域

点击领域即可按原编号逐条查看现有行为、判断、建议、待执行用例与源码出处。`P0–P6` 继承[原迁移顺序](../gaps.md)，仅表示依赖关系，具体风险需逐项评估。每项只计一次，不按条数估工期。GitHub 直接查看下表中的 Markdown，下载单文件 HTML 后可离线组合筛选、查完整路径、导出全部命中行。

| 逐项阅读 | 次序 | 保留 | 补齐 | 调整 | 试验 | 暂缓 | 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [F01 · 服务启动与配置](by-domain/F01.md) | P0 | 17 | 23 | 5 | 1 | 9 | 55 |
| [F02 · Web 身份认证](by-domain/F02.md) | P0 | 25 | 10 | 2 | 1 | 3 | 41 |
| [F03 · 账号管理](by-domain/F03.md) | P0 | 9 | 29 | 0 | 0 | 12 | 50 |
| [F04 · 工作区与授权](by-domain/F04.md) | P0 | 4 | 10 | 1 | 0 | 0 | 15 |
| [F05 · SSH 环境管理](by-domain/F05.md) | P1 | 16 | 25 | 8 | 1 | 15 | 65 |
| [F06 · SSH 凭据管理](by-domain/F06.md) | P1 | 4 | 18 | 2 | 0 | 1 | 25 |
| [F07 · SSH 连接生命周期](by-domain/F07.md) | P1 | 12 | 28 | 4 | 1 | 0 | 45 |
| [F08 · Codex 后台接入](by-domain/F08.md) | P1 | 13 | 23 | 6 | 1 | 0 | 43 |
| [F09 · 会话发现与目录](by-domain/F09.md) | P2 | 43 | 28 | 9 | 1 | 2 | 83 |
| [F10 · 会话生命周期](by-domain/F10.md) | P3 | 12 | 24 | 4 | 0 | 1 | 41 |
| [F11 · 目录与文件管理](by-domain/F11.md) | P3 | 17 | 19 | 3 | 0 | 0 | 39 |
| [F12 · 消息发送](by-domain/F12.md) | P3 | 16 | 11 | 6 | 0 | 0 | 33 |
| [F13 · 附件与图片](by-domain/F13.md) | P3 | 14 | 10 | 3 | 2 | 0 | 29 |
| [F14 · 实时监控](by-domain/F14.md) | P2 | 9 | 21 | 2 | 1 | 0 | 33 |
| [F15 · 人工交互](by-domain/F15.md) | P3 | 25 | 31 | 13 | 1 | 1 | 71 |
| [F16 · 历史与阅读](by-domain/F16.md) | P2 | 27 | 38 | 4 | 3 | 0 | 72 |
| [F17 · 内容展示](by-domain/F17.md) | P4 | 27 | 20 | 1 | 4 | 0 | 52 |
| [F18 · 计划与目标](by-domain/F18.md) | P4 | 13 | 84 | 8 | 2 | 2 | 109 |
| [F19 · 模型与账户](by-domain/F19.md) | P4 | 4 | 23 | 5 | 1 | 1 | 34 |
| [F20 · SSH 交互终端](by-domain/F20.md) | P5 | 32 | 36 | 2 | 3 | 2 | 75 |
| [F21 · 个人设置与多端协同](by-domain/F21.md) | P5 | 59 | 65 | 4 | 5 | 1 | 134 |
| [F22 · 通知与移动端](by-domain/F22.md) | P5 | 27 | 24 | 6 | 1 | 0 | 58 |
| [F23 · 操作可靠性与安全](by-domain/F23.md) | P0 | 15 | 39 | 6 | 1 | 0 | 61 |
| [F24 · 运维与发布](by-domain/F24.md) | P6 | 36 | 33 | 2 | 0 | 90 | 161 |

## 如何理解建议

| 建议 | 项数 | 含义 |
| --- | --- | --- |
| 保留 | 476 | 当前做法与约束相符，维持相应行为和回归检查。 |
| 补齐 | 672 | 主线已有可沿用的行为，Rust 仍需补实现或验收。 |
| 调整 | 106 | 现有实现或直接移植存在具体问题，建议改变处理方式。 |
| 试验 | 30 | 结论依赖真实设备、协议版本或负载，先设计对照验证。 |
| 暂缓 | 140 | 已有明确的范围限制或前置条件，满足条件后再评估。 |

| 对照关系 | 项数 | 证据能说明什么 |
| --- | --- | --- |
| 同类 | 414 | 参考项目解决相近的用户问题，可直接比较做法。 |
| 机制 | 561 | 借用能独立检验的局部实现，不能据此推断整个功能相同。 |
| 边界 | 316 | 参考做法的身份、运行环境或副作用不同，需要明确限制。 |
| 独立 | 133 | 本次没有采用外部实现作依据，只按 RC 的现有代码和约束判断。 |

“保留”只针对所述选择，原有缺口仍以功能清单为准。“暂缓”包含首期明确不做的桌面窗口、旧库接管和正式发布等项目。“试验”列出采用条件，不把预期收益写成实测结论。各项目的关联数可重叠，按项目筛选时任一直接引用命中即保留该功能。

| 原 Rust 状态 | 保留 | 补齐 | 调整 | 试验 | 暂缓 | 合计 |
| --- | --- | --- | --- | --- | --- | --- |
| 已实现 | 107 | 0 | 4 | 0 | 0 | 111 |
| 部分实现 | 15 | 272 | 68 | 8 | 8 | 371 |
| 占位实现 | 0 | 176 | 11 | 4 | 32 | 223 |
| 未实现 | 0 | 224 | 21 | 8 | 88 | 341 |
| 前端直接复用 | 343 | 0 | 2 | 10 | 5 | 360 |
| 不适用 | 11 | 0 | 0 | 0 | 7 | 18 |

| 已实现但仍建议复核的行为 | 建议 | 需要确认的事情 |
| --- | --- | --- |
| [F10-007](by-domain/F10.md#f10-007) 恢复失败撤销临时登记 | 调整 | Rust 失败后按 ID 移除临时记录能避免假在线，旧任务晚失败时需确保不会连带清理新记录。 |
| [F10-010](by-domain/F10.md#f10-010) 生成终端恢复命令 | 调整 | 既有前端只识别 Unix 路径与 Windows 默认端点，Rust 的 Mac 默认端点尚未覆盖。 |
| [F12-001](by-domain/F12.md#f12-001) 空闲会话发送普通文本 | 调整 | 主线和 Rust 都在看到空闲时请求启动。其他终端可在核验后先开启一轮，原生服务可能把本次启动当成追加。 |
| [F15-022](by-domain/F15.md#f15-022) 命令执行审批和本会话授权 | 调整 | 普通审批已按原生列表过滤，缺省时主线可能同时展示会话允许和拒绝，附加权限请求在官方终端的缺省集合更窄。 |

## 参考项目

| 参考项目与固定版本 | 主要对照内容 | 关联功能 | 证据 | 文件 | 行段 |
| --- | --- | --- | --- | --- | --- |
| [yunhaoli24/codex-gateway `fa1cd2b6`](https://github.com/yunhaoli24/codex-gateway/tree/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2) | 多主机 SSH、共享后台、实时工作台、通知与终端 | 789 | 209 | 195 | 389 |
| [openai/codex `cc8ab2ea`](https://github.com/openai/codex/tree/cc8ab2ea5654c15673ca3095fee461c88429a0c3) | App Server、终端交互和共享 daemon 的版本基准 | 447 | 117 | 74 | 252 |
| [sjtrny/codex-web `060250d2`](https://github.com/sjtrny/codex-web/tree/060250d2559e1b0ba11de3be72bbd838829b4eb1) | 共享会话、按需历史、阅读与静态资源 | 71 | 19 | 13 | 40 |
| [DrA1ex/codex-web `3d8ee3ea`](https://github.com/DrA1ex/codex-web/tree/3d8ee3ea3b4a8ec539bc50ce0cf86ff4b5aab68c) | 消息排队、运行状态、额度与模拟回归 | 38 | 7 | 6 | 11 |
| [Dimillian/CodexMonitor `dd61b9ab`](https://github.com/Dimillian/CodexMonitor/tree/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5) | Rust 和桌面客户端的工作区、跨进程事件与交互状态 | 121 | 32 | 36 | 67 |
| [filebrowser/filebrowser `833d9088`](https://github.com/filebrowser/filebrowser/tree/833d908884d5c801f30f5c098d7977177eb3a36b) | 用户、目录范围、共享配置与文件操作的局部对照 | 48 | 16 | 10 | 26 |
| [syncthing/syncthing `73826298`](https://github.com/syncthing/syncthing/tree/738262989860d2d51c46edaff31aa700831704db) | 跨平台发布、运行诊断、升级与事件传递的工程对照 | 76 | 20 | 13 | 36 |
| [restic/restic `4ed79c0a`](https://github.com/restic/restic/tree/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e) | 备份预演、验证与恢复的工程对照 | 36 | 8 | 10 | 19 |

共 428 条证据，引用 357 个源码文件中的行段 840 次。按仓库、提交、路径及行号去重后为 833 个不同区间。点击项目名可查看固定提交。下方的项目链接直达具体代码，同一条证据旁的数字表示补充位置。单项的完整用途、限制与关联编号见[证据表](evidence.csv)。锁定清单只包含定位、对象标识、行数和校验值。重新核验步骤见[维护说明](../AUTHORING.md)。

## 各项目最值得先看的做法

每个项目选一项作为阅读入口。点击项目名查看实际实现或用例，点击编号查看该功能的现状和验证条件。离线页选择项目后，建议计数会随当前条件更新。

| 项目与源码 | 具体做法 | 用于 RC 时的取舍 | 对应功能 |
| --- | --- | --- | --- |
| [Codex Gateway A052](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L24-L46) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L48-L65) | 让第二个 Web 账号单独登录同一远端，追加后刷新，核对双方仍在同一条会话上。 | Mac 上可共享获得授权的原生会话。两个 Web 所有者分别认证和持有连接，撤销一方时核对另一方仍能接收事件。 | [F08-001](by-domain/F08.md#f08-001) |
| [OpenAI Codex CLI 0.180.0 B038](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L187-L198) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/turn_processor.rs#L839-L857) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/turn_start.rs#L752-L771) | 复用官方用例的时序，让终端在网页检查空闲后先开一轮，再观察启动请求返回的轮次。 | 把实际回包与原生事件对齐。落入已有轮次时保留操作记录，不显示新轮次已创建，不自动补发。 | [F12-001](by-domain/F12.md#f12-001) |
| [Codex Web · sjtrny C040](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/app.py#L1167-L1198) [2](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/app.py#L1245-L1263) | 检索时区分已扫描、跳过和截断，让使用者看得出结果是否完整。 | 按授权目录分批读取，限制单次工作量。评估原生搜索时同时比较漏掉的结果、越界结果和首个命中的等待时间。 | [F16-027](by-domain/F16.md#f16-027) |
| [Codex Web · DrA1ex B041](https://github.com/DrA1ex/codex-web/blob/3d8ee3ea3b4a8ec539bc50ce0cf86ff4b5aab68c/src/app/steering.js#L138-L163) [2](https://github.com/DrA1ex/codex-web/blob/3d8ee3ea3b4a8ec539bc50ce0cf86ff4b5aab68c/src/app/steering.js#L192-L212) | 用客户端标识把待发送的消息气泡与原生回显关联，减少重复展示。 | 显示匹配只更新界面。投递结果仍按原操作 ID 查证，响应丢失时不靠文本相似度推定成功或自动重发。 | [F12-007](by-domain/F12.md#f12-007) |
| [CodexMonitor C002](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src-tauri/src/bin/codex_monitor_daemon/transport.rs#L28-L31) [2](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src-tauri/src/bin/codex_monitor_daemon/rpc.rs#L186-L200) | 让并发许可随任务释放，任务取消或出错时也归还名额。 | RC 要约束长期占用的连接。保留握手频率限制，同时检查服务、账号和设备的活跃连接数。 | [F14-002](by-domain/F14.md#f14-002) |
| [File Browser B036](https://github.com/filebrowser/filebrowser/blob/833d908884d5c801f30f5c098d7977177eb3a36b/http/tus_handlers.go#L221-L243) [2](https://github.com/filebrowser/filebrowser/blob/833d908884d5c801f30f5c098d7977177eb3a36b/http/tus_handlers.go#L260-L293) | 把声明长度、实际写入位置和剩余字节分开检查，覆盖短写和超长输入。 | 经 SFTP 分块写入时持续核验授权与目录。中途撤权或长度不符时不发布最终文件，首期保留整次重试。 | [F11-032](by-domain/F11.md#f11-032) |
| [Syncthing D079](https://github.com/syncthing/syncthing/blob/738262989860d2d51c46edaff31aa700831704db/lib/upgrade/upgrade_supported.go#L370-L399) | 安装前确认签名覆盖候选文件名和程序内容，防止给当前系统选错包。 | 把可发现版本和可安装版本分开。平台、签名、管理权限和安装器条件满足后才开放升级。 | [F24-013](by-domain/F24.md#f24-013) |
| [restic D092](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_restore.go#L130-L157) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_restore.go#L246-L278) | 显式选择恢复目录，先预演，再检查实际落盘的文件。 | 接管旧库前还要在隔离副本检查数据库可读、管理员可用、撤权记录和凭据状态。首期继续使用独立测试目录。 | [F24-045](by-domain/F24.md#f24-045) |

## 宿主与目标的验证范围

沿用独立新目录、合成或授权测试账号。首期仅交付 CLI 加原版 Web 工作台。Windows 本机只接入启动 RC 的当前 Windows 用户，Apple Silicon Mac 需要多系统账号和多 Web 账号。普通账号可独立认证后共享原生会话，服务运行账号仅允许指定 Web 所有者。均经 SSH 认证。Intel Mac、桌面安装器、旧库接管与生产切换不计入本期。

下表列出验收任务。Linux 现有隔离与模拟结果只证明其覆盖的路径，其余需要真实宿主记录。不得以静态阅读、交叉编译或容器模拟代替真机结论。

| RC 宿主 | Linux 目标 | Windows 目标 | Apple Silicon Mac 目标 |
| --- | --- | --- | --- |
| Linux | 已有隔离证据，补并发与故障复核 | 验固定代理及标准后台 | 验多账号与分别撤权 |
| Windows | 验 StreamLocal 和路径显示 | 验本机启动用户及固定代理 | 验 Mac 多用户与断线恢复 |
| Apple Silicon Mac | 验授权 Socket 与目录 | 验 npm 和独立 CLI | 验本机多账号、共享及服务账号归属 |

每格都要核对已运行会话发现、状态同步、发送与指定轮次追加、审批与问答、历史手动恢复和受权目录新建。记录实际二进制、工作台摘要、原生命令版本与系统架构。每次退出 RC 后，原终端应仍可操作。未明确授权时不向真实会话发送消息或审批，永久删除只做模拟。

## 28 个优先核对的跨功能问题

以下选取 149 个不同编号。它们是便于联调的阅读顺序，原来的分期计划和实现状态不变。

### 先核对

#### 1. 直接输入必须有明确许可

[F12-005](by-domain/F12.md#f12-005) · [F15-002](by-domain/F15.md#f15-002)

主线只认明确允许。Rust 的会话判断及发送前回读只排除 false，固定版 Codex 还把空值解释为能力不可用。该字段属于实验能力。 [OpenAI Codex CLI 0.180.0 · 直接输入能力与等待标志](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread_data.rs#L277-L282) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1865-L1882)

**建议**　把列表、控制摘要和写出前复核统一到同一个判定。未提供字段的后台保留浏览能力，不能猜测可写。

**验证办法**　分别模拟缺字段、空、假、真和回读时刚变为假。只有前后均为真且当前授权仍有效才可发送。

#### 2. 发送可能赶上终端刚开启的轮次

[F12-001](by-domain/F12.md#f12-001) · [F12-002](by-domain/F12.md#f12-002) · [F23-026](by-domain/F23.md#f23-026)

网页检查空闲与原生接收请求之间存在竞争。官方测试断言已有活动轮时再次调用 turn/start 可以返回原轮次。服务内串行不能锁住另一终端。 [Codex Gateway · 串行启动与定向追加](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/turn-commands.ts#L21-L45) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/turn-commands.ts#L58-L95) · [OpenAI Codex CLI 0.180.0 · 启动与已有轮次竞争](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L187-L198) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/turn_processor.rs#L839-L857) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/turn_start.rs#L752-L771) · [OpenAI Codex CLI 0.180.0 · 追加前提与中断定位](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L339-L344) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/turn.rs#L367-L390)

**建议**　保留网页对发送和追加的区分。追加绑定预期轮次，启动核对实际回包与可见事件，证据冲突进入查证。不能承诺跨客户端原子地只开新轮。

**验证办法**　在模拟终端与网页间设置同步点，让终端先开轮。原轮次返回时不报新建成功，不自动再发。

#### 3. 审批转交、原生解决与人工核对各记一笔

[F15-010](by-domain/F15.md#f15-010) · [F15-046](by-domain/F15.md#f15-046) · [F23-039](by-domain/F23.md#f23-039) · [F23-041](by-domain/F23.md#f23-041) · [F23-059](by-domain/F23.md#f23-059)

Gateway 的转交路径成功后清理待办。RC 还有终端与多位用户同时处理的情况，解决通知本身也没有证明具体是谁的答案生效。 [OpenAI Codex CLI 0.180.0 · 请求解决与回调身份](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/notification.rs#L74-L77) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/item.rs#L1718-L1735) · [Codex Gateway · 转交请求响应后的清理时点](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/realtime/server-request-response.ts#L13-L27) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/turn-commands.ts#L120-L130) · [OpenAI Codex CLI 0.180.0 · 原生请求有独立解决信号](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/outgoing_message.rs#L290-L309) · [OpenAI Codex CLI 0.180.0 · 持久幂等键跨对象删除保留](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects.rs#L164-L190) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects.rs#L209-L247) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects_tests.rs#L177-L219)

**建议**　保留待确认状态。以原请求、操作、目标代次和执行身份结算。重复人工核对只返回首次时间，迟到确认保留核对痕迹。

**验证办法**　模拟两端抢答、投递后断线、重复点击核对和旧代次同号事件。只解除匹配项，不重答，不把对端选择记成本端批准。

#### 4. 按原生授权判断额度能否恢复

[F19-030](by-domain/F19.md#f19-030) · [F24-092](by-domain/F24.md#f24-092)

主线在窗口值均低于百分之百等条件下可返回 ready。固定版协议和 TUI 用例明确要求后端许可，额度数字不能证明可以恢复。 [OpenAI Codex CLI 0.180.0 · 普通用量许可与恢复依据](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/account.rs#L392-L399) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/account_processor.rs#L1326-L1341) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tui/src/app/tests/luna_reserve_recovery_tests.rs#L319-L339) · [OpenAI Codex CLI 0.180.0 · 额度读取有提供方和明确许可](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/account.rs#L373-L385) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/account.rs#L392-L402)

**建议**　百分比继续用于展示。ordinaryUsageAllowed 为空或无此能力时保持未知，明确允许且无其他限制才提示可恢复，明确受限继续等待。

**验证办法**　同一账户、同一零用量分别返回空、假和真，验证三种显示。另核对线程提供方与默认提供方不同的情况。

#### 5. 只保存目标时不要意外开工

[F18-032](by-domain/F18.md#f18-032) · [F18-033](by-domain/F18.md#f18-033) · [F18-034](by-domain/F18.md#f18-034) · [F18-051](by-domain/F18.md#f18-051)

创建新目标省略状态时原生默认激活。原生先发响应再应用运行效果，短时间内没有看到新轮不能证明没有开工。 [OpenAI Codex CLI 0.180.0 · 激活目标与后台启动的时序](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/thread_goal_processor.rs#L138-L168) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/thread_goal_processor.rs#L242-L250) · [OpenAI Codex CLI 0.180.0 · 原生排队输入查询](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/common.rs#L702-L707) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1061-L1078)

**建议**　仅保存明确用 paused，开始工作需单独确认。缺少选择时要求重新选择，默认不按固定等待时间自动补发。

**验证办法**　让原生效果延迟到观察窗口之后再出现，确认仅保存零启动、明确开始无第二次指令。

#### 6. 永久删除前必须覆盖关联树

[F10-013](by-domain/F10.md#f10-013) · [F10-015](by-domain/F10.md#f10-015) · [F10-020](by-domain/F10.md#f10-020) · [F10-028](by-domain/F10.md#f10-028)

官方删除测试覆盖后代和根的删除通知。仅核验用户点击的根会话不足以约束实际影响范围。 [OpenAI Codex CLI 0.180.0 · 删除预检与派生通知顺序](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/thread_delete.rs#L81-L120) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_delete.rs#L264-L282)

**建议**　保留 Rust 当前拒绝路径，直到能证明所有受影响对象均已授权、无未决交互且有效引用数为零。无法判明范围或占用时继续拒绝。

**验证办法**　只用模拟数据构造孙会话在用、跨允许列表和引用未知三例，拒绝时原生删除调用次数必须为零。

#### 7. 新版工作台保存主题返回 422

[F21-001](by-domain/F21.md#f21-001) · [F21-084](by-domain/F21.md#f21-084) · [F21-085](by-domain/F21.md#f21-085) · [F21-088](by-domain/F21.md#f21-088) · [F21-091](by-domain/F21.md#f21-091) · [F21-092](by-domain/F21.md#f21-092) · [F22-022](by-domain/F22.md#f22-022)

原版页面提交完整个人设置。Rust 已注册 PUT，却因任一菜单字段拒绝常规保存。两者同时省略才在隔离测试中写入。 [Codex Web · sjtrny · 区分配色选择与实际颜色](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/static/theme.js#L4-L26) [2](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/static/theme.js#L47-L75) · [Codex Gateway · 合并读取并保留变化信号](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-config/sidebar-config-sync.ts#L5-L38) · [Codex Gateway · 按字段补齐不完整设置](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/shared/config.ts#L34-L52) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/shared/config.ts#L54-L62) · [Codex Gateway · 配置持久化后按类别通知订阅用户](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/user-config-mutation-service.ts#L17-L43) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/pinned-thread-events.ts#L3-L19)

**建议**　保留字段白名单，补齐两区校验、缺省与显式清空、账户版本及原子回写。只发同主体修订，勿扰差异另算。核对时只采信本次服务端明确返回的字段。

**验证办法**　未改页面只改主题须写一次且刷新保留，再用旧客户端省略菜单、清空常用区、交错两端提交、丢一次回执。菜单单改不撤通知。

#### 8. 保守判断当前会话能否重拟目标

[F18-100](by-domain/F18.md#f18-100) · [F18-103](by-domain/F18.md#f18-103) · [F18-104](by-domain/F18.md#f18-104) · [F18-105](by-domain/F18.md#f18-105) · [F18-106](by-domain/F18.md#f18-106) · [F18-107](by-domain/F18.md#f18-107) · [F18-108](by-domain/F18.md#f18-108)

原生目标的修改可能触发后台自行执行。只有检查已加载的本地状态，无法排除未完成轮次、远端输入或附件期间变化。 [Codex Gateway · 在输入区编辑和串行保存目标](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/composables/composer/useComposerGoalControls.ts#L6-L38) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-composer/actions/goals.ts#L48-L67) · [OpenAI Codex CLI 0.180.0 · 原生编辑沿用目标和累计用量](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_resume.rs#L4077-L4115) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_resume.rs#L4128-L4174) · [OpenAI Codex CLI 0.180.0 · 队列变化通知的可用信息](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/common.rs#L2187-L2188) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L2579-L2584) · [OpenAI Codex CLI 0.180.0 · 原生排队输入查询](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/common.rs#L702-L707) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1061-L1078)

**建议**　将普通编辑与重拟意图分开，版本、事件序号和空闲条件在写出前重验。RC 只提交一次明确编辑，不另发新任务或自动换用其他动作。

**验证办法**　在末轮、队列和附件返回后分别注入新事件，核对无目标写入。成功路径只发一次原生编辑，单独记录后台自主动作。

### 核心联调

#### 9. 让 Windows 当前用户与 Mac 多用户共用一套授权逻辑

[F05-028](by-domain/F05.md#f05-028) · [F05-029](by-domain/F05.md#f05-029) · [F05-033](by-domain/F05.md#f05-033) · [F05-045](by-domain/F05.md#f05-045) · [F08-001](by-domain/F08.md#f08-001) · [F24-107](by-domain/F24.md#f24-107)

Gateway 双账号用例覆盖独立认证、协作和移除一方主机后的连续输出。它会共享底层代理。RC 还要实现独立撤权、设备核对与服务账号所有者限制。 [Codex Gateway · 两账号接入同一远端会话的测试](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L24-L46) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L48-L65) · [Codex Gateway · 认证后建立原生账号别名](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/rpc/shared-codex-client.ts#L82-L106) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/rpc/shared-codex-client.ts#L116-L128) [3](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/state/remote-hosts.ts#L51-L68) · [Codex Gateway · 移除一个共享访问来源后观察另一端](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L34-L52) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/remote-thread-collaboration.spec.ts#L69-L87)

**建议**　共享的是原生会话。按 Web 所有者保留独立 SSH 认证、授权和连接生命周期。Windows 本机限定启动用户，Mac 普通账号允许多方分别获准接入。

**验证办法**　验证一名 Web 用户访问两个 Mac 账号、两名用户访问同一普通账号、撤销一方后另一方继续，以及非指定所有者访问服务账号被拒。

#### 10. 统一连接流程，保留平台差异

[F05-005](by-domain/F05.md#f05-005) · [F05-032](by-domain/F05.md#f05-032) · [F08-005](by-domain/F08.md#f08-005) · [F08-016](by-domain/F08.md#f08-016) · [F08-017](by-domain/F08.md#f08-017) · [F24-106](by-domain/F24.md#f24-106)

Linux 固定 Socket、Windows 受限代理和 Mac 代理的前提不同。现有工作台的系统手选框没有 Mac，Rust 独立登记接口也不能自动让原界面出现新选项。 [Codex Gateway · 在 SSH 流上建立原生 WebSocket](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/rpc/rpc-transport.ts#L30-L43) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/rpc/rpc-transport.ts#L62-L79) · [Codex Gateway · 显式识别平台和架构](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/codex/codex-platform.ts#L3-L19) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/codex/codex-platform.ts#L38-L47) · [Codex Gateway · 为不同 SSH 接入环境设置隔离夹具](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/tests/e2e/docker-environment.ts#L41-L89)

**建议**　首期冻结前端，Mac 先用已配置主机公钥。后端统一主机核验、授权、连接代次和 JSON-RPC，分平台实现接入、缺失判定和固定启动。

**验证办法**　分别记录三个宿主去往三个目标的结果，覆盖已有后台、标准后台确实缺失和身份未核实。已运行后台不能被接管或重启。

#### 11. 重连按掉线起点算，启动另做授权

[F07-025](by-domain/F07.md#f07-025) · [F07-027](by-domain/F07.md#f07-027) · [F07-039](by-domain/F07.md#f07-039) · [F08-017](by-domain/F08.md#f08-017)

Rust 相对等待在忽略执行耗时时累积到 3、8、23、53、113 秒。主线从第一次丢失连接起计算，最后一次计划在第 60 秒。底层再次自动重试会继续放大偏差。 [Codex Gateway · 两层重试和终止条件](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/host-runtime-retry.ts#L1-L9) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/host-runtime-supervisor.ts#L294-L308) [3](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/ssh/ssh-connect-retry.ts#L6-L38) · [Codex Gateway · 存储就绪和写事务](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/storage/database.ts#L22-L30) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/storage/database.ts#L39-L68)

**建议**　单个调度器使用单调时钟和绝对时点，慢尝试不并发追赶。先复用后台，只有已允许且确认标准后台缺失才可持久登记并尝试一次官方启动，结果未知不重放。

**验证办法**　用虚拟时钟覆盖慢尝试、快速再断、重启、手动断开和撤权。记录实际开始时点、原生启动次数与取消原因。

#### 12. 先展示活跃目录，历史只在明确请求时恢复

[F09-001](by-domain/F09.md#f09-001) · [F09-002](by-domain/F09.md#f09-002) · [F10-006](by-domain/F10.md#f10-006) · [F16-001](by-domain/F16.md#f16-001)

仅观察运行中的线程会遗漏用户正准备回到终端继续操作的空闲会话。目录预览、已加载和新建后未落盘也是三种不同状态。 [Codex Gateway · 用目录确认加载集合](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/active-main-thread-monitor.ts#L298-L317) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/active-main-thread-monitor.ts#L320-L361) · [Codex Gateway · 快照接纳和只读分流](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway/thread-open/snapshot-coordinator.ts#L27-L55) · [Codex Gateway · 空白新建的订阅归属](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/broker.ts#L49-L62) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/thread-controller.ts#L120-L135) · [Codex Gateway · 迟到结果与只读视图隔离](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway/thread-open/snapshot-coordinator.ts#L24-L56)

**建议**　按当前账号核对已加载集合，先推活动投影，历史分页另读。预览不自动恢复，不替换原始 ID，未完成扫描不可标为完整。

**验证办法**　拖慢历史查询，先看到活跃和空闲线程。预览没有 resume，明确点击后恰好一次且没有新轮，新建空线程无需重复恢复。

#### 13. 新建会话需要两层目录确认

[F11-005](by-domain/F11.md#f11-005) · [F11-016](by-domain/F11.md#f11-016) · [F11-017](by-domain/F11.md#f11-017) · [F11-018](by-domain/F11.md#f11-018) · [F11-037](by-domain/F11.md#f11-037)

目录签名证明曾经选过一个目录。权限、软链接解析和原生后台可见性在创建前都可能改变。 [OpenAI Codex CLI 0.180.0 · 原生文件元数据](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/fs.rs#L117-L132) · [Codex Gateway · 工作区目录的双重检查](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/files/workspace-uploads.ts#L10-L18) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/files/workspace-paths.ts#L4-L13)

**建议**　保留常用目录与逐层 SFTP 两条路径。最后重新核对身份、目录及可访问性，并让 App Server 再读元数据，全部通过才调用 thread/start。

**验证办法**　选择后撤去目录权限、切换连接或让原生元数据不一致，创建调用应为零。正常路径只创建一次。

#### 14. 增量事件、历史页和未读版本各有依据

[F09-029](by-domain/F09.md#f09-029) · [F14-018](by-domain/F14.md#f14-018) · [F14-019](by-domain/F14.md#f14-019) · [F14-020](by-domain/F14.md#f14-020) · [F14-021](by-domain/F14.md#f14-021) · [F21-027](by-domain/F21.md#f21-027) · [F21-029](by-domain/F21.md#f21-029)

Gateway 有界回放会区分缺口和完整数据。Rust 只限制条目数不足以限制单个长输出，目录还缺原版前端用来判断已读的 lastAgentVersion。 [Codex Gateway · 有界回放与淘汰水位](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/state/gateway-events.ts#L42-L77) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/state/gateway-events.ts#L100-L107) · [Codex Gateway · 正文增量与状态副作用分离](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/shared/thread-history/deltas.ts#L7-L38) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway/event-handlers/delta-events.ts#L5-L21) · [Codex Gateway · 部分恢复与完整轮区分](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/thread-tail-recovery.ts#L23-L49) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/thread-tail-recovery.ts#L57-L68) · [CodexMonitor · 非活动线程的本地未读标志](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/features/threads/hooks/useThreads.ts#L177-L189)

**建议**　给文本快照加字节预算，按线程、轮次和条目发送增量。发生缺口只重建当前授权范围。在摘要补齐代理消息版本，待处理红点独立结算。

**验证办法**　同一线程生成长输出、换代后同 ID 重现、后台新回复与旧页已读交错。验证不串流、不清新消息、不丢待办。

#### 15. 操作去重、读回与稳定翻页

[F23-016](by-domain/F23.md#f23-016) · [F23-017](by-domain/F23.md#f23-017) · [F23-020](by-domain/F23.md#f23-020) · [F23-029](by-domain/F23.md#f23-029) · [F23-032](by-domain/F23.md#f23-032) · [F23-043](by-domain/F23.md#f23-043)

原生项目的持久键和排序锚点能分别借鉴。RPC 请求号不能代表业务操作完成。带签名的偏移量也会随新行插入而漂移。 [OpenAI Codex CLI 0.180.0 · 持久幂等键跨对象删除保留](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects.rs#L164-L190) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects.rs#L209-L247) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects_tests.rs#L177-L219) · [OpenAI Codex CLI 0.180.0 · 按排序值和唯一 ID 继续翻页](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/thread_attachments.rs#L278-L315) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects.rs#L474-L498) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/runtime/projects.rs#L517-L528)

**建议**　按当前授权与规范化原意核对持久 ID，未知项阻塞冲突写入。结果落库失败时保护对应目标，按更新时间和操作 ID 续页。

**验证办法**　模拟响应丢失、跨代查证、同号异意图和翻页间插入新记录。确认写一次、查证不重发，未移动记录不漏。

#### 16. 前端原样运行，后端区分未支持与空结果

[F05-005](by-domain/F05.md#f05-005) · [F16-027](by-domain/F16.md#f16-027) · [F16-028](by-domain/F16.md#f16-028) · [F22-006](by-domain/F22.md#f22-006) · [F22-008](by-domain/F22.md#f22-008) · [F24-104](by-domain/F24.md#f24-104)

合法空集合与能力未启用在工作台有不同后果。例如通知查询给空公钥，客户端可能尝试更换订阅。历史搜索零扫描也可能被看作没有结果。 [OpenAI Codex CLI 0.180.0 · 原生实验会话搜索](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/common.rs#L919-L946) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1629-L1658) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1735-L1752) · [Codex Gateway · 将工作线程注册与订阅同步分开](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/plugins/web-push.client.ts#L3-L13) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-web-push/index.ts#L15-L42) · [Codex Gateway · 由用户动作触发授权和订阅](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-web-push/index.ts#L51-L81) · [OpenAI Codex CLI 0.180.0 · 生成后比对稳定和实验协议树](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/schema_fixtures_tests.rs#L18-L47) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/schema_fixtures_tests.rs#L60-L90) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/schema_fixtures_tests.rs#L130-L149)

**建议**　保留占位清单，逐项复用已有不可用和可纠正错误路径。写操作不得假成功，读取不可伪造空成功，先用旧客户端验证失败语义再替换占位。

**验证办法**　直接运行未改动的工作台，逐项注入不支持、真正空结果和临时失败，验证旧订阅与数据不丢，界面不误报成功。

#### 17. 旧客户端缺字段时保留用户设置

[F21-023](by-domain/F21.md#f21-023) · [F22-025](by-domain/F22.md#f22-025) · [F22-053](by-domain/F22.md#f22-053)

Rust 反序列化将未传的 mutedSessions 当成空数组。保存主题也可能误清手机上的勿扰设置。 [Codex Gateway · 提交草稿后发布配置](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/user-config-mutation-service.ts#L16-L51) · [Codex Gateway · 合并读取并保留变化信号](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-config/sidebar-config-sync.ts#L5-L38) · [Codex Gateway · 旧配置转换局限于存储读取](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/stored-config-migration.ts#L4-L26)

**建议**　区分字段不存在和明确提交空数组。同一版本事务内合并原设置，提交后通知同一用户并合并失效刷新。

**验证办法**　两台设备先后操作，旧版本改主题不清静音，显式空数组可清空，冲突时重新读取。

#### 18. 个人库忙时只重试还能重查的步骤

[F15-059](by-domain/F15.md#f15-059) · [F21-024](by-domain/F21.md#f21-024) · [F21-098](by-domain/F21.md#f21-098) · [F21-099](by-domain/F21.md#f21-099) · [F21-100](by-domain/F21.md#f21-100) · [F21-101](by-domain/F21.md#f21-101) · [F21-102](by-domain/F21.md#f21-102) · [F21-103](by-domain/F21.md#f21-103) · [F21-104](by-domain/F21.md#f21-104)

用户的置顶、已读等提交可能与个人库写入相遇。重跑整次操作会增加目录开销并掩盖删除和授权变化。 [OpenAI Codex CLI 0.180.0 · 限制 SQLite 重试范围](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/sqlite/busy_retry.rs#L23-L40) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/sqlite/busy_retry.rs#L132-L166) · [OpenAI Codex CLI 0.180.0 · 用真实占用和 SQLite 错误码验证单次写入](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/sqlite/busy_retry.rs#L168-L187) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/sqlite/retry_tests.rs#L39-L68) · [Codex Gateway · 按主机和会话更新置顶项](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/api/config/pinned-threads.post.ts#L8-L32) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-navigation/actions/thread-pinning.ts#L25-L46) · [Codex Gateway · 提交草稿后发布配置](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/user-config-mutation-service.ts#L16-L51)

**建议**　仅对明确的忙状态放开主锁短暂等待，重查同一身份、代次、删除及原修订，不重放既有原生读取。异步题关闭另守取得写入资格的边界。

**验证办法**　逐一注入锁释放、持续占用、删除、撤权、账号和版本变化。观察原生目录只核对一次、冲突无额外写入、忙到上限即退出。

#### 19. 区分原生目标用量与浏览器计时

[F18-089](by-domain/F18.md#f18-089) · [F18-090](by-domain/F18.md#f18-090) · [F18-091](by-domain/F18.md#f18-091) · [F18-092](by-domain/F18.md#f18-092) · [F18-093](by-domain/F18.md#f18-093) · [F18-094](by-domain/F18.md#f18-094) · [F18-095](by-domain/F18.md#f18-095) · [F18-096](by-domain/F18.md#f18-096)

重新接入和文件读取期间可能穿插通知。把不同目标的统计拼在一起，或将页面计时当作后台计费，会误导操作。 [OpenAI Codex CLI 0.180.0 · 目标快照和变化通知](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L914-L941) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1000-L1009) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L2566-L2577) · [Codex Gateway · 按主机和会话存放目标观测值](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-composer/actions/goals.ts#L15-L43) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/stores/gateway-composer/actions/goals.ts#L102-L120) · [OpenAI Codex CLI 0.180.0 · 原生编辑沿用目标和累计用量](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_resume.rs#L4077-L4115) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_resume.rs#L4128-L4174)

**建议**　仅在目标身份和版本可比时成对合并统计，清除或重建时隔离旧值。页面本地秒数在前台恢复和轮次变化后按原生值校准。

**验证办法**　重放相同、迟到和跨目标通知，模拟令牌数缺失及实际为零两种响应，确认补读不覆盖编辑草稿或触发新轮次。

#### 20. 整组排序提交后再通知其他设备

[F09-074](by-domain/F09.md#f09-074) · [F09-078](by-domain/F09.md#f09-078) · [F21-030](by-domain/F21.md#f21-030) · [F21-031](by-domain/F21.md#f21-031) · [F21-126](by-domain/F21.md#f21-126) · [F21-128](by-domain/F21.md#f21-128) · [F21-129](by-domain/F21.md#f21-129) · [F21-133](by-domain/F21.md#f21-133)

Gateway 在持久化后公布配置并按用户通知，单库的置顶事务也能保留显式决定。这里一次可能修改多个目标，相同会话 ID 必须按目标与账号区分。 [Codex Gateway · 提交草稿后发布配置](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/user-config-mutation-service.ts#L16-L51) · [Codex Web · sjtrny · 保留取消置顶的服务端决定](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/pins.py#L18-L55) · [Codex Gateway · 只给对应用户发配置变化提示](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/config/pinned-thread-events.ts#L6-L29)

**建议**　先补齐排序路由和鉴权，统一单目标与多目标操作。提交前核对每组账号、删除标记及修订，在一次事务内仅交换可见位置，成功再通知重读。

**验证办法**　两目标同 ID，筛掉一行后换序。模拟第二个目标过期、最后一次账号变化及写入失败，应全部不变。成功时各推进一个修订，刷新后隐藏位置不动。

### 先做试验

#### 21. 比较历史分页和原生搜索

[F16-010](by-domain/F16.md#f16-010) · [F16-027](by-domain/F16.md#f16-027) · [F16-028](by-domain/F16.md#f16-028) · [F16-031](by-domain/F16.md#f16-031) · [F17-018](by-domain/F17.md#f17-018)

逐会话全文读取代价高。原生时间线和搜索有机会减少往返，但在所选版本仍有实验字段，匹配、顺序、半轮展示和取消范围均需核对。 [OpenAI Codex CLI 0.180.0 · 原生实验时间线](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/common.rs#L1252-L1256) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L2280-L2303) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L2343-L2347) · [OpenAI Codex CLI 0.180.0 · 轮次页及持久项修订](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L2024-L2042) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L2073-L2097) · [Codex Web · sjtrny · 扫描进度与每会话代表命中](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/app.py#L1167-L1198) [2](https://github.com/sjtrny/codex-web/blob/060250d2559e1b0ba11de3be72bbd838829b4eb1/app.py#L1245-L1263) · [OpenAI Codex CLI 0.180.0 · 原生实验会话搜索](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/common.rs#L919-L946) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1629-L1658) [3](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1735-L1752) · [OpenAI Codex CLI 0.180.0 · 搜索取消归属测试](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_search_streaming_tests.rs#L329-L363) [2](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/tests/suite/v2/thread_search_streaming_tests.rs#L395-L407) · [Codex Gateway · 稳定时间线键与尺寸估算](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/thread/timeline-rows.ts#L191-L208) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/thread/timeline-rows.ts#L222-L233)

**建议**　先保持主线有界读取语义。用相同授权集合对照原版读取与可用的原生方法，只有结果和权限等价时才选择更低成本的路径。

**验证办法**　固定中英文、长轮次、已归档与无权对象，比较命中、顺序、历史锚点、读取次数与首屏分位延迟。取消一个客户端不能影响其他读者。

#### 22. 合并并发读，给交互留出名额

[F23-024](by-domain/F23.md#f23-024) · [F23-049](by-domain/F23.md#f23-049) · [F23-050](by-domain/F23.md#f23-050) · [F23-051](by-domain/F23.md#f23-051) · [F23-053](by-domain/F23.md#f23-053) · [F23-054](by-domain/F23.md#f23-054) · [F24-109](by-domain/F24.md#f24-109)

Gateway 合并同连接同路径的工作。RC 还要处理跨工作区、撤权、慢目标和多读者取消。限制数据库连接数并不能限制等候队列。 [Codex Gateway · 合并同一连接和路径的并发请求](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/git/remote-git-files.ts#L37-L39) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/git/remote-git-files.ts#L53-L86) · [Codex Gateway · 按键限制执行并将等待取消与任务结束分离](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/concurrency/keyed-task-limiter.ts#L4-L39) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/concurrency/keyed-task-limiter.ts#L43-L59) · [OpenAI Codex CLI 0.180.0 · 区分连接池等待和数据库锁](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/state/src/sqlite/connection.rs#L47-L61)

**建议**　先逐位授权，再按身份、代次及完整查询参数合并在途读取。隔离快照与原生 I/O，等待者退出只释放自身引用，队列和执行各有上限。

**验证办法**　固定并发、慢目标和取消顺序，对照原生调用数、交互高分位延迟、队列上限和撤权后可见结果，最后一项必须为零。

#### 23. 终端只借鉴输出节流

[F20-001](by-domain/F20.md#f20-001) · [F20-006](by-domain/F20.md#f20-006) · [F20-012](by-domain/F20.md#f20-012)

Gateway 对首次回显和大段输出区别处理。RC 约定终端默认关闭、独立 SSH 认证、透明字节、不记录正文，权限和复用方式有差异。 [Codex Gateway · SSH 连接池与 Shell 通道](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/host-services.ts#L7-L11) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/infra/ssh/ssh-connection.ts#L315-L345) [3](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/terminal-manager.ts#L40-L47) · [Codex Gateway · 慢终端的排队与排空](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/terminal-peer-stream.ts#L3-L6) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/terminal-peer-stream.ts#L22-L41) [3](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/terminal-peer-stream.ts#L47-L56) [4](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/terminal-peer-stream.ts#L66-L99) · [Codex Gateway · 交互回显和连续输出分批](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/output-coalescer.ts#L25-L57) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/terminal/terminal-manager.ts#L107-L115)

**建议**　后续启用时可试验首块直发、后续小块在字节与时间双预算内合并。保持独立 PTY，不把输入、历史输出或终端能力带入 Codex 通道。

**验证办法**　仅用隔离终端，逐字节比较跨块字符和二进制，记录首键延迟、驻留字节和关闭回收。核对无输入重放、无正文保存。

#### 24. 移动输入法和手势需要真机验收

[F18-085](by-domain/F18.md#f18-085) · [F20-055](by-domain/F20.md#f20-055) · [F20-064](by-domain/F20.md#f20-064) · [F20-069](by-domain/F20.md#f20-069) · [F20-072](by-domain/F20.md#f20-072) · [F21-080](by-domain/F21.md#f21-080) · [F21-095](by-domain/F21.md#f21-095) · [F22-056](by-domain/F22.md#f22-056) · [F22-058](by-domain/F22.md#f22-058)

桌面浏览器能覆盖视口与控件，但候选词提交、收起键盘、系统返回和辅助技术仍由设备参与。 [CodexMonitor · 终端标签标明当前选择和关闭对象](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/features/terminal/components/TerminalDock.tsx#L40-L75) · [CodexMonitor · 将终端重绘和请求焦点分开](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/features/terminal/hooks/useTerminalSession.ts#L171-L187) [2](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/features/terminal/hooks/useTerminalSession.ts#L367-L381) · [Codex Gateway · 折叠按钮的展开状态与忙碌反馈](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/thread/IntermediateStepsToggle.vue#L18-L34) · [CodexMonitor · 合并可见视口事件](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/main.tsx#L47-L83) [2](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/styles/compact-phone.css#L48-L50) · [CodexMonitor · 全局减少动画并单独看待加载提示](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/src/styles/base.css#L257-L271)

**建议**　在隔离终端记录输入字节数和事件次序。菜单返回、保存中的遮罩手势、连接提示迁移分别记录焦点和副作用，保持会话与终端通道独立。

**验证办法**　手机横竖切换与输入法候选时折叠按键，验证没有多余回车。保存菜单时右滑，再切换列表与聊天，检查只有一个连接提示且焦点可恢复。

### 投用前

#### 25. 通知按设备选择渠道，展示时再查授权

[F22-013](by-domain/F22.md#f22-013) · [F22-016](by-domain/F22.md#f22-016) · [F22-018](by-domain/F22.md#f22-018) · [F22-019](by-domain/F22.md#f22-019) · [F22-045](by-domain/F22.md#f22-045)

Gateway 分开网页去重和外部投递，并顺序选择 Web Push 与 Bark。RC 存在多设备、勿扰和已撤销授权，服务商接受不能证明用户看到。 [Codex Gateway · 页面和外部投递各自去重](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/notifications/notification-center.ts#L10-L35) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/notifications/notification-center.ts#L51-L62) · [Codex Gateway · 顺序选择 Web Push 和 Bark](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/notifications/notification-center.ts#L38-L49) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/notifications/bark-delivery.ts#L11-L41) · [Codex Gateway · 逐个发送并分类处理失效订阅](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/notifications/web-push/delivery.ts#L9-L46) · [Codex Gateway · 从通知对象构造浏览器显示内容](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/notifications/web-push/delivery.ts#L49-L59) [2](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/service-worker/notifications.ts#L10-L22) · [Codex Gateway · 通知点击时复用同源窗口](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/service-worker/notifications.ts#L24-L44)

**建议**　保留设备级资格和去重，备用投递前复查。推送只给通用提示和短期票据，展示与点击分别核验当前设备和待办。

**验证办法**　前台与后台设备并存，模拟一台失败、途中撤权、对端处理及旧票据点击，不得误抑制其他设备或显示已失效内容。

#### 26. 备份通过验证后仍需授权对账

[F24-042](by-domain/F24.md#f24-042) · [F24-045](by-domain/F24.md#f24-045) · [F24-047](by-domain/F24.md#f24-047) · [F24-052](by-domain/F24.md#f24-052) · [F24-055](by-domain/F24.md#f24-055) · [F24-123](by-domain/F24.md#f24-123)

restic 展示了预演、完整性检查与恢复验证的分工。还原了全部文件也可能带回已经撤销的访问资格。 [restic · 预演、执行和最终结果分别处理](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_backup.go#L130-L138) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_backup.go#L538-L550) [3](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_backup.go#L684-L719) [4](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/lock.go#L34-L48) · [restic · 显式恢复目标并复核还原内容](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_restore.go#L130-L157) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_restore.go#L246-L278) · [restic · 列出可用迁移再执行](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_migrate.go#L57-L75) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_migrate.go#L105-L124) [3](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_migrate.go#L138-L150)

**建议**　本期独立测试目录，旧库接管后置。以后仅在隔离副本恢复，清除旧设备材料，按权威库合并撤权，核对未知写入后显式放行。

**验证办法**　两份合成数据分别让撤销时间较新，最终都取较晚值。中断后保持隔离，旧设备与旧凭据无法重新获得权限。

#### 27. 按实际候选校验三端交付

[F24-022](by-domain/F24.md#f24-022) · [F24-058](by-domain/F24.md#f24-058) · [F24-075](by-domain/F24.md#f24-075) · [F24-088](by-domain/F24.md#f24-088) · [F24-103](by-domain/F24.md#f24-103) · [F24-111](by-domain/F24.md#f24-111)

多平台矩阵有助于发现构建差异。版本号一致不能证明 CLI、实际运行程序和所托管的 Web 资源是同一份已验收候选。 [Syncthing · 服务恢复后核对界面版本](https://github.com/syncthing/syncthing/blob/738262989860d2d51c46edaff31aa700831704db/gui/default/syncthing/core/syncthingController.js#L21-L28) [2](https://github.com/syncthing/syncthing/blob/738262989860d2d51c46edaff31aa700831704db/gui/default/syncthing/core/syncthingController.js#L205-L220) [3](https://github.com/syncthing/syncthing/blob/738262989860d2d51c46edaff31aa700831704db/lib/api/api.go#L711-L721) · [Syncthing · 核验资产名称与二进制的关联](https://github.com/syncthing/syncthing/blob/738262989860d2d51c46edaff31aa700831704db/lib/upgrade/upgrade_supported.go#L370-L399) · [OpenAI Codex CLI 0.180.0 · 切换前后核对执行文件身份](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-daemon/src/manual_update.rs#L253-L282) · [CodexMonitor · 前端检查与跨系统 Rust 测试互为构建条件](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/ci.yml#L10-L45) [2](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/ci.yml#L47-L113) · [CodexMonitor · 多宿主构建后汇总候选](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/release.yml#L1-L26) [2](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/release.yml#L91-L105) [3](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/release.yml#L173-L189) [4](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/release.yml#L242-L258) [5](https://github.com/Dimillian/CodexMonitor/blob/dd61b9abd37de5ded86e82b9fe8a83fd49d46fa5/.github/workflows/release.yml#L501-L518)

**建议**　固定源码与依赖，分宿主构建和验收，记录程序与前端摘要、协议及结构版本。首期只验证命令行，安装器和托管升级分别设门槛。

**验证办法**　每端从空测试目录启动同一候选，核对原版工作台、HTTPS/WSS、重开和跨端接入。发生结构变化不自动回退旧程序。

#### 28. 先分清在线前版和离线旧库

[F24-145](by-domain/F24.md#f24-145) · [F24-147](by-domain/F24.md#f24-147) · [F24-148](by-domain/F24.md#f24-148) · [F24-150](by-domain/F24.md#f24-150) · [F24-151](by-domain/F24.md#f24-151) · [F24-154](by-domain/F24.md#f24-154)

restic 将检查、迁移、还原验证分开。RC 还要核对发布前序、中央库和可选个人库的一致性，并处理已有登录与授权变更。 [restic · 预演、执行和最终结果分别处理](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_backup.go#L130-L138) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_backup.go#L538-L550) [3](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_backup.go#L684-L719) [4](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/lock.go#L34-L48) · [restic · 显式恢复目标并复核还原内容](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_restore.go#L130-L157) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_restore.go#L246-L278) · [restic · 列出可用迁移再执行](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_migrate.go#L57-L75) [2](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_migrate.go#L105-L124) [3](https://github.com/restic/restic/blob/4ed79c0ab6c68dffb686b884f69b8ec9ade08b1e/cmd/restic/cmd_migrate.go#L138-L150)

**建议**　Rust 首期继续使用新目录。将来先在停服锁内校验来源与未决操作，再备份并准备隔离副本。只有授权核对和显式放行后才可切换。

**验证办法**　用合成版本 20 至 25 检查入口边界、已提交 WAL、目标已存在及来源未改变。再分开验证拒绝异常授权、恢复与原库回退。
