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
