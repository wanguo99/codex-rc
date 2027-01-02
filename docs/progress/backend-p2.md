# P2 会话发现、历史阅读与实时订阅隔离验收

2026-12-28，Linux x64。主线产品 `ee625a36`、统一清单 `96bfb982`、Rust 分支起点 `e568f091`。前序报告见 [P0 账号与操作](backend-p0.md)和 [P1 SSH 连接与恢复](backend-p1.md)。复核依据为 [P2 功能清单](../product-inventory/gaps/P2.md)、[分批记录](backend.md#p2-10)和[逐项台账](backend.jsonl)。

## 结论与边界

本阶段按原顺序复核 291–400。P2 中 101 项已实现，9 项部分实现。累计复核 400/942 项，373 项已实现，27 项部分实现。另有 542 项尚未进入实施批次。覆盖率按任务编号统计，接口响应和浏览器交互分别记录。

| 范围 | 复核 | 已实现 | 部分实现 | 待补证据 |
| --- | ---: | ---: | ---: | --- |
| F09 会话发现 | 39 | 34 | 5 | F09-069、078、082 的 H114 分组持久化、跨浏览器同步和筛选顺序。F09-055 的子代理清理。F09-052 的审批、目标、用量与计划快照合并 |
| F14 实时监控 | 25 | 23 | 2 | F14-013 的可见设备通知抑制。F14-014 的布局修订和完整 H016 载荷 |
| F16 历史阅读 | 46 | 44 | 2 | F16-040 的完整设置面板保存。F16-067 的异步已答问题与子代理审批引用 |

P0 的 F23-045 在 [P2-03](backend.md#p2-03) 补齐，累计数已按最新记录去重。P1 的 F07-043 仍为部分实现。当前只核验了关停时的在线连接、重试、实时订阅及在途历史请求。计划写入与删除后个人偏好清理的排空仍缺证据。

## 验收环境

- Linux 单文件来自 `b8bea54687860161476cebb4c9aa62b5999660ad`，SHA-256 为 `992d8b46c69512ccf06635dadb0026881dfe5758c2b07560048ba6758bf728f9`。在已提交源码的独立副本中准备依赖，断网构建 Rust 试用版 0.0.4 与内嵌 Web 0.0.5。原版工作台独立构建的 `index.html` SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`，两端实际提供的入口与该文件按字节比对。
- Python 与 Rust 分别使用一次性目录、库、证书、登录设备及回环端口。SSH 与原生协议使用合成目标。真实 Chromium 通过 HTTPS 和带设备认证的 WSS 访问两端。另列模拟传输测试与断网原生 CLI 测试。不使用真实部署、用户会话、SSH 账号或 Python 原库。
- Windows x64 主程序及测试交叉编译后检查 PE。Apple Silicon 以 Zig 辅助链接，检查两份 Mach-O 的 arm64 架构和 macOS 13 最低系统标记。缺官方 Apple SDK，两平台原生实机未验。合成 SSH 目标专项只说明 Linux 宿主上的相应接入行为。

## 重连与有限补读

[双工作台场景](../../scripts/test_rust_live_reconnect.py)在两端各运行一次，用两个不同设备登录同一合成账号，选择同一原生 Thread。通过 Chromium 暂停第二个页面并断开该页 WSS，逐轮等待第一个页面看到新的消息，再恢复第二个页面。脚本不替换这两个页面的 HTTP 响应、WSS 帧或时钟。

| 场景 | 第一个设备 | 第二个设备 | 验收证据 |
| --- | --- | --- | --- |
| 首次选中 | 1 次 H108 | 1 次 H108 | 订阅流号不同，初始重置从 1 开始 |
| 漏 1 轮 | 无额外读取 | 无额外读取 | 新快照第 1、2 轮与已读内容重合，无缺口入口 |
| 再漏 6 轮 | 无额外读取 | 自动读取 2 次 | 新快照第 7、8 轮与已读内容不相接。取回第 6 轮后停止，第 5 轮未自动读取 |
| 手动补齐 | 无额外读取 | 再手动读取 2 次 | 3 个续页游标各使用一次，第 0 至 8 轮在两个页面各出现一次 |
| 切换到另一线程 | 仅接收新选区正文 | 原线程继续更新 | 两线程故意复用轮及条目 ID，分别检查网络帧和页面，均无交叉正文 |

两次重连都产生新流号，保留第二个设备未发送的草稿和原有阅读元素，锚点偏移小于 3 像素。仅一次 SSH 认证，每个已加载线程只附加一次。没有创建线程、启动任务、补充指令、中断、应答或操作日志写入。

[补读条件测试](../../scripts/rust_history_bridge.mjs)使用原版 Chromium 工作台和模拟传输，分别覆盖首次补页 503、续页 429、没有预取提示、超过 4 MiB 且无可裁剪页、隐藏期间已衔接。空重挂先等待正文。已有手动入口时再次重挂未自动循环。用户点击后才继续，合成故障期间仍显示新文字。隐藏时收到缺口，恢复可见前已衔接，不补读。

原版前端有一项显示限制。补回的快照横跨两段、同一条目的新文字又完全改写原文字时，原版 `prependSegment` 会优先保留已显示的尾段。模拟中立即等待改写结果曾超时。保留相同输入再发送一个后续增量，显示采用新快照正文和该增量，前台复核没有额外请求。未改原版合并逻辑。

## 省略区、终态和关停

- [实时增量](../../scripts/test_rust_history_deltas.py)先在旧 Rust 复现助手、计划收到合法增量后缺少进行中状态的问题。Python 给出 `inProgress`。现在[处理增量](../../rust/src/sessions/live.rs)先核对轮次、条目类型、归属和终态，接受后才更新文字状态。已裁剪的前缀保持连续，禁止把新后缀直接拼到省略区前面。助手正文不可见时版本仍推进。HTTP 历史、活动、控制与 WSS 分开核对，覆盖 30000 个码点上限和缓存回收后的更短前缀。
- 完成时间为零的已完成项也拒绝迟到增量。已结束轮的助手和计划不能重开，未完成的命令仍允许最终输出。计划事件带另一线程 ID 时不接收，另一线程仍未加载。使用同一原生连接上的后续事件确认前面的通知已处理。
- [停止隔离 RC](../../scripts/test_rust_live_shutdown.py)时，两台设备订阅同一线程并有在途历史读取。WSS 均收到 1012，两个 H108 响应均保留最后增量和版本，SSH 和原生主副连接释放。未断开共享后台或执行原生写入。另见下文空闲 HTTPS 的独立差异。
- [允许列表](../../scripts/test_rust_catalog_allowlist.py)在正式候选核对默认空列表。另用同一源码的独立测试构建，仅在构造处注入 100 和 101 个合成 ID，通过跨页准入复核。注入办法见 [P2-02](backend.md#p2-02)，没有增加运行参数。

## 同候选回归

- Linux 格式、Clippy、269 项 Rust 测试及构建通过。schema 25 一致。原版 Python 全套 1007 项，998 通过，跳过 Windows 专项 9 项，其中 Winsock 2 项、NTFS 7 项。
- 原版前端类型检查、领域 57 项、构建、交互性能与延迟、操作 58 项、工作台领域 397 项及浏览器套件通过。身份调用清单、协调器及固定基准通过。浏览器使用原版构建，模拟传输的用例在各专项中独立说明。
- [断网原生双客户端](../../scripts/test-rust-native-clients.sh)使用 CLI 0.180.0 与合成模型，验证同一线程的独立接入、消息、审批及提问完成同步、明确恢复历史和无额外轮次，19 个 v2 HTTP 操作通过模型校验。此项与双浏览器断线补页分别执行。
- Windows 固定命令探测、八个诊断分支和一次性启动、首次确认与网络收窄复核通过。macOS 扩展仅 Rust，核对预置主机、两个账号、已登记与专用路径及受限启动。另测账号限流过期、审批认领、主动断开详情及扩展恢复的授权变化。
- 常规连接丢失后，Python 五次恢复偏移为 3.06、5.06、15.04、30.04、60.03 秒，Rust 为 3.12、5.07、15.07、30.09、60.08 秒。扩展恢复使用实际时钟，各七次。以首次获准尝试为零，Python 为 0、2.12、12.22、27.36、57.51、300.01、606.94 秒，Rust 为 0、2.22、12.49、27.67、57.90、300.01、600.68 秒。

### 首轮异常与复核

- 高并发首轮中，`catalog_attachment` 一次 Python 隔离进程未就绪，`roles` 在浏览器开放凭据领取准备时失败，`workspace_selection` 在可见历史轮询时失败。三项均保留原断言，用同一单文件单独复跑通过。首轮失败的具体触发条件未确认。
- [H094 详情](../../scripts/test_rust_item_detail.py)旧夹具先将已附加线程从当前账号目录移除，再期待实时读取成功。两次采集出现 409。记录合成 RPC 的另七次实验中，目录复扫与读取交错时两次 404、一次 409，另四次先读到正文。旧脚本单独再跑也通过。复扫先确认目录外线程时，服务端应拒绝访问。
- 在 `19695e0` 只改本分支新增的测试夹具。仍持有实时授权时读取原文，并断言没有历史库查询，归档视图拒绝。移出账号后明确完成一次扫描，再断言 404 且没有额外原生详情读取或重挂。双端及 Rust 开发构建通过，同候选该场景另连续通过七次。未改变服务端和主线测试。

### 保留的失败与限制

| 独立运行 | 结果 | 后续复核 |
| --- | --- | --- |
| `rust_diff.py` | 退出 2，双端额外失败均为空。Rust 完整 H016 返回 422，H114 匿名、单目标和跨目标均为 405 | P5-08、P5-09 和 P5-12 复验完整设置与排序 |
| `workspace_presence --case layouts` | Python 通过，Rust 完整设置请求 422 | H016 的基础载荷通过不能替代完整面板保存 |
| `test-rust-server.py` | 原探针在登记拒绝处要求 403，收到 409，未到达后续用例 | 对照现有 Python 拒绝语义及独立正向回归 |
| `test-rust-native.sh` | 原探针在异步接入后立即读交互，收到 409 `TARGET_OFFLINE` | 独立原生双客户端等待就绪后通过，仍保留原失败 |
| `connection_stop --case keepalive` | 保留空闲 HTTPS 时 Python 退出排空多一次认证，Rust 新增零次 | F07-043 维持部分实现 |

## 接口证据

[采集器](../../scripts/rust_matrix.py)共接收 134 组同一候选的通过记录，摘要在采集前后和汇总时核对。P0 成功响应覆盖 43/45，H054 批次查询和 H101 工程上传仍为 Rust 占位。P1 为 25/25。P2 为 15/16，静态关联有 110 个 F、16 个 H 和 262 个 W。W 是交互索引，未按浏览器实测计数。

下表路径省略 `/api/v2/`。只统计带后端标识且由 [rust_contract](../../scripts/rust_contract.py) 观察的状态，按成功、业务拒绝、服务错误等一起列出。两端至少各一个正常的非占位 2xx 通过响应模型核对时，计为一次覆盖。每行只列一个复现脚本。原版工作台和独立原生连接另行记录。

| 编号 | 方法与路径 | Python | Rust | 复现入口 |
| --- | --- | --- | --- | --- |
| H015 | `GET appearance` | 200 | 200 | [scopes](../../scripts/test_rust_scopes.py) |
| H016 | `PUT appearance` | 200, 403, 409 | 200, 403, 409 | [history_continuation](../../scripts/test_rust_history_continuation.py) |
| H052 | `GET targets/{target_id}/active-threads` | 200, 409 | 200, 409 | [active_catalog](../../scripts/test_rust_active_catalog.py) |
| H070 | `GET targets/{target_id}/pending` | 200, 404 | 200, 404 | [attachment_order](../../scripts/test_rust_attachment_order.py) |
| H073 | `GET targets/{target_id}/preferences` | 200, 404, 409 | 200, 404, 409 | [bindings](../../scripts/test_rust_bindings.py) |
| H078 | `POST targets/{target_id}/scan` | 200, 409, 503 | 200, 409, 503 | [active_catalog](../../scripts/test_rust_active_catalog.py) |
| H080 | `GET targets/{target_id}/threads` | 200, 401, 403, 404, 409, 422, 503 | 200, 401, 404, 409, 422, 503 | [active_catalog](../../scripts/test_rust_active_catalog.py) |
| H086 | `GET targets/{target_id}/threads/{thread_id}/control` | 200, 404 | 200, 404 | [active_catalog](../../scripts/test_rust_active_catalog.py) |
| H090 | `POST targets/{target_id}/threads/{thread_id}/history-search` | 200, 404, 409, 422 | 200, 404, 409, 422 | [catalog_attachment](../../scripts/test_rust_catalog_attachment.py) |
| H094 | `GET targets/{target_id}/threads/{thread_id}/items/{item_id}` | 200, 403, 404, 409, 422, 503 | 200, 403, 404, 409, 422, 503 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H095 | `GET targets/{target_id}/threads/{thread_id}/message-time` | 200, 404 | 200, 404 | [catalog_attachment](../../scripts/test_rust_catalog_attachment.py) |
| H102 | `GET targets/{target_id}/threads/{thread_id}/reading` | 200, 404, 409 | 200, 404, 409 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H103 | `PATCH targets/{target_id}/threads/{thread_id}/reading` | 200, 409, 422 | 200, 409, 422 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H108 | `GET targets/{target_id}/threads/{thread_id}/transcript` | 200, 401, 403, 404, 409, 503 | 200, 401, 403, 404, 409, 503 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H111 | `GET threads` | 200, 401, 403, 422 | 200, 401, 403, 422 | [catalog_pages](../../scripts/test_rust_catalog_pages.py) |
| H114 | `PATCH session-order` | 200 | — | [catalog_browser](../../scripts/test_rust_catalog_browser.py) |

H080 在[专用密钥变更](../../scripts/test_rust_dedicated.py)和[轮换](../../scripts/test_rust_rotation.py)时，读取先发现授权失效可返回 403，监控先移除连接时返回 409，两个分支均拒绝读取。H094 此处验证文字与输出，图片详情仍需 P3 联验。H016 成功模型来自基础字段。H114 的 Rust 拒绝发生在浏览器或独立配对测试中，表中无成功模型记录。

## 四并发短测

[读取采样](../../scripts/test_rust_read_samples.py)预热后每端每项各取 100 次。单位为毫秒，包含客户端和响应检查。其他隔离测试同期运行。

| 请求 | p50 | p95 | p99 | 最高 | 同期上游调用 |
| --- | ---: | ---: | ---: | ---: | --- |
| Python 待处理 | 82.879 | 93.589 | 96.070 | 96.149 | 无 |
| Rust 待处理 | 13.826 | 17.339 | 76.723 | 78.281 | 无 |
| Python 历史 | 94.306 | 107.453 | 111.060 | 115.016 | 目录和已加载清单各 25 次 |
| Rust 历史 | 18.466 | 22.496 | 24.929 | 25.142 | 目录和已加载清单各 57 次，原生账号 100 次 |

采样末子进程 RSS 分别为 Python 98,864 KiB、Rust 25,112 KiB，启动以来峰值分别为 162,704 和 81,352 KiB。Rust 只合并同时在途的同页请求。延迟和上游调用次数应一起比较，不从短测推断生产吞吐或长稳。

## 复现

使用 Linux x64、Bash、Python 3.13 项目虚拟环境、Node 22、Playwright Chromium、Bubblewrap 和本地构建镜像。首次复验从 `b8bea54` 的独立干净副本构建，运行测试使用 `19695e0` 的脚本。将 `RC` 设为该 Linux 单文件绝对路径，`DIST` 设为原版前端独立构建目录的绝对路径。保留不同构建的独立输出。迁移专项与身份检查另见 [P2-10](backend.md#p2-10)。

```bash
# 在候选提交的独立副本执行
bash scripts/container-build-rust.sh prepare
bash scripts/container-build-rust.sh build
RC="$PWD/.local/artifacts/$(git rev-parse HEAD)/rust/codex-rc"
sha256sum "$RC"
# 在装好锁定依赖的独立验证副本执行
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
for target in typecheck test:domain build test:interaction-performance test:interaction-latency \
  test:operations test:workspace:domains test:browser; do
  npm --prefix frontend run "$target" || exit 1
done
DIST="$PWD/frontend/dist"
```

每次使用新的私有结果目录。Docker 专项使用脚本创建的隔离环境。保留每一项失败，修正原因后仅重新采集缺失的结果。只汇总相同摘要的成功记录。

```bash
set -eu
umask 077
export PYTHONPATH=backend:tests
work=$(mktemp -d)
mkdir "$work/home" "$work/results"
runner=(bwrap --ro-bind / / --bind /tmp /tmp --bind "$work" "$work" --tmpfs /etc/ssh
  --dev /dev --proc /proc --setenv PLAYWRIGHT_BROWSERS_PATH "${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
  --setenv HOME "$work/home" --)
suites='account_budgets login_guards auth registration
reset_races recovery_browser recovery_proofs tickets
startup http limits deployment installed assets
diagnostics notice shutdown lifecycle
roles admin_cli audit offboard
accounts bindings revocation device_switch online
login reads shared_reads scopes visible
admission delivery write_queue final_guard write_phases
control history confirmation storage_faults receipt_races
intent crash maintenance late input_browser
history_browser p0_routes read_samples project_boundary
connection_verify transport_start credential_setup target_admission
connection_capacity target_browser connection_status key_limits
target_requests catalog_probe native_identity account_transition
vault target_sources history_channel connection_retire
connection_stop disconnect_browser saved manual_stop
target_policy connection_reuse approval_browser target_claim
dedicated saved_selection rotation target_enrollment
restore_triggers reconnect_browser
recovery_start recovery_policy
start_permission recovery_transaction
recovery_schedule
retry_authority extended_recovery
durable_recovery
start_claim
windows_fixture first_use self_socket
recovery_pause
catalog_admission catalog_allowlist catalog_blank
catalog_attachment attachment_order attachment_patches
active_catalog scan_supervision
catalog_pages catalog_browser
workspace_presence workspace_selection
workspace_frames workspace_events live_scope
reading_position serial_messages live_shutdown
search_bounds search_edges
history_pages history_warm
history_projection item_detail
history_anchors history_continuation
history_overlay history_merge live_delta
history_prefetch history_reader
live_projection live_negotiation live_predecessors
history_cache history_pressure history_deltas
history_trim history_retry live_reconnect'
for t in $suites; do
  args=("$RC" --dist "$DIST")
  case "$t" in
    accounts|tickets) args=(--binary "$RC" --dist "$DIST") ;;
    audit|reads|startup) args=("$RC") ;;
    target_requests) args+=(--handoff) ;;
    target_policy) args+=(--claim) ;;
    rotation) args+=(--promote) ;;
    start_claim) args+=(--case guard --case restart --case stable) ;;
    workspace_presence) args+=(--case visibility --case browser --case mutes) ;;
    active_catalog|scan_supervision) args+=(--diagnostics) ;;
  esac
  env_args=("${runner[@]}")
  case "$t" in windows_fixture|first_use|self_socket) env_args=() ;; esac
  "${env_args[@]}" .venv/bin/python -B scripts/rust_matrix.py capture --output "$work/results/$t.json" \
    -- "scripts/test_rust_$t.py" "${args[@]}"
