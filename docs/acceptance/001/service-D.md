# 001 · 新版 Web 与 Rust 服务

[逐次记录](service-D.json) · [事件与终端](channels-D.json) · [构建](matrix.json) · [C 的原版对照](service.md) · [协议表](../../comparison/001/protocols/README.md) · [问题单](../../issues/README.md)

单文件 `3cd7e1b7dbdf…`，新版 Web `268bab3a139d…`，Linux x86_64。后端脚本取 `dc3b2d55`，新版 Web 取 `05ab68e4`。参考服务使用主线 `315a1e8b` 的 Python 源码和同一新版 Web。配对结果有助比较服务差异。单独的 B 单文件测试仍按 B 的运行号追查。本次使用回环服务、合成目标、隔离容器和私有状态，排除长稳，未实际执行发布或共享服务更新。

## 234 项首轮及复验

| 任务组 | 首次通过 | 首次失败 | 复查 |
| --- | ---: | ---: | --- |
| 运行作用域、待办修订、排序和计划工具 | 4 | 0 | 无 |
| 其余短程任务 | 218 | 3 | late、appearance_browser、package_info |
| 隔离 Socket | 1 | 0 | 无 |
| 容器及平台夹具 | 7 | 1 | platform_package |
| 总计 | 230 | 4 | 原脚本复验 2 次，另有 3 次不同条件的复验 |

- **late** 在 Chromium 的切换账号测试中，首轮 Python 完成，Rust 到达 `late switch` 后中断。脚本已验证原邀请 201 和新身份，正在交付迟到响应并等待页面接收，未进入下一步页面检查。无法据此判定页面有无显示邀请内容。相同输入重跑一次，两侧均完成。保留 INT-038。
- **appearance_browser** 连续两次在 `rust_appearance_browser.mjs:253` 的工作计划折叠选择器处中止。只在临时夹具把后代匹配收窄到外层节点，保留原切换、换轮和窗口断言，两侧完成。与 C 同属 INT-015。
- **package_info、platform_package** 的原脚本要求 Web 与 Rust 来源提交相等。复核打包清单中 Rust 提交、Web 提交、压缩及普通文件和实际产物后，在独立副本要求匹配该组全部构建信息，两项通过。原脚本失败保留。D 的 `order_seen`、`http` 首次通过，未套用 C 的相应适配。
- C 的即时停止、退出及预热首轮问题在 D 首轮未重现。各跑一次不能排除间歇性问题。

## HTTP、事件与终端

- 114 个 HTTP 操作在 Python 和 Rust 分别有 2xx 样本。26 个操作另有无法区分服务的 2xx 采集，32 个专项没有 HTTP 采样。按服务、操作、检查类别、状态码和专项名去重后的汇总，与 C 逐项相同。时序、权限、调用次数仍需独立检查。
- 17 个事件及终端专项逐项核对 58 个场景，两侧均有独立成功标记。额外使用 Firefox 和 WebKit 复查 4 个在线状态场景，双侧完成。WebKit 双侧均完成 5 个终端场景，包括替换旧连接。C 的 WebKit 失败仍保留。
- Firefox 终端首轮在 Python 的 mobile 场景停止，随后 Rust 没有执行到。与 C 一致，指定合成粘贴事件载荷后两侧各完成 5 项。该轮仅验证合成输入。详见[原版对照及浏览器差异](channels.md)。

重放见[服务及协议重放命令](../../../integration/README.md#新版服务及协议复核)。
