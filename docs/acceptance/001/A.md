# 联调 04 · A 组原版基准验收

**结论为未通过。** A 组按计划完成了全量输入、失败重放和差距登记。原版自身存在两项可复现的 P0 编辑丢失，分别是[保存期间的常用提示词](../../issues/INT-006.md)和[重接后编辑的目标](../../issues/INT-048.md)。两项均应由主线复核。后续各组应验证能否保留用户最后一次输入。

[九类业务场景](A-scenarios.md) · [固定构建](matrix.json) · [来源](versions.json) · [前端交互](../../comparison/001/runtime/A/interactions.tsv) · [功能编号](../../comparison/001/runtime/A/features.tsv) · [已知问题](../../issues/README.md)

## 各类证据

| 覆盖范围 | 观察结果 | 能说明什么 |
| --- | --- | --- |
| [工程](engineering-A.json) | 框架、契约、集成、前端、后端五项完成。操作 58/58，工作台 406/406。Python 发现 1,011 项，跳过 10 项，其余通过 | 本组单文件实测启动。工程结果与功能判断分开 |
| [双端和页面](../../comparison/001/baseline/README.md) | 双端先导 134/134。业务执行 732/853，121 次未通过。818 种输入中 711 种只见通过、104 种只见失败、3 种两者都有 | 三内核、桌面和模拟触摸。重测保留首次结果 |
| [服务历史归档](archive-A/summary.json) | 首轮 2,556 个唯一输入。取得观察 2,251 个，失败 305 个。原样复验全部 305 个后新增 11 个观察，294 个仍未满足 | 逐任务读回私有文件，保留[全部 2,861 条](archive-A/jobs.jsonl)。取得观察不等同于功能正确 |
| [网页历史断言](../../comparison/001/ui/README.md) | 三内核首轮通过 4,162/4,368，失败 205，跳过 1。原组与拆分复验均保留，合计 573 份运行回执 | 只判定对应的模拟工作台检查。无真实目标和实际手机结论 |
| [固定负载](performance.md) | 原版工程限额 38 项，启动、目录和交互成本按固定样本保留 | 仅比较指定输入，不能推算长期稳定性。误启动后停止的浏览器长时任务未使用 |

## 如何处理 305 个失败输入

[逐项分类](../../comparison/001/baseline/triage/failures.tsv)及[失败落点](../../comparison/001/baseline/triage/details.tsv)涵盖首轮和复验共 599 条失败记录。重跑后仍有检查断言 142、等待超时 84、执行异常 17、页面或请求异常 16、证据不足 15、断言待查 13、夹具待查 6、历史记录差异 1。同一编号可能关联多项输入。超时或夹具中断保留到对应检查点，不能直接归为独立产品缺陷。

[手动恢复提示](../../comparison/001/baseline/triage/draft-notice.tsv)单列 24 项位置观察，对应 [INT-052](../../issues/INT-052.md)。包括 390 像素宽页面的错误可见性和重新请求。基准组此处未借用 B 的对照结论。

## 逐项查证

[分域统计](../../comparison/001/baseline/scope/summary.json)保留 1,442 个 F、7,152 个生效 W，另在运行表中保留 6 个历史后继。按证据优先顺序，2,917 个 W 有联调或归档检查，441 个只归入条件或负例，2,053 个归入模拟直接证据，69 个归入 Python 参考，1,672 个缺少上述依据。五项相加为 7,152。后两类均不得直接签收。

[功能分布](../../comparison/001/baseline/scope/features.tsv)中有 500 个 F 无生效交互，433 个有关联的 Python 参考。参照[非页面能力](../../comparison/001/nonweb/)和[历史适用性](../../comparison/001/legacy.md)另判。跨域搜索使用 [A 组运行统计](../../comparison/001/runtime/A/results.json)及[交互分布](../../comparison/001/baseline/scope/interactions.tsv)。单一检查命中无法代替整个 F 的验收。

## 重放

依照[历史归档](../../../integration/README.md#ab-历史任务)和[工作台实测](../../../integration/README.md#001-浏览器历史断言)准备 001 的独立目录。A 组首次任务不可裁剪。本次按互斥的 239、39、27 个失败输入分别复验，重放使用同名输入和本次失败清单。校验归档后可按[分域核对](../../../integration/README.md#a-组按领域复核)复算，以下命令以联调仓库为起点。

```bash
python3 -EsB integration/observations.py integration/batches/001.json docs/acceptance/001 docs/comparison/001 "$space/001-A" A
diff -r docs/comparison/001/runtime/A "$space/001-A"
python3 -EsB integration/baseline_scope.py 001 --out "$space/001-A-scope"
diff -r docs/comparison/001/baseline/scope "$space/001-A-scope"
python3 -EsB integration/baseline_scope.py 001 --lookup W19-282
```
