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

### 目录、书签与偏好补验

- [目录刷新](../../scripts/frontend_acceptance/refresh_queue_pair.mjs)与[控制读](../../scripts/frontend_acceptance/control_catalog_pair.mjs)共 24 场、108 条检查。核对窄屏单目标与桌面五目标的工作台首帧、隐藏与恢复、探测和最早刷新时间。只控制后续修订及可见性，隔离独立十秒全量轮询。补读时核对代次，不把选中会话附带的 H070 计为目录刷新。五目标 Python 环境按限流等满登记窗口。
- [目录时钟](../../scripts/frontend_acceptance/directory_clock_pair.mjs)、[中断](../../scripts/frontend_acceptance/interrupted_panels_pair.mjs)和[协作提示](../../scripts/frontend_acceptance/live_facets_pair.mjs)等 12 组共 72 场。W22-091 保留错误行，W22-097、098 复核第一个 250 毫秒刷新时点，W22-099 断开时主动取消在途额度请求，已核问题转为待核。W22-111 首次 Rust Chromium 在 H045 交付后才收到首帧 E04，导致额外 H086。复验先等同目标 E04 到达再交付 H045，保留计数限制。首次修剪用例缺少换代夹具，补齐依赖后六场通过。Rust 原生协作和执行、用量值、归档读取和通知定位的缺口分开登记。
- `4efae178` 单独补验[发送](../../scripts/frontend_acceptance/reading_send_pair.mjs)、[待核编号](../../scripts/frontend_acceptance/reading_pending_send_pair.mjs)、[修订](../../scripts/frontend_acceptance/reading_revision_pair.mjs)和[拒绝](../../scripts/frontend_acceptance/reading_rejection_pair.mjs)等七组 84 场。513 条浏览器检查，78 场直接命中 W12-212、226、232。先核对版本再清空未决书签，换代时分别核验账号、配置与修订。两端均实测冲突、过时写入，Rust 完整 H016 被拒，无法得到禁用后再开启的同一条件。WebKit 首轮迟到读拦截会误拦其他请求，改为仅拦匹配设备的读取。
- W12-215 沿用[独立挂载用例](../web-feature-inventory/tests/reading-motion.test.mjs)和[阅读位置断言](../../scripts/frontend_acceptance/case_groups/timeline_motion.mjs)。实际阅读器在工作台根组件创建，切换会话或隐藏页面有自己的保存路径。已知整根卸载路径先使设备失效，未发现授权仍有效时单独卸载该宿主的产品入口，未将其记作本轮实包正向。
- [桌面外观](../../scripts/frontend_acceptance/appearance_guard_pair.mjs)双端三内核六场、72 条检查。旧字段集仅用于另一个临时设备准备初值，主页面仍发送完整 H016。先确认临时预览收起、固定偏好保留。恢复默认后切换到更新、关闭重开时，修订不变、无提交，浅色与 80% 宽度未变。读取失败保留旧设置，系统变色后标题保持所选偏好。Python 保存后只丢浏览器确认，Rust 实际拒绝，两者都保留编辑、提示核查且只补读一次。首次预演在替换响应和等待另一端变化时超时，最终先读完被替换响应的副本，再以重载明确核对另一设备修订。

### 操作回执与上传补验

[发布和切换](../../scripts/frontend_acceptance/receipt_publication_pair.mjs)、[历史恢复](../../scripts/frontend_acceptance/receipt_resume_pair.mjs)与[上传](../../scripts/frontend_acceptance/upload_receipt_pair.mjs)共 192 场。每端 96 场，31 个 W 有直接断言，27 个有两端观察。`c8adad8b` 运行 180 场。附件限制依赖合并后的编辑器写入，`4efae178` 运行另外 12 场。以下结论都限于合成会话。

