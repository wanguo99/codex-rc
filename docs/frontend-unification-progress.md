# 前端统一重构实施记录

实施依据为 [v1.2 方案](frontend-unification-plan.md)。各阶段记录实际测试与上线状态。永久删除验收使用合成夹具。

## U0：基线与夹具

基线提交为 `d3a83c9`，当前双模式前端仍由 `App.vue` 与 `CentralApp.vue` 分别挂载。隔离构建的静态产物存放在忽略目录 `.local/unification/u0/frontend/dist`，可用于前端回退。线上 Local 6201、Central 6202 的 HTTPS 部署发现均返回正确模式。

### 动作和数据来源审计

补充方案第 5.2 节的矩阵。v1、v2 相对路径均以对应 API 版本为前缀，Central 目标及会话接口以 `/targets/{target_id}` 为前缀。

| 动作 | Local | Central | 验收与限制 |
| --- | --- | --- | --- |
| 登录、密码修改、退出 | auth/session、login、password、logout，另有受限的 token/ssh/pair | auth/session、login、password、logout、confirm | 首次改密码、设备与用户身份切换、撤权，敏感动作确认只在对应模式启用 |
| 会话目录、扫描 | state、threads?kind=catalog、threads/scan | targets、threads、目标 threads/scan | 合并历史和活动状态，按查询与环境分页；仅读取不恢复 |
| 会话详情、分页、执行记录 | threads/{id}、transcript、turns、items、turns/{turn}/activity | 目标 threads/{id}/control、details、transcript、items、turns/{turn}/activity | 默认 30 条文字、执行记录按需读、按目标与 epoch 校验 |
| 搜索历史与时间戳 | history-search、message-time | history-search、目标聊天记录 | 查询游标独立，真实消息时间与排序时间分开 |
| 创建、恢复、重命名、归档 | workspaces、threads、resume、PATCH threads/{id}、archive/unarchive | directories、threads、resume、rename、archive/unarchive | Local manage；Central 已授权目标，显式选择目录 |
| 发送、停止、队列、图片 | messages、interrupt、queue、queue/reorder、queue/start | 对应目标会话接口 | Local message；Central 原范围操作 ID 与连接代次；未知结果按原操作核对 |
| 审批、问答 | interactions、responses | interactions、responses | Local approve，异步回答另需 message；Central 原目标及请求键 |
| 模型、Fast、权限与用量 | models、settings、permission-profiles、account/limits、account/usage | 相应目标接口、limits、account/usage | Local model 控制写入，按目标缓存，未知值保留未知 |
| 标签、置顶、排序与批量 | preferences、逐项生命周期操作 | 目标 preferences、batch | CAS、单目标限制；模拟删除 |
| 派生会话、目标说明、高级操作 | children、goal、fork、compact | details；按实际接口能力显示 | 高级操作以原有能力门控为准 |
| 操作核对 | operations/{operation_id} | operations、operation-history、review | 原始操作归属和 ID；未知状态不重放 |
| 通知、可信设备 | push、devices、pairings | push、devices | 保留设备、账号、目标授权 |
| SSH 环境与平台用户 | 隐藏 | targets、enroll-ssh、enrollment-policy、environment-requests、approved-bindings、connect/disconnect、credentials、admin/users | 目标授权和已核验 SSH 信任；平台管理员只管理平台账号 |
| 常用提示词 | 当前页面内存 | 当前页面内存 | U3–U4 新增账号级持久化 |

### 夹具与基准

