# 025 C/D · INT-049 已读等待与两种读取顺序

2027-01-01。[固定来源](../../../integration/batches/025.json) · [025 成品](matrix.json) · [原始配对脚本](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/test_rust_order_seen.py) · [原始页面夹具](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/rust_order_seen.mjs) · [独立驱动](../../../integration/seen_025.py)

本次按 `f3d9e0a7` 的 BASE-12 运行 `test_rust_order_seen.py`，使用 `--candidate-only` 启动 C、D 实际 Rust 单文件。每场单独使用私有状态、两个合成 SSH 目标、Chromium 390×844 模拟触摸。原生目标的会话号、标题、消息项号相同，回复和版本不同。两套脚本与 [024 单路由对照](../024/seen.md) 的 `3f99ad9d` 逐字节相同，未复用其运行结果。

|组别|程序 SHA-256|页面核验的偏好分块 SHA-256|
|---|---|---|
|C 原版 Web|`ac69dbd660568e41c258ba01115b52af28cde3418a9b4d28e545760c769b8f53`|`972b45da31d9cef20de0961bb69efc908364c4485069ac93182c733772fde8c2`|
|D 新版 Web|`eff208060fa39f27d98f0b988f03404f68dc784ea17124211b78c73a2bb668d1`|`7f11df2afc83e764e00fb41b38b109a8ea16040c8446dd86ee8e624049795fcb`|

## 判据

按 [F21-116](../../product-inventory/features/F21.md#f21-116)、[W09-223](../../product-inventory/interactions/W09-03.md#w09-223) 暂扣真实 H114，要求页面先后两次进入第二目标，分别核对 H108 非占位 200、目标、代次、会话、正文、版本和可见性。两次进入各自重置 CDP 计数，在已核验响应摘要的偏好分块上要求 5 秒内命中 `markSeen`。不由此估算具体耗时或调用次数。

自然序不拦截 GET 次序。`--replay-orders` 只控制第二次进入。`history` 先等 H108 完成和 H102 发起，再放行 H086，等其完成后三帧才放行 H102。`control` 先等 H086 完成后三帧，再放行 H108。每个顺序独立执行原回复不变、出现新回复、移除目标和对端抢先修改四种输入。

## 首次结果

|组别|自然序|history|control|首次进入|二次进入|
|---|---|---|---|---|---|
|C|4/4|4/4|4/4|12/12|12/12|
|D|4/4|4/4|4/4|12/12|12/12|

共 24 场、48 次进入，四条套件各退出 0，分别核对 10 种 HTTP 操作模型。模型数不等于请求次数。放行排序回执前，页面 H074 为零。原回复未变时，放行 H114 的 200 后页面各写一次已读，最终两目标修订 1、2。出现新回复后均为 1、1，移除目标后只剩第一目标修订 1。对端抢先修改时另端有一次 H074 成功写入，H114 实际返回 409，页面恢复原序、未标读，修订 0、1。各场独立读回偏好并核对数据库累计修订和零操作数。两目标各一次 SSH 认证与一次初始恢复。

两组自然序日志摘要同为 `f585921b` 开头，双序日志同为 `efbac10f` 开头。日志只打印场次与模型结果，另按每组实际程序、成品清单、命令和脚本摘要核对。此前 [006](../006/order.md)、[018](../018/service-expanded.md) 的已读超时与 [024 固定双序](../024/seen.md) 的路由错误均保留。本次通过不能补足历史失败当时缺少的观察。

## 复核

使用 025 既有私有矩阵、两个成品 Web 对应的锁文件和已安装依赖目录。首次输出选择仓库 `.local` 下的新目录。核对器要求按顺序看到每场 Rust 启动和完成、契约检查、程序与静态资源摘要，拒绝缺项、替代服务和重复顺序。

```sh
"$PY" -B integration/seen_025.py "$M25" "$OUT" --deps "$DEPS_C" "$DEPS_D"
"$PY" -B integration/seen_025.py "$M25" "$OUT" --read
PYTHONPATH=integration "$PY" -B -m unittest test_seen_025
```
