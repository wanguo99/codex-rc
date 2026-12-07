# Codex RC 7002 部署交接与统一目录规划

本记录用于将独立 Central 7002 部署交接给另一获授权的 Linux 服务账号。记录包含最初的只读核验及后来经所有者授权的实际迁移结果。不将不同账号的 Codex Socket、Web 身份、数据库或 SSH 凭据混用。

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
│   ├── tls.crt / tls.key       # 0600，既有受信任证书和私钥
│   └── ssh-known-hosts        # 经核验的主机公钥，0600
├── private-import/            # 临时私有交接区，0700（不直接作为生产配置）
├── state/
│   ├── central/               # 0700，数据库、session/vault 密钥等
│   └── service-home/.ssh/     # 0700，保留原获核验的主机公钥
└── frpc/
    ├── bin/frpc
    └── config/               # 0700，frpc.toml 和 token 文件均为 0600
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

<a id="migration-result"></a>

## 5. 实际切换结果（2026-12-06）

- 所有者已通过终端完成两次指定的完整 sudo 授权，私有配置、必要密钥及 FRPC 文件型 Token 已在新账号的 `/usr/local/codex-rc/private-import` 或相应私有配置目录中交接。源配置和密钥原件未改动，目录 0700、文件 0600；未提交任何原始秘密。
- 在 `/usr/local/codex-rc/releases` 使用提交 `349afb7` 完成干净独立构建，278 项后端测试、前端生产构建和单元语法检查通过。当前发布指针指向该构建，FRPC 0.69.1 独立可执行程序已部署。
- 停止旧 RC 与其专属 FRPC 后，以原账号调用官方备份工具，核验 v20 一致性快照及密钥封装，再恢复到独立新状态目录。与停止时的权威检查点核对没有冲突，授权隔离解除。前后均有 3 个启用 Web 账号、2 个启用 SSH 绑定、3 条目标授权；账号和目标授权未主动撤销。官方恢复主动撤销旧网页登录设备/会话及未使用的找回凭据，原未决操作按恢复规则保留核对边界。
- 所有者确定保持现有授权且新服务不启用 Local。新 `central.toml` 设置 `local_enabled=false`；旧本机目标记录保留但不启用。原远程授权中有一个与新服务 Linux UID 冲突的同机 SSH 绑定，记录仍保留，连接时仍会由已有原生权限策略拒绝，不扩大授权、不改 Web 管理员角色。新的服务 Home 指向独立的 `state/service-home`，避免扩展到新账号全局 SSH 主机信任范围。
- 新账号的 `codex-rc.service`、`codex-rc-frpc.service` 均已启动并 enabled，实际运行 UID 为新账号；该账号 linger 已启用。旧账号的同名两项服务已停止并 disabled。原 6201/6202 及原共享 FRPC、Codex Daemon 未停止。
- 可信 TLS 已验证：回环、LAN、FRP HTTPS readiness 200，首页与当前发布构建一致，匿名 API 401、匿名 WSS 403。TLS 公钥匹配且证书仍有效。真实用户重新登录、远程环境重新连接及其他真实会话写入需按现有授权手动验收；未声称已登录或执行实际任务。

旧源状态和最终检查点保留为回退证据；切换后新服务可能已有业务写入，回退前必须核对新增授权撤销、业务记录和未知操作，不直接启动旧服务造成同端口竞争或丢失迁移后数据。

## 6. 同服务账号接入更新（2026-12-06）

在不启用 Local 的前提下，`3eb9b73` 提供明确的同服务账号 SSH 例外授权。现网由新账号管理，配置仅存于私有 TOML；只读校验确认当前所属 Web 用户的原 SSH 绑定、主机公钥、SSH 端点和原生 Codex Socket 一致，无其他 Web 用户获此授权。实际传输固定当前账号的规范 Socket，不使用原部署账号的 Local 路径或连接；旧 Local 授权保持休眠。保持原凭据和目标授权，未重新登记重复目标。

独立发布包通过 281 项后端测试与前端构建。官方备份已核验，旧私有配置与发布指针保留作回滚点。切换仅重启 7002 的 RC 用户服务；专属 FRPC 未重启，原账号两服务仍停止并禁用。回环、LAN、FRP HTTPS readiness、首页版本一致与匿名 API/WSS 拒绝均通过。实机 SSH 登录由授权用户重新登录后核验，未操作实际 Codex 会话。


