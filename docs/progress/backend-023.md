# Rust 后端交付复核 · BASE-11

> 以下保留原始采样。合入主线 023 后的复验和交付版本见 [BASE-12 固定候选](backend-023-final.md)。

2027-01-01，`feature/rust-rc-backend`。本轮修复模型目录和在途额度读取，补充浏览器、导入和恢复验证。工作台自动提示及二次进入的已读上报仍有失败，保留待验。未部署、未签发、未变更版本。

## 固定输入

| 用途 | 提交与范围 |
| --- | --- |
| 主线参考 | `100b6b2e1348b8da89b2a4f709374295dc417a88`，Python 和原版 Web 0.0.5。后端分支的 frontend、backend、tests、统一清单、公开 HTTP 和事件契约与该版本相同 |
| [联调 023 评估](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/assessment.md) | 只读 `1980912b`。023 冻结联调 `b61cdb9e`、新版 Web `f37e0895`、后端 `3a2f3794`，仅装配 B/D |
| 起点与首版产品 | 起点 `2da325d3` 已含 7 份测试增量。`4760e6c3c088816736aa9186e46d521b8f51e519` 修复 INT-036、099、100 |
| 验收脚本 | `a6dfbef994ea7b987c2906822688e1e22f031453` 补输入路由、轮询和导入。`8faeca58380ecb388b5fc0c1bf8337996f18f04f` 补 Firefox 终端粘贴 |
| 最终产品 | **`fd92834f201e0bcdd31e8a1a08e3d15ab36cc94a`**，补齐四个特殊空白字符。Rust 0.0.4，Linux x64，内嵌原版工作台 |

本轮使用隔离回环、临时状态、合成目标和原版工作台。Python 为固定源码参考。没有重装联调 A/B/C/D，以下结果均不替代独立联调销号。按[清单维护规范](../product-inventory/MAINTENANCE.md)仅在[后端台账](backend.jsonl)追加 27 条，覆盖 F01、F04、F07、F11、F19、F20、F21、F24。P6 审核通过，942 项中 936 已实现，6 部分实现，待复核 0。F24-021 因实测可见性退回部分实现。F01-010、049、050、051 及 F05-033 保留原限制。

## 模型目录与额度

[023 分页对照](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/service-delta.md)中，旧的两端满页夹具提供了不同输入。现将 H065 创建目录和 H097 归档会话的 `local` 目录都交给相同的分页夹具，核对游标、提供方、次序、显示名、错误码与原生次数。

| 前五页 500 行中的有效可见项 | 有后继页时的结果 | 每个入口的 model/list 次数 |
| ---: | --- | ---: |
| 0 | 200，仅第六页尾项 | 6 |
| 499 | 200，共 500 项，含尾项 | 6 |
| 500 | 409，HTTP_409，模型目录分页异常 | 5 |

- [目录实现](../../rust/src/catalog/models.rs)先过滤隐藏项、无标识、非字符串及空白标识。仅在有后继页时按可见数判定 500 项门槛。单页仍限 100 行，独立限制 100 个后继游标。首次、第二个、再回首次的循环在第 3 次读取后拒绝。冲突不填缓存，成功后再次 GET 不增加原生读取。分页场景无正文读取、唤醒、创建或模型设置写入。
- 用 U+001C 至 U+001F 复测时，首版单文件在 0 个有效项、默认提供方场景提前停止，Python 读取到尾项。最终修订复用目录搜索的空白谓词，同时处理标识及显示名回退，不改写有效标识。单测另覆盖 101 行、101 个后继游标和正好 500 项的末页。
- [INT-100 决定](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/issues/023-decisions.md)要求在 H064 回包前区分登录失效和目标不可用。成功仍做原有授权复核，读取失败再核验原登录和设备。首版单文件 [7 个 Rust 输入](../../scripts/test_rust_quota_scope.py)通过。停用、注销、登录到期均 401 且不返回额度，后续拒绝未增加原生读取。登录仍有效但签发版本变动为 403，目标降权 404，代次变化 409，传输中断 503。Python 三项对照保留停用时在途 503 的差异。INT-060 仍需两版 Web 核对从首次发起计时的 30 秒间隔及单次有界重试。

## 导入、待核验记录与连接窗口

