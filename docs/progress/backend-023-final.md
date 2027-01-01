# Rust 后端 023 收尾与 C/D 复验

2027-01-01，BASE-12。以 Linux x64 内部核验包和临时环境为限。保留 [BASE-11 原始失败](backend-023.md)、[主线 023](main-023.md)和[独立联调交接](https://github.com/wanguo99/codex-rc/blob/13c9bd2d52bb442e0b2830f7b58d2ea52715f874/docs/issues/023-handoff.md)。未部署或签发，未改产品版本。

## 固定来源

| 用途 | 完整提交 |
| --- | --- |
| 后端起点 | `88d696373509d1313266deb1576d411cc8147d1c` |
| 单向合入的 main、原版 Web 和 Python 参考 | `2ab9702431b708f46ea636a9225fc4d8af698f6a` |
| 后端合并 | `91cf81e924222880cfd029ad847a41cbb21c6619` |
| 待答与上传 | `d045387a2e02530c4c28a86fe2b88daef549c36f` |
| **Rust 产品，含批次与恢复** | **`4130e02a88deb0b7bf2158957c85706646ec09d6`** |
| 清单和矩阵校验 | `975247594df55d258a8bbb4f9adfeac4f18a5145` |
| 默认回归启动时的脚本 | `02af3be0b6539fb27aace87ca7b5974a66a9702d` |
| INT-049 单一路由复验 | `3f99ad9d984f327e2f862076c293c250560657fe` |
| **最终复验脚本，含移交夹具修正** | **`6d3eff3dcb2590884cf36631bbeb3bfe8296fa1e`** |

主线从 `100b6b2e` 新增 8 笔提交。仅 README 介绍冲突，保留异常处置说明及 Rust 试用边界。合并树的 Rust、旧测试工具和进度与后端父提交相同。前端、Python、主线测试、统一清单与契约同第二父提交。沿用 Rust 0.0.4、主线原版 Web 0.0.5。新旧 Web 均无分支自改。未合入联调或其他特性分支。

## 契约和台账

[基线证明](../../scripts/rust-baseline-023.json)绑定合并双方、锁文件及公共输入。OpenAPI 对比 019 仅 H029、053、054、064、091、101 的说明变化，保留 v2 状态枚举、路由、事件和库版本。旧 `awaiting_confirmation` 是有效交互状态，不能用它表示批次归档。OpenAPI SHA-256 为 `ff18f5feb7df5cbe0ec2c581530db0cec0fbe2fd499c6011585ea3b0cc100097`，事件为 `d4f70dcd71c69973cb245af91813dbbb071297e5b7260bec5b2b76cd2bb62470`。

[增量检查](../../scripts/rust_inventory_delta.py)从最新版本沿 previous 和 prior 逐层还原两次产品修订。190 条记录对应 33 个 F、126 个 W 和 15 个 H。H 变更均为行为说明，映射与排期未变。关联到 47 个 F，其中 24 个直接变化和 5 个经 W 关联的条目在 942 项后端队列内。其余 18 项沿用清单原分工，含前端复用及原本未进迁移队列的项目。未扩展到共享登录或设备查询的所有消费者。旧 019 可用 `--baseline 100b6b2e` 重算。

## 023 重点复验

| 问题 | 本轮处理和结果 |
| --- | --- |
| INT-069 | 旧调试程序在元数据恢复但扫描仍隔离时返回 200。现在 H091 对隔离中的会话返回 503 TARGET_READ_UNAVAILABLE，补全审批上下文与最终签发前也核验。确实缺失为 404，已接入后发生真实脱离为 409。pending_revisions 核对禁用索引、无旧题内容与版本、旧答复零派发和重扫恢复。补读恰逢隔离的分支另经源码复核，未单独强制该并发顺序。 |
| INT-070、078 | 对已经准入的 H101，后续目标权限丢失曾可能被当作初始查无目标。现仅转换上传授权复查中的目标丢失错误。两端在第一块后撤销设备或目标权限均为 403，只有首块写入，自有临时文件已清。Rust 短写仍为 503，迟到同名文件保留。旧调试程序缺目录版本，未进入在途验证。原版 Chromium 普通输入和最后一次 H086 回读通过，保留已有路由实现。 |
| INT-071 | 保留连接实例及最后身份复核，撤去 Python 仍展示旧统计的过期断言。慢目标期间另一目标的身份变为未知，挂起数量隐藏，重新确认后恢复。fleet_diagnostics 在两端覆盖登录、未登录和 API Key 三组并发输入。 |
| INT-089、090 | 批次和成员设备一致但全空白仍须拒绝，含 U+001C 至 U+001F。恢复预览原先会把损坏归档误等同正常 unknown，先复现再修复。重启、恢复、离职与预览共用中断条件。源 schema 21 保留旧处理，22 起仅提交中及合法非批次交互等待确认可转 unknown。合法同所有者跨设备回读保留。损坏备份在 Rust 可能因非空闲被拒，Python 的隔离目录和历史比较仍有差异，不能据此宣称损坏备份迁移等价。 |
| INT-036、099 | 复用可见行分页和特殊空白过滤。models 核对 H065、H097 的 0、499、500 个可见项与后继游标、循环和缓存，17 个 v2 操作通过。 |
| INT-060、100 | 原版对同一登录、目标和代次从首次发起计算 30 秒限频，同一次读取共享 12 秒时限，最多 1 次传输重试。原版模拟计时和真实 H064 计数分列。Rust 保留缓存与失效登录优先检查。quota_scope 的 Python 3 场、Rust 7 场通过。两端在途停用均为 401，原生各一次，后续无新读。Rust 注销、过期 401，登录有效但签发修订变化 403，仅目标降权 404，传输失败 503。换代输入 Rust 409、Python 503，均未误清为登录失效。 |
| 导入恢复 | 原有 25 项通过，含两个目标检查点各自核验、失败后不复用授权、H075 真实 429 和窗满后 E00 恢复。另有首次身份 4 场。保留历史第五次上线超时。 |
| INT-027 | Firefox 合成触摸和粘贴两端各 2 场通过。系统剪贴板和实机另验。 |

### 自动更新与恢复

在固定单文件和主线 Python 上分别启动独立回环 HTTPS/WSS，使用原版生产资源、Chromium 虚拟时钟、临时库和合成更新任务。重启仅限测试子进程，无系统服务更新。默认两端各 8/8。下表计数为每端各自请求。

| 输入 | H006 GET / H007 POST | 实际回显 |
| --- | --- | --- |
| cadence、manual、access | 14 / 1、9 / 2、5 / 0 | 活动与空闲轮询切换、显式保存和检查、撤权与迟到响应 |
| network | 1 / 0 | 普通断线和租约恢复 |
| restart、planned | 每场 1 / 0 | 重启或升级提示，恢复提示约 2.4 秒，随后消失 |
| expired | 1 / 0 | 超过 45 秒转普通网络提示 |
| revoked | 1 / 0 | 撤销设备收到 1008 并回登录，独立有效观察端收到 1012 |

BASE-11 默认仅各 4/8。此次使用主线 H045 可达性判断，仍由 H027 核验身份。人工路径另跑 `--offline-recheck`，两端各 4/4，包含停服时 H027 连接被拒和显式重连。原版同修订重复保存被拒、轮询保留失败和换版重确认由 service-updates 模拟验证，真实 H007 冲突另见 update_flows。

### INT-049 二次进入

在两个目标使用相同会话号与标题、不同回复版本。延迟交付实际 H114 结果，触摸模拟两次进入同一目标。保留 5 秒 markSeen 判据、脚本与包内字节校验、H074 目标和修订检查。默认自然时序两端各 4/4。强制 H108 先到并发出书签读取再放行 H086，以及 H086 先到再交付正文，两种顺序合计每端 8/8。等待时无 H074。保存且回复不变仅对所读目标写一次，回复更新、目标移除和排序冲突均无写入。

新增时序脚本首次在 Python saved-history 遇到 Playwright 重复处理路由，未进入已读判定。改为同一上下文处理器内控制 GET 顺序。默认矩阵执行该套件后才替换此文件。改后单跑默认套件两端各 4/4，强制顺序验证文件与最终提交逐字节相同。旧脚本的失败保留，未放宽计时，未修改工作台。

## 工程与制品

同一产品 Git 提交用两个入口构建，单文件均为 31,082,360 字节。两次 Web 资源摘要相同，二进制分别绑定入口和构建证据，不混用采样。

| 项目 | SHA-256 |
| --- | --- |
| 原版 Web，221 个文件 | `30cf8325f77d61db6e2c3dd75cf965041f19b9c84a52649c4f23bd1062130626` |
| 后端内部 package 单文件，以下 235 套和专项所用 | `d26bd4be79ad9fa3d1348cd279f2c7f50c09974f04ac901e17248e17da6cdd4b` |
| codex-rc-rust-candidate.tar.gz | `bdcb3e92dff6e5e9c5f2c070b173a6cd915404d597d1349d546ec822f565d44b` |
| 内部 package 的 build-evidence.json | `5f3f62d2b5648289c6a03e0e3e7848fd6de79c98fbdbd7e1254064601ad04ae3` |
| Devtool C test-integration 单文件 | `b612be41532866d36047845b2a773f4697a4b16c6318470c28222581b69b5734` |

- 内部 package 使用 `codex-rc-rust-builder:1.101.0` 镜像 `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。锁、格式、Clippy 全目标拒绝警告和 release 编译通过。Rust 521 通过、4 默认忽略。专用容器另跑发布向量 16、更新日志 5、发布链 8、个人库及 WAL 转换，通过。包内 9 个普通成员，348 组件，5 份许可文本待人工复核。两个来源各验证 103 项资源和 116 种编码，未认证目标请求 401、事件握手 403。
- Devtool 配置 `config-rust-backend-origin-frontend` 首轮因临时 Python 依赖软链接标为 dirty。移走链接后，以下各轮均为 `dirty=false`。框架 73/73，HTTP v2 兼容、OpenAPI 与 TypeScript 重新生成对照、事件和 Rust schema 通过。整包验证 221 个 HTTPS 响应、gzip 和 Brotli、SSH 指纹拒绝、双端 WSS、实时增量及另一端完成待答。
- 断网 Codex CLI 0.180.0 使用独立用户目录、临时 SSH 目标。两种双端场景通过问题回放与取消、只发一次启动和补充、实时文本、断开后原端续用及显式恢复。只读入口验证未产生操作或轮次。全部使用隔离夹具。
- 26 个工程与打包测试模块共 320 项通过。包含来源、台账、基线、矩阵等在内的另一组 8 个模块共 87 项通过，分别计数。[台账](backend.jsonl)追加 31 项，另两项是预取和移交首败。P6 复核迁移队列内 942 项，937 已实现、5 部分实现，1,232 条更新、3,592 个位置，待复核 0。F01-010、049、050、051 及 F05-033 保留原有限制。
- Devtool test-backend 通过编译和 Rust 检查。Python 统计 1,055 项，跳过 10 项，其余通过。独立审计回执缺失，退出 2，保留 `incomplete`。本地测试不能替代独立审计。

| Devtool 任务 | 运行编号 | 回执 |
| --- | --- | --- |
| test-framework | `20270101T041752Z-dbacb26c8a7d4f8dba8bc07b018b75b8` | verified |
| test-contract | `20270101T041823Z-29bc3afb608f41a48b7cb0612cd8a9c6` | verified |
| test-integration | `20270101T041859Z-7ece456f6b51483dbe8dcb727e9bdb2c` | verified |
| test-backend | `20270101T042808Z-5ae3904788144cfea7632ae6f1789cef` | incomplete |

### 离线质量回执

[质量入口](../../scripts/verify-rust-quality.sh)使用产品提交 `4130e02a` 的归档。34 项离线检查全部返回 0，失败和阻塞列表均为空。回执 `quality.json` 的 SHA-256 为 `ed72f7c280706faf9a30677fe919e00ddf2376f612b32a349903b2b6c3dd7727`。可信 Python 和 npm 生产依赖审计各为 `incomplete`，故整体退出 2，不能据此签发。

- 依赖锁、Ruff、契约、生成类型、格式、类型检查、原版生产构建、体积和预压缩通过。Python 统计 1,055 项，10 项跳过。与 Devtool 的同组输入分别核对，数量不累加。
- 原版领域 57、会话列表 105、身份协调 10、资源 8、夹具 3、操作 74、工作台领域 478、浏览器回执 6 项通过。身份调用预算、交互性能和延迟、可访问性、共享登录及 Chromium 综合场景通过。Windows 目标、横屏旋转、键盘高度、附件预览和输入均为隔离或模拟场景。

## 235 套回归

首轮 233/235，退出 1。用同一程序、同一 Web、不同采样目录复跑两套后，[覆盖检查器](../../scripts/rust_acceptance_coverage.py)返回 `passed_after_rerun`，退出 3，未解决失败和缺失套件均为 0。双端校验覆盖 114/114 个 HTTP 操作，P0 至 P6 分别为 45、25、16、26、24、14、8，另计 H042 和 H043。47 个操作两端采到的状态码集合不同，不能从覆盖数量推导行为等价。原始汇总仅含首轮，复验汇总 SHA-256 为 `df013c47a82bf9f92753a852f6884e51fd0237296089265e6a40b7ec876c054f`。

1. F16-053，history_prefetch。在切换会话时，浏览器已确认取消并验证旧内容未进入新窗口。Rust 端观测到原生页起点 `[0,1,2]`，预期 `[0,1]`。一次 H108 续页可读两个前序轮次，原记录缺少服务端感知取消的时间，原因未定。原样单跑 Rust switch 三次和双端全套四场都通过，未改时限、次数或生产实现。联调保留浏览器取消、服务端末位读取者释放与原生调用的联合时序。
2. F24-112，transfer。迁移目标端拒绝合成的普通消息待确认状态。修正为合法的交互待确认，并同步核对释放后的操作类型、未知状态、撤销证据及不重放。只在 Linux 同机隔离目录复验。停服后回退夹具存在相同正例，按相同 SQL 在临时实例重启验证，普通消息不能被改写，交互转 unknown。另跑无签名生命周期通过。未执行需签名的整包切换与回退。

两端各七次的连接退避窗口按真实时钟执行，合计 1,216.4 秒。矩阵中的短时 soak 仅作快速回归，未做 24 小时基准或 72 小时长稳。

## 复跑入口

1. 在干净的产品提交使用已有离线镜像、依赖和私有构建盘。先运行 `sha256sum -c devtool.sha256`，再执行 `bash scripts/container-build-rust.sh package`。已有产物时核对 SHA256SUMS，保留原文件。质量入口为 `bash scripts/verify-rust-quality.sh`，使用隔离的浏览器缓存与工作目录。将 `RUST_QUALITY_OUT` 指向仓外私有盘上尚不存在的目录以保留回执。Devtool 的四个阶段分别执行 `OFFLINE=1 ./devtool build <任务> -b config-rust-backend-origin-frontend --jobs 4`，每轮检查回执的提交、dirty 与摘要。
2. 在脚本提交的后端工作树先设置下方的 `REF`，再准备独立原版 Web 生产副本。将 `git archive "$REF" frontend` 的内容解到全新的 `.local/verify/src`，在副本的 `frontend` 下执行 `npm ci --offline --no-audit --no-fund` 和 `npm run build`。为 `.local/verify/browser` 准备锁定的 Playwright 浏览器，设置 `PLAYWRIGHT_BROWSERS_PATH` 指向该目录。与内嵌资源按文件比较，使用私有、可写、位于仓外且不在 /tmp 下的 RUST_TMPDIR。若分工作树，RC 指向实际产品文件。下列命令的输出目录事先不得存在。

```bash
REF=2ab9702431b708f46ea636a9225fc4d8af698f6a
RC="$PWD/.local/artifacts/4130e02a88deb0b7bf2158957c85706646ec09d6/rust-package/codex-rc"
DIST="$PWD/.local/verify/src/frontend/dist"
umask 077
export TMPDIR="$RUST_TMPDIR" TMP="$RUST_TMPDIR" TEMP="$RUST_TMPDIR"
export PYTHONPATH=backend:tests:scripts
OUT=$(mktemp -d "$RUST_TMPDIR/check.XXXXXXXX")
.venv/bin/python -B scripts/rust_regression.py "$RC" --jobs 7 --output "$OUT/matrix" >"$OUT/matrix.log" 2>&1
.venv/bin/python -B scripts/rust_acceptance_coverage.py "$OUT/matrix" --binary "$RC" --transcript "$OUT/matrix.log"
bash scripts/verify-rust-container.sh --binary "$RC" --dist "$DIST" --reference "$REF" quota_scope first_identity import_recovery
.venv/bin/python -B scripts/test_rust_update_polling.py "$RC" --dist "$DIST" --offline-recheck
```

首轮非零时先保留原记录，按失败名单在独立结果目录单跑，每个重跑目录及运行日志用一次 `--rerun` 传给覆盖检查器。默认 235 套未以最终脚本整体重跑。脚本增量仅涉及 INT-049、transfer 和独立回退夹具，受影响处分别复验。后端台账校验请在含本交接文档的提交执行 `.venv/bin/python -B scripts/rust_inventory.py --audit-through P6 --require-reviewed` 和 `.venv/bin/python -B scripts/rust_inventory.py --delta`。

以下三项在[独立网络夹具](backend-baseline.md#当前版本复现)内执行。只读挂载单文件、对应资源、依赖和浏览器。设置浏览器缓存路径为隔离进程内的有效目录。

```bash
python -B scripts/test_rust_order_seen.py "$RC" --dist "$DIST" --replay-orders
python -B scripts/test_rust_input_browser.py "$RC" --dist "$DIST" --last-control
PLAYWRIGHT_BROWSER=firefox python -B scripts/test_rust_terminal_browser.py "$RC" --dist "$DIST" --case mobile --case paste
```

## 独立联调接手条件

- C 组取上表 Rust 产品与主线原版 Web。D 组沿用同一 Rust 产品，由联调固定新版 Web 提交并独立装配。本分支未选择或改动新版 Web。执行分源矩阵时为每组单独核验来源树、构建配置、Web 清单和相邻的 backend/build-evidence.json，再传入 `--matrix-source RUST_COMMIT WEB_COMMIT EVIDENCE_SHA256`。禁止把内部 package 的证明摘要填作分源回执。
- 先核实 C/D 自身的登录失效与目标错误、上传首块撤权、隔离待答、批次重启、导入检查点和多目标统计。两版页面分别核对首发计时、原生次数、轮询拒绝、真实停服恢复、已读归属和历史预取首败。保留历史原始失败，跨分支销号交给独立联调。
- 可作为复验输入。独立可信 npm、Python 依赖审计和签发、许可复核、正式同源归档与整套签名回退、真实 Linux 与 Windows SSH 目标、手机和系统剪贴板、24/72 小时测试均待验。Windows 及 Apple Silicon 服务端另验。没有操作运行中的用户会话、生产数据或维护服务。
