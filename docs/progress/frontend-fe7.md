# FE7 人工交互联验

2026-12-28（北京时间）。[W18](../product-inventory/interactions/W18.md) 的 954 个生效编号由 FE7 主责，关联 62 项功能。产品定义取自 `96bfb982`。实现 `54c3c44f`，验证 `54c3c44f`，前端构建目录摘要 `7f692f3614a85758cbec7be516e5517cb80c74af81d4c69b3287b4d0dadc25a8`。[证据表](frontend-fe7.jsonl)按套件、配对入口和编号列出浏览器、输入、范围、作用域、源码与实际命中的断言行。[分支进度](frontend.jsonl)逐号追加。沿用原清单编号和契约。

## 分项结论

| 归属 | 生效 | 按定义范围通过 | 部分验证 | 存在功能差距 |
|---|---:|---:|---:|---:|
| FE7.1 索引与详情 | 145 | 68 | 76 | 1 |
| FE7.2 审批 | 320 | 277 | 1 | 42 |
| FE7.3 结构化问题 | 175 | 150 | 1 | 24 |
| FE7.4 卡片与焦点 | 172 | 155 | 5 | 12 |
| FE7.5 版本和回执 | 142 | 82 | 53 | 7 |
| 合计 | 954 | 732 | 136 | 86 |

953 个编号有独立分支断言，另 1 个在等待条件满足后核对结果。三内核逐一重放。按编号统计，457 个有双端直接场景，118 个有单端或受限配对，其余按前端断言与依赖范围登记。没有直接网络操作的项目可按其前端结果通过。有直接操作但仍缺对应配对或前置能力的项目分别记录限制。测试执行次数、可点击和受阻均不代替业务成功。

5 个原部分验证项均复核了前端结果。

