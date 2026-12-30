# 007 · HTTP 与双向通道证据

按[本批四组来源](../../../acceptance/007/matrix.json)分列 114 个 HTTP 操作和 66 条通道定义。主线为 `315a1e8b`。两份定义与[本批重建摘要](../ledger/counts.json)完全相同，复用 [H 编号](../../001/operations.tsv)和[通道行号](../../001/websocket.tsv)。同一 E 或 T 操作可以出现多行。序号从表头后的第一行开始。矩阵或脚本换版须重新核对对应关系。

## 本批结果

[HTTP 对照](http.tsv) · [状态码样本](http-samples.tsv) · [消息对照](websocket.tsv) · [通道尝试](channels.tsv) · [输入和计数](summary.json)

| 组别 | HTTP 部分验证 | HTTP 未通过 | 消息部分验证 | 消息未通过 | 消息仅模拟 | 消息未测试 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 112 | 2 | 56 | 0 | 10 | 0 |
| B | 112 | 2 | 56 | 0 | 1 | 9 |
| C | 109 | 5 | 55 | 1 | 0 | 10 |
| D | 109 | 5 | 53 | 3 | 0 | 10 |

每个配对两侧均采到全部 114 个 HTTP 操作的成功样本，另有后续状态或特定输入未通过。10,876 条去重样本中，Python 侧 5,304 条，Rust 侧 5,440 条，另 132 条混合样本。7,436 条为已核成功，3,228 条为拒绝，212 条为错误。每个配对各有 32 套短测未贡献 HTTP 样本。

- [C 的 234 套](../../../acceptance/007/service-C.json)首轮失败 3 套。`browser_receipts` 原样复测通过。[D 的 234 套](../../../acceptance/007/service-D.json)首轮失败 4 套。`chat_controls`、`late` 原样复测通过。两个配对的 `package_info`、`platform_package` 都只在适配后退出 0，原始首败保留。
- 47 条通道尝试包含每个配对 17 套首轮及 13 条附加观察。两对 Firefox 的 `terminal_browser` 均止于 Python 侧 `mobile`，两侧均无已完成子项，合成粘贴通过另列。D 的 WebKit 原测和复测都止于 Rust 侧 `replacement`。两轮附加关闭观察先见正常关闭，后见 Rust 侧已关闭但未干净结束且出现 1 次错误。
- 对照[交接表](../../../issues/initial.tsv)，四组 H065 与 H097 关联 INT-036。C、D 另保留 H020 与第 3 行 E00 的 INT-016、H060 的 INT-024 及 H109 的 INT-025。D 第 47、66 行 T03 对应 INT-026。H054 的 INT-042 仍待确定口径，列在差异栏。以上保留对应输入的观察，不作为问题关闭或新增归因依据。

## 如何读表

| 文件 | 取证与边界 |
| --- | --- |
| `http.tsv` | 按操作列主责 F、各侧成功码、通过样本所在的专项、其余类型与状态码。附加场景只针对备注列点明的组合。 |
| `http-samples.tsv` | 每行一个操作、配对、服务侧、样本类别、状态码和专项。可回查同批 `service-C.json` 或 `service-D.json` 的 `http` 和 `attempts`。已去重，行数不表示调用次数。 |
| `websocket.tsv` | 按定义行列出组合状态和具体观察键。用 `专项.用例` 查 `channels.tsv`，用 `events.E*` 查 [lifecycle.jsonl](../../../acceptance/007/lifecycle.jsonl) 的 `events`。多个键须共同成立。 |
| `channels.tsv` | 每项首轮、重跑、其他内核、附加观测分别保留两侧已完成用例、停止位置、关闭状态和日志摘要。对应同批 `channels-C.json`、`channels-D.json` 的 `original`、`repeats` 和 `extra`。 |
| `summary.json` | 四个运行号、全部输入摘要、分组计数和各表摘要。按组合分别阅读，不能将四列相加作为功能总数。 |

C 配对采用原版 Web，Python 参考侧映射到 A，Rust 单文件映射到 C。D 配对采用新版 Web，Python 参考侧映射到 B，Rust 单文件映射到 D。参考侧运行主线 Python 源码，不能据此声称逐项执行了 A/B 的单文件。C 与 D 各自的二进制和两对页面摘要单独核对。`mixed` 样本单列，不能归到任一侧。

