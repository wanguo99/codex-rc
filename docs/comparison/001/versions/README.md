# 001 · 版本管理交互实测范围

[逐条交互与缺口](interactions.tsv) · [场景计数与回执摘要](receipts.json) · [固定来源与分项统计](summary.json) · [完整清单对照](../interactions.tsv)

本次只核对批次 001 已完成的三套浏览器与服务试验。按主线 `315a1e8b` 的交互映射，F24-004～016、F24-018～021 关联 **120 条生效交互**。含另有归属的 W22-129～134。W24-652 归 F21-058，未纳入本次统计。

| 证据层级 | 条数 | 如何使用 |
| --- | ---: | --- |
| 主路径 | 51 | 对应操作和关键可见结果有直接断言。最后一列列出例外、样式、真实执行等未验条件。 |
| 局部 | 43 | 已核实部分条件，仍缺关键分支、完整提示、顺序或服务一侧的正例。 |
| 缺口 | 26 | 对应触发条件或关键结果没有直接断言。行号仅定位最接近的已测场景，用于解释差距。 |

这些层级描述本批证据。各开发分支的验证状态保持原记录。缺口不表示产品失败，三套脚本也不能代表整个功能通过。

## 运行证据

按[构建矩阵](../../../acceptance/001/matrix.json)分别核对 C 的原版 Web 和 D 的新版 Web。每套脚本均使用该组 Rust 程序及相同静态资源下的 Python 服务对照。Python 使用隔离参考服务，不能据此认定运行过 A、B 的打包程序。两组浏览器用例各有 22 条 Rust 和 22 条 Python 的 PASS，共 88 条。以下各列按**每组每种服务**统计。

| 试验 | 场景数 | 浏览器 POST | 合成任务数 | 对应场景 |
| --- | ---: | ---: | ---: | --- |
| update_flows | 8 | 20 | 11 | policy、conflict、consent、preview、loss、replaced、rollback、interrupted |
| update_polling | 8 | 3 | 2 | cadence、manual、access、network、restart、planned、expired、revoked |
| update_binding | 6 | 12 | 4 | visibility、portable、github、local、github-race、local-race |
| 合计 | 22 | 35 | 17 | 浏览器写入与服务任务分别计数 |

- C 的[首轮和复测](../../../acceptance/001/service.md)分开保留。三项首轮均缺浏览器目录并退出 1，补齐后复测退出 0。复测日志及采集文件摘要逐项匹配 [service-C.json](../../../acceptance/001/service-C.json)。D 直接使用三份成对的采集文件和 PASS 计数，不从未汇总的脚本推定其他 D 组结果。
- 六份协议采集文件的 `observations` 都是空数组。以上计数来自对应日志和脚本内的浏览器、服务及任务检查。它们不增加 HTTP 采样数。两套 Web 的同名场景计数一致。Python 部分场景另记模拟唤醒次数。浏览器写入数不含夹具的独立检查、拒绝请求或重复核验。任务数含 `replaced` 的两个其他设备检查。
- H006 和 H007 使用隔离服务。候选、签名可用标志、字节计数和安装阶段由合成状态驱动。轮询间隔由浏览器时钟推进，计划中断用例启停私有服务。未访问发行站点，未验证外部定时器、真实下载、包签名、安装、替换、迁移回退或真实设备。安装成功、失败和中断只说明界面、命令、回执与合成状态的关系。日志里的 `F24-132(browser-only)` 也不计为计划任务通过。

## 应先补查的边界

1. W24-629 的 `portable` 场景，两套 Web 的 Python 服务均有候选，两个入口显示未托管说明并隐藏安装。Rust 只读到无候选状态。夹具明确区分便携缓存路径，Rust 仍缺有候选时展示该说明的正例。
2. W24-646、647、780、781 的草稿冻结、内存重读和同一修订再次确认未覆盖。两个设备遇到 409 后整页刷新，只能证明服务保留了先保存的修订。
3. W24-668、669、672、674、678、682、684 仍缺检查返回 5xx、成功但响应体异常、明确拒绝，存储受限，安装返回 5xx，旧回执直接接续另一活动安装和同号 `failed` 终态。丢失 202 回包、提交时 409、`rolledBack` 和 `interrupted` 分别登记。
4. W24-698、702、706、713、714 仍缺本地包下载、未知阶段、连接中断与浮窗的交叉验证。`loss` 的 `unknown` 步骤仍为下载阶段，仅总量为空。浮窗开启时普通断网没有横幅。单独测试的计划更新及 1012 重启都没有活动安装浮窗。

## 定位与复算

`interactions.tsv` 是人工复核表。场景名按上表映射到试验，竖线分隔不同场景。行号取后端 `dc3b2d55` 的 `scripts/rust_update_<试验名后缀>.mjs`，前缀 `p` 指同目录 `test_rust_update_<试验名后缀>.py` 中的驱动、夹具条件或独立核验。Python 驱动同时负责两类服务。脚本标签仅用于校对场景，未用标签批量分配交互结论。

例如 W24-707 可从 `loss:378-380,p166-183` 复核 `rust_update_flows.mjs` 的百分比断言及对应驱动注入的字节数。在 `receipts.json` 中，`flows.cases.loss.offset` 为 5，分别加到两组 `headers` 中对应服务的行号，得到 C 的 Rust 第 81 行和 Python 第 113 行、D 的 Rust 第 83 行和 Python 第 113 行。仓库只保留摘要和去敏字段。

在有固定提交对象的联调检出中运行。默认校验公开计数摘要、原始映射、脚本摘要与行号范围、首轮及复测记录和分项统计。脚本不判定自然语言断言是否充分，不启动服务，也不执行被引用的试验。

```bash
python3 -EsB integration/version_index.py
python3 -EsB -m unittest discover -s integration -p test_version_index.py
```

持有同一批私有采集时可另外核对程序及静态资源摘要、服务标签、PASS 顺序和计数、采集格式及原文件摘要。两个目录都只读本批的 `update_{flows,polling,binding}` 日志和 JSON。可附加 `--out` 指向不存在的新目录，输出两份 JSON 供比对。

```bash
python3 -EsB integration/version_index.py --captures-c "$CAPTURES_C" --captures-d "$CAPTURES_D"
```

另见[两版页面隔离补查](extra/README.md)，保留未实测的服务行为与原先 26 项证据缺口。浏览器模拟单列，不计入服务端已观测次数。

[写入资格与超时补查](extra/limits.md)补齐 W24-662 并复核 25 秒边界。查看[26 条原缺口的对应证据](extra/gap-links.tsv)时，仍须核对每一行给出的未验条件。