- `frontend/tests/interaction.mjs` 已覆盖 west/east 相同 threadId、目标偏好、列表、聊天、审批及写入归属；保留原断言。新增查询外/分页外待办以及旧版 Local 的覆盖属于 U1–U2 待验项。
- Local 的 `state` 和状态事件提供活动待处理摘要。Central 当前 `pendingRows` 来自搜索/分页目录，WS 只给出目标版本，因此 U2 需要独立的、按权限读取的待处理索引。已有目录接口无法保证完整待办范围。
- 隔离生产构建成功。主要工作台 JS 671238 字节（gzip 232796），CSS 102972 字节（gzip 20011）；构建报告提示现有主包超过 chunk 大小建议。
- 合成 Chromium 全量浏览器回归通过；Local 桌面与手机截图、Central 双目标目录桌面与手机截图保存在 `.local/unification/u0-screens`。Central 合成目录单次测量从导航到列表可见约 565ms，期间 10 个 API 请求，后续以同样夹具复测。
- Ruff 检查通过，Python 综合测试 201 项通过（41.493 秒）。
- U0 为基线审计，无产品行为变更。原线上构建继续提供服务。后续各阶段在隔离构建通过后发布静态资源；涉及后端更新时只重启 RC 服务并检查部署状态。

## 本轮追加需求

交互横幅及展开浮窗移到输入框正上方，随输入区、桌面/手机视口变化定位；未打开聊天时在可见区域底部展示。保持非模态布局、输入焦点和原有人工确认语义。作为独立 UI 修改先行验证，再继续 U1。

### 输入框上方交互横幅

共用 `InteractionPanel.vue` 使用实际输入区的客户端矩形及视觉视口定位，展开向上延伸。320px 手机、1280px 桌面及缩小键盘视口的合成回归通过。新增断言检查输入区与浮窗相隔 8px、水平范围位于输入区内，保留原有输入焦点、自动关闭和人工审批断言。生产构建及 Chromium 全量套件通过。合成手机截图见忽略目录 `.local/unification/dock-screens/fixture-mobile-dock.png`。

## U1：身份与数据契约

公共 `frontend/src/domain/` 已建立会话 DTO、环境引用、连接代次、身份实例、能力可用性和操作状态契约。原有 Local wire 转换保持兼容，Central 草稿/附件、已呈现请求和偏好缓存继续使用原字串格式的公共复合键。Central 工作台组件按已验证 Web 用户、工作区、设备和身份代次挂载。后端 API 保持兼容。

- 新增 4 项领域测试，覆盖同 ID 跨目标及换代、身份实例键、隐藏和禁用能力、未知操作阻塞判断。
- TypeScript 类型检查、隔离生产构建、4 项领域测试、Chromium 全量模拟浏览器回归均通过。CI 已接入领域测试。
- U2 继续实现双模式读取适配器、独立待办索引和共用工作台的独立验证入口。

### 运行计时提示精简

两种模式共用 WorkingIndicator，已移除“Esc 停止”文字和对应展示属性，保留运行计时、停止按钮与原有键盘行为。Chromium 双模式完整回归通过，新增计时旁无 Esc 提示的断言。合并 U1 后再次构建通过。Firefox 的弹窗调整回归已通过；WebKit 在缩小视口后立即读取位置时遇到一帧布局更新时序差异，测试调整为等待定位达到原有遮挡约束，合并构建的 WebKit 回归继续验证。

## U2：双模式读取适配器与共用只读入口

新增 `LocalAdapter`、`CentralAdapter` 与公共读取端口，两种 wire 格式经适配后进入同一 `RcApp.vue` / `SessionWorkspace.vue`。新工作台使用隔离构建选项 `VITE_UNIFIED_PREVIEW=1`，普通构建沿用原完整工作台，等待后续功能迁移和 U6 默认入口切换。当前验证入口只支持会话读取和登录相关操作。

