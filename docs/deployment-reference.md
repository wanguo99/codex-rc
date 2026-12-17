# 部署与运维参考

[项目首页](../README.md) · [快速开始](getting-started.md) · [运维手册](central-m7-operations.md)

本页适用于 Central SSH-only 目标架构。本机 Unix Socket 直连、独立 Local 与 combined 已退役，旧版说明在 [Git 历史](https://github.com/wanguo99/codex-rc/blob/3de0629/docs/deployment-reference.md) 中查阅。实际配置以 [Central 模板](../examples/central.toml) 为准；不自动迁移旧服务或数据。

当前源码使用 schema 22。已有 schema 21 部署需要[显式升级独立副本](central-m7-operations.md#offline-schema-22)，核对撤权与写入记录后才能切换。服务启动不会自动迁移。

## 开发验证端口

默认 HTTPS 监听 `127.0.0.1:6202`。可设置 `lan_host` 为明确的可信私有 IPv4，在同端口同时监听回环与该地址，证书必须包含该 IP SAN。端口占用时拒绝启动，不自动回退。部署已使用的自定义端口可保留。公网 FRP 示例：

```toml
[[proxies]]
name = "codex-rc-central-6202"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6202
remotePort = 6202
```

FRP 传输层 TLS 不等于浏览器端 HTTPS。配置精确 HTTPS Origin 和可信证书，在授权维护窗口使用 `frpc verify -c <私有配置路径>` 校验后才加载。真实配置、凭据和已运行服务不随源码清理而删除或替换。

### 只读盘点 Central Socket 归属

在服务账号下运行 `codex-rc check-socket-owners` 可检查现有有效绑定和待核准申请。输出包含记录 ID、类别、状态与原因，默认归类为待核验。对照已核验资产时指定 `--inventory owners.toml --known-hosts ssh_known_hosts`。主机公钥文件沿用自助登记的固定地址格式。归属清单由当前账号维护，权限为 `0600`，相应主机、账号及路径由部署者核实。以下值仅用于说明字段。

```toml
[[hosts]]
id = "build-node"
endpoints = ["192.0.2.10", "[192.0.2.11]:2222"]

[[sockets]]
id = "build-alice"
host = "build-node"
linux_user = "alice"
paths = ["/fixture/alice/control.sock", "/fixture/alias/control.sock"]
user_id = "00000000-0000-4000-8000-000000000001"
workspace_id = "00000000-0000-4000-8000-000000000002"
```

同一主机可列出多个 Linux 用户的私有 Socket。每个主机和路径只能对应一份归属。已核准绑定可得到 `confirmed`、`conflict` 或 `unverified`；申请的地址、路径和所有者即使与清单吻合，仍保留待核准状态。命令在同一个 SQLite 只读快照中检查数据，无需 SSH 连接。

**在已授权的部署上启用严格归属。** 核对盘点结果并备份后，在使用该私有库的 RC 服务停止期间，运行 `codex-rc activate-socket-owners --inventory owners.toml --known-hosts ssh_known_hosts`。命令将已核验主机与归属清单写入该 Central 库。CLI 和 Web 共用同一策略。现有冲突绑定会被撤销；未能匹配的旧绑定保留待核验，待批准申请保留。使用新版清单再次执行可更新策略。同一已核验环境的别名共享一份有效绑定，所有者再次使用原有环境即可。

启用严格归属后，目录会保留原所有者可见的待核验环境标签，并将其标记为不可管理。账户或连接变化会使旧目录游标失效。通知投递前复核授权、订阅设备及连接代次，较早连接的离线通知在新连接开始后失效。

Socket 策略需要部署者显式启用。v12 引入策略和认领表，v13 增加 Central 操作日志的账户作用域、发起设备和连接代次。v14 把操作状态和审计写入同一事务，保存两个入口对同一原生待办的提交凭据。v15 为审计分配递增序号及事件 ID。v16 引入 SSH 凭据主密钥版本和 Web 会话摘要密钥清单。此版本启动时将 v11–v15 库事务升级至 v16，保留已有申请、策略和操作记录。上线前请先制作一致快照并演练恢复。回退构建必须能读取实际库版本，恢复较早快照前须核对新增撤权和未决操作。

Central 的操作历史按 Web 所有者、环境和 Codex 账户展示。同一 Codex 账户可在重连或更换已登录设备后查看记录。缺少稳定账户标识时仅展示当前连接的记录。旧库里的未知操作仍会阻止重复发送，原 Web 所有者可凭原操作 ID 在目标内核对状态。

Central 各浏览器客户端在发送审批或问题答案之前共同认领原生项目。首次提交和断线后的未知结果均可按原操作 ID 核对。历史终端请求缺少可跨连接识别的项目 ID 时，需在原终端处理。

**开户。** 平台管理员可在「用户管理」选择普通用户或平台管理员，通过指定或随机初始密码创建账号。初始密码开户必须先改密。定向邀请的单次注册链接支持 5 分钟至 30 天的有效期（默认 24 小时，网页提供常用预设），展示服务端实际截止时间，可复制或分享。指定用户名的邀请预留该名称；留空生成独立的单次邀请，受邀者自行选取尚未使用且未被其他邀请预留的用户名。邀请和公开注册仅创建普通账号，由收件人自行设密，不能通过注册链接取得管理员角色。部署者可在 Central TOML 设置 `public_registration = true` 开放公开注册；默认关闭。启用后登录页提供「注册账号」链接，也可直接访问 `/central/?register=1`，不需要邀请码或管理员审批。自助注册成功后保存一次性恢复码。所有新账号具有个人空工作区，平台管理员也不隐含他人环境或会话访问权。

**密码与找回。** 登录后，从「用户资料 → 修改密码」修改密码，或在「用户资料 → 找回设置」选择仅恢复码、仅辅助问题或两项同时验证。辅助问题需设置至少 20 个字符的私密短语。管理员账号的自助找回必须包含恢复码。忘记密码时，从登录页「忘记密码」选用先前设置的方式，自行设置新密码。成功后旧的自助找回凭据失效，可重新登录设置。管理员可以为已启用的普通账号或管理员账号设置临时密码并强制下次登录改密（管理员重设须保留另一名已完成设密的启用管理员），也可为普通账号签发 15 分钟有效的恢复码，让对方在登录页「忘记密码 → 使用管理员恢复码」中自行设密。邀请通过注册邀请链接进入，不在登录首页提供手动邀请凭据入口。重设密码会撤销该账号旧浏览器登录、关联推送与旧找回凭据。定向邀请和管理员恢复码可在管理面板撤销。常规密码登录会在验证成功后升级较旧的 Argon2id 哈希。

Central v20 新增自助找回凭据存储。恢复码以带密钥摘要保存，辅助问题答案使用 Argon2id，查询设置只返回方式及问题选项。备份恢复到新目录时清除所有待使用的开户及找回凭据。部署升级前制作并校验现有数据库备份，旧构建回退时使用同版本的数据库恢复点。

Central TOML 的 `initial_password_policy = "random"` 要求管理员开户时由服务端生成随机初始密码，仍可签发定向邀请；默认值为 `"manual"`。首次初始化管理员时，可在交互终端设置环境变量 `CODEX_RC_INITIAL_PASSWORD_POLICY=random` 后运行 `init-central`，随机密码仅在该终端显示一次。生成的初始密码须在首次登录后更换。`remember_days` 为 0–30，默认 30，设为 0 时新登录只使用会话 Cookie，服务端有效期最长八小时。

**暂停、离职和管理员交接。** 用户列表的「操作」下拉菜单集中提供禁用/启用、删除账号、签发恢复码和重设临时密码。普通用户及管理员均支持禁用、删除和重设临时密码，管理员敏感操作须确保另一名已完成密码设置的启用管理员。禁用撤销账号现有设备并断开该用户的 RC 连接，仍可重新启用。删除账号采用既有不可逆离职关闭流程（保留账号墓碑和审计，不物理删除原始 Codex 会话），需确认用户名。操作在一个事务内关闭账号、撤销绑定及目标权限、移除未完成的登记和已保存的 SSH 凭据，将在途会话操作标为待核对。重试可继续清理该用户的连接。新的接手人须在自己的工作区用新凭据重新登记；原操作记录保留在原工作区。Codex 会话继续由原 Daemon 执行。

在线角色调整：平台管理员可在用户管理将已启用、已完成密码设置的普通账号提升为管理员，或将管理员降为普通用户；必须保留至少一名已完成密码设置的启用管理员。操作需近期身份确认，在事务内记录审计、撤销受影响账号的登录设备及签发/接收的旧凭据、清除找回设置，随后断开该账号的 RC 连接。重新登录后按新角色工作，不改工作区、SSH 绑定或原生 Codex 会话。

离线平台管理员交接由部署者在 Central 数据目录所属 Linux 账号下进行。先备份，停止使用该库的 RC 服务，执行 `codex-rc transfer-platform-admin --from-user 原管理员 --to-user 接任用户`，再启动 RC。接任者须已设置自己的密码，双方设备会失效，工作区授权保持原归属。仅有一个管理员且无法登录时，可在独立交互终端执行 `codex-rc recover-platform-admin --new-user 新管理员`；使用一次性显示的初始密码登录并改密。应急账号有自己的空工作区。两个命令均支持通过 `CODEX_RC_CENTRAL_DIR` 指向已确认的私有数据目录，并要求实例锁。

**Central 备份与恢复。** 在私有环境中使用独立恢复密钥与快照，详见 [运维手册](central-m7-operations.md#3-私有备份与恢复)。暂存副本保持隔离，使用当前权威 Central 私有目录对账：

```sh
codex-rc backup --mode central
codex-rc verify-backup --mode central --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY"
codex-rc stage-restore --mode central --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY" --restore-dir "$NEW_PRIVATE_DIR"
codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --inspect
codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR"
```

最后一条命令默认只预览。核对权威 Central 数据目录（`CODEX_RC_CENTRAL_DIR`），仅在已授权的维护窗口、源库和暂存服务均停止写入时追加 `--apply`。有关键身份、权限或未知操作差异时保持隔离。真实服务切换须另行核对。

P4 单文件候选支持相同的备份与维护子命令。将示例的 `scripts/codex-rc` 换成对应平台的候选可执行文件，用 `--data-dir` 指定备份和恢复对账所用的权威目录。暂存路径须为新路径。先完成检查和私有写入，再发布已标记为隔离的目录。源宿主停写并核对最后快照后才能作正式接替。迁移到另一台机器还需单独准备 TLS、可信主机配置及目标授权。 [P4 验收记录](os-platform-abstraction-plan.md#76-p4-私有备份与跨宿主恢复)

**密钥轮换。** 部署账号运行 `codex-rc key-status --database /private/central/central.sqlite3` 可只读查看主密钥版本、待迁移条数、旧密钥解密期限和 Web 会话密钥版本。以下操作只应针对已备份的目标实例，在授权维护窗口停止使用该库的 RC 服务后执行。

| 用途 | 操作与影响 |
| --- | --- |
| 目标 SSH 专用密钥 | Web 中准备候选公钥，在核准目标上安装并通过已固定的主机身份验证后晋升。已有目标及 Linux 账号的归属保持原样。 |
| SSH 凭据库主密钥 | `codex-rc rotate-vault --database /private/central/central.sqlite3 --from-version 1 --batch-size 100`。核验原绑定后分批重加密当前私钥、候选私钥与保存的目标口令，每批分别提交。用 `--one-batch` 可停在批次边界。重复原命令续做，完成后重复调用只报告已完成。中断期间暂停凭据库及其备份。旧版密钥仅在清单标记的 24 小时窗口内用于尚未转换的行，已核验的部署者可用 `--renew-window` 延长。最后一批持久化后切换私有密钥文件。恢复先前备份时使用该备份封装的对应版本密钥。 |
| Web 会话摘要密钥 | `codex-rc rotate-web-sessions --database /private/central/central.sqlite3 --from-version 1`。在单事务中登记新密钥、撤销全部 Central 设备与会话、移除关联 Central 推送订阅并记录审计。共享登录需要重新认证、设备重新订阅。操作、Web 账户、环境、偏好和推送公钥保留。新的摘要密钥由部署根密钥认证加密，原 `session-key` 仍参与持久数据保护，应连同备份妥善保管。部署根密钥泄露时须另行处置所有受保护数据及备份。 |
| 备份恢复密钥 | `backup-key` 用于解开备份的密钥封装。异地副本与其恢复密钥分开保管，退役旧恢复密钥前先核对所有仍在保留期的备份并演练恢复。 |

**审计导出。** 部署账号可用 `codex-rc export-audit --mode central --database "$CODEX_RC_CENTRAL_DIR/central.sqlite3" --after 0 --limit 100` 读取一个事件页。命令以只读方式打开当前 Linux 用户的私有目录和库。Web 用户和平台管理员的会话权限不提供此导出权限。主体、设备和对象仅导出库内稳定的脱敏标识。

消费端按 `stream` 和 `eventId` 去重，保存 `nextAfter` 及最后一个事件 ID。下次传入 `--stream`、`--after`、`--last-event` 校验检查点。出现 `retentionGap` 表示部分事件已超出保留范围，检查点冲突时需核对恢复点。每页的 `diagnostics` 列出审计容量、未核对数量和操作记录容量告警。Central TOML 可设置 `audit_retention_days`（默认 30）和 `audit_capacity`（默认 10000）。审计清理只作用于事件表，未知操作与原生交互发送认领继续保留。Central 的操作记录面板支持按原操作 ID 核对。

## 中心模式（开发预览）

个人工作区、手动添加 SSH 环境、连接验证与会话隔离的目标规格见[账户与运行环境设计](central-account-environments.md)。

Central 是唯一模式，启动可省略 mode。配置文件、`CODEX_RC_MODE` 与命令行模式冲突时拒绝启动。中心模式使用当前非 root 服务账户的独立私有目录（默认 `~/.config/codex-rc/central`，可通过 `CODEX_RC_CENTRAL_DIR` 指定），从本机以交互方式初始化首个管理员：

```bash
scripts/codex-rc init-central
```

首次初始化默认用户名和初始密码均为 `admin`（交互提示直接回车），也可以指定自定义用户名和至少 12 字符的初始密码。中心会话摘要密钥存放在私有目录。使用受信任 HTTPS 证书及私有密钥文件（`CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY`，缺省为中心目录中的 `tls.crt`、`tls.key`），配置 `CODEX_RC_ORIGINS` 后，可在独立部署环境运行 `codex-rc -c /private/central.toml`。中心模式不接受 local 的 `CODEX_RC_AUTH_MODE` 配置，不自动导入旧登录设备或原生 Codex 数据。默认监听 `127.0.0.1:6202`，；也可通过 `CODEX_RC_PORT` 显式指定端口，使用 `CODEX_RC_CENTRAL_DIR` 指定专属配置目录。设置 `CODEX_RC_LAN_HOST` 为明确的私有 IPv4 地址可在相同 HTTPS 端口提供局域网访问，同时保留回环监听。TLS 证书必须包含该 IP 的 SAN；FRP 可独立映射中心回环，公网入口需配置对应 HTTPS Origin。

中心账户使用 Argon2id 密码哈希、HTTPS Cookie、登录限流和可撤销的浏览器设备。初始管理员和新建账号必须先修改密码，才可访问工作区及管理设备；已有账户升级时保留其密码。登录后的页头提供“修改密码”。默认 `admin/admin` 的首次设置仅允许直连指定的可信局域网 HTTPS 监听地址（纯回环部署则仅开放回环）。FRP 公网入口不接受默认凭据，密码更新后才能通过该入口登录。新用户完成密码设置后可以在“运行环境 → 添加运行环境”填写主机 IP、端口和 Linux 用户，默认生成 `user@hostname` 环境名称及 `/home/<Linux用户>/.codex/app-server-control/app-server-control.sock`，两项均可手动修改并恢复默认值。启用可信 SSH 主机表后，用户直接选择密码或上传 OpenSSH Ed25519 私钥（可选解密口令，受限 bcrypt 参数），点击“验证并连接”。Central 对精确 IP/端口和已核验主机公钥进行约束，使用用户自己的 SSH 凭据打开该 Linux 用户的固定 Codex 控制 Socket，只读验证目录后才把运行环境登记到当前 Web 用户的工作区，并保持此次 SSH 连接。无需目标服务器额外安装 RC Client；目标 Linux 用户须能通过 SSH 访问已有的共享 Codex 后台。不同 Web 用户不能共享同一控制 Socket。密码默认不保存；显式勾选“记住 SSH 密码”时，仅在 SSH 和 Codex 验证成功后由服务端 AES-GCM 加密保存，绑定所属 Web 用户、环境、固定主机、Socket 和凭据版本。下次手动连接可选择已保存密码，不再次输入；上传私钥和解密口令仍仅用于本次验证。可随时忘记保存的密码（不影响已建立的连接），移除/撤销环境时清除对应的凭据；密码不返回网页，不写入浏览器存储。需预先初始化私有 vault-key，仍遵循近期 Web 身份确认及连接限流。运行环境页提供连接状态卡片、分步 SSH 登记表和就地错误提示，连接成功后可直接进入会话页。敏感环境/账号操作需要最近 15 分钟内的 Web 身份验证：超时后弹出独立的 Web 密码确认窗口，不退出当前工作台，也不改变聊天布局；仅在服务明确返回尚未执行的身份确认拒绝且用户点击“验证并继续”后重新提交一次原操作。取消则不执行，未知结果或普通失败不自动重试。初始化阶段若收到正常的 Codex 账号更新通知，在同一授权连接内有界重新查询当前账号目录，持续变化时停止验证。未启用可信主机表时保留原来的待核准申请流程，提交申请本身不联系目标地址。

#### SSH 自助登记的部署配置

Central 配置文件可指定：

```toml
# 只包含由部署者独立核验的可信主机公钥
ssh_known_hosts = "~/.config/codex-rc/central/ssh-known-hosts"
```

等价环境变量为 `CODEX_RC_SSH_KNOWN_HOSTS`。该文件采用 OpenSSH known_hosts 的精确地址格式：每行一个数字 IP（非 22 端口使用 `[IP]:port`），及对应 `ssh-ed25519` 公钥。文件必须由当前服务用户拥有且其他用户不可写。禁止通配符、网段、DNS 解析、未知主机和任意 Socket 转发。应从可信渠道核验公钥，不接受未经核验的网络扫描结果；配置后重启 Central。主机范围在部署级维护，同一主机可供各自拥有合法 SSH 账号的多个 Web 用户自助登记，不需要逐用户核准。在 Central 上添加多台可信服务器即可统一管理。以后移除该文件中的条目只停止新登记；已有环境的固定绑定需另行撤销。

#### 兼容的人工核准流程

未配置自助登记或需要非标准 Codex Socket 路径时，按以下方式进行部署者核准。

部署者从可信渠道核实目标主机公钥、登录用户和实际 Socket 归属，再以中心服务的系统账号运行以下命令。省略 `--label`、`--socket-path` 时使用和网页相同的默认值。参数中的 IP、账号和路径均为示例。输出的批准 ID 用于撤销。

```sh
codex-rc approve-target --user alice --label lab --address 192.0.2.10 --port 22 \
  --linux-user coder --socket-path /srv/codex/app-server-control/app-server-control.sock \
  --host-key-file ./verified-host-ed25519.pub
codex-rc revoke-target APPROVAL_ID
```

所有者刷新登记状态后点击“添加已核准环境”。已有精确匹配的登记会直接加入本人的环境列表。一个实际 Codex 控制 Socket 只分配给一名 RC 用户；部署者须核对路径别名和转发地址。同一地址或同一主机公钥下的相同 Socket 路径发生冲突时，数据库拒绝再次分配。旧 v3 库中的冲突绑定在升级后停用，需重新核实归属。环境接口见 [v2 OpenAPI](api-v2.json)，传输和凭证库细节见 [M2 验证](central-m2-transport.md) 和 [M3 实现记录](central-m3-foundation.md)。

打开已登记环境的“管理连接”，核对 SSH 用户、地址和主机指纹，使用临时密码、临时私钥或环境专用密钥验证。专用密钥需要部署者先运行 `codex-rc init-vault`，再由用户在网页生成公钥并授权给目标 Linux 账号。请备份私有中心目录中的数据库、`session-key` 和 `vault-key`。验证依次完成固定主机身份检查、SSH 认证、控制 Socket 握手、App Server 初始化和当前账号目录查询。空目录也会显示“已连接”。更换密钥时，在离线环境中生成候选公钥并在目标机授权，点击“验证新密钥”。SSH、Socket 和目录查询全部成功后才替换中心活动凭证。验证失败可以继续使用旧密钥；成功后可在目标机移除旧公钥。页面可以取消验证、断开和移除本人的环境，重启中心服务后需要再次点击连接。管理动作需要近期身份确认，登录超过 15 分钟时可在工作台输入 RC 账号密码确认，已选的 30 天登录到期时间保持原定日期。

连接成功后打开工作台的“会话”，可以查看全部在线环境或选择一台设备，按标题搜索、查看待处理状态或切换到已归档记录。每条会话保留环境名和原始 ID。聊天默认读取最近一页文字，点“较早消息”向前翻页，点“查看本轮执行记录”按需读取工具记录。状态栏按目标读取模型和额度，额度在目标内缓存 30 秒。归档列表、搜索、消息和执行记录的游标分别绑定到用户、环境和连接代次。中心进程重启后需重新验证 SSH 环境。浏览器 WebSocket 短暂断线时保留待恢复的环境/会话标识，重新验权和读取目录后恢复原会话及已读取范围内的阅读位置；加载过更多会话或历史后仍继续刷新。独立环境读取错误只影响对应环境。中心模式支持在选定环境中复制原始会话 ID，并显式点击“接入会话”或“恢复原会话”。验证当前账号目录和目标连接后，使用现有会话发送纯文本、补充指令和中断当前任务，支持常用提示词点击直接发送。操作 ID、目标和会话范围持久保存。断线或后台重启时未确认的操作显示为结果未知，需在原终端人工核对后解除阻塞；不会自动重新发送。中心模式已支持人工审批与结构化问答：列表待处理快捷按钮打开实际请求且不切换当前聊天，已加载会话自动订阅；未订阅成功的会话需手动接入，未加载历史需手动恢复后才可操作。已接入会话的新请求默认自动弹窗，可在“交互设置”切到会话内处理；弹窗初始聚焦已经选中的允许本次按钮（无可安全预选的操作时保持中性焦点），打开或持续按住 Enter 不会触发审批；主动按回车或点击后才提交，原生 resolved 事件确认后关闭。中心模式支持显式选择已连接环境及已核验的工作目录新建空白会话、重命名、归档、恢复归档和永久删除确认；操作日志按环境与会话隔离，重放相同操作 ID 不会重复执行，未知结果须人工核对。新建时可选取该账号的常用目录，或通过目标 SSH 的 SFTP 子系统[浏览实际工作目录](user-guide.md#workspace-picker)。SFTP 和该账号的 Codex 须使用相同的绝对路径。创建前服务端核验目录来源及远端 `fs/getMetadata`，不执行任意 Shell，不自动开启 turn。新建的未物化会话立即合入当前环境目录；归档/删除检查活动状态、待交互及派生会话。真实归档/删除未测试。已接入会话支持模型/推理强度/Fast 和官方命名权限模式设置；权限模式只影响后续轮次且不绕过待处理审批。队列按环境、连接代次和会话的原生快照核验，写入前重查变化。详情按需读取目标、派生会话及任务目标，状态区显示目标独立额度（30 秒缓存）、模型、权限和上下文估算。图片按目标/连接/会话保存内存草稿，默认最多 10 张 PNG/JPEG/WebP，原图每张最多 20 MB，网页按需压缩至每张 1 MB 以内，服务端重新编码并核验原生模型图像能力，不接受 URL 或路径；仅消息接口允许已认证的大请求体。中心新增显式扫描、按目标的历史内容搜索/原文预览及账号/用量只读 API。未验证能力不伪造。中心共享偏好按 Web 用户、环境及已核验 Codex 账户独立保存，支持置顶、多标签、已读和单环境拖动排序；使用 CAS，不覆盖其他设备的新修改。批量管理限所选单一环境及当前筛选，最多 20 项，逐项确认并在结果未知时跳过剩余项；操作查询支持离线授权环境、状态筛选、分页及显式人工核对。中心 Web Push 默认关闭，只有配置 `CODEX_RC_CENTRAL_PUSH_CONTACT` 且设备主动订阅后才发送通用状态；静音规则包含目标和账户，订阅/VAPID 密文保存在私有数据库，撤销设备或目标权限清理记录。

当前功能、模拟验收及真实环境待验收边界详见 [M5 功能迁移矩阵](central-feature-matrix.md)。

中心工作台默认平铺会话，也可按完整工作目录和环境分组，通过下拉菜单按最近/最早输入、最近/最早消息、标题升降序、目录名称或手动排序。所有设备列表支持同一授权环境内的手动排序，跨环境排序位置保留自动顺序。待处理会话始终优先；同一环境连接代次内的草稿在临时断线后恢复。额度按环境缓存并节流至 30 秒，聊天中的状态信息可以折叠。窄屏显示紧凑侧栏及独立聊天区域。批量管理仅作用于明确选择的单一环境，支持归档、删除及标签、置顶、已读等偏好操作。

## 开发与运行

完整安装与 Linux / Windows 接入步骤参见 [快速开始](getting-started.md)。本机也使用 SSH；同服务 Linux 账号须满足 [显式同账号 SSH 授权](central-local-target.md)。升级前备份配置并移除旧 `local_enabled`、`local_owner_user_id`、`local_socket`、`local_session_db`、`local_thread_allowlist` 及相应环境变量；这些设置将被拒绝。历史本机目标记录留在数据库，仅作回退及审计，不再列出或允许连接，不自动转换成 SSH 授权。

## TOML 启动配置

```bash
codex-rc -c /private/central.toml --check
codex-rc -c /private/central.toml
```

- 完整配置见 [examples/central.toml](../examples/central.toml)，默认端口 6202；mode 可省略或设置为 central。
- 显式环境变量优先于 TOML，后者优先于默认值；未知字段与旧模式拒绝启动。相对路径基于 TOML 所在目录。
- 启动、`--check`、`monitor`、备份与恢复对账可以显式使用 `--data-dir`。若同时提供 `CODEX_RC_CENTRAL_DIR` 或 TOML 的 `config_dir`，各参数必须指向同一实例目录。备份命令接受与启动相同的 TOML，`--backup-dir` 和 `--restore-dir` 分别指定快照与暂存目的地。
- TOML 不包含明文密码、令牌或私钥内容。首次初始化使用相应的 `CODEX_RC_CENTRAL_DIR`。
- `--check` 检查配置与 TLS，不连接目标、不启动服务。已有 Central 发布及配置不需要改变端口，启动、更新和回退使用同一个私有配置。


### 静态指纹保留（发布前）

单文件发布器在构建时从当前可执行文件导出公共资源，将旧指纹资源合入新包。独立构建也可单独使用以下命令，默认仅预览；路径分别指向已核对的旧资源与独立候选 `dist` 目录：

```bash
node frontend/scripts/retain-assets.mjs "$PREVIOUS_DIST" "$CANDIDATE_DIST"
node frontend/scripts/retain-assets.mjs "$PREVIOUS_DIST" "$CANDIDATE_DIST" --apply
```

只允许公共 Vite 指纹文件；旧 HTML、boot.js、Service Worker、API 内容及私有文件不会复制。指纹同名但内容不一致时拒绝发布；旧 gzip/Brotli 文件仅在解码与原始文件完全一致时保留。候选部署的 `frontend/.static-asset-retention.json`（在公开 dist 外）记录原始构建和保留资源的名称、SHA256 及逻辑字节，便于后续核对；重复执行验证现有记录。应用仅增加经过核对的文件，不改写原版或现有候选文件。暂不自动淘汰保留资源，也不删除历史发布。实际回收须独立验证旧页面/Service Worker 使用窗口和回退需求并获得授权；回退至旧版后浏览器必要时刷新。

## 消息和文件大小

可在 [Central 配置](../examples/central.toml)中调低 `max_message_chars`、`max_image_count`、`max_image_source_bytes`、`max_file_count`、`max_text_file_bytes` 和 `max_project_file_bytes`。网页启动时从 `GET /api/v2/deployment` 读取 `messageLimits`，无需额外请求。内联消息接口只接受压缩后的图片，单张解码后文件不超过 1,000,000 字节，消息请求体最多 18 MiB。使用反向代理时请核对该路由和工程文件上传路由的请求体上限、超时与流式转发设置。详见[附件说明](user-guide.md#message-attachments)。
