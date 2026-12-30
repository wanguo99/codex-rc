# 007 · 原版工程复验

[矩阵](matrix.json) · [A 工程回执](engineering-A.json) · [前端预算](quality.json) · [主线直接检查](direct.json) · [独立脚本](reference-Y.json)

## A 原版 Web 与 Python

原版工程另开干净目录，Devtool 执行框架、前端、契约、集成和后端检查，各阶段回执均通过。工程构建与矩阵各有一个运行号，页面及程序摘要分别一致。前端操作 58/58，工作台 406/406。Python 共 1,011 项，通过 1,001 项、跳过 10 项。单独执行的终端 4 项、事件检查 3 项和回执 6 项均完成，终端与事件脚本使用 Python。不能用运行参数中的 `chromium` 推断浏览器覆盖。

- [逐模块复算](../../comparison/007/units/summary.json)核对四个工程同版主线 104 个模块，逐项校验测试名和跳过名摘要。由本批独立生成的 `python.tsv` 与 [001 表](../../comparison/001/units/python.tsv)逐字节一致，SHA-256 为 `fb4f6a4fd59a62d25584f373f0011010b3415fe622f42e25f020249ca8284201`。只存一份相同内容。1,002 个历史 U 中 990 项通过、10 项跳过、2 项仅保留历史名称，当前断言已变化，另 11 项当前测试通过。历史名称、平台及独立脚本的计数见[索引说明](../../comparison/001/units/README.md)。
- Y001～019 在 A 的网页资源上 19/19 通过。主线 Python 直接检查 17 次，16 次通过。F19-007 的空名称模型仍在列，保留 [INT-036](../../issues/README.md)。这里的目录由受控输入生成。与[001 单文件返回](../001/direct.md)分开统计。
- 原版资源预算脚本核对 38 个上限。身份迁移检查在 17 处记录 19 个调用或引用。各自的文件、锁及限额摘要见回执。

## 已运行的同批工程对照

[B](engineering-B.json)、[C](engineering-C.json)、[D](engineering-D.json)的结果用于核对构建、预算和 Python 测试来源。B 工程完成，C、D 各在可信审计处退出 2。两组主线 Python 测试均已执行，不能据此签收后端。尚无可信的外部审计及独立校验值，保留 [INT-018](../../issues/README.md)。此处不判断后续阶段是否通过。

## 复核方法

按[工程测试与取证](../../../integration/README.md#归档工程回执和增量)使用 007 版清单、完整矩阵以及同版本的独立工程目录。复算下列回执需提供四份对应工程日志，按 A、B、C、D 排列。只核对公开的测试名索引时仅需前五行。实际检查使用普通用户和断网隔离区，各输出均需新路径。

```bash
pins=integration/batches/007.json
book=docs/acceptance/007
python3 -EsB integration/unit_index.py "$pins" "$book" "$space/units"
cmp "$space/units/python.tsv" docs/comparison/001/units/python.tsv
cmp "$space/units/summary.json" docs/comparison/007/units/summary.json
python3 -EsB integration/quality_results.py "$pins" "$book/matrix.json" "$space/quality.json" \
  --logs "$logA" "$logB" "$logC" "$logD"
python -EsB integration/reference_lab.py "$pins" "$matrix" "$space/direct" "$space/direct.json"
python -EsB integration/reference_cases.py "$pins" "$matrix" "$space/reference-Y" "$space/reference-Y.json"
```

直接检查发现空名称时返回 1，先核对上述失败和其他 16 项，再单独启动下一命令。`reference_cases.py` 原始入口包含 A 和 B 两次独立检查。
