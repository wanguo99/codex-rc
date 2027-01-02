# 010 · 114 个 HTTP 操作和 66 条双向消息

[固定提交](../../../../integration/batches/010.json) · [四组程序](../../../acceptance/010/matrix.json) · [HTTP 对照](http.tsv) · [消息对照](websocket.tsv) · [计数与摘要](summary.json) · [功能反查](../nonweb/protocol-links.tsv)

四组的 114 个 HTTP 操作均采到合格的成功响应。**H065、H097 的空名称和 H101 的目录落点四组都有失败。C、D 另有 H020 的导入恢复、H060 的路径游标回环和 H109 的两种活动回环未通过。** 下面的状态只适用于各列明确列出的输入。

| 组别 | HTTP 部分验证 | HTTP 未通过 | 消息部分验证 | 消息未通过 | 消息仅模拟 | 消息未测试 | 消息阻塞 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 111 | 3 | 56 | 0 | 10 | 0 | 0 |
| B | 111 | 3 | 56 | 0 | 1 | 9 | 0 |
| C | 108 | 6 | 53 | 3 | 0 | 10 | 0 |
| D | 108 | 6 | 53 | 3 | 0 | 10 | 0 |

## 从定义查到实际输入

- [HTTP 定义](http-contracts.tsv)逐项对齐主线 `315a1e8b` 的 `docs/api-v2.json`、Web 契约和[操作编号](../../001/operations.tsv)。参数和请求体列出声明的字段，星号表示必填。模型只展开表内所见的属性层级。会话要求、授权范围和错误码均取自声明。运行对照不能据此证明每个字段均已检验。
- [消息定义](websocket-contracts.tsv)按[主线行号](../../001/websocket.tsv)列出消息、方向、行为和来源。行号从表头后的第 1 行开始，重复的 E 或 T 编号须分别核实。两份定义以[本批重建摘要](../ledger/counts.json)核验，所有运行证据均取自 010。
- 每个配对同步对照同一版本的 Web。C 的 Python 参考侧对应 A，Rust 单文件对应 C。D 的 Python 参考侧对应 B，Rust 单文件对应 D。参考侧使用主线 Python 源码，不能据此推断 A/B 单文件均执行了相同脚本。另有明确注明使用四组单文件的补测。
- 「部分验证」表示有可定位的成功样本或通道用例。操作的实际后续状态或指定输入失败列「未通过」，即使同一行另有成功码。页面后续步骤、夹具异常、等待口径确认和仅部分执行的情况另查各表。H096 有确认成功样本，A 的计划重新生成仍有页面提前解锁问题。没有合格 HTTP 成功样本标「无成功样本」。必要的消息用例未完成标「阻塞」。纯模拟和没有对应观察分别标「仅模拟」「未测试」。不据单行状态签收功能。

## HTTP 采样与复验

[10,844 条样本](http-samples.tsv)按操作、配对、服务侧、类别、状态码和专项去重，Python 侧 5,288 条、Rust 侧 5,424 条、混合 132 条。已核成功 7,408 条，拒绝 3,224 条，错误 212 条。只有 `checked` 的 2xx 用于对应侧成功码。混合样本不分给任一侧。行数不代表请求次数或原生调用次数。

[服务短测](../../../acceptance/010/services.md)按配对各有 234 套，不含长稳。C 首轮 231 套通过，D 首轮 227 套通过。C 的 `history_cache` 和 D 的 `admin_cli`、`order_keys`、`target_browser` 原样复验通过。D 的 `chat_controls`、`late` 复验仍未完成，分别保留 INT-053、INT-038。两组 `package_info` 和 `platform_package` 仅在调整单来源断言后通过。按[执行表](../nonweb/service.tsv)定位 `initial`、`repeat` 和 `adapted`。只采用带采样摘要且退出 0 的结果，每个配对另有 32 项成功采样为空。失败而没有成功采样的项另列。

| 观察 | 证据及限制 |
| --- | --- |
| H015、H016 | [四组单文件偏好](../../../acceptance/010/preference-retention.json)各核 10 步，双设备读取、旧形态保存、旧修订 409、错误值 422、重启读回各有记录。 |
| H020、E00 第 3 行 | [导入恢复](../../../acceptance/010/restore-triggers.json)中，Python 参考和 Rust 自建目标恢复。C、D 导入副本登录后未恢复，两次 E00 都有心跳回复，仍未连接。未手动 H075，保留 INT-016。 |
| H054、H061、H101 | [批次清单](../../../acceptance/010/batch-integrity.json)损坏时 Python 200、Rust 404，保留 INT-042。H061 指定的目录名拒绝为 409、422。H101 首段写入后设备注销为 503、403。后二者均只核对指定的拒绝与清理，不据此判定接口全部等价。 |
| H060、H109、WSS | [页面明细](browser.tsv)首轮 112 项，包括事件 24 项、普通输入 72 项、附加轨迹 16 项。C、D 的 12 条 H060 超时和 32 条 H109 断言在原样复验中均重现，保留 INT-024、INT-025。`本次条目` 是 JSONL 行或复测 `repeat` 数组内从 1 开始的位置，`首轮行` 指向原记录。先导另核，不计入 156 项。 |
| H065、H097 | [模型目录](../../../acceptance/010/methods.md)正常分页和重复游标符合，四组单文件两轮都未过滤空名称，保留 INT-036。 |
| H073、H114 | B 的[排序确认](rank-confirm.tsv)首轮 11 秒内未见最终回执，复测无报告。两次原样重放和一次诊断读回符合，另有一次诊断准备失败。[INT-064](../../../acceptance/010/rank-confirm.md)保留原断点。 |
| H100、H096 | [确认应用](../../../acceptance/010/controls.md)在四组 Chromium 桌面各有 1 项先导和 5 个场景。A 另测[重新生成](regeneration.tsv)，两轮先导成功，空表、有效替换均提前解锁，保留 [INT-001](../../../acceptance/010/regenerate-check.md)。没有二次提交测试。 |
| 双端待办和在途切换 | [24 项双端完成](completion.tsv)都撤卡且无代答。主动 H052 只核 C、D，后台模拟接收器去重只核 A、B。[结果未知](answer-uncertain.tsv)和[首发、补充、中断](delivery-switch.tsv)列 A 的 6 项和 36 项。其余组与四组浏览器上传见[切换明细](transitions.tsv)。详见[条件与计数](../../../acceptance/010/transitions.md)。 |

