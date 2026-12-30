# 联调 04 · 001 A 组原版 Web 与 Python 基准

**基准已记录，业务验收未通过。** 原版页面有两处可复现的编辑丢失。[INT-006](../../issues/INT-006.md) 影响保存期间继续输入的常用提示词，[INT-048](../../issues/INT-048.md) 影响重新接入后新写的目标。两项都需要主线修复后用原条件复验。下文按[九类必跑场景](../../progress/frontend-fe13-integration.md#four-pairs)列出已达成的断言、首败和缺口。

## 取证范围

- 离线核对联调提交 `bb682a92` 的[固定输入](../../../integration/batches/001.json)和[矩阵 A](matrix.json)。原版页面与 Python 均为 `315a1e8b`，前端驱动为 `05ab68e4`，服务对照脚本为 `dc3b2d55`。[工程回执](engineering-A.json)中 `sameBinary=true`，Python 共 1,011 项，其中 10 项跳过。工程命令为 `./devtool build test -b config-origin-backend-origin-frontend --jobs 3`，使用独立装配目录。
- **页面实测**使用 A 的构建资源、主线 Python 源码服务、回环 SSH 和合成原生目标。三内核指 Chromium、Firefox、WebKit，双视口指 1360×840 桌面和 390×844 模拟触摸。双端场景另一设备用桌面。以 JSONL 中 `group=A`、`passed` 和实际断言为准，链接指物理行。[按输入查全表](../../comparison/001/pairs/profiles.tsv)时保留先导、首轮、诊断和复验各自的记录。
- **服务对照**只取 `--pair C` 内原版 Web 配主线 Python 的一侧。[通道报告](channels-C.json#L347)明确标为 A。其他对照以固定脚本确实执行 Python 分支且整套完成为依据，不归入 A 单文件。下文前端脚本相对 `scripts/frontend_acceptance/`，服务脚本相对 `scripts/`。同批新增的独立专项在正文中单列。

## 九类场景

### 1. 双端接入与待办 · 未通过

`clients events competition` 的[双端](clients.jsonl#L1)、[事件](events.jsonl#L7)、[竞答](competition.jsonl#L3)及[另两内核竞答](other.jsonl#L17)各 6/6。两设备订阅同一运行会话，重放已有待办，阅读后红点仍在，处理后两端撤卡。新连接核对 E00～E06。两端同时拒绝时，一份生效，另一份冲突或被拒，合成原生端只收到一次拒绝。

[本机通知服务对照](service-C.json#L1555)在 `test_rust_push_delivery.py:244–252,349–361,579–593` 用合成目标发出完成事件，回环接收方获得对应通知，结束时无多余投递或原生代答。[双端完成专项](completion.md)另把终端处理、两端撤卡和重复完成通知串在一起，三内核双视口均通过。终端已处理与网页竞答分开运行。

`coalesced` 在旧空索引迟到后未恢复同键新题，[首次](core.jsonl#L4)和[细分检查](details.jsonl#L2)对应 INT-002。另一条 `pending-dismissal` 由第二台主动关闭后再修订，[桌面](extended.jsonl#L57)、[触摸](extended-touch.jsonl#L53)和[另两内核](extended-other.jsonl#L209)均失败。INT-047 的[双端计数](dismissal.json#L41)显示首端有 3 次索引成功、0 次详情成功，对端有可用卡片。须分别复验两种时序。

### 2. 认证与 SSH · 部分验证

`registry-account registry-administration registry-members` 覆盖[账号操作、撤权及成员状态](extended.jsonl#L60)。[凭据更新](service-C.json#L1835)的 `test_rust_saved.py:95–130` 核对验证失败保留原记录，成功后对端读到新修订。[手动断开](service-C.json#L1091)的 `test_rust_manual_stop.py:80–139,157–160` 核对重新登录与重启保持断开，明确重连成功才恢复新代次。[身份变化](service-C.json#L21)在 `test_rust_account_transition.py:129–156` 验证旧代次退场，无自动作答或开轮。另见[断线恢复单测](../../comparison/001/units/python.tsv#L955)。

[旧提示语首败](extended.jsonl#L62)按原版文案复验 `registry-reference-deadline`、`registry-reference-invitations`、`registry-reference-recovery`，[三内核 9 项通过](auth-reference.jsonl#L4)。INT-031 的 [H027 缺必需字段](extended.jsonl#L66)没有重读入口，[受控 429](auth-unavailable.jsonl#L2)可手动重读。两种输入均由夹具控制，仍需确认缺字段时的产品提示。

[跨账号迟到回执](service-C.json#L901)取 Chromium 的 Python 侧。按 `rust_late_browser.mjs:118–131,143–206,215–221`，保留原页面，用共享浏览器上下文模拟另一标签换到第二个合成账号，再交付旧邀请的真实 201。旧邀请没有挂到页面，旧面板撤下，新账号重进也没有这份邀请。另在 A 归档的 `interaction_obsolete_pair-case-logout` 和 `receipt_resume_pair-case-logout` 分别核对退出后迟到的交互与回执。上述条件没有覆盖原标签连续登录两人后再交付，或第二个工作台已显示时才交付。

`test_rust_saved.py:105–145` 中更新凭据后旧修订被拒，未新增 SSH 认证。新修订显式重连成功，脚本只检查认证记录发生了变化。[同操作并发连接](service-C.json#L373)另证未变更保存凭据时只增加一次。尚未核实替换后首次显式重连的精确认证次数。

### 3. 发现与生命周期 · 未通过

`selection batch catalog-round catalog-recovery` 核对[跨目标同号选择和刷新](core.jsonl#L19)、[删除前两次只读占用检查并取消](core.jsonl#L2)、[归档、恢复和批次回读](extended.jsonl#L9)。[单文件历史恢复](inheritance/README.md#每条链路的实测顺序)仅在明确调用 H105 后接入。`creation-paths activity-history activity-earlier` 在[目录](cycles.jsonl#L19)、[历史执行页](cycles.jsonl#L7)和[实时执行页](cycles.jsonl#L1)各 6/6，分别检查 H060 重复后继时保留选择、H109 回环页拒收并停止续取。

INT-003 的 `history` 在[等待超时提示](core.jsonl#L8)时停止。按主线 `history-spec` 重测，12 秒超时静默、保留旧页并拒收迟到页，503 后能提示，[再读成功时旧提示仍在](details.jsonl#L4)。复验应分别核对 W08-121 静默与 W08-120 清除提示。

### 4. 阅读、消息和附件 · 未通过

[服务增量与重接](channels-C.json#L185)覆盖追加、重写、快照和恢复。`uploads` 的[桌面回执](core.jsonl#L22)配合 `fe11_uploads_pair.py:40–44` 核对原始文件、解码图片和一次消息。[切换会话](extended.jsonl#L33)与[撤权](extended.jsonl#L31)保留作用域及原生次数检查。[按钮与回车](writes.jsonl#L13)和[显式串行能力](upload-serial.jsonl#L7)分开验证。

INT-004 在 `detached` 中受控改变接入状态，[失败入口未清零](details.jsonl#L3)。INT-005 的 `receipts` 在[同号跨目标](core.jsonl#L15)按住首目标 H068 后，另一目标无自动读取，[不同号](extended.jsonl#L6)通过。WebKit [附件页初次异常](other.jsonl#L95)后[复测通过](recheck-resize.jsonl#L3)，[首条消息回包即刷新](blank-other.jsonl#L3)与[显示后刷新](blank-other.jsonl#L7)结果不同。

[发送、补充和中断切换](delivery-switch.md)在两批各完成 36 次。预检时离开不派发，回执迟到时仍只写原目标一次，两个同号会话各自保留输入。中途撤权和用户发起切换分别判读。

[工程上传中途切换](upload-switch.md)在首件已落盘、回执未交给浏览器时切换会话。首件只在原目录，未上传第二件，两会话各自保留草稿。WebKit 触摸在六项检查后出现页面尺寸错误。另见[草稿恢复提示](../../issues/INT-052.md)，窄屏在错误时看不到提示，手动重试仍能恢复文字。

### 5. 人工交互与操作核对 · 部分验证

`interaction-mcp interaction-writeStdin interaction-popup panels-forms` 在[审批和结构化问答](extended.jsonl#L51)核对表单、对端及原生结果。`interaction_forms_pair.mjs:237,364–374` 检查组字中 Enter 不确认。[双端驱动](clients.jsonl#L1)的 `interaction_pair.mjs:360–458` 与 `interaction_pair.py:73–82,121–130` 核对卡片、回执、撤销与过期时原生回应序列。

[异步问题服务对照](service-C.json#L143)的 `test_rust_async_cards.py:288–306` 在结果未知后重复提交同一操作，原生次数不增加。核对前的新操作返回 409，核对后明确重试只增加一次。[两台浏览器独立补测](answer-uncertain.md)在两批各完成 6 次。重连后原题、红点及原编号仍在，核对前选项锁定，新的提交被拒。取消核对没有写入，确认一次后两端能继续答题，原记录保留。第 1 项的新题恢复和第 4 项的跨目标回执仍未通过。

### 6. 方案、计划、目标 · 未通过

`limits stages plan-order` 核对 [500/501 项、4,096/4,097 字符、总计 200,000 字符及超限](core.jsonl#L9)、[当前与上次](core.jsonl#L12)、[空表保留和折叠](core.jsonl#L20)。非法上报保持原清单和确认时间。[换轮对照](service-C.json#L1363)的 `test_rust_plan_history.py:255–274` 核对重复提交共用回执，换轮保留上次计划并拒绝旧指令。另见[重启后的计划读取](inheritance/report.json)、[目标创建与恢复](goal-flows.jsonl#L4)和[父子导航](extended.jsonl#L70)。

从 Plan 生成、修订再回普通模式，`initial-wait` 在没有首份清单时[真实等待 60 秒后只读重查](initial-wait.jsonl#L7) 6/6。已有计划时，[重报](core.jsonl#L16)和[超时场景](core.jsonl#L21)在 `fe11_report_pair.mjs:172` 未等到提交状态，[同轮提前解锁](early-end.jsonl#L3)对应 INT-001。原脚本未进入第 245 行后的重新生成确认。[独立确认专项](regenerate.md)验证取消、一次追加、空表和替换，并再次复现提前解锁。另有[目标旧错误和澄清后仍锁定](goal-clauses.jsonl#L2)，对应 INT-028、034。

**INT-048** 的 `goalretain-early` 在重接后编辑、退出 Plan、同一会话出现新目标时，[观察到四次目标读取](goal-traces.jsonl#L2)，[目录随后同步仍找不到新稿](goal-retention.jsonl#L2)。该行退出码为 0，`passed=false`。等目录同步后再操作的 `goalretain-synced` [通过](goal-retention.jsonl#L3)。复验要保留新稿和冲突提示、禁止目标写入，另核对重新生成、换轮后旧回执乱序到达及同一服务重启。

### 7. 设置、通知与排序 · 未通过

`appearance-settings order-settings menus` 验证 [H016/H114 首次保存](settings-legacy.jsonl#L1)、[对端、刷新和重新登录](core.jsonl#L10)。[主线 ASGI 检查](direct.md#L20)确认省略静音字段时保留已有静音。[通知服务](service-C.json#L1171)的 `test_rust_notifications.py:48–63` 验证分设备保存、冲突和退出清理。[多目标单测](../../comparison/001/units/python.tsv#L804)检查第二目标修订过期或撤权时整次拒绝。`ranks-seen` [延后排序回执时已读检查](ranks.jsonl#L13) 6/6。键盘与触摸分测，INT-039 的 [Chromium 触摸原输入失败](ranks.jsonl#L20)，[按实时坐标与请求配对](ranks-confirm.jsonl#L2)通过，仍需核实真实触摸滚动时的落点与最终顺序。

**INT-006** 的 `prompts` [首败](core.jsonl#L13)后，`prompt-server` 用[两端真实响应](prompt-server.jsonl#L2)核对首端 PUT 成功、另一端 409 后重读。两端等待期间后写的文字均丢失，聊天草稿保留。复验应确保新输入与焦点保留，只有再次主动保存才产生下一次 PUT。

### 8. 模型、用量和独立终端 · 未通过

[补查终端限制和计时](terminal-states.md)用主线 ASGI 路由、模拟时钟和内存替身核对 T07 与 T08，七项得到预期帧和清理结果。

[A 单文件模型目录](models.json)的 H065、H097 正常两页各返回两项，重复游标均 409。加入空字符串名称时，两接口都返回三项，含一项空名，INT-036 待确认过滤定义。[用量](service-C.json#L2295)与[模型设置](service-C.json#L1121)的服务对照分别见 `test_rust_usage.py:90–120,201–216` 和 `test_rust_models.py:106–117,136–153`，核对双端共享只读额度、无隐式写入、同操作回执及退出后拒绝迟到修改。

[Python 终端](channels-C.json#L261)核对面板、检查、粘贴及实例替换。`test_rust_terminal_input.py:188–203` 核对同一 PTY 调整至 133×44，对端退出后原端仍能输入。`test_rust_terminal_browser.py:184–202` 核对准确输入及重载不重复粘贴。[Firefox 首轮](channels-C.json#L10)在合成粘贴中断，补足模拟事件数据后[五项通过](channels.md#L19)。独立实例重开与结束在原工程[跳过](../../comparison/001/units/python.tsv#L896)。仍需真实剪贴板及页面切号后恢复、关闭时不向错误目标重发的联合证据。

### 9. 系统及运维 · 部分验证

[版本服务对照](../../comparison/001/versions/receipts.json)的 `update_flows update_polling update_binding` 取 C 对应的 Python 侧，共 22 个场景、35 次浏览器 POST、17 个合成任务。已核对授权、轮询、操作号、回执丢失及重启识别。[首轮缺浏览器后复验](../../comparison/001/versions/README.md#运行证据)与合成状态分开保留。A 的模拟页面另有 [10 个短场景](../../comparison/001/versions/extra/README.md)和 [6 个边界](../../comparison/001/versions/extra/A-limits.json)，首次侧栏操作中断后单独复验。W24-781 再次保存被拒时保留勾选，但[旧成功提示与错误并存](../../comparison/001/versions/extra/A-other.json#L31)。

还需真实服务冲突时冻结草稿、回读再确认与超时后按原操作核对。单文件 [`version`](maintenance.json) 和[维护脚本静态检查](local-helpers.json)未涉及安装。实际安装、恢复和回退归联调 09。

## 负载与可用性

[模拟负载](load.json)中 Chromium 桌面三个样本的 2,000 行全显中位数为 9,664 ms，拖动帧间隔 P95 为 1,666.2 ms。发送 100 条并测一次结果未知共 101 次写入，渲染与回显 P95 分别为 31.4、110.2 ms。长消息锚点、切换后的堆和监听器、请求数见[采样说明](performance.md)。[工程预算](quality.json)中完整 dist 为 3,334,716 / 3,400,000 字节。视口与可用性 14/18，三内核关闭弹层返回焦点及 Chromium 双倍缩放保存后焦点复测仍失败，见 INT-019、020。模拟浏览器数据不外推至真机或长期运行。

## 最小复验入口

使用[批次环境](../../../integration/README.md#还原已有批次)中的 `pins=integration/batches/001.json`、已核验的 `matrix` 和全新私有 `space`。以下选项对应上文场景名。复用[运行与汇总函数](../../../integration/README.md#扩展场景与回环检查)的定义，逐次另取目录。每次自动增加 `clients`，保留非零退出和失败行，汇总成功只代表记录完整。

```bash
six=(--groups A --engines chromium firefox webkit --views desktop touch)
desk=(--groups A --engines chromium --views desktop)
run_matrix_probe a01 "${six[@]}" --cases events competition coalesced pending-dismissal
run_matrix_probe a02 "${desk[@]}" --cases registry-account registry-administration registry-members registry-links
run_matrix_probe a03 "${six[@]}" --cases creation-paths activity-history activity-earlier
run_matrix_probe a03-history "${desk[@]}" --cases history-spec
run_matrix_probe a04 "${desk[@]}" --cases detached receipts capability-receipts-distinct uploads delivery-scope-session delivery-scope-permission
run_matrix_probe a05 "${desk[@]}" --cases interaction-mcp interaction-writeStdin interaction-popup panels-forms
run_matrix_probe a06 "${desk[@]}" --cases limits stages plan-order report timeout
run_matrix_probe a06-wait "${six[@]}" --cases initial-wait
run_matrix_probe a06-draft "${desk[@]}" --cases goalretain-early goalretain-synced
run_matrix_probe a07 "${six[@]}" --cases ranks-seen ranks-receipt ranks-session
run_matrix_probe a07-edit --groups A --engines chromium --views touch --cases prompt-server
```

服务对照复用[独立服务函数](../../../integration/README.md#服务对照)，脚本会分别运行两侧，仅取其中的 Python 证据。通知投递需本地隔离容器。模型单文件入口[固定运行四组](../../../integration/README.md#服务方法与模型目录)，只读 `groups.A`。纯模拟补查的输入目录见[版本场景](../../comparison/001/versions/extra/README.md#重放)。这些命令说明后续复验方法，未在本次核查中执行。

```bash
service_lab a01-ref --pair C --jobs 1 --suite push_delivery
service_lab a02-ref --pair C --jobs 1 --suite manual_stop --suite account_transition --suite saved
service_lab a05-ref --pair C --jobs 1 --suite async_cards
service_lab a06-ref --pair C --jobs 1 --suite plan_history
service_lab a07-ref --pair C --jobs 1 --suite notifications
service_lab a08-ref --pair C --jobs 1 --suite usage --suite models --suite terminal_browser --suite terminal_input
python -EsB integration/models_lab.py "$pins" "$matrix" "$space/models" "$space/models.json"
service_lab a09-ref --pair C --jobs 1 --suite update_flows --suite update_polling --suite update_binding
python3 -EsB integration/version_probe.py "$HISTORY" "$BROWSERS" "$space/a09-ui" --groups A
python3 -EsB integration/version_probe.py "$HISTORY" "$BROWSERS" "$space/a09-limits" --groups A \
  --cases blocked-save blocked-actions late-check late-install late-save late-read
```
