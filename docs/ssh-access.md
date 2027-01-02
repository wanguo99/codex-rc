# SSH 运行环境接入

当前 Codex RC 采用 Central，所有目标（包括运行 RC 的本机）使用经授权的 SSH 连接。浏览器仍通过服务的 HTTPS/WSS 访问 Web 工作台，不要求浏览器自己建立 SSH 隧道。

- Linux/Windows 配置及登记：[快速开始](getting-started.md#4-连接目标设备)
- 本机 SSH 账号与固定控制通道：[本机 SSH 接入](central-local-target.md)
- 主机公钥、凭据与固定控制 Socket：[部署与运维参考](deployment-reference.md)

旧独立 SSH-only Web 隧道入口与本机直接 Socket 方式已退役。历史说明见 [原文](https://github.com/wanguo99/codex-rc/blob/63c1fb5/docs/ssh-access.md)。
