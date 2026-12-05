# Central 统一工作台的本机运行环境

Central 是统一的登录、会话和运行环境入口。「运行环境 → 添加运行环境」中的「本机（Local）」使用服务进程的 Linux 身份打开固定的 Codex Unix Socket。「远程（SSH）」继续按已核准的主机身份及目标账号连接。两者共用 Central 目标 ID、设备授权、WebSocket 事件、会话审批、通知和审计。浏览器提交本机连接时只发送操作 ID。

获授权账号也可以直接点工作台工具栏的「本机（Local）」。按钮连接本机或打开已连接的本机目录。“运行环境”面板显示连接进度和错误。打开本机目录后，可以搜索原会话名称或 Thread ID。

## 启用本机接入

在当前服务账号的私有 Central TOML 中增加本机配置。下面的占位值由部署者根据已核验的现有服务配置替换。

```toml
mode = "central"
config_dir = "./central"
port = 7002
local_owner_user_id = "<Central Web 用户 UUID>"
local_socket = "<当前服务 Linux 账号的绝对 Socket 路径>"
# 合并部署迁移时填写旧 Local SQLite 路径。
# local_session_db = "<旧 Local SQLite 路径>"
# 旧部署配置了 thread_allowlist 时，完整复制该会话允许列表。
# local_thread_allowlist = ["<允许的原始 threadId>"]
```

继续沿用原来的 TLS、监听地址和 HTTPS 来源配置。对现有 combined 部署，Web 用户 UUID 应采用旧组合配置里的 `local_owner_user_id`。启用本机配置时，Central 数据库升级到 v19。程序会校验 Unix Socket 文件和连接对端的 Linux UID。切换配置后，由绑定的网页账号主动点击「添加并连接本机」。有有效 Web 登录时，已连接的本机环境可持续监控事件。RC 服务重启或 Socket 断线后，可点「连接本机」恢复。移除操作只撤销 RC 的目标和工作台数据。

已有已核准 SSH 绑定需要先配备可信所有权清单。本机预留项必须匹配该网页账号、工作区、当前 Linux 账号和 Socket。已有 SSH 记录指向同一 Socket 时，先核对重复绑定。未核准的申请继续等待原有核准流程。

## SSH 自助接入

将 `ssh_direct_only` 设为 `true` 并通过 `ssh_known_hosts` 指定可信主机公钥。用户在「运行环境」填入地址、端口、Linux 用户和密码或私钥。服务校验主机公钥、SSH 账号和 Codex Socket 后直接登记并连接，无需逐个审批。历史申请可以用原信息填写连接表单。

同时启用 Local 时，可信主机文件须包含本机回环 SSH 主机密钥，用于识别同主机别名。运行服务的 Linux 账号使用「本机（Local）」。本机的其他 Linux 账号可以通过 SSH 验证后接入。已有独立所有权清单的部署继续执行该清单的归属检查。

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
