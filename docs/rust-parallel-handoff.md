# Codex RC 前后端并行开发交接

## 统一清单与当前分工

[主线产品功能清单](product-inventory/README.md)统一维护产品定义、交互和验收要求。按[维护规范](product-inventory/MAINTENANCE.md)核对主线增量。本分支的实际进度、历史版本和复验方法见[后端进度](progress/backend.md)。下方旧盘点资料沿用原始提交，旧版编写流程、工具和运行证据只用于历史复验。

| 分支 | 后续负责内容 |
| --- | --- |
| `feature/rust-rc-backend` | 在 `docs/progress/backend.md` 记录 Rust 实现、差距变化、源码位置、技术选型与评审、迁移计划和专项验证。 |
| `feature/rust-rc-frontend` | 在 `docs/progress/frontend.md` 记录前端重构、组件方案、交互差距与浏览器、移动端和多客户端专项验证。 |

按稳定功能编号查阅主线定义。联调前分别记录主线、前端和 Rust 的完整提交号，在独立副本复现。若实际行为与清单不符，注明触发条件、期望、实际结果和证据，再区分需求调整与实现差距。本次核对产品 `ee625a36`，同步清单 `96bfb982`。前后端、测试、HTTP 与事件契约按相同产品提交比对。

本次同步前的分支版本为 `afe94fd9`。[原始盘点](feature-inventory/README.md)只作历史复验，保留工具与证据，不再新增产品定义。原有 940 项任务保持顺序，[两项新增偏好](progress/backend.md#new-tasks) F21-140、F21-141 已在 [P5-08](progress/backend.md#p5-08) 实现并验证。

[早期组合验证](progress/backend.md#paired)中，会话列表排序收到 405，设置完整写入收到 422。计划详情没有原生阶段时，工作台无法显示排序选择器。补入合成阶段后，排序写入也返回 422。

[当前后端交接](progress/backend-handoff.md)列出全部 84 个阶段和逐项证据。[P6 总验收](progress/backend-p6.md)记录 942 项复核结果、保留差异和 5 项实机缺证。原工作台接 [P5 固定候选](progress/backend-p5.md) 时，H114 单目标和跨目标保存、H016 完整设置保存均返回 200。原始 405、422 保留在下方历史记录。主线 `9b68fa97` 中计划上报、有效清单保留和偏好读取已按[增量记录](progress/backend.md#main-9b68fa97)同步到 Rust，前端仍使用冻结版本。

## 并行开发历史

2026-12-27 后端分支先合入主线 `8906252a`，又依次合入 `3e168c4a` 和 `d2af81d9`。后端合并提交 `f4d78516` 的第一父提交是 `7632e888`，第二父提交是主线 `d2af81d9`。只读核对时，独立前端分支已在 `1a85c8f2` 合入同一主线。当时的主线合并未改动前端工作树。前后端分别克隆自同一远端，各自维护本地分支、暂存区、依赖和构建目录。先读 [README](../README.md)、[文档索引](index.md)、[仓库约束](../AGENTS.md) 和 [Rust 试用指南](rust-rc-server.md)。

当时的[主线增量](feature-inventory/updates/d2af81d9.md)从上次清单的 `7fa96714` 起算。用 `git diff 7fa96714 d2af81d9 -- frontend/ docs/api-v2.json docs/events-v2.json` 可查看两版差异。联调前再核对双方各自选用的提交，避免混入另一边尚未提交的文件。

## 原盘点分工及复查

以下命令与切换前的分工表仅用于追溯历史盘点。日常实现状态与新证据见上方分支进度。

后端分支的[功能对照入口](feature-inventory/README.md)按稳定编号记录两个基线。核对时以选定的提交为准，避免把较晚的界面改动算进此次基线。

[逐项方案对照](feature-inventory/comparison/README.md)沿用同一批编号。交接时用功能编号标明当前行为、拟调整的协议语义、原前端可以观察到的变化和待验证场景。先核对发送与追加、审批结算、额度和共享账号撤权。静态建议只供讨论，现行契约和实现状态仍按两个基线核对。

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
| `rust-rc-backend` | `feature/rust-rc-backend` | 主线和 Rust 的 24 个功能域对照、源码核销、测试证据、差距、后续迁移顺序及外部项目评审。清单保存在此分支的 `docs/feature-inventory/`。本轮只做盘点、分析和验证。 |
| `rust-rc-frontend` | `feature/rust-rc-frontend` | 独立开展前端工作，负责 Vue 工作台、交互、移动端、浏览器测试和前端适配。首先确认基线可用，按该会话收到的需求推进。分支名表示配合 Rust 服务端，前端基线是 Vue 3 和 TypeScript。 |

启动会话时在所选目录执行以下命令，核对目录、分支及尚未提交的改动。

```bash
git rev-parse --show-toplevel
git status --short --branch
git worktree list
```

两个会话分别提交自己的文件，不在另一工作树切换分支或操作其暂存区。代码对照以提交编号为准，避免使用他人尚未提交的文件。前端任务以新目录为准，后端验收继续使用主线原版工作台。

## 历史接口核查与联调须知

下列接口统计与实测对应各自的历史版本。本轮联调覆盖 `H114` 会话排序，以及 `H016` 的 `sessionMenuActions`、`sessionMenuOrder`、`planStageOrder`、`chatSwipeLeft`、`chatButtons`。回读与通知见[组合验证](progress/backend.md#preferences)。

- 共同参考 [主线 HTTP v2](api-v2.json)、[事件契约](events-v2.json) 和实际运行结果。前端测试使用隔离模拟接口。后端保留原 Python、前端和 v2 契约。Rust 专有的 Mac 接入在独立验证脚本中声明。
- 会话列表手动排序涉及 `F21-030`、`F21-031` 和 `F21-117` 至 `F21-133`。主线单目标和跨目标换位均改用 `PATCH /api/v2/session-order`。Rust 未注册该方法，[四项隔离操作](feature-inventory/crosscheck.md#会话排序与原版接口回归)均返回 405，原版冒烟在匿名路由检查处中止。补齐时核对整组授权、修订、隐藏位置、已读互斥和提交后通知，不能让前端退回旧写法。
- 同时核对 `PUT /api/v2/appearance`。新工作台每次提交完整设置，包括两组菜单字段。Rust 当前拒绝这些字段，[9 个单项保存操作](feature-inventory/crosscheck.md#原版设置面板兼容性)均返回 422。补齐应在 Rust 端进行，保留原版工作台和严格校验，继续区分字段省略与显式清空。目标重拟还要分别核对原生空闲条件和版本，菜单排序不能执行会话命令。
- 主线 114 个 HTTP 操作，Rust 注册 113 个。58 个占位包括 17 个类型化响应和 41 个明确拒绝，另有 15 个登记了部分实现。`--list-stubs` 只报告已登记的内容，不含缺失路由。明确拒绝的写入通常以 HTTP 422、`NOT_IMPLEMENTED`、`before_dispatch` 明确拒绝，部分查询带 `X-RC-Stub: true` 和空值或不可用标记。不可将占位或未验证结果解释为操作成功。原版工作台连接 Mac 需要先登记该端点的主机公钥。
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

后端按 [Rust 验证与边界](rust-rc-server.md#验证与边界) 测试实际 CLI。在后端工作树用 `git diff --exit-code d2af81d9 76d85e70 -- frontend/ backend/ tests/ docs/api-v2.json docs/events-v2.json` 核对盘点期间的共享代码。Windows x64 和 Apple Silicon 的交叉编译、代理模拟、原生运行分别记录，尚无原生实机验收结论。

交接时注明分支及提交、已验功能、未验场景、待协调接口与复现命令。两个开发分支的合并和部署另行安排。本地 `main` 仅快进至远端主线，没有接收后端分支改动。本轮未修改线上服务或发行版本。
