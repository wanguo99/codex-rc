# 018 A · INT-011 再现与触摸事件定位

**原工作台第 97 项再次等待文件选择器超时。** [单跑两次通过](picker.md)后，按工作台原顺序执行。第 1～96 项通过，第 97 项在 `interaction-delivery.mjs` 第 59 行等待 `filechooser` 满 30 秒，整项 33,852.307 ms。第 98 项通过。首败对应 [001 Firefox 工作台](../001/other-A.json)的同一测试，同为 30 秒。此次未修改原限时、等待、点击、文件或移除断言。

[定位流水](picker-trace.jsonl)第 1 行只索引同次 Firefox 工作台的前 98 项和这段日志的摘要，不能单列为另一次失败。第 2～4 行是各自独立的新尝试。分组均使用 [A 组页面](matrix.json)和模拟接口。只有这一组的这条输入采用本次触摸观察，未运行 Python、Rust 或真实用户环境。

[完整工作台回执](picker-order.jsonl)与上述前缀的批号、组别、构建号、尝试号、目标编号及耗时一致。TAP 共 429 项，425 项通过，只有第 97 项失败。第 286 和 287 项依赖 Chromium 的 Service Worker 观察能力，第 295 项触摸排序依赖 Chromium CDP，三项均跳过。无取消或待办。总耗时 39 分 56.526 秒。工作台与导出程序都返回 1。回执中的 touch 描述第 97 项，整套还包含桌面输入。

|行|输入|通过数和失败位置|
|---|---|---|
|2|筛出原 96→97→98，再按同顺序加被动观察，最后只跑观察版 97|原样 3/3，观察 2/3，中项再次超时。观察版单独 1/1|
|3|逐次监听、额外常驻监听、交换最后两种尺寸，各自单跑 4 次|12/12。每轮仍从原等待取得选择器|
|4|把逐次监听和常驻监听放回 96→97→98，两种交替跑 4 轮|每种 12/12。每个三项组合中只有中项增加观察|

每次按三项组合运行均加载原有工作台注册入口或其临时副本。96 检查移动端置顶分组，98 检查文本附件的作用域及重试。保留原静态导入顺序，两旁测试源码未改。每个测试仍新启浏览器、页面和临时模拟服务。

## 失败边界

第 2 行 `observed-1` 的 375 × 320、375 × 402、375 × 667 均收到选择器、显示文件并完成移除。最后一组设宽 320，原高度 812，拟在文件显示后模拟高度 320。该组选择器尚未交付，两张图和文本文件未传入，未到达低高度、控件可达及移除检查。

- Node 侧相对时间 2,527 ms 注册等待，2,582 ms 触摸调用返回，32,529 ms 等待拒绝。TAP 同时记录 `TimeoutError`、30,000 ms 及观察副本第 91 行，整项 34,502.424 ms。
- 页面时钟 2,558 ms 在可用的「添加附件」按钮坐标 (90, 757) 收到触摸开始及结束，2,560 ms 记录可信 click。2,561 ms 文件 input 收到脚本 click，此时用户激活标志仍为真。没有文件 change、页面异常、崩溃或被本观察器识别的选择器警告。
- 第 3、4 行加查文件 click 冒泡末端和 cancel。80 次均未见默认行为被阻止，同时各有一次 cancel、一次选择器交付和一次后续 change。不能仅凭 cancel 推断用户主动取消或选择失败。前一次超时没有这两项附加观察。

`stages` 逐组记录宽、拟模拟高度、图片数和 Node 侧步骤时间。`events` 依次为页面毫秒、事件、控件、横纵坐标、可信标志、按钮禁用标志和用户激活标志。两种时钟起点不同，只能在各自序列内比较。事件摘要只留添加按钮和文件输入相关字段，原始 TAP 日志不入库。

**保留未关闭。** 可将这次有事件证据的故障缩小到文件 input 接收 click 后、Playwright 交付选择器之前。原样工作台没有同次事件分解，不能反推它也失败在最后一组。相邻测试、尺寸次序、短时间多次选择、监听器切换均不足以解释全部结果。主线夹具和联调一起复核该边界。若再现，需在相同版本、相同等待下补取 Firefox 是否生成选择器通知及 Playwright 是否接收通知的独立计数。现有材料不能确认产品缺陷或将常驻监听当作修复。

## 复验

[未修改工作台](../../../integration/supplement_018_picker_workspace.py)、[观察](../../../integration/supplement_018_picker_trace.py)、[单跑对照](../../../integration/supplement_018_picker_control.py)和[相邻顺序](../../../integration/supplement_018_picker_pair.py)分目录。观察版在登录前安装被动事件监听，在整项尝试结束时一次性提取。未在原等待和点击之间插入异步操作。常驻监听只对照每次原事件的对象与次数。新运行使用独立编号，保留每个非零退出。以下命令可分别执行，某条失败后仍继续其他独立输入。

```sh
D=$(mktemp -d "$PWD/.local/picker018.XXXXXXXX")
"$PY" -EsB integration/supplement_018_picker_workspace.py "$MATRIX18" "$D/order" A
"$PY" -EsB integration/supplement_018_picker_results.py "$D" "$D/picker-order.jsonl" --workspace
"$PY" -EsB integration/supplement_018_picker_trace.py "$MATRIX18" "$D/neighbors"
"$PY" -EsB integration/supplement_018_picker_control.py "$MATRIX18" "$D/control" --repeat 4
"$PY" -EsB integration/supplement_018_picker_pair.py "$MATRIX18" "$D/pair"
"$PY" -EsB integration/supplement_018_picker_trace_results.py "$D" "$D/picker-trace.jsonl"
"$PY" -EsB -m unittest discover -s integration -p 'test_supplement_018_picker*.py'
```

本次先启动原工作台，记录第 97 项首败后另开一个隔离槽位顺序跑定位。两个槽位只读同一份装配矩阵，各自独立配置、端口、输出、浏览器上下文和网络命名空间。不能排除宿主负载影响。[复核程序](../../../integration/supplement_018_picker_trace_results.py)验证候选、派生脚本、原名、相邻次序、步骤、事件和失败栈。保留已确认的失败并返回非零。本轮原样前缀和相邻观察都含失败，复导摘要一致。

## Firefox 选择器通知计数

[另五轮相邻输入](picker-channel.jsonl)按同一 96→97→98 顺序运行，15 项均通过。共 20 次点击文件 input，Firefox 驱动会话收到 20 个 `Page.fileChooserOpened`，Playwright 服务端发出 20 个 `filechooser`，原等待取得 20 个选择器。各自的文件显示、触摸移除与草稿检查均完成。本轮没有再现超时，不能将这 20 次通知补作前述失败时的证据。

[独立观察入口](../../../integration/supplement_018_picker_channel.py)仅在锁定 Playwright 1.65.0 的 Firefox 驱动副本使用，先核对核心文件摘要和既有监听器。额外两个被动监听器只数事件，不记录消息正文，也不增加公开页面上的常驻监听器。`signals` 逐项记录尺寸序号、Firefox 驱动收到通知或服务端中转的标记、相对 Node 毫秒、当时的拦截标志。与同一时钟的 `armed` 和 `picked` 对照，每项均按顺序到达。驱动内部信号只供定位，通过仍要求可见交互和原始断言全部满足。

```sh
"$PY" -EsB integration/supplement_018_picker_channel.py "$MATRIX18" "$D/channel"
"$PY" -EsB integration/supplement_018_picker_trace_results.py "$D" "$D/picker-channel.jsonl" --channel
```
