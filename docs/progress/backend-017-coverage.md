# Rust 后端功能覆盖复核 · 017

2027-01-01。基准为主线 [8e1e7347][rules]，后端合入点 `e38585db0dcb56a7fd87b153b0f632f25ec4a290`。两边的清单树同为 `268bc8db2a1a0fb4d52acd67df9a0789a8d354f6`，原版 Web、Python 和两份 v2 契约也无差异。以下统计按合入点复算，后续修复与新运行结果另见[本轮台账](backend-017.md)。不把静态定位、旧样本与现候选实测相加。

## 编号、归属和进度

逐域读取 [features](../product-inventory/features)、[interactions](../product-inventory/interactions)、[mappings](../product-inventory/mappings) 和 [backend.jsonl](backend.jsonl)，验证无重复、F 序列一致、所有 W 均能回到业务项。7,158 个 W 中有 6 个历史入口，7,152 个生效。全部 8,398 条 W 到 F 关系覆盖 942 个 F，其余 500 个独立核对，与前者无交集。开发队列也有 942 项，来源是主线 940 项加 F21-140、141，不能用这个数字代替交互归属。

[旧台账](backend.jsonl)以每行最后一次 updates 或初始 implementation 计，1,442 项中已实现 1,048、前端复用 371、不适用 18、部分实现 5。开发队列为 937、0、0、5。末次记录中 3,035 个定位涉及 413 个文件，合入时路径均在，行号须回对应记录的 commit 查。无直接定位的 368 行是前端复用 365 项及 F24-129～131。另有 102 个「已实现」只有初始判定，未追加 updates。以上状态均不表示完整的新候选验收。

下面按 F 域给出检查入口。数量依次为总数和历史已实现数。源码相对 [rust/src](../../rust/src)，套件名对应 `scripts/test_rust_<名称>.py`，可从[隔离入口](../../scripts/verify-rust-container.sh)核对运行条件。表中列的是本轮源码复核和应跑套件，未给出的通过数不可推定。

