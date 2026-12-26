# 本机 SSH 接入与直连退役

[快速开始](getting-started.md) · [部署配置](deployment-reference.md)

本机和远程会话均通过已核验的 SSH 连接接入。在「连接管理」中添加运行 Codex RC 的主机，需要和其他目标一样完成主机身份校验、SSH 认证及对象授权。旧版进程直连 Unix Socket 的入口已移除。历史目标、操作记录和授权数据保留，原有 Codex 会话及共享后台不受影响。

## 本机 SSH 连接

1. 在目标机按 [Linux 目标配置](getting-started.md#linux-目标) 启用 OpenSSH Server，并以真正运行 Codex 的账号确认共享后台。
2. 部署者核验本机 SSH 主机公钥，把实际端点加入可信 SSH 配置；可以使用回环地址，但不得关闭主机公钥校验。
3. 登录网页，通过「连接管理 → 添加运行环境」选择 Linux，填写该端点、SSH 用户和认证信息。通过 SSH 打开固定目标控制 Socket。
4. 在已连接的环境查看原生会话。远端、本机采用同一连接列表和权限校验。

### 同服务 Linux 账号

默认不会将运行 RC 的 Linux 账号权限授予 Web 用户。确需管理这个账号时，由部署者按已核验的主机、公钥、账号及 Socket 显式设置三项（仅限 `ssh_direct_only = true` 的可信主机登记）：

```toml
# self_ssh_owner_user_id = "<授权 Web 所有者 UUID>"
# self_ssh_endpoint = "127.0.0.1"
# self_ssh_socket = "<固定且由实际 Codex 账号拥有的绝对 Socket 路径>"
```

仍须通过实际 SSH 密码或密钥认证。服务启动时固定已存在别名的规范路径，连接时再次核验路径和属主。如果启动时原生 Codex 控制别名尚未创建，RC 会等待该别名指向由已配置路径和服务账号推导出的 Codex 私有 Socket。私有目录、Socket 权限和当前 Web 所有者都必须通过核验。遇到「控制 Socket 尚未就绪或路径已变化」，先核对该账号的共享后台和配置路径，再在连接管理中重连。 [Codex 0.174.0 控制 Socket 实现](https://github.com/openai/codex/blob/rust-v0.174.0/codex-rs/app-server-transport/src/transport/unix_socket.rs)

**权限提示** 同时开启 `ssh_terminal_enabled` 后，指定的 Web 所有者可使用已保存且验证过的凭据另建独立 SSH 终端。该账号可能有权读取 RC 私有数据库和密钥。升级前请核对所有者。如果不希望提供 Shell，请关闭终端开关。

## 已有版本升级

先备份配置和私有状态目录，移除 `local_enabled`、`local_owner_user_id`、`local_socket`、`local_session_db`、`local_thread_allowlist` 及相应环境变量。已有实例继续使用原 `CODEX_RC_CENTRAL_DIR` 或 TOML `config_dir` 指定的目录，保留现有 SSH 配置、自助登记和同账号授权。新版拒绝旧直连选项、隐藏旧本机目标，原记录只留作历史审计及旧版回退。若此前仅使用直连，在获得 SSH 授权后重新登记同一运行环境；不自动迁移凭据或会话偏好。原始 Thread ID 不变。

旧直连实现和说明可在退役前的 [Git 历史](https://github.com/wanguo99/codex-rc/blob/63c1fb5/docs/central-local-target.md) 查询。
