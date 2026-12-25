# AUTH-P0 A0：认证调用清单、性能基线与迁移放行审计

- 日期：2026-12-07
- 源码/行为基线：`9b47a82` / 已上线后端及前端 `09fb4ea5cc7a`。SSH-L1 已交付，本阶段仅新增审计、自动验证及计划证据，不改变生产认证、业务流程、凭据、API 或数据库。
- 上位设计：[持久认证上下文与工作台请求调度](session-authentication-refactor.md)。A0 通过后先实施 A1 协调器，**不得直接全局移除 verified**；A2/A3 才按功能迁移普通读写核验，A4 优化首屏。

## 1. 前端完整身份调用盘点

新增 [AST 审计脚本](../frontend/tests/auth-call-inventory.mjs) 读取生产 TypeScript 及 Vue script/setup（排除生成的 API 类型），锁定 [调用预算](../frontend/tests/fixtures/auth-call-budget.json) 中的函数级位置和上限。默认不自动重写预算；后续仅允许减少现有重复调用，新身份协调器等正当入口需显式记录及审查。它用于治理已知调用形式，不是用于授权的代码安全边界，别名和动态路径仍需代码审查与浏览器请求计数。

A0 基线共 **43 处调用/接口引用、30 个函数级位置**，其中直接 `.identity()` 3 处，旧 `verified()` / `props.verify()` 36 处，会话接口字面或路径前缀 4 处。下表不把定义、模板属性、类型引用和普通接口重复计为网络请求。

| 模块及函数 | 位置计数 | 处理阶段 | 不得删除的原职责 |
| --- | ---: | --- | --- |
| `RcApp.readIdentity` | 1 直接 identity | A1 | 启动/登录/强制改密/过期后的真实 Web 身份读取；未知身份不得自动沿用 |
| `RcApp.verifyCentral` | 1 直接 identity | A1 接入协调器、A2/A3 迁移调用者 | 核对预期身份并同步平台角色；管理面板降权时关闭 |
| `SessionWorkspace.verified` | 1 直接 identity | A1 先转由协调器，A2/A3 拆除普通网络核验 | 同步比较根页面身份、取消和注销；不是简单返回 true |
| `SessionWorkspace.refresh`、`restoreOpenSession`、`refreshChangedPending` | 5 旧核验 | A2/A4 | 目录查询、按设备进度、当前目标代次、已验证快照及选中历史恢复；不能全局删除授权/版本判断 |
| `SessionWorkspace.readPreferences`、额度读取回调 | 3 旧核验 | A2 | 偏好作用域、额度目标及代次，后台读不能覆盖新身份 |
| `SessionWorkspace.writePreferences` | 2 旧核验 | A3 | 目标、账户范围、偏好版本/CAS，写入后迟到结果保护 |
| `SessionWorkspace.loadOperationHistory` / `reviewHistoryOperation` | 4 旧核验 | A2/A3 | 历史当前账号/target 与明确人工核对；未知操作不重放 |
| `SessionWorkspace.copyCurrentId` / `copyManaged` | 3 旧核验 | A2（特殊） | 本地剪贴板复制没有必然的业务请求作授权证据。先建立可靠身份/目标失效与当前上下文保护；Socket 查询保留显式范围核验，网络未知时拒绝未核对的复制 |
| `SessionWorkspace.read`（目录选择）/ `scan` | 3 旧核验 | A2/A3 | 已授权目录、目标代次，扫描只按用户动作执行 |
| `transcriptStore.load` / `scopedRead` | 2 旧核验 | A2 | 最近页、历史分页、搜索、详情、工具执行内容；保留选中范围、分页游标、归档、epoch、迟到结果及取消 |
| `commandStore.refresh` / `submit` / `inspectInteractions` | 3 旧核验 | A2/A3 | 鲜活控制状态、完整审批请求等价比较、当前 pending/turn、操作记录、确认结果、禁止重复发送 |
| `lifecycleStore.inspect` / `submit` / `submitBatch` | 6 旧核验 | A2/A3 | 每个已授权对象的生命周期状态、当前操作记录、批量同目标限制、删除保护、幂等和用户确认 |
| `CentralTools.refresh` / `mutate` / `showSecret` | 5 旧核验 | A2/A3 | 目标/设备/管理员视图实际角色、授权及近期确认；`showSecret` 显示邀请/恢复码的独立身份/角色保护不能作为普通读直接省略 |
| `CentralAdapter.identity` / `deployment.supportsAccountTabs` / `api.request` / `useLogout.exchange` | 4 路由引用 | A1/A4（允许的身份入口） | 分别是实际会话读取、无凭据能力探测、请求头例外和同设备注销结果核对；不等于四次请求 |

