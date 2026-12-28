# P1 SSH 环境、凭据、连接与原生账号隔离验收

2026-12-28，Linux x64。主线产品 `ee625a36`，清单 `96bfb982`，Rust 起点 `e568f091`。记录见[本阶段最后一批](backend.md#p1-11)、[逐项台账](backend.jsonl)和[P0 验收](backend-p0.md)。

## 范围和结论

- P1 共 136 项，133 项已实现，3 项仍部分实现。P0 和 P1 累计复核 290 项，其中 271 项已实现，19 项部分实现。登记的 173 条 P1 交互用于关联场景，未将静态映射算成浏览器实测。
- 从 `56f4fb53852bffb017ac743ac28c5cbf0acc288c` 在断网容器构建 Linux x64 试用程序 0.0.4，SHA-256 为 `7766a4de82eeaeb61d9ffd78851d0b85e7c23c1ff11f9840bcb6fa14252023a0`。后续 `e357d3b` 和 `6168f05` 仅改本分支的验证脚本。两端原版 Web 0.0.5 的入口文件 SHA-256 均为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。
- 两端独立私有状态、合成身份及 SSH 目标，工作台通过 HTTPS 和设备认证 WSS 验证。人工登记审批的 Python 参考由主线 FastAPI 进程内处理。首次统计时 H034、H035、H046 归属不明，调整为只识别主线工厂创建的 ASGI 实例，重新采集三组。浏览器及原始通道另行断言。
- 94 组脚本逐组通过，候选摘要在采集前后和汇总时复核。P1 的 25 个 HTTP 操作均有两端 2xx 非占位响应通过状态和模型检查。P0 复验为 43/45，H054 的批次查询和 H101 的工程上传仍为 Rust 占位，留给 P3。模型通过只证明所测响应符合契约。
- F05-033 仍缺 Windows 宿主 ACL、主机身份、启动用户及 SID 实测。F07-043 待 P2、P4 验证会话清理和计划持久化的排空。F08-021 的主副通道已分离，后续有原生最低版本要求的写操作还需验证版本不明时的拒绝。

## 连接与恢复

[容量](../../scripts/test_rust_connection_capacity.py)包含验证中名额。127 个在线目标加一个登记中的目标占满后，新增登记及连接均被拒绝，未额外拨号。SSH 身份、公钥、审批绑定、凭据版本、所有者和原生账号均参与复核。主动断开跨登录保留，普通读取不发起 SSH。凭据轮换只在候选验证及提交全部成功后替换原凭据。

[默认恢复](../../scripts/test_rust_recovery_schedule.py)以断线为零点，Python 为 3.05、5.04、15.03、30.03、60.03 秒，Rust 为 3.03、5.08、15.13、30.06、60.03 秒。中途短暂上线沿用原轮预算，连续稳定 30 秒后再断可开启新一轮。普通验证与自动恢复分别受每目标五分钟四次和五次限制。

[显式扩展恢复](../../scripts/test_rust_extended_window.py)以首次实际准入为零点，连续触发七次故障。每次核对相同故障代次、唯一操作、入库期限和实际认证次数。无预置历史、时钟调整或缩短等待。

| 后端 | 第一次 | 第二次 | 第三次 | 第四次 | 第五次 | 第六次 | 第七次 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Python，秒 | 0 | 2.09 | 12.17 | 27.30 | 57.44 | 300.03 | 605.45 |
| Rust，秒 | 0 | 2.23 | 12.46 | 27.72 | 58.01 | 300.02 | 607.86 |

另在[持久化专项](../../scripts/test_rust_durable_recovery.py)中预置步骤和历史，核验 120 秒及后续 300 秒各加 0 至 10 秒抖动、限流取较晚期限及未准入推迟 30 秒。预置测试不充当实际耗时。服务重启复用原操作和期限，无有效登录暂停，凭据变更或撤权终止。单次启动占用在固定命令前持久登记，响应未知、快速再断和重启都不补发。稳定 31 秒后实际断线允许新一轮，稳定 36 秒后正常停服保留既有占用。

## 接口结果

省略 `/api/v2/` 前缀。状态按端去重，表中每行列出一个成功入口。Rust 额外 503 包括事务、审计写入和凭据切换的故障注入。每个请求的期望值由对应脚本独立断言。

| 编号 | 方法与路径 | Python | Rust | 复现入口 |
| --- | --- | --- | --- | --- |
| H017 | `GET approved-bindings` | 200 | 200 | [bindings](../../scripts/test_rust_bindings.py) |
| H020 | `POST auth/login` | 200, 401 | 200, 401 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H022 | `POST auth/password` | 200 | 200 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H030 | `POST enroll-ssh` | 201, 401, 403, 409, 422, 429, 503 | 201, 401, 403, 409, 422, 429, 503 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H031 | `POST enroll-windows-ssh` | 201, 403, 422 | 201, 403, 422 | [windows_fixture](../../scripts/test_rust_windows_fixture.py) |
| H032 | `GET enrollment-policy` | 200 | 200 | [bindings](../../scripts/test_rust_bindings.py) |
| H033 | `GET environment-requests` | 200 | 200 | [target_admission](../../scripts/test_rust_target_admission.py) |
| H034 | `POST environment-requests` | 200, 409, 422 | 200, 409, 422, 503 | [target_claim](../../scripts/test_rust_target_claim.py) |
| H035 | `DELETE environment-requests/{request_id}` | 200, 404 | 200, 404, 503 | [target_requests](../../scripts/test_rust_target_requests.py) |
| H044 | `POST ssh-host-check` | 200, 403 | 200, 403 | [first_use](../../scripts/test_rust_first_use.py) |
| H045 | `GET targets` | 200, 401, 403 | 200, 401, 403 | [account_transition](../../scripts/test_rust_account_transition.py) |
| H046 | `POST targets` | 200, 401, 404, 409, 422 | 200, 401, 404, 409, 422, 503 | [target_claim](../../scripts/test_rust_target_claim.py) |
| H047 | `DELETE targets/{target_id}` | 200, 404, 503 | 200, 404, 503 | [revocation](../../scripts/test_rust_revocation.py) |
| H048 | `GET targets/{target_id}` | 200, 404 | 200, 404 | [connection_retire](../../scripts/test_rust_connection_retire.py) |
| H049 | `PATCH targets/{target_id}` | 200, 404, 409, 422 | 200, 404, 409, 422, 503 | [online](../../scripts/test_rust_online.py) |
| H055 | `POST targets/{target_id}/connect` | 202, 404, 409, 422, 429, 503 | 202, 404, 409, 422, 429, 503 | [admission](../../scripts/test_rust_admission.py) |
| H056 | `GET targets/{target_id}/credentials` | 200, 404 | 200, 404 | [connection_reuse](../../scripts/test_rust_connection_reuse.py) |
| H057 | `POST targets/{target_id}/credentials` | 201, 404, 409, 422, 503 | 201, 404, 409, 422, 503 | [dedicated](../../scripts/test_rust_dedicated.py) |
| H058 | `DELETE targets/{target_id}/credentials/candidates/{candidate_id}` | 200, 404, 409 | 200, 404, 409, 503 | [rotation](../../scripts/test_rust_rotation.py) |
| H059 | `POST targets/{target_id}/credentials/rotate` | 200, 404, 409, 422, 503 | 200, 404, 409, 422, 503 | [rotation](../../scripts/test_rust_rotation.py) |
| H063 | `POST targets/{target_id}/disconnect` | 200, 404, 409 | 200, 404, 409 | [admission](../../scripts/test_rust_admission.py) |
| H075 | `POST targets/{target_id}/reconnect` | 202, 404, 409, 503 | 202, 404, 409, 503 | [connection_reuse](../../scripts/test_rust_connection_reuse.py) |
| H076 | `POST targets/{target_id}/recovery` | 200, 404, 409, 422 | 200, 404, 409, 422, 503 | [connection_retire](../../scripts/test_rust_connection_retire.py) |
| H077 | `DELETE targets/{target_id}/saved-password` | 200, 401, 404, 409, 422 | 200, 401, 404, 409, 422, 503 | [durable_recovery](../../scripts/test_rust_durable_recovery.py) |
| H079 | `GET targets/{target_id}/status` | 200, 401, 404 | 200, 401, 404 | [account_transition](../../scripts/test_rust_account_transition.py) |

## 回归与限制

- Rust 1.101.0 格式、Clippy 全目标禁警告、172 个单测、构建、schema 25、Ruff 及 20 个迁移工具测试通过。Python 发现 1,007 项，跳过 9 项，其余通过。恢复模块 14 项通过。
- 原版前端类型、构建、域测试 57 项、连接域 14 项、操作 58 项、工作台 397 项、浏览器、交互性能与延迟均通过。身份预算为 17 处、19 次调用或引用，协调器及固定性能夹具通过。并行首跑一次 Chromium 定向邀请停在页面准备，未定位原因，独立重跑整组角色、邀请、找回通过。重设专项按原 SSH 和主副 RPC 对象逐一核对存活集合，纠正旧测试把合法历史通道当作残留的判断。
- 原版 `test-rust-server.py` 在主机身份不符时预期 403，实际 409，专项已核对主线同样返回 409。原版 `test-rust-native.sh` 在 202 后立即读取交互得到 409 `TARGET_OFFLINE`。两项均保留失败。独立[双客户端](../../scripts/test_rust_native_clients.py)在断网容器用官方 CLI 0.180.0、合成提供方，等同一操作和代次上线，再验证同线程接入、交互重放、解决和取消同步、历史仅显式恢复、原终端继续使用，19 个 v2 操作通过。
- 关停时保留空闲 HTTPS，Python 在排空期间多一次认证，Rust 为零，单独比较退出 1。配对运行器退出 2，H016 完整外观 422，H114 匿名、单目标和跨目标排序 405。留给 P5。
- Windows x64 主程序与测试交叉编译并核对 PE。隔离验证固定代理、账号隔离、诊断、探测与一次启动。Apple Silicon 经 Zig 辅助编译主程序及测试，核对 Mach-O arm64 和最低 macOS 13。另以内部网络上的合成 macOS 目标核对预置公钥、两个账号、专有与原版登记路径、未知状态拒绝及仅确认缺失时启动。该扩展无 Python 对照。缺 Apple 官方 SDK 和两平台实机。

## 四并发短测

同 [P0 采样](backend-p0.md#四并发短测)，预热后每端每项 100 次。单位为毫秒，包含客户端和响应检查。此次与其他隔离测试并行运行，仅记录本次现象。

| 请求 | p50 | p95 | p99 | 最高 | 同期上游调用 |
| --- | ---: | ---: | ---: | ---: | --- |
| Python 待处理 | 78.443 | 85.375 | 88.979 | 91.252 | 无 |
| Rust 待处理 | 12.707 | 16.932 | 73.868 | 74.368 | 无 |
| Python 历史 | 89.709 | 105.373 | 109.381 | 109.846 | 25 次目录、25 次已加载清单 |
| Rust 历史 | 17.644 | 21.524 | 22.166 | 25.277 | 74 次目录、100 次原生账号 |

采样末子进程 RSS 分别为 Python 97,172 KiB、Rust 23,972 KiB，启动以来峰值为 160,168 和 79,236 KiB。Rust 仅合并同时在途的同页读取。P2 继续核对目录调用和授权时序。没有用短测推断生产吞吐或长稳。

## 复现与回退

用独立副本从候选提交执行 `bash scripts/container-build-rust.sh prepare` 和 `bash scripts/container-build-rust.sh build`。在 `6168f05` 的验证树将 `RC` 指向所得 Linux 单文件，`DIST` 指向同版原前端的独立构建目录。使用 Bash、Python 3.13 项目虚拟环境、Node 22、Playwright、Bubblewrap 和本地构建镜像。每次新建私有结果目录。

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
recovery_pause'
for t in $suites; do
  args=("$RC" --dist "$DIST")
  case "$t" in
    accounts|tickets) args=(--binary "$RC" --dist "$DIST") ;;
    audit|reads|startup) args=("$RC") ;;
    target_requests) args+=(--handoff) ;;
    target_policy) args+=(--claim) ;;
    rotation) args+=(--promote) ;;
    start_claim) args+=(--case guard --case restart --case stable) ;;
  esac
  env_args=("${runner[@]}")
  case "$t" in windows_fixture|first_use|self_socket) env_args=() ;; esac
  "${env_args[@]}" .venv/bin/python -B scripts/rust_matrix.py capture --output "$work/results/$t.json" \
    -- "scripts/test_rust_$t.py" "${args[@]}"
done
for phase in P0 P1; do
  .venv/bin/python -B scripts/rust_matrix.py report --phase "$phase" "$work"/results/*.json \
    --output "$work/$phase.json"
done
```

另行运行的专项使用同一候选。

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
"${runner[@]}" .venv/bin/python -B scripts/test_rust_extended_window.py "$RC" --dist "$DIST"
bash scripts/test-rust-native-clients.sh "$RC"
```

以下四项分别执行，按上文记录退出原因。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B scripts/test-rust-server.py "$RC" --browser --native --proxies
bash scripts/test-rust-native.sh "$RC"
"${runner[@]}" .venv/bin/python -B scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case keepalive
"${runner[@]}" .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

回退只需在另一独立副本使用 P0 候选 `7a58831` 或 P1-10 的 `f43040a`，重新建立私有状态。未变更原前端、Python 服务、原有脚本、统一清单、主线测试及 API 契约。未关联真实用户、共享后台或线上部署。
