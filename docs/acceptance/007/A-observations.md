# 007 · 原版 Web 与 Python 的同批记录

[构建来源](matrix.json) · [按输入查行号](../../comparison/007/pairs/profiles.tsv) · [重放方法](../../../integration/README.md) · [001 九类场景](../001/A-scenarios.md)

使用本批原版 Web 资源、Python 源码、两个浏览器上下文及合成目标。各组的首轮按 [joint.py](../../../integration/joint.py) 固定，额外诊断与原样复测另存。下文仅按 `group=A` 计数，完整文件同时保留先前并行取得的其他组回执，供后续对照。

## 重点交互

[priority](priority.jsonl) 的 A 组先导 6/6，业务 53/102。49 条未通过含 34 个断言、12 个等待超时、3 份夹具或报告异常。17 个场景名各含三内核双视口。

| 场景 | 失败次数 | 对应问题与限制 |
| --- | ---: | --- |
| report、timeout | 各 6 | INT-001，等待提交状态超时。另见[独立重新生成确认](../001/regenerate.md) |
| coalesced、pending-dismissal | 6、5 | INT-002、047。后者仅 Chromium 触摸这次通过，另查[三次诊断](dismissal.md) |
| detached、receipts | 各 6 | INT-004、005。接入改变时的失败入口和同号跨目标自动核对均未满足预期 |
| task-views-start | 6 | INT-034，首条澄清操作结束和回执先后顺序仍需复查 |
| prompts-current | 6 | INT-007，3 次停在直接编辑断言，3 次只保留到 login 分类，不能归结为认证失败。另见[在途编辑](drafts.md) |
| uploads | 2 | INT-029。WebKit 桌面和触摸均完成 66 条检查，末尾记录 resize 类错误各一次，均未拦截请求 |

[WebKit 上传复验](upload-repeat.jsonl)的两次先导通过。桌面 68 条完成，模拟触摸仍在前 66 条后记录一次 resize 错误。继续保留两次首败。若修复，重放附件挑选、切换和最终页面错误检查，分别核对两种视口。该错误本身未证明上传失败或数据丢失。

上表相同输入的失败次数不能相加成不同缺陷数。原生游标回环拒绝、两端竞答、投递、目标补充、目录轮次及创建回执各按本文件内容检查，不扩展到全部业务条件。

```bash
python -EsB integration/joint.py "$matrix" "$raw" priority --group A
python -EsB integration/paired.py integration/batches/007.json "$matrix" "$space/a-upload" \
  --groups A --engines webkit --views desktop touch --cases uploads
```

`joint.py --publish` 校验同套全部适用组后导出，需使用同批已完成的原始观察。上面两个检查发现差异会以非零状态退出。

## 工程文件在途切换

[三内核首轮](upload-switch.json) 5/6，WebKit 模拟触摸在六次检查后报告一次页面尺寸错误，[原样复验](upload-switch-repeat.json)再次出现。两次均走到了原目标首件落盘、切换后中止、没有第二件和草稿复查。见[两批同条件核对](../001/upload-switch.md)。

## 异步题核对

[六次双端实测](answer-uncertain.json)均通过。第一次合成原生调用返回错误。重复同号调用、核对前新号被拒、两端重连、先取消再确认核对，均未新增原生调用。核对后手工重试，原生调用才增加到两次。见[两批逐步核对](../001/answer-uncertain.md)。

## 会话生命周期等 23 类输入

[lifecycle](lifecycle.jsonl) 中 A 的双端先导为 6/6，业务为 126/138。12 次未完成均涉及 INT-003、F09-024 与 H080。