- Central 新增已认证、目标授权且基于当前同步活动状态的 `GET /api/v2/targets/{target_id}/pending`，返回目标、epoch、revision、完整性及待办摘要。该读取独立于搜索和历史分页，不调用 Codex 写操作。已有目标授权和读取预算继续适用。
- 两模式合成夹具通过同一页面登录、打开最近消息、切换会话；Central 相同原生 Thread ID 精确路由，搜索或首页分页排除目标会话时待办仍可见。验证入口的会话操作请求为零。
- 部署发现校验 mode/apiVersion，支持经核验的旧版 Local 标记及 Central 版本接口。修复初次回归发现的 PWA 启动注册依赖，静态离线壳可独立于部署读取完成注册。
- Python 201 项综合测试通过；17 项 Central catalog 测试包含新索引的身份、目标、epoch、请求键检查；5 项前端领域及部署发现测试通过。生产构建、格式检查、Chromium 原工作台全量回归和新只读入口双模式测试通过。输入框位置和运行提示调整的合并构建也已通过 WebKit。
- 之后的 U3–U5 继续迁移目录、持久偏好、输入和人工交互；U6 才切换默认入口。当前预览的事件读取为有界合并刷新，目录增量、滚动锚点和恢复操作还在后续迁移范围。

## U3 子阶段：常用提示词持久化

已增加 v1/v2 账号级 `GET/PUT /prompts`，公共后端校验最多 20 条、每条 1–2000 字及 CAS revision。Local 以已验证所有者及认证主体定位，Central 以 Web 用户及工作区定位。现有私有数据库分别增量迁移，Central schema 11；旧账号、设备及 SSH 凭据继续兼容。上线前已完成 Local 私有 SQLite 快照和 Central 加密备份验证。

两种现有工作台使用同一个 `usePromptLibrary`、同一个 `ComposerInput.vue`。登录自动读取、打开弹窗及连接恢复时刷新，提交失败重新核对服务端版本，登录身份变化清空内存状态。直接发送保持原会话范围，保存收藏不触发 Codex 操作。U3 后续仍需完成目录与排序、会话偏好合并，U4 将这些功能迁移到统一应用入口。

- Python 综合测试 203 项通过，随后补充 Local 受限设备与同账号重登录断言后 21 项本地 Web 测试通过。Ruff、TypeScript、生产构建、5 项前端领域测试及最终 Chromium 双模式完整回归通过。浏览器夹具验证保存、移除、重新加载页面后提示词仍可选用，原直接发送仍只发送一次。
- 线上发布验证完成。Local 6201 与 Central 6202 均返回 readiness HTTP 200，公网 FRP 两端口返回的 HTML 与已验收构建一致；未认证的提示词接口均返回 401。数据库仅查询结构元数据，Local schema 3、Central schema 11，提示词表已存在。原 Codex Daemon 持续运行。

## U3 子阶段：公共目录排序、筛选和分页

保留 Local 与 Central 两种显式部署方式；Local 继续以当前 Linux 用户直连，Central 保持独立账号及明确授权的运行环境。两者共用目录和会话领域逻辑。现有 Central 列表的筛选、注意事项优先级、排序和目录分组已提取至公共 `domain/catalog.ts`，原工作台复用该模块。

共用验证入口新增状态与环境筛选（环境筛选仅 Central 显示）、默认平铺、完整目录分组与折叠、最近输入/消息和标题排序、独立环境的历史分页。分页深度按环境及 epoch 管理，查询变化清空旧页；刷新使用当前查询和明确请求过的页数，使用有界超时和游标循环检查。已加载会话状态独立于历史记录；目录读取部分失败保留其他环境结果，换代后移除旧目录。会话和待办仍使用原始 Thread ID 与作用域键。

- 共用工作台 Chromium 两模式合成验证通过，包括待交互优先、折叠、同名目录跨目标分离、未加载筛选、历史分页、390px 手机视口、同 ID 会话路由和搜索/分页之外的待办；验证期间没有会话写操作。
- TypeScript、Prettier、5 项领域测试及隔离预览和生产构建通过。
- U3 后续继续接入共享偏好 CAS、标签、置顶、手动排序和批量选择；公共聊天和写操作仍按 U4–U5 迁移。
- 正式工作台 Chromium 完整回归通过（模拟目录、搜索、恢复、标签、批量、人工交互、队列、额度、模型、删除与 PWA）。

