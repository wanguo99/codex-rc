# FE10 整体复验与清理

## FE10.1 全量核账

2026-12-28（北京时间）。清单 `96bfb982`，前端源码 `5446655a`，补验工具 `f2b528fe`。前端目录摘要 `7b97e151d0928af76e81d4b3657d8291bbe1f84a373d5f096caf5af65ac4275b`。本节统计截至 FE10.1。后续同一构建配对另计。

[逐项进度](frontend.jsonl)共 7,158 行，7,152 个生效 W 对应 942 个 F、8,388 条关联。每个 W 只按主责阶段统计一次。FE1 有 53 次同号 Rust 补验，FE2 的 21 条跨域增量仍以原主责归属计数。已替换的 6 项保留原行及 9 个生效后继。迁移涉及 33 个已移动或更名的旧文件路径，影响 171 个原阶段编号。原记录按对应提交核验，[反查工具](../../scripts/frontend_acceptance/review_ledger.py)同时解析现有实现位置。

### 逐号判定

| 范围 | 总数 | 已验证通过 | 部分验证 | 存在功能差距 |
|---|---:|---:|---:|---:|
| 生效交互 | 7,152 | 4,165 | 2,160 | 827 |
| 初始高优先级 | 250 | 73 | 152 | 25 |
| 主线部分验证 | 308 | 206 | 61 | 41 |
| 其中原浏览器条件 | 130 | 96 | 9 | 25 |
| 其中原浏览器断言 | 134 | 96 | 29 | 9 |
| 其中主线增量 | 44 | 14 | 23 | 7 |

各分组与总量有重叠。每条均可按原定义、主责记录、增补证据与剩余边界复核。仅有等待成功、驱动到达、共享断言、关联服务用例或 Rust 拒绝的编号不据此判定业务通过。7 个[人工复核项](frontend-review.md)中，W05-103、W18-564、W24-767、W24-768、W24-776、W24-781 已按分支修订通过。W19-700 的目标刷新与错误提示在 Python 和组件核对，Rust H088 不返回目标能力，单列差距。

以每项可追溯的首个独立依据统计。原分支断言 3,835、三内核新增分支 1,020、独立原断言 1,382、同号配对 557、补充断言 260、条件后结果 45、服务用例 17、通知投递 16、增量断言 14、专项复核 6。一个编号可有多种证据。上述 557 仅表示按此顺序选用配对作为依据的数量，不能用来估算两端覆盖率。

### 本次补验

[新增记录](frontend-fe10-1.jsonl)覆盖 FE1 的 215 项、FE2 的 521 项和 FE3 的 300 项。三内核分别取得 1,020 个带编号的结果，另有 16 个 Python 通知用例。按清单与原记录逐项复核后，保留未验证的例外、服务、真机和供应商限制。W22-149 旧夹具检查 `/state`，与正式 H079 的 `/status` 路径不同。调用方设 12 秒，HTTP 层通用兜底 25 秒，本阶段下调为部分验证。旧判定保留，实际取消时间另由实包补验。

