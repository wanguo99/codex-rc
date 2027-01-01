# 025 C/D · H108 历史预取、切换取消与手动续页

2027-01-01。按 [025 固定来源](../../../integration/batches/025.json)和[矩阵](matrix.json)分别运行原版 Web 的 C 和新版 Web 的 D。两组均启动本批实际 Rust 单文件，使用 Chromium、回环 HTTPS、临时私有库、合成 SSH 目标及模拟 App Server。每组四个原场景和两个独立观察各执行一次，均退出 0。两组回读一致。[逐场回执与时序](history.json)保留原始输出摘要。

[BASE-12 首败记录](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/docs/progress/backend-023-final.md#L96)在切换取消后见到旧线程起点序列 `[0,1,2]`。本轮各次切换均为 `[0,1]`。**本批未复现额外读取，原首败原因仍未定。** 单次 HTTP 续页可以读取两个前序轮次，仅看 HTTP 次数无法排除多读。

## 原输入与结果

执行 BASE-12 的 [Python 服务夹具](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/test_rust_history_prefetch.py)和 [Chromium 页面夹具](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/rust_history_prefetch.mjs)，逐项传入 `--candidate-only --dist frontend/dist --case`。原脚本、时限、读取次数和页面断言保持不变。对应 [F16-053](../../product-inventory/features/F16.md#f16-053)、[F16-054](../../product-inventory/features/F16.md#f16-054) 和 [H108](../../product-inventory/reports/protocols.md#h108)。表中起点仅统计原线程各轮次 `thread/items/list` 偏移为零的调用，另查替换线程。

|原场景|C 起点|D 起点|两组均满足的页面判据|
|---|---|---|---|
|switch|`[0,1]`|`[0,1]`|首屏可见，预取悬挂时切换，旧 H108 报 `net::ERR_ABORTED`。原线程只发首屏及一次续读，替换线程读一次，旧内容未进入新窗口|
|scroll|`[0,1,2,3,4,5]`|`[0,1,2,3,4,5]`|先自动预取一页，距顶部 40 像素停止，39 像素触发。忙时重复滚动未重复取页，自动与手动前插的锚点偏移均小于 3 像素|
|partial|`[0,1]`|`[0,1]`|首轮只返回 30 项时不预取，手动补齐后 31 项各一次，再次手动读取更早轮次|
|failed|`[0,1,1,2]`|`[0,1,1,2]`|预取收到 503 后保留已有消息，滚到顶部不自动重试，点击重试才按原游标读一次|

每场检查未唤醒历史、没有 `thread/resume`、新建、发轮次、追加、中断、答复或意外原生调用，且 `central_operations` 为空。允许测试登录和受限偏好、阅读状态更新。回执中的 `routes` 是 Python 夹具按参考模型检查的 HTTP 操作种类数，不能用来计数浏览器请求。

## 取消时序的独立对照

保留 Chromium 脚本和原断言，在独立 Python 副本增加观察。`watch` 只订阅旧读取通道的关闭事件，收到浏览器的取消通知即按原流程放行。`barrier` 增加 [H029](../../product-inventory/reports/protocols.md#h029) 唯一目标的读数，并要求收到取消通知且观察到旧通道关闭后才放行，等待上限 8 秒。两项都要求新线程经不同通道读取，禁止原线程出现起点 2。

下表使用夹具的单调时钟，单位为毫秒，以放行挂起的旧读取为零。取消通知指夹具收到 Chromium 断言通过后发来的信号。旧通道关闭指合成目标的 `wait_closed()` 返回。负值表示先于放行。

|组与对照|原生起点 1|收到取消通知|旧通道关闭|旧夹具恢复执行|新通道读取|挂起时及结束后的目标读数|
|---|---:|---:|---:|---:|---:|---|
|C watch|−93.938|−0.054|+1.161|+0.267|+10.136|未插入诊断|
|D watch|−120.710|−0.029|−2.258|+0.049|+52.955|未插入诊断|
|C barrier|−193.133|−0.091|−5.116|+0.058|+58.573|1 → 0|
|D barrier|−237.713|−0.075|−1.828|+0.058|+64.011|1 → 0|

C 的被动观察中，夹具恢复执行后才观察到旧通道关闭，仍未见起点 2。D 在收到取消通知前就观察到关闭。跨进程通知可能交错，不能从这两次样本推定版本导致时差。Rust 的[末位等待者移除](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/rust/src/reads/pages.rs#L59-L70)和[取消读取时丢弃借用客户端](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/rust/src/rpc/history.rs#L327-L331)为代码依据。原成品未提供内部释放时刻，通道关闭和预算归零只提供外部证据。未覆盖多等待者、其他浏览器、真实后台或长稳。

## 复核

[独立入口](../../../integration/h108_025.py)校验成品、来源、原始脚本和观察副本。[离线测试](../../../integration/test_h108_025.py)通过 4 项，含额外读取、错误通道、遗漏事件、过早放行和读数未回零等反例。下列 `PY` 为隔离解释器，`M` 为本批矩阵目录，`ORIGINAL` 和 `NEW` 分别为与 C、D 锁文件相同且已安装依赖的 Web 目录。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/history025.XXXXXXXX")
export TMPDIR="$T"
"$PY" -EsB integration/test_h108_025.py
"$PY" -EsB integration/h108_025.py "$M" "$T/C" C --modules "$ORIGINAL"
"$PY" -EsB integration/h108_025.py "$M" "$T/D" D --modules "$NEW"
"$PY" -EsB integration/h108_025.py "$M" "$T/C" C --read
"$PY" -EsB integration/h108_025.py "$M" "$T/D" D --read
```

`--read` 只重读同一次执行。公开回执每组的 `sha256` 对应该组 `record` 按 Python `json.dumps(record, indent=2, sort_keys=True)` 编码且无末尾换行的私有结果。两组原场景的成功文本固定，日志摘要相同。两组的执行号、构建、独立观察和回执摘要各自核对。
