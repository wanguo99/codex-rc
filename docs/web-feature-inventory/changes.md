# 主线变化与入口核对

[完整清单](README.md) · [逐项增量](changes.jsonl) · [会话菜单入口](menu.md) · [接口对照](api-mapping.md) · [验证结果](verification.md)

主线从 `427337c0b49abecf028c422afda2b1af59576fa2` 更新至 `6b5d862248131275082fecf044dde9658d6fee20`，共 24 次提交。最后一笔只改部署交接文档。实际构建、验证与核销使用产品快照 `462e8e2207b156f41b6f9bef44c13a683e8217d3`。生成时逐提交校验产品快照之后的文件变化。两次快照间共 154 条路径不同，其中前端 73 条、Python 后端目录 26 条。历史清单取自前端分支 `3d136291fc6357bcd5a26fa5991c9026b8cdc5d4`。

原有 **6,046** 个编号全部保留。新增 **1,072** 个编号，修订 **521** 条旧记录，另有 **2,874** 条只调整定位，其余 **2,651** 条沿用原内容和定位。合计 **7,118** 条。

新增编号含新功能和补拆的既有入口。修订含名称、触发与异常、权限、接口关系或验证边界变化。只调整定位包括源码行迁移、测试行迁移和增加证据。统计不比较重新采集的 V、Y 测试编号和命中次数。

## 主要行为

