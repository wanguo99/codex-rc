# 015 · 发送前控制读取的分组复验

[固定输入](increment.json) · [B 明细](preflight-B.json) · [D 明细](preflight-D.json) · [014 D 首轮与原样重放](../014/preflight.md) · [INT-063](../../issues/INT-063.md)

[前端 22caed21](../../../integration/batches/015.json) 的回执测试已含 [651a2369 的修订](https://github.com/wanguo99/codex-rc/blob/651a23698ff5356ba8f9ab1f56049bfb4c1bb657/rust-frontend/tests/browser-receipts.mjs#L258-L362)，脚本摘要 `c5515bd1ec28`。它从发送按钮的实际点击起检查一次读取、状态 200、随后派发的顺序，并检查派发前最后一条实际 GET 的状态、目标、会话和输入版本。旧脚本摘要 `ccdb2466646f`，在监听之后直接选第一条匹配请求。两版共用主线 `315a1e8b` 的 Python 回执夹具。

B、D 的 Web 资源摘要均为 `0c33ecdcc162`，各自依据增量构建目录和运行标识核验。二者与 014 的 Web 内容存在差异，另在各自原样页面内对照两版测试，排除跨批更换页面的干扰。两个运行均使用 Chromium，发送竞争涉及两个独立桌面上下文。模拟设备、服务和操作记录每例新建，不使用实际后端二进制。本项和整套工程验收单列。

## 复验读法

`suite` 为原样六项，`single` 和 `single-again` 为原样发送竞争。`old`、`amended` 各运行正常、合成读取取消、比较侧错版三项。每次保留原退出码。`selected` 采用从 1 起的请求序号，`injectedAbort` 为刻意取消的请求序号，0 表示没有注入。`requestFailed` 是浏览器发出的失败事件数，`selectedRequestFailed` 只标识所选请求有无该事件。`posts` 只数第一次发送被暂缓时的页面请求，`starts` 为父进程在对端开始和最终步骤分别统计的累计模拟 `turn/start` 次数。

| 项目 | 015 B | 015 D |
| --- | --- | --- |
| 原件整套 / 单项 | 6/6，另 2/2 | 6/6，另 2/2 |
| 正常，旧脚本 | 1 条读取，200，通过 | 1 条读取，200，通过 |
| 正常，修订脚本 | 2 条读取，选第二条 200，通过 | 1 条读取，200，通过 |
| 点击前合成取消，旧脚本 | 取第一条空响应，退出 1 | 取第一条空响应，退出 1 |
| 点击前合成取消，修订脚本 | 选第二条 200，通过 | 选第二条 200，通过 |
| 比较侧版本不一致，旧脚本 | 版本断言退出 1 | 版本断言退出 1 |
| 比较侧版本不一致，修订脚本 | 版本断言退出 1 | 版本断言退出 1 |

**B 有一条非注入的失败事件。** 正常对照的修订脚本观察到两条控制读取，其中一条触发 `requestfailed`，所选的第二条正常完成。未采集首条失败原因，不能把它记为已确认取消或将它归为 014 首报的根因。

两组各自执行六个对照。第一次消息请求被暂缓时，每例均能核对最新控制读取为 200，目标、会话和版本与实际消息相符。每组的三次完整对照均确认对端启动一次，旧意图被拒绝，手动重发再启动一次，终态为两次确认、一次拒绝。三次中断均在首条对端事件前收到 EOF，当时操作记录和原生启动为 0。错版只改夹具比较用的预期值，检验版本断言仍会报错。

## 重放

沿用 [014 的前置条件](../014/preflight.md#复算和隔离重放)。使用 015 独立增量矩阵，不使用 014 的工程目录。两组串行，原件必须不改动，错误控制会返回非零，由收集器再区分具体原因。运行后保留新目录，遇到未登记差异时不得覆盖首轮。

```sh
set -e
for g in B D
do
  "$LAB" -EsB integration/preflight_probe.py 015 "$g" original "$MATRIX_015" "$BROWSERS" "$OUT/original-$g"
  code=0
  "$LAB" -EsB integration/preflight_probe.py 015 "$g" controls "$MATRIX_015" "$BROWSERS" "$OUT/controls-$g" || code=$?
  test "$code" -eq 1
  python3 -EsB integration/preflight_probe_report.py 015 "$g" "$OUT/original-$g" "$OUT/controls-$g" "$OUT/result-$g.json"
done
(cd integration && python3 -EsB -m unittest test_preflight_probe)
```
