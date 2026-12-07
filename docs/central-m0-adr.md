# M0 架构决策记录（ADR）

> 历史设计/实施记录：2026-12-07 已进一步决定 Central 所有目标仅通过 SSH，旧本机 Unix Socket 直连及独立 Local/combined 均已退役。当前规范以 [README](../README.md)、[维护重构计划](maintenance-refactor-plan.md) 及[本机 SSH 接入](central-local-target.md)为准。

基线 Git 6865ca0，Codex CLI 协议目标 0.173.0，当前实际 6201 为单用户 HTTPS 口令服务。以下为后续实施约束，不是已开放多环境能力声明。

## ADR-01：显式双部署形态

- 新入口以 `python -m codex_rc --mode local|central` 选择不可在运行时更改的形态。已有无参数入口仅保持 local 兼容，不自动转为 central；显式参数与 CODEX_RC_MODE 不一致时拒绝启动。
- local 使用现有单账户/设备认证及本机 Socket，保持 v1 API、用户级服务、界面和原生规则；现有 SSH-only 入站模式仅属于 local。
- central 独立应用实例和身份适配层，使用 v2 API，不挂载 local 的无目标写接口，不默认探测或接管中心机 Codex。Web 用户账户与后续 Linux 目标身份分离。
- 两者由普通 Linux 用户运行，不要求 sudo。是否在注销后运行由系统用户服务策略决定。实际模式切换保持旧服务可回退，需用户明确授权。

## ADR-02：存储及身份

- local 私有配置及现有 DB 保留；central 使用独立私有目录、中心 DB 和随机会话摘要密钥，不复用旧访问口令作为中心用户密码。
- 中心 DB 使用独立应用标识和事务迁移，不直接把历史单账户 DB 打开为中心库；旧偏好/操作需在 M7 确定所有者及本机目标绑定后显式迁移。启动无账户或无已授权目标时不自动创建隐式管理员/连接。
- 首个管理员只由本机明确引导命令创建，后续普通账号须管理员授权。密码使用现有锁定 cryptography 包提供的 Argon2id PHC 实现（当前环境 51.0.0 已确认支持 derive/verify PHC），不自制密码算法；M1 检查实际依赖、KDF 参数和并发预算。
- 平台角色与工作区、对象授权独立。默认仅个人工作区，平台管理员没有隐式读取其他用户目标/会话/凭证的能力；禁用账号及撤销设备立即撤销其会话。

## ADR-03：对象及协议

- 统一业务 SessionRef = {targetId, threadId}；所有中心查询、操作、事件与缓存再绑定服务端认证确定的工作区/用户作用域。
- SessionManager 作为单目标内核；M2 注入传输工厂，M4 构建按目标的 RuntimeContext。不混合不同目标的连接代次、对象锁、账户缓存和操作回调。
- 远端连接必须仅到已批准身份的指定控制 Socket；主机身份确认、凭证绑定、可撤销及无任意命令/转发优先。M2 用隔离测试环境验证真实握手与协议，若目标支持性未知则保持关闭，不自动采用不安全替代方案。
- 远端目录核验不得使用中心机 Path；仅已确认候选 cwd 才允许创建。0.173.0 本地协议 schema 已列出 fs/getMetadata，语义与受限使用仍待 POC。

## ADR-04：阶段安全与验收

- M1 中心仅用户/目标元数据和授权基础，无真实目标建连、Codex 读写或隐式会话管理；M2 使用隔离 fixture。M4 的双目标/双用户读隔离 Gate 通过之前不开放中心写。
- 每阶段实际测试、文档、提交/推送，再开展后续。原有 6201 不自动切换；真实 SSH 目标、持久化秘密及生产迁移须明确授权。
- 自动审批、裸 RPC、通用 Shell、任意主机探测/连接均不在范围内；永久删除测试只使用假数据。开发代理启停不能中止现有 Codex 会话。

## 现有模块及迁移清单

API 清单由基线 docs/api-v1.json 生成，以下迁移分类仅供设计。