每个配对从 234 个短测的有序尝试重新计算首轮失败、末次失败、适配、无 HTTP 样本和两侧覆盖。只采用有采样摘要且退出 0 的尝试。退出 0 且样本为 0 仍需显示。`initial` 为首轮，`repeat` 为后续原检查，`adapted` 为限定脚本的适配，重试不能覆盖首败。长稳 `soak` 不在此分母。HTTP 仅以 `checked` 的 2xx 为成功样本。拒绝、错误、占位和混合样本保留原类别。单个成功响应不能证明字段、错误、授权、原生次数及持久化全部正确。

**部分验证**表示有该侧可定位的样本。**未通过**保留专项断言或明确的后续状态失败，可能与成功码并存。**无成功样本**表示该侧没有合格的成功采样。**阻塞**表示必要的通道用例在既有回执中没有完成。**仅模拟**及**未测试**分别标明纯模拟和该行无对应观察。没有任何一列据此签收整个协议。

## 需要单独阅读的结果

- [模型目录](../../../acceptance/007/service-methods.md)的 H065、H097 在四组中都保留了空名称。正常分页和回环拒绝符合预期，异常目录断言仍失败。C/D 的 H060 与 H109 另见 [priority.jsonl](../../../acceptance/007/priority.jsonl)、[两种活动轨迹](../../../acceptance/007/cycles.jsonl)及 [D 的附加复验](../../../acceptance/007/cycles-repeat.jsonl)。
- [登录与接入恢复](../../../acceptance/007/restore-triggers.json)核对 H020 后的目标状态和第 3 行 E00。C/D 自建目标能恢复，导入副本登录成功后未在限定窗口内恢复，两次 E00 收到心跳回复也没有恢复。失败指向后续恢复，不能从中推断登录被拒。未手动调用 H075。
- [H054 批次读取](../../../acceptance/007/batch-integrity.md)在摘要不一致时有 200 与 404 的差异，契约仍待确认。H061 和 H101 的成对差异只按指定专项的对应状态码核对。A 的 [H101 首次](../../../acceptance/007/upload-switch.json)及[复测](../../../acceptance/007/upload-switch-repeat.json)在 WebKit 触摸环境均已达无重放断言，末尾范围检查未通过。该现象保留在备注，不直接归因为上传响应失败。
- 17 套通道脚本逐项核验首次与复测日志摘要。脚本中断时，只认可 `beforeFailure` 已列明的一侧及用例。Firefox 合成粘贴改动、WebKit 重试与额外的关闭诊断均单独列出，不能顶替原脚本。若 WebKit 在 `replacement` 中断，或附加观察出现异常关闭，则相应一侧第 47、66 行保留未通过。该分类不判定责任方。
- 第 7 行用 [A/B 页面版本模拟](../../../acceptance/007/catalog-version.json)。第 23、65 行用 [A 三内核旧消息模拟](../../../acceptance/007/message-states.json)。第 46、51、52、53、56、62、63 行用 [A 的 ASGI 模拟](../../../acceptance/007/terminal-states.json)，含虚拟时钟，未实际等待 29 或 30 分钟。其他组不因共享资源而继承这些结果。

## 离线复算

在仓库根使用带固定 Git 对象的检出。程序只读取公开回执和源码，不启动产品、浏览器或终端。首轮与复测原始日志均留在隔离区。只能复算公开样本、摘要的关联及统计，不能从摘要重新还原原始响应。

```bash
set -eu
umask 077
space=$(mktemp -d)
python3 -EsB -m unittest discover -s integration -p test_protocol_review.py
python3 -EsB integration/protocol_review.py "$space/protocols"
for file in http.tsv http-samples.tsv websocket.tsv channels.tsv summary.json
do
  cmp "$space/protocols/$file" "docs/comparison/007/protocols/$file"
done
```

正式输出要求 C/D 两套服务及通道回执完整且与矩阵相符。内部预览的 `--pending` 仅用于等待回执期间的结构核对。缺件写在 `missing`，空缺状态显示为待核对，预览不进入正式统计。
