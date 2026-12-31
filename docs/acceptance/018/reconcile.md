# 018 · INT-065 未决操作恢复与拒绝对照

[原问题](../../issues/INT-065.md) · [015 首次失败](../015/reconcile.jsonl) · [016 专项](../016/reconcile.jsonl) · [018 来源及构建](matrix.json) · [逐场核对](reconcile.json)

**018 的 B/D 同号双目标原输入均通过。** 两组各跑 Chromium、Firefox、WebKit 桌面和模拟触摸，12 场均清除旧提示，并保留原未决操作和独立草稿。015 的 12 条首次失败与 016 的专项结果仍按各自来源计。关联 [F12-032](../../product-inventory/features/F12.md#f12-032)、[F23-045](../../product-inventory/features/F23.md#f23-045)、W17-086、W21-007。这里仅验预览恢复、失败和切换相关行为，不据此推算整个功能的覆盖率。

| 输入 | B | D | 单场实际消息写入与合成原生调用 |
| --- | ---: | ---: | --- |
| 双目标原输入 `reconcile` | 6/6 | 6/6 | H096 一次。第一目标 start 一次，第二目标零次。服务回读为 unknown 且未核销 |
| Chromium 明确重试 `delivery-retry-pointer` | 2/2 业务，1/2 无控制台错误 | 2/2 | 首次 H096 明确拒绝。确认后第二号 H096 成功，只有第二号 start 一次 |
| Chromium 新轮抢先 `delivery-retry-replaced` | 2/2 | 2/2 | 一次 H096 明确拒绝，无第二次 H096，start 零次 |
| 双设备先导，按两次运行分别计 | 6/6、2/2 | 6/6、2/2 | H092 依次 200、200、409、200。过期回执拒绝在预期内，保留先导的控制台及请求失败信号 |

所有表中业务场景的 H069 和合成原生 `turn/steer` 均为零。明确重试与新轮抢先两项独立业务对照不含 Firefox 和 WebKit。

12 场双目标输入共见 H045 138 次、H067 110 次、H086 110 次、H068 43 次、H096 12 次，均收到 HTTP 200。真实 H068 逐场 3～4 次。核对时按目标和操作号匹配，不使用全程第几次读取定位。未见错误响应、请求失败、控制台或页面错误。H086 的 403 和 H068 的拒绝都是浏览器内交付副本。原始请求没有返回这两项拒绝。

另列偏好写入。双目标原输入中，B 的两个 Firefox 输入和 D 的 Chromium 触摸输入各有一次 H074 在记录结束时仍无响应。首轮双端先导中，D 除 Chromium 桌面外的五场均观察到 H074 一次 200、一次 409。B 六场 H074 各一次 200。未据此推断偏好最终值或产品归因。

## 额外严查与复测

首次拒绝对照的原业务断言 8/8，附加的无异常判据 7/8。B 触摸明确重试中，H027 和 H028 于 749、752 ms 发出，809 ms 出现一次控制台错误，两个请求在 813、815 ms 都返回 200。H020 登录于 3145 ms 发起，早于两次 H096。首次记录只有错误类别和时序，无法认定来自哪项读取、页面逻辑或环境。没有浏览器崩溃或页面异常，服务核对和原生写入次数均符合预期。

[诊断入口](../../../integration/supplement_018_reconcile_console.py) 沿用原断言，只在临时记录器副本上增加[脱敏分类](../../../integration/upload_018_console.py)。第一次调用遗漏两个显式可空参数，Python 在创建运行目录和启动浏览器前退出。修正后使用全新目录，独立记录 B Chromium 触摸先导和两个拒绝输入。先导只见 API 409。两个业务输入在 842 ms 与 822 ms 各见一次静态资源网络错误，均在登录前。服务拒绝与重试行为均符合预期。该类别也见于[上传专项的独立诊断](upload.md#b-组初始化控制台线索)，不能据此认定每次错误同源。

[资源补采](../../../integration/supplement_018_reconcile_asset.py) 在原先导和两个拒绝输入上进一步记录资源路径摘要及错误码，导出时核对是否来自本组构建目录。本次双端先导仅见预期的 API 409。两个业务用例均未再见静态资源错误，具体文件和错误码仍未知。不得将这轮通过覆盖此前的控制台错误。

原始 `state` 保留夹具退出及业务判定。业务行的 `verified` 另要求没有控制台或页面错误。先导按双端步骤与实际答复次数核对，含预期的 409。一次业务严查不满足就保留该次 `verified=false`。[导出器](../../../integration/supplement_018_reconcile_results.py) 生成独立摘要后退出 1，复测不会改写首测。建议保留 B 登录前静态资源线索，未确认产品根因。四次运行中 18 个先导与 24 个业务输入均完成原断言。24 个业务输入的附加严查通过 21 个，含 4 个重复诊断输入。

## 输入及边界

固定 [018](../../../integration/batches/018.json) 的 B、D。取两组各自的 HTTPS 页面，检查静态文件及压缩资源。B 用主线 `69cb0b49` 的 Python 服务源码和新版 Web `964504b3`，B 单文件仅验生成凭据及摘要。D 启动后端 `974c4124` 的 Rust 单文件，加载本组同版页面。全部在独立网络、临时目录和测试账号下串行执行，使用合成 SSH 目标及原生协议对端。桌面为 1360 × 840 鼠标，窄屏为 390 × 844 模拟触摸。未使用真实手机、用户会话或生产数据库。

[双目标入口](../../../integration/supplement_018_reconcile.py) 沿用 016 原断言，在同一次执行中保留[逐项检查](../../../integration/review_016_detail.py)。测试副本绑定 018 的浏览器记录器。D 显式传入 Rust 程序，要求 H086 串行能力和 H096 跟随当前轮。每场最终回读服务记录，并按目标计数 `turn/start` 与 `turn/steer`。不改候选程序或交付资源。

1. 两个已授权目标有相同的原生会话号。只给第一目标发送一次。确认 H096 对应的操作为未知，输入新草稿。等该次发送之后的目录和后续控制读取都完成。
2. 手动核对须收到正确目标、代次、会话的 H086，包含原操作的 H067 和目标可管理且在线的 H045。先标记等待，再将浏览器收到的 H086 副本改为 403。旧预览撤下，保留未决入口和新草稿，禁止发送。核对按钮恢复可用时再次检查。
3. 再核对时暂缓正确的 H068。等待期间不能重复核对或发送。交付真实未知回执后，分别确认保留未决定位、草稿、禁发和核对入口，预览只有一份，按钮可再次核对，无额外发送或人工核销，旧拒绝提示清空。继续执行原联合断言 `FE13.guard.restored`。
4. 仅将浏览器收到的同一 H068 副本改为明确拒绝，检查显示未执行和失败入口，独立草稿仍在。切到同号第二目标，原预览、错误、核对入口和草稿均消失。服务再读第一目标的原操作，按发送编号核对来源和未核销状态。

[真实拒绝对照](../../../integration/supplement_018_reconcile_denial.py) 使用该候选的单目标 FE11 用例。暂缓首次 H096 发出，在合成原生端建立阻塞题，确认实际待办读取后放行请求。核对服务返回 HTTP 200 且相同操作编号的业务状态为 `rejected`，显示“操作未执行。”和失败气泡。撤走问题后不得自动发送。输入独立草稿，先取消重试再明确确认。

- `delivery-retry-pointer` 要求重试核对最新输入版本、使用新操作号、明确空闲轮次、去掉 `followCurrent`，在原气泡上恢复并保留草稿。
- `delivery-retry-replaced` 在确认后的预检完成前接入另一轮，须提示重新核对，保留原失败和草稿，禁止第二次派发。与[先前 B](paired/paired.jsonl)、[先前 D](extras/paired.jsonl) 的 Chromium 桌面输入重复，在这里单列写入和原生编号复核，不增计不同交互数。

## 证据与复算

`attempts` 依次为双目标、独立拒绝、控制台诊断、资源诊断。按 `attempt + group + case + engine + view` 定位，`checks` 为原顺序。每行记录浏览器版本、耗时（毫秒）、退出码、原报告、错误流和传输记录摘要。保留原始日志于私有运行根。公开件不含账号、操作号、请求参数、凭据或正文。

- `http` 是关注接口按实际网络状态分类的次数。浏览器交付副本不改变网络状态。按设备和请求序号配对，区分无回执、请求失败及已收响应头后失败。
- `writes` 列出 H096 发送、H069 人工核销、H092 交互答复。另在 `auxiliary` 列出 H020 登录和 H074 偏好变更。每条依次为发起毫秒、设备号、请求序号、接口、HTTP 状态、失败毫秒。无相应事件用 `null`。`signals` 保留失败请求、错误响应、控制台和页面异常等时序。
- `native` 仅在业务、写入和服务端次数断言全部通过后输出。若同时出现控制台错误，保留实际计数，并将 `verified` 标为 `false`。双目标数组按 alpha、beta 排列，来自服务侧直接计数和回读。拒绝场景的单元素数组来自原生夹具的完整方法、入参、次数断言，并以实际收到的编号序列摘要匹配浏览器端的预期。外部开始的新轮不算页面发起的调用。
- 双目标与拒绝对照的 `replay_refresh.py` 分别来自 `782ff86f` 和 `f73bb5ba`。变更局限于空白页相关计数与检查，这些输入均不经过该判据。复测沿用后者。两个摘要分开保留，用现行导出器重新核对四次运行的原报告和关联传输记录。

在断网私有测试环境中执行，使用已核验的 018 装配、独立 Python 环境、只读浏览器缓存及未占用的输出路径。保留各次失败目录。以下命令中的 `$PYTHON`、`$MATRIX`、`$BROWSERS`、`$PRIVATE` 均指向本轮隔离资源。重跑将得到新运行号与时序。

```bash
"$PYTHON" -EsB integration/supplement_018_reconcile.py integration/batches/018.json "$MATRIX" "$PRIVATE/full" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconcile_denial.py integration/batches/018.json "$MATRIX" "$PRIVATE/denied" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconcile_console.py integration/batches/018.json "$MATRIX" "$PRIVATE/console-proof" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconcile_asset.py integration/batches/018.json "$MATRIX" "$PRIVATE/asset-proof" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconcile_results.py "$MATRIX" "$PRIVATE/full" "$PRIVATE/denied" "$PRIVATE/console-proof" "$PRIVATE/asset-proof" "$PRIVATE/reconcile.json"
python3 -EsB -W error integration/test_supplement_018_reconcile.py
```