| 方法 | v1 路由 | v2 迁移归属 |
| --- | --- | --- |
| GET | `/api/v1/account` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/account/limits` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/account/usage` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/auth/login` | Web 用户/设备 |
| POST | `/api/v1/auth/logout` | Web 用户/设备 |
| POST | `/api/v1/auth/pair` | Web 用户/设备 |
| GET | `/api/v1/auth/session` | Web 用户/设备 |
| POST | `/api/v1/auth/ssh` | Web 用户/设备 |
| GET | `/api/v1/capabilities` | 中心健康/授权目标诊断 |
| GET | `/api/v1/devices` | Web 用户/设备 |
| POST | `/api/v1/devices/pairings` | Web 用户/设备 |
| DELETE | `/api/v1/devices/{device}` | Web 用户/设备 |
| GET | `/api/v1/diagnostics` | 中心健康/授权目标诊断 |
| GET | `/api/v1/health/live` | 中心健康/授权目标诊断 |
| GET | `/api/v1/health/ready` | 中心健康/授权目标诊断 |
| GET | `/api/v1/operations/{operation_id}` | 用户+目标操作归属 |
| GET | `/api/v1/preferences` | 用户+目标作用域 |
| PATCH | `/api/v1/preferences` | 用户+目标作用域 |
| DELETE | `/api/v1/push` | 用户+目标作用域 |
| GET | `/api/v1/push` | 用户+目标作用域 |
| POST | `/api/v1/push` | 用户+目标作用域 |
| GET | `/api/v1/saved-threads` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/state` | 授权目标快照/聚合 |
| GET | `/api/v1/threads` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/scan` | 授权 targetId 对应领域服务 |
| DELETE | `/api/v1/threads/{ident}` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}` | 授权 targetId 对应领域服务 |
| PATCH | `/api/v1/threads/{ident}` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/archive` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/children` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/compact` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/fork` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/goal` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/history-search` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/interactions` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/interactions/{key}/responses` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/interrupt` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/items/{item_id}` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/messages` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/models` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/queue` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/queue` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/queue/reorder` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/queue/start` | 授权 targetId 对应领域服务 |
| DELETE | `/api/v1/threads/{ident}/queue/{item_id}` | 授权 targetId 对应领域服务 |
| PATCH | `/api/v1/threads/{ident}/queue/{item_id}` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/resume` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/settings` | 授权 targetId 对应领域服务 |
| PATCH | `/api/v1/threads/{ident}/settings` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/transcript` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/turns` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/turns/{turn_id}/activity` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/threads/{ident}/turns/{turn_id}/items` | 授权 targetId 对应领域服务 |
| POST | `/api/v1/threads/{ident}/unarchive` | 授权 targetId 对应领域服务 |
| GET | `/api/v1/workspaces` | 授权 targetId 对应领域服务 |

其他共享作用域：

| 库/模块 | 现状/迁移要求 |
| --- | --- |
| Auth SQLite | remembered、devices、audit、operations、rc_metadata、schema_migrations；central 使用独立 schema 标记、users、workspaces、成员/授权、devices/sessions |
| Preferences | preferences 表按旧账户范围；旧偏好不自动分配，中心用户/目标/账户归属后迁移 |
| Push | push_subscriptions、mutedThreads、通知 threadId；中心授权目标引用 |
| sessions.py / domain.py | states、verified、created_here、removed_at、event seq、pending、read scope 均为单目标内核 |
| rpc.py | 单独 transport、waiters、seq、ping/close 生命周期 |
| usage.py / workspaces.py / lifecycle.py / queue.py / history_search.py | 按目标 RuntimeContext 实例化、账户 epoch 和预期状态校验；远端 cwd 核验受限 |
| App.vue | selected/current/detail、drafts、outgoing/imageDrafts、readingOverrides、quickThread、lifecycleDialog、sessionDrag、saved/catalog/followingLatest 等按 SessionRef 分区 |
| sessionCatalog / preferencesSync / quotaStore / api.ts | 目录、搜索、偏好、账户及操作缓存需附授权目标；保留原操作 ID 及代次保护 |
| notifications / PWA / ThreadDetails / StatusBar | 深链接、缓存、目标及授权代次，旧页面不能读取其他账户的数据 |
| tests | 基线 82 项单元/集成、浏览器 fixture；M1 增加 A/B 用户及同 ID 反例，M2 fake/local/隔离 SSH，M4 多目标事件，M5 隔离写及模拟删除 |
