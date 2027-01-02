# INT-074 · 018 C 报告重测的登录前中断

[原次顺序](../018/priority-order.jsonl) · [先导与报告分项](../018/priority.md) · [四轮原始回执的去敏投影](login-origin.json)

**结论**　首次 H027、H028 失败不能单独解释登录未发出。持续阻断应用资源可复现目标等待未接住拒绝、登录未发出和没有报告，但多出一对探测请求。原次缺少静态资源及登录控件状态，仍待定因。此处不涉及已进入计划后的 W19-357.invalid 首败。四轮来自 [018 C](../../../integration/batches/018.json)，不增加 023 覆盖。

## 两个独立停止点

- 原次 ae9e9379 第一条 FE7-reconnect 关闭后、重新订阅前已有旧 H091。新 WSS 在 7,914 ms 建立，至 7,964 ms 未见新 H091。旧判据只核对总数增长。历史 e5bccb3c 的[请求对象对照](../../../integration/priority_018_order.py)要求同设备、同目标、同代次及会话的重新订阅和新读取。原先导缺少可见性与版本分项，留待复核。
- 同轮第二条是新页面的登录。785、786 ms 发起 H027、H028，798、799 ms 均失败，1300、1301 ms 再发，两者分别于 1408、1446 ms 收到 200 响应头。只有 15 条记录，包含 7 条控制台错误，无后续 H027、H020 或目标读取。仅凭响应头无法证明正文、应用挂载或登录准备完成。两个原始输出与通信摘要已逐一复核。

## 运行结果

Chromium 158.0.8127.18 触摸模拟，每轮新建隔离网络、数据库和合成设备。每轮先导 15 项通过。对照只改临时浏览器夹具，保留原脚本时限、实际服务、成功检查点及失败退出。请求和控件各自按独立时钟展示，不直接相减。

|轮次|输入和实测|业务结果|
|---|---|---|
|run|[基线](../../../integration/login_origin.py)及首次部署读取与普通登录状态读取各断一次，后两场分开保留与接住等待异常。普通 H027 不含能力查询，部署失败也会令并行请求取消|3 场各 8 项通过，H020 200|
|marker|[仅拦首对能力和部署读取](../../../integration/login_origin_marker.py)，另两场加一次 RcApp 脚本请求失败并区分异常处理|3 场仍可登录，各 8 项通过|
|loss、recorded|[每次都阻断应用脚本](../../../integration/login_origin_loss.py)，每场 4 次拦截，重载后多一轮 H027、H028。两份文档均未见登录框可用|各 1 次未处理拒绝超时无报告，1 次明确报告 login 阶段第 97 行超时。4 次均退出 1，后续 8 项均未执行|

`69cb0b49:frontend/src/startApp.ts` 并行加载应用与能力检查，首次失败后约 500 ms 重新探测。`frontend/src/main.ts` 在加载失败时允许一次页面重载。登录前先登记等待 targets 的 Promise，登录框不可用时它可以先超时。接住拒绝并在原使用位置抛出可保留登录失败报告，不延时、不吞错。原报未记录应用资源原因，不直接移交产品缺陷。

## 工具来源和复核

旧重放运行器依赖回调源码定位。loss 通过复用其他模块回调改变拦截次数，记录漏掉入口脚本。该轮按原件保留，不能补签。修订 [replay.py](../../../integration/replay.py) 后 recorded 同次记录入口及实际两份钩子文件，原有完整候选与服务资源摘要相同。入口和钩子不同文件同名会被拒绝。观察器只输出固定事件名、相对时间和摘要，不写入页面正文与凭据。

[核对器](../../../integration/login_origin_results.py)接收绝对矩阵目录、四个诊断目录的父目录和原始 repeat-report-c。新运行使用私有空目录。首次归档与新运行保留不同输出，缺少原件不能按历史重读签认。

```sh
umask 077
D=$(mktemp -d "$PWD/.local/login-check.XXXXXXXX")
"$PY" -EsB integration/login_origin.py "$M18" "$D/run"
"$PY" -EsB integration/login_origin_marker.py "$M18" "$D/marker"
"$PY" -EsB integration/login_origin_loss.py "$M18" "$D/loss"
"$PY" -EsB integration/login_origin_loss.py "$M18" "$D/recorded"
"$PY" -EsB integration/login_origin_results.py "$M18" "$D" "$ORIGINAL" --output "$D/review.json"
```

使用原四轮目录重读时去掉输出参数。当前代码重放的两轮持续故障均应包含入口摘要。首批及重读各保留四次非零业务结果，核对器退出 1。新跑不要求毫秒值或运行号匹配历史。
