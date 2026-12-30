# 联调 08 缺陷整改交接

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