| 领域 | 总数 / 已实现 | 本轮复核的实现路径和行为 | 验收入口 |
| --- | ---: | --- | --- |
| F01 启动配置 | 55 / 48 | `main.rs`、`listener.rs`、`runtime.rs` 校验独立数据目录、同端口监听及部分失败释放 | startup、service_exit |
| F02 Web 身份 | 41 / 26 | `auth.rs` 绑定浏览器、登录版本、有效设备和成员，H027 显式返回匿名标志 | login_guards、auth |
| F03 账号管理 | 50 / 43 | `accounts.rs`、`accounts/tickets.rs` 管理员变更、最后可用管理员保护、单次票据与审计 | roles、tickets、late |
| F04 工作区授权 | 15 / 14 | `targets.rs` 分离可见和所有者查询，核对用户、成员、授权及有效绑定 | scopes、offboard |
| F05 SSH 环境 | 66 / 50 | `trust.rs`、`targets/ownership.rs` 核对主机、账号和本机同账号约束 | first_use、self_socket |
| F06 SSH 凭据 | 25 / 22 | `vault.rs`、`vault/dedicated.rs` 按验证时点和版本选定保存凭据，恢复不得自行换用另一种 | saved_selection、dedicated |
| F07 连接生命周期 | 45 / 38 | `connections/attempts.rs`、`connections/recovery.rs` 准入、主动断开、限次恢复和失效证明 | manual_stop、recovery_schedule、import_recovery |
| F08 后台接入 | 43 / 43 | `ssh.rs`、`connections.rs` Linux 固定 StreamLocal，Windows 固定 cmd 代理，确认缺失且登记占用后才允许启动 | transport_start、windows_fixture、start_claim |
| F09 发现目录 | 85 / 43 | `catalog.rs`、`catalog/scan.rs` 分查 loaded/list 和历史列表，按允许范围及账号过滤 | active_catalog、catalog_allowlist、catalog_pages |
| F10 生命周期 | 41 / 31 | `operations.rs`、`operations/management.rs`、`operations/batch.rs` 核对 cwd、显式恢复、归档和删除占用、整批摘要及成员顺序 | management、p3_writes |
| F11 目录文件 | 39 / 29 | `directories.rs`、`operations/project.rs` 检查签名父目录、逐件版本、传输授权、独占临时文件和发布 | directory_admission、project_boundary |
| F12 消息发送 | 33 / 22 | `operations/messages.rs`、`operations.rs` 区分新轮、追加和中断，重新核对轮次和排队前项 | serial_messages、final_guard |
| F13 图片附件 | 29 / 14 | `raster.rs` 校验光栅输入，超限文件转存另受 H101 检查 | media49、project_boundary |
| F14 实时监控 | 33 / 31 | `events.rs`、`events/live.rs` 按单一订阅发送正文，跨页面只共享版本 | live_scope、live_delta、live_reconnect |
| F15 人工交互 | 71 / 53 | `interaction.rs`、`operations/questions.rs` 绑定请求、设备和修订，过期上下文不能用于新题 | native_clients、pending_revisions、approval_recovery |
| F16 历史阅读 | 73 / 46 | `catalog/history.rs`、`rpc/history.rs` 只读历史链路，分页核对归档与范围 | history_binding、history_reader、reading_position |
| F17 内容展示 | 52 / 22 | `catalog/history.rs`、`tokens/walk.rs` 绑定执行记录后继，循环与无进展分开处理 | history_pages、item_detail |
| F18 计划目标 | 115 / 98 | `sessions/proposals.rs`、`operations/goal.rs` 核对方案修订和原生 Goal，`sessions/checklist/history.rs` 单独持久化工作计划 | plan_history、goal_replace、plan_release |
| F19 模型账户 | 34 / 28 | `catalog/models.rs` 设备和会话共用目录，`catalog/quota.rs`、`catalog/usage.rs` 只读额度和用量 | models、usage、native_readonly |
| F20 终端 | 75 / 43 | `ssh/terminal.rs`、`ssh/terminal/inventory.rs` 核对实例和槽位，区分关闭页面与结束实例 | terminal_slots、terminal_transport、terminal_browser |
| F21 偏好协同 | 141 / 88 | `preferences.rs`、`preferences/order.rs` 按账号范围隔离，两目标同事务提交后才通知 | order_sync、order_revocation、preferences |
| F22 通知移动 | 59 / 31 | `notifications/delivery.rs` 发送前复核归属、有效设备、可见性和静音 | notifications、push_delivery、chat_controls |
| F23 操作可靠性 | 61 / 51 | `operations/receipts.rs`、`operations/writer.rs` 操作回执、提交前取消和结果未知处理 | receipt_races、write_queue、cleanup_shutdown |
| F24 运维发布 | 161 / 134 | `updates.rs`、`updates/worker.rs` 锁、策略修订、操作号和更新任务，`store/restore.rs` 隔离恢复 | update_flows、stage_restore、release_rollback |

## 公共契约

