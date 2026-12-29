# 006 · 原版与新版页面在 BASE-07 上的复验

[来源与回执](README.md) · [构建号](increment.json) · [业务定义](../../product-inventory/README.md) · [问题分派](../../issues/README.md) · [成对重放](../../../integration/README.md#目标编辑与目录发现复查)

本批只重建 C、D。两组使用同版 Rust，各有独立 Web、服务、合成用户、模拟 SSH 和 App Server。每组每个业务场景分别跑 Chromium 158、Firefox 159、WebKit 27.2 的桌面和模拟触摸。逐行证据中 `clients` 是每次运行的双设备先导，以下与业务检查分开计数。路径和执行记录回环在 `routes` 和之前的单项复查使用不同服务实例，场景有交集，不累加为新的覆盖项。

## 目录、回执与设置

| 场景 | C | D | 实际检查 |
| --- | ---: | ---: | --- |
| [订阅与目录退避](discovery.jsonl)及[另外两种浏览器](discovery-other.jsonl) | 12/12 | 12/12 | 依订阅启停、重新附着、六次目录异常后恢复和手动刷新。旧驱动失败另列 INT-043 |
| [常用目录](routes.jsonl) | 0/6 | 0/6 | H060，第三页游标回环，止于 `FE11.creation.cursorMismatch` 后等待，INT-024 |
| 执行记录 | 0/12 | 0/12 | H109，历史和实时都在重复后继检查处失败。另见[两条路径](cycles.jsonl)，INT-025 |
| 历史分页 | 0/6 | 0/6 | 按主线口径，C 在 W08-120，D 在 W08-121.silent 未通过。另保留 R52 关于超时提示的相反要求，INT-003 |
| 跨目标回执 | 0/6 | 6/6 | C 到达第一条探测后未完成第二目标独立自动核对，`FE6.parallel.auto`，INT-005 |
| 排序手势 | 5/6 | 6/6 | C 的 Chromium 触摸在 W09-241 失败。[原样复验](ranks-recheck.jsonl)在相同步骤失败，INT-039 |
| 附件 | 5/6 | 6/6 | C 的 WebKit 桌面取得 66 条成功检查，随后报告一个 resize 错误、零次请求拦截。[独立复验](uploads-recheck.jsonl)通过。与 001 A 的 INT-029 同类 |
| [外观、顺序、归档复制与置顶](settings.jsonl) | 24/24 | 24/24 | 四项各六次。使用当前定义。001 关于早期 Rust 占位的旧预期仍单列 |

目录发现另有 12 个先导全部通过。`routes` 和 `settings` 的先导各为 C 5/6、D 6/6。C 的 Chromium 桌面两次没有形成浏览器报告，[独立复验一次](clients-recheck.jsonl)取得完整结果。保留两次无效回执，不能据此把原先导改成通过。准备输入时 C、D 各有一次把原脚本与现行设置断言混在同一命令，由驱动拒绝。两次均未启动业务场景，已分开派发。

## 目标编辑和预检

[原条件](goals.jsonl)按业务计 C 23/24，D 17/24，另有 12 个先导通过。两组手工编辑和已有方案各 6/6。模式修订缺失的输入下保留预览，不能代替管理范围整体变化。

- **INT-044。** 合成 H045 把仍在线的目标标记为不可管理，C 六次观察到预览内提示，D 六次在等待提示时超时。按[撤下观察](goals-dismiss.jsonl)单列 D 的实际表现。Firefox 和 WebKit 四次都确认目标窗口、输入框已经不可见，且无额外读取或写入。Chromium 桌面没有形成浏览器报告，触摸未能在所选 H045 应答确认在线且不可管理，未到关闭检查。随后[两种视口原样重测](goals-dismiss-recheck.jsonl)均完成关闭检查。定义冲突和适用条件参见[001 的对照](../001/goals.md)。
- **INT-045。** 两组恢复或替换预检各 5/6。C 的 Firefox 触摸和 D 的 Chromium 桌面停在匹配 H086 应答的第 46 行，不能视为后续条件通过。[单独观察 Chromium](goals-transport.jsonl)的 C、D 桌面都能观察到相应读取被取消、退出 Plan 提示可见、零写意图，触摸通过。[C 的 Firefox 触摸再测](goals-transport-firefox.jsonl)完成预检，不能回推首次取消的原因。
- **重放参数。** `routes` 使用 `creation-paths activity-earlier activity-history history-spec receipts uploads ranks-session`，`settings` 使用 `current-order-settings current-appearance-settings current-archives-copy current-archives-pins`。目标原条件为 `goalcheck-manual goalcheck-proposal goalcheck-preflight goalcheck-permission`。只观察关闭及传输时分别使用 `goalcheck-dismissed`、`goalcheck-transport`，分次运行，不替换旧行。

[INT-044 另开服务复入](goal-reentry.md)确认 D 恢复同一管理范围后再次打开预览只见原方案，直接打开普通详情也没有上次草稿入口。出现管理范围变化时，约定应保留的内容仍需主线与前端明确。
