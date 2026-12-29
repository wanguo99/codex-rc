# Rust 后端 P6 总验收与最终交接

日期：2026-12-29。分支：`feature/rust-rc-backend`。本报告对应第 75～84 阶段，保留原版前端、Python 后端、主线测试、API/事件契约和统一清单不变；Rust 只使用独立状态目录和隔离验证环境。

## 阶段结果

| 阶段 | 结果 | 主要结论 |
| --- | --- | --- |
| P6-01 | 完成边界实现 | 管理员更新控制面、策略核验和持久邮箱；不启动 updater。 |
| P6-02 | 完成边界实现 | 固定候选构建来源、package-info、build-evidence 和 SHA256SUMS。 |
| P6-03 | 完成边界实现 | 候选缓存通道隔离，operationId 绑定主体/动作/目标/通道。 |
| P6-04 | 完成边界实现 | 活动更新任务阻断策略变更，旧通道任务不再发布。 |
| P6-05 | 完成核对 | 明确 Rust 拒绝 Python 21–24 外来库；没有伪造跨库导入能力。 |
| P6-06 | 完成核对 | 保留撤权、实例锁和未决操作恢复底座；授权对账与回退链未实现。 |
| P6-07 | 完成核对 | 安装/发布扫描和已准备切换识别通过；签名安装、换包、回退未实现。 |
| P6-08 | 完成核对 | 候选来源摘要和私有目录隔离可核对；真实快照移交和准备报告未实现。 |
| P6-09 | 完成盘点 | 实际只有 F24-154；标签共同前版选择未实现。 |
| P6-10 | 完成 | 完成总回归、证据边界、台账和交接推送。 |

## 实测验收

- `bash scripts/verify-rust-container.sh --dist .local/verify/src/frontend/dist cargo all`：Rust 全量 346 项通过，含格式检查、Clippy、构建和单测。
- `cargo test updates::tests`：更新专项 5 项通过。
- `bash scripts/verify-rust-container.sh --dist .local/verify/src/frontend/dist installed maintenance release_check release_scan`：安装、维护、发布检查和发布扫描隔离入口通过；发布检查 8 个 v2 HTTP 操作、发布扫描 14 个 v2 HTTP 操作通过。
- `codex-rc --package-info`：输出版本 0.0.4、schema 25、Linux x86_64、Rust/Web 提交和构建模式。
- Python 参考安装/升级/回退/签名/来源测试：58 项通过。它们只证明 Python 参考实现，不转移为 Rust 能力证据。
- `git diff --check`、`backend.jsonl` JSONL 解析和远端分支 SHA 核对通过。
- `scripts/rust_inventory.py --audit-through P6` 未通过，首个阻断为 `F21-001 尚无实施记录`。该工具要求整个历史清单逐项有实施记录，不能把阶段专项通过写成全清单审计通过。

## 最终能力与限制

Rust 已有隔离安装、显式私有状态目录、权限/链接/身份检查、TLS/SAN、端口冲突拒绝、单实例锁、schema/完整性/恢复检查点拒绝、管理员更新授权、更新邮箱和候选构建来源证据。

仍未实现或未取得 Rust 证据：Python schema 21–24 到 25 的副本导入、backup/key-envelope 解包、跨副本授权对账、备份新鲜度报告、WAL/个人库独立快照、签名下载和发布者认证、候选版本/标签前版选择（含 F24-154/F24-161）、原子换包、健康验收、失败回退、SSH 凭据批次迁移、Windows x64/Apple Silicon 实机、真实设备、24 小时基准和 72 小时长稳。

不得把 Python 参考测试、交叉构建、合成平台或短时测试当作上述缺证的替代。没有部署、没有操作 7002/8001、没有接触真实 Codex 会话、生产状态、凭据或共享 Daemon。

## 回退与交接

本轮没有创建正式发行版或替换运行程序。代码回退使用阶段提交链，最近阶段提交由 Git 记录；运行状态、真实配置和生产备份均未改变。继续开发应从远端 `feature/rust-rc-backend` 的最终提交开始，优先实现显式隔离导入/授权对账和机器可读备份准备报告，再分别验证签名包、原子换包和回退状态机。
