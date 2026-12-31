# Rust 后端 · 017 整改与复验

## 输入与清理

初始及快进核对后的后端均为 `7802d126bc4c418950787b0ab89d5c56583c3d36`。Git 只有当前跟踪分支和工作树，无未提交、未推送或暂存栈。fetch --prune 修剪两条已失效的远端跟踪引用。保留 4,063,400 KiB Rust target、离线依赖、浏览器、历史构建及验收日志。仅 ruff clean 回收 40 KiB，仓库 du -sk 从 5,940,708 至 5,940,668。初始主线 `e1f4650e88d3329a648770afbcdfcc199861134f`，共同祖先 `315a1e8b986f4692015035fe19a591ed0c86f46a`，后端独有 275、主线独有 21。主线变动 90 文件，含上传、计划冲突、提示词编辑与清单，双方均改 README 和文档索引。

## 原始边界

只读[联调决策](https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/017-decisions.md)、同提交 review.tsv、017-open-items、验收和对照。67 项关闭 7，余 60 中后端独立 1、共同 12。017 的 C/D 使用本轮初始 Rust 和 e1f4650e / 622b3061 两版 Web，首测 808/925、865/918，复测仍有 113、50 个输入失败。A/B 分别 812/923、889/908。旧证据不替代新组合。保留 INT-013、024、025、055 等关闭记录，独立联调负责最终销号。

| 原单 | 核对入口 | 原始现象与复验分工 |
| --- | --- | --- |
| INT-015 | F24-058，包来源 | 后端单提交假设，联调须固定分源复验 |
| INT-016 | F07-020、021，H020/E00/H075 | 导入缺证 0/12，重连和重启各 12/12，主线核对提示 |
| INT-018 | F24-103、157 | C/D 独立审计未签发，工程退出 2 |
| INT-026 | F20-041、W23-097、T09 | WebKit C 替换异常，D 原输入通过 |
| INT-027 | 终端 WS | Firefox 合成粘贴缺输入，补齐后完成，真机待测 |
| INT-033 | F10-002、H081 | 触摸最终复核联合断言，后续四组未再现 |
| INT-036 | F19-007，H065/097 | 两端保留空标识，需过滤 |
| INT-037 | F09-077、F21-019，H073/079/114 | 首次身份转换被当作换号撤回 |
| INT-038 | 邀请 | D 迟到回执后页面内容检查未走完 |
| INT-040 | H114 | 无效排序后的两目标读取数量异常 |
| INT-042 | F10-031、036，H054 | 损坏批次 Python 200、Rust 404 |
| INT-053 | 手机计划 | D 的 Python 对照右滑超时 |
| INT-058 | H114 | 越界后 GET 未分类，32 次补测未再现 |

## INT-015 · 多来源验收

按 017 的 C/D 来源重放，原三提交相等条件拒绝两个组合。仅矩阵检查显式接收 `--matrix-source RUST_COMMIT WEB_COMMIT EVIDENCE_SHA256`。联调先用独立核对的装配回执锁定同目录 backend/build-evidence.json 摘要，再将两个完整提交和该摘要交给 rust_regression.py。回执、来源树记录、包信息、可执行文件及资源清单须匹配，前版、发行和长稳仍限定同源。请同步校验器摘要并在两组原包重验，合成回执不能替代实际装配。

以私有 TMPDIR 和 scripts:backend:tests 运行 unittest 的 test_rust_matrix_source、test_rust_order_seen_assets、test_rust_soak_evidence、test_rust_acceptance_coverage，40/40。未设私有临时目录时旧夹具拒绝初始化。已核对两版计划元素的直接子定位、资源清单和分片正文到 EOF。浏览器和 TLS 另列实际结果。

## 主线固定与 INT-016

本轮选择 `8e1e7347c34440738a87baf6ce4a6781f71cebd7`。该 [017-rules] 的 64 条定义变更引用同一 468e1543 决策，共 13 项产品规则。分步收录，保留原版，当前仅评估 Linux x64 宿主。原版 Web 首次合入绑定目录版本的上传，必须同步原版参考和契约。隔离预演无冲突。

初始 `b652c376` 已按同一授权、绑定、账号与凭据证明筛选。Python 默认验证成功仍可能没有 target_recovery 行，改回默认策略也可能有行无证明。此时不触发 SSH，后端通过 H079 的可空 errorCode 表示 `import_verification_required`，由两版 Web 映射「导入后需验证此连接」。导入标志仅供提示。普通未导入状态、人工停用、撤权、失败或凭据失效不据此恢复。H075 成功清提示，保持策略和修订。

隔离源码快照运行 `verify-rust-container.sh cargo fmt clippy build` 和 `--reference e1f4650e88d3329a648770afbcdfcc199861134f import_recovery`，14/14，15 个 HTTP 操作模型。覆盖有效密码和专用密钥、身份变化、主机变化、撤权、默认和扩展手动断开、禁用、遗忘、替换、旧证明退役、回到默认策略、默认无行及有行缺证。缺证首次和再次重启均不自动接入，明确重连后登录及工作台恢复。核对授权对账、旧备份独立还原、出现较新凭据证明时阻止直接回退、撤权后不恢复已撤权限。使用合成回环 SSH，未操作生产数据。最初格式检查和并行开发中间态编译曾失败，以上结果来自隔离复验。

## 合并与终端

合并 `e38585db0dcb56a7fd87b153b0f632f25ec4a290`，父提交依次为 `4ee159d2b91c86ab26d6c8c67884bc291878216b`（INT-016）和上文主线。预演树和提交树同为 `86404064a475120b4f8da72a4b8fc044861fd6d7`。清单、原版前后端、测试及 v2 契约与主线相同，Rust、专用配置、脚本与进度原样保留。原版 npm build、Rust fmt、严格 Clippy、build、504 项单测通过，另 4 项按默认忽略。仅挂载 dist 的 Docker 入口缺少浏览器环境，v2_contract 在 H016 出现 FileNotFoundError。改用 rust_regression.py 的完整浏览器夹具验证通过。切换源码快照时 Cargo 曾复用旧程序，已按依赖文件与程序摘要识别并重新编译，最终单文件从 Git 归档重建。

