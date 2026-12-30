# 010 · 工程上传目的地与前端证据增量

2026-12-30。**上游有两项 P0，需要分别复验。** 在用户选定目录后，页面已获知目录变化时应阻止上传。若目录刚在服务端发生变化，页面可能仍持有旧读数，H101 当前没有传递预期目录。上游将后者列为阻止整体放行的反例。

本件只核对固定代码和记录。[问题来源表](upload-delta-issues.tsv)中预留的 INT-054、INT-055 供独立联调分别登记。两条 [来源记录](upload-delta.json) 的 `independentResult` 均为空，四组复现、复测和结项状态另记。上游的“前端已修”不代表独立验收通过。

## 两条上传问题

| 联调预留与上游原报 | 条件及上游观察 | 分派及复验条件 |
| --- | --- | --- |
| INT-054 · [FE13-I079](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/docs/progress/frontend-fe13-issues.jsonl#L79) · 前端已修 | 保持会话、连接代次和轮次不变。新目录先到页面，旧控制后到。上游原版 A 在旧读数交付前发起请求，旧 B 在交付后上传到新目录。修订 `11dbc81f`。 | `feature/rust-rc-frontend` 核对新版 B、D，独立联调保留 A、C 同条件对照。目录不一致时拒绝发送、保留原提议和取消入口。单独核对手动选择、超限转入、多件续传、核对中取消和目录稳定。 |
| INT-055 · [FE13-I080](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/docs/progress/frontend-fe13-issues.jsonl#L80) · 依赖后端 | 延后交付最后一次 H086 的旧响应。服务目录已变，页面尚未收到新目录。上游 `11dbc81f` 同树隔离预验报告 H101 返回 201，原目录为空，新目录收到同字节原件。上游未交付修订。 | `main` 先约定选件时目录的绑定、冲突语义和旧客户端行为。Python 与 `feature/rust-rc-backend` 在接收内容前和最终写入前核验。前端保留选件时的绑定，失配提示重选。独立联调核对两目录均无新文件，稳定对照只写原目录。 |

[上游记录](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/docs/progress/frontend-fe13-acceptance.md#L579-L589)还报告一种中间情形。若变化未通知页面，但最后一次 H086 已读到新目录，新版 Python 预验没有发起 H101。INT-055 的关键在于这次 H086 仍返回旧目录。两者应分别记录服务取值、回包交付、目录变更和 H101 接收次序。原版若没有同一写前读取，按原版实际流程记录可达条件，不能补造该请求。

### 源码核对

- 新版 [工作台](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/src/workspace/SessionWorkspace.vue#L723-L742)比较控制与页面目录。实际 [接线](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/src/features/composer/useAttachments.ts#L27-L35)提供读目录方法。[逐件核对](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/src/features/composer/projectFileUpload.ts#L112-L139)包含主动取消、选择、资格、当前目录与一次限时 15 秒的控制读取。[请求](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/src/adapters/v2/commands.ts#L98-L111)从 H086 取 `thread.cwd`，H101 的查询参数只有 `connectionEpoch`，其余路径、请求头和二进制体见 [contract](upload-delta.json)。
- [Python](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/backend/codex_rc/server/project_files.py#L162-L219)在接收时取当前会话的目录，[提交前复核](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/backend/codex_rc/server/project_files.py#L123-L131)。[Rust](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs#L148-L188)取接入实例与目录，[发布前复核](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs#L231-L251)。两端用接收时的目录作基准。从现有契约无法比对选件时目录。具体绑定标识和错误码待主线决定。代码核对不能证明 Rust 已复现。
- [前端测试](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/tests/fe13/upload-catalog-race.test.mjs#L152-L225)包含三种入口分别变化和稳定，以及写前、两件之间、其他会话、取消四种情况。[控制测试](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/tests/commercial-ui/commands.test.mjs#L451-L483)分空闲与同轮。上游每内核 31 项关联与 10 项专项有 6 项重复，另报控制单测 29 项。首版夹具停用启动公告导致未订阅，保留该轮错误。
- 复验分别计 H086、H101、服务接收、最终落盘与执行操作。稳定双件预期逐件读写，第一件完成后目录变化应保留第一件并拦截第二件。核对草稿、原件字节、错误位置、无自动重送或新建轮次。浏览器只看到取消时，还需服务与落盘证据。既有 [INT-008 和 INT-029](../../issues/README.md) 的草稿并发与 WebKit 尺寸错误仍各自保留。

## 差异与复验范围

[009](../../../integration/batches/009.json) 到 [010](../../../integration/batches/010.json) 的 [20 个文件](upload-delta-files.tsv) 分三次进入。`0ccced6b` 改 5 个验收工具及测试文件，`11dbc81f` 改 7 个上传源码、2 个测试和 1 个定位脚本，`7b73c57c` 只改 5 个进度文件。终端实现、构建配置和依赖未再变化。主线 `315a1e8b`、后端 `cae2643a` 固定，010 的构建框架取 `8ec1d1c8`。

[范围表](upload-delta-scope.tsv)去重后 156 W，归属 53 F。77 W 由既有精确关联、台账追加、上游问题、历史挂载或本次上传说明等来源点名。另 79 W 为保守复验，其中上传 72、终端 7。各来源有重合。示例、前置和直连分列，均不构成执行次数。

| 上传说明点名的 W | 归属 | 证据和空缺 |
| --- | --- | --- |
| W16-160、162 | F11-023 | 独立选件、单件启动。160 没有直接上传操作，162 直连 H101。 |
| W16-178、179 | F11-024、F13-010 | 超限转入与阻止跨目录。179 的前置含 H086，应核对没有 H101。 |
| W16-186 | F11-025 | 继续下一件前重新核对目录与资格。 |
| W16-191、192 | F11-026 | 191 以 H101 为前置，新增取消观察。192 手动重选直连 H101，上游没有追加新结果，仍引用第 489 行。 |

从 FE13 封存源 `2a6e7260` 对齐 7 个产品文件的 2,684 条定位，涉及 1,995 W 和 139 F。只有 W16-178 与 W16-192 的定位命中变更行，见摘要 `anchors.hits`。仅在同一文件不升级为直接修改。另将上述 5 个 F 的 59 W 与直连 H101 的 26 W、以其为前置的 23 W 取并集，共 79 W，含表内 7 项。未将所有只依赖 H086 的交互计入上传。

## 对齐 007 台账

007、008、009 前端台账及 FE13 结果、问题原件相同。工具重建 [007 四表](../007/ledger/counts.json)并逐一比对摘要。010 沿用 1,442 F、7,152 生效 W、6 已替换 W、140 个操作含 114 HTTP、66 条消息。F 与协议表逐字节一致，交互表只改前端记录。

- [22 个 W](upload-delta-changes.tsv) 共 24 次追加。W23-369 和 W23-008 各先记模拟接口，再记 Python 对照 B。W12-019、W23-369 从已验证通过降为部分验证。其余 20 项只换证据。通过数从 4,150 降到 4,148，部分验证从 3,002 增到 3,004。与 [007 已降级 19 项](../007/ledger/remaining.tsv) 无交集。
- [新增 34 条观察](upload-delta-observations.tsv)均为部分验证。第 986～999 行为两端交互，1000～1002 行为受限终端，1003～1008 行为偏好，1009～1013 行为四个按需入口，1014～1019 行为上传。A 的 10 条只作原版对照。B 的 12 条和 `rust-mock` 的 12 条才写入前端进度。`rust-mock` 指新版 Web 模拟接口，含全部 6 条新增上传观察。未验真实 Rust 服务或真机。
- 表中组别、提交和资源摘要均来自[前端分支自己的报告](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/docs/progress/frontend-fe13-acceptance.md#L538-L559)。原版 A 的记录提交定位前端回放来源，页面和 Python 用主线。上游独立构建与 010 四组运行分开。

### 终端及旧回放的交接

- I074 保留[008 的 22 W、9 F](../008/README.md)。22 W 归属其中 8 F，另有 F20-005 直接命中修改行。保守抽取 W23-106 与 F20-027 手动刷新相关的 6 W。W23-014、015、016、369 由问题点名，只给后两项追加结果。区分同一绑定下的旧摘要与可操作槽位，普通受限 Python 目录不会主动提供旧槽位。上游使用受控投影。[008](../../acceptance/008/terminal-review.md) 与 [009](../../acceptance/009/terminal-review.md) 的 D 组 Firefox 迟到帧继续与页面实际收到的消息分列。
- I075 保留原脚本五秒等错失败。H073 现行十五秒，另核超时、补读与恢复，首屏目标另计。双端 W18 七项不由此推断旧索引或重复乱序已覆盖。
- I076 保留[四个按需入口](../009/README.md)。上游 Python 预演首次 25/30，其中终端菜单 6/6、资源 17/18、模型状态 2/6。Chromium 触摸过期缺具体断言，六项重跑通过仍保留首败，模型四项未决。[009 独立换代复验](../../acceptance/009/pane-epoch.md) 的工程首轮 364/365 和单项 9/9 另列。
- I077 按 A 的 10 组扫描与 8 个控制标志、B 的 13 组与 9 个标志分别核验，INT-020 另保留共同驱动在 A 的对照。I078 上游三核各报 3 文件共 104 行断言，关联 24 W。[既有静态定位](../009/history-followup.md)取挂载用例内 16 W，两者交集 6 W 见摘要 `scope.historyIntersection`。控件同文件的 49 W 未据此扩入，挂载成功也不推断预览已读取。

## 离线重算

从具备[固定提交](upload-delta.json)的联调仓库根运行。`output` 必须是新目录。表内竖线分隔多个值，破折号表示无对应值。结果行、问题号及台账行分别定位前端 `docs/progress/frontend-fe13-results.jsonl`、`frontend-fe13-issues.jsonl` 和 `frontend.jsonl`。行号从 1 开始。

```bash
umask 077
space=$(mktemp -d)
python3 -EsB -W error -m unittest discover -s integration -p 'test_upload_delta*.py'
python3 -EsB -W error integration/upload_delta.py "$space/output"
for file in "$space/output"/upload-delta*; do
    cmp "$file" "docs/comparison/010/$(basename "$file")" || exit 1
done
```