复用 [023 D 原输入 21/21 和附加对照 4/5](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/import.md)及[三个增量输入](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/import-delta.md)。原先要求同窗第五次上线的 5 秒超时保留。H079 查询返回 200，未直接捕获 429。首版单文件按[当前脚本](../../scripts/test_rust_import_recovery.py)独立执行 25 项，全数通过。不同批次的重合输入分开计数。

- INT-016、091、094 覆盖检查点与扩展恢复证明，含操作号缺失、失配、凭据修订缺失、原生换号、人工核验及重启。新增 `sibling_check`，同一所有者导入两个目标，仅显式核验的目标清除检查点。另一个重启后仍待核验、无认证和隧道。
- INT-095 新增 `temporary_expiry`。在封存合成备份前将一次建档与密码时间提前 240 秒，服务按真实时钟运行。300 秒内普通认证满四次时，E00 失败且无第五次认证。另发 H075 实得 429，核对等待秒数及窗口未被延长。等到提示时间后，普通 GET 不触发连接，下次 E00 恢复一次，重复订阅保持操作号和代次。仍需两版页面与同源整套回退联验。

## 浏览器回归

### 输入和终端

- [INT-078 原因边界](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/input.md)保留 018 Python 对照期间的路由重复处理异常。H086 使用完整 GET 地址，H101 使用带 `connectionEpoch` 的完整 POST 地址，命中后再校验方法与 URL。额外查询参数和旧代次等三种相似地址仅由上下文处理一次。Chromium 两端普通输入与 `--last-control` 均通过，包括逐件拒绝、队列停止、回执异常、目录变化和零原生启动。前两次临时运行器因只读挂载或 Node 路径未进入完整验证，补齐隔离环境后才计结果。018 当时的具体请求及清退次序未还原。
- [INT-027 历史对照](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/018/service.md)已确认 Firefox 构造合成粘贴事件时丢失数据。现仅在事件缺失文本时补足 DataTransfer，逐字核实后派发。首版单文件与 Python 的 Firefox `mobile`、`paste` 四场通过，Chromium 默认五场在两端均通过。取消无写入、确认字节、按钮回车、偏好冲突和重新加载均保留原断言。INT-026 复用历史 WebKit 替换复验，真实系统剪贴板及设备另验。

### 更新轮询和自动通知

[023 脚本复核](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/seen-delta.md)只做了轮询静态检查。本轮在隔离环境实际启停 HTTPS/WSS 服务，使用浏览器虚拟时钟。系统更新计时器关闭，动作仅进入合成任务。

| 严格默认场景 | 首版 Rust 和 Python 各自结果 | 每端浏览器 H006 GET / H007 POST |
| --- | --- | --- |
| cadence、manual、access | 周期切换、手动动作、撤权与迟到回包通过 | 14 / 1、9 / 2、5 / 0 |
| network | 普通断线、短暂断开、租约及恢复通过 | 1 / 0 |
| restart、planned、expired、revoked | 四项均失败，自动提示的可见性或后续登录断言超时 | 每项 1 / 0 |

原脚本在开发程序上两端各 4/8。保留判据后首版与最终单文件的两端也各 4/8。停服重试时，H027 连接被拒，原版 [sessionCoordinator](../../frontend/src/auth/sessionCoordinator.ts) 设置 `offlineCheck`，后续恢复核验受此状态约束。[RcApp](../../frontend/src/app/RcApp.vue) 以登录遮罩覆盖工作台。观测到 `#app` 不可交互，部分场次 WSS 已恢复且提示状态为 `restored`，提示仍隐藏。需主线核对自动核验和计划通知的关系。保留默认失败及可见性断言。

另跑 `--offline-recheck`，停服时触发前台核验，确认 H027 实际失败、离线遮罩及隐藏状态。沿用原证书、端口与数据库重启，明确点击「重新连接」。首版单文件与 Python 各 4/4。重启及更新恢复提示持续 2.4 秒，45 秒窗口到期转为网络提示。撤销设备收 1008 并回登录页，独立有效观察端收 1012。四项均未发更新 POST。此路径依赖用户操作，单列结果。

### INT-049 已读时序

