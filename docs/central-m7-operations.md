# M7 安全、容量及双模式运维

## 1. 安全边界与诊断

本阶段不改变 SSH 出站目标审批、固定主机身份、受限 StreamLocal 通道、Web 身份和对象授权。平台管理员仍然不能读取其他用户的会话；不存在任意 JSON-RPC 或 Shell 转发。安全复核使用本仓库合成测试与隔离 App Server，未对真实用户会话发送指令或进行永久删除。

- 连接：每用户最多 4 个连接，进程最多 32 个；已有空闲释放和重新连接验证。
- 目录、消息、控制及交互读取共享预算：每目标最多 4 个，每用户最多 12 个，进程最多 32 个，超限 429；取消及异常归还配额。
- Web 请求：每浏览器设备每分钟 600 次，同一 RC 用户总计每分钟 1800 次。WebSocket：每设备 4、每用户 12、进程 64，慢客户端超时关闭；事件只发布本用户的连接版本快照。
- `GET /api/v2/diagnostics` 必须登录且已设置新密码，仅提供请求用户拥有的目标 ID、在线状态及读取/连接/事件预算，不返回 SSH 地址、Socket、其他用户、会话内容或密钥。中心 live/ready 不依赖某个目标在线。
- RPC 发送/断线竞态释放孤立响应 Future，不改变写入未知状态的语义。不存在断线自动重复写入或自动审批。
- 日志及审计使用动作、结果和内部对象标识；日志不应开启底层 SSH 密钥或 App Server 消息正文调试。
- 凭证库错误密钥及撤销拒绝访问；专用目标 SSH 私钥采用已有候选验证、确认后替换的轮换流程。失败不破坏旧凭证。

依赖检查：本次锁定版本的 `npm audit` 与 `pip-audit -r requirements.lock --no-deps` 均没有返回已知漏洞，`pip check` 通过。依赖数据库不是完整安全保证；独立第三方复核仍是正式发布门槛，不以开发者自查代替。

## 2. 两种安装模式

默认仍是 local，central 必须显式指定：

```sh
scripts/codex-rc install --mode local --dry-run
scripts/codex-rc install --mode central --dry-run
scripts/codex-rc install --mode central --build-only
scripts/codex-rc doctor --mode central
```

| 项目 | local | central |
| --- | --- | --- |
| 默认端口 | 6201 | 6202 |
| 用户服务 | codex-rc.service | codex-rc-central.service |
| 发布目录（相对 XDG_DATA_HOME） | codex-rc | codex-rc-central |
| 可选 systemd 配置文件 | ~/.config/codex-rc/service.env | ~/.config/codex-rc/central/service.env |
| 启动参数 | --mode local | --mode central |
| 健康接口 | /api/v1/health/ready | /api/v2/health/ready |

安装从已提交的 Git 源码构建并测试，不修改现有 Codex Daemon、sshd 或 FRPC。构建验证不会注册或启动服务；生产安装、更新及回滚以同一模式独立进行。启动前核对端口和 TLS，模式冲突拒绝启动。doctor 检查当前进程环境指定的配置；若服务使用独立 EnvironmentFile，应在相同配置环境核对。禁止两个实例争用同一端口或数据库。

## 3. 私有备份与恢复

```sh
scripts/codex-rc backup --mode central
scripts/codex-rc verify-backup --mode central --backup-dir <私有快照目录>
scripts/codex-rc stage-restore --mode central --backup-dir <私有快照目录> --dry-run
```

备份在 central 私有目录下建立 0700 的 backups，在线 SQLite backup API 生成一致性快照，限时完成。快照内只有 0600 的数据库、manifest 与 AES-GCM 加密的 key-envelope；恢复密钥 backup-key（首次显式备份生成）单独保留于私有配置根目录，**不放入快照包**。请将恢复密钥另行保存在可信离线密钥保管处；没有它就不能恢复快照。不得上传到仓库、网盘公开链接或日志。数据库本身包含密码哈希、加密后的凭证及环境元数据，同样属私密数据。

`verify-backup` 验证摘要、schema、SQLite quick_check、外键和 Vault key marker，并在临时隔离目录实际恢复和迁移；完成后删除临时副本，绝不覆盖活动库。可通过 `--recovery-key` 明确指定另一份私有恢复密钥。备份后会自动执行此演练，失败不发布快照。

如获授权恢复，可用 `stage-restore --mode central --backup-dir <快照> --restore-dir <尚不存在的私有目录>` 准备新目录。恢复工具不启动服务、不会写入旧配置，撤销恢复副本的所有已有 Web 登录与通知授权，取消未完成密钥候选，将未确认的操作标记为 unknown。随后必须人工核对快照后发生的用户/目标授权撤销、安装 TLS 配置并确认切换及回退方案。不能把阶段恢复误当成完整迁移。TLS 证书/密钥、服务环境文件以及恢复密钥需由操作者独立保管。实际生产恢复和公网切换未执行。

## 4. 合成压力与长稳

`scripts/soak-central.py` 创建独立临时 SQLite、合成 RC 用户和只读协议模拟器，通过 FastAPI ASGI HTTP/WS 访问真实 v2 路由。所有目标故意含相同裸 threadId；每次检查响应归属以及跨用户拒绝。模拟目标断连、代次变化、会话旧代次操作拒绝、设备撤权、运行时重启；不连接实际 SSH/Codex，也不产生真实任务。10 个逻辑浏览器客户端是 HTTP/WS 模拟，不是 10 个真实浏览器进程；交互浏览器回归另行通过 Chromium/Firefox/WebKit。

```sh
PYTHONPATH=backend .venv/bin/python -B scripts/soak-central.py --seconds 90 --fault-interval 30 --restart-every 1 --result .local/central-smoke.json
PYTHONPATH=backend .venv/bin/python -B scripts/soak-central.py --seconds 86400 --result .local/central-24h.json
```

5 用户、10 目标、1000 条合成元数据与 10 HTTP/WS 客户端，报告目录首屏、聊天、事件快照 P95、RSS 峰值、CPU 时间、隔离检验及故障次数。运行时重启是合成连接管理器关闭、重新验证，不是假称宿主机或正式服务重启。短时成功只证明当前样本，不替代规定的 24 小时基准与最终候选 72 小时长稳。

最近一次 90 秒压力短测（包含一次连接管理器全量重连）：实际 91.21 秒、目录 468 次、消息 460 次、事件快照 36 次、跨用户检查 36 次、断连恢复 1 次、撤权 2 次、旧代次操作拒绝 11 次，0 错误。目录/消息/事件 P95 分别 558.53/52.32/245.18 ms，RSS 峰值 94.41 MiB，进程 CPU 时间 27.42 秒。此前测试发现的合成重认证竞态及断线 RPC Future 清理问题已修复并复测。

自动化：最终 171 项 Python 完整回归、Ruff、OpenAPI 及生成类型、Vue 构建和 Prettier 检查通过，安装版 Codex 的隔离 SSH StreamLocal 及原生代理只读核验通过。长稳和独立复核暂未关闭。
