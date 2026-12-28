# P3 会话操作、文件、消息与人工响应隔离验收

2026-12-28，Linux x64。主线产品 `ee625a36`、统一清单 `96bfb982`、Rust 分支起点 `e568f091`。前序证据见 [P2 报告](backend-p2.md)。逐项范围和依赖见 [P3 清单](../product-inventory/gaps/P3.md)，本报告与[逐项台账](backend.jsonl)配套阅读。

## 验收范围

第 47～52 阶段依次处理第 401–523 项。123 个功能覆盖 26 个 HTTP 操作及 799 个工作台交互。工作台交互数来自清单关联，不能按浏览器独立用例数计算。

| 范围 | 功能数 | 本阶段主要验证 |
| --- | ---: | --- |
| F10 会话生命周期 | 27 | 创建、命名、归档与恢复、允许列表、批量回执、原生引用和删除诊断。永久删除仅限合成目标 |
| F11 文件与目录 | 22 | 目录签名与单级创建、工程上传的范围与原件、同名竞争、撤权、断流、超限改传与回执 |
| F12 消息发送 | 16 | 设备版本、发送、中断、串行排队、独立操作与故障后复核 |
| F13 附件与图片 | 14 | 部署限额、模型能力、图像重编码、文本附件与混合输入 |
| F15 人工响应 | 44 | 双设备重放和竞争、原生审批与结构化问题、异步答案及关闭、外部解决和结果未知 |

## 同一候选

从实现提交 `e9fd10f3413db908c831565a44fc52073d9e7a6c` 用共用镜像断网构建。Rust 0.0.4、API 2、中央库 25、个人库 2、内嵌 Web 0.0.5。原版前端在独立副本用锁定依赖构建。差异验证仅使用临时 Web 用户、凭据、目录、数据库、证书、回环端口及合成 SSH。预览服务未参与测试。

## 工程上传和待办重放

- [原版浏览器](../../scripts/rust_input_browser.mjs)在 Python 和 Rust 各自的真实 HTTPS、SFTP 测试环境下核对直接上传与附件改传。部署上限为 4,096 字节。超限改传可取消，没有上传请求。确认框显示目标、目录、文件名和超限原因。核对四个文件的实际内容和位置，原草稿、图片和文本附件保持不变，没有新增原生输入。4,097 字节经浏览器拦截，绕过预检直传返回 413。P0 的 F01-045 随本阶段复核。
- [回执异常](../../scripts/test_rust_input_browser.py)在服务端真实返回 201 后分别修改响应长度和丢弃回包。工作台两次均提示核对目录，没有显示成功或自动重发。H101 仅返回文件名和长度，没有用于业务对账的操作 ID。原交接记录中按 ID 查工程上传的要求已按当前接口更正。
- [服务端边界](../../scripts/test_rust_project_boundary.py)对 realpath 与 lstat 分别模拟权限拒绝、目录消失、SFTP 不支持和其他传输故障。两端都对外返回 403、409、409、503，两类 409 按文案区分，底层错误不回显。四种受保护路径段在真实存在的合成目录中均未打开文件。撤权中断时两端均未继续写入，Python 报 503，Rust 在写出前复核时明确报 403。Rust 对特长、层次过深及部分特殊字符路径沿用目录浏览限制。Windows 大小写比较只折叠 ASCII，原版使用 Unicode casefold，保留此边界。
- [重连专项](../../scripts/test_rust_dismissal_replay.py)让两个设备观察同一合成账号。关闭后同账号重新接入，先检查原生历史，再用新增的同组题确认实时回放已经到达。独占个人库使读取失败时题目可见，解除锁后再次接入才过滤。切换原生账号、保持同一连接代次但更改配置修订时，旧标记均不隐藏题目。表中只保留原记录。全程无原生回答、发消息或中断。

## 原生双客户端与关停

在断网、一次性配置容器中启动 CLI 0.180.0 和合成模型。[原生双客户端](../../scripts/test-rust-native-clients.sh)验证同线程提问与原生解决同步、审批、202 后等待可用代次、断开重连后重放和取消。核对一次启动、一次追加，接收并发事件与工作台 WSS 文本。释放 SSH 后原客户端仍能读取同一已加载线程。第二个独立场景验证未加载历史在明确恢复前保持静止，恢复不启动任务。19 个 v2 HTTP 操作通过模型检查。未使用真实用户会话或共享后台。