[023 Python 源码和 D 单文件各四场回放](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/order-seen.md)通过。本轮首版单文件 `order_seen` 在 Rust `removed` 第二次进入超时。正文、控制、阅读位置分别在 2112、2117、2149 毫秒完成，状态均为 200，页面可见且底距为 0。H114 排序已写入，200 回执尚未交付。第二次进入未在 5 秒内观察到 `markSeen` 调用，测试未继续移除目标或交付排序回执。此时不应发起 H074 写入。F21-116 保留已验证的重复上报后写入语义，另记此次上报缺失。最终单文件和 Python 按默认输入各复验四场通过，保留首版失败。

在同一程序和原版工作台的临时副本中，仅调节第二次进入时三个 GET 的交付次序，保留原 5 秒断言。先交付 H108，等待阅读位置发起后交付 H086，再等三帧放行阅读位置，复现超时。先交付 H086，等三帧再放行 H108 则通过。该对照支持核查 [transcriptStore](../../frontend/src/workspace/transcriptStore.ts) 的缓存恢复和 `onSeen` 时序，无法据此反推历史首败。尚需两版页面独立复验。

## 构建与验证

两次独立构建均使用本地固定的 `codex-rc-rust-builder:1.101.0`，镜像 ID 为 `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。输入为已提交的 Git 归档。最终包的程序、Rust 和 Web 提交均指向 `fd92834f`。中央库版本 25。两个程序使用同一份内嵌前端。产物只在本机 `.local/artifacts/<产品提交>/rust-package/`。

| 对象 | SHA-256 |
| --- | --- |
| 首版 4760e6c3 单文件 | `b486648ac2137c017c0380f8281c30180880e98f5bb6e433a1433899a97208a4` |
| 最终 fd92834f 单文件 | `c199cfce6d82fb9d5e4300d30a29b37126ed7ff41e8e841cb7dd38d9a35204d1` |
| 最终 codex-rc-rust-candidate.tar.gz | `760bfe6b33c14d25ef3ccb465d49307b7326456517040bf39edeebb829745642` |
| 最终 build-evidence.json | `8a15632afe75485add9df66cfcb3d3234e894ca6d3719bacfe6f111263d11a50` |
| 原版 Web | `e4bcd10e915f61e22f54d880be5cae090b69b7f921191fe61ebe44aca536c139` |

- 最终构建的 rustfmt、Clippy 全目标拒绝警告、编译、Vue 类型检查与打包通过。Rust 单测 517 通过、4 默认忽略。先前开发程序已单独通过发布向量 16 项、更新日志 5 项、版本链 8 项及 Python 个人数据与 WAL 转换。两份构建的重复单测不累加。
- 候选包 9 个普通文件及校验清单通过。两个来源各核实 103 项资源、116 种编码，未认证目标请求 401、事件握手 403。包内 221 个前端文件，组件清单 348 项，5 份许可文本需人工复核。
- 工程和打包 26 个模块共 335 项、台账与验收工具 8 个模块共 85 项通过。Devtool 摘要、Ruff、所改脚本的 Prettier 和 Node 语法、Rust schema 对照通过。开发程序另以隔离 Codex CLI 0.180.0 验证双客户端接入、问题回放、确认和取消、单次启动和补充、实时文本、断开后原端续用、历史仅显式恢复。
- 首版完整矩阵 **233/235**，退出 1，失败项为 `order_seen` 和 `update_polling`。该轮固定单文件和 Web，脚本以 `a6dfbef9` 为起点。目录套件使用该版本的普通空白输入，终端套件启动时已含 `8faeca58` 的夹具改动，默认浏览器为 Chromium。独立专项及后续脚本的结果不回填矩阵。
- 仅汇总首版 233 份成功采样。按 P0～P6 分组，两端均有成功校验的 HTTP 操作各为 45、25、16、26、24、14、8，跨组去重 112 个。另计 H042、H043 后为 114/114。其中 48 个操作采集到的状态码集合不同，样本覆盖不等于行为一致。两端 `extended_window` 用真实时钟各完成七次尝试，合计 1,225.2 秒。矩阵 `soak` 仅为 18 秒短测。
- 最终产品仅重跑八组，`models`、`capabilities`、`search_bounds`、`search_edges`、`usage`、`input_browser` 和 `order_seen` 通过。`update_polling` 保留非零退出，合计 7/8。最终产品的 `models` 套件共校验 17 个 v2 HTTP 操作，含登录、连接准备及 H065、H097。未将这批结果拼入首版矩阵。
- 在 `8faeca58` 运行 `bash scripts/verify-rust-quality.sh`，离线 **34/34** 通过。Python 104 个模块共 1,036 项，1,026 通过、10 跳过。OpenAPI、兼容性、类型生成对照、格式、类型检查、身份调用预算、性能和可访问性均通过。操作测试 67/67、浏览器回执探针 6/6、模拟工作台分域 450/450、综合 Chromium 通过。模拟服务没有覆盖上述真实停服时序。
- 质量入口退出 2。Python 与生产 npm 的独立可信依赖审计回执均缺失，报告保留 `incomplete`。不计为整个质量门槛通过。

## 复跑与待验

在已准备好依赖、浏览器缓存、断网镜像及独立临时目录的 Linux 普通用户环境运行。在 HEAD 为 `fd92834f` 的干净 Git 工作树中构建，脚本会自行运行 `git archive`。输出目录须尚未创建。已有同摘要候选包时直接校验，避免覆盖或重复构建。运行前按[试用指南](../rust-rc-server.md)准备临时目录。

```bash
sha256sum -c devtool.sha256
bash scripts/container-build-rust.sh package
```

以下命令在包含 BASE-11 文档和台账的交付提交上运行。验收脚本与 `8faeca58` 相同。分开工作树时请将 `RC` 指向实际单文件。`DIST` 使用主线 `100b6b2e` 的独立构建。完整矩阵省略所有 `--suite` 参数，使用新目录单独取证。各命令独立记录退出码，保留失败日志。

```bash
REF=100b6b2e1348b8da89b2a4f709374295dc417a88
RC=.local/artifacts/fd92834f201e0bcdd31e8a1a08e3d15ab36cc94a/rust-package/codex-rc
DIST=.local/verify/src/frontend/dist
umask 077
export TMPDIR="$(mktemp -d "$PWD/.local/verify/check.XXXXXXXX")"
NEW="$TMPDIR/results"
export PYTHONPATH=backend:tests:scripts
.venv/bin/python -B scripts/rust_regression.py "$RC" --output "$NEW" --jobs 5 \
  --suite models --suite capabilities --suite search_bounds --suite search_edges \
  --suite update_polling --suite order_seen --suite usage --suite input_browser
