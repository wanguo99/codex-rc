# 001 · A 组单独计数

[每条记录](browser/profiles.tsv) · [重复输入](browser/repeated.tsv) · [来源及汇总](browser/summary.json) · [四组对照](../pairs/README.md)

只取 [001](../../../acceptance/001/) 中带 A 的 51 份顶层浏览器回执，固定至 `bb682a92`。每行保留文件名、行号、场景、浏览器、视口和结果。该组程序的运行号、每份回执的摘要及首次入库提交可在汇总中核对。先导用于证实双端前提，不列入业务成功数。不同轮次的多次观察不会相互覆盖。

| 统计范围 | 通过或只见通过 | 未通过或只见失败 | 成败并存 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 双端先导次数 | 134 | 0 | 不适用 | 134 |
| 业务执行次数 | 732 | 121 | 不适用 | 853 |
| 业务场景、内核和视口的不同组合 | 711 | 104 | 3 | 818 |

121 条未通过中，85 条断言未满足、24 条超时、9 条为夹具或报告不全、3 条成功取得已知差距的证据。不能将脚本退出 0 一概算作业务通过。162 个场景名形成 818 种组合，33 种有多条记录。这里按 A 组自身输入去重，四组均有记录的交集另查四组对照。

三种成败并存的输入都在 WebKit。[桌面和触摸上传](../../../acceptance/001/browser-gaps.md)首次在最终页面检查失败，两次复测均通过。触摸下的计划保留首次未取得完整报告，单独复验通过。三条首次记录保留。

首轮、附加复测及诊断的依据逐行列出。重复输入中还有 17 行未取得完整的执行先后依据，不以文件名字典序或 Git 提交顺序推断。归档任务、独立脚本和新批次分别计数。

从联调仓库根目录复算，需保留 Git 完整历史。表格采用稳定排序，摘要同时核对文件内容和版本。

```bash
python3 -EsB integration/baseline_profiles.py 001 "$space/001-A-browser"
diff -r docs/comparison/001/baseline/browser "$space/001-A-browser"
python3 -EsB -m unittest discover -s integration -p test_baseline_profiles.py
```

[联调 04 验收报告](../../../acceptance/001/A.md)列出[全部服务历史重放](triage/failures.tsv)、[领域统计](scope/summary.json)和[逐场输入](../runtime/A/scenarios.tsv)。首轮与原样复验分列。
