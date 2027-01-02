# 010 · 页面固定负载和回到最新消息

[四组构建](matrix.json) · [首轮 43 项、复验 5 项、启动 90 个样本](load.json) · [各自页面的可访问性用例](accessibility.json) · [阅读取样](reading.json)

A、B 使用同批页面和 `7b73c57c` 的同一份工作台脚本。首轮 38/43 通过，A 的 5 项失败原样重跑仍失败。页面只访问合成回环服务。其他测试也在运行，此处只比较同一环境的样本，未做长时稳定性验证。

## 2,000 条会话

Chromium 桌面，四个目标各 500 条。按 AB、BA、AB 的顺序各 3 次，不强制回收内存。拖动帧间隔取合并样本 P95，其余取中位数。

| 组 | 首 500 条 ms | 全部显示 ms | 拖动帧间隔 P95 ms | 读取几何次数 | 加载长任务 | 拖动长任务 | 首次堆字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 478 | 7,283 | 1,243.2 | 212,000 | 23 | 21 | 89,965,948 |
| B | 308 | 1,674 | 38.6 | 80 | 12 | 0 | 72,433,268 |

## 阅读、切换与写入

每种视口各发 100 条并核对 101 次写入。表中为绘制 P95 和回显 P95，单位为毫秒。1,200 条消息未见缺失、重复、空白、替换或未读错误。发送期间没有重取目录或全文。切换的订阅数、连接、增长量以及 Chromium 堆和事件监听器满足原限额。

| 内核及视口 | A 绘制 / 回显 | B 绘制 / 回显 |
| --- | ---: | ---: |
| Chromium 桌面 | 15.8 / 57.9 | 16.3 / 68.8 |
| Chromium 触摸 | 16.8 / 60.4 | 16.4 / 57.5 |
| Firefox 桌面 | 22 / 82 | 24 / 94 |
| Firefox 触摸 | 19 / 88 | 21 / 84 |
| WebKit 桌面 | 33 / 134 | 18 / 88 |
| WebKit 触摸 | 18 / 63 | 18 / 70 |

A 的 WebKit 桌面在手动回到最新后未满足五帧内跟随断言，首轮和复验均返回 1。详见 [INT-059](../../issues/INT-059.md)。额外计数的运行单列，未调整原来的帧数或距离要求。

## 视口与焦点

两组三内核各 15 个短启动样本，均通过。六份样本的最大耗时分别为 A 的 1,064、1,207、1,099 ms 与 B 的 1,051、1,310、1,143 ms，顺序同上表。

断点、横屏、导航栏、面板、减少动画及可访问性共 18 项，A 14/18，B 18/18。A 三个内核各有 15/25 个导航栏检查未同时满足关闭后的焦点与触发器要求，复验名单不变（INT-019）。共用新版脚本检查 A 时，Chromium 两倍缩放下保存后焦点超时，复验相同（INT-020）。另用各自版本随附的可访问性用例，六项均过。两套脚本覆盖不同，不能互相抵销。

## 重放

按[固定负载](../../../integration/README.md#固定负载与页面检查)建立同批环境。原样复测仅选择 A，分别为三内核 `rail`、Chromium `accessible`、WebKit `timeline`。每次另建目录，核对命令如下。

```bash
python3 -EsB integration/load_results.py integration/batches/010.json docs/acceptance/010/matrix.json \
  "$space/load.json" --first "$space/pressure" "$space/cross" "$space/viewport" \
  --retest "$space/rail" "$space/zoom" "$space/reading" --startup "$space/startup"
python -EsB integration/reading_frames.py "$matrix010" "$space/frames"
python -EsB integration/reading_late.py "$matrix010" "$space/late"
python3 -EsB integration/reading_review.py "$space/frames" "$space/late" "$space/sampling.json"
```

原始 `load.json` 的失败判断和程序摘要是取样复核的前提。读取附加观察时检查每条日志、运行号、夹具及视口，逐帧重算底部距离。
