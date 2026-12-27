# 排除结果、可达性和主线差异

[总表](README.md) · [文件索引](sources.md) · [逐段记录](source-ledger.jsonl) · [验证范围](verification.md)

## 副本核销

固定提交 `427337c0b49abecf028c422afda2b1af59576fa2`。初次逐段核销使用 `remaining/frontend/`。运行 `replay` 复查时另建 `replay.*/frontend/`，保留原始快照、运行副本和初始排除区。输出 `area` 对应本次重放目录，其中 `removed.jsonl` 是实际移除日志，`remaining` 是文件剩余数。

| 类别 | 文件 | 移除区间 | 原始字节 |
|---|---:|---:|---:|
| 运行实现 | 202 | 13080 | 1335548 |
| 公共样式 | 4 | 855 | 83962 |
| 静态资源 | 4 | 4 | 3343 |
| 生成契约 | 1 | 769 | 430662 |
| 许可声明 | 2 | 2 | 4299 |
| 回归测试 | 89 | 4305 | 1252510 |
| 隔离夹具 | 15 | 185 | 108944 |
| 构建工具 | 5 | 131 | 29582 |
| 工程配置 | 4 | 4 | 80988 |
| 合计 | 326 | 19335 | 3329838 |

逐文件按原始坐标验证首尾相接、分组范围、Git blob、整文件与区间的 SHA-256。重放先比对完整副本，再按引用顺序移除已登记区间，最后处理支持代码。每一段均读取实际字节并核对后才移除，空文件才可移出。段数随源码引用细化而变化。

运行代码和公共样式中，9,309 个区间（1,102,595 字节）有直接入口编号，4,626 个区间（316,915 字节）随所属职责段核销。零残留表示全部原始字节已归类并从重放副本中移除。功能语义由分域清单、实现与测试共同说明。

职责分段中有 48 段运行代码或公共样式没有单独的入口行，内容包括导入、导出、类型、属性声明、纯展示样式等。其用途和关联域在 group 中逐一列明。区间未带 refs 表示通过所属 group 核销。

### 逐段记录的读法

- `file` 给出原始路径、Git 对象、长度、摘要、类别、依赖与反向引用。`uses` 和 `usedBy` 同时收录类型依赖与运行依赖，另补引导脚本、页面和工作线程按路径引用的文件。
- `sites` 的六列依次是开始行、结束行、入口类型、元素与摘要、动作、编号。`entry` 为原生或事件节点，`relay` 为组件传递，`state` 为语义和状态展示。同一物理节点可以有多个功能编号。
- `bindings` 分别给出指令起止、类别、编号与指令文本。`automatic`、`guards`、`support` 分别标记监听和消息、条件和循环、回调和样式断点等。语法节点表依据明确的源码行交集整理，不能据此证明某一分支在运行中触发过。
- `requests` 的四列为开始行、结束行、请求对应的全部操作编号、共享适配器说明。共享封装没有单独的业务编号。动态分流表达式可以对应多个操作。
- `platform` 记录 631 个浏览器 API 访问或控件操作的语法位置，包括焦点、视口、剪贴板、浏览历史、存储和工作线程。按开始行核对实际引用，记录首尾行、类别、对应入口及表达式摘要。这些位置可与监听器和事件指令重叠。
- `contracts` 按路径、方法、数据模型与操作标记生成类型。`declarations` 给出测试声明起止、直接关联编号及补充说明。参数化的一处声明可运行多次，脚本式断言也可没有 test 声明。没有直接关联时必有辅助函数去向或夹具与构建用途。
- `group` 给出所属功能域、用途、直接引用范围的编号并集。`remove` 是原始字节的独占区间，`group` 值为该文件中职责段的首行。前端测试文件中的 refs 表示验证关联，和运行实现的引用分开理解。

### 通过公共职责核销的实现与样式

本表列出整段都没有直接入口编号的源码分组。路径相对 `frontend/src/`，行号取自原始快照。核销理由对应 `group.supportReason`。