- 两个目标可有同一个原始会话号。切换取消旧 H045、H067、H086。按原操作号核对时，旧状态或异动作不能错误推进待确认的消息。H068 返回的字段替换和 403 只发生在浏览器交付时。真实退出登录取消自动与手动核查。恢复操作在派发前被截断时，H068 真实返回 404，单笔核对按 1、3、8、20 秒运行四轮。逐次记录 12 秒信号，没有等待每次超时。
- W17-218 至 220 在工程上传期间单独发送一次纯文字。收到消息回执前进度仍在，收尾时浏览器中止上传一次，迟交后提示核查目录。Python 临时 SFTP 的文件已写入，Rust H101 返回 422 占位。不能凭浏览器取消推定服务端已回滚。先前等待上传成功提示的预演与清单取消规则不符，最终同时等到输入清空和上传中止，再验证迟到回调。
- W16-203 至 206 在 Python 已返回 201 后才交付错误文件名、大小、空体或错误状态。四种情况均停止本批。Rust 不具备该成功回执前置。两端 W16-214 均实测临时登录失效后的 H101 401 与 H027 匿名，只触发一次身份事件，未发第二项。W16-215 在浏览器截断首项并检查目录提示。W15-013 与 W16-001 核对默认值并受控收紧正整数限制，未覆盖所有非法参数及真实大图压缩。

### H079 目标状态读取期限修正

首轮严格模式在两个后端各三个内核失败。新增[HTTP 用例](../../frontend/tests/http-transport.mjs)先在旧实现复现，普通目标和编码后的目标 ID 都将 H079 计为 25 秒。[共享 HTTP](../../frontend/src/adapters/http/client.ts)现根据正式 GET 路径和已有会话常量设置 12 秒。普通读取与更新仍为 25 秒，正文仍为 30 秒。旧版测试副本通过[适配脚本](../../scripts/frontend_acceptance/fixtures.py)使用正式路径，保留原始文件、行号、断言和历史结论。

- 代码 `a20a6e228b503fa9e15aad2ce809c6f322f74ffa`。Python 单文件 48,914,408 B，SHA-256 `56cab366d349967b148a01e5aba375a4dbfeb4a4873bf22bdd71031fcf8ba55b`。Rust 单文件 16,998,264 B，SHA-256 `ade704d16cb825c3a6ab08ccd1164d9bb546d5976131418ced699e0215737376`，18 项单测通过。静态清单 SHA-256 `cd84146f95cc55f6ea8667d5a0e0faae8106c7e3fabab9c2b68d9fef98b2d2cd`。各内核 Python 单文件、ASGI 和 Rust 单文件分别核对同一批 111 个公开文件、Brotli 和 gzip 各 79 个文件，46 条入口结果逐条相符。
- 初稿重复引用会话路径，身份审计拒绝。复用已有常量后保持 16 处、18 次预算。Node 夹具分设浏览器对象和全局函数，首次误观察了浏览器对象上的清理方法。改查实际使用的全局清理后，六次计时器各自释放。类型、格式、构建、架构、资源预算、领域、身份协调和清单测试通过。Chromium 身份、交互性能与无障碍通过。三内核分别通过 HTTP 12 项、历史同步 16 项和相关工作台 85 项。
- [正式期限检查](../../scripts/frontend_acceptance/status_deadline_pair.mjs)启用 `FE_H079_STRICT_ATTEMPT=1`。两端三内核都记录到两次 GET 的 HTTP 计时为 12,000 ms。只延迟第一次成功响应的交付。调用方在 12,000 至 12,002 ms 撤销，第二次读回相同在线代次，未派发连接写入。
- Python 窄屏 WebKit 两次在[连接详情](../../scripts/frontend_acceptance/connection_pair.mjs)重新连接后读旧凭据响应失败。跟踪显示第一次凭据读已收到标头，H079 确认连接更换后可以取消首读并重新取凭据。两次跟踪均得到有效的后续响应。验收现在等待凭据请求完成，另外要求有效的凭据版本。保留原有目标、操作号、代次变化、授权和写入次数检查。两端三内核桌面与窄屏 12 场全部通过。首次未启动服务的本地调度只因 Rust 可执行文件尚未构建而停止，随后 Python 和 Rust 分别核验。

### 四个构建的配对汇总

2026-12-28，按每个产品构建、入口、参数、后端和浏览器内核保留一份有效记录。各文件首行记录清单、产品和测试提交、资源与两个单文件摘要、浏览器版本及统计。旧构建各自留档，修复版按受影响范围复查。重试、诊断与旧版预演不累加入表。四个构建中的相同入口会分别计场次，W 号另行去重。

