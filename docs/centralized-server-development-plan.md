# Codex RC 中心服务化、多运行环境与多用户开发方案

> 历史设计/实施记录：2026-12-07 已进一步决定 Central 所有目标仅通过 SSH，旧本机 Unix Socket 直连及独立 Local/combined 均已退役。当前规范以 [README](../README.md)、[维护重构计划](maintenance-refactor-plan.md) 及[本机 SSH 接入](central-local-target.md)为准。

> 状态：**M0–M1 已通过、M2 隔离开发验收通过；M3-01/02 内部基础已开发；实际远端部署及 M3–M8 总体待验收**。未通过验收的能力不是已实现功能声明。
> 源码基线：Git 7ff99bb（SSH-only 私有 Unix 传输认证），现有 1.0.0-rc.4 开发代码，Codex CLI 0.173.0 协议基线。当前 6201 开发部署为单环境 HTTPS 口令模式。本文不切换服务、不修改 SSH/FRPC 配置、不接触真实 SSH 凭证。

> 中心模式的个人环境归属、首登空工作台及 SSH 验证流程以[账户与运行环境设计](central-account-environments.md)为准。第 4.3 节的共享角色仅作历史方案记录。

## 1. 项目定位与范围

将 Codex RC 演进为同一套代码支持的两种长期部署形态：当前 Linux 用户直连（local）和多用户、多运行环境中心服务（central）。中心模式的用户登录 Web 平台后，管理本人与被明确授权的多个 Linux/Codex 环境；local 模式继续直接使用当前用户的 Codex Socket。两种形态均以普通非 root 用户运行，不要求 sudo、不需要全局管理进程，也不通过启动参数扩大 OS 权限。

坚持现有项目的核心约束：用户继续正常使用原生 Codex CLI；RC 仅作为官方共享 App Server 的额外客户端；不另起 Codex Daemon、不修改原生会话文件或安全策略、不实现通用远程 Shell。

| 优先级 | 交付范围 |
| --- | --- |
| P0 基础 | 独立 Web 用户账户、个人工作区、目标级权限、明确的目标登记、SSH 凭证与主机核验、现有单用户直连作为一等模式 |
| P1 MVP | 本机及 SSH 远程传输，密码与专用密钥认证，至少两个环境的隔离目录/聊天/事件、环境筛选、移动端支持 |
| P2 完整功能 | 在多环境架构下迁移原人工交互、恢复、创建、生命周期、模型、队列、通知、批量管理及共享偏好 |
| P3 商用候选 | 安全复核、凭证轮换、容量/长稳、备份恢复、迁移回滚、部署与验收文档 |
| 后续 | 团队共享、OIDC/SSO、短期 SSH 证书、外部密钥服务、跨节点 Worker；不使首版过度复杂 |

明确不做：公开注册即允许连接任意机器、任意 SSH 转发/远程命令接口、文件管理器、秘密导出、自动审批、自动执行真实 Codex 任务、未经授权接管其他用户的环境。**所有永久删除验收继续仅使用模拟数据。**

## 2. 现有架构与迁移影响

### 2.1 基线组件关系

以下图依据基线源码 web.py、sessions.py、rpc.py、auth.py、config.py、__main__.py 和当前部署模式。可选 SSH-only 模式是保护原单机 **Web 入站** 的通道，并非中心服务到远端 Codex 的 SSH 出站连接。

```mermaid
flowchart TB
    B["手机 / 电脑浏览器"]
    subgraph H["单一 Linux 用户环境"]
        W["FastAPI web.py<br/>单应用 / 设备认证"]
        A["Auth + SQLite<br/>操作 / 偏好 / 推送"]
        S["Lifecycle / Queue / Usage / Workspaces<br/>HistorySearch"]
        M["单一 SessionManager<br/>状态、pending、epoch"]
        R["AppServer rpc.py<br/>本机 Unix WebSocket"]
        D["共享 Codex Daemon"]
        C["原生 Codex CLI"]
        W --> A
        W --> S --> M
        W --> M --> R -->|JSON-RPC| D
        C --> D
    end
    B -->|"HTTPS / WSS（当前口令模式）"| W
    B -.->|"可选 SSH 私有 Web 转发"| W
```

### 2.2 源码核查

| 基线模块 | 现状 | 重构要求 |
| --- | --- | --- |
| backend/codex_rc/config.py、__main__.py | 单 Socket、允许列表、工作目录；token/ssh 两种部署 | 增加独立中心模式，不能用中心机 UID 或 CODEX_HOME 推断远端权限 |
| web.py:create_app | 单个 Manager、Lifecycle、Queue、Usage、Workspaces、Preferences、Push | 通过统一授权解析每个目标的 RuntimeContext，不再共享全局可变业务实例 |
| sessions.py:SessionManager.run、rpc.py:AppServer.connect | 直接构建本机 AppServer、unix_connect | 注入 Transport / factory，保持单目标状态机语义 |
| auth.py:Auth、Identity | 单口令、设备角色、记住登录及本机 SSH-only 身份 | 新 Web 用户、工作区、设备、目标权限；两层认证解耦 |
| operations.py、web.py:execute | 操作 ID / 设备归属，单 Manager 断线回调 | 操作绑定用户、工作区、目标、会话、动作；仅受影响环境标记未知 |
| preferences.py:Preferences.scope | 主要依赖核验后的 Codex 账户 | 增加 RC 用户和环境作用域，相同 Codex 账户不共享其他用户偏好 |
| usage.py:Usage.cached | 单 Manager epoch 缓存 | 按目标和账户隔离模型/额度，不直接求和 |
| workspaces.py:Workspaces.catalog/start | 从授权会话取得 cwd 并用本机 Path 校验 | 远端 cwd 不等于中心文件系统路径；只能核验授权候选目录 |
| notifications.py:Push | 设备、裸 Thread ID 静音/链接 | 加入目标及用户授权，撤权后停止推送 |
| schemas.py、docs/api-v1.json | 56 个 HTTP v1 操作有契约 | 新环境化 API v2、统一游标和事件作用域，保留单用户直连的稳定接口 |
| frontend/src/App.vue | 单一 state/selected/detail，草稿和临时消息按原始 ID | 按目标+会话分区；拆出 store 管理路由、代次、缓存 |
| sessionCatalog.ts、quotaStore.ts、preferencesSync.ts、api.ts | 单目录/额度/偏好/设备操作缓存 | 按目标及身份切换隔离，撤权及时清理 |
| ssh_transport.py | 本机 Web 入站 Unix Socket 的 UID 核验 | local 模式可继续采用该安全入站方式；新增独立的出站 SSH 传输，不混用 |

现有 ThreadState、Pending、消息投影、生命周期、人工审批及 UI 组件优先复用，避免推倒重写。依据 [数据一致性审计](data-consistency-audit.md) 与 [扩展验证记录](extension-validation.md)，最近历史验收为 82 项 Python 测试及三浏览器回归。本次为设计文档，不等同重新完成基线测试。原分叉/手动压缩功能不得因架构变更而自动开启。