- Chromium、Firefox 各通过 526 个用例执行，WebKit 521 个。每种内核涉及相同的 71 个历史文件。分批匹配时两份文件重复，Chromium、Firefox 对注册票据各追加一次 5 项的独立复验，不重复计号。
- WebKit 拒绝读取系统剪贴板。注册、恢复码和管理面板改用隔离页面内存，保留复制点击、共享取消和回退的内容断言。Firefox 密码框检查声明的自动填充属性。管理选项的跨进程读取反复引发页面崩溃，改用页面内逐项检查原控件的顺序与内容。未证明操作系统剪贴板可用。
- WebKit 抓取共享预加载依赖时可能与匿名页重叠。W01-024 在发起导航前监控工作台分包本身，未获身份时不请求。W07-022 复核边缘、延迟、短滑、纵向和有效右滑。W07-070 延迟账号返回后只更新同一定位。W07-076 刷新后仍选原归档行，无可编辑输入、正文订阅和会话写入。
- 回放直接装配已经迁出的导航、发件箱和实时订阅模块。W22-128 单独验证目录扫描的三秒计时器在作用域退出时取消。W22-211 等恢复提示退场后才断言原节点再次显示。W24-466 验证键盘打开教程和关闭按钮焦点。W24-716 验证更新遮罩期间终端隔离，收起后无补发。
- W24-393 至 W24-408 由[通知专项](../../scripts/frontend_acceptance/notice_delivery.py)逐号检查队列、目标、静音、前台抑制、去重、过期与备用通道。服务事件、目标和投递均隔离，没有向外部服务发消息。
- 核账脚本覆盖旧配对格式、后继、重复及引用错位等 6 项回归。另在内存副本注入缺一个浏览器、错组、调换编号位置、通知方法错位、篡改结果和替换构建 6 个负例，均拒绝归档。没有重写主线清单、历史测试和既有进度。

### 复核命令

在含历史提交的完整仓库根目录执行。下列查询只使用已归档数据。按旧号查询会列出所有生效后继。按 F 号查询可由 `phase` 与 `latest` 的文件和行号反查实现、断言、限制与对应版本。

```bash
python3 -B scripts/frontend_acceptance/check_ledger.py --all
python3 -B scripts/frontend_acceptance/review_ledger.py
python3 -B scripts/frontend_acceptance/review_ledger.py --id F22-032 --jsonl
python3 -B scripts/frontend_acceptance/review_ledger.py --id W19-346
python3 -B scripts/frontend_acceptance/review_ledger.py --partial --jsonl
python3 -B scripts/frontend_acceptance/review_ledger.py --priority
python3 -B scripts/frontend_acceptance/test_review_ledger.py
npm --prefix frontend run test:matrix
```

若要重跑新增分支，准备依赖及三种浏览器。匹配历史文件可分批执行，使用各次标准输出给出的隔离目录作为导出输入。[导出脚本](../../scripts/frontend_acceptance/review_probes.py)校验源码、构建、观察日志、全部引擎及测试位置，并执行 16 个 Python 通知用例。导出结果不直接改写结论。

```bash
npm --prefix frontend run build
files=$(python3 -B scripts/frontend_acceptance/review_probes.py --match)
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" python3 -B scripts/frontend_acceptance/run_browser.py --suite history --cases --conditions --jobs 3 --match "$files"
done
```

## FE10.2 双服务配对

### 首批单文件和入口

2026-12-28 在隔离目录使用提交 `c8adad8b3a2773012e4ef17eb4f8148b483d3275`。Python 和 Rust 源码树分别为 `87777da5` 和 `eb5f1a54`。只构建 Linux x86_64 测试单文件，未制作正式发布或操作维护服务。

| 候选 | 字节 | SHA-256 |
|---|---:|---|
| Python | 48,915,392 | `16f9e4c3476db9f078a878ab44d7f8205416d3f947b326e79c7e22e10e5d364e` |
| Rust | 16,998,264 | `297e08cb2c38c3c2d4bdeb7d3116f34d3a972a5c9bcd1002e8b7c4c7ec6f787b` |

