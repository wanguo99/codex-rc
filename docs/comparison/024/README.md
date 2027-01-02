# 024 · A/B 功能与交互对照

2027-01-01。[固定输入](../../acceptance/024/README.md) · [计数](coverage.json) · [F 归属](features.tsv) · [W 命中及停止位置](interactions.tsv)

按主线 `2ab97024` 的 1,442 个 F、7,152 个有效 W 对照 `1d9a091b23cbc18c78835e9f734baf4d9870ec3d` 的两份标准流水。沿用[已有口径](../018/README.md)，只纳入回执、退出、追踪和检查编号符合要求的通过行。计数包含重复先导，组内 W 去重。未统计独立 Markdown 专项、合成故障控制、工程测试和其他批次。

|组|有直接通过标记的 W|无直接通过标记的 W|有停止标记的 W|有直接通过标记的 F|仅按 W 关联的 F|
|---|---:|---:|---:|---:|---:|
|A|155|6,997|1|0|71|
|B|158|6,994|0|0|73|

[优先项](../../acceptance/024/priority/paired.jsonl) 40 行与[业务](../../acceptance/024/business/paired.jsonl) 88 行合计通过 121 行、失败 7 行。失败含 A 的原提示词输入六场和拆分观察一场，不能解释为七个产品问题。通过标记仅表示某项断言得到证据，不能推定整个 W 或所属 F 已完整验收。通过行中的 HTTP 事件也不能直接推定所有协议分支通过。

```sh
"$PY" -EsB integration/coverage_018.py docs/comparison/024 --batch 024 --check
```