## 3. 目标系统架构

### 3.1 总体架构

```mermaid
flowchart TB
    B["手机 / 电脑浏览器"]
    subgraph Hub["中心服务：独立非 root Linux 账户"]
        API["FastAPI v2 + Vue 3<br/>Web 用户认证 / 统一 API"]
        Registry["Target Registry<br/>环境 / 目标授权"]
        Supervisor["Runtime Supervisor<br/>连接生命周期 / 资源预算"]
        Events["Event Hub<br/>授权订阅 / 目标事件"]
        DB["元数据库<br/>用户 / 目标 / 操作 / 偏好"]
        Vault["独立凭证库 / 主密钥"]
        R1["RuntimeContext A<br/>Manager + 领域服务"]
        R2["RuntimeContext B<br/>Manager + 领域服务"]
        API --> Registry --> DB
        API --> Supervisor
        API --> DB
        Supervisor -->|"受限凭证引用"| Vault
        Supervisor --> R1
        Supervisor --> R2
        R1 --> Events
        R2 --> Events
        Events --> API
    end
    subgraph A["批准的服务器 A / Linux 用户 A"]
        S1["现有 sshd"]
        D1["现有 Codex Daemon<br/>私有控制 Socket"]
        C1["原生 CLI A"]
        S1 -->|"指定 Unix Socket"| D1
        C1 --> D1
    end
    subgraph B2["批准的服务器 B / Linux 用户 B"]
        S2["现有 sshd"]
        D2["现有 Codex Daemon<br/>私有控制 Socket"]
        C2["原生 CLI B"]
        S2 -->|"指定 Unix Socket"| D2
        C2 --> D2
    end
    B -->|"HTTPS：RC 用户认证 / WSS"| API
    R1 -->|"SSH：环境 A 受限通道"| S1
    R2 -->|"SSH：环境 B 受限通道"| S2
```

服务器侧不必安装完整 Web RC。优先验证经 SSH StreamLocal 连接到目标已授权私有 App Server Socket 的方案；明确绑定的本机目标仍使用 LocalUnixTransport。如果目标 SSH/协议版本无法安全完成，评估同用户轻量受限 Agent，职责仅限身份/目录核验及特定协议接入，不提供 Shell、任意文件或命令能力。实际传输选型由 M2 隔离 POC 决定，不能预设库或远端版本一定支持。

### 3.2 组件边界

```mermaid
flowchart LR
    Q["HTTP / WSS 请求"]
    Z["用户 / 工作区 / targetId 授权"]
    G["Runtime Registry"]
    X["RuntimeContext<br/>targetId + epoch"]
    S["领域服务"]
    M["SessionManager"]
    R["AppServer 协议适配"]
    L["LocalUnixTransport"]
    T["SshTransport<br/>指定目标 Socket"]
    Q --> Z --> G --> X --> S --> M --> R
    R --> L
    R --> T
```

两个 Transport 按已登记目标互斥选择，不是同时对两个后台发送业务请求。

| 模块 | 职责 |
| --- | --- |
| Identity / Authorization | RC 用户、登录设备、成员资格、目标能力及统一撤销 |
| TargetRegistry | 环境元数据、已核验主机身份、Linux 登录用户、Socket、配置修订 |
| CredentialVault | 凭证创建、加密保护、限定使用、轮换/销毁，仅内部接口 |
| Transport | 受限连接建立/关闭；客户端不能调用任意 SSH 命令或转发目标 |
| RuntimeSupervisor | 按目标构造 RuntimeContext，状态、重连、限额、关闭与资源释放 |
| RuntimeContext | 该环境独立的 RPC、Manager、Usage、Queue、Lifecycle、Workspaces、History |
| EventHub | 按工作区及目标授权分发，快照/增量、背压、撤权处理 |
| Repository | 事务、数据作用域、迁移、幂等、审计与备份 |

第一版采用模块化单体 FastAPI + Vue + SQLite，不引入不必要的微服务；待容量验证后再确定 Worker/PostgreSQL。控制域内对同一已验证运行环境保持唯一活跃管理运行时；不因浏览器打开窗口或读取历史启动新的 Codex 进程。

### 3.3 双部署模式与显式启动参数（重要修订）

两种模式都是正式支持的产品形态，**不是将单用户模式逐步淘汰或作为临时兼容**。启动时明确选择部署模式，不能通过网页设置切换成更高权限的模式。用户无 sudo、无管理全局服务的权限，或者目标不支持 SSH 转发时，仍可独立使用 local 模式。

| 维度 | local：单用户当前环境直连 | central：多用户、多环境 |
| --- | --- | --- |
| 运行位置 | 运行 Codex CLI 的当前 Linux 用户环境 | 任意受信中心服务器上的普通用户/服务账号 |
| Codex 接入 | 当前用户的一个明确本机 Unix Socket | 已授权 LocalUnixTransport 或各目标 SSH 私有通道 |
| Web 登录 | 独立单用户 Web 账号与设备管理，兼容旧 RC 口令或既有 SSH-only 私有入站（按明确配置选择） | 独立 RC 用户账号、工作区/目标授权；不会把 SSH 登录当 Web 登录 |
| 用户管理 | 单一拥有者及授权设备，不强制搭建多用户账号体系 | 多 RC 用户、独立目标绑定与隔离 |
| SSH 出站和凭证库 | 不需要、不初始化远端凭证库 | 每目标连接和独立凭证 |
| UI | 现有会话列表与聊天布局，不强制添加环境管理操作 | 额外显示运行环境、连接绑定、用户管理及环境筛选 |
| 部署成本 | 最小，普通用户即可启动其自身服务 | 可由普通用户独立运行；建立目标关系仍需既有 SSH 授权及网络条件 |
| 功能维护 | 所有既有核心会话管理均长期维护 | 相同领域能力，受各环境实际协议及权限门控 |

目标启动接口（**计划项，当前版本尚不支持该参数**）：

```bash
# 仅管理运行服务的当前 Linux 用户，不启动中央用户管理或出站 SSH
PYTHONPATH=backend .venv/bin/python -m codex_rc --mode local

# 支持独立 Web 用户和多个明确授权的运行环境绑定
PYTHONPATH=backend .venv/bin/python -m codex_rc --mode central
```