[延长恢复](../../scripts/test_rust_extended_window.py)按实际时钟分别验证两端的七次尝试。相对第一次的第六、七次准入，Python 为 300.02、609.29 秒，Rust 为 300.01、605.78 秒。另测授权变化、前台手动断开、登录限额过期和审批认领。服务退出时保留空闲 HTTPS 的原专项仍失败，Python 额外一次认证，Rust 无新增认证。F07-043 保留部分实现，计划写入与偏好清理待 P4、P5 联验。

## 构建及跨平台证据

- Linux 候选 SHA-256 为 `957c491715b395724f12e38bdc227469abbe4ffc6d503a4bf65826b70587fe8f`。共用断网构建镜像完成格式检查、严格 Clippy、296 项 Rust 测试和构建。schema、20 项迁移工具测试及本次专属 Python 脚本 Ruff 通过。
- 原版 Python 全套 1,007 项，998 通过，9 项 Windows 专项跳过。原版前端八项回归通过，含类型检查、构建、领域 57 项、操作 58 项、工作台领域 397 项、交互性能、延迟与浏览器套件。三项身份检查及保密题遮罩另测通过。两端提供的首页与原版构建 SHA-256 一致，为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。
- Rust 1.101.0 分别执行 `cargo build --locked --offline` 和 `cargo test --locked --offline --no-run`，指定 `--manifest-path rust/Cargo.toml` 与对应目标。MinGW GCC 14 POSIX 构建 `x86_64-pc-windows-gnu`，主程序与测试均核对 PE32+、x86-64。Zig 0.14.1 辅助链接 `aarch64-apple-darwin`，核对两份 Mach-O 的 arm64、无未解析符号标志及最低 macOS 13.0。Zig 包装器固定 aarch64-macos.13.0，去掉重复目标、版本和未使用的 iconv 链接参数。缺官方 Apple SDK，保留编译警告。两个平台都没有实机验收证据。
- 合成 SSH 专项核验 Windows 固定命令、八种诊断、缺少后台时一次启动、首次确认与重新加载，macOS 预置与专用路径、不同账号及一次启动。合成目标仅说明 Linux 上的接入行为。

## 首轮失败及复测

1. P0 的 [H054 夹具](../../scripts/test_rust_p0_routes.py)沿用了恢复操作的指纹填充归档批次和成员。Python 返回 200，Rust 重建整批意图后返回 404。修订夹具用原版 BatchBody 和 OperationJournal 分别生成批次、成员指纹，两端均返回 200，成员为 skipped，其他所有者和未知批次均为 404。另复现原损坏记录，Python 仍返回成员，Rust 仍拒绝。没有放宽服务端完整性校验。
2. [阅读位置](../../scripts/test_rust_reading_position.py)原夹具同时移除了历史和当前账号成员。Rust 首次读正文时收到 409。另六次观察到五次先收到移除后的目录核验，均返回 409，另一次读取先完成。修订夹具分开验证仅历史缺失时已授权读取不回查历史、真实撤出后完整复扫且正文和阅读标记均拒绝。两端均通过。上述两组测试修订为 `bf63be1c`，后端与候选提交相同。
3. 首轮并行的 recovery_browser 在 Python 组合找回时失败，roles 在 Rust 找回设置阶段失败，workspace_presence 在 Rust 浏览器登录时失败。三组在较低并发下使用相同程序与原断言通过。未取得首轮页面内部失败的直接原因，保留时序风险。

| 独立运行的原断言 | 本轮结果 |
| --- | --- |
| rust_diff.py | 退出 2，两侧 failures 为空。H016 完整设置 422，H114 匿名、单目标、跨目标均为 405。基础设置成功不能代替完整保存 |
| workspace_presence --case layouts | Python 通过，Rust 422。保留 H016 |
| test-rust-server.py --browser --native --proxies | 旧断言要求 403，实际 409，后续步骤未执行 |
| test-rust-native.sh | 202 后立即读取收到 409 TARGET_OFFLINE。上方双客户端按就绪状态接入通过 |
| connection_stop --case keepalive | 如前述，保留 F07-043 |

## 接口证据

按 [采集器](../../scripts/rust_matrix.py) 记录实际响应。只有两端成功且通过对应响应模型的非占位结果才算双端覆盖。表中状态码同时包含拒绝和异常，路径省略 `/api/v2/`。每行只列一个复现入口。浏览器、WebSocket 和原生客户端另计。

同一摘要汇总 146 组成功采集。P0 两端均覆盖 45/45，P1 为 25/25，P2 为 15/16，未覆盖 H114。P3 为 26/26。H054 合法批次查询为 200，H101 实际工程上传为 201。P3 的 123 项均已完成本轮隔离场景，P0 的 F01-045 同时补齐。累计 523 项已复核，504 项已实现，19 项部分实现。余下 419 项仍待进入实施。