| 产品与证据 | Python 场次 | Python 检查 | Rust 场次 | Rust 检查 | 合计不同 W |
|---|---:|---:|---:|---:|---:|
| [c8adad8b](frontend-fe10-2.jsonl) | 2,361 | 26,168 | 2,088 | 16,155 | 3,642 |
| [28491b41](frontend-fe10-2-receipts.jsonl) | 219 | 1,182 | 219 | 1,092 | 154 |
| [4efae178](frontend-fe10-2-drafts.jsonl) | 357 | 2,458 | 357 | 2,323 | 267 |
| [a20a6e22](frontend-fe10-2-deadlines.jsonl) | 45 | 708 | 39 | 663 | 130 |
| 全部 | 2,982 | 30,516 | 2,703 | 20,233 | 3,648 |

- 共 319 个入口，1,895 个后端与参数组合，5,685 场，50,749 条浏览器检查。另有服务专项检查及 H114 独立排序结果。H114 在两服务各核对 26 次移动，Python 另有模拟拒绝对照 26 次。Rust 405 只计入拒绝和回读检查。
- Python 有同号断言 3,639 项，Rust 1,872 项。两端均有 1,863 项，其中 1,839 项两端三个内核都有观察。只有 Python 的 1,776 项中，397 项保存可反查的 Rust 前置条件断言。只有 Rust 的 9 项没有继承 Python 结论。每项断言保留输入、视口、检查位置和结果。直接观察含拒绝、受控交付和占位，不据此计算业务通过率。
- 限定单条 W 断言明确记录的视口，宽度不超过 760 的模拟浏览器共涉及 2,859 个 W，标注触摸输入的有 2,838 个 W。多视口组合、排序和单独映射的非 W 断言未按此口径外推。真机 0，不能由模拟触摸、浏览器版本或场次推定真机验收。
- [核账工具](../../scripts/frontend_acceptance/review_ledger.py)按 W 号检查四份档案、有效断言、产品与测试提交、前一条引用以及各端实际观察内核。旧提示、条件等待、同一入口或相邻编号均不用于补齐缺失的直接命中。每个编号仅追加一次 FE10.2，当前证据按最近一次覆盖该编号的构建定位。对同号的其他构建仍可由引用追溯。

| 截至 FE10.2 | 总数 | 已验证通过 | 部分验证 | 存在功能差距 |
|---|---:|---:|---:|---:|
| 全部生效交互 | 7,152 | 4,785 | 1,145 | 1,222 |
| FE10.2 追加编号 | 3,648 | 2,134 | 292 | 1,222 |
| 初始高优先级 | 250 | 98 | 28 | 124 |
| 主线部分验证 | 308 | 221 | 17 | 70 |
| 其中原浏览器条件 | 130 | 101 | 1 | 28 |
| 其中原浏览器断言 | 134 | 104 | 6 | 24 |
| 其中主线增量 | 44 | 16 | 10 | 18 |

分组相互重叠。原部分验证中有 624 项取得通过依据，392 项确认差异。此前通过的 W22-119、224 和 W24-447 分别因 Rust 归档、计划及通知入口前置受阻改为差距。W22-144 两端都验证了读取重试，Rust 的查询返回占位。另在 `4efae178` 复核历史查询 12 场通过，但加载中查找与额度同帧到达时，Python 窄屏三内核均观察到状态栏高 28 → 54、正文高 521 → 495，保留部分验证交 FE10.3。OBS-03 的异常证据与普通首屏分列。

原 308 项中尚为部分验证的 17 项如下。

- W03-004、W08-127、W09-250、W10-230 分别受恢复入口组合、扫描与手动刷新并发、延迟置顶以及预留方法条件限制。
- W07-039、040、045、091、092、428 保留触摸实机和失效组合边界。
- W19-001、W23-001、002 和 W24-791 受归档或终端启用条件限制。
- W24-357、427、428 保留服务工作线程、旧入口与焦点调用的环境限制。

### 按编号复核

下列命令只读档案。按服务过滤表示有本轮直接观察，`rust-prerequisite` 单列能反查的 Rust 前置阻塞。按状态过滤使用逐项进度的最新结论。重跑时在隔离副本使用相应测试提交、产品目录与前端构建，选 Rust 时通过 `--rust-binary` 显式指定同批单文件。首次构建参数省略，另三份分别用 `--receipts`、`--drafts` 和 `--deadlines`。

