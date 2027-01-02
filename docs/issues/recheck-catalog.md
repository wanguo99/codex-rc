# 017 后续触摸与桌面专项复验

2027-01-01 · [原始台账](review.tsv) · [逐次回执](recheck-catalog.jsonl) · [固定来源](../../integration/batches/017.json) · [各组产物](../acceptance/017/matrix.json)

**INT-032 重现并定位到联调脚本使用了会变化的按钮全名。INT-022 有一次实际点击超时，另一次在二次重连前缺失浏览器回执。** INT-066 证明旧配色检查可在保存完成之前通过。INT-011、012、033 保留未再现结论。六项均未用诊断代替正式销号。

## 输入和记录

[原始问题](initial.tsv)与[后续收录](additional.tsv)保持原样。这里仅使用固定 017 的 A/B/D。主线 e1f4650e、前端 622b3061、Rust 7802d126、联调装配 5a19f17b。每轮使用新的临时目录、合成数据和回环服务。A 的附件及 D 的配色使用网络隔离的实际页面与模拟 API。B 的 Python 和 D 的 Rust 成对测试使用隔离 HTTPS、合成 SSH 及原生夹具，触摸为 390 × 844 模拟，Chromium 158.0.8127.18、Firefox 159.0。未接触真实目标或用户会话。

- [回执](recheck-catalog.jsonl)按下表编排，每行独立记录批次、运行、输入和本次结果。成对测试含双设备先导，`runner` 为运行时联调入口摘要，`probe` 为新增测试入口摘要。原用例保留原操作、允许列表、断言和时限，另有公共被动网络观察。不同工具版本分行记录。
- `http` 只列本问题相关请求，字段为相对毫秒、页序、事件、请求序号，末列为接口或响应码。失败可以只有请求或失败事件。用请求序号关联响应。原始 HTTP 内容、页面正文、标识、凭据和服务器输出不进入仓库。
- `checks` 只列实际完成的检查或计数。Failure 标签可能是最后完成的一步，具体停止位置另看行号和传输记录。没有报告、失败后的未执行步骤、复测结果各自保留。原生通过要求末尾严格核对，浏览器退场时的夹具计数不能预告稍后的写入。

| 行号 | 输入 | 结论 |
| --- | --- | --- |
| 1–10 | D 两内核，先导、归档、创建、搜索、草稿 | 10/10 完成 |
| 11–20 | 同组、同顺序，增加分项观察 | 9/10，13 行 Chromium 原归档定位超时 |
| 21–24 | D 两内核，先导和修订后的锁定检查 | 4/4 完成 |
| 25–28 | B 先导和草稿，原条件与分项观察 | 第 26 行点击超时，第 28 行完成 |
| 29–32 | B 先导和草稿，触点观察两次 | 第 30 行完成，第 32 行第二轮断开后无报告 |
| 33–34 | B 先导和草稿，另一次原条件 | 2/2 完成，未覆盖先前失败 |
| 35–39 | D 桌面配色，旧脚本、当前脚本、两种顺序、保存暂缓 | 5/5 完成，暂缓证明旧等待会提前满足 |
| 40 | A Firefox 移动附件分项 | 4 种尺寸全程可达 |
| 41–44 | B 第二次 H075 故障对照，两轮含先导 | 先导均过。旧处理未生成浏览器报告，修订后保留 45 项记录。两个反例均非零退出 |
| 45–46 | B 无故障注入，使用修订后的偏好等待 | 先导通过。第二次 H063 后没有 H075，保留超时与报告 |
| 47–52 | B 增加触点与布局观测，其他条件不变 | 三轮先导及草稿均完成。曾观察到按钮位置变化 |
| 53–54 | A Firefox 原样单附件和全工作台 | 单跑 1/1，整套 415 通过、3 跳过、0 失败。第 97 项完成 |

## INT-032 触摸归档锁定

