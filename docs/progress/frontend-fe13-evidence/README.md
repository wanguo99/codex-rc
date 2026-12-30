# FE13.16 · 查阅运行记录

2026-12-30 · [交付结论](../frontend-fe13-delivery.md) · [问题与复验条件](../frontend-fe13-open.tsv) · [完整功能映射](../frontend-fe13-features.jsonl) · [后续观察](../frontend-fe13-results.jsonl)

## 如何读版本

产品定义、原版 Vue 和 Python 均以 `315a1e8b986f4692015035fe19a591ed0c86f46a` 为准。本目录按检出版本分开给证据，未将不同候选凑成一次全量运行。

- [b302558d](b302558d/summary.json) 是已完成全部采集、含失败的历史 A/B 包。对应[第一份对照](../frontend-fe13-acceptance.md#fe13-r14)。当时汇总退出 1。文件 [SHA256SUMS](b302558d/SHA256SUMS) 的 SHA-256 为 `a311fa89f565d198be2da94daaa587010159a32e11e8185a8860b263885bfddb`。四个条目的哈希均与当时公布值相符。
- [后续四版的 Python 回放](replay.tsv)只计结束记录完整、任务集合相符、报告及日志字节摘要已核对的批次，按任务名去重，保留首轮及最后观察数。`outsideClosedBatches` 为每版每组的 2,556 个既有任务中未纳入闭合批次的数量。`batchListSha256` 对按开始时间排列的批次名、结果文件摘要、快照摘要三元组数组做紧凑 JSON 编码后取 SHA-256。独立服务、工作台测试和后面的专项另列。
- [收尾版本的专项](../frontend-fe13-pairs-5cc8.tsv)、[协同取证](../frontend-fe13-collab.tsv)、[布局](../frontend-fe13-viewport.tsv)对应 `5cc8be9c91411479e6b0c547964b2a0d14447521`。补充分项探针使用 `933450534963e9aed092972646ebcfaf5b9d6c92`，产品代码没有变化。第 1,348～1,359 条追加观察区分错投和额度计时异常。第 1,360～1,366 条保留[更新包原始失败与测试修正](../frontend-fe13-acceptance.md#fe13-directory-order)，复验用 `e6cc81e7` 的脚本配 `5cc8be9c` 的页面。
- 按所有者新要求中止多版重复运行。保留已得到的首败、异常、重试和中止边界。后续版本没有另一份完整的全量包。取代早期“最后附修订版本完整包”的预期，实际交接使用一份历史全量加各版独立增量。未测或仅触发的编号仍须按证据补齐。

## 从一个编号开始

在本分支仓库根执行。下面只读本地 Git 与脱敏文件，不启动浏览器、服务或业务请求。`--id` 可重复，多个编号分别输出一个 JSON 对象。需要向单个 JSON 解析器传值时只选一个编号。

~~~bash
py=.venv/bin/python
sa=scripts/frontend_acceptance
dir=docs/progress/frontend-fe13-evidence/b302558d
history=b302558d2a668e7209625077e6f33e460dc6140b
current=5cc8be9c91411479e6b0c547964b2a0d14447521
book=docs/progress/frontend-fe13-results.jsonl

(cd "$dir" && sha256sum -c SHA256SUMS)
"$py" -B "$sa/fe13_lookup.py" --commit "$history" --evidence-dir "$dir" --id W19-346
"$py" -B "$sa/fe13_mapping.py" --check --candidate "$history" \
  --evidence-dir "$dir" --with-attempts --results "$book" --id F11-030
"$py" -B "$sa/fe13_mapping.py" --check --candidate "$current" --results "$book" --id W16-238
~~~

`--candidate` 决定源码定位所对照的提交。`--evidence-dir` 的完整包只允许配它自己的检出。`--results` 按原编号追加不同时间的记录，先看每行 `commit`、`testCommit`、`group`、`backend`、`status` 和 `remaining`。单独的 F 不从关联 W 推断结论，替换号按 `successors` 查每一个后继。若仓库副本不含完整 Git 对象，可在带有本仓脚本与映射的文件副本中给 `fe13_lookup.py` 追加 `--archive` 及上面独立公布的清单摘要。

## 读取原始分类

[逐条观察](b302558d/observations.jsonl)每个生效 W 一行。每组下按 Web、历史回放和服务专项保留不同证据等级。[失败历史](b302558d/python-failures.jsonl)是 502 个曾经失败的 Python 任务，[Web 批次](b302558d/web-records.jsonl)是 366 批，两者首行均为元数据。一次任务可涉及多个编号，同一编号也可能在不同条件下有通过、失败或未到达的分支。查到检查标签、源文件位置或三核直接观察，均不足以宣告完整功能通过。包内不包含身份、会话、设备实值、目录、截图或原始服务日志。
