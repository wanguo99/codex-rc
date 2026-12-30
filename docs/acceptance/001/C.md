# 联调 06 · C 组原版 Web 与 Rust

**业务验收未通过。** 固定原版 Web 后，最明确的 Rust 差距是没有拦住公开游标变化但原生游标重复的目录与执行记录。另有 WebKit 终端替换错误、可信构建审计未完成。前两个游标问题按 INT-024、INT-025 交后端复验。不能用当前批次之后的修订更改首轮结论。

[四方提交](../../../integration/batches/001.json) · [构建及运行号](matrix.json) · [A 基准](A.md) · [配对复核](../../comparison/001/pairs/review/README.md) · [问题清单](../../issues/README.md)

主线 `315a1e8b`，前端测试来源 `05ab68e4`，Rust `dc3b2d55`，联调 `a14b173f`。Linux x86_64 程序 `86f6adb8d5d0…`，与 A 同源原版 Web，221 个文件，摘要 `a60ffc8017a1…`。使用独立服务、浏览器上下文、数据库和隔离合成目标。Python 作为单独的参考服务参与双侧脚本，Rust 以本组单文件运行。真实设备及业务环境不在本次范围。

## A/C 同一输入

[运行索引](../../comparison/001/runtime/C/results.json)含 142 条客户端先导，全部通过。885 条业务记录中 734 条通过、97 次断言未满足、32 次超时、21 次夹具或报告未完成、1 条已复现差距。按[输入和来源逐行匹配](../../comparison/001/pairs/review/cases.tsv)，A 与 C 同测 839 对，其中均通过 666、仅 A 未通过 26、仅 C 未通过 63、两侧均未通过 84。另有 14 条仅 A、46 条仅 C，31 条两侧都未执行。

| 仅 C 未通过的记录 | 数量 | 处理 |
| --- | ---: | --- |
| INT-024、025 | 7 + 18 | [H060、H109 回环](browser-gaps.md)影响两种页面。保留浏览器失败和原生检查，复验须验证重复游标在服务层停止 |
| INT-021 | 13 | 旧脚本等待拒绝。核对已支持的保存成功契约，单独检查新断言 |
| INT-041 | 12 | 上传与发送的能力选择。保留原夹具未出报告，另记严格能力条件下的结果 |
| INT-037、040、045 | 6 + 4 + 1 | 首次身份、无效排序副本的重复读取及目标预检，区分入口请求、后置计数和实际服务回执 |
| 无独立编号 | 2 | Chromium 表单与 WebKit 目标复入缺有效报告，不推断为数据丢失 |

上述范围依[未通过明细](../../comparison/001/pairs/review/exceptions.tsv)的组和 profiles 行回查。A、C 同时出现的 [INT-006 常用提示词](prompts.md)和 [INT-048 重接后目标草稿](goal-reentry.md)仍为 P0。原版同样失败不能作为新版通过依据。

## 服务、工程和历史输入

- [服务短测](service.md)首轮 223/234。11 个未通过包含容器、选择器、时序及打包来源。保留首轮，补齐浏览器目录、调整临时夹具及原样复验分别记录。排除长稳。
- [接口和通道](../../comparison/001/protocols/README.md)中 Rust 的 114 个 HTTP 操作均有成功样本，逐项结论为 112 部分验证、2 未通过。H054、H061、H101 的差异另列。66 个通道或控制条目中 54 部分验证、2 未通过、10 未测试。[WebKit](channels.md)替换旧终端桥接时原条件两次未通过。另加观察能看到后续关闭，不能覆盖原错误。
- [工程检查](engineering-C.json)的框架、契约、集成、原版页面通过。Python 参考首次模块超时，单模块 23 项和完整 1,011 项复跑保留，后者跳过 10 项。[Rust 原生测试](native.json)每轮 496 项，单列额外入口。INT-018 要求的可信审计材料仍缺。[性能](performance.md)中的 38 项原版页面限额一致，前端固定负载不能外推为 Rust 服务吞吐。
- [历史任务](archive-C/summary.json)全部 2,283 个执行，614 个首轮与历史一致，1,669 个失败全部以原输入复验一次，新增 4 个一致，最终有 618 个一致、1,665 个仍未取得预期观察。共 [3,952 条正式尝试](archive-C/jobs.jsonl)，预演单列。末次未通过中有 554 个等待超时、382 个断言待查、183 个旧能力断言。分布见[分类表](../../comparison/001/triage/rust/summary.json)，每项有[实测位置和 Python 对照](../../comparison/001/triage/rust/failures.tsv)，不能把 1,665 当作缺陷数。
- [逐项 W](../../comparison/001/runtime/C/interactions.tsv)覆盖 7,152 个生效编号。其中 1,083 有联调观察，额外 487 有归档检查，另 157 只有条件或负例，共 1,727 部分验证。其余 5,425 在这张页面索引中未测试。6 个替换号另查后继。[1,442 个 F](../../comparison/001/runtime/C/features.tsv)中有 425 个关联到有观察的 W。非页面证据另见[服务与单元核对](../../comparison/001/nonweb/README.md)。

## 重放

[服务与通道](../../../integration/README.md#新版服务及协议复核) · [历史失败分类与选择](../../comparison/001/triage/README.md)。按同批脚本、首轮、全部失败原样重放顺序准备私有回执。生成新的目录后可从公开材料重新建立运行索引。

```bash
python3 -EsB integration/observations.py integration/batches/001.json docs/acceptance/001 docs/comparison/001 "$space/runtime-C" C
python3 -EsB -W error integration/pair_review.py 001 "$space/pairs-001"
python3 -EsB integration/archive_triage.py integration/batches/001.json docs/acceptance/001 docs/acceptance/001/archive-C docs/acceptance/001/archive-D "$space/rust-001" --retry-dir "$space/review-001" --with-python
```
