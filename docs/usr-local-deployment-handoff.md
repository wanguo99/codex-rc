# Codex RC 7002 部署交接与统一目录规划

本记录用于将独立 Central 7002 部署交接给另一获授权的 Linux 服务账号。当前仅进行只读核验、去敏配置整理及目录规划；未将旧账号的私有配置或运行数据移入新账号。不将不同账号的 Codex Socket、Web 身份、数据库或 SSH 凭据混用。

## 1. 现有部署核验

通过 systemd 的授权只读查询核对了独立 7002 服务和 FRPC 服务。两者均为持久用户单元、enabled、active，所属 Linux 用户启用 linger。服务账号下的实际文件位置如下（相对于其 Home）：

| 项目 | 现有配置 |
| --- | --- |
| RC 用户单元 | `~/.config/systemd/user/codex-rc.service` |
| RC 启动覆盖 | `~/.config/systemd/user/codex-rc.service.d/80-shared-entry.conf` |
| RC 发布工作目录 | `~/.local/share/codex-rc/current` |
| RC Python 入口 | 发布目录的 `.venv/bin/python -m codex_rc --mode central --config <私有 TOML>` |
| RC 私有 TOML | `~/.config/codex-rc/unified-central.toml` |
| FRPC 用户单元 | `~/.config/systemd/user/codex-rc-frpc.service` |
| FRPC 程序 | `~/.local/lib/codex-rc/frpc` |
| FRPC 配置 | 独立部署工作区的 `.frpc.toml`（由原单元的 `-c` 指定） |
| RC / FRPC 重启策略 | `on-failure`，分别延迟 3 / 5 秒 |
| 权限 | 两单元均 `UMask=0077`、`NoNewPrivileges=yes` |

其他账号的私有 Home 目录不可由普通用户读取；当前免密 sudo 仅授权 systemctl、apt，完整单元文件和私有 TOML 未获读取。上述记录为实际有效单元的元数据，不是私有配置的完整备份。旧私有文件、账号数据库与密钥保持原位，原服务保留回退能力。

## 2. 统一目录

建议由管理员一次性准备专属目录，只授权新服务账号，不赋予全局写权限。日常发布及运行仍使用该账号的 systemd 用户服务，不以 root 运行 Codex RC 或 FRPC。

```text
/usr/local/codex-rc/
├── current -> releases/<已验收版本>
├── releases/                  # 独立构建、版本化回退
├── config/
│   ├── central.toml           # 0600
│   └── ssh-known-hosts        # 经核验的主机公钥，0600
├── private-import/            # 临时私有交接区，0700（不直接作为生产配置）
├── state/
│   └── central/               # 0700，数据库、私有 TLS 密钥、vault 等
└── frpc/
    ├── bin/frpc
    └── config/frpc.toml       # 0600，FRPS 凭据仅在此私有文件
```

systemd 用户单元放在新服务账号的 `~/.config/systemd/user/`，引向上述目录。新目录所属账号应能维护发布文件，`config`、`private-import`、`state/central` 和 `frpc/config` 必须是该账号所有的 0700 私有目录、秘密文件 0600。统一目录不等于所有 Linux 用户可读。保持用户自己的 Codex Daemon 和 Unix Socket 在原位置。

## 3. 仓库交付配置

| 入口 | 文件 |
| --- | --- |
| Central 用户服务 | [codex-rc.service](../examples/usr-local/codex-rc.service) |
| FRPC 用户服务 | [codex-rc-frpc.service](../examples/usr-local/codex-rc-frpc.service) |
| Central 配置 | [central.toml](../examples/usr-local/central.toml) |
| FRPC 配置 | [frpc.toml](../examples/usr-local/frpc.toml) |

这四项是可复现的**去敏模板**。实际 TLS 信任链、绑定管理员 UUID、Codex Socket、允许列表、FRPS 地址/端口/凭据、主机公钥和其他部署选项须由获授权的部署账号核对并私下配置，不从旧账号自动继承。无需提交实际密码、Token、私钥、数据库或真实会话数据。

## 4. 切换和验收顺序

1. 获授权管理员先把旧部署的实际配置及必要密钥安全暂存到 `/usr/local/codex-rc/private-import`，所有者转为新服务账号且权限 0700/0600；禁止提交原始秘密或把暂存配置直接作为运行配置。保留旧部署的私有原件及已验证的发布回退点。业务数据使用官方加密备份/恢复流程迁移，单独核对授权撤销、未决操作、密钥一致性及本机 Socket 归属，不直接复制活动 SQLite。
2. 管理员准备统一目录及所有者权限；新账号构建隔离发布候选、初始化受授权账号、配置 TLS 与确切 HTTPS 来源、核验本机 Socket 归属及远程主机指纹。FRPS 管理者核对 7002 映射的授权及端口占用。先在隔离环境验证构建、配置和回退。
3. 只有在交接记录和新服务启动前置条件齐备、确认切换窗口后，停止旧账号的独立 RC/FRPC 服务；若永久替换 7002 才明确禁用其开机启动，防止重启后争抢端口。原 6201/6202 和共享 FRPC、Codex Daemon 不受影响。
4. 由新账号启动新 Central 7002 及专属 FRPC，核对实际进程 UID、回环/LAN/FRP 的可信 HTTPS readiness、匿名 API/WSS 拒绝及首页版本。经明确授权的管理员连接本机目标，仅做许可范围内的只读会话验证，不自动恢复、发送或审批。两服务确认 enabled，且对应账号 linger 开启后才记录自启动已配置。
5. 任一验证失败，保留旧配置和发布点，停止新实例及其映射，恢复旧服务的启动和原映射，核对 readiness。不迁移或重启共享 Codex Daemon，不重放未决操作。

已明确选择在新服务账号下部署 7002，统一根目录为 `/usr/local/codex-rc`，先私下交接实际配置和密钥，再迁移业务状态。当前未取得创建目录及读取旧私有文件所需的完整管理员权限；未执行真实停机、目录创建、数据迁移或新实例发布。四个模板已完成 TOML 格式校验、隔离 systemd 单元语法校验及本机 FRPC 配置语法校验；这些不等于实际连接或线上部署验收。
