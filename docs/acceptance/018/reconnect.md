# 018 · INT-022 触摸草稿与重连

[逐场记录](reconnect.json) · [固定输入](../../../integration/batches/018.json) · [装配摘要](matrix.json) · [F21-042](../../product-inventory/features/F21.md#f21-042) · W15-095、096、102～105、107、108

**018 的 B、D 三核触摸均完成两轮重连，保留 INT-022 未再现结论。** 六个无故障补验和六个独立双端先导全部通过。未发现自动发送或跨账号草稿带回。005 详情读取超时和 017 点击未完成、第二个 H075 缺失仍缺同条件根因。另在对照中发现 INT-082 的请求归属缺口。

| 组与内核 | 同账号 H079 | 换号 H079 | 点击时按钮中心 Y，同账号 / 换号 |
| --- | ---: | ---: | ---: |
| B Chromium | 2 + 1 | 2 + 1 | 404 / 404 |
| B Firefox | 1 + 1 | 2 + 1 | 440 / 404 |
| B WebKit | 1 + 1 | 1 + 1 | 404 / 404 |
| D Chromium | 2 + 1 | 2 + 1 | 404 / 404 |
| D Firefox | 2 + 1 | 2 + 1 | 404 / 404 |
| D WebKit | 2 + 1 | 2 + 1 | 404 / 404 |

加号前后为打开详情动作之前和之后的 H079 数，均返回 200。12 次确认断开后，按钮均从 Y=404 移向 440。11 次点击前移回，1 次仍在 440 时成功，均可信命中。每次连接点击前零个 H075，之后恰好一个 202。H063 各一次 200。12 次 H075 的目标、请求和回执的操作号、后续 H079 详情、偏好范围与连接代次均核对。每场 SSH 认证三次，`thread/start`、`turn/*`、H096 消息和 H101 写入均为零。

## 两个中断位置

**第二次连接 H075。** B Chromium 确认同账号文字已明确恢复一次，第二轮 H063 序号 108 成功。可信点击连接后，第 111 号 H075 已发出，在测试路由中被刻意中断。Node 和入口均退出 1，保留 78 项检查和超时位置。第二轮停在 `reconnect`，未到详情点击。此时 `details.before=0, after=1` 来自未设置点击分界前的那条断开前状态读取，不能算成详情点击后的新请求。两次 SSH，未触发第三次认证或换号，未运行最终服务断言。这个反例与 017 第 32、46 条未出现第二个 H075 的现象不同。

**INT-082 · 第一次打开详情 H079。** [旧等待对照](../../../integration/supplement_018_reconnect_detail.py)保留 10 秒时限，在可信详情点击后中断第一个 H079。首次读取序号 67 于 4918 ms 发起、4924 ms 中断。352 ms 后同地址的第 68 号请求发起，5286 ms 收到 200。两条请求都在同一点击后。按 URL 等待、再检查“属于动作窗口”会接受第二条。浏览器完成 91 项检查并退出 0，刻意注入的对照入口仍退出 1，保留 `extra-check-failed`。这证明旧判据不能独立证明第一次请求成功。后续读取确实恢复，并通过目标、代次、同号和换号检查。固定前端中 [H079 走通用 GET](https://github.com/wanguo99/codex-rc/blob/964504b387198efb5afef52341ca5fa4bc0f709d/rust-frontend/src/adapters/v2/connections.ts#L138)，[初始退避 350 ms](https://github.com/wanguo99/codex-rc/blob/964504b387198efb5afef52341ca5fa4bc0f709d/rust-frontend/src/adapters/http/client.ts#L216-L224)，[临时读取错误可以重试](https://github.com/wanguo99/codex-rc/blob/964504b387198efb5afef52341ca5fa4bc0f709d/rust-frontend/src/adapters/http/client.ts#L324-L358)。

[首个请求对照](../../../integration/supplement_018_reconnect_first.py)只改独立夹具，将响应的请求对象与本次详情窗口的第一个 H079 对象比较。B Chromium 正常对照两轮均由首请求命中。复用同一首条中断时，第 64 号 H079 在 4725 ms 中断，第 65 号在 353 ms 后发起并于 5089 ms 恢复 200。单列重试恢复成功，不能满足首请求成功判据。原时限内未收到第 64 号响应，Node 和入口均以 1 退出，保留 30 项、两次 SSH 和零次任务调用。未执行同账号手动恢复和第二次换号。该对照说明测试工具的归属问题，不能证明 005 当时发生过同样的重试。

## 其他读取与主动取消

六个无故障补验的页面和控制台均无错误。B Firefox 有两条 H102 和一条 H056 中断，B WebKit 两条 H102 收到响应头后中断。D 每核有一条 H080 中断。各自的服务、视口和触点断言保持原样。[另行观察](../../../integration/supplement_018_reconnect_cancel.py)按路由统计浏览器请求和应用的中断信号。以下是独立复测，不能补写原始轨迹。

- B Firefox 的 H102 观察到一次 AbortError 信号和一次浏览器明确中止。H056 两次均完成。
- B WebKit 的 H056 记录两次 AbortError，H102 记录一次。浏览器分别有两条和一条先收到 200 响应头再失败，错误类型未命中明确中止分类。
- D Chromium 全程七条 H080，六条完成。换号后第 122 号读取在新偏好回执后中断。记录到一次 AbortError 和一次浏览器明确中止，此后第 125、132 号读取均为 200。

每一条中断的归因仍需同一请求的直接证据。不能将响应头当作完整读取，也不能靠两类次数相等推断同一请求的因果。

## 历史与本批原件

- [005 首败](../005/preference.jsonl) 的 B Chromium 触摸已完成 `FE6.2.disconnect.same`，在固定用例第 177 行等待 H079 详情读取超时。原生次数未证实。[005 的六次触摸重试](../005/draft-recheck.jsonl)与后续通过记录分开。
- [017 补验](../../issues/recheck-catalog.md#int-022-重连草稿)第 26 条只有通用触摸调用行号，不能推断同为详情请求超时。按[原始记录](../../issues/recheck-catalog.jsonl)第 26 行，4258 ms 发出 H075 序号 54，4280 ms 收到 **202**。后续 H079 序号 59、64、75 收到 200。以原记录为准。第 32、46 条均缺第二个 H075，第 32 条还缺浏览器报告。第 42、44 条有意中断第二个 H075，前者丢报告，后者保留报告。这些条件分别保留。
- [018 已有配对](paired/paired.jsonl)已经包含原始 Chromium 触摸。重新核对 `touch-B` 和 `touch-CD` 的原日志、原报告、页面资源、传输轨迹及[公开摘要](paired/runs.json)，7 条与 14 条逐一对应。B、D 的草稿用例各有两次 H063 200、两次 H075 202，H079 分别 5、6 次 200，H096 零次。`touch-CD` 整轮仍因 C 的 `history` 失败。仅引用 B、D 两条草稿，不将原件再计入新执行。原件没有下列触点和逐项原生计数。

## 观察办法

[补验入口](../../../integration/supplement_018_reconnect.py) 仅在私有测试副本上增加观察。沿用[触点记录](../../../integration/catalog_recheck_press.py)、[详情请求身份检查](../../../integration/catalog_recheck_draft.py)和[偏好等待异常处理](../../../integration/catalog_recheck_reconnect.py)。无故障时保留原 25 项检查及顺序。浏览器默认时限仍为 10 秒，不插入固定等待或替换响应。B 使用固定 Python 源码和本组 Web，B 单文件只核摘要。D 启动本组 Rust 单文件。隔离网络、临时账号、合成 SSH 和原生对端，390 × 844 模拟触摸，未上真机。

1. 两个原始会话分别输入不同的合成文字。第一会话另附图片、文件。暂缓交付真实控制回执，检查恢复前不可见，放行后逐项还原，另一会话的文字不串入。
2. 连接详情断开前核对当前代次。服务与卡片均离线后点击连接。记录命中控件、触点和可信标记，在事件捕获阶段区分真实点击前后的 `fetch`。以原始请求对象匹配 H075 回执，比较请求体、回执和详情的同一个操作号，核对正确目标、操作号唯一、新代次以及偏好范围。
3. H079 的动作窗口从本轮打开连接管理前开始计数。打开详情前已有的状态请求不能用来证明本次打开成功。须有可信点击、点击后新读取、同一请求对象的 200、在线状态和本轮新代次。关闭详情与管理面板也要各有一次可信点击。
4. 同账号换代后不自动回填。分别暂缓恢复后切换会话和编辑新文字，确认迟到读取不覆盖新输入。只有用户明确恢复时，输入框才与第一会话的合成原文逐字符一致，图片和文件不恢复。消费后清空不可重取。第二次重连换成另一原生账号，检查两会话均无文字、附件或恢复入口。检查页面历史、本地及会话存储不含合成输入明文。
5. 由 SSH 合成对端独立统计认证、创建和轮次请求。成功时仍执行原生夹具原有校验。中途中断时记录当时次数，未运行的最终校验单列，不把空白回执当作零。

## 复算

本次新增 6 批、25 条记录。12 条为独立双端先导，10 条为正常或诊断输入，3 条为刻意中断。三个中断入口按设计保留非零退出。原始分组与补验共用同一个 018 候选，重复场景不增加有效交互数量。

`earlier` 为原始引用，`attempts` 依次为无故障补验、第二次 H075 中断、第一次详情 H079 中断、B 取消观察、D 取消观察、首请求对照。按运行号、组、内核、视口和场景定位。`rounds` 中 `same` 是同账号换代，`changed` 是换号。每次 `connects.before/after` 统计断开确认后、连接点击前后的 H075，`details.before/after` 统计打开详情动作前后的 H079。`sequence` 的事件按相对毫秒、设备、事件、请求序号和接口或状态码排列。`native.verified` 表示最终夹具校验是否实际完成。

在隔离环境使用只读浏览器和候选缓存。`$ROOT018` 含本批 `matrix`、`touch-B`、`touch-CD`。`$OUT` 是未使用的私有父目录。`$PYTHON` 为已准备好的独立测试环境。H075 中断、首次 H079 中断和首请求对照三个入口须各自非零退出并保留报告。[复算工具](../../../integration/supplement_018_reconnect_results.py)核验中断的位置、未完成步骤及原生计数，保留失败状态。

```bash
"$PYTHON" -EsB integration/supplement_018_reconnect.py integration/batches/018.json "$ROOT018/matrix" "$OUT/observed" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconnect.py integration/batches/018.json "$ROOT018/matrix" "$OUT/interrupt" --fault --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconnect_detail.py integration/batches/018.json "$ROOT018/matrix" "$OUT/status" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconnect_cancel.py integration/batches/018.json "$ROOT018/matrix" "$OUT/cancel-B" B --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconnect_cancel.py integration/batches/018.json "$ROOT018/matrix" "$OUT/cancel-D" D --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconnect_first.py integration/batches/018.json "$ROOT018/matrix" "$OUT/first" --browsers "$BROWSERS"
"$PYTHON" -EsB integration/supplement_018_reconnect_results.py "$ROOT018" "$OUT/observed" "$OUT/interrupt" "$OUT/status" "$OUT/cancel-B" "$OUT/cancel-D" "$OUT/first" "$OUT/summary.json"
python3 -EsB -W error integration/test_supplement_018_reconnect.py
```
