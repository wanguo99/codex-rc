# 联调 07 · D 组新版 Web 与 Rust

**完整业务链验收未通过，暂缓收录。** 在四组都有结果的 818 条业务输入中，642 条四组均通过，6 条仅 D 未通过，55 条仅 C、D 未通过。D 单独失败的 6 条中，5 条附加检查达到预期，目标预检仍有原条件超时。不能据此认定 6 项都是新前后端配合问题。服务游标、目标管理与草稿、构建审计仍有独立问题。

[构建](matrix.json) · [A](A.md) · [B](B.md) · [C](C.md) · [四组合并统计](../../comparison/001/four-way.json) · [问题索引](../../issues/README.md)

固定主线 `315a1e8b`、前端 `05ab68e4`、后端 `dc3b2d55` 和联调 `a14b173f`。D 单文件摘要前缀 `3cd7e1b7dbdf`，内嵌 275 个文件，页面摘要前缀 `268bab3a139d`。使用 Linux x86_64 独立回环服务、新浏览器上下文、隔离存储和合成目标。双侧脚本另开 Python 参考进程，不以 Python 代替 D 的业务服务。

## 业务与对照

[逐条记录](../../comparison/001/runtime/D/scenarios.tsv)含客户端先导 144/144，业务 807/879。未通过的业务包括 24 个断言、28 个超时、20 个夹具或报告异常。[两两配对](../../comparison/001/pairs/review/README.md)只取同文件、场景、内核和视口。三行有重叠。

| 配对 | 双侧有结果 | 均通过 | 仅左未过 | 仅 D 未过 | 均未过 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A/D | 822 | 651 | 100 | 69 | 2 |
| B/D | 833 | 759 | 3 | 62 | 9 |
| C/D | 854 | 702 | 81 | 12 | 59 |

按[四组同时有记录的输入](../../comparison/001/pairs/review/cases.tsv)筛选，以下各行 A、B、C 都通过。定位列是[未通过表](../../comparison/001/pairs/review/exceptions.tsv)与[补查对应表](../../comparison/001/pairs/review/links.tsv)的实际行号。单独重放与拆分观察不替换初始结果。

| 仅 D 未通过 | 位置 | 实测与处理 |
| --- | --- | --- |
| 目录批量确认，Firefox、Chromium 触摸 | 312、313，关联 69–71、75 | INT-032，两次超时，触摸复测已有通过，保留原生终检不足 |
| 创建与选择恢复，Chromium 触摸 | 314，关联 76 | INT-033，原联合断言失败，[原视口重读](touch-reread-D.jsonl)通过 |
| 交互弹窗，Chromium 桌面 | 318，关联 96 | 首轮无有效报告，同名独立输入在 [cycles](cycles.jsonl) 通过 |
| 目标预检，Chromium 桌面 | 326，关联 139–141 | INT-045，[原样复验](goals-recheck.jsonl)仍超时。只读计数和传输诊断分别通过，原用例仍未通过 |
| 搜索，Chromium 触摸 | 327，关联 147 | INT-012，原断言失败，[细分复测](search-retest.jsonl)通过 |

- [计划与控制](priority.md)中 D 的清单边界、分组、空表保留、已存在清单时重报及等待、首轮等待、非默认菜单分别 6/6。INT-044 仍需区分管理范围撤下和草稿能否复入。INT-037 的首次原生身份条件仍须核对。
- [双端事件和终端](service-D.md)中 17 个专项逐侧核实 58 个场景。WebKit 替换终端在本组完成。Firefox 的合成粘贴需区分夹具与真实设备。[HTTP 和通道](../../comparison/001/protocols/README.md)为 112 个 HTTP 部分验证、2 个未通过，56 条通道部分验证、10 条未测试。H060、H109 的回环差距为 INT-024、025。
- [历史分页和写入](browser-gaps.md)中，四组同未通过的一条业务输入是 Chromium 桌面的 history-spec。INT-021 的旧拒绝预期与 INT-041 的能力选择须结合新契约和独立观察。不要用后续组合的通过覆盖本批。
- [工程检查](engineering-D.json)的框架、契约、前端和集成通过。工作台 693 项、另八套 665 项通过。Rust 后端的[原生检查](native.json)和 Python 参考不解决 INT-018 审计材料不足。[短程服务](service-D.md)首轮 230/234，保留 4 项失败和区别条件的复验。[资源和性能](performance.md)中 D 与 B 的 46 项页面预算一致。未执行真实长期稳定性、跨平台实机和线上业务验收。

## 历史回放与清单

[历史 2,283 项](archive-D/summary.json)中首轮取得预期观察 653 项，1,630 项首败全部复跑，8 项补到预期观察。末轮共 661 项达到预期，1,622 项未达。[3,913 条正式记录](archive-D/jobs.jsonl)保留两轮，预演另列。末轮 531 个等待超时、320 个断言待查、183 个旧能力断言。见[历史分类](../../comparison/001/triage/rust/summary.json)。

四组[按输入名和内核匹配](../../comparison/001/groups/archive-inputs.tsv)，共同选取 2,271 个，仅 A/B 选取 285 个，仅 C/D 选取 12 个。在共同输入的最后一次尝试中，579 个四组都取得各自预期观察，8 个仅 D 未达。历史预期与服务相关，这组计数与前面的 818 个业务输入分开。[核对原始栈和独立观察](../../comparison/001/triage/D-only.md)后确认，4 个超时的最后成功标记都是登录，实际 3 个等候会话列表、1 个等候恢复按钮状态。另有 3 个为面板拦截次数与历史说明文字不一致，1 个上传过期回执停在 W16-214，独立观察中尚未发出上传。行号见 [archiveLatest.onlyD](../../comparison/001/four-way.json)，后续复验保留原始断点。

[逐个 W](../../comparison/001/groups/interactions.tsv)中 D 有 1,089 项联调观察、额外 498 项归档检查、169 项条件或负例，计 1,756 项部分验证。其余 5,396 项未测试。6 个[替换号](../../comparison/001/groups/successors.tsv)只列后继。[逐个 F](../../comparison/001/groups/features.tsv)共 1,442 项，433 项关联到有观察的 W。页面直接断言 F 的只有 4 项，服务和单元依据见[非页面核对](../../comparison/001/nonweb/README.md)。

## 复算

按[组内报告说明](../../comparison/groups.md)及[服务和归档重放](../../../integration/README.md)准备输入。四组表中的未覆盖、失败关联、条件和直接观察各自独立。脚本输出 `failedGroups` 的字母表示未达到对应检查的组，`none` 表示四组均达到。首批汇总包含已发布的独立复验行，后续冻结批次另外分出正式首轮。

```bash
python3 -EsB integration/observations.py integration/batches/001.json docs/acceptance/001 docs/comparison/001 "$space/runtime-D" D
python3 -EsB integration/group_scope.py 001 --out "$space/groups-001"
python3 -EsB integration/group_scope.py 001 --lookup W19-282
python3 -EsB integration/four_way.py 001 "$space/four-way-001.json"
```