- 统一在进程启动入口解析 mode，建议使用 --mode local|central；systemd 用户服务、安装脚本、开发命令及 doctor 显式记录所选模式。若提供环境变量配置，须与启动参数一致，冲突则拒绝启动。新部署入口要求明确选择；既有无参数入口在迁移期间只能保持 local 行为，升级工具明确补写 local 后验收。不存在自动切换至 central 或失败后回落为无认证。
- mode 决定运行时构造、路由、身份适配、数据存储和 UI 能力，不是单纯的前端开关。local 从运行用户和明确配置的 Socket 建立唯一目标，须核验 Socket 实际归属与当前非 root UID 匹配，不允许添加其他 Linux 用户或远程目标；central 才加载多用户授权、目标 registry 和出站 SSH/凭证设施。
- 同一套领域逻辑、HTTP 类型、协议适配、消息组件和 RuntimeContext 复用；local 可将当前本机环境映射为唯一内部目标，保持原生 Thread ID、既有 v1 API 及用户习惯。避免维护两份核心实现。
- 两种模式均不需要 sudo。local 使用已有用户级进程运行方式、私有配置目录及用户有权访问的 Socket；central 也是普通用户服务，SSH 连接受各目标授权，不自建或控制系统级 SSH 服务。服务是否在用户注销后继续运行取决于实际系统用户服务策略，部署前核对，不假定有系统管理员权限。
- 同机多个用户可各自独立运行 local 实例，配置、Cookie、DB、监听地址/端口必须分离；默认开发端口仍固定 6201，冲突明确报错，需要多实例时由用户显式选择端口，不自动回退。
- local/central 的私有数据和认证作用域独立，Cookie 不互换。切换部署模式不是升级必经步骤，只能通过显式启动参数和经批准的迁移/回退流程实施。诊断和健康接口仅返回非敏感模式信息；未授权请求不能读取实际用户/环境清单。

后续所有阶段必须同时验证适用的 local 与 central 形态。local 不依赖中心功能的安装或授权，不因中心服务故障而停止自身正常使用。

## 4. 两层认证、权限和凭证

### 4.1 身份模型

| 身份 | 来源 | 用途 |
| --- | --- | --- |
| RC userId | 独立 Web 账号 | 登录、工作区、目标授权、设备与操作归属 |
| Linux 登录身份 | 目标 sshd 真实认证；本机为明确绑定身份 | 访问授权 Socket，受原系统权限约束 |
| Codex 账户/工作区 | 官方协议核验的账户上下文；无证据则未知 | 目录、模型、额度与偏好代际 |

SSH 成功不赋予平台管理员权限，平台管理员不自动有远端 root 或会话访问权。远端访问由 SSH 登录身份、Socket 权限以及 Codex 原有安全配置决定。不能根据客户端提供的 UID 或用户名声称已核验远端 UID；缺失可信证据时标记未知，不跨环境自动合并用户或扩大权限。

Web MVP：管理员通过受信本机流程创建首个 RC 账号，管理普通账号；默认无公开注册。采用经审查的专用密码哈希库（例如 Argon2id 类型的成熟实现，具体依赖及参数须评审），不保存原始 Web 密码。支持记住登录、设备撤销、账号禁用、HTTPS、HttpOnly/Secure/SameSite Cookie、Origin/CSRF、速率限制；敏感配置操作要求最近身份确认。团队共享、OIDC/SSO/MFA 为后续阶段，避免首版过度设计。

### 4.2 SSH 认证与公钥管理

| 认证方式 | 产品设计 | 秘密处理 |
| --- | --- | --- |
| SSH 密码（MVP） | 已登录用户对已批准目标明确输入 Linux 用户密码并连接 | HTTPS 传输、临时内存使用，不长期保存；认证失败不自动反复尝试；断线后需重新输入 |
| RC 专用密钥（MVP，推荐） | 每条连接生成独立密钥对，网页显示公钥/指纹，用户通过受信方式把公钥授权至指定 Linux 账号 | 私钥留在受控凭证库，以密文存储、独立主密钥保护、可撤销和轮换，不在 API 返回 |
| 导入 SSH 公钥（MVP） | 解析与登记公钥指纹、辅助确认目标授权 | 公钥不能单独完成 SSH 登录，缺少相应签名能力时明确标为待授权 |
| 已有私钥、SSH Agent、SSH 证书（后续） | 优先受限签名代理/短期证书；私钥导入需单独安全设计与评审 | 不收集日常私钥作普通表单长期保存，不暴露代理 Socket |

用户 SSH 公钥与**目标主机公钥**是两种不同数据。连接前核验管理员/用户通过可信渠道提供的主机身份；未知主机或指纹变化要求明确重新核验，不自动接受。RC 不自动修改目标 authorized_keys、sshd、系统配置或 Codex 策略。

### 4.3 权限矩阵

MVP 每个账号有独立个人工作区，目标默认只归属其所有者；成员及共享角色设计预留，但不自动开放跨用户共享。

| 权限 | 未获目标授权的平台管理员 | 目标所有者 | 仅查看 | 消息角色 | 交互角色 |
| --- | --- | --- | --- | --- | --- |
| 创建/禁用 RC 用户、全局连接策略 | 是 | 否 | 否 | 否 | 否 |
| 配置自己的批准目标、轮换专用密钥 | 只管理平台策略 | 是 | 否 | 否 | 否 |
| 查看该目标目录和聊天 | 否 | 是 | 是 | 是 | 是 |
| 发送/补充指令、原生队列 | 否 | 是 | 否 | 是 | 是 |
| 人工审批、结构化问题 | 否 | 明确操作 | 否 | 否 | 是 |
| 中断、恢复、创建、模型设置、归档 | 否 | 独立权限及状态校验 | 否 | 否 | 按明确授权 |
| 永久删除 | 否 | 独立删除权限、确认及原生校验 | 否 | 否 | 否 |
| 读取/导出凭证明文 | 否 | 否（仅公钥/状态） | 否 | 否 | 否 |

实际每项能力使用独立枚举并测试。所有 HTTP/WS/异步任务先通过工作区与目标授权，再受当前 Codex 账户、协议能力、允许列表及会话状态约束。管理员不绕过对象授权。

### 4.4 安全边界

- 目标登记受管理员/部署策略批准，非管理员不能随意指定中心服务去连接未知机器、内部服务或任意目的地。核验实际目标地址与身份，防止解析变化导致连接偏移。禁止网络扫描、任意转发、代理链和通用远程命令接口。
- 凭证按用户与目标独立绑定；主密钥与业务库/备份分离，密钥库存储使用成熟安全机制；凭证不能进入日志、审计、浏览器持久化、异常详情、健康接口或导出。密钥库故障安全拒绝。
- 撤销用户、设备或目标授权时停止相关 HTTP、WS、推送和新操作资格，立即清理浏览器私密状态。已提交且未知的操作仅核对实际结果，不重发。
- 保留人工审批、完整上下文、过期保护和任务原有安全策略；不允许从浏览器转发裸 JSON-RPC、Shell、任意文件路径或自动批准。
- 最小审计记录用户、设备、目标 ID、动作、时间、操作 ID、结果与脱敏错误类别。限制保留周期和访问权限，不记录秘密、提示词、审批内容或完整对话。
- 私有目录、HTTPS、依赖锁及审计、连接/请求/缓存限额、加密备份。任何安全检查失败不得退化为未认证公开访问。