## 7. Central-only 候选上线（2026-12-07）

所有者明确授权更新线上 7002。固定源码 `041deff` 在独立发布目录完成干净构建，225 项后端测试、Ruff 检查及产物逐文件比对通过；生产 TOML 校验成功，v21 私有备份与恢复校验通过。切换前核对无 RC 在途操作，原发布 `5ff1cda` 保持完整，私有回退检查点保存在 `state/release-checkpoints/pre-041deff479ec`。保留旧指纹静态资源以防已打开浏览器页面中途加载失败，但不恢复旧模式后端。

仅重启 `codex-rc.service`，运行目录、后端及当前静态入口均确认来自 `041deff479ec`；独立 FRPC 进程 PID 未变化，两服务均 active/enabled。回环、LAN、FRP 的可信 HTTPS readiness 200、匿名 API 401、WSS 403、已退役 v1 404、首页与新工作台资产逐字节一致，匿名浏览器登录页均正常加载。v21 状态库完整性通过，原配置未修改。没有重启共享 Codex Daemon、改写真实会话或使用用户实际登录凭据。此前固定候选的长稳仍进行中，当前部署是开发候选而非正式稳定发布。


## 8. 原生文本流式输出与工单图标上线（2026-12-07）

按所有者明确授权更新 7002 至 `14979e418d11`，包含 `7edfedf` 的设备绑定 WSS 文本增量及工单 GitHub 图标。独立干净构建与工作树产物逐文件一致，229 项后端测试（96.110 秒）、Ruff、生产配置及 v21 私有备份恢复校验通过。确认无在途 RC 操作后只重启 RC，保留 `041deff479ec` 和私有回退检查点 `state/release-checkpoints/pre-14979e418d11`。回环、LAN、FRP 的可信 HTTPS readiness、匿名 HTTP/WSS 拒绝、v1 退役、浏览器登录页面、新工作台与工单静态资源均通过；FRPC 进程未变、配置及 v21 状态库完整。未操作真实会话。长稳此前固定版本不变，尚不能以其结果替代本版本正式验收。


## 9. 模块拆分及发布盘点候选（2026-12-07）

所有者明确授权更新 7002 至 `7d9a5d9a2f66`，并要求后续每阶段通过验证、提交推送后自动更新现有维护部署。233 项独立后端回归（87.670 秒）、干净前端构建、逐文件一致性、Ruff、配置及 v21 私有备份恢复通过。首轮启动窗口内进程 cwd 校验暂时被拒绝，自动恢复前版并确认三入口就绪，保留失败检查点证据；修正等待后重试成功。回环、LAN、FRP HTTPS readiness 与认证拒绝、v1 退役、新 HTML 与 17 项 JS/CSS 逐字节核验均通过；Chromium 使用已核验服务证书 SPKI 约束，在三个入口匿名打开登录页。实际 FRPC 进程未变化、配置及 v21 状态库完整，保留原版和旧指纹。未操作真实 Codex 会话。后续常规更新须继续使用同一授权范围、独立构建、备份、在途写入核对、失败回退和上线验收，不代替正式稳定发行门槛。

## 10. 静态资源保留专项上线（2026-12-07）

按继续开发阶段自动发布授权上线 `fa74ec83fa12`。233 项独立后端测试（97.543 秒）、5 项保留专项、干净构建与逐文件一致性、Ruff、配置、v21 私有备份及隔离恢复均通过。新保留工具实际记录 75 项构建指纹和 393 项继承指纹（46,430,510 原始逻辑字节），仅增加经校验的 1177 个身份/压缩文件；未改写原版或删除历史发布。切换前无 RC 在途操作，保留 `7d9a5d9a2f66` 和私有回退检查点。三入口可信 HTTPS readiness、匿名 HTTP/WSS 边界、v1 退役、19 项新旧 JS/CSS、旧资源 gzip 响应和当前 Service Worker 内容核验通过；证书公钥限定的匿名 Chromium 登录页三入口通过。仅重启 RC，FRPC 原进程、生产配置及 v21 数据完整。无真实会话操作；仍不是正式稳定版。

## 11. 会话检查控制模块上线（2026-12-07）

