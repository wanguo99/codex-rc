# Rust 后端开发交接 · 主线增量与逐项核销

2027-01-01，`codex-rc` 的 `feature/rust-rc-backend` 分支。未部署或正式发行。后端在独立联调前固定产品提交，后续文档提交不替代构建输入。

## 当前交接

### BASE-12 · 后端 023 固定候选

按[固定来源与复跑方式](backend-023-final.md)装配。Rust 产品取 `4130e02a88deb0b7bf2158957c85706646ec09d6`，最终复验脚本取 `6d3eff3dcb2590884cf36631bbeb3bfe8296fa1e`。C 组原版 Web 与 Python 对照取 `2ab9702431b708f46ea636a9225fc4d8af698f6a`。D 组使用同一 Rust 产品，由独立联调另行固定新版 Web 和构建证明。

1. 本轮只在后端合入主线。修复待答详情隔离、上传中途撤权、空白设备和批次中断恢复。保留模型分页、在途额度、发送前检查和导入恢复结果。见[后端进度](backend.md#base-12)和[功能台账](backend.jsonl)。
2. 原版工作台在两端分别通过更新轮询和恢复提示 8 场，二次进入已读自然顺序 4 场、控制顺序 8 场。235 套首轮 233 套通过，历史预取和移交各自复测通过。保留预取首败，移交正例已换用合法交互。最终脚本针对变动处复验，未重跑整套。
3. 可交独立联调复验。继续核对 C/D 真实构建来源及 H108 取消时序，保留损坏备份处理差异。独立依赖审计、签发、许可复核、正式回退、真实目标与设备及长稳均待验。尚无正式收录结论。

## 2027-01-01 历史交接

### BASE-11 · 联调 023

后端产品取 `fd92834f201e0bcdd31e8a1a08e3d15ab36cc94a`，原版工作台和 Python 参考取 `100b6b2e1348b8da89b2a4f709374295dc417a88`。见[逐项结果、制品摘要和复跑方式](backend-023.md)、[进度](backend.md#base-11)与[功能台账](backend.jsonl)。上一轮 [BASE-10](backend-019.md) 已接收主线 H079 规则。

1. 独立装配 C、D 后，用相同提供方输入重验 H065、H097。核对 H064 在途停用的 401、两版页面的额度清退，以及登录、授权、代次和传输错误的区分。
2. 保留导入后同窗第五次上线超时、已读二次进入和停服自动提示的首次结果。分别复验两目标检查点、H075 限流、E00 到期恢复、H086 与 H108 到达顺序、H027 失败后的离线遮罩。显式重连与自动提示分开验收。
3. 后端常规验证使用临时服务、合成目标及原版 Web。新版 Web、同源整套回退、真实设备、独立可信审计和长稳另验。当前未收录、未部署。主线与联调各自维护分类和销号。

### BASE-09 · 联调 017

| 用途 | 固定提交 |
| --- | --- |
| 联调决策，只读 | `468e1543aec065c0807447a795c1ae7492becb34` |
| 起始 Rust 后端 | `7802d126bc4c418950787b0ab89d5c56583c3d36` |
| 主线、[017-rules]、Python 及原版 Web 参考 | `8e1e7347c34440738a87baf6ce4a6781f71cebd7` |
| 单向合并点 | `e38585db0dcb56a7fd87b153b0f632f25ec4a290` |
| **017 后端历史产品** | **`b00e167afdefe6ac8872d276bbf262981dcf5495`** |
| 增量覆盖和功能台账 | `974c4124ac2323c34d4ed911951d79fe4f0e5a2d` |

首次候选 `fa859f2f` 的矩阵仅 234/235。b00e167a 包含 H029 修复，完整矩阵的 order_seen 参照失败，仍为 234/235，`974c4124` 保留首次候选的增量复核证据。

1. 按[13 项分工和输入](backend-017.md#固定候选与问题交接)及[固定候选验收](backend-017-acceptance.md)核对实际提交和摘要。先评估新版 Web 加 Python，再对 A/C 和 B/D 分别做同输入对照。本次同源单文件用于独立检查。C/D 必须各自组装，显式固定两端来源和独立回执摘要。移除已被新主线吸收的旧契约补丁前先核对实际输入。
2. 重点复验导入缺证提示与本人重连、首次账号确认和临时排序、模型目录、无法核实的批次、WebKit 终端替换、逐件 H086 和 H101。保留 [6 项共同责任及 HTTP 差异](backend-017-shared.md)的网络和原生调用计数，区分浏览器发起、服务实收及实际写入。合成输入、原生隔离测试、实际设备与跨分支结果分开记录。
3. 收录仍需 INT-018 两组独立可信审计、实际 Linux 和 Windows SSH 目标及其他真实场景证据。Windows 和 Apple Silicon 服务端为另立专项。生产迁移前须验证成套回退与最新授权。本次不签发、不切换服务，跨分支销号由独立联调负责。

详见[后端进度](backend.md#base-09)、[功能复核](backend-017-coverage.md)、[代码质量](backend-017-quality.md)和[逐项台账](backend.jsonl)。

## 2026-12-30 及以前的历史交接

以下输入和状态为对应历史阶段。历史结果见[基线验收](backend-baseline.md)和[BASE-08 回归](backend.md#base-08)。原 [P6 总验收](backend-p6.md)保留[初次盘点](backend-p6.md#initial-review)中未通过的全量审计和全部后续补证。

### INT-024 常用目录

后端修复 `406a5a6d2288925a085192472fec7b0ff98eda7c`。对应联调 `17acf9f2` 的 [INT-024/025 原单](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-024-025.md)。[H060](../../rust/src/directories.rs#L287) 在同页停滞时拒收整页，沿用原游标可再读。跨页回到早先位置时仍返回本页路径及相同的非空后继。[新遍历](../../rust/src/tokens/walk.rs#L21) 独立产生标识，原生游标只存于连接内的加密窗口，保留设备、账号、目标、代次、版本与有效期检查。窗口与 SFTP 分开，最多 160 项、1 MiB，过期或淘汰后须重新首读。

修复前新增[专项](../../scripts/test_rust_directory_admission.py#L64)在 Python 通过，Rust 同页停滞实得 502。修复后按 `315a1e8b` 参考运行 `bash scripts/verify-rust-container.sh --reference "$(git rev-parse 315a1e8b)" directory_admission`，两端通过 11 个 HTTP 操作的模型校验。核对 503 无路径、原位重试、甲乙甲、刷新到正常末页和无创建，Rust 加验 4096 字符位置和跨设备拒绝。Rust 格式、Clippy、游标单测 3 项、构建和专项 Ruff 通过。

联调请在独立目录固定含修复的后端，重建 C、D 并跑 `clients`、`creation-paths`，三内核各桌面及触摸。核对 W11-043 手动再读、W11-044 保留末页新增路径和原选择、隐藏续读并出现提示，刷新与目标代次切换不串页。保留 001、006 原始失败，由联调另行复验和关闭。

### INT-025 执行记录

后端修复 `d203af0ed660a75f85fe633496571f9933af7009`，包含 INT-024。[H109](../../rust/src/catalog/history.rs#L349) 在用户、工作区、目标代次、会话、轮次及归档范围下使用[同一遍历的公开后继](../../rust/src/tokens/walk.rs#L31)。单次聚合中的停滞仍拒绝并返回 409。多页回环仍返回 200 和原先的后继，供两个 Web 在合并前拒收，原位置可手动重试。没有自动重放、恢复历史会话或改变消息页游标。

旧 Rust 在[历史中间轮次](../../scripts/test_rust_history_pages.py#L323)的甲乙甲断言失败。加强跨账号检查时夹具未初始化另一账号，修正夹具后，用隔离 SSH 和主线 `315a1e8b` 分别跑 `test_rust_history_pages.py` 的 `activity_cycle`、`activity`、`sparse`，Python、Rust 共 6 例及 12 个 HTTP 操作模型通过。中间、最新、当前轮次各核对首读范围错误、停滞、回环、手动恢复到尾，位置 30、60 各读两次。同账号另一设备可继续，跨账号、目标、会话、轮次、归档视图、重连后旧位置均拒绝。Rust 格式、Clippy、历史单测 15 项、构建和专项 Ruff 通过。

独立联调同批 C、D 各跑三内核两视口。先用 `integration/paired.py` 选 `creation-paths activity-history activity-earlier`，再另起目录选 `trace-activity-history trace-activity-earlier`，两次保留 `clients` 先导和 `rollup.py` 回读。检查历史中间及最新轮次、实时当前轮次的错误提示、行数与按钮。仅手动恢复后前插、去重、清错并到尾。沿用原生请求计数与零创建断言，保留 001、006 原始结果。

### INT-013 启动即中断

修复 `b340f4cd85275d36ebbc8fb36fe18f0a4c021a01` 处理了可独立复现的信号注册竞态。[停服监听](../../rust/src/main.rs#L44) 在[打印第一个可用地址前](../../rust/src/runtime.rs#L80)就绪，注册失败沿用启动清理路径。[管理员交互](../../rust/src/store/admin.rs#L17) 同样在输出提示前订阅。未延长关停时间或改动联调固定的 PTY 脚本。

原 001 的首次退出值未知。修复前零延迟 PTY 8 轮均正常，但[独立子进程测试](../../rust/src/runtime.rs#L180)在首次轮询前发信号，旧实现实际被 SIGINT 终止，Cargo 退出 101。修复后 SIGINT、SIGTERM 都能在首次轮询前送达，运行时 4 项、管理员单测 1 项、格式、Clippy、构建和原 `service_exit` 通过。调试版另测 4 轮，首次 SIGINT、同状态重启 SIGTERM 各 4 次返回 0，无超时。容器中管理员参考端首次报 `missing prompt`，改用断网 Bubblewrap 原样跑 `test_rust_admin_cli.py`，Python 与 Rust 通过，含 Rust 密码输入中断及终端回显恢复。Windows x64 仅通过冻结依赖的 `cargo check --all-targets` 交叉检查。

独立联调需为新固定来源复核 `integration/exit_lab.py` 的适用范围，在 C、D 分别重放首次可用即 SIGINT、原状态重启即 SIGTERM，各 20 轮，逐次保留两个退出值与超时，不记录终端内容。此修复不能追认 001 的原因。

同批 Linux x64 C、D 候选上额外做了上述复验。[原探针](../../scripts/test_rust_service_exit.py#L61)的隔离副本仅加退出值和超时记录，保留原 5 秒限制、首次立即中断和同状态重启。两组各 20 轮，逐轮结果均为 SIGINT 退出 0、SIGTERM 退出 0，80 次退出未超时。未套用绑定历史批次的结果判定。

### INT-055 工程上传目录绑定

后端修复 `d7758a20c54020416ed3bf16f6e5904b4160449f`。[联调原单](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-055.md)对应主线 [909da767878069954a27dff3ed4c753a3ab77c87](https://github.com/wanguo99/codex-rc/blob/909da767878069954a27dff3ed4c753a3ab77c87/docs/architecture-overview.md#project-upload)。仅采用 H086、H101 及旧客户端规则。参考端从主线 `664b954689de5f6a3b4a6ca1e390cdc24a73bd7d` 的独立归档读取 Python、OpenAPI、测试与原版页面。后端分支保留 BASE-08 的公共源码和契约文件，没有合并主线。

[H086](../../rust/src/catalog/control.rs#L10) 同时读取目录与版本。只有已接入、可核验的根会话和合法目录能取得版本。[版本检查](../../rust/src/operations/project.rs#L102)绑定登录、设备、所有者、工作区、SSH 绑定及配置修订、连接代次、原生账号作用域、会话实例、目录和[目录变更代次](../../rust/src/sessions.rs#L278)。H101 缺头、重头或格式非法均为 422 `PROJECT_DIRECTORY_VERSION_REQUIRED`。失配返回 409 `PROJECT_DIRECTORY_CHANGED`。建临时文件及发布前[复核原生目录和授权](../../rust/src/operations/project.rs#L251)，观察到切换即使已切回也需重选。201 回显原版本、文件名和字节数。旧客户端须升级，不能退回接收时的目录。回退需整套使用前一组匹配版本并暂停工程上传，原错写风险仍在。

固定上述参考提交和同源 Web 构建，在隔离副本运行 `verify-rust-container.sh` 的 `cargo fmt clippy operations::project:: directory_revision build`、`http limits`、`project_boundary`，以及主线上传单测、契约及传输专项。Rust 5 项、Python 8 项、双端 HTTP 和[真实回环 SSH/SFTP](../../scripts/test_rust_project_boundary.py#L127)通过。包括同号跨目标、跨设备、改名不换连接、目录来回、流中切换、首件保留、重选、撤权、同名、超时、取消及无残留。纯 HTTP 夹具首轮等不到工作台扫描，改为明确扫描并核对原生读取，未放宽时限。

[原版 Chromium](../../scripts/rust_input_browser.mjs#L111) 双端通过。分别延迟 H086 的交付及 H101 的接收，覆盖超限转存和批量直传。首件被拒后队列停止，错误大小、错误版本及丢回执都不计成功。独立归档中运行 [Windows 夹具](../../scripts/test_rust_windows_fixture.py#L259) 的 `--project`。最初会话历史不等导致通道计数失败，统一从空历史开始后保留原 SSH 调用断言。两端各验 15 个 HTTP 操作，盘符路径下首件字节正确、下一件切换拒绝，无临时件。此项为模拟，未取得 Windows 实机证据。

联调须选择含公共契约的主线、适配后的新版前端和本修复，按 [015 复验方法](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/015/upload-replay.md) 在新目录重建同批四组。分开记录 H086 晚到、H101 在途、跨件切换、取消、粘贴和手机返回列表，逐件核对两个目录和临时件。保留超时、未到达、未确认与原始失败。旧组 C、D 的其他专项不覆盖这项契约，联调仍待独立复验。

补测提交 `d4f72e44848cc49521ef04d08190e39f23daa2b6` 仅针对主线 `a8653eed4bbdce85d55fce787028794b46df135b` 引入的逐件 H086 读取。该提交的父版本就是 `664b9546`，没有修改 H086/H101 契约。将该版原版 Web 嵌入同一 Rust 实现后，在匹配的独立归档运行 `scripts/test_rust_input_browser.py <binary> --dist <dist> --last-control`。超限确认后截住已经完成的控制回包，切换合成原生目录再交付，核对 H101 携带原版本并返回 409，两处均无落盘。首次误用旧内嵌页面时 Rust 没有这次读取，专项失败。现已在启动时比对实际登录页与所选构建。重新链接后两端通过，旧版本原有浏览器用例也通过。此增量仅涉及验证脚本，未引入其他主线变化。

[主线 c447ec93 的交接复核](https://github.com/wanguo99/codex-rc/blob/c447ec93a3a35ccb3ae53274062eb95837e169ca/docs/progress/integration-fixes.md#L10)确认后端签发、请求头、拒绝和回执一致。该提交仅作交接核对，未更改采用的契约或增加实测结果。

### INT-018 联网审计原始材料，待独立签发

[原单](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/README.md#L71)仍阻塞收录。材料对应后端 `d7758a20c54020416ed3bf16f6e5904b4160449f`，主线 `315a1e8b986f4692015035fe19a591ed0c86f46a`，新版前端 `85902868ee20bcd7247733ec3ba23f9c41fdf8f4`，联调 `17acf9f234c9a2191ea2b77f01a53ca8e215f31a`。本次仅补证，未改变审核代码、受信来源或判定。后续脚本和文档提交不能替换回执绑定的产品提交。

- 2026-12-30 UTC，按[现行审计策略](../../scripts/audit-dependencies.py#L31)用 pip-audit 2.10.1 对运行时锁做联网全量核查。首轮读 PyPI 超时，标准输出为空。新建缓存、延长网络超时后取得 26/26 项，零跳过。原退出码 1，唯一报告项是 Pillow 13.0.0 的 CVE-2026-137940，扫描时修复版本列表为空。复核触发现行条件例外告警，2027-01-15 UTC 起或出现修复版本后不能沿用。不能写成零发现。
- C、D 各用对应的生产依赖运行 `npm --prefix frontend audit --omit=dev --json`，两份原始报告均退出 0、零发现。各自锁的虚拟树总数 164、166，通过[覆盖检查](../../scripts/build/audit_receipt.py#L77)。未扫描 npm 开发依赖或执行 Cargo 漏洞扫描。
- Python、C 的 npm、D 的 npm、Cargo 锁的 SHA-256 依次为 `ffcef309b365a3502fe9c91bd72bb2128ee026e2ea08caf4a211d6bc5e8f87ea`、`4ef7392044e768613e687427022c658b3706a6d12358720e3fc9c1341c38a42d`、`b3a3a66c6fb7ebc66e94da8c53206f93501e657d2579002ac05a1eaf503488e7`、`fd6dd270f6de1d8e53fe6f6ca615a104621f5a7e8fa9c2b97a4c0370866ad185`。已与两组隔离构建输入比对。

交付物在后端副本的 `.local/artifacts/d7758a20c54020416ed3bf16f6e5904b4160449f/INT-018/INT-018-raw.zip`，未入 Git。包含命令、UTC 起止、退出码、原始输出与错误、首次超时、固定来源、复核和门禁结果。传输校验清单不得作为信任摘要。两组未提供受信材料运行现有[回执核验](../../scripts/build/audit_receipt.py#L162)均退出 2，Python、npm 均为 `incomplete`。联调须由独立签发方分别取得 C、D 的可信回执与独立来源的 SHA-256，再按[构建约定](../build-framework.md#L67)用对应固定提交和锁在新目录复验两组完整流程。原失败保留。

### INT-013、INT-024、INT-025 固定候选复验

在独立临时目录用联调 `17acf9f2` 的 `integration/batch.py prepare`、Devtool 0.35.14 的 `build test-integration` 和 `integration/increment.py` 复核 C、D。四个提交与上文 INT-018 相同。批号 `ed71dfb6eb7345cc891c68d47f19ce90`。这两组使用上传契约变更前的 Web，仅用于分页、退出及对应构建输入核对，不能证明 INT-055 通过或完整工程审计完成。

- C 使用原版 Web，运行号 `20261230T143626Z-2ef8e76a4dd74df7869ff945a6c9c532`，程序 SHA-256 为 `52ef63155568f83701318758c7c0b6722ebca847517522279da5a0c21fddec78`。HTTPS 221 个响应通过。
- D 使用新版前端，运行号 `20261230T144109Z-77c9fc116341416985dd8a55a9b0808c`，程序 SHA-256 为 `b244ad19051f0f5b90efb1b9d10d6e366ee8a81237e1bd0c58fb0527a26274fb`。HTTPS 283 个响应通过。

两组都通过认证前 SSH 主机不匹配拒绝、双 WSS 客户端、活跃会话增量与远端审批解决同步。浏览器用 Chromium 158、Firefox 159 和 WebKit 27.2，每种均跑桌面与模拟触摸。独立的 `trace-activity-history trace-activity-earlier` 观察在 C、D 各 18/18 通过，各含 6 个 `clients` 先导。两种执行记录都通过原 200、相同后继、拒收和手动恢复检查，W14-160 至 162 均到达。

原始 `integration/paired.py` 的 `creation-paths activity-history activity-earlier` 与 `clients` 先导在 C、D 各 24/24 通过。每项各 6 个浏览器和视口组合。两套运行分别用 `integration/rollup.py` 回读，逐条核对批号、运行号、资源、退出码和检查标识。目录均到达 W11-042、W11-044 与原生零创建，执行记录均到达历史中间轮和最新轮的 W14-049 以及实时恢复 W14-160。原 001、006 失败不变。以上是后端隔离复验，独立联调仍按原单收录。

另用相同候选及 Chromium 桌面，在一次性夹具的原生断言后打印实际计数，不改变断言或产品。C、D 结果相同。整条常用目录脚本的首页、第一续页和第二续页分别读取 7、2、1 次。执行记录位置 0、30、60 的读取次数，历史中间轮和最新轮各为 3、2、2，实时当前轮为 2、2、2。这些计数只来自该次补测。

W11-043 另做隔离补测。沿用 `creation-paths`，在原第一次续页前增加一次合成原生停滞，返回独有的异常目录和未推进的后继。页面保留前页、已选目录和续取入口，收到 503 `TARGET_READ_UNAVAILABLE` 后呈现提示，未接纳异常目录。手动用原游标再读后提示消失，接着仍须通过 W11-044 和零创建断言。两组三内核双视口共 12/12 通过，第一续页位置含额外停滞共读 3 次。该补测与原脚本分别记录。

### INT-016 导入恢复与失效证明

按联调 [17acf9f2 的分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv)核对本分支 P0、P1。采用主线 [b045dfceacaa3facb88ae7f91a036a4a1b13188e 的四项恢复条件](https://github.com/wanguo99/codex-rc/blob/b045dfceacaa3facb88ae7f91a036a4a1b13188e/docs/architecture-overview.md#imported-connection-recovery)及同提交的隔离 Python 参考。对照主线 [1580973f 的旧记录分类](https://github.com/wanguo99/codex-rc/blob/1580973fc7bf1643377fafa523a8a438d48c102f/docs/progress/integration-fixes.md#L47)，资格须追溯到同一次有效验证，不能只看表是否存在。未升级 BASE-08 或修改 H020、E00、H075 和公共类型。

后端修复 `b652c3764699834fb71c8c6b14a3fb0f75d2dde3`。合成 Python 默认目标导入放行，经本人 H075 验证后，原生账号变化令旧连接失效。修复前，后续一次手动 SSH 认证失败覆盖了可见错误，新登录又发起 SSH 认证。另复现扩展恢复成功后在线切回默认策略，旧轮次号与当前记录不符，账号变化没有清除原操作号。两条路径均已修复。[默认筛选](../../rust/src/targets.rs#L349)要求非空证明操作号，[准入事务](../../rust/src/connections/attempts.rs#L85)按写入顺序核对最后一次成功验证或手动断开。普通失败允许新设备凭有效原证明再试一次。[身份、主机或对象授权变化](../../rust/src/connections/attempts.rs#L301)撤销旧资格。扩展恢复仍按授权轮次处理在途操作。仅有旧密文、时间戳或已清空操作号的记录不能触发默认恢复。

隔离验证用 Linux x64 调试程序、合成普通用户、独立 HTTPS、设备 WSS 和回环 SSH。设置 `DIST` 为原版工作台构建目录，构建 Rust 调试程序后执行 `bash scripts/verify-rust-container.sh --dist "$DIST" --reference "$(git rev-parse b045dfce)" import_recovery` 可复现。[专项](../../scripts/test_rust_import_recovery.py#L60)分组执行 12/12 通过。核对停服原件、隔离副本及放行后工作区和所有者、目标和主机绑定、凭据修订、尝试顺序、恢复策略和原生身份依据。原件未变，旧设备和登录失效。未对真实账号或历史批次副本执行导入。

- 默认 Python 开户有成功验证和已保存密码，`target_recovery` 零行。H020 登录、追加 E00、重启后仅 E00 新增 SSH 认证依次为 0、0、0。[本人完成一次 H075](../../scripts/test_rust_import_recovery.py#L195)后仍为默认策略，三段分别为 1、0、1。启动和普通 GET 未自动拨号。
- 由 Python 正式接口生成扩展授权，密码及专用密钥各建立一条隧道并发布目录。换主机公钥零认证，换原生身份时完成一次 SSH 认证但没有发布目录。撤权、手动断开、关闭恢复、遗忘或替换密码均无自动认证。账号变化后再手动失败，两种策略来源均无额外自动连接，允许本人明确重新验证。
- [回退](../../scripts/test_rust_import_recovery.py#L111)从导入生成的 Python 备份另建隔离目录，对照已停服的 Rust 副本重新核对最新授权。新增验证与恢复记录冲突时仍隔离。撤权组经对账再启动 Python，重新登录和订阅后目标 404、零 SSH。仅覆盖合成连接及其授权，不覆盖新增业务写入倒灌。
- 格式、Clippy、构建、[准入单测](../../rust/src/connections/attempts.rs#L452) 4 项、专项 Ruff 通过。开发中分批通过 `restore_triggers manual_stop connection_retire retry_authority recovery_pause start_claim recovery_start extended_recovery loss_admission recovery_schedule`。保留相同设备失败抑制、新设备有限重试、退避、并发撤权及启动次数约束。

**INT-016 仍阻塞收录。** [010 与前两批](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/migration-review.md)首次自动恢复每批 0/12，显式重连和后续重启各 12/12。缺证旧库首次是否须本人确认及页面提示仍待[所有者裁决](https://github.com/wanguo99/codex-rc/blob/1580973fc7bf1643377fafa523a8a438d48c102f/docs/progress/integration-fixes.md#L48)。未增加自动 H075 或补造身份摘要。独立联调须固定含本修复的新 C、D 候选，分别重放上述三段触发、身份变化、撤权、断开、凭据改变和回退，记录 SSH 认证次数与目录发布。保留默认失败，不能以扩展授权或手动接入抵销。此前 C、D 分页、退出及审计材料仍只对应原固定提交。

### INT-037 等待主线裁决

本次定向核对主线至 `e1f4650e88d3329a648770afbcdfcc199861134f`，没有发现该问题的新裁决。仅检查已分派问题的依赖，未同步无关增量。

**INT-037 待确定首次身份确认的连接代次。** [010 首次确认](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/ranks.jsonl)的同代次接替在 A、B 各 6/6，C、D 各 0/6。[独立撤回复查](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/ranks-retired.jsonl)在 C、D 各 6/6。Rust [核实到身份不匹配](../../rust/src/connections.rs#L190)会撤回旧连接，保留另一设备的正式顺序。须区分首次取得身份和已核验账号变化。主线明确后复验提示、重连、偏好可写范围及临时顺序隔离，不把撤回通过计入同代次接替。

### 基线历史

[BASE-08](backend-baseline.md#base-08-接收端最终回归) 已完成，开发基线升级 8/8。以接收提交 `c8e2930646b3843bef6442ae21f1761d38f58888` 同版重建、采集和检查。Linux x64 的普通 Rust 程序 SHA-256 为 `a15dcc9f29276905c1e5f6f41066b6a9528406e8ac265d77acd5248827b95da3`，与配置 C 的程序逐字节一致。最终交接只改文档。请按[接收端复现](backend-baseline.md#接收端复现)使用固定提交，分开保存每次构建和运行证据。

完整矩阵 235/235 首轮通过，双端覆盖 114/114 个 HTTP 操作，仍有 48 个操作的状态码集合不同。离线质量检查 34/34 通过，工作台 406/406。私有升级与回退 26/26。5 项部分实现仍缺 Windows x64 和 Apple Silicon 实机证据。可信依赖审计和许可复核未完成，24 小时基准及 72 小时长稳暂缓。

[BASE-07](backend-baseline.md#base-07-单向合入后端开发分支) 已将独立副本中验收的 `10e4be5a920892291d126003623dd4ed29235d94` 快进到后端开发分支。根 README 和文档索引保留旧版文字。原第 65 阶段已由 P5、P6 及本轮验收接续，现有有效输入的手动排序和完整设置保存均已通过。查[当前兼容性](backend.md#base-07)。沿用原队列的 886 项历史证据，56 项有本次增量复核，队列外 2 项单列。

开发基线固定到主线 `315a1e8b986f4692015035fe19a591ed0c86f46a`，后端升级前回退点 `dc3b2d55a05ae1e7d5e245beead5f465daf20618`。单向合并 `767bfc8a` 和 `ee2ec121` 分别接入 `e31dde22` 和 `315a1e8b`，均保留两个父提交。原版 Web、Python、主线测试、构建框架、统一清单、两份 v2 契约与生成类型按主线核对。配置 A 用 Python，C 明确选择本分支的 `rust/`。两组都用原版 Web。不要改变其他工作树或将本分支合入主线。

[BASE-06](backend-baseline.md#主线增量) 首次复验 `315a1e8b` 时使用 `2b235c16` 的程序和 `59de606a` 的采集器。[87275764](backend-baseline.md#账号切换与目录扫描) 修正上线后目录扫描覆盖账号变化原因。[c654bc63](backend-baseline.md#重连上线前的账号变化) 补齐上线前等待写锁的处理。`e99790ce` 单独复验[筛选排序](backend-baseline.md#筛选排序和历史通道)，首轮四组失败和补测记录见[独立采集](backend-baseline.md#筛选专项修订后的独立采集)。

第 6 阶段固定程序来自 `2f7e0e27c9f20f70e75ae8a517ddab3515091eb5`。采集提交 [`2afa50f65eba649504190da6f341022fed2df6d5`](backend-baseline.md#筛选重载时的行时间请求) 只改筛选排序专项。之后的 [`3621ea5eaf2f89f20773aa37b50ae3152fcb34fe`](backend-baseline.md#恢复授权夹具的独立端口) 只改重试授权专项的端口选择和校验。`6268b7ad7d64d3f13b54911329631e297ddeed69` 用主线运行器[按模块核对](backend-baseline.md#质量入口按模块运行原版后端测试)。采集版 `bf49fd6a3d18759f3e81a48555b949dfe5027095` 复验[外观首读](backend-baseline.md#登录首读与外观面板)。`1c646a0f` 修正[无浏览器订阅时的目标撤权](backend-baseline.md#授权变化与回执可见性)，`e7e7d467` 把[后续发现](backend-baseline.md#订阅设备与自动附着)绑定到订阅页面和有效设备。`2f7e0e27` 分开核对短暂撤权和连接退役后的操作回执，另核对[更新页面重载](backend-baseline.md#更新页面首个状态请求)。独立 Linux x64 构建程序 SHA-256 `7a2a845b20d987f7bc502237d778f4c76a17a327a17655fe5eae0ae04ff085d3`，与原版 Web 的 C 构建一致。原版 Web 的[二次阅读时序](backend-baseline.md#二次阅读与排序回执)单独保留。

`bf49fd6a` 的全新矩阵 235/235 一次通过，严格汇总退出 0。双端覆盖 114/114 个 HTTP 操作，48 个状态码集合存在差异，H029 旧待办计数和 H054 损坏批次继续按场景单列。详见[逐轮汇总](backend-baseline.md#固定程序的完整矩阵)。新版独立质量检查首轮触屏排序超时，复跑工作台 406/406、34 组离线检查全部通过。Rust 499 项通过、4 项默认忽略。总入口因 Python 和生产 npm 可信审计缺证而退出 2。

原 942 项全部复核，937 项已实现，5 项部分实现。第一版复核 31 项增量并给另 3 项补证，冻结于 `61ff1bda`。第二版清单只变更 F24-094，另根据实际程序和专项的修改补证。[台账提交](backend-baseline.md#本轮台账核销) `867baa71` 核对 BASE-06 在 1,442 行追加的 65 条，涉及 58 个编号、375 处定位。原队列内 63 条、56 个编号、363 处，严格审计累计 1,138 条更新、3,276 处定位。队列外 F07-014 和 F21-005 各 1 条、6 处单验。实机缺证、依赖审计、许可核对及暂缓的长稳单列。

历史 [9b68fa97 增量](backend.md#main-9b68fa97) 对应 Rust `5fb81176`。最新原版 Web 重新验证了计划报告、有效清单保留、活动轮次和偏好慢读。保留 Python 在真实浏览器重新生成计划后提前提示轮次结束的参考失败。

## 原 84 阶段交接记录

按[主线统一清单](../product-inventory/README.md)和[后端进度](backend.md)逐项迁移 942 项差距，保留原版前端、Python 后端、主线测试、[OpenAPI](../api-v2.json)、[事件契约](../events-v2.json)及生成类型。Rust 单独服务原版工作台，不能把缺失功能委托给 Python。两端使用各自独立的测试数据，在同一契约下比较结果。

- 接手时从 `origin/feature/rust-rc-backend` 获取完整历史。P5-07 实现为 `f0491a6f`。P5-06 实现为 `225e0802`。P5-05 实现为 `8497d502`。P5-04 实现为 `ae19af4a`。P5-03 实现为 `fc100dc1`。P5-02 实现为 `a773959a`。P5-01 实现为 `ce9f0ca2`。P4-10 实现为 `ef5b9f3b`。P4-09 实现为 `24848e10`。P4-08 实现为 `c1b78977`。P4-07 实现为 `e671629d`。P4-06 实现为 `1846fcc3`。P4-05 实现为 `4ae79890`。P4-04 实现为 `1fe404be`。P4-03 实现为 `b1a1e7ae`。P4-02 实现为 `d3feafed`。P4-01 实现为 `91c73be4`，匿名认证修正与复测候选为 `19759d98`。P3-06 实现为 `e9fd10f3`，夹具修订为 `bf63be1c`。P3-05 实现为 `66205fee`，P3-04 实现为 `5385d29f`，P3-03 实现为 `7d0ec74f`，P3-02 实现为 `7f5b22e6`，P3-01 实现为 `b57cbc66`，容器脚本为 `dd305b08`。P2 阶段记录提交为 `e2b54c3`，Linux 候选源码为 `b8bea54`，详情测试的时序修正为 `19695e0`。三个提交均需保留。切勿从未含本轮实现的起点重新开发。
- P6-10 历史产品基线 `ee625a36`，统一清单 `96bfb982`，Rust 分支起点 `e568f091`。程序版本 0.0.4，内嵌原版 Web 0.0.5，中央库 schema 25，Rust 个人库版本 8。
- 先读 [README](../../README.md)、[文档索引](../index.md)和[并行开发边界](../rust-parallel-handoff.md)，再查[逐项台账](backend.jsonl)和[批次记录](backend.md)。旧依据通过 `--baseline p6-10` 复现。默认入口读取本页顶部的开发基线。
- 只在独立开发副本中构建、测试和回退。不得访问实际用户库或真实会话，不连接维护服务 7002 或预览服务 8001，不操作另一前端工作树，不重启共享 Daemon。代码仅推送至该功能分支。预览保持常驻。本机临时文件只用 `/builder/RAN` 下的私有目录，用完清理。禁止写宿主机 `/tmp`。只在断网容器内把夹具或 CLI 的固定临时路径映射到私有目录。

### 数量与证据

第 84/84 阶段 [P6-10](backend.md#p6-10) 已核对。本轮复核 **942/942**，已实现 **937**，部分实现 5，未进入本轮 0，待收尾 5。

| 范围 | 批次复核 | 已实现 | 部分实现 | 阶段候选与证据 |
| --- | ---: | ---: | ---: | --- |
| P0 启动、账号、授权和操作可靠性 | 154 | 150 | 4 | [7a58831](backend-p0.md) |
| P1 SSH、身份与恢复 | 136 | 135 | 1 | [56f4fb5](backend-p1.md) |
| P2 会话发现、阅读和订阅 | 110 | 110 | 0 | [b8bea54](backend-p2.md) |
| P3 会话操作、文件、消息与人工响应 | 123 | 123 | 0 | [e9fd10f3](backend-p3.md) |
| P4 内容、计划、目标、模型与账号 | 147 | 147 | 0 | [ef5b9f3b](backend-p4.md) |
| P5 个人偏好、多端协同、移动端与终端 | 150 | 150 | 0 | [4fe6e774](backend.md#p5-12) |
| P6 运维、安装、备份、恢复与发布 | 122 | 122 | 0 | [73ec75f6](backend.md#p6-10) |
| 累计 | **942** | **937** | **5** | 1075 条增量记录，2913 处源码定位 |

全部 942 项均有本轮实施记录。已实现 937、部分实现 5、未实现 0、占位实现 0。原始 940 项加 [F21-140](backend.md#f21-140) 和 [F21-141](backend.md#f21-141)，保留原序号。F23-045 在 [P2-03](backend.md#p2-03) 补齐，历史报告维持当时统计。

## P6-10 验收回顾

最近实现 `73ec75f6`。补测脚本 `2453054d`、`6e4e4fa4`。最后一项 F24-161 使用 `9dd9113e` 的已标记前版做双读、验签更新、新装及回退，26/26 个切换场景通过。单文件 `74829cb3…` 的 235 组回归中 234 组首次通过，目录浏览器组同摘要单独复测通过。原版工作台 397/397，双端 HTTP 成功模型 114/114。详见 [P6 总验收](backend-p6.md)。

全部阶段的分批复核到此结束。后续按[原生设备清单](../rust-rc-server.md#原生设备验收清单)补实机记录，另行核对审计回执和许可文本。保留 H029、H054、关停差异、两个旧冒烟失败及主线参考失败。24 小时基准与 72 小时长稳暂缓。未部署或创建正式发行。

已复核且仍需补证的功能为 F01-010、F01-049、F01-050、F01-051、F05-033。

各小批验证变更和直接依赖，P5-12 与 P6-10 分别完成大阶段回归。原始失败和复测独立记录。

### 第 70 阶段的实现入口

以下保留第 70 阶段接手时的检查点。完成项、原始差异与复现见 [P5-08](backend.md#p5-08)。

- 对照 [Python 外观模型](../../backend/codex_rc/server/appearance.py) 和 [Rust 个人设置](../../rust/src/preferences.rs)。菜单两字段与 `planStageOrder` 已接入。补充 `chatSwipeLeft` 的 plan、menu 两值，默认 plan。按原顺序保存 `chatButtons` 的 plan、terminal、planMode，空数组表示全部隐藏。保留旧客户端省略继承、显式非法值 422、旧修订 409 和损坏存档 503。更新 [个人库迁移清单](../../rust/src/store.rs) 与 [结构定义](../../rust/src/store/bootstrap.rs)，同时验证 7 升级、只读检查不升级、旧版本回退和 F21-062。旧 JSON 不得包含新布局字段。用 [菜单事务](../../scripts/test_rust_session_menus.py)、[布局与通知](../../scripts/test_rust_workspace_presence.py) 的 layouts、[完整差异](../../scripts/rust_diff.py) 验证，保留原有 H016 断言。
- F21-126 区分已验证的账号变化与同代次下较新的未知身份。检查 [原生身份证明](../../rust/src/rpc/identity.rs) 内两类证据的时间、[连接](../../rust/src/connections.rs) 与[排序提交](../../rust/src/preferences/order.rs)。建议在 [双目标脚本](../../scripts/test_rust_order.py) 独立场景中挂起第二个目标的最终账号复核，用第一目标另一次读取产生较新的空身份观测。释放后应整组拒绝，数据库、连接代次及通知计数不变。P5-07 已验证第二目标查目录时第一目标实际切换账号。
- F21-092、F22-025 复核 [通知撤回](../../rust/src/notifications/delivery.rs) 的主体隔离。现有 `mute_changed` 接收目标和会话，需实测另一用户保存同名离线勿扰是否影响原所有者的待发项或跳转票据。菜单顺序变化不得撤销提醒。复用[断网推送夹具](../../scripts/test_rust_push_delivery.py)，在容器回环测试四类事件、前台、静音、订阅撤销和备用渠道。F14-014、F16-040 分别补布局修订和关闭阅读同步后的旧页保护。
- F20-036、F20-041 与 F21-140、F21-141 可扩展 [移动浏览器驱动](../../scripts/rust_terminal_browser.mjs) 和 [SSH 夹具](../../scripts/test_rust_terminal_browser.py)。分别测试粘贴取消、确认和独立开关，探测失败保留状态、成功发现同槽替换后不自动接入。用两个浏览器上下文验证保存、隐藏全部快捷键、恢复默认、左滑、取消及归档回退。手机视口与实机分列。
- F01-029 已在 [P6-02](backend.md#p6-02) 完成关停和指标回执，F09-069、F09-078、F09-082 的排序交互见 [P5-11](backend.md#p5-11) 与 [P5-12](backend.md#p5-12)。P6 管理员更新入口已接入[更新控制面](../../rust/src/updates.rs)。签名程序切换、回退与显式离线导入见 [P6 安装和恢复](backend-p6.md#安装迁移和回退)。

### 第 75 阶段的实现入口

[P6-01](backend.md#p6-01) 复验 H006、H027、H029、H036 和 H037。`managed:true` 要求当前管理员 ID 在 Rust 私有策略内。显式 `managed:false`、`portable:true` 只开放管理员查询和通知设置，不能安装。状态及任务按各自阶段复验。旧记录的 `cffdbc99` 仅为部分实现。

### 第 76 阶段的实现入口

固定候选用 `bash scripts/container-build-rust.sh build` 生成。`--package-info` 已按内嵌资源逐项计算并复验。线上快照按库独立一致，`prepare-upgrade` 只处理合成旧 Python 副本。正常启动只使用 Rust 专属目录。独立的 `import-python` 检查和放行步骤见 [P6-05](backend.md#p6-05)、[P6-07](backend.md#p6-07)。

### 本机验证入口

保留现有 `.venv`、`rust/target`、原版静态资源及浏览器缓存。先检查权限与镜像，切勿在同一目录并行运行两个负责写入的会话。开发机的 `.local/verify/`、项目级本地信任规则与镜像均未提交。执行本地脚本前核对内容和路径。按[当前版本复现](backend-baseline.md#当前版本复现)从受测提交生成 `DIST`。旧缓存的首页可能与新程序不符，显式传入新目录，保留原缓存。

```bash
docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0
test -f "$DIST/index.html"
bash scripts/verify-rust-container.sh --dist "$DIST" cargo fmt clippy personal preference ssh::terminal notifications build
bash scripts/verify-rust-container.sh --dist "$DIST" schema
bash scripts/verify-rust-container.sh --dist "$DIST" session_menus order terminal_poll
bash scripts/verify-rust-container.sh --dist "$DIST" push
```

最后一条只运行隔离 TLS 推送夹具。浏览器使用[本次隔离命令](backend-baseline.md#当前版本复现)和对应的原版 Web。保留 `.local/verify/src/frontend/dist`、`.venv`、`rust/target` 和 Playwright 缓存。固定候选须核验二进制、来源、版本与构建凭据。

以下为原预览机交接记录，本批没有访问该实例。预览由独立用户服务 `codex-rc-rust-preview-8001.service` 维护。2026-12-29 只读复查仍为 P3-01 `b57cbc66`，二进制 SHA-256 为 `19ac8f0015e2f0d441054819ab02692d9c34effdc547e08fcdeb16927a0253ef`。服务已启用，自动重启计数为 0，回环与局域网的登录页和就绪均 200，匿名目标列表 401。该实例与当前开发候选分开，勿用作测试或直接升级其状态。

### P3-01 已复核范围

[401–424 的原始要求](../product-inventory/gaps/P3.md#wave-1)对应 24 个 F 编号。以下按清单顺序列出检查点。H 是 HTTP 操作，W 是工作台交互，F 是产品功能。先从指定 F 的 `when`、`flow`、`failure`、`accept` 和关联检查还原完整场景，再决定哪些入口需要改动。

| 顺序 | 功能编号 | 先核对的入口与验收边界 |
| --- | --- | --- |
| 401–406 | F11-001、008、027、028、030、037 | H060～062、H081、H101。常用目录从当前账号取，核对受限环境、Windows 路径、设备及文件名。上传仅指向已接入会话自己的工作目录 |
| 407–413 | F10-001、008、017、021、023、024、029 | H045、H070、H105、H082、H087、H083、H053。核对手动重挂、派生引用、归档或删除发出前竞争、删除回调仅一次，以及批次原子登记 |
| 414–418 | F12-006、010、011、013、014 | H096、H093、H045、H067、H086。按 Unicode 检查文本，验证写入条件和设备输入版本。中断仅作用于明确的当前轮，重复提交最多派发一次 |
| 419–421 | F13-001、023、029 | H028、H094、H096。对齐部署限制，图片只标识原生位置，按声明的格式调用栅格解码器。验证拒绝不产生投递 |
| 422–424 | F15-001、010、047 | H070、H091、H068、H092。按环境读待办，重放不重复入队。拒绝或结果未知后核对卡片修订，打开聊天不能解决待办 |

P3-01 开始时共 28 个不同的直接前置编号，其中五项为部分实现。F11-027 联验 F01-045，F13-001 联验 F01-038、F01-041、F01-044，F13-029 联验 F01-042。上述五项均已核销。F01-038 见 [P5-01](backend.md#p5-01)，F01-045 见 [P3-06](backend.md#p3-06)。

复现 P3 结果可运行 [P0 路由](../../scripts/test_rust_p0_routes.py)、[上传边界](../../scripts/test_rust_project_boundary.py)、[写出前检查](../../scripts/test_rust_final_guard.py)、[回执竞争](../../scripts/test_rust_receipt_races.py)和[双设备重连](../../scripts/test_rust_live_reconnect.py)。该轮结果及复现见 [P3-01](backend.md#p3-01)。

## 代码入口和容易遗漏的约束

| 关注点 | Rust 入口 | 接手时保留的行为 |
| --- | --- | --- |
| 服务、路由、静态文件 | [main.rs](../../rust/src/main.rs)、[web.rs](../../rust/src/web.rs)、[assets.rs](../../rust/src/web/assets.rs)、[stubs.rs](../../rust/src/stubs.rs) | Tokio、Axum、rustls，构建时内嵌原版工作台。新路由有完整的鉴权、成功、拒绝和故障测试后才移出占位登记 |
| 身份、授权、持久化 | [auth.rs](../../rust/src/auth.rs)、[targets.rs](../../rust/src/targets.rs)、[store.rs](../../rust/src/store.rs)、[preferences.rs](../../rust/src/preferences.rs) | SQLx 与 SQLite。Web 身份、设备、工作区、目标、SSH 账号、连接代次和原生账号分别核验。管理员没有隐含目标权限 |
| SSH 与 App Server | [connections.rs](../../rust/src/connections.rs)、[ssh.rs](../../rust/src/ssh.rs)、[rpc.rs](../../rust/src/rpc.rs)、[history.rs](../../rust/src/rpc/history.rs) | russh 验证主机与账号，固定通道连接已有共享后台。主通道、独立历史通道和交互终端相互隔离。普通读请求不触发登录或恢复 |
| 目录、附加、历史 | [scan.rs](../../rust/src/catalog/scan.rs)、[attachment.rs](../../rust/src/sessions/attachment.rs)、[history.rs](../../rust/src/catalog/history.rs)、[detail.rs](../../rust/src/catalog/detail.rs) | 区分已核验活跃根、子代理、历史和归档。保留原生 threadId，不能按历史查询结果自动恢复。页面游标不得跨范围使用 |
| 实时流与阅读 | [events.rs](../../rust/src/events.rs)、[恢复判断](../../rust/src/events/live/recovery.rs)、[增量处理](../../rust/src/sessions/live.rs)、[缓存](../../rust/src/sessions/cache.rs) | 每设备、每流独立前驱与重置。切换只订阅当前选区，活动不占正文序号。已完成和跨省略区的增量不得改变可见前缀 |
| P3 文件与消息 | [directories.rs](../../rust/src/directories.rs)、[limits.rs](../../rust/src/operations/limits.rs)、[messages.rs](../../rust/src/operations/messages.rs)、[interaction.rs](../../rust/src/interaction.rs) | 目录选择签名、SFTP 与原生元数据复查。只接受明确用户动作。不要用普通消息代替审批、问答或运行中补充 |
| 写入与结算 | [operations.rs](../../rust/src/operations.rs)、[准入](../../rust/src/operations/admission.rs)、[写入队列](../../rust/src/operations/writer.rs)、[回执](../../rust/src/operations/receipts.rs)、[恢复](../../rust/src/operations/recovery.rs) | 登记、限额和操作 ID 去重在同一短事务。发送前复核身份与对象，事务内不等待原生网络。结果未知只可核对，不能重放 |

[占位清单](../../rust/src/stubs.rs)的三组列表均为空，管理员更新 GET/POST 由 `rust/src/updates.rs` 处理。独立终端 WSS 默认关闭。H114 已验证双目标整组提交、竞争和通知。`--package-info` 与程序及 Web 的构建摘要分别核对。

## 交接时的验收边界

- [P6 同候选报告](backend-p6.md)列出 114 个 HTTP 操作的成功模型、升级与回退、双客户端实测、主线参考差异及原始失败。缺独立 Python 和 npm 依赖审计回执，质量门禁退出 2。另有 5 处标准许可文本替代需人工核对。
- [P5 同候选报告](backend-p5.md)记录完整面板、H114 整组排序、回执、异步已读、双客户端、个人库 3 和 7 分别升 8 以及回退。

- [P4 同候选报告](backend-p4.md)包含 147 项复核、原生双客户端、个人库 2 升 3 和恢复。按最新要求暂缓长稳测试，未作通过结论。

- [P3 同候选报告](backend-p3.md)记录 Linux x64 单文件、146 组采集、接口状态、双客户端和复现步骤。296 项 Rust 测试通过。原版 Python 998 项通过、9 项 Windows 专项跳过，原版前端八组检查通过。P0、P1、P2、P3 双端成功模型分别为 45/45、25/25、15/16、26/26。不同阶段可能引用同一操作。
- 合成双设备在原版 Chromium 阅读同一线程，分别验证重合窗口零补页、有缺口时自动两次后停止、手动补齐、保留草稿及锚点、切换不串流。断网 CLI 0.180.0 的原生双客户端另测问题、审批、撤销和恢复，不能替代实际平台或长稳。
- 原版前端在两段合并且同一条目被整体改写时可能暂留旧文字，下一个增量使用新快照内容。保留[触发条件和观察结果](backend-p2.md#重连与有限补读)，未改前端。
- Linux x64 先验收。Windows x64 与 Apple Silicon 通过交叉构建与合成目标专项。缺 Windows、Apple Silicon 实机和官方 Apple SDK 验证。接手时依[平台清单](../rust-rc-server.md#原生设备验收清单)分列证据。
- [P3 回退演练](backend-p3.md#隔离回退)验证中央库仍为 25，**个人库从 1 升到 2**。旧程序拒绝新版个人库。配套使用升级前整套状态副本与旧程序。此演练只用合成 Rust 状态，P6 已另验离线 Python 合成副本的显式导入。

| 仍需保留的差异 | 复核要求 |
| --- | --- |
| H054、H101 在 P2 为占位 422，P3-01 合法查询 200、上传 201 | P3 已验成员中断、改传和错误回执。损坏批次 Rust 返回 404，Python 可返回成员。H101 结果不明只提示核对目的目录 |
| H016 原始完整面板 422 | [P5-08](backend.md#p5-08) 已实测两端 200，完整差异退出 0。 |
| H114 在 P4 为 405 | P5 验证匿名 401、单目标和跨目标合法 200、失败无部分提交。曾经的 H016 差异已修复。 |
| 原冒烟要求 403 时收到 409，原生旧探针紧接 202 读取时收到 409 `TARGET_OFFLINE` | 保留这两个独立非零结果。与等待就绪后的双客户端正向通过分别记录 |
| 保留空闲 HTTPS 时 Python 停止期间多一次认证，Rust 零次 | F07-043 已在 P5-04 补证，保留原夹具 keepalive 的非零记录与断言 |

详情夹具曾在移出当前账号目录后仍断言可读，复扫与读取存在竞争。使用 `19695e0` 及以后版本的 [H094 夹具](../../scripts/test_rust_item_detail.py)分开验证持有实时授权和撤出后拒绝。[首轮记录](backend-p2.md#首轮异常与复核)还列出了隔离进程启动和两个浏览器时序失败。遇到异常保留日志，先用同一个二进制和原断言单独复现。

## 历史部分实现项

以下列出第 69 阶段遗留的 12 项及后续结果。5 项待实机补证，另外 7 项已有专项结论。原始 `depends` 和 `joint` 保持不变。同项在后续批次完成时向原 F 号追加证据，不重复增加任务数。

| 原阶段 | 功能编号 | 补证结果与缺口 | 联验批次 |
| --- | --- | --- | --- |
| P0 | [F01-010](../product-inventory/gaps/P0.md#task-f01-010)、[F01-049](../product-inventory/gaps/P0.md#task-f01-049)、[F01-050](../product-inventory/gaps/P0.md#task-f01-050)、[F01-051](../product-inventory/gaps/P0.md#task-f01-051) | Windows 普通账号的有效令牌、系统卷、目录权限、NTFS 别名、重解析点和 Winsock 排他性。Apple Silicon 实机启动 | 各平台专项，P6 汇总 |
| P0 | [F01-029](../product-inventory/gaps/P0.md#task-f01-029) | 已补启动、关停故障与指标任务的生命周期和持久回执 | [P5-12](backend.md#p5-12)、[P6-02](backend.md#p6-02) |
| P1 | [F05-033](../product-inventory/gaps/P1.md#task-f05-033) | Windows 实机核对 ACL、主机公钥、启动账号和 SID | Windows 专项，P6 汇总 |
| P2 | [F09-069](../product-inventory/gaps/P2.md#task-f09-069)、[F09-078](../product-inventory/gaps/P2.md#task-f09-078)、[F09-082](../product-inventory/gaps/P2.md#task-f09-082) | 已补跨账号分组、两端显示方式独立、筛选和隐藏位置不变 | [P5-11](backend.md#p5-11)、[P5-12](backend.md#p5-12) |
| P2 | [F14-014](../product-inventory/gaps/P2.md#task-f14-014)、[F16-040](../product-inventory/gaps/P2.md#task-f16-040) | 已补完整面板、布局修订和关闭同步保护旧进度 | [P5-08](backend.md#p5-08) |

## 84 阶段执行顺序

<details>
<summary>第 1～46 阶段已复核，展开查看原顺序</summary>

| 阶段 | 批次 | 状态 |
| ---: | --- | --- |
| 1 | 统一清单、技术评审及迁移依赖分析 | 已完成 |
| 2 | P0-00 隔离基线 | 已完成 |
| 3 | P0-01A 启动边界 | 已完成 |
| 4 | P0-01B 个人认证与审计 | 已完成 |
| 5 | P0-01C 账号与邀请基础 | 已完成 |
| 6 | P0-01D 工作区归属和审计 | 已完成 |
| 7 | P0-02A 配置和 HTTP 防护 | 已完成 |
| 8 | P0-02B 账号生命周期 | 已完成 |
| 9 | P0-02C 邀请与找回设置 | 已完成 |
| 10 | P0-02D 事务授权与审计分页 | 已完成 |
| 11 | P0-03A 首启与状态保护 | 已完成 |
| 12 | P0-03B 角色变更与目标授权 | 已完成 |
| 13 | P0-03C 操作去重、控制摘要和读取预算 | 已完成 |
| 14 | P0-04A 服务预检、原版工作台与部署限额 | 已完成 |
| 15 | P0-04B 登录、离职、离线管理和绑定归属 | 已完成 |
| 16 | P0-04C 操作登记、并行限制与执行标识 | 已完成 |
| 17 | P0-04D 专用写入、精确回执和崩溃恢复 | 已完成 |
| 18 | P0-04E 读取合并和发送前复核 | 已完成 |
| 19 | P0-05A 受控关停与更新通知 | 已完成 |
| 20 | P0-05B 登录保护、公开注册与在线授权 | 已完成 |
| 21 | P0-05C 回执查询与人工核对 | 已完成 |
| 22 | P0-05D 确认与故障结算 | 已完成 |
| 23 | P0-06 取消、设备切换与迟到确认 | 已完成 |
| 24 | P0-07 自助注册与找回核验 | 已完成 |
| 25 | P0-08 密码重设与阶段验收 | 已完成 |
| 26 | P1-01 环境准入与连接容量 | 已完成 |
| 27 | P1-02 申请、通道与账号识别 | 已完成 |
| 28 | P1-03 审批、凭据和历史隔离 | 已完成 |
| 29 | P1-04 撤权、保存密码和单次启动 | 已完成 |
| 30 | P1-05 认领与健康复用 | 已完成 |
| 31 | P1-06 直接登记与轮换准备 | 已完成 |
| 32 | P1-07 密钥切换与恢复触发 | 已完成 |
| 33 | P1-08 默认恢复与策略 | 已完成 |
| 34 | P1-09 恢复期间授权与预算 | 已完成 |
| 35 | P1-10 持久化扩展恢复进度 | 已完成 |
| 36 | P1-11 扩展恢复与 P1 联验 | 已完成 |
| 37 | P2-01 目录准入与 WSS 握手 | 已完成 |
| 38 | P2-02 允许列表与事件恢复 | 已完成 |
| 39 | P2-03 活跃优先与阅读起点 | 已完成 |
| 40 | P2-04 目录刷新与历史首屏 | 已完成 |
| 41 | P2-05 接入快照与历史续读 | 已完成 |
| 42 | P2-06 实时投影与阅读定位 | 已完成 |
| 43 | P2-07 增量与落盘合并 | 已完成 |
| 44 | P2-08 增量协商与缓存回收 | 已完成 |
| 45 | P2-09 前驱与缺口识别 | 已完成 |
| 46 | P2-10 有限补页与 P2 联验 | 已完成 |

</details>

### 第 47～84 阶段

以下保留第 47～84 阶段的原始任务与检查要求。最终数量见[数量与证据](#数量与证据)。点击批次编号可查看主线条目、依赖和验收条件。

### P3 会话操作、文件、消息与人工响应（123 项）

依赖 P2。复用同一共享后台。双客户端分别验证提交、撤销授权、终端抢先解决、断线后查回执和结果未知。永久删除只用合成目标。

| 阶段 | 批次 | 清单序号 | 项数 | 完成条件 |
| ---: | --- | --- | ---: | --- |
| 47 | [P3-01](../product-inventory/gaps/P3.md#wave-1) 会话准入、消息与待办 | 401–424 | 24 | 核验常用目录、跨平台路径、工程上传、会话管理和删除诊断。批次原子登记，输入版本按设备校验，重放不重复入队。 |
| 48 | [P3-02](../product-inventory/gaps/P3.md#wave-2) 目录签名与操作预检 | 425–457 | 33 | 核验安全子目录、上传临时文件、重命名、归档、引用去重及批次回执。发送前核实会话、图片能力和待交互版本，索引不完整保留并禁用卡片。 |
| 49 | [P3-03](../product-inventory/gaps/P3.md#wave-3) 创建、并发发送与子代理 | 458–484 | 27 | 验证单级子目录、创建结果、取消归档、批量归档、流式长度与图片重编码。多设备发送保持顺序，子代理响应前重查归属。 |
| 50 | [P3-04](../product-inventory/gaps/P3.md#wave-4) 管理写入与人工响应 | 485–510 | 26 | 核验首次命名、模型、上传不覆盖、连发排队、图片输入、审批和逐题作答。终端抢先解决后拦截旧回答，永久删除仅做合成验收。 |
| 51 | [P3-05](../product-inventory/gaps/P3.md#wave-5) 混合输入和异步互斥 | 511–520 | 10 | 合成验证批量永久删除，核验工程上传、图文文件混合、保密题及异步答案排队。关闭与作答互斥，按账号或代次限定关闭记录。 |
| 52 | [P3-06](../product-inventory/gaps/P3.md#wave-6) 附件改传与 P3 联验 | 521–523 | 3 | 超限附件经明确确认才改传，H101 无业务操作 ID，丢包提示核对目的目录且不自动重传。重连恢复已关闭问题，双客户端验证撤权、过期及未知结果不重放。 |

### P4 内容、计划、目标、模型与账号（147 项）

依赖 P3。对计划模式、只创建目标和明确启动进行分支验收。模型只作用于后续轮次。向 P5 提供可复核阶段，保留原终端对同一 Thread 的使用。

| 阶段 | 批次 | 清单序号 | 项数 | 完成条件 |
| ---: | --- | --- | ---: | --- |
| 53 | [P4-01](../product-inventory/gaps/P4.md#wave-1) 活动、计划和账号读取 | 524–544 | 21 | 核验角色、执行输出、耗时和敏感错误过滤。按原生派生关系读取任务与阶段，区分模型、权限、共享账号及额度状态。 |
| 54 | [P4-02](../product-inventory/gaps/P4.md#wave-2) 阶段、模型与活动分页 | 545–581 | 37 | 验证阶段交接及加密保存、方案终稿、目标回执、长目标分流和配置继承。核对模型分页、用量窗口、签名活动续读与实时合并。 |
| 55 | [P4-03](../product-inventory/gaps/P4.md#wave-3) 子代理、计划工具和额度 | 582–611 | 30 | 核验只读子对话、方案版本、长目标附件授权及计划工具单字段写入。模型、Fast 和权限按明确操作分别生效，额度恢复须经复查。 |
| 56 | [P4-04](../product-inventory/gaps/P4.md#wave-4) 目标编辑与状态竞争 | 612–636 | 25 | 验证子会话游标、目标同秒冲突、草稿保护、输入队列、配置回读与用量顺序。新旧目标不混用，静默读取不覆盖编辑。 |
| 57 | [P4-05](../product-inventory/gaps/P4.md#wave-5) 目标生命周期与模式切换 | 637–648 | 12 | 覆盖仅创建、编辑、暂停、恢复、清除和 Plan 切换。区分目标确认与实际启动，核验重拟意图、版本及原会话应用条件。 |
| 58 | [P4-06](../product-inventory/gaps/P4.md#wave-6) 创建并开始与目标重拟 | 649–660 | 12 | 验证明确启动、模式通知、原生末轮和输入队列。重拟前后复核空闲与目标版本，区分讨论方案修订和执行请求。 |
| 59 | [P4-07](../product-inventory/gaps/P4.md#wave-7) 按方案启动与暂停订阅 | 661–664 | 4 | 先退出 Plan，再核对两笔写入的关联。分别追踪方案和进度请求，单会话暂停订阅须可确认和取消。 |
| 60 | [P4-08](../product-inventory/gaps/P4.md#wave-8) 指定会话退订 | 665–666 | 2 | 仅退订当前 RC 客户端选定的会话。明确拒绝与结果未知分开处理，不干扰原终端和其他客户端。 |
| 61 | [P4-09](../product-inventory/gaps/P4.md#wave-9) 卸载等待与恢复 | 667–668 | 2 | 等待期间限制冲突操作，超时或出现新活动后按条件恢复监控，不重复退订。 |
| 62 | [P4-10](../product-inventory/gaps/P4.md#wave-10) 手动恢复与 P4 联验 | 669–670 | 2 | 跨目录缺口维持退订约束，卸载后保留选择并由用户手动恢复原线程。确认无自动新轮次，阶段顺序与 P5 联验。 |

### P5 个人偏好、多端协同、移动端与终端（150 项）

依赖 P2、P3，阶段排序与 P4 联验。完整设置、列表排序和未知回执要用原版工作台跨设备复测。终端仅在打开全局开关且用户主动请求后走独立 SSH PTY。

| 阶段 | 批次 | 清单序号 | 项数 | 完成条件 |
| ---: | --- | --- | ---: | --- |
| 63 | [P5-01](../product-inventory/gaps/P5.md#wave-1) 个人库、通知与终端入口 | 671–690 | 20 | 验证偏好和目录独立读取、自动已读、菜单排列、订阅归属和通知去重。终端默认关闭，启用后独立核验设备与身份。 |
| 64 | [P5-02](../product-inventory/gaps/P5.md#wave-2) 个人库初始化与通知渠道 | 691–710 | 20 | 验证建表事务、旧外观转换、批量已读、删除清理和排序容量。隔离测试系统推送与 Bark，限制出口。核验终端首帧与页面容量。 |
| 65 | [P5-03](../product-inventory/gaps/P5.md#wave-3) 跨端冲突与终端认证 | 711–726 | 16 | 核验修订冲突、置顶与删除竞争、旧序位读取及排序整组授权。通知展示前重验身份，终端独立 SSH 认证并隔离持久实例。 |
| 66 | [P5-04](../product-inventory/gaps/P5.md#wave-4) 排序分区与终端传输 | 727–741 | 15 | 验证批量置顶、跨目标序位、容量及整体超时。核验推送优先级、Linux 目录、Windows 临时终端、双向字节背压和降级提示。 |
| 67 | [P5-05](../product-inventory/gaps/P5.md#wave-5) 等待后复核与终端输入 | 742–768 | 27 | 个人库重试前重查身份、代次、修订和删除标记，保留隐藏行序位。验证终端目录回退、调整尺寸、空闲断开、粘贴及控制帧，不记录正文。 |
| 68 | [P5-06](../product-inventory/gaps/P5.md#wave-6) 阶段顺序与多终端 | 769–780 | 12 | 独立保存计划排序，旧客户端省略时保留。核验排序分区、目录归属和新序位，验证终端槽位、精确重连、脱离、确认结束及手机输入。 |
| 69 | [P5-07](../product-inventory/gaps/P5.md#wave-7) 设置原子提交与排序复核 | 781–788 | 8 | 菜单与外观整笔提交或回滚。复核所有目标账号、隐藏行容量、删除标记和旧版顺序，验证终端状态手动刷新与前台轮询。 |
| 70 | [P5-08](../product-inventory/gaps/P5.md#wave-8) 完整设置与新增聊天偏好 | 789–808 + F21-140、F21-141 | 22 | 验证 H015/H016 五个新增字段、默认值、省略、空数组、过期修订和回执丢失。联验阶段顺序、手机左滑、按钮显隐、勿扰与粘贴偏好，消除合法请求 422。 |
| 71 | [P5-09](../product-inventory/gaps/P5.md#wave-9) 跨目标事务与跨端同步 | 809–813 | 5 | 补齐 H114 多目标整笔落库和冲突回滚。验证菜单、阶段顺序及勿扰只向同主体同步，失效推送及时撤回。 |
| 72 | [P5-10](../product-inventory/gaps/P5.md#wave-10) 个人库忙时整组复核 | 814 | 1 | 仅在个人库明确忙时退出主库事务再等待，复用首轮目录结果并逐轮复核整组授权。每目标目录只查一次，撤权或换账号则全部不写。 |
| 73 | [P5-11](../product-inventory/gaps/P5.md#wave-11) 排序回执与通知 | 815 | 1 | 按请求目标顺序返回完整新偏好，提交后每目标计数各增一并通知其他页面。反序请求仍按原顺序返回，失败不增加计数。 |
| 74 | [P5-12](../product-inventory/gaps/P5.md#wave-12) 排序交互与 P5 联验 | 816–818 | 3 | 单目标、跨目标分别验证拖动和键盘换位，自动已读等待排序回执。复验 H114 匿名 401、合法保存、失败复原、隐藏位置及完整设置同步。 |

### P6 运维、安装、备份、恢复与发布验收（122 项）

依赖 P4、P5。只接收合成 Python 数据的显式离线副本。运行时只打开 Rust 专属状态目录。24 小时基准和 72 小时长稳暂缓，不列为通过。

| 阶段 | 批次 | 清单序号 | 项数 | 完成条件 |
| ---: | --- | --- | ---: | --- |
| 75 | [P6-01](../product-inventory/gaps/P6.md#wave-1) 版本授权、诊断与探针 | 819–833 | 15 | 验证就绪、扫描、操作容量、证书、数据库、备份密钥和旧库拒绝。仅从固定提交构建，隔离运行 SSH、跨浏览器及事件探针。 |
| 76 | [P6-02](../product-inventory/gaps/P6.md#wave-2) 快照、密钥与单文件 | 834–846 | 13 | 核验更新互斥、发布者授权、在线快照、离线会话密钥轮换、构建凭据、静态资源预算和许可清单。验证离线升级准备入口。 |
| 77 | [P6-03](../product-inventory/gaps/P6.md#wave-3) 更新、告警与候选基线 | 847–884 | 38 | 验证显式更新策略、检查回执、事件及锁告警、可恢复备份、候选归档与协议一致性。核验停服锁及来源版本，建立负载和长稳基线。 |
| 78 | [P6-04](../product-inventory/gaps/P6.md#wave-4) 恢复暂存与升级互斥 | 885–900 | 16 | 验证健康报告、备份时效、候选选择、退避和签名文件下载边界。隔离恢复目录，启用离线密钥轮换，在途或待确认写入阻止升级。 |
| 79 | [P6-05](../product-inventory/gaps/P6.md#wave-5) 合成 Python 副本导入 | 901–914 | 14 | 验证备份与签名，仅对独立副本执行 21～24 升 25，当前 25 走恢复路径。撤销旧登录及一次性材料，隔离未决写入，分批迁移 SSH 凭据。 |
| 80 | [P6-06](../product-inventory/gaps/P6.md#wave-6) 授权对账与回退准备 | 915–928 | 14 | 核对账号撤销、环境撤权、歧义批准及密钥轮换。验证独立备份和回退点，另复制个人库与已提交 WAL，异常时停止升级。 |
| 81 | [P6-07](../product-inventory/gaps/P6.md#wave-7) 零差异预检与换包演练 | 929–934 | 6 | 仅授权零差异的隔离副本通过预检，显式对账后事务放行。绑定候选版本与提交，在隔离实例演练原子换包、失败回退和人工恢复分流。 |
| 82 | [P6-08](../product-inventory/gaps/P6.md#wave-8) 跨环境移交与准备报告 | 935–938 | 4 | 按源版本验证合成快照移交、离线导入报告、保持隔离和显式放行。源库不变，运行时仅接受 Rust 专属目录，不恢复旧授权。 |
| 83 | [P6-09](../product-inventory/gaps/P6.md#wave-9) 固定 0.0.5 两个标签的共同前版 | 939 | 1 | 按 F24-154 验证 v0.0.5 和 v0.0.5-rc.2 均选定 91a7096a5f8d，仓库变量不覆盖该选择，旧标签和普通分支仍按原规则处理。 |
| 84 | [P6-10](../product-inventory/gaps/P6.md#wave-10) 前版首页与 P6 总验收 | 940 | 1 | 核对前版首页、摘要和唯一构建标记的现有差距；保留首次全量审计在 F21-001 的原始失败，按最新逐项记录重做 P6 审计。单列实机缺证和暂缓的 24 小时基准与 72 小时长稳，不切换生产。 |

## 接手和验证步骤

### 1. 核对分支和当前批次

使用带完整历史的独立工作副本和 Bash，先核对远端功能分支。浅克隆缺少原始提交时，台账审计无法验证历史位置。准备 Python 3.13 虚拟环境，命令从仓库根目录执行。优先复用已有开发环境。以下初始化只适用于尚无虚拟环境的副本，`WHEELS` 指向预先核验的本地 wheel 目录。比照[框架安装代码](../../scripts/build/dependencies.py)只在临时副本去掉远程 `--find-links`。

```bash
umask 077
export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN RUST_TMPDIR=/builder/RAN
python3.13 -m venv .venv
(
  set -euo pipefail
  lock=$(mktemp "$TMPDIR/rc-offline.XXXXXXXX")
  trap 'rm -- "$lock"' EXIT
  sed '/^--find-links /d' requirements.lock > "$lock"
  .venv/bin/python -m pip --isolated install --no-index --no-cache-dir \
    --disable-pip-version-check --find-links "$WHEELS" -r "$lock" -r requirements-dev.txt
  .venv/bin/python -m pip check
)
```

接手时先运行 `git status --short --branch`、`git remote -v`、`git branch -vv`、`git fetch origin`，确认工作树安全且为独立后端目录后再切换到 `feature/rust-rc-backend` 并执行 `git pull --ff-only origin feature/rust-rc-backend`。若远端已有新进展，按最新台账校准结果和剩余数量。不要强制同步、合入 main 或修改前端工作树。

以下核对不会启动服务或修改台账。最初全量审计在 F21-001 停止，已保留原始结果。审计只检查台账和引用，实际测试见[专项记录](backend.md)。

```bash
set -euo pipefail
umask 077
export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN RUST_TMPDIR=/builder/RAN
git status --short --branch
git remote -v
git branch -vv
git log -3 --oneline
test "$(git branch --show-current)" = feature/rust-rc-backend
git merge-base --is-ancestor f0491a6f HEAD
git merge-base --is-ancestor 6d4db7b0 HEAD
git merge-base --is-ancestor dc3b2d55 HEAD
git merge-base --is-ancestor e31dde22 HEAD
git merge-base --is-ancestor 315a1e8b HEAD
git merge-base --is-ancestor ee2ec121 HEAD
git merge-base --is-ancestor 87275764 HEAD
git merge-base --is-ancestor c654bc63 HEAD
git merge-base --is-ancestor e99790ce HEAD
test "$(git diff --name-only c654bc63 e99790ce)" = scripts/rust_order_filter.mjs
app=2f7e0e27c9f20f70e75ae8a517ddab3515091eb5
git merge-base --is-ancestor "$app" HEAD
test "$(git rev-parse "$app^")" = e7e7d467a54ac14b438d84865fb950c6d5143762
test "$(git rev-parse "$app^^")" = 1c646a0f9bf1b9bebd83090a898b0cfbe17679e4
test "$(git rev-parse "$app^^^")" = e99790ce782f326829f01cb03dbe19d8a6e094b9
verifier=2afa50f65eba649504190da6f341022fed2df6d5
git merge-base --is-ancestor "$verifier" HEAD
test "$(git rev-parse "$verifier^")" = "$app"
test "$(git diff --name-only "$app" "$verifier")" = scripts/rust_order_filter.mjs
test "$(sha256sum scripts/rust_order_filter.mjs | cut -d ' ' -f1)" = \
  3719f65cc03dea9026aa1ae5c37d9c731a15a16e201c5fa447bcb4588bfc25e0
last_verifier=3621ea5eaf2f89f20773aa37b50ae3152fcb34fe
git merge-base --is-ancestor "$last_verifier" HEAD
test "$(git rev-parse "$last_verifier^")" = "$verifier"
test "$(git diff --name-only "$verifier" "$last_verifier")" = scripts/test_rust_retry_authority.py
test "$(sha256sum scripts/test_rust_retry_authority.py | cut -d ' ' -f1)" = \
  a970437675b98a475776c52eb0130252c9014710a1399b23b297ad062b70a7d9
quality=6268b7ad7d64d3f13b54911329631e297ddeed69
browser=bf49fd6a3d18759f3e81a48555b949dfe5027095
proof=867baa712d94c385ff129d08f5027f4b952386f4
test "$(git rev-parse "$quality^")" = "$last_verifier"
test "$(git diff --name-only "$last_verifier" "$quality")" = \
  $'scripts/rust_quality.py\nscripts/test_rust_quality.py\nscripts/verify-rust-quality.sh'
test "$(git rev-parse "$browser^")" = "$quality"
test "$(git diff --name-only "$quality" "$browser")" = scripts/rust_diff_browser.mjs
test "$(sha256sum scripts/rust_diff_browser.mjs | cut -d ' ' -f1)" = \
  a3aa9db07bccefdcd27350ad6bb6772c3661befe3c52ec8861e7d6cdc222cc16
test "$(git rev-parse "$proof^")" = "$browser"
test "$(git diff --name-only "$browser" "$proof")" = \
  $'docs/progress/backend.jsonl\nscripts/test_rust_inventory.py'
git merge-base --is-ancestor "$proof" HEAD
git diff --exit-code "$proof" HEAD -- rust scripts configs/build
git diff --exit-code 315a1e8b HEAD -- frontend backend tests scripts/build docs/api-v2.json docs/events-v2.json docs/product-inventory .github/workflows devtool devtool.sha256
.venv/bin/python -IB scripts/rust_baseline.py --merge \
  767bfc8a187102256857da8024b1d94e0085a838 454b23adcb4c1746d7da67f17fe7fc5c3026b6c3
.venv/bin/python -B scripts/rust_inventory.py --baseline p6-10 --audit-through P6
.venv/bin/python -B scripts/rust_inventory.py --baseline e31dde22 --audit-through P6 --require-reviewed
.venv/bin/python -B scripts/rust_inventory.py --baseline e31dde22 --delta
.venv/bin/python -B scripts/rust_inventory.py --delta
.venv/bin/python -B scripts/rust_inventory.py --audit-through P4
PYTHONPATH=scripts .venv/bin/python -B - <<'PY'
import rust_inventory as audit
queue, _, _, changes = audit.reconcile()
assert changes["affected"] == ["F24-094"] and not changes["pending"]
first, _, _, earlier = audit.reconcile(baseline="e31dde22")
assert len(earlier["affected"]) == 31 and not earlier["pending"]
previous = audit.audit_through(first, "P6", baseline="e31dde22")
assert (previous["updates"], previous["locations"]) == (1109, 3093)
assert previous["batches"]["BASE-06"] == 34
batch = {
    k: v for k, v in queue.items()
    if v["priority"] < "P6" or (v["priority"] == "P6" and v["wave"] <= 10)
}
assert len(batch) == 942
report = audit.audit_through(batch, "P6")
assert report["statuses"] == {"已实现":937,"部分实现":5}
assert (report["updates"], report["locations"]) == (1138, 3276)
assert report["batches"]["BASE-06"] == 63
assert first["F24-103"]["commit"] == "551983a6b36f648fab630f6f0069473f1133e864"
assert queue["F24-103"]["commit"] == "6268b7ad7d64d3f13b54911329631e297ddeed69"
assert queue["F21-001"]["commit"] == "bf49fd6a3d18759f3e81a48555b949dfe5027095"
for key in ("F07-029", "F07-030"):
    assert queue[key]["commit"] == "3621ea5eaf2f89f20773aa37b50ae3152fcb34fe"
for key in ("F09-069", "F09-082", "F21-030"):
    assert queue[key]["commit"] == "2afa50f65eba649504190da6f341022fed2df6d5"
for key in ("F07-013", "F08-027"):
    assert queue[key]["commit"] == "c654bc63a396483e6f77bb567a4f81ef8817ca62"
for key in ("F08-029", "F08-035"):
    assert queue[key]["commit"] == "87275764fb1d790ced3e35e6f9769a87f13fe9df"
for key in ("F04-010", "F07-041"):
    assert queue[key]["commit"] == "1c646a0f9bf1b9bebd83090a898b0cfbe17679e4"
for key in ("F09-006", "F09-009", "F14-004", "F14-006"):
    assert queue[key]["commit"] == "e7e7d467a54ac14b438d84865fb950c6d5143762"
for key in ("F23-017", "F23-028", "F23-057", "F24-010", "F24-012", "F24-019"):
    assert queue[key]["commit"] == "2f7e0e27c9f20f70e75ae8a517ddab3515091eb5"
assert queue["F24-094"]["commit"] == "2b235c16e569cb2c369621557ffc0817b2124ce2"
old = audit.progress_at(audit.BACKEND)
_, current = audit.ledger()
added = {k: row["updates"][len(old[k]["updates"]):] for k, row in current.items() if row != old[k]}
assert len(added) == 58 and sum(map(len, added.values())) == 65
assert sum(len(u["locations"]) for group in added.values() for u in group) == 375
assert sum(len(u["locations"]) for k, group in added.items() if k in queue for u in group) == 363
assert [len(u["locations"]) for u in added["F24-103"]] == [6, 10]
for key in ("F09-069", "F09-082", "F21-030"):
    assert [u["commit"] for u in added[key][-2:]] == [
        "e99790ce782f326829f01cb03dbe19d8a6e094b9", "2afa50f65eba649504190da6f341022fed2df6d5"
    ]
assert [k for k in added if k not in queue] == ["F07-014", "F21-005"]
for key, partner, priority in (("F07-014", "F07-041", "P1"), ("F21-005", "F21-001", "P5")):
    extra, = added[key]
    assert extra["commit"] == queue[partner]["commit"] and extra["plan"]["batch"] == "BASE-06"
    assert extra["plan"]["priority"] == priority and extra["plan"]["wave"] is None
    assert current[key]["queue"] is None and extra["status"] == "已实现"
    assert extra["inventoryCommit"] == "315a1e8b986f4692015035fe19a591ed0c86f46a"
    assert extra["evidence"]["source"] == "backend.md#base-06" and all(extra["evidence"].values())
    assert len(extra["locations"]) == len(set(extra["locations"])) == 6
    for loc in extra["locations"]:
        path, span = loc.rsplit(":", 1)
        start, end = map(int, span.split("-"))
        lines = audit.git("show", extra["commit"] + ":" + path).splitlines()
        assert 0 < start <= end <= len(lines) and lines[start-1].strip() and lines[end-1].strip()
print(report["statuses"], report["updates"], report["locations"])
PY
.venv/bin/python -B scripts/rust_inventory.py --audit-through P5
.venv/bin/python -B scripts/rust_inventory.py --audit-through P6 --require-reviewed
.venv/bin/python -B scripts/rust_inventory.py --tasks | .venv/bin/python -B -c '
import json, sys
items = [json.loads(line) for line in sys.stdin]
assert len(items) == len({t["id"] for t in items}) == 942
assert sum(t["status"] == "已实现" for t in items) == 937
assert sorted(t["id"] for t in items if t["status"] == "部分实现") == [
    "F01-010", "F01-049", "F01-050", "F01-051", "F05-033"
]
assert sum(t["priority"] == "P6" for t in items) == 122
assert [t["id"] for t in items if t["priority"] == "P6" and t["wave"] == 10] == ["F24-161"]
print("checked", len(items))
'
.venv/bin/python -B scripts/rust_inventory.py
```

### 2. 在独立 Linux 副本建立验证环境

当前共用镜像对应 P5-02 的 Cargo 锁文件。早期镜像同名但清单不同，跨机器移交请核对[归档摘要](../rust-rc-server.md#共用离线构建镜像)。需要完整构建时执行 `bash scripts/container-build-rust.sh dev`。该命令复用镜像中的 Rust 和 npm 依赖，断网构建原版工作台并执行 Rust 检查。正式隔离候选使用 `bash scripts/container-build-rust.sh build`。跨主机使用 [Docker 归档说明](../rust-rc-server.md#共用离线构建镜像)。以下是宿主机专项验证环境，Python 测试依赖和浏览器需单独准备。

准备 Node.js 22、Rust 1.101.0（rustfmt 和 Clippy）、Playwright 1.65.0 对应的 Chromium、Bubblewrap、Docker 和系统编译工具。Devtool 在 `.local/builder/downloads/` 下分别读取 `wheels`、`npm`、`browsers`。需覆盖测试及打包清单。宿主环境另需 `.venv`、`.local/verify/browser` 及 `.local/verify/src/frontend/node_modules` 中锁定版本的 Playwright。独立 Rust 镜像和 Devtool 镜像使用各自的依赖及构建记录。按[原版 Web 与两种后端](../rust-rc-server.md#原版-web-与两种后端)配置。下列命令从干净副本按需分别执行。两种框架镜像 ID 固定为本轮输入，在异机须先核验并导入相同镜像或复核独立构建记录。这里是对当前提交重新构建。复查 BASE-05 的留存产物时按[配对说明](../rust-rc-server.md#原版-web-与两种后端)显式给出原始提交和三份目录。独立质量检查在离线组均通过、审计缺证时返回 2，检查失败返回 1，须保留实际退出状态。

```bash
export TMPDIR=/builder/RAN TMP=/builder/RAN TEMP=/builder/RAN RUST_TMPDIR=/builder/RAN
devtool_isolated() (
  export RC_BUILDER_IMAGE=sha256:73d4dbfbeb93e5ddac3dfc0d0e3eebb5c961f9a1c02000da265c019569884b42
  export RUST_BUILDER_IMAGE=sha256:990c389a2b730d53a54132f6466fedbe46bdc77c034bc60d5c0afe5a51af6f44
  .venv/bin/python -IB scripts/rust_devtool_offline.py "$@"
)
.venv/bin/python -IB scripts/test_rust_devtool_interrupt.py
devtool_isolated A test-integration
devtool_isolated C test-integration
.venv/bin/python -IB scripts/rust_devtool_pair.py "$(git rev-parse HEAD)"
bash scripts/container-build-rust.sh dev
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest \
  test_rust_inventory test_rust_inventory_delta test_rust_diff test_rust_matrix \
  test_rust_baseline test_rust_devtool_profile test_rust_devtool_offline test_rust_devtool_pair
bash scripts/container-build-rust.sh test
```

### 3. 保留差异并更新验收记录

- 每批按关联 F 号运行原版 Python 基准、Rust 专项、双端差异、拒绝、并发、撤权、故障和回退场景。按[当前版本复现](backend-baseline.md#当前版本复现)选择 `RC` 和 `DIST`。`rust_regression.py` 的首轮和补测都要指定同一 `--frontend` 和 `--browsers`。旧采集使用配套历史脚本复查。不要把已有库、配置、SSH 凭据、端口或真实会话当测试对象。
- 大阶段末从已提交源码按[试用指南](../rust-rc-server.md#开发与构建)准备 Linux 单文件并校验摘要。运行原版前端、三套身份检查、Python 全套、同候选矩阵、独立差异及原生双客户端。按 [P6 严格汇总](backend-p6.md#严格汇总和补测)保留整个运行日志、每组退出状态和同候选重跑结果，单独记录 `rust_diff.py` 退出状态。原生检查使用本地 `codex-rc-builder:local` 和 Linux x64 原生 CLI，隔离容器不联网。摘要不同不能合并。分列模拟、交叉构建、实机及长稳。
- 先提交实现和新增专项，再把该实现提交的准确行号和结果追加至 [backend.jsonl](backend.jsonl) 相应 F 号的 `updates`。保留原字段和全部历史，复用 `plan.priority`、`wave`、`depends`、`joint`。本轮新记录的 `inventoryCommit`、`evidence.reference` 和 `evidence.web` 均指向主线固定提交。批次使用 `BASE-` 加两位数字，在 [backend.md](backend.md) 增加唯一的小写锚点及证据。记下日期、环境、选择理由、源码定位、命令、差异、剩余工作和回退提交。仅能拒绝、只有静态检查或只有正向状态码时不要标为完成。
- 每批检查 `scripts/rust_inventory.py` 汇总和 Git 差异。第 84 阶段后使用 `--audit-through P6 --require-reviewed` 核对整队列。发现跨主体泄露、错误结算、重复投递、意外写入、误操作原生会话、原版文件变化或已验能力回归时，先暂停集成并定位原因。

### 4. 后期验收边界

P6 的旧库输入由合成 Python 实例独立产生。仅对离线副本核对来源、锁、应用标识、完整性和授权。schema 21～24 在另一份副本升到 25，当前 25 走恢复流程，另计个人库及已提交 WAL。撤销旧登录和一次性材料，隔离未知操作。源副本保持不变，对账无冲突且授权差异为零后才生成供 Rust 使用的专属目录，保持隔离直至显式放行。失败要能重新准备和回退。最终汇总 942 项时保留缺证项，短测不能折算 24 小时基准或 72 小时长稳。
