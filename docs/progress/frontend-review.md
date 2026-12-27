# FE0.9 七条交互复核

[分支进度](frontend.md) · [验收矩阵](frontend-matrix.md) · [主线复核问题](../product-inventory/mappings/review.jsonl) · [浏览器用例](../../frontend/tests/interaction-review.mjs)

2026-12-28 在独立副本构建 `bfc1b09c`，入口 HTML 的 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`，与[视觉基线](frontend-performance.md)一致。使用 Linux x86_64、Node 22.23.5、Playwright 1.65.0 和工作台回环夹具。HTTP、WSS、设备、通知及身份数据均为合成。未连接 Python 或 Rust 服务，未使用生产设备、真机输入法或系统推送。

**六条缺陷已复现，另有一条的浏览器行为符合定义，服务端结果待核对。** Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2 各完成 14 个用例，合计 42 次，观察结果一致。每个内核在桌面 1280×800 和触控 390×820 各执行 7 个用例。W05-103 分别模拟 Linux 和 Windows，W24-767、W24-768 各用对应视口。Esc 由 Playwright 键盘输入。用例通过表示复现了下表的起点行为，缺陷仍保留，未计入重构后验收通过数。

## 逐项判定与后续验收

| 编号 | 观察与判定 | 对应阶段的验收条件 |
| --- | --- | --- |
| [W05-103](../product-inventory/interactions/W05-02.md#w05-103) | [登记派发后关闭](../../frontend/tests/interaction-review.mjs#L55)。只读一次策略，检查主机后仅 POST 所选平台一次。等待时密码已清空，输入和取消禁用。标题关闭使请求信号从未取消变为已取消。重开后模拟迟到 201，新用户名不变，地址和密码为空，无就绪提示、补发或策略重读。 | FE3.4 保持取消与隔离。夹具刻意在收到取消信号后继续交付合成响应。实际登记、撤销和设备可用性均未据此判定，需独立核对设备与申请记录。 |
| [W18-564](../product-inventory/interactions/W18-06.md#w18-564) | [切换异步问题](../../frontend/tests/interaction-review.mjs#L133)。切到乙时焦点位于卡片内，第一次 Esc 后甲仍可见，焦点落在 `BODY`，第二次 Esc 无效。没有答案或决定写入。 | FE7.4 卡片卸载后将焦点移到仍可操作的前台卡片，连续 Esc 能逐张收起且不提交。 |
| [W19-700](../product-inventory/interactions/W19-07.md#w19-700) | [静默复查](../../frontend/tests/interaction-review.mjs#L196)。初读用量 31，后台收到 403 后清空目标及用量。后台再等 650 ms 未重读。前台成功读取新目标和用量 57，旧错误仍显示。手动刷新后错误消失。共 4 次目标分区 GET，无目标写入。 | FE8.3 同一范围最新有效读取成功后清除过期错误，拒绝时继续清空旧详情，后台不主动复查。 |
| [W24-767](../product-inventory/interactions/W24-08.md#w24-767) | [桌面保存设置](../../frontend/tests/interaction-review.mjs#L161)。鼠标保存时按钮禁用，成功后重新可用，焦点落在 `BODY`，Esc 未关闭窗口。聚焦外观页签后 Esc 关闭。仅一次 PUT。 | FE2.4 保存结束后焦点留在设置窗口内，第一次 Esc 可关闭，无额外写入。 |
| [W24-768](../product-inventory/interactions/W24-08.md#w24-768) | [触控保存设置](../../frontend/tests/interaction-review.mjs#L161)。点击保存后与桌面同样失焦，重新聚焦外观页签后 Esc 才能关闭。仅一次 PUT。 | FE2.4 触控保存后外接键盘可直接关闭。实机软键盘和外接键盘仍需另验。 |
| [W24-776](../product-inventory/interactions/W24-08.md#w24-776) | [旧订阅注销中退出](../../frontend/tests/interaction-review.mjs#L261)。公钥不匹配，开始 `unsubscribe` 后切回外观，原控件已从 DOM 移除。放行注销后仍调用 `subscribe` 和序列化。首次及重开各一次 GET，无 PUT。 | FE2.5 注销返回后再次检查面板生命周期，退出后不再尝试新订阅或提交。重开读取设备状态，不推断服务已登记。 |
| [W24-781](../product-inventory/interactions/W24-08.md#w24-781) | [自动更新策略重提](../../frontend/tests/interaction-review.mjs#L319)。首次保存成功，重新勾选确认后用不同操作号提交相同配置，修订均为 `null`。第二次返回 409，错误与旧成功提示同显，勾选保留。改变周期后旧成功提示与勾选清除。 | FE2.6 重提失败时清除旧成功提示，以最新回执和修订核对结果，禁止据旧提示确认此次写入。 |

## 重跑方法

核对起点时，在独立的 `bfc1b09c` 副本中加入本阶段的 `frontend/tests/interaction-review.mjs`，复用对应锁文件的依赖和已安装的 Playwright 浏览器。核对迁移后实现时在相应版本执行同样命令。以下命令从仓库根目录运行。

```bash
cd frontend
npm run build
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test tests/interaction-review.mjs || exit 1
done
```

单项可用 `node --test --test-name-pattern='^W18-564 ' tests/interaction-review.mjs`。测试以 W 号开头，随后标明内核与视口。修复时保留本次基线记录，按清单维护流程登记行为修订，更新测试文件顶部对应的 `observed` 预期，保留对请求次数、取消、无额外写入和结果隔离的断言。
