# 四组按功能与交互编号核对

[联调方案](../progress/frontend-fe13-integration.md#four-pairs) · [固定定义](001/README.md) · [候选变更](007/README.md) · [汇总工具](../../integration/group_scope.py) · [输入核验](../../integration/group_scope_inputs.py)

[010](../acceptance/010/README.md) 冻结四组候选，007 对照上游变更，001 保留首批记录。A 为原版 Web 和 Python，B 为新版 Web 和 Python，C 为原版 Web 和 Rust，D 为新版 Web 和 Rust。每次只核算一批。以下命令只读固定 Git 对象和本批已发布的脱敏回执，不访问运行中的服务。

## 复算和查询

须先按[重放说明](../../integration/README.md#各组按编号的证据索引)准备同批的 `runtime/{A,B,C,D}`、`ui/{A,B}`、`units/summary.json` 与 `pairs`。增量批次、进行中的归档及缺组的总表不用于这一步。工具重建场景配对、四组运行索引和 Python 参考，逐文件核对摘要。模拟报告须经过三内核首轮、失败重放和拆分核对，按设备与组检查有效行。缺少输入或摘要不符时不写汇总。

在联调仓库根目录执行，输出目录须尚未创建。将批号换成 `001` 可独立核算首批，换成 `010` 时重建同批工程证据并核对 B 独立完成的 Python 检查。007 与 010 共用正式输入表，构建、运行号和每项回执单独验证。

```bash
python3 -EsB -m unittest discover -s integration -p 'test_group_scope*.py'
python3 -EsB integration/group_scope.py 007 --out "$space/groups-007"
python3 -EsB integration/group_scope.py 007 --lookup W08-071
python3 -EsB integration/group_scope.py 007 --lookup F24-053
python3 -EsB integration/group_scope.py 007 --lookup W19-346
```

## 从编号追到回执

所有文件按物理行编号，从 1 开始，TSV 的表头占第 1 行。`--lookup` 会重新核验输入并列出主线定义、对应汇总行以及该编号的证据位置。

| 输出 | 如何核对 |
| --- | --- |
| `features.tsv` | 1,442 个 F。定义行查固定 main 的 `docs/product-inventory/features/Fxx.jsonl`。索引行查 [001 功能表](001/features.tsv)的生效 W、主责操作和独立验收条件，以及本批各组 `runtime/<组>/features.tsv` 同一行。 |
| `interactions.tsv` | 7,152 条生效 W，每号只记一次。定义行查 `docs/product-inventory/interactions/Wxx.jsonl`，索引行查 [001 交互表](001/interactions.tsv)的归属、入口与前置，以及本批 `runtime/<组>/interactions.tsv` 同一行。 |
| `successors.tsv` | 6 个替换号。后继与后继行按顺序一一对应，后继行指新生成的 `interactions.tsv`。旧号不进入生效分母，旧号观察不转给新号。 |
| `archive-inputs.tsv` | 匹配固定前端提交中 FE10 的入口、任务名、参数、环境选择和内核。来源为该提交 `docs/progress/` 下的文件及行号。各组的行与结果按尝试顺序对应本批 `docs/acceptance/<批>/archive-<组>/jobs.jsonl`。 |
| `summary.json` | 批次、四组运行号、提交、输入与输出摘要、各组按唯一编号计数和配对交集。`counts` 中的“依据”互斥，“分项”沿用 [A 组统计](../../integration/baseline_scope.py)并允许重叠。“分项”里的“无上述依据”包括仅有关联或失败线索的编号。 |

**联调与归档列**采用“行号:组别”。例如 `25:AC|31:B` 表示 A、C 在同一输入第 25 行有该列的标签，B 在另一输入第 31 行有此标签。没有字母的组须回到输入表判断是否选取、是否中止或缺少对应断言。

- 联调观察和联调中止标签指本批 `pairs/profiles.tsv`，可沿文件名和各组行号查到原始场景。匹配时保留文件名、场景、浏览器和视口。001 保留各轮独立记录。007 只把 [43 套固定输入](../../integration/joint.py)计入联调观察，其他诊断及复测另见各组 `additional.tsv`。中止标签可能仍指上一条成功检查。
- 归档各列指 `archive-inputs.tsv`。两批各有 2,568 种历史输入，其中 2,271 种四组均选取，285 种只选 A/B，12 种只选 C/D。视口列按 `--narrow` 区分启动选项，具体窗口及业务条件查原脚本。相同输入可能在不同服务上使用不同的历史预期。任务完成仅说明取得符合旧预期的观察。首轮和末轮失败关联来自原定标签，实际可能没有执行到该步骤。
- `summary.json` 的 `shared` 对每列分别统计至少有一条同一输入同时命中指定组别的编号。即使各组都出现某一标签，分散在不同输入的标签也不计入该交集。

**A/B 的补充证据**独立列出。模拟列依次为 Chromium、Firefox、WebKit 和 Node，`观察@行号` 指本批 `ui/<组>/interactions.tsv`，再按列查 `attempts.jsonl`。Node 不算浏览器。AB 参考列指同批工程复算的用例行，已验证其表与 [001 用例表](001/units/python.tsv)逐字节一致。跳过、仅历史名称和独立脚本不算本批参考通过。C/D 不取 A/B 的模拟或 Python 工程参考，即使原始 001 索引附有这些列。

## 状态边界

- W 的实测状态沿用[运行索引](../../integration/observations.py)。联调整场完成且命中编号、归档末轮有检查或有条件及负例观察时为“部分验证”，否则为“未测试”。依据列依次取联调观察、归档检查、条件或负例、模拟直接、Python 参考、间接或触发、仅失败或跳过、无证据。其他列保留同时存在的线索。无证据只限此表检查的范围。
- F 的直接状态仅由直接带 F 编号的联调观察给出。“有观察 W”和“模拟直接 W”分别列数量，跨 F 共有的 W 不可相加推算总量。生效 W 数为零的 500 项须按验收入口另查前端、协议、服务或运维证据。
- 工具不自动给出产品“已通过”“未通过”“阻塞”“环境受限”或“不适用”。完整验收须结合实际业务断言、原生调用、异常恢复、[问题单](../issues/README.md)和各组专项。首败经过重放仍可追溯，缺标签也不能说明功能缺失。
