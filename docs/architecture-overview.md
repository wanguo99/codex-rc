# 架构与协议参考

[项目首页](../README.md) · [完整设计](design.md)

本页说明原生 App Server 接入、HTTP/WS 契约和数据边界。官方协议随版本变化；以当前源码及目标 Codex 版本为准。

[持久认证上下文与工作台请求调度](session-authentication-refactor.md)（AUTH-P0 A0–A5）已完成工程验收及上线。减少前端独立身份查询及启动阻塞，不改变每次业务请求的服务端授权或 SSH 信任边界。真实设备和长稳另列 M7。

## 架构

工作台从 `/` 或 `/login` 启动，使用 `GET /api/v2/deployment` 核对 `apiVersion: 2` 和实际能力。身份与终端授权由后续请求独立核验。新邀请及通知链接使用根路径，保留旧地址供已有链接和已安装的应用打开。[接口调整与升级说明](single-service-implementation.md)

连接管理通过目标 `GET /status` 读取 `connectionEpoch`。活动连接使用会话管理器代次，等待恢复的计划拥有独立代次。工作台在 `POST /disconnect` 的 JSON 中带回该值。服务端先验证登录和目标所有权，在同一事件循环中连续比较代次、登记手动断开并捕获停止对象，之后才等待清理。代次不匹配返回 409，未写入手动断开标记。旧客户端仍可省略请求体或发送空对象，该路径不具备过期确认保护。

自动连接按 connection_attempts 插入顺序读取最后一次手动断开或成功验证。失败尝试不覆盖用户意图，清理过期操作时保留未解除的断开记录。仅明确重连并通过目录核验后恢复自动连接资格。

### 个人设置

<a id="personal-state"></a>

`GET /api/v2/appearance` 和 `PUT /api/v2/appearance` 仅使用服务端核验的工作区和 Web 用户身份。首次读取时，若个人库没有记录，则导入已有的 `appearance-<摘要>.json` 及其版本。此后只更新个人库，版本冲突返回 409。尚未保存时返回版本 0 和空设置。普通读取不请求写锁。个人库读写在工作线程执行，外观接口最多并发 4 个请求。写入取得个人库写锁后重新核验 Web 登录，再比较版本并提交。

个人库位于 服务端私有目录，文件名为主数据库文件名加 `.personal.sqlite3`。单独备份或迁移主库时，另用 SQLite 在线备份或停服复制个人库及尚未导入的 JSON。主库快照不包含这些数据。回退旧程序会读取旧 JSON，无法看到新设置。

`GET/PATCH /api/v2/targets/{target_id}/threads/{thread_id}/reading` 核验当前登录、目标授权、连接代次、原生账号作用域和会话范围。按账号作用域、目标、会话和归档状态隔离。只保存轮次和消息标识、页数、段落及布局偏移。清除位置后保留空版本，防止旧设备离线写入覆盖新进度。阅读版本独立于置顶、排序和已读状态。关闭同步后服务端拒绝读写，返回 409 和 `READING_SYNC_DISABLED`，不删除已有进度。版本冲突返回 `READING_POSITION_CHANGED`，只允许在获取新版本后提交此间新的滚动操作。连接或账户已变化时不重放。

### 设备恢复的授权与调度

v2 目标路径的 `POST /recovery` 只接受当前所有者，按 `connectionEpoch` 和 `expectedRevision` 比较后更新。默认 legacy，disabled 取消等待和正在验证的自动连接，保留健康连接。切回默认或选择 enabled 时校验当前有效登录与设备绑定。开启还要求连接在线、存在已验证的保存凭据，核对当前原生身份。schema 23 的 `target_recovery` 仅存不可变绑定和原生身份的组合摘要、凭据版本引用、策略、最近操作和恢复进度。恢复副本比对策略和连接尝试记录，发现差异拒绝放行。

服务端启动或所有者重新认证时，从真实有效登录中选取相同工作区和所有者的设备。扩展调度沿用 active、recovering、SSH 传输和原生目录校验，分派前比较前次操作、代次、凭据和限流。短暂失败后逐次退避，快速窗口后等待约 120、300 秒并加入 0–10 秒抖动，五分钟五次的限制优先。无登录则暂停，未启用的目标不参与开机调度。连接详情的进度由实际 SSH 认证、固定启动命令和校验阶段提供。

标准后台缺失的两平台判据与首次接入一致。恢复代次在启动前原子写入占用，启动后再检查授权。进程中断只允许重新核验，不重放已占用的启动。稳定至少 30 秒后再次断线可开启新一轮。验证目录与原生身份后才发布，身份变化或不可核验时不得自动恢复。未登录和 API Key 模式只能区分认证模式，无法核实提供方密钥的实际持有者。

