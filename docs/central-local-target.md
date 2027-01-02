# 本机 SSH 接入与直连退役

[快速开始](getting-started.md) · [部署配置](deployment-reference.md)

本机和远程会话均通过已核验的 SSH 连接接入。在「连接管理」中添加运行 Codex RC 的主机，需要和其他目标一样完成主机身份校验、SSH 认证及对象授权。旧版进程直连 Unix Socket 的入口已移除。历史目标、操作记录和授权数据保留，原有 Codex 会话及共享后台不受影响。

## 本机 SSH 连接

1. 在目标机按 [Linux 目标配置](getting-started.md#linux-目标) 启用 OpenSSH Server，并以真正运行 Codex 的账号确认共享后台。
2. 部署者核验本机 SSH 主机公钥，把实际端点加入可信 SSH 配置；可以使用回环地址，但不得关闭主机公钥校验。
3. 登录网页，通过「连接管理 → 添加运行环境」选择 Linux，填写该端点、SSH 用户和认证信息。通过 SSH 打开固定目标控制 Socket。
4. 在已连接的环境查看原生会话。远端、本机采用同一连接列表和权限校验。

### 本机 SSH 账号

管理员与普通用户都用 RC 账号登录工作台，再用 SSH 账号接入 Codex。两个用户名没有对应关系。每个 RC 账号只管理自己的目标和凭据。共用同一 SSH 账号的人可以看到同一个原生 Codex 环境，操作会互相影响。已启用的独立 Socket 归属策略继续生效。

在 Linux 自助登记模式（`ssh_direct_only = true`）下，连接运行 RC 的 SSH 账号时，默认使用 `127.0.0.1:22` 和系统 Ed25519 主机公钥。RC 按进程 UID 查询该账号的主目录，在其中固定 `.codex/app-server-control/app-server-control.sock`。没有可信系统公钥时不会自动开放此入口。管理员也必须提供有效的 SSH 密码或密钥。认证后 RC 核对实际 UID，验证通过才可打开控制通道。

使用自定义回环端口或 Socket 时，部署者先在可信主机配置中固定该端点的公钥，再同时填写以下两项。

```toml
self_ssh_endpoint = "[127.0.0.1]:2222"
self_ssh_socket = "/home/operator/.codex/app-server-control/app-server-control.sock"
```

RC 启动时固定已有别名的规范路径，连接时重新核验路径、属主和权限。若原生控制别名尚未创建，只接受由该路径和 UID 推导出的 Codex 私有 Socket。遇到「控制 Socket 尚未就绪或路径已变化」，请核对共享后台和固定路径，再在连接管理中重连。[Codex 控制 Socket 实现](https://github.com/openai/codex/blob/rust-v0.174.0/codex-rs/app-server-transport/src/transport/unix_socket.rs)

**终端权限**　`ssh_terminal_enabled` 默认关闭。开启时，当前 RC 账号必须使用自己已验证保存的 SSH 凭据独立登录。运行 RC 的 SSH 账号可能有权读取 RC 私有数据库和密钥，只应向可信人员提供其凭据。

## 已有版本升级

**先审查谁持有该 SSH 账号的凭据。** 新版取消单一 RC 用户绑定。原配置若包含 `self_ssh_owner_user_id` 或环境变量 `CODEX_RC_SELF_SSH_OWNER_USER_ID`，启动检查会要求移除该项。保留原有的可信主机公钥、成对的端点与 Socket 配置以及状态目录。若原部署要求使用者相互隔离，请为每人分配独立的 SSH 账号。升级不会复制已保存的凭据或转让现有目标。

先备份配置和私有状态目录，移除 `local_enabled`、`local_owner_user_id`、`local_socket`、`local_session_db`、`local_thread_allowlist` 及相应环境变量。已有实例继续使用原 `CODEX_RC_CENTRAL_DIR` 或 TOML `config_dir` 指定的目录，保留现有 SSH 配置和自助登记记录。新版拒绝旧直连选项、隐藏旧本机目标，原记录只留作历史审计及旧版回退。若此前仅使用直连，在获得 SSH 授权后重新登记同一运行环境；不自动迁移凭据或会话偏好。原始 Thread ID 不变。

旧直连实现和说明可在退役前的 [Git 历史](https://github.com/wanguo99/codex-rc/blob/63c1fb5/docs/central-local-target.md) 查询。