- [HTTP](../api-v2.json) 和 [操作表](../product-inventory/contracts/web.jsonl) 的 114 个 H 操作逐个对应。按方法和路径段比较，仅归一化路径参数名。展开 `web.rs` 的路由合并和 `operations/management.rs` 的循环登记，94 条公共路径包含 GET 53、POST 43、PATCH 9、DELETE 6、PUT 3，无缺项或重复。另有两条 WSS 和 Rust 专属 macOS 登记入口。操作表还包含 E 10、T 14、P 2，共 140 个编号。
- [017 服务 C][c]、[服务 D][d]的 Rust `http.*.checked` 均能匹配全部 H 的预期成功码，200 共 101 项、201 共 10 项、202 共 3 项。逐接口合并 checked、rejected、error 后，双方状态码集合各有 48 项不同。不同输入也能造成集合差异。同输入下 H061、H101 的实际拒绝和残留见[共同责任复核](backend-017-shared.md)。H101 的注销差异无法仅从集合看出。响应模型须另跑 [rust_contract.py](../../scripts/rust_contract.py)，匿名与方法边界见 [v2_contract](../../scripts/test_rust_v2_contract.py)。
- 相对 `315a1e8b`，OpenAPI 增量集中在 H086、H101。控制读取的目录版本允许缺省或为空，此时禁用上传。每件上传需要对应 64 位小写十六进制请求头，成功回执也必须带版本。缺失、格式错误或重复为 422，目录变化为 409。不能把 `315a1e8b` 的旧请求作为成功路径。
- [WebSocket 清单](../product-inventory/contracts/websocket.jsonl)的 66 行含 events 29、terminal 37。[事件契约](../events-v2.json)相对 `315a1e8b` 未变。工作台核对协议顺序、设备、容量、单调订阅号、代次及重置，关闭区分 1008、1012、1013，升级前拒绝可能是 HTTP 403。终端另验首帧、二进制流、尺寸、空闲、替换及关闭。[017 对照][comparison]中 23、46、51～53、56、62～63、65 仅 A 模拟，24 只验 burst。3 的缺证导入条件已改变，47、66 曾遇 WebKit 关闭异常。Firefox 系统粘贴另待实机。

## 主线增量与真实差距

按每个编号比较完整 JSON 对象。自 `315a1e8b` 到 `e1f4650e` 改 13 F、20 W 和 H086、H101，涉及 F11-023～025、027、030、033、035，F13-010，F18-058，F21-034、035、040 和 F24-098。需复验目录绑定、退出 Plan 的迟到回复、编辑中保存及资源预算。再到 `8e1e7347` 改 24 F、32 W 和 8 项操作说明。合计 37 F、52 W 和 10 项操作，无编号增删。37 项在旧台账中 30 项标作已实现，7 项为前端复用，均需按新条件判定。

| 017 项 | F 编号 | 核对与待验 |
| --- | --- | --- |
| INT-016 | F07-020、021 | 合入点已有 H079 的缺证提示码。由两版页面核对文字、H075 仅本人一次及重启。验证不同所有者、主机、原生身份和凭据版本，不继承旧登录。 |
| INT-037 | F09-077、F21-019 | 初次读到账号与换号须分开，先前 C/D 撤回有效连接。检查 H073 重新取正式偏好、H079 代次、H114 临时顺序零回写、迟到读取。 |
| INT-036 | F19-007 | 合入点 H065、H097 只检查字符串类型，仍接受空白。必须过滤无效项、补展示名，保留隐藏过滤和游标保护。 |
| INT-042 | F10-031、036 | 017 Rust 拒绝摘要不符，在合入点仍需核实损坏字段解码。核对 H054 404、合法恢复和零重复归档，单项 H068 不能代替整批。 |
| INT-044、028 | F18-003、027、114、096 | 权限受限和撤权分开处理，计划预览与草稿由页面验，H088 迟到不得覆盖编辑，核对用量及写入次数。 |
| INT-003、019、020、FE13-I113 | F09-024、F21-054、060、F18-011 | 超时重读、关闭焦点、保存反馈、窗口拖动与缩放均需页面证据，不能用 H016 成功代替焦点检查。 |
| INT-030、031 | F03-034～038、046、032，F02-030 | 区分超时与真实过期、缺身份字段与显式匿名。核对 H018、023、026、027 的调用和页面清退。 |
| FE13-I114 | F24-010 | H007 以修订和操作号核对策略冲突，检查重新确认。未实际切换维护服务。 |

## 存储、运行和证据缺口

