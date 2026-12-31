# 022 · 四组配对与导航失败的报告

[来源](README.md) · [初次执行及串行复测](paired/paired.jsonl) · [原入口运行号](paired/runs.json) · [失败事件及控制台邻接](paired/diagnostics.json) · [独立诊断](waits/paired.jsonl) · [诊断运行号](waits/runs.json) · [诊断事件](waits/diagnostics.json)

2027-01-01。Chromium 158.0.8127.18，桌面 1360×840、触摸模拟 390×844。使用临时数据、设备和合成 SSH。A、B 加载固定 Python 源码和构建得到的 Web，C、D 加载实际 Rust 单文件。各组核对自身构建号和资源。clients、revision、selection 先开桌面设备，touch 只适用于第二台设备，不保证已执行到手机操作。batch 和 order 仅开一个浏览器上下文，touch 指该设备的触摸模拟。

## 原入口

每个视口包括双端交互与重连、同键问题修订及撤下、双设备独立选择、归档批次复核与 H114 排序。逐项检查编号见原记录，分别有 15、8、6、12、4 个检查点。order 桌面按向下键，触摸模拟按向上键，只核对初读、提交、保存和作用域，触摸跨目标确认另验。

|尝试|结果|
|---|---|
|2a4af409|A 10/10，B 9/10。B selection 触摸组合退出 1，Node 标记 closed、uncaught，轨迹空。|
|f15cf2a0|C 10/10。|
|362eae54|D 9/10。clients 触摸组合退出 1，Node 标记 timeout、uncaught。|
|a558b93b|串行执行 B、D 各自的 clients 与 selection 触摸组合，4/4。保留前两次非零退出。|

首轮 40 个输入中 38 个通过，1 个缺报，1 个超时。复测不改变首轮。两条异常均没有第二个设备的操作证据，不能定位成触摸功能失败。B 没有 API 轨迹，不能确定停在哪一步。D 只有设备 1，915、916 毫秒发起 H027、H028，两请求失败。1443、1444 毫秒重试，H028、H027 分别在 1554、1596 毫秒返回 200。没有看到登录提交、目标列表或 WSS。H027 未保留查询参数，不能据 200 推断已登录。

44 条记录合计 36 个控制台错误标记。其中 20 个紧随同页 H074 的 409，9 个紧随 H092 的 409，间隔均在 5 毫秒内。其余 7 个在 D 上述首对请求失败附近。无页面异常、崩溃和套接字错误标记。数组的前两项为毫秒、页号，若同页前一事件是响应，另记接口、请求号、状态和间隔。没有采集控制台原文，时间相邻只作为线索。首轮 B/D 进程存在重叠，无法据此断言资源争用、端口或证书错误。

## INT-092 与 INT-093

新版前端测试脚本 `fe11_selection_pair.mjs` 第 48 行和 `interaction_pair.mjs` 第 121 行在导航前挂起 H045，到登录成功后才等待该承诺。提前退出时关闭页面也会让它被拒绝。未及时处理的拒绝可能先于夹具的最终报告结束进程。登录步骤的会话读取有相同等待结构。

在独立副本上用[联调适配器](../../../integration/waits_022.py)对两处导航调用注入同一个异常。修订只调整测试脚本等待方式，保留注册时机、响应对象、原等待点、错误对象与时限。出现提前拒绝时立即记录结果，在原等待点重新抛出。原版和新版产品没有补丁。

|独立输入|B、D 各两例|判定|
|---|---|---|
|before，原等待加导航异常|4 次均 closed、uncaught，无报告|复现丢失报告机制|
|after，改进等待加同一异常|4 次均有失败报告，分别保留第 49、122 行，零检查点、退出 1|异常没有变为成功|
|normal，改进等待无注入|4 个输入均通过，15 或 6 个检查点|仅证实本次正向输入|

诊断能解释为何导航报错可能没有最终报告，不能证明 B 首次导航失败的原因，也未证实 D 首次究竟哪个等待先超时。交前端维护同类预挂等待和首个错误记录。INT-092、093 各保留首次启动定位缺口，不将上述 12 个诊断输入计入产品覆盖。

## 重建与核对

使用 022 的矩阵 M、固定配置 P、离线环境解释器 PY 和独立目录 T。每轮均设置独立临时目录。出错的进程须单独保留退出码。

```sh
"$PY" -EsB integration/replay.py "$P" "$M" "$T/web-ab" --groups A B --cases clients revision selection batch order --engines chromium --views desktop touch
"$PY" -EsB integration/replay.py "$P" "$M" "$T/web-c" --groups C --cases clients revision selection batch order --engines chromium --views desktop touch
"$PY" -EsB integration/replay.py "$P" "$M" "$T/web-d" --groups D --cases clients revision selection batch order --engines chromium --views desktop touch
"$PY" -EsB integration/replay.py "$P" "$M" "$T/serial-bd" --groups B D --cases clients selection --views touch
"$PY" -EsB integration/waits_022.py "$P" "$M" "$T/$mode" --groups B D --cases clients selection --views touch
```

最后一条分别用 before、after、normal。按上表两组目录分别交给 `integration/replay_evidence.py` 重建逐项回执。仅原始私有目录能重建归档摘要，用 `python -EsB integration/waits_022_results.py "$T"` 核对本次运行的原件、观察范围和反例。另有五项离线自测覆盖相同拒绝对象、无未处理拒绝、脚本指纹、伪造成功和事件相邻。

### 独立复审

旧读取器能核对原件摘要和部分标记，但不能拒绝公开记录中所有字段的改写。现用 `integration/replay_evidence.py` 同一入口从私有输入、运行号、程序、资源、逐项检查点和请求轨迹重建完整的两份公开文件。在原导出命令后加 `--check` 即只读比较。旧版从集合遍历数值字段，两次有效导出可能只有对象内字段顺序不同。本次复核遇到这一差异，解析后 44 行值相同。新写入按固定顺序，核验旧文件时保留原行顺序、类型和精确字段集合，同时拒绝重复键。缺行、换组、改尝试号、伪造检查点、额外字段和将数字改为布尔值的反例已检查。首轮、串行及导航异常合计 56 行已与原件重建结果一致。