bash scripts/verify-rust-container.sh --dist "$DIST" --binary "$RC" --reference "$REF" \
  quota_scope first_identity import_recovery
.venv/bin/python -B scripts/test_rust_update_polling.py "$RC" --dist "$DIST" --offline-recheck
.venv/bin/python -B scripts/rust_inventory.py --audit-through P6 --require-reviewed
.venv/bin/python -B scripts/rust_inventory.py --delta
```

下列补充命令在隔离工作进程内执行。`RC`、`DIST` 指向该进程可见的只读输入。与默认矩阵分别保存结果。

```bash
python -B scripts/test_rust_input_browser.py "$RC" --dist "$DIST" --last-control
PLAYWRIGHT_BROWSER=firefox python -B scripts/test_rust_terminal_browser.py "$RC" \
  --dist "$DIST" --case mobile --case paste
```

复用 [023 批次重启](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/restart.md)、[H091 与 H101](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/acceptance/023/receipt.md)及排序、撤权、身份诊断证据。INT-042、069、070 在对应 D 输入中符合裁决。INT-037、071 参见本轮 `first_identity` 四场和 `fleet_diagnostics`，主线身份未知时的旧计数另核。INT-033、038、040、053、058 等缺历史时序或实机证据，INT-086 需区分受控网络与实际传输。跨分支结论以[联调逐项记录](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/issues/recheck.tsv)和[新增问题](https://github.com/wanguo99/codex-rc/blob/1980912b0b2410ea7bab800f51b3567494ebc141/docs/issues/018-new.tsv)为准。

INT-015、018 的同源工程验收、独立可信审计和签发，真实 Linux、Windows SSH 目标与设备，24 小时基准和 72 小时长稳均未完成。未操作生产服务、真实会话、原生后台或部署配置。
