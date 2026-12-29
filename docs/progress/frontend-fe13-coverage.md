# FE13 全量定位与运行证据

2026-12-29 · [前端计划](frontend-fe13.md#features) · [源码、构建和隔离方式](frontend-fe13-baseline.md) · [前端进度](frontend.md)

## FE13.4 冻结范围

| 证据 | 固定输入 | 复核方式 |
| --- | --- | --- |
| 产品定义、原版 Web、Python、API、事件 | `9b68fa976d734ff71ae3ac42d74d9a41b14510c9` | 校验清单目录摘要、契约及操作归属，候选逐树比较 |
| 重构 Web | `2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659` | 与 `013b64c14359afa1ff67cc3f2345e66a95a7ade4` 的 `frontend` 树相同，展示路径从 `rust-frontend` 起 |
| 历史台账和报告 | `013b64c14359afa1ff67cc3f2345e66a95a7ade4` | 逐条核对 FE11.10 和 FE12.6 的编号、提交、状态、功能归属和具体证据 |
| Rust 交接 | `925c568ce54df50bdf6b407a993cb876096635ff` | 只读取已提交对象，分开统计排期与历史不适用项。无 C/D 运行结论 |

[冻结索引](frontend-fe13-features.jsonl) SHA-256 为 `8f90dd2ebfc28a45062ed4328b54b0393c85aa9a656e4e137c9ac04338fae537`。8,600 行分别为 1,442 个 F、7,152 个生效 W 和 6 个已替换 W。核对了 8,388 个双向生效关联。一个 W 只计入一个主责阶段。W09-113 归 FE13.11，W24-098 归 FE13.8，W22-129～134 归 FE13.10。后继编号沿用 W19 前缀，346 → 772/773/774，521 → 517/785，523 → 522，525 → 524，528 → 527，530 → 529。

| 主责阶段 | 生效 W | 原记录通过 | 原记录部分 | 原记录差距 |
| --- | ---: | ---: | ---: | ---: |
| FE13.5 | 790 | 629 | 154 | 7 |
| FE13.6 | 1,920 | 1,300 | 618 | 2 |
| FE13.7 | 1,128 | 679 | 449 | 0 |
| FE13.8 | 486 | 176 | 310 | 0 |
| FE13.9 | 1,568 | 791 | 777 | 0 |
| FE13.10 | 830 | 547 | 283 | 0 |
| FE13.11 | 430 | 322 | 108 | 0 |
| 总计 | 7,152 | 4,444 | 2,699 | 9 |

- `origin`、`originService`、`rustCandidates`、`rustReviewed` 分列原版 Web、服务或工具、新版文本匹配和人工复核位置。所有生效 W 都能定位两套 Web，整项依赖人工补充的有 86 条，另外 15 条细化具体分支。`d2502aa1` 逐项比对 21,890 条新版源码引用，21,486 条文件相同，404 条按未改动行重新定位，涉及 355 个 F/W。行号对齐仍需检查入口可达、权限、异常与最终效果。
- 500 个没有直接生效 W 的 F 逐项列 `independent` 的责任、验收入口和边界。其中 166 个有独立前端历史复核，另统计 40 个原始 checks 为空。F24-110 按本轮安排不做长稳。原版 1,625 条测试引用中 1,456 不变、154 移动、13 内容改变、2 条旧空计划规则被替代。定位不增加测试通过数。
- 140 个操作中 HTTP 114、工作台事件 10、终端消息 14、静态入口 2。生效 W 对应 `transport`、`requires`、`examples` 分别有 6,081、10,823、4 条引用。前置调用和示例不能用来判定主行为。`history.repairs` 追踪 55 个有编号归属的历史整改，区分测试修正及产品变更。
- 814 个 W 引用了 520 条去重的动作驱动检查。驱动只触发输入，不足以判定预期结果。`history.mock`、`related`、`review`、`paired`、`pairedLimits`、`pairedSubset`、`pairedGap` 可并存。历史总数不能作为任何 FE13 候选的通过数。

## 单列问题与服务边界

| Rust 提交 | 已实现 | 部分 | 未实现 | 占位 | 待完善 F | 其中有生效 W 的 F | 关联去重 W |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `6b5b15e3` | 829 | 21 | 79 | 13 | 113 | 16 | 113 |
| `881b6415` | 843 | 14 | 72 | 13 | 99 | 14 | 90 |
| `925c568c` | 881 | 9 | 48 | 4 | 61 | 5 | 18 |

按原有 940 项排期和 F21-140/141 统计。冻结时 56 个待完善 F 没有生效 W，其他 5 个分别为 F24-013（W24-629/630）、014（612/626）、015（613/627）、020（688～693）、021（W22-129～134）。关联仅说明联调范围，尚无当前失败或成功的判定。

1. `F02-016/W03-174` 旧 Rust 初始台账以只有随机口令为由标记不适用。`925c568c` 有手动初始化和可信入口检查，原版 U0962 位于 `tests/test_web_accounts.py:1208-1294`，历史 Web 证据仅有模拟。按 P0 复核管理员首次登录、强制改密、失败恢复和监听边界。其余 17 个历史不适用项见[逐项复核说明](../../scripts/frontend_acceptance/fe13_mapping_review.py)。不自动排除。
2. [原 D 组九条差距](frontend-fe12-rust-final.md)分别为 W11-044、W14-049 与 W19-105/108/349/350/356/358/778。`followUp` 保留责任方、复现输入及失败记录。B 组后续通过也不能关闭原 D 组差距。
3. W19-491/495/499/503 中 Shift 键移动和调整尺寸存在定义冲突，W19-700 的错误提示也需单独核对。W01-028/029 明定标记可读但写失败时允许第三次加载，持续失败可能重复重载。保留主线要求并提交产品复核，未修改清单。另保留 [FE12 的 14 条待补场景](frontend-fe12-remaining.tsv)。

## 重放与追加

在包含上表和清单引用的 Git 对象、Python 测试环境齐备的前端仓库运行。工具不会读取开发服务或自动拉取分支。

```bash
tool=scripts/frontend_acceptance/fe13_mapping.py
runs=docs/progress/frontend-fe13-results.jsonl
.venv/bin/python -B "$tool" --check --candidate "$(git rev-parse HEAD)" --results "$runs"
.venv/bin/python -B "$tool" --id F02-016 --id W03-174 --id H022
.venv/bin/python -B "$tool" --id W18-284 --candidate "$(git rev-parse HEAD)" --results "$runs"
.venv/bin/python -B "$tool" --rust-commit 881b641535ea74a2ae56984523a57f6215a8bd6a
.venv/bin/python -B scripts/frontend_acceptance/fe13_progress.py
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -W error -m unittest discover -b \
  -s scripts/frontend_acceptance -p 'test_fe13_*.py'
```

- `--check` 逐字节重建冻结索引。`--check-checkout` 仅检查迁移起点的原位置，产品变动后使用 `--candidate`。变更范围中任一行失配、删除或人工复核片段不再唯一，均须再次复核。主线树改变也会阻止沿用旧定位。
- [问题记录](frontend-fe13-issues.jsonl)保留复现、代码、严重度、范围、修复和限制。[实测记录](frontend-fe13-results.jsonl)按 F/W、前端提交、后端提交、A/B/C/D、模拟环境分开。`direct` 记录结果，`indirect` 仅关联，`trigger` 仅触发。一个 W 可多次出现，按组合和版本统计观察条数，禁止相加为全量通过数。
- 只有显式选定的 `publish` 行才会经 `fe13_progress.py --append` 追加到[前端逐号账本](frontend.jsonl)。工具拒绝改写历史、跨组覆盖、重复阶段和替换号。首批 `FE13.7.P0` 追加 9 条三核模拟观察，W18-284 直接验证通过，其他八条保留单题、遮挡或按键排列等边界，详见[按键实测](frontend-fe13-baseline.md#前置-p0-整改)。单项复验范围可以比历史窄。
