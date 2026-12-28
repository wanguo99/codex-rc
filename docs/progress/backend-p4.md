# P4 内容、计划、目标、模型与账号隔离验收

2026-12-28，Linux x64。主线产品 `ee625a36`，统一清单 `96bfb982`。第 53～62 阶段按[原始清单](../product-inventory/gaps/P4.md)复核 524–670 共 147 项，关联 24 个 HTTP 操作和 894 个工作台交互。交互数为静态引用，浏览器和原生客户端单列证据。逐项依据见[追加台账](backend.jsonl)和[各轮记录](backend.md#p4-10)。

## 候选与边界

源码 `ef5b9f3b43a66e22c54dca319376a4c3a36aec9e`，共用离线容器在断网环境构建的 Linux 单文件 SHA-256 为 `1c7d08e865ddf5d3560e5cf590804090378e463785463a24949c79fbcf2cab35`。Rust 0.0.4，API 2，中央库 25，个人库 3，内嵌原版 Web 0.0.5。原版前端独立构建首页 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。Python 与 Rust 分别使用隔离账户、临时目录、独立证书和库、回环端口、合成 SSH 及模拟原生协议。部署预览未参与验收。

- 活动记录、阶段清单、方案终稿、模型和额度均按当前账号、连接和会话核对。接入时复核在途审批、目标及额度，迟到的读取不能覆盖新事件。计划工具配置只修改已确认的键，未知版本禁止写入，普通账号读取可用。
- 目标编辑与创建按版本和原生状态确认。明确启用长目标附件后验证真实上传，操作指纹覆盖长正文、空附件、删除空侧聊及会话设置的省略和显式空值。计划模式切换、重拟、创建并开始分别核对是否已有原生轮次。未收到明确结果的操作不得自动重发。
- 退订只影响当前 RC 的指定会话。目录反复消失和重现时继续限制冲突操作。原生确认卸载后，控制查询返回未加载，原会话须显式恢复。同一操作号由另一设备重查只恢复一次，未自动启动新任务。原版 Chromium 的选择保留及立即卸载专项通过。
- 历史、详情、图片和子会话分别检查读取错误。先前图片传输失败提示消息详情，现单独提示图片预览。独立历史通道超限映射 409，主通道 1009 按中断处理，与主线一致。释放中和 Windows 代理分类有模拟单测。
- 关停期间持有个人库锁，确认监听已关闭且进程仍在等待，解锁后两端均排空加密计划写入并释放连接。核实新的随机数、时间戳和解密内容。首次探针要求先断开 SSH，Python 会等待个人库排空而超时。改查监听关闭，保留退出后全通道关闭及写入断言。
- 断网临时容器运行 CLI 0.180.0 和合成模型，验证同线程双客户端提问、审批、重放、撤销、原生处理同步、一次启动与追加、工作台实时增量。释放 SSH 后原生客户端仍可读取。另测明确恢复前历史不加载，恢复后不启动任务。共 19 个 HTTP 操作通过响应模型。
- 扩展恢复的七次准入按原时钟验证。相对首次的第六、七次在 Python 为 300.02、607.70 秒，Rust 为 300.01、609.63 秒。撤权、人工断开、登录限流到期、审批认领和重试期间更换账号均通过。按用户要求暂缓长稳测试。

## 构建、基准与回退

Rust 格式、Clippy 严格检查、313 个测试及中央库导出核对通过。原版 Python 1,007 项中 998 项通过、9 项平台用例跳过。原版前端类型检查、构建、领域 57 项、运营 58 项、工作台 397 项、交互性能与延迟、浏览器回归通过。身份清单为 17 处 19 项，协调器 8 项及固定 Chromium 身份基准通过。另有 Rust 清单与采集工具等 20 项 Python 测试通过。

Windows x64 和 Apple Silicon 分别交叉构建主程序及测试文件，核对 PE32+ x86-64、Mach-O arm64。Apple 构建使用 Zig，缺官方 SDK 与 xcrun。合成 Windows 探针、诊断、受控启动、首次确认、网络收窄和 Mac 固定主机验证通过。两平台均缺原生实机运行证据。

从 P3 候选 `e9fd10f3` 初始化合成安装，复制完整状态。P4 只读检查不升级，启动将个人库由 2 升为 3。旧程序拒绝升级后的个人库，检查前后文件一致。恢复另一份升级前完整副本，旧程序正常启动。核验两套 HTTPS 页面、中央库快照、安装身份、个人库完整性和原备份。仅限 Rust 自有副本。离线导入合成 Python 副本留 P6。

## 保留的失败和复测

| 原始入口 | 实际结果 |
| --- | --- |
| rust_diff.py | 退出 2，双方 failures 为空。Rust H016 完整设置 422，H114 匿名、单目标和跨目标均为 405 |
| workspace_presence --case layouts | Python 通过，Rust 422，P5 接手 |
| test-rust-server.py --browser --native --proxies | 旧断言期待 403，实际 409，后续未执行 |
| test-rust-native.sh | 202 后立即读取 409 TARGET_OFFLINE。确认就绪后双客户端通过 |
| connection_stop --case keepalive | 多余认证断言失败。Python 多一次，Rust 零次。F07-043 保留部分实现，待复查删除后偏好清理 |
| input_browser | 并发轮中 Chromium 等待部署信息时关闭，原因未确定。相同二进制和原断言单独复测通过 |
| workspace_selection | 首轮及两次重试可见轮询超时。隔离诊断记录首个读取完成、一个流且未见范围不匹配，恢复可见后未发第二个请求。仅改写可见性属性时结果随时序变化。隐藏期间目录变更可令工作台等待前台核验，原探针未触发 visibilitychange。Rust 专项夹具补发双向切换事件，保留原时限、精确请求次数、取消与作用域断言。原版工作台未修改 |

## 同候选接口证据

共 162 组成功采集，双端均有非占位成功响应且通过模型检查的操作，P0 为 45/45、P1 为 25/25、P2 为 15/16、P3 为 26/26、P4 为 24/24。P2 仍缺 H114。另核 H054 合法批次 200、H101 工程上传 201。表中也列出拒绝及故障码，每行给出一个成功采集入口。不同故障场景下的状态码集合独立统计。

| 编号 | 方法与路径 | Python | Rust | 复现入口 |
| --- | --- | --- | --- | --- |
| H050 | `GET /api/v2/targets/{target_id}/account` | 200, 404 | 200, 404 | [capabilities](../../scripts/test_rust_capabilities.py) |
| H051 | `GET /api/v2/targets/{target_id}/account/usage` | 200, 404, 503 | 200, 404, 503 | [usage](../../scripts/test_rust_usage.py) |
| H064 | `GET /api/v2/targets/{target_id}/limits` | 200, 404 | 200, 404 | [usage](../../scripts/test_rust_usage.py) |
| H065 | `GET /api/v2/targets/{target_id}/models` | 200, 404, 409 | 200, 404, 409 | [models](../../scripts/test_rust_models.py) |
| H067 | `GET /api/v2/targets/{target_id}/operations` | 200, 404, 422 | 200, 404, 422 | [history](../../scripts/test_rust_history.py) |
| H068 | `GET /api/v2/targets/{target_id}/operations/{operation_id}` | 200, 404, 503 | 200, 404, 503 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H069 | `POST /api/v2/targets/{target_id}/operations/{operation_id}/review` | 200, 404, 409 | 200, 404, 409 | [admission](../../scripts/test_rust_admission.py) |
| H071 | `GET /api/v2/targets/{target_id}/plan-tool` | 200, 404, 409, 422, 503 | 200, 404, 409, 422, 503 | [capabilities](../../scripts/test_rust_capabilities.py) |
| H072 | `PATCH /api/v2/targets/{target_id}/plan-tool` | 200, 404, 409, 422 | 200, 404, 409, 422 | [capabilities](../../scripts/test_rust_capabilities.py) |
| H084 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript` | 200, 404, 409, 422, 503 | 200, 404, 409, 422, 503 | [task_progress](../../scripts/test_rust_task_progress.py) |
| H085 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/collaboration` | 200, 404, 409 | 200, 404, 409 | [adoption](../../scripts/test_rust_adoption.py) |
| H086 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/control` | 200, 404 | 200, 404 | [active_catalog](../../scripts/test_rust_active_catalog.py) |
| H088 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/details` | 200, 404, 409, 422 | 200, 404, 409, 422 | [adoption](../../scripts/test_rust_adoption.py) |
| H089 | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/goal` | 200, 401, 403, 404, 409, 422 | 200, 401, 403, 404, 409, 422 | [adoption](../../scripts/test_rust_adoption.py) |
| H094 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}` | 200, 403, 404, 409, 422, 503 | 200, 403, 404, 409, 422, 503 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H096 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/messages` | 200, 401, 403, 404, 409, 422, 429, 503 | 200, 401, 403, 404, 409, 422, 429, 503 | [admission](../../scripts/test_rust_admission.py) |
| H097 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/models` | 200, 404, 409 | 200, 404, 409 | [capabilities](../../scripts/test_rust_capabilities.py) |
| H098 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles` | 200, 404, 409 | 200, 404, 409 | [capabilities](../../scripts/test_rust_capabilities.py) |
| H099 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | 200, 404, 409, 422 | 200, 404, 409, 422 | [plan_release](../../scripts/test_rust_plan_release.py) |
| H100 | `POST /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | 200, 404, 409, 422 | 200, 404, 409, 422 | [plan_release](../../scripts/test_rust_plan_release.py) |
| H106 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 200, 404 | 200, 404 | [capabilities](../../scripts/test_rust_capabilities.py) |
| H107 | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 200, 403, 404, 409, 422 | 200, 403, 404, 409, 422 | [adoption](../../scripts/test_rust_adoption.py) |
| H108 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript` | 200, 401, 403, 404, 409, 503 | 200, 401, 403, 404, 409, 503 | [history_anchors](../../scripts/test_rust_history_anchors.py) |
| H109 | `GET /api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity` | 200, 404, 409 | 200, 404, 409 | [history_anchors](../../scripts/test_rust_history_anchors.py) |

## 复现

使用实现提交构建，再以夹具修订 `29481753` 验证同一二进制。原版测试、独立前端副本、跨平台工具链、原生客户端以及其他故障探针按 [P3 报告](backend-p3.md)运行。以下按顺序复现采集，可分进程并行。临时目录保留失败日志，复测写入新目录。回退使用前述 P3 候选与全新合成状态。

```bash
set -eu
umask 077
export PYTHONPATH=backend:tests:scripts
work=$(mktemp -d)
mkdir "$work/home"
runner=(bwrap --ro-bind / / --bind /tmp /tmp --bind "$work" "$work" --tmpfs /etc/ssh --dev /dev --proc /proc --setenv PLAYWRIGHT_BROWSERS_PATH "$HOME/.cache/ms-playwright" --setenv HOME "$work/home" --)
RC="$PWD/.local/artifacts/ef5b9f3b43a66e22c54dca319376a4c3a36aec9e/rust/codex-rc"
DIST="$PWD/frontend/dist"
mkdir "$work/results"
sha256sum "$RC"
suites=(
goal_start plan_release release_scan attachment_order capabilities usage
plan_tool task_progress goal_files goal_replace goal_usage plan_history
plan_review collaboration adoption first_mode release_check recovery_schedule
live_reconnect reading_position project_boundary dismissal_replay async_cards input_browser
workspace_presence recovery_browser history_cache models account_budgets login_guards
auth registration reset_races recovery_proofs tickets startup
http limits deployment installed assets diagnostics
notice shutdown lifecycle roles admin_cli audit
offboard accounts bindings revocation device_switch online
login reads shared_reads scopes visible admission
delivery write_queue final_guard write_phases control history
confirmation storage_faults receipt_races intent crash maintenance
late history_browser p0_routes read_samples connection_verify transport_start
credential_setup target_admission connection_capacity target_browser connection_status key_limits
target_requests catalog_probe native_identity account_transition vault target_sources
history_channel connection_retire connection_stop disconnect_browser saved manual_stop
target_policy connection_reuse approval_browser target_claim dedicated saved_selection
rotation target_enrollment restore_triggers reconnect_browser recovery_start recovery_policy
start_permission recovery_transaction retry_authority extended_recovery durable_recovery start_claim
windows_fixture first_use self_socket recovery_pause catalog_admission catalog_allowlist
catalog_blank catalog_attachment attachment_patches active_catalog scan_supervision catalog_pages
catalog_browser workspace_selection workspace_frames workspace_events live_scope serial_messages
live_shutdown search_bounds search_edges history_pages history_warm history_projection
item_detail history_anchors history_continuation history_overlay history_merge live_delta
history_prefetch history_reader live_projection live_negotiation live_predecessors history_pressure
history_deltas history_trim history_retry approval_recovery child_approvals directory_admission
management management49 media49 p3_writes pending_revisions preflight
)
for t in "${suites[@]}"; do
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
for phase in P0 P1 P2 P3 P4; do
  .venv/bin/python -B scripts/rust_matrix.py report --phase "$phase" "$work"/results/*.json --output "$work/$phase.json"
done
```

以下命令复用上面的临时环境和可执行文件。

```bash
PREVIOUS="$PWD/.local/artifacts/e9fd10f3413db908c831565a44fc52073d9e7a6c/rust/codex-rc"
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
    check(version(backup) == 2, "old schema")
    saved = snapshot(backup)
    upgraded = copytree(backup, root / "test-upgrade")
    inspect(current, upgraded)
    check(version(upgraded) == 2, "check upgraded personal DB")
    restart(current, upgraded, port, index)
    check(version(upgraded) == 3, "new schema")
    before = snapshot(upgraded)
    rejected(old, "--check", "--data-dir", upgraded)
    check(snapshot(upgraded) == before, "old check touched new state")
    restore = copytree(backup, root / "rollback")
    restart(old, restore, port, index)
    check(version(restore) == 2 and snapshot(backup) == saved, "backup changed")
    for state in (upgraded, restore):
        check(db_snapshot(state / DB) == baseline, "central DB changed")
        after = snapshot(state)
        check(all(after[k][-1] == saved[k][-1] for k in MATERIAL), "installation identity changed")
    print("PASS P3-06 v2 / P4-10 v3 / reject old check / restored P3-06 v2, same central state and HTTPS pages")
PY
```
