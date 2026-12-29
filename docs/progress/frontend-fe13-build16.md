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
