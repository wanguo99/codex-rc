# 007 · 后端 BASE-08 交接后的同批四组复核

[四方固定对象](../../../integration/batches/007.json) · [来源与目录树](versions.json) · [冻结记录](freeze.json) · [前端验收脚本自检](frontend-checks.json)

本批用于复核当前四组的配合，并保留前六批首轮结果。已知数据丢失和功能差距未关闭，不具备收录条件。这里只能用本批本组实际运行的证据判定结果。

| 来源 | 固定提交 | 与 006 的关系 |
| --- | --- | --- |
| main | `315a1e8b` | 正式目录、构建工具和契约不变 |
| feature/rust-rc-frontend | `b302558d` | 新版 Web 与验收脚本不变 |
| feature/rust-rc-backend | `cae2643a` | 只改交接文档，代码与测试目录不变 |
| feature/rust-rc-integration | `cae67a44` | 联调工具和记录有更新 |

核对 `git diff --name-only c8e29306 cae2643a` 只有后端基线、交接、进度和两份说明共五个 Markdown 文件。两端提交的 `rust/` 树同为 `ef372d8eca`，`scripts/` 同为 `2423c0f8a4`，`tests/` 同为 `f0a96c8d1b`。06 到 07 之间没有后端产品修复，不能凭版本变化关闭任何问题。

本批从四个已推送对象重新装配独立目录。对前端固定对象在无网络的独立环境运行 `test_fe13*.py`，111 项通过。此项只验证验收工具。浏览器、服务、构建和产品断言各自报告。

[开发分支交接核查](upstream.md)按 `fcea7bbd` 审核前后端分支交付的版本、覆盖与限制。此后又确认 [INT-048](../../issues/INT-048.md)，复核时应加入重接后目录回执迟到的目标草稿。