- `history` 六次均在 `FE13.R52.notice` 停止。旧输入期待后续页超时时额外报错。按正式 [W08-121](../../product-inventory/interactions/W08-02.md#w08-121)，此时应解除忙碌且不增加提示。保留旧断言失败，不归为当前定义的回归。
- [history-spec](../../../integration/catalog_spec.py) 取同一脚本，单独改用 W08-121 的预期。三内核双视口都经过静默超时的检查和 W08-119，最后在 [W08-120](../../product-inventory/interactions/W08-02.md#w08-120) 失败。受控的 503 出错后，原游标重读成功时仍有先前的错误提示。该项与旧超时期望分开复验。

这两套输入的首次记录均保留，不用其中一套的成功步骤替换另一套。

## 在途写入与目标编辑

- [发送、补充和中断切换](delivery-switch.json) 36/36。控制读取未结束时切走，不派发新操作。确认回执迟到时只在原目标执行一次。另一个同号会话没有原生写入，来回切换保留各自输入。详见[两批结果](../001/delivery-switch.md)。
- [目标流程](goal-flows.jsonl)的 A 先导 6/6，业务 60/66。`goalflow-early` 在原版重新接入、目录迟到时六次中止于 W19-282.reentry。先等目录的 `goalflow-synced` 六次都通过。结合[独立观察](drafts.md)，INT-048 仍未解决。

## 原版工程的 Firefox 与 WebKit

[跨内核回执](other-A.json)与[Chromium 所在的工程检查](engineering-A.json)分开保存。Firefox 和 WebKit 各自完成 58 项操作测试、18 组浏览器检查、6 项回执测试，均通过。两者的工作台测试分别为 403 通过、3 跳过、0 失败。跳过的是从 `/central/`、`/central/login` 打开的工作台复用和一项 Chromium CDP 触摸动作。

第 97 项手机键盘上方移除附件在本批两个内核均通过。保留 [001 的 Firefox 超时](../001/other-A.json)及[当时的独立复测](../001/attachments-A.json)。此项不能替代工程文件中途切换时的页面异常检查。

```bash
pins=integration/batches/007.json
python -EsB integration/web_lab.py "$pins" "$space/matrix-007" "$space/web-A" A \
  --jobs receipts operations browser workspace --engines firefox webkit
python3 -EsB integration/engineering.py "$pins" docs/acceptance/007/matrix.json A \
  "$space/web-A.json" --web "$space/web-A"
```

## 目标编辑和排序

[目标编辑](goal-edits.jsonl)的 24 场通过，含手工输入、撤回管理条件、预检和方案四种输入。另见[关闭弹窗后复入](goal-reentry.md)的保留范围。五类[排序操作](ranks.jsonl)共 30 场，29 场通过。Chromium 模拟触摸一次止于 W09-241，[同条件复验](ranks-session-repeat.jsonl)完成。和其他组的[差异及分项复查](diagnostics.md#目标编辑和排序首轮)保留原样。

## 目录、活动与工具

[浏览和预检](browsing.jsonl)的 16 个业务输入在三内核双视口均完成。A/B/C/D 每组 96/96，另有双端先导各 6/6。覆盖创建时的目录、补充、目标，活动输出，目录管理与恢复，能力、面板、预检和工具入口。这里的预检与目标创建前的目标读取分列。见[组别选择](../../../integration/joint.py)中的 `browsing`。

## 草稿、偏好和入口可用性

[三内核双视口](draft-and-access.jsonl)每组 6 个双端先导和 42 个业务输入。先导 24/24。A、B 业务各 41/42，C、D 各 42/42。偏好读取超时和设备端的恢复分开建立状态。五类能力输入按过期、拒绝、隐藏、缺失和部分能力记录。

A 的 WebKit 模拟触摸在 `draft` 的 24 个检查点后出现 `FE3.account.scope` 页面错误。[相同条件复试](draft-touch-repeat.jsonl)再次完成到 `FE6.2.noReplay`，两轮都记录 `resize`、拦截数为零。按 INT-029 跟踪。该次失败发生在页面检查，不能将它当成草稿内容丢失证据。手动恢复失败提示的可见性另见 [INT-052](../../issues/INT-052.md)。

B 的 Firefox 桌面 `availability-forbidden` 首次停在 `login`，没有取得业务检查点。[相同条件复试](availability-repeat.jsonl)完成四项。保留首轮，未判为额外权限差距。

## 变更、设置和目标用量

[变更](changes.jsonl)四组各有 12 个业务场景通过，[设置](settings.jsonl)各 24 个通过。两套检查分别包含 24 个通过的双端先导。

[目标与用量](goals.jsonl)共 432 场，双端先导 24/24。业务结果 A、C 各 96/102，B、D 各 102/102。A 和 C 的 `goal-usage` 在三内核和两种视口均停在 W19-700。静默读取失败，切回前台读到目标后旧错误仍未消失。按 [INT-028](../../issues/initial.tsv) 将原版显示与新版分开跟踪，保留已拿到的用量隐藏检查。

[复验](goal-usage-repeat.jsonl)中 A、C 同一位置各复现 6 场。C 的 Chromium 桌面先导另有一次未取得检查点和资源证明。[再起独立环境](goal-usage-control.jsonl)完成 15 个双端检查点，业务仍复现 W19-700。补测不改写首轮。