- 首次 Python 容器安装依赖下载超时。按两份锁定清单补齐本地缓存后断网构建通过。内嵌文件导出后逐字节匹配待测 dist。Python 后端发现 1,011 项，1,002 项通过，Windows Winsock 两项和 NTFS 七项按平台跳过。
- Rust 构建通过 18 项单测。关闭外网的临时 CLI 0.180.0 通过双客户端同步、问题和审批重放、原生操作完成及历史显式恢复。复核了 18 个 v2 操作，未接入真实会话。
- 每个内核在 Python 单文件、同源码 ASGI、Rust 单文件上分别执行 [入口和身份](../../scripts/frontend_acceptance/runtime_pair.mjs) 46 条检查，三份结果逐项相同。各次均通过 HTTPS 校验 111 个公开资源，路径及内容摘要 `4eaa2a2b8713f56452367383535d69eed66eb90fbadd9dcab657106525397547`。Brotli 与 gzip 各 79 份，原始编码字节摘要 `55d2e69937b994d4180c72d49c4e3a0601da89f5e834b2fad894d5a3ff4b07fb`。摘要算法见 [verify_dist](../../scripts/frontend_acceptance/runtime_pair.py)。首轮 Python 包的退出码假设不适用于单文件父进程，复验使用现有打包检查判定子进程已正常关闭且无服务错误。
- 不带补验选项的 [Rust 服务检查](../../scripts/test-rust-server.py) 仍因 H114 预期 401、实得 405 失败。默认条件保留。显式验证未注册的条件下要求 405、空响应、无重定向和新 Cookie。其余 113 条标准路由中 41 条明确拒绝、17 条返回占位，这 58 条均未派发。服务声明另列 15 个部分路由。本次含隔离代理的综合检查核对了 40 个 v2 操作的模型和 17 个占位响应结构。路由可达性不计作具体业务验收。
- 只指定 H114 缺口时，窄屏 macOS 代理用例等待登记超时。Rust 扩展报告 macOS，主线平台契约未列出该平台。独立[浏览器边界](../../scripts/rust-browser.mjs)实测只发送一次主机检查且仅有地址、端口、账号，显示错误后可取消，未提交凭据、登记或创建会话。Windows 与 macOS 的服务侧合成代理通过，macOS 的主线页面接入仍阻塞。

### 单文件复验

在测试源码目录准备与两份候选相同的 `frontend/dist` 和已安装的三内核。令 `PYTHON_BINARY`、`RUST_BINARY` 指向本机隔离构建的测试单文件。两项显式选项要求缺口仍然存在，后端或前端补齐能力时会失败，届时需恢复严格同验。代理测试只使用 Docker 内部网络。

```bash
set -e
export PYTHONPATH=backend:tests:scripts
for browser in chromium firefox webkit
do
  PLAYWRIGHT_BROWSER="$browser" .venv/bin/python -B scripts/frontend_acceptance/packaged_python.py "$PYTHON_BINARY"
  PLAYWRIGHT_BROWSER="$browser" .venv/bin/python -B scripts/frontend_acceptance/runtime_pair.py
  PLAYWRIGHT_BROWSER="$browser" .venv/bin/python -B scripts/frontend_acceptance/runtime_pair.py --rust-binary "$RUST_BINARY"
done
bash scripts/test-rust-native.sh "$RUST_BINARY"
.venv/bin/python -B scripts/test-rust-server.py "$RUST_BINARY" --browser --proxies --verify-missing-order --verify-macos-boundary
```

### 身份、偏好和连接配对

首批按服务、参数和浏览器去重，沿用上面的两份构建。后续功能夹具中的 Python 使用同产品树 ASGI 和同一份静态文件，Rust 直接运行单文件。用户、目录、设备、SSH 目标和原生操作全部隔离。三内核都运行桌面和触摸分支，具体视口依用例。桌面入口的重复参数试跑未纳入窄屏证据。

| 首批 | 场次 | 带编号检查 | 出现过的不同 W |
|---|---:|---:|---:|
| Python | 201 | 3,863 | 642 |
| Rust | 189 | 2,792 | 465 |

两端有 460 个共同编号。部分脚本还会检查环境前置、受控响应、明确拒绝或后续恢复，不能把场次、检查数和通过的 W 数混用。

