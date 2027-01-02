# 017 · 四组合逐项对照

[验收与收录建议](../../acceptance/017/README.md) · [固定来源](../../../integration/batches/017.json) · [定义计数](counts.json) · [单项问题](../../issues/review.md)

## 功能和交互

以主线 `e1f4650e` 的清单为准。[功能表](features.tsv)列出 1,442 个 F 的生效交互、主责操作、原版用例和分支交接位置。[交互表](interactions.tsv)列出 7,152 个生效 W，另有 6 个被替换编号，沿“替换终点”查询。后端历史标记不适用的 18 个 F 及部分实现的 5 个 F 逐项见[适用性复核](legacy.md)。[上游记录](counts.json)仅用于定位，不能作为本批通过结论。

每组的 `features.tsv` 按 F 查询，`interactions.tsv` 按 W 查询。双端证据追到各组 `scenarios.tsv` 的原文件和行号，回放证据追到同组 `archive-组号/jobs.jsonl` 的行号。只要本批走到对应检查点，或在历史任务末次有效结果中找到直接检查、带条件的检查，即记“部分验证”。单独的停止位置、间接引用与失败关联分别保留。标为“未测试”表示这两类浏览器输入没有直接证据，服务、单项专项和早期页面测试在各自范围内另判。遇到冲突，优先查看具体失败和未到达的断言。

独立于页面交互的 500 个 F 中，334 个属于服务或运维，159 个涉及前端与服务，7 个是前端能力。按功能表中的“主责操作”“主线证据”和验收条件核对下方协议样本、[工程检查](../../acceptance/017/README.md)及[迁移](../../acceptance/017/migration.md)。仅有分支声明、缺少直接检查或无法对应系统行为时，保留未验。原版缺少直接用例的 92 个 F 见 `counts.json` 的 `missingDirectTests`，两种口径有交集。

| 组 | 交互与功能 | 浏览器部分验证 W | 浏览器未测 W | 有对应观察的 F | 原始双端输入 |
| --- | --- | ---: | ---: | ---: | ---: |
| [A](runtime/A/results.json) | [W](runtime/A/interactions.tsv) · [F](runtime/A/features.tsv) | 3,279 | 3,873 | 671 | [场景](runtime/A/scenarios.tsv) |
| [B](runtime/B/results.json) | [W](runtime/B/interactions.tsv) · [F](runtime/B/features.tsv) | 3,553 | 3,599 | 712 | [场景](runtime/B/scenarios.tsv) |
| [C](runtime/C/results.json) | [W](runtime/C/interactions.tsv) · [F](runtime/C/features.tsv) | 1,700 | 5,452 | 418 | [场景](runtime/C/scenarios.tsv) |
| [D](runtime/D/results.json) | [W](runtime/D/interactions.tsv) · [F](runtime/D/features.tsv) | 1,739 | 5,413 | 427 | [场景](runtime/D/scenarios.tsv) |

另外按历史工作台的有效回执读取 [A](ui/A/interactions.tsv)、[B](ui/B/interactions.tsv) 各内核与 Node 的检查点，分别保留直接、间接、只触发接口、仅失败或跳过及未测。按同一 W 查询，不能将各内核和不同路径的计数相加。

### 复测差异如何定位

[分类摘要](triage/summary.json)和[3,307 条首败逐项对照](triage/failures.tsv)按历史位置、脚本行号、两轮记录、同页 Python 输入、其他内核及相邻双端实测列出 C/D 差异。每个组合的原始失败均已重放一次。表中“四条失败特征一致”指本组当前内核、同一 Rust 服务的另一版页面和本组另外两个内核。该标签不包含 Python 两组。

| 同名任务末次对照 | 两组命中 | 仅前者未命中 | 仅后者未命中 | 两组均未命中 |
| --- | ---: | ---: | ---: | ---: |
| A 与 B，共 2,556 | 2,208 | 222 | 50 | 76 |
| C 与 D，共 2,283 | 596 | 67 | 12 | 1,608 |

| 末次分类 | C | D |
| --- | ---: | ---: |
| 旧能力断言 | 183 | 183 |
| 疑似仍选旧分支 | 156 | 153 |
| 等待超时 | 561 | 532 |
| 断言待查 | 386 | 320 |
| 负例标签待核 | 207 | 213 |
| 执行异常、执行或夹具异常 | 45、83 | 52、100 |
| 证据不足、历史记录差异 | 45、9 | 46、21 |
| 重放吻合 | 5 | 7 |

