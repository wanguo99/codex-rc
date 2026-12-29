# 001 · 没有直接交互编号的 500 项功能

[按 F 查证据](features.tsv) · [67 项逐条复核](review.tsv) · [后端台账与服务脚本](suites.tsv) · [按短测反查 F](service.tsv) · [Rust 测试名称与源码](rust.tsv) · [数量和输入摘要](summary.json)

[主表](../features.tsv)有 1,442 个 F。本页取「生效W」为空的 500 项。其中 334 项服务或运维、159 项涉及页面和服务、7 项仅前端。无直接 W 的功能仍可能有页面行为、接口或运维验收要求。**本页不计算功能通过率。** 参考工程用例、服务短测、方法测试和人工复核分别保留。四个程序及源码见[固定构建](../../../acceptance/001/matrix.json)。

## 从功能编号查尚缺什么

1. 在 [features.tsv](features.tsv) 找到 F 和主线验收条件，对照[主线功能定义](../../../product-inventory/features/)及[验收记录](../../../product-inventory/acceptance/)。每行沿用开发分支的 Rust 记录和提交号。471 项已实现、5 项部分实现、17 项不适用、7 项前端直接复用均为上游原值，适用范围另查[历史复核](../legacy.md)。
2. U 编号和「参考工程补查行」分别定位到 [python.tsv](../units/python.tsv) 的编号及行号，行号从表头 1 开始。用例全名、源码位置、运行边界及变更见[参考工程说明](../units/README.md)。另行补测的名称对应 [direct.json](../../../acceptance/001/direct.json) 的 `cases`。同一 F 可以同时有通过、失败或跳过记录。
3. 「台账指向短测」按专项名查 [service.tsv](service.tsv) 及 [C](../../../acceptance/001/service-C.json)、[D](../../../acceptance/001/service-D.json) 的 `attempts`。按 [suites.tsv](suites.tsv) 查原提交及行号。「台账指向其他脚本」只表示未列入这 234 项。另行运行的专项按自己的证据判断。
4. [review.tsv](review.tsv) 仅复核找不到通过 U 或新增通过用例关联的 F。「C专项」逐个对应固定后端的 `scripts/test_rust_<专项名>.py`，「Cargo定位」取 [rust.tsv](rust.tsv) 的固定源码位置，「其他证据」相对 [docs/acceptance/001](../../../acceptance/001/)。阅读范围和限制须一起看。多值用竖线分隔，空项用「—」表示。

## 参考工程与补测

| 关联类型 | 不重复的 F | 不重复的用例 | F 与用例关联数 |
| --- | ---: | ---: | ---: |
| 原编号同名通过 | 432 | 595 | 886 |
| 新增用例补查通过 | 2 | 5 | 5 |
| Windows 条件跳过 | 7 | 9 | 13 |
| 仅历史名称 | 1 | 1 | 1 |
| 主线单独补测通过 | 14 | 16 | 16 |
| 主线单独补测失败 | 1 | 1 | 1 |

- 432 项之外，F24-035 仅由三条新增用例关联。F18-016 已有 U0526、U0530 通过，另有两条新用例。历史 U0529 按旧名称保留。合计 433 项有通过的参考工程关联。U0990～U0998 全部跳过，F01-047、F05-033 虽有其他通过用例，仍缺相应平台条件。
- 其余 67 项包括主线标记的 33 项「待补直接用例」。[17 个单独补测](../../../acceptance/001/direct.md)落在其中 14 个 F。补测不增加 U 编号，原始 67 项和失败均保留。对照[版本及队列](../../../acceptance/001/maintenance.md)、[空白会话](../../../acceptance/001/blank.md)、[主线独立打包](../../../acceptance/001/original-package.md)和[个人资料](../../../acceptance/001/personal.json)等已提交记录逐条复核。

| 复核结果 | 项数 | 尚需处理 |
| --- | ---: | --- |
| 部分验证 | 51 | 仅确认表列条件。优先查 F11-002、F11-006 的 WebKit 首条回执刷新问题 INT-035，另核对 F01-002 默认状态目录、F24-030 版本调用差异和各项未覆盖条件 |
| 未通过 | 2 | F19-007 的正常翻页和回环拒绝通过，空字符串名称在四组 H065、H097 均保留，见[模型记录](../../../acceptance/001/models.json)及 INT-036。F24-103 保留 B 前端失败、C 参考失败及 C、D 可信审计未完成，见 INT-018 |
| 环境受限 | 4 | F01-010、049、050、051 要求平台实测。Linux 方法检查及模拟平台不能关闭这些条件 |
| 未测试 | 8 | F24-079 固定发布入口、093 与 139～141 登录助手、106 只读 SSH、130 独立 FRP 模板、131 Python 开发脚本。仅核对静态位置，未操作真实服务和目标 |
| 不适用 | 2 | F24-115、116 只排除已退出当前发行的图形窗口或安装器。现行命令行和目标平台另计 |

