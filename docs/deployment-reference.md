# 部署与运维参考

[项目首页](../README.md) · [快速开始](getting-started.md) · [运维手册](central-m7-operations.md)

本页保留详细配置、迁移与回退参考，包括历史开发部署和旧版兼容方式。新装服务请优先按快速开始操作；历史端口、维护时间和服务名不是新部署的强制设置。涉及真实服务、数据库和公网映射的操作必须先核验授权、备份及回退方案。

## 开发验证端口

默认 Linux 开发验证监听地址为 local `127.0.0.1:6201`、central `127.0.0.1:6202`。FRP 公网映射分别使用 `6201`、`6202`；端口冲突时应明确报错，不自动切换端口。

local 模式的受认证 TCP 部署可显式设置 `CODEX_RC_LAN_HOST=<本机可信局域网IPv4>`：同一个服务同时监听 `127.0.0.1:6201`（供 FRP 使用）和指定的局域网地址（访问 `https://<局域网IPv4>:6201`），不监听其他网卡或通配地址。只接受 RFC1918 私有 IPv4；局域网 HTTPS 来源自动精确加入白名单，既有公网来源和鉴权规则保持不变。必须使用包含该 IP SAN 的证书；任一监听失败均停止启动，不默默降级。SSH-only 私有 Unix 通道不启用此选项；central 使用独立端口配置相同的 HTTPS 双监听机制。

旧双端口开发验证可使用共享 FRPC 用户服务 `frpc.service`。例如在 `~/.config/frp/conf.d/` 中添加 `codex-rc.toml`：

```toml
[[proxies]]
name = "codex-rc-6201"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6201
remotePort = 6201
```

central 对应独立的 `codex-rc-central.toml` 子配置：

```toml
[[proxies]]
name = "codex-rc-central-6202"
type = "tcp"
localIP = "127.0.0.1"
localPort = 6202
remotePort = 6202
```

2026-12-02 已完成 6201 临时 HTTP 探针验证，随后使用真正的 HTTPS Web 服务替换探针。开发机 FRPC 断线后恢复注册，公网 HTTPS 健康检查、登录和指定测试会话查询均通过。

实际会话页面与控制接口必须启用认证，并通过可信私网或 HTTPS 访问。FRP 传输层 TLS 不等于浏览器端 HTTPS，不允许通过未加密的公网 HTTP 传输 Codex 会话和交互数据。

需要在隔离环境验证自定义端口时，在相应的私有 TOML 中设置 `port`，并更新精确的 HTTPS `origins`。FRPC 的 `localIP` 使用回环地址，`localPort` 指向该 HTTPS 监听，`remotePort` 与外部访问入口对应。局域网继续使用 `lan_host`，证书覆盖实际 LAN 和公网主机名或 IP。原部署迁移时沿用相应的 `config_dir` 和账号数据，浏览器偏好按 Origin 隔离。

