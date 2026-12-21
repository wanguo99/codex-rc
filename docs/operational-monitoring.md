# 运行诊断与告警（阶段 6.3）

适用 Linux 的 Central-only 部署。该功能是**只读运维检查**，不新增公网管理或指标端点，不触发 SSH 连接、不接管 Codex、不修改审批或操作结果。监测报告由服务所属 Linux 账号执行；平台 Web 管理员不会因此获得其他用户的会话或全局指标。

## 检查方式

使用与运行服务相同的部署配置执行：

```bash
codex-rc monitor -c /etc/codex-rc/central.toml
```

路径仅为示例，现网统一目录部署可使用实际 Central TOML；配置读取保持服务启动的环境变量优先级。命令不启动服务。输出固定字段 JSON，无会话、账号、主机地址、路径、凭据或进程 ID。退出码 0 表示本次未触发告警，1 表示发现告警或检查不可用，2 表示参数错误。独立采样可通过维护者配置的定时任务或监控采集器每 60 秒运行，使用命令的退出状态及 `alerts` 进行去重告警；不自动重启、不自动恢复、不自动发送到第三方。不要把私有运行时 JSON 文件开放为 Web 静态资源。

`--backup-hours`（默认 24 小时）和 `--certificate-days`（默认 30 天）指定告警阈值；`--backup-dir` 可指定同类型备份的私有目录。默认检查 Central 私有目录下的 backups。备份时效使用已发布、名称带生成时间的备份产物，忽略不完整的 Central 目录、临时路径、软链接及未来时间异常。该指标**不是**完整性或可恢复性证明，仍须定期运行既有 verify-backup/恢复演练；不将其他格式或迁移前快照当作当前模式日常备份。

服务每 15 秒以原子替换方式在其私有状态目录生成 `operational-central.json`，权限 0600。报告核对采样时间（45 秒内）与 Linux 实例锁持有者，无法获得有效观测时不输出旧统计。空闲 WSS 仍执行授权与版本核验，因此无会话变化不会被误报为停止投递；服务端超过 10 秒未推进的事件流或共享 feed 记录为疑似停滞。采样报告包括当前连接和读取数量及本进程累计事件发送失败次数（观察增量而非把累计值当成当前故障）。正常主动断开、未曾接入的登记环境、撤权不算目标故障。Central 只读统计每个未禁用目标最近一次非预期连接失败；未核对 unknown 和旧 Local 导入账本分别计数并汇总，不会更新任何记录。

公开 live/ready 语义不变，Central 有已初始化管理员即可 ready。设备离线或扫描异常请看私有监控。登录后的 `/api/v2/diagnostics` 按所有者返回可见目标的连接、请求预算、`scan` 和 `operations`。`scan` 单独报告最近成功时间、过期、错误分类、退避及降级。`operations` 包含目标的去重容量、剩余数量及最老未决时长。账号不可核实时部分值为 `null`，不得当作零。

私有运行报告增加 `staleScans`、`degradedScans`、`scanRecoveries`、`nativeAttachments`、`pendingDuringAttach`、`resolvedRequests`、`transcriptResets`。它们是扫描、附加、解决及正文重置统计，不包含会话文本。

<a id="workspace-read-pressure"></a>

## 工作台读取异常

工作台对普通会话 GET 分配读取名额，每页同一目标最多 3 个、全页最多 9 个。额度和消息时间在该目标已有 2 个读取时让路。等待可取消，实际发送前再次检查登录代次。该调度只约束当前页面。多个前台页面、设备和其他客户端仍会共享服务端限制。

页面隐藏时暂停由实时变更触发的目录和待处理刷新、交互卡片定时读取及消息时间补查。保留授权变更、连接代次失效和在途操作回执。回到前台先核对连接，补查待处理和控制状态。持续变更时合并待处理刷新，跳过已经被完整快照覆盖的版本。实时正文仍经原 WebSocket 发送。

待处理列表和活跃会话读取已同步的状态，不与慢历史查询争用读取名额。若网页持续显示「待处理列表未更新」，先看设备名和原因，再按时间查 RC 服务日志中的 `Workspace read failed`。不用开启访问日志或记录会话正文。

