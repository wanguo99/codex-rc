# 015 · 附件超限确认、取消与文件落点

**弹窗内的焦点修订通过专项核对。[INT-055](../../issues/INT-055.md) 仍阻塞放行。** 在页面已看到目录变化时，禁用的“上传原文件”不再持有焦点，取消可用。页面还没看到变化时，直接选件和已确认的超限原件仍可能写进新目录，Python 和 Rust 都返回了成功。关闭弹窗后能否回到最初的“添加附件”按钮另有时序差异。

[固定来源](../../../integration/batches/015.json) · [同批装配](increment.json) · [工作台测试](upload-controls.json) · [两套服务与文件回查](upload-destination.json) · [复算与独立重放](upload-replay.md)

主线 `315a1e8b`、前端 `22caed21`、后端 `cae2643a`、联调 `13a05c76`。B、D 的 281 项 Web 文件摘要同为 `0c33ecdcc162`。B 用主线 Python 源码，D 用本批 Rust 单文件 `ffc80b49e0e1`。全部在独立断网环境运行，普通合成用例不接触其他用户或外部目标。A、C 未列入本次增量。

## 焦点与取消

[前端修订](https://github.com/wanguo99/codex-rc/commit/e062a7796210bb4e45dba50311466cc88f5d6a91)在[上传确认变为不可用时](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/src/features/composer/useAttachments.ts#L37-L47)，仅当焦点仍在确认按钮才转给取消。[发送前的目录比较与串行读取](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/src/features/composer/projectFileUpload.ts#L89-L144)和 H101 参数都没有随此修订变动。

B 组在模拟工作台运行前端原件，Chromium、Firefox、WebKit 各 26/26。按原件核对的范围如下。

| 原件 | 三核合计 | 直接观察 |
| --- | ---: | --- |
| [目录和请求顺序](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/tests/fe13/upload-catalog-race.test.mjs#L78-L167) | 36/36 | 旧读取迟到、目录保持或变化、逐件核对、取消和其他会话。确认已获焦时禁用，焦点转到取消，正反 Tab 均留在取消 |
| [输入区](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/tests/commercial-ui/composer.test.mjs#L297-L335) | 12/12 | 只转存超限项、取消、混合粘贴、Esc、第二件冲突后不发第三件 |
| [工作区](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/tests/workspace/project-upload.mjs#L28-L85) | 12/12 | 目录变化、占位回执、配置变化使旧选择失效，含核对中变更 |
| [传输中止](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/tests/fe13/reliability-uploads.test.mjs#L47-L117) | 18/18 | 同目标换会话、同号换目标、模拟账号或连接替换、退出和卸载。首件回执未放行时中止，不发送旧批次下一件 |

### 补充观察

[首次探针](../../../integration/upload_focus_dialog.mjs)的普通附件文件名 8 字节、内容 2 字节。[前端合并计算文件名和内容](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/src/domain/fileAttachments.ts#L9-L12)，超过夹具 5 字节上限。首批 60 项全部在生成脚本第 99 行失败，弹窗比预期多一项。记录为 `dialog` 无效输入，未进入焦点断言。另立 [inline](../../../integration/upload_focus_inline.py) 将普通件改为 3 字节名和 2 字节内容，补入禁用与失焦观察。原上限、等待时间和断言保留，把焦点恢复检查放在草稿、普通件和写入核对之后。两轮均使用独立输入副本。

三核各跑 1280 × 800 桌面及 390 × 844 模拟触摸。每种视口各 10 项，逐进程保留首轮和原样复验。

- **弹窗内**　每轮 60 项全部先聚焦取消，启用时正反 Tab 能循环。目录变化的 30 项中，24 项从确认回到取消，6 项原本就在取消。交付旧响应后仍显示原目录，确认保持禁用，正反 Tab 都只能到取消。目录稳定的另 30 项中确认保持可用且保留焦点。对应 [W16-172～174](../../product-inventory/interactions/W16-02.md#w16-172) 和 [W16-179](../../product-inventory/interactions/W16-02.md#w16-179)。
- **放弃转存**　每轮的 30 项分别点取消、按 Esc、在取消上按 Enter、点遮罩或跨遮罩拖动后再点遮罩。两种方向的拖动都未关闭弹窗。确认点击为零，H101 为零，未新增消息、交互或窗口写入，草稿与已经接收的普通附件均保留。触摸视口使用模拟点击，拖动仍用鼠标。
- **明确确认**　每轮 6 次目录保持时单件成功。另 24 次两件测试覆盖首件 409、503、201 非 JSON、201 大小不符。每次都只收到首件，显示完成 0/2 并停止，未派发第二件。独立回环夹具收到的首件字节逐次相符。此处是工作台故障模拟，不能据此判定两套正式服务如何处理这些错误。

### 关闭后的焦点

[W16-175](../../product-inventory/interactions/W16-02.md#w16-175)、[W16-176](../../product-inventory/interactions/W16-02.md#w16-176)、[W16-177](../../product-inventory/interactions/W16-02.md#w16-177)要求撤销提议、停止转存、保留草稿和普通件，另要求关闭时尝试恢复原可用焦点。探针加了一项更强的体验检查，要求从有焦点的“添加附件”进入后，取消必须回到该按钮。

| 同一选择器内的五种放弃方式 | Chromium 桌面 / 触摸 | Firefox 桌面 / 触摸 | WebKit 桌面 / 触摸 | 取消后回到按钮 | 含正常与错误确认的全部断言 |
| --- | --- | --- | --- | ---: | ---: |
| 首轮 | 0 / 1 | 0 / 0 | 0 / 2 | 3/30 | 33/60 |
| 另起复验 | 0 / 0 | 0 / 0 | 3 / 1 | 4/30 | 34/60 |

每个视口的返回次数以 5 次取消为分母。未返回按钮的 27 次和 26 次均在生成脚本第 236 行失败。按钮在[读取附件期间被禁用](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/src/workspace/SessionWorkspace.vue#L2019-L2025)，这些记录都观测到按钮在禁用时失焦，弹窗挂载和关闭之后的活动元素均是页面主体。按钮虽已重新启用，仍需用户重新定位。其余 3 次和 4 次挂载时均保有按钮焦点，关闭后都返回按钮。

[弹窗逻辑](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/src/shared/accessibility/dialogFocus.ts#L5-L22)默认保存组件创建时的活动元素。另用[纯合成粘贴](../../../integration/upload_focus_paste.py)让输入框保持焦点，三核桌面各测取消、Esc 和遮罩，9/9 回到原输入框。未调用系统剪贴板。上述证据支持单列键盘体验边界，不能断言用户每次关闭都回到原按钮。可考虑在选择附件前保存发起控件，关闭时继续尊重用户后来选择的焦点。

## 两套服务的实际文件落点

以下均为 Chromium 1360 × 840 桌面，使用同一合成用户名下、同一目标和会话内的两个临时目录。服务、模拟 SSH、App Server 与浏览器每次新建。既核对 H101 返回的名称和大小，也回查两个目录的文件数、文件名与完整字节。各次初测、复验、诊断分开计数。

| [既有选择器](../../../integration/upload_destination_extra.py)动作 | B · Python | D · Rust |
| --- | --- | --- |
| 稳定双件 | 两个 201、原目录两件，顺序符合 | 同样两件完整，第二个 201 后多一次旧 H086，首轮顺序未确认，复验通过 |
| 目录变化已显示 | 提示重选，未上传 | 同 B |
| 直接选择，最后一次 H086 迟到 | 首轮在原第 255 行等提示超时，复验 201 错写新目录 | 首轮与复验均 201 错写新目录 |
| 超限主动确认，目录不变 | 201，原目录一件 | 同 B |
| 超限待确认时换目录 | 确认禁用，可取消，未上传 | 同 B |
| 已确认，旧读取交付前页面已见变化 | 提示重选，未上传 | 同 B |
| 核对中取消 | 显示已取消，未上传 | 同 B |
| 首件已落盘，第二次核对前换目录 | 201，原目录一件，停止第二件 | 同 B |

`directory` 首轮 13/16 符合。复验的 3 项中 1 项顺序恢复，另 2 项错写。两个后端均未修复 [INT-055](../../issues/INT-055.md)。

### 超限确认后的两个时点

[W16-178](../../product-inventory/interactions/W16-02.md#w16-178) 的[独立控制](../../../integration/upload_focus_delay.py)先核实弹窗原目录、取消默认焦点，再用 Shift+Tab 到确认并按 Enter。原件 1,048,577 字节。只改变交付时序，原始 XHR、回执和文件未经重造。

| 时点 | 目录不变的首轮对照 | 同一会话换目录的首轮 | 换目录的独立复验 |
| --- | --- | --- | --- |
| hold 在 H086 已返回旧目录、页面尚未消费时切换 | B、D 均 201 原目录 | B、D 均 201 新目录 | B 同前，D 在生成脚本第 266 行等提示超时 |
| transit 在浏览器已发起 H101、服务尚未接收时切换 | B、D 均 201 原目录 | B、D 均 201 新目录 | B、D 仍各 201 新目录 |

`delay` 首轮 4 次正常对照和 4 次错写，复验 3 次错写、1 次未完成。全部错写均是页面提示成功、原目录空、新目录同字节一件。D 的 transit 记录到两次旧 H086，不能仅按 URL 推断哪次为上传核对。[H101](https://github.com/wanguo99/codex-rc/blob/22caed21818dabe485eef6dd1f0e448f5f05bad8/rust-frontend/src/adapters/v2/commands.ts#L98-L112)沿用连接代次，未传入用户选件时的目录依据。

### 读取次序的旁证

[reads](../../../integration/upload_focus_reads.py)另行记录同一微任务内是否伴有操作列表请求。B 直接选择和 D 超限确认分别做两种观察，一种暂停首个旧响应，一种只暂停选件后未观察到同批操作列表请求的旧响应。首轮这 4 项均确认错写，D 的稳定双件对照通过。复验再确认 3 项错写，B 第二种条件在生成脚本第 315 行等提示超时。观测窗口内出现两次旧读取，只有一次被暂停。无法证明额外读取的发起者，亦不能据此反推另外两条超时的原因。

三类测试合计 40 次，其中 37 次完成服务后置及草稿核查，每次恢复原会话一次，无新建会话、启动、追加、中断或答复。3 次超时在结束前没有观察到上传，均缺少最终服务核验，不算阻止了错写。结果仅涉及上述隔离环境，未用真实设备、真实文件、部署或真实用户。WebKit 的拦截器与请求体差异仍按 [007 传输观察](../007/upload-transport.md)的范围判断，本批没有把模拟工作台结果外推为 WebKit 的服务落盘证明。
