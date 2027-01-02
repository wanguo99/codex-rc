# 017 Rust 后端代码质量复审

本表按初始产品 `7802d126bc4c418950787b0ab89d5c56583c3d36` 记录。改动后的提交、回归和剩余平台缺证见[本轮台账](backend-017.md)。行号都对应初始提交，路径相对 `rust/src/`。审查范围为跟踪的 240 个 Rust 源文件共 75,117 行，包含平台条件代码和测试。以 Git 归档作静态计数，再检查实际调用，未将计数折算为运行通过率。

## 构建、协议和维护成本

| 节点 | 核对方法和结果 | 处理意见 |
| --- | --- | --- |
| BE196 | `rust/Cargo.toml` 与锁文件没有 Python 或 PyO3 依赖。入口 `main.rs` 直接进入 Rust 配置、存储、TLS、服务或维护命令。`rust-embed` 负责内嵌 Web。`scripts/build/rust.py` 中 Python 在 Cargo 后核验交付材料。 | 保留构建和参考对照脚本。动态库与实际单文件启动按本轮候选另验。 |
| BE197 | 搜索 `Command::new` 共 12 处。7 处在更新流程的 `journal/process.rs`、`managed.rs`、`release/process.rs`、`worker/install/service.rs`，用于 systemd、日志、解压及候选检查。5 处仅测试，包括运行自身、终端夹具和 `store/import_personal/tests.rs:260` 唯一 Python 子进程。 | 导入旧库由 `store/upgrade/import.rs` 和 `store/import_personal.rs` 直接处理，未发现生产调用 Python 代办业务。更新辅助系统命令仍是运维环境条件。 |
| BE198 | `main.rs` 单一服务入口，`listener.rs` 同一端口绑定回环和已配置 LAN。`config/overrides.rs:66` 拒绝 9 项旧设置，显式数据目录与环境配置须一致。单源离线容器和 Devtool 各自保留构建证据。 | 旧 Local 与 combined 无运行入口。主线 `config_file.py` 和 `scripts/test_rust_http.py` 仍允许 `mode=central` 表示同一服务，不能移除这项输入校验。 |
| BE199 | 从 `web.rs:458` 沿合并路由展开，计入 `operations/management.rs:234` 循环登记的 4 项，排除监听器测试。按方法及参数名归一后的路径共 117 个唯一组合，无重复。与同版 OpenAPI 94 条路径的 114 个操作相符，含 GET 53、POST 43、PATCH 9、DELETE 6、PUT 3。另有 events、terminal 两个升级入口和 Rust 独有的 `POST /api/v2/enroll-macos-ssh`。 | 独有扩展见 `scripts/test_rust_v2_contract.py:33`，不计主线覆盖。路径匹配不能证明响应体、权限和 WSS 生命周期。 |
| BE200 | `api/v1` 唯一命中是 `web/assets/probe.rs:111` 验证旧线程列表返回 404。两处 `visible_alias` 用于证书阈值及恢复库升级。`--install-github-update` 转发给同一安装子命令，见 `test_rust_managed_updates.py` 和 `test_rust_switch.py`。 | 保留有使用方的公开命令。无须保留空占位路由和无法触发的占位响应。 |
| BE201 | 静态计数 `serde_json::from_value` 35 处、`to_value` 4 处。直接的 `from_value(to_value(...))` 出现在更新发现往返测试。`events/client.rs`、`preferences/order.rs` 和 `operations/batch.rs` 先验对象形状，再反序列化到有类型的载荷。 | 保留显式区分对象、数组、字段省略和空值的检查。不要将协议错误和持久记录损坏归并为同一错误。 |
| BE202 | `config.rs` 的 29 个 Settings 字段均在配置或覆盖模块有读取，启用 `deny_unknown_fields`。无 `todo!` 或 `unimplemented!`。唯一 `allow(dead_code)` 位于 `events/feed.rs:163`，但 `notifications/delivery.rs` 已有三处生产调用。 | 删除过时的豁免及注释，保留按设备判定前台状态的逻辑。 |
| BE203 | 以连续 14 行去首尾空白、总字符大于 220 的完全相同片段跨文件比较，折叠重叠窗口后有 3 组。更新发现和下载的系统根证书读取重复，两处内存 TLS 测试准备相似。WAL 读取与更新通知虽共享打开标志，但前者还要验证私有文件版本及硬链接，后者核对发布文件身份。 | 更新模块可共享根证书读取，保持原有顺序、空集失败和各自错误映射。保留两套测试的业务断言和不同的文件身份检查。文本比对无法排除语义重复。 |
| BE204 | 含测试超过千行的文件共 6 个。按行数依次为 `connections.rs` 2,009、`preferences.rs` 1,524、`store/backup.rs` 1,288、`sessions.rs` 1,274、`operations.rs` 1,169、`auth.rs` 1,080。 | 连接首次确认、恢复调度与授权分别通过子模块隔离。宜在行为回归覆盖后逐步拆分独立职责，避免纯行数驱动的搬移。 |

## 错误、并发与持久化

