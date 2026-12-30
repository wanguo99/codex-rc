# 010 · Python 参考工程与单独脚本

[四组程序](../../../acceptance/010/matrix.json) · [工程与独立执行摘要](summary.json) · [相同内容的 Python 用例表](../../001/units/python.tsv) · [单独脚本](reference-Y.tsv)

按 [A](../../../acceptance/010/engineering-A.json)、[B](../../../acceptance/010/engineering-B.json)、[C](../../../acceptance/010/engineering-C.json)、[D](../../../acceptance/010/engineering-D.json) 四份工程回执，核对组别、候选矩阵、独立运行号、配置、程序与资源摘要。模块及用例计数从本批重新取证。四份参考工程的 Python 模块逐项相同，每份 104 个模块、1,011 项，1,001 通过、10 跳过。**这些是主线 Python 参考工程结果。** C、D 中的这组数字也不能证明 Rust 已实现同一功能。

| 组别 | 本表采用的 Python 来源 | 整体工程状态 |
| --- | --- | --- |
| A | 首轮后端 | 五类工程均完成 |
| B | 同配置、同前端资源的独立后端执行 | 首轮及[独立重跑](../../../acceptance/010/engineering-B-repeat.json)均在前端阶段退出 1，两次原工程均未启动后端 |
| C、D | 各自工程的后端阶段 | 两组 Python 参考用例已完成，后端可信审计未完成，分别退出 2，保留 INT-018 |

B 首轮 FE13 通过 374/375，第 319 项失败，见 [INT-056](../../../issues/INT-056.md)。重跑 FE13 通过 375/375，随后共享登录测到终端回显和退出登录，停服时失败，见 [INT-057](../../../issues/INT-057.md)。两次隔离对照成功，不替换两轮工程记录。独立执行取自 `engineering-B.json` 的 `separateBackend`，`dirty=true`，运行号、批次和工作区快照均与首轮不同。它只提供这部分参考结果，不能证明候选由干净源码完成了全部工程。

1. 1,002 个历史 U 中，990 项通过、10 项跳过、2 项仅保留历史名称。11 个当前补查用例在旧 U 清单外，按行号及变更提交定位。
2. 780 个 Web 引用 Y 中，761 个与 U 重合，另 19 个独立脚本见 [010 回执](../../../acceptance/010/reference-Y.json)。A、B 各独立执行 19 项且均通过。未计入 C、D 或 1,011 个工程用例。
3. [完整映射](../../001/units/python.tsv)只存一份。010 由自己的矩阵、工程回执和固定源码重建的表须与之逐字节相同。通过的工程用例涉及 855 个 F 和 726 个 W。关联数量不等于功能或交互通过数量。500 个无直接生效 W 的功能另按[主线台账](../ledger/README.md)分组核对。

## 复算

在具有[本批 Git 对象](../../../../integration/batches/010.json)的联调仓库根目录离线执行。该命令同时校对 [001 到 010 台账](../ledger/README.md)。

```bash
set -eu
umask 077
space=$(mktemp -d)
python3 -EsB -W error integration/candidate_units.py "$space/units"
cmp "$space/units/python.tsv" docs/comparison/001/units/python.tsv
cmp "$space/units/reference-Y.tsv" docs/comparison/010/units/reference-Y.tsv
cmp "$space/units/summary.json" docs/comparison/010/units/summary.json
```