目录子阶段已提交 `3683e38` 并发布静态构建；Local/Central 本机 readiness 及本机、公网 HTTPS 入口的 HTML 一致性均已核对。无需重启 RC 或 Codex Daemon。

## U3 子阶段：会话偏好 CAS 与批量选择

新增公共环境偏好端口和作用域 Store，Central 正式工作台继续复用该 Store；统一验证入口由 Local/Central Adapter 提供各自的读写契约。Local 的 v1 PreferenceWrite 新增兼容旧请求的可选 `scope`、`connectionEpoch`，统一入口写入时同时提供两者和 revision，保护不同 Codex 账号碰巧相同版本的情形。原 Local 工作台随偏好 revision 提交作用域。Central 保持后端原有目标权限与 CAS 约束。OpenAPI 与生成类型同步更新，未变更数据库结构。

统一目录新增持久置顶、标签编辑及筛选、未读筛选、单环境手动顺序上下移动、单环境批量选择与置顶/取消置顶/标记已读。已核验账户在连接变化后重新读偏好；旧代次数据、迟到写响应在 Store 中失效。未核验账户仅允许连接内临时组织；只读设备的持久设置不能修改。版本冲突或保存失败重新读服务端数据，不重放写入。

- Python 204 项综合测试、7 项本地偏好专项、Ruff、TypeScript、Prettier 及 5 项领域测试通过。
- 合成双模式统一入口测试通过，覆盖标签和置顶持久读取、同 ID 不同环境隔离、CAS 冲突后一次请求及批量取消置顶。会话发送、审批、中断和删除均无真实调用。
- 后续补齐统一入口的拖动排序、批量标签、准确已读同步及完整会话行，随后推进 U4 聊天和操作迁移。
- 生产构建及 Chromium 正式工作台全量回归通过。该阶段只新增 Local API 的兼容字段，发布时仅重启 Local RC 服务，Central 的 SSH 连接无需重建。

偏好 CAS 子阶段 `f5eed08` 已上线。Local RC 服务重新启动后 readiness 正常，Central 服务持续可用；两端口本机和公网 HTML 与生产构建一致，未认证偏好读取仍为 401。Codex Daemon 无重启，数据库结构无变更。

### U3 目录组织补齐

统一页面新增所选授权环境内的拖动排序、手动顺序上下移动和批量标签增删；仅允许同一目标、连接代次、目录分组及同等置顶优先级的行改变相对顺序，待处理会话不参与拖动。成功写入后切至手动排序；会话消息可见且位于最新消息附近时核对并标记已读，待办索引不受影响。完整生产会话行和更多操作菜单留待会话操作迁移，当前统一入口保留验证用途。

- Chromium 两模式合成验证通过：拖动、键盘/按钮移动、批量标签增删、最近消息已读、待办独立、Central 单目标目录失败时其他目标继续显示；退出并切换模拟账号后旧标签和置顶不复用，Central 新账号无设备。浏览器仅提交账号和会话组织偏好相关请求。
- TypeScript、隔离预览构建及生产构建通过。普通生产构建的所有文件与已验收上线的 `f5eed08` 字节一致，继续使用该生产静态资源。移动端原正式工作台交互保持已验收基线，统一入口触摸拖动尚未专项验证。
- U3 目录、分页、组织偏好主体已完成，后续在 U4 接入最近消息及历史页统一 Store、执行记录与共用输入组件。

## U4 子阶段：公共聊天读取与历史分页

新增 `workspace/transcriptStore.ts`，通过双模式 Adapter 的文字历史、执行记录和完整内容端口维护当前会话的请求生命周期。首次打开加载最近页并定位最新，历史分页按官方 cursor 合并，避免重复消息；切换会话和 epoch 后取消旧读取、丢弃旧结果。历史阅读时暂停最新页替换，滚动到顶部可继续加载；按需读取的执行记录继续复用 `TurnActivity.vue`，长期消息区使用已有 `TranscriptBlock.vue` 与 `ChatItem.vue`，保留时间戳和长内容读取。读取每次核对身份和会话作用域。