| 编号 | 方法与路径 | Python | Rust | 复现入口 |
| --- | --- | --- | --- | --- |
| H028 | `GET deployment` | 200 | 200 | [deployment](../../scripts/test_rust_deployment.py) |
| H045 | `GET targets` | 200, 401, 403 | 200, 401, 403 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H053 | `POST targets/{target_id}/batch` | 200, 409, 422, 503 | 200, 404, 409, 422, 503 | [management49](../../scripts/test_rust_management49.py) |
| H054 | `GET targets/{target_id}/batches/{batch_id}` | 200, 404 | 200, 404 | [management49](../../scripts/test_rust_management49.py) |
| H060 | `GET targets/{target_id}/directories` | 200, 409 | 200, 409 | [directory_admission](../../scripts/test_rust_directory_admission.py) |
| H061 | `POST targets/{target_id}/directories` | 201, 409 | 201, 409, 422 | [directory_admission](../../scripts/test_rust_directory_admission.py) |
| H062 | `POST targets/{target_id}/directory-tree` | 200, 409, 422 | 200, 409, 422 | [directory_admission](../../scripts/test_rust_directory_admission.py) |
| H065 | `GET targets/{target_id}/models` | 200, 404, 409 | 200, 404, 409 | [models](../../scripts/test_rust_models.py) |
| H067 | `GET targets/{target_id}/operations` | 200, 404, 422 | 200, 404, 422 | [history](../../scripts/test_rust_history.py) |
| H068 | `GET targets/{target_id}/operations/{operation_id}` | 200, 404, 503 | 200, 404, 503 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H070 | `GET targets/{target_id}/pending` | 200, 404 | 200, 404 | [attachment_order](../../scripts/test_rust_attachment_order.py) |
| H081 | `POST targets/{target_id}/threads` | 200, 401, 403, 404, 409, 422 | 200, 401, 403, 404, 409, 422 | [admission](../../scripts/test_rust_admission.py) |
| H082 | `DELETE targets/{target_id}/threads/{thread_id}` | 200, 422 | 200, 422 | [management](../../scripts/test_rust_management.py) |
| H083 | `POST targets/{target_id}/threads/{thread_id}/archive` | 200, 409, 422 | 200, 409, 422 | [preflight](../../scripts/test_rust_preflight.py) |
| H086 | `GET targets/{target_id}/threads/{thread_id}/control` | 200, 404 | 200, 404 | [active_catalog](../../scripts/test_rust_active_catalog.py) |
| H087 | `GET targets/{target_id}/threads/{thread_id}/delete-diagnostics` | 200 | 200 | [management](../../scripts/test_rust_management.py) |
| H091 | `GET targets/{target_id}/threads/{thread_id}/interactions` | 200, 404 | 200, 503 | [approval_recovery](../../scripts/test_rust_approval_recovery.py) |
| H092 | `POST targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses` | 200, 401, 409, 422 | 200, 401, 409, 422 | [async_cards](../../scripts/test_rust_async_cards.py) |
| H093 | `POST targets/{target_id}/threads/{thread_id}/interrupt` | 200, 422 | 200, 422 | [p3_writes](../../scripts/test_rust_p3_writes.py) |
| H094 | `GET targets/{target_id}/threads/{thread_id}/items/{item_id}` | 200, 403, 404, 409, 422, 503 | 200, 403, 404, 409, 422, 503 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H096 | `POST targets/{target_id}/threads/{thread_id}/messages` | 200, 401, 403, 404, 409, 422, 429, 503 | 200, 401, 403, 404, 409, 422, 429, 503 | [admission](../../scripts/test_rust_admission.py) |
| H101 | `POST targets/{target_id}/threads/{thread_id}/project-files` | 201, 400, 401, 403, 409, 413, 422, 429, 503 | 201, 400, 401, 403, 409, 413, 422, 429, 503 | [project_boundary](../../scripts/test_rust_project_boundary.py) |
| H104 | `POST targets/{target_id}/threads/{thread_id}/rename` | 200, 409, 422 | 200, 409, 422 | [models](../../scripts/test_rust_models.py) |
| H105 | `POST targets/{target_id}/threads/{thread_id}/resume` | 200, 401, 403, 404, 409, 422, 503 | 200, 401, 403, 404, 409, 422, 503 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H107 | `PATCH targets/{target_id}/threads/{thread_id}/settings` | 200, 403, 404, 409, 422 | 200, 403, 404, 409, 422 | [models](../../scripts/test_rust_models.py) |
| H110 | `POST targets/{target_id}/threads/{thread_id}/unarchive` | 200, 422 | 200, 422 | [management49](../../scripts/test_rust_management49.py) |