## 5. 数据模型与一致性设计

### 5.1 持久化实体

| 实体 | 关键字段（逻辑模型） | 约束 |
| --- | --- | --- |
| users | user_id, username, password_hash, status, platform_role, created_at | 独立 Web 用户，不绑定中心进程 UID |
| web_sessions / devices | user_id, device_id, token_digest, expires_at, revoked_at | 会话凭证摘要，按设备撤销 |
| workspaces / memberships | workspace_id, user_id, role, revision | 每用户个人工作区，预留显式共享 |
| approved_hosts | host_ref, endpoint_identity, verified_host_fingerprint, status, revision | 已批准的目标身份和连接策略 |
| targets | target_id, workspace_id, label, transport_type, host_ref, login_user, socket_ref, credential_ref, config_revision, enabled | 目标归属稳定；主机身份/Linux 用户/Socket 身份变化新建目标，密钥轮换保留 ID |
| target_grants | workspace_id, target_id, member_id, capabilities, revision | 明确对象授权，不以客户端传入 userId 决定权限 |
| credentials | credential_id, workspace_id, target_id, type, public_metadata, encrypted_ref, status, version | 私钥仅受控凭证库引用；临时密码不持久化 |
| runtime_metadata | target_id, protocol_version, capability_snapshot, status, last_sync_at, last_error_code | 最小元数据，旧快照不能作为实时写授权 |
| operations | workspace_id, user_id, device_id, target_id, thread_id, operation_id, action, fingerprint, status, updated_at | 幂等和结果未知按作用域隔离 |
| preferences | workspace_id, user_id, target_id, account_scope, revision, data | 用户/环境独立的置顶、隐藏、已读、排序和 CAS |
| push_subscriptions | user_id, device_id, authorized_scope, subscription_data, revision | 授权撤销后停止推送 |
| audit | record_id, workspace_id, user_id, device_id, target_id, action, outcome, timestamp | 最小、脱敏、有限保留 |

此为逻辑模型，M0/M1 根据 SQLite 现有字段和迁移历史定稿。检查不同模块自行登记 schema_migrations 的现状，改为统一事务式迁移，保证外键/唯一约束、作用域查询及失败回滚。不要将完整会话内容、附件或执行输出复制到中心数据库；原生 Codex 后台为事实源，中心仅短时有界缓存必要投影。

### 5.2 标识与去重规则

- 会话引用：**SessionRef = { targetId, threadId }**；服务端再结合已授权 workspaceId 决定唯一身份。原始 Thread ID 必须保留，不能仅凭相同 ID 合并不同环境的会话。
- Turn、Item 和待交互引用在 SessionRef 下保持原生标识，交互另外绑定上游请求及连接 epoch。
- 目录键为 targetId + normalizedRemoteCwd。完整远端路径可见，不合并不同机器的同名目录；复制 ID 仍返回原生 ID，复制恢复命令应明确主机和 Linux 用户。
- 偏好按用户及环境归属，设备本地折叠/主题不污染其他设备共享数据。草稿、临时回显、图片附件按 SessionRef 隔离，默认不持久化私人内容。
- 同工作区重复登记相同实际运行环境时，应在可信主机身份、远端身份、Socket 和账户证据足够的情况下去重，避免重复订阅及重复请求。证据不足保持独立并提示，不跨工作区自动复用连接或内容。

### 5.3 连接状态与生命周期

| 状态 | 行为 |
| --- | --- |
| unconfigured / needs_verification | 元数据可见，尚未批准连接 |
| needs_auth | 需要临时密码或完成专用公钥授权 |
| connecting / synchronizing | 建连、协议初始化、取得官方范围和完整快照；未就绪禁止业务写 |
| ready | 能力及会话已同步，按权限进行人工操作 |
| degraded / disconnected | 标记最后已知状态与时间，禁用写及过期待交互响应 |
| disabled | 停止新操作、断开管理连接、不结束原生 Codex 任务 |

只有明确批准的可恢复传输故障才进行有界退避重连。密码错误、主机指纹改变、凭证撤销或身份变化不自动重复认证。重连重新同步 epoch、revision、待交互及账户范围，不自动恢复历史会话或开始新 turn。单环境故障不影响其他目标；中心服务退出不终止目标任务。

### 5.4 共享数据归属

| 数据 | 权威来源和同步规则 |
| --- | --- |
| 实时线程、待交互 | 该目标独立官方事件/快照；跨目标严格隔离；红点与已读独立 |
| 历史、搜索、归档 | 该目标官方当前账户目录，活动状态优先；旧请求取消、版本核对、冷会话不唤醒 |
| 工作目录 | 该目标授权会话/配置目录；本机 Path 校验不能用于远端。0.173.0 本地生成 schema 包含 fs/getMetadata，M2 核验是否可安全用于受限候选目录；不可核验则禁用远端创建，绝不开放通用 FS API |
| 模型、额度、使用量 | 独立目标和已核验 Codex 账户；保留 30 秒节流、账户变化失效。相同账户可能对应同一额度池，不直接相加 |
| 队列 | 原生队列快照及目标标识，版本冲突拒绝 |
| 操作确认 | 用户、工作区、目标、会话、动作和 operationId 绑定；只标记对应环境未知，不重放 |
| 共享偏好及推送 | 用户/目标/账户作用域，CAS 修订，通知链接和静音规则必须带目标 |
| 浏览器内存 | SessionRef 独立的详情、草稿、附件、已加载历史及 UI 状态；身份变化/撤权清理 |

## 6. API 与实时事件迁移

### 6.1 版本规则

新增 API v2，所有目标相关写入必须显式携带目标及原始会话引用。现有 API v1 在长期支持的 local 模式中保持稳定，并逐步通过共享 RuntimeContext 适配；local 可以对外提供明确唯一的本机目标 v2 接口，但不能添加远程目标。central 模式只接受明确目标的 v2 操作，不自动选“第一个目标”，不以 v1 无目标写操作映射其他用户的环境。

v2 使用 Pydantic 响应、生成 OpenAPI 和 TypeScript 类型，保留 detail/code/requestId 错误格式。所有接口走统一身份和对象授权，不因错误信息、未授权对象数、分页游标、通知或搜索泄露其他用户数据。列表分页、有界结果及单目标 partial 错误不破坏其他环境。

### 6.2 路由设计草案

