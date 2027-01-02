# 025 C/D 更新轮询与 INT-106 登录重查

2027-01-01。使用 [025 固定来源](../../../integration/batches/025.json) 和 [成品矩阵](matrix.json)，按 BASE-12 的 [Python 驱动](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/test_rust_update_polling.py) 与 [页面夹具](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/rust_update_polling.mjs) 独立重跑。C、D 的默认场次均通过。强制离线重查保留 D 三项首败。下述同 Web 对照和时钟诊断单列。

[联调入口](../../../integration/poll_025.py) 在仅有回环网卡的私有环境直接调用原 `run_cases`，替代外层容器调度。两组都用 `--candidate-only` 语义，核对各自 Rust 单文件、页面清单和脚本摘要，实际经 HTTPS 核对页面字节及经 WSS 收发。C 程序摘要前缀 `ac69dbd6`、Web `30cf8325`，D 程序 `eff20806`、Web `278ef5c2`。每场使用独立合成管理员、空目标、私有证书与状态。停服场次仅重启本场副本，核对同库文件与证书。Chromium 使用虚拟页面时钟，网络和 Playwright 等待仍按实时时钟。禁用 systemctl，检查与安装的状态由夹具在私有目录推进，未实际下载、安装或启动定时更新。

## 默认场次

C 8/8，D 8/8。表中 H006/H007 为各组浏览器的更新 GET/POST 次数，不含旁路核验。

|场次|每组 H006/H007|两组命中的判据|
|---|---|---|
|cadence|14/1|空闲 300 秒，install 202 后首三次各 500 ms，浮窗 1200 ms、收起 3000 ms。原有在途读取跨 WSS 重连未重发，25% 进度保持，完成后回到空闲周期。|
|manual|9/2|每日改为关闭，configure 202，300 秒后读回同修订。另一次 check 202 后旧 H006 取消，检查完成后展示新版本。|
|access|5/0|失权 403，恢复后 30 秒读回。再次失权由 H027 撤下控件，旧成功读取未恢复控件，重新授权并刷新后可用，退出后停止轮询。|
|network|1/0|普通断线 699 ms 无提示、700 ms 出现网络提示，2000 ms 重连后清除。|
|restart、planned|各 1/0|无预告重启和有预告更新分别收到 1012。重连后恢复提示到 2399 ms 仍在，2400 ms 消失。planned 另核对 375 和 1360 宽度下提示节点保留。|
|expired|1/0|预告窗口到 45 秒转为网络提示，恢复后直接清除。|
|revoked|1/0|已撤权浏览器 1008，独立有效观察端收到更新预告与 1012。浏览器回到登录，没有恢复工作台事件流。|

### INT-104 与 FE13-I114 的覆盖边界

