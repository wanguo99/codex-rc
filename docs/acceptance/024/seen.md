# 024 A/B · INT-049 排序回执在途时的两次进入

2027-01-01。[固定来源](../../../integration/batches/024.json) · [024 成品](matrix.json) · [023 原因核查](../023/sort-failure-origin.md) · [023 对照](../023/order-seen.md) · [F21-116](../../product-inventory/features/F21.md#f21-116) · [W09-223](../../product-inventory/interactions/W09-03.md#w09-223)

**自然顺序 A、B 各 4/4。固定双序脚本均在首场出现 Playwright 路由错误，另用单路由脚本各 8/8。** 保留首次退出 1 和未执行范围。原五秒窗口及历史失败继续有效。

## 输入与判据

使用 024 A、B 经构建回执和资源摘要核对的 Web 成品，服务端均为主线 `2ab97024` 的 Python 源码。A 为主线原版，B 为 `90e3a952` 交付的新 Web。每场使用独立回环网络中的临时配置和两套合成 SSH 目标。Playwright 1.65.0，Chromium headless shell 158.0.8127.18，390×844 触摸模拟。未启动 A、B 单文件，未运行 Rust 服务。

|组合|浏览器核对的偏好分块|SHA-256|
|---|---|---|
|A|`sessionPreferences-CpUdAu89.js`|`972b45da31d9cef20de0961bb69efc908364c4485069ac93182c733772fde8c2`|
|B|`sessionPreferences-cwvAEJ7A.js`|`7f11df2afc83e764e00fb41b38b109a8ea16040c8446dd86ee8e624049795fcb`|

两个目标使用相同会话号、标题和消息项号，回复及版本不同。浏览器拖动排序，取得后暂扣 H114 实际回执，再两次进入第二目标。每次进入前重置 CDP 计数，各自要求 H108 返回非占位 200，目标、代次、会话、最后回复和版本正确，页面可见后 5 秒内在已核验分块命中 `markSeen`。只判断命中，未测精确调用次数或耗时。H114 放行前页面不得派发 H074。

- 自然顺序不干预读取次序。
- `history` 在第二次进入时先等 H108 完成和 H102 发起，再放行 H086，等待其完成并经过三个动画帧后放行 H102。
- `control` 在第二次进入时先等 H086 完成并经过三个动画帧，再放行 H108。原页面默认等待 10 秒，每次已读命中窗口 5 秒。

## 固定脚本 02af3be0

[原夹具](https://github.com/wanguo99/codex-rc/blob/02af3be0b6539fb27aace87ca7b5974a66a9702d/scripts/rust_order_seen.mjs)自然顺序共 8 场，首次和二次进入各 8 次通过。A、B 各完成 10 种 HTTP 操作模型检查，模型数不代表 H108 请求数。

|输入|H114|放行后页面 H074|最终两侧修订|
|---|---|---|---|
|saved 原回复未变|200|1 次，所读版本|1、2|
|newer 出现新回复|200|0|1、1|
|removed 移除第二目标|200|0|1、第二目标已不可读|
|failed 对端抢先修改|409|0|0、1|

`failed` 是冲突输入，另端有一次 H074 成功写入。页面恢复原序，刷新后仍未标读。各场独立读取最终偏好、修订和操作计数，每目标只认证和初次恢复各一次。

原 `--replay-orders` 在 A、B 首场 `saved-history` 均退出 1。该场第一次进入已通过，第二次进入才安装的页面路由与上下文路由交叠，`rust_order_seen.mjs:228:50` 报 `route.continue: Route is already handled!`。未收到 `read-twice`，无法凭此认定第二次 H108 和已读命中结果。两组各余 7 场未运行。另用原脚本单独执行 `--case saved-control`，A、B 各 1 场通过，两次进入均通过，各校验 9 种 HTTP 操作。该补测不回填中断的首轮。

## 独立增补

[3f99ad9d](https://github.com/wanguo99/codex-rc/commit/3f99ad9d984f327e2f862076c293c250560657fe) 相对固定脚本仅变更 `scripts/rust_order_seen.mjs`。双序在原上下文路由内等待，去掉页面路由的额外转交。Python、成品、时限和业务断言不变。

|组合|history|control|首次进入|二次进入|退出码|
|---|---|---|---|---|---|
|A|4/4|4/4|8/8|8/8|0|
|B|4/4|4/4|8/8|8/8|0|

共 16 场、32 次进入分别核验 H108 和已读命中。四种结果在两种顺序下均符合上表，均含暂扣真实 409 的冲突输入。各组校验 10 种 HTTP 操作。该补充结果定位了本批夹具路由中断，仍不能解释 [006](../006/order.md) 与 [018](../018/service-expanded.md) 的已读超时。

## 复验

[驱动](../../../integration/ab024_seen.py)使用私有矩阵 `M24`、依赖目录 `DEPS_A` 和 `DEPS_B`，每次在仓库 `.local` 下另建输出目录。传入的前端目录需有匹配的锁文件和 node_modules。每个命令独立执行，使用 `--read` 代替 `--deps` 及两个依赖目录可重读原始输出和退出码。

```sh
"$PY" -B integration/ab024_seen.py "$M24" "$FIRST" --deps "$DEPS_A" "$DEPS_B"
"$PY" -B integration/ab024_seen.py "$M24" "$CONTROL" --control --deps "$DEPS_A" "$DEPS_B"
"$PY" -B integration/ab024_seen.py "$M24" "$ROUTING" --routing --deps "$DEPS_A" "$DEPS_B"
```
