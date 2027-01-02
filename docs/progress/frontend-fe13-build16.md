# FE13.14b · 两套前端的 Devtool 构建

2026-12-29 · 前端开发分支 · [FE13 计划](frontend-fe13.md) · [构建框架](../build-framework.md) · [独立验收](frontend-fe13-acceptance.md) · [四组交接](frontend-fe13-integration.md)

## 当前入口

本分支只启用下表两组。两套 Web 都使用 Vue 3、TypeScript 和各自的 npm 锁。原版工作流 `linux-release.yml` 始终指定 A。C/D 依赖 Rust 服务，由独立联调会话按固定来源准备。

| 组合 | Web | Python | 配置 |
| --- | --- | --- | --- |
| A | `frontend/` | `backend/` | [config-origin-backend-origin-frontend](../../configs/build/config-origin-backend-origin-frontend.toml) |
| B | `rust-frontend/` | `backend/` | [config-origin-backend-rust-frontend](../../configs/build/config-origin-backend-rust-frontend.toml) |

在可信、完整的 Git 检出核对[工具和校验值](../tools/devtool.md)，按[构建环境要求](../build-framework.md#第一次构建)准备 Linux、Docker 和下载。以下命令都从仓库根运行。每次显式传入完整配置名，避免受检出中既有偏好影响。

```bash
sha256sum -c devtool.sha256
./devtool --version
./devtool build -b config-origin-backend-origin-frontend
./devtool build -b config-origin-backend-rust-frontend
./devtool build test -b config-origin-backend-origin-frontend --jobs 4
./devtool build test -b config-origin-backend-rust-frontend --jobs 4
```

需要分别选择前后端时，先将参数转为一个配置名。以下例子构建 B 并执行隔离服务验证。解析失败时整条命令停止。

```bash
profile=$(bash scripts/build-selection.sh --frontend=rust --backend=origin) &&
  ./devtool build test-integration -b "$profile" --jobs 4
```

- [选择脚本](../../scripts/build-selection.sh)只输出名称。两项各接受一次 `origin` 或 `rust`，缺省取 `origin`。重复、未知、受控源码、依赖锁或配置缺失均拒绝，不会获取其他分支。原生 Devtool 用 `-b`，不直接识别这两个选项。
- 只在需要保存本地偏好时运行 `./devtool config set -b config-origin-backend-rust-frontend`。以后省略 `-b` 的调用使用该配置。首次使用须先给出有效配置，正式工作流不读取开发者的选择。
- `check` 冻结实际工作区。核对 `output/<配置>/build/check/inputs.json` 中的 `profile`、`commit`、`dirty`、`run`、`snapshot`、`sources`、`locks` 和 `contracts`。普通构建使用工作区实际字节。`check-package`、`check-update` 要求干净提交和有效前序。`OUT` 导出到全新独立路径。
- `output/<配置>/target/{frontend,backend}/build-evidence.json` 分别记录 Web 和服务证据。将 `frontendSha256` 与 `assets-manifest.json` 及 `test-integration` 实际 HTTPS 结果交叉核验。另查 `.local/acceptance/<run>/<配置>/` 各步的回执、失败附件及整体退出码。网络审计缺失和只完成单项均不能算完整 `test` 通过。

## 从主线同步

本批从 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9` 同步至 `5bfac26db9f1c9834ce4deb49451468372cf7fe8`，共 43 个提交。前端父提交为 `f4371eb3a20019a6e6a85c1eeba4f134b633f9c4`。合并时核验下列 Git 对象。产品代码、资源及对照测试的后续整改另记。

| 路径 | 对象 | 处理 |
| --- | --- | --- |
| `frontend` | `bfec755c8dba71eabd574978cdaf31286dd026a9` | 与主线相同。只有两份焦点测试从旧基线变动。 |
| `backend` | `9d6cf600fe3771035e6b68b950d2ee3e986f7b24` | 与主线相同，未发生变化。 |
| `docs/product-inventory` | `1378274c79be16a20d3456afa83244b7e8a544a0` | 整树与主线相同。变更涉及 F15-015、21 项 F24 和 W18-565。 |
| `docs/api-v2.json` | `99948230970fedf6b9cf6fed3ff30d25267ce07b` | 与主线相同，未发生变化。 |
| `docs/events-v2.json` | `2dcc9cd68e2382aff733b9d0b67e245033853874` | 与主线相同，未发生变化。 |
| `rust-frontend` | `a57bdbff19c9c96abf6928df915ae838b00d2c89` | 合并时与前端父提交相同。 |

七处冲突分别核对了原入口、调用点及替代测试。

1. 沿用主线删除 Makefile、`scripts/container-build.sh` 和 `scripts/container-job.sh`。FE13.2 的[历史命令](frontend-fe13-baseline.md)只在当时的检出使用。构建由主线任务图统一管理。
2. [许可核验](../../scripts/collect-release-notices.py)和[候选清单](../../scripts/inventory-linux-candidate.py)接收任务传入的 `--frontend` 目录，沿用主线的合法值限制。
3. [单文件探测](../../scripts/portable-bundle-smoke.py)统一用 `--assets-manifest`，校验实际对外提供的全部文件。保留原 FE13.2 的[装配反例](../../scripts/frontend_acceptance/test_fe13_build.py)，包括字节被换、压缩损坏、链接和缺入口检查。
4. [CI](../../.github/workflows/ci.yml)保留 Ubuntu 24.04、Python 3.13.5、固定版本的 Actions 和 Devtool 校验。A/B 分两个作业，独立执行 `test`。从 `RUNNER_TEMP` 读取当前失败的 TAP 或浏览器日志，按前端目录标注文件、按组合命名附件。[工作流测试](../../tests/build/test_workflows.py)执行实际分发和失败注记脚本，覆盖无效目标和新版专属套件。

原五项选择测试迁入[构建框架测试](../../tests/build/test_frontend_selection.py)。它们在临时仓库调用真实 Devtool，检查缺省值、显式选择、非法参数、缺源码或锁、任务定义、保存值隔离、导出冲突以及脏工作区处理。[Web 任务](../../scripts/build/web-tests.sh)对 B 继续发现并执行 `test_fe13_*.py` 和原有业务套件。

## 合并预演证据

锁定 Devtool 0.35.13，工具 SHA-256 为 `65a778f01c9627ab369b6325611b504f725024040dba5c978ac83b027a89b4c4`。先解决七处冲突，在隔离 Git 仓库验证合并树 `d096ee412d075b6e02998ed873968b72f4683fcf`，两组输入均为干净快照 `dbbcede3b643d20f6a4b2a1bd6cbd7758032baa86cea6634a369581468bac1a4`。此树仅用于构建预演，尚未加入后续验收工具适配和本页文档。

- 缓存来自已有离线下载的私有副本。第一次 B 在 npm 缓存有组写权限时按规则失败。仅收紧该副本权限后复验。镜像为 `sha256:73d4dbfbeb93e5ddac3dfc0d0e3eebb5c961f9a1c02000da265c019569884b42`。
- 用 `OFFLINE=1 ./devtool build <任务> -b <完整配置> --jobs 4` 独立运行 `test-framework`、`test-contract`、`test-integration`。每组 77 个框架测试、契约和类型生成比较、两个双客户端测试均通过。隔离单文件首次登录、HTTPS/WSS、改密和重启通过。此处没有运行完整 `test` 或打包升级。
- 清单同步后，单独将 B 及其验收脚本导出到无 Git 的目录，初次执行有六个模块因旧清单锁拒绝加载。增加[同版校验和历史表重建](../../scripts/frontend_acceptance/fe13_inventory.py)后，同条件 82/82，再在开发检出验证 82/82。保留 FE11、FE12 和 FE13.4 既有快照，按候选实际清单、前端、后端及契约树核对，未知组合拒绝。旧版结果仍指向原始基线。

| 组别 | 实际 HTTPS 文件 | Web 资源 SHA-256 | Linux 单文件 SHA-256 |
| --- | ---: | --- | --- |
| A | 221 | `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a` | `31c3f32dd639d819c1503aab195a193341b2b0136f08587d4882b24c5f94d2ba` |
| B | 275 | `a42ddd19ef4d1b9adeb29d788bdf2cf8ad4b26983a9413d9f2870efb608c6ba1` | `1657b010c33325bbf736cb91817cf597fc6497cb99feaa6d8cdf8cfb55a6c0a0` |

这批框架验证没有触及正式服务、共享后台、真实账号及真实业务。后续功能、三内核和逐号证据按[独立验收](frontend-fe13-acceptance.md)的具体提交判断。

<a id="fe13-devtool-3514"></a>

## 2026-12-30 · FE13.14d 主线工具与中断复验

从 `fd67b722` 在前端分支合并 `315a1e8b986f4692015035fe19a591ed0c86f46a`，合并提交 `bbf26e9a7817e8f1f9c740f37ec6978b34c26356`。主线自 `e31dde22` 增加 `d8721926` 及清单提交，仅修改已有定义 [F24-094](../product-inventory/features/F24.md)，无增删交互。主线工具为 0.35.14，`sha256sum -c devtool.sha256` 通过，SHA-256 为 `ae5d17509367544061f9fee72266a2ba66e41a46b4a45afe963d9c92f6027595`。上节 0.35.13 结果只对应合并预演。

- 合并预演无冲突。保留两项 Web 工作流、原版发行项和新版专用配置。以合并提交对照第二父提交，`frontend`、`backend`、两份 v2 契约及全部产品清单目录差异为空。新清单 Git 树为 `fb2be9e61fe90ee7ecae5caa1908bdd90560d9e4`。
- 新表初次运行旧清单锁，6 项有 3 项报错。为[清单来源验证](../../scripts/frontend_acceptance/fe13_inventory.py)登记实际完整摘要，逐层还原最新两次 F24-094 变更及之前的 BUILD-16 定义与位置变化。6/6 [清单测试](../../scripts/frontend_acceptance/test_fe13_inventory.py)复验通过，包含混用新旧输入、篡改、缺少文件和无 Git 导出。FE13 工具测试 98/98。映射为 1442 F、7152 个生效 W，另追溯 6 项替代。提交位置核对 17257 项相同、4511 项对齐、122 项经复核，无未解位置。此计数只反映引用。
- 本地构建框架 79/79。另用两个独立干净检出、离线依赖和上节同一镜像，`OFFLINE=1`，各配置逐次执行 `test-framework`、`test-contract`、`test-integration`，每次使用 `./devtool build <任务> -b <完整配置> --jobs 4`。每组框架 79/79，契约和生成类型校验通过，隔离服务 2/2，实际单文件校验协商编码、首次运行、改密及重启。各组实际值如下。

| 配置 | HTTPS 响应数 | Web 资源 SHA-256 | Linux 单文件 SHA-256 |
| --- | ---: | --- | --- |
| A | 221 | `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a` | `31c3f32dd639d819c1503aab195a193341b2b0136f08587d4882b24c5f94d2ba` |
| B | 275 | `cf044df4a40f10aa80c4f1aeaa29019f52864a64a680c29413d78a3659f0a034` | `be2df198275d1d2ea22959be01d39d3f2a5d80702d7605af35a1634a16e45148` |

### 中断与同配置重试

`f9fc042b` 每组另用一份专属干净检出，无既有输出、无远端，只有私有离线依赖。以 `OFFLINE=1 ./devtool build frontend -b "$profile" --jobs 4` 创建单独进程会话。仅在当前检出 `build/frontend` 下读取[本轮控制器](../../scripts/build/_container.py)登记的完整容器 ID。核对 ID、运行状态、禁网、工作目录挂载与编译命令。确认[回执](../../scripts/build/artifacts.py)为 `incomplete`，此时相同配置并发调用必须以 `output busy` 退出 2。再次确认本轮任务仍在运行，第一次只对自己启动的入口发送 SIGINT，第二次向自己创建的入口进程组发送 SIGTERM。每次等入口退出、精确对应的容器消失、回执仍未完成且没有发布 Web 成功证据后才继续。

| 配置 | 信号 | 入口退出码 | 入口退出秒数 | 确认容器移除秒数 | 原回执 |
| --- | --- | ---: | ---: | ---: | --- |
| A | SIGINT | 130 | 0.515 | 0.952 | incomplete |
| A | SIGTERM | 143 | 0.464 | 1.011 | incomplete |
| B | SIGINT | 130 | 0.464 | 1.166 | incomplete |
| B | SIGTERM | 143 | 0.464 | 0.910 | incomplete |

两组第三次调用的运行编号分别为 `20261229T170515Z-26c04cea9b3b4e789cab6989237fb24e` 和 `20261229T170405Z-2bd153d7c3634defb3cdbfa3867da3ea`。均重新编译，未命中 Web 缓存。逐组核对本轮来源、清单文件数及摘要与上表一致，最终回执 `verified`。两份中断回执在重试前后字节摘要相同。中断时长从发送信号起算，含 Docker 状态读取开销。该专项只覆盖 Web 编译、锁冲突、回执与容器退出，未独立重做[主线的 32 种宿主任务时序](build-framework.md#devtool-interrupt)。没有连接实际业务或部署。

<a id="fe13-build-0c923c75"></a>

## FE13.15c · 两套前端与 Python 的实包复验

2026-12-30，`0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b`。A 的前端和两组的 Python 与 `315a1e8b` 同树。共使用五个独立、干净的本地检出。各自先核对 `devtool.sha256` 和分支，再由选择脚本生成配置。构建镜像摘要为 `sha256:73d4dbfbeb93e5ddac3dfc0d0e3eebb5c961f9a1c02000da265c019569884b42`。依赖来自已准备的构建缓存，依赖审计明确联网。无正式发布或在用服务操作。

| 配置 | 独立 test | package 或 update | 升级来源 | 共享 / 保留旧资源 | 暂存后公开文件 | 单文件字节 |
| --- | --- | --- | --- | --- | --- | --- |
| A | 第 3 次通过 | package 首次通过 | `91a7096a` | 46 / 46 | 351 | 50,430,432 |
| B | 第 3 次通过 | package 第 2 次通过 | `0a2e3791` | 23 / 73 | 464 | 50,609,312 |
| B | 同上一行 | update 第 5 次通过 | `0a2e3791` 的独立旧包 | 23 / 119 | 594 | 52,129,432 |

每个成功任务均有 Python 1015 条被发现并纳入运行，其中跳过 10 条。A 的 7 组 TAP 合计 614 次，B 的 21 组合计 2155 次，逐组核对通过数、失败数、取消数和跳过数。不同组可能包含同一用例。B 包括 11 条架构保护、409 条 FE13 浏览器检查及 695 条工作台领域检查。工作台预算、身份预算、静态资源检查通过。普通构建 A/B 分别服务 221/283 个 HTTPS 资源，包含两类压缩响应。以上结果属于该提交，批量位置修复另测。

两次 test 的首次、B package 的首次和 B update 的第 1、2、4 次均停在 npm 审计的 TLS 连接阶段。B update 第 3 次为 HTTP 400。A、B 的第 2 次 test 未给 `RC_ONLINE_AUDIT=1`，按工具规则停止。重新提供审计开关后完整重跑，保留每一次失败。五个成功任务均为无源码改动的同版本重建。

| 任务 | 单文件 SHA-256 | 归档 SHA-256 |
| --- | --- | --- |
| A package | `1a47240a8af512fc221e5b6ae09fd893a03bb81959f2994e14aa7009e12b8905` | `ecbaf68a137a473e6ce3915cc35db3d7fc29c570c2f2d3524aa9e45b35058dbd` |
| B package | `9cb4acd1181e7ed2955e5476aea26dcd1239214359cb97d6788eb487d543fc29` | `103abcdc09c36fd288935962300bb39612e10a0a74e4809c8a0382dc45176070` |
| B update | `3913bf7a289d50308cd0a6296f6a23277601723a131d8d281b6ca78f73793da6` | `6949272058e910197c8b3ce024f71334d94913c0a7e8c5cba424ac7a0d1f728a` |

- 自主复算源码时按实际前端目录和 `backend` 的 Git 路径、可执行位与文件内容分别散列。核对候选、组件和随包证据的提交、源树、前版、资源摘要及二进制。A 的新建 Web 资源摘要为 `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a`。B 两次均为 `58ef870a1d59acc205d691b536bb1783fdb9cbbe8517d210b165054c2a59fc0c`。保留的旧资源集合不同，暂存后的摘要和最终单文件不同。
- 独立复算压缩包外层校验及内层五个文件摘要，核对六个归档成员的类型、权限和所有者。使用临时目录实际运行首次改密、HTTPS/WSS、重启、升级和回退。B update 输入旧单文件 SHA-256 为 `3963f428cab61f8284999f59dc0ea986942fe1b3dd39ba796ea0fdd9f0973bad`。
- [跨版页面专项](frontend-fe13-acceptance.md#跨版本页面)取 `0a2e3791` 旧前端和同一 B 候选的独立构建，准备出的 `portable-release.json` 与 B package 中相同。三核各桌面与模拟触摸 6/6，换代后新标签订阅、增量及命令零写入成立。该项使用合成通道，和上项的实际服务启动分开。
- 两个 package 的许可复核均列出 `python/http_ece==1.2.1` 缺文本，待发布负责人复核。update 只生成组件记录。以上限于开发候选验收。

复验使用 [Devtool 配置说明](#当前入口)。对每个任务使用不同的干净目录。A、B 的 package 分别设置上表对应的完整 `PORTABLE_BASELINE` 提交。update 使用对应的独立旧包，运行前核对 `PREVIOUS_SHA256`，清除 `PORTABLE_BASELINE`。

~~~bash
set -euo pipefail
sha256sum -c devtool.sha256
test -z "$(git status --porcelain)"
profile=$(bash scripts/build-selection.sh --frontend="${web:?origin 或 rust}" --backend=origin)
export OFFLINE=1 RC_ONLINE_AUDIT=1
# 在各自的检出设置 task，打包或升级时另给未占用的 OUT 和上文的前版输入
./devtool build "${task:?test、package 或 update}" -b "$profile" --jobs 4
~~~

### 整份资源清单交叉验证

原有 [FE13.2 负例](frontend-fe13-baseline.md)使用旧的 `frontend-embedded.json`。此处使用上文两个成功 test 生成的两份完整 `target/frontend/assets-manifest.json` 和同次 `target/backend/codex-rc`。先对每份目录逐路径复算内容和全树摘要，核对前后端任务号、源码版本、配置、二进制摘要和干净状态。四次均在各自临时私有目录独立启动实际单文件。没有修改清单、字节或预期。

| 服务 | 检查清单 | 进程退出 | 实际结果 |
| --- | --- | --- | --- |
| A | A | 0 | HTTPS 221 个响应通过，首次改密、WSS 和重启通过 |
| B | B | 0 | HTTPS 283 个响应通过，首次改密、WSS 和重启通过 |
| A | B | 1 | `assets/AgentDetails-DWNy-jXt.js` 状态或编码不符 |
| B | A | 1 | `assets/AttachmentPreview-DML_RJFB.css.gz` 的实际响应字节摘要不符 |

[实际响应核验](../../scripts/build/http_assets.py#L7)先检查被测清单自身完整性，再按声明编码逐项读取 HTTPS 原始字节。反例均到达第二步。检查使用 test 产物，与上方 package、update 的旧资源保留范围分开。

~~~bash
# a、b 指向两个独立检出 output/<配置>/target 的绝对路径。四组分别执行并检查输出。
PYTHONPATH=backend:tests:scripts .venv/bin/python -B scripts/portable-bundle-smoke.py \
  "${service:?a 或 b 的实际目录}/backend/codex-rc" \
  --assets-manifest "${manifest:?a 或 b 的实际目录}/frontend/assets-manifest.json"
~~~

<a id="fe13-build-5cc8"></a>

## FE13.16 · 交付候选的构建与升级

2026-12-30 · [交付说明](frontend-fe13-delivery.md) · [指标和限制](frontend-fe13-performance.md#fe13-perf-5cc8) · [复现命令与版本输入](#fe13-build-0c923c75)

两套安装包来自干净的 `5cc8be9c91411479e6b0c547964b2a0d14447521`。独立检出、临时状态、相同构建镜像 `sha256:73d4dbfbeb93e5ddac3dfc0d0e3eebb5c961f9a1c02000da265c019569884b42`，前版和选择方法沿用上节。A 使用原版前端，B 使用新版前端，两组均打包 Python。未发布、替换在用程序或操作用户数据。

| 任务 | 结果 | 升级来源 | 普通 / 暂存后 HTTPS 文件 | 共享 / 保留旧资源 | 单文件字节 |
| --- | --- | --- | --- | --- | ---: |
| A package | 第 2 次通过 | 91a7096a | 221 / 351 | 46 / 46 | 50,430,432 |
| B package | 首次通过 | 0a2e3791 | 283 / 464 | 23 / 73 | 50,609,440 |

### 打包过程中的校验

[构建基线](../../configs/build/build-baseline.toml#L86)将框架、契约、隔离服务、前端和后端校验合并为 `test`。`package`、`update` 都强制依赖它。已停止与打包重复的独立任务。不同产物单独核对各自的构建回执。

- 两组安装包的完成回执中的源码、配置、快照和运行编号与各自的构建证据一致。开发环境 Python 各发现并纳入 1,015 个用例，其中各跳过 10 个。两个 package 在打包环境另核对同一份 Python 测试集合，不重复计数。
- A 的 7 组 TAP 共 614 次，B 的 21 组共 2,160 次。每组计划数与通过数相同，失败、取消、跳过和待办均为 0。B 含 414 条 FE13 检查、695 条工作台领域检查。用例可能跨组重复。这些次数不换算为功能覆盖。类型、格式和构建检查通过，B 的架构、身份调用与资源预算未超限。
- A 的首个 package 在[共享登录夹具](../../scripts/test-shared-login.py#L61)等待服务退出时失败。退出栈报 WebSocket 已处于 closing 状态，清理时另见 SQLite 打开失败。第二次同版完成。保留首败，不据此断定根因。
- A 单独运行 `test` 的首次在 npm 审计遇 HTTP 400，第二次在[首次按键后等待选项可见](../../frontend/tests/workspace/accessible-controls.mjs#L83)超时 8 秒，未到达零写入断言。I005 的[直接对照](frontend-fe13-collab.md#fe13-collab-5cc8)单列。A 第三次独立任务和 B 的独立任务均按要求中止，退出 130。它们不记通过。

### 产物身份与验收边界

| 任务 | 单文件 SHA-256 | 归档 SHA-256 |
| --- | --- | --- |
| A package | `f69e4071a5626c33cc5728c83ef1108df50776aafec318f0b845a43eee60e6ac` | `feb3c6d743fc254f7a4462308ea0b393a52232d3c9e23d537bd718b6b1a8d6f1` |
| B package | `f2f2149e29eab80cfdd1fac469fe757ed472bee1e7897f87c822eda00e5766f4` | `0d7b9869d23bbf1340530fc55b001ec50cf7b1fca084cb4faa06fe0decf9fb70` |

| 任务 | 新建资源 SHA-256 | 暂存后资源 SHA-256 |
| --- | --- | --- |
| A package | `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a` | `53304b72d9e79be6575284fa0271bc2153478dbe78f507e8932d4930f4b01a37` |
| B package | `b430c72d7d5098a7f3b0fe706dc313b867c607d7fc5387da731db04f5625f0fe` | `c387a389a8249e40ae840e8e6dcf8f66f2bd9d5999c3cad1942f1ce8e6fec15c` |

- 离线按 Git 路径、可执行位、内容复算实际前端目录与 Python 源码摘要。对照前端资源清单逐条复算完整路径和内容，核对服务嵌入记录、二进制、归档外层和内层校验值、六个成员的类型、权限及所有者。
- 两组均已验证临时首次启动、改密、HTTPS/WSS、重启、升级和回退，实际 HTTPS 响应包括 gzip 与 br。此处只核对同组清单。错配清单负例沿用[旧候选单独记录](#整份资源清单交叉验证)，未在此候选重复执行。
- B 的独立跨版页面使用 `0a2e379196df58ea29440fa6e5d02c4a42011f5a` 和本候选。其 `portable-release.json` 与 B package 逐字节一致。Chromium、Firefox、WebKit 各桌面和模拟触摸共六组，换版后新标签订阅、增量显示和命令零写入成立。页面专项使用合成通道，实际服务验证另见上一条。
- 两个 package 仍缺 `python/http_ece==1.2.1` 许可文本，需要人工复核。本次不作正式发行结论。
- `5cc8be9c` 另尝试以既有旧单文件构建 B update。输入旧程序 SHA-256 为 `3963f428cab61f8284999f59dc0ea986942fe1b3dd39ba796ea0fdd9f0973bad`。工作台 693/695，打包前终止，未生成更新包。保留[两项失败及定向复验](frontend-fe13-acceptance.md#fe13-directory-order)。新建资源与同版 B package 一致，不能用通过的安装包替补更新包回执。

**FE13.16a 收口**　`e6cc81e7` 使用同一旧单文件。更新包流程中的第 104、105、192、193 项均通过，包含原先失败的目标移除与 403 两项。按所有者要求在工作台第 219 项结束后停止，退出码 130。未取得完整工作台结论，未生成更新包，不计为更新验收通过。两个已通过的安装包仍对应 `5cc8be9c`。后续按[交付说明](frontend-fe13-delivery.md)等待独立联调反馈。