## 隔离复现

单文件使用 [共用镜像](../rust-rc-server.md#共用离线构建镜像) 在提交 `e9fd10f3` 的干净副本断网构建。验证脚本使用修订夹具的提交 `bf63be1c`。使用项目 Python 3.13 虚拟环境、Node 22 及已安装锁定依赖和 Playwright Chromium 的独立验证副本。生产状态、预览目录和真实 SSH 目标不参与验证。复现时将 RC 指向同一单文件的绝对路径，DIST 指向原版前端独立构建目录。所有环境变量和文件均限测试副本。

```bash
bash scripts/container-build-rust.sh build
RC="$PWD/.local/artifacts/$(git rev-parse HEAD)/rust/codex-rc"
sha256sum "$RC"
cargo fmt --manifest-path rust/Cargo.toml --check
cargo clippy --manifest-path rust/Cargo.toml --locked --all-targets -- -D warnings
cargo test --manifest-path rust/Cargo.toml --locked
PYTHONPATH=backend .venv/bin/python -B scripts/export-rust-schema.py --check
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest discover -s tests -v
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest scripts.test_rust_inventory scripts.test_rust_diff scripts.test_rust_matrix
for target in typecheck test:domain build test:interaction-performance test:interaction-latency \
  test:operations test:workspace:domains test:browser test:auth-inventory test:auth-coordinator test:auth-baseline; do
  npm --prefix frontend run "$target" || exit 1
done
node scripts/rust_secret_browser.mjs
DIST="$PWD/frontend/dist"
```

按组独立采集。以下按串行方式列出参数。并行时每组使用单独的临时 HOME，失败重采用新目录，保留首轮结果。汇总每组只使用一份成功采集，禁止混用不同程序摘要。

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
history_trim history_retry live_reconnect
approval_recovery async_cards child_approvals directory_admission
management management49 media49 models p3_writes pending_revisions
preflight dismissal_replay'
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
for phase in P0 P1 P2 P3; do
  .venv/bin/python -B scripts/rust_matrix.py report --phase "$phase" "$work"/results/*.json \
    --output "$work/$phase.json"
done
```

扩展恢复使用两个独立进程的实际时钟。以下专项复用上述变量，Docker 仅运行一次性网络隔离夹具。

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

下列已登记差异分别运行并保留原始退出码。

```bash
"${runner[@]}" .venv/bin/python -B scripts/test-rust-server.py "$RC" --browser --native --proxies
bash scripts/test-rust-native.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case keepalive
"${runner[@]}" .venv/bin/python -B scripts/test_rust_workspace_presence.py "$RC" --dist "$DIST" --case layouts
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```


## 隔离回退

[P3-04](backend.md#p3-04) 与 P3-06 分别使用个人库 1 与 2。对合成旧安装保留完整快照，先在副本运行只读核验，确认没有升级。新程序启动后核验升级结果，旧程序拒绝新版库且未改动文件。另复制升级前完整状态，配套旧程序启动。首页、登录页、中央库、安装身份、个人库完整性和原始备份均通过核对。此项未导入 Python 数据，显式离线导入留 P6。

```bash
# PREVIOUS 指向 5385d29f 的 Linux 单文件，沿用上面的 RC、DIST 与 runner
PYTHONPATH=backend:tests:scripts "${runner[@]}" .venv/bin/python -B - "$PREVIOUS" "$RC" "$DIST" <<'PY'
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
    check(version(backup) == 1, "old schema")
    saved = snapshot(backup)
    upgraded = copytree(backup, root / "test-upgrade")
    inspect(current, upgraded)
    check(version(upgraded) == 1, "check upgraded personal DB")
    restart(current, upgraded, port, index)
    check(version(upgraded) == 2, "new schema")
    before = snapshot(upgraded)
    rejected(old, "--check", "--data-dir", upgraded)
    check(snapshot(upgraded) == before, "old check touched new state")
    restore = copytree(backup, root / "rollback")
    restart(old, restore, port, index)
    check(version(restore) == 1 and snapshot(backup) == saved, "backup changed")
    for state in (upgraded, restore):
        check(db_snapshot(state / DB) == baseline, "central DB changed")
        after = snapshot(state)
        check(all(after[k][-1] == saved[k][-1] for k in MATERIAL), "installation identity changed")
    print("PASS P3-04 v1 / P3-06 v2 / reject old check / restored P3-04 v1, same central state and HTTPS pages")
PY
```
