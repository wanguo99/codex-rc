# SSH-only 认证与访问

Codex RC 支持 **SSH-only 私有通道模式**，在 Linux 的原有 OpenSSH 服务完成认证后直接进入网页。该模式不提供网页口令、一次性网页登录/配对码、私钥上传或通用 Shell，也不运行第二个 SSH Server。

## 认证及权限边界

- SSH 客户端使用服务器已有的 OpenSSH 认证。密码、密钥、SSH Agent 或证书能否使用，由管理员配置的 sshd 策略决定；RC 不收集、转发或保存这些凭证。
- RC 以目标 Codex CLI 相同的非 root Linux 用户运行。Web 服务仅绑定该用户私有目录（0700）中的 Unix Socket（0600），不监听 TCP；HTTP 连接和 WebSocket 升级前核验 Linux 内核的 SO_PEERCRED UID，拒绝其他 UID 与 TCP 连接。
- 只有服务进程 UID、Web Socket 所有者与 Codex 控制 Socket 所有者一致时才初始化 SSH 浏览器身份；不信任客户端提供的用户名、UID、来源 IP 或转发 HTTP 头，不使用 sudo、setuid 或跨账户代理。
- 已通过 SSH 认证的浏览器会自动初始化可撤销的短期 HttpOnly Secure Cookie，用于设备请求限流、操作 ID 与审计归属。这不是另一次用户认证，不需要填写任何网页凭证。旧 RC 口令与设备配对 API 在本模式返回拒绝，旧凭证也不能登录。
- 同 UID 的本地进程与 SSH 会话处于同一信任边界，不能把此接口经 FRPC、反向代理、socat 等无认证转发公开到网络。RC 使用代理进程实际 Linux 身份和 Codex 原有授权策略，不提升系统权限或改变 Codex 沙箱/审批设置。

## 启动与连接

本模式需要显式配置，旧部署不会在升级时突然失去公开访问能力。已有私有配置目录、TLS 证书和内部会话摘要密钥仍需保留，内部密钥不用于网页登录。

在运行 RC 的 Linux 用户的服务环境中设置：

```bash
export CODEX_RC_AUTH_MODE=ssh
export CODEX_RC_ORIGINS=https://localhost:6201,https://127.0.0.1:6201
```

默认私有 Web Socket 为 `~/.config/codex-rc/web-6201.sock`（使用配置目录及端口决定文件名）；可通过 `CODEX_RC_SSH_WEB_SOCKET` 指定已有私有目录下的绝对路径。使用安装版 systemd 用户服务时，在既有 `service.env` 配置相同变量并仅重启 RC 服务。不要启动第二个 Codex Daemon，不修改 sshd、FRPC 或系统防火墙配置。

客户端应使用 OpenSSH 原生 StreamLocal 转发，远程 Socket 路径必须是服务器上该 Linux 用户自己的绝对路径：

```bash
ssh -N -T -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:6201:/home/<linux用户>/.config/codex-rc/web-6201.sock \
  <linux用户>@<服务器域名>
```

然后在客户端浏览器打开 `https://localhost:6201`，无需再次登录。按实际 SSH 客户端配置使用密码或密钥（例如本机既有 SSH Agent 或 `-i <本地私钥文件>`）。保持主机密钥校验和 HTTPS 证书校验；证书必须包含浏览器访问的名称并由客户端信任。不要上传私钥、关闭主机密钥校验或忽略 TLS 警告。

SSH-only 模式下服务器不再提供 TCP 6201 页面；6201 是客户端隧道的本地访问端口。SSH 客户端必须支持远端 Unix Socket 转发（服务器需允许 StreamLocal 转发）；手机可使用具备此能力的原生 SSH 客户端。若客户端已占用本地 6201，需要选择并显式配置其他客户端端口/HTTPS Origin，服务端不自动回退端口。关闭 SSH 隧道后浏览器不能访问服务；浏览器退出或撤销单一设备不会终止独立 SSH 连接或 Codex 任务。

## HTTP 契约与兼容

- `GET /api/v1/auth/session` 返回当前 `authMode`；SSH 模式的浏览器自动调用 `POST /api/v1/auth/ssh`（空请求体），由已认证 Unix transport 创建会话。客户端无法指定目标 SSH 主机、用户或凭证。
- 已认证 SSH 设备提供实际 `linuxUid`、`linuxUser` 与 `authMethod: ssh`；设备管理隐藏配对入口。撤销浏览器设备可阻止其旧 Cookie，但同 UID 的有效 SSH 通道可以重新进入。
- 历史 `CODEX_RC_AUTH_MODE=token` 模式继续受原 RC 私有口令/配对认证保护，用于既有公网部署迁移；该模式不会接受 SSH 初始化请求。SSH-only 模式禁用旧认证，不混用两种方式。
- 两种模式均保留 Origin 校验、TLS、HTTP v1 与事件流、当前账户/会话允许列表、操作 ID、人工审批和设备审计。当前实现不提供把任意互联网 HTTP 请求视为 SSH 身份的模式。