```bash
python3 -B scripts/frontend_acceptance/review_ledger.py --observed both
python3 -B scripts/frontend_acceptance/review_ledger.py --observed rust-prerequisite
python3 -B scripts/frontend_acceptance/review_ledger.py --id W22-149 --observed both --status 已验证通过 --jsonl
python3 -B scripts/frontend_acceptance/run_pairs.py --id W16-203 --with-peer --list
python3 -B scripts/frontend_acceptance/run_pairs.py --receipts --id W21-159 --list
python3 -B scripts/frontend_acceptance/run_pairs.py --drafts --id W15-106 --list
python3 -B scripts/frontend_acceptance/run_pairs.py --deadlines --id W22-149 --list
```

使用同批构建和 `--deadlines --id W22-149 --rust-binary "$RUST_BINARY" --jobs 3` 从档案实际重放六场，结果与预期一致。另通过验收工具 51 项测试、九阶段归档校验、全量及分组反查。对比进度前后 7,158 行，只有 3,648 个生效编号的 `updates` 追加一条。

## FE10.3 桌面、移动和可访问性

2026-12-28（北京时间）。本阶段用三次前端构建比对相邻改动。按新增覆盖追加 [515 个 W 的记录](frontend.jsonl)，保留原主责阶段、旧输入和先前结论。Chromium、Firefox、WebKit 使用同一份静态构建分别连接 Python 临时服务和 Rust 单文件。每版另核对 Python 单文件与 ASGI、Rust 单文件的入口，每个内核、每个服务各 46 项，资源摘要相同。Python 两种运行方式的 46 项内容也相同。场次不重复累计额外单文件探针、旧包负例和失败复测。

| 构建与依据 | Python 场次 / 检查 | Rust 场次 / 检查 | 直接命中 W / 双端同号 | 修正内容 |
| --- | --- | --- | --- | --- |
| [`adaa07e7` 布局](frontend-fe10-3.jsonl) | 132 / 1,608 | 132 / 930 | 243 / 85 | 额度和待办晚到时的状态栏折叠 |
| [`8d58fe3b` 面板](frontend-fe10-3-panels.jsonl) | 96 / 2,130 | 96 / 1,356 | 395 / 215 | 布局切换后的返回焦点、分离管理功能加载 |
| [`e61c8426` 短屏](frontend-fe10-3-short.jsonl) | 45 / 1,227 | 45 / 936 | 241 / 167 | 桌面短屏让获得焦点的按钮进入侧栏可视范围 |

546 场、8,187 项检查。跨构建去重有 485 个直接命中，其中双端 226、仅 Python 255、仅 Rust 4。拒绝、占位及未满足前置分别保留，不能将同号等同于功能通过。另有 [43 个 W、47 个独立浏览器条件](frontend-fe10-3-focus.jsonl)，与服务直接观察重合 13 个。其余 30 个只记页面夹具。W20-019 的真实字体加载完成事件仅在 Chromium 和 Firefox 取得，WebKit 没有同号事件，仍为部分验证。

### 交互和负例复查

- W12-001、W12-278 在 H064 额度到达、H070 回读的同帧打开本地查找。旧包在 390 宽下状态栏和正文高度由 28 / 521 变成 54 / 495。让内容变更在当帧测量，尺寸观察仍排到下一帧，当前保持 28 / 521。显式展开、收起和查找词保持通过。Rust H064 占位仅复核本地查找及不显示虚假用量。
- W22-144 只评估读取性质的 POST 在首份答复丢失后的操作。两端均按原设备、原参数只重试一次，无写入。WebKit 没有再出现同帧布局观察器异常，故该项由部分验证转为通过。Python 命中只显示一次，Rust H090 仍返回占位，保留查询词，未显示命中或读取原文。
- 手机转桌面、桌面转手机、列表及会话分别核对返回位置。原按钮消失且焦点已丢失时，按界面返回当前入口、导航或会话返回按钮。已有新焦点时不接管。25 个返回位置条件中，原包每个内核失败 15 个，第一版修复后余 2 个。W03-128、W24-596 在 1025×300 下焦点虽正确，头像与版本按钮仍在可视范围外。只对已获得焦点的入口就近滚动，三内核均已 25/25 通过，页面横纵坐标未移动。
- 旧版 `fb36f842` 登录后实际增量 225,948 B，预取了管理面板。将 FE10.5 中已核实的按需加载和拆块工作提前。连接、用户管理和教程首次点开才加载，加载中可取消，失权或换身份清理，失败可见，第二次打开不重复获取。入口、工作台和部署依赖图分别核对。最后一版登录 89,657 B，工作台含控制器 7 份、198,769 B，目录 3,346,666 B，保留 200,000 B 门槛。组件、权限规则和产品版本保持原约束。

