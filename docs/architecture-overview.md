# 架构与协议参考

[项目首页](../README.md) · [完整设计](design.md)

本页说明原生 App Server 接入、HTTP/WS 契约和数据边界。官方协议随版本变化；以当前源码及目标 Codex 版本为准。

## 架构

```mermaid
flowchart TB
    Browser["Codex RC 工作台"]
    Browser -->|"HTTPS / WSS · v1"| Local["Local · 本机 Web 身份"]
    Browser -->|"HTTPS / WSS · v2"| Central["Central · 独立 Web 身份"]
    Local -->|"同用户 Unix Socket"| LocalDaemon["本机共享 Codex App Server"]
    Central -->|"已绑定的本机 Unix Socket"| LocalDaemon["本机共享 Codex App Server"]
    Central -->|"经核验的 SSH · 固定 Unix Socket"| RemoteDaemon["Linux 共享 Codex App Server"]
    Central -->|"经核验的 SSH · 固定官方代理"| WindowsDaemon["Windows 原生共享 Codex App Server"]
```

| 接口 | 数据和操作范围 |
| --- | --- |
| [Local v1](api-v1.json) | 单用户直连部署。当前本机 Codex 账号与设备权限范围内的原始 Thread ID |
| [Central v2](api-v2.json) | 已授权工作区、运行环境、连接代次和原始 Thread ID，事件按已认证设备订阅 |

HTTP 契约标注公开路由、会话 Cookie、设备头、可信 Origin 及授权范围。请求失败可按 `requestId` 排查，写入结果未知时按原 `operationId` 核对。Central 单目标读取暂不可用时保留其他目标；连接代次失效时重新读取授权快照。CI 使用 `scripts/check-api-compat.py` 对比上次线上构建的路径、参数、请求体和响应字段，再核对当前生成物。

Local 的 WSS 首帧是完整快照，增量须匹配连接代次和基础修订号。Central 每次连接发送当前可用目标的完整版本表，删除缺席目标的缓存，代次改变时重新读取目标。协商 `codex-rc-v2` 的客户端同时发送设备子协议；原有无子协议的 Central 客户端仍接收原格式。[Local 事件契约](events-v1.json) · [Central 事件契约](events-v2.json)

Local 代理作为共享 App Server 的额外客户端，以运行 Codex CLI 的同一 Linux 用户身份接入现有控制 Socket：

```text
${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock
```

Unix Socket 上使用 WebSocket 承载 JSON-RPC 消息；代理对浏览器提供经过认证的 HTTP 和 WebSocket 接口，不直接暴露 Codex 内部协议。

第一阶段优先支持共享 Daemon 中的会话。其他独立 App Server 或 `--no-daemon` 进程不能假定可以实时接管；未来可考虑对已经纳入 tmux/PTY 管理的终端提供兼容模式。

## App Server 接入

| 功能 | 协议方法或事件 |
| --- | --- |
| 发现已加载会话 | `thread/loaded/list` |
| 查询当前账户的统一元数据目录 | `thread/list`（`currentAccountOnly`、`recency_at`、`useStateDbOnly`） |
| 获取会话信息与历史 | `thread/read`、`thread/turns/list`、`thread/items/list` |
| 接入会话实时事件及恢复未加载会话 | `thread/resume` |
| 运行状态变更 | `thread/status/changed` |
| 流式回复 | `item/agentMessage/delta` |
| 命令与文件修改审批 | `item/commandExecution/requestApproval`、`item/fileChange/requestApproval` |
| 权限审批与用户提问 | `item/permissions/requestApproval`、`item/tool/requestUserInput` |
| 交互完成 | `serverRequest/resolved` |
| 发送消息或补充指令 | `turn/start`、`turn/steer` |
| 中断当前任务 | `turn/interrupt` |

具体方法及字段以目标 Codex 版本的协议定义为准。当前已依据 0.173.0 生成的实验性协议 schema 实现；新会话尚无已持久化历史时会先显示元数据，随后自动重试实时订阅，不创建替代会话。后台实时缓存保留最近最多 24 个 turn（每轮最多 250 个展示项），用于事件和审批上下文；浏览器不直接下载整个缓存。聊天页面使用 `GET /api/v1/threads/{id}/transcript?limit=30&view=messages`，由官方跨 turn 的 `thread/items/list` 降序游标读取文字消息，随后按时间正序显示；早期分页仍使用同一官方游标。实时详情采用 `GET /api/v1/threads/{id}?itemLimit=30&view=messages`，仅传输文字、执行记录存在性标记及独立的待处理交互。目标版本原生项目列表没有按消息类型筛选参数，代理有界读取并过滤，工具日志/Diff 不随默认聊天投影发送到浏览器（待审批上下文除外）。首次点击“查看本轮执行记录”才调用 `GET /api/v1/threads/{id}/turns/{turnId}/activity`；每次最多 30 项，可刷新或继续分页。已打开时合并实时增量，重新打开时只显示最近一页，不重放已加载的旧页。极长或工具密集的历史经过有界扫描后可能返回少于 30 条文字，可继续向上分页。

审批使用独立于聊天历史的完整上下文（单个请求 JSON 预算 256 KiB）。命令使用原始审批请求提供的完整文本；常规命令缺少工作目录时，仅在同一 Thread、Turn 和 Item 的原生执行项与原始命令完全一致时补齐目录，不用历史文本替代审批命令。网络审批按 Codex 0.173.0 的原生请求显示目标主机、协议与申请原因，不强制要求命令和工作目录；仅提供原生支持的本次允许或拒绝选项。文件修改审批保留每个文件的操作类型、路径、移动目标和完整 Diff；缓存缺失时按请求范围只读补查 `thread/items/read`，不加载整段历史。真正缺少上下文、超过完整展示预算或不支持的审批仍禁止批准。local 与 central 共用这一处理流程，任何审批都必须由用户手动确认。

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