| 范围 | HTTP v2 路径（目标/会话前缀下的子路由在正式 Schema 中展开） |
| --- | --- |
| Web 身份 | POST /auth/login、/auth/logout；GET /auth/session |
| 用户管理 | GET/POST /admin/users；PATCH /admin/users/{userId} |
| 工作区 | GET /workspaces；GET /workspaces/{workspaceId}/members |
| 环境登记 | GET/POST /targets；GET/PATCH /targets/{targetId} |
| 主机核验 | POST /targets/{targetId}/host-verification |
| 凭证 | GET/POST /targets/{targetId}/credentials；轮换/撤销使用明确的凭证引用 |
| 连接 | POST /targets/{targetId}/connect、/disconnect；GET /status、/capabilities |
| 目录及扫描 | GET /targets/{targetId}/threads；POST /threads/scan；GET /threads 聚合授权目录 |
| 目录和创建 | GET /targets/{targetId}/workspaces；POST /targets/{targetId}/threads |
| 会话详情 | GET /targets/{targetId}/threads/{threadId}，子路径 transcript、turns/activity、history-search |
| 发送 | POST /targets/{targetId}/threads/{threadId}/messages |
| 待交互 | GET /targets/{targetId}/threads/{threadId}/interactions；POST /interactions/{key}/responses |
| 生命周期 | POST 同会话下 resume、archive、unarchive、interrupt；PATCH/DELETE 同会话路径 |
| 模型和配置 | GET 同会话下 models、settings；PATCH settings |
| 额度 | GET /targets/{targetId}/account、/account/limits、/account/usage |
| 原生队列 | 同会话下 queue 子资源，保留现有快照校验 |
| 操作 | GET /operations/{operationId}，严格查询归属 |
| 偏好 | GET/PATCH /preferences，用户/目标作用域及 CAS |
| 健康 | GET /health/live、/health/ready、/diagnostics；授权目标级诊断 |

以上均以 /api/v2 为统一前缀，目标/会话子资源在 M1/M2 固化 OpenAPI 规范；不是已经可用的接口清单。密码传入只有受认证、受限目标的连接请求允许，凭证管理 API 不返回私钥。没有原始 RPC、任意文件或远程执行 API。

### 6.3 多环境 WebSocket

浏览器连接单一中心事件入口，服务器按用户授权 multiplex 目标事件。每个目标独立 epoch、revision、catalogRevision、preferencesRevision、usageRevision，不用一个全局 revision 覆盖所有目标。事件原则示例：

```json
{
  "schemaVersion": 2,
  "type": "target.state.delta",
  "targetId": "target-a",
  "epoch": "fixture-epoch",
  "baseRevision": 12,
  "revision": 13,
  "data": { "threads": [], "removed": [] }
}
```

按目标核对快照、增量及订阅权限；缺失版本触发该目标重新读取，慢客户端采用有限队列及快照回退。撤权立即停止该目标的事件，清理详情、历史、草稿、待核对信息的展示权限与通知。用户身份变化与目标连接代次分离。

写请求继续保留 operationId、expectedTurnId、上游请求实际身份和状态校验。网络超时或身份变化后未知操作不自动重放；终端先处理后拒绝过期请求。聚合列表不直接触发跨目标写操作。批量归档/删除逐项校验，明确区分已确认、拒绝、未知、跳过；出现未知结果停止未执行项，不假装跨会话事务回滚。

## 7. 前端工作台与交互

### 7.1 新增及迁移页面

| 页面 | 主要要求 |
| --- | --- |
| Web 登录/账号 | 独立账号登录、记住登录、退出、设备撤销；central 模式为独立 Web 账号；local 保留当前安全登录方式 |
| 运行环境 | 名称、主机/Linux 用户、授权状态、最后同步、待处理数、错误及连接管理 |
| 添加环境 | 登记/选择批准主机、Linux 用户、明确 Socket、主机核验、密码/专用密钥选择；展示公钥、指纹与连接测试，只显示安全元数据 |
| 会话列表 | 全部环境或单环境，环境→目录分组、完整目录、不分组、状态/搜索/时间筛选；同名目录按目标区分 |
| 聊天 | 明确显示当前环境、Linux 用户、cwd、状态；发送和审批只使用当前 SessionRef；保留消息、时间戳、懒加载和快捷交互 |
| 新建会话 | 先选择目标，再读取该目标可用工作目录；切换立即取消旧请求、清空旧选项，安全核验才允许创建 |
| 模型/额度 | 当前目标及实际 Codex 账户的状态栏，不混用其他环境；保持 30 秒节奏 |
| 批量管理 | 默认仅当前环境和筛选，跨环境后续需明确选中、按目标分段确认/展示结果 |
| 设置 | Web 用户/设备、目标凭证、授权、界面偏好分开管理 |

某一环境网络异常使用环境级提醒，不阻塞其他聊天；连接恢复后自动清除读取异常，不清除结果未知的写提醒。保留现有深浅主题、紧凑浮窗、输入工具栏、16px 防聚焦自动缩放、最新消息定位及桌面/手机体验。不要复刻其他商业产品的专有界面。

### 7.2 前端模块划分

逐步降低 App.vue 的全局职责，采用 Vue 3 + TypeScript；新状态库仅在确有必要时引入。

| Store / composable | 独立职责 |
| --- | --- |
| authStore | Web 用户/工作区/设备、身份代次 |
| targetStore | 授权目标、连接状态/能力、当前环境 |
| sessionStore / catalogStore | 目标分区快照、分页/搜索、排序及选中会话 |
| chatStore | SessionRef 隔离的历史、详情、草稿/附件、临时回显 |
| interactionStore | 目标/实际待交互请求、提交/确认、红点及核对 |
| operationsStore | 按对象授权和目标的待核对操作 |
| modelUsageStore | 目标/账户独立的模型及额度缓存 |
| preferencesStore | 用户/目标共享偏好和本机界面设置 |
| apiClient / eventClient | 生成契约、请求取消、标准错误、事件重同步 |

现有 SessionRow、GroupHeader、PendingCard、TurnActivity、ComposerInput、StatusBar 等组件优先复用，逐步注入 SessionRef 和目标能力，不一次性重写 UI。

## 8. 分阶段开发计划

以下为计划任务。实施进度见[阶段验证记录](central-development-validation.md)；M0–M1 已完成，M2 隔离开发验收通过（实际部署待授权联调），M3 的环境登记、凭证轮换与 SSH 验证已接入网页，M4 的多环境只读工作台已通过隔离验证。实际验收范围见 [M3 实现记录](central-m3-foundation.md) 及阶段验证记录。M5-01 至 M5-06 的功能已实现显式接入/恢复、文本发送与补充、中断、人工审批/问题、ID 复制、目标化空白创建、重命名、归档/恢复与删除确认、原生队列、模型与权限配置、详情与图片、共享偏好、通知、批量管理及目标级操作查询；均以隔离模拟验收为准，实际目标写入、其余 M5 功能、完整工作台、长稳和生产发布仍待后续验收。估算为工程人日而非日历承诺，在 M2 POC 后按实际复杂度调整。