### 测试边界

- 三内核每轮各 15 组鼠标和 29 组模拟触摸，覆盖 320 至 1920 宽、760/761、844×600/601、横屏和键盘缩高。没有额外身份、正文读取、写入或错误订阅。中间版 Chromium 桌面记录了 10 次其他读取，最终版每组新增读数均为 0。工作台 WSS 峰值 1。首版每核历史专项通过 79 项，工作台相关专项 Chromium 60 项，Firefox 和 WebKit 各 59 项、各跳过 1 项 CDP。中间版每核工作台 42 项和历史专项 60 项通过。Chromium 的双倍缩放、模拟触摸和视口切换不能替代 iOS、Android 真机、系统软键盘或实际后台恢复。
- 每核既有 13 次 axe 扫描、末版追加 3 个设置界面扫描，违规均为 0。未自动判定的节点需人工核对。首版每核对比度 31、标签和可访问名称 18、跳转链接 1，追加扫描每核对比度 8、名称 11。另验亮暗主题、减少动画及 18 个排序箭头的名称和可见对比度，最低 15.39。未作真实读屏器结论。
- 首版通过领域、认证、会话目录、额度、网络、交互、运行时、会话和恢复测试，两轮完整浏览器入口均在三内核通过。各次按影响范围复核类型、格式、身份、构建与资源预算。身份审计 16 处、18 次。首版容器后端套件共 1,011 项，1,001 通过、10 跳过。测试使用独立账号及合成目标，无真实 SSH 操作。
- 早期 WebKit 对已知公开入口的重复加载曾被计为私有文件，分类修正后仍检查私有脚本。中间版独立副本漏复制预算图，补同一构建生成的图后 3 个模式 × 3 个内核通过。首次偏好配对有 WebKit 无报告退出，单跑通过，末版再次出现。脱敏诊断定位到撤销页面路由与 E08 回读并发，固定页面路由后仅切换延迟应答。W06-021 在刷新结束前卡片已隐藏，先等空结果可见，再核对原输入、焦点及无写入。测试提交 `a1a40ce3`，末版偏好 6 场、连接 12 场全部复测通过，另有 WebKit 同条件并发 3 场通过。

### 预览与反查

独立 8002 预览由上一版先升级到 `adaa07e7`，再升级到 `e61c8426`，中间版仅做隔离演练。更新前验证备份、配置及回退点，停启前后检查状态库版本 25 和在途操作为 0，仅切换预览服务。最终程序 SHA-256 为 `2066ce92f610de4397dc176b67695deaed23c0fb7c8d8b7daae5c39bea19e893`。三个已配置 HTTPS 来源各通过就绪、匿名 HTTP/WSS 与 81 个资源检查。回环和局域网各逐字节核对 179 个公开文件、入口与 292 个压缩版本，含旧版指纹。三内核匿名登录页返回 200、可输入且无页面错误。未改动维护服务。独立预览不代表正式发行。完整包清单 122 个组件中 `http_ece 1.2.1` 仍缺许可证正文，列为发行复核项。

以下命令以主工作树为准。历史行号按各自的测试提交校验。全量默认仍看 FE10.2，`--pair-stage` 选择本阶段的直接观察。