### INT-026

017 的 channels-C 在 Rust replacement 失败，D 同脚本通过。复用联调 select_engine 的 WebKit 启动替换，脚本 SHA-256 `479f224ccc7a91c20e3e04385913b479409afc0c34670bbd763f2557cbef42eb`。保留 12 秒和原始 waitForEvent，使用 Playwright WebKit 2388、隔离回显 SSH。初始程序在第二次刷新、旧实例等待 close 时抛 Socket error。原版 TerminalPane 先发 close 控制再关闭 WS，原实现停止 PTY 后发送关闭帧即释放 TLS，未等对端关闭，亦可能未刷出对端先关的回复。

Rust 在原 2 秒清理上限内完成双向关闭，停止转发后不再执行输入。关闭流程对照快照连续 3 次通过原 replacement，保留旧桥关闭、仅一次 PTY、无输入、无新建或 kill、只读重查新实例等断言。终端 7 组、http、appearance_browser、order_seen 均已通过。早期 HTTP 使用旧 Python 返回 404 而预期 422，另 5 组在合并跨期采集触发 wrong_catalog，原失败保留，按新契约及核验摘要重跑 6/6。http 含完整 TLS 正文核对。独立联调需固定新包复验 C/D，并分记 socketerror、close 和实际界面。未测真实剪贴板。

### 验收工具同步

合并后旧 rust_matrix.py 仍固定 315a1e8b，F24 和 OpenAPI 已变化。新增 rust-baseline-017.json，锁定父树及主线，复核 API、事件、F24、web.jsonl 和任务摘要。H086 新归属 F11-023、024、030。保留 315a1e8b、早期主线与 P6 历史复验。test_rust_baseline、test_rust_inventory_delta、test_rust_inventory、test_rust_matrix、test_rust_acceptance_coverage 共 65 项通过。联调装配请携带新来源文件。

## 正式规则及归属

### INT-036 · F19-007

原目录仅检查字符串类型。向第一页加入隐藏、缺失、空串、空白和 null，旧 Rust H065 返回额外项目。设备和会话共用同一投影，过滤无效标识，缺失、空或纯空白展示名回退为原标识。按原始行数限制 500 项，过滤不能多取下一页。模型写入仍核对可选目录。两项单测及 models、capabilities 通过，含两入口、多页、重复游标、500 个无效项仍有后继时 409 且只读 5 页、拒绝空白写入和未泄露内部字段。冻结 Python 保留原样对照，主线与联调另跑新规则。

### INT-016 · 单测补证

默认已保存版本与完整证明分开判断。单测覆盖凭据替换、缺摘要、补齐摘要、显式离线和错误优先级，不将提示当作授权依据。对应生产修改见 4ee159d2。

## 上传及共同责任

INT-054/055 的 Rust 产品实现为 d7758a20，逐件复核脚本 d4f72e44。合入前后分别从 Git 对比，旧原版页面未发版本头，合入 909da767 和 a8653eed 后，选件绑定目录对象、每件重新读取 H086、H101 带 X-RC-Project-Directory-Version，回执也核版本。Rust 按用户、设备、目标授权修订和绑定、代次、线程实例、目录修订与路径签发。对上传前和写入中变更拒绝，目录切回须重新选择。未放宽现有协议。

合并树单独编译原版 Web 与调试单文件。用 rust_regression.py 跑 v2_contract、input_browser、directory_admission、project_boundary，4/4，另跑 test_rust_input_browser.py --last-control 两端通过。合成 SFTP 的边界内 201、超限 413，缺失、格式错误和重复头 422，过期 409。检查直接和转存、切回、同名冲突、逐件落点、注销、取消、超时、没有误删其他文件，断链后无法联系远端时仍不能保证立即清理。H061 非法名、H101 中途注销的双端错误码差异和其他 6 项见[共同责任复核](backend-017-shared.md)。请独立联调保留移动端及两个页面的拒绝、无重试、错目录零落盘检查。

### INT-042 · F10-031、036

冻结主线 Python 对内容与摘要不符曾返回 200。Rust 已核清单摘要，但 SQLite 弱类型下字段不可解码时直接 get 可能中断。H054 现保留所有原始成员逐项核对绑定、顺序、数量、受理决策、操作和复核时间。损坏的在途操作及批次不自动结算，读不出字段、错绑、多余成员和缺失一律 404，实际事务错误仍传播。独立复审追加错绑的第三成员和 3 个 submitting 损坏样本，防止过滤多余行、提前结算或返回旧结果。

隔离 Rust p3_writes 扩展至 17 组异常，分别核对空回执、同号请求不重放、修复后原结果和归档调用次数。保留原双端损坏指纹与不存在批次检查。p3_writes、preflight、maintenance、management 共 4/4，另有字段和状态单测。Python 内容差异交主线，两个页面应提示「无法核实批次，请人工核对」，禁止沿用缓存和自动再归档。

### F24-098 · 预算来源

新上传界面采用主线调整后的预算。旧资源测试只识别两版预算，重放报 Unreviewed stock budget script。按 8e1e7347 的实际脚本摘要固定新增的 6 个汇总上限，保留旧版摘要与分包检查。独立 Web 的 38 项预算、Python 资源 7 项和 Node 多代资源 7 项通过。workspaceWithControllers 为 200908/201000，otherJsCssRaw 为 1901407/1901500，需要继续关注余量。
