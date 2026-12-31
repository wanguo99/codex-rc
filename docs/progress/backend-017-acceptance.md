# Rust 017 · 固定产品验收

2027-01-01，Linux x64。产品 `b00e167afdefe6ac8872d276bbf262981dcf5495`，合入主线 `8e1e7347c34440738a87baf6ce4a6781f71cebd7`。参考[问题分工与复验](backend-017.md)、[功能范围](backend-017-coverage.md)和[代码审查](backend-017-quality.md)。记录仅针对后端独立候选。无生产服务、数据库、真实会话或稳定签发操作。历史 `1081c5af` 及 `fa859f2f` 只作修复前对照。后一版的 34 项离线工程检查通过，但单文件矩阵为 234/235，H029 重叠诊断在原程序独立复现，故替换产品并重新验证。

## Linux 单文件

使用 `bash scripts/container-build-rust.sh package`，输入为未改动的产品提交归档。构建镜像 `codex-rc-rust-builder:1.101.0`，ID `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。rustc 和 Cargo 1.101.0，Node 22.23.5。原版 Web 0.0.5、Rust 0.0.4，包元数据中三处提交与产品一致，SQLite 3.54.1、中央库 25。未更改版本号。产物保留在后端本地 `.local/artifacts/<产品提交>/rust-package/`，不纳入 Git。

| 文件或内容 | SHA-256 |
| --- | --- |
| codex-rc | `aba7fd0bd44d1394403557726b3b122fc0c1f4560dc367da758b25100abcab5b` |
| codex-rc-rust-candidate.tar.gz | `2e681ef6d7aa160239077e190633e0ebd09ae36ae03b41959a1db7d9b5f7963f` |
| package-info.json | `703455364856373a215e4bf2eed2b0785f0ba76c0916fd533ff1ac5ae27664a7` |
| build-evidence.json | `11209c1f9393c897ef319b1d23d20ff72cfb802f7ce677bb2ba0c7af6c69d01f` |
| component-inventory.json | `6d4f4fc0b8f0dc9a297e1101e77c14f43d94a872eb5e1c826b19812dd15454e0` |
| notice-review.json | `1b55759ae0d679be5af87bc35a15e334c8fd1a943a0144e626f2d6fdd9b61166` |
| 内嵌 Web 树 | `0187dac47ce44838d9384d9b130c2b4a660239892ee9c6d21df064e8eefe20bd` |

双重校验归档 9 个普通文件，SHA256SUMS 全部匹配，程序自报与包元数据逐字节一致。内嵌 221 文件、348 组件，其中 5 个组件采用系统 Apache-2.0 许可文本，缺失文本 0。人工许可复核待办。发布探针两个隔离 TLS 入口各查 103 个资源、116 个编码表示，匿名目标 401，匿名事件 403。ELF 为已剥离符号的 Linux x86-64 PIE，readelf NEEDED 列出 libgcc_s.so.1、libm.so.6、libc.so.6、ld-linux-x86-64.so.2。运行不依赖 Python，仍需要相容的系统动态库。主机管理命令等额外条件见质量审查。

## 实施与夹具

- 产品归档执行 rustfmt、冻结依赖的 Clippy 全目标拒绝警告、测试及 release 编译。513 项单测通过，4 项默认忽略。通过 verify-rust-container.sh 的 cargo release-vectors、release-journal、release-chain 和 personal-import 另行完成四类外部夹具，前 3 套分别 16、5、8 项，最后一套核对 Python 个人库、WAL 和离线转换。显式传入候选程序，另跑 26 个工程与打包测试模块，共 320 项通过。
- 同一程序运行 `test-rust-native-clients.sh` 默认、--loopback、--readonly，分别核对 19、19、11 个 v2 HTTP 操作。隔离官方 CLI 0.180.0、临时 Socket、离线模型和合成 SSH，双客户端同一线程验证问题重放、取消和原生解决、唯一 turn/start、补充指令、WSS 增量。断 SSH 后原客户端仍可读，显式恢复不新开轮次，只读入口零线程、零操作。未调用用户的 Codex 服务。
- 在固定单文件上另跑 first_identity 的 4 组及 import_recovery 的 14 组，各覆盖 15 个 HTTP 操作模型。包括默认策略下的保存密码、扩展策略下的密码和专用密钥、无行或缺摘要、本人重连、跨重启、手动离线、撤权、关闭、凭据替换、主机与账号变更、旧证明退役、较新授权时拒绝回滚。开发时另跑 native_identity、account_transition、child_approvals、scan_supervision、active_catalog、final_guard，6/6。尚未精确注入最后一次账号预检返回后卡在发送队列的通知，已有在途目录回执和实际发送计数验证。
- 原始 WebKit 2388 replacement 用原时限在此包再过一次，Chromium 的 input_browser --last-control 在 Python、Rust 均通过，两个专项各核对 5 个 HTTP 操作。未用真实手机、系统剪贴板或独立新版前端。

对固定来源执行的补充工具检查如下。RC 指向上述程序，DIST 指向同步主线原版 Web 构建结果，两个参数均为本仓库中的文件或目录。

```bash
bash scripts/verify-rust-container.sh --binary "$RC" --dist "$DIST" unit \
  test_rust_baseline_cache test_rust_baseline_source test_rust_candidate_assets test_rust_candidate_inventory \
  test_rust_devtool_offline test_rust_devtool_pair test_rust_devtool_profile test_rust_diff \
  test_rust_discovery test_rust_history_binding test_rust_history_notices test_rust_history_rehydrate \
  test_rust_linux_candidate test_rust_linux_gate test_rust_previous_commit test_rust_previous_export \
  test_rust_previous_index test_rust_publish_build test_rust_publish_source test_rust_publish_window \
  test_rust_quality test_rust_retain_assets test_rust_retained_history test_rust_shared_release \
  test_rust_soak_evidence test_rust_upgrade_rehearsal
