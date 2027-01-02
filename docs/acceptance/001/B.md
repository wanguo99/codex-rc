# 联调 05 · B 组新版 Web 与主线 Python

**业务验收未通过。** 本批已完成 B 组实测、失败复跑和 A/B 对照。最需要确认的是管理范围丢失时编辑能否恢复、WebKit 立即刷新期间的页面错误，以及同一历史输入只在 B 未取得完整观察的 79 项。后续版本验证与本批分列。

[固定版本](../../../integration/batches/001.json) · [程序和页面](matrix.json) · [配对复核](../../comparison/001/pairs/review/README.md) · [A 组报告](A.md) · [问题清单](../../issues/README.md)

## 浏览器实测

主线 `315a1e8b`，前端 `05ab68e4`，Python 后端不变。按 [B 的原始执行行](../../comparison/001/runtime/B/scenarios.tsv)统计，双端先导 125/125，业务 825/839。业务记录的失败为 7 次断言、6 次超时和 1 次夹具或报告异常。同一名称、内核与视口有多次运行时不取最后一次覆盖前面。按此键得到 804 种，792 种只见通过、3 种两种结果并存、9 种只见未通过。

[同一份文件和同一输入的 A/B 比较](../../comparison/001/pairs/review/pairs.tsv#L20)共有 818 对。另有 35 条只测 A、21 条只测 B，56 条两侧均无结果。仅比较两侧均测的 818 对。

| 结果 | 对数 | 复查 |
| --- | ---: | --- |
| 两组均通过 | 709 | 按本次各自的断言范围解释 |
| 仅 A 未通过 | 97 | 例如重报等待过早解除、待办更新和部分账户提示 |
| 仅 B 未通过 | 9 | 管理标记撤下 6、上传 1、置顶 2 |
| 两组均未通过 | 3 | WebKit 首条消息立即刷新两种视口、Chromium 历史分页提示 |

[B 的 14 个未通过记录](../../comparison/001/pairs/review/exceptions.tsv#L123)包含上述 12 个和单独重跑 WebKit 立即刷新的 2 个。下表将原始结果和独立复查分开。

| 事项 | 实际现象与处置 |
| --- | --- |
| INT-044 | [六次管理范围变化](goals.md)均已到 `FE8.limits.enabled`，等待编辑器内提示超时。另做 [6 次撤窗观察](goals-dismiss.jsonl)，B 移除会话入口和输入框。[重新进入](goal-reentry.md)看到原方案，未自动恢复编辑。只缺启动所需的模式修订时仍保留输入。由主线与前端确认管理失效和暂时不能启动的不同要求。 |
| INT-008 | [上传期间移除草稿](core.jsonl#L44)首轮停在 W16-229，[独立重跑](control.jsonl#L7)通过。不可把这条重跑外推为上传目录在途变更已通过。 |
| 置顶 | [Firefox 模拟触摸](retention.jsonl#L34)的 W09-013.scope 和 [WebKit 模拟触摸](retention.jsonl#L36)的 W09-198 未完成，[同组复验](recheck-pins.jsonl)均过。未据此推断 Rust 的契约差异。 |
| INT-035 | [立即刷新](blank-other.jsonl#L15)与 [B 的独立复验](blank-B-repeat.jsonl)共 4 次，WebKit 的最终 `FE3.account.scope` 未过。先前已到 `F16-011.read`，页面最终检查和原生终检不能补判。 |
| INT-003 | [历史分页](catalog-spec.jsonl#L4)旧断言要求无提示。当前提示要求与旧脚本有差异，另核对释放、游标、迟到回复与额外请求。 |

## 2,556 个历史服务输入

[归档](archive-B/summary.json)有 2,713 次执行。首轮取得观察 2,399，失败 157。首轮失败全量单独重跑后，18 个恢复，139 个仍未满足。[任务顺序与摘要](archive-B/jobs.jsonl)及[失败落点](../../comparison/001/triage/web/details.tsv)保留 B 的全部 296 次未通过。取得观察只说明历史检查符合，不能推断整个产品功能已验收。

| 同输入 | A、B 均取得 | 仅 A 取得 | 仅 B 取得 | 都未取得 |
| --- | ---: | ---: | ---: | ---: |
| 首轮 | 2,156 | 95 | 243 | 62 |
| 各自原样重跑后 | 2,183 | 79 | 234 | 60 |

[优先复核表](../../comparison/001/triage/web/priority-B.tsv)取 A 首轮即符合且 B 复验仍未符合的 78 项。51 项在多内核或重复运行出现同表现，1 项单次待核，8 项需补证或核对记录，18 项需比较验收要求。另 1 项是 [Firefox 触摸的 task_assets release](../../comparison/001/triage/web/failures.tsv#L442)，A 也首轮失败，A 的重跑恢复。详见[逐组定位](../../comparison/001/triage/B-priorities.md)。同一历史标签有多个联合条件，不将 79 个输入直接当作 79 个前端缺陷。

## 九类场景和覆盖边界

| 计划场景 | B 的观察与限制 |
| --- | --- |
| 双端和待办 | [两个客户端与事件](channels.md)、[同号更新与普通关闭](dismissal.md)分别检查。B 后两项各 6/6。保留历史待办回执超时。 |
| 认证与 SSH | [账户操作、撤权、回执延迟](browser-gaps.md)使用隔离模拟目标，外部设备和实际生产身份未验。 |
| 发现与生命周期 | [空会话和工作目录](blank.md)、[保留、置顶](retention.jsonl)、[搜索复验](search-retest.jsonl)独立登记。 |
| 阅读、消息和附件 | [浏览器专项](extended.jsonl)按控制版本、会话和绑定变化分开；上传首败与首条消息问题见上表。 |
| 人工交互 | [竞答](competition.jsonl)、[弹窗和内联处理](extended-touch.jsonl)检查独立输入。旧待办脚本中止时不推断最终写入次数。 |
| 方案、计划、目标 | [上限、上次阶段、重报与等待](priority.md)在 B 各 6/6。[应用到原会话](plan-apply.md)的五个主体场景通过。另保留目标权限差异。 |
| 设置、通知和排序 | [保存与通知](settings-current.jsonl)、[常用提示词](prompts.md)和[排序回执](ranks-confirm.jsonl)分列。排序延迟与自动已读在 B 的六个视口组合通过。旧设置焦点脚本另查。 |
| 模型、用量和终端 | [模型](models.json)、[独立终端](terminal-states.md)及历史菜单、绑定脚本分别核对。新版固定资产的结果只对同批有效。 |
| 系统和运维 | [维护任务](maintenance.md)及[开发入口](local-helpers.md)按适用范围核查。未操作生产服务。真实升级与硬件条件不以页面代替。 |

## 工程、负载和清单

- [工程检查](engineering-B.json)使用单独装配，程序与矩阵 B 相同。八套通过 665 项，工作台 692/693，第 101 项先得到 200，未等到注入的 404，组合命令退出 1（INT-010）。该文件三内核另跑各 8/8。独立 Python 检查 1,001 通过、10 跳过。[额外工作台](other-B.json)在 Firefox 和 WebKit 分别通过 690/693，其余各跳过 3 项。
- [历史页面](../../comparison/001/ui/README.md)保留 B 的 345 次任务回执，三内核首轮 4,322/4,368，45 失败、1 跳过。[固定负载](performance.md)的 B 视口和页面检查 18/18。2,000 条全部显示中位数 2,169 ms，拖动帧间隔 P95 为 66.9 ms。真实设备与长时稳定性仍无结论。
- [逐交互](../../comparison/001/runtime/B/interactions.tsv)保留 7,152 个生效 W 与 6 个历史后继。[分域复核](../../comparison/001/triage/python/summary.json)按优先级互斥统计，3,120 有联调或归档检查，492 归入条件或负例，2,203 归入模拟直接依据，48 仅有 Python 参考，1,289 缺少上述依据。两组均有联调或归档检查 2,894 个，只有 A 23、只有 B 226、均无 4,009。该口径不评价整个能力是否通过。
- [功能表](../../comparison/001/runtime/B/features.tsv)含 1,442 个 F，其中 500 个没有直接生效 W，须看[非页面核对](../../comparison/001/nonweb/README.md)和[历史适用性](../../comparison/001/legacy.md)。

## 离线复算

完整历史输入的复跑路径按[历史复查](../../comparison/001/triage/web.md)追加到同组归档。用下列命令比对已发布记录，输出到新建的私有父目录。

```bash
python3 -EsB integration/observations.py integration/batches/001.json docs/acceptance/001 docs/comparison/001 "$space/B" B
diff -r docs/comparison/001/runtime/B "$space/B"
python3 -EsB integration/pair_review.py 001 "$space/pairs"
python3 -EsB integration/python_web.py 001 "$space/ab"
diff -r docs/comparison/001/triage/python "$space/ab"
```
