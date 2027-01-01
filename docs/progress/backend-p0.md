# P0 隔离验收与差异报告

2026-12-28，Linux x64。原版 Web 0.0.5，Rust 试用程序 0.0.4。主线产品 `ee625a36`、统一清单 `96bfb982`，Rust 起点 `e568f091`。阶段记录和未完成项见[后端进度](backend.md#p0-08)及[逐项台账](backend.jsonl)。

## 候选与范围

- Linux 断网构建来自 `7a5883186d76b87369758ba1c37310e7c9789ca9`，SHA-256 为 `e91773cb147c6b97646648eaf81b59b8f70dfcc1719bd443d50b9b2177f6ff50`。专用补测脚本来自 `9ded926`、`472aebc` 和 `73f994a`，三次提交未修改候选源码。
- 两端使用同一份工作台，入口 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。隔离的 HTTPS、私有空库、临时设备、合成 SSH 与原生协议夹具互相独立。官方 CLI 双客户端只用断网容器和合成模型。
- P0 关联 154 个功能、45 个 HTTP 操作、两组页面资源及 402 条交互。52 组专项执行完成。下表仅计入有明确后端标识且由 [rust_contract](../../scripts/rust_contract.py) 观察到的响应。原始套接字、浏览器和未识别启动器单列。每个脚本的可执行文件在运行前后及合并时核对摘要。失败脚本不会产生通过文件。
- 表内 42 个操作在双端均有非占位的 2xx 响应通过主线状态和响应模型校验。另有 H031 在独立容器内通过成功模型校验，合计 43 项。一个操作的多条状态来自不同用例。返回模型正确不代表所有业务分支已完成。每行链接给出一个复现入口。完整运行器会列出所有命中的脚本与功能关联。
- P01、P02 两组由 [assets](../../scripts/test_rust_assets.py) 做 312 项成对 HTTPS 检查，并在原版 Chromium 验证资源更新、Service Worker和离线登录页。直接请求压缩副本的拒绝边界独立检查。

## 接口结果

下列路径统一省略 `/api/v2/` 前缀。占位响应由 `X-RC-Stub` 区分。两列各自为观察到的状态集合，专项中按请求独立断言。

| 编号 | 方法与路径 | Python | Rust | 复现入口 |
| --- | --- | --- | --- | --- |
| H001 | `GET admin/account-tickets` | 200, 403 | 200, 403 | [accounts](../../scripts/test_rust_accounts.py) |
| H002 | `POST admin/account-tickets` | 201, 409, 422 | 201, 409, 422 | [accounts](../../scripts/test_rust_accounts.py) |
| H003 | `DELETE admin/account-tickets/{ticket_id}` | 200, 404 | 200, 404 | [accounts](../../scripts/test_rust_accounts.py) |
| H004 | `GET admin/open-invitations` | 200, 403 | 200, 403 | [accounts](../../scripts/test_rust_accounts.py) |
| H005 | `POST admin/open-invitations` | 201, 409, 422 | 201, 409, 422 | [accounts](../../scripts/test_rust_accounts.py) |
| H008 | `GET admin/users` | 200, 401, 403 | 200, 401, 403 | [accounts](../../scripts/test_rust_accounts.py) |
| H009 | `POST admin/users` | 201, 403, 409, 422, 503 | 201, 403, 409, 422, 503 | [accounts](../../scripts/test_rust_accounts.py) |
| H010 | `POST admin/users/generated` | 201, 409, 422 | 201, 409, 422 | [lifecycle](../../scripts/test_rust_lifecycle.py) |
| H011 | `PATCH admin/users/{user_id}` | 200, 409, 503 | 200, 409, 503 | [accounts](../../scripts/test_rust_accounts.py) |
| H012 | `POST admin/users/{user_id}/offboard` | 200, 403, 409, 503 | 200, 403, 409, 503 | [lifecycle](../../scripts/test_rust_lifecycle.py) |
| H013 | `PATCH admin/users/{user_id}/role` | 200, 403, 404, 409, 422 | 200, 403, 404, 409, 422 | [lifecycle](../../scripts/test_rust_lifecycle.py) |
| H014 | `POST admin/users/{user_id}/temporary-password` | 200, 404, 409, 422 | 200, 404, 409, 422 | [lifecycle](../../scripts/test_rust_lifecycle.py) |
| H018 | `POST auth/account-tickets/consume` | 200, 403, 409, 422, 503 | 200, 403, 409, 422, 503 | [tickets](../../scripts/test_rust_tickets.py) |
| H019 | `POST auth/confirm` | 200 | 200 | [scopes](../../scripts/test_rust_scopes.py) |
| H020 | `POST auth/login` | 200, 401 | 200, 401 | [accounts](../../scripts/test_rust_accounts.py) |
| H021 | `POST auth/logout` | 200 | 200 | [device_switch](../../scripts/test_rust_device_switch.py) |
| H022 | `POST auth/password` | 200 | 200 | [accounts](../../scripts/test_rust_accounts.py) |
| H023 | `POST auth/recover` | 200, 403, 422, 429, 503 | 200, 403, 422, 429, 503 | [recovery_proofs](../../scripts/test_rust_recovery_proofs.py) |
| H024 | `GET auth/recovery-settings` | 200, 401 | 200, 401 | [recovery_proofs](../../scripts/test_rust_recovery_proofs.py) |
| H025 | `POST auth/recovery-settings` | 200, 422, 503 | 200, 422, 503 | [offboard](../../scripts/test_rust_offboard.py) |
| H026 | `POST auth/register` | 201, 403, 404, 409, 422, 429, 503 | 201, 403, 404, 409, 422, 429, 503 | [recovery_proofs](../../scripts/test_rust_recovery_proofs.py) |
| H027 | `GET auth/session` | 200, 401 | 200, 401 | [account_budgets](../../scripts/test_rust_account_budgets.py) |
| H028 | `GET deployment` | 200 | 200 | [deployment](../../scripts/test_rust_deployment.py) |
| H029 | `GET diagnostics` | 200, 401 | 200, 401 | [diagnostics](../../scripts/test_rust_diagnostics.py) |
| H030 | `POST enroll-ssh` | 201, 403, 409 | 201, 403, 409 | [accounts](../../scripts/test_rust_accounts.py) |
| H031 | `POST enroll-windows-ssh` | 403 | 403 | [p0_routes](../../scripts/test_rust_p0_routes.py) |
| H045 | `GET targets` | 200, 401, 403 | 200, 401, 403 | [accounts](../../scripts/test_rust_accounts.py) |
| H047 | `DELETE targets/{target_id}` | 200, 503 | 200, 503 | [revocation](../../scripts/test_rust_revocation.py) |
| H048 | `GET targets/{target_id}` | 200, 404 | 200, 404 | [visible](../../scripts/test_rust_visible.py) |
| H052 | `GET targets/{target_id}/active-threads` | 200 | 200 | [control](../../scripts/test_rust_control.py) |
| H054 | `GET targets/{target_id}/batches/{batch_id}` | 200, 404 | 404, 422 占位 | [p0_routes](../../scripts/test_rust_p0_routes.py) |
| H066 | `GET targets/{target_id}/operation-history` | 200, 404, 409, 422 | 200, 404, 409, 422 | [history](../../scripts/test_rust_history.py) |
| H067 | `GET targets/{target_id}/operations` | 200, 404, 422 | 200, 404, 422 | [history](../../scripts/test_rust_history.py) |
| H068 | `GET targets/{target_id}/operations/{operation_id}` | 200, 404, 503 | 200, 404, 503 | [admission](../../scripts/test_rust_admission.py) |
| H069 | `POST targets/{target_id}/operations/{operation_id}/review` | 200, 404, 409 | 200, 404, 409 | [admission](../../scripts/test_rust_admission.py) |
| H070 | `GET targets/{target_id}/pending` | 200, 404 | 200, 404 | [p0_routes](../../scripts/test_rust_p0_routes.py) |
| H079 | `GET targets/{target_id}/status` | 200, 401, 404 | 200, 401, 404 | [bindings](../../scripts/test_rust_bindings.py) |
| H080 | `GET targets/{target_id}/threads` | 200, 401, 404, 409, 503 | 200, 401, 404, 409, 503 | [bindings](../../scripts/test_rust_bindings.py) |
| H086 | `GET targets/{target_id}/threads/{thread_id}/control` | 200 | 200 | [control](../../scripts/test_rust_control.py) |
| H096 | `POST targets/{target_id}/threads/{thread_id}/messages` | 200, 401, 403, 404, 409, 422, 429, 503 | 200, 401, 403, 404, 409, 422 占位, 422, 429, 503 | [admission](../../scripts/test_rust_admission.py) |
| H101 | `POST targets/{target_id}/threads/{thread_id}/project-files` | 201, 401, 409, 413 | 401, 413, 422 占位 | [project_boundary](../../scripts/test_rust_project_boundary.py) |
| H108 | `GET targets/{target_id}/threads/{thread_id}/transcript` | 200, 401, 403, 404, 409, 503 | 200, 401, 403, 404, 409, 503 | [online](../../scripts/test_rust_online.py) |
| H111 | `GET threads` | 200, 401, 403, 422 | 200, 401, 403, 422 占位, 422 | [online](../../scripts/test_rust_online.py) |
| H112 | `GET workspaces` | 200, 401, 403 | 200, 401, 403 | [scopes](../../scripts/test_rust_scopes.py) |
| H113 | `GET workspaces/{workspace_id}/members` | 200, 401, 403, 404 | 200, 401, 403, 404 | [scopes](../../scripts/test_rust_scopes.py) |

### 差异与后续联验

- H031 仅配置 Linux 公钥时，两端均在 SSH 认证前拒绝 Windows 登记。[双容器专项](../../scripts/test_rust_windows_fixture.py)另以临时内部网络、原版 Python 服务和相同 Linux 候选连接合成 Windows 代理。两个所有者各获 201，重复登记 409、自选路径 422、跨所有者 404、Linux 误用 Windows 公钥 403。各端通过 12 个成功模型，凭据、偏好、连接代次及断开互相隔离。未发布端口、未执行目标命令。该证据不覆盖 Windows 实机或后台启动故障。
- H054 合成一条跳过的批次成员。外部账号两端都收到 404。所有者在 Python 可读，Rust 明确返回 422，未执行归档或修改回执。F23-058 批次查询随业务入口复验。
- H101 超限均为 413，等额错误设备均为 401。有效连接 4,096 字节在 Python 返回 201，SFTP 合成目录的文件内容、私有权限、同名拒绝与临时文件清理均通过。Rust 仍拒绝投递且未产生文件。容量内过时代次 Python 返回 409，Rust 仍在投递前返回占位 422。H096 的普通文本可发送，附件留 P3。H111 的普通聚合读取通过，归档参数留 P2。
- 114 个 HTTP 操作逐个用匿名请求探测，P0 中 H002、H009、H010、H011、H013、H014、H019、H022、H025、H030、H031 的空请求在主线会先校验参数，Rust 先要求登录。这些路径均未进入未授权业务。原版冒烟在 H018 空对象处要求 401，实测两个后端均为 422，中止以后的步骤没有计入该套件的通过数。另跑同服务账号边界，默认拒绝、指定所有者及其他管理员隔离均通过。
- 原版设置整笔提交 H016 在 Rust 返回 422，H114 排序返回 405，独立差异运行器退出 2，留 P5。显式连接的 202 与终态响应时序留 P1。预验向已加载会话请求恢复时 Python 可确认，Rust 对已接入会话拒绝重复恢复，留 P2 核对。H070 正式夹具从未加载状态显式恢复后读取待交互。
- 附带的交互映射是清单关联。主线档案中 400 条标为已验证，2 条部分验证。本次未将 402 条映射换算为 402 个真实双端 UI 场景。W03-004 以[模拟省略自助能力](../../scripts/rust_recovery_browser.mjs)验证管理员入口。W21-008 在[原版浏览器](../../scripts/rust_history_browser.mjs)暂缓真实历史响应，模态框下用 DOM 激活另一行的原选择处理器，两端均销毁面板、中止旧请求并保留原回执。没有模拟物理点击穿透模态框。

## 原版与平台检查

- Python 基准在临时目录运行主线 `unittest discover -s tests -v`。1,007 项中 998 项通过，7 项 NTFS 与 2 项 Winsock 跳过。
- 工作台类型检查、生产构建、完整 Chromium 浏览器流程、领域 57 项、操作 58 项、工作台分域 397 项、会话列表 69 项、保留资源 8 项、夹具 3 项及无障碍脚本通过。无障碍结果保留自动工具无法判定的颜色对比和名称检查，未作人工全覆盖结论。交互性能、延迟、身份调用清点、协调器 8 项及固定启动基线通过，身份清点为 17 处共 19 个引用。
- Rust 格式、Clippy、116 项单测、空库 schema 25 及 18 项清单、差异与矩阵工具测试通过。Windows x64 与 Apple Silicon 的交叉检查和链接含测试程序，Apple 采用 Zig 补充链接。缺官方 Apple SDK 和两平台原生实机。
- 按 `ee625a36` 复核原版前端、Python 后端、主线测试、OpenAPI、事件及生成类型，按 `96bfb982` 复核清单，按 `e568f091` 复核原有脚本，均无改动。

## 可靠性与预算

同一凭据两个不同新密码并发提交只得到一次 200 和一次 403，一条成功审计。重新加盐的同值密码或答案、审计故障、数据库锁超时及重放均不留下额外提交。两台设备失效，原有工作台以 1008 关闭、重连 403，另一所有者的 SSH 存活。用户需重新登录并重设找回方式。注册和找回分别等待 61 秒复验窗口。

读满后 Rust 等候 1.507 秒拒绝额外原生读取，快照独立可用。写入锁下 16 个等待和 1 个拒绝，首次超时 Python 1.516 秒、Rust 1.528 秒，读与工作台仍在 0.235 秒内响应。授权竞争、取消、进程中断、数据库故障与重启核验没有重复投递。关停中一次写入跨重启只确认一次。断网 CLI 0.180.0 双客户端实测运行中接入、请求重放、解决同步、手动恢复与正文增量，18 个 HTTP 操作通过模型校验。

### 四并发短测

同一设备、连接和空活跃目录，包含一条未加载历史。工作台 WSS 心跳后等待首次扫描完成，预热一次再分 25 组并发读取。计时含 HTTPS 客户端及响应检查。数值为毫秒，分位数取向上取整秩。不同进程先后运行，不用于推断生产吞吐或长稳结论。

| 后端与请求 | 样本 | p50 | p95 | p99 | 最高 | 同期上游调用 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Python 待处理 | 100 | 78.605 | 89.753 | 91.327 | 91.662 | 无 |
| Rust 待处理 | 100 | 11.673 | 17.421 | 65.952 | 67.677 | 无 |
| Python 历史 | 100 | 46.998 | 91.393 | 100.031 | 103.185 | 25 次目录，25 次已加载清单 |
| Rust 历史 | 100 | 17.108 | 21.674 | 23.337 | 24.949 | 63 次目录，100 次原生账号 |

Rust 逐次检查原生账号，仅合并正在执行的相同读取。无阻塞的短任务可能在其他读者加入前结束。[受控并发专项](../../scripts/test_rust_shared_reads.py)另行阻塞上游，确认同页两设备共享、跨页分开和最后读者取消。P1、P2 继续对照上游次数，不能跳过账号核验。两端均未唤醒历史、启动任务或答复请求。采样结束子进程 RSS 分别为 Python 97,184 KiB、Rust 23,064 KiB。进程从启动以来的峰值分别为 157,460 和 78,688 KiB，包含口令计算。

## 复现与回退

在独立副本从候选提交断网构建，保留候选文件和同一份前端产物。用测试提交 `73f994a` 的测试树运行下列脚本。`RC` 指向上述候选，`DIST` 指向原版 `frontend/dist`。需要 Node、项目 Python 虚拟环境、Playwright 与本地构建镜像。结果路径为本次新建的私有临时目录。

```bash
set -eu
export PYTHONPATH=backend:tests
report_dir=$(mktemp -d)
suites='account_budgets accounts admin_cli admission assets audit auth bindings
confirmation control crash delivery deployment device_switch diagnostics final_guard
history history_browser http input_browser installed intent late lifecycle
limits login login_guards maintenance notice offboard online p0_routes project_boundary
read_samples reads receipt_races recovery_browser recovery_proofs registration reset_races revocation
roles scopes shared_reads shutdown startup storage_faults tickets visible
windows_fixture write_phases write_queue'
for t in $suites; do
  case "$t" in
    accounts|tickets) set -- --binary "$RC" --dist "$DIST" ;;
    audit|reads|startup) set -- "$RC" ;;
    *) set -- "$RC" --dist "$DIST" ;;
  esac
  .venv/bin/python -B scripts/rust_matrix.py capture --output "$report_dir/$t.json" \
    -- "scripts/test_rust_$t.py" "$@"
done
.venv/bin/python -B scripts/rust_matrix.py report "$report_dir"/*.json --output "$report_dir/coverage.json"
.venv/bin/python -B scripts/test_rust_account_budgets.py "$RC" --dist "$DIST" --expiry
bash scripts/test-rust-native.sh "$RC"
```

以下两条按独立结果判断。保留原版断言，分别记录退出状态与中止位置。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B scripts/test-rust-server.py "$RC" --browser --native --proxies
PYTHONPATH=backend:tests .venv/bin/python -B scripts/rust_diff.py "$RC" --dist "$DIST"
```

只停止本次临时实例。若需复核上一构建，用单独目录和同一套合成种子启动 `8c69f0c`，其 SHA-256 为 `9446c3cb468511e7da11f147f6e2ff4f29f047962a8a83a7bb11ada461809397`。不把任一候选连接到另一端数据库、真实 Codex 会话或线上部署。
