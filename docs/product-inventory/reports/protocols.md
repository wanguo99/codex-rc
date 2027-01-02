# 接口、消息与数据迁移

[017 规则](verification.md#rules-017)补充 H020、E00、H075 的导入恢复、H073 的首次身份、H027 的匿名判定、H065 与 H097 的模型过滤及 H054 的损坏批次 404 目标。方法、路径、事件帧和状态码集合不变。历史实现与目标差异见验收记录。

[清单首页](../README.md) · [运行验证](verification.md) · [Rust 差距](gaps.md) · [固定提交](../baseline.json)

原始全量核对使用 `014c2f5e`。本轮按 `ee625a36` 更新 [H015](#h015)、[H016](#h016)、[E08](#e08) 和相关交互归属。Rust 对照取自 `f4d78516`，保留后端分支 `76d85e70` 的路由分类。合计 **140 个操作编号**。一个 WebSocket 编号可关联多条消息或控制行为，一个页面编号也可包含多个地址。

| 要查的内容 | 阅读入口 | 完整导出 |
| --- | --- | --- |
| 浏览器与业务功能 | [114 个 HTTP 操作](#http) · [10 个工作台编号](#events) · [14 个终端编号](#terminal) · [2 组页面与资源](#pages) | [操作与交互](../exports/operations.csv) |
| 主线与 Rust | [126 条路由对照](#routes) | [路由表](../exports/interfaces.csv) |
| 方向和约束 | [66 条 WebSocket 消息与控制](#websocket) | [通道明细](../exports/websocket.csv) |
| 原生协议 | [76 条原生名称与用途](#native) | [原生对照](../exports/native.csv) |
| 数据库 | [25 次主库迁移](#migrations) · [独立个人偏好](#plan-order) | [迁移表](../exports/migrations.csv) |

## 如何追踪一次操作

会话换位从 [W09-106](../interactions/W09-02.md#w09-106) 或 [W09-107](../interactions/W09-02.md#w09-107) 查到 [F21-031](../features/F21.md#f21-031)。同层有可移动的相邻会话时，按上键或下键都走 [H114](#h114)。一笔请求可以涉及多个目标，成功后 [E04](#e04) 提示版本变化，其他页面按需通过 [H073](#h073) 重读。Rust 的 [H114](#h114) 路由未注册且未声明占位。原版、当前页面及组合包均复现单目标和跨目标排序 405，见 [OBS-01](gaps.md#obs-01)。

在工作计划的“全部阶段”或“上次阶段”右侧选择未完成优先，从 [W24-786](../interactions/W24-08.md#w24-786) 查到 [F21-136](../features/F21.md#f21-136)。[H016](#h016) 提交整份个人设置，包括常用操作 `sessionMenuActions`、全部操作顺序 `sessionMenuOrder`、阶段顺序 `planStageOrder` 及[两个聊天偏好](#chat-controls)。另一设备的 [W22-224](../interactions/W22-03.md#w22-224) 收到 [E08](#e08) 后按修订通过 [H015](#h015) 回读。显示阶段的 [W19-788](../interactions/W19-08.md#w19-788) 依赖 [H088](#h088) 的详情和 [H015](#h015) 的设置，本身不发请求。对照 Rust 的 [H016](#h016) 实现，普通完整设置被旧结构拒绝。两种菜单字段、`planStageOrder` 中任一出现均为 422，见 [OBS-02](gaps.md#obs-02)。详见[偏好的存储和缺省规则](#plan-order)。

### 如何读绑定和依赖

- **业务归属**来自路由或具体消息，共 964 条操作与 F 的关联。补充声明单列，表示该功能还在自身协议字段中引用此操作，或对事件有额外关联。
- **直接绑定**有 6,080 条，涵盖请求、响应、接收事件及条件处理。**上游依赖**有 10,807 条，表示入口还需要已有数据或状态。另有 4 条示例或保留适配器关联。
- 同一交互可同时处理和依赖同一操作，当前有 837 个 W 出现这种情况，涉及 916 对编号。各列按关系分别计数，不能相加推算独立交互数或运行次数。正文每类给出交互样例，完整编号、调用位置、处理器与符号见操作导出表。

[运行关联](../acceptance/operations.jsonl)在操作表中单列。浏览器观察记录请求或握手，Python 用例记录进入处理函数。同一通道的多个编号可共用一个处理函数，命中该函数无法证明每一种消息、权限条件或异常分支都通过验收。

[操作定义](../contracts/web.jsonl) · [业务归属与交互计数](../mappings/operations.jsonl) · [HTTP 契约](../../api-v2.json) · [事件契约](../../events-v2.json)

<a id="http"></a>

## HTTP 操作

114 个操作分布在 94 条路径上。其中 102 个已接入页面，10 个无页面调用（[H019](#h019)、[H029](#h029)、[H036](#h036)、[H048](#h048)、[H050](#h050)、[H051](#h051)、[H106](#h106)、[H111](#h111)、[H112](#h112)、[H113](#h113)）。另有 [H037](#h037) 仅用于教程文本，[H083](#h083) 保留单条归档适配器。同一路径按 HTTP 方法分别核对。路由是否注册、参数是否接受与业务是否完成需分别确认。

- [邀请、托管更新与用户管理](#http-001)　H001–H014
- [个人外观、核准绑定与登录认证](#http-015)　H015–H027
- [部署、设备登记与健康检查](#http-028)　H028–H037
- [通知、提示词与主机核验](#http-038)　H038–H044
- [目标、原生账号、批处理与凭据](#http-045)　H045–H058
- [凭据轮换、目录、额度与操作记录](#http-059)　H059–H070
- [计划工具、偏好、连接与会话目录](#http-071)　H071–H080
- [会话管理、控制快照与待交互](#http-081)　H081–H091
- [答复、消息、模型与计划应用](#http-092)　H092–H100
- [文件、阅读、会话设置与历史](#http-101)　H101–H110
- [聚合目录、工作区与跨目标排序](#http-111)　H111–H114

<a id="http-001"></a>

### 邀请、托管更新与用户管理

<a id="h001"></a>

#### H001　`GET /api/v2/admin/account-tickets`

平台管理员只查本人签发且未过期的定向邀请和恢复码，按到期排序返回编号、用户名、用途及到期时间，不回显码值。

- **业务归属**　[F03-023](../features/F03.md#f03-023)
- 直接绑定 30（[W04-001](../interactions/W04.md#w04-001)）　·　上游依赖 8（[W04-013](../interactions/W04.md#w04-013)）
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.tickets`　·　Rust 占位响应。

<a id="h002"></a>

#### H002　`POST /api/v2/admin/account-tickets`

管理员签发前在写事务复核权限，定向邀请要求用户名不存在且默认有效一天，恢复码限启用普通账号且固定十五分钟。清理过期记录并检查重复与容量，将摘要写入 account_tickets，原值仅在签发时返回。

- **业务归属**　[F03-024](../features/F03.md#f03-024)、[F03-025](../features/F03.md#f03-025)、[F03-028](../features/F03.md#f03-028)
- 直接绑定 3（[W04-040](../interactions/W04.md#w04-040)）　·　上游依赖 23（[W03-006](../interactions/W03.md#w03-006)）
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.issue`　·　Rust 明确拒绝。

<a id="h003"></a>

#### H003　`DELETE /api/v2/admin/account-tickets/{ticket_id}`

管理员按编号及签发人删除自己的定向邀请、开放邀请或恢复码，未匹配返回 404，成功记录审计并刷新前端列表。

- **业务归属**　[F03-029](../features/F03.md#f03-029)
- 直接绑定 3（[W04-100](../interactions/W04.md#w04-100)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.revoke`　·　Rust 明确拒绝。

<a id="h004"></a>

#### H004　`GET /api/v2/admin/open-invitations`

按管理员本人和未到期条件读取无用户名绑定的开放邀请，仅返回编号和过期时间，页面与定向凭据合并排序。

- **业务归属**　[F03-027](../features/F03.md#f03-027)
- 直接绑定 30（[W04-001](../interactions/W04.md#w04-001)）　·　上游依赖 4（[W04-014](../interactions/W04.md#w04-014)）
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.open_invitations`　·　Rust 占位响应。

<a id="h005"></a>

#### H005　`POST /api/v2/admin/open-invitations`

管理员签发默认有效一天的开放邀请，每次使用唯一内部占位名，允许多个并存。存储摘要并一次返回原值，页面用地址片段生成链接。

- **业务归属**　[F03-026](../features/F03.md#f03-026)、[F03-028](../features/F03.md#f03-028)
- 直接绑定 2（[W04-081](../interactions/W04.md#w04-081)）　·　上游依赖 15（[W03-007](../interactions/W03.md#w03-007)）
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.issue_open_invitation`　·　Rust 明确拒绝。

<a id="h006"></a>

#### H006　`GET /api/v2/admin/updates`

[e7feaffb · 版本信息与更新设置 · 部分验证](../reports/verification.md#managed-patch-update)　下方旧证据限原断言。

[53cfda7d · INT-104 / FE13-I114](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

托管模式限获更新授权的平台管理员读取策略、候选缓存与任务阶段，排除已换通道或失去发布方的候选。独立通知模式允许平台管理员读取内存检查结果，禁止安装。GET 不确认配置写入。同修订重复保存被拒后，立即撤下旧成功和旧检查错误，保留草稿、勾选及本次失败。状态回读在途和同修订成功均不能替代保存回执。换版冻结草稿，须重新读取并确认。UpdateStatus 可返回只读 requiresRefresh。为真时仅允许手动发起，更新后须刷新已打开的页面。未提供或为假时不显示这条提示。能否安装仍由托管状态、权限和 installable 决定。

- **业务归属**　[F24-004](../features/F24.md#f24-004)、[F24-005](../features/F24.md#f24-005)、[F24-006](../features/F24.md#f24-006)、[F24-012](../features/F24.md#f24-012)、[F24-013](../features/F24.md#f24-013)、[F24-018](../features/F24.md#f24-018)、[F24-019](../features/F24.md#f24-019)、[F24-020](../features/F24.md#f24-020)
- 直接绑定 22（[W24-618](../interactions/W24-07.md#w24-618)）　·　上游依赖 100（[W22-152](../interactions/W22-02.md#w22-152)）
- 已接入　·　[主线处理器](#routes-001) `install_update_routes.status`　·　Rust 占位响应。

<a id="h007"></a>

#### H007　`POST /api/v2/admin/updates`

[e7feaffb · 手动发起与自动安装边界 · 部分验证](../reports/verification.md#managed-patch-update)　下方旧证据限原断言。

管理员提交后事务内复核身份。保存策略核验修订、周期和自动授权，独立通知模式仅配置和检查。托管模式按操作号去重并校验候选，任务入队后唤起更新组件。手动检查只刷新候选，安装核验授权、来源和签名后备份切换，按就绪或回滚结果回填状态。仅获授权管理员的手动安装任务可接受符合条件的下一正式补丁。非精确前序不适用自动授权。安装仍绑定所选来源与任务目标，重新核验签名、当前程序和升级范围。客户端不能提交 requiresRefresh 以改变安装资格。

- **业务归属**　[F24-007](../features/F24.md#f24-007)、[F24-008](../features/F24.md#f24-008)、[F24-009](../features/F24.md#f24-009)、[F24-010](../features/F24.md#f24-010)、[F24-011](../features/F24.md#f24-011)、[F24-012](../features/F24.md#f24-012)、[F24-014](../features/F24.md#f24-014)、[F24-015](../features/F24.md#f24-015)、[F24-016](../features/F24.md#f24-016)、[F24-017](../features/F24.md#f24-017)、[F24-019](../features/F24.md#f24-019)
- 直接绑定 27（[W22-152](../interactions/W22-02.md#w22-152)）　·　上游依赖 61（[W24-603](../interactions/W24-07.md#w24-603)）
- 已接入　·　[主线处理器](#routes-001) `install_update_routes.submit`　·　Rust 明确拒绝。

<a id="h008"></a>

#### H008　`GET /api/v2/admin/users`

平台管理员按用户名排序读取至多一千名用户，含角色、启用、离场和首次改密状态，仅返回账号视图。

- **业务归属**　[F03-004](../features/F03.md#f03-004)
- 直接绑定 30（[W04-001](../interactions/W04.md#w04-001)）　·　上游依赖 40（[W04-013](../interactions/W04.md#w04-013)）
- 已接入　·　[主线处理器](#routes-001) `create_app.users`　·　Rust 注册。

<a id="h009"></a>

#### H009　`POST /api/v2/admin/users`

平台管理员指定用户名、初始密码及平台角色。随机密码策略下拒绝手工指定，创建时复核管理权及容量，写入用户、个人工作区和所有者关系，清除同名定向邀请并要求首次改密。

- **业务归属**　[F03-005](../features/F03.md#f03-005)、[F03-006](../features/F03.md#f03-006)、[F03-007](../features/F03.md#f03-007)、[F04-015](../features/F04.md#f04-015)
- 直接绑定 5（[W04-071](../interactions/W04.md#w04-071)）　·　上游依赖 1（[W04-114](../interactions/W04-02.md#w04-114)）
- 已接入　·　[主线处理器](#routes-001) `create_app.create_user`　·　Rust 注册。

<a id="h010"></a>

#### H010　`POST /api/v2/admin/users/generated`

管理员发起随机初始密码建号，复核角色和容量，保存密码散列，建立工作区，清除同名定向邀请并要求首次改密。响应包含初始密码，浏览器复核原身份后才展示。

- **业务归属**　[F03-006](../features/F03.md#f03-006)、[F03-008](../features/F03.md#f03-008)
- 直接绑定 3（[W04-072](../interactions/W04.md#w04-072)）　·　上游依赖 4（[W04-084](../interactions/W04.md#w04-084)）
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.generated`　·　Rust 明确拒绝。

<a id="h011"></a>

#### H011　`PATCH /api/v2/admin/users/{user_id}`

管理员启停账号，离场账号禁止重新启用，禁用管理员须另有已改密的启用管理员。禁用时撤销登录、设备、推送订阅与相关票据，清除找回设置，停止该用户的运行连接、登记及恢复任务。

- **业务归属**　[F03-009](../features/F03.md#f03-009)、[F03-010](../features/F03.md#f03-010)、[F03-011](../features/F03.md#f03-011)、[F04-015](../features/F04.md#f04-015)
- 直接绑定 3（[W04-031](../interactions/W04.md#w04-031)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-001) `create_app.set_user`　·　Rust 注册。

<a id="h012"></a>

#### H012　`POST /api/v2/admin/users/{user_id}/offboard`

输入用户名确认后永久关闭账号，包含满足管理员保留条件的本人离场。撤销登录、推送订阅、票据和目标授权，清理找回设置、待审申请与保存凭据，在途操作转为未知并停止连接，保留 Codex 会话历史。

- **业务归属**　[F03-011](../features/F03.md#f03-011)、[F03-016](../features/F03.md#f03-016)、[F03-017](../features/F03.md#f03-017)
- 直接绑定 2（[W04-038](../interactions/W04.md#w04-038)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-001) `create_app.offboard_user`　·　Rust 明确拒绝。

<a id="h013"></a>

#### H013　`PATCH /api/v2/admin/users/{user_id}/role`

只修改启用且未离场用户的平台角色，提升须先完成初始改密，降级须保留另一名就绪管理员。实际变更角色时撤销登录、推送订阅、票据和找回设置并停止连接，原环境归属保留。

- **业务归属**　[F03-011](../features/F03.md#f03-011)、[F03-012](../features/F03.md#f03-012)、[F03-013](../features/F03.md#f03-013)、[F03-014](../features/F03.md#f03-014)
- 直接绑定 4（[W04-022](../interactions/W04.md#w04-022)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-001) `create_app.change_role`　·　Rust 明确拒绝。

<a id="h014"></a>

#### H014　`POST /api/v2/admin/users/{user_id}/temporary-password`

管理员只可为启用且未离场用户重设临时密码。写入前复核账号和管理权，重设管理员还须保留另一名就绪管理员并撤销其签发凭据。清除自助找回设置及发给该用户的找回码，撤销登录和推送订阅，停止连接并要求下次改密。

- **业务归属**　[F03-011](../features/F03.md#f03-011)、[F03-015](../features/F03.md#f03-015)
- 直接绑定 2（[W04-048](../interactions/W04.md#w04-048)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-001) `install_account_routes.temporary_password`　·　Rust 明确拒绝。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-015"></a>

### 个人外观、核准绑定与登录认证

<a id="h015"></a>

#### H015　`GET /api/v2/appearance`

按工作区和用户读取个人库中外观与修订，联查 `session_menus` 的常用操作及全部操作顺序，有外观记录但缺菜单字段时使用默认值。事务内复核登录，无记录时尝试导入同作用域旧设置并转换旧状态栏、宽度和勿扰字段，无设置返回 revision=0、settings=null。超并发上限或读取失败报错。同时联查 `plan_preferences.stage_order`，有外观但旧表无对应值时按 reverse 读取。 联查个人库 chat_controls，旧设置无该记录时默认左滑打开计划，三个聊天按钮均开启。

- **业务归属**　[F14-014](../features/F14.md#f14-014)、[F20-036](../features/F20.md#f20-036)、[F21-005](../features/F21.md#f21-005)、[F21-007](../features/F21.md#f21-007)、[F21-063](../features/F21.md#f21-063)、[F21-085](../features/F21.md#f21-085)、[F21-088](../features/F21.md#f21-088)、[F21-089](../features/F21.md#f21-089)、[F21-090](../features/F21.md#f21-090)、[F21-093](../features/F21.md#f21-093)、[F21-106](../features/F21.md#f21-106)、[F21-108](../features/F21.md#f21-108)、[F21-136](../features/F21.md#f21-136)、[F21-138](../features/F21.md#f21-138)、[F21-139](../features/F21.md#f21-139)、[F21-140](../features/F21.md#f21-140)、[F21-141](../features/F21.md#f21-141)、[F22-024](../features/F22.md#f22-024)、[F22-025](../features/F22.md#f22-025)
- 直接绑定 45（[W22-224](../interactions/W22-03.md#w22-224)）　·　上游依赖 706（[W19-788](../interactions/W19-08.md#w19-788)）
- 已接入　·　[主线处理器](#routes-015) `create_app.get_appearance`　·　Rust 注册。读取为旧版外观。缺少两组菜单字段和计划顺序的同主体联读，见 [F21-090](../features/F21.md#f21-090)、[F21-138](../features/F21.md#f21-138)。

<a id="h016"></a>

#### H016　`PUT /api/v2/appearance`

校验两组菜单、勿扰与 `planStageOrder`。常用项允许空，全部操作须含 12 个动作且不重复。计划排序只接受 reverse、forward、unfinished。复核登录与修订，旧客户端漏传上述字段则分别保留。外观、两项菜单与阶段顺序同事务写入，禁止新增已删除会话的勿扰关联。任一布局顺序或勿扰变化发 [E08](#e08)，仅实际勿扰变化使对应通知及跳转票据失效。 chatSwipeLeft 只接受 plan、menu。chatButtons 是 plan、terminal、planMode 的无重复子集，可为空。旧客户端省略时逐项保留。两项与外观同事务更新，变化时发送 E08。

- **业务归属**　[F16-040](../features/F16.md#f16-040)、[F20-036](../features/F20.md#f20-036)、[F21-001](../features/F21.md#f21-001)、[F21-006](../features/F21.md#f21-006)、[F21-008](../features/F21.md#f21-008)、[F21-009](../features/F21.md#f21-009)、[F21-010](../features/F21.md#f21-010)、[F21-011](../features/F21.md#f21-011)、[F21-063](../features/F21.md#f21-063)、[F21-084](../features/F21.md#f21-084)、[F21-085](../features/F21.md#f21-085)、[F21-086](../features/F21.md#f21-086)、[F21-087](../features/F21.md#f21-087)、[F21-088](../features/F21.md#f21-088)、[F21-089](../features/F21.md#f21-089)、[F21-090](../features/F21.md#f21-090)、[F21-091](../features/F21.md#f21-091)、[F21-092](../features/F21.md#f21-092)、[F21-105](../features/F21.md#f21-105)、[F21-106](../features/F21.md#f21-106)、[F21-108](../features/F21.md#f21-108)、[F21-136](../features/F21.md#f21-136)、[F21-138](../features/F21.md#f21-138)、[F21-139](../features/F21.md#f21-139)、[F21-140](../features/F21.md#f21-140)、[F21-141](../features/F21.md#f21-141)、[F22-022](../features/F22.md#f22-022)、[F22-023](../features/F22.md#f22-023)、[F22-024](../features/F22.md#f22-024)、[F22-026](../features/F22.md#f22-026)、[F22-027](../features/F22.md#f22-027)、[F22-028](../features/F22.md#f22-028)、[F22-053](../features/F22.md#f22-053)
- 直接绑定 69（[W24-786](../interactions/W24-08.md#w24-786)）　·　上游依赖 97（[W07-278](../interactions/W07-03.md#w07-278)）
- 已接入　·　[主线处理器](#routes-015) `create_app.put_appearance`　·　Rust 注册。普通完整设置被旧结构拒绝。两种菜单字段、`planStageOrder` 中任一出现均为 422，见 [OBS-02](gaps.md#obs-02)。

<a id="h017"></a>

#### H017　`GET /api/v2/approved-bindings`

读取本人工作区内启用且满足 Socket 归属策略的预置绑定，返回地址、平台、指纹及关联目标号。网页在 directOnly 为真时隐藏认领区，否则仅展示尚未认领的记录。

- **业务归属**　[F05-001](../features/F05.md#f05-001)、[F05-014](../features/F05.md#f05-014)、[F05-022](../features/F05.md#f05-022)
- **补充声明**　[F05-066](../features/F05.md#f05-066)
- 直接绑定 35（[W05-001](../interactions/W05.md#w05-001)）　·　上游依赖 4（[W05-002](../interactions/W05.md#w05-002)）
- 已接入　·　[主线处理器](#routes-015) `install_environment_routes.approvals`　·　Rust 显式部分，声明缺项为 `unclaimed`。

<a id="h018"></a>

#### H018　`POST /api/v2/auth/account-tickets/consume`

对用户名与来源限流，预读和消费事务内分别核验票据用途、有效期、签发管理员与目标状态。邀请校验容量及用户名冲突后建立普通用户和个人工作区。凭据找回只替换启用普通账号的密码，清除找回设置并撤销登录、推送订阅和连接。事务内消费一次，成功后仍需登录。

- **业务归属**　[F03-033](../features/F03.md#f03-033)、[F03-034](../features/F03.md#f03-034)、[F03-035](../features/F03.md#f03-035)、[F03-036](../features/F03.md#f03-036)
- 直接绑定 12（[W03-011](../interactions/W03.md#w03-011)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-015) `install_account_routes.consume`　·　Rust 明确拒绝。

<a id="h019"></a>

#### H019　`POST /api/v2/auth/confirm`

后端保留独立身份确认，主线 Web 使用会话协调器核验，无此接口的页面请求。

- **业务归属**　[F02-020](../features/F02.md#f02-020)、[F02-041](../features/F02.md#f02-041)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-015) `create_app.confirm_identity`　·　Rust 明确拒绝。

<a id="h020"></a>

#### H020　`POST /api/v2/auth/login`

验证账号、来源限制及浏览器登录版本。默认管理员以初始密码登录时另限可信入口。创建专属设备和 Web 会话，按记住选项设置有效期及登录响应。无需首次改密时在既有授权、凭据修订、恢复策略和手动断开约束内安排已验证目标恢复，恢复失败不改变登录结果。导入连接按 F07-020、F07-021 复核，缺证不发起 SSH。

- **业务归属**　[F02-008](../features/F02.md#f02-008)、[F02-010](../features/F02.md#f02-010)、[F02-011](../features/F02.md#f02-011)、[F02-012](../features/F02.md#f02-012)、[F02-013](../features/F02.md#f02-013)、[F02-014](../features/F02.md#f02-014)、[F02-015](../features/F02.md#f02-015)、[F02-016](../features/F02.md#f02-016)、[F02-022](../features/F02.md#f02-022)、[F02-041](../features/F02.md#f02-041)、[F07-020](../features/F07.md#f07-020)、[F07-024](../features/F07.md#f07-024)、[F07-025](../features/F07.md#f07-025)
- 直接绑定 8（[W02-009](../interactions/W02.md#w02-009)）　·　上游依赖 9（[W02-014](../interactions/W02.md#w02-014)）
- 已接入　·　[主线处理器](#routes-015) `create_app.login`　·　Rust 注册。

<a id="h021"></a>

#### H021　`POST /api/v2/auth/logout`

核对请求设备与当前登录，仅撤销该设备并删除对应 Web 会话与推送订阅。已退出时仍返回未登录状态，不覆盖后续新登录，其他浏览器独立。回执丢失时页面改用会话读取核对。

- **业务归属**　[F02-036](../features/F02.md#f02-036)、[F02-037](../features/F02.md#f02-037)、[F02-041](../features/F02.md#f02-041)
- 直接绑定 7（[W02-037](../interactions/W02.md#w02-037)）　·　上游依赖 10（[W02-039](../interactions/W02.md#w02-039)）
- 已接入　·　[主线处理器](#routes-015) `create_app.logout`　·　Rust 注册。

<a id="h022"></a>

#### H022　`POST /api/v2/auth/password`

首次和主动改密均核验旧密码与当前设备，默认管理员首次改密另限可信入口。更新账号、清除强制改密标志及发给该用户的找回码，撤销旧设备和推送订阅，保留自助找回设置，重新签发登录后才执行可用连接恢复。密码已更新但重建登录失败时提示重新登录。

- **业务归属**　[F02-010](../features/F02.md#f02-010)、[F02-016](../features/F02.md#f02-016)、[F02-017](../features/F02.md#f02-017)、[F02-018](../features/F02.md#f02-018)、[F02-019](../features/F02.md#f02-019)、[F02-041](../features/F02.md#f02-041)、[F07-020](../features/F07.md#f07-020)
- 直接绑定 17（[W03-092](../interactions/W03.md#w03-092)）　·　上游依赖 2（[W03-172](../interactions/W03-02.md#w03-172)）
- 已接入　·　[主线处理器](#routes-015) `create_app.change_password`　·　Rust 注册。

<a id="h023"></a>

#### H023　`POST /api/v2/auth/recover`

自助找回受来源及账号限制，严格匹配个人配置的恢复码、辅助问题或两者组合，管理员必须含恢复码。复查账号后更新口令并清除自助找回设置及发给该用户的找回码，撤销原登录、推送订阅和运行连接，返回接受状态。

- **业务归属**　[F03-040](../features/F03.md#f03-040)、[F03-045](../features/F03.md#f03-045)、[F03-046](../features/F03.md#f03-046)
- 直接绑定 11（[W03-011](../interactions/W03.md#w03-011)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-015) `install_account_routes.recover`　·　Rust 明确拒绝。

<a id="h024"></a>

#### H024　`GET /api/v2/auth/recovery-settings`

读取当前 Web 用户的 account_recovery 记录，仅返回已配置方式与问题标识，缺省为空，不回传答案和恢复码。

- **业务归属**　[F03-041](../features/F03.md#f03-041)
- 直接绑定 4（[W03-085](../interactions/W03.md#w03-085)）　·　上游依赖 15（[W03-108](../interactions/W03-02.md#w03-108)）
- 已接入　·　[主线处理器](#routes-015) `install_account_routes.read_recovery`　·　Rust 占位响应。

<a id="h025"></a>

#### H025　`POST /api/v2/auth/recovery-settings`

核对找回方式与问题答案组合，管理员不可仅选问题。答案需为 20–256 字符且与当前密码不同。写前复核登录和账号是否变化，以摘要或答案散列替换本人旧配置，选用恢复码的响应一次性返回新码。

- **业务归属**　[F03-042](../features/F03.md#f03-042)、[F03-043](../features/F03.md#f03-043)、[F03-044](../features/F03.md#f03-044)
- 直接绑定 8（[W03-116](../interactions/W03-02.md#w03-116)）　·　上游依赖 3（[W03-121](../interactions/W03-02.md#w03-121)）
- 已接入　·　[主线处理器](#routes-015) `install_account_routes.configure_recovery`　·　Rust 明确拒绝。

<a id="h026"></a>

#### H026　`POST /api/v2/auth/register`

仅开放注册时允许匿名提交，按来源限制并检查容量、用户名与有效定向邀请冲突。建立普通用户及个人工作区，保存找回码摘要，一次返回新码，不自动登录。

- **业务归属**　[F03-037](../features/F03.md#f03-037)、[F03-038](../features/F03.md#f03-038)、[F03-039](../features/F03.md#f03-039)、[F03-040](../features/F03.md#f03-040)
- 直接绑定 4（[W03-015](../interactions/W03.md#w03-015)）　·　上游依赖 5（[W03-011](../interactions/W03.md#w03-011)）
- 已接入　·　[主线处理器](#routes-015) `install_account_routes.register`　·　Rust 明确拒绝。

<a id="h027"></a>

#### H027　`GET /api/v2/auth/session`

[53cfda7d · BASE-11 / INT-031](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

无凭据能力查询仅返回共享登录支持。普通读取按浏览器上下文和有效 Web 会话分流，匿名返回登录版本，已登录时核对可选设备头并返回工作区、角色、设备和可用能力，本次 GET 不建立 SSH。身份结果须明确给出 authenticated。缺字段时按不可用处理，不能视作匿名。独立能力查询不作身份判定。工作台连接中断时用已有的设备绑定 H045 探测服务恢复，成功后仍须通过 H027 核对才发布工作区或恢复写入。显式离线锁定和撤权仍生效，不自动重放。

- **业务归属**　[F01-039](../features/F01.md#f01-039)、[F02-001](../features/F02.md#f02-001)、[F02-002](../features/F02.md#f02-002)、[F02-003](../features/F02.md#f02-003)、[F02-004](../features/F02.md#f02-004)、[F02-017](../features/F02.md#f02-017)、[F02-021](../features/F02.md#f02-021)、[F02-024](../features/F02.md#f02-024)、[F02-030](../features/F02.md#f02-030)、[F02-033](../features/F02.md#f02-033)、[F02-037](../features/F02.md#f02-037)、[F03-001](../features/F03.md#f03-001)、[F03-007](../features/F03.md#f03-007)、[F03-030](../features/F03.md#f03-030)、[F03-032](../features/F03.md#f03-032)、[F03-037](../features/F03.md#f03-037)、[F04-002](../features/F04.md#f04-002)、[F07-022](../features/F07.md#f07-022)、[F24-004](../features/F24.md#f24-004)
- 直接绑定 139（[W01-016](../interactions/W01.md#w01-016)）　·　上游依赖 998（[W01-002](../interactions/W01.md#w01-002)）
- 已接入　·　[主线处理器](#routes-015) `create_app.session`　·　Rust 注册。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-028"></a>

### 部署、设备登记与健康检查

<a id="h028"></a>

#### H028　`GET /api/v2/deployment`

启动时公开读取 v2 标记、独立终端开关及部署的消息、图片和文件限额。页面拒绝旧模式或不兼容标记，使用服务器允许的限制初始化输入。

- **业务归属**　[F01-038](../features/F01.md#f01-038)、[F01-039](../features/F01.md#f01-039)、[F01-040](../features/F01.md#f01-040)、[F01-041](../features/F01.md#f01-041)、[F01-042](../features/F01.md#f01-042)、[F01-043](../features/F01.md#f01-043)、[F01-044](../features/F01.md#f01-044)、[F01-045](../features/F01.md#f01-045)、[F13-001](../features/F13.md#f13-001)、[F20-001](../features/F20.md#f20-001)
- 直接绑定 11（[W01-016](../interactions/W01.md#w01-016)）　·　上游依赖 111（[W15-014](../interactions/W15.md#w15-014)）
- 已接入　·　[主线处理器](#routes-028) `create_app.deployment`　·　Rust 注册。

<a id="h029"></a>

#### H029　`GET /api/v2/diagnostics`

[ddd77427 · INT-071](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

后端提供服务诊断，主线工作台不直接请求该路由，连接详情使用目标状态。交付前复核连接代次、固定账号和最新身份核验。后续核验未知或变更时隐藏原未决统计，不以零代替未知。

- **业务归属**　[F23-044](../features/F23.md#f23-044)、[F24-026](../features/F24.md#f24-026)、[F24-027](../features/F24.md#f24-027)、[F24-108](../features/F24.md#f24-108)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-028) `create_app.diagnostics`　·　Rust 明确拒绝。

<a id="h030"></a>

#### H030　`POST /api/v2/enroll-ssh`

[66bf1e64 · SSH 认证与 Codex 接入 · 部分验证](../reports/verification.md#ssh-role-parity)　下方旧证据限原断言。

Linux 登记核验预置或首次确认的主机、设备、归属和限流，接受密码或一次性私钥。通过认证 SSH 的 StreamLocal 打开固定 Socket，标准后台缺失且复核通过时才允许一次启动尝试。原生 initialize 与 thread/list 验证后事务写入绑定、目标授权与验证记录，可选加密记住密码，返回连接状态与目录空标记，无法判定时留空。管理员和普通用户适用同一规则。本机同 UID 的 SSH 登录须复核实际 UID，失败时不打开 Codex 通道或创建目标。登记时端点或 UID 策略冲突在 Python 返回 409，在 Rust 返回 403，均属契约允许的拒绝响应。

- **业务归属**　[F04-009](../features/F04.md#f04-009)、[F05-013](../features/F05.md#f05-013)、[F05-016](../features/F05.md#f05-016)、[F05-027](../features/F05.md#f05-027)、[F05-032](../features/F05.md#f05-032)、[F05-040](../features/F05.md#f05-040)、[F05-041](../features/F05.md#f05-041)、[F05-042](../features/F05.md#f05-042)、[F05-043](../features/F05.md#f05-043)、[F05-045](../features/F05.md#f05-045)、[F05-046](../features/F05.md#f05-046)、[F05-047](../features/F05.md#f05-047)、[F05-048](../features/F05.md#f05-048)、[F05-049](../features/F05.md#f05-049)、[F06-006](../features/F06.md#f06-006)、[F06-009](../features/F06.md#f06-009)、[F06-012](../features/F06.md#f06-012)
- 直接绑定 8（[W05-043](../interactions/W05.md#w05-043)）　·　上游依赖 8（[W05-030](../interactions/W05.md#w05-030)）
- 已接入　·　[主线处理器](#routes-028) `install_environment_routes.enroll`　·　Rust 注册。

<a id="h031"></a>

#### H031　`POST /api/v2/enroll-windows-ssh`

Windows 登记核验已固定或用户确认的主机及本地账号，接受密码或一次性私钥，独立 Socket 归属策略下拒绝。以 SSH 固定代理访问账号默认控制端点，仅确认标准后台缺失且复核授权后可尝试一次启动。经 initialize 和 thread/list 验证后认领并发布连接，按选择保存密码，返回连接及目录是否为空。

- **业务归属**　[F04-009](../features/F04.md#f04-009)、[F05-016](../features/F05.md#f05-016)、[F05-032](../features/F05.md#f05-032)、[F05-040](../features/F05.md#f05-040)、[F05-041](../features/F05.md#f05-041)、[F05-042](../features/F05.md#f05-042)、[F05-044](../features/F05.md#f05-044)、[F05-045](../features/F05.md#f05-045)、[F05-046](../features/F05.md#f05-046)、[F05-047](../features/F05.md#f05-047)、[F05-048](../features/F05.md#f05-048)、[F05-049](../features/F05.md#f05-049)、[F06-006](../features/F06.md#f06-006)、[F06-009](../features/F06.md#f06-009)、[F06-012](../features/F06.md#f06-012)
- 直接绑定 7（[W05-043](../interactions/W05.md#w05-043)）　·　上游依赖 8（[W05-030](../interactions/W05.md#w05-030)）
- 已接入　·　[主线处理器](#routes-028) `install_environment_routes.enroll_windows`　·　Rust 注册。

<a id="h032"></a>

#### H032　`GET /api/v2/enrollment-policy`

登录后按可信主机、首次确认网络、独立 Socket 归属策略和凭据库能力返回自助登记、直接登记限制、Windows、首次确认和记住密码开关。独立归属策略关闭 Windows 与首次确认。

- **业务归属**　[F05-001](../features/F05.md#f05-001)、[F05-005](../features/F05.md#f05-005)、[F05-022](../features/F05.md#f05-022)、[F05-060](../features/F05.md#f05-060)、[F06-002](../features/F06.md#f06-002)
- **补充声明**　[F05-066](../features/F05.md#f05-066)
- 直接绑定 37（[W05-001](../interactions/W05.md#w05-001)）　·　上游依赖 37（[W05-002](../interactions/W05.md#w05-002)）
- 已接入　·　[主线处理器](#routes-028) `install_environment_routes.policy`　·　Rust 注册。

<a id="h033"></a>

#### H033　`GET /api/v2/environment-requests`

复核活跃身份，仅查询本人工作区的待处理环境申请，按创建时间和编号排序返回登记信息。

- **业务归属**　[F05-001](../features/F05.md#f05-001)、[F05-010](../features/F05.md#f05-010)
- **补充声明**　[F05-066](../features/F05.md#f05-066)
- 直接绑定 34（[W05-001](../interactions/W05.md#w05-001)）　·　上游依赖 8（[W05-002](../interactions/W05.md#w05-002)）
- 已接入　·　[主线处理器](#routes-028) `install_environment_routes.proposals`　·　Rust 占位响应。

<a id="h034"></a>

#### H034　`POST /api/v2/environment-requests`

非直接登记路径验证端点和标签，复核身份及归属冲突，存在核准绑定时返回核准号供页面继续认领。相同申请复用原编号，否则检查每人一百条上限并存入 environment_requests，不建立 SSH 或启动会话。

- **业务归属**　[F05-008](../features/F05.md#f05-008)、[F05-009](../features/F05.md#f05-009)、[F05-027](../features/F05.md#f05-027)、[F05-060](../features/F05.md#f05-060)
- 直接绑定 4（[W05-038](../interactions/W05.md#w05-038)）　·　上游依赖 1（[W05-048](../interactions/W05.md#w05-048)）
- 已接入　·　[主线处理器](#routes-028) `install_environment_routes.propose`　·　Rust 明确拒绝。

<a id="h035"></a>

#### H035　`DELETE /api/v2/environment-requests/{request_id}`

按本人、工作区和申请编号撤销待处理登记，删除成功写审计并刷新列表，记录不可用时返回 404，不撤销已核准绑定。

- **业务归属**　[F05-011](../features/F05.md#f05-011)
- 直接绑定 2（[W05-008](../interactions/W05.md#w05-008)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-028) `install_environment_routes.cancel`　·　Rust 明确拒绝。

<a id="h036"></a>

#### H036　`GET /api/v2/health/live`

服务存活检查，无主线工作台调用。

- **业务归属**　[F24-024](../features/F24.md#f24-024)、[F24-032](../features/F24.md#f24-032)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-028) `create_app.live`　·　Rust 注册。

<a id="h037"></a>

#### H037　`GET /api/v2/health/ready`

三处教程示例仅复制就绪地址文本，网页不执行探测。独立请求该地址时服务按是否存在启用管理员返回就绪或不可用。

- **业务归属**　[F24-025](../features/F24.md#f24-025)、[F24-032](../features/F24.md#f24-032)、[F24-077](../features/F24.md#f24-077)、[F24-108](../features/F24.md#f24-108)
- 直接绑定 0　·　上游依赖 0　·　示例或适配器 3（[W24-548](../interactions/W24-06.md#w24-548)）
- 教程文本　·　[主线处理器](#routes-028) `create_app.ready`　·　Rust 注册。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-038"></a>

### 通知、提示词与主机核验

<a id="h038"></a>

#### H038　`GET /api/v2/notifications`

挂载通知设置、测试后刷新及无票据测试推送展示前读取。复核本人设备，按需初始化受保护的推送密钥，仅返回公开应用密钥与 Web Push、Bark 启用标记。

- **业务归属**　[F22-006](../features/F22.md#f22-006)、[F22-018](../features/F22.md#f22-018)、[F22-042](../features/F22.md#f22-042)
- 直接绑定 24（[W24-025](../interactions/W24.md#w24-025)）　·　上游依赖 55（[W24-216](../interactions/W24-03.md#w24-216)）
- 已接入　·　[主线处理器](#routes-038) `install_notifications.notification_status`　·　Rust 占位响应。

<a id="h039"></a>

#### H039　`PUT /api/v2/notifications`

按已授权来源和当前设备校验单通道变更。每次仅修改或清除 Web Push 订阅、Bark 配置中的一项，与另一通道合并加密保存，空配置删除。其他活跃设备占用端点时拒绝，撤销设备同步清除订阅。

- **业务归属**　[F22-008](../features/F22.md#f22-008)、[F22-009](../features/F22.md#f22-009)、[F22-010](../features/F22.md#f22-010)、[F22-011](../features/F22.md#f22-011)、[F22-039](../features/F22.md#f22-039)、[F22-040](../features/F22.md#f22-040)、[F22-041](../features/F22.md#f22-041)
- 直接绑定 26（[W24-235](../interactions/W24-03.md#w24-235)）　·　上游依赖 23（[W24-224](../interactions/W24-03.md#w24-224)）
- 已接入　·　[主线处理器](#routes-038) `install_notifications.change_notification`　·　Rust 明确拒绝。

<a id="h040"></a>

#### H040　`GET /api/v2/notifications/open/{ticket}`

原生审批、问题、完成或失败进入去重投递队列，发送前核对会话、前台、偏好及原生账号。跳转票据绑定用户、工作区、设备和连接代次。展示前另验前台状态、类别与交互仍待处理，点击已显示的通知时已解决交互仍可定位，已勿扰或授权过期不返回目标。

- **业务归属**　[F22-018](../features/F22.md#f22-018)、[F22-019](../features/F22.md#f22-019)、[F22-045](../features/F22.md#f22-045)
- 直接绑定 13（[W24-414](../interactions/W24-05.md#w24-414)）　·　上游依赖 33（[W19-490](../interactions/W19-05.md#w19-490)）
- 已接入　·　[主线处理器](#routes-038) `install_notifications.open_notification`　·　Rust 明确拒绝。

<a id="h041"></a>

#### H041　`POST /api/v2/notifications/test`

本设备手动测试优先尝试 Web Push，失效端点按状态清除，未成功时可回退 Bark。发送前复核订阅与设备，返回实际接收渠道或失败，测试消息不含会话跳转票据。

- **业务归属**　[F22-012](../features/F22.md#f22-012)
- 直接绑定 10（[W24-280](../interactions/W24-03.md#w24-280)）　·　上游依赖 9（[W24-224](../interactions/W24-03.md#w24-224)）
- 已接入　·　[主线处理器](#routes-038) `install_notifications.test_notification`　·　Rust 明确拒绝。

<a id="h042"></a>

#### H042　`GET /api/v2/prompts`

复核 Web 登录状态，按工作区与用户读取账号库中的提示词列表和修订号。无记录返回空列表和修订零，无需接入 SSH 目标。原版 Web 搭配 Python 或 Rust 时，首次读取仅由挂载后的工作台发起，加载占位页和加载失败页均不读取。显式打开面板和网络恢复仍按需刷新。

- **业务归属**　[F21-034](../features/F21.md#f21-034)、[F21-040](../features/F21.md#f21-040)
- 直接绑定 18（[W15-121](../interactions/W15-02.md#w15-121)）　·　上游依赖 43（[W15-124](../interactions/W15-02.md#w15-124)）
- 已接入　·　[主线处理器](#routes-038) `create_app.get_prompts`　·　Rust 注册。
- **首次读取**　[INT-006 · 原版工作台](../reports/verification.md#int-006-workspace) `de152650` · 页面专项部分验证

<a id="h043"></a>

#### H043　`PUT /api/v2/prompts`

对提示词去除首尾空白，检查数量、长度和重复项。在账号库的写事务中复核身份和修订号，按给定顺序持久化，内容未变沿用修订，并发冲突返回 409。

- **业务归属**　[F21-035](../features/F21.md#f21-035)、[F21-037](../features/F21.md#f21-037)、[F21-038](../features/F21.md#f21-038)、[F21-039](../features/F21.md#f21-039)、[F21-040](../features/F21.md#f21-040)
- 直接绑定 26（[W15-128](../interactions/W15-02.md#w15-128)）　·　上游依赖 6（[W15-129](../interactions/W15-02.md#w15-129)）
- 已接入　·　[主线处理器](#routes-038) `create_app.put_prompts`　·　Rust 注册。

<a id="h044"></a>

#### H044　`POST /api/v2/ssh-host-check`

[66bf1e64 · 本机主机公钥与固定控制路径 · 部分验证](../reports/verification.md#ssh-role-parity)　下方旧证据限原断言。

预置信任命中时直接返回平台，否则须满足允许首次确认的私网、授权、速率和归属策略。仅读取主机指纹及平台提示，返回绑定身份、设备、端点和用户名的短期确认号。此步不发送密码，确认与保存由后续登记完成。本机同 UID 的账号按固定端点和控制路径核对，固定主机公钥不能由首次确认代替。

- **业务归属**　[F05-035](../features/F05.md#f05-035)、[F05-036](../features/F05.md#f05-036)、[F05-037](../features/F05.md#f05-037)、[F05-038](../features/F05.md#f05-038)、[F05-039](../features/F05.md#f05-039)、[F05-040](../features/F05.md#f05-040)、[F05-041](../features/F05.md#f05-041)、[F05-063](../features/F05.md#f05-063)
- 直接绑定 10（[W05-042](../interactions/W05.md#w05-042)）　·　上游依赖 18（[W05-048](../interactions/W05.md#w05-048)）
- 已接入　·　[主线处理器](#routes-038) `install_environment_routes.check_host`　·　Rust 注册。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-045"></a>

### 目标、原生账号、批处理与凭据

<a id="h045"></a>

#### H045　`GET /api/v2/targets`

[53cfda7d · BASE-11 / INT-031](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

按工作区成员与目标授权共同筛选 SSH 环境，平台管理角色不额外授予访问权。返回配置修订、可管理性和连接状态，在线时补终端限制，无管理权的条目按离线展示且隐藏最后验证时间。工作台连接中断时用已有的设备绑定 H045 探测服务恢复，成功后仍须通过 H027 核对才发布工作区或恢复写入。显式离线锁定和撤权仍生效，不自动重放。

- **业务归属**　[F04-006](../features/F04.md#f04-006)、[F04-007](../features/F04.md#f04-007)、[F05-001](../features/F05.md#f05-001)、[F05-004](../features/F05.md#f05-004)、[F07-004](../features/F07.md#f07-004)、[F07-022](../features/F07.md#f07-022)、[F10-001](../features/F10.md#f10-001)、[F12-005](../features/F12.md#f12-005)、[F12-013](../features/F12.md#f12-013)、[F15-008](../features/F15.md#f15-008)、[F24-077](../features/F24.md#f24-077)
- **补充声明**　[F05-066](../features/F05.md#f05-066)
- 直接绑定 718（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 998（[W03-064](../interactions/W03.md#w03-064)）
- 已接入　·　[主线处理器](#routes-045) `create_app.targets`　·　Rust 注册。

<a id="h046"></a>

#### H046　`POST /api/v2/targets`

以核准号认领当前用户工作区内启用、符合归属策略的固定绑定。已有目标时核对所有权并复用，否则检查容量并新建目标与所有者授权，返回环境视图，认领本身不建立 SSH。

- **业务归属**　[F05-015](../features/F05.md#f05-015)、[F05-016](../features/F05.md#f05-016)、[F05-022](../features/F05.md#f05-022)
- 直接绑定 5（[W05-009](../interactions/W05.md#w05-009)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-045) `install_environment_routes.claim`　·　Rust 明确拒绝。

<a id="h047"></a>

#### H047　`DELETE /api/v2/targets/{target_id}`

所有者确认后复核身份与绑定，禁用绑定及目标，移除授权与专用密钥或公钥登记，数据库联动清理候选密钥、保存密码、目标偏好与 Socket 占用，停掉对应运行连接和恢复任务，保留原生历史。

- **业务归属**　[F04-015](../features/F04.md#f04-015)、[F05-052](../features/F05.md#f05-052)
- 直接绑定 1（[W06-126](../interactions/W06-02.md#w06-126)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-045) `install_connection_routes.remove`　·　Rust 注册。

<a id="h048"></a>

#### H048　`GET /api/v2/targets/{target_id}`

单目标详情由服务端提供，主线工作台使用目标列表与状态接口。

- **业务归属**　[F04-006](../features/F04.md#f04-006)、[F04-007](../features/F04.md#f04-007)、[F05-004](../features/F05.md#f05-004)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-045) `create_app.target`　·　Rust 注册。

<a id="h049"></a>

#### H049　`PATCH /api/v2/targets/{target_id}`

所有者提交合法名称和预期配置修订。写入时核验身份与目标授权，条件更新标签并递增修订，冲突返回 409。现有连接重新计算会话绑定范围，变化时重置已忽略项，返回当前环境视图。

- **业务归属**　[F05-051](../features/F05.md#f05-051)
- 直接绑定 3（[W06-050](../interactions/W06.md#w06-050)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-045) `install_connection_routes.rename`　·　Rust 注册。

<a id="h050"></a>

#### H050　`GET /api/v2/targets/{target_id}/account`

仅后端提供单独账号视图，主线工作台没有该直接请求。

- **业务归属**　[F19-008](../features/F19.md#f19-008)、[F19-019](../features/F19.md#f19-019)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-045) `install_catalog_routes.account`　·　Rust 显式部分，声明缺项为 `plan`。

<a id="h051"></a>

#### H051　`GET /api/v2/targets/{target_id}/account/usage`

仅后端提供 account/usage/read 活动摘要与最近 90 个日桶，工作台账户额度使用 [H064](#h064)。

- **业务归属**　[F19-008](../features/F19.md#f19-008)、[F19-020](../features/F19.md#f19-020)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-045) `install_catalog_routes.account_usage`　·　Rust 占位响应。

<a id="h052"></a>

#### H052　`GET /api/v2/targets/{target_id}/active-threads`

按当前登录和目标所有权取已同步快照，只返回通过原生核验的非临时会话，保留原 threadId，扫描过期则标记加载集合不完整，不唤醒历史。

- **业务归属**　[F09-001](../features/F09.md#f09-001)、[F09-021](../features/F09.md#f09-021)、[F09-022](../features/F09.md#f09-022)、[F09-043](../features/F09.md#f09-043)、[F09-057](../features/F09.md#f09-057)、[F09-058](../features/F09.md#f09-058)、[F09-084](../features/F09.md#f09-084)、[F20-024](../features/F20.md#f20-024)、[F23-051](../features/F23.md#f23-051)
- 直接绑定 66（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 734（[W07-009](../interactions/W07.md#w07-009)）
- 已接入　·　[主线处理器](#routes-045) `install_catalog_routes.active_threads`　·　Rust 注册。

<a id="h053"></a>

#### H053　`POST /api/v2/targets/{target_id}/batch`

[53cfda7d · INT-089 / INT-090](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

[ddd77427 · INT-089 / INT-090](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

同一目标和代次明确确认 1 至 20 项，拒绝重复项，在 central_batches 和 central_batch_members 锁定顺序与操作 ID，逐项执行 thread/archive、thread/unarchive 或 thread/delete。重复批次核对指纹，达到 45 秒批次时限、冲突繁忙或结果不明时停止后续派发。永久删除确认或 thread/deleted 通知引发按目标和账号清理，移除匹配的旧顺序、排名、已读及置顶并发布偏好修订。归档不做此清理。原设备标识必须非空白且与成员、操作一致，允许同一所有者的其他授权设备核对。v2 保留公共枚举，但批次不接受 awaiting_confirmation，仅 unknown 可标为已核对。无法验证的重放返回 404，不重派发。

- **业务归属**　[F10-026](../features/F10.md#f10-026)、[F10-027](../features/F10.md#f10-027)、[F10-028](../features/F10.md#f10-028)、[F10-029](../features/F10.md#f10-029)、[F10-030](../features/F10.md#f10-030)、[F10-035](../features/F10.md#f10-035)
- 直接绑定 13（[W10-150](../interactions/W10-02.md#w10-150)）　·　上游依赖 33（[W10-154](../interactions/W10-02.md#w10-154)）
- 已接入　·　[主线处理器](#routes-045) `install_control_routes.batch`　·　Rust 明确拒绝。

<a id="h054"></a>

#### H054　`GET /api/v2/targets/{target_id}/batches/{batch_id}`

[53cfda7d · INT-089 / INT-090](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

[ddd77427 · INT-089 / INT-090](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

按当前工作区、用户、目标和原生账号查原批次，联查 central_operations 及成员，核验原代次、顺序和结果，数量不符或状态不一致时拒绝采信。批次不存在、成员缺失或内容与摘要不符等无法核实的情况统一返回 404，不能据此区分缺失和损坏。原设备标识必须非空白且与成员、操作一致，允许同一所有者的其他授权设备核对。v2 保留公共枚举，但批次不接受 awaiting_confirmation，仅 unknown 可标为已核对。原版 Web 同样拒绝非法回执，不解除原阻塞。

- **业务归属**　[F10-031](../features/F10.md#f10-031)、[F10-034](../features/F10.md#f10-034)、[F10-036](../features/F10.md#f10-036)、[F23-058](../features/F23.md#f23-058)
- 直接绑定 30（[W10-048](../interactions/W10.md#w10-048)）　·　上游依赖 18（[W10-046](../interactions/W10.md#w10-046)）
- 已接入　·　[主线处理器](#routes-045) `install_control_routes.batch_record`　·　Rust 明确拒绝。

<a id="h055"></a>

#### H055　`POST /api/v2/targets/{target_id}/connect`

[66bf1e64 · SSH 认证与 Codex 接入 · 部分验证](../reports/verification.md#ssh-role-parity)　下方旧证据限原断言。

所有者以密码、已保存密码、单次私钥、专用密钥或候选密钥连接。校验绑定、版本和尝试限流，固定主机身份经 SSH 接入 Linux Socket 或 Windows 代理。授权探测确认标准后台缺失后可尝试启动一次，初始化和 thread/list 成功才保存所选密码或启用候选。202 仅表示已受理。本机同 UID 的账号登录后须再次核对 UID。角色不能代替 SSH 认证或目标授权。

- **业务归属**　[F05-061](../features/F05.md#f05-061)、[F06-006](../features/F06.md#f06-006)、[F06-009](../features/F06.md#f06-009)、[F06-013](../features/F06.md#f06-013)、[F06-015](../features/F06.md#f06-015)、[F06-020](../features/F06.md#f06-020)、[F06-022](../features/F06.md#f06-022)、[F06-023](../features/F06.md#f06-023)、[F07-008](../features/F07.md#f07-008)、[F07-009](../features/F07.md#f07-009)、[F07-010](../features/F07.md#f07-010)、[F07-017](../features/F07.md#f07-017)
- 直接绑定 10（[W06-044](../interactions/W06.md#w06-044)）　·　上游依赖 29（[W06-051](../interactions/W06.md#w06-051)）
- 已接入　·　[主线处理器](#routes-045) `install_connection_routes.connect`　·　Rust 显式部分，声明缺项为 `dedicated`、`candidate`。

<a id="h056"></a>

#### H056　`GET /api/v2/targets/{target_id}/credentials`

验证登录及 SSH 目标所有权，读取当前和候选公钥、指纹、版本、已存密码元数据及可记住状态，不向 Web 返回私钥或已存密码。

- **业务归属**　[F06-002](../features/F06.md#f06-002)、[F06-004](../features/F06.md#f06-004)、[F07-022](../features/F07.md#f07-022)
- 直接绑定 28（[W06-027](../interactions/W06.md#w06-027)）　·　上游依赖 33（[W06-037](../interactions/W06.md#w06-037)）
- 已接入　·　[主线处理器](#routes-045) `install_connection_routes.credential`　·　Rust 显式部分，声明缺项为 `active`、`candidate`。

<a id="h057"></a>

#### H057　`POST /api/v2/targets/{target_id}/credentials`

所有者生成专用 Ed25519 密钥或仅登记单个公钥，预期初始版本为零，私钥加密存入 target_credentials。已有凭据返回冲突，凭据库不可用时拒绝操作。

- **业务归属**　[F06-017](../features/F06.md#f06-017)、[F06-018](../features/F06.md#f06-018)
- 直接绑定 2（[W06-107](../interactions/W06-02.md#w06-107)）　·　上游依赖 2（[W06-111](../interactions/W06-02.md#w06-111)）
- 已接入　·　[主线处理器](#routes-045) `install_connection_routes.generate_key`　·　Rust 明确拒绝。

<a id="h058"></a>

#### H058　`DELETE /api/v2/targets/{target_id}/credentials/candidates/{candidate_id}`

按目标和候选 ID 删除 candidate_credentials 中的匹配项并审计。已变化时返回冲突，若该候选仍在连接验证则停止对应尝试，保留原生效密钥。

- **业务归属**　[F06-024](../features/F06.md#f06-024)
- 直接绑定 1（[W06-116](../interactions/W06-02.md#w06-116)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-045) `install_connection_routes.cancel_rotation`　·　Rust 明确拒绝。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-059"></a>

### 凭据轮换、目录、额度与操作记录

<a id="h059"></a>

#### H059　`POST /api/v2/targets/{target_id}/credentials/rotate`

核对当前凭据版本，已有候选则复用，否则在 candidate_credentials 准备下一版本公钥与加密私钥，尚未替换原凭据。版本变化或凭据库不可用时拒绝。

- **业务归属**　[F06-021](../features/F06.md#f06-021)
- 直接绑定 1（[W06-113](../interactions/W06-02.md#w06-113)）　·　上游依赖 3（[W06-114](../interactions/W06-02.md#w06-114)）
- 已接入　·　[主线处理器](#routes-059) `install_connection_routes.prepare_rotation`　·　Rust 明确拒绝。

<a id="h060"></a>

#### H060　`GET /api/v2/targets/{target_id}/directories`

从当前原生账号非归档 thread/list 按每页 100 条历史提取绝对工作目录，首屏补本连接创建项，去重排序，游标绑定工作区、用户、目标和代次。

- **业务归属**　[F11-001](../features/F11.md#f11-001)、[F11-002](../features/F11.md#f11-002)、[F11-003](../features/F11.md#f11-003)
- 直接绑定 20（[W11-002](../interactions/W11.md#w11-002)）　·　上游依赖 31（[W10-015](../interactions/W10.md#w10-015)）
- 已接入　·　[主线处理器](#routes-059) `install_catalog_routes.directories`　·　Rust 注册。

<a id="h061"></a>

#### H061　`POST /api/v2/targets/{target_id}/directories`

核对代次和签名非根父目录，经获授权 SSH 的 SFTP 仅新建单层目录，拒绝覆盖并审计。创建后重读失败提示回上级核对，不自动重建。

- **业务归属**　[F11-008](../features/F11.md#f11-008)、[F11-020](../features/F11.md#f11-020)、[F11-021](../features/F11.md#f11-021)、[F11-022](../features/F11.md#f11-022)
- 直接绑定 8（[W11-023](../interactions/W11.md#w11-023)）　·　上游依赖 45（[W10-027](../interactions/W10.md#w10-027)）
- 已接入　·　[主线处理器](#routes-059) `install_catalog_routes.create_directory`　·　Rust 注册。

<a id="h062"></a>

#### H062　`POST /api/v2/targets/{target_id}/directory-tree`

按当前连接 SFTP 浏览主目录、面包屑和子目录，限 8192 个条目，每页 80 个目录。仅允许指定会话的环境禁用，目录变化时游标作废，根目录不签发选择令牌。

- **业务归属**　[F11-007](../features/F11.md#f11-007)、[F11-008](../features/F11.md#f11-008)、[F11-009](../features/F11.md#f11-009)、[F11-010](../features/F11.md#f11-010)、[F11-011](../features/F11.md#f11-011)、[F11-013](../features/F11.md#f11-013)、[F11-016](../features/F11.md#f11-016)、[F11-022](../features/F11.md#f11-022)
- 直接绑定 32（[W11-017](../interactions/W11.md#w11-017)）　·　上游依赖 52（[W10-015](../interactions/W10.md#w10-015)）
- 已接入　·　[主线处理器](#routes-059) `install_catalog_routes.directory_tree`　·　Rust 注册。

<a id="h063"></a>

#### H063　`POST /api/v2/targets/{target_id}/disconnect`

所有者主动断开，核对连接代次，清除恢复安排并在 connection_attempts 留下手动断开标记，停止本服务的连接和恢复任务，不中断原生轮次。代次变化须刷新。

- **业务归属**　[F07-018](../features/F07.md#f07-018)、[F07-019](../features/F07.md#f07-019)
- 直接绑定 4（[W06-034](../interactions/W06.md#w06-034)）　·　上游依赖 1（[W06-060](../interactions/W06.md#w06-060)）
- 已接入　·　[主线处理器](#routes-059) `install_connection_routes.disconnect`　·　Rust 注册。

<a id="h064"></a>

#### H064　`GET /api/v2/targets/{target_id}/limits`

[53cfda7d · INT-060 / INT-100](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

[ddd77427 · INT-100](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

当前授权目标只读 account/rateLimits/read，保留各组主次窗口，普通查询缓存 30 秒，原生 RPC 拒绝或无可用组时标记不可用，Web 另经 [H070](#h070) 复核代次。失败轮恢复判断另见 [H086](#h086)。已确认 Web 登录失效时 401 优先于目标故障，不额外派发原生请求。仍有效的会话按权限和传输结果分别处理。同一登录、目标和连接代次从首次发起业务读取计时，下一次读取至少相隔 30 秒。成功、失败、退避、断线和取消均不重置起点。同一次 H064 在 12 秒总时限内至多重试一次传输，含首发最多两次 HTTP 派发。明确拒绝或取消后停止，此规则不适用于写入。

- **业务归属**　[F19-021](../features/F19.md#f19-021)、[F19-022](../features/F19.md#f19-022)、[F19-023](../features/F19.md#f19-023)、[F19-024](../features/F19.md#f19-024)、[F19-031](../features/F19.md#f19-031)
- 直接绑定 14（[W08-029](../interactions/W08.md#w08-029)）　·　上游依赖 56（[W20-042](../interactions/W20.md#w20-042)）
- 已接入　·　[主线处理器](#routes-059) `install_catalog_routes.limits`　·　Rust 占位响应。

<a id="h065"></a>

#### H065　`GET /api/v2/targets/{target_id}/models`

创建前复核目标当前代次，以 provider_models(None) 查询 model/list，不指定提供方。过滤隐藏项，重复游标或可见项已达 500 仍需续页时报错。过滤隐藏项和 model 缺失、非字符串、空串或纯空白的项。有效标识的展示名为空时显示标识。

- **业务归属**　[F10-005](../features/F10.md#f10-005)、[F19-004](../features/F19.md#f19-004)、[F19-005](../features/F19.md#f19-005)、[F19-007](../features/F19.md#f19-007)
- 直接绑定 15（[W05-052](../interactions/W05.md#w05-052)）　·　上游依赖 8（[W10-012](../interactions/W10.md#w10-012)）
- 已接入　·　[主线处理器](#routes-059) `install_catalog_routes.creation_models`　·　Rust 占位响应。

<a id="h066"></a>

#### H066　`GET /api/v2/targets/{target_id}/operation-history`

按工作区、用户、目标和原生账号读取 central_operations，支持会话和状态筛选，更新时间及操作 ID 倒序，默认 30 条。游标绑定范围与代次，旧队列动作仅用于展示。

- **业务归属**　[F23-031](../features/F23.md#f23-031)、[F23-032](../features/F23.md#f23-032)、[F23-058](../features/F23.md#f23-058)
- 直接绑定 42（[W10-040](../interactions/W10.md#w10-040)）　·　上游依赖 42（[W21-024](../interactions/W21.md#w21-024)）
- 已接入　·　[主线处理器](#routes-059) `install_control_routes.operation_history`　·　Rust 注册。

<a id="h067"></a>

#### H067　`GET /api/v2/targets/{target_id}/operations`

按当前登录、工作区、目标及原生账号查 central_operations，传 threadId 返回该会话最近 30 项，未传时只查创建操作，不扩大到全部历史。

- **业务归属**　[F12-005](../features/F12.md#f12-005)、[F12-013](../features/F12.md#f12-013)、[F15-008](../features/F15.md#f15-008)、[F18-031](../features/F18.md#f18-031)、[F23-030](../features/F23.md#f23-030)、[F23-058](../features/F23.md#f23-058)
- 直接绑定 620（[W08-029](../interactions/W08.md#w08-029)）　·　上游依赖 188（[W10-029](../interactions/W10.md#w10-029)）
- 已接入　·　[主线处理器](#routes-059) `install_control_routes.operations`　·　Rust 注册。

<a id="h068"></a>

#### H068　`GET /api/v2/targets/{target_id}/operations/{operation_id}`

按原 ID 核对当前所有者的 central_operations 结果，特定未知回执可受限查询，隐去原会话及删除诊断，计划工具与卸载须匹配作用域。回包丢失不重发。

- **业务归属**　[F10-034](../features/F10.md#f10-034)、[F12-007](../features/F12.md#f12-007)、[F15-046](../features/F15.md#f15-046)、[F15-047](../features/F15.md#f15-047)、[F18-040](../features/F18.md#f18-040)、[F18-068](../features/F18.md#f18-068)、[F18-075](../features/F18.md#f18-075)、[F23-017](../features/F23.md#f23-017)、[F23-028](../features/F23.md#f23-028)、[F23-029](../features/F23.md#f23-029)、[F23-035](../features/F23.md#f23-035)、[F23-037](../features/F23.md#f23-037)、[F23-058](../features/F23.md#f23-058)
- 直接绑定 102（[W10-038](../interactions/W10.md#w10-038)）　·　上游依赖 107（[W10-037](../interactions/W10.md#w10-037)）
- 已接入　·　[主线处理器](#routes-059) `install_control_routes.operation`　·　Rust 注册。

<a id="h069"></a>

#### H069　`POST /api/v2/targets/{target_id}/operations/{operation_id}/review`

人工核对允许范围内的 unknown 记录，仅首次写入 central_operations.reviewed_at 时审计，原状态不变，非未知状态拒绝并要求刷新。

- **业务归属**　[F18-068](../features/F18.md#f18-068)、[F23-035](../features/F23.md#f23-035)、[F23-059](../features/F23.md#f23-059)
- 直接绑定 18（[W18-771](../interactions/W18-08.md#w18-771)）　·　上游依赖 6（[W17-088](../interactions/W17.md#w17-088)）
- 已接入　·　[主线处理器](#routes-059) `install_control_routes.review`　·　Rust 注册。

<a id="h070"></a>

#### H070　`GET /api/v2/targets/{target_id}/pending`

[53cfda7d · INT-069](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

登录与目标授权后独立读取同步快照的待交互索引，核验目标与代次。按原生序号返回修订，扫描过期、未接入或待核验时标示不完整，失效待核验项不暴露请求键。仅 H070 索引不完整可保留禁用的已核实内容。H091 503 立即撤下旧题和操作，取消未发的排队答复，允许重新核验。仅匹配当前修订的完整详情可恢复作答。

- **业务归属**　[F09-023](../features/F09.md#f09-023)、[F10-001](../features/F10.md#f10-001)、[F10-010](../features/F10.md#f10-010)、[F14-033](../features/F14.md#f14-033)、[F15-001](../features/F15.md#f15-001)、[F15-002](../features/F15.md#f15-002)、[F15-003](../features/F15.md#f15-003)、[F15-005](../features/F15.md#f15-005)、[F15-006](../features/F15.md#f15-006)、[F15-011](../features/F15.md#f15-011)、[F15-063](../features/F15.md#f15-063)、[F15-066](../features/F15.md#f15-066)、[F15-070](../features/F15.md#f15-070)、[F23-051](../features/F23.md#f23-051)
- 直接绑定 315（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 557（[W07-002](../interactions/W07.md#w07-002)）
- 已接入　·　[主线处理器](#routes-059) `install_catalog_routes.pending_index`　·　Rust 注册。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-071"></a>

### 计划工具、偏好、连接与会话目录

<a id="h071"></a>

#### H071　`GET /api/v2/targets/{target_id}/plan-tool`

按目标所有权、连接代次和原生账号复核，以 config/read 读取用户层计划工具值、生效值和修订，同时查 central_operations 中待核对的操作。版本不支持、配置档、覆盖或未核验时只读。

- **业务归属**　[F18-062](../features/F18.md#f18-062)、[F18-063](../features/F18.md#f18-063)、[F18-064](../features/F18.md#f18-064)、[F18-068](../features/F18.md#f18-068)
- 直接绑定 28（[W19-361](../interactions/W19-04.md#w19-361)）　·　上游依赖 68（[W19-371](../interactions/W19-04.md#w19-371)）
- 已接入　·　[主线处理器](#routes-071) `install_control_routes.plan_tool`　·　Rust 占位响应。

<a id="h072"></a>

#### H072　`PATCH /api/v2/targets/{target_id}/plan-tool`

明确确认后按原账号和代次重读用户层，比较修订，同值跳过。以预期版本经 config/value/write 仅替换 tools.update_plan.enabled，回读文件、版本或值不符记结果待核对。

- **业务归属**　[F18-065](../features/F18.md#f18-065)、[F18-066](../features/F18.md#f18-066)、[F18-067](../features/F18.md#f18-067)、[F18-069](../features/F18.md#f18-069)
- 直接绑定 12（[W19-380](../interactions/W19-04.md#w19-380)）　·　上游依赖 3（[W19-387](../interactions/W19-04.md#w19-387)）
- 已接入　·　[主线处理器](#routes-071) `install_control_routes.set_plan_tool`　·　Rust 明确拒绝。

<a id="h073"></a>

#### H073　`GET /api/v2/targets/{target_id}/preferences`

从 account/read 和必要的 accountSession/list 识别原生账号，按工作区、Web 用户和目标读 central_preferences 的置顶、已读、目标内顺序及跨目标 manualRanks。无账号范围返回空偏好，允许列表按四类字段筛选且只读，不改原记录。仅偏好 GET 可等同一所有者已有的自动恢复最多 1.5 秒，不建立连接。常规处理限时 20 秒，排队最多 750 毫秒。限流时返回 429 和 Retry-After 1 秒。首次确认原生账号且能核实同一授权连接时保留代次，清空临时排序和偏好，重读正式偏好。已确认账号改变则作废旧代次，身份不明时禁止相关写入。

- **业务归属**　[F09-029](../features/F09.md#f09-029)、[F09-078](../features/F09.md#f09-078)、[F21-018](../features/F21.md#f21-018)、[F21-019](../features/F21.md#f21-019)、[F21-020](../features/F21.md#f21-020)、[F21-021](../features/F21.md#f21-021)、[F21-022](../features/F21.md#f21-022)、[F21-044](../features/F21.md#f21-044)、[F21-110](../features/F21.md#f21-110)、[F21-114](../features/F21.md#f21-114)、[F21-131](../features/F21.md#f21-131)
- 直接绑定 67（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 233（[W03-087](../interactions/W03.md#w03-087)）
- 已接入　·　[主线处理器](#routes-071) `install_preference_routes.read`　·　Rust 注册。沿用目标内偏好，无 manualRanks 的回读与保留，见 [F21-110](../features/F21.md#f21-110)。

<a id="h074"></a>

#### H074　`PATCH /api/v2/targets/{target_id}/preferences`

[53cfda7d · INT-049](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

按代次、账号与修订写置顶、已读和旧顺序。客户端不能写 manualRanks，仅移除跨置顶层行的排名。新增待验引用限 500，普通与归档 thread/list 复核。提交前重新核验账号。排队最多 750 毫秒，限流时返回 429，不附 Retry-After。个人库 SQLITE_BUSY 时释放写锁后按 50、200 毫秒重试未提交的检查，复查连接、身份、删除与版本，不重放目录查询或已提交更新。受限视图或冲突拒绝。排序期间已经看到的回复等待偏好写入完成再按有效修订登记。历史先到与控制先到同样处理，不把空正文或不可见状态视为已读。

- **业务归属**　[F21-020](../features/F21.md#f21-020)、[F21-022](../features/F21.md#f21-022)、[F21-023](../features/F21.md#f21-023)、[F21-024](../features/F21.md#f21-024)、[F21-025](../features/F21.md#f21-025)、[F21-026](../features/F21.md#f21-026)、[F21-027](../features/F21.md#f21-027)、[F21-028](../features/F21.md#f21-028)、[F21-029](../features/F21.md#f21-029)、[F21-098](../features/F21.md#f21-098)、[F21-099](../features/F21.md#f21-099)、[F21-100](../features/F21.md#f21-100)、[F21-101](../features/F21.md#f21-101)、[F21-102](../features/F21.md#f21-102)、[F21-103](../features/F21.md#f21-103)、[F21-104](../features/F21.md#f21-104)、[F21-110](../features/F21.md#f21-110)、[F21-111](../features/F21.md#f21-111)、[F21-112](../features/F21.md#f21-112)、[F21-113](../features/F21.md#f21-113)、[F21-115](../features/F21.md#f21-115)、[F21-116](../features/F21.md#f21-116)
- 直接绑定 55（[W09-075](../interactions/W09.md#w09-075)）　·　上游依赖 8（[W09-083](../interactions/W09.md#w09-083)）
- 已接入　·　[主线处理器](#routes-071) `install_preference_routes.write`　·　Rust 注册。沿用目标内偏好，无 manualRanks 的回读与保留，见 [F21-110](../features/F21.md#f21-110)。

<a id="h075"></a>

#### H075　`POST /api/v2/targets/{target_id}/reconnect`

[66bf1e64 · SSH 认证与 Codex 接入 · 部分验证](../reports/verification.md#ssh-role-parity)　下方旧证据限原断言。

所有者主动重连，重复操作或已在线、正在验证时复用状态。仅使用验证过的保存密码或专用密钥走 [H055](#h055) 连接流程，限流返回 429，缺凭据时打开详情，失败不解除手动断开。导入缺证时也须本人主动验证，不得代点或跳过绑定校验。本机同 UID 重连复核固定绑定和登录后 UID，不按 RC 角色放行。

- **业务归属**　[F05-061](../features/F05.md#f05-061)、[F05-063](../features/F05.md#f05-063)、[F06-025](../features/F06.md#f06-025)、[F07-009](../features/F07.md#f07-009)、[F07-010](../features/F07.md#f07-010)、[F07-015](../features/F07.md#f07-015)、[F07-016](../features/F07.md#f07-016)、[F07-017](../features/F07.md#f07-017)
- 直接绑定 5（[W06-025](../interactions/W06.md#w06-025)）　·　上游依赖 27（[W06-051](../interactions/W06.md#w06-051)）
- 已接入　·　[主线处理器](#routes-071) `install_connection_routes.reconnect`　·　Rust 显式部分，声明缺项为 `dedicated`。

<a id="h076"></a>

#### H076　`POST /api/v2/targets/{target_id}/recovery`

[ddd77427 · INT-071](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

所有者按策略修订和连接代次更新 target_recovery。开启扩展恢复还要求当前目标在线、绑定和已验证凭据相符，关闭时取消待恢复或自动验证，不断开健康连接。配置扩展恢复时的新身份核验也使旧诊断证据失效，诊断记录不得用于授予恢复权限。

- **业务归属**　[F07-032](../features/F07.md#f07-032)、[F07-033](../features/F07.md#f07-033)、[F07-034](../features/F07.md#f07-034)、[F07-035](../features/F07.md#f07-035)
- 直接绑定 4（[W06-044](../interactions/W06.md#w06-044)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-071) `install_connection_routes.recovery_policy`　·　Rust 注册。

<a id="h077"></a>

#### H077　`DELETE /api/v2/targets/{target_id}/saved-password`

校验登录和 SSH 目标所有权，按目标及修订删除 target_passwords 中的密码并审计，不断开现有连接。修订不匹配返回 409。

- **业务归属**　[F06-016](../features/F06.md#f06-016)
- 直接绑定 1（[W06-119](../interactions/W06-02.md#w06-119)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-071) `install_connection_routes.forget_password`　·　Rust 注册。

<a id="h078"></a>

#### H078　`POST /api/v2/targets/{target_id}/scan`

当前目标和代次内串行扫描，通过 thread/loaded/list、当前账号 thread/list 和 thread/read 交叉核验。仅对已核验的已加载会话按需以 thread/resume 接入，未加载历史仍须手动恢复。复核子代理审批，报告新增、移除、不可读数，读取失败标记扫描异常。实际重新接入才清空旧目标计数，按到达次序回放 thread/goal/updated 与 thread/goal/cleared。

- **业务归属**　[F09-011](../features/F09.md#f09-011)、[F22-034](../features/F22.md#f22-034)
- 直接绑定 12（[W08-039](../interactions/W08.md#w08-039)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-071) `install_catalog_routes.scan`　·　Rust 注册。

<a id="h079"></a>

#### H079　`GET /api/v2/targets/{target_id}/status`

只读当前所有者的 SSH 绑定、固定端点、代次、connection_attempts 最近验证时间及错误，合并恢复策略和进度。手动断开单列，复制终端命令前复查环境。旧库导入后，所有者的离线连接缺少验证证明时，errorCode 返回 import_verification_required，提示「导入后需验证此连接」。手动断开或已禁用恢复时不显示此提示。只读查询不发起连接。

- **业务归属**　[F04-008](../features/F04.md#f04-008)、[F07-003](../features/F07.md#f07-003)、[F07-004](../features/F07.md#f07-004)、[F07-018](../features/F07.md#f07-018)、[F07-019](../features/F07.md#f07-019)、[F07-022](../features/F07.md#f07-022)、[F07-032](../features/F07.md#f07-032)、[F10-010](../features/F10.md#f10-010)
- 直接绑定 50（[W06-027](../interactions/W06.md#w06-027)）　·　上游依赖 107（[W06-026](../interactions/W06.md#w06-026)）
- 已接入　·　[主线处理器](#routes-071) `install_connection_routes.status`　·　Rust 注册。

<a id="h080"></a>

#### H080　`GET /api/v2/targets/{target_id}/threads`

[53cfda7d · INT-077](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

按当前账号分页 thread/list，游标绑定工作区、用户、目标、代次、搜索、归档和页长，默认 30 条。非归档首屏补新建项，无搜索时补置顶。用 thread/loaded/list 和 thread/read 核实活跃状态，合并终端标记，核验不全保留不完整标识。只允许按已取深度被动核对。重试成功后，焦点、滚动锚定、内容变高和横滑不请求新页。新的向下浏览手势进入距底 120 像素范围或主动点按钮才续读。

- **业务归属**　[F04-014](../features/F04.md#f04-014)、[F09-013](../features/F09.md#f09-013)、[F09-014](../features/F09.md#f09-014)、[F09-015](../features/F09.md#f09-015)、[F09-016](../features/F09.md#f09-016)、[F09-018](../features/F09.md#f09-018)、[F09-019](../features/F09.md#f09-019)、[F09-020](../features/F09.md#f09-020)、[F09-021](../features/F09.md#f09-021)、[F09-022](../features/F09.md#f09-022)、[F09-024](../features/F09.md#f09-024)、[F09-027](../features/F09.md#f09-027)、[F09-029](../features/F09.md#f09-029)、[F09-040](../features/F09.md#f09-040)、[F09-043](../features/F09.md#f09-043)、[F09-056](../features/F09.md#f09-056)、[F09-057](../features/F09.md#f09-057)、[F09-058](../features/F09.md#f09-058)、[F09-084](../features/F09.md#f09-084)、[F09-085](../features/F09.md#f09-085)、[F20-024](../features/F20.md#f20-024)、[F20-044](../features/F20.md#f20-044)、[F22-034](../features/F22.md#f22-034)、[F23-053](../features/F23.md#f23-053)
- 直接绑定 115（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 787（[W07-009](../interactions/W07.md#w07-009)）
- 已接入　·　[主线处理器](#routes-071) `install_catalog_routes.threads`　·　Rust 显式部分，声明缺项为 `archived`。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-081"></a>

### 会话管理、控制快照与待交互

<a id="h081"></a>

#### H081　`POST /api/v2/targets/{target_id}/threads`

仅允许已同步且未限定会话的目标。用签名和 SFTP 复查选中目录，或以当前账号 thread/list 及本代新建项 thread/read 核验常用目录，fs/getMetadata 排除链接和非目录后仅以 cwd 调 thread/start。原生 ID 或目录不符时结果待核对。

- **业务归属**　[F10-002](../features/F10.md#f10-002)、[F10-003](../features/F10.md#f10-003)、[F10-004](../features/F10.md#f10-004)、[F10-005](../features/F10.md#f10-005)、[F11-005](../features/F11.md#f11-005)、[F11-006](../features/F11.md#f11-006)、[F11-017](../features/F11.md#f11-017)、[F11-018](../features/F11.md#f11-018)、[F11-037](../features/F11.md#f11-037)
- 直接绑定 9（[W10-027](../interactions/W10.md#w10-027)）　·　上游依赖 18（[W10-028](../interactions/W10.md#w10-028)）
- 已接入　·　[主线处理器](#routes-081) `install_control_routes.create_thread`　·　Rust 注册。

<a id="h082"></a>

#### H082　`DELETE /api/v2/targets/{target_id}/threads/{thread_id}`

按确认 ID、授权账号和归档范围核验，结合 thread/read、thread/list、thread/loaded/list 去重相关活跃引用，非零或未知则拒绝。仅显式确认的完整集合可包含至多 20 个合规未加载叶侧聊，发送前再核对状态后调用 thread/delete，原生占用或依赖拒绝保留阻止原因，仅合成验证。永久删除确认或 thread/deleted 通知引发按目标和账号清理，移除匹配的旧顺序、排名、已读及置顶并发布偏好修订。归档不做此清理。

- **业务归属**　[F10-015](../features/F10.md#f10-015)、[F10-017](../features/F10.md#f10-017)、[F10-018](../features/F10.md#f10-018)、[F10-020](../features/F10.md#f10-020)、[F10-021](../features/F10.md#f10-021)、[F10-022](../features/F10.md#f10-022)
- 直接绑定 9（[W10-088](../interactions/W10.md#w10-088)）　·　上游依赖 3（[W12-201](../interactions/W12-03.md#w12-201)）
- 已接入　·　[主线处理器](#routes-081) `install_control_routes.delete_thread`　·　Rust 明确拒绝。

<a id="h083"></a>

#### H083　`POST /api/v2/targets/{target_id}/threads/{thread_id}/archive`

单条 thread/archive 仅保留适配器，当前界面选一条也走 [H053](#h053) 批次。对非归档会话复核账号、本体和派生会话，执行中、待交互、状态不明或越权时拒绝。

- **业务归属**　[F10-013](../features/F10.md#f10-013)、[F10-021](../features/F10.md#f10-021)
- 直接绑定 0　·　上游依赖 0　·　示例或适配器 1（[W10-230](../interactions/W10-03.md#w10-230)）
- 保留适配器　·　[主线处理器](#routes-081) `install_control_routes.archive`　·　Rust 明确拒绝。

<a id="h084"></a>

#### H084　`GET /api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript`

主会话须已接入。按当前账号 thread/list 首批至多 100 条核对子智能体授权和亲缘链，仅允许读取可见子线程。游标绑定工作区、用户、目标、代次和主子 ID，经 thread/turns/list、thread/items/list 分页只读，切换连接须重开。

- **业务归属**　[F18-005](../features/F18.md#f18-005)、[F18-007](../features/F18.md#f18-007)、[F18-008](../features/F18.md#f18-008)、[F18-009](../features/F18.md#f18-009)
- 直接绑定 16（[W19-049](../interactions/W19.md#w19-049)）　·　上游依赖 6（[W19-051](../interactions/W19.md#w19-051)）
- 已接入　·　[主线处理器](#routes-081) `install_catalog_routes.child_transcript`　·　Rust 明确拒绝。

<a id="h085"></a>

#### H085　`GET /api/v2/targets/{target_id}/threads/{thread_id}/collaboration`

当前代次且已接入会话才查 collaborationMode/list，能力按连接缓存 120 秒。须同时支持 default 和 plan 且会话修订可核验，方法缺失则标不支持。

- **业务归属**　[F18-053](../features/F18.md#f18-053)
- 直接绑定 23（[W19-276](../interactions/W19-03.md#w19-276)）　·　上游依赖 2（[W19-333](../interactions/W19-04.md#w19-333)）
- 已接入　·　[主线处理器](#routes-081) `install_catalog_routes.collaboration`　·　Rust 占位响应。

<a id="h086"></a>

#### H086　`GET /api/v2/targets/{target_id}/threads/{thread_id}/control`

按所有权和允许列表读取轮次、写入资格、待处理及上下文。仅已接入活跃会话签发输入版本，历史只读。最近轮次因额度失败且可重试时按 15 秒缓存复查 account/rateLimits/read，按 codex 或唯一额度组区分可恢复、等待或不可用，轮次变化丢弃判断。同一快照按已接入工程目录签发独立的 projectDirectoryVersion，缺失或为空时禁止工程上传。

- **业务归属**　[F09-084](../features/F09.md#f09-084)、[F11-023](../features/F11.md#f11-023)、[F11-024](../features/F11.md#f11-024)、[F11-030](../features/F11.md#f11-030)、[F12-003](../features/F12.md#f12-003)、[F12-005](../features/F12.md#f12-005)、[F12-013](../features/F12.md#f12-013)、[F12-014](../features/F12.md#f12-014)、[F12-015](../features/F12.md#f12-015)、[F12-020](../features/F12.md#f12-020)、[F14-033](../features/F14.md#f14-033)、[F15-008](../features/F15.md#f15-008)、[F17-046](../features/F17.md#f17-046)、[F18-015](../features/F18.md#f18-015)、[F18-031](../features/F18.md#f18-031)、[F18-080](../features/F18.md#f18-080)、[F18-100](../features/F18.md#f18-100)、[F19-002](../features/F19.md#f19-002)、[F19-016](../features/F19.md#f19-016)、[F19-018](../features/F19.md#f19-018)、[F19-029](../features/F19.md#f19-029)、[F19-030](../features/F19.md#f19-030)、[F19-031](../features/F19.md#f19-031)、[F19-032](../features/F19.md#f19-032)、[F23-045](../features/F23.md#f23-045)、[F23-054](../features/F23.md#f23-054)
- **补充声明**　[F18-113](../features/F18.md#f18-113)
- 直接绑定 588（[W08-029](../interactions/W08.md#w08-029)）　·　上游依赖 655（[W07-140](../interactions/W07-02.md#w07-140)）
- 已接入　·　[主线处理器](#routes-081) `install_control_routes.control`　·　Rust 显式部分，声明缺项为 `serialMessages`、`quotaRecovery`。
- [主线增量](verification.md#int-055)　`909da767` · `frontend/src/adapters/apiV2.ts:652-665` · `backend/codex_rc/server/controls.py:579-618,434-439` · `backend/codex_rc/server/operation_execution.py:92-109` · `backend/codex_rc/sessions.py:255-315` · `backend/codex_rc/domain.py:63-76,808-901,1029-1040,783-790` · `backend/codex_rc/usage.py:30-42,493-547` · `backend/codex_rc/server/project_files.py:89-121`
- [工程上传的读取复核](verification.md#int-054-preflight)　目录版本随控制快照签发。选件依赖已有快照，发送前另发控制读取。签发、核对和选件期间的普通刷新分开验收。Rust 栏保留原快照，当前适配要求见[主线交接](../../progress/integration-fixes.md)。

<a id="h087"></a>

#### H087　`GET /api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics`

在当前代次和原生账号下只读诊断，以 thread/list、thread/read 和 thread/loaded/list 核对本体、派生、侧聊及分叉，列出可一并确认的侧聊和阻止原因。详情至多 50 项，引用数未知时隐藏明细。

- **业务归属**　[F10-016](../features/F10.md#f10-016)、[F10-017](../features/F10.md#f10-017)、[F10-018](../features/F10.md#f10-018)、[F10-019](../features/F10.md#f10-019)
- 直接绑定 6（[W10-104](../interactions/W10-02.md#w10-104)）　·　上游依赖 27（[W10-108](../interactions/W10-02.md#w10-108)）
- 已接入　·　[主线处理器](#routes-081) `install_control_routes.delete_diagnostics`　·　Rust 占位响应。

<a id="h088"></a>

#### H088　`GET /api/v2/targets/{target_id}/threads/{thread_id}/details`

仅 section=goal 或未指定 section 主动核对目标。plan 只取阶段和关联方案。已接入时可经 thread/list、thread/goal/get 取子智能体、目标和采纳方案，目标附件仅凭匹配的已确认回执经 fs/readFile 核验展开，再次核对目标并显示复核时的计数。实时工作计划不足时查同账号缓存及加密 thread_plans，缺失或附件不可用单列。同目标修订、时间不倒退且两项计数均不回退、有一项增加时用同次原生通知的 tokensUsed 和 timeUsedSeconds，不拼接最大值或估算。

- **业务归属**　[F18-001](../features/F18.md#f18-001)、[F18-002](../features/F18.md#f18-002)、[F18-003](../features/F18.md#f18-003)、[F18-004](../features/F18.md#f18-004)、[F18-005](../features/F18.md#f18-005)、[F18-006](../features/F18.md#f18-006)、[F18-012](../features/F18.md#f18-012)、[F18-014](../features/F18.md#f18-014)、[F18-015](../features/F18.md#f18-015)、[F18-018](../features/F18.md#f18-018)、[F18-020](../features/F18.md#f18-020)、[F18-021](../features/F18.md#f18-021)、[F18-022](../features/F18.md#f18-022)、[F18-024](../features/F18.md#f18-024)、[F18-025](../features/F18.md#f18-025)、[F18-026](../features/F18.md#f18-026)、[F18-027](../features/F18.md#f18-027)、[F18-039](../features/F18.md#f18-039)、[F18-042](../features/F18.md#f18-042)、[F18-045](../features/F18.md#f18-045)、[F18-046](../features/F18.md#f18-046)、[F18-047](../features/F18.md#f18-047)、[F18-084](../features/F18.md#f18-084)、[F18-090](../features/F18.md#f18-090)、[F18-093](../features/F18.md#f18-093)、[F18-095](../features/F18.md#f18-095)、[F18-096](../features/F18.md#f18-096)、[F18-097](../features/F18.md#f18-097)、[F19-017](../features/F19.md#f19-017)、[F19-032](../features/F19.md#f19-032)
- 直接绑定 134（[W12-042](../interactions/W12.md#w12-042)）　·　上游依赖 417（[W12-045](../interactions/W12.md#w12-045)）
- 已接入　·　[主线处理器](#routes-081) `install_catalog_routes.details`　·　Rust 显式部分，声明缺项为 `archived`、`section`、`children`、`goal`、`plan`、`planConfirmedAt`、`lastPlan`、`lastPlanConfirmedAt`、`planIssue`、`thread.planReportId`、`proposal`、`proposalPending`、`adoptedProposal`。

<a id="h089"></a>

#### H089　`PATCH /api/v2/targets/{target_id}/threads/{thread_id}/goal`

复查接入、模式、方案和目标修订，以 thread/goal/get 核对后调用 thread/goal/set 或 thread/goal/clear。长目标按能力和确认处理附件，使用 fs/getMetadata、fs/createUniqueDirectory、fs/readDirectory、fs/writeFile、fs/readFile。仅 creationMode=start 且本次派发已确认时，未观测自行开工且复查通过可另立内部消息操作号，最多一次 turn/start，分别报告开工和目标回执。浏览器不再发 [H096](#h096)。重新制定只接受 change=edit、布尔 replaceIfIdle=true 及 expectedRevision、expectedUpdatedAt。锁内核实 thread/read、thread/turns/list、thread/queue/list 与活动目标，阻止在途消息、Plan、状态变化或未清队列。只编辑目标，回执不匹配时待核对。

- **业务归属**　[F18-028](../features/F18.md#f18-028)、[F18-029](../features/F18.md#f18-029)、[F18-030](../features/F18.md#f18-030)、[F18-031](../features/F18.md#f18-031)、[F18-032](../features/F18.md#f18-032)、[F18-033](../features/F18.md#f18-033)、[F18-034](../features/F18.md#f18-034)、[F18-035](../features/F18.md#f18-035)、[F18-036](../features/F18.md#f18-036)、[F18-037](../features/F18.md#f18-037)、[F18-038](../features/F18.md#f18-038)、[F18-039](../features/F18.md#f18-039)、[F18-040](../features/F18.md#f18-040)、[F18-041](../features/F18.md#f18-041)、[F18-044](../features/F18.md#f18-044)、[F18-046](../features/F18.md#f18-046)、[F18-047](../features/F18.md#f18-047)、[F18-048](../features/F18.md#f18-048)、[F18-049](../features/F18.md#f18-049)、[F18-050](../features/F18.md#f18-050)、[F18-051](../features/F18.md#f18-051)、[F18-052](../features/F18.md#f18-052)、[F18-059](../features/F18.md#f18-059)、[F18-100](../features/F18.md#f18-100)、[F18-101](../features/F18.md#f18-101)、[F18-102](../features/F18.md#f18-102)、[F18-103](../features/F18.md#f18-103)、[F18-104](../features/F18.md#f18-104)、[F18-105](../features/F18.md#f18-105)、[F18-106](../features/F18.md#f18-106)、[F18-107](../features/F18.md#f18-107)、[F18-108](../features/F18.md#f18-108)
- 直接绑定 32（[W19-257](../interactions/W19-03.md#w19-257)）　·　上游依赖 16（[W17-015](../interactions/W17.md#w17-015)）
- 已接入　·　[主线处理器](#routes-081) `install_control_routes.goal`　·　Rust 明确拒绝。

<a id="h090"></a>

#### H090　`POST /api/v2/targets/{target_id}/threads/{thread_id}/history-search`

在单个授权普通或归档会话中按文本或全部关键词查 thread/items/list，每次限 8 秒、两批共至多 20 项，单项仅查前 10 万字符并计部分扫描。续查游标绑定代次、会话和查询，15 分钟有效，最多 100 页，Web 再经 [H070](#h070) 核对代次。

- **业务归属**　[F09-034](../features/F09.md#f09-034)、[F16-027](../features/F16.md#f16-027)、[F16-028](../features/F16.md#f16-028)、[F16-029](../features/F16.md#f16-029)、[F16-030](../features/F16.md#f16-030)、[F16-031](../features/F16.md#f16-031)、[F16-032](../features/F16.md#f16-032)
- 直接绑定 17（[W09-034](../interactions/W09.md#w09-034)）　·　上游依赖 32（[W08-077](../interactions/W08.md#w08-077)）
- 已接入　·　[主线处理器](#routes-081) `install_catalog_routes.history_search`　·　Rust 占位响应。

<a id="h091"></a>

#### H091　`GET /api/v2/targets/{target_id}/threads/{thread_id}/interactions`

[53cfda7d · INT-069](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

[ddd77427 · INT-069](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

以当前账号 thread/list 核对非归档目标，未接入时按需 thread/read，只为已接入且已核验会话投影实际审批或提问，缺失的审批上下文只用 thread/items/read 补原项目。把设备、代次、轮次、请求与显示内容绑定到回答修订，异步题另签关闭修订，状态存疑时不签发。当前账号目录仍有该项，但原生元数据错位、待答未核验或补读审批上下文时同一接入遭扫描隔离，返回 503 TARGET_READ_UNAVAILABLE。已证实不存在返回 404，补读中原接入确实脱离保留 409。仅 H070 索引不完整可保留禁用的已核实内容。H091 503 立即撤下旧题和操作，取消未发的排队答复，允许重新核验。仅匹配当前修订的完整详情可恢复作答。

- **业务归属**　[F15-002](../features/F15.md#f15-002)、[F15-006](../features/F15.md#f15-006)、[F15-008](../features/F15.md#f15-008)、[F15-009](../features/F15.md#f15-009)、[F15-010](../features/F15.md#f15-010)、[F15-011](../features/F15.md#f15-011)、[F15-017](../features/F15.md#f15-017)、[F15-022](../features/F15.md#f15-022)、[F15-023](../features/F15.md#f15-023)、[F15-024](../features/F15.md#f15-024)、[F15-025](../features/F15.md#f15-025)、[F15-026](../features/F15.md#f15-026)、[F15-027](../features/F15.md#f15-027)、[F15-028](../features/F15.md#f15-028)、[F15-029](../features/F15.md#f15-029)、[F15-030](../features/F15.md#f15-030)、[F15-031](../features/F15.md#f15-031)、[F15-032](../features/F15.md#f15-032)、[F15-033](../features/F15.md#f15-033)、[F15-035](../features/F15.md#f15-035)、[F15-036](../features/F15.md#f15-036)、[F15-038](../features/F15.md#f15-038)、[F15-042](../features/F15.md#f15-042)、[F15-043](../features/F15.md#f15-043)、[F15-048](../features/F15.md#f15-048)、[F15-049](../features/F15.md#f15-049)、[F15-050](../features/F15.md#f15-050)、[F15-055](../features/F15.md#f15-055)、[F15-056](../features/F15.md#f15-056)、[F15-057](../features/F15.md#f15-057)、[F15-062](../features/F15.md#f15-062)、[F15-064](../features/F15.md#f15-064)、[F15-066](../features/F15.md#f15-066)、[F15-070](../features/F15.md#f15-070)
- 直接绑定 405（[W10-234](../interactions/W10-03.md#w10-234)）　·　上游依赖 671（[W07-406](../interactions/W07-05.md#w07-406)）
- 已接入　·　[主线处理器](#routes-081) `install_control_routes.interactions`　·　Rust 显式部分，声明缺项为 `dismissVersion`、`approvalSource`。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-092"></a>

### 答复、消息、模型与计划应用

<a id="h092"></a>

#### H092　`POST /api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses`

[53cfda7d · INT-069](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

[ddd77427 · INT-069](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

审批、回答或关闭三选一，发送前复查请求键、修订和子代理归属。审批、MCP 与阻塞问题按原请求 rpc.respond 后等确认，文件与网络授权限本轮。异步答案走 turn/start 或 turn/steer，逐题关闭只记 RC 的 thread_dismissals 标记，无稳定账号时限本代内存。已提交或过期不重发，仅 SQLITE_BUSY 且尚未认领时先后延迟 25、50 毫秒复核原题与权限。认领后失败不重放。详情无法重新核验时不得用旧修订作答。已派发响应的操作按原操作号核对，不能当作详情查询重放。仅 H070 索引不完整可保留禁用的已核实内容。H091 503 立即撤下旧题和操作，取消未发的排队答复，允许重新核验。仅匹配当前修订的完整详情可恢复作答。

- **业务归属**　[F15-022](../features/F15.md#f15-022)、[F15-023](../features/F15.md#f15-023)、[F15-024](../features/F15.md#f15-024)、[F15-026](../features/F15.md#f15-026)、[F15-029](../features/F15.md#f15-029)、[F15-030](../features/F15.md#f15-030)、[F15-031](../features/F15.md#f15-031)、[F15-034](../features/F15.md#f15-034)、[F15-036](../features/F15.md#f15-036)、[F15-037](../features/F15.md#f15-037)、[F15-038](../features/F15.md#f15-038)、[F15-039](../features/F15.md#f15-039)、[F15-042](../features/F15.md#f15-042)、[F15-043](../features/F15.md#f15-043)、[F15-044](../features/F15.md#f15-044)、[F15-045](../features/F15.md#f15-045)、[F15-046](../features/F15.md#f15-046)、[F15-047](../features/F15.md#f15-047)、[F15-052](../features/F15.md#f15-052)、[F15-053](../features/F15.md#f15-053)、[F15-056](../features/F15.md#f15-056)、[F15-057](../features/F15.md#f15-057)、[F15-058](../features/F15.md#f15-058)、[F15-059](../features/F15.md#f15-059)、[F15-060](../features/F15.md#f15-060)、[F15-065](../features/F15.md#f15-065)
- 直接绑定 320（[W18-071](../interactions/W18.md#w18-071)）　·　上游依赖 15（[W18-298](../interactions/W18-03.md#w18-298)）
- 已接入　·　[主线处理器](#routes-092) `install_control_routes.answer`　·　Rust 显式部分，声明缺项为 `dismiss`。

<a id="h093"></a>

#### H093　`POST /api/v2/targets/{target_id}/threads/{thread_id}/interrupt`

按当前账号核验非归档会话，用 thread/read 确认任务仍在运行。在会话锁内和发送前复核授权、代次、接入和原轮次，状态变化或交互待核验时拒绝，否则调用 turn/interrupt。

- **业务归属**　[F12-010](../features/F12.md#f12-010)
- 直接绑定 6（[W17-206](../interactions/W17-03.md#w17-206)）　·　上游依赖 1（[W16-234](../interactions/W16-03.md#w16-234)）
- 已接入　·　[主线处理器](#routes-092) `install_control_routes.interrupt`　·　Rust 明确拒绝。

<a id="h094"></a>

#### H094　`GET /api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}`

按授权会话、轮次和项目 ID 用 thread/items/read 取正文或输出，每段最多 30000 字符。图片预览仅允许用户消息且偏移为零，实时记录尚未落盘时有限重查，无法解析的图片保留空位。Web 经 [H070](#h070) 复核代次。图片仅交给声明的 PNG、JPEG 或 WebP 解码器，并核验实际格式及尺寸。

- **业务归属**　[F13-024](../features/F13.md#f13-024)、[F13-025](../features/F13.md#f13-025)、[F13-026](../features/F13.md#f13-026)、[F13-027](../features/F13.md#f13-027)、[F13-029](../features/F13.md#f13-029)、[F16-035](../features/F16.md#f16-035)、[F17-024](../features/F17.md#f17-024)、[F17-025](../features/F17.md#f17-025)、[F17-037](../features/F17.md#f17-037)、[F17-039](../features/F17.md#f17-039)、[F17-040](../features/F17.md#f17-040)
- 直接绑定 44（[W12-029](../interactions/W12.md#w12-029)）　·　上游依赖 139（[W12-002](../interactions/W12.md#w12-002)）
- 已接入　·　[主线处理器](#routes-092) `install_catalog_routes.item`　·　Rust 明确拒绝。

<a id="h095"></a>

#### H095　`GET /api/v2/targets/{target_id}/threads/{thread_id}/message-time`

当前授权普通或归档会话，优先实时摘要，缺失时倒序查至多三批 thread/items/list 获取最近输入及消息时间。无结果可以为空，不以普通更新时间替代，不接入历史。

- **业务归属**　[F09-041](../features/F09.md#f09-041)、[F16-021](../features/F16.md#f16-021)、[F16-022](../features/F16.md#f16-022)
- 直接绑定 9（[W08-101](../interactions/W08-02.md#w08-101)）　·　上游依赖 14（[W08-095](../interactions/W08.md#w08-095)）
- 已接入　·　[主线处理器](#routes-092) `install_catalog_routes.message_time`　·　Rust 显式部分，声明缺项为 `archived`。

<a id="h096"></a>

#### H096　`POST /api/v2/targets/{target_id}/threads/{thread_id}/messages`

核验消息、输入版本及当前账号的非归档 thread/list，本代新建项可用 thread/read 补验。图片按提供方用缓存或原生 model/list 核实输入能力，派发前再查模型和轮次。followCurrent 开启时同一工作区、用户、目标、代次与会话至多 4 条在途，等锁限 10 秒，只跟随可核实的前序发送。systemError 有前轮时先用 thread/turns/list 核对边界。按 thread/read 和预期轮次，运行中用 turn/steer，允许新轮次时用 turn/start。状态冲突或有未核对操作时拒绝。图片仅交给声明的 PNG、JPEG 或 WebP 解码器，并核验实际格式及尺寸。

- **业务归属**　[F01-040](../features/F01.md#f01-040)、[F01-041](../features/F01.md#f01-041)、[F01-042](../features/F01.md#f01-042)、[F01-043](../features/F01.md#f01-043)、[F01-044](../features/F01.md#f01-044)、[F12-001](../features/F12.md#f12-001)、[F12-002](../features/F12.md#f12-002)、[F12-003](../features/F12.md#f12-003)、[F12-004](../features/F12.md#f12-004)、[F12-005](../features/F12.md#f12-005)、[F12-006](../features/F12.md#f12-006)、[F12-009](../features/F12.md#f12-009)、[F12-011](../features/F12.md#f12-011)、[F12-014](../features/F12.md#f12-014)、[F12-015](../features/F12.md#f12-015)、[F12-016](../features/F12.md#f12-016)、[F12-017](../features/F12.md#f12-017)、[F12-018](../features/F12.md#f12-018)、[F12-019](../features/F12.md#f12-019)、[F12-021](../features/F12.md#f12-021)、[F12-022](../features/F12.md#f12-022)、[F12-030](../features/F12.md#f12-030)、[F13-009](../features/F13.md#f13-009)、[F13-017](../features/F13.md#f13-017)、[F13-018](../features/F13.md#f13-018)、[F13-019](../features/F13.md#f13-019)、[F13-020](../features/F13.md#f13-020)、[F13-021](../features/F13.md#f13-021)、[F13-022](../features/F13.md#f13-022)、[F13-029](../features/F13.md#f13-029)、[F18-060](../features/F18.md#f18-060)、[F18-061](../features/F18.md#f18-061)、[F18-112](../features/F18.md#f18-112)、[F18-113](../features/F18.md#f18-113)
- 直接绑定 53（[W15-149](../interactions/W15-02.md#w15-149)）　·　上游依赖 55（[W12-239](../interactions/W12-03.md#w12-239)）
- 已接入　·　[主线处理器](#routes-092) `install_control_routes.message`　·　Rust 显式部分，声明缺项为 `files`、`images`、`followCurrent`。

<a id="h097"></a>

#### H097　`GET /api/v2/targets/{target_id}/threads/{thread_id}/models`

从授权会话元数据取提供方查询 model/list，每页 100 项，过滤隐藏项并返回推理、服务层级和输入能力，分提供方缓存 120 秒。重复游标或已达 500 个可见项仍需续页时报错，Web 经 [H070](#h070) 复核代次。过滤隐藏项和 model 缺失、非字符串、空串或纯空白的项。有效标识的展示名为空时显示标识。

- **业务归属**　[F19-003](../features/F19.md#f19-003)、[F19-006](../features/F19.md#f19-006)、[F19-007](../features/F19.md#f19-007)、[F19-008](../features/F19.md#f19-008)
- 直接绑定 19（[W20-030](../interactions/W20.md#w20-030)）　·　上游依赖 58（[W12-199](../interactions/W12-02.md#w12-199)）
- 已接入　·　[主线处理器](#routes-092) `install_catalog_routes.models`　·　Rust 占位响应。

<a id="h098"></a>

#### H098　`GET /api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles`

仅已接入会话，用 thread/read 核对工作目录，按该目录分页 permissionProfile/list，保留当前及允许状态。方法不支持、游标重复或超过五页时拒绝，Web 经 [H070](#h070) 复核代次。

- **业务归属**　[F19-003](../features/F19.md#f19-003)、[F19-013](../features/F19.md#f19-013)、[F19-014](../features/F19.md#f19-014)
- 直接绑定 19（[W20-030](../interactions/W20.md#w20-030)）　·　上游依赖 26（[W12-199](../interactions/W12-02.md#w12-199)）
- 已接入　·　[主线处理器](#routes-092) `install_catalog_routes.profiles`　·　Rust 占位响应。

<a id="h099"></a>

#### H099　`GET /api/v2/targets/{target_id}/threads/{thread_id}/plan-release`

按所有者、账号和代次核验原会话，组合 thread/list、thread/read、thread/goal/get、thread/queue/list、config/read 与未核对操作，区分忙、待交互、目标阻塞、未保存、等待卸载或不可用，仅就绪签发修订。浏览器以当前会话修订打开模态确认，预检期间条件变化则撤销并说明未提交。

- **业务归属**　[F18-070](../features/F18.md#f18-070)、[F18-071](../features/F18.md#f18-071)、[F18-072](../features/F18.md#f18-072)、[F18-075](../features/F18.md#f18-075)
- 直接绑定 11（[W19-435](../interactions/W19-05.md#w19-435)）　·　上游依赖 18（[W19-446](../interactions/W19-05.md#w19-446)）
- 已接入　·　[主线处理器](#routes-092) `install_control_routes.plan_release`　·　Rust 占位响应。

<a id="h100"></a>

#### H100　`POST /api/v2/targets/{target_id}/threads/{thread_id}/plan-release`

明确确认后重做 [H099](#h099) 检查并复核修订，用 thread/unsubscribe 只释放 RC 订阅。原生明确不支持则撤回等待标记，卸载后须手动恢复。约 75 秒仍加载或提前发生活动、子代理待审批时扫描恢复监控。

- **业务归属**　[F18-069](../features/F18.md#f18-069)、[F18-071](../features/F18.md#f18-071)、[F18-072](../features/F18.md#f18-072)、[F18-073](../features/F18.md#f18-073)、[F18-074](../features/F18.md#f18-074)、[F18-075](../features/F18.md#f18-075)
- 直接绑定 4（[W19-452](../interactions/W19-05.md#w19-452)）　·　上游依赖 2（[W19-455](../interactions/W19-05.md#w19-455)）
- 已接入　·　[主线处理器](#routes-092) `install_control_routes.release_subscription`　·　Rust 明确拒绝。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-101"></a>

### 文件、阅读、会话设置与历史

<a id="h101"></a>

#### H101　`POST /api/v2/targets/{target_id}/threads/{thread_id}/project-files`

[53cfda7d · INT-070](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

[ddd77427 · INT-070](../reports/verification.md#main-023-api)　主线专项，原证据限原断言。

逐件核对获授权的设备、目标、账号、连接代次、已接入会话和选件时 H086 的目录版本。X-RC-Project-Directory-Version 缺失、格式错误或重复返回 422，目录版本失配返回 409。每目标同时一份，全局四份。核实原生非归档目录，按名和大小检查后经已认证 SFTP 在原目录独占写临时文件，发布前复查并以不覆盖方式改名。201 的文件名、字节数、目录版本须全部匹配。失败停队并尽力清理自有临时文件。授权复核发现设备或目标失权返回 403，保留 SSH 目录权限不足的独立提示。结果未确认的传输失败仍须核实目录，均不得自动重发。浏览器按当前失败原因停止后续件，重新选择后逐件重新检查目录与版本。

- **业务归属**　[F01-045](../features/F01.md#f01-045)、[F11-023](../features/F11.md#f11-023)、[F11-024](../features/F11.md#f11-024)、[F11-027](../features/F11.md#f11-027)、[F11-028](../features/F11.md#f11-028)、[F11-029](../features/F11.md#f11-029)、[F11-030](../features/F11.md#f11-030)、[F11-031](../features/F11.md#f11-031)、[F11-032](../features/F11.md#f11-032)、[F11-033](../features/F11.md#f11-033)、[F11-034](../features/F11.md#f11-034)、[F11-035](../features/F11.md#f11-035)
- 直接绑定 26（[W16-162](../interactions/W16-02.md#w16-162)）　·　上游依赖 23（[W16-038](../interactions/W16.md#w16-038)）
- 已接入　·　[主线处理器](#routes-101) `install_project_file_routes.upload_project_file`　·　Rust 明确拒绝。
- [主线增量](verification.md#int-055)　`909da767` · `frontend/src/adapters/apiV2.ts:674-697` · `frontend/src/api.ts:324-389` · `backend/codex_rc/server/web.py:150-186` · `backend/codex_rc/server/project_files.py:52-134,137-194,221-296` · `backend/codex_rc/server/ssh_connector.py:425-429` · `backend/codex_rc/server/sftp_paths.py:14-27` · `backend/codex_rc/lifecycle.py:94-119`

<a id="h102"></a>

#### H102　`GET /api/v2/targets/{target_id}/threads/{thread_id}/reading`

仅在账号范围、代次和会话授权匹配时读取个人 reading 表的阅读标记和修订，未核验会话用 thread/list 复查，普通与归档分开。关闭同步或会话删除时拒绝，首次无标记为修订零。

- **业务归属**　[F16-036](../features/F16.md#f16-036)、[F16-039](../features/F16.md#f16-039)、[F16-040](../features/F16.md#f16-040)、[F16-041](../features/F16.md#f16-041)、[F16-042](../features/F16.md#f16-042)、[F16-045](../features/F16.md#f16-045)
- 直接绑定 39（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 8（[W12-082](../interactions/W12.md#w12-082)）
- 已接入　·　[主线处理器](#routes-101) `install_preference_routes.get_reading`　·　Rust 显式部分，声明缺项为 `archived`。

<a id="h103"></a>

#### H103　`PATCH /api/v2/targets/{target_id}/threads/{thread_id}/reading`

按 [H102](#h102) 相同权限校验，按版本写入或清除个人 reading 中的阅读进度，普通与归档分离，空标记重复清除不增修订。冲突返回 READING_POSITION_CHANGED，只有更新的滚动操作才可重取版本后继续。

- **业务归属**　[F16-037](../features/F16.md#f16-037)、[F16-038](../features/F16.md#f16-038)、[F16-039](../features/F16.md#f16-039)、[F16-040](../features/F16.md#f16-040)、[F16-041](../features/F16.md#f16-041)、[F16-042](../features/F16.md#f16-042)
- 直接绑定 25（[W03-087](../interactions/W03.md#w03-087)）　·　上游依赖 1（[W12-225](../interactions/W12-03.md#w12-225)）
- 已接入　·　[主线处理器](#routes-101) `install_preference_routes.save_reading`　·　Rust 显式部分，声明缺项为 `archived`。

<a id="h104"></a>

#### H104　`POST /api/v2/targets/{target_id}/threads/{thread_id}/rename`

按当前账号和归档参数核实会话，名称去首尾空白后限 1 至 120 字符，经 thread/name/set 修改。创建后命名单独核对，连接变化记结果未知，收到更新事件后不以旧结果覆盖。

- **业务归属**　[F10-004](../features/F10.md#f10-004)、[F10-012](../features/F10.md#f10-012)
- 直接绑定 8（[W10-032](../interactions/W10.md#w10-032)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-101) `install_control_routes.rename`　·　Rust 明确拒绝。

<a id="h105"></a>

#### H105　`POST /api/v2/targets/{target_id}/threads/{thread_id}/resume`

手动恢复按允许列表和当前账号非归档 thread/list 核实，卸载中或待核验时拒绝。已接入复用，否则经 thread/resume 保留原 threadId 并装载近期记录，不开新轮次或覆盖执行策略，失败清理本次未接入的新状态。重新接入清空旧目标计数，按到达顺序回放接入期间的 thread/goal/updated 与 thread/goal/cleared。

- **业务归属**　[F10-006](../features/F10.md#f10-006)、[F10-007](../features/F10.md#f10-007)、[F10-008](../features/F10.md#f10-008)
- 直接绑定 7（[W10-043](../interactions/W10.md#w10-043)）　·　上游依赖 1（[W10-045](../interactions/W10.md#w10-045)）
- 已接入　·　[主线处理器](#routes-101) `install_control_routes.resume`　·　Rust 注册。

<a id="h106"></a>

#### H106　`GET /api/v2/targets/{target_id}/threads/{thread_id}/settings`

单独读取授权普通或归档会话设置的接口，工作台通过 [H086](#h086) 控制摘要及模型、额度等投影取值。

- **业务归属**　[F19-001](../features/F19.md#f19-001)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-101) `install_catalog_routes.read_settings`　·　Rust 占位响应。

<a id="h107"></a>

#### H107　`PATCH /api/v2/targets/{target_id}/threads/{thread_id}/settings`

按授权会话和当前代次调用 thread/settings/update。模型、推理及 Fast 服务档位对照可用目录，命名权限单独核验允许项和就绪状态，协作模式另查空闲、目标、模式及方案修订并等待通知，未确认时结果待核对。

- **业务归属**　[F10-005](../features/F10.md#f10-005)、[F18-055](../features/F18.md#f18-055)、[F18-056](../features/F18.md#f18-056)、[F18-057](../features/F18.md#f18-057)、[F18-058](../features/F18.md#f18-058)、[F18-081](../features/F18.md#f18-081)、[F19-009](../features/F19.md#f19-009)、[F19-010](../features/F19.md#f19-010)、[F19-011](../features/F19.md#f19-011)、[F19-012](../features/F19.md#f19-012)、[F19-015](../features/F19.md#f19-015)
- 直接绑定 47（[W10-035](../interactions/W10.md#w10-035)）　·　上游依赖 8（[W17-015](../interactions/W17.md#w17-015)）
- 已接入　·　[主线处理器](#routes-101) `install_control_routes.settings`　·　Rust 明确拒绝。

<a id="h108"></a>

#### H108　`GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript`

授权普通或归档会话的游标按用户、工作区、目标、代次和会话隔离。首查最新轮，续页按进度读原轮或至多两轮旧记录，thread/turns/list 与 thread/items/list 受预算限制。计划按回复展示，合并失败提示及原时间，延期取图和大输出，游标停滞拒绝，独立于实时订阅。

- **业务归属**　[F04-014](../features/F04.md#f04-014)、[F14-031](../features/F14.md#f14-031)、[F14-032](../features/F14.md#f14-032)、[F16-001](../features/F16.md#f16-001)、[F16-002](../features/F16.md#f16-002)、[F16-003](../features/F16.md#f16-003)、[F16-004](../features/F16.md#f16-004)、[F16-010](../features/F16.md#f16-010)、[F16-011](../features/F16.md#f16-011)、[F16-012](../features/F16.md#f16-012)、[F16-013](../features/F16.md#f16-013)、[F16-014](../features/F16.md#f16-014)、[F16-015](../features/F16.md#f16-015)、[F16-016](../features/F16.md#f16-016)、[F16-017](../features/F16.md#f16-017)、[F16-018](../features/F16.md#f16-018)、[F16-019](../features/F16.md#f16-019)、[F16-020](../features/F16.md#f16-020)、[F16-048](../features/F16.md#f16-048)、[F16-053](../features/F16.md#f16-053)、[F16-054](../features/F16.md#f16-054)、[F16-056](../features/F16.md#f16-056)、[F16-060](../features/F16.md#f16-060)、[F17-020](../features/F17.md#f17-020)、[F17-021](../features/F17.md#f17-021)、[F17-022](../features/F17.md#f17-022)、[F17-023](../features/F17.md#f17-023)、[F17-044](../features/F17.md#f17-044)、[F17-048](../features/F17.md#f17-048)、[F17-049](../features/F17.md#f17-049)、[F18-021](../features/F18.md#f18-021)、[F19-017](../features/F19.md#f19-017)、[F21-047](../features/F21.md#f21-047)、[F23-053](../features/F23.md#f23-053)、[F23-054](../features/F23.md#f23-054)
- 直接绑定 99（[W07-074](../interactions/W07.md#w07-074)）　·　上游依赖 284（[W06-057](../interactions/W06.md#w06-057)）
- 已接入　·　[主线处理器](#routes-101) `install_catalog_routes.transcript`　·　Rust 显式部分，声明缺项为 `archived`。

<a id="h109"></a>

#### H109　`GET /api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity`

按授权会话、归档范围和轮次懒加载 thread/items/list，仅取命令、文件变更及 MCP 调用，携带输出并合并实时缓存。每页默认 30 项，上限 50，游标或轮次不符拒绝，Web 经 [H070](#h070) 复核代次。

- **业务归属**　[F17-023](../features/F17.md#f17-023)、[F17-031](../features/F17.md#f17-031)、[F17-032](../features/F17.md#f17-032)、[F17-033](../features/F17.md#f17-033)、[F17-034](../features/F17.md#f17-034)、[F17-035](../features/F17.md#f17-035)、[F17-036](../features/F17.md#f17-036)、[F17-037](../features/F17.md#f17-037)、[F17-038](../features/F17.md#f17-038)、[F17-051](../features/F17.md#f17-051)
- 直接绑定 35（[W12-053](../interactions/W12.md#w12-053)）　·　上游依赖 99（[W12-162](../interactions/W12-02.md#w12-162)）
- 已接入　·　[主线处理器](#routes-101) `install_catalog_routes.activity`　·　Rust 明确拒绝。

<a id="h110"></a>

#### H110　`POST /api/v2/targets/{target_id}/threads/{thread_id}/unarchive`

单条恢复归档用当前账号的归档 thread/list 复核授权，调用 thread/unarchive，不自动恢复订阅或启动轮次。代次变化须核对结果，批量入口走 [H053](#h053)。

- **业务归属**　[F10-014](../features/F10.md#f10-014)
- 直接绑定 4（[W10-086](../interactions/W10.md#w10-086)）　·　上游依赖 0
- 已接入　·　[主线处理器](#routes-101) `install_control_routes.unarchive`　·　Rust 明确拒绝。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="http-111"></a>

### 聚合目录、工作区与跨目标排序

<a id="h111"></a>

#### H111　`GET /api/v2/threads`

仅后端聚合可管理且在线目标的会话目录，当前工作台按目标并行加载。

- **业务归属**　[F04-014](../features/F04.md#f04-014)、[F09-017](../features/F09.md#f09-017)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-111) `install_catalog_routes.all_threads`　·　Rust 明确拒绝。

<a id="h112"></a>

#### H112　`GET /api/v2/workspaces`

仅后端列出当前账号自己的工作区，工作台使用登录身份中的工作区。

- **业务归属**　[F04-003](../features/F04.md#f04-003)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-111) `create_app.workspaces`　·　Rust 明确拒绝。

<a id="h113"></a>

#### H113　`GET /api/v2/workspaces/{workspace_id}/members`

仅后端返回当前工作区的本人所有者条目，工作区不匹配返回 404，Web 用户管理走独立管理员接口。

- **业务归属**　[F04-004](../features/F04.md#f04-004)
- 直接绑定 0　·　上游依赖 0
- 无页面调用　·　[主线处理器](#routes-111) `create_app.members`　·　Rust 明确拒绝。

<a id="h114"></a>

#### H114　`PATCH /api/v2/session-order`

[53cfda7d · INT-049](../reports/verification.md#main-023-web)　主线专项，原证据限原断言。

单次 PATCH 保存同一置顶层的可见次序。1 至 128 个授权目标，合并 2 至 2000 行位置恰为 0 到 N−1。核验每个目标的代次、账号、修订、删除与置顶层，拒绝受限视图。除本代创建且仍核实接入的合规行，按百条用 currentAccountOnly、useStateDbOnly 的非归档 thread/list 重查，未接入历史不恢复。提交前重做 account/read 及必要的 accountSession/list，事务前核实最新身份。本次行分别并入目标内旧顺序与排名集合，两项各限 2000 行。只交换可见排名，新增槽位避开离线和隐藏项，最大 2⁵³−1。兼写各目标旧顺序。单事务全部成功后按请求顺序回传并逐目标通知。个人库 SQLITE_BUSY 仅在未提交时按 50、200 毫秒延后复查，服务限时 20 秒，页面限时 30 秒。排序期间已经看到的回复等待偏好写入完成再按有效修订登记。历史先到与控制先到同样处理，不把空正文或不可见状态视为已读。

- **业务归属**　[F09-069](../features/F09.md#f09-069)、[F09-078](../features/F09.md#f09-078)、[F09-082](../features/F09.md#f09-082)、[F21-020](../features/F21.md#f21-020)、[F21-022](../features/F21.md#f21-022)、[F21-030](../features/F21.md#f21-030)、[F21-031](../features/F21.md#f21-031)、[F21-103](../features/F21.md#f21-103)、[F21-104](../features/F21.md#f21-104)、[F21-110](../features/F21.md#f21-110)、[F21-111](../features/F21.md#f21-111)、[F21-116](../features/F21.md#f21-116)、[F21-117](../features/F21.md#f21-117)、[F21-118](../features/F21.md#f21-118)、[F21-119](../features/F21.md#f21-119)、[F21-120](../features/F21.md#f21-120)、[F21-121](../features/F21.md#f21-121)、[F21-122](../features/F21.md#f21-122)、[F21-123](../features/F21.md#f21-123)、[F21-124](../features/F21.md#f21-124)、[F21-125](../features/F21.md#f21-125)、[F21-126](../features/F21.md#f21-126)、[F21-127](../features/F21.md#f21-127)、[F21-128](../features/F21.md#f21-128)、[F21-129](../features/F21.md#f21-129)、[F21-130](../features/F21.md#f21-130)、[F21-131](../features/F21.md#f21-131)、[F21-132](../features/F21.md#f21-132)、[F21-133](../features/F21.md#f21-133)、[F24-104](../features/F24.md#f24-104)、[F24-107](../features/F24.md#f24-107)
- 直接绑定 38（[W09-106](../interactions/W09-02.md#w09-106)）　·　上游依赖 8（[W09-104](../interactions/W09-02.md#w09-104)）
- 已接入　·　[主线处理器](#routes-111) `install_preference_routes.reorder_sessions`　·　Rust 未注册且未声明占位。原版、当前页面及组合包均复现单目标和跨目标排序 405，见 [OBS-01](gaps.md#obs-01)。

[返回 HTTP 分组](#http) · [路由与实现](#routes)

<a id="websocket"></a>

## WebSocket 消息、控制与传输

[工作台](#events)和[终端](#terminal)使用独立通道。19 条契约类型按帧的发送方向标注。47 条控制或传输记录还包括握手、授权、断开、错误码与二进制数据。双方、客户端处理和服务端处理表示承担检查或清理的一方。相同的握手名称或关闭码按通道分别解析。

[逐条源码及契约位置](../exports/websocket.csv) · [消息与控制数据](../contracts/websocket.jsonl)

<a id="events"></a>

### 工作台事件　`WS /api/v2/events`

10 个操作编号，29 条记录，其中 8 条为契约类型。Rust 路由分类为显式部分。缺失 `transcriptRecoveryV1` 的相应支持及外观 `mutes.changed` 修订通知，后者含勿扰、菜单和计划排序，见 [F14-014](../features/F14.md#f14-014)。

[E00](#e00) · [E01](#e01) · [E02](#e02) · [E03](#e03) · [E04](#e04) · [E05](#e05) · [E06](#e06) · [E07](#e07) · [E08](#e08) · [E09](#e09)

<a id="e00"></a>

#### E00　`工作台接入`

工作台握手 codex-rc-v2 与设备子协议。核验来源、登录、改密状态和容量，重连重新授权。非更新状态握手成功后，按当前所有者的恢复策略和可用保存凭据尝试恢复已验证设备，手动断开仍有效。普通 GET 不触发 SSH 连接。导入连接按 F07-020、F07-021 复核，缺证不发起 SSH。

- **业务归属**　[F14-001](../features/F14.md#f14-001)、[F14-002](../features/F14.md#f14-002)、[F14-004](../features/F14.md#f14-004)、[F14-005](../features/F14.md#f14-005)、[F14-006](../features/F14.md#f14-006)、[F14-007](../features/F14.md#f14-007)、[F14-003](../features/F14.md#f14-003)
- 直接绑定 15（[W06-177](../interactions/W06-02.md#w06-177)）　·　上游依赖 85（[W07-283](../interactions/W07-03.md#w07-283)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `握手` | 控制或传输 · 双方 | 同源路径 /api/v2/events，浏览器按页面选 ws 或 wss，主线配置只接受获准 HTTPS 来源。核对 Cookie、登录状态和强制改密标志，按固定次序带 codex-rc-v2 及匹配设备的 device. 子协议，服务端只选前者。 | [F14-001](../features/F14.md#f14-001) |
| `并发准入` | 控制或传输 · 服务端处理 | 接受握手前检查全局 64、单用户 12、单设备 4 条的并发上限。按所有者和工作区共享监听，不共享会话正文，关闭或取消释放各级计数。 | [F14-002](../features/F14.md#f14-002) |
| `接入恢复` | 控制或传输 · 服务端处理 | 握手成功且不在服务切换中才安排已验证环境的受限恢复，登记仍有效的设备监听供扫描使用，只接入已核验的已加载线程。刷新不会自动恢复未加载历史或重放写操作。 | [F14-004](../features/F14.md#f14-004)、[F14-005](../features/F14.md#f14-005)、[F14-006](../features/F14.md#f14-006) |
| `投递前授权复核` | 控制或传输 · 服务端处理 | 每轮投递先复核登录、账号绑定及改密状态，再过滤在线、同步、仍归属可访问目标。私有订阅额外在读取前核对设备、目标与代次，权限丢失时关闭或排除目标。 | [F14-007](../features/F14.md#f14-007) |
| `客户端帧校验` | 控制或传输 · 客户端处理 | 仅允许 3 类只读文本，长度至多 2048 个字符，严格类型且拒绝额外字段。订阅号和探活序号限正安全整数，二进制、非法 JSON、未知类型和越界数据关闭 1008。JSON Schema 未单列原始帧长度。 | [F14-003](../features/F14.md#f14-003) |

<a id="e01"></a>

#### E01　`transcript.subscribe`

只更新单选范围，空值取消，按能力协商重置流和执行项。

- **业务归属**　[F14-016](../features/F14.md#f14-016)、[F14-017](../features/F14.md#f14-017)、[F14-018](../features/F14.md#f14-018)、[F14-025](../features/F14.md#f14-025)、[F14-026](../features/F14.md#f14-026)
- 直接绑定 38（[W08-071](../interactions/W08.md#w08-071)）　·　上游依赖 71（[W07-034](../interactions/W07.md#w07-034)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `transcript.subscribe` | 契约类型 · 浏览器 → RC | 第一次有效目标映射后才发选择，携带单调增长的 subscription，scope 仅含 target、epoch 和 threadId，各 1 至 512 字符。只保留最新一项，旧号或同号忽略，按已授权已附加状态投影，未加载或临时线程无正文。 | [F14-016](../features/F14.md#f14-016)、[F14-017](../features/F14.md#f14-017) |
| `取消或替换订阅` | 控制或传输 · 客户端处理 | 更新为更大订阅号且 scope 为空即取消，不发送取消确认。目标、活动开关或强制重订变化时清理前序基准，后续选择用新快照，不向旧选择发正文。 | [F14-016](../features/F14.md#f14-016)、[F14-018](../features/F14.md#f14-018) |
| `transcriptRecoveryV1` | 控制或传输 · 双方 | 约定由 targets.changed 先宣告，再在订阅中显式启用。浏览器每次重连清除旧状态，主线服务端始终宣告支持并按非空订阅的布尔值建流。未启用则不要求顺序元数据。 | [F14-025](../features/F14.md#f14-025)、[F14-026](../features/F14.md#f14-026) |

<a id="e02"></a>

#### E02　`workbench.ping`

恢复到前台检测旧连接，保留订阅。

- **业务归属**　[F14-011](../features/F14.md#f14-011)
- 直接绑定 8（[W22-025](../interactions/W22.md#w22-025)）　·　上游依赖 9（[W10-041](../interactions/W10.md#w10-041)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `workbench.ping` | 契约类型 · 浏览器 → RC | 页面回前台、从页面缓存恢复或重新联网时对已打开通道发送递增序号，已有探测则不追加。前端标记核对中，2 秒未获匹配响应或发送异常立即换连接，不更改订阅。 | [F14-011](../features/F14.md#f14-011) |

<a id="e03"></a>

#### E03　`workbench.visibility`

前台心跳抑制本设备自动通知，离开时报告隐藏。

- **业务归属**　[F14-013](../features/F14.md#f14-013)
- 直接绑定 6（[W22-021](../interactions/W22.md#w22-021)）　·　上游依赖 2（[W24-402](../interactions/W24-05.md#w24-402)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `workbench.visibility` | 契约类型 · 浏览器 → RC | 可见标签初次连接即报告并每 20 秒续报，页面隐藏、退出或断开释放本标签记录。任一有效可见租期抑制同设备自动通知，冻结超过 45 秒过期，不改变会话选择。 | [F14-013](../features/F14.md#f14-013) |

<a id="e04"></a>

#### E04　`targets.changed`

用完整版本表替换旧表并识别代次变化。工作台按用户和工作区共享已加载会话扫描。正常等待原生唤醒或至多 5 秒，失败按 1、2、5、10、20 秒退避，超预算降级。最后一个工作台离开时撤下扫描。与手动 [H078](#h078) 共用扫描锁，不定时从页面发起 POST。重新接入清空旧目标计数，按到达顺序回放接入期间的 thread/goal/updated 与 thread/goal/cleared。永久删除确认或 thread/deleted 通知引发按目标和账号清理，移除匹配的旧顺序、排名、已读及置顶并发布偏好修订。归档不做此清理。排序后每个参与目标提高 preferencesRevision，浏览器按需重读 [H073](#h073)。版本表不含排名，也不保证每个目标单独一帧。

- **业务归属**　[F14-008](../features/F14.md#f14-008)、[F14-009](../features/F14.md#f14-009)、[F14-025](../features/F14.md#f14-025)、[F21-133](../features/F21.md#f21-133)、[F14-030](../features/F14.md#f14-030)
- 直接绑定 48（[W07-083](../interactions/W07.md#w07-083)）　·　上游依赖 279（[W06-024](../interactions/W06.md#w06-024)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `targets.changed` | 契约类型 · RC → 浏览器 | 连接建立后即使映射为空也发送，后续变化发送完整在线目标表，含 epoch、revision、catalogRevision、preferencesRevision 和顶层版本 2 及恢复能力。前端替换并删除缺席项，代次变更重核选择，同代次控制变化刷新待交互。排序成功后逐目标推进偏好修订，其他设备按修订重读，帧内不传具体次序。 | [F14-008](../features/F14.md#f14-008)、[F14-009](../features/F14.md#f14-009)、[F14-025](../features/F14.md#f14-025)、[F21-133](../features/F21.md#f21-133) |
| `目标版本兼容读取` | 控制或传输 · 服务端处理 | 契约要求每项具备四个版本字段。主线发送齐全，浏览器容忍省略顶层 schemaVersion 或两种附加修订号，仅接受非空目标和代次、非负整数控制修订。缺版本 2 或能力标记时不启用恢复协议。 | [F14-008](../features/F14.md#f14-008)、[F14-025](../features/F14.md#f14-025)、[F14-030](../features/F14.md#f14-030) |

<a id="e05"></a>

#### E05　`transcript.live`

校验范围、序号、重置原因和增量，处理实时文本、协作模式与执行摘要。

- **业务归属**　[F14-017](../features/F14.md#f14-017)、[F14-018](../features/F14.md#f14-018)、[F14-019](../features/F14.md#f14-019)、[F14-022](../features/F14.md#f14-022)、[F14-020](../features/F14.md#f14-020)、[F14-021](../features/F14.md#f14-021)、[F14-023](../features/F14.md#f14-023)、[F17-022](../features/F17.md#f17-022)、[F14-024](../features/F14.md#f14-024)、[F18-080](../features/F18.md#f18-080)、[F14-025](../features/F14.md#f14-025)、[F14-026](../features/F14.md#f14-026)、[F14-027](../features/F14.md#f14-027)、[F14-028](../features/F14.md#f14-028)、[F14-005](../features/F14.md#f14-005)、[F14-010](../features/F14.md#f14-010)、[F14-029](../features/F14.md#f14-029)
- 直接绑定 88（[W12-070](../interactions/W12.md#w12-070)）　·　上游依赖 281（[W06-057](../interactions/W06.md#w06-057)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `transcript.live` | 契约类型 · RC → 浏览器 | 仅当前订阅发送，版本 2、订阅号、目标、代次、线程、reset 与 turns 缺一不可。首次或状态被替换时重建快照，失去附加状态发空重置。跨目标、代次、线程或订阅的帧丢弃。 | [F14-017](../features/F14.md#f14-017)、[F14-018](../features/F14.md#f14-018)、[F14-019](../features/F14.md#f14-019) |
| `正文窗口` | 控制或传输 · 服务端处理 | 从内存最近两轮逆向取至多 30 个非空聊天项，预留 48 KiB 后预算 208 KiB，单项正文最多 30000 字符。保留活动空轮和失败轮，含时长、实际模型、活动标志及受限重试或失败说明。契约按每轮上限，实际还限制总数。 | [F14-019](../features/F14.md#f14-019)、[F14-022](../features/F14.md#f14-022) |
| `正文差量与替换` | 控制或传输 · 服务端处理 | 用户及助手项按轮次与条目 ID 合并，前缀增长用 delta，修正或新增用 text，顺序不再延续时重置。图片只带行号。契约允许两个字段都为空，实际要求恰有一个字符串，重置禁用 delta，浏览器校验最多 60000 个 UTF-16 单元。 | [F14-020](../features/F14.md#f14-020)、[F14-021](../features/F14.md#f14-021) |
| `activity` | 控制或传输 · 服务端处理 | 订阅显式声明后返回当前活动轮或末轮最近 8 条命令、文件变更或 MCP 活动。契约与前端可接收 plan，主线实际将其映射为助手正文。缺字段保持原投影，空值清空。客户端单条文字及输出各限 6000 个 UTF-16 单元，探索动作至多 6 个，单个文字至多 100 字符。 | [F14-023](../features/F14.md#f14-023)、[F17-022](../features/F17.md#f17-022) |
| `collaboration` | 控制或传输 · 服务端处理 | 已接入线程的初次及后续变更可独立发送模式和 32 位小写十六进制修订，二者各可为空。仅模式变化时 reset 为假且 turns 为空。缺失、空值或非法可选提示不打断正文，前台再次核对控制状态，不据此授权写入。 | [F14-024](../features/F14.md#f14-024)、[F18-080](../features/F18.md#f18-080) |
| `streamId、seq 和 baseSeq` | 控制或传输 · 服务端处理 | 恢复模式每次选择分配独立 32 位十六进制流号，首个重置序号为 1。非重置需要前驱序号，正文或轮次变化使序号加一，只有活动或模式变化保持序号。客户端忽略旧序号和重复正文，丢前驱或换流重订。 | [F14-025](../features/F14.md#f14-025)、[F14-026](../features/F14.md#f14-026) |
| `resetReason` | 控制或传输 · 服务端处理 | 恢复重置省略 baseSeq。首帧 initial，状态重建 reattach，窗口替换 window，前后两组非空消息无共同轮次及条目键则 gap。客户端可接受自足的跳号重置并按缺口处理，顺序不等同历史完整。 | [F14-027](../features/F14.md#f14-027) |
| `无效服务端帧处理` | 控制或传输 · 客户端处理 | 丢弃旧连接、旧选择、不可解析或尚未完成协商的推送。当前选择帧损坏或缺前驱只强制重订一次，等待重置期间忽略普通差量。消费成功且未换订阅后再记录序列位置。 | [F14-028](../features/F14.md#f14-028) |
| `事件合并与投递超时` | 控制或传输 · 服务端处理 | 所有者版本监听有变化后约 100 毫秒合并，最长每 2 秒核对。常规发送设 5 秒超时，慢连接失败计入观测并清理本流，不保证发送专属关闭码。 | [F14-005](../features/F14.md#f14-005)、[F14-010](../features/F14.md#f14-010)、[F14-029](../features/F14.md#f14-029) |

<a id="e06"></a>

#### E06　`workbench.pong`

只接受当前探测序号。

- **业务归属**　[F14-011](../features/F14.md#f14-011)、[F14-033](../features/F14.md#f14-033)
- 直接绑定 6（[W18-830](../interactions/W18-09.md#w18-830)）　·　上游依赖 3（[W15-119](../interactions/W15-02.md#w15-119)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `workbench.pong` | 契约类型 · RC → 浏览器 | 下一轮重新验证设备后仅回传版本 2 和序号，不发原生 RPC。前端只在仍有待确认探测且序号、版本均匹配时清除定时器并恢复响应状态。 | [F14-011](../features/F14.md#f14-011)、[F14-033](../features/F14.md#f14-033) |

<a id="e07"></a>

#### E07　`service.updating`

显示升级状态，1012 单独出现不确认升级。

- **业务归属**　[F14-015](../features/F14.md#f14-015)、[F14-031](../features/F14.md#f14-031)、[F14-012](../features/F14.md#f14-012)
- 直接绑定 5（[W08-110](../interactions/W08-02.md#w08-110)）　·　上游依赖 18（[W12-247](../interactions/W12-03.md#w12-247)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `service.updating` | 契约类型 · RC → 浏览器 | 准备二进制切换时依次发送仅含事件类型与版本 2 的通知、关闭 1012。切换期新握手也通知。前端此时标记更新，按常规重连等待目标快照，不补发写操作。 | [F14-015](../features/F14.md#f14-015)、[F14-031](../features/F14.md#f14-031) |
| `1012` | 控制或传输 · 服务端处理 | 显式更新通知后服务端请求重启关闭。只收到此码时浏览器按重启处理，不能单凭关闭码推定更新成功。 | [F14-012](../features/F14.md#f14-012)、[F14-015](../features/F14.md#f14-015) |

<a id="e08"></a>

#### E08　`mutes.changed`

同一工作区和用户的勿扰、常用操作、全部操作、计划阶段顺序、手机左滑目标或聊天按钮变化时只发修订。修订尚未应用时浏览器等正在保存的请求结束后按需用 [H015](#h015) 重读，不传设置正文或会话编号，不切换目录与正文订阅。

- **业务归属**　[F14-014](../features/F14.md#f14-014)、[F21-091](../features/F21.md#f21-091)、[F21-092](../features/F21.md#f21-092)、[F21-093](../features/F21.md#f21-093)、[F21-139](../features/F21.md#f21-139)、[F21-140](../features/F21.md#f21-140)、[F21-141](../features/F21.md#f21-141)、[F22-025](../features/F22.md#f22-025)
- **补充声明**　[F21-136](../features/F21.md#f21-136)
- 直接绑定 10（[W22-224](../interactions/W22-03.md#w22-224)）　·　上游依赖 22（[W07-280](../interactions/W07-03.md#w07-280)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `mutes.changed` | 契约类型 · RC → 浏览器 | 同一用户和工作区的勿扰、常用操作、全部操作、计划阶段顺序、手机左滑目标或聊天按钮变化时推送外观修订。前端仅接受版本 2 与正安全整数，合并回读，不重建会话订阅。单改布局不使通知失效。 | [F14-014](../features/F14.md#f14-014)、[F21-091](../features/F21.md#f21-091)、[F21-092](../features/F21.md#f21-092)、[F21-093](../features/F21.md#f21-093)、[F21-139](../features/F21.md#f21-139)、[F21-140](../features/F21.md#f21-140)、[F21-141](../features/F21.md#f21-141)、[F22-025](../features/F22.md#f22-025) |

<a id="e09"></a>

#### E09　`断开与恢复`

关闭 1008 表示拒绝，1013 表示容量或限流。升级时先发 service.updating 再用 1012 关闭，仅见该码按重启处理。重新建连不重放写入。客户端离开时从工作台集合移除，仍有同账号页面则保留扫描，最后一页离开才回收。

- **业务归属**　[F14-001](../features/F14.md#f14-001)、[F14-003](../features/F14.md#f14-003)、[F14-007](../features/F14.md#f14-007)、[F14-002](../features/F14.md#f14-002)、[F14-012](../features/F14.md#f14-012)、[F14-025](../features/F14.md#f14-025)、[F14-031](../features/F14.md#f14-031)、[F14-032](../features/F14.md#f14-032)、[F14-029](../features/F14.md#f14-029)
- 直接绑定 19（[W08-128](../interactions/W08-02.md#w08-128)）　·　上游依赖 24（[W14-017](../interactions/W14.md#w14-017)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `1008` | 控制或传输 · 服务端处理 | 契约仅注明认证或来源被拒。实际还覆盖设备子协议不符、强制改密、帧格式错误和在线权限失效。握手前拒绝不保证浏览器能取得关闭码。 | [F14-001](../features/F14.md#f14-001)、[F14-003](../features/F14.md#f14-003)、[F14-007](../features/F14.md#f14-007) |
| `1013` | 控制或传输 · 服务端处理 | 握手前容量满或连接中当前设备请求超限时拒绝。前端探活中收到 1008 或 1013 仍按常规退避，不立即重拨。 | [F14-002](../features/F14.md#f14-002)、[F14-003](../features/F14.md#f14-003)、[F14-012](../features/F14.md#f14-012) |
| `断线与恢复` | 控制或传输 · 客户端处理 | 建立后 10 秒未收到版本快照或常规断开，延迟 2 秒重连。失效旧回调并清空工作台版本，重新协商后重发当前选择，不回放操作或沿用旧流位置。 | [F14-012](../features/F14.md#f14-012)、[F14-025](../features/F14.md#f14-025)、[F14-031](../features/F14.md#f14-031)、[F14-032](../features/F14.md#f14-032) |
| `主动关闭和断开清理` | 控制或传输 · 双方 | 关闭工作台取消页面监听、定时器和探活并关闭套接字。服务端收到断开或取消时撤销可见标志、监听、名额及后台任务，最后监听退出才撤销共享汇聚，不停止原生会话。 | [F14-029](../features/F14.md#f14-029) |

[工作台](#events) · [终端](#terminal) · [主线与 Rust 路由](#routes-other)

<a id="terminal"></a>

### 独立终端　`WS /api/v2/terminal`

14 个操作编号，37 条记录，其中 11 条为契约类型。Rust 路由分类为未启用。

[T00](#t00) · [T01](#t01) · [T02](#t02) · [T03](#t03) · [T04](#t04) · [T05](#t05) · [T06](#t06) · [T07](#t07) · [T08](#t08) · [T09](#t09) · [T10](#t10) · [T11](#t11) · [T12](#t12) · [T13](#t13)

<a id="t00"></a>

#### T00　`终端接入`

[66bf1e64 · 独立 SSH 终端 · 部分验证](../reports/verification.md#ssh-role-parity)　下方旧证据限原断言。

终端握手 codex-rc-terminal-v1 与设备绑定，独立验证、独立连接，默认关闭。管理员和普通用户必须分别以本人已授权的目标及已验证的保存凭据独立进行 SSH 认证，本机同 UID 的账号须在打开 PTY 前复核 UID。

- **业务归属**　[F20-001](../features/F20.md#f20-001)、[F20-002](../features/F20.md#f20-002)、[F20-003](../features/F20.md#f20-003)、[F20-004](../features/F20.md#f20-004)、[F20-005](../features/F20.md#f20-005)、[F20-006](../features/F20.md#f20-006)、[F20-015](../features/F20.md#f20-015)
- 直接绑定 36（[W23-003](../interactions/W23.md#w23-003)）　·　上游依赖 45（[W23-006](../interactions/W23.md#w23-006)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `握手` | 控制或传输 · 双方 | 同源 /api/v2/terminal，部署默认关闭，启用后要求注册 HTTPS 来源、有效登录且无强制改密，子协议依次为 codex-rc-terminal-v1 与匹配设备的 device. 标识。只接受终端子协议，加载组件期间可仅预建握手，前端 10 秒不用则关闭。 | [F20-001](../features/F20.md#f20-001)、[F20-002](../features/F20.md#f20-002)、[F20-003](../features/F20.md#f20-003) |
| `1008` | 控制或传输 · 服务端处理 | 握手前开关关闭、来源不符、无有效身份、须改密或子协议不匹配均调用关闭 1008。x-ssh-terminal 未另列握手拒绝码，浏览器不保证收到关闭码。 | [F20-001](../features/F20.md#f20-001)、[F20-003](../features/F20.md#f20-003) |
| `首帧与页面容量` | 控制或传输 · 双方 | 服务端限制初次请求频率，首帧只接受带作用域的 open 或 inspect 文本，UTF-8 至多 4096 字节，拒绝额外字段。登录用户、设备及页面 UUID 不能重复，全局最多 32 页，用户最多 4 页。15 秒覆盖首帧等待至 SSH 打开和初次应答，契约未列时限。 | [F20-004](../features/F20.md#f20-004) |
| `作用域与 SSH 认证` | 控制或传输 · 服务端处理 | 首帧目标 ID、线程 ID 和代次各 1 至 128 字符。复核目标所有者、设备、代次、控制限制、会话可读与原生身份，再用已核验保存凭据另建 SSH 连接，核对固定主机。已就绪后仍按 I/O 与每秒复核当前绑定和版本。 | [F20-005](../features/F20.md#f20-005)、[F20-006](../features/F20.md#f20-006)、[F20-015](../features/F20.md#f20-015) |

<a id="t01"></a>

#### T01　`open`

选择目标与槽位，验证实例后新开或接回。

- **业务归属**　[F20-004](../features/F20.md#f20-004)、[F20-007](../features/F20.md#f20-007)、[F20-008](../features/F20.md#f20-008)、[F20-010](../features/F20.md#f20-010)、[F20-013](../features/F20.md#f20-013)、[F20-017](../features/F20.md#f20-017)、[F20-018](../features/F20.md#f20-018)、[F20-019](../features/F20.md#f20-019)、[F20-020](../features/F20.md#f20-020)、[F20-021](../features/F20.md#f20-021)
- 直接绑定 21（[W23-003](../interactions/W23.md#w23-003)）　·　上游依赖 35（[W23-053](../interactions/W23.md#w23-053)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `open` | 契约类型 · 浏览器 → RC | 首帧必填 targetId、threadId、epoch、pageId、cols、rows，列 2 至 500、行 1 至 300 且必须整数。只允许可选严格布尔 defaultDirectory、槽位及实例，不接收浏览器传来的任意目录。缺省尝试会话目录，明确指定默认目录时跳过切换。 | [F20-004](../features/F20.md#f20-004)、[F20-007](../features/F20.md#f20-007)、[F20-008](../features/F20.md#f20-008)、[F20-010](../features/F20.md#f20-010)、[F20-013](../features/F20.md#f20-013) |
| `槽位选择和实例接回` | 控制或传输 · 客户端处理 | 不发 slot 兼容临时终端，0 优先接回最小已有槽或创建首个。1 至 4 允许空位无实例时新建，已有槽必须匹配实例。实例要求 32 位小写十六进制且不能与空或 0 槽并用。契约只明确接回规则，另有新建分支。 | [F20-017](../features/F20.md#f20-017)、[F20-018](../features/F20.md#f20-018)、[F20-019](../features/F20.md#f20-019)、[F20-020](../features/F20.md#f20-020)、[F20-021](../features/F20.md#f20-021) |
| `持久能力与降级` | 控制或传输 · 服务端处理 | Linux 请求槽位时在当前作用域探测托管能力，同时创建互斥。Windows 或未安装 tmux 时未指定实例可返回临时终端。指定实例则拒绝并提供用户手动新建临时终端入口，探测不明确不能冒充无实例。 | [F20-008](../features/F20.md#f20-008)、[F20-017](../features/F20.md#f20-017)、[F20-018](../features/F20.md#f20-018)、[F20-021](../features/F20.md#f20-021) |

<a id="t02"></a>

#### T02　`resize`

按终端行列数调整 PTY。

- **业务归属**　[F20-013](../features/F20.md#f20-013)
- 直接绑定 1（[W23-145](../interactions/W23-02.md#w23-145)）　·　上游依赖 0

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `resize` | 契约类型 · 浏览器 → RC | 连接就绪且窗口尺寸改变时传 cols 和 rows，复用初始整数范围并拒绝多余字段，仅调整 PTY 大小，不当作用户输入或续期。 | [F20-013](../features/F20.md#f20-013) |

<a id="t03"></a>

#### T03　`close`

关闭传输，持久实例脱离。

- **业务归属**　[F20-016](../features/F20.md#f20-016)、[F20-022](../features/F20.md#f20-022)、[F20-038](../features/F20.md#f20-038)
- 直接绑定 37（[W23-013](../interactions/W23.md#w23-013)）　·　上游依赖 1（[W23-122](../interactions/W23-02.md#w23-122)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `close` | 契约类型 · 浏览器 → RC | 关闭窗口时只发送类型再关闭连接，服务端停止本次桥接并释放独立 SSH。托管实例保留，临时终端无断线保持，不能把关闭解释为结束持久任务。 | [F20-016](../features/F20.md#f20-016)、[F20-022](../features/F20.md#f20-022) |
| `正常关闭与断线清理` | 控制或传输 · 双方 | 首帧前客户端断开直接清理，桥接中任一方向结束取消其他任务。服务端关闭 SSH、释放页面并记录操作结果，默认关闭不附业务错误码。未经确认的传输断开不作为实例已结束依据，也不重新发送输入。 | [F20-016](../features/F20.md#f20-016)、[F20-022](../features/F20.md#f20-022)、[F20-038](../features/F20.md#f20-038) |

<a id="t04"></a>

#### T04　`end`

精确匹配持久实例才可结束。

- **业务归属**　[F20-023](../features/F20.md#f20-023)
- 直接绑定 2（[W23-128](../interactions/W23-02.md#w23-128)）　·　上游依赖 2（[W23-129](../interactions/W23-02.md#w23-129)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `end` | 契约类型 · 浏览器 → RC | 用户明确结束托管窗格后发送当前 instance。服务端只接受精确实例匹配并再次核验授权和原生身份，结束此实例并记录结果。取消不发请求，失去确认时不重放。 | [F20-023](../features/F20.md#f20-023) |

<a id="t05"></a>

#### T05　`inspect`

首帧按范围只读，连接中使用原范围。

- **业务归属**　[F20-026](../features/F20.md#f20-026)、[F20-027](../features/F20.md#f20-027)
- 直接绑定 12（[W23-027](../interactions/W23.md#w23-027)）　·　上游依赖 22（[W23-017](../interactions/W23.md#w23-017)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `inspect` | 契约类型 · 浏览器 → RC | 两种阶段共用字面类型。作为首帧必须含 targetId、threadId、epoch、pageId，独立认证后仅列槽位并关闭，不开 PTY。已接入托管终端且 ready.inspect 为真时只传类型，沿用连接作用域，拒绝重复夹带标识。 | [F20-026](../features/F20.md#f20-026)、[F20-027](../features/F20.md#f20-027) |

<a id="t06"></a>

#### T06　`ready`

确认连接、目录、是否持久、槽位和平台后启用输入。

- **业务归属**　[F20-007](../features/F20.md#f20-007)、[F20-008](../features/F20.md#f20-008)、[F20-009](../features/F20.md#f20-009)、[F20-011](../features/F20.md#f20-011)、[F20-019](../features/F20.md#f20-019)、[F20-010](../features/F20.md#f20-010)
- 直接绑定 19（[W23-042](../interactions/W23.md#w23-042)）　·　上游依赖 467（[W23-006](../interactions/W23.md#w23-006)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `ready` | 契约类型 · RC → 浏览器 | 启动 PTY 并通过必要的目录标记核验后先返回 user、host、port、cwd、windows。可带 directoryIssue 和 persistent，托管时附 slot、instances、resumed、inspect。浏览器此时解锁输入，提示临时终端、切换目录结果和 Windows 编码。 | [F20-007](../features/F20.md#f20-007)、[F20-008](../features/F20.md#f20-008)、[F20-009](../features/F20.md#f20-009)、[F20-011](../features/F20.md#f20-011)、[F20-019](../features/F20.md#f20-019) |
| `默认目录和目录错误说明` | 控制或传输 · 服务端处理 | 会话目录为空、非法、过长、缺失、无权限、非目录或驱动器不可用时，能核实实际目录则随 ready 回传降级提示。无法核实则拒绝，用户可用 defaultDirectory 新建连接。接回原实例不重切目录。 | [F20-007](../features/F20.md#f20-007)、[F20-008](../features/F20.md#f20-008)、[F20-009](../features/F20.md#f20-009)、[F20-010](../features/F20.md#f20-010) |

<a id="t07"></a>

#### T07　`error`

依据原因提供重连、切换默认目录或关闭。

- **业务归属**　[F20-004](../features/F20.md#f20-004)、[F20-016](../features/F20.md#f20-016)、[F20-040](../features/F20.md#f20-040)、[F20-012](../features/F20.md#f20-012)、[F20-005](../features/F20.md#f20-005)、[F20-008](../features/F20.md#f20-008)、[F20-026](../features/F20.md#f20-026)、[F20-015](../features/F20.md#f20-015)、[F20-038](../features/F20.md#f20-038)、[F20-006](../features/F20.md#f20-006)、[F20-009](../features/F20.md#f20-009)、[F20-010](../features/F20.md#f20-010)、[F20-018](../features/F20.md#f20-018)、[F20-021](../features/F20.md#f20-021)、[F20-019](../features/F20.md#f20-019)、[F20-020](../features/F20.md#f20-020)、[F20-027](../features/F20.md#f20-027)、[F20-023](../features/F20.md#f20-023)、[F20-014](../features/F20.md#f20-014)、[F20-039](../features/F20.md#f20-039)、[F20-042](../features/F20.md#f20-042)
- 直接绑定 20（[W23-033](../interactions/W23.md#w23-033)）　·　上游依赖 7（[W23-026](../interactions/W23.md#w23-026)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `error` | 契约类型 · RC → 浏览器 | 握手后异常尽量在 2 秒内发送单一 code 再正常关闭。契约只规定 code 字段，未枚举取值。浏览器使用固定提示，changed 会移除当前窗格，其他失败置状态未知，结束中断默认标结果未知。 | [F20-004](../features/F20.md#f20-004)、[F20-016](../features/F20.md#f20-016)、[F20-040](../features/F20.md#f20-040) |
| `capacity` | 控制或传输 · 服务端处理 | error.code 表示页面重复、全局或单用户满额，或认证限流拒绝。浏览器本地发送和接收积压也用同一提示，但不会向服务端发送该错误码。 | [F20-004](../features/F20.md#f20-004)、[F20-012](../features/F20.md#f20-012)、[F20-016](../features/F20.md#f20-016) |
| `restricted` | 控制或传输 · 服务端处理 | error.code 表示目标绑定仅支持控制连接，不能建立独立交互终端。返回此状态时尚未申请 SSH。 | [F20-005](../features/F20.md#f20-005)、[F20-016](../features/F20.md#f20-016) |
| `platform` | 控制或传输 · 服务端处理 | error.code 指 Windows 目标拒绝首帧 inspect，平台限制不排除 Windows 临时终端 open。 | [F20-008](../features/F20.md#f20-008)、[F20-026](../features/F20.md#f20-026) |
| `changed` | 控制或传输 · 服务端处理 | error.code 表示授权、账号、目标代次、凭据或读取范围变化及相关冲突。收到后关闭当前窗格，暂停继续输入。独立状态检查中同样核验。 | [F20-005](../features/F20.md#f20-005)、[F20-015](../features/F20.md#f20-015)、[F20-038](../features/F20.md#f20-038) |
| `credentials` | 控制或传输 · 服务端处理 | error.code 表示缺少可用保存凭据、凭据不可访问或 SSH 认证被拒。提示检查连接管理，不交付远端错误正文。 | [F20-006](../features/F20.md#f20-006)、[F20-016](../features/F20.md#f20-016) |
| `host` | 控制或传输 · 服务端处理 | error.code 表示独立 SSH 协商未能核验固定主机身份，拒绝继续建立 PTY。 | [F20-006](../features/F20.md#f20-006)、[F20-016](../features/F20.md#f20-016) |
| `directory` | 控制或传输 · 服务端处理 | error.code 表示无法得到可信起始目录确认，前端提供单独按账号默认目录重开入口。可成功回退的情形通过 ready.directoryIssue 提示。 | [F20-009](../features/F20.md#f20-009)、[F20-010](../features/F20.md#f20-010) |
| `unsupported` | 控制或传输 · 服务端处理 | error.code 表示请求接回的指定实例无法在临时终端方式下复用，前端需显式选择新建临时终端。 | [F20-018](../features/F20.md#f20-018)、[F20-021](../features/F20.md#f20-021) |
| `slot` | 控制或传输 · 服务端处理 | error.code 表示该命名空间正在打开，或指定槽位的原实例不再匹配。客户端手动刷新发现替换也按该状态停止桥接，不将同槽新实例当成旧实例。 | [F20-019](../features/F20.md#f20-019)、[F20-020](../features/F20.md#f20-020)、[F20-021](../features/F20.md#f20-021) |
| `probe` | 控制或传输 · 服务端处理 | error.code 表示无法可靠确认持久实例，含首次检查缺少支持或发现结果异常。已连接刷新遇同类探测失败可返回空值 inventory 并保留上次结果。 | [F20-018](../features/F20.md#f20-018)、[F20-026](../features/F20.md#f20-026)、[F20-027](../features/F20.md#f20-027) |
| `unknown` | 控制或传输 · 服务端处理 | error.code 表示已申请结束实例但无法核对结果。前端主动结束后若失联也按结果未知显示，用户重新打开检查，不再次结束。 | [F20-023](../features/F20.md#f20-023) |
| `空闲超时错误` | 控制或传输 · 服务端处理 | error.code 为 idle 表示无输入达到 30 分钟并断开，与提前一分钟发出的独立 idle 通知分开处理。 | [F20-014](../features/F20.md#f20-014)、[F20-016](../features/F20.md#f20-016) |
| `connection` | 控制或传输 · 服务端处理 | error.code 表示 SSH、网络、RPC 或超时异常。客户端同时将无法打开连接及未提供原因的异常消息映射为一般连接失败，不重放输入。 | [F20-012](../features/F20.md#f20-012)、[F20-016](../features/F20.md#f20-016) |
| `frame` | 控制或传输 · 服务端处理 | error.code 包括首帧非文本或超长、非法实例搭配、空或过大的二进制输入、非 JSON 或就绪后非法控制，含额外字段、错误实例及不合规尺寸。桥接中文本上限同为 4096 UTF-8 字节。 | [F20-004](../features/F20.md#f20-004)、[F20-012](../features/F20.md#f20-012)、[F20-016](../features/F20.md#f20-016)、[F20-039](../features/F20.md#f20-039) |
| `无效服务端数据` | 控制或传输 · 客户端处理 | 交互窗格丢弃已换连接的迟到帧，非法 JSON 触发本地 frame 失败，未知消息使用自带 code 或一般连接错误。单次检查仅接受 inventory 数组，其余按探测失败处理，槽位记录另作字段验证。 | [F20-012](../features/F20.md#f20-012)、[F20-016](../features/F20.md#f20-016)、[F20-027](../features/F20.md#f20-027)、[F20-040](../features/F20.md#f20-040)、[F20-042](../features/F20.md#f20-042) |

<a id="t08"></a>

#### T08　`idle`

空闲断开前提示。

- **业务归属**　[F20-014](../features/F20.md#f20-014)
- 直接绑定 1（[W23-078](../interactions/W23.md#w23-078)）　·　上游依赖 0

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `idle` | 契约类型 · RC → 浏览器 | 从开始桥接或最近一次成功排空二进制输入算起，约 29 分钟先发一次无字段告警。真实输入可重新计时，输出、状态探测和 resize 均不续期，满 30 分钟发 error 的 idle 原因后断开。 | [F20-014](../features/F20.md#f20-014) |

<a id="t09"></a>

#### T09　`inventory`

更新槽位，失败不能当作无终端。

- **业务归属**　[F20-025](../features/F20.md#f20-025)、[F20-026](../features/F20.md#f20-026)、[F20-027](../features/F20.md#f20-027)、[F20-041](../features/F20.md#f20-041)、[F20-028](../features/F20.md#f20-028)、[F20-042](../features/F20.md#f20-042)
- 直接绑定 17（[W23-017](../interactions/W23.md#w23-017)）　·　上游依赖 42（[W23-012](../interactions/W23.md#w23-012)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `inventory` | 契约类型 · RC → 浏览器 | 首次单查返回槽位列表并关闭。已连接手动刷新在 12 秒预算内复查原生身份和槽位，响应后间隔 1 秒。探测失败可返回 slots 为空值并保留旧快照。客户端 16 秒未获确认停止等待，断开窗格也可重新单查。 | [F20-025](../features/F20.md#f20-025)、[F20-026](../features/F20.md#f20-026)、[F20-027](../features/F20.md#f20-027)、[F20-041](../features/F20.md#f20-041) |
| `槽位记录` | 控制或传输 · 服务端处理 | slots 最多 4 项，每项包含 1 至 4 的槽号、32 位小写十六进制实例、active 或 idle 或 unknown 或 ended、Unix 毫秒 confirmedAt。前端比契约额外要求槽号唯一，旧时间、同刻异实例及已结束实例的迟到状态不覆盖，活动窗格发现被替换时停止输入。 | [F20-025](../features/F20.md#f20-025)、[F20-027](../features/F20.md#f20-027)、[F20-028](../features/F20.md#f20-028)、[F20-042](../features/F20.md#f20-042) |

<a id="t10"></a>

#### T10　`status`

前台活动、空闲或未知，带观测时间。

- **业务归属**　[F20-025](../features/F20.md#f20-025)、[F20-028](../features/F20.md#f20-028)、[F20-042](../features/F20.md#f20-042)
- 直接绑定 6（[W23-017](../interactions/W23.md#w23-017)）　·　上游依赖 24（[W23-012](../interactions/W23.md#w23-012)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `status` | 契约类型 · RC → 浏览器 | 持久连接先发当前 state 和整组 slots，后续按状态改变或间隔至少 60 秒的有效确认推送 state 和 confirmedAt。通常 4 秒检查，未知时 8 秒，未知不推进最后确认。只表示前台活动，不能据此证明后台任务结束。 | [F20-025](../features/F20.md#f20-025)、[F20-028](../features/F20.md#f20-028)、[F20-042](../features/F20.md#f20-042) |

<a id="t11"></a>

#### T11　`ended`

确认结束再移除对应实例。

- **业务归属**　[F20-022](../features/F20.md#f20-022)、[F20-023](../features/F20.md#f20-023)、[F20-025](../features/F20.md#f20-025)
- 直接绑定 2（[W23-058](../interactions/W23.md#w23-058)）　·　上游依赖 0

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `ended` | 契约类型 · RC → 浏览器 | 显式结束成功后返回 confirmedAt，或输出 EOF 后独立核验精确实例确已结束才返回。契约允许省略时间，主线两处分支均传毫秒值。浏览器关闭对应窗格并更新状态，不能用单独 EOF 推断结束。 | [F20-022](../features/F20.md#f20-022)、[F20-023](../features/F20.md#f20-023)、[F20-025](../features/F20.md#f20-025) |

<a id="t12"></a>

#### T12　`二进制输入`

只向已就绪终端写入，浏览器分片且断线不重放。

- **业务归属**　[F20-012](../features/F20.md#f20-012)、[F20-015](../features/F20.md#f20-015)
- 直接绑定 297（[W23-073](../interactions/W23.md#w23-073)）　·　上游依赖 0

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `二进制输入` | 控制或传输 · 浏览器 → RC | ready 后才接受 PTY 原始输入，每帧 1 至 65536 字节，浏览器每 32768 字节拆分，排队超过 1 MiB 时中止。逐次检查权限并等待输入排空，10 秒超时断链，已发送输入永不重放。 | [F20-012](../features/F20.md#f20-012)、[F20-015](../features/F20.md#f20-015) |

<a id="t13"></a>

#### T13　`二进制输出`

xterm 只显示当前已绑定通道的输出。

- **业务归属**　[F20-012](../features/F20.md#f20-012)、[F20-015](../features/F20.md#f20-015)
- 直接绑定 3（[W23-070](../interactions/W23.md#w23-070)）　·　上游依赖 24（[W23-227](../interactions/W23-03.md#w23-227)）

| 消息或控制 | 类型与方向 | 行为及约束 | 对应功能 |
| --- | --- | --- | --- |
| `二进制输出` | 控制或传输 · RC → 浏览器 | ready 后每次至多读取 32768 字节，经授权检查后作为二进制转发，发送等待上限 10 秒。浏览器用 ArrayBuffer 写入终端，未就绪或待渲染超过 1 MiB 中止，结束中忽略后续字节。 | [F20-012](../features/F20.md#f20-012)、[F20-015](../features/F20.md#f20-015) |

[工作台](#events) · [终端](#terminal) · [主线与 Rust 路由](#routes-other)

<a id="pages"></a>

## 页面与公共资源

<a id="p01"></a>

### P01　页面入口

`GET /` · `GET /login` · `GET /central/` · `GET /central/login`

页面壳 GET /、/login 和历史书签共用构建后的 index.html，文件缺失返回 503。

- **业务归属**　[F01-031](../features/F01.md#f01-031)、[F24-022](../features/F24.md#f24-022)、[F24-077](../features/F24.md#f24-077)、[F01-032](../features/F01.md#f01-032)
- 直接绑定 64（[W01-001](../interactions/W01.md#w01-001)）　·　上游依赖 48（[W01-007](../interactions/W01.md#w01-007)）

<a id="p02"></a>

### P02　清单、图标和缓存资源

`GET /manifest.webmanifest` · `GET /icons/{name}` · `GET /sw.js` · `GET /central/sw.js`

公共资源 清单、图标白名单及新旧 Service Worker 路径，资源不存在返回 404。另挂载 /assets，带指纹的脚本与样式按客户端编码使用预压缩副本、设置一年不可变缓存和 Vary，其他文件沿用普通静态响应。工作线程不存储账户 API。清单链接相对页面解析，旧路径下不额外假定存在 /central/manifest.webmanifest。

- **业务归属**　[F01-033](../features/F01.md#f01-033)、[F01-032](../features/F01.md#f01-032)
- 直接绑定 83（[W01-001](../interactions/W01.md#w01-001)）　·　上游依赖 64（[W01-013](../interactions/W01.md#w01-013)）

静态挂载 `/assets` 在 P02 的行为说明中单独记录。对应功能为 [F01-034](../features/F01.md#f01-034)、[F01-035](../features/F01.md#f01-035)，与 8 个公开 GET 分开统计。各路径的实现见[公共路由](#routes-other)。

<a id="routes"></a>

## 主线和 Rust 的路由对照

126 条记录包括 114 个 HTTP v2 操作、2 条 WebSocket 通道、8 个公开 GET、1 个静态挂载及 1 个 Rust 扩展。扩展不占用 H 编号。这里按方法和路径列处理器。点击编号可查业务约束和差异。具体源码行和完整功能列表见[路由导出表](../exports/interfaces.csv)与[原始路由](../contracts/interfaces.jsonl)。

主线 114 个 HTTP 操作中，Rust 分类为注册 40 个、显式部分 15 个、占位响应 17 个、明确拒绝 41 个、未注册 1 个。注册仅说明路由存在。占位响应和明确拒绝合计 58 个，空值或按预期拒绝都不能证明业务已实现。

<a id="routes-001"></a>

### H001–H014　邀请、托管更新与用户管理

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H001](#h001) | `GET /api/v2/admin/account-tickets` | `install_account_routes.tickets` | 占位响应 · `EmptyList` |
| [H002](#h002) | `POST /api/v2/admin/account-tickets` | `install_account_routes.issue` | 明确拒绝 · `Refuse` |
| [H003](#h003) | `DELETE /api/v2/admin/account-tickets/{ticket_id}` | `install_account_routes.revoke` | 明确拒绝 · `Refuse` |
| [H004](#h004) | `GET /api/v2/admin/open-invitations` | `install_account_routes.open_invitations` | 占位响应 · `EmptyList` |
| [H005](#h005) | `POST /api/v2/admin/open-invitations` | `install_account_routes.issue_open_invitation` | 明确拒绝 · `Refuse` |
| [H006](#h006) | `GET /api/v2/admin/updates` | `install_update_routes.status` | 占位响应 · `Updates` |
| [H007](#h007) | `POST /api/v2/admin/updates` | `install_update_routes.submit` | 明确拒绝 · `Refuse` |
| [H008](#h008) | `GET /api/v2/admin/users` | `create_app.users` | 注册 · `users` |
| [H009](#h009) | `POST /api/v2/admin/users` | `create_app.create_user` | 注册 · `create` |
| [H010](#h010) | `POST /api/v2/admin/users/generated` | `install_account_routes.generated` | 明确拒绝 · `Refuse` |
| [H011](#h011) | `PATCH /api/v2/admin/users/{user_id}` | `create_app.set_user` | 注册 · `change_user` |
| [H012](#h012) | `POST /api/v2/admin/users/{user_id}/offboard` | `create_app.offboard_user` | 明确拒绝 · `Refuse` |
| [H013](#h013) | `PATCH /api/v2/admin/users/{user_id}/role` | `create_app.change_role` | 明确拒绝 · `Refuse` |
| [H014](#h014) | `POST /api/v2/admin/users/{user_id}/temporary-password` | `install_account_routes.temporary_password` | 明确拒绝 · `Refuse` |

<a id="routes-015"></a>

### H015–H027　个人外观、核准绑定与登录认证

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H015](#h015) | `GET /api/v2/appearance` | `create_app.get_appearance` | 注册 · `read_ui` |
| [H016](#h016) | `PUT /api/v2/appearance` | `create_app.put_appearance` | 注册 · `save_ui` |
| [H017](#h017) | `GET /api/v2/approved-bindings` | `install_environment_routes.approvals` | 显式部分 · `bindings` |
| [H018](#h018) | `POST /api/v2/auth/account-tickets/consume` | `install_account_routes.consume` | 明确拒绝 · `Refuse` |
| [H019](#h019) | `POST /api/v2/auth/confirm` | `create_app.confirm_identity` | 明确拒绝 · `Refuse` |
| [H020](#h020) | `POST /api/v2/auth/login` | `create_app.login` | 注册 · `login` |
| [H021](#h021) | `POST /api/v2/auth/logout` | `create_app.logout` | 注册 · `logout` |
| [H022](#h022) | `POST /api/v2/auth/password` | `create_app.change_password` | 注册 · `change` |
| [H023](#h023) | `POST /api/v2/auth/recover` | `install_account_routes.recover` | 明确拒绝 · `Refuse` |
| [H024](#h024) | `GET /api/v2/auth/recovery-settings` | `install_account_routes.read_recovery` | 占位响应 · `Recovery` |
| [H025](#h025) | `POST /api/v2/auth/recovery-settings` | `install_account_routes.configure_recovery` | 明确拒绝 · `Refuse` |
| [H026](#h026) | `POST /api/v2/auth/register` | `install_account_routes.register` | 明确拒绝 · `Refuse` |
| [H027](#h027) | `GET /api/v2/auth/session` | `create_app.session` | 注册 · `session` |

<a id="routes-028"></a>

### H028–H037　部署、设备登记与健康检查

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H028](#h028) | `GET /api/v2/deployment` | `create_app.deployment` | 注册 · `deployment` |
| [H029](#h029) | `GET /api/v2/diagnostics` | `create_app.diagnostics` | 明确拒绝 · `Refuse` |
| [H030](#h030) | `POST /api/v2/enroll-ssh` | `install_environment_routes.enroll` | 注册 · `enroll` |
| [H031](#h031) | `POST /api/v2/enroll-windows-ssh` | `install_environment_routes.enroll_windows` | 注册 · `enroll` |
| [H032](#h032) | `GET /api/v2/enrollment-policy` | `install_environment_routes.policy` | 注册 · `crate::trust::policy` |
| [H033](#h033) | `GET /api/v2/environment-requests` | `install_environment_routes.proposals` | 占位响应 · `EmptyList` |
| [H034](#h034) | `POST /api/v2/environment-requests` | `install_environment_routes.propose` | 明确拒绝 · `Refuse` |
| [H035](#h035) | `DELETE /api/v2/environment-requests/{request_id}` | `install_environment_routes.cancel` | 明确拒绝 · `Refuse` |
| [H036](#h036) | `GET /api/v2/health/live` | `create_app.live` | 注册 · `内联处理` |
| [H037](#h037) | `GET /api/v2/health/ready` | `create_app.ready` | 注册 · `内联处理` |

<a id="routes-038"></a>

### H038–H044　通知、提示词与主机核验

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H038](#h038) | `GET /api/v2/notifications` | `install_notifications.notification_status` | 占位响应 · `Notifications` |
| [H039](#h039) | `PUT /api/v2/notifications` | `install_notifications.change_notification` | 明确拒绝 · `Refuse` |
| [H040](#h040) | `GET /api/v2/notifications/open/{ticket}` | `install_notifications.open_notification` | 明确拒绝 · `Refuse` |
| [H041](#h041) | `POST /api/v2/notifications/test` | `install_notifications.test_notification` | 明确拒绝 · `Refuse` |
| [H042](#h042) | `GET /api/v2/prompts` | `create_app.get_prompts` | 注册 · `read_prompts` |
| [H043](#h043) | `PUT /api/v2/prompts` | `create_app.put_prompts` | 注册 · `save_prompts` |
| [H044](#h044) | `POST /api/v2/ssh-host-check` | `install_environment_routes.check_host` | 注册 · `crate::trust::check_host` |

<a id="routes-045"></a>

### H045–H058　目标、原生账号、批处理与凭据

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H045](#h045) | `GET /api/v2/targets` | `create_app.targets` | 注册 · `list` |
| [H046](#h046) | `POST /api/v2/targets` | `install_environment_routes.claim` | 明确拒绝 · `Refuse` |
| [H047](#h047) | `DELETE /api/v2/targets/{target_id}` | `install_connection_routes.remove` | 注册 · `remove` |
| [H048](#h048) | `GET /api/v2/targets/{target_id}` | `create_app.target` | 注册 · `view` |
| [H049](#h049) | `PATCH /api/v2/targets/{target_id}` | `install_connection_routes.rename` | 注册 · `rename` |
| [H050](#h050) | `GET /api/v2/targets/{target_id}/account` | `install_catalog_routes.account` | 显式部分 · `account` |
| [H051](#h051) | `GET /api/v2/targets/{target_id}/account/usage` | `install_catalog_routes.account_usage` | 占位响应 · `Usage` |
| [H052](#h052) | `GET /api/v2/targets/{target_id}/active-threads` | `install_catalog_routes.active_threads` | 注册 · `active` |
| [H053](#h053) | `POST /api/v2/targets/{target_id}/batch` | `install_control_routes.batch` | 明确拒绝 · `Refuse` |
| [H054](#h054) | `GET /api/v2/targets/{target_id}/batches/{batch_id}` | `install_control_routes.batch_record` | 明确拒绝 · `Refuse` |
| [H055](#h055) | `POST /api/v2/targets/{target_id}/connect` | `install_connection_routes.connect` | 显式部分 · `begin` |
| [H056](#h056) | `GET /api/v2/targets/{target_id}/credentials` | `install_connection_routes.credential` | 显式部分 · `credentials` |
| [H057](#h057) | `POST /api/v2/targets/{target_id}/credentials` | `install_connection_routes.generate_key` | 明确拒绝 · `Refuse` |
| [H058](#h058) | `DELETE /api/v2/targets/{target_id}/credentials/candidates/{candidate_id}` | `install_connection_routes.cancel_rotation` | 明确拒绝 · `Refuse` |

<a id="routes-059"></a>

### H059–H070　凭据轮换、目录、额度与操作记录

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H059](#h059) | `POST /api/v2/targets/{target_id}/credentials/rotate` | `install_connection_routes.prepare_rotation` | 明确拒绝 · `Refuse` |
| [H060](#h060) | `GET /api/v2/targets/{target_id}/directories` | `install_catalog_routes.directories` | 注册 · `candidates` |
| [H061](#h061) | `POST /api/v2/targets/{target_id}/directories` | `install_catalog_routes.create_directory` | 注册 · `create` |
| [H062](#h062) | `POST /api/v2/targets/{target_id}/directory-tree` | `install_catalog_routes.directory_tree` | 注册 · `browse` |
| [H063](#h063) | `POST /api/v2/targets/{target_id}/disconnect` | `install_connection_routes.disconnect` | 注册 · `disconnect` |
| [H064](#h064) | `GET /api/v2/targets/{target_id}/limits` | `install_catalog_routes.limits` | 占位响应 · `Limits` |
| [H065](#h065) | `GET /api/v2/targets/{target_id}/models` | `install_catalog_routes.creation_models` | 占位响应 · `Models` |
| [H066](#h066) | `GET /api/v2/targets/{target_id}/operation-history` | `install_control_routes.operation_history` | 注册 · `list` |
| [H067](#h067) | `GET /api/v2/targets/{target_id}/operations` | `install_control_routes.operations` | 注册 · `list` |
| [H068](#h068) | `GET /api/v2/targets/{target_id}/operations/{operation_id}` | `install_control_routes.operation` | 注册 · `operation` |
| [H069](#h069) | `POST /api/v2/targets/{target_id}/operations/{operation_id}/review` | `install_control_routes.review` | 注册 · `review` |
| [H070](#h070) | `GET /api/v2/targets/{target_id}/pending` | `install_catalog_routes.pending_index` | 注册 · `pending` |

<a id="routes-071"></a>

### H071–H080　计划工具、偏好、连接与会话目录

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H071](#h071) | `GET /api/v2/targets/{target_id}/plan-tool` | `install_control_routes.plan_tool` | 占位响应 · `PlanTool` |
| [H072](#h072) | `PATCH /api/v2/targets/{target_id}/plan-tool` | `install_control_routes.set_plan_tool` | 明确拒绝 · `Refuse` |
| [H073](#h073) | `GET /api/v2/targets/{target_id}/preferences` | `install_preference_routes.read` | 注册 · `read_prefs` |
| [H074](#h074) | `PATCH /api/v2/targets/{target_id}/preferences` | `install_preference_routes.write` | 注册 · `save_prefs` |
| [H075](#h075) | `POST /api/v2/targets/{target_id}/reconnect` | `install_connection_routes.reconnect` | 显式部分 · `reconnect` |
| [H076](#h076) | `POST /api/v2/targets/{target_id}/recovery` | `install_connection_routes.recovery_policy` | 注册 · `policy` |
| [H077](#h077) | `DELETE /api/v2/targets/{target_id}/saved-password` | `install_connection_routes.forget_password` | 注册 · `forget` |
| [H078](#h078) | `POST /api/v2/targets/{target_id}/scan` | `install_catalog_routes.scan` | 注册 · `refresh` |
| [H079](#h079) | `GET /api/v2/targets/{target_id}/status` | `install_connection_routes.status` | 注册 · `status` |
| [H080](#h080) | `GET /api/v2/targets/{target_id}/threads` | `install_catalog_routes.threads` | 显式部分 · `history` |

<a id="routes-081"></a>

### H081–H091　会话管理、控制快照与待交互

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H081](#h081) | `POST /api/v2/targets/{target_id}/threads` | `install_control_routes.create_thread` | 注册 · `create` |
| [H082](#h082) | `DELETE /api/v2/targets/{target_id}/threads/{thread_id}` | `install_control_routes.delete_thread` | 明确拒绝 · `Refuse` |
| [H083](#h083) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/archive` | `install_control_routes.archive` | 明确拒绝 · `Refuse` |
| [H084](#h084) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/children/{child_id}/transcript` | `install_catalog_routes.child_transcript` | 明确拒绝 · `Refuse` |
| [H085](#h085) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/collaboration` | `install_catalog_routes.collaboration` | 占位响应 · `Collaboration` |
| [H086](#h086) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/control` | `install_control_routes.control` | 显式部分 · `control` |
| [H087](#h087) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics` | `install_control_routes.delete_diagnostics` | 占位响应 · `DeleteCheck` |
| [H088](#h088) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/details` | `install_catalog_routes.details` | 显式部分 · `details` |
| [H089](#h089) | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/goal` | `install_control_routes.goal` | 明确拒绝 · `Refuse` |
| [H090](#h090) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/history-search` | `install_catalog_routes.history_search` | 占位响应 · `Search` |
| [H091](#h091) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/interactions` | `install_control_routes.interactions` | 显式部分 · `interactions` |

<a id="routes-092"></a>

### H092–H100　答复、消息、模型与计划应用

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H092](#h092) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses` | `install_control_routes.answer` | 显式部分 · `respond` |
| [H093](#h093) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/interrupt` | `install_control_routes.interrupt` | 明确拒绝 · `Refuse` |
| [H094](#h094) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/items/{item_id}` | `install_catalog_routes.item` | 明确拒绝 · `Refuse` |
| [H095](#h095) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/message-time` | `install_catalog_routes.message_time` | 显式部分 · `times` |
| [H096](#h096) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/messages` | `install_control_routes.message` | 显式部分 · `send` |
| [H097](#h097) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/models` | `install_catalog_routes.models` | 占位响应 · `Models` |
| [H098](#h098) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/permission-profiles` | `install_catalog_routes.profiles` | 占位响应 · `Profiles` |
| [H099](#h099) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | `install_control_routes.plan_release` | 占位响应 · `PlanRelease` |
| [H100](#h100) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/plan-release` | `install_control_routes.release_subscription` | 明确拒绝 · `Refuse` |

<a id="routes-101"></a>

### H101–H110　文件、阅读、会话设置与历史

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H101](#h101) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/project-files` | `install_project_file_routes.upload_project_file` | 明确拒绝 · `Refuse` |
| [H102](#h102) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/reading` | `install_preference_routes.get_reading` | 显式部分 · `read_position` |
| [H103](#h103) | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/reading` | `install_preference_routes.save_reading` | 显式部分 · `save_position` |
| [H104](#h104) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/rename` | `install_control_routes.rename` | 明确拒绝 · `Refuse` |
| [H105](#h105) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/resume` | `install_control_routes.resume` | 注册 · `resume` |
| [H106](#h106) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/settings` | `install_catalog_routes.read_settings` | 占位响应 · `Settings` |
| [H107](#h107) | `PATCH /api/v2/targets/{target_id}/threads/{thread_id}/settings` | `install_control_routes.settings` | 明确拒绝 · `Refuse` |
| [H108](#h108) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/transcript` | `install_catalog_routes.transcript` | 显式部分 · `transcript` |
| [H109](#h109) | `GET /api/v2/targets/{target_id}/threads/{thread_id}/turns/{turn_id}/activity` | `install_catalog_routes.activity` | 明确拒绝 · `Refuse` |
| [H110](#h110) | `POST /api/v2/targets/{target_id}/threads/{thread_id}/unarchive` | `install_control_routes.unarchive` | 明确拒绝 · `Refuse` |

<a id="routes-111"></a>

### H111–H114　聚合目录、工作区与跨目标排序

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [H111](#h111) | `GET /api/v2/threads` | `install_catalog_routes.all_threads` | 明确拒绝 · `Refuse` |
| [H112](#h112) | `GET /api/v2/workspaces` | `create_app.workspaces` | 明确拒绝 · `Refuse` |
| [H113](#h113) | `GET /api/v2/workspaces/{workspace_id}/members` | `create_app.members` | 明确拒绝 · `Refuse` |
| [H114](#h114) | `PATCH /api/v2/session-order` | `install_preference_routes.reorder_sessions` | 未注册 |

<a id="routes-other"></a>

### 通道、公开页面、静态挂载与扩展

| 编号 | 方法与路径 | 主线处理器 | Rust 分类与处理器或占位值 |
| --- | --- | --- | --- |
| [P01](#p01) | `GET /` | `create_app.index` | 静态回退 · `asset` |
| [P01](#p01) | `GET /central/` | `create_app.index` | 缺少别名 · `asset` |
| [P01](#p01) | `GET /central/login` | `create_app.index` | 缺少别名 · `asset` |
| [P02](#p02) | `GET /central/sw.js` | `create_app.service_worker` | 缺少别名 · `asset` |
| [P02](#p02) | `GET /icons/{name}` | `create_app.icon` | 静态回退 · `asset` |
| [P01](#p01) | `GET /login` | `create_app.index` | 静态回退 · `asset` |
| [P02](#p02) | `GET /manifest.webmanifest` | `create_app.manifest` | 静态回退 · `asset` |
| [P02](#p02) | `GET /sw.js` | `create_app.service_worker` | 静态回退 · `asset` |
| [E00](#e00) 至 [E09](#e09) | `WS /api/v2/events` | `install_catalog_events.events` | 显式部分 · `crate::events::upgrade` |
| [T00](#t00) 至 [T13](#t13) | `WS /api/v2/terminal` | `install_terminal.terminal` | 未启用 |
| [P02](#p02) | `挂载 /assets` | `PublicAssets` | 静态回退 · `asset` |
| 仅 Rust | `POST /api/v2/enroll-macos-ssh` | — | 扩展注册 · `enroll` |

[返回操作分组](#http) · [通道方向](#websocket) · [原生协议](#native)

<a id="native"></a>

## 原生协议与脚本

这里按与 Codex App Server 交互的方向区分请求、通知和服务端请求。方向描述发起方。原生审批及结构化提问仍须由用户授权和答复。能力探测、辅助脚本和消息中的标记另列，不能按 76 个可调用方法计数。

[原生对照表](../exports/native.csv)与[原始记录](../contracts/protocol.jsonl)包含主线使用点。其中 31 项还登记了 Rust 新增文件中的使用点。源码出现名称只提供定位，实际支持范围须依据相应功能的实现判定和专项证据。

### RC 发起的请求（36）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `initialize` | RC → App Server | 客户端能力和原生构建信息握手。 | [F08-020](../features/F08.md#f08-020)、[F08-021](../features/F08.md#f08-021) |
| `account/rateLimits/read` | RC → App Server | 读取共享后台账户额度及多组限额。 | [F19-021](../features/F19.md#f19-021)、[F19-022](../features/F19.md#f19-022) |
| `account/read` | RC → App Server | 主副通道核对原生账户，区分无账号与身份未知。 | [F08-028](../features/F08.md#f08-028)、[F08-033](../features/F08.md#f08-033)、[F19-019](../features/F19.md#f19-019) |
| `account/usage/read` | RC → App Server | 账户活动与日用量。 | [F19-020](../features/F19.md#f19-020) |
| `accountSession/list` | RC → App Server | 补充查询当前登录标识。 | [F08-030](../features/F08.md#f08-030)、[F08-039](../features/F08.md#f08-039) |
| `collaborationMode/list` | RC → App Server | 查询可用协作模式。 | [F18-053](../features/F18.md#f18-053) |
| `config/read` | RC → App Server | 计划工具设置的受限读取和回读。 | [F08-040](../features/F08.md#f08-040)、[F18-063](../features/F18.md#f18-063)、[F18-067](../features/F18.md#f18-067) |
| `config/value/write` | RC → App Server | 仅修改核验过的计划工具布尔值。 | [F18-065](../features/F18.md#f18-065)、[F18-066](../features/F18.md#f18-066) |
| `fs/createUniqueDirectory` | RC → App Server | 为长目标创建独立目录，重拟需在附件往返后再核对。 | [F18-044](../features/F18.md#f18-044)、[F18-108](../features/F18.md#f18-108) |
| `fs/getMetadata` | RC → App Server | 创建会话前核实原生工作目录并校验目标附件路径。 | [F10-002](../features/F10.md#f10-002)、[F18-042](../features/F18.md#f18-042) |
| `fs/readDirectory` | RC → App Server | 长目标专用目录回查，不开放任意文件系统浏览。 | [F18-044](../features/F18.md#f18-044) |
| `fs/readFile` | RC → App Server | 限定附件路径与读取量，读取后复核版本和原生用量。 | [F18-045](../features/F18.md#f18-045)、[F18-093](../features/F18.md#f18-093)、[F18-108](../features/F18.md#f18-108) |
| `fs/writeFile` | RC → App Server | 写入受管的长目标附件，写附件不代表重拟已提交。 | [F18-044](../features/F18.md#f18-044)、[F18-108](../features/F18.md#f18-108) |
| `model/list` | RC → App Server | 按设备或会话读取可选模型与推理强度。 | [F19-004](../features/F19.md#f19-004)、[F19-006](../features/F19.md#f19-006)、[F19-007](../features/F19.md#f19-007) |
| `permissionProfile/list` | RC → App Server | 权限模式发现与分页。 | [F19-013](../features/F19.md#f19-013)、[F19-014](../features/F19.md#f19-014) |
| `thread/archive` | RC → App Server | 单条与批量归档。 | [F10-013](../features/F10.md#f10-013)、[F10-026](../features/F10.md#f10-026) |
| `thread/delete` | RC → App Server | 保持授权、占用和确认限制。 | [F10-015](../features/F10.md#f10-015)、[F10-021](../features/F10.md#f10-021)、[F10-028](../features/F10.md#f10-028) |
| `thread/goal/clear` | RC → App Server | 人工清除已核验目标。 | [F18-038](../features/F18.md#f18-038) |
| `thread/goal/get` | RC → App Server | 读取原生目标和用量，写入、附件往返与退订前重查。 | [F18-025](../features/F18.md#f18-025)、[F18-030](../features/F18.md#f18-030)、[F18-072](../features/F18.md#f18-072)、[F18-093](../features/F18.md#f18-093)、[F18-095](../features/F18.md#f18-095)、[F18-107](../features/F18.md#f18-107)、[F18-108](../features/F18.md#f18-108) |
| `thread/goal/set` | RC → App Server | 创建、编辑、暂停与恢复目标。重拟须在空闲预检及最终守卫通过后仅提交一次新正文。 | [F18-032](../features/F18.md#f18-032)、[F18-035](../features/F18.md#f18-035)、[F18-036](../features/F18.md#f18-036)、[F18-037](../features/F18.md#f18-037)、[F18-106](../features/F18.md#f18-106)、[F18-107](../features/F18.md#f18-107) |
| `thread/items/list` | RC → App Server | 按预算分页读取轮次条目。 | [F16-014](../features/F16.md#f16-014)、[F16-015](../features/F16.md#f16-015) |
| `thread/items/read` | RC → App Server | 补充审批上下文与原生输出。 | [F15-028](../features/F15.md#f15-028)、[F17-024](../features/F17.md#f17-024) |
| `thread/list` | RC → App Server | 当前账号目录、归档、派生关系和引用核验。 | [F09-002](../features/F09.md#f09-002)、[F09-013](../features/F09.md#f09-013)、[F09-018](../features/F09.md#f09-018)、[F10-017](../features/F10.md#f10-017)、[F21-024](../features/F21.md#f21-024) |
| `thread/loaded/list` | RC → App Server | 核实是否加载及活跃依赖。 | [F09-002](../features/F09.md#f09-002)、[F09-015](../features/F09.md#f09-015)、[F10-018](../features/F10.md#f10-018) |
| `thread/name/set` | RC → App Server | 原生命名。 | [F10-012](../features/F10.md#f10-012) |
| `thread/queue/list` | RC → App Server | 目标启动、退订和空闲重拟前核对队列。非空或有续页均不能证明空闲。 | [F18-050](../features/F18.md#f18-050)、[F18-072](../features/F18.md#f18-072)、[F18-105](../features/F18.md#f18-105)、[F18-108](../features/F18.md#f18-108) |
| `thread/read` | RC → App Server | 当前快照和发送前复核。重拟还须核对原生活动状态。 | [F09-043](../features/F09.md#f09-043)、[F10-016](../features/F10.md#f10-016)、[F12-005](../features/F12.md#f12-005)、[F18-071](../features/F18.md#f18-071)、[F18-105](../features/F18.md#f18-105)、[F18-108](../features/F18.md#f18-108)、[F19-001](../features/F19.md#f19-001) |
| `thread/resume` | RC → App Server | 区分自动接入已加载线程、手动恢复和子代理重接。 | [F09-006](../features/F09.md#f09-006)、[F10-006](../features/F10.md#f10-006)、[F10-008](../features/F10.md#f10-008)、[F15-063](../features/F15.md#f15-063) |
| `thread/settings/update` | RC → App Server | 修改后续设置，分别核对模式、模型与权限。 | [F18-055](../features/F18.md#f18-055)、[F19-012](../features/F19.md#f19-012)、[F19-015](../features/F19.md#f19-015) |
| `thread/start` | RC → App Server | 在已核验目录创建空白会话。 | [F10-002](../features/F10.md#f10-002)、[F10-005](../features/F10.md#f10-005) |
| `thread/turns/list` | RC → App Server | 按游标读取历史，启动或重拟前检查末轮是否结束。 | [F16-001](../features/F16.md#f16-001)、[F16-003](../features/F16.md#f16-003)、[F18-049](../features/F18.md#f18-049)、[F18-104](../features/F18.md#f18-104)、[F18-108](../features/F18.md#f18-108) |
| `thread/unarchive` | RC → App Server | 恢复归档。 | [F10-014](../features/F10.md#f10-014)、[F10-027](../features/F10.md#f10-027) |
| `thread/unsubscribe` | RC → App Server | 仅取消当前客户端订阅。 | [F18-074](../features/F18.md#f18-074) |
| `turn/interrupt` | RC → App Server | 手动中断当前轮次。 | [F12-010](../features/F12.md#f12-010) |
| `turn/start` | RC → App Server | 启动空闲轮次或发送特定后续消息。 | [F12-001](../features/F12.md#f12-001)、[F12-021](../features/F12.md#f12-021)、[F15-052](../features/F15.md#f15-052)、[F18-048](../features/F18.md#f18-048)、[F18-060](../features/F18.md#f18-060)、[F18-112](../features/F18.md#f18-112)、[F18-113](../features/F18.md#f18-113) |
| `turn/steer` | RC → App Server | 对已确认的当前轮次追加输入。 | [F12-002](../features/F12.md#f12-002)、[F12-003](../features/F12.md#f12-003)、[F12-021](../features/F12.md#f12-021)、[F15-052](../features/F15.md#f15-052)、[F18-061](../features/F18.md#f18-061)、[F18-113](../features/F18.md#f18-113) |

### App Server 发起的请求（5）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `item/commandExecution/requestApproval` | App Server → RC | 命令、终端及网络授权等待人工决定。 | [F15-022](../features/F15.md#f15-022)、[F15-023](../features/F15.md#f15-023)、[F15-024](../features/F15.md#f15-024) |
| `item/fileChange/requestApproval` | App Server → RC | 文件操作审批与版本冲突检查。 | [F15-026](../features/F15.md#f15-026)、[F15-029](../features/F15.md#f15-029) |
| `item/permissions/requestApproval` | App Server → RC | 限制本轮权限审批。 | [F15-031](../features/F15.md#f15-031) |
| `item/tool/requestUserInput` | App Server → RC | 正式结构化提问按原请求提交。 | [F15-036](../features/F15.md#f15-036)、[F15-039](../features/F15.md#f15-039) |
| `mcpServer/elicitation/request` | App Server → RC | 对可辨识的工具同意请求开放人工审批。 | [F15-032](../features/F15.md#f15-032)、[F15-033](../features/F15.md#f15-033) |

### 通知（29）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `initialized` | RC → App Server | 完成初始化，另一个历史客户端采用只读能力。 | [F08-020](../features/F08.md#f08-020) |
| `error` | App Server → RC | 更新连接重试与最终失败状态。 | [F14-022](../features/F14.md#f14-022)、[F17-047](../features/F17.md#f17-047) |
| `account/rateLimits/updated` | App Server → RC | 使额度快照失效并触发合并更新。 | [F19-023](../features/F19.md#f19-023) |
| `account/updated` | App Server → RC | 初始化期跟踪变更，既有连接在账号变化后退役。 | [F08-027](../features/F08.md#f08-027)、[F08-035](../features/F08.md#f08-035)、[F08-039](../features/F08.md#f08-039) |
| `item/agentMessage/delta` | App Server → RC | 追加代理消息，快照与实时文本分流。 | [F14-020](../features/F14.md#f14-020)、[F14-021](../features/F14.md#f14-021) |
| `item/commandExecution/outputDelta` | App Server → RC | 更新活动命令的输出预览。 | [F14-023](../features/F14.md#f14-023)、[F17-036](../features/F17.md#f17-036) |
| `item/completed` | App Server → RC | 结算活动、补充审批上下文或定稿提案。 | [F14-023](../features/F14.md#f14-023)、[F15-029](../features/F15.md#f15-029)、[F18-019](../features/F18.md#f18-019) |
| `item/fileChange/patchUpdated` | App Server → RC | 按来源更新文件补丁上下文。 | [F15-029](../features/F15.md#f15-029)、[F15-064](../features/F15.md#f15-064) |
| `item/plan/delta` | App Server → RC | 同一原生会话的方案增量。 | [F18-019](../features/F18.md#f18-019) |
| `item/reasoning/summaryPartAdded` | App Server → RC | 重置原生重试提示，未映射成推理正文。 | [F14-022](../features/F14.md#f14-022) |
| `item/reasoning/summaryTextDelta` | App Server → RC | 收到有效活动后重置重试提示。 | [F14-022](../features/F14.md#f14-022) |
| `item/reasoning/textDelta` | App Server → RC | 收到有效活动后重置重试提示。 | [F14-022](../features/F14.md#f14-022) |
| `item/started` | App Server → RC | 建立进行中条目、活动状态和审批上下文。 | [F14-023](../features/F14.md#f14-023)、[F15-029](../features/F15.md#f15-029)、[F18-019](../features/F18.md#f18-019) |
| `model/rerouted` | App Server → RC | 记录当轮实际模型变化。 | [F19-017](../features/F19.md#f19-017) |
| `serverRequest/resolved` | App Server → RC | 原生确认已解决或撤回，释放匹配请求。 | [F15-011](../features/F15.md#f15-011)、[F15-046](../features/F15.md#f15-046)、[F23-039](../features/F23.md#f23-039) |
| `thread/archived` | App Server → RC | 移除活动投影并使目录失效。 | [F10-023](../features/F10.md#f10-023) |
| `thread/closed` | App Server → RC | 关闭后失去附加状态，不当作永久删除。 | [F10-023](../features/F10.md#f10-023)、[F14-018](../features/F14.md#f14-018) |
| `thread/deleted` | App Server → RC | 确认移除后清理投影及个人数据。 | [F10-023](../features/F10.md#f10-023)、[F10-024](../features/F10.md#f10-024)、[F21-033](../features/F21.md#f21-033) |
| `thread/goal/cleared` | App Server → RC | 目标清除后刷新提案与草稿，接入期间也按事件顺序清除旧用量。 | [F09-052](../features/F09.md#f09-052)、[F18-027](../features/F18.md#f18-027)、[F18-091](../features/F18.md#f18-091)、[F18-092](../features/F18.md#f18-092) |
| `thread/goal/updated` | App Server → RC | 目标更新投影，按目标身份与版本合并原生用量，接入期间保留更新顺序。 | [F09-052](../features/F09.md#f09-052)、[F18-027](../features/F18.md#f18-027)、[F18-089](../features/F18.md#f18-089)、[F18-090](../features/F18.md#f18-090)、[F18-091](../features/F18.md#f18-091)、[F18-092](../features/F18.md#f18-092) |
| `thread/name/updated` | App Server → RC | 失效旧名称并刷新目录。 | [F09-009](../features/F09.md#f09-009)、[F10-012](../features/F10.md#f10-012) |
| `thread/settings/updated` | App Server → RC | 各端模式和设置变化同步。 | [F18-057](../features/F18.md#f18-057)、[F19-016](../features/F19.md#f19-016) |
| `thread/started` | App Server → RC | 触发发现并保留空白会话。 | [F09-009](../features/F09.md#f09-009)、[F09-012](../features/F09.md#f09-012) |
| `thread/status/changed` | App Server → RC | 刷新运行状态和子代理投影。 | [F09-005](../features/F09.md#f09-005)、[F09-009](../features/F09.md#f09-009)、[F15-062](../features/F15.md#f15-062) |
| `thread/tokenUsage/updated` | App Server → RC | 读取上下文使用量。 | [F19-018](../features/F19.md#f19-018) |
| `thread/unarchived` | App Server → RC | 更新目录和相关会话状态。 | [F09-009](../features/F09.md#f09-009)、[F10-023](../features/F10.md#f10-023) |
| `turn/completed` | App Server → RC | 结算轮次，刷新清单并生成通知事件。 | [F17-048](../features/F17.md#f17-048)、[F18-013](../features/F18.md#f18-013)、[F22-013](../features/F22.md#f22-013) |
| `turn/plan/updated` | App Server → RC | 以完整清单替换计划阶段。 | [F18-012](../features/F18.md#f18-012)、[F18-013](../features/F18.md#f18-013)、[F18-014](../features/F18.md#f18-014)、[F18-111](../features/F18.md#f18-111) |
| `turn/started` | App Server → RC | 记录进行中轮次及其起点。 | [F12-005](../features/F12.md#f12-005)、[F17-046](../features/F17.md#f17-046) |

### 消息标记（1）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `agentMessage/asyncQuestion` | 消息内标记 | 从代理消息发现非阻塞提问，不是等待正式回包的请求。 | [F15-048](../features/F15.md#f15-048)、[F15-049](../features/F15.md#f15-049) |

### 仅用于探测（2）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `thread/compact/start` | 能力探测 | 检查脚本报告扩展声明，当前产品没有发起入口。 | [F24-105](../features/F24.md#f24-105) |
| `thread/fork` | 能力探测 | 检查脚本报告扩展声明，当前产品没有发起入口。 | [F24-105](../features/F24.md#f24-105) |

### 辅助脚本请求（2）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `account/login/start` | 辅助脚本 → App Server | 只在用户主动启动的本机辅助登录脚本中执行，不经过 Web 工作台。 | [F24-093](../features/F24.md#f24-093) |
| `account/login/cancel` | 辅助脚本 → App Server | 用户中止或超时时只取消这次已经取得标识的登录。 | [F24-093](../features/F24.md#f24-093) |

### 辅助脚本通知（1）

| 原生名称 | 方向或用途 | 职责 | 业务功能 |
| --- | --- | --- | --- |
| `account/login/completed` | App Server → 辅助脚本 | 仅处理本次登录标识对应的结果，重新只读查询账户。 | [F24-093](../features/F24.md#f24-093) |

<a id="migrations"></a>

## 主库迁移和独立个人偏好

主库迁移按版本 1 至 25 排列。第 19 和 21 版仅保留历史结构，其余各版可按功能编号反查。迁移涉及的对象与实现位置见[完整迁移表](../exports/migrations.csv)和[原始记录](../contracts/migrations.jsonl)。

| 主库版本 | 变更 | 业务功能或保留原因 |
| --- | --- | --- |
| 1 | Web 用户、工作区、成员、设备与会话 | [F02-015](../features/F02.md#f02-015)、[F02-021](../features/F02.md#f02-021)、[F03-005](../features/F03.md#f03-005)、[F03-006](../features/F03.md#f03-006)、[F04-001](../features/F04.md#f04-001)、[F04-002](../features/F04.md#f04-002) |
| 2 | 目标、权限授予与审计记录 | [F04-007](../features/F04.md#f04-007)、[F04-008](../features/F04.md#f04-008)、[F05-015](../features/F05.md#f05-015)、[F23-001](../features/F23.md#f23-001) |
| 3 | 批准绑定的约束、凭据库元数据和目标专用凭据 | [F05-012](../features/F05.md#f05-012)、[F05-015](../features/F05.md#f05-015)、[F05-017](../features/F05.md#f05-017)、[F06-003](../features/F06.md#f06-003)、[F06-018](../features/F06.md#f06-018)、[F06-019](../features/F06.md#f06-019) |
| 4 | 环境请求、歧义批准处理与绑定唯一性 | [F05-008](../features/F05.md#f05-008)、[F05-009](../features/F05.md#f05-009)、[F24-121](../features/F24.md#f24-121) |
| 5 | 目标配置修订、连接尝试与候选凭据 | [F05-051](../features/F05.md#f05-051)、[F06-021](../features/F06.md#f06-021)、[F07-012](../features/F07.md#f07-012) |
| 6 | 中央操作记录及所有者索引 | [F23-016](../features/F23.md#f23-016)、[F23-028](../features/F23.md#f23-028) |
| 7 | 用户强制改密标志 | [F02-017](../features/F02.md#f02-017) |
| 8 | 重建中央操作表并保留旧记录，允许待确认状态 | [F23-016](../features/F23.md#f23-016)、[F23-060](../features/F23.md#f23-060) |
| 9 | 操作时间索引、个人偏好、推送订阅、静音及撤权清理 | [F02-036](../features/F02.md#f02-036)、[F05-053](../features/F05.md#f05-053)、[F21-018](../features/F21.md#f21-018)、[F21-023](../features/F21.md#f21-023)、[F22-011](../features/F22.md#f22-011)、[F22-025](../features/F22.md#f22-025)、[F22-026](../features/F22.md#f22-026)、[F23-030](../features/F23.md#f23-030) |
| 10 | 目标保存密码和撤销触发器 | [F05-053](../features/F05.md#f05-053)、[F06-014](../features/F06.md#f06-014)、[F06-016](../features/F06.md#f06-016) |
| 11 | 按 Web 用户隔离的常用提示词表 | [F21-034](../features/F21.md#f21-034) |
| 12 | 控制 Socket 归属策略、声明和释放 | [F05-021](../features/F05.md#f05-021)、[F05-022](../features/F05.md#f05-022)、[F05-053](../features/F05.md#f05-053) |
| 13 | 操作增加原生账号、触发设备及原连接代次 | [F23-015](../features/F23.md#f23-015)、[F23-017](../features/F23.md#f23-017) |
| 14 | 原生交互认领与操作审计关联，按插入和状态变化生成两个触发器 | [F23-002](../features/F23.md#f23-002)、[F23-039](../features/F23.md#f23-039) |
| 15 | 审计流、序号、过期索引和追加清理触发器 | [F23-001](../features/F23.md#f23-001)、[F23-004](../features/F23.md#f23-004) |
| 16 | Web 认证密钥、凭据版本清单及三类存储的版本列 | [F24-057](../features/F24.md#f24-057)、[F24-117](../features/F24.md#f24-117)、[F24-118](../features/F24.md#f24-118) |
| 17 | 账号票据、设备字段、失效回收和邀请约束 | [F02-023](../features/F02.md#f02-023)、[F03-022](../features/F03.md#f03-022)、[F03-024](../features/F03.md#f03-024)、[F03-025](../features/F03.md#f03-025) |
| 18 | 用户离开标志、四类撤销触发器、离开用户及最后管理员保护 | [F03-021](../features/F03.md#f03-021)、[F04-012](../features/F04.md#f04-012)、[F24-123](../features/F24.md#f24-123) |
| 19 | 保留旧本机模式的历史结构，当前入口已移除 | 迁移 19 保留旧本地绑定、操作、偏好导入和来源表，现行服务只允许经 SSH 接入，没有 Local 运行入口。 |
| 20 | 账号找回信息与停用清理 | [F03-022](../features/F03.md#f03-022)、[F03-041](../features/F03.md#f03-041)、[F03-042](../features/F03.md#f03-042) |
| 21 | 保留已下线的工单与工单事件结构 | 迁移 21 保留工单表及索引，在线工单已撤下，公开项目反馈另见 [F24-001](../features/F24.md#f24-001)。 |
| 22 | 批处理清单、成员接纳和未决索引 | [F23-012](../features/F23.md#f23-012)、[F23-018](../features/F23.md#f23-018)、[F23-020](../features/F23.md#f23-020)、[F23-023](../features/F23.md#f23-023) |
| 23 | 目标恢复策略和恢复进度 | [F07-019](../features/F07.md#f07-019)、[F07-032](../features/F07.md#f07-032)、[F07-036](../features/F07.md#f07-036) |
| 24 | 浏览器并发登录仲裁 | [F02-012](../features/F02.md#f02-012)、[F24-122](../features/F24.md#f24-122) |
| 25 | 绑定唯一键改按工作区和所有者隔离 | [F04-009](../features/F04.md#f04-009)、[F24-124](../features/F24.md#f24-124) |

<a id="plan-order"></a>

### 个人库中的计划阶段顺序

在工作计划的首个阶段标题右侧选择顺序，选择后直接保存。系统设置的恢复默认保留阶段顺序。

`settings.planStageOrder` 为 `string`，默认 `reverse`。个人库 `plan_preferences`，以 workspace、user 定位 `stage_order`，不改变主库版本。该偏好独立于主库的 25 次迁移。

| 字段值 | 显示规则 |
| --- | --- |
| `reverse` | 倒序 |
| `forward` | 正序 |
| `unfinished` | 进行中优先，其次未开始和未知，最后已完成。组内按原顺序。 |

- **旧客户端省略字段**　读取现有值后补齐，旧客户端不能重置已有选择。
- **无效输入**　空值、非字符串与其他枚举均拒绝。浏览器缓存不兼容时回退到倒序。
- **同一事务**　[H016](#h016) 在同一工作区和 Web 用户下保存外观、菜单、阶段顺序、手机左滑目标、聊天按钮与修订。菜单保存在 `session_menus`，阶段顺序保存在 `plan_preferences`。见 [F21-089](../features/F21.md#f21-089)、[F21-090](../features/F21.md#f21-090)、[F21-106](../features/F21.md#f21-106)。
- **另一端读取**　[E08](#e08) 只通知修订。另一端按需通过 [H015](#h015) 重新读取。阶段的显示顺序不会改变原生步骤编号、当前阶段和完成数。

对应功能为 [F21-136](../features/F21.md#f21-136)、[F21-138](../features/F21.md#f21-138)、[F21-139](../features/F21.md#f21-139)、[F18-111](../features/F18.md#f18-111)。可用 [W24-784](../interactions/W24-08.md#w24-784)、[W24-785](../interactions/W24-08.md#w24-785)、[W24-786](../interactions/W24-08.md#w24-786) 核对三种选择，用 [W24-788](../interactions/W24-08.md#w24-788)、[W22-224](../interactions/W22-03.md#w22-224) 核对旧客户端保留字段和跨设备更新。

[字段定义与源码位置](../contracts/plan-order.jsonl)保留完整约束，[操作导出](../exports/operations.csv)在 H015、H016 和 E08 行提供三项个人偏好字段的定义。

[返回清单首页](../README.md) · [HTTP](#http) · [通道](#websocket) · [路由](#routes) · [原生协议](#native)

<a id="chat-controls"></a>

### 会话左滑和快捷按钮

[系统设置中的左滑目标](../features/F21.md#f21-140)与[三个快捷按钮](../features/F21.md#f21-141)共用外观修订。[H015](#h015) 读回，[H016](#h016) 提交。实际改动触发同一主体的 [E08](#e08)，只携带新修订。单独改变入口不撤回提醒，也不改变会话权限或 Plan 模式。

| 字段 | 默认与取值 | 行为 |
|---|---|---|
| `settings.chatSwipeLeft` | `plan`（默认）或 `menu` | 手机左滑默认打开工作计划，无法查看时按现有权限打开会话菜单。 |
| `settings.chatButtons` | 默认 `["plan","terminal","planMode"]` | 支持不重复的子集。空列表显式隐藏全部快捷控件。 |

个人库 `chat_controls` 的 `swipe_left` 和 `buttons` 按工作区、用户保存。旧请求缺项时逐项保留，首次使用取默认。非法值、重复项或超过三项的字段拒绝。旧修订冲突不覆盖，任一写入失败整笔回滚。见[字段登记](../contracts/chat-controls.jsonl)和[旧客户端联验](../interactions/W24-08.md#w24-794)。