| 节点 | 核对方法和结果 | 限制与回归重点 |
| --- | --- | --- |
| BE205 | 全树 58 处 `let _ =`，含测试和通道接收端离开。核对 `rpc/wire.rs` 的回复送达、`operations/writer.rs` 的回滚和关闭、`ssh/terminal.rs` 的关闭与审计、`operations/project.rs:389` 的清理。业务写入失败继续返回失败，清理失败不能证明远端无残留。 | 终端最终关闭帧、审计和上传临时文件删除都可能因断链或超时未获确认。保留结果未知语义，不自动重发操作。复验区分可达清理、不可达及持久化失败。 |
| BE206 | `connections/recovery.rs` 的一轮时点为 3、5、15、30、60 秒，`durable.rs` 仅扩展恢复持久化下一次时间。`connections/initial.rs` 初始化观察窗最多 3 次。`preferences.rs` 仅对个人库 SQLITE_BUSY 重试，延迟 50、200 毫秒。`sessions/checklist/history.rs` 写入尝试间隔为初次立即、失败后 200 及 500 毫秒，遇新快照即停。 | 这些是连接、读取和本地存储路径。不得据此重发原生写操作。计划队列容量 128，满时记录固定错误提示，不能保证饱和时每份历史都落盘。 |
| BE207 | `runtime.rs:110` 先停止接收，给请求和工作台 5 秒，再取消观察、连接及回执任务，等待计划写入、偏好清理、账本、写队列与双池。`operations/project.rs` 用取消令牌和请求跟踪器持有上传租约，临时文件仅在独占打开确认后尝试清理。 | 关闭并非全程只有 5 秒。SQLite 已提交到工作线程的命令需要等待收尾，各阶段时间不能相互替代。 |
| BE208 | `connections.rs` 恢复调度锁在退避前释放，唤醒后重查用户、目标和绑定。`events/feed.rs` 扫描前在锁内复制有限候选，随后异步验证。`operations/writer.rs:106` 将排队许可和写入锁交给实际任务，关闭时等待所有许可归还。 | 锁范围按主要调用链抽查。需配合取消、旧代次、并发设备和受阻写入测试，未作无死锁证明。 |
| BE209 | `operations/writer.rs:204` 用 SQLite 提交钩子重新检查取消，写锁等待上限 1,500 毫秒，失败明确回滚。`preferences/order.rs` 全组验证后按同一事务更新并在提交前再检查。`preferences.rs:272` 导入旧布局时在主库持有授权事务，个人库独立提交。 | 不能将两个库描述为同一原子事务。迁移与回退应同时留存两库和密钥，回读最终状态。 |
| BE210 | 检索 `print!` 系列含测试 56 处，未见 `dbg!`。`reads/diagnostics.rs:106` 输出固定原因、状态、请求号及计数。`preferences.rs` 慢读仅含耗时。`audit.rs:70` 将旧动作及结果按白名单映射，主体标识作假名化。`rpc/wire.rs` 对格式错误只输出静态提示。 | CLI 主动读取的诊断和运维 JSON 与服务日志分开管理。静态审查不代表已覆盖所有运行环境的系统日志。 |
| BE211 | `#[cfg(test)]` 精确出现 152 处。检查监听端口互斥、运行自身的关停测试、个人库 Python 互操作、锁争用、终端 Shell 夹具。4 项默认忽略分别依赖个人库写入端、更新下载、安装日志、签名验证的独立夹具。 | 这些测试须另行报告，普通 Cargo 全绿不计入 4 项专项通过。生产服务未发现按测试环境变量分流的业务逻辑。 |
| BE212 | 保留 Python 旧中央库、个人库及 WAL 离线导入、原格式备份、历史回执指纹只读核对和历史界面设置。旧指纹比较位于 `operations.rs:236`，先按授权和账号找到回执，再识别旧字段封装及设备，禁止重发。 | 保留 `--list-stubs` 清单接口以及 404、405、错误阶段和未实现占位负例。移除空路由、无生产调用的占位响应分支和已失效的死代码豁免。 |

本轮建议的回归包括 `operations::phase`、`events::feed`、`updates::discovery`、`updates::download`、原版 Web 的 v2 契约、HTTP、通知、工作台事件、上传取消和关停测试。实际通过数量和未执行项由本轮固定候选记录。

## 本轮实施

移除空占位 Router、专用错误码和响应头分支、无效的 dead_code 豁免。保留 --list-stubs 的离线协议清单及空数组断言。更新发现和下载复用 system_roots，维持根证书包优先顺序和各自的错误映射。合并后开发快照 Rust 511 项通过、默认忽略 4，另见 http、v2_contract、management、preflight 的独立结果。并行开发快照不作为交付包的来源。

## 接续增量检查

2027-01-01 复核至 483adaf9。沿用共享权限、凭据、设备及原生身份核验，不新增通用协议、外部依赖、后台启动或旧版控制逻辑。恢复检查点为现有 Python 离线升级的可选表。SQL 使用固定片段并与同事务的目标读取或恢复对账配合。只有发布前核验实际使用的凭据后，才在写事务内删除相同作用域的标记。取消及服务退出仍受发布前后检查约束。损坏批次在回读、在途回收、重启和隔离恢复分别验证，启动与恢复共用中断结算。无测试条件进入生产分支。实际 SSH、进程断电、存储介质故障仍缺外部验证。见[本轮检查和首败](backend-019.md)。
