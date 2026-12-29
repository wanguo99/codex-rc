# 001 · 工作计划与目标的历史条件对照

[批次](../../../../../integration/batches/001.json) · [复算工具](../../../../../integration/goal_conditions.py) · [历史归档复查](../README.md) · [四组差异](../../../../issues/README.md)

**198 是每组可查的历史输入数，不能当作失败数。** 本表只使用 `339b9676` 已提交的 001 浏览器记录和固定 Git 对象。尚未接入历史重放结果，未推断 C、D 的实际停点。按此快照，9 种条件有同场景的新入口，24 种还需要独立正验。旧脚本在能力缺失时也能通过，当前正验通过也不改写历史结果。

| 对照口径 | A 原版 Web + Python | B 新版 Web + Python | C 原版 Web + Rust | D 新版 Web + Rust |
| --- | ---: | ---: | ---: | ---: |
| 同场景、同内核、同视图的新入口通过 | 16 | 18 | 16 | 18 |
| 同条件未通过，均为 `goal-usage` | 2 | 0 | 2 | 0 |
| 有同场景，缺该内核或视图记录 | 36 | 36 | 36 | 36 |
| 未找到同场景，部分有相邻记录 | 144 | 144 | 144 | 144 |

## 如何按任务名核对

1. 在 [profiles.tsv](profiles.tsv) 查历史任务名。固定前端 `05ab68e4` 的 `docs/progress/frontend-fe10-*.jsonl` 按 [source](../../../../../integration/archive_triage.py) 原顺序处理，取同名任务最后一版。从 2,283 个 Rust 输入中选取检查记录含 `FE8.H088.plan` 或 `FE8.H088.goal` 的任务。共 28 个脚本、33 种参数组合，每种有桌面和触摸、Chromium、Firefox、WebKit 六个配置。历史 W 只取当时的标签，空值不补猜。
2. 以“条件”查 [conditions.tsv](conditions.tsv)。脚本均相对 `05ab68e4:scripts/frontend_acceptance/`。前一标签、等待位置、旧断言、原生验证和需要另验的行为分别列出。“预置方案入口”指夹具准备或继承方案的代码，能否展示仍须看实际响应及页面。正验示例仅作代码定位。
3. 按引用的物理行号查 [controls.tsv](controls.tsv)，再看 `339b9676:docs/acceptance/001/` 对应 JSONL 行。23 个场景、62 个场景与设备组合、256 行证据，保留同一配置的附加细分检查。`未通过/标签/行号` 中的数字是脚本报错行，JSONL 记录号在文件名后。表内“通过时至少包含”是成功记录必须有的识别标签，不能据此把失败前的标签登记为已完成。
4. 同场景要求沿用目标夹具和有效参数、检查所需业务结果。新入口会更换能力开关或按钮，比较时另核入口差异。相邻证据只在内核与视图都相同时关联，禁止跨视图、跨组或借用相邻项填补同场景。`goal-mode` 验证模式，`limits` 验证阶段清单长度，均不能证明目标创建资格。

## 旧脚本到底在等什么

| 旧前提 | 组合 × 6 | 判读依据 |
| --- | ---: | --- |
| 目标能力不可用 | 20 × 6 | `task_fixture_pair.mjs:103–118` 先取 plan，再以“创建或执行”取 goal。第 108 行等待不可用提示，随后要求外层 `goal === null`、无创建或编辑入口、无写入。 |
| 没有方案 | 3 × 6 | `goal_draft_pair.mjs:7–15`、`goal_plan_pair.mjs:12–22`、`proposal_pending_pair.mjs:12–20` 读取 plan 后等“还没有方案”。三者夹具都提供方案，旧分支提前返回。 |
| H071 配置占位 | 9 × 6 | 等“重试读取设置”或重试按钮，继而检查 `x-rc-stub` 和受限操作。`plan_settings_pair.mjs:49,63–83` 还要求首读成功、只读、`unsupported`，前一标签为 `FE8.H071.lazy`。其他八种前一标签为 `FE8.H088.plan`。 |
| 额度与多分区的综合条件 | 1 × 6 | `planning_pair.mjs:296–303,318–330` 先要求成功返回空额度占位，后面 `99–119,257–262` 还要求详情中缺少三个字段、六项为空且收阶段通知后仍无清单。先检查是否走到 plan。 |