- [目标状态期限](../../scripts/frontend_acceptance/status_deadline_pair.mjs)只延迟首次实际 H079 成功响应的浏览器交付。调用方设置 12,000 ms，实测 12,000 至 12,001 ms 取消。主动重开详情时同代次仍在线，无连接写入。与基线相同，[共享 HTTP](../../frontend/src/adapters/http/client.ts)对真实 `/status` 单次计时仍为 25,000 ms。使用 `FE_H079_STRICT_ATTEMPT=1` 追加的内层 12 秒断言双端各三次均失败。W22-149 区分用户可见期限与内部计时，不将旧 `/state` 的模拟结果外推。
- [设备清除](../../scripts/frontend_acceptance/profile_device_pair.mjs)曾在正文出现、控制权限仍未到达时粘贴合成文件。暂缓控制响应可见禁止粘贴提示。现在等待附件可用并确认草稿还在，两端三内核共 6 次通过。
- [恢复命令](../../scripts/frontend_acceptance/copy_observer.mjs)用同一调用的取消信号区分 H070 和并发轮询。未区分时出现第二个无关的 H070，内存复制仍然一次。修订后 Linux 双端 12 次和 Python 合成 Windows 6 次通过，逐次核对目标、代次、身份和内存复制次数。未执行命令或访问系统剪贴板。Rust 在该回环夹具无法提供等价的 Windows 预配入口。
- 初轮 WebKit 连接详情和 Firefox 偏好等待失败，独立复验保留原断言通过。三内核分别通过隔离 HTTPS 登录及终端验证，Chromium 另通过 6 项回执与跨设备浏览器测试。

### 工作台与终端

- 三内核分别通过工作台 63 个文件的 604 项测试。终端单独完成 Python 249 次、2,957 条检查及 Rust 12 次、36 条检查。WebKit 模块加载失败时取消握手的首轮观察失败，单独运行同一脚本通过。Rust 只覆盖默认关闭边界。Python 模拟不接触真实终端，不向实际会话发送输入。
- [历史阅读夹具](../../scripts/frontend_acceptance/fixtures.py)漏装从读取器迁到工作台的恢复订阅，三内核都观察到重试 0 次。已用真实端口和工作台监听器装配，保留 2 次重试和卸载后不增长的断言。首次 Chromium 附件转存弹窗等待超时，WebKit 扫描序列受上轮刷新影响。三内核逐一复验这三个文件各 28 项通过。[扫描探针](../../scripts/frontend_acceptance/case_groups/catalog_scope.mjs)另等按钮重新可操作才记录下轮请求，继续要求每个目标按顺序扫描、读取活跃行和历史页。

### 目录、阅读与执行面板

首批 48 个入口的 Python 和 Rust 各 285 场。Python 3,765 条检查涉及 520 个 W，Rust 2,817 条涉及 350 个 W。这里单独统计 [排序探针](../../scripts/frontend_acceptance/pair_probe.py)的拖动操作。Python 26 次 H114 返回 200，Rust 26 次返回 405，均核对后续权威顺序。另有 Python 受控模拟拒绝 26 次，不计入 Rust。拒绝时重新读取当前目标偏好，保留原行序，不宣告成功。

[执行面板](../../scripts/frontend_acceptance/activity_outputs_pair.mjs)在窄屏 Firefox 首轮关闭时，视图已卸载，测试尚未观察到取消活动订阅的帧。改为等到对应次序的帧，再核对请求数、作用域、活动标记、订阅序号、按钮状态与原回复。双端三内核桌窄共 12 场通过。

### 失效、退避和写入竞争补验