源码精确位置及数量以 JSON 清单为准。业务组件不得新增直接 identity 网络读取；A1 迁移时允许协调器这一明确入口，保留仍依赖旧核验的功能直到各阶段安全放行。A5 再清理所有普通业务的旧网络调用。

## 2. 服务端入口及响应范围审计

### 2.1 HTTP/WSS 认证权威

A0 对 OpenAPI v2 的 **80 个路径、97 个 HTTP 方法** 逐项与 Python 路由声明核对。新增 [静态入口约束](../tests/test_auth_route_gate.py)：

- 88 个普通/受保护业务方法直接调用 `require(request)`，其中管理员端点具备 admin 标志，管理员写入、SSH 登记、显式连接及凭据操作具备近期认证；初始改密的专门例外保持不变。
- 9 个特殊方法：deployment、health/live、health/ready、auth/session、auth/login、auth/logout、auth/register、auth/recover、auth/account-tickets/consume。公开能力与登录/恢复具有其独立契约；session 和 logout 从真实 Cookie 获取身份，logout 保留预期设备比较，不能将它们理解为普通业务免认证。
- WSS `/api/v2/events` 独立核验真实 Cookie、可信 Origin、匹配设备子协议，并在循环与分发时重新检查当前身份、授权与目标连接代次。普通 HTTP 并不从 WSS 继承授权，SSH 在线不代表 Web 会话有效。
- 生成契约无改变。静态 AST 仅确认入口形态；运行时授权依赖现有测试和新增用例，不宣称静态扫描证明所有路径无漏洞。