```

## 升级与回退

全部使用临时目录和合成数据。未读取真实库，未原地改写原备份。

| 入口 | 本次结果 |
| --- | --- |
| verify-rust-python-upgrade.sh verify | 从冻结的 `ee625a36` 重新构建 Python 前版，未修改跟踪文件。程序 SHA-256 为 `9ab1590b9707a0b76162a2af7d6d0c05448b09a234b326c4f8bf6fe6a087280e`。五组来源均保持不变。25 同版，24 经 prepare-upgrade 产生两份备份并复制个人库，21～23 经 stage-restore 各产生一份备份。升级到 25 后分别检查隔离预览和授权对账释放。 |
| verify-rust-transfer.sh | 同一 Linux 宿主两个断网容器，源端 6 项、接收 16 项通过。验证在线已提交数据快照、轮换恢复、拒绝并发写入和操作冲突、恢复个人库、保留撤权及时间、旧设备和新设备撤销、拒绝篡改、未重放原生操作。 |
| verify-rust-previous.sh 及 release_rollback、personal_rollback | 按[历史清单](backend-baseline.md)重建 `ef5b9f3b` 和 `225e0802`，两组清单摘要及程序摘要逐字节匹配。个人库 3 和 7 分别升级至 8，中央库保持 25。旧程序拒绝倒读，使用升级前副本在新目录恢复原版本，并分别核对对应版本的 HTTPS 页面。 |

回退须同时核对程序、中央库、个人库和匹配密钥，重查最新授权及凭据版本。单个主库备份不代表完整运行状态。较新的变更不会自动回流。未测试实际异机接管、整机断电或磁盘耗尽。

## 额外浏览器检查

原版 Plan 双工作台脚本 `test_rust_plan_browser.py` 以相同原版资源、两套 Chromium 上下文及合成运行线程执行。Rust 完成重新生成、重复和无效报告、101 阶段及换轮。在同一固定原版页面和 Python 参考上，首次双端批次及单独重放两次收到消息 POST 的 confirmed 回执，均在等待提示及核验按钮禁用阶段失败，未进入 repeat。默认超时为 15 秒。另用保持原断言的临时副本只记 UI 标志，面板可见，仍显示 0/1，出现「本轮已结束」，重新生成按钮未禁用。请主线排查原生轮次与 activeTurnId 更新顺序，参看 [PlanActions.vue](../../frontend/src/workspace/PlanActions.vue) 和[既有参照差异](backend-baseline.md)。未更改原版代码或延长时限。补充运行的组合命令因此退出 1。提示词冲突和迟到读取两端均通过，8 个 HTTP 操作。retained_browser 的 Rust HTTPS、WSS 重启和延迟资源及合成 portable 缓存场景通过。本次没有将旧静态版本打入独立包。

## INT-018 · 候选工程门禁

本次原版依赖锁按 requirements.lock、frontend/package-lock.json、rust/Cargo.lock 顺序记录。

```text
ffcef309b365a3502fe9c91bd72bb2128ee026e2ea08caf4a211d6bc5e8f87ea
4ef7392044e768613e687427022c658b3706a6d12358720e3fc9c1341c38a42d
fd6dd270f6de1d8e53fe6f6ca615a104621f5a7e8fa9c2b97a4c0370866ad185
```

原版完整工程入口 `bash scripts/verify-rust-quality.sh b00e167afdefe6ac8872d276bbf262981dcf5495` 在产品仍为 HEAD 时执行，使用断网镜像和独立私有目录。镜像锁、Python 锁、Cargo 冻结图、npm 离线安装和依赖树检查通过，Ruff、格式、schema、OpenAPI、兼容性及类型生成通过。Python 104 个模块发现 1,014 项，执行结果包含 10 个跳过，无失败。另核对 Web 类型、预算、压缩、身份调用和前端性能入口。

当前缺与产品和相应前端锁绑定的独立可信 Python、npm 生产依赖审计回执及独立 SHA-256。`d7758a20` 的原始材料、锁相同或其他提交的工程报告不能复用为当前签发。未取得独立 Cargo 审计结论。需签发方按[构建约定](../build-framework.md)对两个实际输入分别提供回执和可信摘要。按候选另起目录重验，保持现有门禁。组件清单、离线依赖图与人工许可复核各自单列。

## 全量双端回归

使用原版 Web 独立构建目录、固定浏览器缓存及产品单文件，以 rust_regression.py 的 8 个隔离工作进程执行。保留每次的程序摘要、原始逐项退出码、日志和采集文件。归属按具体执行到的参照或产品步骤识别。

- 首轮 order_seen 在 Python newer 失败。两端 saved 已通过，Python 历史响应 200，正文与版本一致且回复可见。Chromium 的精确 JS 调用计数在 5 秒内未观察到 markSeen，未进入此场景的 Rust 侧。失败点为 rust_order_seen.mjs 的 readTwice。相同程序、资源和原始时限独立运行 `--suite order_seen --jobs 1`，84.3 秒通过，双端 saved、newer、removed、failed 均完成，10 个 HTTP 操作模型。不能据此确认失败根因。请主线及联调保留浏览器计数、可见状态和服务器实收的区别，按原输入复测。不得以独立补测替代原日志。

### 中断后对账

两轮完整执行均有 235 个独立退出码和 234 份成功采集，核对每份采集的程序 SHA-256 与留存单文件一致。两次结果分别保留。

| 程序 | 单文件 SHA-256 | 通过 / 失败 / 未执行 | 首败 |
| --- | --- | --- | --- |
| fa859f2f | `ac66319ccb5e10b58db55491f3158c05b4de86e84e3a2a3c2b18bbeaef3ad78b` | 234 / 1 / 0 | fleet_diagnostics，重叠读取的作用域计数 |
| b00e167a | `aba7fd0bd44d1394403557726b3b122fc0c1f4560dc367da758b25100abcab5b` | 234 / 1 / 0 | order_seen，Python newer。fleet_diagnostics 用时 99.2 秒，退出 0 |

后者单跑 order_seen 成功，完整首轮仍为 234/235。离线质量记录 34 个步骤退出 0，可信审计未齐。后续新增反例不属于此次 235 项。原程序对批次设备不匹配仍返回 200，扩展恢复的过期操作号、缺操作号与待复核标记各触发断言。下一候选须另行核验。