- **关闭计划浮窗**　[W19-701](domains/W19.md#w19-701) 桌面点回复、[W19-716](domains/W19.md#w19-716) 手机轻点消息区空白先关闭计划。[W19-751](domains/W19.md#w19-751) 同时有前置待办时保留提示，[W18-954](domains/W18.md#w18-954) 下一次点按可收起提示，[W07-052](domains/W07.md#w07-052) 没有待办拦截才切换手机阅读。[W19-763](domains/W19.md#w19-763) 关窗可中止发送预检，[W19-764](domains/W19.md#w19-764) 已派发的消息继续按原操作核对。
- **会话菜单**　[W07-119](domains/W07.md#w07-119) 桌面全部操作默认最多显示四项，常用区不截断。[W10-197](domains/W10.md#w10-197) 手机全屏直接列出适用动作。编辑常用区与全部顺序各自保留另一区的配置。[W07-287](domains/W07.md#w07-287) 同区远端冲突保留草稿并禁用保存。沿用 [H015](api-mapping.md#h015)、[H016](api-mapping.md#h016) 和 [E08](api-mapping.md#e08)。
- **会话排序**　新增 [H114](api-mapping.md#h114) `PATCH /api/v2/session-order`。[W09-199](domains/W09.md#w09-199) 同号行按设备区分。仅在同置顶层重排符合条件的可见行，[W09-208](domains/W09.md#w09-208) 保留筛掉的行已有的排名和顺序位置。[W09-209](domains/W09.md#w09-209) 有参与账号使用临时偏好时整次只在本页预览。[W09-252](domains/W09.md#w09-252) 已读标记等排序写入成功后再核对账号与回复版本，[W09-254](domains/W09.md#w09-254) 和 [W09-255](domains/W09.md#w09-255) 分别核对两端发起和同步。不会向原生会话发送任务。
- **计划与目标**　[W19-523](domains/W19.md#w19-523) 工作计划和输入区共享模式状态。[W19-578](domains/W19.md#w19-578) 空闲目标可提交 `replaceIfIdle`，[W19-571](domains/W19.md#w19-571) 另一端保留过期草稿。同时核对 [W19-585](domains/W19.md#w19-585) 目标计时、[W19-608](domains/W19.md#w19-608) 延迟复查、[W19-624](domains/W19.md#w19-624) 分区间返回和 [W19-634](domains/W19.md#w19-634) 根层返回。
- **手机终端**　[W23-367](domains/W23.md#w23-367) 会话菜单可核对槽位。[W23-397](domains/W23.md#w23-397) 管理按钮显示编号并在无障碍名称中标注。[W23-410](domains/W23.md#w23-410) 阅读、命令键与系统输入分开，[W23-649](domains/W23.md#w23-649) 异步粘贴要核对当前输入状态。独立终端仍须主动打开，消息通道不变。
- **阅读与状态**　[W12-276](domains/W12.md#w12-276) 翻页失败不靠滚动反复读取同一游标。[W16-099](domains/W16.md#w16-099) 图片解码限制到声明的格式。[W22-220](domains/W22.md#w22-220) 更新、网络及恢复状态随主题及窄屏布局变化。[W15-096](domains/W15.md#w15-096) 回到会话先等输入框可用再验草稿。

## 容易混淆的操作

- [W09-214](domains/W09.md#w09-214) 拖动时列表发生变化且仍有落点才提示重新拖动，[W09-268](domains/W09.md#w09-268) 移出全部位置再松开不写入。[W09-243](domains/W09.md#w09-243) 一次请求最多 128 个目标、2,000 行。[W09-244](domains/W09.md#w09-244) 已保存的排名与旧顺序还要分别核对容量。
- [W19-552](domains/W19.md#w19-552) 重拟时裁剪新稿后再与原文比对。[W19-699](domains/W19.md#w19-699) 原目标带首尾空白时，仅去掉空白也可能允许确认。[W19-700](domains/W19.md#w19-700) 静默补读成功后仍可能显示此前的错误提示。
- [W23-671](domains/W23.md#w23-671) 手机用管理按钮收起面板会让在途恢复失效。[W23-672](domains/W23.md#w23-672) 只点显示区收起时，条件仍满足则继续此前的恢复。[W23-674](domains/W23.md#w23-674) 从只读快照返回后才显示已展开的管理区。

下方提供[按功能域核对](#按功能域核对)、[从改动行反查](#从改动行反查)和[关联的 Python 变化](#python-改动与工作台的关系)。

## 接口变化

对照 [HTTP 契约](../api-v2.json) 和 [事件契约](../events-v2.json)。HTTP 版本从 0.0.5-rc.1 更新到 0.0.5，操作从 113 增至 114，模型从 165 增至 167。去掉下表新增的路径、模型和字段并还原版本后，HTTP 契约与上一版逐项相同。事件契约只有 `x-mutes` 的说明变化，两条 WebSocket 通道的消息结构相同。

| 接口 | 变化 | 核对重点 |
|---|---|---|
| [H114](api-mapping.md#h114) | 新增 `PATCH /api/v2/session-order` 和 `SessionOrderWrite`、`SessionOrderTarget` | 提交置顶层及每个参与目标的连接代次、账号范围、修订和位置。所有目标一同成功或拒绝。 |
| [H073](api-mapping.md#h073) · [H074](api-mapping.md#h074) | `PreferenceView.manualRanks` | 服务端返回排名，浏览器提交换位用 H114。置顶变更只清理跨层行的原排名。 |
| [H015](api-mapping.md#h015) · [H016](api-mapping.md#h016) · [E08](api-mapping.md#e08) | `PersonalSettings.sessionMenuActions`、`sessionMenuOrder` | 常用列表可以清空。全部顺序包含 12 个不重复动作。省略字段保留已存值，通知只带修订。 |
| [H089](api-mapping.md#h089) | `GoalBody.replaceIfIdle` | 在重拟已激活目标时显式传 true。必须是带预期修订和更新时间的编辑，锁内核验空闲。 |

## 逐提交对照

最后一列给出代表入口，记录、打包与部署提交只说明影响。整域编号和精确差分见下表。

| 提交 | 类别 | 对工作台的影响 | 入口或相关域 |
|---|---|---|---|
| `03b84ae9` | 功能 | 手机终端默认阅读，新增命令键盘，原有系统输入改由按钮唤起。另一次键入或切换键盘会丢弃尚未返回的粘贴正文。终端状态从列表移到会话菜单常用区，持久槽位全部结束后隐藏摘要。计划与输入区共用开关，从计划或目标右滑时按来源返回。滚到补读失败处不自动重试同一页。 | [W12-276](domains/W12.md#w12-276) [W19-619](domains/W19.md#w19-619) [W23-024](domains/W23.md#w23-024) [W23-410](domains/W23.md#w23-410) [W23-649](domains/W23.md#w23-649) |
| `1221d33f` | 无障碍 | 手机终端左上管理键显示当前终端编号，无障碍名称也包含编号，展开状态单独标注。 | [W23-397](domains/W23.md#w23-397) [W23-378](domains/W23.md#w23-378) [W23-385](domains/W23.md#w23-385) |
| `fd6f7560` | 服务联动 | 首次写入会话偏好遇个人库短时占用，释放写事务后重新核查引用。单题关闭共用忙状态识别，已认领的操作不重放。 | [W09-249](domains/W09.md#w09-249) [W09-250](domains/W09.md#w09-250) [W18-766](domains/W18.md#w18-766) |
| `c467ad6b` | 回归 | 投递用例分别计数启动目录核对和消息触发的回读，避免把两种请求混算。没有新增操作。 | [W17-079](domains/W17.md#w17-079) |
| `e606ce37` | 记录 | 补录移动输入、计划返回和历史升级验证，按功能提交登记一次。 | W19、W23 |
| `462ec5cd` | 部署 | 主线部署验收记录，无界面变化。 | — |
| `9db24fe1` | 功能 | 常用与全部操作分开编辑，按用户和工作区同步。已激活的空闲目标可重新制定，目标用量按原生统计校准。新增菜单字段和 replaceIfIdle，沿用外观、目标及 mutes.changed 通道。 | [W07-287](domains/W07.md#w07-287) [W19-578](domains/W19.md#w19-578) [W19-585](domains/W19.md#w19-585) [W22-013](domains/W22.md#w22-013) |
| `a68cb9d8` | 记录 | 主线菜单、目标与 Linux 回退验证记录。 | W07、W19 |
| `cba60d31` | 部署 | 主线更新记录，无新增入口。 | — |
| `743dbdb0` | 功能 | 从会话菜单进入计划或目标，再从任务根层右滑返回时逐渐露出原菜单并保留原滚动位置。从标题或输入区直达计划则回到聊天。分区间返回时下层菜单保持隐藏。更新、重启、网络与恢复提示跟随主题，手机列表可移入表头。 | [W07-131](domains/W07.md#w07-131) [W19-634](domains/W19.md#w19-634) [W19-635](domains/W19.md#w19-635) [W19-636](domains/W19.md#w19-636) [W22-219](domains/W22.md#w22-219) |
| `7fa96714` | 记录 | 补充手势、状态提示和 Linux 包验证。 | W07、W19、W22 |
| `0ba14d04` | 功能 | 手机会话菜单改为全屏，适用动作直接列出。移除当前行常驻底色。新增 H114，同一置顶层内可跨目标按可见槽位保存排序，目标和会话联合识别。 | [W07-128](domains/W07.md#w07-128) [W09-199](domains/W09.md#w09-199) [W09-242](domains/W09.md#w09-242) [W10-197](domains/W10.md#w10-197) |
| `28189529` | 布局 | 菜单行高可按较大字号独立增长，短屏仍可滚动到操作按钮。 | [W07-129](domains/W07.md#w07-129) [W07-130](domains/W07.md#w07-130) |
| `09c21047` | 服务联动 | 个人库首次建表与索引原子提交。跨目标保存遇占用后复查账号、代次、授权、删除状态与修订。 | [W09-246](domains/W09.md#w09-246) [W09-247](domains/W09.md#w09-247) |
| `c75502b2` | 功能 | 排序和已读写入相互等待，回执后复查会话版本。不在当前筛选结果内的旧顺序槽位保留。 | [W09-221](domains/W09.md#w09-221) [W09-252](domains/W09.md#w09-252) [W12-228](domains/W12.md#w12-228) |
| `d74bb421` | 记录 | 记录手机菜单、跨账号排序及发行包验收范围。 | W07、W09 |
| `00dceb1f` | 部署 | 记录部署和发布准备情况，未增加工作台动作。 | — |
| `b4df5dc8` | 功能 | 筛选下的临时排序保留隐藏位置。图片上传与预览仅用声明的光栅解码器。更新构建工具，增加命令行离线迁移和打包检查，未给 Web 增加离线迁移按钮。 | [W09-208](domains/W09.md#w09-208) [W09-212](domains/W09.md#w09-212) [W16-099](domains/W16.md#w16-099) |
| `8906252a` | 记录 | 记录升级演练、回退和待验证范围，无新增 Web 控件。 | W24 |
| `bcdb3bad` | 回归 | 主线补记工作台和交互回归。清单的验证结论来自独立复测。 | — |
| `3e168c4a` | 版本 | Linux 正式版 0.0.5。同步前后端版本和 OpenAPI info.version，更新发行说明。此次提交没有新增路由、消息类型或 Vue 组件。 | [W24-590](domains/W24.md#w24-590) |
| `d2af81d9` | 回归 | 手机右滑返回列表后再点击原会话，测试等待输入框核验可用，再断言草稿仍在且没有发送。发行包检查新增前代首页、构建标记与清单对应关系的核验。生产界面、服务和 v2 契约未变。 | [W15-096](domains/W15.md#w15-096) |
| `462e8e22` | 功能 | 工作台统一处理点击。点非交互正文或指定空白处先收起工作计划，手机该次不切全屏。从会话菜单进入时直接回聊天。点击输入框可继续写消息，原计划保持显示。未打开计划时按前置交互、手机阅读顺序处理消息区点击。 | [W19-701](domains/W19.md#w19-701) [W19-716](domains/W19.md#w19-716) [W19-725](domains/W19.md#w19-725) [W19-751](domains/W19.md#w19-751) [W19-763](domains/W19.md#w19-763) [W19-764](domains/W19.md#w19-764) [W07-052](domains/W07.md#w07-052) [W12-111](domains/W12.md#w12-111) [W18-572](domains/W18.md#w18-572) |
| `6b5d8622` | 部署 | 补记工作计划点击收起的专项验收与部署。仅更新部署交接文档，主线 Web、Python、测试和 v2 契约沿用 462e8e22。本清单独立验证产品快照。 | W07、W19 |

## 按功能域核对

| 功能域 | 旧版 | 新增编号 | 内容修订 | 仅定位变化 | 现版 | 新编号范围 |
|---|---:|---:|---:|---:|---:|---|
| [W01 应用启动](domains/W01.md) | 31 | 0 | 0 | 0 | 31 | — |
| [W02 登录认证](domains/W02.md) | 55 | 0 | 0 | 7 | 55 | — |
| [W03 账户与找回](domains/W03.md) | 188 | 0 | 0 | 34 | 188 | — |
| [W04 用户管理](domains/W04.md) | 119 | 0 | 0 | 44 | 119 | — |
| [W05 设备登记](domains/W05.md) | 105 | 0 | 0 | 11 | 105 | — |
| [W06 连接管理](domains/W06.md) | 178 | 0 | 0 | 15 | 178 | — |
| [W07 工作台导航](domains/W07.md) | 115 | 312 | 16 | 93 | 427 | [W07-116](domains/W07.md#w07-116)–[W07-427](domains/W07.md#w07-427) |
| [W08 会话发现](domains/W08.md) | 129 | 5 | 26 | 96 | 134 | [W08-130](domains/W08.md#w08-130)–[W08-134](domains/W08.md#w08-134) |
| [W09 会话整理](domains/W09.md) | 162 | 106 | 56 | 99 | 268 | [W09-163](domains/W09.md#w09-163)–[W09-268](domains/W09.md#w09-268) |
| [W10 会话生命周期](domains/W10.md) | 281 | 46 | 65 | 178 | 327 | [W10-282](domains/W10.md#w10-282)–[W10-327](domains/W10.md#w10-327) |
| [W11 工作目录](domains/W11.md) | 107 | 0 | 0 | 36 | 107 | — |
| [W12 消息阅读](domains/W12.md) | 275 | 4 | 33 | 159 | 279 | [W12-276](domains/W12.md#w12-276)–[W12-279](domains/W12.md#w12-279) |
| [W13 消息渲染](domains/W13.md) | 200 | 0 | 5 | 81 | 200 | — |
| [W14 执行记录](domains/W14.md) | 175 | 0 | 7 | 108 | 175 | — |
| [W15 消息输入](domains/W15.md) | 231 | 0 | 1 | 82 | 231 | — |
| [W16 附件与上传](domains/W16.md) | 243 | 0 | 2 | 133 | 243 | — |
| [W17 消息执行](domains/W17.md) | 223 | 0 | 0 | 182 | 223 | — |
| [W18 人工交互](domains/W18.md) | 945 | 9 | 3 | 489 | 954 | [W18-946](domains/W18.md#w18-946)–[W18-954](domains/W18.md#w18-954) |
| [W19 计划与目标](domains/W19.md) | 510 | 261 | 83 | 420 | 771 | [W19-511](domains/W19.md#w19-511)–[W19-771](domains/W19.md#w19-771) |
| [W20 模型与用量](domains/W20.md) | 247 | 0 | 0 | 109 | 247 | — |
| [W21 操作核对](domains/W21.md) | 174 | 0 | 0 | 54 | 174 | — |
| [W22 实时同步](domains/W22.md) | 209 | 14 | 10 | 87 | 223 | [W22-210](domains/W22.md#w22-210)–[W22-223](domains/W22.md#w22-223) |
| [W23 独立终端](domains/W23.md) | 361 | 315 | 200 | 161 | 676 | [W23-362](domains/W23.md#w23-362)–[W23-676](domains/W23.md#w23-676) |
| [W24 系统与扩展](domains/W24.md) | 783 | 0 | 14 | 196 | 783 | — |

## 追溯旧编号

下面保留内容修订的原编号。点击连续区间任一端可到清单原位。`changes.jsonl` 的 `id` 与 `entries.jsonl` 一一关联，`before` 记录有修改的旧字段，`refs` 列出发生变动的源码或测试引用字段。`new` 为新编号，`revised` 为修订，`refs` 为仅定位变化。本表不会把新增的键盘入口、兼容性检查或测试拆分重复计为独立的主线产品改动。

- **W07 工作台导航**　[W07-034](domains/W07.md#w07-034)–[W07-036](domains/W07.md#w07-036)、[W07-039](domains/W07.md#w07-039)–[W07-042](domains/W07.md#w07-042)、[W07-046](domains/W07.md#w07-046)、[W07-052](domains/W07.md#w07-052)–[W07-053](domains/W07.md#w07-053)、[W07-091](domains/W07.md#w07-091)、[W07-096](domains/W07.md#w07-096)–[W07-097](domains/W07.md#w07-097)、[W07-100](domains/W07.md#w07-100)–[W07-101](domains/W07.md#w07-101)、[W07-107](domains/W07.md#w07-107)
- **W08 会话发现**　[W08-055](domains/W08.md#w08-055)、[W08-071](domains/W08.md#w08-071)–[W08-094](domains/W08.md#w08-094)、[W08-099](domains/W08.md#w08-099)
- **W09 会话整理**　[W09-053](domains/W09.md#w09-053)、[W09-059](domains/W09.md#w09-059)–[W09-060](domains/W09.md#w09-060)、[W09-075](domains/W09.md#w09-075)–[W09-083](domains/W09.md#w09-083)、[W09-088](domains/W09.md#w09-088)–[W09-093](domains/W09.md#w09-093)、[W09-101](domains/W09.md#w09-101)–[W09-128](domains/W09.md#w09-128)、[W09-130](domains/W09.md#w09-130)–[W09-133](domains/W09.md#w09-133)、[W09-151](domains/W09.md#w09-151)、[W09-155](domains/W09.md#w09-155)–[W09-159](domains/W09.md#w09-159)
- **W10 会话生命周期**　[W10-050](domains/W10.md#w10-050)–[W10-060](domains/W10.md#w10-060)、[W10-062](domains/W10.md#w10-062)–[W10-075](domains/W10.md#w10-075)、[W10-079](domains/W10.md#w10-079)、[W10-094](domains/W10.md#w10-094)–[W10-101](domains/W10.md#w10-101)、[W10-135](domains/W10.md#w10-135)–[W10-137](domains/W10.md#w10-137)、[W10-145](domains/W10.md#w10-145)–[W10-149](domains/W10.md#w10-149)、[W10-195](domains/W10.md#w10-195)、[W10-197](domains/W10.md#w10-197)–[W10-207](domains/W10.md#w10-207)、[W10-220](domains/W10.md#w10-220)–[W10-222](domains/W10.md#w10-222)、[W10-228](domains/W10.md#w10-228)–[W10-229](domains/W10.md#w10-229)、[W10-233](domains/W10.md#w10-233)–[W10-237](domains/W10.md#w10-237)、[W10-251](domains/W10.md#w10-251)
- **W12 消息阅读**　[W12-001](domains/W12.md#w12-001)、[W12-040](domains/W12.md#w12-040)–[W12-041](domains/W12.md#w12-041)、[W12-062](domains/W12.md#w12-062)–[W12-064](domains/W12.md#w12-064)、[W12-071](domains/W12.md#w12-071)、[W12-078](domains/W12.md#w12-078)、[W12-099](domains/W12.md#w12-099)–[W12-105](domains/W12.md#w12-105)、[W12-107](domains/W12.md#w12-107)、[W12-110](domains/W12.md#w12-110)–[W12-112](domains/W12.md#w12-112)、[W12-207](domains/W12.md#w12-207)–[W12-208](domains/W12.md#w12-208)、[W12-211](domains/W12.md#w12-211)–[W12-212](domains/W12.md#w12-212)、[W12-218](domains/W12.md#w12-218)–[W12-221](domains/W12.md#w12-221)、[W12-256](domains/W12.md#w12-256)–[W12-258](domains/W12.md#w12-258)、[W12-262](domains/W12.md#w12-262)–[W12-264](domains/W12.md#w12-264)
- **W13 消息渲染**　[W13-023](domains/W13.md#w13-023)、[W13-192](domains/W13.md#w13-192)–[W13-195](domains/W13.md#w13-195)
- **W14 执行记录**　[W14-004](domains/W14.md#w14-004)、[W14-008](domains/W14.md#w14-008)、[W14-169](domains/W14.md#w14-169)–[W14-173](domains/W14.md#w14-173)
- **W15 消息输入**　[W15-096](domains/W15.md#w15-096)
- **W16 附件与上传**　[W16-092](domains/W16.md#w16-092)、[W16-099](domains/W16.md#w16-099)
- **W18 人工交互**　[W18-571](domains/W18.md#w18-571)–[W18-572](domains/W18.md#w18-572)、[W18-766](domains/W18.md#w18-766)
- **W19 计划与目标**　[W19-001](domains/W19.md#w19-001)–[W19-004](domains/W19.md#w19-004)、[W19-007](domains/W19.md#w19-007)–[W19-008](domains/W19.md#w19-008)、[W19-010](domains/W19.md#w19-010)–[W19-019](domains/W19.md#w19-019)、[W19-022](domains/W19.md#w19-022)、[W19-025](domains/W19.md#w19-025)、[W19-035](domains/W19.md#w19-035)、[W19-046](domains/W19.md#w19-046)–[W19-047](domains/W19.md#w19-047)、[W19-050](domains/W19.md#w19-050)、[W19-055](domains/W19.md#w19-055)–[W19-058](domains/W19.md#w19-058)、[W19-070](domains/W19.md#w19-070)–[W19-071](domains/W19.md#w19-071)、[W19-117](domains/W19.md#w19-117)、[W19-137](domains/W19.md#w19-137)、[W19-171](domains/W19.md#w19-171)–[W19-174](domains/W19.md#w19-174)、[W19-193](domains/W19.md#w19-193)、[W19-212](domains/W19.md#w19-212)、[W19-214](domains/W19.md#w19-214)、[W19-219](domains/W19.md#w19-219)、[W19-223](domains/W19.md#w19-223)–[W19-224](domains/W19.md#w19-224)、[W19-226](domains/W19.md#w19-226)、[W19-230](domains/W19.md#w19-230)–[W19-247](domains/W19.md#w19-247)、[W19-260](domains/W19.md#w19-260)、[W19-264](domains/W19.md#w19-264)、[W19-266](domains/W19.md#w19-266)、[W19-274](domains/W19.md#w19-274)、[W19-294](domains/W19.md#w19-294)、[W19-299](domains/W19.md#w19-299)、[W19-313](domains/W19.md#w19-313)–[W19-317](domains/W19.md#w19-317)、[W19-320](domains/W19.md#w19-320)、[W19-324](domains/W19.md#w19-324)、[W19-326](domains/W19.md#w19-326)、[W19-346](domains/W19.md#w19-346)–[W19-347](domains/W19.md#w19-347)、[W19-349](domains/W19.md#w19-349)–[W19-350](domains/W19.md#w19-350)、[W19-355](domains/W19.md#w19-355)–[W19-356](domains/W19.md#w19-356)、[W19-445](domains/W19.md#w19-445)、[W19-485](domains/W19.md#w19-485)、[W19-488](domains/W19.md#w19-488)–[W19-489](domains/W19.md#w19-489)
- **W22 实时同步**　[W22-013](domains/W22.md#w22-013)、[W22-100](domains/W22.md#w22-100)、[W22-122](domains/W22.md#w22-122)、[W22-129](domains/W22.md#w22-129)–[W22-134](domains/W22.md#w22-134)、[W22-169](domains/W22.md#w22-169)
- **W23 独立终端**　[W23-001](domains/W23.md#w23-001)、[W23-012](domains/W23.md#w23-012)、[W23-014](domains/W23.md#w23-014)–[W23-039](domains/W23.md#w23-039)、[W23-041](domains/W23.md#w23-041)、[W23-054](domains/W23.md#w23-054)–[W23-058](domains/W23.md#w23-058)、[W23-064](domains/W23.md#w23-064)–[W23-065](domains/W23.md#w23-065)、[W23-079](domains/W23.md#w23-079)–[W23-084](domains/W23.md#w23-084)、[W23-087](domains/W23.md#w23-087)–[W23-093](domains/W23.md#w23-093)、[W23-123](domains/W23.md#w23-123)–[W23-129](domains/W23.md#w23-129)、[W23-131](domains/W23.md#w23-131)、[W23-138](domains/W23.md#w23-138)–[W23-140](domains/W23.md#w23-140)、[W23-152](domains/W23.md#w23-152)–[W23-188](domains/W23.md#w23-188)、[W23-191](domains/W23.md#w23-191)–[W23-194](domains/W23.md#w23-194)、[W23-198](domains/W23.md#w23-198)、[W23-201](domains/W23.md#w23-201)、[W23-204](domains/W23.md#w23-204)–[W23-207](domains/W23.md#w23-207)、[W23-217](domains/W23.md#w23-217)、[W23-229](domains/W23.md#w23-229)、[W23-238](domains/W23.md#w23-238)–[W23-242](domains/W23.md#w23-242)、[W23-261](domains/W23.md#w23-261)–[W23-329](domains/W23.md#w23-329)、[W23-333](domains/W23.md#w23-333)、[W23-338](domains/W23.md#w23-338)–[W23-351](domains/W23.md#w23-351)、[W23-358](domains/W23.md#w23-358)、[W23-360](domains/W23.md#w23-360)
- **W24 系统与扩展**　[W24-097](domains/W24.md#w24-097)–[W24-098](domains/W24.md#w24-098)、[W24-106](domains/W24.md#w24-106)、[W24-136](domains/W24.md#w24-136)–[W24-137](domains/W24.md#w24-137)、[W24-140](domains/W24.md#w24-140)、[W24-142](domains/W24.md#w24-142)–[W24-143](domains/W24.md#w24-143)、[W24-146](domains/W24.md#w24-146)–[W24-148](domains/W24.md#w24-148)、[W24-713](domains/W24.md#w24-713)–[W24-714](domains/W24.md#w24-714)、[W24-757](domains/W24.md#w24-757)

在仓库根目录用 `git diff --stat 427337c0 6b5d8622` 可核对树差异。生成与校验增量时需保留上述 Git 对象和中间主线历史。阅读 Markdown、离线版与查询已生成的清单无需 Git。

## 从改动行反查

[两版源码行对照](changed-files.jsonl)记录 73 个前端文件和 26 个 Python 文件的 725 段变化。用两个 Git blob 核对改动前后的未变区间，再逐文件比对增加与删除的总行数。`old`、`new` 均按各自快照从 1 起算，含首尾行，空侧表示插入或移除。

前端 `groups` 是各版 [source-ledger.jsonl](source-ledger.jsonl) 的职责段首行，`refs` 是与改动行直接相交的入口编号。旧侧对应上版核销表。测试文件按清单引用的检查区间相交，含触发、等待和断言行。同一行可服务多项操作。空集合表示应查看共享职责段、测试包装说明或非运行文件分类。行相交不能单独证明行为改变。

| 前端文件 | 分类 | 增行 | 减行 | 旧侧涉及编号数 | 新侧涉及编号数 |
|---|---|---:|---:|---:|---:|
| `package-lock.json` | 工程配置 | 10 | 10 | 0 | 0 |
| `package.json` | 工程配置 | 3 | 3 | 0 | 0 |
| `scripts/check-build-budget.mjs` | 构建工具 | 33 | 12 | 0 | 0 |
| `src/SessionRow.vue` | 运行实现 | 9 | 78 | 11 | 10 |
| `src/adapters/apiV2.ts` | 运行实现 | 21 | 1 | 0 | 40 |
| `src/app/ServiceNotice.vue` | 运行实现 | 57 | 31 | 4 | 20 |
| `src/appearance.ts` | 运行实现 | 33 | 0 | 0 | 62 |
| `src/domain/catalog.ts` | 运行实现 | 23 | 10 | 1 | 17 |
| `src/domain/composer.ts` | 运行实现 | 15 | 0 | 0 | 17 |
| `src/domain/preferences.ts` | 运行实现 | 3 | 0 | 0 | 11 |
| `src/domain/session.ts` | 运行实现 | 1 | 0 | 0 | 7 |
| `src/generated-api-v2.ts` | 生成契约 | 216 | 0 | 0 | 0 |
| `src/rowDrag.ts` | 运行实现 | 1 | 1 | 3 | 5 |
| `src/style.css` | 公共样式 | 25 | 82 | 3 | 13 |
| `src/theme.css` | 公共样式 | 2 | 13 | 0 | 1 |
| `src/workspace-ui.css` | 公共样式 | 44 | 46 | 3 | 29 |
| `src/workspace/ComposerStatus.vue` | 运行实现 | 5 | 50 | 14 | 27 |
| `src/workspace/PlanActions.vue` | 运行实现 | 29 | 21 | 15 | 94 |
| `src/workspace/PlanModeSwitch.vue` | 运行实现 | 67 | 0 | 0 | 41 |
| `src/workspace/PlanToolSettings.vue` | 运行实现 | 1 | 0 | 0 | 4 |
| `src/workspace/PlanWindow.vue` | 运行实现 | 17 | 20 | 35 | 48 |
| `src/workspace/SessionManagement.vue` | 运行实现 | 310 | 185 | 89 | 473 |
| `src/workspace/SessionMenuEditor.vue` | 运行实现 | 359 | 0 | 0 | 212 |
| `src/workspace/SessionMenuFrame.vue` | 运行实现 | 45 | 25 | 3 | 41 |
| `src/workspace/SessionWorkspace.vue` | 运行实现 | 75 | 39 | 91 | 556 |
| `src/workspace/SshTerminal.vue` | 运行实现 | 1 | 1 | 2 | 6 |
| `src/workspace/TaskGoal.vue` | 运行实现 | 90 | 17 | 39 | 120 |
| `src/workspace/TaskPlan.vue` | 运行实现 | 33 | 6 | 65 | 78 |
| `src/workspace/TaskProgress.vue` | 运行实现 | 135 | 35 | 73 | 361 |
| `src/workspace/TerminalKeyboard.vue` | 运行实现 | 233 | 0 | 0 | 301 |
| `src/workspace/TerminalPane.vue` | 运行实现 | 217 | 167 | 184 | 504 |
| `src/workspace/WorkspaceTranscript.vue` | 运行实现 | 0 | 13 | 15 | 0 |
| `src/workspace/appearanceStore.ts` | 运行实现 | 41 | 2 | 0 | 91 |
| `src/workspace/planMode.ts` | 运行实现 | 16 | 2 | 10 | 48 |
| `src/workspace/preferencesStore.ts` | 运行实现 | 148 | 43 | 4 | 112 |
| `src/workspace/sessionListStore.ts` | 运行实现 | 7 | 13 | 9 | 26 |
| `src/workspace/sessionReorderStore.ts` | 运行实现 | 43 | 32 | 14 | 39 |
| `src/workspace/terminalStatus.ts` | 运行实现 | 9 | 11 | 5 | 11 |
| `src/workspace/terminalWorkspace.ts` | 运行实现 | 25 | 7 | 13 | 39 |
| `src/workspace/touchNavigation.ts` | 运行实现 | 26 | 10 | 22 | 54 |
| `src/workspace/transcriptStore.ts` | 运行实现 | 5 | 2 | 3 | 13 |
| `tests/browser-receipts.mjs` | 回归测试 | 171 | 2 | 0 | 15 |
| `tests/session-inspection.mjs` | 隔离夹具 | 63 | 4 | 1 | 3 |
| `tests/session-list-store.mjs` | 回归测试 | 275 | 19 | 2 | 34 |
| `tests/terminal-https.mjs` | 回归测试 | 9 | 0 | 0 | 1 |
| `tests/workspace-domains.mjs` | 回归测试 | 2 | 0 | 0 | 0 |
| `tests/workspace-platform.mjs` | 回归测试 | 2 | 1 | 0 | 0 |
| `tests/workspace/accessible-controls.mjs` | 回归测试 | 5 | 5 | 2 | 2 |
| `tests/workspace/account-devices.mjs` | 回归测试 | 2 | 0 | 0 | 0 |
| `tests/workspace/chat-refresh.mjs` | 回归测试 | 73 | 4 | 2 | 9 |
| `tests/workspace/creation-name.mjs` | 回归测试 | 3 | 2 | 1 | 1 |
| `tests/workspace/delivery.mjs` | 回归测试 | 53 | 3 | 0 | 2 |
| `tests/workspace/execution-search.mjs` | 回归测试 | 3 | 3 | 0 | 0 |
| `tests/workspace/fixture.mjs` | 隔离夹具 | 80 | 5 | 0 | 0 |
| `tests/workspace/lifecycle.mjs` | 回归测试 | 19 | 10 | 14 | 16 |
| `tests/workspace/mobile-interactions.mjs` | 回归测试 | 13 | 38 | 3 | 5 |
| `tests/workspace/personal-sync.mjs` | 回归测试 | 7 | 6 | 2 | 4 |
| `tests/workspace/plan-mode.mjs` | 回归测试 | 171 | 5 | 6 | 28 |
| `tests/workspace/preferences-commands.mjs` | 回归测试 | 28 | 2 | 1 | 7 |
| `tests/workspace/reading.mjs` | 回归测试 | 10 | 2 | 2 | 4 |
| `tests/workspace/recovery-markers.mjs` | 回归测试 | 5 | 3 | 2 | 2 |
| `tests/workspace/session-list.mjs` | 回归测试 | 5 | 2 | 0 | 0 |
| `tests/workspace/session-menu.mjs` | 回归测试 | 251 | 0 | 0 | 27 |
| `tests/workspace/session-preferences.mjs` | 回归测试 | 7 | 6 | 3 | 3 |
| `tests/workspace/session-scope.mjs` | 回归测试 | 47 | 13 | 6 | 12 |
| `tests/workspace/session-selection.mjs` | 回归测试 | 390 | 12 | 4 | 38 |
| `tests/workspace/shared-preferences.mjs` | 回归测试 | 2 | 0 | 0 | 1 |
| `tests/workspace/shell.mjs` | 回归测试 | 2 | 0 | 0 | 0 |
| `tests/workspace/task-progress.mjs` | 回归测试 | 546 | 19 | 4 | 76 |
| `tests/workspace/terminal-keyboard.mjs` | 回归测试 | 235 | 0 | 0 | 65 |
| `tests/workspace/terminal.mjs` | 回归测试 | 202 | 39 | 34 | 45 |
| `tests/workspace/touch.mjs` | 隔离夹具 | 38 | 0 | 0 | 0 |
| `vite.config.ts` | 构建工具 | 2 | 2 | 0 | 0 |

## Python 改动与工作台的关系

Python 的 `refs` 是 [接口实现](api-mapping.md)中直接或共用的服务端源码区间与变动行的交集。表内说明另行区分间接影响、构建运维与接口变化。CLI 及服务内部能力不另编 Web 入口。

| 文件（相对 `backend/codex_rc/`） | 影响 | 新侧相交的接口 |
|---|---|---|
| `__init__.py` | 服务版本从 0.0.5-rc.1 更新至 0.0.5，沿用现有版本信息展示。 | — |
| `attachments.py` | 输入和历史预览仅使用声明的 PNG、JPEG 或 WebP 解码器，失败路径分别处理。 | [H094](api-mapping.md#h094) [H096](api-mapping.md#h096) |
| `cli.py` | 维护命令增加离线升级准备和参数约束，浏览器没有相应按钮。 | — |
| `collaboration.py` | 提取空闲状态读取与协作模式复核。重拟、目标开工和 Plan 切换各自判断通过条件。 | [H089](api-mapping.md#h089) [H107](api-mapping.md#h107) |
| `domain.py` | 会话状态增加目标用量投影，更新和清除通知分别维护它。 | [E04](api-mapping.md#e04) [H078](api-mapping.md#h078) [H088](api-mapping.md#h088) [H105](api-mapping.md#h105) |
| `events.py` | 更新事件契约对 mutes.changed 的说明，帧中仍只有类型、版本和修订。 | [E08](api-mapping.md#e08) |
| `goal_idle.py` | 在目标写入前检查共享后台的实际轮次、排队输入和接入状态。 | [H089](api-mapping.md#h089) |
| `goal_usage.py` | 从同一版目标合并原生用量，计数不拼接不同时间点的极大值。 | [E04](api-mapping.md#e04) [H078](api-mapping.md#h078) [H088](api-mapping.md#h088) [H089](api-mapping.md#h089) [H099](api-mapping.md#h099) [H100](api-mapping.md#h100) [H105](api-mapping.md#h105) |
| `offline_upgrade.py` | 服务停止后准备独立的可回退升级副本，未增设 Web 上传或恢复入口。 | — |
| `portable.py` | 单文件发行物增加 prepare-upgrade 维护分派，工作台启动流程沿用原入口。 | — |
| `server/appearance.py` | 校验并单独保存常用动作和全部顺序，兼容漏传字段的旧客户端。 | [E08](api-mapping.md#e08) [H015](api-mapping.md#h015) [H016](api-mapping.md#h016) [H040](api-mapping.md#h040) |
| `server/backup.py` | 提取含已提交 WAL 的数据库快照逻辑，供服务维护及离线升级复用。 | — |
| `server/controls.py` | 目标写入模型接收显式 replaceIfIdle，限制类型及适用操作。 | [H089](api-mapping.md#h089) |
| `server/events.py` | 按工作区与用户推送更新的个人设置修订，沿用 mutes.changed。 | [E08](api-mapping.md#e08) [H016](api-mapping.md#h016) |
| `server/goal_attachments.py` | 读回目标附件后重新核对目标，用最新核验的计数展示正文。 | [H088](api-mapping.md#h088) |
| `server/goal_start.py` | 复用空闲检查，区分目标已建立、后台自行开工与另派一次任务。 | [H089](api-mapping.md#h089) |
| `server/operation_execution.py` | 目标替换传入原生校验流程，派发前复核预期状态。 | [H053](api-mapping.md#h053) [H072](api-mapping.md#h072) [H081](api-mapping.md#h081) [H082](api-mapping.md#h082) [H083](api-mapping.md#h083) [H089](api-mapping.md#h089) [H092](api-mapping.md#h092) [H093](api-mapping.md#h093) [H096](api-mapping.md#h096) [H100](api-mapping.md#h100) [H104](api-mapping.md#h104) [H105](api-mapping.md#h105) [H107](api-mapping.md#h107) [H110](api-mapping.md#h110) |
| `server/personal.py` | 公用个人库忙状态判断和等待逻辑，偏好与单题关闭采用各自的次数与时长。 | [H015](api-mapping.md#h015) [H016](api-mapping.md#h016) [H074](api-mapping.md#h074) [H092](api-mapping.md#h092) [H114](api-mapping.md#h114) |
| `server/plan_release.py` | 等待卸载时按目标内容修订与更新时间判定变化，单纯用量变化无需重选目标。 | [H099](api-mapping.md#h099) [H100](api-mapping.md#h100) |
| `server/preferences.py` | 对接跨设备顺序，保留未移动行，首次建库及等待后重新核验身份与引用。 | [E04](api-mapping.md#e04) [H073](api-mapping.md#h073) [H074](api-mapping.md#h074) [H114](api-mapping.md#h114) |
| `server/question_dismissals.py` | 逐题关闭仅在认领前处理临时库忙，认领后不重放。 | [H092](api-mapping.md#h092) |
| `server/session_order.py` | 新增 H114。先检查排列、连接与目录，再在写事务中复核身份、修订、置顶层及删除状态。对参与目标一并写入，成功后发布修订。 | [E04](api-mapping.md#e04) [H114](api-mapping.md#h114) |
| `server/thread_preferences.py` | 允许持久化每行排名。删除清理同时覆盖只剩排名的引用，其他目标同号行保留。 | [E04](api-mapping.md#e04) [H053](api-mapping.md#h053) [H073](api-mapping.md#h073) [H074](api-mapping.md#h074) [H082](api-mapping.md#h082) [H114](api-mapping.md#h114) |
| `server/web.py` | 改动菜单或勿扰均通知新修订，仅勿扰变化触发相关提醒清理。 | [E08](api-mapping.md#e08) [H015](api-mapping.md#h015) [H016](api-mapping.md#h016) |
| `sessions.py` | 真正重新接入时清空旧目标计数，回放接入期间的原生目标变更与清除。 | [E04](api-mapping.md#e04) [H078](api-mapping.md#h078) [H088](api-mapping.md#h088) [H105](api-mapping.md#h105) |
| `workspaces.py` | 目标读取合并用量，重新制定目标时复核空闲和活动目标，确认后只更新目标。 | [H088](api-mapping.md#h088) [H089](api-mapping.md#h089) |