| 文件与行号 | 功能域 | 归类理由 |
|---|---|---|
| `ChatItem.vue:1-29` | W12、W13、W14、W16、W17 | 共享消息属性、类型导入与读取回调声明，没有执行读取。 |
| `DeleteCheck.vue:155-190` | W10 | 删除检查区域的留白和嵌套排版，实际核验和确认由同组件模板负责。 |
| `InteractionCloseButton.vue:37-45` | W18 | 关闭图标的尺寸和按钮高度，同一按钮的事件与可访问名称在前段。 |
| `LifecycleDialog.vue:119-155` | W10 | 危险操作退色及表单样式，真正的 disabled 条件在模板，无第二条阻止路径。 |
| `SessionRow.vue:1-55` | W08、W09、W10、W18、W23 | 行数据、事件类型声明，不分发拖拽或菜单操作。 |
| `SettingsDialog.vue:1-22` | W24 | 设置组合的输入、关闭事件、版本及组件导入，事件调用在后续模板。 |
| `WorkspaceDialog.vue:480-509` | W10、W11 | 对话框表单和页脚通用布局，提交和退出由模板实控。 |
| `adapters/apiV2.ts:1-44` | W02、W06、W08、W09、W10、W11、W12、W14、W15、W16、W17、W18、W19、W20、W21、W22、W23 | v2 适配器依赖导入，无具体请求。 |
| `adapters/ports.ts:1-39` | W02、W09、W10、W12、W16、W17、W18、W19、W20、W21、W22 | 领域类型依赖，供下方各端口声明共用。 |
| `adapters/ports.ts:40-62` | W02、W03、W04、W05、W06、W23 | 登录、管理和终端能力字段，未执行资格判定。 |
| `adapters/ports.ts:63-86` | W18、W22 | 待办索引与快照结构，未触发拉取。 |
| `adapters/ports.ts:87-99` | W22 | 连接问题、事件和正文订阅的类型，未建立连接。 |
| `adapters/ports.ts:100-123` | W10、W11、W21、W23 | 生命周期、目录、操作及终端恢复的端口定义。 |
| `adapters/ports.ts:124-130` | W02、W03、W15 | 身份、密码和提示词端口声明，未派发命令。 |
| `adapters/ports.ts:131-201` | W08、W09、W12、W13、W14、W16、W18、W19、W20、W21、W22 | 目录、会话、计划、审批、额度等读取端口签名。 |
| `adapters/ports.ts:202-225` | W16、W17、W18、W19、W20 | 目标、答复、上传、命令和组合适配器类型。 |
| `app/ManagementPanel.vue:1-38` | W04、W05、W06 | 用户和设备面板的属性、接口、事件声明，能力检查在实际模板和方法。 |
| `app/RcApp.vue:1-35` | W01、W02、W03、W04、W05、W06、W07、W15、W22、W24 | 账户、工作台等模块依赖与类型装配。 |
| `domain/catalog.ts:1-34` | W08、W09 | 目录行、筛选和排序偏好类型。筛选条件的实际执行已在函数中核销。 |
| `domain/lifecycle.ts:26-49` | W10、W21 | 生命周期操作、删除诊断和回执的数据类型。 |
| `domain/scope.ts:1-17` | W02、W05、W06、W08、W09、W10、W12、W17、W18、W19、W20、W21、W22、W23 | 目标、代次、工作区和设备身份作用域类型，未比较身份。 |
| `domain/session.ts:1-9` | W08、W09、W23 | 时钟、终端槽位摘要类型。 |
| `domain/session.ts:10-56` | W08、W09、W10、W12、W17、W18、W19、W20、W23 | 摘要、状态和会话能力字段，无动态授权逻辑。 |
| `domain/session.ts:57-86` | W12、W13、W14、W16、W17 | 消息、执行项与轮次结构，无解析或渲染。 |
| `domain/session.ts:87-123` | W18 | 待答问题和三种回答的联合类型，无提交动作。 |
| `domain/session.ts:124-153` | W12、W14、W16 | 历史、执行记录和搜索结果类型。 |
| `domain/session.ts:154-198` | W19 | 计划、目标和协作详情结构。 |
| `domain/session.ts:199-205` | W20 | 令牌用量统计分项结构。 |
| `domain/usage.ts:1-18` | W20 | 额度主次窗口结构，无请求或计费。 |
| `domain/usage.ts:19-35` | W10、W20 | 模型、推理和设置选项的结构，多处共用。 |
| `domain/usage.ts:36-45` | W19、W20 | 命令参数联合类型，无服务端调用。 |
| `liveTranscript.ts:1-20` | W12、W14、W17、W19、W22 | 实时消息、活动、协作和流位置类型，序列前驱的校验在下一段。 |
| `style.css:109-176` | W02、W03 | 登录布局和改密提示的共用配色尺寸，用户名和密码的独立行为另有控制点。 |
| `style.css:893-947` | W15、W16、W17 | 编辑器等共用基础样式。主编辑器的 resize:vertical 被 theme.css:461-466 中更具体的 .composer .composer-input textarea resize:none 覆盖，不新增原生拖动调高入口。 |
| `theme.css:363-410` | W07、W08、W09、W24 | 导航和头像对比度，无独立条件。头像强调色与状态灯分属两个元素。 |
| `theme.css:573-575` | W18 | 请求标题通用折行。内嵌请求另有更具体布局，无展开手势。 |
| `workspace-ui.css:97-122` | W07、W12 | 会话标题和关联状态的通用排版，无独立交互。 |
| `workspace-ui.css:179-244` | W15、W16、W17 | 编辑框、附件区、底栏与发送按钮通用外观，未增设输入行为。 |
| `workspace/ComposerStatus.vue:1-15` | W14、W17、W19 | 输入状态组件属性和 toggle、plan、dismiss 事件声明，无独立派发。 |
| `workspace/OperationHistoryPanel.vue:250-264` | W21 | 历史记录、长标识和筛选栏折行，无独立全选规则。 |
| `workspace/PlanToolSettings.vue:186-207` | W06、W19 | 计划工具 summary 指针样式、行高和按钮布局，开合由原生 details 与模板实现。 |
| `workspace/SessionWorkspace.vue:1-113` | W02、W05、W06、W07、W08、W09、W10、W11、W12、W13、W14、W15、W16、W17、W18、W19、W20、W21、W22、W23、W24 | 工作台依赖导入，无调用或界面分支。 |
| `workspace/outgoingMessages.ts:1-37` | W17、W18 | 消息预览及异步回答的数据结构、依赖与接口声明。 |
| `workspace/outgoingMessages.ts:322-332` | W17、W18 | 导出已实现的发送、重试和同步函数引用，无第二条执行路径。 |
| `workspace/sessionCatalogStore.ts:1-22` | W07、W08、W09 | 会话行投影类型和 rowKey 重导出，无排序或选择操作。 |
| `workspace/sessionManagementStore.ts:374-403` | W10、W11、W19、W20、W21 | 返回菜单、创建等现有动作的函数引用，未重复执行。 |
| `workspace/terminalWorkspace.ts:1-27` | W23 | 终端工作区依赖及 Options，连接并未在声明中发起。 |
| `workspace/workspaceSync.ts:1-29` | W08、W09、W12、W15、W17、W18、W19、W20、W22 | 同步端口、依赖和类型，无监听挂载。 |