[服务组装](../backend/codex_rc/server/services.py)在注册路由前构造仓库、认证、连接、两类读取预算和操作服务，检查共享依赖指向及预算独立性。HTTP 与 WSS 安装器显式接收所需对象，事件安装器返回订阅计数、更新通知和观测入口。既有探针与进程通知使用的 app.state 字段仅引用同一组对象。新业务代码直接声明依赖。

[应用生命周期](../backend/codex_rc/server/web.py)按资源启动顺序登记清理。已启用的观测任务先结束，连接关闭后停止恢复任务，最后核对日志并关闭写入器。启动或关闭中途异常时仍执行剩余清理。

```mermaid
flowchart TB
    Browser["Codex RC 工作台"]
    Browser -->|"HTTPS / WSS · v2"| RC["Codex RC · 独立 Web 身份"]
    RC -->|"经核验的本机 SSH · 固定 Unix Socket"| LocalDaemon["本机共享 Codex App Server"]
    RC -->|"经核验的 SSH · 固定 Unix Socket"| RemoteDaemon["Linux 共享 Codex App Server"]
    RC -->|"经核验的 SSH · 固定官方代理"| WindowsDaemon["Windows 原生共享 Codex App Server"]
```

| 接口 | 数据和操作范围 |
| --- | --- |
| [HTTP v2](api-v2.json) | 已授权工作区、运行环境、连接代次和原始 Thread ID，事件按已认证设备订阅 |

HTTP 契约标注公开路由、会话 Cookie、设备头、可信 Origin 及授权范围。请求失败可按 `requestId` 排查，写入结果未知时按原 `operationId` 核对。单目标读取暂不可用时保留其他目标；连接代次失效时重新读取授权快照。CI 使用 `scripts/check-api-compat.py` 对比上次线上构建的路径、参数、请求体和响应字段，再核对当前生成物。

服务端每次连接发送当前可用目标的完整版本表，删除缺席目标的缓存，代次改变时重新读取目标。客户端必须使用 `/api/v2/events`，同时发送 `codex-rc-v2` 和与登录匹配的设备子协议。设备绑定连接通过 `transcript.subscribe` 选择会话，同一条连接只订阅一个会话；服务在每次投递前独立核验该设备、目标归属及连接代次，只从已加载的原生缓存发送有限快照和文本后缀。客户端启用轮末开关时以 `activity: true` 订阅当前轮次的最近 8 个执行项，按缓冲区快照更新。记录中的读取、列目录和搜索分类来自原生 `commandActions`。已完成执行项若标记输出截断，前端依次通过原有只读接口补齐，切换会话或关闭开关会取消读取。切换或重连时建立新快照，文本和命令输出增量均不刷新控制目录。[事件契约](events-v2.json)

**工作台回到前台**

浏览器从隐藏转为可见、从前进后退缓存恢复或重新联网时，优先复用当前设备绑定的 WSS。已关闭的连接立即重建。浏览器仍将连接标为 `OPEN` 时，工作台发送仅带序号的 `workbench.ping`。服务端按设备限流，重新核验登录和设备后用 `workbench.pong` 回显同一序号。探测不改变正文订阅，也不调用 Codex。重复唤醒事件合并为一次在途探测。约 2 秒无匹配响应就丢弃旧连接并重新订阅当前选择，旧连接迟到的消息和关闭事件均失效。

已接入会话的控制响应可带 `inputVersion`。普通发送仅在控制响应声明 `serialMessages` 且有版本时指定 `followCurrent: true`，预检时可采用正在执行的轮次及其最新输入版本。显式重试和指定轮次操作不随预检改投。服务端在原生消息分派前再次比对。签名绑定当前 Web 用户、工作区、设备、角色、目标、连接代次、会话、移除代次、最近已知轮次、活动轮次及输入时间。原生账号仍在写入前独立核对，账号变化作废代次。普通输出增量不改变版本。没有可靠原生通知时不能识别所有终端竞争。省略字段的旧请求维持原操作指纹、互斥与预期轮次检查。

带 `followCurrent` 的普通消息必须携带 `inputVersion`，按工作区、所有者、目标、连接代次和线程在 RC 内存中串行提交。每组最多 4 个请求（含正在提交的一条），等待进入提交阶段最多 10 秒。等待期间不持有数据库事务或原生写锁。仅当入队时设备版本及轮次匹配、相同会话对象仍有效且最近轮次是该组已成功提交的轮次时，才允许按当前状态重新固定发送边界。活动轮追加，空闲时新开。以原始请求计算操作指纹，派发前复核新边界和当前授权。前序结果未知仍由操作日志阻止后续写入。仅排队内的请求不会在进程重启时恢复或重放，审批和结构化回答不进入此队列。

