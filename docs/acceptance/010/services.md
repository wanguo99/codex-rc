# 010 · Rust 服务与通道

[同批来源](matrix.json) · [C 服务](service-C.json) · [D 服务](service-D.json) · [C 通道](channels-C.json) · [D 通道](channels-D.json) · [隔离与复算](service-methods.md) · [007 对照](../007/services.md)

每组 234 项。C 使用原版 Web，D 使用新版 Web。下表按各组独立运行统计。所有首败都用原脚本、原时限和新副本各复验一次，只有两种包来源断言另做了适配。每项依次可查 `attempts.<名称>` 的 `initial`、`repeat` 和适用时的 `adapted`。

| 组 | 首轮通过 | 原样复验后累计通过 | 适配另验 | 仍未完成的业务检查 |
| --- | ---: | ---: | --- | --- |
| C | 231/234 | 232/234 | 2 项通过 | 业务项均已完成，首次停服异常待核实 |
| D | 227/234 | 230/234 | 2 项通过 | `late`、`chat_controls` |

原样复验与首轮分别记账。两项适配通过只说明独立来源与本批内容一致，不能据此关闭 INT-015 或替代 INT-018 所需的发行审计。

## 首败与独立复验

| 组和专项 | 首次到达的检查 | 同条件复验 |
| --- | --- | --- |
| C `history_cache` | Python 的 count 和 per_turn 已通过。pressure 清理时参考进程退出码非零，未记该段完成，未到 Rust | Python 和 Rust 的 count、per_turn、pressure 六段均通过 |
| D `admin_cli` | Python 完成。Rust 在合成初始化阶段达到 15 秒 CLI 时限 | Python 和 Rust 均完成 |
| D `order_keys` | Python 跨目标同号的第二个边界检查记录 1 个 GET，预期为空。未到 Rust 和单目标 | 两侧各通过跨目标和单目标。成功样本两侧均出现 H114 的 200 |
| D `target_browser` | Python 完成。Rust 在 rename 阶段只报 Error，未标记具体步骤 | 两侧均完成，含改名、取消与移除 |
| D `late` | Python 完成。Rust 在切换身份后等待迟到回执时中止 | 同阶段再次中止，未到后续内容断言，保留 INT-038 |
| D `chat_controls` | 开启终端的 Python 参照在默认进入计划并返回时超时，四段未完成第一段 | 开启终端的两侧均通过。关闭终端后 Python 从菜单进入计划并返回时超时，未到关闭终端的 Rust 段，保留 INT-053 |
| C、D `package_info`、`platform_package` | 均要求 Web 和 Rust 来自相同提交 | 均在同一断言失败。另取独立副本，改为核对双来源包记录后均通过 |

[D 组十二次定向复查](timing.md)中，迟到响应和计划返回手势再次出现超时。两次键盘复查均未再观察到请求，保留首轮的 [INT-058](../../issues/INT-058.md)。两次连接改名复查也均完成，首轮具体失败步骤仍未知。

固定后端 `cae2643a` 中，`scripts/test_rust_history_merge.py:223–234` 在退出上下文之后才打印该段完成。C 的异常来自 `scripts/rust_diff_python.py:161–169` 的非零退出分支，不能从中推断缓存裁剪失败或超时。与 INT-014 的清理异常并列排查。D 的 CLI 时限见 `scripts/test_rust_admin_cli.py:61–68,128`。两种单源假设见 `scripts/test_rust_package_info.py:32`、`scripts/rust_build_source.py:36–37`。

对应复算命令的数组如下，重做首轮时按实际失败项调整。

```bash
failures=(history_cache package_info platform_package)
if [[ "$group" == D ]]
then
  failures=(admin_cli chat_controls late order_keys package_info platform_package target_browser)
fi
adapted=(package_info platform_package)
```

## HTTP 样本

两组各有 32 项无 HTTP 样本。汇总有成功采集记录的脚本，每组 Python、Rust 各有 114 个操作出现成功响应，混合来源另列 26 个。两侧 H016 与 H114 均有 200、409、422，H054 均有 200、401、404。不同输入的状态码不能证明同输入行为一致。H101 的 201 也不能确认最终写入目录，另见[上传范围](../../comparison/010/upload-delta.md)。

## 事件、在场与终端

两组首轮各完成 17 个通道专项，58 个场景均有 Python 和 Rust 两侧的完成记录，浏览器部分为 Chromium。补充内核的 `workspace_presence` 在 C、D 的 Firefox、WebKit 四次均完成。终端额外运行分列如下。

| 条件 | C | D |
| --- | --- | --- |
| Firefox 首轮和原样复验 | 两次均止于 Python mobile 的粘贴确认 | 同左 |
| Firefox 仅补足测试事件数据 | Python 和 Rust 各 5 个场景完成 | 同左 |
| WebKit 首轮与原样复验 | 两次均完成 Python 5 场、Rust 前 4 场，止于 Rust replacement | 同左 |
| WebKit 另取两次关闭观察 | Python 两次正常关闭，Rust 两次均各报 1 次错误后关闭 | 同左 |

**INT-027**　`scripts/rust_terminal_browser.mjs:60–65,420–425` 构造并派发粘贴事件，首轮和原样复验都在该阶段超时。未到达 Rust，不能判定 Rust 侧失败。补充版本只在原事件缺内容时提供本次合成输入，再原样执行页面与回显检查。真实设备的系统剪贴板行为仍未验证。

**INT-026**　同脚本第 279–296 行等待替换前的连接关闭。C 首轮明确记录 Socket error，C 复验和 D 两次原样运行只记录该阶段的 Error。四次额外观察分别保留 `closeStatus`，Rust 一侧均有 `closed=true`、`errors=1`、`clean=false`。在观察程序中，关闭后可继续核对新实例、旧连接不可写和远端无额外操作。该结果不能证明原生等待正常完成。其余三次原件的具体报错原因仍未知。
