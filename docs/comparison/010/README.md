# 010 · 逐次复验与 007 同输入对照

[固定版本](../../../integration/batches/010.json) · [四组构建](../../acceptance/010/matrix.json) · [同批验证记录](../../acceptance/010/README.md) · [台账变化](ledger/README.md) · [历史适用范围](legacy.md)

从 007 到 010，主线 `315a1e8b` 和后端 `cae2643a` 未变，前端从 `b302558d` 更新至 `7b73c57c`。A、C 是原版页面在各自批次独立运行的参考。它们也出现了运行差异，不能把批间的每个变化都归于前端提交。010 为本轮问题对照的四组样本，后续 B、D 有独立增量。

## 43 套首轮和失败重放

两批按套件、组、场景、内核和视口匹配 [4,250 条输入](changes/runs.tsv)，含 3,674 次业务检查、576 次双客户端先导。下表只统计 010 首轮及与之对应的失败重放。

| 组 | 业务首轮 | 业务首败 | 业务复验仍未通过 | 先导首轮 | 先导首败 | 先导复验仍未通过 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A 原版页面、Python | 923 | 125 | 122 | 146 | 2 | 0 |
| B 新版页面、Python | 908 | 16 | 15 | 137 | 0 | 0 |
| C 原版页面、Rust | 925 | 151 | 149 | 147 | 0 | 0 |
| D 新版页面、Rust | 918 | 70 | 66 | 146 | 1 | 0 |
| 合计 | 3,674 | 362 | 352 | 576 | 3 | 0 |

[365 条首败](retests/failed.tsv)均有同条件复验，含未形成报告的输入。13 条随后通过，352 条仍未通过。复验时另有 195 条对照，194 条通过，C 的[账号套件](../../acceptance/010/retests/accounts.json)有一条 Chromium 桌面先导未通过。这些对照没有并入首轮分母。完整的[业务条目](pairs/review/cases.tsv)、[先导条目](pairs/review/clients.tsv)及[异常索引](pairs/review/exceptions.tsv)还收录了早期补充文件。核对首败和复测数应按[复验口径](retests/summary.json)取数。

## 需要继续排查的变化

- [按组核对](changes/groups.tsv)显示 18 个业务输入由未过变为通过，17 个由通过变为未过。007 仅 D 失败的 4 个浏览器输入在 010 均取得成功样本，包含登录等待和夹具报告的差异。是否已经修复仍需核查原始断点。
- 这 17 个业务输入中 7 个复验仍未通过。A、B 在 WebKit 桌面读取空白页即时状态失败，C 的目标预检超时，A、C 的待办移除检查和 C 的手势排序断言失败。B 触摸排序的正式复验缺报告，另有[独立计数对照](../../issues/INT-064.md)。按 [逐行对照](changes/runs.tsv)中“007通过010未过”和非通过的“复验结果”定位。
- [34 个已登记问题的 85 条分组线索](changes/contexts.tsv)按场景筛选。多个问题可能共用场景，断点、步骤和具体责任需回到问题单核查。原版 A 另列[同条件重复观察](baseline/browser/repeated.tsv)。[接口](protocols/README.md)和[无直接页面的功能](nonweb/README.md)另计，避免用局部浏览器结果覆盖独立验收要求。

## 复算

指定两个尚不存在的输出目录，保留历史记录。先按各套件和先导复核首败，再按两批同输入建立对照。逐字节对比输出文件与本目录的 `retests/` 和 `changes/`。

```bash
python3 -EsB integration/joint_repeat_summary.py "$OUT/retests"
python3 -EsB integration/joint_delta.py "$OUT/changes"
diff -r docs/comparison/010/retests "$OUT/retests"
diff -r docs/comparison/010/changes "$OUT/changes"
```

## C、D 历史记录

同组内按同名任务和内核核对 007 与 010 的历史重放。两批各组均有 2,283 个输入，两次使用相同的 FE10 历史定义。C 有 6 个从未取得观察变为取得，3 个反向变化。D 对应 5 个和 7 个。D 后 7 个中有 6 个是桌面和窄屏在三种内核下遇到过期登录的上传，剩余 1 个为 WebKit 窄屏的受控发送前检查。

[变化行](triage/rust/changes.tsv)按组列原始归档的全部行号。复算可在仓库根目录运行 `python3 -EsB integration/rust_replay_delta.py "$OUT"`。该程序检查两个固定提交的原始任务、历史定义、浏览器内核、测试次数和输入摘要，保留首败和唯一一次复验。只有末次状态发生变化时才进入差异表。首轮、复验或断点有差异时查[完整首败表](triage/rust/failures.tsv)。

[C 交互统计](runtime/C/results.json)有 1,733 项部分验证，[D](runtime/D/results.json)有 1,771 项。独立运行、历史观察和间接证据均可按原位置查证。本次只比较两组 Rust 归档，执行 `candidate_rust_archive.py compare` 时未带 `--with-python`，未将 007 的 A、B 代作本批对照。
