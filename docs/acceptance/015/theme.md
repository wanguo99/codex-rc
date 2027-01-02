# 015 D · 跟随系统时的浏览器配色

[问题单 INT-066](../../issues/INT-066.md) · [D 工程首报](engineering-D-first.json) · [专项回执](theme.json) · [重放工具](../../../integration/theme.py)

使用 [015 固定提交](../../../integration/batches/015.json)和 [D 增量构建](increment.json)核对首次工程运行的前端源码、脚本和 281 个 Web 资源。专项复用工程首轮产物、离线 npm 缓存和 Chromium Headless Shell 1254，通过 Playwright 1.65.0 运行。每次使用新的隔离网络、临时浏览器目录和合成页面。Vite 只提供回环静态页面，API 和 WebSocket 由 `rust-frontend/tests/tab-sessions.mjs:37–102` 模拟。这里的 D 指 Web 来源，未访问 Rust 服务。

| 输入 | 结果 | 证据 |
| --- | --- | --- |
| D 工程首轮 | 第 330 行调用第 280 行，预期 `dark`，实得 `light`。浏览器命令链在第一个文件中止 | `suites.frontend.browser`、`theme.json → first` |
| 新浏览器原脚本两次 | 两次均运行到第 413 行的完成标记，退出码均为 0 | `repeats[0]`、`repeats[1]` |
| 增加时序观察的独立副本 | 到达相同完成标记，退出码为 0 | `repeats[2].observation` |
| [B 同版 Web 工程参照](engineering-B.json) | 前端套件完成，Web 摘要相同。没有逐事件记录 | `suites.frontend.status`、`reports.browser.log` |

重放只执行一次脚本链中的首个文件，每轮均保留从启动到多标签切换的全序列。原样两次保留文件字节、默认桌面视口、媒体模拟、操作、等待和断言。工程整套的执行环境和负载未重建。额外一次在临时副本的第 328–330 行前后插入观察，原三行与 `assertTheme` 保持原文。观察会影响调度，单列判断。

## 观察顺序

下表为第三次运行的相对时间。毫秒值由页面内的 `performance.now()` 差值换算，不能作为时限判据。下拉框记录捕获阶段的选中值，历史偏好只记录主题枚举。媒体事件取自额外注册的同条件监听器，未读取应用内部变量。

| 毫秒 | 观察点 | 系统媒体 | 下拉选择 | 历史偏好 | 根节点、color-scheme、theme-color |
| ---: | --- | --- | --- | --- | --- |
| 0.1 | 媒体模拟之前 | 浅 | 深 | 深 | 深、深、深 |
| 4.7 | 收到媒体变化 | 深 | 深 | 深 | 深、深、深 |
| 10.3 | 下拉框 change | 深 | 跟随系统 | 深 | 深、深、深 |
| 24.7 | 首次深色断言返回后 | 深 | 跟随系统 | 跟随系统 | 深、深、深 |
| 32.9、49.4 | 接下来两个动画帧 | 深 | 跟随系统 | 跟随系统 | 深、深、深 |

在该窗口内，浏览器看到模拟外观 PUT 一次、对应 200 一次。请求列表与页面内采样未共用时钟，不能推算响应到达的精确时点。没有观察到根节点 `data-theme` 或两个 meta 的 `content` 属性变化。表中 `theme-color` 的深色固定为 `#030a11`。断言返回后才观察两个动画帧，未用它们重试或替代原断言。没有测量真实设备的浏览器外框或逐帧像素。

## 重放

在联调仓库根目录使用隔离 Linux 账号和既有测试虚拟环境。`FIRST` 指 015 D 首轮工程目录，`LOG` 是该次 Devtool 日志，`NEW` 必须是仓库、工程目录和虚拟环境之外尚不存在的私有目录。首次工程批次、运行号和两个日志摘要都由工具绑定。即使两份页面相同，也不能改用其他批次或完整重放的日志。

```bash
umask 077
"$PYTHON" -EsB integration/theme.py "$FIRST" "$LOG" "$NEW"
"$PYTHON" -EsB -m unittest discover -s integration -p test_theme.py
```

每次短测写出本次的 `round-序号.json`，最终为 `theme.json`。任一脚本失败时保留非零退出。观察结果随调度变化。离线单测不启动浏览器，只核对首报、原脚本、观察副本、记录结构和失败分型。
