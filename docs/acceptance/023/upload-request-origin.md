# 018 C/D 上传目录回执归属复核

IT471.01.L 与 IT471.02.L 的共同问题是旧夹具会把命令刷新的 H086 当作第二件上传前的目录核验。使用相同的只读干扰，在 C、D 都能得到提前派发和控件等待超时。按目录调用点选择回执后，四项均完成原有浏览器和双目录断言。C 有一项附加检查失败，见下文。

本记录归档于 023，实测使用 [018 锁](../../../integration/batches/018.json)和 [018 成品](../018/matrix.json)。C 为原版 Web `69cb0b49`，D 为新版 `964504b3`，Rust 来源均为 `974c4124`，两组分别校验程序、Web 清单及应用脚本。完整提交、独立运行号和摘要见[结果](upload-request-origin.json)第 2–4 行。沿用 Chromium 158.0.8127.18、桌面 1360×840、10 秒控件等待、每项独立 bwrap 私网、合成账号、隔离 SSH/SFTP 与临时数据库。未改候选文件，未执行真实用户任务。

## 原件能证明什么

[重读器](../../../integration/upload_request_origin_results.py)复核 8 个既有运行目录的输入顺序、驱动摘要、生成夹具、开始与结束记录、日志摘要、浏览器和服务回执。抽出两项输入共 16 行，与 [018 原始记录](../018/upload.md)逐行比较一致，见结果第 6–13 行。最早 C 的逐件入口只保有 `82da15a9cafb` 对应的运行摘要，按当时同一生成脚本和现有解析器重算，未声称复原该版驱动源码。

| 历史输入 | IT471.01.L · INT-054 可见变化 | IT471.02.L · INT-055 迟到变化 |
| --- | --- | --- |
| 首轮 | [C 第 8 条](../018/upload-paths-C.jsonl)在放行前已有第二件请求，首件后两次旧 H086 均标为未配对 | [D 第 7 条](../018/upload-paths-D.jsonl)只派发首件，3 个 GET 暂缓，状态提示后在脚本第 569 行等可用入口超时 |
| [同输入复测](../018/upload-paths-repeat.jsonl) | C、D 均止于首件 | C、D 在同一行超时，暂缓数分别为 3、4 |
| [调用计数](../018/upload-paths-observe.jsonl) | D 扣留时只启动过一次目录核验 | C 启动两次，只返回一次 |
| [改扣逐件返回值](../018/upload-paths-owner.jsonl) | 两组均收到 201 | 两组均收到 201、409 |

旧日志没有请求对应的调用点。仅凭旧布尔值、总数、一次复测通过或文件数，都不能认定某次旧请求一定来自哪个调用者。保留 INT-054、055 的 017 关闭依据和 018 失败，不回写历史判定，不扩大 INT-056 的覆盖。

## 为什么会错扣

[旧观察器](../../../integration/upload_destination_reads.mjs)只在看到 H086 之后、同一微任务内又看到 H067 时才记为配对。两组的 `readCommandControl` 虽按控制、操作列表、环境顺序组成并发读取，但 `reserveRead` 对 `/threads/…/control` 返回 Promise，对 `/operations` 不占槽。即使有空位，H086 也先让出执行权，H067 可以先进入 fetch。此时刷新会被记作未配对。两版还存在 `readInteractions` 在交互读取后再取控制的路径，本次未据此归因。

| 018 位置 | C | D |
| --- | --- | --- |
| 目录、命令、交互读取 | `frontend/src/adapters/apiV2.ts` 第 674、702、610 行 | `rust-frontend/src/adapters/v2/commands.ts` 第 101、125、38 行 |
| 请求等待读槽 | `frontend/src/api.ts` 第 272–275 行 | `rust-frontend/src/adapters/http/client.ts` 第 315–318 行 |
| 读槽匹配 | `frontend/src/workspace/readSlots.ts` 第 21 行 | `rust-frontend/src/adapters/http/readSlots.ts` 第 21 行 |
| 成品脚本第 2 行的列号，依次为目录 H086、命令 H067、命令 H086 | `RcApp-I4y8iucp.js` 的 23377、23795、23743 | `RcApp-DUxkJO6V.js` 的 34911、36168、36141 |

[记录器](../../../integration/upload_request_origin.mjs)按每个 fetch 调用单独保留发出、收到、扣住、放行、入队和交付给页面的序号。序号只在该输入内比较，不是毫秒。H101 另按 XHR 的 send、loadend 记录。调用栈只取已核验成品的列号，无法匹配时标 unknown，不导出地址、参数、栈或正文。历史 `controls` 仍记录原配对值。新 `requests` 中 `held` 为旧夹具主动扣住的响应，`queued` 为全局暂停后连带扣住的响应，`arrived` 不表示页面已接收，`delivered` 不保证业务已采纳。

