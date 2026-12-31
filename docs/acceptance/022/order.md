# 022 · 排序回读、上传和提示词

[候选](README.md) · [四个运行号](order/runs.json) · [18 行回执](order/paired.jsonl) · [时序和接口计数](order/timing.json)

2027-01-01。在真实页面与合成 SSH 下，B 使用固定 Python 测试服务，C、D 运行 Rust 单文件。18 个输入均通过，含 7 个双设备先导和 11 个专项。Chromium 158.0.8127.18，C 另用 Firefox 159.0。每次单独运行，未改用例时限。没有恢复旧批次丢失的日志。

## INT-064

B 的 Chromium 触摸模拟运行 `ranks-confirm`，同时复核 W09-239、127。最后一次长按后期望行、旧坐标命中行和实际命中行均为 2，纵向位移为 0。H114 包含一次 409，末次请求 104 在 14159 毫秒发出，夹具取得真实 200 后按用例丢弃响应，浏览器在 14255 毫秒记为失败。切换前后不以请求地址相同来判断回复归属。

- 页面为两个目标发出 H073 序号 105、106，均于 14281 毫秒收到 200。只取最终写入后发出的请求对象，两个目标各一条。读回修订为 3 和 2。
- 测试脚本随后调用 onPage，另发 107、108，修订相同。不得把这两次独立核对算作页面额外读取。
- 目标次序、提交位置及最终读回均为 0213。15 项检查点见逐行证据。此次没有超时或缺报告，未能重建 010 第二次运行丢失的标准错误，IT222 仍待定位。

## INT-040

每组逐个改变 13 个真实 H114 成功回执的副本，对照 W09-226 至 238。检查损坏回执后页面的警示、读取次数、最终快照与原成功回执的对应关系，确认没有重放排序。各输入 41 个检查点。每个变体均收到一个真实 200，两个目标各一次 H073 回读。记录中的五个 1 分别对应两个目标的回读计数、快照相符、排序提交增量和夹具写请求计数。

|组合及内核|第一次 H114 前 H073|13 次提交后 H073|H114 成功|
|---|---:|---:|---:|
|B Chromium|2|26|13|
|D Chromium|4|26|13|
|C Chromium|2|26|13|
|C Firefox|4|26|13|

早于第一次写入的 2 或 4 次读取单列。本次未看到 018 C 写后多读，首轮具体原因仍不明。没有扩展到同号目标和键盘越界的 INT-058。

## B 的其他短测

- INT-008 在桌面及触摸模拟各 84 个检查点，包含图片和工程文件在途、草稿、进度、W16-228～230 和原生计数。每个视口有一次 H096 的 200，H101 的 201、409、422 分别为 4、3、1 次。未混入[应答被截断的独立反例](transport.md)，不解释首次偶发失败。
- 常用提示词两种视口各 6 个检查点，包括 W15-158 直接保存、W15-131 重新核对及 W15-165 两个后续检查。保留 INT-006 历史关闭依据，不等同于所有初始化时序和故障恢复已验。
- 排序冲突中的已读处理共桌面 8、触摸 7 个检查点，都包括 W09-215。该结果只适用于 B，未推断 INT-049 在 D 的首次超时原因。

## 重建

为四次运行分别设置独立临时目录。使用固定配置 P、矩阵 M 和全新私有目录 T。令 M 为 T 下的 matrix。配对工具自动包含 clients。

```sh
"$PY" -EsB integration/replay.py "$P" "$M" "$T/confirm" --groups B --cases clients ranks-confirm --engines chromium --views touch
"$PY" -EsB integration/replay.py "$P" "$M" "$T/receipts" --groups B D --cases clients ranks-reads --engines chromium --views desktop
"$PY" -EsB integration/replay.py "$P" "$M" "$T/files" --groups B --cases clients uploads prompts-current ranks-seen --engines chromium --views desktop touch
"$PY" -EsB integration/replay.py "$P" "$M" "$T/reads-c" --groups C --cases clients ranks-reads --engines chromium firefox --views desktop
"$PY" -EsB integration/replay_evidence.py "$P" "$M" "$T/proof" "$T/confirm" "$T/receipts" "$T/files" "$T/reads-c"
```

原件复核用 `python -EsB integration/order_022.py "$T"`。首次读取器误从逐行结果读取批号，因字段不存在中止，未导出时序。已改为核每轮运行号对应的批号，用矩阵及原始输入重建 18 行。另查最后一次写入后页面与工具读取边界，缺少必要检查点、多读、重排响应跨过核对边界均拒绝。
