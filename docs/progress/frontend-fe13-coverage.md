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

只查逐号结果与已交付的脱敏证据时，优先使用[仅依赖前端仓库的查询入口](#fe13-lookup)。复算本节的历史映射另需上表和清单引用的独立历史对象及 Python 测试环境。工具不会读取开发服务或自动拉取分支。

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

## FE13.5 工作计划、目标与子智能体

`3ca39c78b3306e246d8474fa9c33d13e75541404` 修复回执和返回位置。`3816d21773f0d0dcb6ef171bd62b46e8bb80c8e4` 增加[正向清单入口](../../scripts/frontend_acceptance/fe13_plan_pair.py)，两者产品树相同。`99fd38f2` 人工复核 W19-349/350/356/358/778 的落点。候选索引 21,241 条文件不变，644 条行对齐，5 条按代码语义复核，未定位 0。

### 先复现再整改

| 问题 | 输入、复现结果和修复 | 复验 |
| --- | --- | --- |
| FE13-I002 · P1 | [旧详情和异步回执](../../rust-frontend/tests/fe13/plan-receipts.test.mjs)在 `013b64c1` 原树 9 题 7 败。发送前读取失败、重连、活动号暂缺、迟到旧轮及超时均可导致错误确认或再次等待。现在记录消息发出前控制与面板已知的上报号，轮次和结果独立。 | 暂时失败在可见且有权时补读一次，撤权停止。计划修订、提案修订和报告号分开核对。 |
| FE13-I003 · P2 | 手机上从历史组下方进入短子对话再返回，原 `scrollTop` 从 1077 回到 0。[子项返回](../../rust-frontend/src/features/tasks/AgentDetails.vue)只在同组仍存在时恢复选中项和位置。 | 回到原行，列表无额外读取。刷新后同项成为活跃子任务，只有一处展示。 |
| FE13-I004 · P1 · 原版 | A 在运行轮追加核对后显示“本轮已结束”并解除等待。H096 后第一个控制快照和再读 H088 都是同一活动轮次 `synthetic-2`，上报号未变。 | A 的严格和超时场景在两个视口各失败，提前结束反例均复现。B 的同组正向断言通过。原版保留交主线。 |

新版单独构建后执行 `quality:types`、`format:check`、`quality:architecture`、`build` 和 `quality:budget`。领域 64、任务 68、任务复审 28 均通过。三核[回执](../../rust-frontend/tests/fe13/plan-receipts.test.mjs)、[清单](../../rust-frontend/tests/fe13/plan-checklist.test.mjs)、[视图](../../rust-frontend/tests/fe13/plan-views.test.mjs)、[目标](../../rust-frontend/tests/fe13/plan-goals.test.mjs)和[超时](../../rust-frontend/tests/fe13/plan-timeout.test.mjs)各 16/16，真实计时从单击到重读分别为 60,076 / 60,140 / 60,136 ms。另有加速时钟的旧错误分支，单独核对。模拟目标正文 30,000 / 30,001、附件、两种创建模式、暂停、恢复、清除及取消共 6 笔明确 PATCH，操作号不重复。

### 真实 Python 对照

前端验收副本固定 `3816d217`，服务树 `9b68fa97`。A 与 B 的原件摘要分别为 `d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2`、`5b809b72253f71d4976bf9b3f521100b134659dda7368468fc5c7248e681b760`。回环 HTTPS/WSS、临时数据库、独立合成 SSH 和原生事件夹具。仅隔离进程发生重启。

| 场景 | A 原版 | B 新版 |
| --- | --- | --- |
| [15 次上报](../../scripts/frontend_acceptance/fe13_limits_pair.mjs) · 三核各 1360×840、390×844 | 6/6，每次 32 个检查 | 6/6，每次 32 个检查 |
| [计划换轮](../../scripts/frontend_acceptance/fe11_plan_pair.mjs) · Chromium 双视口 | 2/2，各 13 个观察 | 2/2，各 13 个观察 |
| [严格上报、重新生成及超时](../../scripts/frontend_acceptance/fe11_report_pair.mjs) · Chromium 双视口 | 0/4，另有提前结束反例 2/2 | 4/4，严格各 8、超时各 9 个观察 |
| [重连与服务重启](../../scripts/frontend_acceptance/fe11_retention_pair.mjs) · Chromium 双视口 | 2/2，各 8 个观察 | 2/2，各 8 个观察 |

15 次全部由原生上报触发 H088，无手动刷新。覆盖 100/101/499/500/501 项、单项 4,096/4,097 个 Unicode 字符、总量 200,000/200,001、空表、空白、无效状态、非对象、恢复和同内容重报。核对每行及顺序、错误、原进度、确认时间、修订和各次独立编号。重连和重启后新设备读取未加载会话，上次清单仍保留确认时间及进度 1/2，无本轮高亮、恢复动作或写入口。观察数量不转换为 W 数。旧 Rust 反例入口保留，需要独立联调会话在当前候选核验。

```bash
tool=scripts/frontend_acceptance/fe13_lab.py
rev=3816d21773f0d0dcb6ef171bd62b46e8bb80c8e4
for web in origin rust; do
  lab=".local/fe13-plan-$web"
  .venv/bin/python -B "$tool" --lab "$lab" prepare --frontend "$web" --commit "$rev"
  for browser in chromium firefox webkit; do
    PLAYWRIGHT_BROWSER="$browser" .venv/bin/python -B "$tool" --lab "$lab" plans --case limits
    PLAYWRIGHT_BROWSER="$browser" .venv/bin/python -B "$tool" --lab "$lab" plans --case limits --narrow
  done
  .venv/bin/python -B "$tool" --lab "$lab" services --engine chromium --retention --suite retention
  # A 的提前结束会使以下严格检查退出非零。保留失败，分别执行 A 和 B。
  .venv/bin/python -B "$tool" --lab "$lab" services --engine chromium --suite plan --suite report
done
```

独立联调快照按相同的单组装配路径运行 `scripts/frontend_acceptance/fe13_plan_pair.py --case stages`、`--case report`、`--case timeout`、`--case limits`。C/D 仅在联调会话附加已经核对来源的 `--rust-binary`。本分支隔离副本只执行 A/B。`fef1c5b30a72c48c1f9bdd9f977fe927942c9746` 后端交接另行只读复算为 897 已实现、7 部分、35 未实现、3 占位。剩余 45 个中 3 个关联 6 条 W。未合并进旧冻结索引。

### 并行提前处理的 P0

`4e36fed9b271deb487773590adf39e662cb69abe` 的产品树包含以下两项修复，三核测试均在此组合上复核。另需在后续完整候选重跑。

- FE13-I005 · W18-358 · `4a514ba9`。[缩放与选项](../../rust-frontend/tests/fe13/layout-keyboard.test.mjs)实测 844×390 的 Chromium 恢复缩放和迟到事件两条路径原先均在 8 秒超时，第一次空格已经提交选项 11。修复让视口变化保留用户主动滚离的选项。Chromium 两题、Firefox 和 WebKit 各一题，首按只揭示、零发送，次按一笔、有对应回执，监听已释放。与七条组字专项合跑分别为 9/9、8/8、8/8。原 Chromium `test:accessibility` 通过，保留 axe 未判项的人工检查。
- FE13-I006 · W23-005/014/016 · `4e36fed9`。[同代次撤权](../../rust-frontend/tests/fe13/access-terminal.test.mjs)最初 Firefox 在等待额外会话改名时超时。改为核对在线目标、配置、原会话订阅、握手关闭和加载壳消失，同号另一目标保留。保留原等待时限。三核各 9/9，原 Chromium 终端 19/19。仅合成通道，未接入实际用户终端。

### 目标复查定义差异

另起 Chromium 的目标全组，W19-700 的场景先读到真实目标，再把第一次复查改为受控 403，后续请求由 Python 处理。[新版复查断言](../../scripts/frontend_acceptance/goal_usage_pair.mjs)在 A 两种视口都失败，B 两种视口均通过。新设计在复查成功后清除读取错误，旧清单要求保留上次错误。属定义冲突，未将 A 归为缺陷或把 B 记为符合旧行为。另见[历史记录](frontend-fe11-coverage.md)。目标全组的其余结果归入补充验收。

## FE13.6 会话、读取和附件

2026-12-29 · `9515c24a59822de27bdc8f0d549fbcd66fd72522`，补充时间测试 `b8b590b0a5f35772098eb5888481ffd32c1bd786`。两者产品源码相同。沿用 `9b68fa97` 的 Python 与原版 Web。上阶段 `3816d217` 的目标全组已收集完毕，Chromium 桌面加窄屏 A 为 22/24，只有前述 W19-700 两例失败，B 为 24/24。

| 复核 | 结果与边界 |
| --- | --- |
| [操作记录 W21-025、026、029](../../rust-frontend/tests/fe13/reliability-operations.test.mjs) | FE13-I008，修复前第 3 页返回已用的游标，且被拒页中同号的“已确认”可提前结算未知写入。现由面板先校验已接受的游标与加载位置，应用层重查身份、目标和取消后结算。取消页与循环页不能结算，刷新后有效页结算，写入一次。 |
| [拖放](../../rust-frontend/tests/fe13/reliability-drop.test.mjs) | FE13-I009，原版和修复前新版在 Chromium 可信拖入时都会新开本地页。仅在编辑区阻止文件的浏览器默认动作，保留文本拖动。三核校验事件、草稿、预览与零写入，可信文件拖入仅 Chromium。没有对应的明确产品 W，不扩展为拖放上传。 |
| [分页](../../rust-frontend/tests/fe13/reliability-pagination.test.mjs)和[超时重试](../../rust-frontend/tests/fe13/reliability-timeout.test.mjs) | W11-044、W14-049 检查相邻重复、历次回环、末页、503。首轮路径匹配未拦住目录读，纠正夹具后客户端实际等待 25,351～25,360 ms 自动重读。仍失败时显示错误，原页与选择保留，显式重试沿用同一游标，无写入。若原生位置重复而公开游标一直变化，仍需后端识别。 |
| [粘贴](../../rust-frontend/tests/fe13/reliability-attachments.test.mjs)和[工程上传](../../rust-frontend/tests/fe13/reliability-uploads.test.mjs) | 读文件与传输中换会话、目标、连接代次和账号，另测清除本地、退出及关闭。检查旧批次终止、下一件未发送、文本和附件恢复范围。使用合成数据。 |

三核专项依次为 Chromium 16/16、Firefox 15/15、WebKit 15/15，含三次双路径实际时限。Chromium 原操作组 108/108，编辑器、阅读、重试、目录和上传等八文件另跑 69/69。B 隔离副本工作台生命周期、会话选择与作用域、历史、搜索、中断和阅读压力七文件 46/46，272 个断言行号。类型、格式、分层 11 项、身份预算 18 处引用和 16 个位置、生产构建和体积通过。描述的是各组的执行次数，跨组可重复。

A/B 分别以同一提交单独装配，Chromium 桌面和窄屏各 3 项都通过。`services --supplement --case creation-paths-default --case creation-paths-narrow` 每项 17 个观察，`services --case activity-history-default --case activity-history-narrow` 每项 55 个，`services --retention --suite selection` 每项 6 个。统一附 `--engine chromium --jobs 2`。W08-130～133 对照双端同号不同目标、额外设备关闭与刷新后的选中、订阅、消息和高亮。Python 实际运行，目标为隔离夹具，真实业务及 C/D 未验。新增专项在 `rust-frontend` 下按引擎设置 `PLAYWRIGHT_BROWSER` 后运行 `node --test --test-concurrency=2 tests/fe13/reliability-*.test.mjs`。

## FE13.7 人工交互与回执

2026-12-29 · `7e606e8d00d2e7e9c7d711201d7a42f9515dc1c9`，Python 与 A 固定 `9b68fa97`。

- FE13-I010、I011。[同键修订与轮询](../../rust-frontend/tests/fe13/interaction-revision.test.mjs)覆盖回执先到、索引先到、内联、仅页面关闭。修前能复现同号新题被旧回复隐藏、内联旧按钮滞留及每三秒继续读。现在自动退场按作答和关闭各自的版本判断，内联在同版完整详情核对一次后等索引、重新可见或连接变化。用户只在本页收起时保留主动重开规则。两版题干和选择分别对应自己的版本与操作号。
- [权限和作用域](../../rust-frontend/tests/fe13/interaction-scope.test.mjs)、[审批与结构化问题](../../rust-frontend/tests/fe13/interaction-requests.test.mjs)、[竞答](../../rust-frontend/tests/fe13/interaction-races.test.mjs)验证了焦点和零自动写入、另一端作答、终端抢先、预检期间过期和撤权。单题多候选、逐题选择和自定义答案按既有契约发送，每题选定一项，未自行扩展为同题任意多值。[人工核对](../../rust-frontend/tests/fe13/interaction-receipts.test.mjs)实际延迟 12,282、12,319、12,287 ms，迟到后保留未知，按原编号刷新，不重提。
- `rust-frontend` 内分别设置 `PLAYWRIGHT_BROWSER` 后执行 `node --test --test-concurrency=2 tests/fe13/interaction-*.test.mjs`。三核各 27/27，含提前修复的组字用例。`test:interactions` 92/92，类型、格式、架构、构建及原预算均过。独立 `PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_commercial_writes_interactions test_commercial_writes_receipts` 38/38，含同意与拒绝分别先到、先由原终端处理。
- A/B 用 `fe13_lab.py` 各运行三组 `services --engine chromium --jobs 2`。`--suite clients` 2/2，每项 15 个观察，订阅、重连、未决重播、已读、唯一原生操作、409 和两端清空均核对。`--case interaction-popup-default --case interaction-popup-narrow --case interaction-inline-default --case interaction-inline-narrow` 的四个单独参数组合各组 4/4，每项 11 个观察。`--supplement` 的 `pending-revision-default`、`pending-revision-narrow`、`pending-coalesced-default`、`pending-delivery-default` 各指定一次 `--case`，A 3/4，B 4/4。
- FE13-I012。A 延迟交付空索引并先收同键新修订，[前三处检查](../../scripts/frontend_acceptance/interaction_coalesced_pair.mjs)成功，W18-490 要求两端新题出现、关闭可用且无旧题回闪与自动重放，原版没有通过这个组合。B 完成显式关闭并在两端退场。这与只有本页隐藏、无签名关闭的场景分别核对。仅使用真实 Python、合成原生端和浏览器设备。
- 后端 `ec08ffa07bb5af805e29f325111d9cc553e369dd` 只读核对共 942 项，实现 911，部分 6，未实现 22，占位 3。31 项待完成中 3 项关联 6 条 W，状态不等同于 C/D 验收。

## FE13.8 排序和个人设置

2026-12-29 · 逻辑 `6843f868e1ab930a99f79c763613a1d7e8588126`，Python 对照和新增入口 `def5a64bd32a981ca221385013990a8380f93b43`。

[筛选后键盘排序](../../rust-frontend/tests/fe13/preferences-order.test.mjs)发现 FE13-I013。五行筛出同一设备的两行，用向下键换位。响应未返回时清除搜索及筛选，隐藏的第三行原先落到第四。H114 请求仍只包含两个可见位置。现在预览占用原排名，新增行排在已知排名之后。回执前后和重载后完整顺序一致。[偏好仓库](../../rust-frontend/tests/fe13/preferences-state.test.mjs)另测同号跨目标、两次自动已读、移除、重绑、只读、冲突、丢回执、部分结果和整组回退。成功后用新修订仅标记一次，不能标记新回复。

[菜单和事件](../../rust-frontend/tests/fe13/preferences-menu.test.mjs)检查普通设置、显式空快捷按钮、恢复默认、未提交编辑、丢失首个回执、E08、前台可见及重连。真实 H015/H016/E08 使用[独立菜单对照](../../scripts/frontend_acceptance/fe13_menus_pair.mjs)再次核对。桌面与窄屏采用不同的两张非默认有序列表。完整值与适用于当前会话的可见项分别比对。设备一初始化，设备二改宽度及左滑并保存，设备一自动读回，设备二刷新，设备三独立登录；每项保留一笔初始化、一次普通保存和零额外提交。开发中窄屏刷新后按第一行选会话曾在菜单检查失败，正式用例精确定位合成活跃行，并等待对应正文后检查原有顺序。个人设置契约没有独立字体字段，字体变化的布局核验归 FE13.11。

| 环境 | 复验与实际结果 |
| --- | --- |
| B 三核模拟 | `node --test --test-concurrency=1 tests/fe13/preferences-{menu,order}.test.mjs` 各 4/4，另跑 `preferences-state.test.mjs` 9/9、`test:session-list` 238/238，类型、格式、分层、构建与预算通过。 |
| 新增菜单对照 | A、B 各设 `PLAYWRIGHT_BROWSER`，在单独装配的 `fe13_lab.py --lab "$lab" menus` 再加或不加 `--narrow`，三核双视口共 12/12，每项八个观察，均复核合成目标只读范围。 |
| 原服务场景 | A、B 在 Chromium 分别执行 `services --suite preferences --engine chromium --jobs 2` 各 4/4，`layout` 及 `layout --narrow` 各 2/2，每项十个浏览器和七个服务检查，含合法省略、空值、非法重复及修订冲突。 |
| 既有排序场景 | 从各 lab 根目录用同一虚拟环境，`PYTHONPATH=backend:tests:scripts`，`run_pairs.py --backend python --engine chromium --entry "$entry" --jobs 2`。`temporary_order_pair`、`preference_timing_pair`、`session_order_pair`、`list_preferences_pair` 各两项，A、B 各 8/8。另有 `test_preference_slots`、`test_session_order`、`test_personal_sync` 共 40/40。 |

后端 `8b153297f8a6a9c7f414059043c5ed07f076c570` 只读记录中 925 已实现，5 部分、10 未实现、2 占位。剩余 17 项中 2 项关联 4 条 W，C/D 保持待联调。

## FE13.9 认证、连接与终端

`bcaa90db` 在连接配置替换或失去在线资格时作废状态读取、补验证和未决断开确认。核对对象包括配置版本和连接代次，允许同一断开事件先于对应成功回执。见 FE13-I014～017 和逐号结果。

- 新版 `tests/fe13/access-*.test.mjs` 每核 29 项，Chromium、Firefox、WebKit 共 87/87。Chromium 另外运行工作台 connections、connection-*、account-devices、account-forms、administration、terminal-gates、terminal-lifecycle、terminal-selection、terminal-handoff 共 11 个文件，74/74。类型、格式、架构、构建、预算、身份清单和协调器、领域、HTTP、运行时、额度和构建依赖检查通过。
- `fe13_lab.py` 使用同一 `9b68fa97` Python 和原版 A，对比 `bcaa90db` 新版 B，Chromium 运行 `services --suite registry --jobs 1`。A 为 6/10，B 为 10/10。A 登录字段不完整、邀请、找回和注册未按期显示对应状态。两组分别在临时账号、受控缺字段或延迟响应下运行。
- 连接归档首轮 A 7/11，B 8/11。两组 `connection_pair` 各两次均完成 23 项观察后与较旧摘要不符，另以对应 `--final` 归档各 2/2。A 登记后关闭、Esc、遮罩的取消检查两视口未通过。B 的 `ssh_recovery_pair` 首轮七项观察后有握手前 EOF 异常输出，同脚本独立重试通过。首轮不改判。
- 合成终端及额度归档共八个脚本，A 15/17，B 17/17。A 额度 401 和匿名复核清屏有效，W20-070 组合断言在两种宽度均未通过。合成 SSH、终端实例与夹具额度不代表 Linux、Windows 实机或真实账户。
- Python `test_web_accounts test_device_commands test_account_tickets test_ssh_access test_connection_policy test_terminal test_terminal_mux test_terminal_status test_commercial_runtime_recovery` 共 96/96。未连接用户终端或真实后台。

`65b82a25` 非终端且不含任务的原始字节预算仅余 101。`2f4322aa` 在原有 Vite AST 检查下按重复出现次数选择可缩短的成员访问，沿用接收者和调用语义约束，不改预算。相同业务源码的 `1,449,420` 降至 `1,443,205` 字节，`bcaa90db` 为 `1,443,437`，上限 `1,449,521`。工作台传输量 179,467 字节，含控制器 191,189，清洁目录 3,303,187。后续按最终构建复核。

## FE13.10 启动和版本管理

`ea3f2327` 在 v2 更新适配器核对本地来源的完整提交号、手动检查的操作号、已带修订或回执带修订的配置写入。FE13-I018～020 在 `621fb575` 的三核隔离构建各 3 项复现，现已通过。无修订的旧模拟协议仍按返回的完整策略值核对。实际 Python 临时目录首次和后续保存都返回新修订，安装任务的操作号与策略修订分开处理。

- F24-004～016、018～021 共 17 项和对应 120 条 W，另有 W01-001～031。逐项核对断言文件、测试名称与实际运行结果，模拟结论均为部分验证。每核 40 个新增启动、通知、超时、更新状态和竞态用例，另有 13 个既有书签、服务更新和草稿恢复回归。Chromium、Firefox、WebKit 共 159/159。状态、启动、保留资源和构建依赖 Node 测试 27/27。`test_portable_updates test_github_update` 22/22。
- `fe13_lab.py` 从 `ea3f2327` 分别导出 A 和 B。隔离 Python `9b68fa97`，Chromium 的 `update_reads_pair`、`--final` 集合中的 `settings_pair` 和 `version_shift_pair` 各组 3/3。十条策略相关 W 单独留存两组结果。临时目录只保存通知策略，观察读写、两设备 409、迟到读取、重新登录、受控 503 和定时器，没有安装任务。
- `npm run quality:types`、格式、架构、生产构建和预算通过。工作台 179,506，含控制器 191,228，清洁目录 3,303,641，非终端去任务原始字节 1,443,723。

W01-028、029 按当前定义保留标记可读但写入失败时的重载行为。受控阻断前两次后仍能触发第三次，若资源持续失败且标记无法写入，存在反复重载风险，另交产品评估。W24-781 按新版设计在后续保存失败后清理旧成功提示。轮询部分用例提前触发实际回调，签名、真实安装、重启、回退、Rust 行为仍需独立实测。

## FE13.11 移动端、导航及无障碍

`33dfeeb3` 和 `4a514ba9` 覆盖 FE13-I005、021～024。长草稿从横屏转竖屏再收窄，末行可能滚出约 392、571 像素。按输入区宽高变化处理，仅跟随获焦的末尾光标。将合成无效文本的读取结果放在实际消息区尺寸回调中，修前桌面和触控三核都能触发窗口错误。现在下一帧再核对会话、代次和发送权限。切换、失权、页面可见性变化及卸载专项均检查临时监听、待执行帧和写入。

- `test:interactions` 92/92，类型、格式、架构、身份、构建与全部预算通过。三核运行 `tests/fe13/{layout-*,navigation-*,baseline-dock}.test.mjs` 与 `tests/workspace/project-upload.mjs`。按内核与用例去重，Chromium 50、Firefox 49、WebKit 49 全部通过，包含单独补跑的 `layout-frame`。横屏和可访问性原套件三核通过。原缩放后空格用例不改时限，另用 Chromium 125% 及迟到视口事件验证首次只显示选项、第二次才提交。
- [原待复核表](frontend-fe12-remaining.tsv)的 14 条 W 用 16 个独立用例每核复验。涵盖徽标、取消历史定位、抽屉、焦点、卸载、刷新、滑动和减少动态效果。模拟行为逐项追加到 `frontend.jsonl`，保留历史证据与实机边界。
- 每核 14 个尺寸，亮暗双主题，共 84 张合成截图。桌面 760×840、761×840、1280×800、1360×840、1920×1080，触控 320×568、320×680、375×812、390×844、430×932、844×300、844×390、768×1024、1024×768。页面横向溢出 0，输入与三处审批按钮 336 个采样全部可见、中心命中，文字对比度最低 14.13∶1。axe 在该组无明确违规，仍标出部分图标的颜色和可见标签与名称关系需人工复核。抽看桌面亮色、窄屏暗色和横屏亮色，未覆盖实体键盘或读屏器。
- **原截图门禁失败**。`npm run test:baseline-ui` 在三核均于 `workspace-baseline.mjs:86` 等待 4 秒超时，报告不完整。原版没有该脚本，独立副本附加同一脚本与原版资产、夹具同样超时。有可见编辑器的实测对应 W18-584、590。W18-587 是找不到编辑区时的回落，三项共用窄屏上移规则。760×840 要求基本 8 像素和额外 56 像素，独立检查测得三核均 64，761 时分别 8、8.5、8.5。保留原检查，不以独立通过抵销失败，交验收规则维护者确认适用视口。
- `fe13_lab.py services --supplement --suite uploads --jobs 1`，Python `9b68fa97`，A 为 5/6，B 为 6/6。相同输入附加 `--engine webkit` 再验，A 为 1/2，B 为 2/2。A 首次窄屏、第二次桌面在公共页面错误检查前完成 66 项，分别记录一次 resize 错误。B 首轮六组均完成 68 项观察，提取 66 个 W 的实际断言。SSH、SFTP、原生端和文件均为合成，未操作真实用户资源。

## FE13.12 工作台职责与失效处理

候选 `1c34001d`，问题 FE13-I025～030。见[面板与定位](frontend-architecture.md#fe1312-面板与定位)。七处动态加载改由同一个工作台作用域协调，仍由各功能决定权限和操作。每个面板独立核验失败、取消、重开、替换和卸载。设置已加载而操作记录待加载时，取消仅影响记录。浮动计划与菜单并行下载，失败只清理一次。切换归档、处理通知、目录扫描、查找返回焦点均按发起时作用域重新核验。

- 初始组件测试复现同一轮关闭重开、初始意图丢失两项，另有七项会话弹窗在归档、替换、卸载后仍持有状态。`33dfeeb3` 三核均复现查找关闭抢焦点。原版 `9b68fa97` Chromium 与早期新版 `7e606e8d` 三核用相同 18 个通知、扫描输入各复现 11 项失败，保留 7 项正常对照。补查桌面列表和连接设备入口时，首次夹具调用不存在的筛选方法。改用实际筛选类型控件后，Chromium 复现已选项目 A 又切到 B、同号线程的目标由 east 改成 west，已纳入回归。
- `fe13_lab.py` 准备 B 并核对源码和资源。类型、格式、架构、预算、30/30 项面板与作用域单元检查通过。三核分别执行 `workspace-{notice,notice-lookup,scan,search-focus}.test.mjs`、工作台 `management-loading`、`session-menu-loading`、`prompt-loading`、`batch-loading`、`notifications`、`session-menu`、`execution-search`。Chromium 57/57，Firefox 和 WebKit 各 55 通过，按原脚本各跳过两个 Chromium 服务工作线程复用场景。另跑 `fe11_{panel,record,task_load}_recovery.mjs`，每核 24/24。覆盖真实生产分包失败和延迟，业务响应由夹具提供。
- 关联 Chromium 状态恢复、书签、目录、阅读、会话选择、操作及作用域回归 100 个用例通过。Node 另计一次仅加载 `workspace/lifecycle.mjs` 的文件级成功，不计入用例。另外执行 `node tests/workspace-read.mjs`，九个阶段全部通过，含实际调用 `runLifecycle` 的步骤。 初版整合还通过领域 64、会话列表 238、运行时 54、身份协调 11、构建依赖 6 项和身份预算 18 处引用分布在 16 个位置。候选工作台传输量 180,074，含控制器 191,800，清洁目录 3,306,838 字节。
- Python `9b68fa97` 配新版，Chromium 的 `--final` 归档 `catalog_scan_pair` 2/2、`read_generation_pair` 1/1。`task_assets_pair` 为 4/6。W19-469 回放的四条检查逐字段比对，均只有拦截次数文案不同。旧归档桌面 2、窄屏 1，本次桌面 1、窄屏 2。脚本第 28～52 行允许模块预加载和导入导致一次或两次拦截，当前两组均未打开面板、读取详情、重载或丢草稿。**保留两次严格归档失败**，不改预期或删除回放。
- 10 处变动的来源范围已重新定位，全量检查覆盖 21,890 个引用，其中 80 个逐条指向经复查的变更位置，未定位为 0。旧界面、Python、契约及正式清单保持与 `9b68fa97` 一致。

## FE13.13 时间显示与性能

`d6419043` 修复 FE13-I031，在同步批次内复用时间格式化器。见[测量数据、原始失败和复验命令](frontend-fe13-performance.md)。身份、架构及生产构建预算通过。三核专项 54/54（含每核一次计数用例），历史四份脚本 72/72。W08-095～097、W13-007～020 和 W13-189 追加限定范围的证据，未继承旧判定。

- 常规 500 / 2000 行中位数从 473 / 2257 ms 降至 332 / 2040 ms，DOM 36146。强制回收组加载长任务中位数从 12 升至 22。
- Chromium 桌面和模拟手机各 60 次切换、100 次普通发送及 1 次未知结果。堆增量 393104 / 483380 字节，监听增量均 0。`test:interaction-latency` 首次在夹具就绪前超时，原命令和两次冷启动复验通过，根因未明。无长稳结论。

## FE13.14 独立验收首轮

[冻结版本、构建摘要、反例、复验和命令](frontend-fe13-acceptance.md)。FE13-I032～036 覆盖同代次恢复、勿扰、触摸夹具和两项历史断言差异。全量引用 21,890 处，原位 17,474、重定位 4,318、逐项复查 98、未定位 0。`frontend.jsonl` 累计 478 个生效 W 追加 FE13 记录。静态引用、观察次数和功能通过数分别统计。

### 提示词、续页和会话脱离

`8e7cf0ae` 重编后，A 与 B 均重新完成双端同步。提示词修复保护下一份编辑，B 在三核双视口的真实 Python 提示词 API 上 6/6，A 0/6。B 分页与迟到响应 6/6，保留 W08-121 静默要求冲突。`c834c2ca` 使用相同前端资源并新增失配专项，按 W17-086 分开核对暂停与恢复，B 6/6、A 0/6。参见[方法与限制](frontend-fe13-acceptance.md#prompt-followup)。

账本现累计 608 条 FE13 分项记录，492 个生效 W 有追加观察。数字包含不同候选、模拟和实际 Python 夹具，不能换算为当前候选的通过数。主线 A 仍取 `9b68fa97`，新实验额外标明运行副本提交。

<a id="fe13-lookup"></a>

## 2026-12-30 · FE13.15b · 仅用前端分支复核逐号结果

I102 已在 `b0fe12e2` 解决。原有 `fe13_mapping.py --with-attempts` 重建整套静态映射，包含历史 Rust 进度。只保留前端候选 `ba54348a` 可达的 1,613 个提交时，两张补充表可校验，按号查询却仍需 `925c568c`。即使通过参数另选当前后端，也需要该提交中的原始依据。只导出源码的目录还缺少前端与主线 Git 对象。

[前端查询入口](../../scripts/frontend_acceptance/fe13_lookup.py)读取 FE13.4 冻结映射、交互观察、统计摘要、Python 失败表和 Web 批次表，复用原有的分母复算、证据关系及失败记录校验。保留完整来源和 Rust 进度的核对时继续用[原入口](../../scripts/frontend_acceptance/fe13_mapping.py)。两种查询都无法独立重审私有原件。

- **保留前端历史**　指定完整候选编号，默认核对前端、原版页面和 Python 的 Git 树。缺少对象时失败，绝不自动切换方式。
- **只有导出的源码**　显式给 `--archive` 传入交接文档公布的 `SHA256SUMS` 的 SHA-256。该值需从独立可信的记录取得。校验四个文件的确切字节、已公布的来源关系和统计数据，输出 `gitSources=false`。这一方式无法确认原始 Git 树。
- **读结果**　不带 `--id` 时可复算两组观察及失败统计。支持重复指定不同的 F/W，按后继编号的原顺序展开，给出映射行和观察行。无生效 W 的 F 另列责任和独立清单位置。`attemptReferences` 逐项注明表名、组别、行号和字段，按[证据边界](frontend-fe13-acceptance.md#fe13-r14)区分无效批次、参考范围、被舍弃检查和有效观察。命令退出 0 表示查询成功。原运行的退出结果保留在 `auditExit`，不从行数推定功能通过。

在[第一份全量对照](frontend-fe13-acceptance.md#fe13-r14)的私有副本上复核，`SHA256SUMS` 摘要为 `a311fa89f565d198be2da94daaa587010159a32e11e8185a8860b263885bfddb`。同一候选在仅有前端历史的对象库和无 Git、无 Node 的源码导出中查询 6 个编号，条目与行号完全相同。A、B 的至少一类有效观察仍为 6,333 和 6,740，原审计退出 1。逐号反查 8,600 个编号，包括 8,388 条 F/W 关系、500 个无生效 W 的独立功能、6 个历史 W 和 36,306 个诊断引用。166 项独立功能另有[前端复核表](frontend-fe13-independent.tsv)。缺少 Git、错误摘要、未知或重复编号、错误候选、缺少四个输入中的任一个及分别改动各文件，13 个反例全部退出 2，无查询正文。新增[单元测试](../../scripts/frontend_acceptance/test_fe13_lookup.py)6 项，FE13 测试合计 156 项通过。

<a id="fe13-frozen-independent"></a>

## 2026-12-30 · FE13.15c · 补齐独立功能的运行证据

固定 `0c923c75` 的两套页面、`315a1e8b` 的 Python 和产品清单。`58be050c` 仅补[验收入口](../../scripts/frontend_acceptance/fe13_lab.py)、[浏览器](../../scripts/frontend_acceptance/fe13_order_slots.mjs)、[隔离服务检查](../../scripts/frontend_acceptance/fe13_order_slots.py)及入口测试。前后两版原版、新版、Python 的 Git 树相同。两套新实验目录的公开及压缩资源摘要分别与本次候选 A、B 完全相同。未把新脚本算入先前的全量批次。

### 分母与责任

- [原表](frontend-fe13-independent.tsv)的分工和实测保留在当时版本。500 个没有生效 W 的 F 中，166 个含前端责任。历史分工为服务 108、协同 43、浏览器 2、工程 13。当前 166 个名称、验收文字均与 `315a1e8b` 一致。源码位置随修订变化时按当时的提交读，表中 233 处新版定位相对 `0a2e3791` 有 171 处原位和 62 处移动，覆盖 57 个移动过位置的 F，均有对应文本。
- FE13.4 映射里的独立验收为历史截面。500 个当中 11 个验收文本已变更，包括上述 166 个中的 F24-097、098、099、103。原始 `checks` 为空的 40 个在当前清单为 35 个，其中 12 个涉及前端。字段为空本身不能说明没有测试。
- 原表的前端或工程来源有 52 个，服务来源 151 个，交集 37 个。以 [FE13 结果](frontend-fe13-results.jsonl)第 1229 行为止，直接按独立 F 收录 73 条记录、27 个不同 F，其中属于 166 项范围的有 69 条、26 个 F。与原表按号合并，F11-002、006、018、030，F15-002、063，F16-011、032，F21-111、131，F24-161 增加了前端或工程来源。**合计 63 项有这类来源，103 项仍只列服务来源。** 部分来源记录的是失败，包括 F11-030 的目录错投。另有 W 的局部对照，未折算成整项通过。
- F15-045 另见[双端竞争](../../rust-frontend/tests/fe13/interaction-races.test.mjs#L43)和结果第 101～103、140 行。模拟响应与 Python 两端撤下、原生侧单次拒绝分开。F24-107 的菜单、用量、编辑、创建等旧版分项另见第 1113～1115 行。F24-104 对照生成接口时，非空排序序位往返不能同时证明 114 项方法均得到正确实际响应。

### 隐藏行和设备模式

F21-111、F21-131、F24-107。此前[模拟用例](../../rust-frontend/tests/fe13/preferences-order.test.mjs#L23)原数组已含三行，能核对可见行相对位置和请求正文，无法区分本次新加入的行。此次 A、B 每组 Chromium、Firefox、WebKit 各跑一次，每次同时打开桌面和模拟触摸设备。首次使用的试验夹具无搜索能力，命中全部行后在筛选条件等待超时。正式用例只在模拟原生层按标题筛选，真实服务、请求、偏好和浏览器均未替换。

- 两组各 3/3。两个目标有同号会话。目标内旧顺序只有 A、H，第三行 B 尚未参与。筛选只显示 A、B，键盘将 B 移到前面。逐键比对唯一的 PATCH 正文，只发送一个目标及两条可见行的相对位置。回执和独立 GET 均读到 B、H、A，分配 B 为 0、A 为 1，修订只加一，同号目标偏好不变。
- 桌面单独切手动，另一设备保持最近。移动前和移动后都重载两端，模式仍各自保留。无原生轮次写入。另在请求顶层、目标和偏好内分别提供客户端序位，3 次均返回 422，未读目录，原偏好不变。
- 159 个 FE13 Python 测试通过，含 6 个实验目录相关测试。Ruff、Prettier、语法和预算检查通过。模拟手机与真实设备、合成原生层与真实 Codex 分开。

在前端分支根部复验，命令会为 `58be050c` 准备两个目录并执行两组测试。

~~~bash
set -euo pipefail
umask 077
mkdir -p .local
scratch=$(mktemp -d "$PWD/.local/fe13-orders-XXXXXXXX")
for web in origin rust; do
  run=(.venv/bin/python -B scripts/frontend_acceptance/fe13_lab.py --lab "$scratch/$web")
  "${run[@]}" prepare --frontend "$web" --commit "$(git rev-parse 58be050c)"
  for engine in chromium firefox webkit; do
    PLAYWRIGHT_BROWSER="$engine" "${run[@]}" order-slots
  done
done
~~~

### 身份、配色和回执

在 `0c923c75` 的各自实验目录重复[身份与当前行](frontend-fe13-acceptance.md#合成接口下的身份与当前行)，A 18/21，B 21/21，无跳过。F02-032 两次刷新均保留旧设备定位，工作台撤下，明确进入后才绑定新设备并更新标题。F02-003 和 W02-019 的八组合矩阵在 A 的三个内核各有六次标题与表单不一致，B 各组合均符合预期。W08-130～133 在两版均验证同号目标、普通与置顶行、当前行语义、强制配色与恢复。以上均使用合成身份。

W09-241、I100 的 [INT-064 原始投影](frontend-fe13-feedback.md#fe13-integration-015)沿用本地已保存的 `9a1e99c0f6eefc53dbbf2d47271654af0e0ff06f35686c56a832f49b2c7a44dc`。B 原样与增加计数各一轮，均为双端先导 15/15、排序 15/15。计数轮仅一次 H114，成功后丢弃回执。H073 两目标各一次，修订 3、2，顺序均为 `0213`，界面保留标题降序。无重发或原生写入。离线检查器第一次缺模块搜索路径，第二次缺少负例临时目录。补齐环境后两次运行记录一致，11 个负例及空报告检查均按预期拒绝。旧版的超时和空报告继续保留。

### 带标记的旧包首页

F24-161 本次命中了[额外核对](../../scripts/portable-bundle-smoke.py#L503)。旧包为 `0a2e3791` 的原版前端加 Python，二者与 `315a1e8b` 同树，单文件 SHA-256 为 `3963f428cab61f8284999f59dc0ea986942fe1b3dd39ba796ea0fdd9f0973bad`。对照 `0c923c75` 新版前端基于同一旧提交的打包清单。旧包用临时状态和独立网络命名空间启动。以下只验首页兼容性。

1. 旧首页和[保留资源读取](../../scripts/portable-bundle-smoke.py#L245)分别实际 GET 一次，均为 HTTPS 200。两次解压后的摘要同为 `b71dfce0a7785a93add5b96c1799d6b60e55d2c414cfab66b6007bc926fd140c`，与候选清单的 `previousIndexSha256` 不同。旧包信息核验提交及实际摘要，内存移除唯一构建标记后得到 `504dd87d263f3f2e2a4a2d075f94aed8a68a634f721f0032c20a1ac31576087f`。旧包重启后第三次 GET 与前两次相同。
2. 只在第二轮的第二次成功回复交付校验函数前，在内存追加一个空格。第 504 行拒绝，未进入标记核验。另跑[原有函数反例](../../tests/test_build_diagnostics.py#L48)通过。没有改变包或服务内容。只跑普通升级可能使用已打标的相同摘要，届时不会进入本分支。
3. 复验时在私有目录使用已验证的原版旧包和新版 `frontend/dist/portable-release.json`。用 `runpy.run_path` 加载本版 `scripts/portable-bundle-smoke.py`，在 `native_console()` 下调用 `verify(old_exe, private_root, *console, manifest=manifest)`，不传替换包。只观察 `httpx.Client.get` 返回的首页字节摘要和 `verify_packaged_predecessor` 调用次数。正例要求调用一次，内存反例要求零次。两次用不同临时状态，不记录请求身份或内容。

<a id="fe13-domain-goal-fields"></a>
### 工作台与目标操作

[架构复核](frontend-architecture.md#fe13-frozen-architecture)补入依赖计数、三次修订的工作台比较和释放顺序。原架构检查 11/11，面板与弹窗单测 30/30，未使用静态检查推断运行时授权。

[协同验收](frontend-fe13-collab.md#goal-intent)取本次 2556 个回放输入中 48 个做独立比对，复核目标生命周期与重拟的请求字段、回读及合成原生层记录。A、B 各 48/48。另跑原有 Python 用例 10/10 和 66 组非法字段。第 1260～1263 行是 F18-029、F18-101 的四条观察。原来只列服务来源的 14 项协同功能中，本组增加两项前端直接来源。未改统一清单状态。

<a id="fe13-initial-admin"></a>

## FE13.15d · 首次管理员改密和误引的测试位置

`F02-016` 和 `W03-174` 有隔离服务证据。`0c923c75` 的第 7 个回放分片内，两版各 6 条输入。逐份核实脚本和静态资源、三个断言标记、回放原件、摘要及进程退出。三核各桌面和触摸模拟均通过。见[线索与观察](frontend-fe13-results.jsonl#L1271)。此项计为部分验证。

[首次入口用例](../../scripts/frontend_acceptance/initial_listener_pair.py#L35)只在回环 TLS 上启动 Python，用临时数据库人工初始化管理员。首次 H022 降低 ASGI 入口的可信条件，保留真实套接字、来源及认证。实际 403 后原数据库状态未动。[同一表单](../../scripts/frontend_acceptance/initial_listener_pair.mjs#L37)显示可信入口要求和请求号，保留三项输入，未进工作台且没有自动重提。恢复后用户再次明确提交，新会话检查仍为同一用户，强制改密解除，库内确实只在第二次提交后变更。未测真实局域网入口、Rust 或正式账号。

[正式功能条目](../product-inventory/features/F02.jsonl#L16)的 `tests/test_web_accounts.py:1193` 落在限流场景。对应[首次管理员方法](../../tests/test_web_accounts.py#L1208)在 `5cc8be9c` 导出的 Python 夹具单独通过 1/1。请主线清单维护者核对引用，前端保留来源树。十条注册表用例和本项分开计数。

~~~bash
# 每份实验目录先按对应完整提交准备并完成 clients。分别在 A/B 上执行。
.venv/bin/python -B scripts/frontend_acceptance/fe13_replay.py \
  --lab "${lab:?}" --commit 0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b \
  --prefix initial_listener_pair- --jobs 1
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -W error -m unittest -bv \
  test_web_accounts.InitialPasswordTests.test_initial_admin_lan_restriction_rotation_and_owner_gating
~~~

<a id="fe13-viewport-5cc8"></a>

## FE13.15d · 视口和未通过的复合断言

### 页面与辅助功能

固定 `5cc8be9c91411479e6b0c547964b2a0d14447521` 的 B 组独立静态构建。七个浏览器文件每核 26 项，Chromium、Firefox、WebKit 均 26/26，无跳过和取消。三核、两种主题、每主题五个鼠标与九个触摸视口，共 [84 份布局数据](frontend-fe13-viewport.tsv)。每份保留图片摘要和原始测量数，图像仅留私有实验目录。最小 320×568，最大 1920×1080，另含 760/761 断点、844×300 极矮横屏、844×390、768×1024 和 1024×768。均为模拟。

[测量脚本](../../rust-frontend/tests/fe13/layout-viewport.test.mjs#L125)在长草稿、审批浮窗和编辑器共存时核对实际矩形。文档横向溢出为 0，焦点保留，文档与列表顶部偏移均为 0，浮窗与编辑区间距 8～64 px（含浮点误差）。输入框、查看详情、拒绝及同意本次共 336 次完全可见且中心命中，采样最低对比度 14.136。[独立定位断言](../../rust-frontend/tests/fe13/baseline-dock.test.mjs#L144)覆盖 109/110 px 键盘阈值、附件与错误、文字答复、分隔条、收起时恢复焦点且不写入。六张图抽查中，极矮横屏的中间阅读区会受覆盖，须滚动阅读。不能据此推断所有长内容同屏完整。

axe-core 4.14.1 在这 84 次审计中未报明确违规。以下为重复观察到的节点，维持原 `incomplete`，未转为自动通过。

| 类别 | 次数 | 人工与浏览器辅助复核 |
| --- | ---: | --- |
| 伪元素、符号的颜色 | 36 + 144 | 计算样式、合成背景和图片底色交叉核对。徽标 6.508，符号中最低为暗色快捷键 5.436 |
| 被裁切的颜色 | 96 | 消息头、未知时间、复制各 30，执行开关 6。第二次独立试验仅滚阅读区，96/96 均可完整显示且中心命中，最低 6.668 |
| 可见字符与名称 | 120 | 扫描 36、快捷处理 36、返回列表 48。按钮可见内容仅为符号，可访问性快照逐个检查中文名称 |

辅助复核用独立副本拦截静态读取。同布局下 84 组原始控件测量、状态和人工检查名单均一致。另一次追加滚动后，37 组记录中资源计数增加 2，未定位具体请求。该副本不计资源预算或生产环境实测。没有运行实体键盘、手机或系统读屏软件。

在对应 B 组独立实验目录的 `frontend/` 下可复核下列输入。截图目录应独立、非公开。各子项共享同一批结果，未额外计为独立题数。

~~~bash
set -euo pipefail
out="$(mktemp -d)"
for engine in chromium firefox webkit
do
  PLAYWRIGHT_BROWSER="$engine" CODEX_RC_SCREENSHOT_DIR="$out" node --test --test-concurrency=1 \
    tests/fe13/{layout-viewport,baseline-dock,batch-row-position,interaction-requests,terminal-late-inventory,menu-order-reverse,update-workspace}.test.mjs \
    >"$out/$engine.log" 2>&1
done
~~~

### I092、I115 · W24-348、349 和 W01-018

`5cc8be9c` B 的旧脚本 Chromium 连续两次停在 W24-349 前 20 项，另一次 28/28。旧脚本内先跑非安全能力的桌面 W24-348，再到缺少服务工作线程接口的窄屏 W24-349。未传 `--narrow` 不能断定只测了桌面。

在保留旧断言的隔离旁路观察中，单独丢失首份 `startApp` 样式时，重载前尚未开始部署和能力探测，仍获 28 项。只丢失首份 `RcApp` 样式时，重载前后各有两种响应。只在共享登录能力成功后中断首次部署读取时，没有重载，部署成功一次、能力成功两次。两种不同输入都在第 20 项后失败，B 的原报告去除实验脚本文件名差异后逐字段相同。**无法从旧报告反推是哪种原因。**

[验收脚本 `93345053`](../../scripts/frontend_acceptance/bootstrap_pair.mjs#L150)沿用上述产品资源和 Python，要求 H028 部署、H027 能力各一次且成功，普通身份恰好一次，工作线程条件和零注册同时成立。纠正原说明中的 H001。失败时只保留受控的[数字字段](../../scripts/frontend_acceptance/registry_fixture.mjs#L149)，区分导航次数、传输失败、非成功响应、当前文档注册、身份、写入及私有资源。未记录地址、用户、设备、游标、表单或响应对象。

| 本次脚本实际到达的条件 | 结果 |
| --- | --- |
| A、B 正常入口，每核各一次 | 6/6，各 28 项，无失败旁表 |
| A、B 在窄屏首次加载 `startApp` 样式时中断 | Chromium 各 28 项 |
| A 首次 `RcApp` 样式中断 | 20 项后 W24-349 未满足，导航 2、样式失败 1、部署和能力各 2、身份 1 |
| A 首次部署请求中断 | 20 项后 W24-349 未满足，导航 1、部署失败 1、部署和能力响应 1/2、身份 1 |
| B 为后两种中断准备的两次实验 | 均在前置桌面第 12 项后 W24-348 中止。各自样式失败 1、导航 2、部署和能力各 2、身份 1，零注册零写入。**没有到达窄屏故障注入** |

正常入口使用 `PLAYWRIGHT_BROWSER` 选内核，在隔离导出根目录按 `PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance` 运行 `python -B scripts/frontend_acceptance/bootstrap_pair.py`。分支对照只在临时脚本副本的窄屏 `page.goto` 前用 Playwright 路由中断指定的同源首请求一次，其余回落到原受控处理。中断部署时等能力响应已完成，保持原条件、原超时。首个桌面题失败时不得给后续题记结果。

### I116 · W08-063 非末页边界

[旧入口](../../scripts/frontend_acceptance/catalog_search_pair.mjs#L198)在首个目录含活跃与历史行时点加载更多。首轮 A 三核双视口通过。B 的 Firefox、WebKit 均获得预期。Chromium 桌面和窄屏首轮及已有复查四次都在前三个检查后失败。`ba54348a` 的窄屏记录也出现过同一断言，原题当时尚未进入批量管理。证据不足以归因到批量占位调整。

桌面独立计数记录了两次无游标读取，第二次响应在 1576 ms，点击后的唯一游标请求在 2199 ms，2243 ms 收到。边界重复，后继存在，三行各一，继续按钮可见。`93345053` 的 Chromium 窄屏分项脚本得到 24/24，保留一笔请求、边界、游标、三行及按钮的全部要求。正常样本不能抵销四次失败。[初始同步](../../rust-frontend/src/application/realtime/workspaceSync.ts#L48)可能安排补刷，网络空闲本身不能证明此后没有补刷。再现时看 `failureCounts` 中首屏、游标和原游标读取次数，再分清是后台补读、重复续页，还是页面漏行。不得仅凭请求总数下结论。末页去重证据单独保留。

新增计数修改了验收脚本。首次启动与旧版组合回放仍对应原来的脚本版本。启动探测修订后、续页计数修订前，159 项 FE13 和 28 项证据检查通过。续页改动另验目标输入、格式和语法。一次未带 `scripts` 模块路径的发现命令缺 `frontend_artifacts`，只记为启动错误，恢复仓库导入路径后执行。

> 2027-01-01　本文保留原阶段证据。当前前端产品为 [`5e171cf3`](frontend-017-delivery.md)，请先查看[联调 017 更新](frontend-017-coverage.md)。