### 主入口与独立文件

从 Vite 配置、注入的文档入口、静态和动态导入及工作线程引用出发，构建依赖图中未直接引用的源码或公共文件只有三份。`public/icons/icon.svg` 由 `server/web.py:673-678` 白名单直接提供，另有两个 PNG 用于安装。`public/assets/pele-license.txt` 与 `public/assets/xterm-license.txt` 是静态分发的许可文本。三者均通过隔离 ASGI 读取。

生成类型覆盖 93 个路径、113 个操作及 165 个模型。构建依赖、测试夹具、取色对照页、安装锁与测试脚本不作为可见产品入口。所有可见操作的对应行和所有非产品文件的用途可独立查询。

## 特殊范围

下表单列依赖非默认响应、历史数据或额外组件入参的行为，及容易误读为可执行操作的展示。主线页面不可触发的保留分支也留有编号，便于核销。依赖图说明模块关系，不能证明任意配置下的动态可达性。

| 编号 | 范围 | 解释 |
|---|---|---|
| [W03-004](domains/W03.md#w03-004) | 能力条件 | 仅模拟关闭自助找回、仍有管理员恢复的能力组合，主线会话响应同时打开两项。实际可从自助找回切换至管理员恢复 |
| [W09-151、W09-158](domains/W09.md#w09-151) | 组件预留 | 工作台在 SessionWorkspace:2569-2590 固定打开批量入口，未传 resetSort。手动排序改选任意普通排序即可恢复自动排列 |
| [W09-159](domains/W09.md#w09-159) | 组件预留 | 可选 action 只在注入额外选项后触发，sessionListStore:81-104 的实际设备及状态均无此标记 |
| [W10-230](domains/W10.md#w10-230) | 适配器预留 | H083 有 Python 实现和适配器调用测试，界面归档始终走 H053，选择一条也一样 |
| [W12-051–W12-052](domains/W12.md#w12-051) | 只读说明 | 详情界面明确提示暂不支持分叉或手动压缩，无相应写入动作 |
| [W13-043](domains/W13.md#w13-043) | 投影转换 | Python 将原生 plan 投影为回复。直接传入未转换的 plan 只能检验组件兜底 |
| [W15-136](domains/W15.md#w15-136) | 组件预留 | 仅省略账号提示词库时使用临时数组，正常登录后始终提供账号库 |
| [W18-299](domains/W18.md#w18-299) | 组件预留 | 浮窗父级传 quickAnswerDisabled 并在提交时隐藏卡片，未传入该分支需要的 disabled |
| [W18-478](domains/W18.md#w18-478) | 旧响应 | 无独立关闭版本时不出现单题关闭入口 |
| [W15-209、W15-211](domains/W15.md#w15-209) | 组件条件 | 同组件切到仅管理模式可模拟输入节点被替换。主线通常另挂新组件，旧组件卸载也会丢弃迟到结果 |
| [W18-688](domains/W18.md#w18-688) | 转发预留 | 整组可由 Esc 退出。内嵌层固定传入 dock=false，保留的关闭转发监听在此配置没有对应的整组关闭按钮 |
| [W18-844](domains/W18.md#w18-844) | 组件预留 | 工作台调用时关闭默认聚焦兜底，直接调用辅助函数才使用该默认值 |
| [W19-246、W19-259、W19-278](domains/W19.md#w19-246) | 旧响应 | 目标能力 creationModes 缺失或为假才提供单一创建方式，Python 主线默认为真。非创建操作仍可共享同一表单 |
| [W20-140–W20-141、W20-210–W20-212](domains/W20.md#w20-140) | 组件预留 | 主工作台固定注入读取和应用函数，直接请求、回调或缺失接口只在独立装配中模拟 |
| [W21-045–W21-049](domains/W21.md#w21-045) | 历史展示 | 只翻译已有记录中的队列动作，工作台没有相应的新增、编辑、删除、排序或启动队列操作 |
| [W23-127](domains/W23.md#w23-127) | 旧响应 | 终端 ready 未提供布尔 persistent 时不询问结束。主线带槽位请求会返回该字段，false 也要先确认 |
| [W24-351、W24-370–W24-371、W24-427–W24-428、W24-436](domains/W24.md#w24-351) | 旧作用域 | 保留 /central/ 页面和旧注册范围下的加载与通知定位，当前应用主动注册根路径 |
| [W24-548、W24-559、W24-562](domains/W24.md#w24-548) | 教程示例 | 复制的命令含 H037 地址，网页本身不发送这个就绪请求 |
| [W19-019](domains/W19.md#w19-019) | 组合防护 | 计划与导航抽屉并存时会隐藏计划。普通手机聊天没有展开抽屉的按钮，主动回列表先撤计划，已开抽屉又会限制聊天交互，不能将此保护当作直接入口 |
| [W08-123](domains/W08.md#w08-123) | 不可达文案 | 外层 v-if 要求未选中，标题的已选中分支无法出现。实际读取中的另一条会话状态提示仍可显示 |
| [W06-174–W06-178](domains/W06.md#w06-174) | 服务联动 | 浏览器核对登录、改密或通道握手。Python 夹具另核对恢复条件和目标隔离，改密共用服务路径。未连接个人设备 |
| [W08-124–W08-129](domains/W08.md#w08-124) | 服务联动 | 页面核对订阅和目录变化。Python 夹具另核对共享扫描、退出清理、退避与授权复查，等待间隔取自主线实现，未进行真机长稳测试 |

### 测试反查

主线有 397 处 test 声明，其中 358 处在声明范围内关联到清单的测试位置。下表记录转调辅助函数的声明、测试夹具自检和构建验证。参数化用例与运行次数单独计数。

| 声明位置 | 归属及说明 |
|---|---|
| `tests/fixture-assets.mjs:9-20` | 夹具自检，14–19 行只核默认部署对象与 v2 契约字段及默认值一致，归入 W01-017 的部署模拟前提。 |
| `tests/fixture-assets.mjs:22-43` | 夹具自检，39–42 行只核模拟端按 POST 收到原文件名和二进制字节，归入 W16-162 的工程文件模拟前提。 |
| `tests/fixture-assets.mjs:45-69` | 夹具自检，56–61 行只核静态夹具锁定同一构建、路由及 404，归入 W01-001 的静态资源模拟前提。 |
| `tests/katex-metrics.mjs:11-75` | 构建等价性，49–52、63–73 行对比压缩前后 KaTeX 字形、行内及块级公式的 HTML 和 MathML，归入 W13-097 数学模块构建验证。无消息页面挂载操作。 |
| `tests/retained-assets.mjs:37-67` | 发布资源工具，41–66 行核对只读预览、暂存、重试及旧来源，归入 W01 启动资源维护。 |
| `tests/retained-assets.mjs:69-79` | 发布资源工具，72–78 行核对同指纹不同内容及孤立压缩副本在复制前遭拒，归入 W01 启动资源维护。 |
| `tests/retained-assets.mjs:81-89` | 发布资源工具，86–88 行核对无效压缩副本被排除、原文件保留，归入 W01 启动资源维护。 |
| `tests/retained-assets.mjs:91-103` | 发布资源工具，95、99、102 行核对目录链接、文件链接和过期清单被拒，归入 W01 启动资源维护。 |
| `tests/retained-assets.mjs:105-115` | 发布资源工具，111–114 行核对编码文件读取失败时清理新增文件并保留旧文件，归入 W01 启动资源维护。 |
| `tests/retained-assets.mjs:117-144` | 发布资源工具，130–143 行核对旧清单版本、重复资源和继承排除逻辑，归入 W01 启动资源维护。 |
| `tests/retained-assets.mjs:146-178` | 发布资源工具，158–163 行验证模拟终端资源文件保留前三个不同构建的策略，归入 W23-007 动态分包的发布支持。未触发实际终端面板。 |
| `tests/workspace/catalog-availability.mjs:20-20` | 直接注册 assertDelayedConfirmation。multi-device.mjs:72–74、97–101、110–120 分别核对手机只送一次决定、电脑草稿焦点和另一会话待办，见 W18-023、W18-278、W18-660。 |
| `tests/workspace/catalog-availability.mjs:21-21` | 直接注册 assertIndependentReadRetry。multi-device.mjs:178–187 核对手机取消时间查询、桌面保留重试间隔，见 W08-105、W08-106。 |
| `tests/workspace/catalog-availability.mjs:24-25` | 桌面和手机按撤权、代次变化调用 assertForegroundScopeChange。multi-device.mjs:265–291 核对原请求中止、迟到正文被弃及新会话输入隔离，见 W12-065、W15-095。 |
| `tests/workspace/catalog-availability.mjs:27-28` | 登录包装调用 assertTransientPressure。read-pressure.mjs:30–44 核对临时禁用、延时重读及不作答，见 W18-796、W22-169。 |
| `tests/workspace/catalog-availability.mjs:29-30` | 登录包装调用 assertPersistentPressure。read-pressure.mjs:58–68 核对重试耗尽、设备繁忙提示及恢复，见 W18-801、W18-799。 |
| `tests/workspace/catalog-availability.mjs:31-32` | 登录包装调用 assertLateIndexFailure。read-pressure.mjs:90–101 核对旧失败不得覆盖新索引，见 W18-800。 |
| `tests/workspace/catalog-availability.mjs:33-34` | 登录包装调用 assertHistoryPressure。read-pressure.mjs:120–129 核对暂留已读历史及成功刷新后保留页深，见 W08-020、W08-069。 |
| `tests/workspace/catalog-availability.mjs:35-36` | 登录包装调用 assertAnswerDraft。read-pressure.mjs:154–155、169–179 核对延时重试和待办索引故障期间保留答案，见 W22-169、W18-804。 |
| `tests/workspace/catalog-availability.mjs:37-38` | 登录包装调用 assertAccessLost。read-pressure.mjs:189–193 核对 403 后移除相关目标与待办，保留其他目标，见 W08-035。 |
| `tests/workspace/chat-refresh.mjs:20-21` | 登录包装调用 assertStreamingChart。flowcharts.mjs:73–83、90–101、125–138 核对完整围栏解析、复制、源码保留、缩放和焦点，见 W13-123、W13-152、W13-137、W13-173、W13-184。 |
| `tests/workspace/chat-refresh.mjs:22-23` | 登录包装调用 assertHistoryCharts。flowcharts.mjs:220–242 核对历史图形及引用、过滤外部内容、解析异常和过大时保留源码，见 W13-126、W13-141、W13-143、W13-142。 |
| `tests/workspace/chat-refresh.mjs:86-87` | 登录包装调用 assertChartCancellation。flowcharts.mjs:287–293 核对切换目标取消旧图形、缺少 Worker 保留源码，见 W13-148、W13-144。 |
| `tests/workspace/delivery.mjs:52-53` | 触屏夹具调用 assertImmediateSend。outgoing.mjs:76–87、100–119 核对手机即时预览、原生回显合并及 Enter 追加同文，见 W17-080、W17-102、W17-029。 |
| `tests/workspace/delivery.mjs:54-55` | 工作台夹具调用 assertFailedSend。outgoing.mjs:144–149、167–177、190–196 核对拒绝、回执丢失和主动重试，见 W17-131、W17-138、W17-157。 |
| `tests/workspace/delivery.mjs:57-59` | 浮窗、内嵌、拒绝、保密四种参数调用 assertAnswerDelivery。outgoing.mjs:251–259、278–283、290–308、323–325 核对预览隐藏、失败保稿及正式回显合并，见 W18-530、W18-537、W18-539。 |
| `tests/workspace/interaction-delivery.mjs:210-211` | 工作台夹具调用 assertChoiceCards。question-cards.mjs:55–78 核对四道固定选项题轮换、暂选和一次全部提交，见 W18-558、W18-393、W18-404。 |
| `tests/workspace/interaction-delivery.mjs:213-214` | 手机夹具调用 assertLastRowWithQuestions。question-cards.mjs:205–213 核对 320×390 的待办下层列表末行可触达且无写入，见 W08-072。 |
| `tests/workspace/interaction-delivery.mjs:217-218` | 浮窗和内嵌调用 assertRevisedQuestionAfterDismissal。question-cards.mjs:360–370 核对同题号修订后重新出现和第二次关闭版本，见 W18-490。 |
| `tests/workspace/interaction-delivery.mjs:219-223` | 浮窗和内嵌调用 assertAsyncDismissal。question-cards.mjs:279–297、305–316 核对逐题关闭、另一题仍在、两个版本与操作号互相独立，见 W18-439、W18-473、W18-766。 |
| `tests/workspace/interaction-delivery.mjs:225-226` | 按布局和阻塞参数调用 assertQuestionCards。question-cards.mjs:138–166、168–186 核对逐题确认、旧答案找回和分次或批量交付，见 W18-397、W18-407、W18-765。 |
| `tests/workspace/interaction-delivery.mjs:230-231` | 工作台夹具调用 assertDismissalReceipts。question-cards.mjs:401–413、431–448 核对过期不发、拒绝后保稿以及未知状态只读核对，见 W18-492、W18-493、W18-494。 |
| `tests/workspace/operation-receipts.mjs:11-11` | 按名称和模型结果调用 assertCreationName。creation-name.mjs:157–181 核对只创建一次、空白名不命名及模型和命名使用独立操作号，见 W10-028、W10-032、W10-035。 |
| `tests/workspace/operation-receipts.mjs:16-17` | 按设备宽度、撤权、离线或代次变化调用 assertRetryPreflight。outgoing.mjs:381–398 核对重试不重复写入，已撤权的目标预览不在新会话显示，见 W17-070、W17-122。 |
| `tests/workspace/operation-receipts.mjs:20-22` | 按活动轮次是否改变调用 assertRetryScope。outgoing.mjs:343–363 核对旧输入不能直接重试，重新确认使用新操作号、最新轮次及输入版本，见 W17-163、W17-164、W17-157。 |
| `tests/workspace/operation-receipts.mjs:112-112` | 按视口和刷新时机调用 assertCreationName。creation-name.mjs:118–141、143–154 核对已确认和未定命名、手动重命名与新操作号，不重复建会话，见 W10-047、W10-082。 |
| `tests/workspace/session-actions.mjs:8-9` | Linux 夹具调用 assertDirectoryCreation。directory-browser.mjs:150–174 核对换目标和连接代次时原选项失效、原目录页不再覆盖，见 W11-080。 |
| `tests/workspace/session-actions.mjs:11-12` | Windows 手机夹具调用 assertDirectoryCreation。directory-browser.mjs:237–251、254–269 核对建目录结果不明后复查父目录、后退保稿、显式建会话且不发任务，见 W11-094、W11-011、W10-031。 |
| `tests/workspace/timeline-cache.mjs:274-274` | 九种 A→B→A 场景调用本文件 scenario。timeline-cache.mjs:201–225、230–250 核对缓存命中、控制或历史拒绝、会话范围变化及迟到历史隔离，见 W12-192 至 W12-195、W12-197、W12-199。 |

### 没有页面直接调用的 HTTP 操作

| 编号 | 接口 | 说明 |
|---|---|---|
| [H019](api-mapping.md#h019) | `POST /api/v2/auth/confirm` | 无页面调用。后端保留独立身份确认，主线 Web 使用会话协调器核验，无此接口的页面请求 |
| [H029](api-mapping.md#h029) | `GET /api/v2/diagnostics` | 无页面调用。后端提供服务诊断，主线工作台不直接请求该路由，连接详情使用目标状态 |
| [H036](api-mapping.md#h036) | `GET /api/v2/health/live` | 无页面调用。服务存活检查，无主线工作台调用 |
| [H037](api-mapping.md#h037) | `GET /api/v2/health/ready` | 教程文本。三处教程示例仅复制就绪地址文本，网页不执行探测。独立请求该地址时服务按是否存在启用管理员返回就绪或不可用 |
| [H048](api-mapping.md#h048) | `GET /api/v2/targets/{target_id}` | 无页面调用。单目标详情由服务端提供，主线工作台使用目标列表与状态接口 |
| [H050](api-mapping.md#h050) | `GET /api/v2/targets/{target_id}/account` | 无页面调用。仅后端提供单独账号视图，主线工作台没有该直接请求 |
| [H051](api-mapping.md#h051) | `GET /api/v2/targets/{target_id}/account/usage` | 无页面调用。仅后端提供 account/usage/read 活动摘要与最近 90 个日桶，工作台账户额度使用 H064 |
| [H083](api-mapping.md#h083) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/archive` | 保留适配器。单条 thread/archive 仅保留适配器，当前界面选一条也走 H053 批次。对非归档会话复核账号、本体和派生会话，执行中、待交互、状态不明或越权时拒绝 |
| [H106](api-mapping.md#h106) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/settings` | 无页面调用。单独读取授权普通或归档会话设置的接口，工作台通过 H086 控制摘要及模型、额度等投影取值 |
| [H111](api-mapping.md#h111) | `GET /api/v2/threads` | 无页面调用。仅后端聚合可管理且在线目标的会话目录，当前工作台按目标并行加载 |
| [H112](api-mapping.md#h112) | `GET /api/v2/workspaces` | 无页面调用。仅后端列出当前账号自己的工作区，工作台使用登录身份中的工作区 |
| [H113](api-mapping.md#h113) | `GET /api/v2/workspaces/{workspace_id}/members` | 无页面调用。仅后端返回当前工作区的本人所有者条目，工作区不匹配返回 404，Web 用户管理走独立管理员接口 |

## 迁移时应单独核对的现状

这些是固定快照中观察到的表现或实现限制，迁移时是否沿用需单独判断。

| 对应记录 | 主线表现 |
|---|---|
| [W01-011](domains/W01.md#w01-011) [W01-028](domains/W01.md#w01-028) [W01-029](domains/W01.md#w01-029) | 当浏览器允许读却拒绝写入重试标记时，入口脚本或资源失败可能再次重载。完全禁用存储时保留手动恢复。 |
| [W03-004](domains/W03.md#w03-004) [W03-005](domains/W03.md#w03-005) | 主线会话响应在 server/web.py 第 396–397 行同时开放两项找回能力。直达管理员恢复只在裁剪能力的模拟响应中出现，通常先进入自助找回再切换。 |
| [W03-159](domains/W03.md#w03-159) [W03-160](domains/W03.md#w03-160) | 链接同时含邀请片段和注册请求时，先处理邀请。邀请格式无效也会抑制本次自动打开注册表单，手动入口仍取决于注册策略。 |
| [W04-114](domains/W04.md#w04-114) [W04-115](domains/W04.md#w04-115) | 创建用户等待期间仍能编辑用户名。请求使用提交时的值，成功后会清空后来输入的用户名。 |
| [W05-036](domains/W05.md#w05-036) [W06-096](domains/W06.md#w06-096) | 新增设备重选文件会丢弃旧读取。同一连接详情且认证方式不变时，先选的文件若更晚读完仍可能覆盖后选内容。测试使用无敏感性的占位文本。 |
| [W05-062](domains/W05.md#w05-062) [W05-075](domains/W05.md#w05-075) [W05-098](domains/W05.md#w05-098) | 取消信任不提交 SSH 凭据，正常返回后可继续刷新已有清单。登记策略返回 404 会触发设备变化处理。关闭在途表单会废弃旧结果。 |
| [W06-174](domains/W06.md#w06-174) [W06-177](domains/W06.md#w06-177) [W08-124](domains/W08.md#w08-124) [W08-128](domains/W08.md#w08-128) | 登录和工作台握手可触发已验证凭据恢复，普通 GET 不触发。多个工作台共用会话扫描，最后一个订阅离开后停止扫描，保留底层原生会话。 |
| [W08-046](domains/W08.md#w08-046) [W08-118](domains/W08.md#w08-118) [W08-121](domains/W08.md#w08-121) | 归档空页仍有“扫描活动会话”的文案，实际刷新历史。后续页超时释放忙碌标志，未另行展示分页错误。 |
| [W09-019](domains/W09.md#w09-019) [W09-021](domains/W09.md#w09-021) [W09-075](domains/W09.md#w09-075) [W09-076](domains/W09.md#w09-076) | 搜索输入防抖与目录重读分开调度。按 Enter 跳过前者，常规重读仍等待约 250 毫秒。行内置顶跨分组重建时，Chromium 实测焦点可回到页面本体。 |
| [W09-054](domains/W09.md#w09-054) [W09-158](domains/W09.md#w09-158) [W09-159](domains/W09.md#w09-159) | 实际从手动排序切回某种普通排序。独立的恢复选项和动作筛选项均未传入工作台。 |
| [W10-075](domains/W10.md#w10-075) [W10-230](domains/W10.md#w10-230) | 用户归档一条也走批量确认和 H053。H083 只有单独适配调用，没有第二个归档按钮。 |
| [W10-256](domains/W10.md#w10-256) [W10-257](domains/W10.md#w10-257) [W10-262](domains/W10.md#w10-262) [W10-263](domains/W10.md#w10-263) [W10-268](domains/W10.md#w10-268) | 未决归档批次在阅读区可显示“核对恢复操作”。会话已经归档时，阅读区核对改名、取消归档或永久删除都会被 sameSelection 拦截，菜单核对可以请求原记录。桌面和手机均分别验证。 |
| [W11-069](domains/W11.md#w11-069) | 目录树允许浏览根目录，但不能选根目录直接新建会话，也不能在根级发起新建子目录。 |
| [W11-105](domains/W11.md#w11-105) [W11-106](domains/W11.md#w11-106) | 目录选择器在打开时决定是否增加浏览器历史层。窗口跨过 760 像素界限会改变全屏样式，已建立的历史层仍保持原状。 |
| [W12-051](domains/W12.md#w12-051) [W12-052](domains/W12.md#w12-052) | 详情只提示分叉与手动压缩当前不可用。没有对应提交按钮。 |
| [W13-043](domains/W13.md#w13-043) | 正文里的原生方案由 Python 投影为回复，用户看到一份富文本。直接向组件注入原始 plan 才会走另一种显示。 |
| [W14-169](domains/W14.md#w14-169) [W14-171](domains/W14.md#w14-171) [W14-172](domains/W14.md#w14-172) [W14-173](domains/W14.md#w14-173) | 在手机上点击历史命令或输出详情的普通文字可能切换下层全屏阅读。实时面板有可聚焦的祖先，点击同类文字时布局保持不变。 |
| [W15-136](domains/W15.md#w15-136) | 主工作台提供账号提示词库，临时数组只在缺少可选入参的独立装配中出现。 |
| [W15-216](domains/W15.md#w15-216) [W15-218](domains/W15.md#w15-218) [W16-238](domains/W16.md#w16-238) [W17-222](domains/W17.md#w17-222) [W17-223](domains/W17.md#w17-223) | 改为窄屏列表后，提示词与转存工程的确认仍可作用于原会话。失败消息重发在确认时被拦截，停止确认则自动撤下。提示词在全屏阅读上也仍可发送。 |
| [W16-227](domains/W16.md#w16-227) | 工程上传进行中仍能替换输入区已有图片。工程上传与消息附件的操作状态应分开核对。 |
| [W16-231](domains/W16.md#w16-231) [W16-232](domains/W16.md#w16-232) [W16-233](domains/W16.md#w16-233) [W16-234](domains/W16.md#w16-234) [W16-235](domains/W16.md#w16-235) | 发送收尾时清空会话控制可中止工程上传，即便消息预检被拒绝。确认停止与取消停止也有区别。只切回列表且保持原选择时上传可继续，中止后需核对目标目录。 |
| [W17-025](domains/W17.md#w17-025) [W17-026](domains/W17.md#w17-026) [W17-027](domains/W17.md#w17-027) [W17-028](domains/W17.md#w17-028) [W17-041](domains/W17.md#w17-041) [W17-161](domains/W17.md#w17-161) | 输入框普通 Enter 及 Ctrl、Meta、Alt 组合均可能发送，Shift 负责换行。空文字配图片可以发送。含附件的失败消息超过 15 分钟需重新选择附件。 |
| [W18-299](domains/W18.md#w18-299) [W18-564](domains/W18.md#w18-564) [W18-844](domains/W18.md#w18-844) | 多个浮窗预览中切到第二张再按 Esc，Chromium 可出现第一张仍在但焦点已回到页面本体的情况。单独挂载时的禁用提示及默认兜底聚焦与主工作台调用不同。 |
| [W19-240](domains/W19.md#w19-240) [W19-259](domains/W19.md#w19-259) [W19-278](domains/W19.md#w19-278) | 主线 Python 的 schemas.py 第 187 行默认开启 creationModes。独立确认“仅创建”和“创建并开始”与缺少该字段的单按钮路径分别登记。 |
| [W20-072](domains/W20.md#w20-072) [W20-176](domains/W20.md#w20-176) [W20-232](domains/W20.md#w20-232) | 首组额度没有有效窗口时，后组有数据也不显示百分比入口。权限当前值可回退到会话文案，比较时仍以目录值为准。 |
| [W21-045](domains/W21.md#w21-045) [W21-049](domains/W21.md#w21-049) | 能展示五类历史队列回执，当前工作台没有相应的队列写入操作。 |
| [W21-061](domains/W21.md#w21-061) [W21-172](domains/W21.md#w21-172) [W21-173](domains/W21.md#w21-173) | 人工核对的 12 秒信号用于复查及接收结果，未传给核对 POST。请求未返回时对话框仍会锁定，不能把 12 秒当作按钮恢复时间。隔离测试中迟到成功时显示身份变化，手动刷新后才出现已人工核对标记。 |
| [W22-016](domains/W22.md#w22-016) [W22-121](domains/W22.md#w22-121) | 工作台通道仅收到关闭码 1012 时按服务重启处理。显式更新通知走另一条消息。10 秒为前台检查门槛，各检查还有自身条件。 |
| [W23-124](domains/W23.md#w23-124) [W23-127](domains/W23.md#w23-127) | 若服务明确返回布尔 persistent，临时和持久终端都先询问结束。旧响应缺字段时才允许跳过。恢复命令不能证明远端 Shell 当前空闲。 |
| [W23-352](domains/W23.md#w23-352) [W23-353](domains/W23.md#w23-353) | 粘贴确认使用单独的遮罩点击处理。Chromium 中从内容拖到遮罩或由遮罩拖向发送按钮可取消预览，未向终端发送输入。 |
| [W24-212](domains/W24.md#w24-212) [W24-352](domains/W24.md#w24-352) [W24-367](domains/W24.md#w24-367) [W24-576](domains/W24.md#w24-576) [W24-587](domains/W24.md#w24-587) | 触屏宽横屏的设置关闭键实测为 34 像素。工作线程安装时预存清单，常规清单请求不读取该缓存。反馈借助外链和本地诊断，未提供站内工单提交。 |
| [W24-763](domains/W24.md#w24-763) [W24-764](domains/W24.md#w24-764) [W24-765](domains/W24.md#w24-765) [W24-766](domains/W24.md#w24-766) | 手机抽屉打开时由通知切回聊天，侧栏可能隐藏但遮罩保留，需先退出侧栏。设置中定位另一设备的同名会话也保持上层表单。旧式目标和通知票据并存时可能先后定位。 |
| [W24-016](domains/W24.md#w24-016) [W24-017](domains/W24.md#w24-017) [W24-767](domains/W24.md#w24-767) [W24-768](domains/W24.md#w24-768) | 保存期间按钮会禁用。Chromium 桌面和手机视口均观察到保存成功后焦点落到页面本体，按 Esc 不能直接关闭。把焦点移回面板后可继续用 Esc 关闭。 |
| [W03-100](domains/W03.md#w03-100) [W03-169](domains/W03.md#w03-169) [W03-170](domains/W03.md#w03-170) [W03-171](domains/W03.md#w03-171) | 首次与主动改密收到 401 会触发身份核验。服务端已经写入新密码但未能签发替代登录时返回 409，旧登录已经撤销，页面仍可保留要求重新登录的提示。 |
| [W22-156](domains/W22.md#w22-156) [W22-157](domains/W22.md#w22-157) | 通用请求解析到空字符串 detail 时保留空值。私有接口收到无效 JSON 的 401 时先返回响应格式错误，此处不会发布过期事件。 |
| [W23-098](domains/W23.md#w23-098) [W23-357](domains/W23.md#w23-357) [W23-358](domains/W23.md#w23-358) | 仅将焦点临时移到聊天框不能取消在途恢复命令。收起在线终端会停止等待清单，原通道后到的合法清单仍可更新会话行。 |
| [W24-251](domains/W24.md#w24-251) [W24-776](domains/W24.md#w24-776) [W24-777](domains/W24.md#w24-777) | 旧订阅注销期间关闭设置，浏览器仍可能尝试新订阅，服务器没有收到对应登记。整组 keys 缺失时浏览器中止，只缺一项时由服务器拒绝。 |
| [W24-649](domains/W24.md#w24-649) [W24-780](domains/W24.md#w24-780) [W24-781](domains/W24.md#w24-781) | 更新策略首次保存成功后，只重勾自动授权再提交。服务端拒绝且修订号在页面未变时，旧成功文案可与新错误并存。 |
| [W03-181](domains/W03.md#w03-181) [W03-184](domains/W03.md#w03-184) [W03-187](domains/W03.md#w03-187) | 首次身份读取失败，重试后会进入登录。邀请片段已经清除，公开注册参数却仍在，重载才再次处理注册。在首次读取等待期间才到达的邀请片段也会留到重载。 |
| [W05-103](domains/W05.md#w05-103) [W05-104](domains/W05.md#w05-104) [W05-105](domains/W05.md#w05-105) | 登记请求派发后仍可通过标题、Escape 和遮罩关闭，晚到响应未覆盖新表单。关闭不证明服务端已撤销登记。 |
| [W07-022](domains/W07.md#w07-022) [W07-023](domains/W07.md#w07-023) [W09-067](domains/W09.md#w09-067) | 右滑从已展开操作的同一行起手时仅收起该行。若从另一行或空白起手，指针按下先关旧区，滑动仍可展开导航。 |
| [W12-267](domains/W12.md#w12-267) [W12-271](domains/W12.md#w12-271) [W12-272](domains/W12.md#w12-272) [W12-273](domains/W12.md#w12-273) [W12-275](domains/W12.md#w12-275) | 消息查找只用 Shift 判断回车方向。历史检索中，切换原文失败时仍可留下旧预览，重试成功也可能保留错误，重新搜索才会清除。 |
| [W10-277](domains/W10.md#w10-277) [W10-278](domains/W10.md#w10-278) [W10-279](domains/W10.md#w10-279) [W21-174](domains/W21.md#w21-174) | 主线通过 user-select 全选生命周期操作号、批次号、未决子项号和待核对命令号。点击只设置浏览器选区。 |
| [W13-196](domains/W13.md#w13-196) [W15-227](domains/W15.md#w15-227) [W16-239](domains/W16.md#w16-239) [W17-190](domains/W17.md#w17-190) | 折行工作台中，表格、提示词和草稿图片浮层显示期间 Shift+Tab 可以把焦点移到下层状态按钮。在那里按 Esc，浮层继续显示，也没有发起停止。 |
| [W14-174](domains/W14.md#w14-174) [W14-175](domains/W14.md#w14-175) | 同轮的活动数组为空时，已显示的实时记录仍可保留。失去同轮快照才清除最近实时项目，已加载执行页仍可见。 |
| [W18-878](domains/W18.md#w18-878) [W18-910](domains/W18.md#w18-910) [W12-267](domains/W12.md#w12-267) [W17-025](domains/W17.md#w17-025) | 自填答案上按 Shift+Enter 会尝试确认单题。聊天输入用 Shift 换行，查找框用 Shift 决定方向。按键交给系统或输入法时仍取决于实际设备。 |
| [W20-243](domains/W20.md#w20-243) [W20-245](domains/W20.md#w20-245) [W20-247](domains/W20.md#w20-247) | 模型设置只读期间仍可预选并改变本地 Fast。恢复写入后应用时，服务档位的清除或省略取决于打开窗口时的初值。 |
| [W10-280](domains/W10.md#w10-280) [W10-281](domains/W10.md#w10-281) [W18-944](domains/W18.md#w18-944) [W18-945](domains/W18.md#w18-945) [W23-359](domains/W23.md#w23-359) [W23-361](domains/W23.md#w23-361) | 短视口可分别滚动批次结果、审批浮窗和按钮区，以及多行粘贴预览和外层确认框。隔离 Chromium 使用触屏视口模拟布局，滚动动作采用鼠标滚轮。 |