| 阶段 | 目标 | 估算 | 依赖 |
| --- | --- | --- | --- |
| M0 | 基线、双模式启动 ADR、数据/协议范围冻结 | 1–2 人日 | 当前代码 |
| M1 | 独立 Web 用户、存储及对象授权 | 3–5 人日 | M0 |
| M2 | Transport 抽象、SSH 隔离 POC | 3–5 人日 | M0，遵守 M1 授权原则 |
| M3 | 运行环境、凭证与连接管理 | 4–6 人日 | M1、M2 |
| M4 | 多环境 Runtime、只读目录与事件 | 4–6 人日 | M3 |
| M5 | 人工交互和全部领域业务迁移 | 5–8 人日 | M4 安全和一致性 Gate |
| M6 | 多环境工作台及全量前端迁移 | 4–6 人日 | M3–M5 |
| M7 | 安全、性能、长稳和迁移 | 4–7 人日 | M1–M6 |
| M8 | 全量验收、切换及候选发布 | 2–4 人日 | M7 |

初步合计 **30–49 人日**。M4 为首个多环境只读 MVP；M5/M6 为功能完整候选；M7/M8 完成后才进入商用发布候选。M2 失败时停在安全只读/本机范围，禁止靠扩大权限或暴露原始 RPC 代替验收。

### M0：基线与架构决策

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M0-01 | 固定 Git 基线、重新执行 Python/前端/浏览器回归，保存 API v1 与能力表 | 真实执行结果可复现，明确已有失败和未验收项 |
| M0-02 | ADR：local/central 一等部署、显式启动参数、用户/目标标识、授权、数据及秘密边界 | 确定 --mode 契约、同一内核复用、非 root 运行及不可降级约束，不修改真实环境 |
| M0-03 | 盘点原有 HTTP/事件/DB/前端缓存和裸 Thread ID | 每个模块有迁移位置及验证项 |
| M0-04 | 设计测试 fixture、主机身份核验、受限 SSH POC 和环境迁移 | 不使用真实未知凭证、不自动更改 sshd/Codex/FRPC；更新项目约定 |

交付：基线验证、ADR、逐模块迁移清单与测试矩阵。现有 6201 运行保持不变。

### M1：Web 用户认证与数据授权

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M1-01 | 统一 Repository / 迁移，users、工作区、设备、会话表 | 空库、旧库、重复启动、失败回滚通过；数据有确定归属 |
| M1-02 | 管理员本机引导、账号登录、成熟密码哈希、记住登录、撤销 | 禁用账号、失败限流、会话过期、伪造身份及跨设备测试 |
| M1-03 | 平台权限与目标权限分离，统一资源注入和授权依赖 | 未授权普通用户及平台管理员都不能查看他人对象、计数、游标、WS |
| M1-04 | API v2 基础认证/用户/目标 DTO 与生成类型，按 mode 隔离路由/身份 | 契约、错误、local v1 启动及原有登录均通过；central 不默认跨目标写入，Cookie 不互换 |
| M1-05 | 账号/设备登录页面及身份代次，隔离 fixture | 手机/桌面正常登录退出，切换用户清空旧权限和私密缓存 |

交付：中心账户和对象授权框架，暂用 mock 目标，不接入真实 SSH 环境。

### M2：多传输适配与 SSH POC

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M2-01 | AppServer 注入 Transport，LocalUnixTransport 保持本机路径 | local 无需 SSH/中心账号即可通过完整回归；关闭传输不结束原生任务、不改变安全配置 |
| M2-02 | 在批准的隔离环境评估 SSH StreamLocal 与成熟异步库，核对协议 schema | 真实受限通道、已核验主机、指定 Unix Socket、双向 JSON-RPC/事件验证；不可安全实现则停止 |
| M2-03 | 实现明确密码/专用密钥建连和认证结果分类 | 合成凭证验证；不保存密码、不自动重试错误凭证；禁止任意转发和命令 |
| M2-04 | 原生 CLI 与 RC 双客户端只读接入/待交互同步 | 会话 ID 不变、不另起 turn、不自动审批；按目标协议版本记录差异 |
| M2-05 | 超时、取消、断线、有限重连、连接释放 | 区分 SSH 与 Codex 后台故障；不重启任何目标 Daemon |

交付：传输选型、协议能力清单、隔离真实/模拟 POC 记录。未验证的能力不开放。

### M3：运行环境与凭证管理

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M3-01 | Target Registry、已批准主机和目标配置修订 | 不接受任意目标；主机身份/Linux 用户/Socket 变化不复用旧绑定 |
| M3-02 | 凭证库、专用密钥、公钥登记/导出及轮换、临时密码 | 密文与独立主密钥；公钥无私钥不能认证；无跨用户密钥访问、明文日志 |
| M3-03 | connect/disconnect/disable 状态机及连接限额 | 重复连接幂等、有限并发；撤权停止访问；断开不结束 Codex 任务 |
| M3-04 | 运行环境页面、主机核对、凭证/连接状态及测试入口 | 桌面/手机可添加本人获准环境，清晰区分 SSH 连通与 Codex 就绪 |
| M3-05 | 错误归类、最小审计与目标诊断 | 凭证错误、身份变更、策略拒绝、Socket 不可用和后台故障明确脱敏 |

交付：多运行环境连接与凭证管理，仅开放经过验证的读取能力。

### M4：多环境 Runtime 与只读 MVP

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M4-01 | RuntimeSupervisor/RuntimeContext，每目标独立 Manager 及服务 | local 唯一内部本机目标无额外中心依赖；central A/B 相同裸 Thread ID 的状态、锁、回调和缓存完全隔离 |
| M4-02 | v2 目标目录/聚合、搜索、未加载预览、历史分页及归档 | 活动优先、冷目录不唤醒、跨环境不混淆、单目标 partial 不丢其他数据 |
| M4-03 | 多目标 WS、独立 epoch/revision、授权订阅及重连 | 交错/乱序/撤权/断线和慢客户端回归；A 断线不清 B 的状态 |
| M4-04 | 目标模型/额度、候选工作目录和受限远端核验 | 独立缓存，未知不伪造；不能安全核验目录则禁用远端创建 |
| M4-05 | 最小多环境 UI（环境、全局列表、会话读取、待处理列表） | local 保持简洁单环境 UI；central 同账号多目标、多账号隔离、320px 手机环境标识与历史查看通过 |

交付：**首个安全多环境只读 MVP**。隔离/权限/同步 Gate 通过后才进入 M5，不允许提前开放写操作。