- [扫描](../../scripts/frontend_acceptance/catalog_watch_pair.mjs)、[退避](../../scripts/frontend_acceptance/catalog_backoff_pair.mjs)、[写锁](../../scripts/frontend_acceptance/catalog_contention_pair.py)及[首读与翻页](../../scripts/frontend_acceptance/reader_loss_pair.mjs)双端各 24 场，Python 144 条检查涉及 12 个 W，Rust 129 条涉及 9 个 W。确认使用相同前端、合成账号、独立临时数据库和 SSH 夹具，按实际到达的分支记录。
- W08-124 至 129 核对两个临时设备的共享扫描。最后一个工作台 WSS 离开后再取 5.6 秒窗口，Python 未新增扫描，Rust 在 SSH 存活时仍扫描。已加载集账号核验不完整时，Python 经 1、2、5、10、20 秒退避后降级，手工恢复并核对在途 H078。Rust 首次遇到相同结果即连接失败，未验证排队。
- W09-246、247、249、250 在合成个人状态库施加排他锁。Python 的 H114、H074 均命中竞争，分别核对提交一次、延迟期间换号后整笔拒绝及持久记录。Rust 的 H114 返回 405，H074 在个人库仍占用时已提交，第二目标写前换号返回 409，不能证明延迟期间的复查。窄屏 Chromium 的 Rust 第二目标初次等待超时，原脚本独立复验通过。
- W12-095 首读真实 404，错误行和选择同时撤下，仍可打开另一会话。W12-093 的初版翻页夹具曾移除全部请求头，Rust Chromium 一次未通过。[修订后](../../scripts/frontend_acceptance/expired_session_fixture.mjs)保留设备及其他原头，仅清空游标 GET 的临时登录 Cookie，收到真实 401 后在 H027 复查时撤销浏览器临时登录。双端 12 场均回到登录且只发一次游标请求。该操作故意控制浏览器身份，不代表生产会话自然过期。
- 另补[重开](../../scripts/frontend_acceptance/reopen_pair.mjs)、[菜单修订](../../scripts/frontend_acceptance/menu_revision_pair.mjs)、[通知](../../scripts/frontend_acceptance/notification_retry_pair.mjs)与[搜索重试](../../scripts/frontend_acceptance/search_retry_pair.mjs)双端各 21 场，Python 156 条检查涉 26 个 W，Rust 114 条涉 19 个 W。H090 首次交付中断后只重试相同的只读查询一次。Rust 占位保留查询，未伪造命中。窄屏 WebKit 的 Python 独立复测有 2/4 次在打开搜索时报告页面尺寸错误，4 次业务断言都到达。已在主线与本次构建复现，留给 FE10.3 单独复验。
- WebKit 历史拖动用例曾在移出落点后、切只读前读到旧占位序号。后续位移由 [rowDrag](../../frontend/src/shared/browser/rowDrag.ts) 合并到动画帧。[运行副本](../../scripts/frontend_acceptance/fixtures.py)按原 tick 等待渲染，再验证序号、只读切换提示和两个写入数为零。Chromium、Firefox 各 1 次，WebKit 连续 3 次，每次 7 项、68 个断言位置均通过。

### 同号操作和批次隔离

三内核的历史工作台均完整通过 215 个文件、1,456 项用例。Chromium、Firefox、WebKit 分别到达 6,522、6,523、6,516 个断言位置，以各自完整通过的运行计算。浏览器条件造成的行数差异不换算为 W 数。

[手动核对](../../scripts/frontend_acceptance/receipt_targets_pair.py)在 `c8adad8b` 上两端各 30 场、66 条检查，覆盖 W21-012、014、074、075。控制相同的临时操作号和原始会话号，在两个授权目标分别发出一次合成消息，延后 H066、H068 或 H069 的交付。已核对授权范围、未决操作和另一目标日志。

[并发对照](../../scripts/frontend_acceptance/receipt_parallel_pair.mjs)另核 W21-102、159。在首个目标的真实 H068 响应到达、尚未交付时，观察第二目标发起的自动查询，随后仅核对第二目标。人工打开记录产生的读取不计入自动查询。两份前端构建分别配对 Python 和 Rust，使用三内核桌面和窄屏，共四组各 12 场。

| 前端 | 两个目标的操作号 | 第二个目标自动 H068 | H069 后第一个目标的请求 | 严格断言 |
|---|---|---:|---|---:|
| `c8adad8b` | 异号 | 1 | 有效 | 12/12 |
| `c8adad8b` | 同号 | 0 | 取消 | 0/12 |
| `28491b41` | 异号 | 1 | 有效 | 12/12 |
| `28491b41` | 同号 | 1 | 有效 | 12/12 |

旧版在检查自动次数时失败，取消状态取自此前的独立观察。所有场次均保留第一目标未决记录和第二目标新草稿，各目标各发送一次，只有一次人工核对。

