# 007 · 前后端台账变化和独立实测

[固定来源](../../acceptance/007/versions.json) · [全部统计](ledger/counts.json) · [逐条变化](ledger/changes.tsv) · [19 条验证范围说明](ledger/remaining.tsv) · [同批浏览器对照](pairs/profiles.tsv)

以 [001 的功能与交互定义](../001/README.md) 为准，用 007 的前后端提交重新生成全表。两次主线均为 `315a1e8b`。1,442 个 F、7,152 条生效 W、6 个替换号及其终点、验收入口、主责关系和前置条件逐列一致。140 个操作及 66 条消息或控制行为的两张表逐字节相同。可沿用主线定义和索引。各次运行结果单独核算。

## 哪些证据有变化

- Rust 更新了 58 个 F 的来源和证据，状态均未变。队列中 937 项已实现、5 项部分实现。另有 18 项记为不适用，需要逐条审查。
- 前端更新了 88 个 W 的证据，其中 69 条状态不变，19 条从已验证通过改为部分验证。取最后一次记录，共 4,150 条已验证通过、3,002 条部分验证。4 条使用新版模拟接口，15 条使用新版 Web 和隔离 Python。逐项核过[分支原始记录](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13-results.jsonl)的编号、提交、状态、验证方式和适用范围。
- 这 19 条都写明未覆盖的条件。W08-071、072 核过选中行，未覆盖置顶、颜色和侧标。W18-619、625 未穷举审批场景。其余 15 条涉及工作计划、目标和重新接入。W19-115 有旧恢复路径失败，W19-269 有旧轮次缺报告。W19-282 只验证了目标修订冲突，本批还要区分 [A/C 与 B/D 的草稿行为](../../acceptance/007/drafts.md)。不能将这些标注统一当成新增的产品退化，或覆盖首轮失败。

## 如何核对

`changes.tsv` 按 F、W 编号列出前后状态、提交和证据位置，位置相对各自分支的 `docs/progress/`。查未变化行时沿用 001 的登记。所有运行结论须查 [007 同批结果](../../acceptance/007/README.md)。主线或定义变更时，脚本拒绝生成增量，需从头核对新清单。

```bash
python3 -EsB integration/ledger_delta.py integration/batches/007.json .local/ledger-007
for file in changes.tsv remaining.tsv counts.json
do
  cmp ".local/ledger-007/$file" "docs/comparison/007/ledger/$file"
done
```
