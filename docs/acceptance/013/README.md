# 013 · 响应体中断与只读重试

[固定来源](../../../integration/batches/013.json) · [版本](versions.json) · [装配核对](freeze.json) · [构建与双端接入](increment.json)

相对 [012](../012/README.md)，主线 `315a1e8b`、后端 `cae2643a` 不变。使用联调 `49b576bf` 和前端 `2a380d0d`，独立装配 B、D。前端 `661cc2c3..2a380d0d` 两笔提交涉及 9 个文件。

- `7d94c8a6` 收紧 FE13 验证工具的混合归档与摘要字段检查。[前端工具自检](frontend-checks.json) 14 个模块、120 项通过。
- `2a380d0d` 处理成功状态码之后响应体读取失败，检查只读请求恢复、取消及身份变化。需要区分读到响应头、完成响应体和业务生效，写操作不得自动重放。

| 组合 | 后端 | 单文件字节 | 程序 SHA-256 前缀 | 页面文件 | 页面 SHA-256 前缀 |
| --- | --- | ---: | --- | ---: | --- |
| B | Python | 48,950,424 | `2c0f2ed97adc` | 281 | `f1866f7019f7` |
| D | Rust | 30,873,592 | `a750b9ea2bd6` | 281 | `f1866f7019f7` |

两组 Devtool 构建、页面与压缩资源、登录连接和双端接入通过。结果仅用于前端增量复验，完整四组候选仍以 [010](../010/README.md) 为准。

[首条消息、额度和计划手势](navigation.md)含两批原驱动、全部失败原样复验、独立截断与请求计数。D 在 [INT-044 撤下对照](dismiss.jsonl)的 Chromium 桌面首轮无有效报告，[复验](dismiss-again.jsonl)取得 5 个检查点后停在 `INT.goal.unmanageable`，其余视口与 B 未见该失败。

## 工程复验

[B](engineering-B.json) 和 [D](engineering-D.json) 各自 9 份 TAP 报告均为 1,412/1,412，其中 FE13 为 377 项。两次独立构建各自与本批矩阵的对应程序逐字节相同。B 工程命令成功，D 的 [Rust 用例](quality.json)通过 499 项、忽略 4 项。可信审计材料缺失，D 工程最终退出 2，保留 INT-018。[跨提交核对](../014/binaries.md)另列 013、014 的版本信息差异。

## 相邻场景

[首轮](adjacent.jsonl)分别在 B、D 核对 22 类业务输入，覆盖三内核、桌面和触摸模拟。共 276 次，含 12 次双客户端先导。B 组 131/138，D 组 132/138。B 的 WebKit 桌面草稿原件没有形成有效报告，[重放](draft-again.jsonl)先导和草稿均通过。

两组在权限撤下后各 6 次未完成原检查，[B 重放](permission-B-again.jsonl)及 [D 重放](permission-D-again.jsonl)仍止于 `FE8.limits.enabled` 之后的等待，均另有 6 次先导通过。原预期与[撤下对照](dismiss.jsonl)分别记录，INT-044 保持待核。首轮、重放和对照都使用[相邻测试入口](../../../integration/navigation_catalog.py)，按行中 `case`、`group`、`engine` 和 `view` 选择，脚本自动执行双客户端先导。
