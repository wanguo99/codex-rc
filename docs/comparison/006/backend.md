# 006 · BASE-07 后端差异与回归点

[005 固定版本](../../../integration/batches/005.json) · [006 固定版本](../../../integration/batches/006.json) · [主线功能清单](../../product-inventory/README.md) · [联调方案](../../progress/frontend-fe13-integration.md)

**本页仅作静态核对，所有回归点均待 006 实测。** 主线 `315a1e8b`、前端 `b302558d` 在两批相同。后端从 `dc3b2d55` 变为 `c8e29306`，六个 Rust 文件直接影响 C 和 D。优先检查两个边界。原生账号变化发生在连接发布前后，终止原因和持久化结果都要与具体操作对应。Web 登录可以维持健康连接，只有实际订阅工作台的有效页面才能驱动后续自动发现。

两后端提交共涉及 281 个文件。其中 `rust/` 仅以下六个文件变动，含单测共新增 247 行、删除 77 行。四个修复均来自 BASE-06，BASE-07 记录接收结果。新后端的 `backend/`、`frontend/`、`tests/` 和 `docs/product-inventory/` 与主线同树。构建、驱动及文档差异另计。

## 六个文件与直接关联的清单

[后端台账](https://github.com/wanguo99/codex-rc/blob/c8e2930646b3843bef6442ae21f1761d38f58888/docs/progress/backend.jsonl)有 58 个 F 的记录变化。按四个 Rust 修复的提交号筛选全部 `updates` 得 13 条，其中 F07-041 占三条，合计 **11 个 F**。下表行号相对 [006 后端 rust/src](https://github.com/wanguo99/codex-rc/tree/c8e2930646b3843bef6442ae21f1761d38f58888/rust/src)。

| 修复与直接 F | 来源 | 影响范围 |
| --- | --- | --- |
| `87275764`　F07-041、F08-029、F08-035 | `connections/recovery.rs:17–33`、`connections.rs:1193–1283` | 若原生账号通知已令旧代次失效，迟到的扫描错误不再覆盖原终止原因。纯传输丢失仍须核对恢复条件。旧任务只可移除自身代次。 |
| `c654bc63`　F07-013、F07-041、F08-027 | `connections/initial.rs:13–79`、`connections.rs:679–696,798–799,896–919,986–991` | 区分已完成与已失效的原生身份核验。将核验状态带入发布事务，建链结束、保存前和提交前均复查。仅连接中断时保留调用方错误。目标撤权或取消可能先终止事务。 |
| `1c646a0f`　F04-010、F07-014、F07-041 | `connections.rs:1035–1098` | 每条在线连接约每秒检查所属用户及当前目标绑定，包含无页面访问的密码连接。专用密钥另核版本。目标查询期间设备登录变化可重新选取合法设备。 |
| `e7e7d467`　F09-006、F09-009、F14-004、F14-006 | `events.rs:395–399`、`events/feed.rs:40–65,123–159,271–310`、`connections.rs:1100–1237`、`catalog/scan.rs:10–54` | 工作台按页登记登录身份。选取同一用户和工作区的有效订阅，异步核验后及附着前重查原页。没有有效订阅时释放扫描锁等待。建链首扫和手动扫描分别保留自己的入口。 |

按[主线交互](../../product-inventory/interactions/)反查，这 11 个 F 直接关联 **5 个生效 W**。W22-001 对应 E00、H045，W08-124 和 W08-129 对应 E00、E04，W08-125 对应 E04、H052、H070，W08-128 对应 E09。其余 8 个 F 没有直接 W，须单独检查服务行为。下列相邻交互与操作仅作回归入口。

## 需独立观察的四组场景

脚本分别取自[后端专项](https://github.com/wanguo99/codex-rc/tree/c8e2930646b3843bef6442ae21f1761d38f58888/scripts)、[主线 tests](https://github.com/wanguo99/codex-rc/tree/315a1e8b986f4692015035fe19a591ed0c86f46a/tests)和[前端 scripts/frontend_acceptance](https://github.com/wanguo99/codex-rc/tree/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance)。程序入口、局部断言和历史台账均不计作本批结果。

### 1　在线后切换原生工作区

- 以 Linux 合成目标为例，H030 登记后通过 H105 显式接入测试会话，留存回执。用相同原生用户在两个工作区间往返。对比合规 `workspaceRoutingReady` 与真实 `account/updated`。前者应保留连接。后者与目录响应交错时，H079 应记录原操作失败、代次清空和 `codex_account_changed`。显式 H055 重验后换用新代次。核对 H068 回执在异工作区隐藏，返回原工作区重新核验后可见。另以纯掉线检查 F07-026 的恢复分流。
- `test_rust_native_identity.py:60–101,137–196` 对两次退役分别核账。Rust 按操作号，Python 的失败审计缺操作号，须结合尝试表与成功、失败次序。切换用例本身不保证命中扫描竞态，另查 `connections/recovery.rs:193–214` 的错误分流单测。主线可对照 `test_commercial_runtime_scan.py:160` 和 `test_sessions.py:79,105`。页面用 `runtime_pair_targets.mjs:208` 观察 W22-004 代次，另查 W22-090、W22-091 的失效选择及目录更新。

### 2　重连已核验，等待写库

- `test_rust_account_transition.py:75–96` 检查 H030 初始化单次换号后重新核验，连续变化应返回 409 且不残留目标、凭据或连接尝试。`publication`（192–303 行）走 H063 断开后 H055 显式连接，先得 202，再看 H079 和落库。路由就绪应正常发布，单独换号应报 `codex_account_changed`，换号并撤销目标授权应记 `authorization_changed` 且状态查询返回 404。两种失败均不应保留已验证结果、保存密码或重复发起原生动作。
- 写锁等待的三种情形仅在 Rust 启用。主线 `test_self_enrollment.py:1171,1195` 提供初始化对照，无法证明同一写锁时序。前端 `case_groups/connections.mjs:418–473` 核对 W06-099、W06-101、W06-102 的 H055 提交。W06-025 的 H075 快捷重连另查，不能替代 H055。

### 3　空闲目标撤权与合法设备接替

- `test_rust_connection_retire.py:136–224` 在无工作台订阅、无主动查询时撤销合成目标所有者权限。核对通道关闭、旧操作只新增一次失败审计，恢复授权后 H079 仍为失败、保留上次验证时间、无有效代次。越过首次重试时点应无新认证。该短窗无法证明长稳行为。
- 补查 F07-014 的有效设备接替、F05-051 的 W06-122/H049 改名和 F06-016 的 W06-119/H077 忘记密码。单纯改名或忘记密码不应撤销当前绑定，后续不得自动使用已忘记的密码。主线 `test_transport.py:909`、前端 `ssh_recovery_pair.mjs:143–163` 提供邻近对照。W06-177、W06-178 重建工作台时健康代次应保持，手动断开目标不得自行恢复。

### 4　多页工作台与自动发现

- E00 建立工作台连接，H045 独立读取目标。E04 `targets.changed` 提供完整在线版本表，目录变化后检查 H052 活跃列表和 H070 待处理项。固定建链设备仍登录，仅另一设备订阅。在 `thread/read` 等待期间分别让订阅继续、过期、与新页面重叠。过期流按 E09 核对 1008，空闲登录不能代替订阅。新页面应重新发现后只附着一次，H052 与 E04 代次相符。旧页已发出的读取可返回，页面失效后不能据此继续 `thread/resume` 或创建新轮次。
- `test_rust_workspace_selection.py:36–143,259–269` 覆盖取消、接替与重叠。过期后重新读取再附着的顺序断言仅对 Rust 启用。同设备双页另查 `events/feed.rs:457–479`。主线对照 `test_commercial_runtime_events.py:702,753,878`。前端 `runtime_pair.mjs:296–300,535,646` 观察握手与清理，`catalog_watch_pair.mjs:117–172` 观察多页目录。核对最后一页退出后停止后续自动发现，重新订阅只核验仍已加载的会话，保留原生任务。

## 旧前端驱动的两处预期差异

1. `catalog_watch_pair.py:31–60` 在最后一页关闭后留出 0.6 秒，再观察 5.6 秒。旧断言要求 Python 无新扫描、Rust 仍有扫描，`catalog_watch_pair.mjs:161–165` 同样写死该差异。两版 Rust 均已按订阅限制首扫后的周期发现。按 W08-128 单列观察窗内 `thread/loaded/list` 和附着增量，分开记录已在途读取与新扫描。
2. `catalog_backoff_pair.py:95–110` 和 `catalog_backoff_pair.mjs:85–106` 预期 Rust 首次目录异常即离线，提前结束，无法核对后续 W08-126、W08-127。按 F09-010、F09-011 在连接仍可用时核对同代次 1、2、5、10、20 秒退避、降级、H078 手动恢复与串行访问。后端 `test_rust_scan_supervision.py:66–125,166–208` 可作专项入口。

同一 Web 分别对照 A/C、B/D，再以 C/D 核对两套页面。保留原驱动的首次结果和独立观察，按事件顺序、操作号、代次及副作用判读。原驱动提前结束、只跑服务、缺少某组或未命中时序时，分别标明未覆盖条件。

## 运行记录入口

以上保留同步时的静态分析。第 3 组已有[正常操作及设备接替](../../acceptance/006/connection-edits.md)，[登录与订阅](../../acceptance/006/restore-triggers.md)另列。第 4 组的[目录启停与退避](../../acceptance/006/README.md)和[三核对照](../../acceptance/006/browser.md)分别保留原先失败与现行正验。