- W18-299 在独立展开卡传入提交中状态，核对提示和禁用。工作台派发时会隐藏卡片。
- W18-478 在无关闭版本的旧响应下分别收起紧凑条、展开卡和内嵌卡，保留请求，无答复或撤销。
- [W18-564](frontend-review.md#w18-564-分支行为修订) 保留原失焦复现。在预览切卡后连续按 Esc，焦点回剩余卡，再返回入口。Python 另测三道异步题，焦点依次交给剩余两题，另一设备仍显示原题。
- W18-688 在当前页收起整个会话的待办组，安排一次刷新，未交付答案或审批决定。
- W18-844 分开核对独立函数默认使用关闭按钮和工作台关闭该回退的行为。

## 作用域与修订

- W18-723、729、744、755、771 在两目标或两代次复用相同操作号，核对只结算原请求。未明确归属且出现多个候选时均不结算。题目选项中的保密和其他输入标志只允许省略、空值和布尔值。
- W18-490 在 `64403249` 产品与 `b769447f` 验证脚本上复现。关闭后完整索引先清空，同键新题仍有红点和人工入口，未自动弹出。如果详情已空，但空索引晚于新修订的事件返回，首版修复仍未在 14 秒内读到新题。现在按完整索引清理自动标记。同键连续更新时在原有轮询周期内检查新修订，确认不同的关闭版本后才重显。主动收起和旧回执锁独立保留。 旧关闭请求经 H092 返回 409，未向原生端发出答案。另将已确认的关闭回执延迟至下一修订到达后交付，确认新题仍可操作。关闭和迟到回执脚本只允许四次用户明确关闭，其中一次被拒，合成目标收到的原生回答和消息写入均为零。合并索引独立脚本另验两次显式关闭。
- W18-024、851–854 对完整版本、版本缺失和仍有签名的残缺上下文分别核对。命令资料缺失且带合法版本时只允许已提供的否定决定。文件资料缺失、命令或文件超限时禁用决定。历史回放保留旧口径，分支断言核对修订行为。

## 同包配对

Python 服务与 `ee625a36` 共享后端树 `87777da5`，Rust 与 `e568f091` 共享后端树 `eb5f1a54`。Rust 隔离包 SHA-256 为 `9a1046329cbd0b0d540ada1d7a0876d37141d5f91cbe3afe98868e0192f817a0`。两端使用相同的 109 份公开资源和 79 对预压缩文件。清单摘要 `f484b1b0be70b1c6beabc5765b9d783e8be32a99b140eda2f686c7719163b729`，预压缩摘要 `d6af27f218bb21c913637b947ef899864a42e430ee4357d31c6e5664a9d943ce`。按两端、Chromium、Firefox、WebKit、第二设备 1360×840 桌面和 390×844 触摸模拟执行。首设备为桌面。合计 22 组、264 个组合、7,326 次检查，含环境与阻塞验证。临时账号、独立设备和回环 SSH 替身只连接合成原生端，未执行真实命令、工具或文件操作。

| 入口 | Python 每组合 | Rust 每组合 |
|---|---:|---:|
| [双设备、重连与解决](../../scripts/frontend_acceptance/interaction_pair.py) | 15 | 16 |
| [审批及批量答题](../../scripts/frontend_acceptance/interaction_forms_pair.py) | 72 | 68 |
| [审批上下文与禁用边界](../../scripts/frontend_acceptance/interaction_context_pair.py) | 83 | 81 |
| [焦点、预览和顺序](../../scripts/frontend_acceptance/interaction_stack_pair.py) | 50 | 50 |
| [等待回执与同设备其他标签页](../../scripts/frontend_acceptance/interaction_pending_pair.py) | 17 | 17 |
| [异步卡和批量关闭](../../scripts/frontend_acceptance/interaction_async_pair.py) | 33 | 4 |
| [排队答案与阻塞审批](../../scripts/frontend_acceptance/interaction_queue_pair.py) | 19 | 5 |
| [关闭版本与迟到回执](../../scripts/frontend_acceptance/interaction_dismissal_pair.py) | 15 | 5 |
| [空索引晚于更新事件](../../scripts/frontend_acceptance/interaction_coalesced_pair.py) | 7 | 3 |
| [列表、筛选、聊天入口（桌面 / 窄屏）](../../scripts/frontend_acceptance/interaction_entry_pair.py) | 15 / 9 | 15 / 9 |
| [同步单题与整批回答（浮窗 / 内嵌）](../../scripts/frontend_acceptance/interaction_answers_pair.py) | 35 / 39 | 35 / 39 |
| [异步单题回答（浮窗 / 内嵌）](../../scripts/frontend_acceptance/interaction_async_answers_pair.py) | 11 / 11 | 5 / 5 |
| [审批 · `command`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 32 | 32 |
| [审批 · `file`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 37 | 37 |
| [审批 · `humanCommand`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 31 | 31 |
| [审批 · `mcp`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 34 | 7 |
| [审批 · `network`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 31 | 31 |
| [审批 · `permission`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 22 | 22 |
| [审批 · `shortcuts`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 20 | 20 |
| [审批 · `writeStdin`](../../scripts/frontend_acceptance/interaction_approvals_pair.py) | 37 | 33 |

### Rust 差异

- MCP 决定及工具上下文不完整，writeStdin 缺少会话内允许。保密题被标作资料缺失。核对缺少入口，没有发送缺失的决定。
- 异步题只得到消息。两设备均未取得可独立关闭、排队或提交的对应题目。相应操作没有原生写入。仅前端或 Python 已达到的结果单列。
- W18-026 未知类别返回资料缺失和有效格式版本。W18-852 对应无版本的前置状态未得到复现。W18-853、854 仍有版本，界面已禁用。
- **同号修订仍有风险。** W18-407–409、632、760、768 的两个客户端仍收到旧题和旧签名，按钮可用，未收到可供界面判定换题的信号。仅在合成端撤销原交互请求后放行一次暂缓的旧提交，得到 409，原生写入 0 次。活动请求是否会拒绝旧答案仍未证实。保留阻塞，不凭后端名称切换流程。

## 工程检查与复验

- 三内核各运行历史 144 项、工作台待办 136 项和人工复核 34 项。Chromium 另运行工作台 139 项，有交叠。会话列表 123 项、领域 63 项、恢复 17 项、交互 80 项、操作 73 项、双设备回执 6 项、Python 相关服务 66 项与关联 15 项。Rust 单元测试 18 项。浏览器主流程、横屏、时间线、无障碍、格式、类型、架构、身份及完整构建通过。
- 工作台含控制器常规统计 196,219 B。纳入间接依赖后主体 188,299 B，含控制器 199,832 B。启动 4,963 B，登录 89,642 B，时间线 8,685 B，构建总目录 3,351,409 B。身份保持 18 个引用、16 个站点。Chromium 交互延迟专项打开 324 ms、提交 426 ms、首次绘制 294 ms、点击到收起 4 ms。该首次绘制为交互场景数据，消息气泡首绘另按性能夹具核查。
- 相对 FE6 的 60 个画面，Firefox、WebKit 逐像素一致。Chromium 首轮 19 张一致，1280×800 桌面列表有 146 个像素变化，单通道最大差值 2。重拍与 FE6 对比，桌面恢复一致，390×844 触控列表有 35 个像素变化，最大差值 7。

- 三内核分别设置 `PLAYWRIGHT_BROWSER`，运行[验收入口](../../scripts/frontend_acceptance/run_browser.py)的 `--owner FE7 --conditions --cases --jobs 2`、工作台待办、复核及关联套件。异步断言只在实际成功返回后计入命中。
- 使用项目虚拟环境和 `PYTHONPATH=backend:tests:scripts`，按表运行脚本，窄屏加 `--narrow`，Rust 加 `--rust-binary` 指向嵌入该前端的隔离构建。审批使用 `--family`，答题使用默认浮窗或 `--inline`。
- 最终统计仅含完整通过的运行。首次配对过程中，窄屏 WebKit 快捷键出现一次未分类页面错误，Rust Chromium 文件场景等候超时，入口测试需区分筛选和撤销筛选的读取，一次 Python Chromium 入口进程没有形成报告。修正观察顺序并针对相同构建重跑。首轮浏览器主流程刷新同账号标签页后等待账户菜单超时。同版完整重跑通过，仍保留首次异常。Chromium 暂缓回执时改为先消费响应副本，页面仍读取原始响应。 最终候选的 Rust Chromium 窄屏在 W18-122 完成后，等待下一文件审批 POST 超时，同一构建重跑该组 37 项通过。另开宽窄各两组诊断均通过，未能定位偶发超时原因。未据模拟结果宣称 iOS 或 Android 真机验收。
