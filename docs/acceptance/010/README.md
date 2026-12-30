# 010 · 前端上传修订后的四组候选

[四个提交](../../../integration/batches/010.json) · [来源树与锁文件](versions.json) · [冻结摘要](freeze.json) · [完整构建](matrix.json)

本轮从已推送提交另行装配。主线 `315a1e8b`，前端 `7b73c57c`，后端 `cae2643a`，联调构建来源 `8ec1d1c8`。本批编号 `98c1af6c168e4b39a98d1f5aa26a67f4`。后续复核工具与文档单独提交，不改动已装配的源码和构建。

## 相对 009 的变化

- `0ccced6b` 分开核对两版页面的无障碍入口，补充工作台历史测试的只读预览。保留[脚本对照](../../comparison/009/history-followup.md)和旧结果。
- `11dbc81f` 调整前端对同一会话上传目录的逐件核对。需要分开验证页面已收到目录变化和最后一次检查之后才切换目录。主线与后端未同时变更。
- `7b73c57c` 交付终端和上传复核材料。上游报告的 FE13-I079、I080 分别以 INT-054、INT-055 跟踪。复查单个文件的请求、响应与实际落点，接口返回成功不足以证明写入目录正确。

## Devtool 0.35.14 构建和实测启动

| 组合 | 页面文件 | 页面摘要前缀 | 程序字节 | 程序摘要前缀 |
| --- | ---: | --- | ---: | --- |
| A 原版 Web、Python | 221 | `a60ffc8017a1` | 48,880,336 | `31c3f32dd639` |
| B 新版 Web、Python | 281 | `8e5be44789a1` | 48,948,712 | `9108372b0c3b` |
| C 原版 Web、Rust | 221 | `a60ffc8017a1` | 30,866,680 | `4caaadbb7d3e` |
| D 新版 Web、Rust | 281 | `8e5be44789a1` | 30,873,592 | `3f6352cd90c3` |

四个不同运行号各自通过 `test-integration`。A 和 B 各建一次页面，C 和 D 分别复用本批 A 和 B 的受控页面。四组均验证 HTTPS、压缩和服务接入。将 A 的页面放入 B 或 D 清单的独立反例均被拒绝。与 007 的 A、C 程序摘要相同，每组在 010 重新建立状态、启动并采集结果。

[前端工具自检](frontend-checks.json)共 14 个模块、114 项通过。此处只确认构建和自检。工程、业务、迁移与整体收录按独立证据判定，不套用 001、007、008 或 009 的结论。

[前端增量与两项上传问题的来源](../../comparison/010/upload-delta.md)将上游 34 条观察与各自适用范围分开，保留 22 个交互项的进度变化。W12-019 和 W23-369 改记部分验证。

[模型、服务方法与队列](methods.md)中，H065 和 H097 读取模型名为空的条目时四组都未滤除。正常条目和重复游标的输入通过。两次独立测量一致。与 001 的[台账变化](../../comparison/010/ledger/changes.tsv)和[尚需证明的交互](../../comparison/010/ledger/remaining.tsv)分别保留。

[计划应用与恢复](controls.md)四组各通过五项主体和一次双端先导。消息页面和终端状态的 A 组独立结果也在该报告中。

[编辑与空白会话](edits.md)列出 INT-006、INT-048 和 INT-035 在本轮的首次及复测结果，双端先导与主体分开计。

[隔离升级与回退](migration.md)中，原版整套回退和导入后手动接入均能继续双端操作。导入后的自动接入仍未完成。仅恢复升级准备生成的主库副本不足以覆盖个人库。

[双端待办完成](completion-groups.md)四组 24 场都已撤卡，网页代答为零。Rust 未验证推送服务提供方投递。[工作计划重新生成](regenerate-check.md)在 A 组再次出现确认后提前解锁。

[上传落点和字节](upload-destination.md)验证了可见目录变化的拦截和最后一次读取后的竞态。前者 B/D 能拦截，后者四组均有真实错写。见 [INT-054](../../issues/INT-054.md) 和 [INT-055](../../issues/INT-055.md)。

[INT-056 的工程与模拟复验](../../issues/INT-056.md)保留 B 的第 319 项失败。A 工程首轮五类均完成。C 工程后端在可信审计处停下。[A](engineering-A.json) · [B 及单独后端](engineering-B.json) · [C](engineering-C.json)

[B 工程第二轮](engineering-B-repeat.json)的 FE13 已完成 375/375，仍在终端测试退出时失败。[INT-057](../../issues/INT-057.md)保留独立的两次重放。

[账号专项](accounts.jsonl)首轮 132 场。A、C 各 21/33，B、D 各 33/33。原版的登录时限、邀请、账号关联和恢复在三内核各有等待超时。按 [INT-030、INT-031](../../issues/README.md)保留原始条件，先导和主体分别可查。

[工程检查及原版独立打包](original-review.md)核对本次正式入口、升级回退、两轮包内容、四组构建和 Rust 测试。B 的工程检查和 C/D 的可信审计仍未通过。