done
for phase in P0 P1 P2; do
  .venv/bin/python -B scripts/rust_matrix.py report --phase "$phase" "$work"/results/*.json \
    --output "$work/$phase.json"
done
```

以下专项复用上面的变量。扩展恢复采用两个独立进程的实际时钟。

```bash
for arg in --probe --diagnose --startup; do
  .venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST" "$arg"
done
for arg in --confirm --reload; do
  .venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST" "$arg"
done
.venv/bin/python -B scripts/test_rust_macos_fixture.py "$RC" --dist "$DIST"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_account_budgets.py "$RC" --dist "$DIST" --expiry
"${runner[@]}" .venv/bin/python -B scripts/test_rust_approval_browser.py "$RC" --dist "$DIST" --claim
"${runner[@]}" .venv/bin/python -B scripts/test_rust_disconnect_browser.py "$RC" --dist "$DIST" --details
"${runner[@]}" .venv/bin/python -B scripts/test_rust_retry_authority.py "$RC" --dist "$DIST" --extended
"${runner[@]}" .venv/bin/python -B scripts/test_rust_extended_window.py --dist "$DIST" &
ref_pid=$!
"${runner[@]}" .venv/bin/python -B scripts/test_rust_extended_window.py "$RC" --candidate-only --dist "$DIST" &
rust_pid=$!
wait "$ref_pid"
wait "$rust_pid"
bash scripts/test-rust-native-clients.sh "$RC"
```

下列已登记差异逐条独立运行并核对退出码，避免首个拒绝掩盖后续结果。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B scripts/test-rust-server.py "$RC" --browser --native --proxies
bash scripts/test-rust-native.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case keepalive
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case layouts
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

## 隔离回退

用 [P1 候选](backend-p1.md) `56f4fb5` 新建一次性 Rust 安装，确认个人库版本为 0。停服并保存整个私有目录。P2 只对副本运行检查，版本不变。正常启动该副本后个人库升级至 1。P1 对版本 1 的只读检查拒绝并且目录摘要不变。另复制原始备份后用 P1 启动，通过首页、登录页、中央库、安装身份及完整性核对。P2 开发构建和 Linux 单文件均已验证。只退程序会遗留不兼容的个人库，回退时要将备份还原到独立目录并配套使用旧程序。

将 `P1` 指向 P1 单文件，沿用上面的 `RC`、`DIST` 和 `runner`。以下命令自建测试状态，不传入已有库。

```bash
PYTHONPATH=backend:tests:scripts "${runner[@]}" .venv/bin/python -B - "$P1" "$RC" "$DIST" <<'PY'
from contextlib import closing
from pathlib import Path
from shutil import copytree
import sqlite3, sys, tempfile
from rust_cli import free_port, start
from rust_diff import check, private_environment, db_snapshot
from test_rust_installed import DB, MATERIAL, first_run, entries, snapshot, inspect, restart, rejected

old, current, dist = (Path(p).resolve(strict=True) for p in sys.argv[1:])
def version(state):
    personal = state / (DB + ".personal.sqlite3")
    with closing(sqlite3.connect(personal.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "personal integrity")
        return db.execute("PRAGMA user_version").fetchone()[0]

with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
    root = Path(tmp)
    port = free_port()
    backup, config = first_run(old, root, port)
    with start(old, config) as password:
        check(bool(password), "bootstrap")
        index = entries(backup, port, (dist / "index.html").read_bytes())
    baseline = db_snapshot(backup / DB)
    check(version(backup) == 0, "old schema")
    saved = snapshot(backup)
    upgraded = copytree(backup, root / "test-upgrade")
    inspect(current, upgraded)
    check(version(upgraded) == 0, "check upgraded personal DB")
    restart(current, upgraded, port, index)
    check(version(upgraded) == 1, "new schema")
    before = snapshot(upgraded)
    rejected(old, "--check", "--data-dir", upgraded)
    check(snapshot(upgraded) == before, "old check touched new state")
    restore = copytree(backup, root / "rollback")
    restart(old, restore, port, index)
    check(version(restore) == 0 and snapshot(backup) == saved, "backup changed")
    for state in (upgraded, restore):
        check(db_snapshot(state / DB) == baseline, "central DB changed")
        after = snapshot(state)
        check(all(after[k][-1] == saved[k][-1] for k in MATERIAL), "installation identity changed")
    print("PASS P1 v0 / P2 v1 / reject old check / restored P1 v0, same central state and HTTPS pages")
PY
```
