# 部署与运维参考

[项目首页](../README.md) · [快速开始](getting-started.md) · [运维手册](central-m7-operations.md)

Codex RC 通过 SSH 接入每个授权环境，包括服务所在的 Linux 主机。部署时使用[配置模板](../examples/central.toml)。服务启动不会迁移旧部署或把本机 Socket 直连转换成 SSH 授权。旧版启动方式仅见 [Git 历史](https://github.com/wanguo99/codex-rc/blob/3de0629/docs/deployment-reference.md)。

**升级前核对版本。** 原程序支持时，运行 `codex-rc doctor -c <配置文件>` 查看数据库版本。新版单文件的 `--package-info` 给出目标 `schemaVersion`，当前完整服务使用 schema 25。全新源码初始化先建立基础表，首次启动再补齐 Web 所需的表。已有 schema 21 至 24 的部署须按[离线副本升级流程](central-m7-operations.md#offline-schema-23)备份、验证、试升级并核对撤权与未决操作，确认后才能切换。回退须使用匹配的程序和数据库检查点。

## 开发验证端口

默认 HTTPS 监听 `127.0.0.1:6202`。可设置 `lan_host` 为明确的可信私有 IPv4，在同端口同时监听回环与该地址，证书必须包含该 IP SAN。端口占用时拒绝启动，不自动回退。部署已使用的自定义端口可保留。公网 FRP 示例：

```toml
[[proxies]]
name = "codex-rc-6202"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6202
remotePort = 6202
```

FRP 传输层 TLS 不等于浏览器端 HTTPS。配置精确 HTTPS Origin 和可信证书，在授权维护窗口使用 `frpc verify -c <私有配置路径>` 校验后才加载。真实配置、凭据和已运行服务不随源码清理而删除或替换。

### 只读盘点 SSH 目标的 Socket 归属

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

**在已授权的部署上启用严格归属。** 核对盘点结果并备份后，在使用该私有库的 RC 服务停止期间，运行 `codex-rc activate-socket-owners --inventory owners.toml --known-hosts ssh_known_hosts`。命令将已核验主机与归属清单写入该实例数据库。CLI 和 Web 共用同一策略。现有冲突绑定会被撤销；未能匹配的旧绑定保留待核验，待批准申请保留。使用新版清单再次执行可更新策略。同一已核验环境的别名共享一份有效绑定，所有者再次使用原有环境即可。

启用严格归属后，目录会保留原所有者可见的待核验环境标签，并将其标记为不可管理。账户或连接变化会使旧目录游标失效。通知投递前复核授权、订阅设备及连接代次，较早连接的离线通知在新连接开始后失效。

严格归属策略由部署者显式启用。启用后不再接受私有网段内首次确认。变更前请保留一致快照并演练恢复，回退时须核对变更后的撤权记录和未决操作。

操作历史按 Web 所有者、环境和 Codex 账户展示。同一 Codex 账户可在重连或更换已登录设备后查看记录。缺少稳定账户标识时仅展示当前连接的记录。旧库里的未知操作仍会阻止重复发送，原 Web 所有者可凭原操作 ID 在目标内核对状态。

提交审批或结构化问题答案时，服务端按当前授权目标和连接代次核验实际待处理请求及其 `contextVersion`。请求已处理、内容变化或无法核验时，请刷新后检查最新状态。若提交结果未知，请先按原操作 ID 核对，不要重新提交。

[关闭异步提问](architecture-overview.md#dismiss-async-question)使用专用的 `dismissVersion`，复用原有交互回执。相应记录保存在 RC 个人库，随个人库备份。旧服务无法提供该版本时，仍可收起提示。

**开户。** 平台管理员可在「用户管理」选择普通用户或平台管理员，通过指定或随机初始密码创建账号。初始密码开户必须先改密。定向邀请的单次注册链接支持 5 分钟至 30 天的有效期（默认 24 小时，网页提供常用预设），展示服务端实际截止时间，可复制或分享。指定用户名的邀请预留该名称；留空生成独立的单次邀请，受邀者自行选取尚未使用且未被其他邀请预留的用户名。邀请和公开注册仅创建普通账号，由收件人自行设密，不能通过注册链接取得管理员角色。部署者可在 TOML 中设置 `public_registration = true` 开放公开注册；默认关闭。启用后登录页提供「注册账号」链接，也可直接访问 `/?register=1`，不需要邀请码或管理员审批。自助注册成功后保存一次性恢复码。所有新账号具有个人空工作区，平台管理员也不隐含他人环境或会话访问权。

**密码与找回。** 登录后，从「用户资料 → 修改密码」修改密码，或在「用户资料 → 找回设置」选择仅恢复码、仅辅助问题或两项同时验证。辅助问题需设置至少 20 个字符的私密短语。管理员账号的自助找回必须包含恢复码。忘记密码时，从登录页「忘记密码」选用先前设置的方式，自行设置新密码。成功后旧的自助找回凭据失效，可重新登录设置。管理员可以为已启用的普通账号或管理员账号设置临时密码并强制下次登录改密（管理员重设须保留另一名已完成设密的启用管理员），也可为普通账号签发 15 分钟有效的恢复码，让对方在登录页「忘记密码 → 使用管理员恢复码」中自行设密。邀请通过注册邀请链接进入，不在登录首页提供手动邀请凭据入口。重设密码会撤销该账号旧浏览器登录、关联推送与旧找回凭据。定向邀请和管理员恢复码可在管理面板撤销。常规密码登录会在验证成功后升级较旧的 Argon2id 哈希。

恢复码以带密钥摘要保存，辅助问题答案使用 Argon2id，查询设置只返回方式及问题选项。备份恢复到新目录时清除所有待使用的开户及找回凭据。部署升级前制作并校验现有数据库备份，旧构建回退时使用同版本的数据库恢复点。

TOML 中的 `initial_password_policy = "random"` 要求管理员开户时由服务端生成随机初始密码，仍可签发定向邀请；默认值为 `"manual"`。从源码首次初始化管理员时，可在交互终端设置环境变量 `CODEX_RC_INITIAL_PASSWORD_POLICY=random` 后运行 `scripts/codex-rc init-admin -c <配置文件>`，随机密码仅在该终端显示一次。生成的初始密码须在首次登录后更换。`remember_days` 为 0–30，默认 30，设为 0 时新登录只使用会话 Cookie，服务端有效期最长八小时。

**暂停、离职和管理员交接。** 用户列表的「操作」下拉菜单集中提供禁用/启用、删除账号、签发恢复码和重设临时密码。普通用户及管理员均支持禁用、删除和重设临时密码，管理员敏感操作须确保另一名已完成密码设置的启用管理员。禁用撤销账号现有设备并断开该用户的 RC 连接，仍可重新启用。删除账号采用既有不可逆离职关闭流程（保留账号墓碑和审计，不物理删除原始 Codex 会话），需确认用户名。操作在一个事务内关闭账号、撤销绑定及目标权限、移除未完成的登记和已保存的 SSH 凭据，将在途会话操作标为待核对。重试可继续清理该用户的连接。新的接手人须在自己的工作区用新凭据重新登记；原操作记录保留在原工作区。Codex 会话继续由原 Daemon 执行。

在线角色调整：平台管理员可在用户管理将已启用、已完成密码设置的普通账号提升为管理员，或将管理员降为普通用户；必须保留至少一名已完成密码设置的启用管理员。操作需核验管理员的有效登录和设备授权，在事务内记录审计、撤销受影响账号的登录设备及签发/接收的旧凭据、清除找回设置，随后断开该账号的 RC 连接。重新登录后按新角色工作，不改工作区、SSH 绑定或原生 Codex 会话。

离线平台管理员交接由部署者使用数据目录所属的 Linux 账号进行。先备份，停止使用该库的 RC 服务，执行 `codex-rc transfer-platform-admin --from-user 原管理员 --to-user 接任用户`，再启动 RC。接任者须已设置自己的密码，双方设备会失效，工作区授权保持原归属。仅有一个管理员且无法登录时，可在独立交互终端执行 `codex-rc recover-platform-admin --new-user 新管理员`；使用一次性显示的初始密码登录并改密。应急账号有自己的空工作区。两个命令均支持通过 `CODEX_RC_CENTRAL_DIR` 指向已确认的私有数据目录，并要求实例锁。

**备份与恢复。** 先阅读[运维手册](central-m7-operations.md#3-私有备份与恢复)。以下示例适用于相同 schema。`CODEX_RC_CENTRAL_DIR` 指向当前实例的私有状态目录。运行 `backup` 后，将 `ARCHIVE` 设为刚生成的快照目录，`RECOVERY_KEY` 指向独立保管的恢复密钥文件，`NEW_PRIVATE_DIR` 设为尚不存在的私有目录。

```sh
codex-rc backup --data-dir "$CODEX_RC_CENTRAL_DIR"
codex-rc verify-backup --data-dir "$CODEX_RC_CENTRAL_DIR" --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY"
codex-rc stage-restore --data-dir "$CODEX_RC_CENTRAL_DIR" --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY" --restore-dir "$NEW_PRIVATE_DIR"
codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --inspect
codex-rc reconcile-restore --data-dir "$CODEX_RC_CENTRAL_DIR" --restore-dir "$NEW_PRIVATE_DIR"
```

最后一条命令默认只预览。核对原实例数据目录（`CODEX_RC_CENTRAL_DIR`），仅在已授权的维护窗口、源库和暂存服务均停止写入时追加 `--apply`。有关键身份、权限或未知操作差异时保持隔离。真实服务切换须另行核对。

Linux 单文件与源码维护入口 `scripts/codex-rc` 支持相同的备份与恢复子命令。正式接替前，须停止源实例写入并核对最终快照。迁移到另一台机器还需单独准备 TLS、可信主机配置及目标授权。参见[跨宿主恢复验收记录](os-platform-abstraction-plan.md#76-p4-私有备份与跨宿主恢复)。

**密钥轮换。** 部署账号运行 `codex-rc key-status --database /private/central/central.sqlite3` 可只读查看主密钥版本、待迁移条数、旧密钥解密期限和 Web 会话密钥版本。以下操作只应针对已备份的目标实例，在授权维护窗口停止使用该库的 RC 服务后执行。

| 用途 | 操作与影响 |
| --- | --- |
| 目标 SSH 专用密钥 | Web 中准备候选公钥，在核准目标上安装并通过已固定的主机身份验证后晋升。已有目标及 Linux 账号的归属保持原样。 |
| SSH 凭据库主密钥 | `codex-rc rotate-vault --database /private/central/central.sqlite3 --from-version 1 --batch-size 100`。核验原绑定后分批重加密当前私钥、候选私钥与保存的目标口令，每批分别提交。用 `--one-batch` 可停在批次边界。重复原命令续做，完成后重复调用只报告已完成。中断期间暂停凭据库及其备份。旧版密钥仅在清单标记的 24 小时窗口内用于尚未转换的行，已核验的部署者可用 `--renew-window` 延长。最后一批持久化后切换私有密钥文件。恢复先前备份时使用该备份封装的对应版本密钥。 |
| Web 会话摘要密钥 | `codex-rc rotate-web-sessions --database /private/central/central.sqlite3 --from-version 1`。在单事务中登记新密钥、撤销所有 Web 登录设备与会话、移除关联的推送订阅并记录审计。共享登录需要重新认证、设备重新订阅。操作、Web 账户、环境、偏好和推送公钥保留。新的摘要密钥由部署根密钥认证加密，原 `session-key` 仍参与持久数据保护，应连同备份妥善保管。部署根密钥泄露时须另行处置所有受保护数据及备份。 |
| 备份恢复密钥 | `backup-key` 用于解开备份的密钥封装。异地副本与其恢复密钥分开保管，退役旧恢复密钥前先核对所有仍在保留期的备份并演练恢复。 |

**审计导出。** 部署账号可用 `codex-rc export-audit --database "$CODEX_RC_CENTRAL_DIR/central.sqlite3" --after 0 --limit 100` 读取一个事件页。命令以只读方式打开当前 Linux 用户的私有目录和库。Web 用户和平台管理员的会话权限不提供此导出权限。主体、设备和对象仅导出库内稳定的脱敏标识。

消费端按 `stream` 和 `eventId` 去重，保存 `nextAfter` 及最后一个事件 ID。下次传入 `--stream`、`--after`、`--last-event` 校验检查点。出现 `retentionGap` 表示部分事件已超出保留范围，检查点冲突时需核对恢复点。每页的 `diagnostics` 列出审计容量、未核对数量和操作记录容量告警。TOML 中可设置 `audit_retention_days`（默认 30）和 `audit_capacity`（默认 10000）。审计清理只作用于事件表，未决操作记录继续保留。工作台的操作记录面板支持按原操作 ID 核对。

## 服务初始化与账号验证

Linux 单文件请按[快速开始](getting-started.md)在交互终端首次运行。对于全新实例，程序自动初始化私有目录和凭据库，并一次性显示 `admin` 的随机初始密码。之后使用同一配置与状态目录启动。早期设计见[账户与运行环境设计](central-account-environments.md)。

从源码开发时，使用非 root 的服务账号准备私有配置和 TLS 证书。以下命令仅适用于全新环境。示例使用默认状态目录 `~/.config/codex-rc/central`，已有部署应继续使用原目录和 `central.sqlite3`。

```bash
export CODEX_RC_CENTRAL_DIR="$HOME/.config/codex-rc/central"
scripts/codex-rc init-admin -c "$CODEX_RC_CENTRAL_DIR/central.toml" --data-dir "$CODEX_RC_CENTRAL_DIR"
scripts/codex-rc init-vault
```

`init-admin` 是源码维护入口。手动策略下，用户名默认为 `admin`，建议设置至少 12 个字符的自定义初始密码。用户名为 `admin` 且两次密码提示均直接回车时，会采用默认初始密码。使用默认凭据的首次设置仅允许直连配置的可信局域网 HTTPS 地址，纯回环部署时仅允许回环地址。FRP 公网入口不接受默认凭据。初始管理员和使用临时密码的账号在进入工作区前必须改密。

私有状态目录保存会话摘要密钥和 SSH 凭据库密钥。通过 `CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY` 指定受信任证书及私钥，缺省读取该目录中的 `tls.crt`、`tls.key`。额外的 HTTPS 入口须配置精确的 `CODEX_RC_ORIGINS`。Web 登录使用 Argon2id 密码哈希、HTTPS Cookie、登录限流和可撤销设备。登录有效期间无需按登录时长再次输入 Web 密码。连接、凭据管理和软件更新仍会检查有效登录、设备、对象权限和授权版本。平台管理员权限不授予其他用户的目标访问权。

### SSH 自助登记的部署配置

在 TOML 中指定经核验的主机公钥文件。

```toml
# 只包含由部署者独立核验的可信主机公钥
ssh_known_hosts = "~/.config/codex-rc/central/ssh-known-hosts"
```

等价环境变量为 `CODEX_RC_SSH_KNOWN_HOSTS`。该文件采用 OpenSSH known_hosts 的精确地址格式：每行一个数字 IP（非 22 端口使用 `[IP]:port`），及对应 `ssh-ed25519` 公钥。文件必须由当前服务用户拥有且其他用户不可写。禁止通配符、网段、DNS 解析、未知主机和任意 Socket 转发。应从可信渠道核验公钥，不接受未经核验的网络扫描结果；配置后重启 Codex RC。主机范围在部署级维护，同一主机可供各自拥有合法 SSH 账号的多个 Web 用户自助登记，不需要逐用户核准。以后移除该文件中的条目只停止新登记；已有环境的固定绑定需另行撤销。

### 私有网段内首次连接 Linux

个人部署可以一次指定允许接入的内网网段，此后每台主机都可在网页确认 SSH 指纹。示例配置如下。

```toml
ssh_direct_only = true
ssh_first_use_networks = ["192.168.1.0/24"]
```

重启 RC 加载配置后，在「连接管理」填写目标 IP、用户名和密码。普通用户也可在首次连接时选择「信任并连接」。RC 在确认前只读取 Ed25519 主机指纹，确认后固定公钥并开始 SSH 认证。已认识的主机直接认证，主机换钥后使用原有主机核验流程。支持允许网段内的远程 Linux 和 SSH 端口 22。该选项默认关闭，独立 Socket 归属策略启用时沿用预先核验流程。

如需兼容 Windows 原生和 Linux，在 `ssh_direct_only = true` 下使用 `ssh_auto_first_use_networks = ["192.168.1.20/32"]`。默认关闭，建议按单台设备授权。范围内任何有效 Web 用户都可确认新主机，再用自己的 SSH 凭据认证。预设主机优先。仅限私网 IPv4 的 22 端口，沿用本机排除与独立 Socket 策略。SSH 软件标识只用于推荐系统，无法判断时由用户选择。先独立核对 Ed25519 指纹，取消不会保存或提交密码。移除配置并重启 RC 可关闭该范围的首次确认。

和部署配置一起备份状态目录中的 `ssh-first-use-known-hosts` 和 `windows-first-use-known-hosts`。恢复时保持服务账号所有、权限 `0600`。移除或更换某台主机的信任前，先核对并撤销对应连接授权。

### 人工核准流程

未配置自助登记或需要非标准 Codex Socket 路径时，按以下方式进行部署者核准。

部署者从可信渠道核实目标主机公钥、登录用户和实际 Socket 归属，再以运行 Codex RC 的系统账号运行以下命令。省略 `--label`、`--socket-path` 时使用和网页相同的默认值。参数中的 IP、账号和路径均为示例。输出的批准 ID 用于撤销。

```sh
codex-rc approve-target --user alice --label lab --address 192.0.2.10 --port 22 \
  --linux-user coder --socket-path /srv/codex/app-server-control/app-server-control.sock \
  --host-key-file ./verified-host-ed25519.pub
codex-rc revoke-target APPROVAL_ID
```

所有者在「连接管理」中刷新登记状态，选择已核准的环境。SSH 绑定按工作区和 Web 所有者隔离。另一个用户要访问同一目标，仍须自行登记并完成 SSH 认证。启用严格 Socket 归属时，只允许清单中指定的所有者。部署者应同时核实路径别名、主机身份和转发地址。环境接口见 [v2 OpenAPI](api-v2.json)，传输和凭证库细节见 [M2 验证](central-m2-transport.md) 和 [M3 实现记录](central-m3-foundation.md)。

在「连接管理」中核实 SSH 用户、地址和主机指纹。使用专用密钥时，先在网页生成公钥并授权给目标账号。验证时依次检查固定主机身份、SSH 认证、控制 Socket、App Server 初始化和当前账号目录。更换密钥时，先将候选公钥安装到目标账号，验证全部成功后才会替换原凭据。请妥善备份数据库、`session-key` 和 `vault-key`。

成功登录或建立已认证设备的工作台 WSS 时，服务会尝试恢复当前所有者已验证并已加密保存凭据的离线目标。普通 GET 和轮询不会触发 SSH 连接。手动断开在重新登录和服务重启后仍然有效，只有用户明确重连并验证成功后才解除。详见[用户功能手册](user-guide.md)。

工作台优先展示已验证的活跃会话，再分页加载当前账号的历史目录。预览、搜索和连接恢复不会唤醒未加载的会话。选择「恢复」后才调用原生恢复接口。正在执行时，补充消息须核对当前轮次及实际待处理请求。发送后结果未知时，先核对原操作记录，不自动重放消息、审批或答案。

早期功能范围及模拟验收记录见 [M5 功能迁移矩阵](central-feature-matrix.md)。

工作台默认显示全部设备的会话，可按设备或状态筛选，支持按输入时间、消息时间、标题、目录名称或[手动顺序](user-guide.md#session-order)排列。置顶会话在前，各分区内有交互提醒的会话优先。拖动排序可跨同一 RC 账号有权使用的 SSH 目标。批量管理仍按单一目标核对。额度按环境缓存，聊天中的状态信息可以折叠。窄屏显示紧凑侧栏及独立聊天区域。

## 开发与运行

完整安装与 Linux / Windows 接入步骤参见 [快速开始](getting-started.md)。本机使用 [SSH 身份核验](central-local-target.md)。旧配置中如有 `self_ssh_owner_user_id` 或 `CODEX_RC_SELF_SSH_OWNER_USER_ID`，请先审查共享 SSH 账号的访问范围并移除旧项，新版会拒绝启动以提示处理。升级前备份配置并移除旧 `local_enabled`、`local_owner_user_id`、`local_socket`、`local_session_db`、`local_thread_allowlist` 及相应环境变量；这些设置将被拒绝。历史本机目标记录留在数据库，仅作回退及审计，不再列出或允许连接，不自动转换成 SSH 授权。

## TOML 启动配置

```bash
codex-rc -c /private/central.toml --check
codex-rc -c /private/central.toml
```

- 完整配置见 [examples/central.toml](../examples/central.toml)，默认 HTTPS 端口为 6202。启动和维护命令均不接受模式参数。新配置不设置模式。已有环境中的 `CODEX_RC_MODE=central` 和 TOML 中的 `mode = "central"` 只作校验，其他值会被拒绝。
- 单文件服务启动或执行 `--check`、`--probe-service` 时，省略 `-c` 会查找状态目录中的 `central.toml`。源码入口和维护子命令不会自动读取此文件。需要沿用同一配置时，请对支持 `-c` 的命令显式指定配置文件。
- 显式环境变量优先于 TOML，后者优先于默认值；未知字段与旧模式拒绝启动。相对路径基于 TOML 所在目录。
- 启动、`--check`、`doctor`、`monitor`、源码 `init-admin`、备份与恢复对账可以显式指定 `--data-dir`。若同时提供 `CODEX_RC_CENTRAL_DIR` 或 TOML 的 `config_dir`，它们必须指向同一目录。`verify-backup` 和 `stage-restore` 通过 `--backup-dir` 读取已有快照，`stage-restore` 通过 `--restore-dir` 指定新副本位置。
- TOML 不包含明文密码、令牌或私钥内容。首次初始化使用相应的 `CODEX_RC_CENTRAL_DIR`。
- `--check` 检查配置与 TLS，不连接目标或启动服务。已有部署继续使用原端口和私有配置，更新与回退时核对程序及数据库版本。

### Web 入口与探测

工作台入口为 `/`，登录页为 `/login`。启用公开注册后可使用 `/?register=1`。旧书签 `/central/` 和 `/central/login` 仍可打开。点击系统通知时，浏览器会优先复用已打开的工作台窗口，包括从旧书签进入的窗口。

- `GET /api/v2/deployment` 只返回 `apiVersion`（值为 `2`）、`messageLimits` 和 `sshTerminal`。按实际能力字段启用功能。
- `GET /api/v2/health/live` 返回 `{"status":"ok"}`。`GET /api/v2/health/ready` 就绪时返回 HTTP 200 和 `{"status":"ready"}`，未就绪时返回 HTTP 503 和 `{"status":"unavailable"}`。
- `GET /api/v2/diagnostics` 需要有效登录。部署、健康和诊断响应均不提供 `mode`，请同步更新自定义探针。

如果浏览器刚加载旧版页面、尚未完成启动检查时服务切换到新版，旧页面仍会检查 `mode`，可能反复提示「无法识别部署或 API 版本不兼容」。确认新版服务就绪后，刷新该页面以加载新版前端。已经进入工作台的页面无需为此刷新。

### 静态指纹保留（发布前）

单文件发布器从当前可执行文件导出公共资源，把上一版原有的指纹资源合入新包。若上一版带有 `portable-release.json`，构建时会校验其版本和摘要，排除从更早版本继承的文件。连续跨越两次及以上更新的旧页面可能需要保存草稿后刷新。

独立构建时可用以下命令处理两个 `dist` 目录，默认仅预览。命令直接检查旧目录的全部指纹资源，不按版本筛选。请分别指定已核对的旧资源目录和独立候选目录。

```bash
node frontend/scripts/retain-assets.mjs "$PREVIOUS_DIST" "$CANDIDATE_DIST"
node frontend/scripts/retain-assets.mjs "$PREVIOUS_DIST" "$CANDIDATE_DIST" --apply
```

工具只复制公共 Vite 指纹文件，跳过旧 HTML、boot.js、Service Worker、API 内容及私有文件。同名文件内容不一致时拒绝发布。旧 gzip/Brotli 文件仅在解码结果与原始文件完全一致时保留。候选构建的 `frontend/.static-asset-retention.json` 位于公开目录之外，记录原始构建和保留资源的名称、SHA256 及逻辑字节。重复执行时会验证现有记录。`--apply` 仅增加经过核对的文件，不改写原版或现有候选资源，也不删除历史发布。实际回收须独立验证旧页面、Service Worker 的使用情况和回退需求并获得授权。回退至旧版后浏览器必要时刷新。

## 消息和文件大小

可在 [消息限制配置](../examples/central.toml)中调低 `max_message_chars`、`max_image_count`、`max_image_source_bytes`、`max_file_count`、`max_text_file_bytes` 和 `max_project_file_bytes`。网页启动时从 `GET /api/v2/deployment` 读取 `messageLimits`，无需额外请求。内联消息接口只接受压缩后的图片，单张解码后文件不超过 1,000,000 字节，消息请求体最多 18 MiB。使用反向代理时请核对该路由和工程文件上传路由的请求体上限、超时与流式转发设置。详见[附件说明](user-guide.md#message-attachments)。
