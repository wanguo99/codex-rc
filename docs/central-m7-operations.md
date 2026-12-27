# 安全、容量与运维

## 1. 安全边界与诊断

本阶段不改变 SSH 出站目标审批、固定主机身份、受限 StreamLocal 通道、Web 身份和对象授权。平台管理员仍然不能读取其他用户的会话；不提供通用 JSON-RPC 转发。独立交互终端默认关闭，启用后仅授权用户可主动打开其目标账号的 SSH Shell。安全复核使用本仓库合成测试与隔离 App Server，未对真实用户会话发送指令或进行永久删除。

- 连接：不设单个 Web 账号的在线连接数上限，每账号可登记 128 个 SSH 目标，全进程共用 128 个在线名额（含正在登记的连接）。新增连接验证每账号每 5 分钟最多 4 次，限流时显示预计等待秒数；SSH-L1 后健康连接在有效授权及本人有效 Web 登录期间保持，不再按业务闲置释放；链路丢失仅按[授权恢复条件](session-authentication-refactor.md#32-目标连接状态独立)重新验证。
- 目录、消息、控制和交互详情共用一组并发限额。仅从已同步状态生成的 `pending` 与 `active-threads` 共用另一组，历史读取排队时仍可核对待处理请求和活跃会话。两组各自最多同时读取每目标 4 个、每用户 12 个、每进程 32 个。两组都核对登录身份、目标访问权和连接代次，取消及异常均归还配额。`inFlightReads` 为两组在相应范围内的合计。
- 读取并发已满时返回 HTTP 429 和 `Retry-After: 1`。工作台对指定的只读 GET 最多追加两次尝试。浏览器离开时，服务端收到 HTTP 断开通知便释放对应的目标目录、消息、消息时间或执行详情读取。共享目录页仍有其他读者时继续读取，取消读取不会中断原生任务。详见[读取异常诊断](operational-monitoring.md#workspace-read-pressure)。
- 交互详情、操作记录和写入所需的实时原生账号核验与模型、额度的缓存查询分开执行。每个连接最多并行 4 项实时核验，每次仍查询原生账号。连接代次改变或较旧的核验与更新的账号证据冲突时拒绝使用旧结果。交互详情的核验超时返回 503，不提供请求正文和可提交的版本。已撤权的请求仍会被拒绝。
- Web 请求：每浏览器设备每分钟 600 次，同一 RC 用户总计每分钟 1800 次。WebSocket：每设备 4、每用户 12、进程 64，慢客户端超时关闭；事件只发布本用户的连接版本快照。
- `GET /api/v2/diagnostics` 必须登录且已设置新密码，仅提供请求用户拥有的目标 ID、在线状态及读取/连接/事件预算，不返回 SSH 地址、Socket、其他用户、会话内容或密钥。服务 live/ready 不依赖某个目标在线。
- RPC 发送/断线竞态释放孤立响应 Future，不改变写入未知状态的语义。不存在断线自动重复写入或自动审批。
- 日志及审计使用动作、结果和内部对象标识；日志不应开启底层 SSH 密钥或 App Server 消息正文调试。
- 凭证库错误密钥及撤销拒绝访问；专用目标 SSH 私钥采用已有候选验证、确认后替换的轮换流程。失败不破坏旧凭证。

历史 M7 验收时的 `npm audit` 与 `pip-audit -r requirements.lock --no-deps` 均没有返回已知漏洞，`pip check` 通过。依赖数据库不是完整安全保证；独立第三方复核仍是正式发布门槛，不以开发者自查代替。

## 2. 安装

Linux 部署统一使用单文件 `codex-rc`。使用[安装指南](getting-started.md#单文件候选)完成首次启动和 systemd 用户服务，默认端口 6202。源码构建交付相同的可执行文件；已退役旧 `install/update/rollback` 源码部署命令。维护部署使用[统一发布入口](shared-release.md)，只在验证通过后清理旧程序。不修改 Codex Daemon、sshd 或 FRPC，也不并行启动争用端口或数据库的实例。

## 3. 私有备份与恢复

```sh
codex-rc backup
codex-rc verify-backup --backup-dir <私有快照目录>
codex-rc stage-restore --backup-dir <私有快照目录> --dry-run
```

备份在服务私有目录下建立权限为 0700 的 `backups`，在线 SQLite backup API 生成一致性快照，限时完成。快照内只有 0600 的数据库、manifest 与 AES-GCM 加密的 key-envelope；恢复密钥 backup-key（首次显式备份生成）单独保留于私有配置根目录，**不放入快照包**。请将恢复密钥另行保存在可信离线密钥保管处；没有它就不能恢复快照。不得上传到仓库、网盘公开链接或日志。数据库本身包含密码哈希、加密后的凭证及环境元数据，同样属私密数据。

`verify-backup` 验证摘要、schema、SQLite quick_check、外键和 Vault key marker，并在临时隔离目录实际恢复和迁移；完成后删除临时副本，绝不覆盖活动库。可通过 `--recovery-key` 明确指定另一份私有恢复密钥。备份后会自动执行此演练，失败不发布快照。

如获授权恢复，可用 `stage-restore --backup-dir <快照> --restore-dir <尚不存在的私有目录>` 准备新目录。恢复工具不启动服务、不会写入旧配置，撤销恢复副本的所有已有 Web 登录与通知授权，取消未完成密钥候选，将未确认的操作标记为 unknown。随后必须人工核对快照后发生的用户/目标授权撤销、安装 TLS 配置并确认切换及回退方案。不能把阶段恢复误当成完整迁移。TLS 证书/密钥、服务环境文件以及恢复密钥需由操作者独立保管。实际生产恢复和公网切换未执行。

<a id="offline-schema-22"></a>
<a id="offline-schema-23"></a>

### 从 schema 21 至 24 离线升级至 25

版本 25 将 SSH 绑定唯一索引按工作区和 Web 所有者隔离。保留原目标、主机公钥和加密凭据，第二个账号仍需自己添加和认证。独立 Socket 清单仍要求指定所有者。版本 24 增加浏览器登录表。升级时请同时保全主库以外的偏好库、通知、更新配置和备份目录。

版本 22 新增操作执行者和有序批次记录。版本 23 新增按工作区、所有者和目标隔离的恢复策略表，旧目标没有策略记录，不自动启用扩展恢复。Web 服务拒绝在启动时修改旧库。普通发布入口也会拒绝跨版本切换。以下是授权维护窗口内的离线流程，另见[实际维护部署记录](usr-local-deployment-handoff.md#schema22-deployment)。在维护前通知用户保存草稿，确认持有有效密码及可用的管理员恢复渠道。

#### 简化流程

公开 v0.0.4 的在线更新器要求数据库版本与安装包相同。请在独立 SSH 或本机终端操作，RC 内置终端会随服务停止而断开。使用服务所属的普通账号，先核对新程序的 `--help` 含有 `prepare-upgrade`。公开的 v0.0.5-rc.1 尚无此命令。已运行 schema 25 的安装照常更新，不执行本节。

保存草稿，确认没有在途操作，保留原程序、私有配置、证书、完整数据目录和恢复密钥。只停止 RC，保持原库停写到切换完成。将 `SOURCE` 设为旧状态目录、`NEW_PRIVATE_DIR` 设为旧目录之外尚不存在的新目录，两者均使用绝对路径。以下命令在解压并校验后的新版目录运行。

```sh
./codex-rc prepare-upgrade --data-dir "$SOURCE" --restore-dir "$NEW_PRIVATE_DIR"
```

此命令锁定旧实例目录，创建并验证主库备份，在独立副本上迁库并核对授权。旧个人偏好库如存在，会随已提交的 WAL 数据一起复制到新目录。返回的 `backup` 是旧目录下 `backups/` 内的主库快照名，`personalCopied` 表示是否复制了独立个人库。主库快照不包含个人库、TLS、服务配置、推送和独立更新器文件，请单独保全。旧库不会被升级。服务仍在运行、存在未完成提交、目标目录已存在或有授权差异时，不发布副本。停用账号仍有关联授权时应人工核对，切勿为了通过检查而启用账号或撤销绑定。

确认命令成功、`sourceSchema` 和 `schema` 符合预期、`authorization` 为 `isolated`、`conflicts` 为空且 `changes` 各项均为零后，由操作者执行下方分步流程的**第 4 步至第 6 步**。若中间重启过旧服务或恢复过写入，请重新准备另一份副本。最终授权核验不会同步后续个人偏好变化。

#### 分步流程

1. 用私有绝对路径设置 `OLD_RC`、`NEW_RC` 和原状态目录 `SOURCE`，确认没有指向别处的配置或环境变量。保留旧程序、原库、配置与独立恢复密钥。停止受理新写入，核对 RC 在途操作，只停止使用该库的 RC 服务。不要停止 SSH、FRPC 或共享 Codex 后台。
2. 用旧程序创建最终快照。将命令输出的目录名作为 `SNAPSHOT_NAME`。以新程序验证，再在一次性私有目录试升级。密钥独立存放时，给读取快照的命令指定 `--recovery-key`。每一步出错都应停止。

```sh
"$OLD_RC" backup --data-dir "$SOURCE"
SNAPSHOT="$SOURCE/backups/$SNAPSHOT_NAME"
"$NEW_RC" verify-backup --data-dir "$SOURCE" --backup-dir "$SNAPSHOT"
"$NEW_RC" stage-restore --upgrade-schema --dry-run --data-dir "$SOURCE" --backup-dir "$SNAPSHOT"
```

3. 把 `NEW_PRIVATE_DIR` 设为与原库分离、尚不存在的私有目录。恢复仅写入新副本。先检查隔离状态，再与停写的原库比对授权撤销记录和操作历史。源库缺少撤销账本、快照损坏、密钥不匹配或存在冲突时，保留原库并停止切换。

```sh
"$NEW_RC" stage-restore --upgrade-schema --data-dir "$SOURCE" --backup-dir "$SNAPSHOT" --restore-dir "$NEW_PRIVATE_DIR"
"$NEW_RC" reconcile-restore --restore-dir "$NEW_PRIVATE_DIR" --inspect
"$NEW_RC" reconcile-restore --data-dir "$SOURCE" --restore-dir "$NEW_PRIVATE_DIR"
```

4. 人工确认比对通过且已获切换授权后，显式释放副本的恢复隔离。此命令不启动服务。

```sh
"$NEW_RC" reconcile-restore --data-dir "$SOURCE" --restore-dir "$NEW_PRIVATE_DIR" --apply
```

5. 独立安装 TLS 和服务配置，确认新版只使用新目录。运行配置检查，再验证 HTTPS、登录、WSS 与旧凭据失效。恢复时撤销旧浏览器设备和 Web 登录，清除未完成的候选凭据、账户票据、自助恢复码和辅助问题。账号密码、已验证的 SSH 绑定和已保存的加密凭据单独核对。用户重新登录后，曾启用自助找回的账号需前往「用户资料 → 找回设置」重新设置。原未确认操作转为 `unknown`，按原 ID 核对，禁止自动重放。
6. 仅当新副本尚未接收需保留的业务写入时，可停下新版 RC，让旧程序使用原库和原配置回退。若已有新写入，先停写并保全两份数据，人工核对差异。禁止把旧程序指向升级后的库，禁止用新副本覆盖原库。

## 4. 合成压力与长稳

`scripts/soak-asgi.py` 创建独立临时 SQLite、合成 RC 用户和只读协议模拟器，通过 FastAPI ASGI HTTP/WS 访问真实 v2 路由。所有目标故意含相同裸 threadId；每次检查响应归属以及跨用户拒绝。模拟目标断连、代次变化、会话旧代次操作拒绝、设备撤权、运行时重启；不连接实际 SSH/Codex，也不产生真实任务。10 个逻辑浏览器客户端是 HTTP/WS 模拟，不是 10 个真实浏览器进程；交互浏览器回归另行通过 Chromium/Firefox/WebKit。

```sh
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 90 --fault-interval 30 --restart-every 1 --result .local/asgi-smoke.json
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 86400 --result .local/asgi-24h.json
```

版本 2 报告按目标、连接代次、控制版本和设备核对注入的通知。精确匹配才计入事件延迟，突发合并单列覆盖，初始帧和重复帧不充当样本。目录及消息按客户端区分有效结果、空页、计划故障与意外错误。P95 取最近秩，空样本为 `null`。业务请求与事件各保留最近 10,000 个样本，资源观测窗口为 4,096，另记全程数量。详见[当前短测](commercial-p0-verification.md#measurement)。

正式 72 小时测试需先完成相同干净构建、主机与负载的 24 小时基准，再用 `--after-baseline` 指定完整报告。前序须在 24 小时内结束，必须有真实计时和足够的逐设备样本。每客户端最少精确匹配数为两倍的 `max(1, floor(时长秒 / 30))`，还需同时满足[读取样本、故障、汇总及构建检查](../scripts/soak_evidence.py)。本轮未启动长稳。

5 用户、10 目标、1000 条合成元数据与 10 HTTP/WS 客户端，报告目录首屏、聊天、事件快照 P95、RSS 峰值、CPU 时间、隔离检验及故障次数。运行时重启是合成连接管理器关闭、重新验证，不是假称宿主机或正式服务重启。短时成功只证明当前样本，不替代规定的 24 小时基准与最终候选 72 小时长稳。

**旧版观测口径，仅作历史参考。** 最近一次 90 秒压力短测（包含一次连接管理器全量重连）：实际 91.21 秒、目录 468 次、消息 460 次、事件快照 36 次、跨用户检查 36 次、断连恢复 1 次、撤权 2 次、旧代次操作拒绝 11 次，0 错误。目录/消息/事件 P95 分别 558.53/52.32/245.18 ms，RSS 峰值 94.41 MiB，进程 CPU 时间 27.42 秒。此前测试发现的合成重认证竞态及断线 RPC Future 清理问题已修复并复测。

自动化：最终 171 项 Python 完整回归、Ruff、OpenAPI 及生成类型、Vue 构建和 Prettier 检查通过，安装版 Codex 的隔离 SSH StreamLocal 及原生代理只读核验通过。长稳和独立复核暂未关闭。