Local v1 的 transcript、activity、item content 补齐 `archived` 可选参数，通过原有只读授权及 manager 的归档校验获取相应内容；未传参数保持默认非归档。API 文档及类型已再生成，没有数据库变更。Central 继续使用现有带作用域的 transcript 契约，执行记录与内容读取后校验目标当前 epoch。

- 204 项 Python 综合测试、Ruff、TypeScript、Prettier、5 项领域测试、隔离预览和普通生产构建通过。首次综合回归的历史预算 fixture 未接受新增 archived 参数，修正模拟函数签名后完整重测通过。
- Chromium 两模式统一页面夹具通过：默认仅近期文字、执行记录无预取、展开后按需读取及长输出分页、历史页合并、滚动锚点误差小于 8px、重新打开回到最新页、同 ID 跨环境读取和已读偏好均通过。
- Chromium 正式工作台全量模拟回归通过。原有会话发送、审批、队列、设置等保留生产入口，统一 Composer/写操作和结果核对是 U4 的后续子阶段。

历史读取子阶段 `ebc77e1` 已提交、推送并上线。Local RC 重启后 readiness 正常，Central 持续可用；两模式本机和公网入口 HTML 与已验证构建一致，未登录的归档历史读取返回 401。

### U4 子阶段：共用草稿、输入历史和账号提示词

提取 `workspace/draftsStore.ts`，原 Central 工作台通过适配包装复用；统一入口的文字草稿与附件内存状态使用环境/epoch/Thread ID 复合键。授权范围内的未知连接状态可暂留草稿，重新核验后保留同 epoch 或清除旧 epoch；撤权、退出和换账号即清除相应内存。新工作台的编辑区复用 `ComposerInput.vue`，历史输入由已授权聊天页及有界历史读取获得，翻阅不改变阅读位置。

账号提示词随统一入口登录加载。Local 仅所有者使用持久库，Central 使用认证工作区；共用组件增加仅管理提示词的展示入口，Central 尚未登记设备时亦可添加或移除收藏。草稿和提示词的编辑不发送 Codex 指令，发送与停止按钮待 U4 写操作迁移后接入统一入口。正式工作台继续具备完整发送等能力。

- Chromium 两模式合成验证通过：同 ID 跨环境草稿隔离、会话间切换恢复草稿、物理方向键及 390px 手机触控历史输入、账号提示词保存与刷新读取、无设备账号提示词管理和换账号隔离。没有调用会话写操作。
- TypeScript、Prettier、5 项领域测试以及隔离预览构建通过。本子阶段无后端或协议契约变更。
- 普通生产构建及 Chromium 正式工作台全量回归通过，包含原有提示词直接发送、输入历史、草稿、附件以及操作功能。发布静态资源即可，无需重启 RC 服务。
- `80e41eb` 已完成线上发布验证，Local 6201、Central 6202 readiness 均正常，本机与公网 HTTPS 首页一致。未重启 RC 或共享 Codex Daemon。当前生产入口仍保留经完整回归的既有工作台；统一入口继续在隔离构建验证，等 U6 功能迁移完成后切换。

### U4 子阶段：统一发送、停止与操作核对

统一入口增加 `commandStore.ts` 与两模式显式消息/中断端口。提交前读取已授权的最新控制状态，核对身份、目标、epoch、Thread ID、任务 ID 与待交互/未知操作状态；每次人工操作仅提交一次。Local 的消息及中断请求新增可选 connectionEpoch，保留旧客户端契约；新客户端请求在进入原生操作前及 RPC 发送边界校验连接和设备身份。Central 沿用已有授权、连接代次及操作记录接口。未知结果持有原操作 ID，按 Web 身份、设备、目标和会话归属核对，期间禁用重复操作；只读核对不会重放写入。草稿在提交时清除，明确拒绝后仅恢复到未被新编辑覆盖的原会话；临时消息按原生 client ID（旧记录按新增文字项）合并，已确认但长时间未同步时提示核对。消息发送及停止均为用户显式操作，停止保留确认。