### H086 读数与 H101 落点

[同一会话目录变化](upload-destination.tsv)首轮 72 项。目录稳定时四组 24 场共 48 个 201，原件落点都正确，其中 C、D 的 6 场有额外 H086，严格次序仍未确认。页面先见变化时，B、D 共 12 场要求重选且未提交，A、C 共 12 场实际写入新目录，保留 INT-054。末次读取后目录才变时，四组共 23 场实际写入新目录，B 的 Firefox 模拟触摸另 1 场超时，保留 INT-055。独立确认、重试及超限和多件补测均按阶段分开，不加进 72 项。

- [三个未完成输入](upload-partial.tsv)分别为 B Firefox 模拟触摸晚变初测与重试，以及 D Chromium 桌面两件之间改目录的首次观察。对应的[诊断记录](upload-diagnostics.tsv)与[操作细节](../../../acceptance/010/upload-destination.md)单独解读。后续见到实际落点，不能填补早先缺失的观察。[模拟控制](upload-controls.tsv)和[模拟调用顺序](upload-callers.tsv)不能替换真实文件的字节和落点核对。
- 改选另一会话的情况单独见[切换明细](transitions.tsv)。A 另用[服务内延迟](upload-switch.tsv)，WebKit 触摸首轮和复测均在切换断言后止于 `FE3.account.scope`。四组 WebKit 的[传输观察](upload-transport.tsv)区分拦截转发、直通和对照。转发 8 场未取得请求体，均为 422。直通各轮 8 场均有 201 且原目标字节一致，其中 A、C 触摸的页面收尾仍失败。共用的 9 条原观察只列一次。不能把转发时未取到请求体直接归因为产品丢文件。

## 双向消息

[尝试](channels.tsv)按配对、专项和轮次保留两侧完成项、中断点、关闭状态与日志摘要。[用例](channel-cases.tsv)按服务侧展开 17 套脚本中的 58 个命名用例，其中 47 个有直接对应的消息行。未列消息行的用例不自动补配。用 `专项.用例` 查表，`events.E*` 另查 [lifecycle.jsonl](../../../acceptance/010/lifecycle.jsonl)。多个观察键须共同成立。退出非零只认 `beforeFailure` 逐侧列明的已完成项，不替未执行的一侧补记成功。

[C 回执](../../../acceptance/010/channels-C.json)和 [D 回执](../../../acceptance/010/channels-D.json)分别保留了 17 套首轮、9 条附加记录，合计 52 次尝试、404 行逐侧用例。其中首轮 34 套均完整，附加观察存在以下限制。表按轮次名称排列，不表示跨脚本的执行先后。

- 两个配对上，Firefox 的 `terminal_browser` 和额外原样复验都止于 Python 侧 `mobile`，两侧均无已完成用例。`firefox-repeat` 取自 `extraRepeats.firefox`。`firefox-synthetic-paste` 才完成，改用模拟粘贴，无法补齐原输入，保留 INT-027。第 43 行 T12 的部分验证来自已完成的其他用例。
- 两个配对的 WebKit 首次与复验均止于 Rust 侧 `replacement`。另两次关闭观察中，各次 Python 正常关闭，Rust 均有 1 次错误并且关闭不干净。第 47、66 行 T03 保留未通过，对应 INT-026。独立诊断的错误不能反推原始中断一定是同一原因。
- 所有行共 360 项已完成、8 项开始后中止、36 项无完成记录。每个配对的首轮与附加使用同名用例，不能将逐次记录当作独立需求数。

第 7 行用 [A/B 页面版本模拟](../../../acceptance/010/catalog-version.json)。第 23、65 行用 [A 三内核旧消息模拟](../../../acceptance/010/message-states.json)。第 46、51、52、53、56、62、63 行用 [A 的 ASGI 模拟](../../../acceptance/010/terminal-states.json)。虚拟时钟没有覆盖真实空闲时长。其他组不继承同一资源或后端的模拟结果。

## 离线复算

从含固定 Git 对象和本批公开回执的联调仓库根目录执行。[切换记录的来源核对](../../../../integration/transition_sources.py)使用 `559ec773` 的原始 `baseline_profiles.py` 摘要，另核对当前读取器的浏览器版本与当时一致。工具核对来源、矩阵、各次脚本和公开证据，输出到新目录。原日志未入库，摘要不能恢复原始报文。脚本不会启动产品、服务或浏览器。

```bash
set -eu
umask 077
space=$(mktemp -d)
python3 -EsB -W error -m unittest discover -s integration -p test_candidate_protocols.py
python3 -EsB -W error integration/candidate_protocols.py "$space/protocols"
for file in "$space/protocols"/*.tsv "$space/protocols/summary.json"
do
    cmp "$file" "docs/comparison/010/protocols/$(basename "$file")"
done
```
