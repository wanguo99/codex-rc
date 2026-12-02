# 中心服务化开发阶段验证记录

依据 [中心服务化开发方案](centralized-server-development-plan.md)，每阶段实际验收后提交推送。除明确隔离测试外，不接入真实 SSH 目标，不改变原共享 Codex Daemon、FRPC 或现有 6201 服务；永久删除仅模拟验收。

## M0：基线与架构决策 — 已完成

- 基线 6865ca0；完整架构决策和 56 个 v1 HTTP 操作、数据库及前端缓存迁移清单见 [M0 ADR](central-m0-adr.md)。
- 实际执行 82 项 Python 单元/集成测试（5.951s），Ruff 检查及 37 个 Python 文件格式通过，OpenAPI/TypeScript 重新生成 SHA256 一致，前端类型/格式/生产构建、Chromium/Firefox/WebKit 全量 fixture 回归通过。fixture 包含模拟网络失败、操作未知及删除测试。
- 现有 6201 单环境口令模式保持运行，没有真实 SSH 连接或修改任何 Codex 会话。已定稿双部署模式、凭证/数据隔离和安全 POC 范围，M1–M8 仍须逐阶段验证。