`manual` 仅一次成功保存，第二次写入为检查。这里没有同修订第二次 configure 被拒，也没有该次失败跨 H006 在途、同修订返回期间的反馈核验。BASE-12 另一个 `test_rust_update_flows.py` 的 conflict 要求服务修订已变化，本组未执行。依 [W24-781](../../product-inventory/interactions/W24-08.md#w24-781) 和 [017 决策](../../issues/017-decisions.md)，仍须用不同操作号、原修订、未更改的自动策略与再次明确确认验证旧成功立即撤下、错误与输入保留、换修订重新确认和不自动重试。[024 模拟接口证据](../024/quota-policy.md#int-104) 单列。本项不能为 C/D 真实服务的 INT-104 或 FE13-I114 销号。

## INT-106 计时与显式重查观察

`--offline-recheck` 在停服时强制前台身份读取，要求 H027 返回 `net::ERR_CONNECTION_REFUSED`、显示登录遮罩、工作台 inert 且提示不可见。服务重新就绪后点击「重新连接」，原脚本第 627 行在 10 秒内等 H027 响应，要求 200、身份与撤权状态一致、遮罩消失，再断言通知与工作台状态。三项首败均在该响应等待处超时，首报没有记录点击后 H027 请求。保持初始失败和后续尚未到达的断言。

|输入|restart|planned|expired|revoked|结果|
|---|---|---|---|---|---|
|C 原始单文件|通过|通过|通过|通过|4/4|
|D 原始单文件|超时|超时|通过|超时|1/4|
|025 原驱动 + 主线 Python 源码 + 024 B 成品页面|超时|超时|通过|超时|1/4|
|D 加只读日志点|超时|超时|通过|超时|1/4|
|D 日志点加 16 ms 渲染时钟诊断|通过|通过|通过|通过|4/4，仅诊断|
|主线 Python 源码 + 024 B 页面，同一帧诊断|通过|通过|通过|通过|4/4，仅诊断|

补充对照由 025 驱动的 `--python-only` 路径运行。使用与 [024 B](../024/matrix.json) 一致的 `2ab97024` Python 源码及 B 实际构建页面，后者与 D 的 Web 摘要相同。该路径按原夹具在 Python 子进程中模拟打包属性，没有执行 B 单文件。

[观察工具](../../../integration/poll_025_watch.py) 只在独立的夹具副本加 CDP 日志点和点击监听。四场都匹配唯一的 `body > .login-shell > button`，按钮启用且中心命中，收到可信 click。[新版入口](https://github.com/wanguo99/codex-rc/blob/90e3a952567c0bccb6085f6fe9eb43f6c52cc92f/rust-frontend/src/app/RcApp.vue#L293-L298) 绑定 `recheck()`。三项失败点击后都进入 [identity](https://github.com/wanguo99/codex-rc/blob/90e3a952567c0bccb6085f6fe9eb43f6c52cc92f/rust-frontend/src/adapters/v2/identity.ts#L41-L54)，加入 [waitForRetryPaint](https://github.com/wanguo99/codex-rc/blob/90e3a952567c0bccb6085f6fe9eb43f6c52cc92f/rust-frontend/src/adapters/http/client.ts#L81-L138)，没有走到申请浏览器登录锁。页面已登记重试绘制帧，点击至超时的渲染时钟差均为 0 ms，帧与备用计时器均无法推进。expired 在点击前已由原脚本推进到 45 秒，未加入上述等待。

独立 `--frame` 诊断仅在原来的响应等待内、完成点击后执行一次 `page.clock.runFor(16)`，不改 10 秒期限、响应断言或产品。D 的 restart、planned、revoked 分别在点击后第 9、10、15 个虚拟毫秒抵达申请登录锁的位置。revoked 的显式阶段记录 **两次 H027**，首个请求 `net::ERR_ABORTED`，随后 200 且未登录。浏览器回到登录，事件流为零。原驱动检查有效响应与最终状态，未限制显式阶段的请求数。

Python 源码加 024 B 页面的一帧诊断单独归档。核对主线 backend 文件与页面摘要，诊断用页面夹具与 D 的一帧副本逐字一致。restart、planned、revoked 在点击后第 9、9、13 个虚拟毫秒首次申请登录锁。revoked 也记录了两次显式 H027，先 `net::ERR_ABORTED` 后 200 未登录，事件流由 1 变 0。两组一帧诊断都不补判原始 1/4。

两组 revoked 首个显式请求的 [浏览器记录](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/rust_update_polling.mjs#L63-L76) 只有 request 与 requestfailed，未观察到对应 response。申请登录锁和浏览器发起请求都不能证明服务端已收到。日志没有逐请求的服务端接收凭证、文档导航事件或取消信号来源。不能据此判定首个请求是否到达服务，或将取消归因给导航或设备失效。

请联调牵头复核页面时钟与真实网络混用时的判据，新版前端复核显式重查等待绘制的边界及撤权时两次请求的来源。需在不冻结绘制的独立计时环境核对延迟、取消原因和写入限制。现有证据不足以认定真实浏览器会挂起 10 秒、Rust 返回超时或撤权失效。保留 INT-106 待复核。

## 复核入口

下表为首轮 stdout 和非空 stderr 的 SHA-256 前 16 位，原始日志与退出码按组保留在私有输出中。D 观察的 stdout 与 D 原始离线组相同。

|输入|stdout|stderr|
|---|---|---|
|C 默认|`c077f5a784624766`|空|
|D 默认|`86aee5f54cfbe8af`|空|
|C 离线|`a1ca5182c9d5c763`|空|
|D 离线|`1b5e08a9ede624bb`|`372546c0eadf8f3a`|
|Python 源码与 B 页面离线|`830cd401d78c7f2d`|`dc144155524e279e`|
|D 观察|`1b5e08a9ede624bb`|`2205f24d51c26e99`|
|D 一帧诊断|`fef413f067eb2147`|`1cd90880c805ab71`|
|Python 源码与 B 页面一帧诊断|`41f01e5029ec6e99`|`9d6a85ab641a39b0`|

令 `PY` 为私有虚拟环境的 Python，`M24`、`M25` 为两份冻结矩阵目录，`DEPS_C`、`DEPS_D` 为对应锁文件与 node_modules 所在目录，`OUT` 为仓库 `.local` 内尚未使用的目录名。依赖本机 bwrap、Node 与已准备的 Chromium。各条独立运行，前两组、被动观察和两次复读均预期退出 1，原失败不能吞掉。首次完成后只读核对可仅使用两条 `--read` 命令。

```sh
"$PY" -B integration/poll_025.py "$M25" "$OUT" --deps "$DEPS_C" "$DEPS_D"
"$PY" -B integration/poll_025.py "$M25" "$OUT-ref" --reference "$M24" --deps "$DEPS_C" "$DEPS_D"
"$PY" -B integration/poll_025_watch.py "$M25" "$OUT" "$OUT-watch"
"$PY" -B integration/poll_025_watch.py "$M25" "$OUT" "$OUT-frame" --frame
"$PY" -B integration/poll_025_watch.py "$M25" "$OUT-ref" "$OUT-ref-frame" --python-b --frame
"$PY" -B integration/poll_025.py "$M25" "$OUT" --read
"$PY" -B integration/poll_025.py "$M25" "$OUT-ref" --reference "$M24" --read
PYTHONPATH=integration "$PY" -B -m unittest test_poll_025
```
