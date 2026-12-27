# 验证记录与复现

[总表](README.md) · [逐项证据](checks.md) · [原始坐标核销记录](source-ledger.jsonl) · [行为差异](residuals.md)

提交 `427337c0b49abecf028c422afda2b1af59576fa2`。证据汇总于 2026-12-27 UTC，汇总环境为 Node.js `v22.23.5`，Playwright `1.65.0`，`Python 3.13.5`。使用固定快照的前端构建和隔离 Python 服务。

## 实际运行结果

| 套件 | 范围 | 结果 |
|---|---|---:|
| `typecheck` | Vue 与 TypeScript 类型检查 | 通过 |
| `test:domain` | 前端领域逻辑 | 57/57 |
| `test:session-list` | 会话列表与阅读位置 | 60/60 |
| `test:auth-coordinator` | 身份协调器 | 8/8 |
| `test:auth-inventory` | 身份网络调用预算 | 通过 |
| `test:assets` | 静态资源保留及公式 | 8/8 |
| `test:fixture-assets` | 模拟部署与静态资源夹具 | 3/3 |
| `quality:budget` | 构建体积预算 | 通过 |
| `workspace` | Chromium 工作台分域 | 334/334 |
| `browser` | Chromium 完整旅程，含多标签、主题、反馈、退出、平台和横屏 | 通过 |
| `operations` | Chromium 输入、交互版本及操作回执 | 58/58 |
| `accessibility` | Chromium 辅助功能专项 | 通过 |
| `auth` | Chromium 身份预算与启动固定样本 | 通过 |
| `login` | HTTPS 共享登录与独立终端回显 | 通过 |
| `receipts` | Python 与 Chromium 双端操作回执 | 3/3 |
| `fixtures` | 主线 Web 相关 Python 单元及集成用例，按测试标识去重 | 700/700 |
| `routes` | 新增 Python 页面、资源、工作区与活动页 | 4/4 |
| `cross` | 新增通知分流 8 例，另核对图片、目录及缓存 4 例 | 12/12 |
| `webkit` | WebKit 交互、键盘、触控、图表与终端专项 | 18/18 |
| `webkit-landscape` | WebKit 横屏与软键盘视口 | 通过 |
| `firefox` | Firefox 交互、键盘、触控、图表与终端专项 | 18/18 |
| `firefox-landscape` | Firefox 横屏与软键盘视口 | 通过 |
| `history` | 大历史窗口专项 | 1/1 |
| `interaction` | 多浮窗性能夹具 | 通过 |
| `latency` | 交互时延夹具 | 通过 |
| `timeline` | 时间线负载夹具 | 通过 |
| `extra` | 新增浏览器、组件与前端逻辑隔离用例 | 1071/1071 |
| `paths` | 复核后追加的时序、前置条件和布局变体 | 128/128 |
| `review` | 按逐条证据反查追加的独立分支验证 | 21/21 |

“通过”表示以进程退出码和完整结束标记验收的脚本。分域、整旅程、跨内核子集与性能夹具存在重叠，不将它们累加成互不重复的用例数。浏览器检查只连接回环夹具或本地拦截的导航，上传、永久删除、审批、SSH、终端输入与更新都使用合成对象。

## 按情境核对运行路径

各行列出同类条件下需要对照的行为。入口编号可跳转到对应实现和 V、Y 测试位置。一个情境可由多个独立用例构成，不要求所有动作在一次运行中连续发生。完整入口见分域清单。

