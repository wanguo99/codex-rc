# Central 工单中心

## 设计与范围

参考仓库内 `smart_alarm_system` 的 SupportTickets 视图、support 服务与存储迁移，采用独立工单编号、请求人/处理人、分类、优先级、状态、按当前版本更新、回复及处理历史。Codex RC 只有两种平台角色，无需引入参考项目的租户、客户、附件扫描、对象存储和复杂权限模型。旧 Local 单用户模式不加载工单功能；统一 Central 工作台依据 `SessionView.supportTickets` 能力声明显示入口，兼容旧服务。

- 两类用户均可提交、查看自己的工单、补充说明、关闭和重新打开自己的工单。导航栏的[GitHub 提 Issue](https://github.com/wanguo99/codex-rc/issues/new/choose)在新标签页打开仓库的 Issue 模板选择页，不自动带出工单、账号或会话内容。
- 管理员可查询全站工单，按状态、优先级和处理人筛选，受理或显式接手，回复、标记解决、关闭已解决工单及重新打开。
- 状态：`open`（待受理）→ `in_progress`（处理中）→ `resolved`（已解决）→ `closed`（已关闭）。只有当前处理人可以标记解决；其他管理员可显式接手。提交人可关闭自己的未关闭工单；任一管理员在处理视图或提交人可将已解决/关闭工单重新打开，清除原处理人。未关闭工单可回复。
- 文本以纯文本显示，不执行 HTML/Markdown；不读取会话、文件、日志、主机信息或凭证，不自动上传附件。工单内容仅提交人和管理员可读，管理员权限限定在工单业务对象，不产生任何 Codex 环境或会话授权。
- 前端负责表单、列表、分页、历史记录、提示与反馈；后端负责身份、角色和对象校验、状态机、并发约束及存储。每次查询及写入在存储访问内复核有效 Web 会话与当前平台角色；沿用 HTTPS、Origin、设备校验、限流及独立账号标签页。
- SQLite v21 新增 `support_tickets` 和 `support_ticket_events` 两张独立表。工单编号递增，外部 ID 为 UUID。提交人和处理人关联既有用户，事件保存作者角色与时间。工单创建通过提交人和 requestId 去重；状态和回复携带 revision，冲突返回 409，不自动重放写入。状态更新、事件记录与只含操作/对象标识的审计在同一个事务内提交。正常业务无历史删改接口。
- 工单条目持久保留（账号停用或删除不删除历史，目前未提供用户自行删除工单或附件）。使用现有 Central 私有数据库备份/恢复机制。部署前做 v20 检查点和隔离迁移测试；旧 v20 二进制不能直接打开 v21 数据库，因此升级失败时不自动回滚数据库。应使用兼容 v21 的后端回退或者在确认没有任何后续业务写入后按既定备份恢复流程人工核对。

## API

前缀为 `/api/v2/support/tickets`；独立标签页仍经既有 `/api/v2/tabs/{slot}/...` 路由。精确类型见 [OpenAPI v2](api-v2.json)。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | / | scope=mine（默认）或 all（管理员），status、priority；管理员 all 可选 assigned=me/unassigned；limit(1–100)、offset |
| POST | / | requestId、title(1–160)、description(1–5000)、category、priority；两类用户 |
| GET | /{id} | 工单详情 |
| GET | /{id}/history | limit(1–100)、before（排除该 revision，读取更早记录） |
| POST | /{id}/replies | revision、body(1–5000)、side=requester/support |
| POST | /{id}/transition | revision、action=claim/resolve/close/reopen、side |

普通用户无法读取其他人条目（404）、不能访问管理员查询或伪造处理角色（403）；无会话为 401，会话版本冲突或非法状态流转为 409，非法输入为 422。所有文本限长，路由使用 UUID，不接受客户端指定提交人或处理人。