**这 33 种旧条件都没有要求 H088 返回某个 4xx。** `task_fixture_pair.mjs:83–101` 校验 GET 成功、非占位、内外会话号、目标和连接代次，`planning_pair.mjs:99–109` 另有同类检查。`registry_fixture.mjs:32–36,110–118` 先写标签再执行断言，只保存匹配到的报错行号。故第 35 行断言失败须复核整组条件。异步超时可能沿用最近成功标签，不能按标签反推请求失败。

- `FE8.H088.goal` 加超时第 108 行，只在调用共用 `goals()` 的 20 种条件中提示旧等待。Rust `dc3b2d55:rust/src/catalog/details.rs:44–59,81–93` 按分区填充结果。`goal.rs:246–262` 允许外层能力对象存在而内层目标为空，也可能因状态变化或原生读取错误无法提供能力。仅看 plan 响应的空目标字段无效。
- 原版 `315a1e8b:frontend/src/adapters/apiV2.ts:367` 和新版 `05ab68e4:rust-frontend/src/adapters/v2/tasks.ts:31` 都用外层对象判断 `hasGoals`。原版 `frontend/src/workspace/TaskGoal.vue:150–151`、新版 `rust-frontend/src/features/tasks/TaskGoal.vue:117–118` 在缺能力时显示旧等待文案。已有能力、尚无目标时应进一步查创建入口。
- `FE8.H088.plan` 加超时第 73、86、87、105 行，对共用 `goals()` 只能定位到点击或等待目标响应附近。该脚本固定找“创建或执行”。原版 `TaskPlan.vue:80–104`、`PlanActions.vue:172` 与新版 `TaskPlan.vue:66–90`、`PlanActions.vue:76` 在方案有效、未截断、修订一致、未被采纳且非整理中时改用“创建目标”。另有锁定、未接入或响应未到等可能。先核按钮、是否真的发出目标 GET，再查服务。
- 20 种共用入口中有 7 种预置方案，涉及 `goal_limits` 的 proposal 与 permission、`goal_proposal`、`goal_reentry`、`goal_return_guard` 的 early 与 synced、`goal_switch`。共 42 个配置优先核入口。另三种等待空方案时，原版 `TaskPlan.vue:204–205` 和新版 `TaskPlan.vue:190–191` 要求无清单、无方案、无已采纳方案且非整理中。
- 另见 `goal_uncertain_pair.mjs:5–6,18–35` 的派发前 422 参数校验、`goal_usage_pair.mjs:23–35,79–99` 受控交付的 403、`goal_quiet_pair.mjs:6,14–19,44–51` 受控缺字段和 429、503、403，以及 `plan_settings_pair.mjs:51–63,85–96` 的 503 重试。它们各有前置条件，不能解释所有旧输入。

## 可复用的正验与边界

`task_fixture_pair.mjs:235–242` 对明确的 FE11 入口另开完整检查，`fe11_goal_pair.py:15–39` 与 `fe11_goal_pair.mjs:1–18` 选择相同夹具并要求原生目标验证。直接执行旧脚本时，`task_fixture_pair.py:68–80` 对 Rust 的历史条件反而要求没有原生目标读取。比较前需确认入口和服务侧实际检查一致。

| 同场景的新入口 | controls.tsv 行 | 已核到的边界 |
| --- | --- | --- |
| `goal-adopt-paused` | 6–7 | `task_fixture_pair.py:124` 默认取首项，`goal_plan_pair.py:7` 是 paused。`goal_plan_pair.mjs:12–25,50–67,143–146` 改从“查看计划”进入并验证按方案创建暂停目标。第 4–5、8–9 行的 default、start 仅相邻。 |
| `goal-attachment` | 10–11 | 默认 file。第 24–25 行 unbound 另核未绑定文件，不能代替保存与恢复。 |
| `goal-launch`、`goal-lifecycle`、`goal-quiet`、`goal-receipt`、`goal-switch` | 12–15、18–23 | 分别核启动、生命周期、静默恢复、分项回执、退出 Plan 后的目标冲突。生命周期首读还由浏览器去掉双选标志。switch 没有模拟卸载后目录同步先后。 |
| `goal-usage` | 26–27 | [INT-028](../../../../issues/README.md) 的 A、C 首轮在 W19-700 停下，桌面细分 `goal-clauses.jsonl:2,10` 证明读回和用量 57 已显示，旧错误仍在。B、D 另核操作错误保留与手动刷新。触摸仅记录原检查。 |
| `tool-workspace` | 62–63 | `fe11_tool_pair.py:7–12` 要求原生配置检查，`plan_settings_pair.py:55–63,82–85` 区分旧零读取和完整写入读回。`rust/src/catalog/plan_tool.rs:193–204` 按真实读取决定可写性。第 60–61 行连接管理入口另计。 |

