# Codex RC 统一发布入口

主机已有 Codex RC 服务时，可以让多个受信任的开发账号共用一个受控发布入口。不创建第二个 RC/FRPC 服务，不将服务配置、数据库、备份密钥或 SSH 凭据开放给另一账号。

**跨数据库版本时暂停自动发布。** 当前源码声明 schema 25。跨库更新前须单独演练升级、备份恢复及原程序与原库成对回退。从 schema 21 至 24 升级到 25 时，请按[离线副本升级流程](central-m7-operations.md#offline-schema-23)操作。常规发布脚本不能代替这次维护操作。

从公开 v0.0.4 升级时，先使用含 `prepare-upgrade` 的新版程序在停写状态下准备隔离副本。完成授权复核和切换后，再使用匹配数据库版本的签名包。GitHub 发行工作流的 `PORTABLE_BASELINE` 指定打包和升级回退演练使用的前序提交。v0.0.6 使用 v0.0.5 重新发布版 `389eb62c`。其他维护构建的安装条件见[手动更新维护构建](#manual-patch-update)。

## 使用方式（旧源码构建模式）

此节仅适用于已经绑定本地源码的私有发布器。其 `publish-central.py` 沿用服务账号核验过的宿主机工具链，在私有临时目录构建。启用签名制品投递时，发布器走[独立二进制发布](#binary-publisher)的验签路径。两种部署方式都不要求给服务账号或委托账号新增 Docker 权限。开发机及 CI 使用下方[容器构建](#container-builder)。

先在服务账号指定的本地仓库完成[开发测试](testing.md)，将已通过的改动提交到本地 `main`。获授权的维护账号都可以从任意目录执行同一条命令。

```bash
/usr/local/sbin/codex-rc-release
```

如只需核对本地版本、当前程序和服务健康状态，运行 `/usr/local/sbin/codex-rc-release --check`。该选项不会构建、停止或替换服务。

以下说明适用于绑定本地源码的发布器。构建输入为本机已提交的源码，远端同步由仓库工作流单独完成。发布器只使用服务账号私有的 `config/release-source` 绑定的本地仓库。委托账号调用时也取同一个本地提交，调用者的工作目录和环境变量不能指定源码。发布器不会自动提交、拉取或推送，也不接受远端地址。能修改该仓库、构建工具或虚拟环境的账号必须可信。

| 阶段 | 实际行为 |
| --- | --- |
| 本地验证 | 开发者按改动范围完成测试。发布命令不会重复整套开发测试，也不会替开发者判断未运行的用例是否通过。 |
| 选取提交 | 本地 HEAD 必须与 `main` 相同，并包含当前线上提交。源码、脚本和测试中的未提交改动会阻止发布。纯文档改动只核对健康状态。 |
| 本地构建 | 从确定的本地提交创建独立临时副本，核对 Python 依赖，使用本机 npm 缓存按锁文件安装，构建前端和完整 Linux 单文件。沿用旧标签页需要的公共指纹资源。 |
| 切换前 | 核对构建来源、前端大小、接口契约、单文件隔离启动、生产配置、数据库版本和在途写入。切换前复核本地提交，构建期间源码变化则停止。 |
| 更新与回退 | 短暂停止 RC，创建私有备份并实际验证恢复。启动新程序后检查回环、局域网、FRP HTTPS、匿名 HTTP/WSS 拒绝、静态资源和数据库版本。探针核对工作台 `/` 和旧书签 `/central/`，就绪状态按 `/api/v2/health/ready` 的 HTTP 状态和 `status` 判断。成功后移除旧程序，失败时恢复并验证旧程序。 |

部署根目录固定使用 `codex-rc`。只有切换期间使用 `codex-rc.new`、`codex-rc.old` 和事务记录。若回退失败、数据库版本改变或硬中断留下事务文件，保留证据并停止下次发布。不要直接删除事务文件或用旧数据库覆盖运行数据。FRPC、SSH 和 Codex Daemon 保持运行。

### 工作台更新通知

构建或执行 `--check` 时服务继续运行。切换前，旧单文件进程在退出阶段核对发布事务为 `prepared`，且 `codex-rc.old` 和当前程序指向同一文件。符合条件时，通过现有设备绑定 WSS 发送 [`service.updating`](events-v2.json)，最多等待 350 毫秒。通知不包含版本号、目标或业务数据。普通重启、回退阶段和无效事务均不发送更新通知。

首次安装此功能时，原进程还不能发送通知。用户打开新版工作台后，从下一次切换起可看到[更新和恢复提示](user-guide.md#service-notice)。提示只说明工作台连接状态，发布成功或回退仍以发布器验收结果为准。

Linux 单文件的 HTTPS 监听器停止接入后，Uvicorn 继续执行原有 5 秒优雅退出。经过 4 秒仍未退出且已无 ASGI 任务时，使用 Python 3.13 的监听器接口收尾阻塞的 TLS 连接，例如握手未完成或未回复关闭通知的客户端。存在任务时仍由 Uvicorn 按原期限处理并报告超时，不更改共享 SSH 或原生 Daemon。无此接口的旧 Python 运行环境沿用 Uvicorn 原行为。单文件演练保持一个尚未完成握手的连接直到进程退出，并检查私有控制台诊断。

## 一次性安装

此入口适用于已有 `/usr/local/codex-rc` 风格的私有目录及 `codex-rc.service`、`codex-rc-frpc.service` 用户单元的维护部署。对于其他配置、目录结构或单元名，先单独核对，不自动迁移。旧源码部署由直接服务所有者在隔离验收后执行一次 `python3 -I scripts/publish-central.py --root <DEPLOYMENT_ROOT> --migrate`；该操作不对委托账号开放，保留原单元用于失败回退，仅在新版本健康通过后清理旧构建。迁移后服务只运行单文件。服务仍以原服务账号运行，禁止以 root 运行发布器。

**核对托管状态目录。** 固定发布器和托管更新器从部署根目录运行，服务从 TOML 所在目录解析相对路径。请在 `config/central.toml` 中将 `config_dir` 写为部署根目录下 `state/central` 的绝对路径。以[托管配置模板](../examples/usr-local/central.toml)为例，部署根目录为 `/usr/local/codex-rc` 时使用以下设置。

```toml
config_dir = "/usr/local/codex-rc/state/central"
```

使用其他部署根目录时，请替换示例中的根目录。已有服务应先确认该路径指向正在使用的状态目录，路径不一致时暂停发布并核对配置。

1. 由服务账号在可信本地仓库根目录完成准备。需要包含已部署提交的完整 Git 历史、可用的 Node.js、Python、C 编译器和已通过测试的依赖。以下命令中的 `DEPLOYMENT_ROOT` 指向现有私有部署目录。

   ```bash
   # 首次准备或依赖变化时运行，已有匹配的开发环境可以跳过
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.lock -r requirements-package-probe.txt
   npm --prefix frontend ci --no-audit --no-fund

   # 绑定本地仓库并安装已验证的发布器
   umask 077
   install -d -m 0700 "$DEPLOYMENT_ROOT/bin"
   git rev-parse --show-toplevel > "$DEPLOYMENT_ROOT/config/release-source"
   chmod 0600 "$DEPLOYMENT_ROOT/config/release-source"
   install -m 0700 scripts/publish-central.py "$DEPLOYMENT_ROOT/bin/publish-central.py"
   install -m 0700 scripts/install-shared-release.sh "$DEPLOYMENT_ROOT/bin/install-shared-release.sh"
   python3 -I "$DEPLOYMENT_ROOT/bin/publish-central.py" --root "$DEPLOYMENT_ROOT" --check
   ```

   发布器只读检查绑定仓库的 `.venv` 与锁定版本。npm 使用服务账号的本地缓存，缺包时先在仓库补齐。SQLite 构建复用 `build-cache/` 中通过 SHA3-256 校验的固定源码，首次缺失时从 SQLite 官方网站获取。已有双账号入口的部署只需绑定本地仓库并更新私有发布器，无须重装公共命令或修改 sudoers。之前的远端镜像不再使用。

2. 管理员一次性执行以下命令，参数为现有服务账号、另一个受信任维护账号及私有根目录：

   ```bash
   sudo "$DEPLOYMENT_ROOT/bin/install-shared-release.sh" SERVICE_ACCOUNT DELEGATE_ACCOUNT "$DEPLOYMENT_ROOT"
   ```

   安装器检查目录所有者和 0700 私有权限，验证 sudoers 语法，创建 root 所有的 `/usr/local/sbin/codex-rc-release` 以及 `/etc/sudoers.d/codex-rc-release`。委托账号仅获得以服务账号运行固定入口（无参数或 `--check`）的免密权限，不新增任意命令或 root 权限。不改动已有不同内容的入口和策略，不重启服务。

3. 两个账号分别运行 `/usr/local/sbin/codex-rc-release --check`，确认可读检查通过，异常参数应被拒绝。无源码变化时执行默认命令也不切换线上服务。使用真实变更发布后记录实际版本及结果。

发布脚本独立于应用工作树，升级它需要服务账号主动更新私有安装副本，避免日常业务代码变更自动修改发布控制器或管理员授权。若要撤销委托，仅由管理员核对并移除专属 sudoers 规则及公共入口；不删除发布历史、私有配置或用户资料。

## 验证边界

`tests/test_release_publisher.py` 使用临时私有目录、合成数据库及模拟服务，测试无远端的本地仓库、源码绑定与版本变化、依赖检查、文档和运行变更分类、互斥、在途操作、固定二进制成功清理、失败回退、迁移失败原单元恢复及异常 schema 门槛。管理员安装后两个账号的 `--check` 仅核对实际入口，不代表实际生产后端切换已验收。完整发布后保持现有[部署交接](usr-local-deployment-handoff.md)记录，CI 与 M7 正式验收要求不改变。

## 二进制发布与 GitHub 更新

两种方式共用托管 Linux 服务的切换锁、在途写入检查、私有备份、健康检查和回退。Linux 发布者持有独立签名权。更新服务检查固定 GitHub 仓库和由服务所有者登记的本地签名包。两份名单分开管理，均不授予额外 SSH 或会话权限。没有托管更新策略的 Linux 单文件默认每天查询 GitHub 公开发行列表，只提示新版本，不会自行安装。离线部署在首次启动前设置 `CODEX_RC_UPDATE_CHECKS=0` 可关闭内置查询。

<a id="container-builder"></a>
### 容器构建

开发构建和 GitHub Actions 直接调用仓库根目录的 `./devtool build`。完整的任务目录、缓存和回执说明见[构建指南](build-framework.md)。使用已有 Docker 访问权限的 Linux x86_64 普通账号，在受信的完整 Git 检出中执行。宿主机需要 Bash、Git、curl、Python 3.11+ 和 GNU coreutils。首次准备需要访问镜像仓库、GitHub、SQLite、Ubuntu 软件源、PyPI、npm 和 Playwright。服务部署无需安装 Devtool 或 Docker。

首次执行前按[工具来源和声明](tools/devtool.md)独立核对二进制摘要。下列命令固定选择原版 Python 后端和原版 Vue 前端，可分别执行。任务会自动准备所需依赖。

```bash
sha256sum -c devtool.sha256
./devtool build builder -b config-origin-backend-origin-frontend
./devtool build test -b config-origin-backend-origin-frontend
./devtool build all -b config-origin-backend-origin-frontend
./devtool build package -b config-origin-backend-origin-frontend
```

| 任务 | 输入和用途 | 配置目录下的主要结果 |
| --- | --- | --- |
| `builder` | 准备基础镜像，检查工具链 | `build/builder/image.json` |
| `test` | 对当前工作区快照做[工程、契约、浏览器、后端和服务联调验证](testing.md#devtool-checks) | `target/reports/` |
| `all` | 用当前工作区快照组装开发单文件，不带更新清单 | `target/backend/codex-rc` |
| `package` | 干净提交和声明的前序 Git 提交，经完整测试、旧标签页和升级回退验证 | `image/package/dist/` |
| `update` | 干净提交和部署端已核验的前序程序，经完整测试和替换回退演练 | `image/update/dist/` |

配置目录为 `output/config-origin-backend-origin-frontend/`。开发构建纳入工作区实际改动。候选和更新构建要求干净的已提交源码。当前配置的产物可由后续任务重新生成，长期保存时用 `OUT=/path/to/new-directory` 导出到不存在的目录。核对 `candidate.json` 中的提交、前序和摘要，再使用同一目录的 `dist/`。构建不自动签名、投递、发布或重启。

`package` 可设置 `PORTABLE_BASELINE` 指定完整前序提交号。未设置时本地使用 `7be4d14` 的维护版本。务必按照[发布清单](release-checklist.md)核对前序和状态库版本。本地与[发行工作流](../.github/workflows/linux-release.yml)比较时显式选择同一前序，工作流还会按标签和仓库变量选择基准。没有固定映射的标签推送必须提供 `CODEX_RC_PREVIOUS_COMMIT`。跨状态库版本的隔离迁移演练不能作为托管原地升级的依据。云端在 Ubuntu 24.04 复验归档。

`update` 使用 `PREVIOUS_EXE` 指向已核验的普通可执行文件。可用 `PREVIOUS_SHA256` 提供独立核过的摘要。若同目录有 `evidence.json`，还会核对该证据。旧程序只在断网容器内运行。若旧程序依赖更高版本的 glibc，用 `RC_PREVIOUS_IMAGE` 指定已验证兼容镜像的完整 `sha256:…` ID，供旧程序检查、资源导出和升级回退演练使用。兼容镜像须能运行同一套 Python 验收环境。新单文件仍由原构建镜像生成。

```bash
PREVIOUS_EXE=/path/to/verified/codex-rc OUT=/path/to/new-output \
  ./devtool build update -b config-origin-backend-origin-frontend
```

Ubuntu 和 Node 基础镜像按摘要固定，Python 3.13.5、Node 22.23.5、SQLite 3.54.1 和 PyInstaller 6.22.3 由构建配置与项目依赖清单共同约束。Ubuntu 系统包仍会随软件源更新，产物可能出现字节差异。需要本地 Ubuntu 镜像站时设置 `UBUNTU_MIRROR`，保留 APT 签名检查。

下载缓存位于 `.local/builder/`。依赖准备与在线审计独立运行，编译、封装和临时服务测试关闭外网。已备齐镜像、wheels、npm 和浏览器缓存时，可用 `OFFLINE=1` 禁用下载。原版完整测试及依赖它的候选、更新仍需在线审计。在此模式下须显式设置 `RC_ONLINE_AUDIT=1` 才允许审计联网，否则无法完成全套验证。

<a id="binary-publisher"></a>
### 独立二进制发布（可选，需服务所有者启用）

在独立构建机按上节生成更新包，核对上一版及新包的来源、版本和校验清单。仅在获授权的签名环境使用专用 Ed25519 私钥，密钥保存在仓库之外，不交给构建容器。首次在仓库外新建私有目录，执行 `umask 077`，再用 `openssl genpkey -algorithm ED25519 -out signing.pem` 生成密钥，`openssl pkey -in signing.pem -pubout -out release-public.pem` 导出公钥。

以下签名命令在与更新包对应的可信源码提交中执行。先确认前端版本和后端内嵌版本一致。

```bash
(cd /path/to/new-output/dist && sha256sum -c SHA256SUMS)
python3 scripts/binary-release.py /path/to/new-output/dist --key /private/signing.pem \
  --version "$(python3 -c 'import json;print(json.load(open("frontend/package.json"))["version"])')"
```

构建脚本按静态资源文件集合保留最近三套不同的旧前端，纯后端更新不挤掉旧页面尚未加载的终端等组件。脚本核对上一版 portable-release.json 中的提交、首页及继承资源摘要，同名同内容只保留一份。超过保留范围或浏览器已缓存模块加载失败的页面可能需要保存草稿后刷新。

若历史资源已丢失，容器更新构建可额外指定 RECOVERY_EXE 为已核对来源与摘要的旧版可执行文件，最多三个，按从新到旧的顺序用冒号分隔。每个版本须为前一提交的祖先。补齐历史时仅使用各版本原始资源，包含文件名带点的 Vue 组件和运行时依赖。仅补回带指纹的公开资源，不替换首页、服务配置或升级基准。常规构建无需此参数。

更新构建运行单文件首启和替换演练，输出归档与校验和。签名步骤另生成清单和签名。将 codex-rc-linux-amd64.tar.gz、codex-rc-linux-amd64.json 和同名 .json.sig 投递至固定目录。不要在可写投递目录中存放信任密钥或发布脚本。

服务所有者在现有托管部署中将 scripts/publish-central.py、scripts/binary-release.py 安装到私有 bin/，权限 0700。独立核对公钥后安装到 config/release-public.pem，权限 0600。最后将投递目录绝对路径写入 config/binary-source，权限 0600。沿用原固定发布命令，--check 只核对在线服务。存在 binary-source 时普通发布不再读取 release-source，也不会在验签失败后回落源码构建。首次迁移仍须按旧流程。发布机需系统 Python 3.11+、OpenSSL 3 及原有用户级服务，不需要源码、Node、Git 或构建虚拟环境。

### 多发布者

在私有 config 下创建 0700 的 binary-publishers 目录即启用逐账号策略。按实际 Linux 用户名分别安装 `alice.source`（固定投递目录绝对路径，0600）与 `alice.pem`（核验过的独立公钥，0600），服务所有者若要发布也需配置。目录存在时缺少绑定直接拒绝，不回退共享密钥或源码。撤销时移除该账号绑定并同步收回 sudo 权限。只有可信程序维护者才能持有签名权，签名等同于授权其代码在服务账号下执行。各投递目录按账号隔离，给予服务账号读取和遍历权限。构建默认使用私有权限，投递时还须给服务账号授予三个制品文件的只读权限。若临时投递目录被系统回收，先核对路径和所有者，再重建授权，私钥不得存入临时目录。升级使用同一个互斥锁并记录调用者。

首次安装时脚本第二个参数可写为 `alice,bob`，仅为名单账号提供固定命令和 --check。已有入口不会被自动覆盖，扩容时需系统管理员备份并替换已核验的旧入口及 sudoers 文件。仅有一个委托账号时可保持现有入口。2026-12-19 在隔离工作树对 3c88705 验证单文件首启、升级、旧资产和回退，验签后再次核对独立副本。未替换生产发布器。


### 通过 GitHub 更新托管服务

Linux 单文件内置官方 Ed25519 公钥和更新组件。普通单文件在启动和运行期间读取固定 GitHub Releases 公开列表，无需 Token、密钥或定时器，只有平台管理员可查看和设置。普通安装没有替换系统服务的权限，手动安装请先核对发布包。私有网络可在第一次运行前设置环境变量 `CODEX_RC_UPDATE_CHECKS=0` 停用内置查询，不影响已安装的独立托管任务。

发行方只在受保护的发行工作流提供私钥。标签构建会把私钥导出的公钥与随源码发布的 [github-release.pub](../scripts/github-release.pub) 核对，不匹配则中止。当前公钥 DER SHA-256 为 `761d04cf96f55f2b892f2c4a8accc4b8e26d3f0b7da0e794d8d24192eb9ba928`。发行前需独立核对初始安装包来源。更换信任密钥需要单独安排已验证的过渡版本。

普通安装和托管升级均优先读取 [GitHub Releases Atom 订阅](https://github.com/wanguo99/codex-rc/releases.atom)，用 ETag 复用未变化的结果。只解析本仓库的版本标签，不使用订阅中的下载地址。正式通道发现更高版本时核对 GitHub 最新正式版跳转。订阅不可用、未覆盖正式版或标记无法确认时改查 Releases API。订阅只覆盖近期发布，API 备用路径仍受 GitHub 限流。托管升级仍会与已登记的本地签名包比较。

### 启用托管升级

先按[一次性安装](#一次性安装)核对 `config_dir` 的绝对路径，确保更新器和服务使用同一状态目录。

仅适用于本章的 Linux x86_64 私有部署布局、同一所有者运行的 RC 和 FRPC 用户服务，需系统 Python 3.11+、OpenSSL 和 systemd 用户会话。先确认无发布任务在途，备份私有 bin、配置、更新策略和同名用户单元。以部署所有者运行以下命令。仅有一个已启用的平台管理员且首次配置时，可省略 --admin。多个管理员或重新安装时明确传入完整名单。

```bash
/usr/local/codex-rc/codex-rc --install-github-update --channel stable --admin alice
systemctl --user status codex-rc-update.timer
```

安装器写入固定的更新脚本、公钥、管理员 ID 名单和用户级定时器，不重启 RC。升级器优先从固定仓库的 Release 直链获取清单、签名和安装包。传输失败时丢弃未完成的下载，通过 API 核对标签及数字附件 ID，再重新下载。签名、摘要、包内声明、数据库版本或升级范围核对失败时禁止安装。后台脚本独立安装，替换 RC 主程序不会同步改动已安装脚本。再次登记会重置为每天检查和提示，之前的自动安装授权失效。安装后刷新浏览器。停用时在空闲期执行 `systemctl --user disable --now codex-rc-update.timer`，确认更新服务已退出，再将 `state/central/updates/policy.json` 移出原位。

- 手动操作写入唯一任务后立即请求用户级 systemd 启动固定的 codex-rc-update.service，重复操作 ID 仅返回回执。原有 15 秒定时器负责定期策略和唤醒失败时的兜底。默认每天检查，可改为每周、每 30 天或关闭，附加最多 10 分钟随机延迟。关闭后仍可手动检查。正式通道排除预发布。最多查看 150 条发行记录，在较新的 10 个候选中查找匹配签名。403/429 至少退避一小时。
- 手动检查、安装和修改策略均核验当前登录、设备及管理员授权，不再按登录时长要求二次密码。采用早期脚本的部署仍可能拒绝登录超过 15 分钟的手动请求。服务所有者维护更新组件时应使用同一版本的整套文件，尤其是 `github-update.py`、`web_identity.py` 和 `update_state.py`。混用不同版本可能导致更新器无法加载身份模块。点击「开始更新」直接提交当前匹配版本，后台下载、验签并切换。任务按操作 ID 回读结果，顶部浮窗显示进度，收起后从「更新中」重新打开。通过健康和资源检查后删除旧程序，失败时恢复并验证原程序，清理临时下载。回退失败或库版本异常时保留事务和备份，需人工处理。点击版本号可查看详情。默认发现新版只提示，忽略仅隐藏红点。仅已登记管理员能开启托管自动升级，须勾选明确授权。策略为服务器级，浏览器退出后仍有效。定期检查匹配版本才触发自动安装，手动检查不触发。下载前和停止服务前复核授权人 ID、启用状态、管理员角色和策略版本。自动尝试先记录签名清单摘要，同一授权下相同清单失败或中断时不直接重试。先核查发布记录及服务版本，再决定是否重新授权。
- GitHub 源只安装严格更高版本。自动安装要求签名前序与运行提交一致。手动安装也可以按下文核对维护构建。页面短暂断线后重新读取任务状态。失败时核对 `state/publish-events.log` 和 `journalctl --user -u codex-rc-update.service`，遇到中断先检查运行版本和事务记录，不自动重放。
- 发行维护者按[发布清单](release-checklist.md)配置签名。2026-12-19 查询到的历史包没有签名清单，不能用于自动切换。维护部署已启用计时器。2027-01-02 由维护者在后台手动切换至 [GitHub 正式包 v0.0.6](usr-local-deployment-handoff.md#release-006-live)，自动安装仍关闭。

<a id="manual-patch-update"></a>
### 手动更新维护构建

签名清单的 `previous` 表示发行包实际保留资源并做过升级演练的前序提交，必须与包内 `previousCommit` 一致。托管升级器先验签，再按实际运行程序判断可安装性。所有路径都核对数据库版本，拒绝降级和相同提交。

- **前序匹配**时沿用原有手动和自动策略。本地源的同版本更新仍要求前序匹配。
- **前序不同**时，GitHub 和已登记本地源均只允许管理员手动安装同一主、次版本的下一个正式补丁。例如从标记为 0.0.5 的维护构建到 0.0.6。两端均须为正式版本号，程序须含格式 1 的资源信息和有效的首页、前端摘要。预发布、跳过补丁、跨主次版本和跨数据库版本都不适用。定期检查可以发现候选，但不会自动安装。直接投递发布命令仍须匹配前序。
- **更新前**请保存所有页面的草稿，结束内置终端中的工作。更新完成后刷新所有旧页面。维护构建的按需加载文件可能不在目标发行包里。原有的状态备份、配置校验、健康检查和回退流程不变，失败时恢复切换前的实际程序。

#### 更新已登记的托管脚本

已发布的 v0.0.6 和更早程序内置的是旧升级器。已有部署可由服务所有者在空闲期，从**含本次修复且已核验的源码根目录**运行以下命令。将示例路径替换为含 `codex-rc`、`bin`、`config` 和 `state` 的私有部署目录。

```bash
/usr/bin/python3 -I scripts/install-github-update.py --root /path/to/codex-rc --refresh-worker
```

该操作仅替换已登记的更新组件并清除旧候选。保留公钥、管理员、发布者绑定、策略、自动授权、定时器和限流时间，不重启服务。更新任务、发布事务或锁占用期间拒绝执行。请勿同时指定重新登记选项，也不要用旧程序重新登记覆盖新版脚本。

刷新组件后，在「系统设置 → 更新」点「立即检查」，确认版本后再点「开始更新」。仅更新脚本就能让旧服务识别适用的签名包。旧版页面看不到新的刷新提醒，仍须执行上述保存和刷新步骤。

### 签名制品切换日志核验

受管 Linux 单文件在发布器调用 `--probe-service` 完成 HTTPS 验证后输出一行 `RC_SWITCH_LOG`。服务账号只读当前启动周期内本账号的 `codex-rc.service`，从匹配提交的发布开始记录查到本次探测。发布完成后十分钟内可用原发布入口的 `--check` 复查。只输出行数、结果和固定分类计数，不转发正文或进程号，不需要给发布账号开放私有日志权限。

- `clean` 需要按顺序观察到旧进程退出、新进程启动及两者的完成标记，且窗口内没有诊断。
- `diagnostics` 表示日志验收失败。计数按行去重，退出超时且取消零任务也计入。
- `unverified` 表示记录不匹配、超出时窗、权限不足、查询超时、超过 500 行或证据不完整。缺少结果也不得标为通过。

日志结论独立于 HTTPS 就绪与发布事务。日志异常必须跟进，不能据此自动切回旧程序或覆盖已写入的库。回退旧程序后不再自动汇总。

### 本地签名包作为托管更新源

此功能需同时更新 Web 程序和独立的托管升级组件。服务所有者先按上文核对本地投递目录和公钥，再从新版托管程序所在目录执行以下示例。将 alice 替换为已绑定的 Linux 发布者，将 admin 替换为获授权的 Web 管理员。多个管理员逐个重复 --admin。重新登记会重置检测缓存和自动升级授权，操作前保存策略并核对完整管理员名单。

```bash
./codex-rc --install-github-update --admin admin --local-publisher alice --channel preview
```

- 默认检查 GitHub。服务所有者绑定本地源后，手动和定时检查都查询两处。启用逐发布者策略时只用指定账号的 .source 与 .pem，否则使用已配置的共享目录和公钥。网页不能提交路径、地址或密钥。
- 本地发布者按上文构建签名包，只投递三个制品，先放归档和签名，最后原子替换清单。无需再执行立即切换命令。暂存文件与正式文件放在同一文件系统，保留服务账号只读权限。检查期间如碰到不完整的投递会拒绝验签或安装，待投递完成后重新检查。
- 在「系统设置 → 更新」点「立即检查」。检查完成后可立即再查。按可安装版本从高到低选择，同版本优先 GitHub。单源失败时仍可使用另一个源的验证结果。安装时不切换来源。预发布包须选包含预发布版。本地同版本不同提交可以更新，前序提交和库版本必须匹配。手动安装下一正式补丁沿用[维护构建规则](#manual-patch-update)。检查只核验签名清单，安装时锁定完整提交及清单摘要，重新验签并校验归档、可执行文件和内嵌证据。
- 手动和自动安装都沿用独立更新任务、发布锁、在途操作检查、私有备份和同库回退。自动安装须重新明确授权。服务重启会短暂断开连接。已有自动安装授权仅覆盖原来源，重新确认并保存自动策略后才覆盖全部已登记来源。现有部署需要同步更新独立服务脚本及 update_state.py。移除本地授权时重新登记全部管理员并省略 --local-publisher。未完成的任务先核对结果，禁止强行切换。
