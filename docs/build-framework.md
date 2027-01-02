# 使用 Devtool 构建 Codex RC

在仓库根目录运行 `./devtool build <任务>`。入口是固定版本的 Devtool 独立程序。[通用任务图](../configs/build/build-baseline.toml)管理依赖和产物，[项目任务实现](../scripts/build/)处理源码、镜像和验收。使用服务端发行包的用户可直接阅读[安装指南](getting-started.md#单文件候选)。

## 第一次构建

使用受信任的完整 Git 检出和有 Docker 访问权限的普通 Linux x86_64 账号。宿主机需要 Bash、Git、Python 3.11+、curl 和 GNU coreutils。产品的 Python、Node.js、SQLite、Rust 和 Playwright 依赖由镜像或临时容器提供。不要以 root 运行任务，不要给服务账号追加 Docker 权限。

首次执行前，从可信来源核对 [Devtool 版本和 SHA-256](tools/devtool.md)，再检查本次检出的工具文件。首次准备基础镜像、工具链和依赖需要联网。

```bash
sha256sum -c devtool.sha256
./devtool --version
./devtool config set -b config-origin-backend-origin-frontend
./devtool list build
./devtool build
```

`config set` 只需在这个检出中执行一次。选择保存在本地的 `output/build.toml`。无任务名时默认运行 `all`。临时选择配置时使用 `-b`，不会改变保存的选择。

```bash
./devtool build frontend
./devtool build backend
./devtool build test-integration --jobs 4
./devtool build test -b config-origin-backend-origin-frontend
```

`--jobs` 覆盖本次任务的 `BUILD_JOBS`，默认 8。Cargo 使用这个作业数。后端 unittest 根据作业数和可用 CPU 并发执行，最多同时运行 4 个独立模块。Devtool 按依赖顺序逐个执行任务。同一配置的构建和清理互斥，遇到 `output busy` 先确认当前任务已结束。不同配置可并行，写入同一下载缓存、Web 缓存或 Cargo 目标时仍需排队。

## 选择任务

打包和更新会自动执行全套测试。仅需要构建单文件时，一次执行 `./devtool build` 即可。下表的路径相对于 `output/<配置名>/`。

| 任务 | 执行内容 | 查看结果 |
| --- | --- | --- |
| `check` | 固定本轮实际源码、提交、工具、依赖和契约，生成唯一运行编号 | `build/check/inputs.json` |
| `builder`、`builder-backend` | 准备并核对基础镜像和所选服务端镜像 | `build/<任务>/image.json` |
| `frontend` | 选择 Web、使用锁文件安装、类型检查、生成压缩资源及体积报告，命中缓存时复核后复用 | `target/frontend/dist/`、`assets-manifest.json`、`budget-report.json`、`dependency-report.json` |
| `backend`、`all` | 依赖 `frontend`、`builder-backend`，生成 Linux 单文件并核对内嵌文件 | `target/backend/codex-rc`、`target/backend/build-evidence.json` |
| `test-framework` | 宿主机隔离验证 Devtool 任务定义、工作区快照、缓存与工作流 | `target/reports/framework/` |
| `test-contract` | 导出契约与生成类型并比较，Rust 另查 schema | `target/reports/contract/` |
| `test-integration` | 在断网容器启动临时服务，检查 HTTPS 资源及双客户端交互 | `target/reports/integration/` |
| `test-frontend` | 所选 Web 的 npm 生产依赖在线审计、领域、预算、性能、可访问性及 Chromium 浏览器套件 | `target/reports/frontend/` |
| `test-backend` | Ruff、Python 全套用例和依赖在线审计，Rust 另查 fmt、Clippy、冻结 Cargo 测试及质量工具 | `target/reports/backend/` |
| `test` | 一次冻结，依次执行上述五组测试，依赖去重，失败停止 | `target/reports/` 和本轮回执 |
| `package`、`update` | 先核验干净提交和所需前序，再测试、封装、复验并导出 | `image/package/`、`image/update/` |

`check-package`、`check-update` 为候选预检，单独执行不会生成候选。前后端的 `build-evidence.json` 分别记录选用的源码、镜像和资源摘要。Python 的 `evidence.json` 记录单文件检查。Rust 用 `package-info.json`、`component-inventory.json` 和 `notice-review.json` 分别记录程序身份、组件和待核对的许可文本。

## 开发输入与验收依据

开发构建使用磁盘上的实际字节。跟踪文件的新增、修改、删除、执行位，以及[源码目录](../scripts/build/snapshot.py)内 Git 未忽略的新增文件都会计入快照。暂存后继续编辑按最后写入内容构建。拒绝未解决的合并冲突、链接、特殊文件和已跟踪的私有或生成路径。不要在源码中保存凭据、会话数据或运行库。冻结时源码发生变化请重试。

每次调用生成新的 `run`。快照只带本轮需要的 Git 历史，容器使用独立临时副本，不写宿主机的 `frontend/dist`、`node_modules`、Python 虚拟环境或业务目录。源码开发服务器仍从 `frontend/dist` 读取资源，单独的宿主机调试方式见[源码调试](getting-started.md#1-构建)。

1. 在 `output/<配置名>/build/check/inputs.json` 查看 `run`、`profile`、`commit`、`dirty`、`snapshot`、`backendDirectory`、`sources`、`locks` 和 `contracts`。前后端提交可不同。不要单凭 Git HEAD 判断工作区内容。
2. 用 `.local/acceptance/<run>/<配置名>/` 的独立副本核对输入、每个任务的 JSON 回执及失败附件。带独立回执的任务启动先写 `incomplete`，完成后改为 `verified` 或 `failed`。在线审计不可用或进程被强制结束时可能保留 `incomplete`。还须检查 Devtool 整体退出码与本次发布的产物，历史成功目录可能仍在。
3. 核对 Web 与单文件的 `frontendSha256`、运行编号和来源。升级候选保留旧资源后另记 `stagedFrontendSha256`，应与最终内嵌资源一致。导出时用 `OUT` 指向全新、无链接的目录。导出支持单文件任务和候选任务，目标已存在则拒绝。

**中断后重试。** Devtool 0.35.14 收到 `SIGINT` 或 `SIGTERM` 后，会在持有输出锁期间停止当前宿主任务进程组，分别返回 130 或 143。RC 单独跟踪并回收本轮容器。等入口退出，确认本轮容器已结束，再用原配置重试。自行脱离进程组的任务或入口被强制杀死时，还需核对残留进程。无法确认时请用独立检出。见[中断复验](progress/build-framework.md#devtool-interrupt)。

### 区分装配和打包摘要

逐次读取对应运行的 `backend.json`。普通 `all` 中的程序与 `package` 依赖图中交给整包测试的程序属于同一装配阶段。最终归档中的程序以 `candidate.json` 的 `binarySha256` 和实际解包结果核对，压缩包整体另验 `archiveSha256`。Python 保留旧标签页资源，核对两阶段的 `frontendSha256` 与 `stagedFrontendSha256`。Rust 编译时嵌入 `build` 或 `package` 模式，即使资源一致，程序也会不同。见[四组实测与字段对照](progress/integration-four-builds.md#70f4c801-的摘要核对)。

## 镜像、断网与清理

- [安装入口](../scripts/build/dependencies.py)在每次创建虚拟环境时执行 `pip check` 和[精确版本检查](../scripts/build/dependency_checks.py)。按当前平台和标准化包名核对 `requirements.txt` 中的直接依赖与 `requirements.lock`，逐项比对活动锁和打包工具的实际安装版本。测试环境另验开发工具、在线扫描器及测试客户端，打包环境从独立测试客户端目录读取安装元数据。
- Web 安装前核对所选 `package.json` 与锁根条目、生产及开发直接依赖的解析版本，`npm ci` 后从实际安装目录逐项比对包名和版本。前序 Web 使用自己的声明和锁。版本不一致直接中止，缓存安装和在线依赖审计各自保留。
- 基础镜像由 [Dockerfile](../packaging/builder/Dockerfile) 和受校验的下载输入生成。Rust 在此基础上按工具链、`Cargo.toml` 和 `Cargo.lock` 固定离线依赖，见 [Rust Dockerfile](../packaging/builder/rust.Dockerfile)。Web 锁文件改变不要求重建 Rust 镜像。基础镜像、Rust Dockerfile、镜像准备脚本或 Cargo 清单变化会生成新的镜像缓存键。离线切换框架版本时，先确认新镜像存在，或预先带齐 `.local/builder/downloads/rust/` 内的 `rustup/` 与 `cargo/`，在对应 Rust 配置下执行 `OFFLINE=1 ./devtool build builder-backend` 复查。可用 `RC_BUILDER_IMAGE`、`RUST_BUILDER_IMAGE` 选用预先核验的本地镜像，建议提供完整镜像 ID。任务统一使用解析后的实际 ID。
- `.local/builder/` 保存镜像下载和依赖缓存。构建依赖按任务准备，只执行 `builder` 不会下载所有测试和历史版本依赖。普通任务容器使用当前 UID/GID、只读根文件系统、临时工作副本，不挂 Docker Socket。编译、测试、资源导出及封装关闭外网。联网准备依赖、在线审计与镜像准备分开。
- Python 依赖按实际基础镜像 ID 和任务所需的各份依赖锁分组，保存在 `.local/builder/downloads/wheels/<键>/` 下。开发检查、普通装配和纯打包分别准备。只有 pip 成功完成的目录才进入缓存，后续逐文件核对摘要和成员。每次仍离线创建独立虚拟环境并运行 `pip check`。遇到损坏时，待使用该缓存的任务结束后把对应目录移出留证，再联网准备。
- `OFFLINE=1` 禁止下载安装依赖。事先准备对应镜像、npm、wheels、浏览器以及前序依赖。可将同一平台、镜像和锁文件对应的缓存完整拷贝到各自目录。离线机器也可以由维护者直接在 `.local/builder/downloads/wheels/` 放置可信的 `*.whl` 集合，需自行验证来源和完整性。
- 四种组合都在 `test-frontend` 对实际选中的工作台执行 `npm audit --omit=dev`，在 `test-backend` 执行[Python 在线依赖检查](../scripts/audit-dependencies.py)。每组独立记录两个结果。使用离线依赖且仅允许审计联网时设 `OFFLINE=1 RC_ONLINE_AUDIT=1`。禁止联网、明确的传输错误重试耗尽时检查未完成，退出 2。策略拒绝、无效报告或其他错误阻断任务，不能凭其他组合的结果放行。Rust 另核对 Cargo 锁并冻结编译，未增加 Cargo 漏洞扫描。
- `.local/build-cache/web/` 按所选 Web 来源、工具脚本、任务配置、镜像和 npm 锁隔离。复用前复算资源与元数据摘要，错误时停止。按 `cacheKey` 将损坏的那一项移至单独目录留证，在无并发任务时重试。Cargo 复用依赖目标，每次清理并重新编译服务主包，避免遗漏内嵌资源增删。
- `./devtool clean frontend` 清该任务的工作目录和已登记产物。无参数 `clean` 沿默认任务依赖清理。`all` 与 `test` 是任务组，按名清理请选具体任务。需要清整个配置时使用 `./devtool distclean -b config-origin-backend-origin-frontend`，会移除该配置的 `build`、`target` 和 `image`。请事先导出要保留的结果。其余配置、`.local` 缓存和独立验收记录不在清理范围内。

## 生成候选和更新

仅在干净、完整的 Git 检出运行。把例子里的路径换成可信前序和全新输出目录。下例的 `PORTABLE_BASELINE` 是专项用于完整候选验证的历史提交。本地省略该变量时使用维护升级的前序 `7be4d14fe02e481562cd72bd9f836e92c7154103`。GitHub Actions 先按指定标签取固定映射，再查仓库变量 `CODEX_RC_PREVIOUS_COMMIT`。两者都缺少时，只有手动候选可使用默认值，标签推送停止。生成候选前应按[发布清单](release-checklist.md)确认实际前序。

```bash
PORTABLE_BASELINE=91a7096a5f8d24a3277621ad53b84c1f2bfaa533 \
  OUT=.local/exports/candidate-01 ./devtool build package
PREVIOUS_EXE=/path/to/verified/codex-rc \
  OUT=.local/exports/update-01 ./devtool build update
```

- Python `package` 从前序提交重建历史 Web 和程序，验证旧标签页、升级与回退。装配历史资源后，在只有打包依赖和独立测试客户端的环境再跑完整的后端用例，对照开发环境的模块、用例编号摘要、跳过数和跳过用例编号摘要。跳过的子测试单独计入，保留重复次数。`python-tests.json` 与前序单文件各自的摘要均写入 `candidate.json`。`update` 在独立断网容器检查已有程序并导出资源。可提供 `PREVIOUS_SHA256`、至多三个按新到旧排列且用冒号分隔的 `RECOVERY_EXE` 和兼容旧程序的 `RC_PREVIOUS_IMAGE` 镜像 ID。验证后检查 `candidate.json`、`release-bin/`、`dist/codex-rc-linux-amd64.tar.gz` 和 `dist/SHA256SUMS`。候选须逐文件通过 HTTPS 校验，`portable-release.json` 必须返回 404。外层及包内清单须全部匹配。候选复用托管更新的解包器，压缩文件与展开成员总量各限 160 MiB，证据文件限 1 MiB，拒绝空文件和稀疏成员。`update` 另记前序程序摘要、实际运行的前序镜像，以及各恢复来源的提交和摘要。
- Rust 只生成内部核验包。P6-03 起另核对公开模板、安装说明、服务单元、九个成员、外层摘要及解包后的临时服务。`update` 需要上一份可执行文件及同目录的 `package-info.json`、`build-evidence.json`。分别核对服务端与 Web 的历史来源，只允许一份前序。前序仍有未纳入本次组件核验的更早资产时拒绝继续。
- 构建不签名、不发布、不替换运行中的服务。人工许可复核、正式发行审批和维护服务的安装回退另见[发布入口](shared-release.md#container-builder)。

<a id="four-builds"></a>
## 在同一提交选择前后端

同一份完整检出保留两个服务和两套 Vue 工作台。配置位于 [configs/build/](../configs/build/)。每次构建只选一个后端和一个前端，产物分别写入 `output/<配置名>/target/backend/codex-rc`。切换组合只需选择配置，无需切换分支。已有 Linux 发行流程继续使用 A。

| 组合 | 配置名 | Web 目录 | 服务端目录 |
| --- | --- | --- | --- |
| A | `config-origin-backend-origin-frontend` | `frontend/` | `backend/` |
| B | `config-origin-backend-rust-frontend` | `rust-frontend/` | `backend/` |
| C | `config-rust-backend-origin-frontend` | `frontend/` | `rust/` |
| D | `config-rust-backend-rust-frontend` | `rust-frontend/` | `rust/` |

B 继承 A 并选择新版 Web。C 继承 A 并把 Rust 后端映射到 `rust/`，D 继承 C 并选择新版 Web。`rust-frontend/` 仍使用 Vue 和 TypeScript。执行下列命令可分别构建并启动临时实例验收，保留本地已保存的配置。

```bash
./devtool build test-integration -b config-origin-backend-origin-frontend
./devtool build test-integration -b config-origin-backend-rust-frontend
./devtool build test-integration -b config-rust-backend-origin-frontend
./devtool build test-integration -b config-rust-backend-rust-frontend
```

只需编译时将任务名换成 `all`。脚本也可用 `bash scripts/build-selection.sh --backend=rust --frontend=rust` 获取 D 的配置名。核对各自的 `inputs.json`、报告和构建摘要，确保四组使用同一个干净提交。单文件联调、正式发行验收与线上切换各自留证。

[CI](../.github/workflows/ci.yml) 的四个矩阵任务各执行一次 `./devtool build test -b 配置名`。本地正式打包时在同一干净提交的独立目录执行 `./devtool build package -b 配置名`。该任务依赖完整的 `test`，包含 `all` 所用的编译任务。逐组核对输入快照、五个套件、两份在线检查结果和本次导出的包。A/B 验证 Linux 发行格式，C/D 验证 Rust 内部包格式。

### 回放历史分支试验

`inputs.json` 的 `backendDirectory` 记录检出目录，`sources["rust-backend"].path` 记录上游路径。组合名和 Cargo 锁键统一使用 `rust-backend`。旧批次带有 `versions.json`，准备工具仅在新建的隔离目录中把固定的 `rust/` 提取为 `rust-backend/`，并使用[历史配置模板](../tests/build/profiles/)。不要向日常检出复制历史配置或额外创建同名后端。Rust 构建拒绝缺少目录或两个目录并存的情况。

准备、执行、复验命令及固定提交见[四组联调](progress/build-matrix.md)。特性分支的合并冲突、独立预演和迁移检查见[同步预演](progress/build-matrix.md#branch-sync)。装配后的试验工作区带有变更，可用于开发和联调。正式候选只接受来源可核验的干净提交。

## 给 Devtool 维护者的建议

下表保留 0.35.13 的评审记录。RC 已采用 0.35.14 的[宿主任务中断修复](https://github.com/wanguo99/devtool/blob/aa35e25b9ca6aecbe2afc0be329bb572837ceea3/src/devtool_core/execution/host.py)。其余建议仅供参考，容器策略、候选校验和清理范围继续由 RC 定义。

| 优先级与位置 | 0.35.13 的行为与改进建议 | 建议的上游回归用例 |
| --- | --- | --- |
| P0（已修复） · [宿主任务执行](https://github.com/wanguo99/devtool/blob/24ff36442b738ecfe59117ee76cec668e3426483/src/devtool_core/execution/component_build.py#L50-L105) | 内置容器已有中断处理，宿主任务直接等待 Shell。建议统一回收进程组和子任务，确认退出后才释放输出锁。 | 宿主任务启动孙进程，在启动、执行和发布前分别送出中断。验证退出码、无残留和重试互斥。 |
| P1 · [任务执行与发布](https://github.com/wanguo99/devtool/blob/24ff36442b738ecfe59117ee76cec668e3426483/src/devtool_core/execution/runner.py#L9-L31) | 仅逐任务发布。RC 需要用候选预检文件判断是否导出中间程序。建议传入只读的顶层目标、当前任务名、调用编号和计划，结束时提供整轮状态。 | 同一个后端任务作为直接目标或候选依赖时可以区分。最后一步发布失败时整轮不报告成功，前次成功产物仍可识别。 |
| P1 · [内置容器](https://github.com/wanguo99/devtool/blob/24ff36442b738ecfe59117ee76cec668e3426483/src/devtool_core/execution/component_build.py#L88-L98) | 固定断网、源码与工作目录挂载适合普通编译。建议支持显式的只读依赖、缓存读写范围、单任务网络策略和镜像 ID 校验。 | 依赖准备可以按配置联网，编译保持断网，只读缓存目录不可写，镜像不符时任务不启动。 |
| P2 · [依赖次序与清理](https://github.com/wanguo99/devtool/blob/24ff36442b738ecfe59117ee76cec668e3426483/src/devtool_core/planning/graph.py#L28-L39) | 无参数清理按默认目标逆序遍历，指定任务名时要求任务有构建命令。建议为聚合目标提供明确的清理范围和预览。 | 依赖图含共享节点时，清理顺序稳定、节点只执行一次，其他配置不受影响。 |

RC 的组合名称、前序资源保留、许可核查和产品测试继续保留在项目中。