- Python 205 项综合测试、15 项安全专项（含旧 epoch 拒绝、RPC 发送边界复核）、Ruff、TypeScript、5 项领域测试、生产及隔离预览构建通过。
- Chromium 统一入口两模式模拟验证通过：同 ID 不同目标的显式发送、任务 ID 精确停止、未知结果禁止重发、原操作 ID 核对、拒绝后恢复草稿、临时与历史消息去重。真实 Codex 会话没有写操作。
- 首轮浏览器测试中自动核对先于人工按钮完成，调整测试等待实际状态；拒绝恢复专项等待实际响应后通过。
- 图片附件、原生队列及更多操作记录界面仍属 U4 后续；统一入口保持隔离验证。
- Chromium 原正式工作台全量回归通过；最终普通生产构建与该验收产物逐文件一致。仅 Local API 增量变更，部署只需重启 Local RC 服务。

人工发送/停止子阶段 `d86a83e` 已上线。Local RC 重启后 readiness 正常，Central 持续可用；本机及公网 HTTPS 首页一致。

### U4 子阶段：原生队列与图片附件

将原有 QueuePanel 改为可接收定义明确的原生队列读写端口，两种正式工作台继续兼容原入口，统一入口使用公共操作 Store。原生队列快照版本随添加、编辑、排序、移除和人工开始提交；Local 新增可选 epoch，RPC 写入前重新核对身份和连接。队列不由浏览器自动执行，开始仍需人工确认，未知结果沿原操作 ID 核对。统一输入区复用 AttachmentPreview，文件选择限两张、每张 1 MB 内的 PNG/JPEG/WebP，服务端继续验证实际图片数据及模型支持；会话切换和连接失效阻止迟到文件读取，失败时保留或恢复原草稿附件，提示词独立发送不携带草稿图片。

- Python 205 项综合测试、15 项安全专项（含旧代次队列写拒绝）、Ruff、TypeScript、5 项领域测试、Prettier、生产及隔离预览构建通过。
- 双模式合成浏览器用例通过：原生队列添加、更新、排序、移除、人工开始和快照匹配，图片选择、预览和带附件提交；仍覆盖此前消息回显、未知结果、拒绝恢复、目录隔离等。全部写入使用模拟接口。
- 普通生产构建与 Chromium 正式工作台全量回归通过，最终普通产物与验收版本逐文件一致。Local 新增兼容参数，部署仅重启 Local RC 服务。

队列/附件子阶段 `60c9fc7` 已上线，两模式本机及公网 HTTPS 入口正常。

### U4 收尾：公共操作记录与人工核对

统一入口按当前会话展示操作 ID、提交中/等待确认/已确认/已拒绝/未知等状态。Local 保留当前浏览器待核对记录及本次工作台操作，Central 合并服务端现有的目标会话记录。未知记录可显式在原终端核对后解除当前阻塞，Local 仅解除原设备的客户端防重放记录，Central 通过已有 review 接口标记人工核对；状态仍显示未知。普通读取不会自动重复提交。后台状态读取与点击竞争时，人工动作取消旧读取，并在实际提交前重新获取权威状态，避免刷新瞬间按钮失效。

- 两模式 Chromium 合成验收通过：人工核对未知停止操作后未重发、状态仍为未知且标记人工核对；常用提示词直接发送并保留原草稿；此前会话隔离、历史、附件、队列、错误恢复均继续覆盖。
- 普通生产构建与已回归上线的 `60c9fc7` 逐文件一致，继续使用原验收产物；U4 主要功能迁移完成，U5a 接入索引驱动的人工交互和公共状态栏。跨会话审批及切换统一入口的验收仍属 U5–U6。
