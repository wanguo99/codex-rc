# 007 · 旧请求保存主题时保留菜单和计划排序

[F21-138](../../product-inventory/features/F21.md#f21-138) · [W24-788](../../product-inventory/interactions/W24-08.md#w24-788) · [40 步双设备记录](preference-retention.json) · [构建来源](matrix.json)

四组实际单文件各启用独立状态和两台合成设备。每组 10 步、3 次启动，合计 H015 读取 80 次、H016 保存 28 次。每组有 9 个检查点在读取接口前验证对应个人库的外观、菜单、计划和聊天四张表。两台设备在每一步都读到相同的预期内容和修订号。

| 输入 | 四组 H016 结果 | 双端及独立存储结果 |
| --- | --- | --- |
| 初始读回后完整保存 | 200 | 修订 0 → 1。浅色、两个非默认菜单字段、计划正序、聊天侧滑与按钮 |
| 另一台设备按旧格式改用深色，省略菜单两字段、计划排序和两个聊天字段 | 200 | 修订 1 → 2。只改变主题，五个省略字段继续有效 |
| 以旧修订发旧格式及完整请求 | 409、409 | 保持修订 2，未发生部分更新 |
| 计划排序显式传入空值及未知值 | 422、422 | 保持修订 2，正序不变 |
| 首次重启、改为倒序、再次重启 | 保存时 200 | 启动读到修订 2 的正序。改为倒序后修订 3，再次启动仍为修订 3 的倒序 |

`sessionMenuActions` 和 `sessionMenuOrder` 均逐值核对，`planStageOrder` 对照 `forward` 与 `reverse`。这项直接核验旧形态请求和最终状态。没有使用实际旧客户端或浏览器，没有在写事务中注入数据库故障。内部回滚能力仍需单独验证。不能据此判定所有菜单手势及 W24-098 已通过。

```bash
python -EsB integration/preference_retention.py "$matrix" "$space/007-preference-retention"
python3 -EsB -m unittest discover -s integration -p test_preference_retention.py
```

按[同批隔离要求](../../../integration/README.md)用独立的新目录，运行时复核固定的四组单文件、夹具和脚本。