| 功能/接口组 | 权威校验及返回保护 | 迁移要求 |
| --- | --- | --- |
| 登录、改密、确认、注销、公开注册及恢复 | [web.py](../backend/codex_rc/central/web.py)、[accounts.py](../backend/codex_rc/central/accounts.py)、[auth.py](../backend/codex_rc/central/auth.py)、[tab_sessions.py](https://github.com/wanguo99/codex-rc/blob/273c4cdc6d0ff1048cb1d9228ecdb73d748352a6/backend/codex_rc/central/tab_sessions.py) | Cookie 路径与 tab slot 对应；按真实 Cookie 认证，预期设备绑定，密码确认及过期/撤销不变。注销请求结果未知时同设备核对继续保留。 |
| 设备、工作区、账号、用户管理、邀请、工单 | web/accounts/[support_tickets.py](https://github.com/wanguo99/codex-rc/blob/5ff1cda44cc23fb38ee9db8c8974fc2c565e22c3/backend/codex_rc/central/support_tickets.py) | 实际角色、工作区、用户/工单归属及近期密码确认；管理员不能读取其他用户设备上的会话。用户列表及密钥/邀请码均不得由旧身份响应覆盖。 |
| 目标、登记、连接、凭据、通知 | [environments.py](../backend/codex_rc/central/environments.py)、[connections.py](../backend/codex_rc/central/connections.py)、[registry.py](../backend/codex_rc/central/registry.py)、[notifications.py](../backend/codex_rc/central/notifications.py) | Web 真实身份、本人绑定、连接及凭据版本、固定主机身份、近期认证；保存凭据恢复仍受 SSH-L1 边界。通知及普通 GET 不建立新授权。 |
| 聚合/目标目录、目录分页、历史、活动和详情、模型/额度 | [catalog.py](../backend/codex_rc/central/catalog.py) | 每次读取经 require、owned、reader；异步读取退出时再次检查实际 Web 设备、entry 及 epoch；聚合结束逐目标+主体再核对。带范围的游标验证，原生目录按当前账户约束。 |
| 偏好及提示词 | [preferences.py](../backend/codex_rc/central/preferences.py)、web | 偏好从当前连接取得实际账户范围，异步读取后核对连接和授权，事务要求实际取得的版本和 scope；提示词按真实账户及个人工作区。 |
| Control、interactions、operation history、生命周期与模型权限写入 | [controls.py](../backend/codex_rc/central/controls.py)、[sessions.py](../backend/codex_rc/sessions.py) | require + 目标/当前作用域、操作记录和连接代次；发送前在有效 entry 上再次核权。原生审批、命令状态、完整上下文和生命周期安全比对仍必需。 |
| 多设备、事件、流式文本 | [events.py](../backend/codex_rc/central/events.py)、[runtime.py](../backend/codex_rc/central/runtime.py) | valid Web device 同一 owner/workspace、当前目标代次、订阅会话；共享目标 transport 不共享浏览器权限。原生文本/版本只能应用到所选范围。 |

返回形状不能统一假设为所有端点都有 epoch。例如 transcript、control、interactions、target page、pending、preferences 带可核对目标/epoch；模型、额度、项目历史搜索、活动/原文等部分返回没有全部目标字段，现有 adapter 另读 pending index 验证代次或使用稳定操作 ID/账户作用域。A2/A3 应逐接口核对，并保留这些**业务范围核对**；不把它们与冗余 auth/session 混淆。API 请求层 `X-RC-Device` 是一致性标识，不是凭证，始终以服务器 Cookie 主体为权威。

### 2.2 新增运行时反例

原 CatalogTests 新增两项（M6.2 后移至 [CatalogAuthorizationTests](../tests/test_central_catalog_authorization.py)）：

1. 合成已授权账号在没有额外浏览器 auth/session 前置 GET 的情况下直接读取目录、pending、transcript、control、interactions、operation list、偏好及额度；有效同设备成功，设备标识不一致拒绝，另一所有者拒绝。错误设备的合成消息写入在到达原生前被拒绝。
2. 暂停合成原生消息读取，在同一所有者另一合法 Web 设备仍在线、SSH 连接仍复用时撤销发起浏览器设备。释放迟到读取后原设备不得获得正文，后续请求 401；另一设备继续正常只读访问同一目标。

另复用现有双账号/同 threadId、WSS Origin/设备绑定、旧连接代次、撤权发生于发送前、未知操作拒绝重放、初始密码、权限/凭据及真实回环 SSH 专项。测试全部使用合成 Web 身份与模拟原生协议，不触及真实用户会话。

## 3. A1 放行条件及明确阻塞项

A0 审计结论：业务 HTTP 认证原本就在服务端，独立前端 /auth/session 确有重复，不需要把后端认证改成一次授权永久有效。可进入 A1，但不能跳到 A2/A3：

- `CentralAdapter.identity()` 当前读取成功时会调用 `bindCentralDevice`；多个调用者并行及迟到响应对当前绑定可能产生影响。A1 统一生命周期、同代次 single-flight，先比较期望身份，再发布绑定；取消、登出、身份替换必须立即失效旧代次和请求。相同设备的近期认证刷新不应重建无关工作台，密码/角色撤销需保持现行保护。
- 请求层已有 scopeGeneration 与 X-RC-Device，但 `/auth/session` 本身用于读取当前 cookie 身份而不依赖旧设备头。A1 保持该有意例外，并禁止普通组件自行 rebind、把登录 cookie/别的标签页身份应用到旧数据。
- 后端入口 401 与读后撤权产生的 403 含义不同：不得将所有 403 当作退出或忽略撤销。A1 明确错误分流、身份与目标状态机；必要时补身份专属错误分类的协同契约，不通过放宽服务端核验减请求。
- WSS 已验证设备，前端恢复仍须结合当前世代和已验证快照，连接断开不能自动认定用户退出；合并恢复读取并保留网络未知期间的写入禁用。
- 本地剪贴板、敏感管理码显示与无完整返回范围接口是特殊迁移点。必须证明等效的当前身份/业务作用域保护后方可迁移；保留现有鲜活对象及原生状态检查。
- A1 上线前测试登录/强制改密/注销、两标签页隔离、账号替换、迟到身份结果、弱网恢复；A2 读取和 A3 写入继续在对应阶段逐步收紧计数。不能把 A0 的较宽测量预算当作最终目标。

## 4. 固定性能夹具

`npm --prefix frontend run build && npm --prefix frontend run test:auth-baseline` 使用当前生产构建、独立浏览器、仅回环静态服务器及被路由拦截的合成 API/WSS。真实 tab slot 登录后选择 east 的会话；两个目标有相同 threadId 但不同 epoch。刷新期间无原生写入。每个 API 可人为增加 0、120、150ms；慢目标场景只对 west 待处理索引额外增加 1500ms。120ms 场景还在健康目标发送一条合成消息、在另一独立目标执行一次明确人工审批并断言各只有一次模拟写入。

浏览器记录从导航到工作台、健康会话行及原会话消息挂载的 DOM 时点；消息首次显示后固定观察 600ms，统计本页 API 已启动、已完成及其中身份请求数。fetch 观察器仅保存本地请求起始时间和是否身份读取，不记录 URL、头、请求体或内容。审批打开从模拟原生版本通知到卡片挂载，提交从点击准备到标题卸载；消息从点击准备到 POST 响应，操作计数含同时间段的并发背景请求。完整挂牌测量不等于单纯 adapter 调用；真实原生确认等待、公网传输和真机性能不包含在内。默认每组 3 轮，可用 `RC_AUTH_BASELINE_SAMPLES=1` 进行简短跨浏览器验证。后续阶段用同一夹具测量；时间值报告中位数与 P95，不把 CI 调度抖动作为绝对时延保证。

（A0 实测数据及验收记录见下节。）

## 5. A0 实测结果

2026-12-07 Chromium 三轮固定夹具。表内时间单位 ms，P95 为仅三样本的最近秩最大值；用于同夹具对照，不作稳定性能分位结论。API 数量窗口截至恢复消息挂载后 600ms；启动数和完成数单列。

| 场景 | 工作台中位数 / P95 | 健康会话行中位数 / P95 | 原会话消息中位数 / P95 | 启动 API / 身份 | 完成 API / 身份 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0ms | 281 / 298 | 331 / 348 | 404 / 427 | 39 / 15 | 39 / 15 |
| 120ms | 507 / 516 | 1028 / 1038 | 1696 / 1703 | 37 / 14 | 35 / 13 |
| 150ms | 570 / 570 | 1208 / 1210 | 2024 / 2028 | 37 / 14 | 35 / 13 |
| 150ms + 慢目标额外 1500ms | 567 / 575 | 1207 / 1216 | 3524 / 3528 | 32 / 12 | 31 / 12 |

消息挂载样本：404（427/396/404）、1696（1691/1696/1703）、2024（2011/2028/2024）、3524（3524/3528/3521）。慢目标仍阻塞原会话恢复约 1500ms；此问题归 A4，A0 不声称已改善。

120ms 合成业务操作三次样本：

| 路径 | 中位数 / P95 | 启动 API / 身份 | 完成 API / 身份 |
| --- | ---: | ---: | ---: |
| 日常消息：点击准备至 POST 响应 | 769 / 773 | 7 / 1 | 5 / 1 |
| 另一会话审批：版本通知至卡片显示 | 666 / 682 | 19 / 6 | 18 / 5 |
| 审批：点击准备至已确认卡片卸载 | 576 / 585 | 14 / 4 | 12 / 3 |

这些窗口包含业务并发背景读取，不能把每个身份请求都归于点击动作；使用启动数避免漏记仍在途的重复身份请求。Firefox 与 WebKit 各完成每场景一轮及两种模拟写入的回归；不以其单样本与 Chromium 中位数比较。代码实际冻结当前行为，A2/A3 通过后将稳定普通操作的额外身份请求预算从现有基线降至 0，再独立验证 A4 的慢目标隔离和首屏指标。

## 6. 验收及交接

- 新增前端函数级身份预算、浏览器身份/启动测量、后端全路由入口静态约束及两项真实服务框架+合成原生授权反例；全部纳入 CI（后端 unittest discover 自动发现）。
- Chromium 12 轮、Firefox/WebKit 各四轮通过；所有合成业务写入均符合一次发送及正确目标/代次，无实际会话操作。
- 239 项后端全量测试（96.784 秒）、14 项前端领域、5 项静态保留、Ruff、前端类型/格式/构建及调用预算检查通过。生产源码及 API 合同未改动；本次干净构建 112 个文件与当前线上构建逐字节一致。测试与计划更新不需要发布运行时或重新连接 SSH。
- 下一阶段 A1：建立唯一页面身份协调器、请求绑定/世代、single-flight、退出/异常恢复；保留全部必要的原有业务核验直到 A2/A3 替换。不启动无关 UI、长稳、真实会话写入或生产迁移。
