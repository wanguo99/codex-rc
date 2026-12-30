# 001 · 四组同输入中 D 组末轮单独失败的八项

[四组交集](../four-way.json)中有 2,271 个共同归档输入。仅取 `archiveLatest.onlyD`，逐项核对 [D 组记录](../../../acceptance/001/archive-D/jobs.jsonl)的两次原件及执行日志摘要。**三项只差历史说明中的计数，三项在换代后未等到列表响应，一项未到达上传，一项在恢复按钮检查处超时。** 后两项的历史断点与独立观察分开说明。这里的“单独”只针对当时的末轮结果，无法据此判定新版特有问题。

[固定版本](../../../../integration/batches/001.json) · [构建组合](../../../acceptance/001/matrix.json) · [归档对照](../groups/archive-inputs.tsv) · [原始异常分类](rust/failures.tsv)

| 对照行 | D 组首轮 / 末轮 | FE10 历史行 | 内核及视口 | 输入与实际断点 |
| ---: | ---: | ---: | --- | --- |
| 2520 | 2243 / 3883 | 1470 | Firefox 桌面 | 上传过期，W16-214 复合断言 |
| 1011 | 978 / 2930 | 621 | Firefox 触摸 | 旧索引 401，等待会话列表 |
| 1017 | 984 / 2931 | 625 | Firefox 触摸 | 旧索引 403，同上 |
| 1023 | 990 / 2932 | 629 | Firefox 触摸 | 旧索引 404，同上 |
| 1892 | 1859 / 3565 | 1145 | Chromium 桌面 | 恢复后退出，等待初次恢复按钮状态 |
| 2209 | 2175 / 3828 | 1349 | WebKit 桌面 | 工作计划分包，W19-469 |
| 2210 | 2170 / 3824 | 1347 | Chromium 触摸 | 工作计划分包，W19-469 |
| 2212 | 2172 / 3826 | 1347 | WebKit 触摸 | 工作计划分包，W19-469 |

历史行指固定前端提交的 [frontend-fe10-2.jsonl](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/docs/progress/frontend-fe10-2.jsonl)。D 使用新版 Web `268bab3a139d` 和 Rust 单文件 `3cd7e1b7dbdf`。C 使用原版 Web `a60ffc8017a1` 及对应 Rust 单文件 `86f6adb8d5d0`。独立观察限 Linux 隔离回环、合成用户和私有目标，桌面为 1360 × 840，触摸为模拟 390 × 844。Firefox 159.0、Chromium 158.0.8127.18、WebKit 27.2。所有补查只在临时测试副本记录布尔、计数和固定类别，保留原触发条件、断言次序及超时。未重跑完整归档。

## W16-214 · 等到登录页时上传尚未发出

原两次记录的第 35 行是[通用断言](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/registry_fixture.mjs#L32-L37)，未报告具体失败条件。[上传脚本](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/upload_receipt_pair.mjs#L194-L207)期望一次真实 H101 401，并同时验证身份事件、H027 匿名、退出工作台和未派发第二件。

同批 D、C 各两次独立观察均在首条件 `!name` 失败。首件请求未通过夹具的[实际发送检查](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/upload_receipt_pair.mjs#L15-L27)，File XHR 发送和 H101 响应均为 0。此时登录按钮已显示，过期事件各 1 次，工作台数量为 0。后续条件因短路未执行。第二组观察另外记录本轮收到的 401 以及 H027、H101 响应顺序。

| 组合 | 第二次独立观察的 GET 响应顺序 | H101 |
| --- | --- | --- |
| D | operations 401 → targets 401 → control 401 → session 200 | 无 |
| C | preferences 401 → threads 401 → session 200 | 无 |

这些后台读取先收到 401。仅凭响应顺序不能锁定是哪一次读取触发过期处理，也不能把 session 200 解释成已核实匿名。脚本中断后未进入服务最终文件回查。[C 原归档第 2243 行](../../../acceptance/001/archive-C/jobs.jsonl#L2243)曾吻合，本次 C 也遇到同样的提前退出。保留原归档判定。后续须分别观察后台读取先过期和 H101 实际收到 401 两种顺序，独立核对匿名状态、后续派发及文件。与目录切换的 [INT-055](../../../issues/INT-055.md) 不合并。

## 四条 login 标记均在登录后

[公共夹具](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/registry_fixture.mjs#L93-L118)记录最近阶段。登录成功后直到下一次 `check`，阶段仍可能为 `login`。原默认等待为 10 秒。

- **W18-819** 的三个 Firefox 触摸输入分别按原状态码补查一次。都已登录，完成离线步骤，旧信号已取消。随后进入[第 194 行的会话列表响应等待](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/interaction_obsolete_pair.mjs#L172-L223)。该等待窗口内符合原目标及 `/threads?` 前缀的请求、响应均为 0。未完成后续扫描，未到旧响应交付和新待办核对。不能归因为对 401、403、404 的不同处理。C 的同一 401 触摸输入也曾首轮超时，复跑吻合。应先核对换代后页面应否立即拉取这份列表及其触发时机。
- **W21-121、W21-122** 位于[退出操作之后](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/receipt_resume_pair.mjs#L277-L315)。两份原件的第 214 行仍在 [held() 检查恢复按钮](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/receipt_resume_pair.mjs#L190-L215)，尚未点击退出。两次独立观察均未复现，恢复按钮数量 1 且已禁用，随后完成 W21-122、W21-121、FE3.account.scope 以及服务后置校验。原件没有按钮瞬时状态，是否在检查中途消失仍未确定。

## W19-469 · 实测文字与历史样本相差一次拦截

三项合计六份原报告都完成 `FE8.thread`、`W19-469`、`FE8.intents`、`FE3.account.scope`。逐字段对照[历史比较所取字段](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/pair_evidence.py#L205-L254)，唯一差异为 W19-469 的说明文本，实测拦截 1 次，历史 2 次。[原功能断言](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/task_assets_pair.mjs#L20-L53)允许模块预加载与导入合计 1 至 2 次，要求事件顺序一致，浮窗未打开、未读详情、草稿保留、未触发启动重试。这些条件已经执行。原归档的 `different-oracle` 结果保留，三项无需重复跑浏览器，不能扩展到应用方案分包或其他任务。

## 复算

[离线复核器](../../../../integration/d_only_review.py)默认重算四组同输入的八个索引和两轮记录关联。使用原私有归档时另核对快照、任务、16 份回执与日志摘要。独立诊断的 9 份原记录汇总摘要为 `0e839ab98567d50512dd0097fe0d219104b570349bee2fdb3af9e5c45dc993cc`。

```bash
python -EsB -W error -m unittest discover -s integration -p test_d_only.py
python -EsB -W error integration/d_only_review.py
python -EsB -W error integration/d_only_review.py --archive "$first" "$retry" --matrix "$matrix" --root "$space"
```

最后一条需本次原归档首轮及复跑目录、001 私有矩阵和独立诊断记录目录。若要重新观察，按[隔离约定](../../../../integration/README.md)另设空的仓库外私有目录 `$new`。逐项以 `results.jsonl` 记录的退出码和条件判断，驱动正常结束不表示场景成功。新观察独立保留，不替换本次结果。

```bash
python -EsB -W error integration/d_only.py "$matrix" "$new/first"
python -EsB -W error integration/d_only_expiry.py "$matrix" "$new/control"
python -EsB -W error integration/d_only.py "$matrix" "$new/repeat" --cases D-logout
```
