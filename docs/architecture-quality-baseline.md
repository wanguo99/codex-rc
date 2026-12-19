# AQ0 规则、测试与基线

[重构计划](architecture-quality-roadmap.md) · 源码 `6f69036` · 2026-12-19。所有场景使用合成数据。表中负责人指承担该规则的模块及后续阶段，测试名可在 tests 下检索。已有用例只证明其覆盖的路径。

## AQ0.1 规则与增量工作

| 规则 | 实现入口 | 已有测试或测试文件 | 仍需核对的场景与负责阶段 |
| --- | --- | --- | --- |
| 双设备同一 Thread，共享订阅、重放审批、终端完成同步 | central/events.py、sessions.py | test_two_devices_share_subscription_and_terminal_resolution、test_dual_client_pending_replay_resolved_and_disconnect | 叠加慢客户端、重连及迟到完成事件，AQ6/8 |
| 初始化完整、预算分离 | central/web.py、events.py、controls.py | test_snapshot_admission_is_bounded_scoped_and_logs_no_identifiers | 缺服务、部分启动失败与清理，AQ1 |
| 旧读不得越权返回 | central/catalog.py、sessions.py | test_central_catalog_authorization.py | 同名 Thread 跨目标交换、迟到的分页与实时快照，AQ2 |
| 读取不完整不能清空活跃事实 | central/catalog.py、runtime.py | test_no_silent_retirement_on_missing_null_rpc_or_malformed_middle_page | 断开与扫描交错时的三态投影，AQ2/3 |
| 恢复与手动预算分离、显式断开终止恢复 | central/runtime.py | test_five_recoveries_and_four_regular_connections_have_independent_limits、test_verified_loss_recovery_respects_manual_disconnect_and_failed_handshake | 旧代 finally 与新代占位竞争，AQ3 |
| 幂等、执行权与证据 | central/operation_execution.py、operation_journal.py、operation_recovery.py | test_commercial_writes_recovery.py、test_central_catalog_journal.py | 真实隔离子进程在各持久化边界退出，AQ4 |
| 无稳定账户的回执与授权 | central/operation_execution.py | test_commercial_writes_receipts.py | 主体变化与回执查询并发，AQ4 |
| 密钥及备份隔离 | central/vault_rotation.py、recovery.py | test_central_operations.py | 锁竞争、轮换中断和备份重叠，AQ5 |
| 上传不越界 | central/project_files.py | test_project_file_upload_streams_through_the_verified_ssh_connection | 并发同名、断流、空间耗尽，AQ5 |
| 事件与历史归并 | sessions.py、domain.py | test_sessions.py、test_commercial_runtime_scan.py | 旧历史与新事件交叉、显式恢复调用次数，AQ6 |
| 标签、草稿、待处理及回执 | SessionWorkspace.vue、workspaceSync.ts、sessionInteractionStore.ts | frontend/tests/workspace-domains.mjs、workspace/directory-browser.mjs | 页面返回、筛选、重连组合及慢设备，AQ7 |
| 有界实时输出与服务恢复 | central/events.py、scripts/soak-central.py | test_commercial_runtime_events.py、test_soak_central.py | 慢读、长输出、队列峰值和固定候选长稳，AQ8 |

## AQ1 输入清单

- web.py 创建 repository、auth、connections、push、read_budget 和 snapshot_budget。目录及控制读取共享普通预算，快照读取使用独立预算。
- events.py 注册 central_user_watchers、announce_update 和 operational_counts。前者供诊断读取，后两者供升级通知、运行观测使用。
- controls.py 创建 operation_journal 和 operation_executor 并挂接连接丢失及审批完成回调。诊断与 lifespan 依赖这些安装副作用。
- 关闭时先停观测、推送和连接，再停恢复任务，最后核对日志并关闭写入器。验证每一步异常时其余资源仍能清理；不改变恢复证据收集顺序。

## AQ0.2 基线环境与证据

