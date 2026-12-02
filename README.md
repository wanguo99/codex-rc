# codex-rc

Codex RC（Remote Control）是一个面向 Linux 的自托管 Codex CLI Web 远程会话管理工具。

用户继续在 Linux 终端中正常运行 `codex`，并通过手机或电脑浏览器辅助管理已经运行的会话。Web 客户端采用即时通讯软件式的会话列表与聊天交互模式，不替代原生 Codex CLI。

> 当前状态：项目初始化阶段，尚未实现 Web 服务。已验证 Codex CLI 0.173.0 的共享 App Server 能够通过本地 Unix Socket 连接，并支持只读查询已加载会话及其运行状态。实时事件订阅、审批和回答的双客户端同步仍需验证。

## 核心目标

- 自动发现共享 App Server 中已运行的 Codex CLI 会话，每个会话对应独立的聊天窗口。
- 实时显示消息、任务进度、工具执行和会话状态。
- 对等待人工审批或回答问题的会话显示红点；请求真正结束后才清除提示。
- 支持发送文本消息、选择交互选项，以及使用上下方向键和 Enter 确认。
- 本地终端与 Web 客户端共享同一会话；用户可在两者间切换，而不重新启动任务。
- Web 客户端关闭或网络断开不影响原有 Codex 会话的正常运行。

## 架构

```text
Linux 主机
┌─────────────────────────────────────────┐
│ Codex CLI 1   Codex CLI 2   Codex CLI N │
│      └───────────┬─────────────┘        │
│                  ▼                      │
│       Codex App Server Daemon            │
│                  │                      │
│        Unix Socket / JSON-RPC            │
│                  ▼                      │
│           codex-rc Web Agent             │
│      会话发现 / 事件分发 / 交互 / 认证    │
└──────────────────┬──────────────────────┘
                   │ HTTPS / WebSocket
           手机或电脑浏览器
```

代理作为共享 App Server 的额外客户端，以运行 Codex CLI 的同一 Linux 用户身份接入现有控制 Socket：

```text
${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock
```

Unix Socket 上使用 WebSocket 承载 JSON-RPC 消息；代理对浏览器提供经过认证的 HTTP 和 WebSocket 接口，不直接暴露 Codex 内部协议。

第一阶段优先支持共享 Daemon 中的会话。其他独立 App Server 或 `--no-daemon` 进程不能假定可以实时接管；未来可考虑对已经纳入 tmux/PTY 管理的终端提供兼容模式。

## App Server 接入

| 功能 | 协议方法或事件 |
| --- | --- |
| 发现已加载会话 | `thread/loaded/list` |
| 获取会话信息与历史 | `thread/read`、`thread/turns/list`、`thread/items/list` |
| 接入会话实时事件 | `thread/resume` |
| 运行状态变更 | `thread/status/changed` |
| 流式回复 | `item/agentMessage/delta` |
| 命令与文件修改审批 | `item/commandExecution/requestApproval`、`item/fileChange/requestApproval` |
| 权限审批与用户提问 | `item/permissions/requestApproval`、`item/tool/requestUserInput` |
| 交互完成 | `serverRequest/resolved` |
| 发送消息或补充指令 | `turn/start`、`turn/steer` |
| 中断当前任务 | `turn/interrupt` |

具体方法及字段以目标 Codex 版本的协议定义为准。特别需要验证代理在任务已经开始或已经进入等待交互状态后接入的行为，以及本地终端与 Web 端的审批同步。

## 技术选型

| 模块 | 初始选型 |
| --- | --- |
| 后端代理 | Python、FastAPI |
| 前端 | Vue 3、TypeScript |
| 本地通信 | WebSocket over Unix Socket、JSON-RPC |
| 浏览器通信 | HTTP API、WebSocket |
| 持久化 | SQLite（应用自身状态，按需引入） |
| 部署 | 单一 Web 服务，前端静态资源由后端托管，支持 systemd |

## 开发计划

- [ ] 验证双客户端订阅、待交互请求重放及审批同步，确定协议兼容边界。
- [ ] 实现 App Server 连接、自动会话发现及断线重连。
- [ ] 实现会话列表、聊天窗口和实时状态展示。
- [ ] 实现审批、结构化提问、文本输入和键盘交互。
- [ ] 实现认证、访问控制、安全部署及自动化测试。
- [ ] 完善移动端体验、未读通知和会话搜索。

## 安全设计

- 保留 Codex 原有沙箱、权限及审批策略，不自动批准任何交互请求。
- 不需要将 Codex 的登录凭证传输到浏览器或另一个服务器。
- 默认限制服务的监听范围；远程访问通过可信私网、SSH 隧道或启用认证的 HTTPS。
- 不读取或修改 Codex 私有数据库作为控制手段，不因代理启停而擅自重启共享 Daemon。

## 参考

- [Codex App Server API](https://developers.openai.com/codex/app-server)
- [Codex App Server 双客户端接入测试](https://github.com/openai/codex/blob/main/codex-rs/app-server-test-client/README.md#testing-thread-rejoin-behavior)
- [Codex 开源仓库](https://github.com/openai/codex)