## 独立短测与反例

[结果](upload-request-origin.json)第 16–17 行保留两次被解析器中断的先导。最初把成品列号也限制在 10000 内，两组首项都未能写完运行记录，下一项均未执行。C 的原始浏览器输出中已有首件发送前发起、发送后被扣住的命令 H086。修复仅调整列号校验，重读时仍逐组校验实际调用点，先导不计通过。

| 诊断输入 | C | D | 结果位置 |
| --- | --- | --- | --- |
| 自然时序，原筛选 | 2/2 | 2/2 | 第 20、25 行 |
| 自然时序，限定第二次目录调用 | 2/2 | 2/2 | 第 21、26 行 |
| [受控刷新](../../../integration/upload_request_origin_race.py)，原筛选 | 0/2 | 0/2 | 第 22、27 行 |
| 受控刷新，限定第二次目录调用 | 1/2，另 1 条基础断言通过、附加断言失败 | 2/2 | 第 23、28 行 |
| [清理前后对照](../../../integration/upload_request_origin_flush.py)，限定第二次目录调用 | 1/1 | 未安排 | 第 24 行 |

受控输入在首件 XHR 的 201 load 回调中调用一次同一成品的只读命令刷新。真实第二件目录响应先等命令 H086 到达筛选位置，再继续原有检查。调整的是交付次序，未伪造状态码、文件或写入。两个旧筛选反例中，C、D 都在第 7 步发出 H067，第 8 步发出命令 H086，后者的 `paired` 均为 false。

- **可见变化**。两组均扣住命令 H086，真正的目录回执仍交付，原夹具放行前就已派发第二件。两次 XHR 观察到 201、409，随后 `INT.destination.before` 失败。原回执检查尚未执行，故 `statuses` 为空，最终双目录也未核验。不能用两个 XHR 状态推断文件完整性。
- **迟到变化**。两组均在第 5 步发起第二件目录 H086，第 10 步收到 200，第 16 步被全局暂停排入队列。第 17、18 步只放行和交付了命令 H086。共排队 3 个 GET，只有一次上传。已出现状态提示，工程入口仍禁用，第 677 行等待超时，对应原脚本第 569 行。这里的 200 不足以证明目录已核实。
- **相同干扰，限定目录调用**。两组可见变化只派发首件，收到 201。迟到变化收到 201、409。四项均通过原回执、草稿与双目录完整检查，原目录恰有首件，变化后目录为空，没有新建会话、启动任务、追加、停止或应答。
- **额外失败**。C 迟到变化中的命令 H086 已交付，但第 7 步的 H067 在第 15 步收到 200，第 16 步被全局暂停排队。清理前要求额外命令已完成，因此保留 `extra-check-failed`。D 的 H067 在第 12 步已交付。独立 C 对照仅固定 H067 在暂停后进入交付检查，核对清理前仍未完成，并在原 drain 后观察到第 22 步交付同一 H067，完整命令返回。该条不替代第一次附加失败。

以上可重现旧工具导致的失败机制。没有新增足以确认产品错写的证据，未将短测计入 023 基准、其他内核或实际 SSH 目标验收。

## 复验

在已核验的仓库根目录使用锁定虚拟环境。M 指向原 018 矩阵，D 为全新私有目录，逐条串行执行。原筛选反例和附加检查可能返回非零，各自保留独立目录。调用点随应用脚本变化，其他批次不能直接套用本表列号。

```sh
umask 077
P=integration/batches/018.json
D=$(mktemp -d "$PWD/.local/upload-origin.XXXXXX")
export TMPDIR="$D"
for G in C D
do
  python -EsB integration/upload_request_origin.py "$P" "$M" "$D/replay-$G" "$G"
  python -EsB integration/upload_request_origin.py "$P" "$M" "$D/strict-$G" "$G" --strict
  python -EsB integration/upload_request_origin_race.py "$P" "$M" "$D/race-replay-$G" "$G"
  python -EsB integration/upload_request_origin_race.py "$P" "$M" "$D/race-strict-$G" "$G" --strict
done
python -EsB integration/upload_request_origin_flush.py "$P" "$M" "$D/flush-C"
python -EsB integration/test_upload_request_origin.py
```

仅复核已归档结果时，H 指向保留首轮及补测的原 018 目录，R 指向本次包含两个中断先导的原诊断目录。执行 `python -EsB integration/upload_request_origin_results.py "$M" "$H" "$R"`。新复验的运行号和自然时序会变化，不可拿新目录直接与已归档摘要混用。
