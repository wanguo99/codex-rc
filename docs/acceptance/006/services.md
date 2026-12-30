# 006 · 两种 Web 的服务对照和终端复验

[构建与采集前置条件](README.md#采集前置条件) · [C 服务](service-C.json) · [D 服务](service-D.json) · [C 通道](channels-C.json) · [D 通道](channels-D.json) · [重放说明](../../../integration/README.md#006-后端增量)

## 首轮及逐项处理

按独立专项计，长稳排除。每组 234 项，保留每项的 `attempts`。有些专项只检查本机状态或建包，不能充当请求样本。A、B 未在 006 重建，下表中的 Python 为对应 Web 和主线源码启动的独立对照。

| 组合 | 首轮成功 | 补齐证明后重放 | 其他原样复试 | 分开验证来源 |
| --- | ---: | --- | --- | --- |
| C | 219/234 | 13 项中 12 项成功，platform_package 到达来源断言后失败 | fleet_diagnostics 单项通过 | package_info 和 platform_package 均通过 |
| D | 229/234 | 首轮已包含证明 | order_seen、late、chat_controls 各一次通过 | package_info 和 platform_package 均通过 |

- C 的 fleet_diagnostics 在隔离 CLI 启动检查失败，清理时又报告 Rust CLI 没有正常退出。复试完成。保留与 INT-013 一起复核，尚未确认与先前就绪后中断的根因相同。
- D 的 [order_seen](order.md) 在 Python 参考侧读取覆盖率超时。late 先完成 Python 对照，随后 Rust 的迟到结果在切换场景中断。chat_controls 的两端各完成 9 次同步修订且无原生写入，关闭终端功能的 Python 侧从菜单进入计划再回原菜单超时，尚未运行对应的 Rust 场景。三项均未放宽时限。迟到结果还须对照后续批次。
- INT-015 中原有选择器、排序分块和 HTTP 读取已使用本次上游脚本。只对两项包来源检查在临时副本改用固定的完整元数据，逐字段要求相应的 Rust 提交、Web 提交和实际资源摘要。正式单源条件保留。INT-018 的发布审计和可信来源仍需独立验证。

## HTTP 和通道

两组各有 32 项不提供 HTTP 样本。其余按成功执行的脚本聚合，各自 Python、Rust 都覆盖 114 个操作，混合来源的 26 项另列。H016 和 H114 均有 200、409 和 422，H054 有 200、401、404，H101 有 201 及异常样本。出现一个状态码不能证明两端在相同请求上做了相同检查。对照应回到两组 JSON 的 `http` 中按脚本复查。

通道原始套件各 17 份，C/D 分别记录 55/58 个对照场景。额外 Firefox 和 WebKit 的 workspace_presence 均完成。两组 Firefox 终端首轮都停在 Python mobile 的系统粘贴，补充合成粘贴后通过，INT-027 保留系统剪贴板限制。

WebKit 两组均先完成 Python 的五种终端条件，随后在 Rust 的替换实例检查失败。原样重放 C 通过、D 再次失败。单独观察各两轮，四次 Python 均正常关闭，四次 Rust 均遇到一次错误再关闭，旧实例均已关闭。INT-026 仍须按原有无错误断言复试，诊断通过仅说明后续关闭确实发生。

## 复核入口

按[服务对照](../../../integration/README.md#服务对照)为 C、D 分开保存 first、socket、containers、remaining。以表格中的名字向 `service_lab.py` 传 `--suite`，只有最后一列加 `--adapt`。用 `service_results.py` 依次传入原始、复试、调整后的采集目录与结果日志。按[事件与终端](../../../integration/README.md#事件与终端)复核其他内核。完整初次缺文件结果只存在于本批历史，新装配直接带有已验摘要的证明文件。
