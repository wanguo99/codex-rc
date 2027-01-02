# 007 · 两条开发分支交接核查

**暂缓收录。** 按[联调 10](../../progress/frontend-fe13-integration.md#final-review)，当前有明确的数据丢失和功能差距，也缺少同一候选的全量验收。以下核对截至[联调归档 `fcea7bbd`](https://github.com/wanguo99/codex-rc/blob/fcea7bbda05d4f696e43676c5b2892b140a795f0/docs/acceptance/007/README.md#L5-L16)。该截面已有[四方来源](../../../integration/batches/007.json)、[冻结记录](freeze.json)和[前端工具自检](frontend-checks.json) 12 个模块 111 项。后续产品结果单查[本批报告](README.md)，历史和上游通过数不并入 007。

## 开发分支交付了什么

| 固定提交 | 上游证据与适用范围 |
| --- | --- |
| 后端 `cae2643a52434faa51f41bb3566dc2fc7e86dab3` | [BASE-08 交接](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend-handoff.md#L5-L13)完成开发基线升级 8/8。受测提交为 `c8e2930646b3843bef6442ae21f1761d38f58888`，与 006 相同。最后只改五份文档。上游 A、C 均用原版 Web，C 普通构建摘要为 `a15dcc9f2927…`。[235 组首轮通过](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend-baseline.md#L1454-L1460)，双端覆盖 114 个 HTTP 操作，仍有 48 项状态码集合不同。H029、H054 即使集合相同，特定输入结果仍不同。P0～P6 在这里指开发阶段。 |
| 前端 `b302558d2a668e7209625077e6f33e460dc6140b` | [FE13.14f](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend.md#L3-L17)仍在独立验收。末次提交只动验收脚本，`rust-frontend/src` 与 `ae513184` 同树。[待办专项](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13-acceptance.md#L502-L517)在主线 Python 下的 A、B 各 30/30。按[专项账本](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13-results.jsonl#L1-L985)复算，985 条中 604 条来自模拟接口，A、B 组分别有 120、261 条。直接观察涉及 634 个生效 W。另有 [W24-788 两条间接观察](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13-results.jsonl#L706-L736)，均未查两套菜单数组。 |

按[清单口径](../../progress/frontend-fe13-integration.md#coverage)取最后一次更新，无更新取初始状态。[前端交互账本](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend.jsonl)的 7,152 个生效 W 有 4,150 项通过、3,002 项部分验证，另有 6 个替换号。[后端 942 项队列](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend-baseline.md#L1502-L1516)有 937 项已实现，886 项沿用旧证据。F01-010、F01-049、F01-050、F01-051 与 F05-033 仍部分实现。两套分母及历史证据不能代表 D 的独立通过率。

## 责任与复验清单

[首批问题](../../issues/initial.tsv)及[后续登记](https://github.com/wanguo99/codex-rc/blob/fcea7bbda05d4f696e43676c5b2892b140a795f0/docs/issues/README.md#L143-L171)共标记 **1 个 P0、15 个 P1**。以下按首要复核方分列，保留偶发失败和产品定义分歧。

| 复核方 | 编号与验收条件 |
| --- | --- |
| 主线原版 | **P0 [INT-006](../../issues/INT-006.md)**。保存等待期间的新输入在成功及冲突核对后丢失。[006 C 为 0/6、D 为 6/6](../006/browser.md#L37-L44)。修复后 A/C 须核对双端重开内容和写入次数。P1 INT-001、002、004、005、034、[047](../001/dismissal.md)分别补计划等待、同键重现、未接入预览、跨目标回执、澄清状态和正常退场后再入。 |
| 前端与联调 | P1 INT-008、009、[044](../006/goal-reentry.md)。B/D 复验上传中移除草稿、双端改题和目标编辑恢复。另按上游 [FE13-I047 原版 P0](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13-acceptance.md#L181-L183)核对失权时撤下旧内容，须区分[仅失去启动条件](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13-acceptance.md#L529-L530)和整体撤权。该编号与 INT-047 无关。 |
| 后端与联调 | P1 INT-013、[016](../006/restore-triggers.md)、018、[024、025](../../issues/INT-024-025.md)、037。C/D 复验启动即停服、离线导入后登录与订阅恢复、可信审计、目录与执行页回环、临时账号首次确认。恢复策略和身份接替交主线裁定。 |

## 收录前还缺的独立证据

- 按[前端交付要求](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/docs/progress/frontend-fe13.md#L218-L243)和[联调整改规则](../../progress/frontend-fe13-integration.md#issue-loop)取得责任分支修复提交、产物摘要、原失败及相邻场景复验。同批 A/B/C/D 核对 1,442 F、生效 W、替换后继、HTTP、两条 WebSocket 通道和 18 个不适用项。D 须独立满足全部适用条件，工程质量、性能和[原版正式包隔离](../001/original-package.md)另验。全部满足后仍须另行授权收录。
- 上游[私有升级回退 26/26](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend-baseline.md#L1486-L1491)采用隔离进程控制夹具。按[联调 09](../../progress/frontend-fe13-integration.md#migration)仍需核验本批支持矩阵、授权、未决回执、整套回退及关键双端读写。[可信审计退出 2](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend-baseline.md#L1471-L1482)，[许可复核、Windows 与 Apple Silicon 实机证据不足](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend-baseline.md#L1493-L1500)。24 小时基准和 72 小时长稳按计划暂缓，不以交叉编译或短测冲抵。