[在途切换与人工核对](transitions.md)记录四组 24 次人工核对、144 次写入切换及上传的首轮、复验和 WebKit 传输诊断。

[页面固定负载](performance.md)保留 2,000 条会话、1,200 次发送、90 个短启动样本及 A 的 5 个原样复验失败。

## B 的第三次独立工程检查

[第三次运行](engineering-B-third.json)使用同一批固定输入重新构建，独立运行号 `20261230T041113Z-f822c51486294276acf6706839087d3b`。程序摘要与 010 相同。框架、契约、集成、前端、后端五类均为 verified。FE13 执行 375 项，Python 报告共 1,011 项，其中 10 项跳过。前端执行到结束且后端正常启动验证，未重现前两次中止。保留[第一次](engineering-B.json)、[第二次](engineering-B-repeat.json)及 [INT-056](../../issues/INT-056.md)、[INT-057](../../issues/INT-057.md)。仅第三次完整通过，尚不能据此判定稳定。前两次终止后单独收集的后端参考及原索引保持原样。

```bash
RC_ONLINE_AUDIT=1 ./devtool build test -b config-origin-backend-rust-frontend --jobs 3
# 返回联调仓库，engine 指向本次独立工程装配
python3 -EsB integration/engineering.py integration/batches/010.json docs/acceptance/010/matrix.json B "$space/third.json" --engineering "$engine"
```

## 跨内核工程及浏览器复验

- [A](other-A.json) 的 Firefox、WebKit 各有工作台 403 项通过、3 项跳过，操作 58 项、浏览器检查 18 项和回执 6 项。 [B](other-B.json) 两个内核各有工作台 690 项通过、3 项跳过，操作 110 项通过。
- [A](attachments-A.json) 和 [B](attachments-B.json) 的移动附件移除各完成三内核。B 的[待办、消息流、预览和目录](pending-B.json)三核共 351 项通过。这些是前端工程检查，不能替代 C 或 D 的真实业务调用。
- [目标流程](goal-flows.jsonl) 288 条首轮含 14 条未通过，[独立重放](retests/goal-flows.json)中 2 条通过、12 条仍未通过。[双设备提示词](prompt-devices.jsonl)的 4 条失败在[重放](retests/prompt-devices.json)中仍未满足原条件。[上传期间发送](writes.jsonl)的 24 条 C、D 失败与[严格串行对照](serial.jsonl)的 72/72 独立保留。两种能力条件有差异。

[操作和通道的复核](../../comparison/010/protocols/README.md)分开列出成功采样、未通过的场景与仅有模拟的消息。[没有对应页面的功能](../../comparison/010/nonweb/README.md)按主责操作和独立验证列出证据缺口。

[导入恢复、损坏清单和回退的复验材料](migration-review.md)对应 INT-016、042、051。[历史适用性](../../comparison/010/legacy.md)按当前来源核对了 18 个历史条目和 5 项部分实现。此处只保留先行采集的证据，联调 09、10 尚未验收。

[服务与通道](services.md)保留 C、D 首轮和复验。[四项时序复核](timing.md)的 12 次独立观察中 8 次通过，迟到响应和计划返回仍有超时。键盘越界时的一次 GET 尚未确认来源，见 [INT-058](../../issues/INT-058.md)。[复算方式](service-methods.md)包含原始调用与判定条件。

[43 套首轮与逐项复验](../../comparison/010/README.md)覆盖四组 4,250 条同输入。365 条首败全部重放，352 条仍未通过。最后一组[设置](settings.jsonl)的 120 条首轮均通过，[目标](goals.jsonl)在 A、C 各有 6 条用量提示失败，[原条件重测](retests/goals.json)均未通过。另有 12 条先导通过。

## C、D 历史重放

[C](archive-C/summary.json) 和 [D](archive-D/summary.json) 各执行 2,283 个历史输入。C 首轮 612 个取得观察，1,671 个未取得。D 首轮 661 个取得观察，1,622 个未取得。对 3,293 个首败分别重放一次，两组各有 4 个取得观察。末次 C 仍有 1,667 个、D 仍有 1,618 个未取得观察。[首轮和重放](../../comparison/010/triage/rust/failures.tsv)按断点和证据类别区分。未取得观察可能来自历史前提、夹具、脚本或实际差异，不可直接按产品失败数计算。

[与 007 逐项比对](../../comparison/010/triage/rust/changes.tsv)保留末次状态改变的 21 个输入。010 的 A、B 全量历史归档未完成，本处不作同批四组全量结论。

[A、B 历史工作台](../../comparison/010/ui/README.md)已核对首轮、整组复验和拆分。每组首轮共 4,368 项，A 通过 4,162 项，B 通过 4,319 项，各跳过 1 项。预览挂载修订涉及的 16 条交互分内核列出直接与间接证据。

[W16-214 上传过期复核](expired-upload.md)保留 D 在 6 个历史输入中的 12 次失败。页面模拟验证了控制读取先过期和上传先过期两种不同顺序，无法反推每次原始失败的具体触发点。已登记 [INT-067](../../issues/INT-067.md)。
