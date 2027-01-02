# 018 原版 Web 六项 P1 专项

2027-01-01 · 批次 `6a8307a74bd44900a0c20c5c0cc4cd73` · [固定来源](../../../integration/batches/018.json) · [017 原判](../../issues/review.tsv) · [017 成对原始记录](../017/priority.jsonl) · [017 提前结束](../017/early.jsonl)

核对主线 [7f3838dd](https://github.com/wanguo99/codex-rc/commit/7f3838dd3a48a66d7dc56fe202da5fa3c5da6d74) 的修订，实际装配主线 `69cb0b49`、前端夹具 `964504b3`、Rust `974c4124`、联调装配 `060e72cb`。本次复验入口和导出器见 [d2a04cd9](https://github.com/wanguo99/codex-rc/commit/d2a04cd986efb6e82afe89d5243494cb1be1e08b)，入口摘要分别为 `4c708c37a1b1`（原输入）、`b79149d1b953`（反向），公共执行器 `c33f835506ac`。A 从固定 Python 源码启动，C 启动已校验的 Rust 程序。两者使用各自构建的原版页面。独立合成身份、回环 HTTPS/WSS、测试库、合成 SSH 和原生服务。桌面 1360 × 840、模拟触摸 390 × 844。双设备用例触摸组保留另一台鼠标设备。没有对真实用户会话、实体手机、外部 SSH 目标或部署环境操作。

[原输入](../../../integration/priority_018.py)保留三种内核和双视口，每组合先跑六个双端先导。只从 017 提取已审过的断言名称与顺序，每次重新执行并检查当前回执、资源与设备。附加的[反向输入](../../../integration/priority_018_controls.py)只在临时目录里调整经摘要核对的夹具，使用 Chromium。保留首轮、反例和复测的独立记录。以下场景按照实际执行范围判断，未取代新前端 B、D 的验收。

| 原项 | 固定场景和判据 |
| --- | --- |
| INT-001 · F12-021、F18-113 · W19-349、356、358、778 | `report` 确认方案及修订。新轮收到有效阶段清单后才解锁，同轮追加时原报告仍在，阶段不变的新报告由编号区分。重新生成取消无写入，空清单保留旧进度，再试核对有效替换。6 条 H096。`timeout` 再加一条同轮消息，按原 72 秒限时等待实际至少 60 秒，核对同一设备、目标、代次和会话的 H088、进度、草稿及解锁，H096 恰好 7 条。A 的 `early-end` 专为复现旧误判，不能给通过。独立的 `early-current` 使用相同 4 条消息，同一轮 H086 仍活跃，手动刷新 H088 后仍无新报告，更新与重新生成均锁定，草稿保留。 |
| INT-002 · F15-058 · W18-490 | `coalesced` 暂缓两个设备的真实空 H070，先收空 H091 和新版本 WSS，然后才放行。核验新题可见且旧题不复现，双方可关闭，每次由一人显式点击，2 次 H092。另以 `hold-detail` 暂缓空 H091，先交付空 H070，再观察新 WSS、同键新内容与最终状态。 |
| INT-004 · F12-005、032 · W17-072、086 | `detached` 使用 5 种 H086 浏览器副本逐步注入拒绝条件。缺输入版本、模式变化保留输入。不可发与待办状态未知各留一条预览。未接入时核对警告与三条原文、重发入口全部隐藏。暂缓的真实控制响应恢复后，原文各仅一条，点击第三条只出现确认。取消后保留新草稿。H096、原生发送和回执查询均为零。此输入没有执行真实撤权或确认重发。 |
| INT-004 补充 · W15-110、W17-123 | 原夹具 `delivery-scope-binding` 先把两个不同目标的同名会话各发一条，暂缓 H045，通过合成所有者实际改配置再核验。旧回显与草稿撤下，未决操作保留，另一个目标不受影响。`delivery-scope-epoch` 手动断开后轮换临时凭据，校验新代次和两种目录，旧回显不跨代，原草稿只能手工恢复。两种输入各 2 条 H096，后续没有重发。覆盖未知回显，不能作为已失败预览在代次变化时的直接证明。 |
| INT-005 · F12-007 · W17-078、139 | `receipts` 使用同操作号，`capability-receipts-distinct` 使用不同号。同一原始会话号下按两个目标隔离。第一目标 H068 的真实响应暂缓消费，在手工打开记录前观察 2.5 秒，确认第二目标独立自动读取。手工 H069 只清除第二个待核对记录，首个请求未取消，第二目标新草稿保留。2 次 H096、1 次 H069，两个合成端各严格核对 1 次原生请求。`hold-beta-same`、`hold-beta-distinct` 对调目标顺序。 |
| INT-034 · F18-113 · W19-777、358 | `task-views-start` 和 `task-views-steer` 分测开始与追加。先送达澄清正文和已结束目录，再放行真实 H096 回执，H086 空闲、输入版本改变，H088 仍无新清单，提示实际结束并解锁，保留草稿。两者各 1 次原生调用。`receipt-first-start`、`receipt-first-steer` 先交付回执，确认活动轮等待并锁定，再发澄清与结束，核对空闲、答复版本、输入版本、原会话详情和无重发。 |
| INT-047 · F15-058 · W18-490 | `pending-dismissal` 两台设备各核本地版本。暂停首次显式关闭，题目已修订时旧请求被拒绝，重新点击才关闭。两端完整退场后同键新题自动出现，继续核对修订和撤下。4 次 H092，依次为 409、200、200、200。与 INT-002 均要求原生异步回答数为零，另由双端先导核对正常交互。 |

## 当前候选

**A 原始输入 60/60，C 原始输入 59/60。C 的失败保留，第二次原样复测通过。** 额外检测证明旧测试可能误取同地址的旧回复。首次失败、人工干扰、同条件复测不能合成一次完整通过。建议下轮用已修订的请求归属再验新候选，六项暂不据此自动销号。[分组摘要与行号](priority-runs.json)列明每次运行及工具、原始记录和对外记录摘要。

| 回执 | 输入与结果 |
| --- | --- |
| [C 原输入](priority-C.jsonl) | 6 个先导完成，54 个目标场景中 53 个完成。Chromium 触摸 `report` 第 5 条 H096 后未完成。6 个 `timeout` 均完成，末次 H096 到最后一条 H088 的请求间隔 60,034～60,076 ms。 |
| [补充输入 1–26](priority-controls.jsonl) | A 12/14、C 10/12。4 条 `hold-detail` 都未形成预设的迟到条件，另见下方诊断。A 的两条 `early-current`、A/C 对调后各 4 条回执及各 4 条先收回执再结束的澄清全部完成。 |
| [补充输入 27–38](priority-controls.jsonl) | A、C 各 6/6，含两条先导、两条配置修订与两条代次变化。 |
| [补充输入 39–42](priority-controls.jsonl) | A 先导 2 条完成。旧 `early-end` 的两条在原第 148 行等待错误终止提示超时，未记录以往的 gap。它们保留失败，只有 `early-current` 的正向检查能证明同轮仍在等待。 |
| [诊断与复测](priority-order.jsonl) | 19 条中 16 条通过。第 1 行先导失败，第 2 行启动超时无报告，第 7 行额外旧读的反例按原判据失败。C 第 14、15 行为同一先导和 `report` 原输入独立再次重放，均通过。 |

[A 原输入](priority-A.jsonl)首轮 `f12a302a` 共 60 项，6 次先导和 54 次目标场景均完成。所用内核为 Chromium 158.0.8127.18、Firefox 159.0 和 WebKit 27.2。6 次真实等待均在原窗口内完成，末条 H096 到最后 H088 的请求间隔 60,107～60,142 ms。12 次同号与异号对照均有 1 次第二目标独立读取，第一目标未取消。

[页面模拟](priority-web-A.jsonl) 18/18，三套分别为 2、8、8，无跳过。撤权、离线和代次变化都发生在初次合成失败后、明确重试前，原始写入数始终为 1。代次核验失败时旧预览消失，恢复同一代次后重试入口重现，独立草稿保留。计划控制只改变输入版本或只改变最后答复版本时仍保持等待。确认被其他轮替换后解除上轮等待，不能误报正常结束。这批模拟没有启动真实服务。

## 历史对照

| [017 台账](../017/priority.jsonl)每组 6 条 | A | C |
| --- | --- | --- |
| `coalesced` | 6 条 W18-490 未完成 | 6 条 W18-490 未完成 |
| `pending-dismissal` | 6 条 W18-490 未完成 | 6 条完成，[010](../010/priority.jsonl) WebKit 桌面曾有 1 次差异 |
| `detached` | 6 条 W17-086 未通过 | 6 条 W17-086 未通过 |
| `receipts` | 6 条没有独立自动读取 | 6 条没有独立自动读取 |
| [不同操作号](../017/browsing.jsonl) | 6 条完成 | 6 条完成 |
| `task-views-start` | 6 条 W19-777.start 未通过 | 6 条 W19-777.start 未通过 |
| `task-views-steer` | 6 条完成 | 5 条完成，Chromium 桌面 1 条停在登录 |
| `report`、`timeout` 各 6 条 | 各 6 条已完成 W19-349，随后在第 172 行超时 | 各 6 条完成 |

[旧误判专例](../017/early.jsonl)仅适用于 A，Chromium 桌面与触摸均曾确认界面过早结束。[绑定及换代对照](../017/delivery.jsonl)在 A、C 各自每场景 6 条完成。017 与 018 对应的计划、问题、预览和操作回执测试关键文件逐份比较无源码差异。017 的具体失败行和登录中断均不随新结果更改。

## 本轮中断与对照

[新增时序入口](../../../integration/priority_018_order.py)只改临时测试夹具。保留原浏览器等待和服务端原生校验，区分后续观察、受控干扰与手工重试。下列毫秒均相对于当前浏览器运行，各轮不能直接拼接。

### C · INT-001 关联的 H088 同地址响应

首轮 `ef3a766d` 的 Chromium 触摸 `report` 在 W19-357.invalid 停止。第 5 个 H096 为 106 号，22,429 ms 收到 200。随后两个 H088 中 110 号收到 200 后取消，111 号 22,466 ms 收 200，120 号则到 27,973 ms 才收 200。按脚本顺序，此时已见空清单错误，更新按钮可用，上一份计划未变。接着检查错误内容、非空新报告编号、5 次发送和重新生成可用，复合断言失败。第 6 个 H096 与最终替换均未执行。原始轨迹未包含响应正文或具体取用的请求编号，不能断言当次读取了哪条。

原条件复测 `ae9e9379` 的 `report` 先有 H027 和 H028 同时失败，之后两者都收到 200，未观察到 H020。Node 超时且未输出报告，尚未到达计划操作。原始 `selectActive` 在登录前登记目标等待，登录失败可同时触发另一个未处理的等待。新入口在创建等待时接住拒绝，到原读取点再抛出，不扩大时限。后续正常运行不能确定当时登录中断的根因。

`INT018.invalid.` 后六位依次表示请求是否在信号之后登记、是否含空列表提示、编号是否存在、是否有别于旧编号、累计发送是否为 5、重新生成是否可用。原条件分项观察 `e5bccb3c` 得到 111111。反例 `36b7a837` 在触发空清单之前增加一次同一计划的手动刷新，仍使用旧方法按地址取第一条 H088。121 号先于空清单读取，131 号更晚发起，错误提示已显示，结果为 001011。旧判据在 W19-357.invalid 失败，H096 共 5 次，第六条未执行。这证明原夹具能够把前一次响应判作当前动作的结果，无法还原首轮具体响应内容。

严格匹配轮 `ccfe7a87` 保留相同的额外手动刷新，仅将 H088 限定为动作登记后发出的请求对象。原地址、设备、范围和状态核对不变。触摸视口中 117 号是刷新，128 号晚于信号，结果 111111，继续发送第六条 H096 并完成有效替换。没有根据期望结果过滤正文，也没有延长 18 秒读取时限。

[合成超时反例](../../../integration/test_priority_018_order.py)另在无网络的 Node 进程验证。如果登录仍未结束时目标等待提前拒绝，旧写法会在下个事件循环前提前退出。同步登记拒绝处理后，原错误对象回到原读取点。该反例未覆盖注册表内部所有异常，也不证明实际登录中断的原因。

### C · 先导 FE7-reconnect

原条件复测同轮的先导在 FE7-read 后失败。第一端 WSS 于 5,814 ms 关闭，6,100 ms 仍发起 77 号 H091，7,914 ms 新 WSS 建立，7,964 ms 已结束检查。新连接后没有 H091，旧脚本只要求断开前后的回复总数增长，离线期间的数据也可满足。此后拒绝、重放同步与过期反例均未完成。对照[其他独立先导](paired/paired.jsonl)时，`cae4fee5` 和 `557ae746` 的同输入均完成，均不能覆盖本次失败。

诊断轮 `e5bccb3c` 按请求对象匹配，在新连接已订阅同目标、代次及会话后才接收相同设备的新 H091。首端 5,599 ms 关闭，5,886 ms 有 78 号旧读取，7,701 ms 建立新 WSS，8,886 ms 发起新的 107 号读取。原 14 秒观察窗内取得新详情、同审批版本、待办和可用的拒绝入口，随后仅通过第二端显式操作拒绝并完成同步。`INT018.reconnect.1` 表示观察到抢先返回的详情，末位 0 表示未观察到。原失败时缺分项观测，无法确认是哪一个可见或版本条件未满足。首轮 `ef3a766d` 联调先导还有单独现象。第二端 2,176～2,177 ms 记录 6 条控制台错误，首轮 H042 同时取消，随后 H042 收到 200。未记录具体错误内容，不能一概归为预期拒绝。

### A/C · INT-002 暂缓空详情

首批 `5630c815` 和 `d36ec61a` 的 `hold-detail` 在 2 个组合 × 2 个视口均未形成预期的迟到条件。第一个显式关闭 H092 已返回 200。第二端 A 的 93 号 H070 返回 200 后，96 号 H091 在桌面和触摸分别间隔 2 和 5 ms 被取消。C 对应 98 号和 101 号，相隔 5 和 4 ms。两个客户端都未进入新版本确认。原报告中的 login 是首个具名检查之前的默认标签，实际 `interaction_pair.mjs:28` 的 14 秒条件等待结束。四条都按失败保留。

`detail-joined` 同时取得原服务空 H070 和空 H091，先交付空 H070，再在更高 WSS 修订到达后交付 H091。未替换接口内容、设备或签名。仍须旧题不再出现，新题在双方可见、可关闭，两个关闭请求且原生答复为零。首个 C 触摸对照 `e5bccb3c` 完成全部 8 个检查。另按桌面和触摸复测 C `ccfe7a87`、A `94c05bf4`，四条都核对新题及最终原生次数。

## 判读

[导出器](../../../integration/priority_018_results.py)调用[公共校验](../../../integration/replay_evidence.py)重查原报、已固定服务与前端文件、轨迹摘要、执行顺序和退出状态。以 `batch`、`run`、`attempt`、`group`、`case`、`engine`、`view` 定位。仅 `state=passed` 且 `verified=true` 满足本次补充核验。历史反例预期超时也保持失败。没有执行的断言不能据此追认为失败或通过。

- `checks` 为已记录标签。`unconfirmed` 为没有相应完成证据的标签。后置原生核对须同时看测试退出与独立回执。未取得报告时没有补写标签。
- `http` 为相关请求按响应码计数。收到响应头后失败另加 `-failed`，未收响应标为 `pending`，失败标为 `failed`。`writes` 只列 H069、H092 和 H096，依次为请求相对毫秒、设备、请求序号、接口、响应码及失败相对毫秒。相同地址并行请求按设备与序号关联。其他写入仍受原夹具约束。
- `frames` 为 WSS 帧数，实际修订、草稿、呈现与同步由场景断言核对。整页 `errors` 的控制台计数不能自动归为页面异常。`signals` 按原顺序保留控制台、窗口、连接异常和网络失败或 HTTP 400 以上请求的记录。每条开始依次为相对毫秒、设备、事件，网络事件附请求号以及可用的接口或状态码。时间相邻只用于定位，无法证明控制台和某个请求之间的因果关系。失败轮与部分诊断轮另列 `sequence`，保留相关接口与 WSS 建立、关闭的时序。`lastMessageToDetailMs` 为第 7 条 H096 发起到最后一条 H088 发起的时间，不替代同一清单与实际等待的脚本核验。`held` 标识暂缓目标，`secondAuto` 单列操作记录打开前的第二目标自动读取，`heldAborted` 标识人工核对是否取消首个读取。公开记录不含正文、请求载荷和设备或账号标识。
- [原版页面专项](../../../integration/priority_018_web.py)单独按固定名称核对 18 项主线 Node 用例。网络隔离、模拟 API、Chromium。覆盖 INT-002/047 两种索引顺序、INT-004 撤权或离线或错代次各 375 和 1280 宽、未接入预览、INT-005 同操作号、计划切换和 7 种晚回执，包括只改变输入版本或只改变答复版本。核对 TAP 数量、名称、顺序、跳过项与退出码，单独统计。

## 重放

按[锁定环境](../../../integration/REPLAY.md)设置 PY、已核验矩阵 M 和私有父目录 D。每次使用空白子目录。示例用 A，改为 C 时从反向参数中去掉 `early-current`，且跳过 A 独有的页面模拟和旧反例。每次直接检查运行和导出退出码，保留原目录。复测仅缩减组合或场景时使用 `--profile repeat`，保持其他输入不变。

```sh
umask 077
P=integration/batches/018.json
G=A
"$PY" -EsB integration/evidence.py "$P" "$M" "$G"
"$PY" -EsB integration/priority_018.py "$P" "$M" "$D/full-$G" --groups "$G"
"$PY" -EsB integration/priority_018_results.py "$M" "$D/full-$G" "$D/full-$G.jsonl" --group "$G" --profile full
"$PY" -EsB integration/priority_018_controls.py "$P" "$M" "$D/controls-$G" --groups "$G" \
  --cases early-current hold-beta-same hold-beta-distinct receipt-first-start receipt-first-steer hold-detail
"$PY" -EsB integration/priority_018_results.py "$M" "$D/controls-$G" "$D/controls-$G.jsonl" --group "$G" --profile controls
"$PY" -EsB integration/replay.py "$P" "$M" "$D/scope-$G" --groups "$G" --cases delivery-scope-binding delivery-scope-epoch --engines chromium --views desktop touch
"$PY" -EsB integration/priority_018_results.py "$M" "$D/scope-$G" "$D/scope-$G.jsonl" --group "$G" --profile scope
"$PY" -EsB integration/priority_018_web.py "$M" "$D/web-A"
"$PY" -EsB integration/replay.py "$P" "$M" "$D/legacy-A" --groups A --cases early-end --engines chromium --views desktop touch
"$PY" -EsB integration/priority_018_results.py "$M" "$D/legacy-A" "$D/legacy-A.jsonl" --group A --profile legacy
```

C 专项独立执行。前两条对应原入口运行和证据重查，重试必须使用新的输出目录。原命令复测使用 `--profile repeat`，三个分项诊断使用 `--profile order`，后者另核时序入口摘要。受控旧读取 `report-extra` 仍应以非零退出。

```sh
"$PY" -EsB integration/priority_018.py "$P" "$M" "$D/repeat-report-c" --groups C --cases report --engines chromium --views touch
"$PY" -EsB integration/priority_018_results.py "$M" "$D/repeat-report-c" "$D/repeat-report-c.jsonl" --group C --profile repeat
"$PY" -EsB integration/priority_018_order.py "$P" "$M" "$D/order-observe-c" --groups C --cases report-observe detail-joined --views touch
"$PY" -EsB integration/priority_018_order.py "$P" "$M" "$D/order-extra-c" --groups C --cases report-extra --views touch
"$PY" -EsB integration/priority_018_order.py "$P" "$M" "$D/order-bound-c" --groups C --cases report-bound detail-joined --views touch desktop
"$PY" -EsB integration/priority_018_results.py "$M" "$D/order-bound-c" "$D/order-bound-c.jsonl" --group C --profile order
```

A 的双端空详情补验如下。

```sh
"$PY" -EsB integration/priority_018_order.py "$P" "$M" "$D/order-joined-a" --groups A --cases detail-joined --views desktop touch
"$PY" -EsB integration/priority_018_results.py "$M" "$D/order-joined-a" "$D/order-joined-a.jsonl" --group A --profile order
```

各轮导出器的标准输出是本次原始记录及工具摘要。按 [priority-runs.json](priority-runs.json) 的 first 和 last 行号排列同一文件内的回执，逐行对应原始尝试。保留失败和超时的终态，即使导出器按约定返回非零也不可用复测替代。