最后一个已认证工作台断开后，服务端停止该工作区的定期扫描，继续复用健康 SSH。距最近一次成功扫描 30 秒后，旧快照失去授权效力。此时原生目录可能仍显示会话已加载，控制接口只返回只读状态。`GET /api/v2/targets/{target_id}/threads/{thread_id}/control` 的 `attachmentPending` 仅用于提示已加载会话正在核验或订阅。工作台在同一目标和连接代次收到新版本时优先核对选中会话，不等待历史分页。输入和审批仍取决于各自的服务端权限与原生状态检查。

服务端的所有目标包括本机均须先完成 SSH 主机身份核验与用户认证。Linux 通过 SSH StreamLocal 打开目标用户已有的控制 Socket：

```text
${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock
```

在 SSH 通道内使用 WebSocket 承载 JSON-RPC 消息；RC 进程不直接连接本机 Codex Socket。代理对浏览器提供经过认证的 HTTP 和 WebSocket 接口，不直接暴露 Codex 内部协议。

第一阶段优先支持共享 Daemon 中的会话。其他独立 App Server 或 `--no-daemon` 进程不能假定可以实时接管；未来可考虑对已经纳入 tmux/PTY 管理的终端提供兼容模式。

## App Server 接入

| 功能 | 协议方法或事件 |
| --- | --- |
| 发现已加载会话 | `thread/loaded/list` |
| 查询当前账户的统一元数据目录 | `thread/list`（`currentAccountOnly`、`recency_at`、`useStateDbOnly`） |
| 获取会话信息与历史 | `thread/read`、`thread/turns/list`、`thread/items/list` |
| 接入会话实时事件及恢复未加载会话 | `thread/resume` |
| 核对工作目录、创建空白会话 | `fs/getMetadata`、`thread/start` |
| 运行状态变更 | `thread/status/changed` |
| 流式回复 | `item/agentMessage/delta` |
| 命令与文件修改审批 | `item/commandExecution/requestApproval`、`item/fileChange/requestApproval` |
| 权限审批与用户提问 | `item/permissions/requestApproval`、`item/tool/requestUserInput` |
| 交互完成 | `serverRequest/resolved` |
| 发送消息或补充指令 | `turn/start`、`turn/steer` |
| 中断当前任务 | `turn/interrupt` |

<a id="protocol-evidence"></a>

**QA-02 协议证据（2026-12-20）**。本机 CLI 0.179.0 分别导出普通与实验性 schema。下表区分协议声明、模拟测试和已有实测。当前维护部署各 SSH 目标的实际共享后台版本未重新查询。

