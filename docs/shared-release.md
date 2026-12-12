# 统一 Central 发布入口

本机已有唯一 Central 服务时，可以让同一所有者的两个开发账号共用一个受控发布入口。不创建第二个 RC/FRPC 服务，不将服务配置、数据库、备份密钥或 SSH 凭据开放给另一账号。

**跨数据库版本时暂停自动发布。** 当前源码声明 schema 22。原库为 21 时，先遵循[离线副本升级流程](central-m7-operations.md#offline-schema-22)，保留原库与匹配的旧程序。常规发布脚本不能代替这次维护操作。

## 使用方式

维护账号在一次性配置后均执行以下绝对路径（不依赖当前目录或 `PATH`，避免普通账号的环境未包含 `/usr/local/sbin`）：

```bash
/usr/local/sbin/codex-rc-release --check  # 拉取远端 main 并核对当前版本/健康状态，不切换服务
/usr/local/sbin/codex-rc-release          # 构建、测试、自动选择发布类型并验证
```

先将开发改动提交并推送到可信 `main`；发布使用固定 GitHub 仓库的快照，不直接读取任一开发账号的脏工作树，也不替开发者提交代码。只允许快进，不接受调用者传入任意仓库、提交、路径、环境变量或 Shell 命令。拥有可信 `main` 写入权限的开发者等同于获准发布服务账号运行的代码；此入口不提供不可信开发者的沙箱。

| 变更 | 行为 |
| --- | --- |
| 文档及非运行资源 | 只核对当前可执行文件与运行状态 |
| 前端、后端、运行依赖或配置模板 | 同一完整 Linux 可执行文件构建、测试、预验收及受控重启 |

构建时可复用维护私有目录 `build-cache/` 中的固定 SQLite 官方源码归档；每次重新校验 SHA3-256 后编译，不信任缓存文件名或放宽摘要，网络不可达且无有效缓存时在切换前停止。部署根目录固定使用 `codex-rc`，不再创建多版本 `releases/` 或静态目录。开发期间源代码独立构建，旧公共指纹资源从当前可执行文件导出并合入新包，保留旧标签页所需资源。发布器先核验新包及当前进程、配置和数据库 schema，再短暂停止 RC，检查在途写入并创建经实际恢复校验的私有备份。`codex-rc.new`、`codex-rc.old` 与事务记录仅在切换期间存在；新进程的本机、LAN、FRP HTTPS、匿名 HTTP/WSS 拒绝、包内静态资源及数据库版本全部通过后，删除旧程序。失败自动恢复旧程序并验证；若恢复失败、数据库版本改变或硬中断留下事务文件，则停止下一次发布并保留检查证据，不能盲目删除。正常发布不复原旧数据库覆盖实时数据。FRPC、SSH 和 Codex Daemon 不重启。

## 一次性安装

此入口适用于已有 `/usr/local/codex-rc` 风格的私有目录及 `codex-rc.service`、`codex-rc-frpc.service` 用户单元的维护部署。对于其他配置、目录结构或单元名，先单独核对，不自动迁移。旧源码部署由直接服务所有者在隔离验收后执行一次 `python3 -I scripts/publish-central.py --root <DEPLOYMENT_ROOT> --migrate`；该操作不对委托账号开放，保留原单元用于失败回退，仅在新版本健康通过后清理旧构建。不再提供日常源码发布兼容路径。服务仍以原服务账号运行，禁止以 root 运行发布器。

1. 服务账号先核对当前服务、配置及源代码，并安装已测试的脚本到私有部署目录（示例中 `DEPLOYMENT_ROOT` 替换为实际私有根目录）：

   ```bash
   umask 077
   install -d -m 0700 "$DEPLOYMENT_ROOT/bin"
   install -m 0700 scripts/publish-central.py "$DEPLOYMENT_ROOT/bin/publish-central.py"
   install -m 0700 scripts/install-shared-release.sh "$DEPLOYMENT_ROOT/bin/install-shared-release.sh"
   python3 -I "$DEPLOYMENT_ROOT/bin/publish-central.py" --root "$DEPLOYMENT_ROOT" --check
   ```

2. 管理员一次性执行以下命令，参数为现有服务账号、另一个受信任维护账号及私有根目录：

   ```bash
   sudo "$DEPLOYMENT_ROOT/bin/install-shared-release.sh" SERVICE_ACCOUNT DELEGATE_ACCOUNT "$DEPLOYMENT_ROOT"
   ```

   安装器检查目录所有者和 0700 私有权限，验证 sudoers 语法，创建 root 所有的 `/usr/local/sbin/codex-rc-release` 以及 `/etc/sudoers.d/codex-rc-release`。委托账号仅获得以服务账号运行固定入口（无参数或 `--check`）的免密权限，不新增任意命令或 root 权限。不改动已有不同内容的入口和策略，不重启服务。

3. 两个账号分别运行 `/usr/local/sbin/codex-rc-release --check`，确认可读检查通过，异常参数应被拒绝。无源码变化时执行默认命令也不切换线上服务。使用真实变更发布后记录实际版本及结果。

发布脚本独立于应用工作树，升级它需要服务账号主动更新私有安装副本，避免远端普通代码变更自动修改发布控制器或管理员授权。若要撤销委托，仅由管理员核对并移除专属 sudoers 规则及公共入口；不删除发布历史、私有配置或用户资料。

## 验证边界

`tests/test_publish_central.py` 使用临时私有目录、合成数据库及模拟服务，测试文档/运行变更分类、互斥、在途操作、固定二进制成功清理、失败回退、迁移失败原单元恢复及异常 schema 门槛。管理员安装后两个账号的 `--check` 仅核对实际入口，不代表实际生产后端切换已验收。完整发布后保持现有[部署交接](usr-local-deployment-handoff.md)记录，CI 与 M7 正式验收要求不改变。