- 两组各 120 个旧能力断言停在 `status_controls_pair.mjs:114`，Rust 路径明确要求额度返回占位头、无可用项且没有额度入口。另各 78 个待查输入涉及 `task_fixture_pair.mjs:108` 等候“当前后台暂时无法提供目标信息”。新版前端和联调须按实际能力拆开成功、拒绝和旧占位对照，复验未走到的后续动作。相邻场景通过不代表该输入通过。
- C/D 分别有 67、12 项在另一版页面命中。两组等待超时中各有 42 项来自 `receipt_schedule_pair`，`delivery_scope_pair` 和 `receipt_targets_pair` 各有 30 项。联调先核对两侧启动条件、等待位置和已观察到的调用，再交对应分支。超时不能直接当作业务未执行或错误写入。

本批 [017 四组结果](../../acceptance/017/README.md)保留 A/B 每一项及 C/D 两轮原记录。分类器的再次重放建议为空，仅表示计划中的重放已完成。

## 服务与接口

以[主线操作](operations.tsv)和[消息](websocket.tsv)为索引。C 配对 A，D 配对 B。每套均保留两侧独立受测的程序和同一份页面。用原有 `protocol_review_inputs.verify_service`、`verify_channels` 复算样本、退出和引用关系。旧协议总表绑定历史批次、排序及分页复测预期，017 没有通过该整表校验。以下只按原回执标记观察范围，未将旧状态结论带入。

### HTTP 和静态入口

[服务 C](../../acceptance/017/service-C.json)和[服务 D](../../acceptance/017/service-D.json)按 `http.H编号.python` 或 `http.H编号.rust` 查状态、套件，再按 `attempts.套件名` 查首测、重放、适配、日志和采样摘要。A、C 取前一份，B、D 取后一份。H001～H114 均有两侧成功状态样本，无占位响应计作成功。标记为**部分验证**，下表的业务失败、覆盖边界和[问题台账](../../issues/review.md)优先。混合来源样本单列。负例的 4xx、5xx 与成功路径分开保留。P01、P02 只计[实测启动](../../acceptance/017/matrix.json)、`public_assets` 和 `assets` 对应的页面与资源检查。

| 范围 | 对照结果及边界 |
| --- | --- |
| H015、016 | [偏好前后读](../../acceptance/017/migration/preference-retention.json)核对旧值、旧修订和非法值。 |
| H074、114 | D 的 `order_seen` 首轮在 Rust 保存成功、响应交付前未能在 5 秒内观察到内层 `markSeen` 调用，原样重放两侧四种时序均通过，保留 INT-049。 |
| H020、E00 | [登录和重新接入](../../acceptance/017/restore-triggers.json)与[09 导入](../../acceptance/017/migration.md)均显示 C、D 导入后首次自动恢复未达标，INT-016。重新登录、收到 pong 或手动 H075 均未替代首连。 |
| H054 | 损坏批次 A、B 返回 200，C、D 返回 404。[副本差异](../../acceptance/017/migration/batch-integrity.json)交主线和 Rust 确认，保留 INT-042。 |
| H060、109 | [原始续页](../../acceptance/017/priority.jsonl)的常用目录、历史执行和实时执行各 24/24。[同批闭环和游标失效复验](../../acceptance/017/pages.jsonl)补充异常页、隔离和恢复。INT-024、025 的关闭维持。 |
| H061、101 | 非法子目录名两侧都拒绝，Python 409、Rust 422。首段上传后该设备注销登录，Python 返回 503、Rust 返回 403，两侧均停止且无残留。分别看 `directory_admission`、`project_boundary`。目录一致性和交互检查见[分组验收](../../acceptance/017/README.md)。 |
| H065、097 | [目录样本](../../acceptance/017/models.json)与[复验](../../acceptance/017/model-attempts.json)中四组均仍保留空名项，INT-036。Python 的 17 项直接检查[首轮](../../acceptance/017/direct.json)和[重放](../../acceptance/017/direct-repeat.json)均为 16 项通过，唯一失败是 F19-007 的空名用例。 |
| H093、096、099、100 | [A 切换](../../acceptance/017/delivery-switch.json)与[其他组合](../../acceptance/017/transitions/)在发送、追加、中断的接收前和回执前分别切换，各组 36/36。[Plan 应用](../../acceptance/017/plan-apply.json)在四组 Chromium 桌面均通过先导和立即、审阅、释放、重试、回执丢失五个输入，其他环境另验。 |

### 服务入口与失败复测

每个服务配对核 234 个套件，原选择排除 `soak`，不作长稳结论。C 首轮 217/234，D 首轮 215/234。两组各 15 个导入及恢复脚本在旧清单守卫被拦截，按 09 的同批来源适配后通过。`platform_package` 与 `package_info` 各两次原样失败，报包来源差异，按现有 `--adapt` 验证分源证明后通过，保留 INT-015。D 另有两项首败，原样复测通过。

