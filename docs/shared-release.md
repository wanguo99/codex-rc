# 统一 Central 发布入口

本机已有唯一 Central 服务时，可以让同一所有者的两个开发账号共用一个受控发布入口。不创建第二个 RC/FRPC 服务，不将服务配置、数据库、备份密钥或 SSH 凭据开放给另一账号。

**跨数据库版本时暂停自动发布。** 当前源码声明 schema 22。原库为 21 时，先遵循[离线副本升级流程](central-m7-operations.md#offline-schema-22)，保留原库与匹配的旧程序。常规发布脚本不能代替这次维护操作。

## 使用方式

先在服务账号指定的本地仓库完成[开发测试](testing.md)，将已通过的改动提交到本地 `main`。两个受信任的维护账号都可以从任意目录执行同一条命令。

```bash
/usr/local/sbin/codex-rc-release
```

如只需核对本地版本、当前程序和服务健康状态，运行 `/usr/local/sbin/codex-rc-release --check`。该选项不会构建、停止或替换服务。

日常发布无需 GitHub、远端推送或流水线。发布器只使用服务账号私有的 `config/release-source` 绑定的本地仓库。委托账号调用时也取同一个本地提交，调用者的工作目录和环境变量不能指定源码。发布器不会自动提交、拉取或推送，也不接受远端地址。能修改该仓库、构建工具或虚拟环境的账号必须可信。

| 阶段 | 实际行为 |
| --- | --- |
| 本地验证 | 开发者按改动范围完成测试。发布命令不会重复整套开发测试，也不会替开发者判断未运行的用例是否通过。 |
| 选取提交 | 本地 HEAD 必须与 `main` 相同，并包含当前线上提交。源码、脚本和测试中的未提交改动会阻止发布。纯文档改动只核对健康状态。 |
| 本地构建 | 从确定的本地提交创建独立临时副本，核对 Python 依赖，使用本机 npm 缓存按锁文件安装，构建前端和完整 Linux 单文件。沿用旧标签页需要的公共指纹资源。 |
| 切换前 | 核对构建来源、前端大小、接口契约、单文件隔离启动、生产配置、数据库版本和在途写入。切换前复核本地提交，构建期间源码变化则停止。 |
| 更新与回退 | 短暂停止 RC，创建私有备份并实际验证恢复。启动新程序后检查回环、局域网、FRP HTTPS、匿名 HTTP/WSS 拒绝、静态资源和数据库版本。成功后移除旧程序，失败时恢复并验证旧程序。 |

部署根目录固定使用 `codex-rc`。只有切换期间使用 `codex-rc.new`、`codex-rc.old` 和事务记录。若回退失败、数据库版本改变或硬中断留下事务文件，保留证据并停止下次发布。不要直接删除事务文件或用旧数据库覆盖运行数据。FRPC、SSH 和 Codex Daemon 保持运行。

### 工作台更新通知

构建或执行 `--check` 时服务继续运行。切换前，旧单文件进程在退出阶段核对发布事务为 `prepared`，且 `codex-rc.old` 和当前程序指向同一文件。符合条件时，通过现有设备绑定 WSS 发送 [`service.updating`](events-v2.json)，最多等待 350 毫秒。通知不包含版本号、目标或业务数据。普通重启、回退阶段和无效事务均不发送更新通知。

首次安装此功能时，原进程还不能发送通知。用户打开新版工作台后，从下一次切换起可看到[更新和恢复提示](user-guide.md#service-notice)。提示只说明工作台连接状态，发布成功或回退仍以发布器验收结果为准。

## 一次性安装

此入口适用于已有 `/usr/local/codex-rc` 风格的私有目录及 `codex-rc.service`、`codex-rc-frpc.service` 用户单元的维护部署。对于其他配置、目录结构或单元名，先单独核对，不自动迁移。旧源码部署由直接服务所有者在隔离验收后执行一次 `python3 -I scripts/publish-central.py --root <DEPLOYMENT_ROOT> --migrate`；该操作不对委托账号开放，保留原单元用于失败回退，仅在新版本健康通过后清理旧构建。不再提供日常源码发布兼容路径。服务仍以原服务账号运行，禁止以 root 运行发布器。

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

`tests/test_publish_central.py` 使用临时私有目录、合成数据库及模拟服务，测试无远端的本地仓库、源码绑定与版本变化、依赖检查、文档和运行变更分类、互斥、在途操作、固定二进制成功清理、失败回退、迁移失败原单元恢复及异常 schema 门槛。管理员安装后两个账号的 `--check` 仅核对实际入口，不代表实际生产后端切换已验收。完整发布后保持现有[部署交接](usr-local-deployment-handoff.md)记录，CI 与 M7 正式验收要求不改变。

## 二进制发布与 GitHub 更新计划（未启用）

2026-12-19 核对现状。维护部署已经运行单文件，但每次切换仍从绑定仓库编译。GitHub 最新稳定版为 v0.0.2，预发布版为 v0.0.3-rc，二者都只包含 Linux amd64 压缩包及 SHA256SUMS。7002 的 e1f0398 比同名 v0.0.3-rc 标签多 17 个提交。现有「系统设置 → 关于」只显示版本和仓库链接。以下为后续设计。

### 用户操作

- 部署者可关闭联网检查。启用后由后端每 12 小时带随机延迟检查一次，默认仅稳定版，可选接收预发布版。浏览器打开页面只读取缓存，避免每个账号和标签页分别请求 GitHub。
- 管理员在「关于」看到当前版本、构建提交、最新版本、更新说明和上次成功检查时间，可手动检查。存在更新时在系统设置入口加提示。普通用户只看到运行版本，不能触发检查、下载或切换。
- 点击「更新」展示目标版本、重连影响和备份状态。确认后后台持续执行，显示下载、核验、等待空闲、备份、切换、验证、完成或已回退。退出页面不取消已受理的操作。升级成功后提示刷新，保留未提交草稿，原生 Codex 任务继续运行。

### 开发顺序与验收

1. **制品发布器**。按[部署交接](usr-local-deployment-handoff.md)实现服务所有者控制的独立升级进程。接收已签名的本地制品或官方发行包，共用同一个核验和切换流程。部署端无需 Git 工作树和编译工具。将上一版公开静态资源的兼容性纳入清单，无法覆盖当前版本时阻止切换或提供经验证的中间版本。以隔离服务演练更新、旧标签页懒加载和失败回退。
2. **只读检查**。固定官方仓库和 Linux amd64 资产名，分页过滤草稿、渠道和架构，按语义版本排序。新版本必须严格高于当前版本。同版本不同提交、无法确认升级路径的开发构建及非托管安装仅展示信息。使用 ETag、超时、缓存及限流退避，断网保留旧结果并显示检查时间。覆盖 304、403、429、断网、版本倒序、预发布转正式版和恶意标签。
3. **可信下载**。发布流水线增加签名清单，绑定版本、提交、架构、归档及二进制摘要、大小、数据库版本和允许的前序版本。校验公钥随安装分发，私钥仅由受保护的发布流程持有。旧版仅附校验和时不开放一键执行。限制 HTTPS 下载及重定向目标，禁止自定义 URL，限制下载和解压大小，只接收预期普通文件，拒绝路径穿越、重复条目及链接。任何验证失败都保持旧服务运行。
4. **授权与切换**。Web 管理员还须得到部署者显式授权，提交时再验证近期身份、请求来源和目标版本。升级进程只接受候选标识及幂等操作 ID，独立复核签名、运行版本及授权。禁止由 Web 提交路径、命令或服务名。持久化进度，互斥处理并发请求。拒绝在途写入和未经批准的数据库迁移。备份验证成功后原子切换，仅重启 RC。失败回退并复核入口。重连后按操作 ID 查询状态，禁止重新触发。
5. **上线门槛**。用模拟 GitHub 服务、签名测试包及独立临时服务验证上述路径，补齐 v2 契约、旧客户端和权限测试。验证非管理员、过期身份、重复点击、断电恢复、磁盘不足与健康检查失败。实际启用前由服务所有者安装受信升级器并配置签名信任，另行确认正式发行与生产切换。不得在测试中替换真实程序或操作真实 Codex 会话。

### 独立二进制发布（可选，需服务所有者启用）

构建机使用已测试的干净提交、已安装锁定依赖的虚拟环境、前端 node_modules、受信上一版可执行文件及已核验的 SQLite 库。使用专用 Ed25519 签名密钥，私钥保存在构建机仓库之外。首次可在私有目录用 `openssl genpkey -algorithm ED25519 -out signing.pem` 创建密钥，`openssl pkey -in signing.pem -pubout -out release-public.pem` 导出公钥。

```bash
scripts/build-update.sh /path/to/previous/codex-rc /path/to/libsqlite3.so.0 /private/signing.pem /path/to/new-output
```

构建脚本保留上一版公开资源，运行单文件首启和替换演练，输出归档、校验和与签名清单。将 codex-rc-linux-amd64.tar.gz、codex-rc-linux-amd64.json 和同名 .json.sig 投递至固定目录。不要在可写投递目录中存放信任密钥或发布脚本。

服务所有者在现有托管部署中将 scripts/publish-central.py、scripts/binary-release.py 安装到私有 bin/，权限 0700。独立核对公钥后安装到 config/release-public.pem，权限 0600。最后将投递目录绝对路径写入 config/binary-source，权限 0600。沿用原固定发布命令，--check 只核对在线服务。存在 binary-source 时普通发布不再读取 release-source，也不会在验签失败后回落源码构建。首次迁移仍须按旧流程。发布机需系统 Python 3.11+、OpenSSL 3 及原有用户级服务，不需要源码、Node、Git 或构建虚拟环境。