| 分组 | 情境 | 核对重点 | 入口 |
|---|---|---|---|
| 首屏与账号 | 部署探测 | 首先复核 v2、共享登录和终端开关，配置或响应无效时保留公开提示与再次探测。 | [W01-017](domains/W01.md#w01-017) [W01-018](domains/W01.md#w01-018) [W01-022](domains/W01.md#w01-022) [W01-011](domains/W01.md#w01-011) |
| 首屏与账号 | 登录与跨标签 | 恢复共享身份、强制改密、保持登录开关和跨页身份变更，区分旧标签锁定与离线锁定。 | [W02-001](domains/W02.md#w02-001) [W02-004](domains/W02.md#w02-004) [W02-016](domains/W02.md#w02-016) [W02-033](domains/W02.md#w02-033) [W24-746](domains/W24.md#w24-746) [W24-748](domains/W24.md#w24-748) |
| 首屏与账号 | 开放注册与定向邀请 | 定向锁定用户名，开放邀请自行选择。同一链接含注册参数时检查邀请优先级以及已有身份对跳转的限制。 | [W03-045](domains/W03.md#w03-045) [W03-046](domains/W03.md#w03-046) [W03-159](domains/W03.md#w03-159) [W03-160](domains/W03.md#w03-160) [W03-167](domains/W03.md#w03-167) [W03-168](domains/W03.md#w03-168) |
| 首屏与账号 | 普通用户与管理员 | 对照侧栏、手机抽屉、角色变化、撤权时的数据清理和软件更新权限。 | [W04-001](domains/W04.md#w04-001) [W04-003](domains/W04.md#w04-003) [W04-004](domains/W04.md#w04-004) [W04-011](domains/W04.md#w04-011) [W24-615](domains/W24.md#w24-615) [W24-616](domains/W24.md#w24-616) |
| 设备与连接 | 人工核准和直接连接 | 对照已有核准、Linux 申请、Windows 直连，以及识别失败后明确选择平台或取消。 | [W05-004](domains/W05.md#w05-004) [W05-038](domains/W05.md#w05-038) [W05-045](domains/W05.md#w05-045) [W05-058](domains/W05.md#w05-058) [W05-059](domains/W05.md#w05-059) [W05-092](domains/W05.md#w05-092) |
| 设备与连接 | 凭据与恢复策略 | 区分仅本次、凭据库不可用、短时恢复、主动延长和关闭。登录与握手的恢复由独立 Python 用例核对。 | [W06-092](domains/W06.md#w06-092) [W06-093](domains/W06.md#w06-093) [W06-083](domains/W06.md#w06-083) [W06-084](domains/W06.md#w06-084) [W06-085](domains/W06.md#w06-085) [W06-177](domains/W06.md#w06-177) |
| 设备与连接 | 连接故障与权限变化 | 主机不符、Windows 代理不可用、账号变化、退避耗尽及授权变化使用不同提示。 | [W06-062](domains/W06.md#w06-062) [W06-067](domains/W06.md#w06-067) [W06-078](domains/W06.md#w06-078) [W06-080](domains/W06.md#w06-080) [W06-081](domains/W06.md#w06-081) |
| 布局与输入 | 双栏、单栏及旋转 | 分别核对宽度 760 像素分界，横向粗指针无悬停且最多 1024 × 600，短桌面和大平板的双栏。 | [W07-058](domains/W07.md#w07-058) [W07-059](domains/W07.md#w07-059) [W07-060](domains/W07.md#w07-060) [W07-064](domains/W07.md#w07-064) [W11-105](domains/W11.md#w11-105) [W11-106](domains/W11.md#w11-106) |
| 布局与输入 | 移动抽屉和键盘焦点 | 核对背景隔离、Tab 及反向 Tab、Esc、遮罩点按和返回按钮。 | [W07-025](domains/W07.md#w07-025) [W07-026](domains/W07.md#w07-026) [W07-027](domains/W07.md#w07-027) [W07-029](domains/W07.md#w07-029) [W07-090](domains/W07.md#w07-090) [W07-097](domains/W07.md#w07-097) |
| 布局与输入 | 下拉、长列表及拖动 | 触摸时检查按钮隐藏、普通与归档下拉、多指取消，区分移动排序完成和捕获丢失。 | [W08-047](domains/W08.md#w08-047) [W08-049](domains/W08.md#w08-049) [W08-050](domains/W08.md#w08-050) [W08-115](domains/W08.md#w08-115) [W09-117](domains/W09.md#w09-117) [W09-121](domains/W09.md#w09-121) |
| 布局与输入 | 读长消息 | 对照键盘、指针、触屏拖动及跳到最新，区分历史和实时命令详情中的点击传播。 | [W12-134](domains/W12.md#w12-134) [W12-142](domains/W12.md#w12-142) [W12-143](domains/W12.md#w12-143) [W12-148](domains/W12.md#w12-148) [W14-172](domains/W14.md#w14-172) [W14-173](domains/W14.md#w14-173) |
| 布局与输入 | 富文本与复制失败 | 验证表格复制、键盘关闭、流程图解析错误时复制原文、失败反馈和输出分页恢复。 | [W13-118](domains/W13.md#w13-118) [W13-120](domains/W13.md#w13-120) [W13-186](domains/W13.md#w13-186) [W13-092](domains/W13.md#w13-092) [W14-160](domains/W14.md#w14-160) [W14-161](domains/W14.md#w14-161) |
| 布局与输入 | 输入法与快捷键 | 核对候选确认、换行、Enter 发送和合成时 Esc 的优先级，任务轮次变化后取消过期动作。 | [W15-008](domains/W15.md#w15-008) [W15-012](domains/W15.md#w15-012) [W15-006](domains/W15.md#w15-006) [W17-025](domains/W17.md#w17-025) [W17-183](domains/W17.md#w17-183) [W17-209](domains/W17.md#w17-209) |
| 会话与操作 | 自动发现与手动扫描 | 核对多个工作台共享扫描、人工刷新并发、失败退避、最后一页退出和重新进入。 | [W08-124](domains/W08.md#w08-124) [W08-126](domains/W08.md#w08-126) [W08-127](domains/W08.md#w08-127) [W08-128](domains/W08.md#w08-128) [W08-129](domains/W08.md#w08-129) |
| 会话与操作 | 目录和目标变化 | 已选择目录需保持目标与代次，触屏进入子目录，连续重复游标应停止。 | [W11-045](domains/W11.md#w11-045) [W11-046](domains/W11.md#w11-046) [W11-059](domains/W11.md#w11-059) [W11-069](domains/W11.md#w11-069) [W11-074](domains/W11.md#w11-074) |
| 会话与操作 | 跨设备阅读与勿扰 | 读取与上报个人进度，勿扰两端同步，失权和归档后清理缓存，待办提示另有生命周期。 | [W12-227](domains/W12.md#w12-227) [W12-228](domains/W12.md#w12-228) [W09-093](domains/W09.md#w09-093) [W12-199](domains/W12.md#w12-199) [W12-200](domains/W12.md#w12-200) [W18-665](domains/W18.md#w18-665) |
| 会话与操作 | 批次核对与合成删除 | 结果不明时按原号核对，重新检查占用后再确认。包含侧聊时再次复核完整范围。 | [W10-157](domains/W10.md#w10-157) [W10-250](domains/W10.md#w10-250) [W10-270](domains/W10.md#w10-270) [W10-271](domains/W10.md#w10-271) [W10-274](domains/W10.md#w10-274) [W10-276](domains/W10.md#w10-276) |
| 会话与操作 | 换代与附件回调 | 核对迟到粘贴、失效附件、错误回执和消息预检拦截时未完成的工程上传。 | [W15-047](domains/W15.md#w15-047) [W16-036](domains/W16.md#w16-036) [W16-203](domains/W16.md#w16-203) [W16-204](domains/W16.md#w16-204) [W16-232](domains/W16.md#w16-232) [W17-219](domains/W17.md#w17-219) |
| 会话与操作 | 待办与并发提交 | 分别检查浮窗、手机列表外入口、同键防重、过期选项和登录失效后撤下浮窗。 | [W18-080](domains/W18.md#w18-080) [W18-447](domains/W18.md#w18-447) [W18-675](domains/W18.md#w18-675) [W18-754](domains/W18.md#w18-754) [W18-761](domains/W18.md#w18-761) [W18-651](domains/W18.md#w18-651) |
| 会话与操作 | 计划工具及任务目标 | 对照只读子对话、独立配置的限制、长目标附件、创建并开始及权限失效。 | [W19-095](domains/W19.md#w19-095) [W19-373](domains/W19.md#w19-373) [W19-407](domains/W19.md#w19-407) [W19-239](domains/W19.md#w19-239) [W19-277](domains/W19.md#w19-277) [W19-475](domains/W19.md#w19-475) |
| 会话与操作 | 模型、权限与额度 | 一份目录失败时检查另一份，目录同时为空时核对只读预览，区分读取失败与身份失效。 | [W20-133](domains/W20.md#w20-133) [W20-134](domains/W20.md#w20-134) [W20-136](domains/W20.md#w20-136) [W20-185](domains/W20.md#w20-185) [W20-062](domains/W20.md#w20-062) [W20-064](domains/W20.md#w20-064) |
| 会话与操作 | 人工复核 | 检查核对期间锁定、原操作已明确、精确回读缺失和同号不同动作。 | [W21-061](domains/W21.md#w21-061) [W21-172](domains/W21.md#w21-172) [W21-173](domains/W21.md#w21-173) [W21-063](domains/W21.md#w21-063) [W21-064](domains/W21.md#w21-064) [W21-116](domains/W21.md#w21-116) [W21-117](domains/W21.md#w21-117) |
| 通道与系统 | 工作台实时流 | 分别核对断开、重启、陈旧事件、前后台切换、跳号重置与连续增量。 | [W22-015](domains/W22.md#w22-015) [W22-016](domains/W22.md#w22-016) [W22-018](domains/W22.md#w22-018) [W22-024](domains/W22.md#w22-024) [W22-055](domains/W22.md#w22-055) [W22-056](domains/W22.md#w22-056) |
| 通道与系统 | 交互式终端 | 受部署开关控制，桌面与手机主动打开独立通道，旋转后同步尺寸，在线核对状态。 | [W23-001](domains/W23.md#w23-001) [W23-003](domains/W23.md#w23-003) [W23-004](domains/W23.md#w23-004) [W23-144](domains/W23.md#w23-144) [W23-145](domains/W23.md#w23-145) [W23-349](domains/W23.md#w23-349) |
| 通道与系统 | 通知与离线 | 对照缺少工作线程、系统拒绝、离线无副本、缓存绕过、点击通知复用或新开页面。 | [W24-231](domains/W24.md#w24-231) [W24-259](domains/W24.md#w24-259) [W24-378](domains/W24.md#w24-378) [W24-363](domains/W24.md#w24-363) [W24-425](domains/W24.md#w24-425) [W24-434](domains/W24.md#w24-434) |
| 通道与系统 | 软件更新与外部服务 | 检查托管发行包与本地签名候选、并发更新、教程、反馈链接和诊断预览，隔离夹具不执行真实升级。 | [W24-612](domains/W24.md#w24-612) [W24-613](domains/W24.md#w24-613) [W24-651](domains/W24.md#w24-651) [W24-478](domains/W24.md#w24-478) [W24-577](domains/W24.md#w24-577) [W24-581](domains/W24.md#w24-581) |

## 证据能证明什么

- 共 6,046 条记录引用 5,580 处前端测试位置，其中 4,407 处记录到区间内同步断言成功。5,904 条至少有一处这类断言，142 条只在引用位置记录到执行过的测试驱动行。两类都要求所属套件成功，后者包括 Playwright 等待、直接调用 `assert(…)`、异步检查、事件触发和在其他位置统一断言的参数化用例。仅对 `assert.equal`、`assert.ok` 等明确记录的同步方法计次。
- 仅有驱动证据的条目中，123 条执行条件等待，28 条执行直接调用 `assert(…)` 的行，2 条含异步断言。这些分类可重叠。记录此类证据要求找到至少一个对应的实际执行行，单有点击或定时等待不能满足条件。
- `test-evidence.jsonl` 按 run、suite、check 和 python 分行。V 号 runs 中每个套件的第一项是区间内最早的 V8 命中行，第二项列出同步断言的实际行号及成功次数。`executed` 保留对应区间所有命中的驱动行，`observed` 单列等待或直接、异步断言的驱动行。相同断言可能在多种布局、多个参数、多个套件中重复执行。公共焦点、终端字节、表单校验等辅助函数的断言需与入口自身调用行合看。
- 独立补充集包含 1,054 个测试声明和 2,735 处 `// CHECK` 标记。脚本核对每个声明都含入口引用的实测行，逐个标记检查其下一行是否被引用且在补充套件实际执行。参数化声明可运行多次，标记也可共用。
- Node V8 跟踪的是驱动程序的行。即使执行了断言，也只证明断言所检查的值。不会据此给所有组件分支、真机状态或生产服务标记通过。
- 浏览器请求观察覆盖 102 个不同 HTTP 操作，包含显式调用的单条归档适配器 H083。仅按 HTTP 方法与契约路径归并，不记录参数、请求正文或身份信息。测试里的成功与失败响应都可产生请求命中。
- 716 个 Python 测试中，路由跟踪集合进入了全部 119 个不同的路由处理函数。工作区与页面等 704 个用例采用 sys.monitoring 的 PY_START，按测试时间段、定义文件、首行和函数名比对。Y 号的 `handlers` 保存实际命中的文件、定义起始行和函数名，逐函数核对后才归并接口编号。处理函数被调用不能证明其中每个分支均已执行，异步任务也可能在同一测试期间运行。
- 574 条记录另选了与业务行为直接相关的 Python 测试位置，涉及 206 个不同的 Y 号。其余服务端依据按接口和处理函数反查。前端点击、服务端判断和原生操作可用不同用例验证。
- 各接口在独立的浏览器夹具和 Python 夹具内核对。双客户端、共享登录、终端回显及回执另由指定联调脚本运行，不能把两份独立夹具证据拼成每项均完成真实端到端联调。
- `test-evidence.jsonl` 保存基线、归并脚本摘要和各套件用例输入摘要。`check` 在本地核对已记录证据及测试代码版本。普通复核用 `test` 和 `compare`。不同套件使用该目录各自最近一轮记录，摘要覆盖脚本和用例，不覆盖安装环境及每次构建产物。完整复现或更换依赖、浏览器、Node.js 后应从新目录开始。

## 从固定提交复现

从 Linux 仓库根目录运行，使用 Bash、realpath 和不含空格或 # 的仓库路径。需有固定提交的 Git 对象、Node.js 22.23、npm、Python 3.13、venv、项目的构建环境及 Playwright 对应的 Chromium、Firefox 和 WebKit。快照不使用当前工作树的产品文件。

```bash
set -eu
tool=docs/web-feature-inventory/tools/inventory.py
lab=$(python3 -B "$tool" snapshot)
python3 -B "$tool" setup "$lab"
python3 -B "$tool" check "$lab"
python3 -B docs/web-feature-inventory/tests/test_inventory.py "$lab"
node docs/web-feature-inventory/tools/check-reader.mjs "$lab" chromium webkit firefox
python3 -B "$tool" replay "$lab"
```

`setup` 在副本安装 npm 锁定依赖、解析源码、构建并创建独立 Python 虚拟环境。npm 缓存完整时可加 `--npm-offline`。如缺浏览器，使用副本中的 `"$lab/run/frontend/node_modules/.bin/playwright" install chromium firefox webkit`。现有验证目录可跳过 setup。仅重新提取语法索引用 `scan`。`check` 核对当前文档。每次 `replay` 创建独立排除副本，日志位于输出 `area` 指定的重放目录中的 `removed.jsonl`。

重新执行全部验证后，先复核本次证据，再按需更新交付文件。

```bash
python3 -B "$tool" test "$lab"
python3 -B "$tool" compare "$lab"
```

工具自检使用内存构造的错误登记和临时副本，核对缺项、重复编号、测试证据缺失、查询与重放保护。`check-reader.mjs` 另在禁用网络的浏览器中检查离线阅读版，验证编号、筛选、接口与测试展开、窄屏和返回操作。Chromium 还逐页打开每一条详情。自检数量不计入产品用例。

`compare` 还检查复跑是否再次执行原文档列出的同步断言、直接或异步断言及等待行，允许重复次数变化。可在 test 后加 `unit workspace browser operations accessibility auth python fixtures routes cross webkit firefox history performance extra paths review` 的子集。`paths` 为复核阶段追加的时序、布局和异常变体，可独立运行，位于 `tests/paths/`。`review` 逐项验证从证据反查发现的条件分支，位于 `tests/review/`。仅检查一个补充文件时用 `case-links` 等套件名。单个文件的通过记录不能代替完整 extra。

`capture` 将完整通过的本轮证据与清单重新写入文档目录，`render` 沿用现有证据重新生成阅读版和核销明细。二者会更新文档，普通复核只用 `check`、`replay` 和 `compare`。若更改入口本身，先编辑 `entries.jsonl` 的正文与引用，再重新验证。各次调用次数及日期可能变化。

### 独立控件观察

另在一份全新副本的 Vue 模板上添加内存标记，运行 Chromium 分域、完整旅程、操作和 `extra` 补充集。共观察 612 处原生控件或事件节点，其中 608 处记录到点击、提交、选取、触摸或对应事件，另有 4 处禁用选项只核对挂载和不可选。静态首屏的重载链接在原始 HTML 中单独验证。

原生节点上的 596 条 Vue 绑定按 DOM 事件展开，共 644 对绑定与事件。逐个比对键盘按键修饰符、复选和单选框的 change、触摸四阶段及遮罩的按下、抬起、取消与点击。其他 206 条是组件传参或转发，结合 `bindings` 和对应测试核对。动态列表按模板位置汇总，不按运行时生成的元素个数计数。

四处只读选项分别对应 [系统待选](domains/W05.md#w05-057)、[辅助问题](domains/W03.md#w03-026)及[其设置入口](domains/W03.md#w03-111)、[当前模型](domains/W20.md#w20-144)和[当前推理强度](domains/W20.md#w20-154)。对应测试对原控件另有禁用断言。

[控件观察数据](control-evidence.jsonl)保存模板位置、所需事件、命中套件及独立构建标记摘要。`bindings` 依次为指令首尾行、指令名与要求的事件，`primary` 列出至少应命中一项的事件。只读文本域可通过聚焦、单击或复制核对。捕获到事件表明它经过该元素，不能证明所有修饰条件、回调、组件转发或业务结果。正式回归另用未加标记的版本。

复查时使用独立目录，保持 `probe.mjs` 从构建到汇总不变，整套观察每个套件运行一次，防止混入历史记录。

```bash
probe=$(python3 -B "$tool" snapshot)
python3 -B "$tool" setup "$probe"
python3 -B "$tool" observe "$probe"
python3 -B "$tool" compare-observations "$probe"
```

`compare-observations` 校验控件、事件和来源，不要求重跑时命中该事件的所有套件都相同。仅在需要替换记录时使用 `capture-observations`。两者都拒绝失败、重复或不完整的观察运行。

## 验证限制

- 手机竖屏、横屏、长按、滑动、键盘与输入法使用合成视口、触点或浏览器事件。Firefox、WebKit 仅跑表中专项。未做物理 iPhone、Android、系统键盘、系统剪贴板及完整读屏器人工验收。
- PWA 安装、操作系统通知授权和推送、Bark、外部教程链接与公共代码托管服务使用模拟响应、模拟工作线程或本地导航拦截。未真实推送、提交问题或检查外站可用性。
- 隔离 SSH 和 App Server 使用测试身份与协议夹具。真实目标、跨公网代理、共享后台、原生权限策略、长期网络中断、生产升级和永久删除未实操。浏览器记录不能作为线上授权证明。
- 性能夹具验证本次样本与预算，不代表长期运行数据。第三方协议版本变化、动态后端选项和未来分支变化需另行核对。