- INT-049 在 `order_seen` 的 Rust saved 场景已看到正确回复，5 秒内未观察到内层 `markSeen`。原始日志摘要以 `ba1c2483` 开头，`7802d126` 的 `scripts/rust_order_seen.mjs:75–83` 明确在覆盖计数检查失败。两侧 saved、newer、removed、failed 共 8 个重放均通过，复测摘要以 `de78e934` 开头。置顶排序 `ranks-seen` 未覆盖该条件。
- INT-038 在 `late` 的 Rust 换号流程停在 `late switch`。在 `issued` 与交付响应完成前中止，未到 201、身份释放与旧内容检查。不能推定已展示旧邀请。重放两侧走完交付、隐藏、关闭、超时、退出与换号。

每组 Python 与 Rust 均覆盖 114 个 H 的 2xx，分别有 111 个 H 包含拒绝样本，32 和 39 个 H 包含错误响应，另有 26 个 H 的混合样本。计数按操作去重，成功、拒绝及错误可以重叠，表中状态差异按各用例核对。

### WebSocket

[工作台和终端的 66 条定义](websocket.tsv)自表头后第 1 条起计数。[通道 C](../../acceptance/017/channels-C.json)包含 A 与 C，[通道 D](../../acceptance/017/channels-D.json)包含 B 与 D。每份 `original` 有 17 个套件、58 个配对场景。下列按条号给出证据，成对场景仅记部分验证。同一行列出多项时不推定每一项都覆盖整条约束。[既有映射](../../../integration/protocols.py)中的 `NOTES` 可定位到具体子例。浏览器只按[实际事件](../../acceptance/017/lifecycle.jsonl)记观察。

| 条号 | 部分验证或例外 | 回执中的套件、子例或补充证据 |
| --- | --- | --- |
| 1～6、8～10 | 握手、准入、权限、帧校验、目标变化、心跳和可见性。第 3 条 C、D 导入场景失败 | `workspace_frames` 的 valid、capacity、restore、lifetime、invalid，`live_scope.scope`，`workspace_presence.visibility`，INT-016 |
| 7 | 仅 A、B 模拟旧目标目录。A 首轮下一次轮询读目标 4 次、其他 9 次，预期 3、6，均无写入。[首轮](../../acceptance/017/catalog-version.json)差异保留 | [复验](../../acceptance/017/catalog-version-repeat.json)的 8 个输入均满足原判据。C、D 未单独验证 |
| 11～16 | 静音、更新、订阅、替换、恢复协商与实时正文 | `workspace_presence.mutes`、`workspace_events`、`live_negotiation`、`live_scope.scope`、`workspace_frames.valid` |
| 17～22、24 | 正文窗口、差量、替换、活动、协作、序号、重置和压力 | `live_predecessors`、`live_projection`、`live_delta`，其中第 24 条只看 burst |
| 23、65 | 仅 A 三内核模拟无效事件和终端帧，其他组未验 | [消息和终端异常帧](../../acceptance/017/message-states.json) |
| 25～29 | 工作台关闭码、重连和主动清理 | `workspace_frames` 的 lifetime、limits、churn，`workspace_events.lifecycle`、`live_shutdown`、`live_reconnect`、`live_predecessors.reattach`、`live_scope.abrupt` |
| 30～38 | 终端握手、限制、实例选择、接回、持久化、目录与 ready | `terminal`、`terminal_input` 的 managed、retire、input_frames，`terminal_slots`、`terminal_transport` |
| 39～45 | 探测、槽位、状态、输入输出与尺寸。Firefox 系统粘贴仍未验成 | `terminal_poll`、`terminal_observations`、`terminal_slots`、`terminal_input`、`terminal_transport`、`terminal_browser`。INT-027 |
| 46、51～53、56、62～63 | 仅 A 模拟，B、C、D 未单独验证。空闲告警与断开使用模拟时钟 | [终端容量、限制、平台、主机、空闲与连接错误](../../acceptance/017/terminal-states.json) |
| 47～50、54～55、57～61、64、66 | 关闭、结束、错误、身份和目录、槽位与无效输入。第 47、66 条 C 的 WebKit 关闭失败 | `terminal`、`terminal_browser`、`terminal_slots`、`terminal_input`、`terminal_transport`，INT-026 |

Firefox 两组配对的原测、复测均在 Python 的 mobile 步骤停止。独立粘贴事件成功只证明合成输入。WebKit 在 C 的 Rust replacement 原样两次失败，另两次观察为 `closed=true`、`clean=false`、`errors=1`，同一 Python 对照均正常。D 的原始 WebKit 输入通过。保留两侧分别到达的检查点，不能把未启动的后半段记作通过。
