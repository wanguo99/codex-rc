# 010 B · 排序写入确认

[首轮第 4 行](ranks-confirm.jsonl#L4) · [原样复测第 2 条](retests/ranks-confirm.json) · [输入与分次观察](rank-confirm.json) · [INT-064](../../issues/INT-064.md)

**首轮和复测都未通过，但失败位置不同。** 两次补充原样运行与一次计数均完成了原断言。暂时没有复现持久化错误、重复写入或排序方式回退。首次有无发出末次请求、复测为何没有报告仍未定位。三次补充结果不改变前两次记录。

## 相同输入在三批中的表现

主线 `315a1e8b`，B 组新版 Web 与 Python，Chromium `158.0.8127.18`，模拟触摸 `390 × 844`。只有生成有效浏览器报告的场景才核验内核版本和实际视口。按初始行序表示四项相对排名，`0213` 表示第二、第三项交换。目标各有两个会话，两目标的会话编号刻意相同。

| 批次与前端 | 同批 B 普通排序 `ranks-session` | 记录请求与响应 `ranks-sync` | 仅认可末次排序后请求的 `ranks-confirm` |
| --- | --- | --- | --- |
| 001 `05ab68e4` | [三核双视口 6/6](../001/ranks.jsonl#L55-L60) | [修订 3、2](../001/ranks-sync.jsonl#L4) | [200，预期、发送及保存均 0213](../001/ranks-confirm.jsonl#L4) |
| 007 `b302558d` | [三核双视口 6/6](../007/ranks.jsonl#L55-L60) | [修订 3、2](../007/ranks-sync.jsonl#L4) | [200，三者均 0213](../007/ranks-confirm.jsonl#L4) |
| 010 `7b73c57c` | [三核双视口 6/6](ranks.jsonl#L55-L60) | [修订 3、2](ranks-sync.jsonl#L4) | [在确认写入前超时](ranks-confirm.jsonl#L4)，[复测无报告](retests/ranks-confirm.json) |

上述 `ranks-sync` 只取 Chromium 模拟触摸 B 组对应行，三个批次都记录两目标各一次回读，页面与独立读取一致。这是相邻位置的对照，不能替代 `ranks-confirm` 的请求配对。三批的独立驱动、会话行、拖动、偏好、排序模块摘要见 JSON 的 `reference`。核对的八个夹具文件和五个产品文件相同，Web 整包摘要各不相同。这部分静态核对无法排除其他文件、打包和运行时序的影响。

- [INT-039](../001/priority.md#int-039长按位置与读回配对) 涉及长按期间的行移动及旧响应被先选中。010 B 首轮最后记录 `INT.ranks.box.2.2.2.0`，预定行、旧坐标与实用坐标均指向索引 2，纵向位移 0。不足以判断松手是否触发写入。此轮未到读回配对，不能借用 A、C 的现象解释。
- [INT-040](../001/priority.md#int-040无效回执与重读) 针对成功响应副本缺失或重复排名等条件。三批 B 的 [001](../001/ranks-reads.jsonl#L7-L8)、[007](../007/ranks-reads.jsonl#L7-L8)、[010](ranks-reads.jsonl#L7-L8) 均在 Chromium、Firefox 桌面逐项验过 W09-226～238 的 13 个分支，各目标读取数分别为 1、1，快照相等，每个分支只提交一次排序。此处模拟丢失整个响应，首轮也未证实已执行丢弃。

## 首败、复测和补充运行

1. **首轮**　先导通过。正式报告 3,354 字节，资源核验成功。W09-239、W09-127 确认跨设备旧写收到 409，手动顺序撤回，标题顺序恢复。最后一次长按已量取行位置。[投影规则](../../../integration/current_order.py)生成的脚本摘要 `9a1e99c0f6ee`，第 149 行是 11 秒计时器。此刻只剩第 388 行的 `interrupted(held.promise)`。须在[最后一次排序路由](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/session_order_pair.mjs#L354-L375)接受请求且 `route.fetch` 返回后才解除等待。首报缺少最终请求、路由选择、服务状态和原生次数，不能将计时器文本当作“未发送”的证明。尚未核验后选排序方式。
2. **正式复测**　先导通过。该场景标准输出为 0 字节。[父进程第 102 行](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/runtime_pair.py#L80-L106)在 Node 未产出报告时中止，保密设计未输出子进程标准错误。无可核实的页面步骤、浏览器版本、资源回执或写入次数。`fixture-or-report` 是通用分类，两个断点不得合并成“同一错误再次发生”。
3. **两次原样重放**　同一 010 产物，全新隔离目录，两次各自运行 `joint.py` 原入口。每次先导和正式检查各 15 项断言，均完成。两份确定性摘要相同，收集器验证来自不同的文件。末次 H114 实际为 200，预期、提交、读取均为 `0213`，两个 H073 均来自最终提交后，修订分别为 3、2，仅发一次末次写入。用户后选标题降序保留。
4. **另行计数**　首次搭建时临时 UNIX 套接字路径过长，先导和正式场景在合成目标绑定时均退出，单列 `setup`。改用短挂载路径后，两者均完成。额外只读计数使用一次页面观察注册，可能改变时序，保持原始 11 秒时限、路由和断言。最终拖动按下、移动、抬起各 1，取消 0，释放指针捕获 1。一次 H114 符合原条件，得到 200。切换标题降序后按既有夹具丢弃回执，浏览器记一次请求失败。两个 H073 与独立读回一致。全场两个模拟目标中包含两条指定会话的 `thread/list` 调用分别 3、2 次。`turn/start`、`turn/steer`、`turn/interrupt`、`thread/start`、`thread/delete` 合计为 0。原先导和其他场景不套用这组计数。

## 复核入口

[离线校验](../../../integration/test_rank_confirm.py)只用固定 Git 对象及公开摘要。`6c2bde03` 为三批公开证据截面，`63d8c612` 为重放驱动来源。私有归档另用 [收集器](../../../integration/rank_confirm.py)复算原始输出与 TLS 资源摘要。

```sh
(cd integration && python3 -EsB -m unittest test_rank_confirm)
```

[运行器](../../../integration/rank_confirm_run.py)只允许 010 B、Chromium 模拟触摸、两台临时设备及合成目标。使用经核对的非特权虚拟环境 `LAB`，矩阵 `MATRIX`、浏览器目录 `BROWSERS`、仓库外新建的 0700 私有目录 `OUT`。`FIRST`、`REPEAT` 指向保留 `results.jsonl` 与 `private` 的两次原始分片。先前的搭建失败可用 `--setup` 附上，重放无须再制造路径故障。

```sh
set -e
for i in 1 2
do
  "$LAB" -EsB integration/rank_confirm_run.py original "$MATRIX" "$OUT/original-$i" "$BROWSERS"
done
"$LAB" -EsB integration/rank_confirm_run.py observe "$MATRIX" "$OUT/observe" "$BROWSERS"
python3 -EsB integration/rank_confirm.py "$MATRIX" "$FIRST" "$REPEAT" \
  "$OUT/original-1/ranks-confirm-B" "$OUT/original-2/ranks-confirm-B" \
  "$OUT/observe/ranks-confirm-B" "$OUT/rank-confirm.json"
```

任何新失败或计数变化均保留该次独立结果，再按指针事件、路由、服务回执、前台读回逐步定位，不用新结果替换本批首次记录。