[操作日志](../../frontend/src/application/commands/operationJournal.ts)及[会话管理](../../frontend/src/workspace/lifecycleStore.ts)用原目标、连接代次、会话和规范化操作号定位单笔核对。批次按原目标、连接代次和原批次号恢复，再按会话定位成员。[界面](../../frontend/src/features/lifecycle/useSessionBatch.ts)仅在同一作用域使用本地标题。HTTP 原始编号、存储字段和新代次授权复查不变。

- [领域测试](../../frontend/tests/commercial-ui/domain.test.mjs)新增 6 项。旧版 6 项均失败，修复后含原有 14 项共 20 项通过。涵盖重载后自动读取、手动取消、同号批次重建、按成员保留和释放、同号单笔与批次分别调度。另核对跨目标批次标题。历史测试仅在其单一批次的上下文解析原始批次号，仍检查成员顺序和权限。
- 三内核各通过 79 项操作测试、15 项回执相关历史用例和 30 项工作台用例。类型、格式、构建、架构、资源预算、领域、会话列表、运行时、会话、交互、身份协调和静态入口检查通过。Chromium 另通过身份基线和交互性能。
- 用 `28491b416216c146552cc6ae17bc95fee5014705` 分别构建两个 Linux 单文件，Python 48,915,008 字节，SHA-256 `2390a434b1d536cdf92afb6dfb052a4cdc5b5556c8bd98d753d5cfb53cb49da8`。Rust 16,998,264 字节，SHA-256 `931a0341437251ee8f2a3b5338ef80e24edec0197e890a60ccb5fc9709b7ea5d`，构建时 18 项单测通过。只用于隔离验收。
- 两个单文件与 Python ASGI 在每种内核分别通过相同 46 条入口检查。111 份公开文件的清单摘要为 `bfdfe6c1f87a1a5242a8ca073c068ba6e9319df2a6747c9d3b321781c2611510`，79 份 Brotli 和 79 份 gzip 的合并摘要为 `af2795ce3426c4cc24fd9d7329d65839539972a9ed9a110eae155b7f2480035a`。

### 权威回读和偏好变更

下列证据属于 `c8adad8b`，只计对应视口与实际输入。

- [目录和搜索过期](../../scripts/frontend_acceptance/catalog_expiration_pair.mjs)、[筛选排序](../../scripts/frontend_acceptance/catalog_slots_pair.mjs)、[排序回执](../../scripts/frontend_acceptance/catalog_receipts_pair.mjs)和[勿扰修订](../../scripts/frontend_acceptance/catalog_mutes_pair.mjs)双端各 24 场，Python 189 条检查涉及 22 个 W，Rust 108 条涉及 9 个。W08-111 至 113、W09-039 分别对 H045、H052、H080、H090 核对临时登录缺失、401、H027 复查和没有重发。W09-201 只计 Chromium 触摸长按，另两核窄屏鼠标单列。
- W09-226 至 238 先确认 Python 的 H114 返回成功，再仅修改交付给前端的回执副本，检查实际 H073 与原响应一致且只有一次写入。Rust 原请求已拒绝，不制造成功。另在回执交付前撤销一个合成目标，回读只查存续目标。W09-093 的 Python 两设备经历三次 H016，延迟中间的读取，第三次修订后以最新读取为准。Rust 拒绝完整偏好，另一端重开无新值。
- [侧栏和主题](../../scripts/frontend_acceptance/rail_theme_pair.mjs)、[菜单键盘](../../scripts/frontend_acceptance/menu_keys_pair.mjs)和[设置事件](../../scripts/frontend_acceptance/event_settings_pair.mjs)双端各 9 场。Python 123 条检查涉及 33 个 W，Rust 102 条涉及 26 个。包含失败保护和占位路径。

### 消息和待交互请求