### M5：原有功能的目标化迁移

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M5-01 | 发送/补充指令/中断、乐观回显及 operationId | 原目标/会话/Turn 与身份核验，消息不串线、不重复、不重放 |
| M5-02（开发与合成验收通过） | 审批、问题及列表快捷处理、红点 | 明确人工选择，完整上下文，过期拒绝，真实确认后关闭；断线保留核对状态 |
| M5-03（开发与合成验收通过） | 恢复原 ID、创建空白会话、复制、生命周期 | 远端目录授权核对、恢复不启动任务；归档/删除仅模拟验收 |
| M5-04（开发与合成验收通过） | 原生队列、模型配置、状态栏、详情及图片 | 队列快照、后续模型生效、独立额度与能力、原图像限制 |
| M5-05（开发与合成验收通过） | 偏好、通知、批量管理及操作查询 | 归属和 CAS 正确、授权撤销清理、逐项确认，未知停止 |
| M5-06（隔离开发与合成验收） | 功能迁移矩阵及跨客户端联调 | local 原有全部功能和 central Local/SSH fake transport 全部回归；真实写仅在用户明确授权的隔离会话，永久删除不做真实测试 |

交付：多环境完整人工管理候选，能力按验收独立开放，未验收保持关闭/只读。

### M6：Web 工作台重构及交互

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M6-01（开发与合成验收通过） | 抽出用户/目标/会话/聊天/待交互/操作 Store，统一 API 与取消代次 | App 职责收敛，生成类型一致，目标和用户切换不串缓存 |
| M6-02（开发与合成验收通过） | 多环境筛选、分组/平铺、时间/手动排序、标识 | 同名目录不混淆、完整路径、待交互优先；不因流式输出跳动 |
| M6-03（开发与合成验收通过） | 聊天头部/输入、目标化新建选择器、模型与额度 | 操作目标明确，执行记录按需加载、收起在底部、时间戳和最新消息保持 |
| M6-04（开发与合成验收通过） | 批量管理、局部错误反馈、环境/凭证/账户页面 | 明确范围、逐目标结果、其他环境不受故障影响 |
| M6-05（开发与合成验收通过） | local/central 两模式手机/桌面、深浅主题、键盘/触控与三浏览器回归 | 16px 防自动缩放、窄屏无溢出、焦点/软键盘适配、弱网及多标签模拟通过 |

交付：保留现有主要功能与独立视觉的多环境 Web 界面，不引入重复入口或无关重写。

### M7：商用安全、性能及部署迁移

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M7-01（开发者复核完成；独立复核待验） | 独立安全复核：授权闭包、凭证、主机身份、出站策略、PWA/通知 | 全部隔离正反例通过，无任意转发/RPC/Shell、明文凭证和跨用户数据 |
| M7-02（开发与合成验收） | 健康/诊断、目标与用户限额、背压、资源释放及脱敏审计 | 中心 live/ready 和目标状态分离，单目标不能阻塞整站 |
| M7-03（压力短测通过；24h 长稳后台进行） | 多目标合成负载与长稳 | 按第 10 节记录基准、峰值、资源/延迟趋势，故障注入验证 |
| M7-04（隔离恢复演练） | 私有数据与密钥库备份、轮换、恢复、故障保护 | 实际模拟恢复成功，密钥库失效拒绝访问，不重放操作 |
| M7-05（双模式独立构建与启动验证） | 两模式无 sudo 安装/启动、显式 mode、配置预检、dry-run 迁移/回滚及运维文档 | 非 root 两模式独立配置、旧库备份、TLS/端口及 mode 冲突拒绝；不修改共享 Daemon/sshd/FRPC |

交付：安全及长稳记录、部署和恢复手册；高风险问题未关闭不允许发布。

### M8：全量验收与候选发布

| 任务 | 实施范围 | 验收 |
| --- | --- | --- |
| M8-01（候选合成回归通过；长期 Gate 待验） | 契约、权限、并发、弱网、浏览器及功能清单完整核对 | 模拟、真实、未验收明确，所有重要 Gate 关闭 |
| M8-02（隔离安装启动、回退及开发 HTTPS 验证通过） | 两模式独立安装/启动、隔离迁移回滚及 6201/6202 HTTPS 验证 | 旧版可恢复；代理启停不影响原生 Codex 工作 |
| M8-03（候选准备；正式发布/迁移未执行） | 发布两个部署形态；仅当用户选择部署 central 时执行经确认的迁移并保留回退点 | 明确目标授权、访问方式、用户归属与旧设备处理，不擅自改变公网配置 |
| M8-04（候选文档及契约已同步） | 最终更新 README、AGENTS、Changelog、OpenAPI、安装及验证文档 | 版本与实际运行一致；不宣称未验证能力 |

## 9. 双模式部署、可选迁移与回滚

### 9.1 双模式长期维护与可选迁移

启动参数 --mode local 和 --mode central 明确决定该进程的部署能力（见 3.3 节）。local 直接服务当前 Linux 用户，使用密码账号、兼容旧版 token 或 ssh 私有入站认证；central 使用独立 Web 用户身份及已授权本机/远端目标，不混用 local 身份。local 是一等长期支持模式，不强制迁移。下面的迁移流程仅适用于明确希望从现有 local 改用 central 的用户。

迁移顺序：
1. 保持旧服务可用，使用隔离数据库和 fixture 开发；不自动将公网 6201 切到其他模式。
2. 私有 DB 与配置预检、备份、迁移 dry-run；验证失败回滚和重复执行。仅报告脱敏结构/计数。
3. 管理员明确创建新 Web 用户，将旧本机环境关联至指定用户目标后，才迁移可确定归属的置顶/隐藏/已读/偏好；旧设备 Cookie 不是中心用户凭证，不自动把旧数据分配给其他用户。
4. 原 Codex 会话不复制、不修改，保留原 ID；旧未知操作可以按确定归属导入核对记录，绝不重发。
5. 远程目标逐一经授权登记；不从旧 SSH 目录、私钥或服务器配置中自动收集凭证。
6. 实际部署切换需明确确认，保留可用旧发布及其私有配置/DB；回滚不撤销已在 Codex 原生环境完成的实际工作。

### 9.2 部署方案

- local：非 root 普通用户进程托管 Vue 静态资源及自身私有数据库，直接连接当前用户已有的 Codex Socket；无 SSH 出站依赖、无中心用户管理。
- central：非 root FastAPI 进程托管 Vue 静态资源、私有配置/数据库及独立密钥库，统一 HTTPS/WSS；每个真实目标经明确授权。
- 目标：维持已运行的原生 Codex Daemon，使用已有 SSH 服务的受限通道。仅在用户明确批准后进行必要的目标配置；不修改全局 Codex 配置或安全设置。
- 两种模式均支持用户级部署及手动运行；安装和启动命令显式指定 --mode。默认开发验证 local 127.0.0.1:6201、central 127.0.0.1:6202，FRPC 分别映射相同端口，同机多实例需明确配置各自端口、私有目录和服务名。真实服务必须 HTTPS 和认证；模拟服务在进程内或私有临时 Socket，避免暴露额外公网端口。
- 未来横向扩展须有每目标唯一运行时所有权/租约，避免跨中心实例重复发请求。Worker 间只使用有界、授权事件与明确人工操作接口，不把分布式队列变成自动执行系统。数据库更换与进程隔离基于性能和安全数据。

