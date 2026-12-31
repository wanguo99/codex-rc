# 联调 017 主线整改交接

2027-01-01 · [固定台账](https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/review.tsv) · [决策](https://github.com/wanguo99/codex-rc/blob/468e1543aec065c0807447a795c1ae7492becb34/docs/issues/017-decisions.md) · [统一规则](../product-inventory/reports/verification.md#rules-017) · [六项 P1 验收](../product-inventory/reports/verification.md#p1-017)

主线起点 `e1f4650e88d3329a648770afbcdfcc199861134f`，仅快进更新前后与远端相同，暂存、工作区、未跟踪和 stash 均为空。移除两条失效远端跟踪引用、无独有提交的本地构建框架分支及未使用的构建检查副本。占用由 88,378,732,544 降至 88,175,878,144 字节。保留本地联调分支、嵌套仓库、历史日志和验收材料。未改远端分支及服务数据。

规则基线 `8e1e7347c34440738a87baf6ce4a6781f71cebd7`。原始 67 项中保留已关闭的 INT-006、013、024、025、048、054、055。余下 60 项中主线独立 9 项、共同 22 项，另列 FE13 两条规则。原版继续承担日常使用和回退。新版前端、Rust 后端分别同步主线，按 S1 至 S3 独立验收。四组仍暂缓收录。下表保留原观察和仍需联调的条件，主线验证限对应提交和测试环境。

## 主线分工与复验

| 问题 | 对应编号 | 分支 | 原观察 | 联调仍需验证 |
| --- | --- | --- | --- | --- |
| INT-001 | F12-021 F18-113 W19-349 W19-356 W19-358 W19-778 | main | A 在同轮追加时过早结束等待，C 切换后端后的表现不同。保留 report、timeout 及 early-end。 | 复现同轮追加，核对绑定、上报号、60 秒只读重查与真实结束，不得重发 |
| INT-002 | F15-058 W18-490 | main | 同键修订后旧索引迟到，A、C 各 6 次及对应复测仍未通过。 | 分别倒置索引、详情、事件顺序，核对新修订显示、可操作、手动关闭与作答数 |
| INT-003 | F09-024 W08-119 W08-120 W08-121 | main、frontend | 历史主线检查与分页提示专项的期望不同。B、D 原检查通过，要求静默的版本仍未过。 | 确定超时文案，分别验证晚到页、503、同游标重试成功与提示清理 |
| INT-004 | F12-005 F12-032 W17-072 W17-086 | main | 未接入消息预览在 A、C 各 6 次及原样复测仍未通过。 | 分查入口、原文与重发，同范围恢复后再核验，保留无误发检查 |
| INT-005 | F12-007 W17-078 W17-139 | main | A、C 跨目标的回执调度仍未满足并行读取要求，不能推断消息已重复发送。 | 分别延迟两个目标，核对操作号、自动读取顺序、手动核对和无重复发送 |
| INT-011 | F13-012 W16-082 W16-085 W16-086 | main、integration | 010 A 工作台 Firefox 和 WebKit 均通过。文件选择器单次超时不能推断控件被遮挡。 | 原限时完整工程和单独 attachments 对照，分查选择器、控件可见性与移除 |
| INT-014 | F24-127（停服诊断关联，无直接交互） | main、integration | 010 C、D 的 shutdown 原样首轮完成。未证明首次 Python 清理超时的触发条件。 | 维持时限，分离空闲连接、在途写与预热清理，核对退出、单次写入及资源竞争 |
| INT-016 | F07-020 F07-021 W06-174 W06-177 | backend、main | 017 C、D 有效证明和失效隔离各 12 例通过。原无手动重连输入均为 0、0、0，未达到 1、0、1。H075 后恢复只证重新验证有效。当时缺证策略待定，现按确认规则复验。 | 确认升级约定，复验默认恢复、撤权、主动断开、身份及凭据变更，保留回退 |
| INT-017 | F09-006 F09-008 F09-010 W08-126 | main、integration | 010 A、B 的完整后端测试另有通过记录，保留 B 前两次工程中断和 10 项跳过。 | 固定原时限对照单模块和同批全套，逐号核对执行、跳过及调度时序 |
| INT-019 | F21-054 | main | A 三种内核导航栏关闭后的焦点要求仍有失败，触发器被折叠或替换需分别判定。 | 逐项确认触发器折叠或替换时的焦点去向，复查键盘、触摸和可操作性 |
| INT-020 | F21-060 W24-768 | main | A Chromium 的可访问性脚本未通过，分别核对保存按钮获焦和面板外退出条件。 | 分开测试保存后按钮获焦和面板外 Esc，保留真实缩放条件 |
| INT-028 | F18-096 W19-700 | main、frontend | 010 A、C 的用量提示共 12 次未通过，重放仍失败。需明确成功读取后应清退的旧错误。 | 确认采用的提示策略，分查读取失败、真实操作失败和手动刷新 |
| INT-029 | F13-020 W16-092 | main、integration | 010 A、C 的 WebKit 触摸上传各有一次页面末尾失败，复验 A 仍失败。不能按标签判为身份异常。 | 保留页面错误断言，分查布局更新、预览切换、选择器和原生次数 |
| INT-030 | F03-034～036、038、046 W03-148～154 | frontend、main、integration | 原版为网络异常提示，新版明确超时。浏览器副本模拟的超时与真实到期区分。 | 按页面版本匹配完整文案，分别核对恢复、再次提交许可、表单值和写入数 |
| INT-031 | F02-030 F03-032 F03-037 W03-181～186 | main | 匿名身份缺字段和服务不可用的预期不同。A、C 的旧链接断言仍失败。 | 明确缺字段语义，分别验证缺字段、合法匿名、429、手动重读、联网及刷新 |
| INT-034 | F18-113 W19-777 W19-358 | main | 原版 A、C 开始路径及复测仍未通过。澄清后仍在等待与 INT-001 提前结束分别判断。 | 倒置结束和回执次序，另验追加及绑定切换，核对状态、输入版本、草稿和原生次数 |
| INT-035 | F11-002 F11-006 F16-011 | main、frontend | 010 A、B 的回执后立即刷新各 2 次失败，等渲染后刷新均通过。保留真实文档交接时序。 | 对照立即和显示后刷新，分别记录前后文档请求及许可结果，核对单次消息与原生写入 |
| INT-036 | F19-007 | main、backend | 四组模型目录都返回空名称项目，重复游标均为 409。主线和后端需明确空字符串口径。 | 确认空字符串口径，复验两入口、缺失和隐藏项、循环游标及可写选项 |
| INT-037 | F09-077 F21-019 W09-212 | backend、main | C、D 获得新身份后选择撤回，撤回输入通过。不能由此推断同代次接替可用。 | 区分首次确认和已有身份切换，复验提示、重连、偏好可写范围与临时顺序隔离 |
| INT-039 | F09-068 F21-030 W09-241 | main、integration | A、C 排序拖动和回读检查仍有中断，分别核对指针落点和旧回复选择。 | 保留旧坐标回放，核验实际触摸滚动，按最终请求配对并查落库顺序、修订及旧答复迟到 |
| INT-040 | F09-073 W09-226 W09-227 | backend、frontend、main | C 的排序回执及读取数量复测仍未达到预期，D 的计数结果单列。 | 分别复验漏排名和重复排名，核对通知、合并读取、两目标请求及保存值，保留一次提交限制 |
| INT-042 | F10-031 F10-036 W10-163～165 | main、backend | 损坏批次和缺失成员分别核对。四组正常及恢复后均能读，损坏内容仍有差异。 | 分别验证合法、损坏、缺失及恢复后的读取，覆盖 A/B 单文件、提示和人工处理，无重复归档 |
| INT-044 | F18-027 F18-114 W19-022 W19-274 | frontend、main | 015 B、D 在管理范围撤下后的 12 条原条件均未通过，复验仍失败。需明确自动撤下、主动关窗与重入草稿的边界。 | 复验相同管理范围恢复、换号与同名会话，核对可见内容归属、两种创建禁用及无额外写入 |
| INT-047 | F15-058 W18-490 | main | 普通退场后自动重现未在 A 稳定达到，C 另有单次输入复验仍未通过。 | 保留 Python 与 Rust 原输入及双设备，核实新版本、关闭可用、无重复派发和最终原生次数 |
| INT-051 | F15-058（双端交互） F24-147（回退关联） | main、integration | 007 的原版整套回退末尾检查首次中断。010 A、B 原版配套状态的回退 12 场通过。 | 用新合成副本复验 A 的 WebKit 触摸，保留两端末尾判定，分别采集页面错误类别和拦截计数，核对重放、原生答复及 B 同输入对照 |
| INT-052 | F21-044 W15-106 | main、integration | 007 A 仍有 12 条恢复草稿提示的断言失败。宽屏与窄屏分别核对可见位置。 | 保留 retry、switch 和 late-error、late-success，核对警报、按钮、原文和切换清退 |
| INT-057 | F02-012 F02-036 F20-009 F20-012 W02-037 W23-069 W23-070 | main、integration | B 第二次工程运行在退出时中断，独立原样两次及第三次完整运行均正常结束。 | 保留并发登录、两种响应顺序、终端和退出流程，复核服务停止及原生后置 |
| INT-058 | F21-031 W09-106 W09-107 W09-199 | integration、backend、frontend、main | D 组 Python 对照越界按键后记录一个 GET，原样及两轮补测通过。补测 32 次按键均无请求，首报来源不明。 | 逐键保留请求类别和触发来源，区分独立读取，复核边界与有效换位读回 |
| INT-059 | F16-063 W12-147 W12-148 | main、integration | A WebKit 桌面手动回到底部的五帧要求在复测仍未通过，额外计数未再现。 | 不调整五帧与四像素阈值，保留原件、回到最新前负例和多视口 |
| INT-060 | F16-011 F19-021 F19-023 F19-024 W20-052 | frontend、main | 013 Firefox 两种视口的额度正文中断后读取未按预期重试，保留取消与真实读取失败两条路径。 | 维持原时限，核对当前身份恢复与主动取消、换身份负例，核对后端回执和历史 |
| INT-061 | F23-045 F12-032 F20-038 W21-007 W17-086 | frontend、main、integration | 暂隐气泡与自动撤下的旧菜单均需拆分断言。恢复过期错误另见 INT-065。 | 核对同号目标、暂隐与恢复、菜单自动和手动关闭、通道清退、后置与退出码 |
| FE13-I113 | F18-011 W19-491、495、499、503 | main、frontend | 方向键和尺寸操作的原期望不同。 | 浮窗和子控件焦点、24 像素步长、边界及重开 |
| FE13-I114 | F24-010 W24-781 | main、frontend | 重复保存被拒后成功信息残留。 | 分查同修订、换版、输入、勾选和更新次数 |

## 原版修复与实际证据

下列原版 P1 修复提交为 `7f3838dd3a48a66d7dc56fe202da5fa3c5da6d74`。模拟 API 联合回归重跑 133/133。合并前另对交互、预览与回执做回环服务验证。尚需按上表重跑四组相关输入。

- **INT-001**　发送后的旧目录短暂显示空闲，误判为结束。以核验过的控制快照绑定轮次，收到新上报、确实结束或满 60 秒才解除等待。验证同轮追加、重新生成与超时只读核对。
- **INT-034**　澄清可能在发送回执前完成，页面错过活动轮次。无轮次时同时检查输入和最后答复版本变化及已核实的空闲。验证早到结束、晚到回执、切换和草稿。
- **INT-002**　旧索引和空详情晚到会撤掉新问题。按修订核对索引、请求及完成事件，空详情等待同范围的新通知。验证乱序可答及解决后撤下。
- **INT-047**　关闭状态跨修订生效。清退已替换修订的关闭记录，保留本人对当前问题的关闭选择。双设备验证新问题出现、单次答复及同步。
- **INT-004**　预检失去接入后，原输入核验仍允许显示失败预览。立即暂停旧绑定，保留草稿，同绑定恢复后再展示并允许人工重发。验证错代次与切换期间零误发。
- **INT-005**　只用操作号注册核对任务导致不同目标相互取消。按目标、会话和规范化操作号隔离调度及取消。验证同号和异号并读、手工核对与发送次数。

---

## 历史交接 · 联调 08

主线以 `315a1e8b` 为起点。问题范围取自 [08 评审](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.md) 和 [逐项分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv)。新版页面按 [FE13 交付](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-delivery.md) 的 `85902868` 核对，Rust 初查按 [后端基线](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs) `cae2643a` 核对。本文交接主线增量，各分支保留自己的实现、进度和验收记录。下列主线验证不代表联调关闭或上线。

## INT-055 工程上传目录绑定

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-055.md) · 主线 `909da767` · [公共契约与旧客户端策略](../architecture-overview.md#project-upload) · [实际验证](../product-inventory/reports/verification.md#int-055)

- Python 与原版页面已按同一 H086 快照绑定选件目录。H101 每件必带 `X-RC-Project-Directory-Version`。缺头、重复或格式错误返回 `422 PROJECT_DIRECTORY_VERSION_REQUIRED`，失配返回 `409 PROJECT_DIRECTORY_CHANGED`。只有文件名、字节数、原版本均匹配的 201 才能计为成功。旧页面需升级后重选。服务缺少版本时禁用工程上传。
- Rust 后端已独立提交 `d7758a20` 和逐件 H086 补测 `d4f72e44`。复核 `a23e03fb` 的[控制读取](https://github.com/wanguo99/codex-rc/blob/a23e03fb9fad63f24f20f4720cf9b1e59b1b5d1b/rust/src/catalog/control.rs#L10)、[上传实现](https://github.com/wanguo99/codex-rc/blob/a23e03fb9fad63f24f20f4720cf9b1e59b1b5d1b/rust/src/operations/project.rs#L102-L162)与[后端交接](https://github.com/wanguo99/codex-rc/blob/a23e03fb9fad63f24f20f4720cf9b1e59b1b5d1b/docs/progress/backend-handoff.md#L33-L45)，签发、请求头、拒绝和回执与主线一致。分支保留原基线契约文件，接收方以主线 [OpenAPI](../api-v2.json) 为准。后端记录了回环 SSH/SFTP、原版 Chromium 与模拟 Windows 验证，主线未重跑 Rust 测试。联调须固定含修复的候选，区分真实机器与模拟结果。
- 新版前端从主线契约再生类型，在 `rust-frontend/src/adapters/v2/commands.ts` 与上传客户端保留原版本、带头、验回执。保留逐件核对，禁止用新版本自动重试。直传、粘贴、超限转存和手机返回列表后的确认共用同一规则。
- 联调在隔离目录复用 [015 复验方法](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/015/upload-replay.md)。分别延迟最后一份 H086 和已发送的 H101，在同一授权目标、会话和连接内切换目录。旧请求必须被明确拒绝。逐件记录状态、错误码和两处目录的文件名、字节及临时文件。成功首件留在原处，失败件两处均无成品，后续件不发。稳定目录和明确重选要能成功。取消、同名、跨目标同号会话、可观察的切回均不得错写。
- Python 30 项和原版 Chromium 6 项专项通过，含回环真 SSH/SFTP 与模拟原生会话。页面测试为模拟 API。新版页面适配、四组在途时序及真实 Windows 仍待复验，超时按未判定保留。

## INT-054 页面已知目录变化

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-054.md) · 主线 `a8653eed` · [验收证据](../product-inventory/reports/verification.md#int-054)

- 原版页面显示工程目录，列表和控制信息一致才接受选件。每件发送前独立读取 H086，核对原目录和版本。已观察到的变化会使旧选择失效，旧响应和切回不能重新放行。确认被禁用时可取消，保留文字和有效附件。接口沿用 INT-055。
- 新版前端保留 `11dbc81f` 的可见变更保护，叠加版本核对。Rust 后端须包含 INT-055 修复。联调复验原版及新版，分别延迟旧控制回包、在超限弹窗等待时换目录、写前取消、首件后换目录。已知变化时 H101 新增次数为零，保留取消焦点、草稿和成功件。区分上传前核对与常规刷新，记录两处落盘和稳定目录、人工重选的正例。
- Chromium 上传专项 12 项通过，新增 6 项在三种浏览器均通过。WebKit 的请求拦截器不提供部分文件体，改由回环 HTTP 服务收件后核对。与 INT-055 合计 10 个原版 Chromium 端到端场景通过，使用临时 HTTPS、真实回环 SFTP 和模拟原生会话。历史联调超时和跨分支候选仍待原输入复验。
- 原版构建体积单独对照。由 `315a1e8b` 到 `664b9546` 再到 `48c1d35c`，JS/CSS 合计为 1,903,742、1,904,264、1,905,633 字节，工作台连同控制器 gzip 为 200,322、200,470、200,824 字节。目录绑定及确认合计新增 1,891 和 502 字节。按已有分项方式在相关原始体积合计中各计一次 2,100 字节，在工作台含控制器传输合计中增加 500 字节。单块、工作台自身、登录壳、任务面板和净资源目录上限不变。新版页面按自己的工具链单独核对。

## INT-006 常用提示词保存时继续编辑

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-006.md) · 主线 `098a0445` · [验收证据](../product-inventory/reports/verification.md#int-006)

- 原版普通输入和仅管理入口共用修复。成功只确认原提交。仅原编辑器仍打开、没有再编辑且不在合成时才清空收起、报成功和恢复焦点。改后改回、输入法合成、新文字及取消重开不受迟到回执干扰，下一条仍需明确添加。
- H042、H043 不变。Rust 保持同一账号的版本冲突与有序列表回读。新版页面保留 `1f1b7e2a` 的等效保护。联调用同一合成账号的两个设备提交相同文字，分别延迟 PUT 成功和 409 后的 GET，后续编辑须保留在各自输入框，不能自动重试、发消息或把后续内容报为已保存。回读不同列表要提示冲突，未再编辑要正常收起。
- 修复前两条失败路径均复现。主线 Chromium 12 项、Firefox 和 WebKit 各 9 项通过，另有 Python 账号作用域测试。真实 HTTPS 回执双设备验证覆盖三核桌面和模拟触摸共 6 组。WebKit 在服务生成响应后暂缓交付，绕开浏览器拦截超时。各组只有首件进库，两端的后续编辑、焦点及聊天草稿都保留。其他组合及真机仍待联调。

## INT-048 重新接入后的目标草稿

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-048.md) · 主线 `c2b71612` · [验收证据](../product-inventory/reports/verification.md#int-048)

- 原版页面只在同一会话退出 Plan、核对控制的短暂期间识别原有的未接入目录行。保留此时的目标编辑，读写仍按实时接入和权限判定。再次明确断开、切换会话时清理旧稿。INT-044 的管理权取舍单独处理。
- H045、H067、H086、H088、H107 不变。Rust 保证控制与详情返回一致的接入、模式和目标修订。新版页面保持重接后的草稿保护。联调在设置回执交付前插入对端新目标，分别延迟目录及先同步目录。730 毫秒后 H088 目标回复应为 3 条，有冲突提示和新输入，禁用提交。手动刷新后第 4 条显示对端目标，展开可读本次冲突稿，无断开前输入。
- 主线三内核新增回归各 3 项均通过，含真实断开状态的对照。Chromium 含相邻场景共 11 项。Python 工作流 13 项通过。复用 [原始复验脚本](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/scripts/frontend_acceptance/goal_return_guard_pair.py) 的 early、synced，在 Python 和原版页面上三内核桌面及模拟触摸 12 场通过。每场合成原生端 2 次接入、5 次读目标、1 次切回默认模式、0 次写目标、0 次启动。其余组合待联调核对。

<a id="int-016"></a>
## INT-016 导入后的默认连接

[010 迁移复核](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/migration-review.md) · [分段触发](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/restore-triggers.json) · [恢复条件](../architecture-overview.md#imported-connection-recovery)

- **保留收录阻塞。** 010 的 C、D 合计默认接入 0/12，显式 H075 及其后重启再登录各 12/12。分段检查 H020、随后 E00、重启后仅 E00 的新增 SSH 认证，Python 对照与 Rust 自建为 1、0、1，导入目标为 0、0、0。不能用手动成功代替首次自动接入。
- [Python 默认路径](../../backend/codex_rc/server/runtime.py#L205-L247)按最后验证、断开意图和凭据修订筛选，默认策略不要求存在[扩展恢复记录](../../backend/codex_rc/server/device_recovery.py#L31-L60)。临时开户夹具验证一个可恢复的密码目标有一次成功验证、零行 `target_recovery`。Rust 的[登录筛选](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/targets.rs#L315-L357)还要求恢复记录中的凭据版本和绑定摘要，[接入后](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/connections.rs#L738-L744)比对原生身份。缺少该记录足以令此类目标落选。主线未逐个检查 010 副本。[后端复现记录](https://github.com/wanguo99/codex-rc/blob/a23e03fb9fad63f24f20f4720cf9b1e59b1b5d1b/docs/progress/backend-handoff.md#L72-L76)已明确旧库有成功尝试和凭据，但缺少 Rust 所需证明。
- **核对旧记录。** 继承候选须能从同一次有效验证追溯到原所有者、授权目标和配置、SSH 绑定、原生账号以及未变的凭据修订。先检查[恢复条件](../architecture-overview.md#imported-connection-recovery)，然后核对[登录筛选](https://github.com/wanguo99/codex-rc/blob/a23e03fb9fad63f24f20f4720cf9b1e59b1b5d1b/rust/src/targets.rs#L315-L357)。不以某张表是否存在作为唯一判据。只有成功时间和保存凭据、无法对应到完整绑定的旧记录归入下述待验证组。手动断开、撤权和关闭恢复仍按原意图处理，不用导入提示代替。
- **建议，待所有者确认。** 能确认原有验证依据仍有效的目标沿用原资格。原有验证缺少绑定、原生身份或凭据版本依据时保持离线，连接详情说明“导入后需验证此连接”，由本人确认并完成一次验证。已保存且可用时选 H075，否则走现有凭据验证流程。不得伪造摘要、关闭身份比对或在页面自动发 H075。是否接受该类旧库首次需确认，须裁决后再变更验收预期。
- Rust 逐项核对原库、隔离副本和放行后记录的归属、成功验证与断开顺序、恢复策略、凭据修订和身份依据。前端区分待验证、手动断开、凭据失效与撤权，撤权后移除入口。联调用同一候选分别重放证据完整、缺少依据、换主机或身份、凭据变更、撤权、断开及禁用，记录认证次数和目录发布。正常稳定对照应为 1、0、1。缺少依据或禁止恢复的目标自动认证为零。握手才发现身份变化时不得发布目录。保留整套停服副本，回退前复核最新授权。
- 主线 16 项现有 Python 测试通过，覆盖登录、设备订阅、凭据、撤权、断开、恢复限流、不同策略与回退差异。另核对上述合成样本。本项澄清现有约束，未改 H020、E00、H075 或生成类型，未做 Rust 导入、真实迁移或回退。

<a id="int-003"></a>
## INT-003 · FE13-I035 历史分页超时提示（待确认）

[前端问题记录](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-issues.jsonl#L35) · [联调分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv#L4)

- **建议采用分页位置的非阻塞提示。** 用户明确续页后等满 12 秒却没有响应，静默容易被理解成已到末尾。显示“会话分页读取超时，请重试。”，保留已有行和游标，解除忙碌，允许本人重试。退出、换目标或换代取消请求时不显示超时。
- F09-024、W08-121 现行要求超时静默。[010 记录](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/lifecycle.jsonl)中 B、D 通过提示检查却未过静默检查，A、C 另有 503 后旧提示未清的问题。两者分别记分，本次不改定义及旧结果。
- 确认后主线与新版前端对齐，H080 无需变更。联调复用[扣住成功页直到超时的用例](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/rust-frontend/tests/fe13/reliability-catalog.test.mjs#L20-L61)，分测迟到页、503、原游标重试。旧回包不得追加、覆盖或解除新请求的忙碌状态。同一列表的有效重试成功只追加一次并清除对应提示。

<a id="int-028"></a>
## INT-028 · FE13-I007 目标读取恢复后的旧提示（待确认）

[前端问题记录](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-issues.jsonl#L7) · [联调分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv#L29)

- **建议成功重读后只清除已恢复的读取错误。** H088 在同一账号、目标、代次、会话和当前目标修订上返回有效结果时，更新目标与用量，撤下被本次成功覆盖的旧读取提示。过期、取消或仍无权访问的结果不能清错或重新展示旧内容。
- F18-096、W19-700 当前保留旧错误。[010 用量检查](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/010/goals.jsonl)中 A、C 共 12 次未通过，旧提示残留与用量是否更新应分开核对。新版[按错误来源处理](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/rust-frontend/src/application/queries/taskDetails.ts#L144-L156)。本次保留现行定义与原判。
- 确认后两套前端分开保存读取错误与仍适用的操作错误，不能按相同文案清除。沿用 H088，无需后端改响应。联调复用[用量用例](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/scripts/frontend_acceptance/goal_usage_pair.mjs#L20-L110)，先读 31，模拟 403 后恢复读到 57，旧读取错误消失。暂停预检同文案失败，静默读到 81 后仍提示操作失败。手动刷新成功可清提示，全程无暂停写入。另测真实操作拒绝和结果待核对，刷新不能把未确认的操作标为成功或重发。

<a id="int-044"></a>
## INT-044 · FE13-I084 撤销权限与重开草稿（待确认）

[前端问题记录](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-issues.jsonl#L84) · [联调分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv#L45)

- **建议分开判断能否创建目标和能否继续管理对象。** 仍可管理原会话、只失去开工资格时，按 W19-274 保留当前面板中的草稿和原因，禁用“仅创建目标”和“创建并开始”。资格恢复须重新校验并等本人操作。主动关闭结束本次预览，重开从当前授权方案读取。
- 整体管理权限撤销、身份或目标作用域更换时，建议按 F04-007、W08-032、W19-022、W19-475 和 W19-482 撤下管理入口、预览及其本地草稿，停止旧请求，不再展示旧内容。即使同一授权随后恢复也先重新核验，重开见当前方案，直达详情不带旧稿。与 INT-048 同一有效会话核对期间的目录延迟分开。
- [两类条件的对照](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/014/feedback.md#L97)中只撤开工资格四组各 6/6。撤下管理资格后 [015 B](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/015/permission-repeat-B.jsonl) 与 [D](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/015/permission-repeat-D.jsonl) 合计 12 次未满足旧预期，原判保留。看不到旧稿不能证明存储已清除。
- 确认后两套前端对齐 F18-003、F18-027、F18-114。Python 和 Rust 持续核对 H045 投影与实际授权。联调按[重开与同号场景](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/scripts/frontend_acceptance/fe13_goal_scope_pair.mjs#L152-L302)分别验证局部受限、整体撤权、主动关闭、同权恢复、换账号、换代及另一目标同号会话。除投影模拟外还要在隔离环境实际撤权，检查请求、草稿归属与两种按钮，零额外设置、目标写入和启动。

<a id="fe13-i113"></a>
## FE13-I113 工作计划窗口键盘操作（待确认）

[前端问题记录](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-issues.jsonl#L113)

- **建议以 F18-011 为准。** 焦点在桌面计划浮窗自身时，方向键每次移动 24 像素。Shift 加左、右键分别增宽、减宽，固定右边缘。Shift 加上、下键分别减高、增高。步长均为 24 像素，受可用视口限制。Home 清除尺寸记忆并复位。子控件上的方向键仍归子控件。
- W19-491、W19-495、W19-499、W19-503 当前把组合键定义为移动。两版页面与[键盘实测](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/scripts/frontend_acceptance/fe13_plan_keyboard_pair.mjs#L30-L58)均按调整尺寸工作，移动已有普通方向键。确认后建议保留四个原编号和旧证据，按清单维护规则订正定义或明确后继，不能把历史尺寸变化直接记成移动通过。
- 本次只提交建议。前端和联调用两版页面分别核对位置、宽高、焦点、页面滚动、边缘限制、关闭重开和 Home 复位。无后端、HTTP 或生成类型变更。

<a id="fe13-i114"></a>
## FE13-I114 自动更新策略重复保存（待确认）

[前端问题记录](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-issues.jsonl#L114)

- **建议只展示最近一次提交的结果。** 上次保存成功后，用户重新勾选并提交同一修订，如果本次被拒，清除上次成功提示，显示本次失败。保留未变更的表单与本次勾选，避免旧成功误导用户。成功记录仍属原操作，不据此宣称设置已回滚。
- F24-010、W24-781 现行要求同修订重提失败时同时显示旧成功。[新版用例](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/rust-frontend/tests/fe13/update-workspace.test.mjs#L210-L229)是模拟 409。确认后两套前端区分当前表单未变与服务端已换版。周期、通道、策略变化或重新载入不同修订时，重置确认并重新核对。拒绝后不得自动重试或启动更新。
- 本次不改定义。Python 和 Rust 沿用 H007 操作号和修订校验。联调用隔离策略服务核对成功、同修订新操作号被拒、版本变化、重新确认及明确重试。检查请求次数、勾选、提示与真实回执对应，不能把模拟拒绝记为实际升级验收。

## INT-054 转存确认和写前复核补验

- 主线 `610d865a` 仅修订[转存回归](../../frontend/tests/commercial-ui/composer.test.mjs#L461-L495)。旧夹具可能让普通刷新提前收到已变化的目录，确认按钮按设计禁用后，点击等待超时。现在仅在确认进入逐件复核时提供变更快照，并断言该读取实际发生。强制普通刷新先到的对照、三内核专项和原版 `test:operations` 66 项通过。[清单](../product-inventory/reports/verification.md#int-054-preflight)分别标记选择依赖的 H086 快照和逐件发送前的 H086 读取。
- 补充原版 Firefox、WebKit 各 6 场隔离 HTTPS 落盘检查。每种浏览器的直传和超限转存分别覆盖稳定目录、最后一次控制回执延迟、上传已在途。4 场成功的目录、名称及字节符合选择，8 场变化返回 409，两个目录均未留下成品或临时文件。连同上述 Chromium 合计 22 场。原生会话使用合成数据，SSH/SFTP 为真实回环连接。
- 新版前端和联调分别控制普通刷新、确认后复读及 H101 到达的时序，核对按钮、请求和落盘，保留原始超时记录。Rust 必须独立执行服务端拒绝检查。此处不将原版通过计为跨分支通过。

## 本轮交接索引

| 问题 | main 实现 | 证据或建议 | 接收方复核重点 |
| --- | --- | --- | --- |
| INT-055 | `909da767` | `664b9546` | Rust 取含 `d7758a20` 的候选。新版前端同步[契约](../api-v2.json)及[类型](../../frontend/src/generated-api-v2.ts)。联调复验最后读与写入之间换目录。 |
| INT-054 | `a8653eed` | `48c1d35c`、[预算 `bbe2dd90`](../product-inventory/reports/verification.md#int-054-budget)、测试 `610d865a`、补验 `deb55073` | 两版页面分别拦截已知变化。联调检查旧选择失效、取消焦点、批次停止、实际目录和重选。 |
| INT-006 | `098a0445` | `d7e13786` | 两端保持提示词有序版本语义。联调延迟两种回执，核对两台设备后写的新稿。 |
| INT-048 | `c2b71612` | `4ae78f17` | 两端按同一作用域判定接入与冲突。两种目录时序均要保留本次冲突稿，真实断开须清旧稿。 |
| INT-016 | 未改导入 | `b045dfce` | Rust 核实导入证明和回退。前端和联调区分可恢复、待本人验证与禁止恢复。首次需确认的兼容策略待定。 |
| INT-003、INT-028、INT-044 | 待裁决 | `21c708d9`、`60fcab10`、`c86740ac` | 按上文分别复核分页提示、读取错误、管理权和草稿边界。 |
| FE13-I113、FE13-I114 | 待裁决 | `6209cee6`、`00d8e3cb` | 确认计划窗键盘操作和重复保存的提示语义后再更新交互定义。 |

### 原版组合的验证范围

在干净的 `4ae78f17` 用现有 Linux 构建容器分别执行以下两项。此后至 `deb55073` 只改文档、清单和一处测试夹具，产品源码、构建脚本、HTTP、事件和生成类型均无变更。

```bash
./devtool build test-contract -b config-origin-backend-origin-frontend --jobs 4
./devtool build test-integration -b config-origin-backend-origin-frontend --jobs 4
```

- 两份容器报告均为 `verified`。重新导出的 HTTP、事件和生成类型与提交一致。体积检查 38 项通过，工作台含控制器 gzip 为 200,908 / 201,000 字节，任务面板为 15,840 / 15,850 字节，后续变更需关注余量。
- Linux 单文件 48,884,800 字节，SHA-256 为 `3ef1ce958137c1492cab38673c6a92a5e791241c751719f207bb96a8359b9029`，内嵌前端摘要为 `0187dac47ce44838d9384d9b130c2b4a660239892ee9c6d21df064e8eefe20bd`。隔离验证通过 221 份 HTTPS 响应、压缩协商、首次运行、改密及重启。Linux 和 Windows 代理的双客户端待交互重放使用测试目标。
- 接收顺序为后端核对公共契约、前端按同一接口适配、联调固定各自候选提交复验。联调沿用 08 的原分派和证据，按实际组合记录结果，超时单列。此轮只在 main 交接，未合入三个分支、变更其验收结论或执行部署。
