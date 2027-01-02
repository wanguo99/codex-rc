# 021 B · SSH 连接详情缺报诊断

2027-01-01 · [固定候选](README.md) · [逐次记录](ssh-diagnose.json) · [原入口](../../../integration/ssh_021.py) · [独立适配器](../../../integration/ssh_021_diagnose.py)

**新版前端的详情验收脚本会误选卡片读取，清理时的未处理拒绝又使整份页面报告丢失。** 在 B 成品上，桌面和触摸模拟都独立复现这一过程。只修正隔离副本的请求选择及并发等待后，两种视口各通过 23 个检查。首轮桌面未留 Node 内部位置，不能回填为已证实的同一原因，也不能改判通过。

## 五次尝试

|尝试前缀|输入|结果|
|---|---|---|
|d86ec015|原始详情|桌面无报告，触摸通过。原轮还包括表单，本文不重复计入|
|7fdc2e10|准备观察副本|离线依赖安装时执行器报 EPERM，两视口均未运行。流水仅保留准备阶段中断|
|91eeff1f|保留原选择和等待，加入观察|桌面与触摸都在刷新后第二次打开详情时中断，退出 1，无页面终态|
|98b9ba9a|绑定点击后的请求|桌面、触摸均通过，分组和单文件相同，各有独立账户、状态和设备|
|a812f16c|只中止桌面第二次打开详情后的首个 H079|超时并正确留下失败报告，后续完成的读取未顶替首条|

各次实际运行均用 021 B 的 Python 单文件 `bdfb074740db…`、Web `554523384ce1…`、前端 `c40f7d9c`、回环合成 SSH 目标和 Chromium 158.0.8127.18。桌面为 1360 × 840，触摸模拟为 390 × 844。bwrap 每次新建网络和进程空间，串行执行。保持原 10 秒页面等待、120 秒 Node 通信及 210 秒外层时限。

## 发生了什么

1. [页面连接状态](https://github.com/wanguo99/codex-rc/blob/c40f7d9c8fe3b2f44eca77b6c719810fca4cad15/rust-frontend/src/features/connections/useConnectionStatus.ts#L144-L156)在已验证离线卡片挂载时读 H079。打开详情会结束旧读取周期，重新读 H056 和 H079。
2. 详情的实际入口是 [connection_pair.mjs 第 93 至 101 行](https://github.com/wanguo99/codex-rc/blob/c40f7d9c8fe3b2f44eca77b6c719810fca4cad15/scripts/frontend_acceptance/connection_pair.mjs#L93-L101)。这里没有调用 `ssh_detail.mjs` 的首个请求匹配逻辑。旧等待只核对地址和方法。两次观察中，卡片 H079 第 5 号先发出，在详情等待开始后、可信点击前收到响应头。点击后 H056 第 6 号、H079 第 7 号才发出。第 5 号中止，等待仍选中第 5 号，读取正文出错。
3. 同时创建的 [H056 等待](https://github.com/wanguo99/codex-rc/blob/c40f7d9c8fe3b2f44eca77b6c719810fca4cad15/scripts/frontend_acceptance/connection_pair.mjs#L267-L271)尚未被接收。[报告器](https://github.com/wanguo99/codex-rc/blob/c40f7d9c8fe3b2f44eca77b6c719810fca4cad15/scripts/frontend_acceptance/registry_fixture.mjs#L105-L123)先关闭浏览器，再打印报告。关闭期间产生未处理拒绝，Node 在打印前退出。[Python 包装](https://github.com/wanguo99/codex-rc/blob/c40f7d9c8fe3b2f44eca77b6c719810fca4cad15/scripts/frontend_acceptance/runtime_pair.py#L95-L102)只知道没有报告。新观察器用 `uncaughtExceptionMonitor` 记录固定类别和行号，没有接管退出。观察副本中 `caught body 127` 对应原 97 行，`rejection closed 303` 对应原 268 行。

## 修订复验和反例

独立适配器在操作前注册监听，从可信详情点击开始按对象锁定第一条 H079，H056 仍等待本次点击后首条完整响应。两条读取和点击共同交给 `Promise.all`，保留原错误及后置断言。触摸复验中第 5 号在等待期间到头、点击前已完成，适配器选择了第 7 号。桌面复验中第 5 号早于等待到头。两次都没有强制旧读取中止，复验与原始时序分开解释。

两视口均验证三次策略切换、断开前确认与取消、人工断开、刷新后保持离线、手动重连和新代次。原服务后置确认同一绑定、策略修订推进三次、恢复到短时策略、SSH 认证两次。没有验证生产目标、真实手机、D 组或更长时间内的网络恢复。

反例只中止第 7 号。H056 第 6 号成功，H079 第 8 号已读完，等待第 7 号仍按原时限超时，生成副本第 140 行。报告中 W06-034 是此前最后一项成功检查。已执行 20 项，W06-086、W06-025、FE3.account.scope 和最终 SSH 后置未完成。请新版前端会话在自身验收脚本同步修订并回归两种视口，保留超时和取消反例。

## 重放

使用已准备好的 Python 虚拟环境 `PY` 和矩阵根 `M21`，逐条运行并分别记录退出码。第二、三条浏览器命令分别测正常修订和故障注入。原等待的竞争随时序变化，不要求每次重现。

```sh
D=$(mktemp -d "$PWD/.local/diagnose021.XXXXXXXX")
"$PY" -EsB integration/ssh_021_diagnose.py "$M21" "$D/observe-1" --mode observe
"$PY" -EsB integration/ssh_021_diagnose.py "$M21" "$D/bound" --mode bound
"$PY" -EsB integration/ssh_021_diagnose.py "$M21" "$D/abort" --mode abort --views desktop
"$PY" -EsB -m unittest discover -s integration -p 'test_ssh_021_diagnose.py'
```

[归档校验器](../../../integration/ssh_021_diagnose_results.py)针对上述五次实际记录。按矩阵、原始 SSH 目录、含准备失败的诊断根目录和新输出文件依次传参。核对原流水、程序及静态资源，重新生成隔离测试脚本摘要并校验事件顺序。完整记录含失败和中断，导出后仍返回 1。新复测应独立记录，无需制造安装错误。事件序号只对本次目标的 H056、H079 读取编排，不包含 URL、设备值、请求正文或原始错误文本。
