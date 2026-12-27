# Codex RC 前后端并行开发交接

## 统一清单与当前分工

[主线产品功能清单](product-inventory/README.md)统一维护产品定义、交互和验收要求。按[维护规范](product-inventory/MAINTENANCE.md)核对主线增量。本分支的实际进度、历史版本和复验方法见[前端进度](progress/frontend.md)。下方旧盘点资料沿用原始提交，旧版编写流程、工具和运行证据只用于历史复验。

| 分支 | 后续负责内容 |
| --- | --- |
| `feature/rust-rc-backend` | 在 `docs/progress/backend.md` 记录 Rust 实现、差距变化、源码位置、技术选型与评审、迁移计划和专项验证。 |
| `feature/rust-rc-frontend` | 在 `docs/progress/frontend.md` 记录前端重构、组件方案、交互差距与浏览器、移动端和多客户端专项验证。 |

按稳定功能编号查阅主线定义。联调前分别记录主线、前端和 Rust 的完整提交号，在独立副本复现。若实际行为与清单不符，注明触发条件、期望、实际结果和证据，再区分需求调整与实现差距。本次核对产品 `ee625a36`，同步清单 `96bfb982`。前后端、测试、HTTP 与事件契约按相同产品提交比对。

本次同步前的分支版本为 `cbe5000b`。[原始盘点](web-feature-inventory/README.md)只作历史复验，保留工具与证据，不再新增产品定义。从 `97ec1c85` 到 `c8322a9f` 的验收补充见[来源审计](product-inventory/reports/audit.md)。复核新组件时按[本轮变更](progress/frontend.md#changed)另记证据。

[本次组合验证](progress/frontend.md#paired)中，会话列表排序收到 405，设置完整写入收到 422。计划详情没有原生阶段时，工作台无法显示排序选择器。补入合成阶段后，排序写入也返回 422。

## 并行开发历史

2026-12-27 并行工作开始时的共同产品基线为 `ad33b035`，包含主线 `427337c0`。前后端分别克隆自同一远端，各自维护本地分支、暂存区、依赖和构建目录。先读 [README](../README.md)、[文档索引](index.md)、[仓库约束](../AGENTS.md) 和 [Rust 试用指南](rust-rc-server.md)。

## 前端历史基线更新（2026-12-27）

前端分支在 `9dcef1c2` 合入主线产品快照 `462e8e22`（v0.0.5），随后在 `28bfc346` 同步到 `6b5d8622`。最后一笔只更新部署交接记录。[主线 Web 清单](web-feature-inventory/README.md)及[逐条记录](web-feature-inventory/entries.jsonl)覆盖 24 个功能域、7,118 条入口，保留原有 6,046 个编号。[24 次提交的变化](web-feature-inventory/changes.md)中新增跨设备排序 H114。快照含 114 个 HTTP 操作及两条 WebSocket 通道。后端工作树与 Rust 实现进度由后端会话单独确认。

在前端工作树执行 `git diff --exit-code 6b5d8622 c8322a9f -- frontend/ backend/ tests/ docs/api-v2.json docs/events-v2.json` 可核对本轮盘点时的产品代码。[验证及复现说明](web-feature-inventory/verification.md)区分同步断言、驱动检查、独立控件观察和 Python 路由命中。[源码核销](web-feature-inventory/sources.md)重放覆盖 332 个前端文件，移除 20,542 段后剩余文件为零。26 项清单工具自检与 Chromium、WebKit、Firefox 离线阅读检查通过。手机使用模拟视口和触控，真实设备、生产服务与长稳未在本轮验证。

[后续主线补充清单](web-feature-inventory/post-6b5d8622.md)对照 `6b5d8622..4f89a7cf`，覆盖工作计划、目标确认、跨设备阶段排序与应用到原会话。联调时注意个人设置新增 `planStageOrder`，空闲会话的卸载等待上限改为 75 秒。此处仅记录后续变化，当时前端分支的产品代码仍停在原快照。

## 原盘点分工及复查

以下命令与切换前的分工表仅用于追溯历史盘点。日常实现状态与新证据见上方分支进度。

如需复查旧对照，可在包含后端历史的副本中按同一提交号读取三份文件。

```bash
backend_commit=$(git rev-parse --verify 76d85e7015d7fe3f1f1fc74097223794e509abca^{commit}) &&
  echo "$backend_commit" &&
  git show "$backend_commit:docs/feature-inventory/gaps.md" &&
  git show "$backend_commit:docs/feature-inventory/domains/F12.psv" &&
  git show "$backend_commit:docs/feature-inventory/comparison/by-domain/F12.md"
```

| 打开的目录 | 保持检出的分支 | 原始交付 |
| --- | --- | --- |
| `rust-rc-backend` | `feature/rust-rc-backend` | 主线和 Rust 的 24 个功能域对照、源码核销、测试证据、差距与后续迁移顺序。清单保存在此分支的 `docs/feature-inventory/`。本轮只做盘点和验证。 |
| `rust-rc-frontend` | `feature/rust-rc-frontend` | 独立开展前端工作，负责 Vue 工作台、交互、移动端、浏览器测试和前端适配。首先确认基线可用，按该会话收到的需求推进。分支名表示配合 Rust 服务端，前端基线是 Vue 3 和 TypeScript。 |

启动会话时在所选目录执行以下命令，核对目录、分支及尚未提交的改动。

```bash
git rev-parse --show-toplevel
git status --short --branch
git worktree list
```

两个会话分别提交自己的文件，不在另一工作树切换分支或操作其暂存区。代码对照以提交编号为准，避免使用他人尚未提交的文件。前端任务以新目录为准，后端验收继续使用主线原版工作台。

## 历史接口核查与联调须知

下列接口统计与实测对应各自的历史版本。本轮联调覆盖 `H114` 会话排序，以及 `H016` 的 `sessionMenuActions`、`sessionMenuOrder`、`planStageOrder`、`chatSwipeLeft`、`chatButtons`。回读与通知见[组合验证](progress/frontend.md#preferences)。

- 共同参考 [主线 HTTP v2](api-v2.json)、[事件契约](events-v2.json) 和实际运行结果。前端测试使用隔离模拟接口。后端保留原 Python、前端和 v2 契约。Rust 专有的 Mac 接入在独立验证脚本中声明。
- 初始基线的 113 个 HTTP 操作中，Rust 试用版有 58 个为占位，15 个登记了部分实现。可运行试用程序的 `--list-stubs` 查看。未实现的写入通常以 HTTP 422、`NOT_IMPLEMENTED`、`before_dispatch` 明确拒绝，部分查询带 `X-RC-Stub: true` 和空值或不可用标记。不可将占位或未验证结果解释为操作成功。原版工作台连接 Mac 需要先登记该端点的主机公钥。
- 需要接口变动时，在交接记录中给出功能编号、调用方法或事件、请求及响应样例、权限条件、失败行为、两端负责人和对应提交。共同确定契约后再更新源契约和生成类型。用合成样例，禁止带入真实会话和凭据。
- 联调时用前端分支自己的 `frontend/dist` 和选定的 Rust 提交在独立构建目录编译，或在一次性集成工作树合并两个明确的提交。已编译的发行程序内嵌静态资源，不能用它验证后来改动的 Vue 源码。不要将前端改动直接合入仍要求原版工作台的后端盘点基线。
- 默认服务地址为 `https://127.0.0.1:6202`。需要同时启动两个实例时，第二个实例用独立测试配置显式指定另一个空闲回环端口、私有新目录和测试账号。开发验证不得共用状态库、证书密钥目录或生产环境。已有 SSH、FRP、共享 Codex 后台和线上服务保持原状。

## 历史验收依据

以下是历史基准的复查方式。新一轮结果按具体提交另行登记。

前端独立目录首次准备依赖用 `npm --prefix frontend ci`。本次初始化已完成依赖安装、类型检查和 57 项领域测试。此后按改动运行对应检查。

```bash
npm --prefix frontend run typecheck
npm --prefix frontend run test:domain
npm --prefix frontend run build
npm --prefix frontend run test:workspace:domains
npm --prefix frontend run test:browser
```

后端按 [Rust 验证与边界](rust-rc-server.md#验证与边界) 测试实际 CLI。用 `git diff --exit-code 427337c0 ad33b035 -- frontend/ backend/ tests/ docs/api-v2.json docs/events-v2.json` 核对盘点期间的共享代码。Windows x64 和 Apple Silicon 的交叉编译、代理模拟、原生运行分别记录，尚无原生实机验收结论。

交接时注明分支及提交、已验功能、未验场景、待协调接口与复现命令。最终合并和部署另行安排。本次分工没有更改主线、线上服务或发行版本。
