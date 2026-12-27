# Codex RC 前后端并行开发交接

2026-12-27 的共同产品基线为 `ad33b035`，包含主线 `427337c0`。两个工作目录是同一 Git 仓库的独立工作树。各自有代码、暂存区、依赖和构建目录，共享分支引用与 Git 对象。先读 [README](../README.md)、[文档索引](index.md)、[仓库约束](../AGENTS.md) 和 [Rust 试用指南](rust-rc-server.md)。

## 会话分工

后端分支的[功能对照入口](feature-inventory/README.md)按稳定编号记录两个基线。前端会话可在自己的工作树以只读方式查看已提交的清单，不必切换分支。每次交接记录所用的后端提交，避免把较晚的界面改动算进此次基线。

[逐项方案对照](feature-inventory/comparison/README.md)沿用同一批编号。交接时用功能编号标明当前行为、拟调整的协议语义、原前端可以观察到的变化和待验证场景。先核对发送与追加、审批结算、额度和共享账号撤权。静态建议只供讨论，现行契约和实现状态仍按两个基线核对。

```bash
git rev-parse feature/rust-rc-server
git show feature/rust-rc-server:docs/feature-inventory/gaps.md
git show feature/rust-rc-server:docs/feature-inventory/domains/F12.psv
git show feature/rust-rc-server:docs/feature-inventory/comparison/by-domain/F12.md
```

| 打开的目录 | 保持检出的分支 | 当前交付 |
| --- | --- | --- |
| `rust-rc-backend` | `feature/rust-rc-server` | 主线和 Rust 的 24 个功能域对照、源码核销、测试证据、差距、后续迁移顺序及外部项目评审。清单保存在此分支的 `docs/feature-inventory/`。本轮只做盘点、分析和验证。 |
| `rust-rc-frontend` | `feature/rust-rc-frontend` | 独立开展前端工作，负责 Vue 工作台、交互、移动端、浏览器测试和前端适配。首先确认基线可用，按该会话收到的需求推进。分支名表示配合 Rust 服务端，前端基线是 Vue 3 和 TypeScript。 |

启动会话时在所选目录执行以下命令，核对目录、分支及尚未提交的改动。

```bash
git rev-parse --show-toplevel
git status --short --branch
git worktree list
```

旧目录名 `codex-rc-win` 在本机是指向后端目录的兼容链接，不用于另开一份工作。两个会话分别提交自己的文件，不在另一工作树切换分支或操作其暂存区。代码对照以提交编号为准，避免使用他人尚未提交的文件。前端任务以新目录为准，后端验收继续使用主线原版工作台。

## 接口与联调

- 共同参考 [主线 HTTP v2](api-v2.json)、[事件契约](events-v2.json) 和实际运行结果。前端测试使用隔离模拟接口。后端保留原 Python、前端和 v2 契约。Rust 专有的 Mac 接入在独立验证脚本中声明。
- 基线的 113 个 HTTP 操作中，58 个为占位，15 个登记了部分实现。可运行试用程序的 `--list-stubs` 查看。未实现的写入通常以 HTTP 422、`NOT_IMPLEMENTED`、`before_dispatch` 明确拒绝，部分查询带 `X-RC-Stub: true` 和空值或不可用标记。不可将占位或未验证结果解释为操作成功。原版工作台连接 Mac 需要先登记该端点的主机公钥。
- 需要接口变动时，在交接记录中给出功能编号、调用方法或事件、请求及响应样例、权限条件、失败行为、两端负责人和对应提交。共同确定契约后再更新源契约和生成类型。用合成样例，禁止带入真实会话和凭据。
- 联调时用前端分支自己的 `frontend/dist` 和选定的 Rust 提交在独立构建目录编译，或在一次性集成工作树合并两个明确的提交。已编译的发行程序内嵌静态资源，不能用它验证后来改动的 Vue 源码。不要将前端改动直接合入仍要求原版工作台的后端盘点基线。
- 默认服务地址为 `https://127.0.0.1:6202`。需要同时启动两个实例时，第二个实例用独立测试配置显式指定另一个空闲回环端口、私有新目录和测试账号。开发验证不得共用状态库、证书密钥目录或生产环境。已有 SSH、FRP、共享 Codex 后台和线上服务保持原状。

## 各自验收

前端独立目录首次准备依赖用 `npm --prefix frontend ci`。本次初始化已完成依赖安装、类型检查和 57 项领域测试。此后按改动运行对应检查。

```bash
npm --prefix frontend run typecheck
npm --prefix frontend run test:domain
npm --prefix frontend run build
npm --prefix frontend run test:workspace:domains
npm --prefix frontend run test:browser
```

后端按 [Rust 验证与边界](rust-rc-server.md#验证与边界) 测试实际 CLI。用 `git diff --exit-code 427337c0 HEAD -- frontend/ backend/ tests/ docs/api-v2.json docs/events-v2.json` 核对盘点期间的共享代码。Windows x64 和 Apple Silicon 的交叉编译、代理模拟、原生运行分别记录，尚无原生实机验收结论。

交接时注明分支及提交、已验功能、未验场景、待协调接口与复现命令。最终合并和部署另行安排。本次分工没有更改主线、线上服务或发行版本。
