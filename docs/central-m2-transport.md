# M2 传输选型与隔离 POC

## 决策

采用成熟的 AsyncSSH 2.24.2（锁定版本）实现 **出站** SSH StreamLocal；原先 `ssh_transport.py` 的 Web 入站 Unix 传输保持独立。`AppServer` 不再直接创建 Unix WebSocket，而是依赖传输接口；`SessionManager` 可以注入连接工厂，保留 local 默认重连方式。中心连接须由后续授权 registry 构造；现在无 HTTP/WS 创建连接接口。

本机 `LocalUnixTransport` 在 WebSocket 握手前核验 Socket 文件类型、实际 owner UID 及连接的 `SO_PEERCRED`，仅以当前 Linux 用户连接原有 Daemon。SSH 候选 `SSHStreamLocalTransport` 使用内部不可变批准绑定（精确 IP、端口、Linux 登录名、Unix 路径、固定的 Ed25519 主机公钥）；不使用用户 SSH config、agent、默认密钥、代理链或未知主机 TOFU。IP 由后续管理员批准策略解析绑定，用户不能提交任意目的地。专用密钥/临时密码二选一，候选传输单次消费凭证。失败时分类，不隐式重复认证；关闭 SSH 只关闭 RC 对应连接。

StreamLocal 连接按 AsyncSSH [官方 API](https://asyncssh.readthedocs.io/en/latest/api.html) `open_unix_connection` 实现；只开一个已批准的远端 Unix 通道。使用未命名的本机 socketpair 将其交给现有 WebSocket 客户端，不创建 TCP 监听、任意转发、远程命令或 Shell。主机核验发生于认证前，远端 Socket 路径权限由 SSH 服务端的 Linux 身份及 OS 保证；仅 SSH 成功不能证明 Linux UID 或 Codex 账户归属，缺失可信证据保持未知。生产绑定/凭证库/主机批准、撤权和资源治理由 M3/M4 完成前不启用。

## 验证矩阵

| 检查 | 实际隔离结果 |
| --- | --- |
| 真实 SSH 协商、主机 Ed25519 密钥核验 | 回环 AsyncSSH fixture，随机 host key，匹配通过、不匹配在提交认证凭证前拒绝 |
| 密码及专用私钥 | 随机生成密钥和合成密码均通过；错误密码单次尝试，错误专用密钥不降级为密码，不连接未授权路径 |
| 实际 Codex 0.173.0 协议 | 独立临时 HOME/CODEX_HOME 下启动的安装版 App Server，SSH WebSocket initialize/initialized 及 thread/loaded/list 成功；真实 CLI `app-server proxy --sock`（原始字节流，使用 WebSocket 握手）并行只读查询，关闭 RC 后 CLI proxy 仍可查询；未创建任何会话/turn |
| 已加载会话与待处理 | 合成 App Server 的原生侧模拟客户端与 RC 共用 Thread ID，pending 重放与终端侧 resolved 通知同步；没有审批回包/turn/start，SSH 断开后本机客户端仍存活 |
| 通道关闭、取消与错误 | 无效本机文件/peer UID 拒绝、主机错误、认证错误、指定 Socket 拒绝、取消和已建连接断开，单连接/单目标停止且清理资源 |
| 实际不同服务器 OpenSSH、远端文件权限及真实活动会话跨 SSH 交互 | **待授权部署联调**；本阶段真实握手仅使用回环隔离 SSH 实现与空白 App Server，不能等同实际目标部署已验收。未尝试远端主机、默认 SSH 凭证或用户真实 Codex 会话。 |

协议基线 0.173.0：本机目标版本生成的 schema 已核验 28 RPC 方法、12 通知、14 字段契约；扩展 `thread/compact/start`、`thread/fork` 声明存在但未运行验收，继续保持关闭。真实 POC 仅读取 `thread/loaded/list`；待审批重放和 resolved 在合成 fixture 中验证。远端创建目录核验、版本协商/能力降级仍在后续阶段实现。

## 可复现命令

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -p test_transport.py -v
PYTHONPATH=backend .venv/bin/python -B scripts/verify-protocol.py
PYTHONPATH=backend .venv/bin/python -B scripts/verify-isolated-ssh.py
```

最后一个脚本只使用临时目录、随机 fixture 密钥、回环短时测试端口，以及本机已安装的 Codex 二进制；结束时只关闭其自行创建的进程和连接，不接触已运行的共享 Daemon、实际 SSH 服务或 6201。真实持久化删除从未执行。

## 2026-12-09：标准 Linux 后台缺失时的连接恢复

后续 Central 在原有授权及限流内，为标准默认 Unix Socket 增加有限启动能力：在已认证 SSH 的 StreamLocal 通道明确连接失败时，使用固定探测命令核对目标账号的标准主目录、默认 CODEX_HOME、目录归属与权限及缺失 Socket（允许官方 per-UID 临时 Socket 的失效别名）。只有返回的默认路径与批准绑定完全一致，且再次通过所有者/设备/凭据版本及主机绑定授权，才执行一次固定的 `codex app-server daemon start`。随后重新核验授权并尝试原 Socket，不改变绑定。已有 Socket、管理性拒绝、自定义路径、探测不确定不启动；不执行任意命令、重启、升级、停止或更改配置。命令输出限长并丢弃，不向 Web 或日志暴露远端输出；保留整个连接既有时间、次数及并发边界。[官方生命周期语义（0.173.0）](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server-daemon/README.md#lifecycle-semantics)


## 2026-12-12 Windows 默认后台按需启动

Windows 先通过固定 CMD 代理连接。握手失败后，Central 沿用同一已认证 SSH 通道查询 CLI 和后台。后台查询失败时，固定 PowerShell 探测检查实际用户的标准配置目录及控制 Socket，仅回传明确的缺失标记。已有文件、重解析点、自定义 CODEX_HOME、拒绝访问和超时会保留原诊断。授权复核后执行一次固定的 `codex app-server daemon start`。再次复核授权后使用原代理连接并验证原生初始化及目录。已验证连接的掉线重试继续等待原后台恢复。Windows 的官方启动器要求非提权会话和允许脱离终端的子进程。 [Codex 0.175.0 生命周期说明](https://github.com/openai/codex/blob/rust-v0.175.0/codex-rs/app-server-daemon/README.md#lifecycle-semantics)