```bash
python3 -B scripts/frontend_acceptance/check_ledger.py --all
python3 -B scripts/frontend_acceptance/review_ledger.py --pair-stage FE10.3 --observed both
python3 -B scripts/frontend_acceptance/review_ledger.py --pair-stage FE10.3 --id W20-019
python3 -B scripts/frontend_acceptance/run_pairs.py --layout --id W12-278 --list
python3 -B scripts/frontend_acceptance/run_pairs.py --panels --id W24-470 --list
python3 -B scripts/frontend_acceptance/run_pairs.py --short --id W24-596 --list
```

56 项验收工具测试、九阶段归档和反查均通过。7,152 项现为通过 4,786、部分验证 1,144、有差距 1,222。原 308 项和优先 250 项的分布与 FE10.2 相同。逐行比对确认仅追加 515 条更新，6 个替换号和 9 个后继不变。

## FE10.4 性能和重连专项

2026-12-28（北京时间）。`b4aa4039` 为本批测试构建，静态文件逐字节等于 `e61c8426`。`1d400123` 仅加强输入观察。按调整后的验收安排，本节记录相关专项，跨阶段的构建配对、长测收尾和证据汇总放到 FE10.7。没有改动产品或重启预览。

| 内核 | 启动 / 发送 / 开审批 / 提交 / 读取峰值 | 桌面 / 触控首绘 P95（毫秒） | 桌面 / 触控回显 P95（毫秒） | 锚点最大漂移 |
| --- | --- | --- | --- | --- |
| Chromium | 21 / 8 / 5 / 9 / 12 | 19.4 / 20.7 | 91.3 / 90.5 | 0.375 px |
| Firefox | 21 / 8 / 5 / 6 / 12 | 23 / 23 | 110 / 111 | 0 px |
| WebKit | 21 / 8 / 5 / 9 / 12 | 23 / 23 | 124 / 108 | 0.375 px |

