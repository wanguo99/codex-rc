# RC 独立联调记录

[联调 01～10 方案](frontend-fe13-integration.md) · [版本与重放](../../integration/README.md) · [阶段记录](integration.jsonl)

## 001 · 固定版本与来源

2026-12-30，联调 01。主线已单向合入联调，联调 `a14b173f` 比主线只多本计划与索引入口。以此提交提供构建框架和原计划。首批[固定清单](../../integration/batches/001.json)、[来源、依赖与契约](../acceptance/001/versions.json)和[装配摘要](../acceptance/001/freeze.json)按批次保留。记录提交在来源提交之后。

| 角色 | 远端提交 | 来源 → 试验目录 | 子树 | 文件数 |
| --- | --- | --- | --- | ---: |
| 原版 Web | main `315a1e8b` | frontend → frontend | `bfec755c` | 333 |
| Python | main `315a1e8b` | backend → backend | `9d6cf600` | 109 |
| 新版 Web | 前端 `05ab68e4` | rust-frontend → rust-frontend | `2d21dd5b` | 720 |
| Rust | 后端 `dc3b2d55` | rust → rust-backend | `ba1a43f5` | 248 |

两次独立装配逐项核对 1,410 个文件及执行位，除批次号和时间外版本描述完全相同。框架为 Devtool 0.35.14，摘要验证通过。主线清单树 `fb2be9e6`。后端为旧构建布局，仅在隔离夹具中保留对应历史任务输入。后端同步新基线后须复查目录、C 配置和质量测试。

前端从 `191ba73e` 到 `05ab68e4` 仅修改勿扰回读测试 `catalog_mutes_pair.mjs`。变更工具给出 B/D 复测范围。联调工具 7 项测试通过，覆盖清单、来源歧义、重复写入、取样期间引用变化、历史改写、目录边界和增量选择。此处结论限于来源，不计业务通过。