使用独立配置文件时，可在项目检出目录之外保存 `.frpc.toml`，由 `auth.tokenSource.file.path` 引用私有 token 文件。使用支持文件 token 的 FRPC（v0.64.0 或更新版本），先运行 `frpc verify -c <私有配置路径>`，再通过现有用户服务加载。确认两种应用通过新端口提供受认证的 HTTPS 后验证 FRP 映射。 [FRP 文件认证说明](https://gofrp.org/en/docs/features/common/authentication/)

### 旧 combined 部署与回退

旧 combined 模式可在同一个 HTTPS 入口提供两种工作台。以下命令用于兼容与回退。升级到统一工作台时采用 [Central 本机运行环境迁移流程](central-local-target.md)。

点击退出后，工作台立即清除当前视图。连接中断时显示“退出结果未确认”；恢复连接后会核对原设备。服务端已处理退出时回到登录页，原设备仍登录时可手动重试。若其他标签页已登录另一个设备，则提示身份已切换，需手动选择继续。v1/v2 退出接口均支持可选请求头 `X-RC-Device` 绑定原设备，后台在投递时复核该身份。

以两个独立的私有 TOML 启动共享入口。两个配置使用相同的端口、可信 LAN 监听、HTTPS Origin、TLS 证书和密钥以及 HSTS 设置。各自的配置目录沿用各模式的账号和数据。共享端口上的 Local 使用 Web 账号或访问口令。SSH 私有通道仍可独立运行。

```sh
codex-rc serve --mode combined --config local.toml --central-config central.toml --check
codex-rc serve --mode combined --config local.toml --central-config central.toml
```

需要共享登录时，为以上命令添加 `--local-owner-user-id "$central_account_id"`。使用拟授权账号的 `/api/v2/auth/session` 响应中的 `user.id`，并在服务启动配置中固定该 ID。Local 的账号管理权限只授予该 ID 对应的 Central 浏览器会话，仍遵守 Local 的会话允许列表与操作策略。Central 中的改密、退出和设备撤销会同步限制共享 Local 访问。未配置该参数的共享入口仍使用各自的登录。

systemd 用户服务可将第二条命令用作启动入口。将同一份配置和数据库用于共享部署之前，先停止使用它的旧单模式 RC 服务。FRPC 将一条 TCP 映射指向共享 HTTPS 入口的回环端口。Central 的工作台和浏览器通知使用 `/central/`，Local 链接为 `/?mode=local`。从旧 Central 端口迁移后，如需浏览器推送，在新入口重新开启。当前发布、回退点及隔离候选构建见[阶段验证](frontend-unification-progress.md)。

### 管理共享入口的发布

新装共享入口可使用独立的 systemd 用户单元 `codex-rc-combined.service`。先按两种模式的步骤初始化私有配置、Web 账号和 TLS。在 `$XDG_CONFIG_HOME/codex-rc/combined.toml`（默认 `~/.config/codex-rc/combined.toml`）引用两个配置文件，设置为当前用户所有、权限 `0600`。相对路径基于这个文件的目录。用已核实的账号 UUID 替换示例最后一行的占位值；分开登录的部署可以省略这一行。

```toml
local = "shared-local.toml"
central = "shared-central.toml"
local_owner_user_id = "<已核实的 Central 账号 UUID>"
```

```sh
codex-rc install --mode combined
codex-rc start --mode combined
codex-rc doctor --mode combined
codex-rc update --mode combined
codex-rc rollback --mode combined
```

更新前按两个配置中的数据目录分别备份。运行中的共享入口切换发布后检查 Local 与 Central 两个 readiness；失败时恢复之前的发布和回退指针，再检查服务。Local readiness 依赖已配置的 Codex Socket 可用。诊断只读检查绑定、TLS、Central 数据库、凭据库密钥和两个 HTTP 探针。

已有自定义 combined 单元的首次升级沿用原单元及显式双配置启动参数。先确认所有使用这两份私有状态的旧 RC 实例和监听地址，构建候选并备份，再由原单元串行停止旧 RC、启动候选。不同端口上的旧版本可能仍在使用同一目录，升级前也需完成交接。升级后的三种启动模式在建库与操作恢复之前持有状态目录锁，HTTPS 先占用所有配置端口。隔离演练可运行 `scripts/verify-dual-mode.py --local-release . --central-release . --combined`，需使用已构建的工作树及项目 Python 环境。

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
# combined 部署中，可声明与该环境对应的真实本机控制 Socket 路径。
# local_socket = "/fixture/local/control.sock"
```

同一主机可列出多个 Linux 用户的私有 Socket。每个主机和路径只能对应一份归属。已核准绑定可得到 `confirmed`、`conflict` 或 `unverified`；申请的地址、路径和所有者即使与清单吻合，仍保留待核准状态。命令在同一个 SQLite 只读快照中检查数据，无需 SSH 连接。

**在已授权的部署上启用严格归属。** 核对盘点结果并备份后，在使用该私有库的 RC 服务停止期间，运行 `codex-rc activate-socket-owners --inventory owners.toml --known-hosts ssh_known_hosts`。命令将已核验主机与归属清单写入该 Central 库。CLI 和 Web 共用同一策略。现有冲突绑定会被撤销；未能匹配的旧绑定保留待核验，待批准申请保留。使用新版清单再次执行可更新策略。同一已核验环境的别名共享一份有效绑定，所有者再次使用原有环境即可。启用后 combined 还会在启动时检查 `local_socket`、当前 Linux 用户和固定的 Local 所有者 UUID。

启用严格归属后，目录会保留原所有者可见的待核验环境标签，并将其标记为不可管理。账户或连接变化会使旧目录游标失效。通知投递前复核授权、订阅设备及连接代次，较早连接的离线通知在新连接开始后失效。

Socket 策略需要部署者显式启用。v12 引入策略和认领表，v13 增加 Central 操作日志的账户作用域、发起设备和连接代次。v14 把操作状态和审计写入同一事务，保存两个入口对同一原生待办的提交凭据。v15 为审计分配递增序号及事件 ID。v16 引入 SSH 凭据主密钥版本和 Web 会话摘要密钥清单。此版本启动时将 v11–v15 库事务升级至 v16，保留已有申请、策略和操作记录。上线前请先制作一致快照并演练恢复。回退构建必须能读取实际库版本，恢复较早快照前须核对新增撤权和未决操作。

Central 的操作历史按 Web 所有者、环境和 Codex 账户展示。同一 Codex 账户可在重连或更换已登录设备后查看记录。缺少稳定账户标识时仅展示当前连接的记录。旧库里的未知操作仍会阻止重复发送，原 Web 所有者可凭原操作 ID 在目标内核对状态。

在已核验 Local 与 Central 指向同一 Socket 的组合部署中，两个入口在发送审批或问题答案之前共同认领原生项目。首次提交和断线后的未知结果均可按原操作 ID 核对。历史终端请求缺少可跨连接识别的项目 ID 时，需在原终端处理。独立运行的 Local 仍只使用本机数据库。

**开户。** 平台管理员可在「用户管理」选择普通用户或平台管理员，通过指定或随机初始密码创建账号。初始密码开户必须先改密。定向邀请的单次注册链接支持 5 分钟至 30 天的有效期（默认 24 小时，网页提供常用预设），展示服务端实际截止时间，可复制或分享。指定用户名的邀请预留该名称；留空生成独立的单次邀请，受邀者自行选取尚未使用且未被其他邀请预留的用户名。邀请和公开注册仅创建普通账号，由收件人自行设密，不能通过注册链接取得管理员角色。部署者可在 Central TOML 设置 `public_registration = true` 开放公开注册；默认关闭。启用后登录页提供「注册账号」链接，也可直接访问 `/central/?register=1`，不需要邀请码或管理员审批。自助注册成功后保存一次性恢复码。所有新账号具有个人空工作区，平台管理员也不隐含他人环境或会话访问权。

**密码与找回。** 登录后，从「用户资料 → 修改密码」修改密码，或在「用户资料 → 找回设置」选择仅恢复码、仅辅助问题或两项同时验证。辅助问题需设置至少 20 个字符的私密短语。管理员账号的自助找回必须包含恢复码。忘记密码时，从登录页「忘记密码」选用先前设置的方式，自行设置新密码。成功后旧的自助找回凭据失效，可重新登录设置。管理员可以为已启用的普通账号或管理员账号设置临时密码并强制下次登录改密（管理员重设须保留另一名已完成设密的启用管理员），也可为普通账号签发 15 分钟有效的恢复码，让对方在登录页「忘记密码 → 使用管理员恢复码」中自行设密。邀请通过注册邀请链接进入，不在登录首页提供手动邀请凭据入口。重设密码会撤销该账号旧浏览器登录、关联推送与旧找回凭据。定向邀请和管理员恢复码可在管理面板撤销。常规密码登录会在验证成功后升级较旧的 Argon2id 哈希。

Central v20 新增自助找回凭据存储。恢复码以带密钥摘要保存，辅助问题答案使用 Argon2id，查询设置只返回方式及问题选项。备份恢复到新目录时清除所有待使用的开户及找回凭据。部署升级前制作并校验现有数据库备份，旧构建回退时使用同版本的数据库恢复点。

Central TOML 的 `initial_password_policy = "random"` 要求管理员开户时由服务端生成随机初始密码，仍可签发定向邀请；默认值为 `"manual"`。首次初始化管理员时，可在交互终端设置环境变量 `CODEX_RC_INITIAL_PASSWORD_POLICY=random` 后运行 `init-central`，随机密码仅在该终端显示一次。生成的初始密码须在首次登录后更换。`remember_days` 为 0–30，默认 30，设为 0 时新登录只使用会话 Cookie，服务端有效期最长八小时。以上设置同时适用于 combined 的 Central 身份。

**暂停、离职和管理员交接。** 用户列表的「操作」下拉菜单集中提供禁用/启用、删除账号、签发恢复码和重设临时密码。普通用户及管理员均支持禁用、删除和重设临时密码，管理员敏感操作须确保另一名已完成密码设置的启用管理员。禁用撤销账号现有设备并断开该用户的 RC 连接，仍可重新启用。删除账号采用既有不可逆离职关闭流程（保留账号墓碑和审计，不物理删除原始 Codex 会话），需确认用户名；直接绑定的本机账号须先由部署者调整配置。操作在一个事务内关闭账号、撤销绑定及目标权限、移除未完成的登记和已保存的 SSH 凭据，将在途会话操作标为待核对。重试可继续清理该用户的连接。新的接手人须在自己的工作区用新凭据重新登记；原操作记录保留在原工作区。Codex 会话继续由原 Daemon 执行。

在线角色调整：平台管理员可在用户管理将已启用、已完成密码设置的普通账号提升为管理员，或将管理员降为普通用户；必须保留至少一名已完成密码设置的启用管理员。直接绑定的本机管理员须先由部署者调整配置。操作需近期身份确认，在事务内记录审计、撤销受影响账号的登录设备及签发/接收的旧凭据、清除找回设置，随后断开该账号的 RC 连接。重新登录后按新角色工作，不改工作区、SSH 绑定或原生 Codex 会话。

离线平台管理员交接由部署者在 Central 数据目录所属 Linux 账号下进行。先备份，停止使用该库的 RC 服务，执行 `scripts/codex-rc transfer-platform-admin --from-user 原管理员 --to-user 接任用户`，再启动 RC。接任者须已设置自己的密码，双方设备会失效，工作区授权保持原归属。仅有一个管理员且无法登录时，可在独立交互终端执行 `scripts/codex-rc recover-platform-admin --new-user 新管理员`；使用一次性显示的初始密码登录并改密。应急账号有自己的空工作区。两个命令均支持通过 `CODEX_RC_CENTRAL_DIR` 指向已确认的私有数据目录，并要求实例锁。

**组合部署备份与恢复。** 已配置 combined 服务可运行 `scripts/codex-rc backup --mode combined`。程序短暂同时保留两个 RC 库的写锁，检查在途操作后取得同一时间点的双库快照，释放写锁后整包加密、校验并发布一个 `.rcb` 文件。在途提交或等待原生确认时备份会停止，可在核对后重试。归档含两库、运行所需的私有凭据材料、TLS 和配置引用。实际 Codex 历史及会话文件由原运行环境管理。用 `--backup-dir` 指定私有归档目录，`--recovery-key` 指定存放在该目录以外的独立恢复密钥。默认恢复密钥为 Central 私有目录下的 `combined-recovery.key`，异地保存时应与归档分别保管。

在部署账号的私有目录中执行下列操作。离机核验及暂存只需要归档和对应密钥。传入 `--compare-current` 时另会只读比对当前部署的撤权、未知操作及双入口提交记录。发现差异后须先对账，暂存不会覆盖它们。新目录保留原目标、所有者、提示词及未知操作，对原设备和浏览器会话执行撤销。配置引用保存在 `references/`，恢复后须核对目标归属、主机公钥、TLS、地址和恢复点以来的变更，再由部署者启用。已有 Central 私有目录快照仍用原 `--mode central` 命令恢复。

```bash
scripts/codex-rc verify-backup --mode combined --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY"
scripts/codex-rc stage-restore --mode combined --backup-dir "$ARCHIVE" --recovery-key "$RECOVERY_KEY" --restore-dir "$NEW_PRIVATE_DIR"
```

Central 和 combined 新暂存副本均处于隔离状态。先核对原授权来源，combined 使用部署者受信的最新组合配置；独立 Central 使用 `CODEX_RC_CENTRAL_DIR` 指定最新权威库（v18 或更高）。缺少该来源时，仅可查看副本的隔离状态。使用以下命令预览并逐项处理冲突。

```sh
scripts/codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --inspect
scripts/codex-rc reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --current-profile "$TRUSTED_COMBINED_TOML"
```

在已授权的切换窗口内停止原 RC 和使用暂存库的 RC，保持权威库静止，复核配置后为第二条命令加上 `--apply`。独立 Central 省略 `--current-profile`。工具收回快照后撤销的目标和授权，保留账号离职状态及旧设备撤销。账号角色或密码、Socket 所有权策略、关键密钥版本或操作结果存在未解差异时，会返回脱敏的冲突类别并保持隔离。应从受信来源补齐最新备份或解决冲突后重试。成功对账只解除该副本的启动限制，服务切换仍由部署者执行。切换前若原服务重新开放过写入，须再次对账。


报告给出快照时间、快照距今秒数、校验或暂存秒数。停机恢复时间还包括部署者对账和启用时间。可恢复的数据截至快照时刻，备份间隔与异地复制延迟需按业务可接受丢失窗口确定。

**密钥轮换。** 部署账号运行 `scripts/codex-rc key-status --database /private/central/central.sqlite3` 可只读查看主密钥版本、待迁移条数、旧密钥解密期限和 Web 会话密钥版本。以下操作只应针对已备份的目标实例，在授权维护窗口停止使用该库的 RC 服务后执行。

| 用途 | 操作与影响 |
| --- | --- |
| 目标 SSH 专用密钥 | Web 中准备候选公钥，在核准目标上安装并通过已固定的主机身份验证后晋升。已有目标及 Linux 账号的归属保持原样。 |
| SSH 凭据库主密钥 | `scripts/codex-rc rotate-vault --database /private/central/central.sqlite3 --from-version 1 --batch-size 100`。核验原绑定后分批重加密当前私钥、候选私钥与保存的目标口令，每批分别提交。用 `--one-batch` 可停在批次边界。重复原命令续做，完成后重复调用只报告已完成。中断期间暂停凭据库及其备份。旧版密钥仅在清单标记的 24 小时窗口内用于尚未转换的行，已核验的部署者可用 `--renew-window` 延长。最后一批持久化后切换私有密钥文件。恢复先前备份时使用该备份封装的对应版本密钥。 |
| Web 会话摘要密钥 | `scripts/codex-rc rotate-web-sessions --database /private/central/central.sqlite3 --from-version 1`。在单事务中登记新密钥、撤销全部 Central 设备与会话、移除关联 Central 推送订阅并记录审计。共享登录需要重新认证、设备重新订阅。操作、Web 账户、环境、偏好和推送公钥保留。新的摘要密钥由部署根密钥认证加密，原 `session-key` 仍参与持久数据保护，应连同备份妥善保管。部署根密钥泄露时须另行处置所有受保护数据及备份。 |
| 备份恢复密钥 | `backup-key` 用于解开备份的密钥封装。异地副本与其恢复密钥分开保管，退役旧恢复密钥前先核对所有仍在保留期的备份并演练恢复。 |

**Local 后台推送资料。** 已启用推送的新安装在私有状态目录创建独立的 `local-push.key`。VAPID 私钥与每台设备的订阅、静音设置分别使用带认证的加密保存。恢复到新目录时应同时恢复该库和原推送密钥。

旧安装已保存过推送订阅时，先备份私有目录，在维护窗口停止使用此库的 RC 实例，执行 `scripts/codex-rc migrate-local-push --database /private/state/remember-sessions.sqlite3`。命令获取实例锁，在库旁的 `push-migration-snapshots` 私有目录保存迁移前快照，核验 VAPID 与各设备订阅，再事务迁移。重复运行可复核密文并完成 WAL 截断。密钥缺失、内容损坏或部分迁移时先保全原件并从已核验备份恢复；应用的其余功能仍可用。原快照、旧备份及文件系统快照可能保留明文，仅由部署者在私有存储中按恢复期限保管，恢复演练完成后按既定留存策略清理。加密库回退须使用可读该格式的构建。该命令仅操作 RC 自身数据。

**审计导出。** 部署账号可用 `scripts/codex-rc export-audit --mode central --database "$CODEX_RC_CENTRAL_DIR/central.sqlite3" --after 0 --limit 100` 读取一个事件页。Local 使用 `--mode local` 和自己的 `remember-sessions.sqlite3` 路径。命令以只读方式打开当前 Linux 用户的私有目录和库。Web 用户和平台管理员的会话权限不提供此导出权限。主体、设备和对象仅导出库内稳定的脱敏标识。

消费端按 `stream` 和 `eventId` 去重，保存 `nextAfter` 及最后一个事件 ID。下次传入 `--stream`、`--after`、`--last-event` 校验检查点。出现 `retentionGap` 表示部分事件已超出保留范围，检查点冲突时需核对恢复点。每页的 `diagnostics` 列出审计容量、未核对数量和操作记录容量告警。Local 和 Central 均可在各自 TOML 中设置 `audit_retention_days`（默认 30）和 `audit_capacity`（默认 10000）。审计清理只作用于事件表，未知操作与跨模式的发送认领继续保留。Central 的操作记录面板支持按原操作 ID 核对。

## 中心模式（开发预览）

个人工作区、手动添加 SSH 环境、连接验证与会话隔离的目标规格见[账户与运行环境设计](central-account-environments.md)。

中心模式必须显式指定 `--mode central` 或使用包含 `mode = "central"` 的 TOML 配置文件；无参数旧入口仍是 local。配置文件、`CODEX_RC_MODE` 与命令行模式冲突时拒绝启动。中心模式使用当前非 root 服务账户的独立私有目录（默认 `~/.config/codex-rc/central`，可通过 `CODEX_RC_CENTRAL_DIR` 指定），从本机以交互方式初始化首个管理员：

```bash
scripts/codex-rc init-central
```

首次初始化默认用户名和初始密码均为 `admin`（交互提示直接回车），也可以指定自定义用户名和至少 12 字符的初始密码。中心会话摘要密钥与 local 口令独立。使用受信任 HTTPS 证书及私有密钥文件（`CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY`，缺省为中心目录中的 `tls.crt`、`tls.key`），配置 `CODEX_RC_ORIGINS` 后，可在独立部署环境运行 `PYTHONPATH=backend .venv/bin/python -m codex_rc --mode central`。中心模式不接受 local 的 `CODEX_RC_AUTH_MODE` 配置，不自动导入旧登录设备或原生 Codex 数据。默认监听 `127.0.0.1:6202`，与 local 6201 并行；也可通过 `CODEX_RC_PORT` 显式指定端口，使用 `CODEX_RC_CENTRAL_DIR` 指定专属配置目录。设置 `CODEX_RC_LAN_HOST` 为明确的私有 IPv4 地址可在相同 HTTPS 端口提供局域网访问，同时保留回环监听。TLS 证书必须包含该 IP 的 SAN；FRP 可独立映射中心回环，公网入口需配置对应 HTTPS Origin。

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
scripts/codex-rc approve-target --user alice --label lab --address 192.0.2.10 --port 22 \
  --linux-user coder --socket-path /srv/codex/app-server-control/app-server-control.sock \
  --host-key-file ./verified-host-ed25519.pub
scripts/codex-rc revoke-target APPROVAL_ID
```

所有者刷新登记状态后点击“添加已核准环境”。已有精确匹配的登记会直接加入本人的环境列表。一个实际 Codex 控制 Socket 只分配给一名 RC 用户；部署者须核对路径别名和转发地址。同一地址或同一主机公钥下的相同 Socket 路径发生冲突时，数据库拒绝再次分配。旧 v3 库中的冲突绑定在升级后停用，需重新核实归属。环境接口见 [v2 OpenAPI](api-v2.json)，传输和凭证库细节见 [M2 验证](central-m2-transport.md) 和 [M3 实现记录](central-m3-foundation.md)。

打开已登记环境的“管理连接”，核对 SSH 用户、地址和主机指纹，使用临时密码、临时私钥或环境专用密钥验证。专用密钥需要部署者先运行 `scripts/codex-rc init-vault`，再由用户在网页生成公钥并授权给目标 Linux 账号。请备份私有中心目录中的数据库、`session-key` 和 `vault-key`。验证依次完成固定主机身份检查、SSH 认证、控制 Socket 握手、App Server 初始化和当前账号目录查询。空目录也会显示“已连接”。更换密钥时，在离线环境中生成候选公钥并在目标机授权，点击“验证新密钥”。SSH、Socket 和目录查询全部成功后才替换中心活动凭证。验证失败可以继续使用旧密钥；成功后可在目标机移除旧公钥。页面可以取消验证、断开和移除本人的环境，重启中心服务后需要再次点击连接。管理动作需要近期身份确认，登录超过 15 分钟时可在工作台输入 RC 账号密码确认，已选的 30 天登录到期时间保持原定日期。

连接成功后打开工作台的“会话”，可以查看全部在线环境或选择一台设备，按标题搜索、查看待处理状态或切换到已归档记录。每条会话保留环境名和原始 ID。聊天默认读取最近一页文字，点“较早消息”向前翻页，点“查看本轮执行记录”按需读取工具记录。状态栏按目标读取模型和额度，额度在目标内缓存 30 秒。归档列表、搜索、消息和执行记录的游标分别绑定到用户、环境和连接代次。中心进程重启后需重新验证 SSH 环境。浏览器 WebSocket 短暂断线时保留待恢复的环境/会话标识，重新验权和读取目录后恢复原会话及已读取范围内的阅读位置；加载过更多会话或历史后仍继续刷新。独立环境读取错误只影响对应环境。中心模式支持在选定环境中复制原始会话 ID，并显式点击“接入会话”或“恢复原会话”。验证当前账号目录和目标连接后，使用现有会话发送纯文本、补充指令和中断当前任务，支持常用提示词点击直接发送。操作 ID、目标和会话范围持久保存。断线或后台重启时未确认的操作显示为结果未知，需在原终端人工核对后解除阻塞；不会自动重新发送。中心模式已支持人工审批与结构化问答：列表待处理快捷按钮打开实际请求且不切换当前聊天，已加载会话自动订阅；未订阅成功的会话需手动接入，未加载历史需手动恢复后才可操作。已接入会话的新请求默认自动弹窗，可在“交互设置”切到会话内处理；弹窗初始聚焦已经选中的允许本次按钮（无可安全预选的操作时保持中性焦点），打开或持续按住 Enter 不会触发审批；主动按回车或点击后才提交，原生 resolved 事件确认后关闭。中心模式支持显式选择已连接环境及已核验的工作目录新建空白会话、重命名、归档、恢复归档和永久删除确认；操作日志按环境与会话隔离，重放相同操作 ID 不会重复执行，未知结果须人工核对。创建只使用当前账号的已知目录和远端 fs/getMetadata 核验，不执行任意 Shell，不自动开启 turn。新建的未物化会话立即合入当前环境目录；归档/删除检查活动状态、待交互及派生会话。真实归档/删除未测试。已接入会话支持模型/推理强度/Fast 和官方命名权限模式设置；权限模式只影响后续轮次且不绕过待处理审批。队列按环境、连接代次和会话的原生快照核验，写入前重查变化。详情按需读取目标、派生会话及任务目标，状态区显示目标独立额度（30 秒缓存）、模型、权限和上下文估算。图片按目标/连接/会话保存内存草稿，仅允许最多两张不超过 1 MB 的 PNG/JPEG/WebP，服务端重新编码并核验原生模型图像能力，不接受 URL 或路径；仅消息接口允许已认证的大请求体。中心新增显式扫描、按目标的历史内容搜索/原文预览及账号/用量只读 API。未验证能力不伪造。中心共享偏好按 Web 用户、环境及已核验 Codex 账户独立保存，支持置顶、多标签、已读和单环境拖动排序；使用 CAS，不覆盖其他设备的新修改。批量管理限所选单一环境及当前筛选，最多 20 项，逐项确认并在结果未知时跳过剩余项；操作查询支持离线授权环境、状态筛选、分页及显式人工核对。中心 Web Push 默认关闭，只有配置 `CODEX_RC_CENTRAL_PUSH_CONTACT` 且设备主动订阅后才发送通用状态；静音规则包含目标和账户，订阅/VAPID 密文保存在私有数据库，撤销设备或目标权限清理记录。

双模式当前功能、模拟验收及真实环境待验收边界详见 [M5 功能迁移矩阵](central-feature-matrix.md)。

中心工作台默认平铺会话，也可按完整工作目录和环境分组，通过下拉菜单按最近/最早输入、最近/最早消息、标题升降序、目录名称或手动排序。所有设备列表支持同一授权环境内的手动排序，跨环境排序位置保留自动顺序。待处理会话始终优先；同一环境连接代次内的草稿在临时断线后恢复。额度按环境缓存并节流至 30 秒，聊天中的状态信息可以折叠。窄屏显示紧凑侧栏及独立聊天区域。批量管理仅作用于明确选择的单一环境，支持归档、删除及标签、置顶、已读等偏好操作。

## 开发与运行

需要 Python 3.11+、Node.js 20.19+/22.12+ 和现有 Codex CLI 共享后台。安装依赖并构建前端：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

初始化独立私有配置（不会覆盖已有证书或签名密钥），再设置 local 的 Web 用户名和密码：

```bash
.venv/bin/python scripts/init-dev-config.py --public-host <浏览器访问的IP或域名>
scripts/codex-rc set-local-account
```

`set-local-account` 默认用户名和初始密码均为 `admin`。首次登录后必须设置至少 12 字符、不同于原密码及用户名的新密码，才可进入工作台。常规密码修改入口在“设备 → 修改密码”。local 与 central 均在修改成功后撤销此前全部浏览器登录，并重新签发当前浏览器凭证。密码以带随机盐的不可逆 Argon2id 哈希保存，不保存明文。默认凭据只可从实际直连的可信 LAN HTTPS 监听地址首次设置，纯回环且无外部 Origin 的部署可从回环设置；FRP 不支持使用默认密码首次登录。请立即完成首次设置，避免在不可信局域网暴露初始账号。

首次初始化时可重复指定 `--public-host`，将公网域名/IP 和局域网 IP 一并纳入证书 SAN；已有证书不会被覆盖。对已有部署启用局域网时，应使用原信任链签发包含所有访问地址的新证书，或明确向客户端分发新信任证书；通过 `CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY` 选择新文件。

内部随机会话签名密钥保存在 `~/.config/codex-rc/access-token`，用户账号及 Argon2id 密码哈希保存在私有 `local-account.json` 中。开发证书为同目录下的 `tls.crt`。请通过可信渠道获取并验证证书指纹或将证书导入受信任的客户端；正式部署应换成经过可信 CA 验证的证书。**开发证书为自签名，不应无条件忽略浏览器证书警告。**

启动开发服务（将 `PUBLIC_HOST` 和 `TEST_THREAD` 替换为相应值）：

```bash
export CODEX_RC_ORIGINS="https://127.0.0.1:6201,https://localhost:6201,https://${PUBLIC_HOST}:6201"
# 可选：在可信局域网中同时监听本机指定的私有 IPv4。
# export CODEX_RC_LAN_HOST="${LAN_IP}"
export CODEX_RC_THREAD_ALLOWLIST="${TEST_THREAD}"
PYTHONPATH=backend .venv/bin/python -m codex_rc --mode local
```

访问 `https://<浏览器访问的IP或域名>:6201/`，使用 local Web 用户名与密码登录。配置文件存在时自动选择密码认证模式，旧版口令登录与一次性配对在此模式中禁用。登录有效期默认选中“记住登录 30 天”，在同一浏览器、同一 HTTPS 主机使用持久化安全 Cookie（局域网 IP 与公网 IP 各自登录一次）；刷新、关闭浏览器或重启代理不需要重新输入密码（首次密码设置完成后）。主动退出、密码轮换或过期会使凭证失效。浏览器不在 LocalStorage 中保存密码，服务端只在私有 `remember-sessions.sqlite3`（0600）中保存登录凭证摘要和过期时间。

若要管理当前 Linux 用户的所有已加载独立会话，在明确授权后将 `CODEX_RC_THREAD_ALLOWLIST` 设为空。点击“扫描会话”会扫描共享 Daemon 的 `thread/loaded/list`（包含分页）并刷新统一元数据目录。已保存历史会加入主列表但保持未加载状态，绝不因为扫描自动订阅或恢复。子代理和附属线程不作为独立会话加入。测试允许列表仍然有效，扫描接口不能绕过它。代理不启动新的 Codex 后台，也不改变已加载会话的执行配置。

主列表采用原生 Agents Overview 的同类索引查询：`GET /api/v1/threads?kind=catalog` 按官方目录时间分页（每页最多 100 个元数据，初次自动加载两页，更多显式加载），与实时活动快照按 Thread ID 合并；同 ID 的实时状态优先。状态下拉“未加载”（手机“历史”快捷入口）筛选未加载会话。搜索本地已读取目录并补充服务器标题或完整 UUID 查询，工作目录匹配基于已读取目录。每 60 秒或活动会话集合变化时刷新目录，支持按工作目录归组和不分组平铺，保留置顶、标签、输入时间排序以及手动排序。点击未加载行即可通过受账户/授权范围约束的 `thread/list` 成员核验和官方项目分页只读查看最近消息、加载更早历史及按需执行记录，不加入后台活动状态，也不触发恢复。点击“恢复会话”才会通过 `thread/resume` 唤醒原 Thread、进入同一聊天并启用输入；仅恢复不会自动执行 `turn/start`，不指定新模型、工作目录、沙箱或审批策略。已经加载的同一 ID 不重复创建会话。历史卡片、会话管理菜单和聊天顶部均可复制原始 ID。电脑和手机客户端的列表右侧 `···` 展开待办、置顶、隐藏、删除快捷操作；删除需权限及明确确认，不进入聊天即可操作。聊天页右上角的 `···` 打开完整管理菜单，保留复制 ID、复制终端恢复命令、标签、重命名、按状态恢复、归档、永久删除、快捷动作及会话详情等功能；手机使用底部浮窗。恢复命令只复制，不自动执行；central 使用当前授权目标的实际 Socket 路径，请在对应运行环境的终端中执行。终端可使用：

列表时间使用 `ThreadSummary.lastMessageAt`（Unix 秒）。用户消息优先发送开始时间，Codex 回复优先完成时间、生成中使用已知开始时间。历史目录保持元数据查询；只有进入可视范围的未加载/归档会话才串行请求 `/api/v1/threads/{id}/message-time`（归档加 `archived=true`），仅返回时间，后端通过官方降序 item cursor 最多读取 3 页×20 项并忽略工具记录，不唤醒会话。原生协议未提供时间或有界读取无法找到聊天消息时显示 `—`，不以目录排序或工具活动时间冒充。

```bash
codex resume <会话ID>
# 显式接入与 Codex RC 相同的共享后台
codex resume --remote unix:// <会话ID>
```

恢复的是已保存的对话与运行配置，不保证重新启动已被取消的命令、已退出的工具进程或未保存的输入。归档会话不自动恢复；其他账户、未授权会话或由其他执行后台占用的会话不可强行接管。

界面整理（标签、置顶、手动排序及已读标记）在可验证账户作用域及所有者权限下同步至 RC SQLite；旧浏览器偏好首次迁移时过滤未验证的会话 ID。设备主题、列表宽度、工具侧栏展开状态、折叠和状态栏布局独立保存在本机。账号作用域未知或代理受限时保守降级为本地偏好，不覆盖完整账户设置。不会写入 Codex 会话数据。目录折叠和标签只调整界面，不关闭或归档会话。会话列表参考 CLI Agents Overview 的 Directory 模式，按照会话的完整 cwd 自动归组；最近/最早输入排序同时控制目录和目录内会话：目录按各组最新/最早已知输入时间排序，有待交互的目录优先，同时间按目录名及完整路径稳定排序；目录筛选项仍按目录名自然升序。手动切换时间排序或恢复自动排序后，会话列表回到顶部，不改变当前聊天会话。目录标题及筛选项显示完整路径，长目录标题在窄屏换行；缺失目录单独归组，按目录名称排序时置底。移除自定义分组、创建/编辑/删除、移动与批量移动入口，旧分组数据不再影响归组，仅保留旧 API 兼容记录；有权限时，点击搜索按钮左侧「＋」打开新建会话选择器。保留按需展开的会话搜索框及筛选类型和值两个下拉框（状态、工作目录、标签，Central 另有设备），搜索与筛选共享对齐边距；细分割线下方提供批量管理、统一排序下拉菜单和目录折叠按钮，目录显示切换已放入底部三栏。显示方式和所选排序规则保存在本机并在刷新后恢复。目录视图默认按目录名称，平铺默认按最近输入；切换视图时保留非默认排序。删除重复状态标签按钮；一次选择一个筛选类型，切换类型自动清除旧条件，搜索也可匹配工作目录、标题及摘要。活动列表各目录内（或筛选后的平铺列表）优先显示待交互会话，再尊重手动置顶，其他会话默认按最后一次用户输入时间倒序，可切换为最早输入优先，未知时间始终置底，并以 ID 稳定打破同时间并列；默认输入时间排序下，未读和 Codex 输出、任务结束、用量刷新均不改变排序。另可显式选择最近/最早消息（仅使用已有真实消息时间，未知置底，不为排序读取完整历史）、标题升降序、目录名或手动排序；目录视图采用组内最早/最新时间或相应方向的标题作为目录排序依据。全部状态且无搜索时，可拖动会话行（电脑全行、手机头像，或聚焦行后使用上下方向键）在同目录（目录模式）或全列表（不分组模式）、同置顶层级的非待交互会话之间手动排列；Central 的排序按授权设备、连接及置顶层级独立保存，不改变其他设备顺序；手动排序使用共享组织偏好（受限范围降级本机），不会改变待交互优先级或实际工作目录。新发现的会话按输入时间排在手动项之后；点击“恢复自动排序”回到默认规则。行尾时间显示最近用户输入；活动会话历史时间不完整时使用已知用户消息所在轮次的开始时间，无法确定则不显示；未加载会话可显示目录时间。全部状态/全部目录且无搜索时默认不分组平铺，“按目录”位于其后作为可选显示方式；筛选结果保持平铺。旧版本自动保存的目录布局在升级时一次性迁移为平铺，之后的显式切换正常记住。切换不清除目录折叠偏好，不受折叠状态影响。未加载/归档筛选作用于已读取的目录页，更多结果可继续加载。未加载会话在没有已知用户输入时间时使用官方 recencyAt 目录排序时间，不把 Codex 执行更新时间作为活动会话排序依据。目录折叠保留会话数与待交互红点，可一键全部展开/折叠。折叠偏好使用本机目录标识散列保存，不将原工作目录路径写入浏览器偏好。聊天内容和未发送草稿不写入浏览器持久存储。点击发送或补充指令后立即在对话区显示带时间的本地消息并清空本会话输入框，异步发送无成功提示；优先以官方 userMessage.clientId 对应的 clientUserMessageId 合并服务端回显；对于缺失标识的旧记录，仅在操作确认成功后，用新增的同轮同文用户项目撤销本地临时气泡，不删除任何正式记录。已确认但长期未同步的临时气泡不永久滞留。失败或结果未知保留提醒及幂等操作保护，不自动重试。

| 环境变量 | 用途 |
| --- | --- |
| `CODEX_RC_THREAD_ALLOWLIST` | 逗号分隔的可访问会话 ID；联调限定测试会话，明确授权后可设为空以扫描当前用户的全部已加载独立会话 |
| `CODEX_RC_ORIGINS` | 精确允许的 HTTPS 浏览器来源，逗号分隔 |
| `CODEX_RC_CONFIG_DIR` | 私有配置目录，默认 `~/.config/codex-rc` |
| `CODEX_RC_TOKEN_FILE` | 内部会话摘要密钥文件（0600）；仅在显式旧版 token 模式中用作访问口令 |
| `CODEX_RC_ACCOUNT_FILE` | local 用户名和密码哈希私有文件，默认配置目录中的 `local-account.json` |
| `CODEX_RC_AUTH_MODE` | `password`：Web 账号密码（存在账号文件时自动启用）；`ssh`：仅 SSH 私有 Unix 通道；`token`：兼容旧版部署 |
| `CODEX_RC_SSH_WEB_SOCKET` | SSH-only 模式的绝对私有 Web Socket 路径，默认配置目录的 `web-6201.sock` |
| `CODEX_RC_TLS_CERT`、`CODEX_RC_TLS_KEY` | TLS 证书及私钥文件 |
| `CODEX_RC_SOCKET` | 共享后台 Unix Socket；默认根据 `CODEX_HOME` 查找 |
| `CODEX_RC_PORT` | 服务监听端口，local 默认 6201，central 默认 6202 |
| `CODEX_RC_LAN_HOST` | local 受认证 TCP 模式额外监听的本机私有 IPv4，默认不启用；保留 FRP 本机回环端口 |
| `CODEX_RC_HSTS_SECONDS` | 默认为 0（开发证书不强制 HSTS）；正式可信 HTTPS 域名部署并确认信任链后按需设置，例如 `31536000` |

## TOML 启动配置

可像 FRP 一样通过 `-c`（`--config`）指定一份 TOML 配置文件。Local 和 Central 各自使用独立配置；文件中的 `mode` 必填，不再需要额外传入 `--mode`：

```bash
# 复制模板到用户私有配置目录，然后取消 mode 注释，并按需启用其他配置项
cp examples/local.toml ~/.config/codex-rc/local.toml
cp examples/central.toml ~/.config/codex-rc/central.toml
# 校验配置及证书/私钥是否能正常加载和匹配，不启动服务
scripts/codex-rc -c ~/.config/codex-rc/local.toml --check
scripts/codex-rc -c ~/.config/codex-rc/central.toml --check
# 前台启动（已安装时可直接使用 codex-rc）
scripts/codex-rc -c ~/.config/codex-rc/local.toml
scripts/codex-rc -c ~/.config/codex-rc/central.toml
```

完整模板：[local.toml](https://github.com/wanguo99/codex-rc/blob/e8a64f1/examples/local.toml)、[central.toml](../examples/central.toml)。模板按用途分段，所有字段均默认注释，并提供默认值及中文说明；复制后首先取消必填的 `mode` 注释，其余字段按需启用。最小配置如下（使用现有私有配置与证书）：

```toml
mode = "local" # 或 "central"
# 省略 port 和 origins 时使用相应模式的默认端口及 HTTPS Origin。
# config_dir = "~/.config/codex-rc"
```

- 通用字段：`mode`、`port`、`config_dir`（对应各自的私有目录）、`origins`（字符串数组）、`lan_host`、`tls_cert`、`tls_key`、`hsts_seconds`、`push_contact`。
- Central 专属：`ssh_known_hosts`（自助登记的可信主机公钥文件）。
- Local 专属：`codex_home`、`socket`、`token_file`、`account_file`、`auth_mode`、`ssh_web_socket`、`thread_allowlist`、`workspaces`（后两项为字符串数组）。
- 普通配置的优先级为**显式环境变量 > TOML > 内置默认值**；模式必须一致，不采用覆盖规则。未知字段、模式不适用字段、格式错误及无效类型均拒绝启动。路径支持 `~`，文件中的相对路径以 TOML 文件所在目录为基准，不展开 shell 变量。
- TOML 仅接受凭据文件路径，不接受密码、令牌或私钥内容。继续使用现有独立私有账号及会话密钥；不改变 HTTPS、会话授权及认证约束。模板不能代替首次初始化。自定义私有目录时，初始化账户仍需使用相应的 `CODEX_RC_CONFIG_DIR` 或 `CODEX_RC_CENTRAL_DIR`。
- `python -m codex_rc -c 文件`、`codex-rc serve -c 文件` 与 `codex-rc -c 文件` 等价。`--check` 验证启动配置与 TLS 文件，不连接 Codex、初始化数据库或监听端口。已有启动参数及环境变量方式保持兼容。
- 自定义 systemd 用户服务可在 `ExecStart` 中直接使用绝对路径 `/path/to/codex-rc -c /path/to/local.toml`；修改配置后重启对应 RC 服务即可生效。现有安装/更新/备份等管理命令仍使用原环境变量配置体系，不将 `-c` 悄悄应用到不相关的已注册服务。已有服务不会被自动迁移，避免变更端口、凭据和数据目录。

## SSH 私网连接

支持显式 `CODEX_RC_AUTH_MODE=ssh` 的 SSH-only 模式：SSH 通过服务器原有密码或密钥策略认证，随后经同 UID 的私有 Unix Web Socket 直接打开 HTTPS 页面，不需要网页口令、一次性挑战或配对码，不上传私钥。该模式不监听服务器 TCP 6201，核验 Linux 内核 peer UID 与 Codex Socket 所有权；旧认证 API 及旧 Cookie 在此模式不可用。详见 [SSH-only 认证与访问](ssh-access.md)。既有 `token` 部署保留原有安全认证，不会在升级时自动切换或开放未认证的公网入口。
