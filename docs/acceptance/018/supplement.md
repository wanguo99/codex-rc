# 018 补充复核

[10 轮输入](additional/runs.json)及[逐条结果](additional/paired.jsonl)共 160 条，119 成功、17 失败、24 未执行。含双设备先导。另有一次[排序重放](order-check/paired.jsonl)和[对应流水](order-check/runs.json)，3 成功、1 失败。只比较同一提交、同一组合和同一输入，不合并为一次结果。

|问题|输入和结果|判定边界|
|---|---|---|
|INT-024、025|C/D 三核双视口的 activity-earlier、activity-history 均完成，另有 Chromium 顺序核对。旧 creation-paths 12 次均止于 W10-019，未到目录回环。|旧读取期待保留空模型，与 INT-036 冲突。保留首败。在临时测试副本中要求仅有 valid-choice、展示名正确、无替身响应，目录检查和时限不变。重跑 12 场每次 17 个检查均完成，另有 12 个先导。没有将旧输入记为通过。|
|INT-035|WebKit 的 A 桌面和触摸立即刷新均在 FE3.account.scope 失败。各有 11 次旧文档读取、1 次新文档待办、1 次历史回执、1 次发送确认，但 reload_pending_errors 和页面错误各 1。等回显再刷新均成功。B 两种时机均过。|计数相符不能抵消页面错误。Chromium 与后续版本分查[刷新对照](../019/refresh.md)。|
|INT-040|开始把桌面逐项读取与触摸合跑，12 项在准备时拒绝。拆开后 C/D 的 Firefox 和 WebKit 触摸普通回执均过。桌面 C Firefox W09-226 漏排名标记 2.2.1.1.1，C WebKit 和 D 两核通过。|另一次 C Firefox 原样成功，Chromium 在 W09-227 重复排名记录 2.1.1.1.1，首次 Chromium 见[读取顺序](../019/refresh.md)。保留两个 2 值的不同位置，不能用普通回执或触摸验证替代桌面合并读取，也不能归入 INT-058。|
|INT-043|B/D 旧夹具摘要拒绝，12 项未执行。原生脚本按旧顺序读回时 C/D 各一条失败，断言名称齐全但空闲窗口所在位置已变。|按 018 原生订阅顺序，B/C/D Chromium 双视口 18 条含先导均过。要求第三台接入前先证实空闲、卸载与再接入，退避仍核六次异常及 1、2、5、10、20 秒间隔。未核实所有失权组合。|

[目录适配器](../../../integration/directory_018.py)只改测试断言，不改产品或响应。[订阅入口](../../../integration/discovery_018.py)固定四份脚本摘要，逐条比对先后顺序。两个入口沿用[成对复验](../../../integration/REPLAY.md)，以下为独立临时路径。

```sh
python -EsB integration/directory_018.py "$P18" "$M18" "$D/pages-filtered" --groups C D --engines chromium firefox webkit
python -EsB integration/discovery_018.py "$P18" "$M18" "$D/subscriptions" --groups B C D --engines chromium
python -EsB integration/replay.py "$P18" "$M18" "$D/reads" --groups C --cases ranks-reads --engines firefox chromium --views desktop
```

即使驱动返回非零也应保留当次输出，以 replay_evidence.py 核对，另建目录复验。

## 触摸归档、拒绝创建和搜索

- [A/B 游标](pages-python/paired.jsonl)及[批次记录](pages-python/runs.json)用 Chromium 双视口另验 16/16。两组既有模型行为满足旧目录输入。不能将此解释为无效模型过滤符合 INT-036。
- [B/D 的三轮触摸](catalog-check/paired.jsonl)及[运行索引](catalog-check/runs.json)共 40 条，含先导，38 成功、2 失败。INT-012 的 160 字符搜索及别名、目录上限、游标均有 Chromium、Firefox 触摸记录。INT-032 的 D Chromium 原样运行最后成功项为 FE4.batch.cold，随后第 143 行等待原有数量的归档按钮超时。原样首轮没有同刻按钮信息。增加观察后和绑定当前控件后各四场，归档与恢复均确认是同一按钮，待处理两项、忙碌且锁定，提交次数、已确认数、逐件原生操作和最后版本有独立记录。不能以最后成功项推断首个失败条件。
- INT-033 的 D Firefox 原样完成，增加分项断言后 preflight 为 0，拒绝、警告、按钮、名称、路径及单次提交均为 1。先后两次[独立重放](create-check/paired.jsonl)（[流水](create-check/runs.json)）均成功。初版新增检查比较响应先后，可能放过已派发但尚未响应的写入。[修订版](../../../integration/creation_018.py)对请求和响应共用事件序号，要求三条回执均早于实际 H081 派发。另跑[先导和业务](create-bound/paired.jsonl)均通过（[流水](create-bound/runs.json)）。
- [独立复核](catalog-control.jsonl)含八场锁定与五场创建，含失败场。创建的 H045、H070、H067 均按序收到 200 后才派发 H081。失败场请求序号 22、23、24、25，第三条读取 3450 ms 完成，3454 ms 提交。轨迹不含设备、响应正文或动作开始位置，不能倒推首轮为何返回 false，也不能确认原生创建次数。保留首败。
- 使用 `python -EsB integration/catalog_018_results.py "$PRIVATE" "$NEW"` 回查相应原件、请求号和采样。首次和追加重放均在独立目录内完成，未改动 017 的测试或历史归档。