### 区分计划更新、方案澄清与工具配置

- `fe13_plan_pair.py:80–91` 把 `stages`、`limits`、`report`、`timeout` 分开。`fe11_report_pair.mjs:103–119,172–216` 在 Plan 模式发送生成或更新方案请求，退出后发送更新计划请求，再读 H088。这里核对 H096 消息、回执和阶段更新，不能据此声称 RC 直接调用了 `update_plan`。
- 第 28–33、42–47 行的清单长度和阶段检查四组通过。第 36–41、54–59 行的 report 与 timeout 在 A 各六个配置均停于等待提示，第 172 行的上一标签是 `W19-349.report`，B、C、D 通过，见 INT-001。第 50–53 行区分提前结束的方案澄清与追加。C 桌面首次停在登录，第 12 行 `goal-clauses.jsonl` 才定位等待未解除。另见 INT-034。
- 第 34–35 行 `preflight` 只验证 H099。`fe11_preflight_pair.mjs:6–16`、`plan_release_pair.mjs:120,171–172` 在确认前取消，不覆盖 H100、卸载后恢复、结果未知时按原操作核对或目标替换。`plan_return_pair.py:55–61` 要求核对查找次数、重新接入和原生调用。

## 优先补查

1. **管理权仍在。** `goal_limits_pair.py:25–29` 区分无方案手动创建与预置方案。`goal_limits_pair.mjs:10–20,140–199` 在旧 Rust 入口直接返回，原生验证 `goal_limits_pair.py:97–103` 同时清空事件序列并要求零次目标读取。复验保留原事件与一次目标读取。manual 在待交互或普通模式缺修订时只能选暂停创建。proposal 遇待交互、忙碌、模式未知、缺修订或方案变化须分别核对草稿保留、两种创建均禁用、无写入及条件恢复。
2. **整台目标撤权。** `goal_limits_pair.mjs:97–138` 把浏览器所见目标改为不可管理，旧检查仍等保留预览的提示。先核 [W19-022](../../../../product-inventory/interactions/W19.md#w19-022) 管理上下文是否已失效，再核 [W19-274](../../../../product-inventory/interactions/W19-03.md#w19-274) 的开工资格。新版 `rust-frontend/tests/fe13/access-boundaries.test.mjs:232–277` 对撤权或离线要求撤下编辑器、切换或恢复后不带回草稿、无写入。仅丢失开工资格才保留并禁用。该文件是预期依据，未计入四组实测。仅旧文案超时不能证明编辑器已撤下。
3. **已有目标的提交前复核。** `goal_preflight_pair.py:8–42` 的原生序列和三次读取、`goal_preflight_pair.mjs:14–15,66–122` 的 W19-256、575、576 要一起核。覆盖恢复时切入 Plan、重拟时变忙、确认期间目标变更。记录禁止派发、保留输入和取消后读取新目标。H099 和 `goal-switch` 都不可替代。
4. **其余缺口。** 沿 [条件表](conditions.tsv) 中同场景为空的项，逐一核对业务断言与原生次数。重点保留重接目录早晚、结果未知与重查、手动替换、H100 卸载恢复等差异。已有同场景的九项还缺 Firefox 与 WebKit 的桌面、触摸对照。

## 复算

在联调仓库根目录使用现有隔离 Python 环境。检查模式只读，生成时要求新目录。

```bash
python3 -EsB -m unittest discover -s integration -p 'test_goal_conditions.py'
python3 -EsB integration/goal_conditions.py docs/comparison/001/triage/goals --check
```

两份正式归档均完成后可在私有目录追加逐次对照。下列输入应为 [归档复查](../README.md) 所用的完整去敏目录，各含 `summary.json` 与 `jobs.jsonl`。

```bash
python3 -EsB integration/goal_conditions.py "$space/goal-review" \
  --c "$space/initial-C" --d "$space/initial-D"
```

工具核对批次、构建身份、汇总摘要、完整性、工作程序和历史任务全集，拒绝单组或部分归档。额外的 `archive.tsv` 每组 198 行按 `profiles.tsv` 对齐，各次记录首数字指向相应组 `jobs.jsonl` 物理行号。初次与最后判断并列，中间尝试保留。只有任务分支、前一标签、超时类型、行号同时吻合才列为候选旧等待。缺失报告、执行异常、旧断言命中或重放吻合均不构成产品通过。
