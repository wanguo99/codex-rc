# IT429.06.L · 019 导航取消与 API 失败计数

**第 96 号 H086 仍缺终态。** 019 A 的 Firefox 触摸 `nav-cut` 原件中，整页记录 4 次取消，API 轨迹仅有 3 次失败。这个差值也出现在所有 API 请求均有响应头或失败事件的对照里，不能把多出的 1 次分配给第 96 号请求。

[离线读取器](../../../integration/navigation_counts.py)重读 [019 的原批次](../019/supplement/runs.json)中 `3970cbacf57041baa32e903a419eb49f` 的 24 条输入，逐行核对[公开回执](../019/supplement/paired.jsonl)，去掉 4 条双设备先导。剩下的 20 条来自 A、B 两组各 5 种导航输入和桌面、触摸两种视口。仅统计原轮，未加入后续重放。原 18 条失败和 2 条附加检查失败均未改判。

| 服务发送首次文档 204 的次数 | 样本数 | 每项整页失败总数减去 API 失败数 | 无响应头且无失败事件的情况 |
| --- | ---: | ---: | --- |
| 1 | 12 | 1 | 9 项没有遗漏。A 触摸 `nav-cut` 缺 H086，另外 2 项只缺其他接口事件 |
| 0 | 8 | 0 | 其中 3 项 `nav-body` 缺 H086，页面在导航前已因其他断言中止 |

三类记录口径各异。

- 原前端测试来源 `9e2d8e9e` 的 `scripts/frontend_acceptance/fe13_blank_pair.mjs` 第 96–99 行汇总页面上收到的所有 requestfailed。整页失败总数取 `requestCancelled + requestFailed`。
- [API 轨迹](../../../integration/replay_trace.mjs)第 18–39 行仅记录同源 `/api/v2/`，按请求对象匹配响应头和失败事件。收到响应头后正文仍可中断，两种记录都保留。没有响应和失败事件时只列为未知。
- 同一来源的 `fe13_blank_pair.py` 第 237–245 行在首次文档响应发送 204 和空正文后累加 `timing.cancelled`。它不提供浏览器请求编号，也不证明浏览器收到该 204。

[逐项结果](navigation-counts.json)记录原报告和轨迹 SHA-256。触摸原件 `84cd0cdc6d87`、`03a8b9f6182e` 中，H096 于 10000 毫秒收到响应头。第 96 号 H086 于 10014 毫秒发起，失败事件依次属于 94、95、32 号。桌面对照 `3c19afe09a10` 的 7 次整页取消和 6 次 API 失败也相差 1，且没有任何 API 缺少响应或失败记录。两列的统计关联无法证明多出的事件属于文档导航，也不足以认定第 96 号请求发生在导航开始后。后续[两次对象级重放](quota-control-touch.md)另计。

使用锁定虚拟环境，将 R19 指向包含原 `matrix` 和 `navigation` 的私有父目录。下列检查均离线运行，不启动服务。

```sh
python -EsB integration/navigation_counts.py "$R19"
python -EsB integration/test_navigation_counts.py
```