[问题清单](../../../issues/README.md)跟踪复验。部分验证可以同时存在未决问题。33 个「待补直接用例」中 24 个部分验证、7 个未测试、1 个未通过、1 个不适用。复核不改主线验收记录或两端台账。

## Rust 证据可追溯到哪一步

[固定版本](../../../acceptance/001/versions.json)中的后端为 `dc3b2d55`。对每项取 `docs/progress/backend.jsonl` 最近的更新，未更新则取实现记录。只认 `locations` 中精确的脚本路径和行号、`evidence.command` 中的脚本字面路径及两种逐名列举的循环。工具不执行台账命令。泛称、前缀、相似名称、非 Python 驱动和历史更新未纳入这组统计。

| 台账来源 | F 数 | 脚本数 | 关联数 | 在 C 短测内的 F | 在 C 短测内的脚本 | 在 C 短测内的关联 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 脚本与行号 | 113 | 64 | 132 | 83 | 41 | 93 |
| 命令 | 81 | 48 | 290 | 81 | 48 | 290 |
| 合计 | 194 | 112 | 422 | 164 | 89 | 383 |

- 30 项仅指向范围外脚本。F21-062 和 F24-104 兼有范围内外的脚本。306 项未找到上述形式的精确引用。人工复核另列 33 个 F 与 34 个 C 专项的 37 条关系，含台账未直接指向的 13 个专项，和自动提取分列。
- 两处 shell 测试定位在 234 项之外，分别为 F24-078 的 `510d25b8:scripts/test_rust_release_journal.sh:153-225` 和 F24-106 的 `2dd156b8:scripts/test-rust-native-clients.sh:18-42`。对应的 Python 脚本 `switch`、`native_readonly` 分开查表。Rust 源码位置还包含实现函数，只有在审读了测试断言后才关联到人工复核的 F。
- 行号按台账所列提交核对，不能直接平移到本批。422 条关联中 286 条脚本内容相同，132 条有变化。另 4 条均来自 F04-009 的命令循环。所列 `7a588318` 没有 `history_browser`、`p0_routes`、`project_boundary`、`windows_fixture` 四个同名文件。本批有文件且 C 均首次成功，仍无法用该旧提交还原这四条命令。
- [C 服务](../../../acceptance/001/service.md)使用原版页面和 Rust 程序。234 个专项排除 `soak`。223 个初次成功，11 个初次失败后 6 个重试成功、5 个在调整临时测试副本后成功。`initial`、`repeat`、`adapted` 后记录退出码，0 为成功。末次采样为成功记录中去重的 HTTP 观测数，32 个专项为 0。样本数不能换算请求数或业务断言数。这里保留全部首试和重试。
- [D 服务](../../../acceptance/001/service-D.md)在新版页面和 Rust 程序上独立运行相同的 234 项。230 项首次成功，账号切换的 `late` 原样重试成功，另有 `appearance_browser`、`package_info`、`platform_package` 三项适配后成功。32 项无 HTTP 观测。D 结果单列，保留 INT-015、INT-038 及原 67 项人工复核口径。
- [Rust 方法测试](rust.tsv)按固定目录和模块取完整名称，排序后核对 [native.json](../../../acceptance/001/native.json) 的三份 Cargo 运行号、通过名称摘要和忽略清单。三份分别来自 C 工程、C 独立后端和 D 工程。每份通过相同的 496 项，4 项默认跳过。另有 5 项 Windows 源码测试未编入 Linux。复核表只引用有名称证明且人工读过断言的 17 项，涉及 12 个 F。独立驱动的附加检查见 `filtered`，不能抹去默认跳过。

## 离线复算

从完整联调检出执行，需要批次固定的 Git 对象、台账所列实现提交及证据版本 `faa28759`。[生成器](../../../../integration/nonweb.py)核对同批输入、逐次结果、批准脚本、Cargo 名称摘要和 F24-155 两组声明与锁定版本。人工判断作为独立输入，工具检查编号、名称、引用、缺项和补测失败是否保留。它不运行产品、浏览器、台账命令或安装流程。

```bash
umask 077
space=$(mktemp -d)
python3 -EsB -m unittest discover -s integration -p test_nonweb.py
python3 -EsB integration/nonweb.py integration/batches/001.json "$space/replay" --include-d
for file in features.tsv suites.tsv service.tsv rust.tsv summary.json
do
  cmp "docs/comparison/001/nonweb/$file" "$space/replay/$file"
done
```

复算时需检出已包含 C、D 两份报告的联调提交。工具独立核对两组程序摘要、运行号和各 234 个专项。去掉 `--include-d` 可在新目录仅生成 C 组短测列。

补充验证见[本地开发入口](../../../acceptance/001/local-helpers.md)。F24-131 的解释器和参数转发已另测 27 项。F24-079 和 F24-130 仅有静态证据。原始 67 项复核及其统计仍保留。