F10-029、W10-153、W10-160、W10-223/224，H045、H070、H053。[001 首败](../acceptance/001/extended-touch.jsonl)、[006 观察](../acceptance/006/catalog-touch.md)、[010 复测](../acceptance/010/retests/priority.json)与 017 使用分开的记录。[原测试](https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/catalog_batch_round_pair.mjs#L109-L160)在点击前用精确名称选中两项，点击后仍用该名称查禁用。页面按[当前选中行数](https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/rust-frontend/src/features/lifecycle/SessionBatchPanel.vue#L37-L60)渲染按钮名称。

第 13 行 Chromium 的第 143 行等待 10,001 ms 后超时，保留真正的非零退出。此次在原请求放行前采样。按钮仍可见、在文档中且是点击时同一实例，未被其他可访问名称覆盖。确认、关闭、动作及清空都锁定，两行显示提交中，已选和按钮标签都从 2 变为 0。因此按原名查不到禁用按钮。闸门内批次写入及回复均 0。退出清理释放了 1 次，浏览器写入 1 次，夹具退出时记录原生归档 0、恢复 0。失败轮未取得最终回执。Firefox 第 14 行解锁前仍为 2，完整核验通过。

[实例检查](../../integration/catalog_recheck_batch.py)保留点击前精确数量和动作、权限与代次、两项顺序、操作编号、结果及原生后置。仅在写入被暂缓时按动作定位，额外要求点击实例仍可见、未被替换、按钮数量与当前勾选数一致、两行提交中和四项锁定。第 23 行 Chromium 再次读到 0，24 行 Firefox 为 2。两次均各归档 1 批、恢复 1 批，H053 与合成原生操作各自核对，原生归档 2 项、恢复 2 项，最终 2 项在普通目录、归档 0 项。负例覆盖实例替换、未锁、按钮隐藏、计数不符和提交项缺少。问题交联调修订夹具并请前端复核处理期间数量变化的可读性。缺少对应采样的旧失败仍保留历史判定。

## INT-012 搜索及 INT-033 创建

- [目录搜索](../acceptance/010/lifecycle.jsonl)对应 F09-032、W09-020、H045/052/070/080。第 7、8、17、18 行均完成。输入 152 个前置空格、`indexed` 和 1 个尾空格。第 17、18 行输入事件实收 160 字符，长度上限 160。输入到清除旧行 302.1 和 309.0 ms，原判据为至少 240 且小于 1,200 ms。待办与目录预检均通过，动态目录边界重复行合并后唯一，首屏 1 条标题别名，标题及普通目录游标均存在。只改空白后回车未重复查，两路分页、清空和 Escape 均完成。首败缺相同分项，无法归因到特定耗时或目录。
- [创建最终复核](../acceptance/010/priority.jsonl)对应 F10-002、W10-029、H081。第 5、6、15、16 行完成。第 15、16 行单列预检、明确拒绝、警告可见、创建按钮可用、名称和目录保留、仅提交 1 次。合成 SSH 目录首次经原生元数据重查发现链接。按[原生严格顺序](https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/creation_receipts_pair.py#L53-L69)核验两次目录查找和两次元数据，首次拒绝创建 0 次。第二次重新选择合法目录后丢回执，最终只创建 1 次。两次输入分列，不能把后者算进拒绝路径。

## INT-066 系统配色

F21-001～003、W24-006、120～123、214。[015 首报](INT-066.md)缺少同次读取。[aa51dfd1](https://github.com/wanguo99/codex-rc/commit/aa51dfd1b97e75aca5ebf60052890b7141211dcd)已改为直接读取媒体当前值，并在保存后核对偏好及元数据。第 35 行把 015 的原测试文件放到 017 页面夹具运行，36 行运行 017 文件。第 37～39 行在临时脚本中观察第一轮模拟外观保存，仍执行后续深浅往返、固定浅色忽略系统变化、重载和历史偏好恢复。

| 输入 | 选择、媒体与保存顺序 | 同次采样结果 |
| --- | --- | --- |
| 先改系统 | 深色变化 4.1 ms，选跟随 9.5 ms，保存回执核验后 18.2 ms | 偏好 system，媒体、根节点、color-scheme 和 theme-color 均深 |
| 先选跟随 | 选择 8.5 ms，保存回执核验后 21.3 ms，深色事件 41.4 ms | 回执时均浅，随后均深 |
| 暂缓保存 | 原深色断言完成后 33.2 ms 仍只有 PUT 请求，40.6 ms 已核对 200 | 早期下拉显示 system，历史仍为 dark。根与两项元数据已深。回执后历史才采到 system |

时间均相对于各页面观察开始，只表示采样，无法据此判定精确的应用时刻。三次都按原条件核验颜色值并记录随后两帧。能证明旧检查会提前满足，缺少 015 首败当时的事件顺序，不能据此断言那次浅色来自哪一次切换。未测实体设备外框和真实偏好服务，正式收录仍需完整候选复测。

## INT-022 重连草稿

F21-042、W15-095/096、102～105、107、108，H075、H079。[005 首次重连](../acceptance/005/preference.jsonl)在 `draft_pair.mjs:177` 等详情状态超时，[另六次重测](../acceptance/005/draft-recheck.jsonl)通过。017 D 两种内核原样和增加分项均完成。B 在相同触摸输入下有两种中断。

1. 第 26 行最后完成 `FE6.2.disconnect.same`。先前 H075 第 54 号请求已回 200，H079 第 59 号收到 200。随后 H056 第 63 号和 H079 第 64 号都收到 200，约 10 秒后 H079 第 75 号也有 200。无 H096。首个匹配堆栈行 75 与插入公共观察后的 `registry_fixture.mjs` 触摸调用一致。查看[详情轮询](https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/rust-frontend/src/features/connections/useConnectionStatus.ts#L69-L85)，详情开启时有 10 秒刷新。该次没有触点事件，无法确定是哪个控件未完成，不可凭同一完成标签归为 005 的状态请求超时。后续恢复步骤未执行。
2. 第 19、20、28 行增加阶段检查。每次断开前开始记录，打开详情动作前 H079 已有 2 条，动作后另有 1 条。真实触点、资源时间、同一请求对象的 200 与代次更新都核对。相同账号仅显式恢复文字，不带回附件。真实换号无恢复入口，无消息发送。第 30 行另用[触点观察](../../integration/catalog_recheck_draft.py)记录同一窗口的累计事件。两次分别先见 2 和 1 条 H079，再各有 1 条。事件三位分别为控件（1 详情、2 关闭详情、3 关闭面板）、动作（0 按下、1 点击）、可信标记。两轮均取得 111、211、311 序列。
3. 第 32 行第二轮 H063 第 105 号已回 200，此后未观察到第二个 H075。Node 超时并有未捕获异常，浏览器未输出报告，保留本次失败。第 34 行原条件复测完成。真实断开后的状态、操作触点及历史失败的根因仍需带原时限、完整操作顺序复验。
4. [原脚本](https://github.com/wanguo99/codex-rc/blob/622b30619b1193ba8b018ed0fb907b541629dc52/scripts/frontend_acceptance/draft_pair.mjs#L171-L194)先发起偏好等待，等重连及详情结束后才处理前者。两者同时超时会遗失报告。[并行等待修订](../../integration/catalog_recheck_reconnect.py)立即接收偏好等待的成功或失败，在同一读取点抛回错误。没有延长等待，没有把缺失偏好算成成功。
5. 只在第二次重连中断一次 H075，保留两轮非零退出。第 42 行旧处理在第 109 号请求失败后无浏览器报告。第 44 行新处理在第 111 号请求失败后仍完整记录已执行的 45 个标签，停在第二次重连，已完成同账号手动恢复，未验证第二次换号后清退，发送 0。这里 `changed.reconnect.before.0` 表示未到详情点击阶段，`after.1` 是本轮断开前的状态读取。此反例证明未处理的偏好等待可丢失报告，不能替代第 32 行未出现 H075 的成因。第 46 行无故障注入也在第二次 H063 返回 200 后超时，没有观察到第二条 H075。此次保留了已完成的 45 项记录，包括本轮已断开、未点击详情、发送 0，停止在重连步骤。具体触点仍需补证。

第 48、50、52 行另外记录[触点和按钮](../../integration/catalog_recheck_press.py)。按下、抬起、点击均命中连接按钮，每轮同账号与换号各派发一次 H075，最终没有自动发消息。断开确认后，按钮中心从 (252, 404) 移到 (252, 440)。六次重连中四次在点击前已移回，另两次仍在 y=440 时点击成功。第 50 行第二次断开后第 31 ms 移到 y=440，第 86 ms 移回，第 146 ms 按下，第 147 ms 点击。按钮实例未变。位置变化可以影响触摸，现有样本尚未捕捉到触点命中其他控件，不能据此认定它导致第 26、32 或 46 行失败。请前端与联调在后续候选对照连接列表刷新时机、按钮移动与触点，用原时限确认详情、关闭及第二次 H075。

`INT.press` 后依次为本轮、事件和用冒号分隔的数值。数值依次是从断开确认开始的毫秒、实例序号、存在、禁用、中心 x/y、触点 x/y、事件目标、同点命中、浏览器可信事件。目标 0 为非按钮，1 连接，2 详情，3 断开确认，4 其他按钮。DOM 观察没有实际触点，按当时中心点记录。

## INT-011 文件选择器

F13-012、W16-082/085/086。001 A Firefox 第 97 项在 30 秒内未取得文件选择器，尚未执行移除检查。[017 历史工作台](../acceptance/017/other-A.json)和[单附件](../acceptance/017/attachments-A.json)仅为历史参照。第 40 行观察副本补录注册等待、收到选择器、文本文件可见及移除后草稿保留。视口宽度和模拟软键盘弹起后高度为 375 × 320、375 × 402、375 × 667、320 × 320，前 3 例一图、末例两图，均另附文本文件。保留先命中测试再按坐标触摸、草稿未发送和写入范围检查。四例完成，未重现原超时。真实系统选择器与键盘未验证。

第 53、54 行独立保留未修改夹具的两次运行。先以原名筛选单测，耗时 5.54 秒。完整工作台第 97 项耗时 4.57 秒，合计 418 项，415 通过。跳过的三项是通知复用的两个路径和仅 Chromium CDP 支持的触摸排序。这里的秒数是该测试总耗时。单跑与全套均沿用原 30 秒等待，未取得首败时的具体丢失阶段。

这两次由 [web_lab](../../integration/web_lab.py) 的 `setup_web` 和 `run_browser` 直接执行，记录退出码、原始测试文件摘要、TAP 日志摘要和计数，未创建成对回执的尝试编号，也没有第 40 行的分项观察。下列重放命令调用同一入口和参数，并额外保留运行日志索引。

## 重放

按[环境说明](../../integration/REPLAY.md)准备锁定虚拟环境 PY、017 矩阵 M，D 指本仓库 `.local` 下新建私有父目录。下列命令独立执行，所有输出目录均须全新。原输入发生失败及受控断网时都保留非零退出。两轮受控 H075 必须看到第二次 H075 的 failed，才能比较是否保留报告。

```sh
umask 077
P=integration/batches/017.json
python3 -EsB -m unittest discover -s integration -p test_catalog_recheck.py
"$PY" -EsB integration/replay.py "$P" "$M" "$D/original-d" --groups D --cases catalog-round creation-receipts search draft --engines chromium firefox --views touch
"$PY" -EsB integration/catalog_recheck.py "$P" "$M" "$D/observed-d" --groups D --cases catalog-round creation-receipts search draft --engines chromium firefox --views touch
"$PY" -EsB integration/catalog_recheck_batch.py "$P" "$M" "$D/bound-d"
"$PY" -EsB integration/replay.py "$P" "$M" "$D/original-b" --groups B --cases draft --engines chromium --views touch
"$PY" -EsB integration/catalog_recheck.py "$P" "$M" "$D/observed-b" --groups B --cases draft --engines chromium --views touch
"$PY" -EsB integration/catalog_recheck_draft.py "$P" "$M" "$D/taps-b1"
"$PY" -EsB integration/catalog_recheck_draft.py "$P" "$M" "$D/taps-b2"
"$PY" -EsB integration/replay.py "$P" "$M" "$D/retry-b" --groups B --cases draft --engines chromium --views touch
"$PY" -EsB integration/catalog_recheck_web.py "$M" "$D/web-d" D
"$PY" -EsB integration/catalog_recheck_web.py "$M" "$D/web-a" A --jobs picker
"$PY" -EsB integration/catalog_recheck_reconnect.py "$P" "$M" "$D/lost-legacy" --fault --legacy
"$PY" -EsB integration/catalog_recheck_reconnect.py "$P" "$M" "$D/lost-protected" --fault
"$PY" -EsB integration/catalog_recheck_reconnect.py "$P" "$M" "$D/protected-b"
for n in 1 2 3; do
  "$PY" -EsB integration/catalog_recheck_press.py "$P" "$M" "$D/press-b$n"
done
"$PY" -EsB integration/catalog_recheck_web.py "$M" "$D/a-check" A --jobs attachments workspace
```

[浏览器入口](../../integration/catalog_recheck_web.py)复用离线装配与 bwrap 网络隔离，D 提取新版页面测试，校验 D 的实际页面摘要。成对测试 [catalog_recheck.py](../../integration/catalog_recheck.py) 复用公共 Journal 和原有原生校验。查看本轮输出的 `attempts.jsonl` 和 `run.json`。在 `private` 中取组别、场景、内核和视口连字符拼接的文件名，先查 `.trace` 的请求序号，再对照 `.out` 的最后完成步骤。批次诊断另存 `.trace.archive`、`.trace.unarchive`、`.trace.ui` 与 `.trace.native`，按 `batch_details` 的形状和计数校验。路径仅指私有运行目录，禁止提交原日志。
