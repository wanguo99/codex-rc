# Codex RC 构建框架专项

## Goal

在独立分支 feature/rc-build-framework 按 BUILD-01～16 交付 Codex RC 统一构建框架。使用 Devtool 0.35.13 原生入口和 Docker，支持工作区构建，完成 A 全流程及四组真实试构建，满足验收条件后再合入主线。

在独立工作区开发。专项内只推送 `feature/rc-build-framework`，不部署、签名、操作维护服务或实际会话。主线保留原版产品和可用配置，另外三份配置在锁定来源的隔离验收区验证。开发构建包含工作区实际源码。正式候选只从受控提交生成。

## 实施顺序

- **BUILD-01** 创建独立分支，固定四个 RC 分支和 Devtool 基线，盘点所有构建入口。
- **BUILD-02** 验证原版构建和候选流程，采集构建时间、缓存及产物数据。
- **BUILD-03** 集成 Devtool 二进制、摘要、配置目录和 Git 忽略规则。
- **BUILD-04** 建立公共配置、四组配置定义及任务依赖。
- **BUILD-05** 实现源码快照、未提交修改支持和来源记录。
- **BUILD-06** 整理 Docker 镜像、依赖准备及缓存机制。
- **BUILD-07** 统一产物、测试报告、构建编号及清理机制。
- **BUILD-08** 拆分前端构建任务，统一资源清单和预算报告。
- **BUILD-09** 接入 Python 后端、单文件及资源装配。
- **BUILD-10** 接入 Rust 构建环境，解除 npm 与 Cargo 锁文件耦合。
- **BUILD-11** 改造 Rust 资源核验、多来源证明、组件清单及质量检查。
- **BUILD-12** 统一工程测试、API 契约、浏览器和联调任务。
- **BUILD-13** 接入候选、更新、历史资源、组件清单及升级回退。
- **BUILD-14** 迁移 CI 和 Linux 发布工作流，清理重复入口。
- **BUILD-15** 固定同批源码，执行四组真实试构建、异常测试和性能对比。
- **BUILD-16** 同步最新 main，处理增量，完成文档及统一功能清单核对，合入主线。

## 2026-12-29 · BUILD-01 基线

下表为本批冻结输入。每次刷新须另外记录新提交和受影响的验证。

| 来源 | 提交 | 取用范围 |
| --- | --- | --- |
| main | `9b68fa976d734ff71ae3ac42d74d9a41b14510c9` | 原版 Vue、Python、契约、原有 CI 和发行流程 |
| feature/rust-rc-frontend | `013b64c14359afa1ff67cc3f2345e66a95a7ade4` | 重构 Vue 仍在 frontend，使用对应前端测试，排除历史 Rust |
| feature/rust-rc-backend | `881b641535ea74a2ae56984523a57f6215a8bd6a` | rust 子树、构建、审计、示例及专用测试 |
| feature/rust-rc-integration | `7453d0999a579c863c1e6adebfe634b8da41f6d1` | 来源映射、四组联调及证据要求 |
| Devtool | `24ff36442b738ecfe59117ee76cec668e3426483` | 0.35.13 Linux x86_64 独立工具 |

### 改造前入口

- 主线 Makefile 的 builder 调用 build-image.sh，test、build、package、update 进入 container-build.sh，容器内的 container-job.sh 同时安装依赖、编译和封装。CI 直接使用容器测试，Linux 候选工作流调用 make package，之后独立复验、按授权签名。
- build-update.sh 和旧源码发布器另有宿主机编译逻辑。发布器的安装、签名、前序程序及升级回退边界单独保留。
- 前端分支扩展 container-job.sh 的测试集合，保留单独的 frontend_acceptance 验证夹具。两套 Web 的压缩规则和预算报告不同。
- 后端分支的 container-build-rust.sh、rust-builder-image.sh、verify-rust-quality.sh 联合使用受控镜像、Cargo 与 npm 锁文件。Rust 会重新生成 Web 并假定两个提交相同，另有内嵌资源、前序、组件及可信审计回执检查。
- Devtool 负责读取配置、选择任务、依赖去重、同配置互斥与单任务产物收集。编译、隔离、来源、缓存和全批验收由项目负责。首版不修改工具源码。