按阶段自动更新授权上线 `121c3b912360`。三浏览器工作台及标签页、14 项领域/5 项静态保留专项已通过；独立发布构建重新通过 233 项后端测试（94.870 秒）、Ruff、配置和逐文件一致性。v21 私有备份隔离恢复成功，两次在途 RC 操作检查均为零。保留前版 `fa74ec83fa12` 和回退检查点；75 项当前构建指纹，403 项旧指纹（47,397,072 原始逻辑字节），共继承 1205 个身份/压缩文件。三入口 HTTPS readiness、匿名 HTTP/WSS 拒绝、已退役 v1、19 项新旧 JS/CSS、上版工作台 chunk、gzip 和当前 SW 逐字节检查通过，三个入口证书公钥限定的匿名 Chromium 登录页正常。仅重启 RC；生产配置、FRPC 原进程及 v21 库完整，未写入真实 Codex 会话。

## 12. SSH-only 目标架构上线（2026-12-07）

所有者要求所有会话经 SSH，并移除本机 Unix Socket 直连。已上线 `ccf37220b9a9`：独立发布 231 项后端测试（89.293 秒）、类型构建、静态保留专项、配置校验和 v21 私有备份隔离恢复通过；切换前无 RC 在途操作。生产 TOML 仅移除原先已禁用的 `local_enabled=false`，其他字段逐项相同，原配置已私有备份。切换前后历史本机目标 2 条、SSH 目标 3 条、启用 SSH 绑定 2 条均保持不变；旧本机记录不再暴露或连接，不自动转为 SSH。原生同账号 SSH 配置保留。三入口可信 HTTPS readiness、匿名 HTTP/WSS 拒绝、旧 v1 与退役直连路由 404、20 项新旧 JS/CSS、压缩资源及当前 SW 核验通过，证书公钥限定的匿名 Chromium 登录页正常。仅重启 RC，FRPC 原进程及 Codex 后台不变。无实际会话写入。保留前版、私有配置及数据回退点。

## 13. 审批浮窗性能专项静态上线（2026-12-07）

按自动发布授权将 7002 的前端更新至 `e82386beacb8`，后端仍为 `ccf37220b9a9`。231 项后端测试（87.084 秒）、Ruff 与 API 合约核对、14 项领域/5 项静态保留、交互性能、Chromium 完整浏览器回归和 Firefox/WebKit 工作台/标签页验证通过。独立存档构建的 Git tree 与已提交 tree 相同，类型及产物逐文件一致。发布前数据库只读完整性检查通过、RC 在途操作为零。静态发布保持 75 项当前构建指纹、425 项旧指纹（49,387,710 原始逻辑字节）；同文件系统原子交换静态目录，并保留前一完整目录与私有检查点 `state/static-release-checkpoints/pre-e82386beacb8`。三入口可信 HTTPS readiness、匿名 HTTP/WSS、退役接口、21 项新旧 JS/CSS、压缩资源与 SW 逐字节核验，以及证书公钥限定的匿名 Chromium 登录页通过。生产配置及 RC、FRPC 进程均保持不变，没有操作真实会话。新静态版本以当前发布目录 `frontend/.frontend-release` 为准，而非后端 `.ready`；前一完整静态目录保存在对应 `static-releases` 内，可独立回退。

## 14. 审批网络关键路径及确认关闭专项静态上线（2026-12-07）

7002 静态前端版本 `622448bf7cfc`，后端保持 `ccf37220b9a9`。独立存档构建与提交 tree、工作树构建逐文件一致；域测试 14 项、保留测试 5 项、两类交互性能专项、Chromium 全套浏览器回归及最终源码 Chromium/Firefox/WebKit 工作台回归通过（并行测试期间 Firefox 原有 revision burst 时序断言曾失败，串行重新验证最终源码通过，未放宽断言）。后端未改动，Ruff、API 合约一致及原生交互确认专项通过。发布前数据库只读检查完整、在途 RC 操作为零。原子静态切换保留 75 项当前指纹及 436 项旧指纹（50,423,083 原始逻辑字节），保留前端 `e82386beacb8` 的完整静态目录与检查点 `state/static-release-checkpoints/pre-622448bf7cfc`。三入口可信 HTTPS readiness、匿名 HTTP/WSS 边界、退役接口、21 项新旧 JS/CSS 和 gzip、SW、匿名浏览器登录页验收通过；配置、RC 与 FRPC 进程未变化。所有审批测试均为合成，未执行实际 Codex 会话操作。