- 每核五个网络条件各三次。启动身份恰好 1 次，普通业务 0 次。可单独运行 `npm --prefix frontend run test:performance-limits`，缺样本、混入非目标内核、漏测业务、越界或读请求干扰堆采样都不能静默通过。保留 `quality:performance`、`test:timeline`、交互性能、延迟及资源专项。启动 4,954 B，登录 89,657 B，工作台含控制器 198,769 B，干净目录 3,346,666 B。
- 每种模式发送 100 次。每轮切换 20 个会话，连接峰值 1，定时器无增长。Chromium 开启 `RC_TIMELINE_HEAP=1`，三轮回收后，桌面堆首尾相差 +432,616 B，触控 +449,996 B，监听器分别保持 321、301。检查保留 1 MiB 和 5 个监听器的上限，读请求活动期间只延后采样。每核以 `RC_TIMELINE_FULL_HISTORY=1` 运行 220 页历史窗口及读取恢复，共 15 项通过。缓存 10 会话、单会话 4 MiB、合计 20 MiB 及超限淘汰在领域测试核对。会话测试首轮与清空旧构建重叠，固定完整副本后 50 项通过。
- `RC_WORKSPACE_SOAK_SECONDS=120 npm --prefix frontend run test:workspace-stability`，触控加 `-- --touch`。三内核共六场，每场 120.041 至 120.105 秒，各 12 轮，每次断开仅复核一次身份，未跨同号目标复用草稿，无业务写入。重连堆独立诊断中 36 个旧连接均可回收，关闭即时编译后堆增长缩小，不能据此推出长期无泄漏。
- 四目标、2,000 行，每版四轮交替，按 [FE4.7 相同方法](frontend-fe4.md#同一目录夹具的构建对照)统计。对照 `56bed485` 与本版首批 413 / 412 毫秒，全量 2,168 / 2,212 毫秒，拖动帧间隔 P95 为 28.8 / 27.8 毫秒。两者拖动长任务 0，布局读取均为 80，加载长任务 13 / 24。加载指标随轮次波动。另试验复用收起行的快捷操作参数，六轮全量由 2,095 降到 1,774 毫秒，但拖动帧间隔 P95 从 27.7 增至 86.6 毫秒。放弃该改动，停止候选的重复检查。
- [OBS-03](frontend-obs03.md) 三内核各 8 场页面定点注入，覆盖 100 / 500、桌面 / 触控、全加载 / 带未加载历史。Firefox、WebKit 的模拟触摸报告零触点，旧检查有 8 场提前退出。改为逐次核验受信指针、触摸起止、布局和粗指针，24 场全部完成。H108 依次返回 200、409、200、200。全部显示警告，未泄漏另一目标正文、自动重读或唤醒未加载记录。重新核验耗时 1.165 至 2.074 秒，需明确重新打开。自然负载 500 条、30 秒故障间隔在 20.563 秒因 H108 409 停止，100 条在 420.169 秒因 H055 429 停止。两项提前中断均保留，W12-065、W12-067 仍为部分验证。

## FE10.5 清理旧入口与临时桥接

2026-12-28（北京时间）。`dd3e3083`。保留 Vue 3、现有 HTTP v2 和设备绑定 WebSocket。此次未修改 Python、Rust、OpenAPI 或产品版本。

- 移除 `api.ts`、`types.ts`、`adapters/apiV2.ts`、`adapters/ports.ts`、目录局部端口和工作台读错误转发入口。生成类型只由 [schema 适配器](../../frontend/src/adapters/v2/schema.ts) 引用。[v2 组装](../../frontend/src/adapters/v2/workspace.ts) 组合各域实现，HTTP 请求由传输适配层统一发出。旧证据保持在原提交，反查时解析现有实现位置。
- [工作台](../../frontend/src/workspace/SessionWorkspace.vue) 由 2,873 行降到 2,575 行。拆出选择与会话定位、授权读取、目录刷新、对话框查询、撤权清理和卸载。403/404 清理仍撤销该作用域的待写阅读位置，已失效定位的迟到结果不能重开会话。只读刷新与明确扫描分开。
- 首次打开会话菜单或滑动预览时新增一次菜单模块请求。直接打开计划时并行取两个模块，取消、失败和撤权时不触发会话操作。保留字号、字形和选择器优先级。原预算不变，初始工作台完整依赖从中间构建的 200,167 降至 196,418 B，登录 89,805 B，其他 JS/CSS 原始体积 1,890,471 B。
- 仅回归受影响功能。410 个源文件的架构检查通过，适配器外直接请求导入为 0，身份预算保持 16 处 18 次。运行时 46、导航 37、HTTP 15、列表 158、交互 80、恢复 17、资源 12 项通过，另核对 7 份历史测试的 226 条断言行。三内核各 16 项菜单、加载与撤权测试通过。类型、格式和构建预算通过。上述套件可能重叠，不叠加为独立交互计数。

## FE10.6 构建切换和回退

2026-12-28（北京时间）。使用 `e61c8426` 和 `dd3e3083` 两次提交的独立、未保留前代资源的前端构建。候选共 109 份公开文件，Brotli 与 gzip 各 77 份。逐个解压核对后，公开资源摘要为 `1b1bf10a88f8d0c80cafd87bcb76983ac7b8319dec7e9d3246a608a4b1399ac5`，压缩摘要为 `9461bd0cee417bab60a8738fdfc60e60ba151907330f8edafd75b1cb260cce7d`。口径与 [配对归档工具](../../scripts/frontend_acceptance/pair_evidence.py) 相同。相同入口、损坏的压缩副本均在加载页面前被拒绝。

[隔离切换测试](../../scripts/frontend_acceptance/build_switch.mjs) 在 Chromium、Firefox、WebKit 各跑 1280×800 和 390×844 模拟触控。6 场各 26 项通过，旧版及候选各主动发送一次，操作号不同，偏好写入两次，退出仅一次。合成 503 后跨构建只按原编号读取，账号切换不继承旧消息或界面设置。保留待编辑草稿期间阻止自动刷新，清空后更新一次。双向保留的旧设置模块可取回，定位、设备、偏好和订阅可核对。此项只覆盖受控升级和回退，不承诺强制刷新保留草稿，未回退线上数据。

```bash
# OLD_DIST 和 NEW_DIST 指向独立的原始构建目录
for engine in chromium firefox webkit
do
  PLAYWRIGHT_BROWSER="$engine" node scripts/frontend_acceptance/build_switch.mjs "$OLD_DIST" "$NEW_DIST"
  PLAYWRIGHT_BROWSER="$engine" node scripts/frontend_acceptance/build_switch.mjs "$OLD_DIST" "$NEW_DIST" --narrow
done
```
