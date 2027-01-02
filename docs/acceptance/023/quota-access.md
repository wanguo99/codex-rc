# INT-100 · 仅撤目标所有者权限与同一连接的 RPC 超时

2027-01-01 · [用户决定](../../issues/023-decisions.md) · [成品](matrix.json) · [两组回执](quota-access.json) · [在途停用](quota-service.md) · [主动换代与传输中断](quota-scope.md)

运行 `204d271a9dfc48128b2b36fff43b8881` 使用 023 B、D 单文件，在各自私有回环网络、数据库、合成 SSH 目标和两个设备上串行执行。两组各核对十个 v2 HTTP 操作模型。**两种反例均未误报 Web 登录失效。** 两组的用户、设备及工作区在动作前后一致，错误响应不含额度字段或合成哨兵，均有请求编号。此结果不改变禁用 Web 账号时两端仍未返回 401 的结论。

|成品|扣住原生回包至服务超时|原代次下一读|仅撤目标 owner 后在途 / 再读|原生额度累计次数|
|---|---|---|---|---|
|B Python|20,060 ms · 503 `TARGET_READ_UNAVAILABLE`|在线，取得新值|404 / 404，均为 `HTTP_404`|1 → 2 → 3 → 3|
|D Rust|20,015 ms · 503 `TARGET_READ_UNAVAILABLE`|在线，取得新值|404 / 404，均为 `HTTP_404`|1 → 2 → 3 → 3|

## 同连接等待超时

沿用 `3a2f3794:scripts/test_rust_reads.py:58–59,156–168` 的单条 RPC 暂不应答及 26 秒 HTTP 观察窗口，把目标方法限定为 `account/rateLimits/read`。服务实际等待上限 20 秒，见 `100b6b2e:backend/codex_rc/rpc.py:225–234` 和 `3a2f3794:rust/src/rpc.rs:79,293–295,334–343`。未修改时钟或产品时限。表中是客户端单调时钟从发起 H064 到收到完整拒绝的耗时。

收到拒绝后仍为同一在线代次，模拟端才发送已迟到的旧回包。换成另一份合成数据立即复读，实际增加一次原生读取，只返回新分组。至此只有一次 SSH 认证。此项证明服务端超时和同代次后续读取，未验证浏览器 12 秒取消。

**保持连接在线的实际临时网络故障仍未验证。** 本场只延迟合成原生应答。已执行的[直接断流](quota-scope.md)使目标掉线，[页面正文中断](quota-body.md)发生在服务到客户端方向。现有夹具没有能单独证明目标网络短暂故障且保持同条链路的操作。这三类证据不能互换。

## 仅撤该目标所有者权限

为避开热缓存，在同一账号下主动重连并验证在线后才发起独立的第三次原生读取。确认请求仍在途，扣住回复。复用 `3a2f3794:scripts/test_rust_connection_retire.py:136–158,188–191` 的合成授权变化方式，仅在本次新建临时库将指定用户、指定目标的唯一 `target_grants.role` 由 `owner` 改为 `read`。提交并确认绑定仍启用、目标状态未变后立即放行原回复。未更改用户、注销设备、删除目标或主动断开在途连接。两组原回复从模拟端发出，旧读和后续读都被拒绝，后续没有新增原生额度请求。未检查授权监视器何时回收该连接。

此处 `read` 不再满足 SSH 目标的所有者要求。Python 的 `server/registry.py:491–504` 与 `server/runtime.py:1043–1061` 要求所有者，`server/catalog.py:245–250` 在读取后复核。Rust 的 `rust/src/targets.rs:31–37,588–605`、`rust/src/connections.rs:256–266` 和 `rust/src/reads.rs:246–252` 同样在返回前核对。404 是本次观测，未另订统一错误码。此测试核对授权变化生效后的服务表现，未覆盖管理员操作入口或浏览器收到错误后的清退。

## 重放

沿用[服务短测](quota-service.md)要求，`PY` 指向联调运行时 Python，`M` 指向 023 已核验矩阵目录。每次使用新目录。

```bash
T=$(mktemp -d "$PWD/.local/quota-access023.XXXXXXXX")
export TMPDIR="$T"
"$PY" -EsB integration/quota_access_023.py "$M" "$T/enclosed"
"$PY" -EsB integration/quota_access_023_results.py "$M" "$T/enclosed" "$T/receipt.json"
```

[探针](../../../integration/quota_access_023.py)固定两份参考夹具的摘要。[判定器](../../../integration/quota_access_023_results.py)核验拒绝、作用域、迟到、原生次数及实际等待窗口，在这些条件成立后独立判定是否误报 401。本批探针与判定均退出 0。在最后一行追加 `--check` 可用原目录重读同一份回执。[判定器测试](../../../integration/test_quota_access_023.py)涵盖错误 401、提前超时、换代、旧值回流、附加字段和观测缺失。