| 范围 | 0.179.0 静态核对 | 运行证据及边界 |
| --- | --- | --- |
| 目录与会话 | 两套均声明 `thread/loaded/list`、`thread/list`、`thread/read` | [0.173.0 隔离握手](central-m2-transport.md)和[0.179.0 临时空线程](multi-device-coordination-plan.md#initial-capabilities)分别验证有限路径 |
| 活动与输出分页 | 两套均有 `thread/turns/list`、`thread/items/list`，只有实验性声明 `thread/items/read` | [历史回环夹具](../tests/test_history_read_budget.py)使用模拟 App Server。按实际 data 数组的条目引用检查计时字段，不能从类型名称推断兼容 |
| 流式文本 | 两套均有 `item/agentMessage/delta` 和 `thread/status/changed` | [Linux 双端历史实测](release-checklist.md#linux-live-sync)验证原生增量和完成同步，未据此推断其他平台版本 |
| 审批与问答 | 两套 ServerRequest 均声明命令、文件、权限审批和结构化问答，ServerNotification 有 `serverRequest/resolved` | [并发交互夹具](../tests/test_commercial_writes_interactions.py)使用模拟请求，未处理真实审批 |
| 额度 | 两套声明 `account/rateLimits/read` 和 `account/rateLimits/updated` | [0.175.0 只读复核](usr-local-deployment-handoff.md)仅核对轮次和额度，不代表已验证实际发送 |
| Windows 代理 | SSH、固定 CMD 命令及默认 Socket 不属于 JSON-RPC schema | [传输测试](../tests/test_transport.py)核对受限代理路径。Windows 真机冷启动和重启恢复待验 |

**2026-12-20 本地 CLI 0.179.0 静态核查**。使用临时目录分别运行 `codex app-server generate-json-schema --out "$dir/base"` 和 `codex app-server generate-json-schema --experimental --out "$dir/experimental"`，对比两个目录下的 v2 定义。未连接任何后台。以下字段只说明协议形状，不证明具体设备、提供方或空白线程接受这些操作。

| 定义 | 普通 schema | 实验性 schema |
| --- | --- | --- |
| ThreadStartParams | 有 cwd、model，无 effort、reasoningEffort、permissions | 增加 permissions，与 sandbox 互斥，仍无 effort 或 reasoningEffort |
| ThreadStartResponse | 有 cwd、model、reasoningEffort | 另有 activePermissionProfile |
| ThreadSettingsUpdateParams | 未生成 | 包含 threadId、model、effort、permissions，描述作用于后续轮次 |
| TurnStartParams.effort | 作用于本轮及后续轮次 | 同左 |
| ThreadSetNameParams | threadId、name | 同左 |

[初始配置验收](multi-device-coordination-plan.md#initial-capabilities)仍需按实际目标核验。普通发送不为新建会话注入 effort。

具体方法及字段以目标 Codex 版本的协议定义为准。早期实现参考 0.173.0 生成的实验性协议 schema，更新版本的核验范围见上表；新会话尚无已持久化历史时会先显示元数据，随后自动重试实时订阅，不创建替代会话。

### 删除范围与占用检查

单项删除弹窗按需 GET `/api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics`。只读检查前后核实目标、代次、原生账号，返回可核验的关联项和去重计数。未核验的关系不返回详情。结果仅供展示，DELETE 提交时重新核验。原生 [Codex 0.180.0 删除处理器](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/app-server/src/request_processors/thread_delete.rs) 支持一次提交 `threadId` 和 `savedSideChatIds`。RC 限定所有附属均符合直接挂载、同源分叉、来源为 `tui_side_chat` 三个条件，要求精确匹配全部勾选，阻止未确认子树、活跃引用和越权操作。原生拒绝后不改为逐个删除。

### 按轮次和数据量读取历史

偏好与阅读位置共用每目标 2 个、全局 16 个处理名额。短时突发最多等待 750 ms，等待队列上限为每目标 4、每用户 8、全局 32。偏好 GET 收到明确短时重试提示时沿用原身份及期限最多重试两次，写入不重放。仅实时缓存中有相同图片标记、已授权读取结果为空列表时，服务器等待 150 ms 和 400 ms 各补读一次。浏览器按会话和原生消息身份临时保留最多 10 张已发送图片，切换会话或成功取得远端预览时释放。


`thread/resume` 的初页和缺页回退只取最新一轮元数据（`notLoaded`）。正文按 `turnId` 逐轮读取。最新轮读完、字节和时间预算允许时，用原生游标补前两轮。每次订阅给历史读取最多 2 秒，单次扫描为多条订阅合计预留最多 4 秒的历史预算。超时或读取失败时保留实时订阅。未加载会话仍须用户主动恢复。

同一 SSH 连接最多另开一个复用的只读历史通道，使用同一固定 Socket 或固定 Windows 代理。首次发出项目查询前对照两端原生账户。该通道不订阅、不接收人工审批职责、不启动后台。原生接口没有按字节切分文本的参数。`thread/items/list` 首批最多 4 项，按紧凑 UTF-8 JSON 大小调整后续批次，最多 16 项。图片延迟读取，按轮读取正文时延迟成功命令和 MCP 的部分输出。每次预取以 2 MiB 为目标，在完整原生页边界停止，最后一批可能超过目标。32 MiB 的 WebSocket 上限保持不变。发生 1009 时只在独立历史通道上以相同游标缩小只读批次。单项仍超限时停止，不重放订阅、写入或审批。

聊天页 `GET /api/v2/targets/{targetId}/threads/{threadId}/transcript` 首屏返回最新一轮。`prefetchOlder` 为真且有 `nextCursor` 时，前端呈现首屏后只自动补读一次，最多再取两轮。签名游标绑定用户、工作区、目标、连接代次、会话和归档视图，单轮没读完时先续读该轮。每页最多 30 条文字消息，内部展示投影预算为 256 KiB。实时展示缓存按每会话 2 MiB 紧凑 JSON 修剪，单轮最多 250 项，全缓存另有 1,000 项保护阈值。保留最新轮、进行中轮和待处理请求的必要标识，独立审批上下文不随正文淘汰。

发送确认后优先等所选会话的实时回显，目录仍由工作台事件和常规刷新更新。回显迟到或缺少实时连接时，有限补读该会话的最新记录。相同轮次和消息 ID 用于衔接，已完成的轮次不因陈旧增量退回运行中。空的实时快照不会清除已显示的正文。若最新页没有共同消息且服务端允许预取，可沿新游标补读一页。仍无共同消息时，保留原记录与独立的新片段，在中间提供「加载中间记录」。两侧衔接后再移除缺口，旧记录仍用原来的向前分页游标。切换身份、目标、代次或会话时重新核验，不跨作用域复用正文。

实时输出来自 `item/agentMessage/delta` 原生通知，选中会话的 WSS 只传输新文本或有限重连快照，与已加载历史按原 turn/item ID 合并。待处理交互仍独立查询。目标版本原生项目列表没有按消息类型筛选参数，代理有界读取并过滤，工具日志/Diff 不随默认聊天投影发送到浏览器（待审批上下文除外）。历史轮次首次展开“执行记录”时调用 `GET /api/v2/targets/{targetId}/threads/{threadId}/turns/{turnId}/activity`；前端每次请求 30 项，用户可继续分页。重新打开时只显示最近一页，不重放已加载的旧页。极长或工具密集的历史经过有界扫描后可能返回少于 30 条文字，可继续向上分页。

审批使用独立于聊天历史的完整上下文（单个请求 JSON 预算 256 KiB）。命令使用原始审批请求提供的完整文本；常规命令缺少工作目录时，仅在同一 Thread、Turn 和 Item 的原生执行项与原始命令完全一致时补齐目录，不用历史文本替代审批命令。网络审批按 Codex 0.173.0 的原生请求显示目标主机、协议与申请原因，不强制要求命令和工作目录；仅提供原生支持的本次允许或拒绝选项。文件修改审批保留每个文件的操作类型、路径、移动目标和完整 Diff；缓存缺失时按请求范围只读补查 `thread/items/read`，不加载整段历史。真正缺少上下文、超过完整展示预算或不支持的审批仍禁止批准。所有授权目标共用这一处理流程，任何审批都必须由用户手动确认。

### 新建会话的目录来源

- `GET /api/v2/targets/{target_id}/directories` 保留当前账号的历史工作目录和已核验的本次新建目录。使用这一入口创建时，服务端仍会在当前账号的目录中核对路径。
- `POST /api/v2/targets/{target_id}/directory-tree` 是只读操作。首次在请求体中提交 `connectionEpoch`，服务端复用当前目标的 SSH 连接打开 SFTP，读取主目录。进入子目录或跳至上级时提交返回节点的 `directory` 令牌。只读取一层，不执行 Shell 命令，不返回文件内容或文件名，也不从服务进程的本地文件系统取值。
- `POST /api/v2/targets/{target_id}/directories` 仅接受当前连接代次、父目录导航令牌和单级名称。校验归属、路径、目录类型、列出权限和在线连接后，通过 SFTP 独占新建子目录并返回该目录页面。禁止在根目录或盘符根目录下创建。SFTP 路径校验和创建无法原子锁定父目录。响应丢失时刷新父目录核对，客户端不自动重试写入。
- 单次读取限 12 秒、8,192 个原始条目，路径限 64 层、4,096 字节。按目录名排序，每页最多 80 个子目录。续页提交同一目录和 `cursor`，服务端重读当前层并核对名称摘要，目录变化时拒绝拼接。导航、分页和目录选择使用不同签名用途，绑定 Web 身份、设备、工作区、SSH 目标、连接代次及路径。只允许访问指定会话的环境不开放目录浏览。
- `POST /api/v2/targets/{target_id}/threads` 对浏览选择使用 `cwd` 和对应的 `directoryToken`，在发送前再次核验签名、SFTP 规范路径、目录类型及可列出权限。两种来源都要通过 Codex 的 `fs/getMetadata` 检查，并在 `thread/start` 发送边界重新核对授权。只提交工作目录，沿用操作 ID 去重，不启动任务。目录选择与 Codex 打开目录由不同协议完成，无法保证跨进程原子锁定。

## 技术选型

| 模块 | 初始选型 |
| --- | --- |
| 后端代理 | Python、FastAPI |
| 前端 | Vue 3、TypeScript |
| 本地通信 | WebSocket over Unix Socket、JSON-RPC |
| 浏览器通信 | HTTP API、WebSocket |
| 持久化 | SQLite（应用自身状态，按需引入） |
| 部署 | 单一 Web 服务，前端静态资源由后端托管，支持 systemd |

会话状态栏的「权限模式」按该会话工作目录读取 Codex 提供的命名配置。所有者可以在已同步的空闲会话或无待处理交互的运行中会话里选择官方允许的命名配置并显式应用到后续轮次；不会改动正在执行的轮次或绕过当前审批。模式不可应用时显示具体原因。

## 会话读取与展示的职责边界

- `SessionManager` 统一持有连接、状态、请求生命周期及读取授权；`session_history.SessionHistory` 通过该管理器完成只读分页、消息与执行记录投影、时间补齐及分段内容。历史与实时文本共享原生完成耗时计算，不引入新的传输或授权入口。
- 服务端的 `server/catalog.py` 负责 HTTP 只读视图与游标，`server/events.py` 单独负责设备绑定 WSS、所有者/工作区共享事件源、连接代次及释放。每次投递仍独立验证身份、设备和目标；实时投影模块不持有额外权限。
- `server/controls.py` 校验 HTTP 输入和 Web 身份，并将操作冲突映射为现有 API 错误。`server/operation_execution.py` 负责账户与连接代次复核、原生动作和发送边界。`server/operation_journal.py` 管理操作防重、结果落库、审计及按账户隔离的结果读取。
- 会话摘要和动作校验从 `ThreadFacts` 读取原生状态、附接、任务与待交互事实。异步提问可显示待处理提示，未核验的审批会阻止直接输入。归档范围由获授权的原生目录确认，写操作继续执行各自的实时复核。
- `SessionManager` 只采纳当前 App Server Socket 的原生事件。附接时保留主通道的订阅和轮次元数据序号。独立历史读取不会推进实时事件边界。未被快照覆盖的项目事件仍回放，审批请求及终端确认即时处理。
- Web 工作台持有一份 `useTranscriptReader`（选择范围、分页、实时尾部和滚动状态）。`WorkspaceTranscript.vue` 只负责渲染该读取器及当前会话上下文，原 DOM 滚动引用仍归读取器所有；消息、执行记录及工作耗时组件不直接创建网络连接。
- `sessionInspector.ts` 封装消息查找、历史定位、详情及分段执行内容加载，只接收 `WorkspaceReadPort` 与既有读取器。切换 Thread 或归档视图清除检查窗口和查找状态，所有远端读取仍经该读取器的 `scopedRead` 核对当前会话与连接代次；不建立独立缓存或连接。
- 后端历史读取专项测试位于 `tests/test_session_history.py`；实时文本及检查/查找浏览器断言分别位于 `frontend/tests/live-transcript.mjs`、`frontend/tests/session-inspection.mjs`，由完整工作台回归调用。


## 会话列表与分页的职责边界

- `sessionCatalogStore.ts` 将当前授权目录投影为以目标、epoch、threadId 标识的会话行，集中保管恢复项及输入时间缓存，按存活连接作用域回收缓存。
- 未归档、无搜索条件的历史首页按当前 Web 用户、工作区、目标和已核验原生账号读取置顶。缺少的 ID 在授权范围内通过一次定向 `thread/list` 补齐，最多 100 条，保留原分页游标。补查失败时沿用原目录。不同 RC 账号即使使用相同 SSH 用户，偏好也分别保存。
- `sessionListStore.ts` 维护唯一筛选项、搜索防抖、排序、目录分组、折叠、未读与拖动候选，不发出 API 请求。置顶和普通会话分别分组，独立折叠。首次展示该连接的列表时，最多等待 250 毫秒以应用置顶顺序。偏好尚未返回时，用户仍可打开已授权的会话。读取继续进行，收到匹配当前账号和连接代次的结果后再应用置顶顺序和阅读位置。账号暂时无法核验或首次读取失败时，`preferencesStore.ts` 在 30 秒后的下一次常规刷新中重查，核验成功后采用服务端保存的偏好，不回写临时选择。
- 搜索时 v2 适配器并行读取原生标题匹配页和普通目录页，分别保留两路游标，在同一目标及连接代次内去重。多词查询用最长词检索标题，再由 `sessionSearch.ts` 按字段核对所有关键词。
- 列表正文搜索仅在点击时调用已授权的单会话 `history-search`，可选参数 `keywords` 默认关闭，保留会话内原有的连续文本查找。游标签名绑定匹配模式。列表只在内存保留首个命中片段和分页状态，换词、切换筛选或卸载会取消旧查询。
- `sessionPaginationStore.ts` 拥有每目标游标请求、在途取消及已加载页深度；只通过工作台注入的只读页端口获取数据，通过既有身份与连接范围判断后合并。刷新、查询变化、身份失效与卸载仍取消旧请求；明确拒绝交给工作台清除目标及待办。原活跃优先策略和默认历史页大小不变。
- `sessionReorderStore.ts` 统一鼠标、触屏及方向键排序控制，仅允许同一目标/epoch/目录分组和置顶层级的候选之间排序；通过既有偏好写入回调执行，不增加原生写入入口。置顶优先于交互提醒。有交互提醒的会话不参与手动排序。
- `SessionWorkspace.vue` 继续负责全局刷新、事件、身份、作用域撤销及跨组件协调；续页与周期刷新共享 `mergeCatalogPage`，重复 ID 保留前页内容，拒绝不同连接代次或未推进的游标。活跃页先返回时保留目录筛选。历史页限流、超时或服务暂不可用时，只有通过当前授权检查、连接代次与查询一致的未加载行可临时沿用。保留已读页深度，重试从首页重建游标。
- `frontend/tests/session-list-store.mjs` 独立模拟上述控制模块，保留原完整浏览器回归与 AUTH-P0 性能基准。CI 运行 `npm --prefix frontend run test:session-list`。

## 会话操作与待交互控制

- `sessionBatchStore.ts` 维护批量选择、候选资格、同一设备/连接代次限制、操作结果及筛选变化后的选择清理；只经既有生命周期与偏好端口执行人工确认的操作，只有已确认结果交给工作台更新目录。
- `sessionManagementStore.ts` 负责单会话管理菜单、创建目录选择、归档/恢复/删除确认与操作核对的 UI 状态。复用 `useLifecycle` 的预检、操作 ID、待核对记录和写入准备门槛；会话 ID 和恢复命令的复制仍调用原身份核验回调，没有新增独立认证请求。工作台负责已确认结果的目录、草稿、选择和跨面板更新。
- `sessionInteractionStore.ts` 维护按设备/epoch/会话/请求标识的待交互索引、横幅和会话内展示状态、拒绝范围及增量读取取消。完整刷新与独立待办读取保留原 revision/完整性/身份核验；展示和已读状态独立，关闭提示并不确认请求。原 `InteractionDock` / `InteractionCenter` 仍负责明确人工选择，`useCommands` 仍负责原生请求核对、操作幂等与提交，不新增自动应答机制。
- 控制模块不直接获取用户凭据或构造原生 RPC。共享工作台仍是全局身份、连接、授权目录与事件的协调者。原 `test:session-list` 增加上述三个模块的隔离回归，所有写入使用合成端口。
- 工具栏、会话和审批仍使用统一工作台。`viewport.ts` 提供可视区域测量、事件订阅与逐帧调度。工作台及审批浮窗以布局比例处理键盘避让，账户菜单按缩放后的可视区域定位。

测试模块化入口、合成夹具与分域执行命令见[测试体系](testing.md)。

<a id="额度耗尽后的消息发送"></a>

### 原生异常与下一轮输入

会话控制接口的可选字段 `quotaRecovery` 仅用于已订阅、允许直接输入、无进行中轮次且无阻塞交互的 `systemError` 会话。最近一轮必须明确为 `failed` 且原生 `error.codexErrorInfo` 为 `usageLimitExceeded`。控制视图按共享后台的额度窗口返回 `waiting`、`unavailable` 或 `ready`，其他情况为 null。原生会话状态独立保留。

额度信息只用于提示。对所有原生 `systemError`，下一条手动输入均走现有 `turn/start`。保留登录、目标、账户、连接代次、直接输入能力、活动轮次、待交互、输入版本与回执检查。有最新轮次记录时重新核对原生轮次边界，其他设备已推进时拒绝过期操作。RC 不强制改变状态，不自动重试或唤醒历史线程。

HTTP 记录和选中会话的 WSS 投影都在失败轮次上提供可选 `failureMessage`。只转发原生错误首行的有界纯文本摘要，剔除 HTML、响应体和疑似敏感内容。按轮次 ID 合并后只在最后一块渲染一次。缺少安全摘要时显示通用失败提示，不把错误伪造成助手消息。


### 浏览器登录与 schema 24

登录页面在同源 Web Lock 中读取 auth/session，服务端下发浏览器上下文 Cookie 和登录版本。登录提交 X-RC-Login，在 SQLite 写事务内校验版本、检查已有登录、创建新设备并推进版本。登录凭据与浏览器上下文均为部署端口区分的 Secure、HttpOnly、SameSite=Strict 主机 Cookie。受保护 HTTP 强制核对 X-RC-Device，登出响应不清 Cookie，以免迟到覆盖新登录。跨页通知仅触发用户界面清理与服务端复核。Web Locks 不可用时不能创建未经协调的登录。旧槽位路由已删除。

从 v23 升级须停写、保留匹配程序及私有备份，使用隔离恢复目录升级，核对并切换。迁移使旧设备和 Web 凭据失效。回退前必须在恢复副本撤销所有旧登录并核实拒绝，不能直接恢复仍有有效登录的历史快照。新库若有需保留写入则保持停写并保全两库。

### 独立 SSH 终端

服务端的 `ssh_terminal_enabled` 缺省关闭。启用即允许获授权用户使用可复用的已验证 SSH 凭据建立独立 PTY，操作能力由 SSH 服务端与操作系统决定。同服务账号仍核对配置的 Web 所有者、回环主机公钥、账号和固定 Socket，并另行执行 SSH 认证。专用 WSS 的设备子协议、控制帧和二进制流见 [events-v2.json](events-v2.json)。一个会话有 4 个受管编号。每个 Web 用户并发终端连接上限为 4，服务共 32 个，已脱离的远端终端不占 SSH 连接名额。慢端直接施加背压，输入或输出阻塞超过 10 秒断开，30 分钟无输入关闭。只审计主体、目标、启停和固定结果，不记录正文。Linux 目录由服务端读取，作为编码数据传给固定启动程序，确认起始目录前不开放输入。回退时 ready 的 cwd 为实际登录目录，directoryIssue 为固定原因说明，远端错误原文不会作为终端指令输出。终端不调用 Codex 写操作。

终端 WSS 的 open 帧携带 slot 时启用能力探测。Linux 在专用的 SSH 连接上执行固定 tmux 控制操作，使用由服务端密钥、Web 所有者与工作区、固定 SSH 绑定、目标、原生账号、会话及终端编号生成的独立 tmux socket 名称。未登录及 API Key 模式额外绑定连接代次。探测失败不降级。只有明确未安装 tmux 或原生 Windows 才使用临时 PTY，旧页面未携带 slot 时仍按临时 PTY 处理。服务端不接收任意控制命令，不扫描用户其他 tmux 会话。slot 为 0 时选择首个已存在会话，否则创建首个。指定编号 1 至 4 接回时须匹配该编号的随机实例；新建必须是空编号。close、客户端丢失及空闲超时只释放本次连接，end 帧才会在重新核验授权、原生账号及实例后结束确切的远端会话，不自动重放。连接期间只以有限频率查询受管窗格的前台活动，结果仅送给该终端，不持久化输入与输出。

## 设备通知

服务端从已授权会话的原生请求、异步提问和轮次结束事件生成类别。内存队列最多 128 条，按目标、连接代次、会话、类别和事件标识去重，最多保留 2048 个标识。不轮询历史或自动连接，超过 60 秒的队列事件不再投递。发送前核验在线连接、账号、会话、待处理状态、设备与订阅，用户可关闭任一类别。个人设置 `mutedSessions` 在 Web 账号和工作区内按目标及会话生效。两种推送通道发送前和通知链接打开时均核对勿扰状态。工作台继续同步原生消息与待处理请求，展示时过滤勿扰会话的提醒。服务停止后不补发。

个人设置写入在同一事务内比较新旧勿扰列表。提交后，服务端使变更会话的旧投递任务和通知链接失效，保留事件去重记录。取消勿扰后不重放旧通知。已经交给外部供应商的请求无法撤回。

同一 Web 账号和工作区的工作台通过设备绑定的 WSS 接收 `mutes.changed`。事件只携带个人设置版本号。浏览器从 `GET /api/v2/appearance` 读取当前设置，合并读取期间到达的版本变化。核对期间保留未变化的提醒，暂缓新增提醒，读取失败时借助已有刷新周期重试。系统设置编辑器按打开时的版本提交，旧草稿不能覆盖其他设备刚保存的勿扰列表。

Web Push 使用服务端生成的 VAPID 密钥与加密载荷，只访问固定推送服务。设备订阅和可选 Bark 密钥在数据库中加密保存，设备撤销时级联清理。Web Push 返回 404 或 410 时移除无效订阅。单台设备在本地校验订阅或生成载荷失败时，保留订阅，重新核对发送条件后尝试已配置的 Bark，并继续处理其他设备。供应商接收不保证终端展示。

Service Worker 在展示自动 Web Push 前，使用同源登录、设备标识和 `X-RC-Notification-Check: display` 请求 `GET /api/v2/notifications/open/{ticket}`。服务端核对设备前台状态、通知范围和勿扰设置。审批和提问还必须匹配原来未提交的请求标识。手动测试通知不含会话凭据，只核验设备。点击已显示的通知仍要核验授权、连接代次与勿扰，允许打开已经处理完交互的会话。随机定位凭据绑定账号、工作区、设备和原始事件，仅在当前进程保留，最多 2048 个、24 小时。

会话级仅保留 `mutedSessions`。旧客户端的 `popupExceptions` 字段只用于兼容读取，返回空列表。仅缺少勿扰字段且默认全局前置的旧存档沿用原勿扰迁移规则。升级和回退时需保留与程序版本匹配的个人设置备份，旧版严格校验的设置模型可能拒绝新增字段。