## 10. 验收与质量门槛

### 10.1 测试分层

| 层级 | 验证内容 |
| --- | --- |
| 单元 | 账号、密码哈希/会话、对象授权、数据约束、迁移、Transport、作用域键、幂等/epoch/CAS、凭证故障 |
| 模拟集成 | A/B 用户、多个目标、相同裸 ID、不同状态、多客户端、断线、撤权、所有 HTTP/WS 隔离及否定样例 |
| 隔离 SSH/TLS | 测试隔离环境、合成凭证、受限 Unix 通道、主机身份、连接/断开及协议差异 |
| 浏览器 | Chromium/Firefox/WebKit 完整回归，环境管理、聚合、交互、错误、弱网、移动端、可访问性 |
| 真实联调 | 只在明确授权的隔离测试会话；优先只读目录与双客户端事件。**永不真实删除验收** |
| 部署运维 | 非 root 下 local/central 独立启动、mode 配置冲突、跨模式 Cookie 拒绝、安装、可选迁移、备份/恢复、回滚及长稳 |

### 10.2 关键验收场景

| 场景 | 必须结果 |
| --- | --- |
| 无 sudo 用户以 --mode local 启动，只能管理自身明确本机 Socket | 不加载中心账号或出站 SSH 凭证模块；原有 Web 登录、会话操作和移动端均可用，不能绑定其他 Linux 用户 |
| 使用 --mode central 启动，以及参数/环境不一致 | 支持明确的用户/目标绑定；错误或冲突即拒绝启动，不自动授权、不回落至其他模式 |
| 用户 A/B 分别授权环境 A/B | 只访问自己对象；错误、计数、游标、WS、搜索和推送均不泄露他人数据 |
| 不同目标存在同 threadId、turnId、requestId | 会话独立，所有消息、审批、偏好和操作不串线 |
| SSH 凭证错误、陌生主机身份、已撤销密钥 | 明确失败/待核验，不自动重复认证、不盲目信任 |
| A 断线，B 任务执行 | B 正常同步；A 数据标过时，写入禁用，待交互不假清除 |
| 写入中切换目标、终端先确认或结果未知 | 原操作归属不变、过期拒绝、未知不自动重发 |
| 未获目标授权的平台管理员 | 不读取他人会话或凭证，不绕过对象授权 |
| 远端目录过期、不可验证或伪造 | 拒绝创建，不访问中心同名目录、不允许任意路径 |
| 同一个 Codex 账户在不同环境 | 独立缓存；账户核验后提示可能同一额度池，不重复相加 |
| 撤销设备、用户或目标权限 | HTTP/WS/通知与后续写入失效，私密前端缓存清理 |
| 模拟批量删除含活动/待交互/未知行 | 拒绝不安全项、逐项确认、未知停止后续，无真实删除 |
| 凭证库、日志、备份 | 无明文秘密；主密钥不可用拒绝访问，不退化为不安全认证 |
| 手机切换/软键盘与会话历史 | 防自动缩放、最新消息定位、分页、浮窗及触控不退化 |
| 中心重启、迁移失败、回滚 | 原 Codex 任务继续，无自动发送/审批，恢复原已验证配置 |

### 10.3 初始容量基准

以下是计划中的合成压力测试目标，不是已实现的支持上限：
- 5 用户、10 个目标、合计 1,000 条会话元数据、10 个浏览器连接。记录中心 RSS/CPU、目录和消息首屏 P95、WS 延迟、SSH 连接数及数据库锁。
- 逐步加大目标和客户端并发并模拟突发流式事件、分页搜索、断线、超时，确认有界缓存、每用户/目标预算、公平性和慢客户端快照回退。不得通过大规模实际执行 Codex 任务压测。
- 多目标合成长稳先 24 小时，最终候选 72 小时；注入重启、撤权、连接恢复、拒绝/未知操作。不得存在无界内存增长、重复写入或数据串线；记录宿主配置、样本及性能基线。
- 继续使用最近 30 条文字消息、历史分页和执行记录懒加载；额度 30 秒节流；高频输出不触发全域目录重读。

### 10.4 每个阶段的 Gate

1. 完成相应任务，审查差异；禁止提交秘密、个人绝对路径、运行时数据库、会话实际内容和构建产物。
2. 执行 Python 单元/集成、Ruff、生成 OpenAPI/TypeScript 无漂移、Vue 类型、前端生产构建；UI/交互/同步阶段执行三浏览器回归，SSH/迁移阶段必须通过专项反例。
3. 更新 README、设计、契约和验证记录，列出实际验证、未验证及回退方式。
4. 适用于两模式的 Gate 全部通过后独立提交并依据用户既有授权推送，记录提交 ID，然后开展下一阶段。失败必须修复并重新验证，不得通过扩大权限、不安全降级或触及真实会话绕过。
5. 实际公网入口变更、真实 SSH 目标授权、不可逆操作及数据迁移在明确授权后执行；永久删除只做模拟验收。

## 11. 风险、待确认决策与实施起点

| 风险 | 控制措施 |
| --- | --- |
| 目标 SSH/协议版本与假设不符 | M2 必做受限 POC 和双客户端验证，不支持则只读/关闭，不以开放 RPC 代替 |
| 远端身份与权限未知 | 核验主机和授权 Socket、明确未知、原生安全策略不覆盖 |
| 中心持有多个 SSH 凭证 | 专用密钥、密钥库、独立保护、撤销、轮换、最小日志和备份 |
| 跨用户或目标数据串线 | 全链路作用域、统一授权及相同裸 ID 反例；M4 Gate 前禁止写 |
| 当前公网访问或成熟功能退化 | local 一等长期支持、两模式回归、6201 仅在明确选择迁移时切换和回滚 |
| 过度工程化 | 模块化单体优先，个人工作区为 MVP；团队/SSO/集群延后 |

M0 定稿的事项：主机审批机制、具体 SSH 运输实现及依赖、密钥库和主密钥托管、local/central 启动参数、模式隔离配置和实际测试目标、发布候选版本号。不可降级的要求（隔离、主机核验、密码不长期保存、没有任意远程操作及自动审批、真实删除验收禁止）不作为可选项。

**推荐实施顺序**：先 M0/M1 固定基线及对象授权，同时准备 M2 隔离 POC；M3/M4 实现“同一 Web 账号多个运行环境且其他账号完全隔离”的只读体验；通过 Gate 后迁移写操作与界面，完成安全/性能/迁移验收再正式切换。

参考本仓库现有文档：[单机设计](design.md)、[原开发计划](development-plan.md)、[扩展开发计划](extension-development-plan.md)、[数据一致性审计](data-consistency-audit.md)、[local 模式 SSH-only 入站方案](ssh-access.md)、[安全复核](security-review.md)、[验证记录](extension-validation.md)、[发布检查表](release-checklist.md)。
