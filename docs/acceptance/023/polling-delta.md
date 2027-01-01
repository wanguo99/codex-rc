# IT522 · D 的更新轮询与恢复诊断

[原静查](seen-delta.md) · [新增回执](polling-delta.json) · [固定 023 来源](matrix.json)

从 Rust 的测试交接 `2da325d38ffebfdb13003df4c1f85576db4ff28a` 仅取 `rust_update_polling.mjs`。保留 023 D 的原成品、Web 与测试主体。单独启动两个 bwrap 断网环境，复用 Rust 回归驱动的只读挂载和单进程隔离入口，将 Python 外层容器调度改为直接调用原 run_cases，限定候选端 network、restart。工作目录、账号、HTTPS、WSS 和数据库都只属于本次试验。使用 Chromium 1360 × 850，渲染器虚拟时钟。未启用系统定时器、安装升级或接入在用服务。

|输入|实测|判定|
|---|---|---|
|原字节脚本 network|短暂断开和常规断开各一次，共 3 次工作台映射、2 次 pong，提示由 network 到消失|通过|
|原字节脚本 restart|私有测试进程停止、同源同库重新启动，关闭码 1012，2 次映射，提示 restart → restored → 消失|通过|
|观察副本 network|按请求对象定位普通 H027，登录两次、两次断开各一次，均收到 200。保留全部原断言|通过|
|观察副本 restart|初次登录的两次 H027 均为 200，测试服务停机时一次传输失败，重新启动后额外阻断一次 H027。最新连接已收到映射，面板仍为 restart，等待恢复确认超时|反例退出 1，后续提示时长和终检未执行|

原轮两场各一次 H006、零次写入、零项更新任务。反例截止时也是一次读取、零次提交。累计失败数 2 包含停机期间的失败，无法仅凭累计数识别重启后失败。恢复确认超时日志中工作区未设置 inert，提示 CSS 为 visible，未见重新认证遮罩按钮。CSS 值不能证明提示未被遮挡。强制中断仅验证诊断能力，不代表日常使用时已复现产品故障。没有用模拟时钟计入长稳或系统级更新验收。

用已准备的 023 私有 Python 3.13 环境执行[短测](../../../integration/polling_delta_023.py)。目标目录需为空。原始失败不转成功，[核对器](../../../integration/polling_delta_023_results.py)核对候选、脚本、响应、写入及日志后保留退出 1。复核同一轮原件时去掉输出参数。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/poll-delta.XXXXXXXX")
export TMPDIR="$T"
"$PY" -EsB integration/polling_delta_023.py "$M23" "$T/baseline" baseline
"$PY" -EsB integration/polling_delta_023.py "$M23" "$T/cut" cut
"$PY" -EsB integration/polling_delta_023_results.py "$M23" "$T" --output "$T/summary.json"
```
