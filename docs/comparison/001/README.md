# 001 · 前后端独立联调对照表

[固定版本](../../acceptance/001/versions.json) · [清单总览](../../product-inventory/README.md) · [本批进度](../../progress/integration.md) · [计数与待补用例编号](counts.json)

三方台账通过原编号连接。产品定义、前置条件和验收要求仍由主线维护。表中“前端记录”和“Rust 记录”表示各开发分支的最近一次记录。联调各组通过与失败另按批次、版本及场景保存，未取得独立证据的项保持未验。

| 查询入口 | 核对结果 |
| --- | --- |
| [功能与验收入口](features.tsv) | 1,442 项 F。942 项有直接交互，另外 500 项中 334 项只列服务端位置，159 项涉及两端，7 项只列前端位置。无直接交互的条目保留独立验收条件。 |
| [逐条交互与后继](interactions.tsv) | 7,152 个生效 W 和 6 个替换编号。8,388 条 F/W 关联双向一致。每个有效编号均有前端记录。主线归属与前端台账一致。 |
| [操作与调用关系](operations.tsv) | 140 个操作编号。114 个 HTTP 方法和路径逐一匹配 OpenAPI。另有 2 个页面资源编号和 24 个 WebSocket 编号。6,081 条直接 W/操作关系双向一致。 |
| [事件与终端](websocket.tsv) | events 通道 29 条、terminal 通道 37 条。每条消息或控制行为均能反查唯一操作和主责功能。 |

## 证据怎么读

用 UTF-8 和制表符打开表格，多个编号用竖线分隔。空格位以“—”表示。以 @ 等特殊字符开头的文本加单引号。按首列编号反查主线的[功能](../../product-inventory/features/)、[交互](../../product-inventory/interactions/)和[验收记录](../../product-inventory/acceptance/)。操作主责、直接调用、前置条件和示例分列。部分功能使用其他功能负责的接口，不能凭路径推定责任。

[前端台账](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/docs/progress/frontend.jsonl)有 4,169 条已验证通过、2,983 条部分验证，已替换编号不计入。证据位置相对该提交的 `docs/progress/`。覆盖条件包含模拟接口、浏览器与特定服务，每次联调需另查实际服务和写入。

[后端台账](https://github.com/wanguo99/codex-rc/blob/dc3b2d55a05ae1e7d5e245beead5f465daf20618/docs/progress/backend.jsonl)中原队列 940 项加 F21-140、F21-141，其中 937 项已实现。F01-010、F01-049、F01-050、F01-051、F05-033 仍为部分实现。全表另有 371 项记录为前端直接复用、18 项记录为不适用。后续逐项复查依据。

主线验收记录中 **92 个 F 标为待补直接用例**，其中 33 项同时缺少直接 W。筛选功能表中的“主线证据类型”与“生效W”即可定位。优先核对其中 15 项 F24 运维功能。条件命中、驱动行和静态定位不能替代直接业务断言。

## 复算

在获取四个提交的完整联调检出中，用一个不存在的新目录运行。脚本以提交对象为准，重复编号、缺少映射、后继循环、无效操作、HTTP 路径或事件不一致均会失败。

```bash
python3 -EsB integration/coverage_index.py integration/batches/001.json .local/check-001
for file in counts.json features.tsv interactions.tsv operations.tsv websocket.tsv
do
  cmp "docs/comparison/001/$file" ".local/check-001/$file"
done
```

[Python 用例逐项对照](units/README.md)可反查 1,002 个 U、780 个 Y 及工程新增的 11 条测试。首轮跳过、两个旧计划条件和独立脚本分列。

[分组运行索引生成和读表方法](../../../integration/README.md#各组按编号的证据索引)说明怎样追查单场、归档和 Python 参考记录。所有失败关联、未运行到的断言和独立服务检查均需分别核对。

[历史任务复查规则](triage/README.md)说明如何从 Rust 的首轮和重放记录追溯固定脚本条件、同一输入的其他内核结果与邻近实测。相同旧断言和业务通过分别判断。

[版本管理逐项对照](versions/README.md)覆盖 17 项功能与 120 条交互，区分已观察主路径、局部断言和未验条件。安装、更新任务均为合成。

[无直接 W 的 500 项功能](nonweb/README.md)可按功能号追查参考测试、服务专项、Cargo 测试及单独复核结果。指向测试文件不代表覆盖完整功能。

[协议实测](protocols/README.md)按 HTTP 操作及两条 WebSocket 通道分别列四组证据。与接口清单、旧台账、各次失败相互参照。

[历史 113 项去向](backlog/README.md)分列 16 个版本管理 F 和 97 个服务、运维 F。两份开发台账、主线验收条件和 C、D 各次服务结果可分别复算。

## 按同一输入查四组差异

[跨组浏览器对照](pairs/README.md)按文件、场景、内核和视口分别列出结果及原始行号。可以从只有 D 未完成的六行追至具体条件及独立重试。

[历史工作台三内核实测](ui/README.md)分别核对 A 和 B 的 215 个文件，完整保留首轮、原组复测和拆分证据。
