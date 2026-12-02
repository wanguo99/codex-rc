# 扩展开发验证记录

本记录对应 [详细扩展开发计划](extension-development-plan.md)，与原候选版正式发布验收分别管理。阶段的“开发侧通过”不代表真实设备、真实新写操作、独立安全审计或长稳验收完成。

## R0：基线、能力与契约

基线：`d98c72e` / `v1.0.0-rc.3`；目标 CLI `0.173.0`。测试使用合成协议及隔离浏览器 fixture，不访问真实会话内容。未修改当前开发服务、共享 Daemon、FRPC 或原长稳快照。

- 后端：59 项测试通过；Ruff 检查和格式通过；前端 typecheck、Prettier、生产构建通过；Chromium、Firefox、WebKit 全量合成回归均通过。
- 生产基线指纹资源：JS 376.36 kB（gzip 138.81 kB，Brotli 119,936 bytes）；CSS 45.23 kB（gzip 10.43 kB，Brotli 9,213 bytes）。这是本地构建体积，不是公网延迟 SLA。
- 原独立 72 小时验证仍在进行；记录时约 1,500 秒、8,559 请求、0 错误，不作为长稳通过证据。参考源码目录被 Git 忽略。
- 使用已有长会话、宽表格、未知操作及并发/重连 fixture，补充独立多消息时间及双语长内容 fixture；后续阶段新增与任务对应的测试并在本文记录。

### 目标协议能力矩阵（只核对本地生成 schema）

| 功能 | 目标字段/方法 | 实施约束 |
| --- | --- | --- |
| 消息时间 | `ThreadItemEntry.startedAtMs/completedAtMs`、`item/started`、`item/completed` | 可空 Unix 毫秒时间；消息项 ID 合并；不以轮次或客户端时间伪造精确时间 |
| 模型 | `model/rerouted` 的 `threadId/turnId/toModel` | 仅关联明确轮次；历史实际模型未知时保持未知 |
| 队列 | `thread/queue/list`、`thread/queue/reorder`、`thread/queue/update` | 列表分页、排序及编辑无已声明的原生版本前置条件，RC 快照仅能拒绝读前已知冲突，不是全局事务 |
| 历史 | `thread/items/list`、`thread/items/read` | 复用当前账户和授权线程的分页；拒绝连续重复游标；读操作取消/限额 |
| 分叉 | `thread/fork`（`lastTurnId`、`deferGoalContinuation`） | schema 声明不代表运行语义已验收；新增实际写能力先保持禁用，隔离授权验证后再决定开放 |
| 压缩 | `thread/compact/start`（`threadId`） | 同上，不能自动执行；需安全状态前置条件和人工确认 |

### 适用的契约规则

增量类型按需扩展已存在的 `/api/v1`，明确缺失/未知、可选字段及作用域；不转发任意 RPC。读取预算按实际 UTF-8 序列化字节、条数和有界调用次数核算，独立于待审批数据。历史请求绑定选择代次和当前账户；操作使用现有 operationId、未知结果停止重放。新增时间和模型字段以项目/轮次为身份，不更改旧字段语义。组织优先复用现有偏好修订，批量整理不是批量生命周期变更。新增写能力遵循原权限和显式确认，永久删除模拟验收。
