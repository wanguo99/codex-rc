# 统一 Central 发布入口

本机已有唯一 Central 服务时，可以让同一所有者的两个开发账号共用一个受控发布入口。不创建第二个 RC/FRPC 服务，不将服务配置、数据库、备份密钥或 SSH 凭据开放给另一账号。

## 使用方式

维护账号在一次性配置后均执行以下绝对路径（不依赖当前目录或 `PATH`，避免普通账号的环境未包含 `/usr/local/sbin`）：

```bash
/usr/local/sbin/codex-rc-release --check  # 拉取远端 main 并核对当前版本/健康状态，不切换服务
/usr/local/sbin/codex-rc-release          # 构建、测试、自动选择发布类型并验证
```

先将开发改动提交并推送到可信 `main`；发布使用固定 GitHub 仓库的快照，不直接读取任一开发账号的脏工作树，也不替开发者提交代码。只允许快进，不接受调用者传入任意仓库、提交、路径、环境变量或 Shell 命令。拥有可信 `main` 写入权限的开发者等同于获准发布服务账号运行的代码；此入口不提供不可信开发者的沙箱。

| 变更 | 行为 |
| --- | --- |
| 文档及非运行资源 | 只核对健康，不重复发布 |
| 前端变化、运行后端/接口契约未变 | 独立构建及测试后原子交换静态目录，保留旧指纹及元数据回退点，不重启 |
| 后端或接口契约变化 | 独立构建、后端合成测试及前端回归，检查配置、数据库版本和私有备份，切换发布指针，仅重启 RC |
| 未完成 RC 操作、版本历史非快进、构建或测试失败 | 拒绝切换 |
| SQLite schema 迁移 | 拒绝常规自动发布，需独立维护窗口和迁移/回退验收 |
| 切换后健康检查失败 | 在原数据库 schema 兼容时恢复旧静态目录或发布指针并复验，不覆盖在线数据库；无法安全回退时留存检查点并报错 |

发布时使用私有文件锁避免两账号同时发布。HTTPS 健康检查覆盖配置的全部入口、当前构建的静态资源、旧指纹样本和匿名 HTTP/WSS 拒绝；不得对实际 Codex 会话发送操作。FRPC、共享 Codex 后台和固定长稳任务保持原状。日志 `state/publish-events.log` 仅保存调用账号、时间、提交、发布分类和结果，不保存凭据和完整会话内容。

## 一次性安装

此入口适用于已有 `/usr/local/codex-rc` 风格的私有目录及 `codex-rc.service`、`codex-rc-frpc.service` 用户单元的维护部署。对于其他配置、目录结构或单元名，先单独核对，不自动迁移。服务仍以原服务账号运行，禁止以 root 运行发布器。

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

`tests/test_publish_central.py` 使用临时私有目录、合成数据库及模拟服务，测试发布分类、锁、在途操作检查、静态原子交换、静态回退、数据库迁移门槛和后端指针回退。管理员安装后两个账号的 `--check` 仅核对实际入口，不代表实际生产后端切换已验收。完整发布后保持现有[部署交接](usr-local-deployment-handoff.md)记录，CI 与 M7 正式验收要求不改变。
