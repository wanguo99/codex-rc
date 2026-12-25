# Codex RC Linux 与 Windows 跨平台系统抽象方案

设计与复审日期为 2026-12-08，原始源码基线为 `dd51a73`。P0 双平台打包试验通过。P1 将 Linux 的私有文件、实例锁、监听和配置目录选择收敛到共享入口。完整单文件入口与 Windows 原生 Central 宿主由 P2 开始实现。

## 1. 目标与范围

发布 Linux x86-64 和 Windows x64 两个原生单文件产物。每个文件包含 Python 运行时、应用依赖、后端和同一份预构建的 Vue 资源。用户在受支持的系统上下载后以普通账号启动，程序从系统标准位置选择私有状态目录。首次运行完成初始化，后续启动复用配置、账号、数据库与凭据。Windows 的首个验证目标为 Windows 11 x64 的本地 NTFS 环境，具体服务端系统版本和 Linux 发行版支持范围以真实产物验收为准。

当前产品在 Linux 上运行单一 Central，已能经 SSH 管理 Linux 和 Windows 目标。本方案把 **RC 服务宿主** 扩展到 Windows，两种宿主共用账号认证、会话授权、Vue 工作台和 API v2 的实现。每个安装实例使用自己的私有状态目录。所有目标均经授权 SSH 接入原有共享 App Server。跨阶段交接以仓库当前 README、AGENTS 和 Central-only 决策为准。历史记录中的独立 Local 和 combined 部署已退役。 [当前部署方式](../README.md#部署方式) · [Central-only 决策](maintenance-refactor-plan.md) · [项目约束](../AGENTS.md)

首期 Windows 交付覆盖普通账号前台启动、登录和连接已授权的**远程**目标。Windows 同机 SSH 及系统服务分别留到 P6 验收。已有 Linux 部署可沿用原目录、账号、目标授权、固定 Socket、会话标识和操作防重规则。 [现有架构](architecture-overview.md)

## 2. 源码基线

| 现有位置 | 系统依赖或可复用部分 | 实施任务 |
| --- | --- | --- |
| [启动入口](../backend/codex_rc/__main__.py)、[实例锁](../backend/codex_rc/instance.py) | 启动时加载 `fcntl`，按状态目录持有锁，预绑定全部 HTTPS 地址 | 在启动入口装配本机平台实现。保持先获得实例锁、再完成所有监听地址绑定、最后启动应用的顺序 |
| [Central 配置](../backend/codex_rc/central/config.py)、[数据仓库](../backend/codex_rc/central/repository.py)、[凭据库](../backend/codex_rc/central/vault.py)、[审计](../backend/codex_rc/audit.py) | 默认路径及密钥、SQLite 文件依赖 UID、POSIX mode、`O_NOFOLLOW`。当前 Central 数据库 schema 为 v21 | 接入私有文件和路径接口。账号、加密格式、应用 ID、数据库事务及 schema 沿用当前实现 |
| [备份](../backend/codex_rc/central/backup.py)、[恢复](../backend/codex_rc/recovery.py)、[凭据轮换](../backend/codex_rc/central/vault_rotation.py) | 私有创建、目录刷新和文件替换依赖 POSIX 文件语义 | 统一受保护文件的创建、持久化和替换，保留完整性、加密和恢复点复核 |
| [SSH 主机核验](../backend/codex_rc/central/trusted_hosts.py)、[目标登记与授权](../backend/codex_rc/central/registry.py) | 同机检查使用 `pwd`、服务 UID、可信回环公钥及 Socket 归属 | 抽出主机和服务账号证据，保留固定端点、主机公钥和归属判定 |
| [SSH 连接器](../backend/codex_rc/central/ssh_connector.py)、[连接管理器](../backend/codex_rc/central/runtime.py)、[工作目录校验](../backend/codex_rc/workspaces.py) | 目标端已有 Linux StreamLocal 和 Windows 固定代理。连接管理器仍把远端 Socket 字符串包装成本机 `Path` | 目标地址和远端路径作为绑定数据流转。连接代次、重连、读取与交互流程继续共用 |
| [运维命令](../backend/codex_rc/cli.py)、[运行监控](../backend/codex_rc/monitor.py)、[证书初始化](../scripts/init-dev-config.py) | systemd、`/proc/locks` 和外部 `openssl` | 将 Linux 托管与发布脚本归入 Linux 运维入口，新增跨平台首启和通用诊断 |
| [静态资源](../backend/codex_rc/static_assets.py)、[前端目录分组](../frontend/src/sessionGroups.ts)、[终端恢复命令](../frontend/src/terminalResume.ts) | 前端发布依赖源码目录布局。目录分组主要处理 `/`，终端恢复使用 POSIX Shell 引用规则 | 支持包内资源目录，按目标路径类型和实际执行命令的 Shell 处理显示 |

## 3. 逻辑架构

```mermaid
flowchart LR
    UI["共用 Vue 工作台"] -->|"HTTPS / WSS v2"| API["Central Web API"]
    API --> Domain["共用账号授权、会话、SQLite 和操作日志"]
    Domain --> OS["本机系统能力接口"]
    OS --> Linux["Linux 实现"]
    OS --> Windows["Windows 实现"]
    Domain --> Target["Codex 目标连接器"]
    Target -->|"SSH StreamLocal"| LinuxCodex["Linux Codex"]
    Target -->|"SSH 固定代理命令"| WindowsCodex["Windows Codex"]
```

本机平台决定配置目录、锁、私有文件、监听和托管方式。Codex 目标的授权绑定决定 SSH 通道与远端路径语义。复制命令时按用户实际使用的 Shell 引用参数。浏览器负责 Web 展示及自身能力检测。例如 Windows 上运行的 RC 可以管理 Linux 目标，手机浏览器依然使用相同页面、API 和操作权限。

### 3.1 目录和依赖方向

```text
backend/codex_rc/
  platform/
    ports.py          系统能力契约和诊断结果
    linux.py          Linux 系统能力实现
    windows.py        Windows 系统能力实现
    select.py         启动入口选择本机实现
  central/            共用的授权、连接、SQLite 和 Web API
  cli.py              交互式启动及维护命令
  __main__.py         前台服务装配、校验及监听
frontend/src/
  domain/             目标能力和会话模型
  adapters/           HTTP v2 和 WSS
```

CLI 和前台服务入口共用配置定位和平台装配。Linux 的 `fcntl`、`pwd` 和 Windows 原生 API 只在对应实现加载。业务代码按需接收私有文件、目录锁或监听接口。权限不足、私有状态异常、实例占用、端口占用和系统能力不可用分别映射到可诊断的错误。启动失败由 CLI 返回非零退出码，运行中的 Web 请求沿用现有 HTTP 错误结构和请求 ID。

### 3.2 接口契约草案

```python
class PrivateState(Protocol):
    def default_directory(self) -> Path: ...
    def ensure_private_directory(self, path: Path) -> None: ...
    def open_private_read(self, path: Path) -> AbstractContextManager[BinaryIO]: ...
    def create_private_exclusive(self, path: Path) -> AbstractContextManager[BinaryIO]: ...
    def replace_private(self, staged: Path, destination: Path) -> None: ...
    def publish_private_snapshot(self, staged: Path, destination: Path) -> None: ...

class InstanceLocks(Protocol):
    def acquire(self, *state_dirs: Path) -> AbstractContextManager[None]: ...

class ListenerFactory(Protocol):
    def bind_all(
        self, hosts: tuple[str, ...], port: int, backlog: int
    ) -> AbstractContextManager[list[socket.socket]]: ...
```

- `PrivateState` 负责通过安全句柄打开、创建和发布文件。`replace_private` 用于在同一文件系统内替换已验证的目标。`publish_private_snapshot` 将已校验的暂存目录发布到全新名称，名称冲突时保留原快照。密钥长度、SQLite schema 和备份清单由各自调用方校验。SQLite 自行按路径打开数据库，因此还需保护数据根、数据库及事务日志。
- `InstanceLocks` 接收状态目录，按目录身份去重，以稳定顺序加锁，任一步失败即释放本次已取得的锁。现有 `instance_locks(*databases)` 从数据库路径取父目录，迁移调用点时覆盖这两种参数语义，并以旧服务与新维护命令争用同一个目录实测。哪些操作持锁见第 4.4 节。 [现有目录锁](../backend/codex_rc/instance.py)
- `ListenerFactory` 先绑定全部指定地址。任一绑定失败时释放本次取得的监听 Socket，并返回失败地址。Linux 沿用既有绑定行为，Windows 在绑定之前设置独占选项。 [Winsock 监听选项](https://learn.microsoft.com/en-us/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse)
- 本机身份识别另以小接口提供服务账号标识、可信本机 SSH 信息和已验证的本机地址集合。运行状态和托管是可单独注入的接口。Windows 监控可以输出带时间戳和进程身份的快照，锁持有者无法核验时显示不可确认。回收与更新继续以可信实例证据和实际锁为准。 [现有监控](../backend/codex_rc/monitor.py)

## 4. 私有状态、安全与兼容

### 4.1 私有文件与权限

- Linux 先把已有 UID、权限位与目录锁迁入实现，保留现有目录锁语义，保证现网旧进程与新维护命令互斥。对密钥等文件使用打开后的句柄核验所有者、权限和类型，单独验证既有配置目录及 Socket 别名的合法用法。
- Windows 从系统 Known Folder 获取当前账号的本地应用数据目录，并创建具有明确 DACL 的数据根。按服务账号 SID 校验敏感文件和父目录，限制未授权账号读取、写入、删除或替换。使用句柄检查对象类型与身份，逐段处理不受信任的重解析点，防止通过目录联接将操作指向私有根之外。针对状态数据，第一版只验收本地 NTFS。 [Windows Known Folder](https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid) · [ACL](https://learn.microsoft.com/en-us/windows/win32/secauthz/access-control-lists) · [重解析点打开行为](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)
- Windows 在受保护目录内创建锁文件，以 `LockFileEx` 持有排他锁直到关闭句柄。进程退出和崩溃后的实例归属以实际锁为准，遗留 PID 只用于诊断。 [Windows 文件锁](https://learn.microsoft.com/en-us/windows/win32/fileio/locking-and-unlocking-byte-ranges-in-files)
- 对配置、备份清单和密钥采用私有暂存文件、内容校验、完成写入后替换的流程。在 Windows 上按文件实际占用及刷盘语义落地，打开的文件无法安全替换时返回明确错误。通过注入中途失败确认重启后仍能找到上一有效版本或可确认的恢复点。以真实文件系统上的恢复证据决定可承诺的持久化能力。 [Windows 文件刷新](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers)

Windows 验收使用同一台本地 NTFS 机器的两个普通账号。账号 A 安装运行，账号 B 实际尝试读取、写入、删除和替换 A 的 SQLite 数据库及事务日志、会话密钥、凭据库密钥、TLS 私钥、备份和暂存文件，每项均须被系统拒绝。创建、导入、改名和恢复后均核验对象自身的有效权限及父目录的替换权限。文件移动时可能保留原 DACL，资料导入应在目标私有目录安全新建并复核。公开的 TLS 证书和 SSH 主机公钥重在防止未授权篡改。 [Windows 文件安全与继承](https://learn.microsoft.com/en-us/windows/win32/fileio/file-security-and-access-rights)

### 4.2 配置来源与实例定位

| 调用方式 | 解析契约 |
| --- | --- |
| 沿用已有参数和环境变量 | 保持显式环境变量优先于 TOML，TOML 优先于平台默认值。状态目录对应 `CODEX_RC_CENTRAL_DIR` 和 TOML 的 `config_dir`。Linux 默认仍为 `~/.config/codex-rc/central`。Windows 默认取当前用户的 Local AppData 下的 `codex-rc/central`。 |
| 新增 `--data-dir` | 仅显式传入时生效。逐一比对已显式设置的环境目录及 TOML 的 `config_dir`，指向不同目录时在创建文件前报告冲突。同一目录的合法别名按平台核验。省略此参数时沿用上一行的覆盖规则。 |
| 配置文件 | `-c/--config` 继续指定 TOML 文件，其相对路径字段以该文件所在目录解析。单文件启动省略 `-c` 时，依次从 `--data-dir`、显式环境目录、平台默认目录中选取首个已指定的位置，在该处查找 `central.toml`。读取一次后按上两行确定最终状态目录。显式指定但丢失的 TOML 应报错。 |
| 启动、检查与维护 | 共用实例定位逻辑，备份及恢复命令区分权威源目录、快照与暂存目的地。运维人员可在本机核对实际目录及配置来源。保留既有 `--database` 等显式路径调用。`--check` 只校验配置和 TLS，空目录、缺钥匙或配置冲突均只报告结果。 |

P1 用两个有不同合成账号的私有目录进行回归。环境变量与 TOML 同时存在时用旧命令打开原账号，新增参数冲突时两个目录都无写入。检查、启动和对同一实例执行的备份均定位到预期数据库，TOML 与状态目录分开放置时也须通过。 [配置实现](../backend/codex_rc/config_file.py#L117) · [配置回归](../tests/test_config_file.py) · [现有运维约定](deployment-reference.md)

### 4.3 从下载到首次登录

新增单文件无参入口。普通用户在终端运行可执行文件，或在 Windows 双击后使用打开的本地控制台。现有源码 CLI 仍需显式操作或配置，已有 Linux 服务启动及 `init-central` 的手动、随机密码策略继续受原配置控制。 [现有 CLI](../backend/codex_rc/cli.py#L342)

1. 先解析目录和配置来源。对交互式全新安装，安全创建或打开私有根，取得实例锁后重新检查目录。区分全新、可验证的未完成初始化、已配置、材料冲突或恢复隔离。非交互进程启动已配置实例。空目录的非交互调用只提示先在终端初始化。
2. 前台服务在锁内预绑定全部配置地址。首次初始化复用 Central 数据库、管理员和凭据库逻辑，生成随机会话密钥和凭据库密钥，用包内 `cryptography` 生成含回环 IP 和 localhost SAN 的 HTTPS 证书。确认输入和输出均为交互终端后才首次创建管理员。单文件首次建号使用随机一次性密码，哈希提交成功后仅向该控制台显示一次。日志、参数及配置文件均排除明文密码。
3. 用户在控制台看到访问地址和证书指纹，核验并信任证书，然后登录、强制改密并进入连接管理。默认仅监听 `https://127.0.0.1:6202`。端口被占用时显示占用地址，已打开的本次监听全部释放。LAN 或 FRP 访问沿用显式监听、匹配的证书与 HTTPS Origin。连接首台设备需独立核验 SSH 主机公钥，并以目标账号认证。 [HTTPS 与设备接入](getting-started.md)
4. 重复启动复用已有账号和密钥。初始化阶段只记录非敏感进度，恢复时核对文件和数据库实况。管理员提交后若在密码显示前中断，通过现有离线管理员恢复流程重新取得访问权。既有库缺少必需密钥、库与密钥不匹配或恢复仍隔离时停止启动。P2 在建库、生成密钥、提交管理员和首次显示前后分别中断，再验证重启及双进程同时首启结果。 [初始化与密钥读取](../backend/codex_rc/central/config.py) · [离线恢复入口](../backend/codex_rc/central/provision.py)

### 4.4 操作与锁的兼容矩阵

| 操作 | 持锁和并发行为 | 双平台验收 |
| --- | --- | --- |
| 服务启动、交互式首启 | 同一状态目录只允许一个写入初始化状态的进程或一个运行实例。启动前先锁目录，再绑定全部监听地址 | 第二实例和通过目录别名启动均失败。崩溃后可重新取得锁，旧 Linux 进程与新进程互斥 |
| 会话密钥或凭据库密钥轮换、离线管理员交接 | 维护操作持该目录的独占实例锁 | 与运行服务、恢复生效互斥。轮换中断可按现有版本记录续做 |
| `--check`、健康观测 | 对活动实例只读，无须获取服务独占锁 | 服务运行时可检查。对空目录执行检查后仍为空，观测不到锁归属时报告未知 |
| 在线备份、快照校验、暂存恢复 | 在线备份通过 SQLite Backup API 取一致快照，复核密钥版本后发布。校验只写独立临时目录，暂存只写新建的恢复目录 | 服务处理模拟读写时可备份并校验。密钥变化或存在待完成轮换时拒绝发布，受损快照和已存在的恢复目的地保留原状 |
| 恢复对账 | 预览只锁暂存目录，对权威库取只读事务。生效时按稳定顺序独占权威、暂存两个目录并核对授权 | 预览后仍隔离。与轮换或任一实例争锁失败时保留原状态，成功对账后才允许接替 |

P4 在服务在线时创建并验证备份。跨系统迁移的最后一次快照安排在源端停写后，以包含切换前最后的账号变更和操作记录。 [在线备份](../backend/codex_rc/central/backup.py#L218) · [源库与暂存库对账](../backend/codex_rc/recovery.py#L185) · [现有在线发布步骤](../scripts/publish-central.py#L404)

### 4.5 跨系统恢复、接替与回退

| 验收步骤 | 材料与通过条件 |
| --- | --- |
| ① 备份可读 | 使用分别保管的 `backup-key` 验证 `manifest.json`、数据库摘要和 `key-envelope`。快照含 `central.sqlite3` 及封装的会话密钥、已配置的凭据库密钥。数据库快照本身按私有数据传输和保管。TOML、TLS 材料、可信 SSH 主机配置另行准备，并复核新宿主上的路径、证书身份和读写权限。 |
| ② 隔离恢复 | `stage-restore` 在全新私有目录重建应用数据，保持 `isolated`。检查 v21、密钥可解密和管理员记录，验证旧设备登录失效、候选凭据和找回材料清理、在途操作进入待核对状态。两种迁移方向均以合成数据演练。 |
| ③ 接替权威实例 | 在授权切换窗口停止源 RC，暂停自动拉起和其他源端写入，取得最终快照。可在源主机上以已停写的权威库执行 `reconcile-restore`，指定独立的 `--restore-dir` 先预览，确认后在同一目录执行 `--apply`。无冲突且检查点为 `released` 后，通过受保护通道移交核验过的副本。目标机复核文件完整性、私有权限、主机信任及当前目标归属，再启动唯一写实例。源库不可取得或对账有冲突时，副本继续隔离。 |
| 回退 | 切换前记录原程序、配置、可读的数据库版本及已验证恢复点。目标接收新写入后，以其为当前权威库。先验证旧程序能否读取**当前库**，确认兼容再切换程序。需要数据恢复时重新执行隔离和对账流程，防止旧备份覆盖新增撤权或操作。 |

P4 的合成夹具在首份快照之后禁用用户、撤销目标授权，再验证对账结果。验收还覆盖旧设备凭证被拒、在途操作不会重放、原宿主回环绑定在新宿主上须重新核验、任一时刻最多一个实例对外接受写入。目录锁只能协调本机进程，跨机接替由停写及托管切换保证。 [快照格式与隔离标记](../backend/codex_rc/central/backup.py#L110) · [恢复运维说明](deployment-reference.md) · [既有回退校验](../scripts/publish-central.py#L435)

## 5. 目标与前端适配

### 5.1 Codex 目标连接

- 以目标授权绑定选择连接器。Linux 目标使用已授权的远端 Unix Socket，Windows 目标使用已核验主机公钥、授权系统账户和固定代理 `cmd.exe /d /c codex app-server proxy`。Windows RC 连接 Linux 目标时，Unix Socket 路径始终按远端 POSIX 路径处理。核对 `TargetConnections._new_session()` 与 `SessionManager.socket` 的构造器和测试调用，清理只起占位作用的本机 `Path` 参数。 [连接管理器](../backend/codex_rc/central/runtime.py#L254) · [目标传输](../backend/codex_rc/central/ssh_connector.py)
- 保留工作区、Web 用户、目标、连接代次、原始 `threadId`、设备与操作 ID 的隔离。远端文件及目录资格仍由目标 App Server 和既有允许列表核验。Windows 目标当前的工作目录加入规则仅覆盖已授权且可核验的盘符路径。 [目录授权](../backend/codex_rc/workspaces.py)
- P2 就要能判断目标是否指向 Windows 宿主本机。当前实现依赖回环地址、监听地址和可信回环主机公钥。Windows 实现补充从系统取得的本机网卡地址和可核验的 SSH 主机公钥，结合经独立核验的目标 IP、端口、公钥，把归属判为本机、已核验远端或待核验。回环、本机任一网卡以及使用同一本机公钥的其他端点都按本机处理。证据缺失或矛盾导致归属不明时拒绝本次连接。仅作出站连接的宿主可以通过已核验的远程 SSH 访问目标，本地安装入站 SSH 服务并非前置条件。 [现有地址来源](../backend/codex_rc/central/web.py#L89) · [本机识别](../backend/codex_rc/central/trusted_hosts.py#L107)
- Windows 首期只放行已核验的远端。目标登记、手动连接、登录后的保存凭据恢复和断链重连都经过同一授权策略，并在拨号前重新核对当前端点、公钥和归属。P2 分别覆盖回环、第二网卡、公钥相同但地址不同、网卡变更、证据不完整，以及真实位于远端的 Linux/Windows 夹具。P6 如开放 Windows 同机 SSH，还需将 Web 所有者、可信端点、Windows 系统账号 SID 和固定代理绑定，并通过 SSH 认证。Linux 同服务账号继续使用其现有的所有者和 Socket 核验。 [目标授权与连接复核](../backend/codex_rc/central/registry.py#L130)

### 5.2 共用工作台

- 使用已有目标 `sshPlatform` 或获授权的目标能力判定目标相关界面。当前接口信息足够时直接复用，确需新增时仅做 v2 的可选字段扩展，同步生成契约和 TypeScript 类型。浏览器能力通过对应 Web API 检测。 [连接表单](../frontend/src/EnvironmentEnrollment.vue) · [HTTP 契约](api-v2.json) · [事件契约](events-v2.json)
- 目录 API v2 返回 `targetId`、`epoch`、原始路径数组 `paths` 和 `nextCursor`。前端按目标平台展示路径，按目标隔离分组并兼容现有折叠偏好。选目录新建会话时，使用已授权目标、当前代次和原始 `cwd`，交由后端按目标目录和元数据复核。验收同名跨目标目录、反斜杠、盘符根目录展示、中文和空格，并分别检查展示文本和实际请求。 [目录 API](../backend/codex_rc/central/catalog.py#L518) · [前端分组](../frontend/src/domain/catalog.ts) · [远程新建校验](../backend/codex_rc/workspaces.py#L102)
- 已用合成线程 ID 复现 Windows 绑定的“复制终端恢复命令”失败。绑定返回 `sshPlatform=windows` 和内部标记 `windows-default`，当前适配器只传递 `socketPath`，格式化函数将其当作 Unix 路径并报错。P3 让适配器根据已授权绑定传递“Linux 固定 Socket”或“Windows 默认通道”。Linux 使用原 Socket 路径，Windows 默认通道以 `unix://` 作为待实测的 CLI 地址。根据用户执行命令的 Bash 或 PowerShell 引用参数，保留原始线程 ID。验收从复制按钮到剪贴板的完整流程，用包含空格和引号的合成参数核验两种 Shell 的解析，并在获授权的隔离目标验证指定 CLI 版本能指向原会话。 [绑定字段](../backend/codex_rc/central/registry.py#L59) · [工作台适配器](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/central.ts#L252) · [命令格式化](../frontend/src/terminalResume.ts) · [现有终端用法](getting-started.md)
- 两种原生包使用同一份前端构建。核验首页、JS 与 CSS 的 MIME 类型、gzip 和 Brotli、缓存、服务工作线程、HTTP 和 WSS 同源。后端文件位置随打包方式变化，通过统一资源入口定位源码目录和包内资源。 [静态资源处理](../backend/codex_rc/static_assets.py)

## 6. 单文件构建与交付

建议首轮使用 PyInstaller 单文件模式。由同一个 Git 提交构建一次前端，将静态目录与公开配置模板作为只读资源打进各自的包。Linux 和 Windows 分别在本机平台的 CI 作业中封装 Python、依赖、TLS 运行库和应用代码。构建过程固定工具链和依赖，并验证包内动态导入、资源路径和 Windows 运行库。临时展开目录只承载程序资源，状态目录存放数据库、证书和凭据。 [PyInstaller 数据文件](https://pyinstaller.org/en/stable/spec-files.html#adding-data-files) · [平台构建](https://pyinstaller.org/en/stable/index.html) · [运行时路径](https://pyinstaller.org/en/stable/runtime-information.html)

| 产物 | 发布内容 | 原生验收 |
| --- | --- | --- |
| `codex-rc-linux-amd64` | Linux 后端、运行时、依赖及 Vue 静态资源 | 在最低候选发行版与一套当前发行版运行，记录架构和 glibc 兼容范围 |
| `codex-rc-windows-amd64.exe` | Windows 后端、运行时、依赖及同一份 Vue 静态资源 | 普通账号在干净 Windows x64 环境直接启动，覆盖中文、空格目录与退出 |
| `SHA256SUMS` | 两份可执行文件的 SHA-256 校验值 | 确认产物均来自同版本与同一前端资源清单 |

验收环境由安装者预期使用的操作系统提供。在干净环境中确认启动不需要另装 Python、Node.js、Docker 或外部 `openssl`，安装及启动阶段也不会下载依赖。Linux 发行版的共享库边界由构建与实测确定。Windows 的首次发放可从候选产物开始，签名、正式 Release 和稳定标签执行仓库现有发布门槛。 [Linux 打包兼容性](https://pyinstaller.org/en/stable/usage.html#making-gnu-linux-apps-forward-compatible) · [发布清单](release-checklist.md)

### 6.1 P0 打包可行性试验

在 Linux 和 Windows 原生构建机从同一提交、同一 Vue 资源清单各生成一个最小单文件。试验入口加载实际的 FastAPI/Uvicorn、SQLite、TLS、AsyncSSH 和 WebSocket 库，使用合成数据和隔离 SSH/App Server 夹具。每个平台的干净普通用户环境都要能访问包内首页及一项延迟加载资源，完成 HTTPS/WSS 往返、SQLite 写入后重开、通过 SSH 字节流桥接完成一次模拟握手并退出。Windows 使用打包运行时的实际事件循环和 `socket.socketpair()` 路径。该试验只证明运行库和传输可封装，完整 Central 首启另在 P2 验收。 [传输桥接](../backend/codex_rc/central/ssh_connector.py#L169)

记录操作系统、架构、工具链、依赖版本、包大小、冷启动时间及临时空间。Linux 试验加入临时目录挂载为 `noexec` 的场景，记录可用的受保护解包位置或明确的启动限制。Windows 试验覆盖普通用户、中文目录和空格路径。临时解包位置只存放程序资源。 [PyInstaller 解包位置与限制](https://pyinstaller.org/en/stable/usage.html#defining-the-extraction-location)

验证工作流先构建一份 Vue 资源，再由 Ubuntu 24.04 和 Windows Server 2025 原生运行器分别打包并直接运行。最终核对实际从包内读取的前端 SHA-256 一致，并保留两个可执行件、大小、摘要和运行证据。Windows Server 运行器用于 P0 验证，Windows 11 首启和双账户权限仍按 P2 在对应系统验证。 [双平台打包工作流](https://github.com/wanguo99/codex-rc/blob/91c824d/.github/workflows/platform-probe.yml)

在已安装锁定依赖的开发环境可单独复验本机。生成的试验程序只访问回环夹具，证据写入 `.local/platform-probe/result/evidence.json`。

```bash
npm --prefix frontend run build
.venv/bin/python -m pip install --target .local/platform-probe/tools -r requirements-package-probe.txt
PYTHONPATH=.local/platform-probe/tools .venv/bin/python scripts/build-platform-probe.py .local/platform-probe/result
```

2026-12-08 本机 Linux x86-64 试验通过 HTTPS、WebSocket、SQLite 重开、Vue 首页及延迟加载资源、SSH StreamLocal 和 Windows 固定代理模拟握手。产物约 35.5 MB，解包约 83.3 MB，首次本机完整冒烟耗时 1.603 秒。独立 `noexec` tmpfs 上出现共享库无法映射，切回可执行临时目录后通过。

CI 对同一提交 `1385b0e60432` 构建一次 Vue，在 Ubuntu 24.04 和 Windows Server 2025 分别封装并运行探针。两个作业均通过全部冒烟检查，Linux 加验 `noexec`，最终比较作业确认包内前端摘要相同。两份可执行文件和运行证据保存在工作流产物中，供 P1 及后续阶段对照。 [双平台打包验收](https://github.com/wanguo99/codex-rc/actions/runs/48057087700)

### 6.2 旧聊天页与版本切换

单文件沿用现有公共指纹资源保留规则，资源合并安排在**构建机**。构建候选版本 N+1 时，从声明支持直接升级的旧构建取得并核验其前端资源与清单，在独立候选目录复用保留脚本，随后封装同一份前端到两个平台。仅允许已核验的公共指纹文件及内容相符的 gzip/Brotli 变体。同名内容冲突时终止构建。HTML、启动脚本和 Service Worker 由当前构建提供，API 数据、配置和私有目录均排除在公共资源之外。安装端只需新可执行文件，资源清单记录覆盖的前序版本和哈希。 [保留脚本](../frontend/scripts/retain-assets.mjs) · [现有升级约定](deployment-reference.md) · [Service Worker](../frontend/public/sw.js)

正常升级先在线备份、验证恢复点并核对在途操作，再停止 RC、确认进程和文件句柄释放、切换程序并启动。复核版本、HTTPS 就绪、登录边界、WSS 和资源清单。回退先执行第 4.5 节的数据库兼容性检查。7002 的日常维护仍走已有发布入口。 [维护发布流程](shared-release.md)

P5 必须保留已打开的 N 版聊天标签页进行以下验收。

1. 在隔离会话输入一段未发送草稿，选一个从未打开的延迟加载菜单，确认浏览器和 Service Worker 都未缓存对应资源。
2. 服务切换至 N+1 后保持旧页打开，点开该菜单。保存网络断言，验证旧资源的内容摘要、MIME 及压缩响应，新标签页取得 N+1 页面，旧页能重新建立经认证的 WSS。
3. 验证草稿在同一身份及连接代次下仍可继续编辑。服务重启引起代次变化时，仅在原标签页内存暂存未发送文本，重新核验同一 Web 用户、工作区、目标、原生账号和线程后，允许用户显式取回。退出、撤权或身份变化时清除。当前草稿按目标、代次和线程保存，P3 须先在升级起点 N 交付这一行为，再用 N 的旧标签页测试。更早构建的兼容范围逐版记录。整个升级测试断言自动发送、审批与重放次数均为零。 [现有草稿作用域](../frontend/src/workspace/draftsStore.ts)

## 7. 开发与验收顺序

| 阶段 | 工作项 | 完成条件 |
| --- | --- | --- |
| **P0 基线与打包试验** | 固定源码，盘点系统调用和远端路径，配置 Linux、Windows 两个原生构建作业，执行第 6.1 节 | 两个平台的最小包都通过 Vue、HTTPS/WSS、SQLite、模拟 SSH 握手和退出测试。有产物摘要、环境和启动记录。Linux 现有行为可复现 |
| **P1 Linux 接口替换** | 提取私有文件、配置定位、目录锁和监听接口，在 Linux 逐项迁移调用方 | 原命令和配置打开同一 v21 实例。通过配置优先级、在线备份、旧进程互斥、目录别名、端口冲突、隔离恢复及 Linux 全量回归 |
| **P2 Windows 前台启动** | 将完整 Central 装入 Windows 包，完成交互式首启、NTFS 私有文件、文件锁、监听及本机识别 | 普通用户用干净机器双击或从终端启动、改密并经 HTTPS/WSS 连接授权的远端夹具。第二个普通账号的文件访问被拒。本机和归属不明的目标在登记、手动和自动恢复路径均被拒。重启、异常中断和端口占用用例通过 |
| **P3 目标与工作台** | 按目标通道和 Shell 生成恢复命令，复用目录 API 的原始路径，完善草稿恢复 | 第 7.1 节四种组合通过。验证 Windows 复制命令、远端目录授权、WSS 重连、草稿取回及跨身份清理、待交互同步和跨账号隔离 |
| **P4 运维一致性** | 在两端执行第 4.4 节并发矩阵，并分别演练 Linux 到 Windows、Windows 到 Linux 的接替 | 两个方向均有快照校验、隔离恢复、权威对账与单写切换证据。轮换中断、Windows 文件占用、源库缺失、撤权与回退用例通过 |
| **P5 单文件发行候选** | 从同一提交构建一份含保留资源的 Vue 发布目录、两份完整原生包和校验值 | 干净系统离线启动，无需另装运行时。两端完成首次登录、N 到 N+1 的旧标签页及 WSS 验收、退出与兼容回退，记录可直接升级的起始版本和 Linux 兼容范围 |
| **P6 扩展能力** | 分别设计和验收 Windows 同机 SSH 以及可选 Windows 服务托管 | 同机访问验证明确 Web 所有者、SSH 端点、Windows 账号 SID 和固定代理。托管另验服务身份、目录 ACL、重启和退出。分别记录启用条件 |

现有 CI 在 Ubuntu 上运行。计划从 P0 开始分别在原生 Windows 和 Linux 构建、运行单文件。P1 加入配置和锁的契约测试，P2 加入实际 NTFS 双账号及完整服务集成，P3 起共用业务用例。远端可使用合成 SSH/App Server，宿主的文件系统、监听和事件循环使用原生实现。每项注明宿主、目标、浏览器、构建及证据是模拟还是真机，真实 Codex 专项只使用授权的隔离会话。 [现有 CI](../.github/workflows/ci.yml) · [项目测试指南](testing.md)

### 7.1 端到端验证矩阵

| RC 服务端 | Codex 目标 | 重点验证 |
| --- | --- | --- |
| Linux | Linux | 现有 SSH StreamLocal、Linux 会话目录、工作区及重连行为 |
| Linux | Windows | 现有固定代理、Windows 盘符路径、命令输出及额度读取 |
| Windows | Linux | Windows RC 通过远端 SSH StreamLocal 打开 Linux Socket，远端路径按 POSIX 语义处理 |
| Windows | Windows | Windows RC 连接另一台已授权 Windows 设备，核对固定代理、账户隔离和重连 |

每组使用隔离数据验证会话列表、目录分页、选中会话的实时输出、两个客户端在同一线程上的订阅和待处理请求重放、请求解决同步，以及断线后的连接代次更新。负例覆盖无授权账号、过期连接代次、错误主机公钥和已失效的交互请求。Chrome 或 Edge 在 Windows 上另验复制、附件和刷新恢复。Firefox 与 WebKit 使用已有套件分别运行并记录结果。 [浏览器测试指南](testing.md)

### 7.2 现有基线复验

在 Linux 源码基线 `dd51a73` 上，评审复跑的 16 项配置及备份恢复与 5 项公共资源保留用例均通过。P0 再通过 259 项后端全量测试、21 项前端分域测试、API 兼容性和前端生产构建。Windows 原生权限、跨系统接替和完整单文件升级仍待对应阶段实测。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_config_file.ConfigFileTests test_central_operations.PrivateBackupTests
npm --prefix frontend run test:assets
```

以下为 Linux 源码开发环境的回归入口。按测试指南准备 Python、Node.js 和 Playwright 浏览器，先构建静态资源，再运行浏览器用例。 [测试指南](testing.md)

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/ruff check backend tests scripts
.venv/bin/python scripts/check-api-compat.py
npm --prefix frontend run quality:types
npm --prefix frontend run build
npm --prefix frontend run test:workspace:domains
npm --prefix frontend run test:browser
```

各阶段通过后在交接记录列出源码提交、宿主及目标组合、实际执行的用例、产物摘要、回退点和待授权项，再提交、推送并进入下一阶段。7002 常规代码发布沿用已有授权和入口。真实数据跨机接替、Windows 同机授权及正式发行单列记录。永久删除仅做合成或模拟验收。 [开发约束](../AGENTS.md) · [开发交接](enterprise-refactor-work-plan.md) · [部署交接](usr-local-deployment-handoff.md)

### 7.3 P1 Linux 系统接口

Linux 入口复用宿主模块的私有文件读写、目录锁、默认目录和 HTTPS 监听。密钥与备份读取校验打开后的文件句柄，SQLite 沿用既有事务、文件名和 v21 格式。备份在服务目录持锁期间仍可创建，验证与暂存恢复各用独立目的地。 [Linux 宿主实现](../backend/codex_rc/platform/linux.py)

启动、只读检查、监控和备份维护支持 `--data-dir`。兼容测试使用两个合成状态目录交叉配置环境变量、TOML 和显式参数。旧式 Linux 目录锁与新入口在目录别名上互斥，运行中的状态库仍可通过原命令创建并验证 v21 快照。 [配置回归](../tests/test_config_file.py) · [备份与目录锁回归](../tests/test_central_operations.py)

最初候选 `c32552d` 在 `platform/p1` 通过 262 项 Linux 后端测试。同账号 SSH 故障恢复后，合入 `main` 的候选通过 263 项 Linux 后端测试、21 项 Chromium 工作台分域、前端类型检查与生产构建、v2 API 兼容性、Ruff 和差异检查。回归覆盖已保存凭据快捷重连、启动与备份配置兼容、目录别名互斥和端口冲突。

7002 的独立发布通过 263 项后端测试及生产入口复验，后端和静态前端为 `1120ada22716`。P1 上线完成，继续 P2 的 Windows 前台宿主。[部署记录与回退点](usr-local-deployment-handoff.md#76-p1-linux-宿主接口2026-12-08)

### 7.4 P2 前台宿主开发与验收

P2 候选保留在 `verify/platform-p2`，7002 使用已验收的 Linux P1 后端。Linux 单文件候选 `ab4c604ee83f` 在隔离普通账号目录完成交互式首启、受信 HTTPS、包内前端资源、匿名拒绝、首次强制改密和同一状态目录重启。

Windows Server 2025 的候选 `77f2fd07266d` 通过普通用户的 NTFS、SQLite 事务文件、实例锁、监听和首启中断恢复。两个独立普通账户的夹具验证 8 个私有文件的读取、写入、删除和替换均被系统拒绝。完整 Windows 单文件以普通账号复用隔离状态启动，通过 HTTPS 就绪、包内资源、登录和强制改密验收。此前的失败定位为打包遗漏 `win32timezone` 与测试程序强制退出后文件释放滞后，修复后复验通过。Windows 11 原生双击首启及与授权远端夹具的联合验证仍待验收。[Windows Server 原生验收](https://github.com/wanguo99/codex-rc/actions/runs/48084726397/job/147542312169)

候选 `911c515d28ab` 通过 Linux 与 Windows Server 2025 原生构建，原有探针的 Vue、HTTPS/WSS、SQLite 和两个 SSH 通道用例均通过，探针内读取的前端摘要一致。Windows 完整包的普通账户验收也在同一轮复跑通过。修复为 Windows 构建统一纳入动态依赖，并让 SSH 使用已明示的认证方式。[双平台流水线](https://github.com/wanguo99/codex-rc/actions/runs/48089755653)

2026-12-09 的候选 `38af62350821` 在 Windows Server 2025 的普通账户下，从交互控制台无参数启动完整单文件并初始化全新隔离状态。夹具验证一次性密码、受信 HTTPS、内置前端、强制改密、绑定设备的 WSS 及错误设备拒绝，并确认同一目录和端口重启后可以用修改后的密码登录。Linux 全量回归执行 272 项，另外 8 项 Windows 专用用例在原生宿主执行。合成授权回归覆盖登记、手动连接、快捷重连和自动恢复。目标归属无法核验或设备地址成为本机地址时，拨号次数为零。双平台原生探针通过，包内前端摘要一致。[Windows 成品和私有状态验收](https://github.com/wanguo99/codex-rc/actions/runs/48166881803/job/147834281201) · [双平台流水线](https://github.com/wanguo99/codex-rc/actions/runs/48166881803)

Windows 11 x64 实机验收使用同一次构建的 `central-windows-2025` 产物，并核对产物内 `evidence.json` 的 SHA-256。测试在独立普通账户或虚拟机完成双击首启和改密，再用已核验公钥的远端合成 SSH/App Server 夹具完成目录和 WSS 联合验证。验收记录包含宿主系统构建号、候选提交、包摘要和通过结果。现网账号、生产库和真实 Codex 会话不参与该验收。

所有者确认暂时没有 Windows 11 x64 隔离环境，后续自动验证在 `verify/platform-*` 候选分支继续推进。Windows 11 实机、授权目标联合验收及跨平台候选发放单独记录，7002 继续沿用已验收的 Linux 发布。

### 7.5 P3 目标路径与工作台草稿

- 「复制终端恢复命令」读取同一授权目标的绑定及连接代次。Linux 使用固定 Unix Socket 和 Bash 引用，Windows 使用默认通道 `unix://` 和 PowerShell 引用，命令保留原始线程 ID。共享会话管理器只接收传输工厂，远端 Socket 由 SSH 适配器处理。Windows 原生 CLI 连接授权测试会话仍需实机确认。
- 会话目录按授权目标及完整路径分组。Windows 盘符根目录和分隔符按远端语义显示，已有折叠状态仍可读取。新建沿用目录 API 返回的原始路径，服务端按当前连接代次、当前账户目录和原生 `fs/getMetadata` 复核。
- 跨代次只暂存未发送文本，沿用当前标签页的 Web 身份及目标偏好接口签发的账户作用域。用户重新打开当前授权线程后，通过「恢复上次草稿」重新核验并取回。退出、撤权或账户变化清除暂存，附件随旧代次释放。

候选 `671558309bea` 已通过 Linux 和 Windows Server 2025 原生构建、两类 SSH 包内模拟握手、两类远程目录授权、普通 Windows 帐号首启及 Chromium 工作台专项，包内前端摘要相同。初次 Windows 目录用例将带换行的合成公钥直接传入配置，修正为部署所用的规范格式后复跑通过。 [双平台流水线](https://github.com/wanguo99/codex-rc/actions/runs/48184988458)

Linux 全量回归收录 281 项，执行 273 项。Windows 专用用例由原生任务执行，目录夹具修正后 29 项 Linux SSH 登记和目标访问回归通过。前端通过类型检查、生产构建、18 项领域用例、14 项会话状态用例、21 项分域用例，以及 Chromium、Firefox、WebKit 全量浏览器回归。身份请求审计与固定启动及交互性能夹具通过，v2 HTTP 和 WSS 契约生成结果一致。7002 的回环、局域网和 FRP HTTPS 入口通过只读检查。继续 P4 的隔离备份恢复演练。

### 7.6 P4 私有备份与跨宿主恢复

单文件沿用已有备份、校验、暂存、对账、密钥维护及离线管理员交接命令。快照与恢复先写入同一卷的私有暂存目录，完整校验后发布。目标目录已有数据时拒绝。Windows 凭据库轮换使用原生写穿透替换，密钥文件被占用时保留待轮换清单，关闭占用后使用原命令继续。Linux 保留原独占锁和目录同步。

恢复把未确认的操作保留为「结果未知」。对账接受同一操作由未确认转换为未知，仍核对操作、线程、所有者、设备和连接代次。权威库已经确认或拒绝该操作时保留隔离，由部署者重新核对。

两种方向的 CI 从独立原生宿主生成初始及最终合成快照。源作业退出后，目的端才开始导入并核对文件摘要、恢复隔离、撤权、操作记录和回退。Windows 用普通账户运行，文件占用用例持有真实 NTFS 文件句柄。跨宿主只传输临时测试数据及对应的合成恢复材料。 [跨宿主验收](https://github.com/wanguo99/codex-rc/blob/91c824d/.github/workflows/platform-recovery.yml)

候选 `ab8f5199dc56` 通过 Linux 到 Windows Server 2025 和反向的原生合成演练。验证并发在线备份、未提交状态隔离、已占用文件拒绝替换及轮换续做、权威源缺失、旧设备撤销、账号和绑定撤权、未知操作保留、回环归属复核和回退。首次 Windows 演练发现普通账户继承了启动者的 TEMP。校验临时目录改用当前 Windows 令牌所属的 Local AppData 后复跑通过。双平台完整包通过启动、HTTPS/WSS 及维护命令退出码核对。Linux 全量回归收录 281 项并执行 273 项，Windows 专用用例在原生作业运行。继续 P5 单文件候选，真实状态迁移仍需单独授权。 [双向恢复流水线](https://github.com/wanguo99/codex-rc/actions/runs/48186677967) · [双平台打包流水线](https://github.com/wanguo99/codex-rc/actions/runs/48186678030)

### 7.7 P5 单文件候选与旧标签页

候选流水线固定 P4 的 `ab8f5199dc56` 为本轮直接升级起点。构建机校验并保留旧指纹资源及已验证的压缩变体，将同一候选目录与公开 TOML 示例封装到两个平台。可执行文件的 `--package-info` 提供实际包内资源摘要及前序 Git 提交。流水线比对两端资源并产出候选二进制、`SHA256SUMS` 和构建记录，作为 Actions 产物。 [候选流水线](https://github.com/wanguo99/codex-rc/blob/91c824d/.github/workflows/portable-candidate.yml)

旧标签页用独立浏览器夹具保留已加载页面、Service Worker 与未发送草稿，再把源切换到候选资源。实测核对旧菜单首次加载的压缩响应、内容摘要、重连、新标签页版本和显式草稿恢复。原生单文件另在临时私有目录验证首次改密、已有设备的 HTTPS/WSS、同一数据库升级、旧资源及回退。

Ubuntu 22.04 的首次完整包启动复现了 SQLite 缺少 `unixepoch()`。Linux 构建固定并校验 SQLite 3.54.1 的官方源码，将编译库同时打入升级起点和候选包。候选构建读取可执行文件实际使用的 SQLite 版本。SQLite 仅在构建机编译，用户运行时使用包内版本。 [SQLite 官方下载与摘要](https://www.sqlite.org/download.html)

候选 `548bf66f3ca8` 通过 Ubuntu 22.04、Ubuntu 24.04 和 Windows Server 2025 x64 的原生首次启动、改密、同库升级、设备绑定 WSS、旧 JS/CSS 的 MIME 与 gzip/Brotli 以及回退。浏览器专项在 Chromium、Firefox 和 WebKit 验证旧标签页首次加载旧菜单、WSS 重连、显式草稿取回和新标签页版本。两份可执行文件使用同一份前端和同一 Git 模板字节，产物汇总校验通过。下载 `codex-rc-portable-candidate` 产物可取得两个可执行文件、`SHA256SUMS` 及构建证据。 [P5 候选与下载](https://github.com/wanguo99/codex-rc/actions/runs/48192243338#artifacts)

### 7.8 P6 Windows 可选能力

#### 同机 SSH

Windows RC 当前允许已核验的远端目标。未来的同机能力单独启用，首轮限定回环端点、机器本地普通账户和固定 Windows 代理。授权记录绑定 Web 用户 UUID、个人工作区、端点、部署宿主公钥、目标账户 SID 和默认控制通道。账户名称由当前 Windows 宿主按本地账户命名空间解析，使用 SID 比较。域账户、账户别名和重新创建的同名账户须分别处理。同机授权只随该机器的当前身份生效，迁移后重新核验。 [Windows OpenSSH 账户规则](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh-server-configuration)

登记、手动连接、使用保存凭据重连和自动恢复共用拨号前校验。先核对 Web 对象权限、当前 Windows SID、实际本机端点与可信公钥，再做 SSH 认证并打开固定代理。实机验收须证明 OpenSSH 登录后代理进程的实际令牌 SID 与授权一致，且原生协议能读到该账号的隔离测试会话。换公钥、换 SID、撤权、其他工作区和同名域账户均须拒绝。上线前保留关闭同机能力的开关及配置回退点。

#### Windows 服务托管

服务使用已创建的专用普通账户和显式私有状态目录；在该账户的交互终端先完成首启、改密和 TLS 校验。部署者为该账户授予服务登录权，由 Windows 服务控制管理器保存宿主凭据。运行程序复用前台入口的配置解析、HTTPS 监听、私有目录及实例锁，校验运行令牌与目录所有者。服务状态在监听和就绪完成后进入 `RUNNING`，收到停止请求后进入 `STOP_PENDING` 并触发现有服务的优雅退出，释放监听和实例锁后报告 `STOPPED`。安装与删除只作用于独立的 RC 服务条目。 [Windows 服务状态迁移](https://learn.microsoft.com/en-us/windows/win32/services/service-status-transitions)

| 验收项 | 自动覆盖与启用门槛 |
| --- | --- |
| Windows 宿主授权回归 | 合成用例覆盖旧 Linux 同账号授权在 Windows 被拒、已保存的 Windows 目标变为本机地址后手动和自动拨号为零，以及恢复为远端后重新核验并建立新代次。 |
| Windows 托管基础 | 普通令牌、NTFS 私有 ACL、同目录互斥、退出与重启由原生作业验证。令牌负例包含管理员组和系统 SID。 |
| 同机专项 | 待在授权 Windows 宿主验证系统本地账户 SID、SSH 登录令牌和共享后台联合证据，随后单独启用。 |
| 服务专项 | 待在授权 Windows 宿主验收 SCM 服务身份、开机恢复、显式目录、停止状态机、文件句柄与数据库一致性，再决定是否交付该选项。 |

候选 `99e243e640aa` 通过 Windows Server 2025 普通账户的令牌 SID 与本地账户 SID 核对。管理员组及系统 SID 的拒绝用例、已保存凭据迁移至本机后禁止拨号的用例通过。Linux 全量回归收录 284 项，执行 275 项。P6 已交付设计和现有边界的自动验收。Windows 同机 SSH 和 SCM 托管为待实现及实机验收项，当前候选以普通账户前台启动。 [Windows 宿主策略流水线](https://github.com/wanguo99/codex-rc/actions/runs/48189010523)

### 7.9 主线集成与 Linux 开发接手点

2026-12-09，所有者决定将既有跨平台候选纳入主线，后续优先维护 Linux Central。局域网 GitLab `archive/cross-platform` 保留候选 `45701f9`。主线集成保留工程文件上传，并纳入账户隔离的草稿恢复、远端终端恢复命令、备份与恢复一致性及候选构建脚本。各阶段历史验证仍对应上文列出的候选版本。[当前工作交接](enterprise-refactor-work-plan.md#当前接手点)

Linux 集成回归执行并通过 279 项后端用例，另外 9 项适用于 Windows 原生宿主。严格类型检查、生产构建、体积预算、21 项前端分域、完整 Chromium 浏览器套件以及 Firefox 和 WebKit 的目标路径与草稿恢复专项通过。隔离的 Linux 单文件通过交互首启、首次改密、可信 HTTPS/WSS 和同目录重启。HTTP v2 与事件契约重新生成后保持一致。

Windows 后续工作暂缓。恢复时先处理 Runner 状态目录上级 ACL 检查失败，再在普通 Windows 11 x64 环境验证单文件首启、GUI 安装和卸载、授权远端联调与原生 CLI 恢复。Windows 同机 SSH、SCM 服务托管以及 Windows 目标工程文件上传各自保留专项验收。实际发布版本见部署交接。[GitLab Windows 失败作业](http://192.168.10.246:8080/ssdc/bsp/codex-rc/-/jobs/187) · [7002 部署交接](usr-local-deployment-handoff.md)