Linux x86_64，Python 3.13.5，Node 22.23.5，依赖取自当前虚拟环境与前端安装。未固定独占 CPU，后端与前端同时运行。原始输出留在本机忽略目录 `.local/aq0/`，测试脚本名称对应日志文件名。此处为回归基准，不能替代 AQ8 隔离负载下的分位数或长稳证明。

主线 [50442408358](https://github.com/wanguo99/codex-rc/actions/runs/50442408358) 与 [50441379566](https://github.com/wanguo99/codex-rc/actions/runs/50441379566) 在工作台领域测试失败，中间 [50442020061](https://github.com/wanguo99/codex-rc/actions/runs/50442020061) 成功。公开注释仅有退出码，不能据此判定具体断言。后续 CI 保留该步骤失败时的 TAP 输出七天，并将失败用例名写入注释。通过合成退出码 0、1 验证管道保留失败及百分号转义。

Chromium（Playwright 1.65.0），CPU 可用列表 0–95。下表为身份夹具每场景三次的原始毫秒值，每次启动仅一次身份查询。

| 场景 | 首条健康设备会话 | 首条消息 |
| --- | --- | --- |
| fast | 389 / 347 / 310 | 404 / 367 / 328 |
| 120ms | 804 / 804 / 803 | 913 / 914 / 915 |
| 150ms | 938 / 922 / 927 | 1079 / 1062 / 1067 |
| 150ms-slow-peer | 921 / 901 / 910 | 1061 / 1040 / 1052 |
| active-first | 924 / 917 / 918 | 1066 / 1058 / 1057 |

审批延迟夹具单次点击至关闭 9 ms，提交 464 ms。弹窗性能夹具打开 124 ms，帧间隔 P95 为 16.8 ms。JS/CSS 原始体积 1,369,860 / 1,370,000 字节，干净构建 3,315,793 / 3,400,000 字节。AQ7 必须继续使用现有门槛。

隔离 ASGI 短测命令如下。5 个用户、10 个目标、10 个浏览器模拟客户端和 1,000 条元数据运行 90.012 秒，注入两轮故障。预期 260 次投递中 180 次匹配、80 次合并，重复、超时、意外事件及未决均为零。目录、正文、事件 P95 分别为 456.45、85.633、188.577 ms，RSS 峰值 96.55 MiB。该事件指标不含真实浏览器绘制。实际运行时重启计数为零，不能用此结果证明重启恢复。

```bash
mkdir -p .local/aq0
PYTHONPATH=backend .venv/bin/python -B scripts/soak-central.py --seconds 90 --fault-interval 30 --restart-every 2 --slow-target-ms 120 --result .local/aq0/soak.json
```

后端全量 463 项收录，454 项通过，Windows NTFS 7 项和 Winsock 2 项按平台跳过。Ruff 检查及格式、OpenAPI 兼容与重新生成、前端生成类型无差异。前端领域 19、列表 20、身份协调 8、保留资源 5 项通过，身份清单、格式、类型及构建通过。

工作台领域 62 项全部通过（254.638 秒），Chromium 完整浏览器脚本通过。既往远端失败尚未获得具体断言，涉及前端迁移前继续核查。AQ0 本地验收完成，下一项 AQ1.1。

## AQ1 组装与资源回收

新增 [CentralServices](../backend/codex_rc/central/services.py) 和 [生命周期契约](../tests/test_central_services.py)。组装阶段检查依赖缺失、对象错配和预算混用。旧 app.state 引用保留给现有隔离夹具、运维探针与更新通知，目录、操作和 WSS 安装器不再通过 app.state 互相传递服务。

故障注入在旧实现复现监测任务创建失败后恢复任务仍运行、连接清理异常后日志写入器未关闭。新实现按启动顺序登记异步清理，专项 4 项通过。首轮全量发现两处旧测试从路由模块间接导入日志类，改用日志模块后原有 6 项日志专项通过。

75 秒隔离 ASGI 短测使用 AQ0 负载，改为 `--seconds 75 --restart-every 1`。注入一次目标断开和一次运行时重建，240 次预期投递中 160 匹配、80 合并，无重复、超时、未决或意外接收。这是模拟运行时重建，未重启真实 Codex 后台。OpenAPI、事件、生成类型未变化，兼容检查及 Ruff 通过。

后端最终全量 467 项收录，458 项通过、9 项 Windows 平台跳过。

## AQ2 事实有效性与操作范围

| 入口 | 生产者与作用域 | 消费及失效 |
| --- | --- | --- |
| 工作台事件和目录 | 认证 Web 设备、目标与连接 epoch，目标版本图 | workspaceSync 收到新图后移除不在当前范围的选择与目录。WSS 中断只表明事件源不可用。继续页需同一 target、epoch 及有效游标 |
| 原生状态与控制 | 扫描或事件更新 ThreadState；ThreadFacts 读取当前附着、有效期、Turn 和待交互 | 已过期的附着不再生成审批上下文。状态未知、缺失运行 Turn 或阻塞请求时不允许直接输入。是否允许用户排队填写异步问题与能否发送分开判断 |
| 交互版本 | Web 身份绑定、目标、主体、epoch、Thread、Turn、请求和显示内容 | 版本用于比较当前上下文，不能替代发送前的归属、子代理路径及权限检查 |
| 操作与偏好 | OperationScope 标记原生主体与代次，偏好单独维护 revision | 连接变化使旧写入前提失效；稳定账户的历史回执可见性沿用现有规则。偏好更新不能改变原生操作身份 |

既有浏览器领域用例已覆盖同 Thread 与请求 ID 跨目标、身份变化及继续页范围。既有后端用例覆盖撤权期间的慢读与设备撤销。新增合成用例复现 stale_until 生效后列表显示未接入但 context_version 仍签发的问题。改用 ThreadFacts 的有效附着与不确定性，验证用户、目标、原生主体、代次分别变化都会改变版本，并用状态表验证空闲、执行中、缺 Turn、审批阻塞、未知和过期。未向真实会话提交审批。

AQ1 单文件已通过隔离首启、HTTPS/WSS、改密和重启。7002 发布器检查仍为 2526408，四个旧版入口可用。AQ2 本地全量 469 项收录、460 通过、9 项 Windows 平台跳过，前端领域 19 项通过，Ruff 和契约检查通过。AQ0 远端 CI 50460405004 新注释定位到工作台第 27 项连接管理布局用例，单项本地 12 次通过，尚不能判定远端失败断言。

## AQ3 连接状态与任务归属

[连接策略](../backend/codex_rc/central/connection_policy.py)集中计算准入、公开状态和当前主体有效性。TargetConnections 仍在同一事件循环同步占位，监督任务通过 _retire 统一回收扫描和传输。恢复计划保存绝对截止点，延迟不会叠加。

| 事件与条件 | 资源动作 | 公开状态 |
| --- | --- | --- |
| 授权通过且含登记在内未达每用户 4、全局 32 的上限 | 占位并开始验证 | connecting |
| 同一主体的任务有效，目录同步且 RPC 未关闭 | 发布在线实例，监督扫描 | online |
| 已核验链路短时断开且保存凭据版本仍匹配 | 清理旧实例后串行等待 3、5、15、30、60 秒截止点 | connecting |
| 主动断开 | 取消待恢复任务并清理当前实例，保留断开标记 | offline |
| 认证、主机或目录拒绝 | 终止本轮，记录失败 | failed |
| 撤权、停止或实例被替换 | 取消旧任务，旧回调不得使新实例失效 | 由当前授权和实例决定 |

新增测试在原实现复现已退役 manager 仍能发布断线及删除事件。修复后验证替代实例仍能正常发布。可控时刻覆盖逾期、稳定 30 秒边界，关闭测试在恢复等待时检查另一目标的扫描及连接也已回收。未改变手动及恢复预算。

工作台领域 62 项通过。AQ1 远端 50460929944 标注第 12 项历史流程图失败。已让测试逐一滚动到懒加载图表并等待连接面板响应布局，两个专项复跑通过。CI 增加失败源码定位，远端具体原因仍待核对。测试与 CI 单独提交 67685b8。

后端全量 473 项收录、464 通过、9 项 Windows 专项跳过。Ruff、前端格式及 API 兼容检查通过，契约无变化。

## AQ4 操作与回执

AQ3 单文件隔离首启、HTTPS/WSS、改密和重启通过。发布器仍绑定 2526408，四入口旧版本通过，未切换。

[操作执行器](../backend/codex_rc/central/operation_execution.py)保留 scope、_dispatch 与 journal 执行权，提取当前实例授权及 RPC 失败分类。身份解析不替代最后发送检查。以下检查均在同一操作 ID 下进行。

| 动作 | 特有前提及结果 |
| --- | --- |
| 消息、补充 | 生命周期查询后校验输入类型、当前 Turn 和附件归属，发送钩子只允许领取一次 |
| 打断 | 重新读取运行状态和预期 Turn，切换后拒绝 |
| 审批和问答 | 重新核对请求上下文及占用。阻塞请求等待原生完成证据，异步回答按其独立响应处理 |
| 创建、恢复 | 分别核验目录令牌或历史归属，创建成功后在结果事务中补 Thread，恢复不发送消息 |
| 命名、归档、取消归档、删除 | 生命周期服务保留原生前提。删除只将已知拒绝归类为拒绝，其他发送后异常保留 unknown |
| 设置和权限 | 使用规范化意图生成指纹，保留动作自己的原生检查 |
| 批次 | 预留成员标识，每项独立登记，启动时只将未登记成员标记为跳过，保留已完成项 |

[故障注入](../tests/test_operation_crash.py)使用合成 resume、独立进程和临时数据库。登记后、原生发送前、发送后、确认写入但事务未提交四处直接退出，重启核对均为 unknown。已提交后退出保留 confirmed。前两处模拟发送计数为零，后三处各一次，同 ID 经 HTTP 复查均无新增调用。取消测试直接在执行器注入，绕开会将取消包装成无响应异常的 HTTP 测试中间件，发送前为 rejected，发送后为 unknown。未把模拟退出等同于真实机器掉电。

后端全量 475 项收录、466 通过、9 项 Windows 专项跳过，Ruff 和 API 兼容检查通过。

## AQ5 数据库、备份与工程文件

AQ4 单文件隔离启动、HTTPS/WSS、改密及重启通过。数据库不改 schema。CentralRepository.db 使用同步短连接及进程锁，SQLite 超时 3 秒。原生操作的 OperationWriter 使用独立连接、16 项上限、排队与等锁各 1.5 秒预算，事务内不等待网络。600 ms 持锁夹具单次跟踪测得排队 1.4 ms、等锁 587.8 ms、事务 5.5 ms，20 ms 心跳在 21.9 ms 执行，第二目标读取在 35.1 ms 内完成。仅代表该写入路径，不能外推所有同步数据库访问。

备份先复制到私有暂存目录，核对数据库、密钥信封和源密钥后再发布。新增轮换未完成时不发布快照且不改变轮换状态的用例。首轮夹具误入 v22 升级保护，改为直接使用已有轮换表，保留离线升级约束。原有轮换中断、密文错配、主机指纹、同账号授权及撤销用例继续运行。自登记夹具中第二用户读取第一用户目标为 404，重复认领同一 Socket 为 409，不创建第二条传输。此结论限定于同一 RC 的该登记路径，独立部署共享原生账号不提供 Codex 内部数据隔离。

[上传测试](../tests/test_project_upload_failures.py)复现两项问题，SFTP 返回不明确的独占创建失败时仍尝试删除临时路径，以及 HTTP 断流检查期间撤权后仍可改名。现在取得独占句柄后才清理，并在改名前重新授权。同名冲突不覆盖，空间不足只删除本次临时文件。若远端已创建但 OPEN 回执丢失，可能遗留随机命名的 .part，需目标所有者核对，禁止猜测归属批量清除。SFTP 路径检查无法消除外部进程同时换目录的全部风险。

后端全量 480 项收录、471 通过、9 项 Windows 专项跳过，Ruff 和 API 兼容检查通过。

## AQ6 会话核心

AQ5 单文件隔离首启、HTTPS/WSS、改密及重启通过。保留 SessionManager 对外方法及锁，历史分页复用 [SessionHistory](../backend/codex_rc/session_history.py)，扫描、订阅和显式恢复由 [session_scan](../backend/codex_rc/session_scan.py) 编排，写入由 [session_commands](../backend/codex_rc/session_commands.py) 执行。事件仍进入 manager.event，完整扫描只在 merge_snapshot 同步归并，保留事件序号屏障、实例比较和移除标记，不新建状态副本。生命周期直接引用领域常量，消除了首轮测试发现的间接导入依赖。

故障注入在替换 RPC 但 epoch 尚未变化时复现旧页被接收。修复后等待读取返回时同时核对代次、连接和 RPC 实例；请求一次 thread/list，不重发，不写入 states。会话及扫描专项 49 项通过。

在 70deb2a 与重构后分别运行合成接入与回答、双客户端待交互重放及终端完成、冷会话显式恢复三例。两轮状态断言全部通过。对 AppServer.send 只计方法，均为 initialize/initialized 各 3、thread/list 2、thread/loaded/list 5、thread/read 3、thread/resume 2、回答 1、turn/start 1。最后一次启动来自夹具显式发送，冷恢复使用独立模拟 RPC 并检查无新 Turn。

后端全量 481 项收录、472 通过、9 项 Windows 专项跳过，Ruff 和 API 兼容检查通过。

## AQ7 工作台

AQ6 单文件隔离首启、HTTPS/WSS、改密及重启通过。视口计算移到 workspaceViewport，附件移除归入 draftsStore。目录投影、恢复行共用 loadedState，目录替换由 sessionCatalogStore 负责。[刷新协调器](../frontend/src/workspace/catalogRefresh.ts)优先处理选中设备，最多三个异步任务并发读取不同目标，每个目标的分页串行执行，等待返回后检查作用域，再交给既有 mergeCatalogPage 校验游标与代次。一轮刷新抛错时取消同轮请求，避免剩余目标迟到写回。交互读取和回执定时器继续复用既有控制器，列表核对与手动复核共用 applyReceipt，页面仍负责 Vue 生命周期与操作入口。

| 来源 | 新建或显式恢复 | 手机返回与刷新 |
| --- | --- | --- |
| 全部会话 | 进入新会话，历史恢复保持原 ID | 返回全部，刷新不重新打开 |
| 活跃会话 | 新建保留活跃，过滤未加载历史，无冷恢复按钮 | 返回活跃，刷新留列表，不承诺持久化临时筛选 |
| 目录列表 | 新建保留目录布局，恢复走同一授权检查 | 返回目录，刷新留列表 |

三个来源均用触屏模拟创建并返回后刷新，断言只有一次生命周期写入，无新消息。首轮选择的目录与夹具预设不符，改用第二页指定目录后通过。历史恢复及刷新定位复用 lifecycle 与 catalog-chat 用例。会话列表 23 项通过，包括取消排队读取、迟到页隔离和不同目标同名会话附件删除。身份预算 14 处 16 次引用。Chromium 固定夹具审批点击至关闭 9 ms、提交 470 ms，弹窗打开 122 ms，帧间隔 P95 16.9 ms。JS/CSS 1,369,817 字节，较 AQ0 少 43 字节，距上限仅 183 字节。开发构建和浏览器模拟不代替手机真机验收。

工作台领域 65 项全部通过，Chromium、Firefox 和 WebKit 完整浏览器流程通过。无障碍自动检查未报告违规，部分颜色对比度及标签名称匹配仍待人工核对。按所有者指示暂停维护部署，继续开发、验证与推送。

## AQ8 候选与交付证据

AQ8 隔离候选固定产品提交 `bbfe3eb`。后续登录相关功能已有独立变更，按[部署交接](enterprise-refactor-work-plan.md#当前接手点)区分线上版本。按 Linux 工作流从 `ac1f9f0` 构建旧版，在两个独立工作树执行测试。初次升级命令缺少 --manifest，被参数校验拦截。按正式构建顺序执行 prepare-portable-release、portable-upgrade、build-platform-probe --candidate 后，使用真实资源清单和旧版程序重跑通过。保留 21 个旧资源，覆盖懒加载、Service Worker、重连、草稿、独立新标签、压缩资源。单文件首启、改密、HTTPS/WSS、替换、回退、配置模板和关闭前通知通过。两版同为 v22，未执行跨 schema 迁移，备份和恢复由隔离数据库测试覆盖。

- Linux x86_64 候选路径为本机忽略目录 `.local/aq8/release-bin/codex-rc-linux-amd64`，SHA-256 为 `37792c243244c22bcd205203ff87d4627ad639243ec37b19ec4154d70c6c9738`，与 evidence.json 一致。未发布版本或部署到 7002。
- 载入候选相同的 SQLite 3.54.1 运行后端全量，482 项收录，473 通过，9 项 Windows 专项跳过。Ruff、格式、依赖完整性和契约检查通过。
- [慢设备测试](../tests/test_commercial_runtime_events.py)阻塞一个设备的 ASGI 发送，连续注入 256 个增量及审批，核对单槽通知队列、另一设备的最新版本、另一目标的隔离、重新订阅的完整快照和仍待处理的请求。未发出审批回复。
- 使用 AQ0 同参数，90.208 秒 ASGI 短测，500 个目录与 500 个正文样本，260 次预期投递中匹配 180、合并 80，未决、重复、超时、意外接收均为零。目录、正文、事件 P95 为 469.132、72.016、172.660 ms，RSS 峰值 96.59 MiB。相对 AQ0 目录慢约 2.8%，并行构建和测试存在干扰，不据此宣称性能改善。该组无重启。
- 第二组采用发布清单的 90 秒、每 30 秒故障、每次轮换重建配置。实测 90.006 秒，目标断开和运行时重建各一次。260 次预期投递中匹配 180、合并 80，未决、重复、超时和意外接收均为零。

### 长稳交接（未验收）

2026-12-19 16:20（UTC+8）启动用户级临时服务 `codex-rc-aq8-bbfe3eb.service`，与维护部署无关。固定独立工作树 `.local/aq8/candidate` 和同一 SQLite 库，按[发布清单](release-checklist.md)运行 5 用户、10 目标、10 个模拟客户端、1000 条元数据。保留工作树和 dist，禁止在其中重新构建。服务由 `.local/aq8/run-soak.sh` 串行执行 86400 秒、259200 秒两轮，第二轮通过 --after-baseline 校验第一轮的提交、构建摘要、样本、故障覆盖与时间。未设置失败自动重试。

2026-12-19 18:58（UTC+8）按用户要求停止该服务，状态 inactive/dead。24h.json 最后记录 9471.662 秒，48 次模拟故障、4 次运行时重建，错误列表为空，complete=false。72 小时未启动。两轮均未验收，不能拼接中断记录。真机移动浏览器、真实双端专项、独立安全复核仍无完整证据，暂不宣称正式验收。按要求不部署。

### AQ8 浏览器重复采样

在仓库根目录执行 `node frontend/tests/workspace-read-samples.mjs`，前提为已构建 frontend/dist 并已安装 Chromium。输出 JSONL，每组前 5 次预热（i < 0），后 100 次正式计入最近秩分位数。使用 Playwright 合成点击及浏览器 requestAnimationFrame，记录首个能读取到新标题或正文的帧，不包括屏幕实际扫描输出。增量从浏览器取起点后经 Node 注入，包含自动化通信，使用回环模拟 WebSocket，不能代替局域网真机结果。

固定 bbfe3eb 候选的原始样本在本机 `.local/aq8/reads.jsonl`，三组均无错误。下表每格为 P50 / P95 / 最大值，单位毫秒。复跑另存 read-recheck.jsonl，不合并样本。

| 指标 | 第一组 | 第二组 | 第三组 |
| --- | --- | --- | --- |
| 切换至新标题 | 11.8 / 19.6 / 22.4 | 13.7 / 20.7 / 24.7 | 14.9 / 20.3 / 23.7 |
| 切换至正文可读 | 23.1 / 30.1 / 32.9 | 21.4 / 30.2 / 33.2 | 21.2 / 29.1 / 32.4 |
| 注入至增量可读 | 12.9 / 13.2 / 15.1 | 12.9 / 13.1 / 13.3 | 13.0 / 13.4 / 13.9 |

发送与审批使用同一候选的 `RC_AUTH_BASELINE_SCENARIO=120ms` 夹具。每组先用 `RC_AUTH_BASELINE_SCENARIO=120ms RC_AUTH_BASELINE_SAMPLES=5 npm --prefix frontend run test:auth-baseline` 预热，再改为 10 连续运行十批。共 315 次，含 15 次预热，全部保留原始启动、身份预算及业务断言。每批新开浏览器，原始输出位于本机 `.local/aq8/timing-组号-批次.log`，第 0 批为预热。下表计量 DOM 变化，发送从点击事件起算，审批从 Playwright 准备点击起算，包含自动化开销，不能等同于原生调用完成或实际屏幕绘制。

| 指标 | 第一组 | 第二组 | 第三组 |
| --- | --- | --- | --- |
| 发送按钮反馈 | 26 / 27 / 27 | 26 / 27 / 27 | 26 / 27 / 31 |
| 本地消息出现 | 26 / 27 / 27 | 26 / 27 / 27 | 26 / 27 / 31 |
| 审批卡片关闭 | 57 / 63 / 71 | 56 / 63 / 70 | 57 / 66 / 71 |

GitHub CI 已通过 [AQ7 产品提交](https://github.com/wanguo99/codex-rc/actions/runs/50464137117) 和 [AQ8 回归提交](https://github.com/wanguo99/codex-rc/actions/runs/50464669146)。原始 AQ0、AQ1 红灯保留在历史记录，未取得两次的具体断言，后续绿色运行不构成根因证明。

### 工作台滚动回归补证（2026-12-19）

[运行 50479100990](https://github.com/wanguo99/codex-rc/actions/runs/50479100990) 的第 61 项在 workspace-domains.mjs 原第 2339 行等待「跳到最新消息」失败。注解未提供失败瞬间的布局，无法确定具体触发因素。改为等待字体就绪及滚动区域稳定、核对可滚动距离后使用浏览器滚轮，保留按钮坐标、自动隐藏、阅读位置和尾部跟随断言。Chromium 定向连续三次通过。此前已上线的 [e1f0398](https://github.com/wanguo99/codex-rc/actions/runs/50481338502) 也已通过 CI。

### 无障碍复核（2026-12-19）

Chromium 合成页面覆盖登录、列表、连接管理及桌面和手机宽度的聊天页。核对扫描、快捷处理、关闭管理面板、添加连接及返回会话列表五个图标的中文可访问名称。增加关闭交互卡片后的两次扫描，确认关闭时没有提交交互。七次 axe 扫描未报告违规。

人工核对浅色截图时，连接浮窗覆盖了后台交互提示，聊天区边缘存在部分滚出视口的消息。侧栏数字标记的文字与底色为 #031217 和 #ff6074，按相对亮度计算对比度约 6.51∶1。axe 对符号、伪元素和遮挡内容仍有未判定项。以上不代表全部主题、真机辅助技术或独立安全复核通过。

工作台领域完整回归 65/65 通过，包含长回复滚动用例。e797b72 隔离 Linux 单文件 SHA-256 为 `bea11841d931720be0087daa7c3f6a68bf7e9f5a6cda38a3e73c63d0901bae96`。该文件只用于本地功能验证，未替换线上程序。

[历史运行 50481858172](https://github.com/wanguo99/codex-rc/actions/runs/50481858172) 的 test:browser 失败。作业日志接口返回 HTTP 403，注解未记录具体断言。当前 Chromium 完整 test:browser 本地通过，未能确认历史失败根因。CI 增加失败日志保留及首个浏览器测试栈位置注解，模拟有列号和无列号两种失败输出，验证保留非零退出码，注解只包含文件和位置。
