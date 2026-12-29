# FE0.9 七条交互复核

[分支进度](frontend.md) · [验收矩阵](frontend-matrix.md) · [主线复核问题](../product-inventory/mappings/review.jsonl) · [浏览器用例](../../rust-frontend/tests/interaction-review.mjs)

2026-12-28 在独立副本构建 `bfc1b09c`，入口 HTML 的 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`，与[视觉基线](frontend-performance.md)一致。使用 Linux x86_64、Node 22.23.5、Playwright 1.65.0 和工作台回环夹具。HTTP、WSS、设备、通知及身份数据均为合成。未连接 Python 或 Rust 服务，未使用生产设备、真机输入法或系统推送。

**六条缺陷已复现，另有一条的浏览器行为符合定义，服务端结果待核对。** Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2 各完成 14 个用例，合计 42 次，观察结果一致。每个内核在桌面 1280×800 和触控 390×820 各执行 7 个用例。W05-103 分别模拟 Linux 和 Windows，W24-767、W24-768 各用对应视口。Esc 由 Playwright 键盘输入。用例通过表示复现了下表的起点行为，缺陷仍保留，未计入重构后验收通过数。

## 逐项判定与后续验收

| 编号 | 观察与判定 | 对应阶段的验收条件 |
| --- | --- | --- |
| [W05-103](../product-inventory/interactions/W05-02.md#w05-103) | [登记派发后关闭](../../rust-frontend/tests/interaction-review.mjs#L55)。只读一次策略，检查主机后仅 POST 所选平台一次。等待时密码已清空，输入和取消禁用。标题关闭使请求信号从未取消变为已取消。重开后模拟迟到 201，新用户名不变，地址和密码为空，无就绪提示、补发或策略重读。 | FE3.4 保持取消与隔离。夹具刻意在收到取消信号后继续交付合成响应。实际登记、撤销和设备可用性均未据此判定，需独立核对设备与申请记录。 |
| [W18-564](../product-inventory/interactions/W18-06.md#w18-564) | [切换异步问题](../../rust-frontend/tests/interaction-review.mjs#L133)。切到乙时焦点位于卡片内，第一次 Esc 后甲仍可见，焦点落在 `BODY`，第二次 Esc 无效。没有答案或决定写入。 | FE7.4 卡片卸载后将焦点移到仍可操作的前台卡片，连续 Esc 能逐张收起且不提交。 |
| [W19-700](../product-inventory/interactions/W19-07.md#w19-700) | [静默复查](../../rust-frontend/tests/interaction-review.mjs#L196)。初读用量 31，后台收到 403 后清空目标及用量。后台再等 650 ms 未重读。前台成功读取新目标和用量 57，旧错误仍显示。手动刷新后错误消失。共 4 次目标分区 GET，无目标写入。 | FE8.3 同一范围最新有效读取成功后清除过期错误，拒绝时继续清空旧详情，后台不主动复查。 |
| [W24-767](../product-inventory/interactions/W24-08.md#w24-767) | [桌面保存设置](../../rust-frontend/tests/interaction-review.mjs#L161)。鼠标保存时按钮禁用，成功后重新可用，焦点落在 `BODY`，Esc 未关闭窗口。聚焦外观页签后 Esc 关闭。仅一次 PUT。 | FE2.4 保存结束后焦点留在设置窗口内，第一次 Esc 可关闭，无额外写入。 |
| [W24-768](../product-inventory/interactions/W24-08.md#w24-768) | [触控保存设置](../../rust-frontend/tests/interaction-review.mjs#L161)。点击保存后与桌面同样失焦，重新聚焦外观页签后 Esc 才能关闭。仅一次 PUT。 | FE2.4 触控保存后外接键盘可直接关闭。实机软键盘和外接键盘仍需另验。 |
| [W24-776](../product-inventory/interactions/W24-08.md#w24-776) | [旧订阅注销中退出](../../rust-frontend/tests/interaction-review.mjs#L261)。公钥不匹配，开始 `unsubscribe` 后切回外观，原控件已从 DOM 移除。放行注销后仍调用 `subscribe` 和序列化。首次及重开各一次 GET，无 PUT。 | FE2.5 注销返回后再次检查面板生命周期，退出后不再尝试新订阅或提交。重开读取设备状态，不推断服务已登记。 |
| [W24-781](../product-inventory/interactions/W24-08.md#w24-781) | [自动更新策略重提](../../rust-frontend/tests/interaction-review.mjs#L319)。首次保存成功，重新勾选确认后用不同操作号提交相同配置，修订均为 `null`。第二次返回 409，错误与旧成功提示同显，勾选保留。改变周期后旧成功提示与勾选清除。 | FE2.6 重提失败时清除旧成功提示，以最新回执和修订核对结果，禁止据旧提示确认此次写入。 |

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

## W18-564 分支行为修订

主线清单 `96bfb982` 保留失焦的现状描述。以下记录前端分支的预期与复验方式，待主线接纳时同步定义、验收引用和展示材料。保留原编号、旧断言与首次复现结果。

1. 在提交 `a4873a77` 的前端上，Chromium、Firefox、WebKit 分别命中历史 [V0389](../web-feature-inventory/tests/decisions-cards.test.mjs#L367) 的 6 次检查及 [V0407](../web-feature-inventory/tests/decisions-cards.test.mjs#L543) 的 1 次检查。均确认首张卡片切回后焦点落到页面本体。三个内核的[工作台复核](../../rust-frontend/tests/interaction-review.mjs)分别用桌面和手机模拟复现连续 Esc 失效。以同一旧静态包运行新[焦点用例](../../rust-frontend/tests/workspace/interaction-focus.mjs)，点击、回车、空格、触摸每内核各 4 例均在第 51 行失败。
2. 原组件在隐藏当前卡片前排定了恢复焦点的回调，执行时节点还未卸载。新[焦点逻辑](../../rust-frontend/src/features/interactions/useDockFocus.ts)在渲染后处理已记录的来源，限焦点确实丢失、卡片可操作且未被遮罩隔离时恢复，避免覆盖用户主动移往其他位置的焦点。
3. 首次 Esc 回到剩余问题，焦点留在该面板。第二次 Esc 关闭本页卡片并回到有效入口。原消息草稿和两条未决请求均保留。无答复、关闭请求、审批或新消息写入。在各内核分别复验四种切换输入和两个视口的连续 Escape，另核对关闭过程中主动移焦时不抢焦点。W18-844 的辅助函数默认回退与工作台显式关闭该回退分开验证。
4. [隔离回放](../../scripts/frontend_acceptance/revisions.py)仅在迁移后组件存在且原始检查文本匹配时替换两处失焦预期。原主线文件不变。运行 `npm --prefix frontend run test:review`，再从前端目录按内核指定 `PLAYWRIGHT_BROWSER` 运行 `node --test tests/workspace/interaction-focus.mjs`。从仓库根运行 `python3 -B scripts/frontend_acceptance/run_browser.py --owner FE7.4 --conditions --cases --jobs 3` 可核对组件与打包工作台。

## W19-700 分支行为修订

主线清单 `96bfb982` 保留 [W19-700](../product-inventory/interactions/W19-07.md#w19-700) 的原有记录。前端分支沿用原编号，并把成功复查后仍提示读取失败的现象列为已修复。

1. 在 `1a776318` 上按 [工作台场景](../../rust-frontend/tests/interaction-review.mjs#L280) 复查。Chromium、Firefox、WebKit 各在桌面和手机模拟确认，后台收到 403 时原目标及用量 31 消失，切回前台后新目标及用量 57 出现，旧错误仍在。以修复后的预期运行同一旧组件，三个内核均复现残留。
2. [详情读取](../../rust-frontend/src/application/queries/taskDetails.ts) 区分读取和操作的错误来源。仅在有效作用域接受新快照后清除过期的读取错误。[补充测试](../../rust-frontend/tests/tasks/goals.test.mjs) 另核对后一次操作失败和早先读取错误文案相同，静默成功仍保留操作错误。
3. [原断言](../web-feature-inventory/tests/review/review-goal-transitions.test.mjs#L50) V3383、V3384 保留。[隔离回放](../../scripts/frontend_acceptance/revisions.py) 识别迁移后的组件并核对原文，V3387 第 76 行由按后台状态区分一条或零条错误修订为两条路径都为零。工作台另查后台静置 650 ms 无额外读取，前台第三次读取即清除旧提示，手动刷新仅增加第四次 GET，目标写入为零。
4. 运行 `npm --prefix frontend run test:review` 与 `npm --prefix frontend run test:tasks`，再从仓库根按内核指定 `PLAYWRIGHT_BROWSER` 运行 `python3 -B scripts/frontend_acceptance/run_browser.py --owner FE8.3 --conditions --cases --jobs 3`。三内核均在隔离夹具中复验。真机和生产服务不在本项证据内。