`c8adad8b` 首批共 44 个入口。Python 672 场、6,832 条检查涉及 908 个 W，Rust 672 场、6,100 条检查涉及 767 个 W。覆盖输入与草稿、发送前核验、回显归并、操作历史、人工审批、结构化回答、待处理状态和焦点。范围含正常响应、受控故障与后端未开放的边界。独立的同号回执问题见上节。

- [访问拒绝](../../scripts/frontend_acceptance/interaction_access_pair.mjs)双端各 36 场。每端 18 场直接核对 W18-712，另 18 场按 W18-651 至 653 核对浮窗路径。401 来自移除临时登录之后的真实 H091，H027 复查匿名。403 和 404 来自真实读取后的受控交付。阻塞随后的目录刷新，检查旧正文、输入和旧题已撤下，保留可访问提示，没有发送回答。其他目标隔离另由工作台专项核对。
- [草稿](../../scripts/frontend_acceptance/interaction_drafts_pair.mjs)、[修订](../../scripts/frontend_acceptance/interaction_revision_pair.mjs)、[发送回显](../../scripts/frontend_acceptance/delivery_echo_pair.mjs)分别记录原编号、任务作用域与交付次序，不将面板切换、红点仍在或按钮可用单独计作成功答复。

### 草稿复查失败和重试

[W15-106 配对](../../scripts/frontend_acceptance/draft_notice_pair.mjs)在 `28491b41` 用可恢复的旧代次文本、同号独立目标和受控失败复现。桌面与窄屏各 12 个重试或换会话组合失败。桌面警报只在列表显示，窄屏没有可访问的警报。24 次内有 22 次重试后仍残留。另 24 个旧成功或旧错误迟到的对照通过。

[草稿恢复](../../frontend/src/features/composer/useDraftRecovery.ts)将错误交给当前编辑区的警报。进入重试、换会话或不再可恢复时清除。只有本次选中与原恢复源都匹配才交付，权限失效由带作用域的读取先撤下。[附件](../../frontend/src/features/composer/draftsStore.ts)改用同一会话引用，一次更新同一批图片和文件。最初的入口包 200,053 字节超过 200,000 字节门槛，调整后 199,986 字节，未上调预算。

- `4efae1788345443f3317d5083d17847ba20ee7ea` 的 48 个组合全部通过。两端各 309 场相关输入与消息配对均完成。回执修复版 `28491b41` 的相关配对另有两端各 219 场。不同构建和重复触发按档案分开。
- 会话列表 134 项、会话 50 项通过。类型、格式、架构、身份预算、构建、静态资源、交互性能和无障碍均通过。工作台与平台每核 41 项。首轮历史挂载仍调用旧的分步附件更新方法，三个内核各失败一次。更新隔离挂载后相关 14 份历史测试分别完成 109、109、108 项。保留原验证条件。
- Python 单文件 48,914,976 字节，SHA-256 `4793bfbcb7f5c50760153263b1a4f060d32e249568583e79b68fa71df1609406`。Rust 单文件 16,998,264 字节，SHA-256 `132d04a53288519931ad877f046c24170c4dfc2fffd8fa18a62d2654e847d92e`，18 项单测通过。单文件和 ASGI 每核同验 46 条。111 份公开资源的清单摘要 `1444d3d2d8945fff57ee90f2f2d4281a8e6ed999773678a069ef962beb2c314a`。Brotli、gzip 各 79 份，压缩摘要 `4903df5d5977cad7dcd06494562ae8adf6916e941ec31b9ee0529d84b802b3dd`。
- 2026-12-28 按要求启动独立 8002 预览，使用上述 Python 单文件、独立配置和新状态库。没有调整 7002 或公网入口。初装包没有升级保留清单，内置 `--probe-service` 在读取该清单时结束。另以部署证书核验回环和局域网两个入口，页面和本次构建的全部公开资源逐字节一致，就绪返回 200，匿名目标读取 401、事件握手 403、已移除的 v1 路径 404。三内核匿名登录页可输入，未使用实际登录、SSH 目标或会话验证。