| 记录 | 含义和处理 |
| --- | --- |
| `view=pending_index` 或 `view=active_threads` | 分别对应待处理列表和活跃会话。对照 `threads`、`transcript` 可以区分目录与消息读取。 |
| `status=429`，`limit=target`、`owner` 或 `process` | 这组读取的目标、用户或进程并发已满。指定 GET 按服务器的短等待时间重试，最多追加两次。有多个页面时可先关闭闲置页面。 |
| `status=429 limit=request_rate` | Web 设备或账号达到请求频率上限。等待常规刷新，避免反复手动扫描。 |
| `status=409` 或 `status=503` | 核对连接代次、设备在线状态及扫描健康度。成功返回但标为 `complete=false` 的待处理列表表示核验尚不完整，应另查扫描和订阅状态。 |
| `view=interactions status=503` | 交互详情读取或当前原生账号核验暂时失败。卡片等待重新核验，原生请求仍由 Codex 管理。不要根据这条日志重复提交答案。 |

日志只涵盖指定的 GET 读取。相同接口、状态码和限制原因每 30 秒最多记录一次，`suppressed` 是本条之前合并的同类次数，`request_id` 仅对应当前采样请求。日志不含账号、设备地址、会话标识、路径或正文。设备名由当前工作台在本地显示。

## 隔离事件投递探针

`db33abcca7e3` 的模拟连接初始化失败已修复。[P0 隔离复测](commercial-p0-verification.md#measurement)验证 HTTP 正常但 WSS 丢失、单目标故障隔离及流注册释放。

```bash
PYTHONPATH=backend .venv/bin/python scripts/probe-event-delivery.py
```

该命令只启动临时回环 HTTPS/WSS 服务、合成账号与合成 App Server，不接受真实配置或目标参数。读取初始版本表，注入无写入的合成原生通知，确认目标版本更新和其他目标不受影响，再在隔离传输中模拟事件丢失。即使 readiness 仍为 200，等待事件的限定期限仍能识别故障。随后断开一个模拟目标，验证剩余目标继续投递、其他用户看不到该目标、事件流计数释放。运行时采样仅能观察服务端推进状态，不等于端到端确认；隔离探针也不能证明公共 FRP 链路或真实用户浏览器每条事件已收到。实际部署的外部入口仍需从相应网络使用可信 TLS 进行健康及经授权的只读客户端验证。

## 告警与处理责任

| 告警 | 负责人 | 确认与恢复 |
| --- | --- | --- |
| service_unreachable / service_not_ready | 服务运维 | 先核对 systemd 用户服务、监听端口、可信证书与 FRPC 状态；Central 不因单目标断开自动重启。 |
| target_connection_failed / target_degraded | 目标所有者、连接维护者 | 在该所有者的连接管理核对失败目标、授权和凭据、主机指纹、Codex Socket；由所有者重新验证或连接。不要自动尝试不同账号或主机。 |
| runtime_observation_unavailable / event_delivery_stalled | 服务运维 | 确认可写私有目录、实例锁及采样是否更新，检查服务负载和 WSS 断线，重新运行隔离探针。先核对是否有未决操作，再按已授权恢复流程处理服务。 |
| session_scan_degraded | 连接维护者 | 有过期或降级扫描。查看当前目标的扫描错误和下次重试时间。所有受影响目标恢复后告警消除，勿因空结果认定没有待办 |
| unknown_operations_pending / operations_unavailable | 会话所有者、数据维护者 | 仅统计 SSH 目标的现行操作；历史直连账本保留，不进入运行告警。当前所有者通过操作记录同原终端核对，结果未确认时保持 unknown，禁止重放或批量清除；只读报告不提供跨用户对象。 |
| backup_missing_or_stale / backup_unavailable | 备份维护者 | 检查计划任务和私有目录，生成对应模式的备份并按现有工具验证，独立目录恢复演练；不能把告警消除视为已成功恢复。 |
| certificate_expiring_or_invalid / certificate_unavailable | TLS 维护者 | 核对当前证书有效期与所有入口信任链，提前准备替换；证书切换需要明确授权。 |
| instance_lock_mismatch / instance_lock_unavailable / legacy_lock_mismatch | 部署维护者 | 确认仅一个服务使用同一数据库目录，核对进程/发布版本及启动锁；若 /proc/locks 在当前 PID 命名空间不可观察，应视为未核验。不得删除锁、杀进程或启动第二实例来消除告警。 |

所有检查异常均只输出固定分类，禁止复制实际数据库、完整日志或凭证到告警系统。告警存在不代表整个服务不可用，正常关闭的空闲设备也无需自动恢复。
