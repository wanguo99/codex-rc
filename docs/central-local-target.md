# Central 统一工作台的本机运行环境

Central 工作台的侧栏提供「连接管理」。普通用户管理自己的「远程（SSH）」环境。启用本机支持后，配置绑定的管理员还可以打开「本机（Local）」，查看连接状态、连接本机并查看会话。两种连接共用 Central 的目标 ID、设备授权、WebSocket 事件、审批和审计。

## 启用本机接入

在当前服务账号的私有 Central TOML 中增加本机配置。下面的占位值由部署者根据已核验的现有服务配置替换。

```toml
mode = "central"
config_dir = "./central"
port = 7002
local_enabled = true
local_owner_user_id = "<Central Web 用户 UUID>"
local_socket = "<当前服务 Linux 账号的绝对 Socket 路径>"
# 合并部署迁移时填写旧 Local SQLite 路径。
# local_session_db = "<旧 Local SQLite 路径>"
# 旧部署配置了 thread_allowlist 时，完整复制该会话允许列表。
# local_thread_allowlist = ["<允许的原始 threadId>"]
```

继续沿用原来的 TLS、监听地址和 HTTPS 来源配置。网页用户 UUID 须对应获准的 Central 管理员。旧配置只有所有者和 Socket 时视为已启用本机支持。设置 `local_enabled = false` 可关闭本机支持。启用本机配置时，Central 数据库升级到 v19。程序会校验 Unix Socket 文件和连接对端的 Linux UID。切换后，由该管理员在「连接管理 → 本机（Local）」点击「连接本机」。有有效 Web 登录时，已连接的本机环境可持续监控事件。RC 服务重启或 Socket 断线后，可在同一处恢复连接。移除操作只撤销 RC 的目标和工作台数据。

已有已核准 SSH 绑定需要先配备可信所有权清单。本机预留项必须匹配该网页账号、工作区、当前 Linux 账号和 Socket。已有 SSH 记录指向同一 Socket 时，先核对重复绑定。未核准的申请继续等待原有核准流程。

## SSH 自助接入

将 `ssh_direct_only` 设为 `true` 后，启动时自动使用系统 Ed25519 主机公钥核验 `127.0.0.1:22`。其他地址和端口从运行服务的 Linux 账号的 `~/.ssh/known_hosts` 读取。支持明确的 IP 记录及 OpenSSH 哈希记录。已有的 `ssh_known_hosts` 可作为可选的额外配置文件。个人文件变化在重新载入服务后生效。

用户在「连接管理 → 远程（SSH）」填入地址、端口、Linux 用户和密码或私钥。服务确认主机公钥、SSH 账号和 Codex Socket 后直接登记。回环和使用同一本机公钥的地址会核对 Linux UID，服务账号的会话只通过管理员本机授权开放。已有独立所有权清单的部署还会执行清单的归属检查。

## 旧 Local 数据迁移

1. 用旧 combined 流程制作双库加密恢复点并完成校验。保留链接到该构建的启动配置，使用私有副本演练 Central v19。
2. 把旧 Local 数据库作为只读迁移源，保留原会话允许列表。新服务会锁住旧数据库目录，避免同时启动旧 Local 写入。部署时保留原 Linux 服务账号。
3. 本机连接后，服务根据已验证的原生 Codex 账号导入对应的标签、置顶、隐藏、手工顺序和已读状态。使用原始 threadId 定位会话。手工分组改为工作台按目录分组。若 Central 已存在同一目标和原生账号的偏好，则保留 Central 的值。
4. 旧共享登录设备上的操作 ID 按原网页用户迁入。历史记录缺少可验证的会话归属，所以未决项在运行环境内以操作 ID 提供人工核对。核对前阻止本机写操作。若旧库存在无法归属的未决项，添加本机会停止，并提示到原部署核对。核对后仍保留旧操作 ID 的防重放记录。
5. 用户用现有 Central 账号登录，按需在工作台重新启用通知。旧 Local 的登录令牌、SSH 凭据和推送订阅保留在迁移备份里。Central 网页账号及现有 Central 配置沿用原数据库。

## 验收与回退

```sh
PYTHONPATH=backend .venv/bin/python -B scripts/verify-dual-mode.py \
  --local-release . --central-release . --combined --unified-local
```

脚本在临时私有目录、回环 HTTPS 和合成 Unix App Server 上验证。上线后核对 LAN/FRP HTTPS、Central 默认登录、旧入口地址打开统一工作台、获授权账号看见本机条目、未授权账号只看到自己的目标。真实本机绑定和会话操作使用另行授权的验收窗口。两条真实环境申请按原状态保留。

发生回退时，先核对切换后新增的 Central 写入和未决操作，再使用切换前成对的双库恢复点和对应构建。旧构建读取的是其支持的旧数据库版本。共享 Codex Daemon 独立于 RC 服务切换。


## Standalone Central 的同服务账号 SSH 接入（可选）

若部署者不希望启用 Local，但需要通过 SSH 访问当前服务 Linux 账号的 Codex，允许以以下三项同时配置的方式显式授予一个 Web 所有者。必须开启 `ssh_direct_only` 且禁用 Local，端点的公钥必须匹配本机 SSH Ed25519 主机公钥；仍通过 SSH 完成实际认证和原生共享后台验证。

```toml
mode = "central"
local_enabled = false
ssh_direct_only = true
# 以下均为部署者依据已验证目标填写的占位值。
self_ssh_owner_user_id = "<Web 所有者 UUID>"
self_ssh_endpoint = "127.0.0.1"
self_ssh_socket = "<已核验的固定绝对 Socket 路径或原生别名>"
```

服务校验目标的 SSH 用户确为当前服务 UID 及用户名、目标所有者和工作区匹配、SSH 公钥与端点匹配、Socket 为服务账号拥有且其他用户不可写。原生 CLI 的固定别名必须由服务账号所有、解析到启动时固定的规范 Socket；SSH 传输使用规范路径，数据库保留原绑定与凭据 AAD，不重建目标。别名改变、错误端点、错误所有者、失效凭据或撤权均拒绝，不自动降级或扩大授权。移除三项配置并重启 RC 即关闭此能力；不停止共享 Codex Daemon。该授权不赋予 Web 管理员身份，不开放通用 Shell 或任意 RPC。
