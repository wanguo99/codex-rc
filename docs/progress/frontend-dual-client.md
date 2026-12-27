# FE0.6 双客户端隔离基线

[前端进度](frontend.md) · [交互定义与验收范围](../product-inventory/README.md)

2026-12-28（北京时间），前端分支 `bfc1b09c`，主线清单 `96bfb982`。**三个独立批次共 12 项通过，无跳过。** 该记录用于迁移前后对照，保留 W 号原有判定。后续组件仍需在对应提交重新验收。

| 验证层 | 结果 | 断言覆盖 |
|---|---:|---|
| [模拟共享后台与 SSH](../../tests/test_transport.py) | 2/2，1.108 秒 | 模拟 CLI 与 RC 同时接入一个已加载 Thread。Linux 使用 StreamLocal，Windows 模拟固定代理命令。后台在恢复响应前重放审批，RC 收到解决事件后清空待办。中断测试 SSH 后模拟 CLI 仍可读取已加载列表，未发审批答案或启动新轮次。 |
| [工作台事件](../../tests/test_commercial_runtime_events.py)、[响应竞争](../../tests/test_commercial_writes_interactions.py)及[订阅隔离](../../tests/test_catalog_events.py) | 4/4，2.895 秒 | 两设备订阅同一会话，均收到首份快照，每目标仅一次原生恢复。重复审批和解决通知不重复计数，同名会话按目标隔离。错用另一设备的版本在派发前返回 409，两端同时拒绝时只产生一次原生回复。另核对正文增量、来源和所有者隔离。 |
| [回环 HTTPS 服务](../../scripts/probe-browser-receipts.py)与[两份浏览器上下文](../../frontend/tests/browser-receipts.mjs) | 6/6，92.003 秒 | 会话菜单、跨目标排序、Plan 模式、目标用量与编辑、轮次竞争、双设备交互与创建回执丢失。两端均可见主会话审批及子代理重放的待办，解决后同步关闭。收起问题仍保留提醒，另一端草稿保持，丢失创建回包后按原 ID 核对且只创建一次。 |

## 复验

在具备锁定依赖、Chromium 与当前提交构建产物的仓库根目录执行。重建后记录新的产物摘要。

```bash
sha256sum frontend/dist/index.html
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v \
  test_transport.TransportTests.test_dual_client_pending_replay_resolved_and_disconnect \
  test_transport.TransportTests.test_windows_proxy_fixed_exec_and_dual_client_pending_replay

PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v \
  test_commercial_runtime_events.RuntimeEvents.test_two_devices_share_subscription_and_terminal_resolution \
  test_commercial_writes_interactions.InteractionTests.test_two_devices_each_require_their_own_version_and_only_one_answers \
  test_catalog_events.CatalogEventTests.test_ws_selected_transcript_sends_native_delta_before_completion \
  test_catalog_events.CatalogEventTests.test_ws_origin_and_owner_isolation

PYTHONPATH=backend:tests .venv/bin/python -B scripts/probe-browser-receipts.py -v
```

环境为 Linux x86_64、Python 3.13.5、FastAPI 0.165.0、AsyncSSH 2.25.0、Node 22.23.5、Playwright 1.65.0、Chromium 158.0.8127.18。入口 HTML 的 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`，工作台入口为 `SessionWorkspace-IsMp4M4i.js`。

## 证据边界

传输层使用临时密钥、临时 Socket 和回环 SSH，断开时出现的 `ConnectionClosedError` 对应主动注入的通道中断。事件层在 ASGI 夹具上核对订阅帧。浏览器层使用临时个人库、两个内存目标、同一 Chromium 实例的独立设备上下文，部分场景使用 390 × 844 触控视口。三个批次分别验证各层，不构成真实 App Server 经 SSH 到手机的端到端验收。未操作用户会话或生产服务，未验证 Rust、Windows 实机、手机真机或长稳。

## FE0.9 排序与偏好配对专项

[配对入口](../../scripts/frontend_acceptance/pair_probe.py)创建临时回环服务及私有账号，[浏览器脚本](../../scripts/frontend_acceptance/pair_probe.mjs)只允许登录、读取、H114 排序和 H016 偏好写入。两份独立 Chromium 上下文分别使用 1360 × 840 和 390 × 844 视口。每种模式都核对一个有两条会话的目标，以及两个各有一条会话的目标。两种布局都通过桌面方向键下移、上移、指针拖动和窄屏重载后指针拖动验证排序，窄屏拖动未使用原生触摸事件。

在仓库根目录运行。第一条命令使用 `frontend/dist`，也可用 `--frontend` 指定包含 `dist/` 的隔离构建目录。第二条仅在准备好嵌入同一构建产物的 Rust 测试可执行文件及其隔离夹具后运行，当前预期为已知的 405 和 422。若 Rust 契约变更，需重新核验响应、调整预期和证据。

```bash
PYTHONPATH=backend:tests:scripts .venv/bin/python -B scripts/frontend_acceptance/pair_probe.py
PYTHONPATH=backend:tests:scripts .venv/bin/python -B scripts/frontend_acceptance/pair_probe.py --rust-binary "$RUST_TEST_BINARY"
```

2026-12-28（北京时间），使用上述 `bfc1b09c` 构建，Python 正常与浏览器注入的 Rust 拒绝响应两组合计 **4/4 通过，23.122 秒**。

| 组合 | H114 排序 | H015 / H016 与 E08 偏好同步 |
|---|---|---|
| Python 正常 | 8 次 PATCH 均为 200。每次核对目标、会话位置、修订递增和可见顺序。每个参与排序的目标最终修订为 4。 | 两次 PUT 各返回 200。请求均带 `chatButtons`、`chatSwipeLeft`、`planStageOrder`、`sessionMenuActions` 与 `sessionMenuOrder`。两次均收到另一设备的 `mutes.changed`，GET 与重新打开设置的完整值一致，修订为 1。 |
| 模拟 Rust 拒绝 | 注入 8 次 405。每次对相关目标各重读一次偏好，恢复原顺序和排序选择。排序库无记录。 | 注入两次 422。两次均提示未确认保存，没有展示成功。关闭并重开设置后仍为初始值、修订为 0，另一设备未收到修订 1 的事件。未断言错误后立即自动重读。 |

每例只有四次 PATCH 和一次 PUT，未产生会话操作记录、原生回复或新轮次。注入响应只证明前端遇到上述错误的表现，Rust 实际接口仍需单列验证。成功路径检查了五个偏好字段在同一份请求内的保存与回读，独立字段变更、旧客户端缺字段写入及数据库故障仍需各自证据。