- 中央库 schema 25，个人库 8。Python 21～25 经 [import-python](../../rust/src/store/upgrade/import.rs) 显式复制，21～24 可准备升级。在[对账事务](../../rust/src/store/reconciliation/apply.rs)放行前撤销原登录及设备。工作计划按目标、绑定、会话和账号作用域保存，删除标记阻止迟到回写。持久队列满 128 时不能保证每次落盘。原生 Goal 另由后台核实。
- [停服](../../rust/src/runtime.rs)先给在途请求收尾，再停止观察、连接及写入，等待计划、偏好、回执和两库关闭。单文件由 [构建入口](../../scripts/build/rust.py) 用冻结依赖生成，[资源模块](../../rust/src/web/assets.rs)内嵌页面并报告双来源和摘要。打包与测试脚本依赖不能推导出运行时依赖。需对最终程序另外验证启动与动态库。
- 依据[迁移证据][migration]，Python 主库备份不等于整套状态。回退必须保留程序、双库和匹配密钥，用副本核对最新授权，再检查重启和读写。Rust 期间新增业务数据不会自动回流。历史模拟未覆盖磁盘耗尽、断电及真实跨机切换。
- 历史部分实现项为 F01-010、049～051 和 F05-033，涉及 Windows 进程、卷权限、实例锁和主机身份，以及 Apple Silicon 宿主实测。S3 的 Linux x64 服务宿主仍须独立验证 Linux 和 Windows SSH 目标。模拟代理、交叉编译、模拟推送均不可记为实机。
- 主线 [feature 验收表](../product-inventory/acceptance/feature.jsonl) 的「待补直接用例」由旧 92 变为 91，F19-007 改列新规则静态核对。features 中 checks 为空的 96 项还包括 F21-123、126 和 F24-155、159。这两种口径均不能直接计作 Rust 缺失。可信审计、新候选长稳、两版 Web 联调及真实设备仍需单列。先评估新版 Web 配 Python，再独立比较 B/D、A/C。

[rules]: https://github.com/wanguo99/codex-rc/blob/8e1e7347c34440738a87baf6ce4a6781f71cebd7/docs/product-inventory/reports/verification.md#rules-017
[c]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/service-C.json
[d]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/service-D.json
[comparison]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/comparison/017/README.md
[migration]: https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/acceptance/017/migration.md

## BASE-09 复核结果

对固定产品 `fa859f2f22a1f827dabb8890308adbf71758e117` 和上述主线执行增量核对。37 项 F 变化中有 26 项进入后端增量队列，已在[台账](backend.jsonl)逐项追加 99 处定位。其余条目的历史状态未改。10 条仅完成 Rust 实现复核，页面专项待验，其他条目按实际执行的开发快照分别列证。首次身份确认、模型过滤和批次读取的实施见[整改台账](backend-017.md)。旧记录及其提交定位完整保留。

按[历史入口](backend-baseline.md)指定最早一次合并及父提交，rust_baseline.py 校验三轮合入及全部输入通过。直接传入本轮合入点会因不是最早的合并而拒绝。rust_inventory.py --audit-through P6 --require-reviewed 通过，942 项中已实现 937、部分实现 5，待复核 0，累计 1,164 次更新、3,375 处定位。另运行 baseline、inventory_delta、inventory、matrix、acceptance_coverage、matrix_source、order_seen_assets、soak_evidence 八组单元测试，81/81 通过。覆盖统计不包含真实 Windows SSH 或其他实机签收。

## BASE-10 增量复核

2027-01-01 另按 [019 基线](backend-019.md)复算。主线未增减业务、交互或验收 JSONL，H079 补缺证行为。其八项归属中 F07-022 和 F10-010 不在 Rust 开发队列，六个排期项 F04-008、F07-003、004、018、019、032 需补新证据。另追踪 F07-020、021 的恢复和 F10-031、036 的批次核验。以 483adaf9 和 08b8ad78 为实现定位，追加十条。P6 严格校验为 942 项，937 已实现、5 部分、0 待复核，1,174 次更新、3,409 处定位。五项仍为 F01-010、049～051、F05-033，平台边界沿用上文。历史基线按原提交重放，不累加本轮数据。
