# P5 个人偏好、多端协同、移动与终端验收

2026-12-29，`feature/rust-rc-backend`。按[冻结清单](../product-inventory/gaps/P5.md)复核原序 671～818 及 F21-140、F21-141，共 150 项。逐项结果见 [backend.jsonl](backend.jsonl)，实现和专项命令见 [P5-01 至 P5-12](backend.md#p5-01)。

## 候选

Linux x64 单文件从提交 `4fe6e7740ef01a79479b321377ac01d2e909d6b6` 在共用镜像 `9972c2f76f80` 断网构建。版本 Rust 0.0.4、Web 0.0.5、中央库 25、个人库 8。前端、Python 后端、主线测试和两份 v2 契约保持 `ee625a36`，统一清单保持 `96bfb982`。未操作预览实例、用户数据、真实推送设备或共享后台。

## 实现与行为

| 范围 | 行为与直接证据 |
| --- | --- |
| [P5-01](backend.md#p5-01) 至 [P5-04](backend.md#p5-04) | 菜单、排序、勿扰归属、推送和终端。仅使用本机隔离网络中的合成 TLS 服务。会话删除清理验证权限、重启和保留顺序。 |
| [P5-05](backend.md#p5-05) 至 [P5-07](backend.md#p5-07) | 终端槽位、显式结束、原实例复连和输入路径，设置及持久化顺序事务。旧客户端省略阶段字段时保留已存值。 |
| [P5-08](backend.md#p5-08) | 设置 H016 从原始 422 恢复为 200。菜单、阶段、手机左滑和聊天按钮的省略、默认、显式空数组分开核对。同代次原生账号观察变化、关闭阅读同步、跨主体通知隔离与旧库升级均另验。 |
| [P5-09](backend.md#p5-09) 至 [P5-11](backend.md#p5-11) | H114 从原始 405 恢复。整组授权、删除标记、个人库忙、撤权、新修订、第二次持久写入故障、阻塞 COMMIT 后取消 HTTP 和三目标回执逐案检查。已提交的写入由服务跟踪到通知发布，失败不发成功通知。 |
| [P5-12](backend.md#p5-12) | 两目标各六行，同号跨账号。设备筛选叠加搜索后只交换可见项，取消筛选并重载时隐藏位和另一目标修订不变。置顶分区之间松手、首尾越界和保存中反向按键不另发请求。 |
| F21-116 | 延迟实际排序响应，通过浏览器重复触发已读，成功后只写一次并使用目标的新修订。等待期间出现新回复、移除目标或排序返回 409 均不补写。同名同号的另一目标无误标。 |
| 历史补证 | F09-069、078、082，F14-014、F16-040 和 F21-062 已核销。F01-029 已在启动、监听和连接清理故障下检查任务、未决回执与两库释放，接入指标后仍需复验。 |

## 验收范围

- 复核 820/942，已实现 814，部分实现 6，未进本轮 122，待收尾 128。922 条记录、2,248 处源码定位。P5 已实现 150/150。P6 的旧结论以[首次盘点](backend-p6.md)保留。
- Rust 严格 Clippy、格式、358 项测试和中央库 schema 通过。Python 全套 1,007 项，998 通过，Linux 上跳过 7 项 NTFS 和 2 项 Winsock。Rust 专项采集与台账工具 21 项、原版浏览器回执 6 项通过。
- 原版 Web 通过类型检查、构建、格式、类型质量、资源预算与性能检查。预算为 3,321,716 / 3,400,000 字节。领域 57、列表 69、资源 8、夹具 3、运维界面 58，以及无障碍、交互性能、延迟、时间线和浏览器组合验证通过。身份静态预算为 17 处共 19 次调用，协调器 8 项和基准通过。
- 后续主线 `9b68fa97` 的独立归档重跑 Python 1,011 项，1,002 项通过，9 项平台跳过，原版工作台 406/406 通过。[计划与偏好增量](backend.md#main-9b68fa97)已同步。主线 Web 接 Rust 再验两个 Chromium 上下文的上报与换轮，5 类 v2 操作通过。保留主线 Python 等待计划上报，以及新增主线浏览器用例长按超时的原始失败。独立归档的验证不计入冻结候选的接口采集。

## 同一程序的接口复核

共 196 组。首次通过 195 组，扫描退避独立重跑后通过。六个阶段各自以同一组采集生成报告，均核对了双端成功响应。阶段之间复用的路径不重复计作新功能。WebSocket、页面和命令的清单关联数仅供定位，运行结果依据对应专项。

| 阶段 | 已复核 F | 双端检查 HTTP | 清单 W 关联数 |
| --- | ---: | ---: | ---: |
| P0 | 154 | 45/45 | 402 |
| P1 | 136 | 25/25 | 173 |
| P2 | 110 | 16/16 | 262 |
| P3 | 123 | 26/26 | 799 |
| P4 | 147 | 24/24 | 894 |
| P5 | 150 | 14/14 | 1062 |

下表汇总同一程序所有相关脚本的状态码，链接为其中一个复现入口。完整设置保存为 200，422 仍用于无效输入。H040 包含有效票据和失效票据。H080 在[专用凭据更换](../../scripts/test_rust_dedicated.py)和[提升后轮换](../../scripts/test_rust_rotation.py)中，Python 观察到 403，Rust 观察到 409。原断言允许撤权或旧链路离线，两端均禁止再读目录。

| 操作 | 路径 | Python | Rust |
| --- | --- | --- | --- |
| [H015](../../scripts/test_rust_appearance_browser.py) | `GET /api/v2/appearance` | 200、503 | 200、503 |
| [H016](../../scripts/test_rust_appearance_panel.py) | `PUT /api/v2/appearance` | 200、403、409、422、503 | 200、403、409、422、503 |
| [H028](../../scripts/test_rust_deployment.py) | `GET /api/v2/deployment` | 200 | 200 |
| [H038](../../scripts/test_rust_notifications.py) | `GET /api/v2/notifications` | 200 | 200 |
| [H039](../../scripts/test_rust_notifications.py) | `PUT /api/v2/notifications` | 200、403、409、422 | 200、403、409、422 |
| [H040](../../scripts/test_rust_push_delivery.py) | `GET /api/v2/notifications/open/{ticket}` | 200、404 | 200、404 |
| [H041](../../scripts/test_rust_notifications.py) | `POST /api/v2/notifications/test` | 200 | 200 |
| [H052](../../scripts/test_rust_active_catalog.py) | `GET /api/v2/targets/{target_id}/active-threads` | 200、409 | 200、409 |
| [H073](../../scripts/test_rust_preferences.py) | `GET /api/v2/targets/{target_id}/preferences` | 200、404、409 | 200、404、409 |
| [H074](../../scripts/test_rust_preferences.py) | `PATCH /api/v2/targets/{target_id}/preferences` | 200、403、409、422、503 | 200、403、409、422、503 |
| [H078](../../scripts/test_rust_active_catalog.py) | `POST /api/v2/targets/{target_id}/scan` | 200、409、503 | 200、409、503 |
| [H080](../../scripts/test_rust_active_catalog.py) | `GET /api/v2/targets/{target_id}/threads` | 200、401、403、404、409、422、503 | 200、401、404、409、422、503 |
| [H108](../../scripts/test_rust_history_anchors.py) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript` | 200、401、403、404、409、503 | 200、401、403、404、409、503 |
| [H114](../../scripts/test_rust_order.py) | `PATCH /api/v2/session-order` | 200、401、403、404、409、422、429、503 | 200、401、403、404、409、422、429、503 |

[扩展恢复](../../scripts/test_rust_extended_window.py)在真实时间上执行了 1,219.7 秒。第六、第七次进入连接的时间相对首次尝试，Python 为 300.03、600.62 秒，Rust 为 300.02、604.08 秒。每次复核同一故障代次、操作号、串行领取和任意 300 秒最多五次。此处保留 24 小时基准、72 小时长稳未执行的记录。

## 安装、故障和回退

- Linux 单文件首次启动检查交互式终端、私有目录、全新管理员、证书、已存在的状态与重启。原版首页和登录页按字节比较，首页 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。
- 从 P4 的 `ef5b9f3b43a66e22c54dca319376a4c3a36aec9e` 重新离线构建，得到与 [P4](backend-p4.md) 相同的程序 SHA-256 `1c7d08e865ddf5d3560e5cf590804090378e463785463a24949c79fbcf2cab35`。复制完整停服目录后，候选只读核对保留个人库 3，启动后为 8，中央库快照保持一致，独立副本的安装材料内容相同且不共享文件。旧程序拒绝新目录，另复制升级前状态恢复旧程序与个人库 3。
- 从 P5-06 的 `225e08021ab950b3e31ae97158478b52a2b13f9a` 导出源码构建的旧程序使用个人库 7。通过 7 升 8、读回之前的设置和默认值、写入空按钮列表、旧版拒绝、恢复备份以及新版状态和备份原件不变。故障回退需要对应的旧程序和整套状态。中央库单独复制不能恢复个人偏好。
- 原生 CLI 0.180.0 仅在无外网的一次性容器内与合成模型交互。首次使用独立目录映射至容器内固定控制目录，另一次使用回环 WebSocket 与只转发字节的本地夹具。两轮都经过官方 `app-server proxy`、实际 SSH 认证、主通道和独立历史通道。各 19 类 v2 操作通过。同一线程验证待提问、审批重放与取消、原生解决同步、一次启动和追加、实时文本、断开后终端仍读原线程、历史只在主动恢复后加载。
- 在隔离目标验证 Windows 八类诊断、精确缺失标志、单次启动及未知结果、首次主机确认、网络缩小和恢复，以及 macOS 代理。没有接触真实 SSH 主机、用户配置、生产服务器或推送设备。

## 平台证据

共用镜像 `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。交叉构建用不含项目和状态的扩展镜像 `sha256:5e6d4c66ed727800091a5bc4e25bf25a1a066f9976f12c3c119712f04829879b`，两个目标均运行 `cargo check --frozen --all-targets`、主程序构建和测试程序链接。脚本核对架构、提交、内嵌工作台及系统链接。摘要对应本次输出。

| 产物 | SHA-256 |
| --- | --- |
| Linux x64 优化程序 | `f66188e6a0e7a640bf7100e8979ef23ed0a277fb62a782a1b1b1ca5995d5295f` |
| Linux 包信息 | `4c6848ba080b36fdc1d6749bfcb37f53d6bcc64dbc61a8316a00759edc141d9a` |
| x86_64-pc-windows-gnu main | `75c5192f9a6c8979e560a1c51f4d61d786fa84e772bb31a42f26a792a89031c7` |
| x86_64-pc-windows-gnu test | `40e5fe7c146c0641e75e4a4d2f4ee544835bc972458728074818c97fb2d506f8` |
| aarch64-apple-darwin main | `4a5541b2c05f02f96b986a62b358c5d50a62268ced2effa9c4149c0fd4394631` |
| aarch64-apple-darwin test | `23b9522373604630b0d3d0cd07ca9ebecef3ffc9d4ebdd9b5257538990e8007d` |

Windows 为 PE32+ x86-64。Apple 为 Mach-O arm64，最低版本 13.0，链接 libSystem.B。Zig 补充链接，保留缺少 xcrun 和官方 SDK 的提示。没有在对应硬件执行，F01-010、F01-049、F01-050、F01-051、F05-033 维持部分实现。24 小时基准与 72 小时长稳按要求暂缓，未作通过结论。

## 保留的差异和原始失败

| 入口 | 结果与处理 |
| --- | --- |
| `rust_diff.py` | 本候选退出 0。双方 `failures` 为空，H016 各一次写入且版本 0→1，H114 单目标修订增量 [1]、双目标 [1, 1]，均 200。此比较器不覆盖每个负向分支。 |
| H054 | [合法、缺失与损坏清单](../../scripts/test_rust_p0_routes.py)分开检查。合法均能读取，篡改批次与成员指纹后 Python 仍返回 200 和原成员，Rust 返回 404 且不展示成员。保留该差异。 |
| `test-rust-server.py --browser --native --proxies` | 旧冒烟在 `connection_check` 期望 403，实际 409 HTTP_409，退出 1。未执行到的后续分支不计入这一次。 |
| `test-rust-native.sh` | 旧探针重连 202 后立即读待交互收到 409 TARGET_OFFLINE，退出 1。双客户端专项先核对操作号和连接代次再等待在线，另列成功。 |
| `connection_stop --case keepalive` | 原断言保留，退出 1。空闲 HTTPS 期间停止服务，首候选 Python 4.28 秒内认证向量从 [1,1,2,0,0] 到 [1,2,2,0,0]，Rust 0.02 秒内保持原值。最终候选复测为 Python 4.39 秒和 Rust 0.01 秒，认证向量变化相同。 |
| 构建 | `3c70ecf8` 的优化编译完成后，旧打包脚本内嵌 awk 引号引发 EOF，退出 2，没有合格产物。`27d2dac6` 生成凭据前读取二进制报告并核对两个提交和模式，错配负例被拒。 |
| 隔离环境 | 初次工具套件的归档没有 Git 对象，5 项失败，补只读 Git 后通过。Vite 在只读依赖目录写缓存失败，使用单次副本后通过。切换临时盘时主动停止工作台及两项构建，退出 143、137、137，不计通过。新隔离环境首次遗漏 dist，工作台 396 项失败，补齐原版构建重跑。 |
| 固定 Socket | 首次自连接夹具把整个根目录设成只读，无法建立挂载点。改用只读输入列表，固定名称只读映射，Socket 由私有目录创建。官方 CLI 在只读根目录下单独设置 TMPDIR 和 XDG_RUNTIME_DIR 均不能启动 Unix 监听。按授权仅为断网容器映射固定控制目录，另验独立 WebSocket 监听，两种方式均保留 SSH、代理和原断言。 |
| 交叉工具链 | 初次构建的非特权文件权限、Windows GetTickCount64 目标版本、Apple arm64 编译选项与冗余 iconv 链接错误已在工具链配置修正。没有忽略未定义符号，保留缺少 xcrun 的警告。 |
| 首次整套矩阵 | `27d2dac6` 优化程序 SHA-256 为 `f4204cc83f94a84dabc2984d5a54d88c84fc3cc3acbd2536a4f31ebff796b2b0`。195 组首次 192 组通过，以下三组失败，未将其采集混入最终候选。 |
| `final_guard` | Python 首次在读授权恢复为所有者后查询拒绝回执得到 404，未进入 Rust。原脚本独立复测及另三次复跑均通过，未确认首次原因。 |
| `catalog_browser` | 旧专项两次要求 Rust 必须返回 405，已实现的 H114 返回 200。提交 `788d24cd` 移除合成响应，在 P4 真实程序复现 405、回读和撤销界面排序。两个当前服务均走真实 200、双向修订、隐藏位和重载检查。 |
| `preflight` | Python 通过，Rust 断线后立即手动连接偶发 409 STALE_SCOPE，独立复跑通过后并发三次再现一次。新专项在旧候选上持写锁精确复现 409。提交 `4fe6e774` 仅容许同一已验证操作补记传输丢失，事务提交前再核对目标、授权和凭据。新连接仅认证一次，手动断开、撤权、账号改变、配置变化或旧连接未验证均拒绝。开发构建九组相关专项及三次并发复跑均通过。 |
| 新增排序夹具 | 首次已读夹具发生临时路径冲突，收到 503。修正夹具路径后通过。按名称筛选冻结浏览器用例时 Vite 退出异常，完整复跑保留原断言。 |
| `scan_supervision` | 最终候选首次运行到 Python 的 `backoff` 用例时，读取 `health` 遇到 `httpx.RemoteProtocolError`，服务在发响应前断开，退出 1。保留此次失败，使用同一摘要单独重跑，两个实现的事件、退出、取消订阅、串行化、创建及退避全部通过，耗时 160.4 秒。 |

## 复现

在对应提交的独立后端副本运行。先按[构建说明](../rust-rc-server.md#共用离线构建镜像)核验镜像。浏览器需要 `.local/verify/browser`，原版资源和依赖位于 `.local/verify/src/frontend`，参考端使用 Python 3.13 的 `.venv`。脚本检查已提交的源码、空输出目录与包信息。下面各段在同一 Bash 会话执行。复测时用新的输出路径，每次结果先核对再清理。跨平台扩展镜像若缺失，在有已核验通用工具归档的机器上使用 [rust_cross_builder.sh](../../scripts/rust_cross_builder.sh)，离线验证不下载依赖。

```bash
set -euo pipefail
umask 077
test "$(git rev-parse HEAD)" = 4fe6e7740ef01a79479b321377ac01d2e909d6b6
export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN
scratch=$(mktemp -d)
trap 'rm -r -- "$scratch"' EXIT
export TMPDIR="$scratch" TMP="$scratch" TEMP="$scratch"
export PYTHONPATH=backend:tests:scripts
export OUT="$scratch/candidate"
export RC="$OUT/codex-rc"
export DIST="$PWD/.local/verify/src/frontend/dist"
docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0
bash scripts/container-build-rust.sh build
(cd "$OUT" && sha256sum -c SHA256SUMS)
bash scripts/verify-rust-cross.sh "$(git rev-parse HEAD)"
bash scripts/verify-rust-container.sh --binary "$RC" schema
bash scripts/test-rust-native-clients.sh "$RC"
bash scripts/test-rust-native-clients.sh "$RC" --loopback
.venv/bin/python -B scripts/rust_regression.py "$RC" --jobs 9 --output "$scratch/matrix"
for phase in P0 P1 P2 P3 P4 P5; do
  .venv/bin/python -B scripts/rust_matrix.py report --phase "$phase" "$scratch"/matrix/*.json --output "$scratch/$phase.json"
done
```

若某组失败，保留首次退出状态和摘要，只将该组用 `--suite 组名 --output "$scratch/retry"` 独立复测。合并时只接收同摘要、不同组的成功采集。本轮重跑组名为 `scan_supervision`，将 `"$scratch"/retry/*.json` 追加在报告的输入列表中。矩阵和阶段台账分别按程序提交与验收记录提交复现。审计须在包含验收记录的提交上执行 `.venv/bin/python -B scripts/rust_inventory.py --audit-through P5`。

以下命令由隔离进程分别调用。命名空间内只读挂载测试源码与浏览器缓存，单次目录退出清理。前版编译命令也可生成等价的版本 7 优化程序，首次验收使用调试构建，最终从同一提交离线编出优化程序，SHA-256 为 `c3fcf18ec464edee1f7da314c9d20748e0315a4991be5051f4b58ad8d137f606`。

```bash
bash scripts/verify-rust-previous.sh ef5b9f3b43a66e22c54dca319376a4c3a36aec9e "$scratch/p4"
bash scripts/verify-rust-previous.sh 225e08021ab950b3e31ae97158478b52a2b13f9a "$scratch/v7"
run_rust_fixture() (
  fixture=$(mktemp -d)
  trap 'rm -r -- "$fixture"' EXIT
  mkdir -m 700 "$fixture/home" "$fixture/t" "$fixture/empty"
  env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/r/home TMPDIR=/r/t TMP=/r/t TEMP=/r/t \
    PYTHONPATH="$PWD/backend:$PWD/tests:$PWD/scripts" PLAYWRIGHT_BROWSERS_PATH="$PWD/.local/verify/browser" \
    bwrap --unshare-net --die-with-parent --ro-bind /bin /bin --ro-bind /usr /usr \
    --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind /etc /etc --tmpfs /etc/ssh \
    --dev /dev --proc /proc --ro-bind "$PWD" "$PWD" --ro-bind "$scratch" "$scratch" \
    --ro-bind "$PWD/.local/verify/src/frontend" "$PWD/frontend" --bind "$fixture" /r \
    --ro-bind "$fixture/empty" /tmp --chdir "$PWD" -- .venv/bin/python -B "$@"
)
run_rust_fixture scripts/test_rust_catalog_browser.py "$scratch/p4/codex-rc" --dist "$DIST" --legacy-405 --candidate-only --case order --case sync
run_rust_fixture scripts/test_rust_loss_admission.py "$RC" --dist "$DIST"
run_rust_fixture scripts/rust_diff.py "$RC" --dist "$DIST"
run_rust_fixture scripts/test_rust_release_rollback.py "$RC" --dist "$DIST" --previous "$scratch/p4/codex-rc"
run_rust_fixture scripts/test_rust_personal_rollback.py "$RC" --dist "$DIST" --previous "$scratch/v7/codex-rc"
run_rust_fixture scripts/test_rust_approval_browser.py "$RC" --dist "$DIST" --claim
run_rust_fixture scripts/test_rust_disconnect_browser.py "$RC" --dist "$DIST" --details
for option in --diagnose --probe --startup; do
  .venv/bin/python -B scripts/test_rust_windows_fixture.py "$RC" --dist "$DIST" "$option"
done
for option in --confirm --reload; do
  .venv/bin/python -B scripts/test_rust_first_use.py "$RC" --dist "$DIST" "$option"
done
```

原始非零入口分别执行，逐条检查退出码、停止位置和原因。

```bash
run_rust_fixture scripts/test-rust-server.py "$RC" --browser --native --proxies
bash scripts/test-rust-native.sh "$RC"
run_rust_fixture scripts/test_rust_connection_stop.py "$RC" --dist "$DIST" --case keepalive
```

### 原版界面和参考端

浏览器副本中的 332 份受控前端文件与冻结树逐字节相同。全套原版工作台通过 397/397，无跳过。另在 `9b68fa97` 的独立副本重跑 66 个参考用例。断网镜像缺 tmux 跳过一项，用有 tmux 和 util-linux 的隔离宿主复跑，66/66 全部通过。该主线的 Python 另接同一个 Linux 候选，外观、菜单、顺序、回执、撤权、锁等待、冲突和提交发布八组通过。提交等待中断开 HTTP 后，两端均落两行，两目标通知修订各增 1。等待耗尽的两端均返回 503 且零落库、零通知。

原版 Web、Python 和主线增量均导出到独立私有目录。以下为复测入口，在私有副本内跑 npm，可写依赖缓存随副本回收。验证工具读取 Git 历史时只读挂载对象库。

```bash
npm --prefix frontend run typecheck
npm --prefix frontend run build
for script in quality:types quality:budget quality:performance test:domain test:session-list \
  test:assets test:fixture-assets format:check test:auth-inventory test:auth-coordinator \
  test:auth-baseline test:operations test:accessibility test:interaction-performance \
  test:interaction-latency test:timeline test:browser test:workspace:domains; do
  npm --prefix frontend run "$script"
done
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
PYTHONPATH=backend:tests .venv/bin/python -B scripts/probe-browser-receipts.py -v
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest \
  scripts.test_rust_inventory scripts.test_rust_diff scripts.test_rust_matrix scripts.test_rust_history_rehydrate
```

从后端工作副本执行主线增量检查。

```bash
ref=9b68fa976d734ff71ae3ac42d74d9a41b14510c9
bash scripts/verify-rust-container.sh --binary "$RC" --reference "$ref" \
  unit test_personal_sync test_preference_slots test_session_order test_notifications test_terminal test_terminal_mux test_terminal_status
bash scripts/verify-rust-container.sh --binary "$RC" --reference "$ref" \
  appearance_panel session_menus order order_receipts order_revocation order_wait order_conflicts order_publication
bash scripts/verify-rust-plan-browser.sh "$ref" --case rust
bash scripts/verify-rust-plan-browser.sh "$ref" --case python
```
