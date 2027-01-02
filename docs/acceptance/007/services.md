# 007 · C、D 两组服务、HTTP 和终端

[固定来源](matrix.json) · [C 服务](service-C.json) · [D 服务](service-D.json) · [C 通道](channels-C.json) · [D 通道](channels-D.json) · [前批复验](../006/services.md)

## 首轮与复验

各组执行 234 项独立检查，长稳不在本轮范围内。每项保留各次 `attempts`。C 的 Python 参照使用本批原版 Web，D 使用本批新版 Web。两组各自新建状态和服务进程。

| 组 | 首轮通过 | 保持原断言的独立复验 | 只调整测试来源的补充验证 |
| --- | ---: | --- | --- |
| C | 231/234 | browser_receipts 通过 | package_info、platform_package 通过 |
| D | 230/234 | late、chat_controls 通过 | package_info、platform_package 通过 |

- C 的 browser_receipts 在检查菜单同步时未等到隔离 CLI 启动，清理阶段 Rust CLI 也未正常结束。与 INT-013 并列跟进。没有足够证据判断是同一原因。
- D 的 late 在 Python 参照完成后，Rust 侧的迟到结果切换检查失败。chat_controls 在 Python 的默认滑动进入计划并返回处超时，未到该项 Rust 检查。两个现象与 006 相关，复试都没有延长时限。
- 两组原包检查仍要求单一来源。另在测试副本按独立来源核验完整 Rust 提交、Web 提交、资源摘要和包字段。保留 INT-015 的原断言差异和 INT-018 所需的可信发布审计。复验没有更换服务或候选资源。

## HTTP 与通道

各组 32 项没有 HTTP 样本。按成功采集的脚本汇总，Python 和 Rust 分别有 114 个操作，另列混合来源 26 个。H016 和 H114 都观测到 200、409、422，H054 有 200、401、404，H101 有 201 和异常结果。同一状态码只说明覆盖，具体输入和业务结果需逐脚本复核。

两组分别有 17 个通道专项、58 个配对场景。Firefox、WebKit 的 workspace_presence 均通过。两组 Firefox 终端系统粘贴在 Python mobile 受限，合成粘贴后完成，保留 INT-027。WebKit 的 C 首轮通过，D 在 Rust 替换旧实例时报告套接字错误，原样复试仍失败。D 两次独立关闭观察中，Python 均无错误，Rust 一次正常关闭、一次报错后关闭。旧连接全部关闭，仍未满足无错误条件，保留 INT-026。

## 复核

按[服务对照](../../../integration/README.md#服务对照)依次保留 first、socket、containers、remaining 的采集目录和结果。用上表名称逐个指定 `--suite`，仅最后一列加 `--adapt`。向 `service_results.py` 传入对应的 `--initial`、`--repeat`、`--adapted`。按[事件与终端](../../../integration/README.md#事件与终端)传入 Firefox、WebKit、合成粘贴结果。只有 D 需要追加 WebKit 原样复验和两轮关闭观察。
