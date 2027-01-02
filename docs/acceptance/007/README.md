# 007 · 后端 BASE-08 交接后的同批四组复核

[四方固定对象](../../../integration/batches/007.json) · [来源与目录树](versions.json) · [冻结记录](freeze.json) · [前端验收脚本自检](frontend-checks.json)

本批用于复核当前四组的配合，并保留前六批首轮结果。已知数据丢失和功能差距未关闭，不具备收录条件。这里只能用本批本组实际运行的证据判定结果。

| 来源 | 固定提交 | 与 006 的关系 |
| --- | --- | --- |
| main | `315a1e8b` | 正式目录、构建工具和契约不变 |
| feature/rust-rc-frontend | `b302558d` | 新版 Web 与验收脚本不变 |
| feature/rust-rc-backend | `cae2643a` | 只改交接文档，代码与测试目录不变 |
| feature/rust-rc-integration | `cae67a44` | 联调工具和记录有更新 |

核对 `git diff --name-only c8e29306 cae2643a` 只有后端基线、交接、进度和两份说明共五个 Markdown 文件。两端提交的 `rust/` 树同为 `ef372d8eca`，`scripts/` 同为 `2423c0f8a4`，`tests/` 同为 `f0a96c8d1b`。06 到 07 之间没有后端产品修复，不能凭版本变化关闭任何问题。

本批从四个已推送对象重新装配独立目录。对前端固定对象在无网络的独立环境运行 `test_fe13*.py`，111 项通过。此项只验证验收工具。浏览器、服务、构建和产品断言各自报告。

[开发分支交接核查](upstream.md)按 `fcea7bbd` 审核前后端分支交付的版本、覆盖与限制。此后又确认 [INT-048](../../issues/INT-048.md)，复核时应加入重接后目录回执迟到的目标草稿。

## Devtool 0.35.14 的同批四组

[四组构建回执](matrix.json)由完整矩阵校验生成。先 A、B 各自构建 Web，再由 C、D 分别复用本批 A、B 已核对的同一套 Web 资源。每组都有独立的服务单文件和测试运行号。将 A 的页面替换到 B 或 D 的反例均被拒绝。

| 组合 | Web 文件 | 页面摘要前缀 | 程序字节 | 程序摘要前缀 |
| --- | ---: | --- | ---: | --- |
| A 原版 Web、Python | 221 | `a60ffc8017a1` | 48,880,336 | `31c3f32dd639` |
| B 新版 Web、Python | 275 | `490142d2404c` | 48,943,464 | `6768a140d91a` |
| C 原版 Web、Rust | 221 | `a60ffc8017a1` | 30,866,680 | `4caaadbb7d3e` |
| D 新版 Web、Rust | 275 | `490142d2404c` | 30,880,760 | `453665404457` |

A 的程序摘要与 001 一致，B 与 005 一致。C/D 的页面摘要与 006 一致，程序摘要均有变化，每个多 128 字节。Rust 提交信息也已更新，不能将 006 的单文件当成本批程序。四组 `test-integration` 均通过，独立验证 HTTPS 资源、压缩和接入。完整工程检查、双设备浏览器业务、导入与回退另计。[同批重放入口](../../../integration/README.md#007-同批浏览器复验)。

[退出与自动重连](reconnect.md)分别复验 INT-013、INT-016。四十次首次中断及同状态重启后的终止均正常，接收旧库的目标依旧未自动连上。

## 旧版目录帧和恢复

[007 的 E04 页面记录](catalog-version.json)在 Chromium 对 A、B 各重放四种目标快照，两组均为 4/4。沿用 [001 的输入和断言](../001/catalog-version.md)，检查偏好修订缺省时只对对应目标补读、修订齐全后停止补读、选择和恢复标志，以及无多余写入。真实页面配模拟 HTTP 和 WebSocket。F14-030、W22-127 保留部分验证，未测 C、D 的实际传输。

先用 `history_lab.py --prepare` 生成 007 的 A、B 依赖，再用 `catalog_version.py --batch 007` 和该批次目录独立执行。脚本内的 001 标记用于固定历史夹具。批次取自实际矩阵、部署和依赖三处一致的绑定。

[INT-049 排序冲突的双层观测](../006/order.md)中，本批 D 的 Python、Rust 共八场独立诊断达到断言。保留 006 的原始失败，007 原脚本另行统计。

[两类草稿丢失与主动保存](drafts.md)核对 INT-006、INT-048 和 INT-050，保留未到达断言、原始失败和独立诊断。

[继承和回退实测](inheritance/README.md)分别使用 A、C、D 的实际单文件验证计划、阅读、排序、设备订阅和未决操作的变化。两条链路各五阶段均完成，首次接入需要手动重连。

[H054 四组单文件验证](batch-integrity.md)完成了缺失、内容与摘要不一致及恢复备份的同输入对照。损坏时，A、B 可见原批次，C、D 返回 404。

[计划应用与回执核对](plan-apply.md)保留 INT-023 的主机断言和独立 H100 专项。20 场都核对了操作和原生次序。

[旧格式偏好写入](preference-retention.md)按 F21-138、W24-788 核对两个菜单字段、计划排序和聊天设置的同时保留。拒绝旧修订与无效值后重读未发现部分更新。

[原始预期和诊断](diagnostics.md)对照了计划等待、回环、权限与预检、设备退场、排序和历史夹具。每次复验保留原结果。

[INT-047 关闭后待办恢复](dismissal.md)三轮独立观察中，A 有一轮未取得恢复后的详情，C 三轮均取得。

## 会话列表的选中高亮

[浏览器结果](selection.json)补查 W08-071、072 在[前端进度记录](../../comparison/007/ledger/remaining.tsv)中列出的置顶、背景和侧标。使用[固定的 FE11 测试脚本](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/fe11_catalog_highlight.mjs#L91-L171)，A、B 各自的实际页面和模拟接口。Chromium、Firefox、WebKit 桌面及模拟触摸各 1 次，A 6/6、B 6/6。

先在一个目标置顶，另一个目标保持普通行。两目标使用相同的原生会话编号，切换时核对代次、标题和唯一的 `aria-current`。深色与浅色下选中背景均与两类未选中背景不同，选中侧有内嵌色条，其他行恢复各自原样。桌面另验鼠标悬停、键盘及关闭菜单后焦点，模拟触摸检查返回列表。观察的是浏览器计算样式，不含截图像素、实体设备、线上主题和真正的后端状态。

```bash
python -EsB integration/selection_observation.py "$matrix" "$fe/.local" "$browsers" "$space/selection-007"
python3 -EsB -m unittest discover -s integration -p test_selection_observation.py
```

先在 007 依赖目录用 `history_lab.py --prepare` 准备两组。报告按页面、内核、视口记录，和历史浏览器套件分开统计。

[固定页面负载与焦点复验](performance.md)核对 2,000 个会话、1,200 条消息、90 次启动和 36 个视口脚本。A 的 4 个失败均复现，B 完成 18 个视口脚本。

[重新进入目标](goal-reentry.md)保留管理标志改变后的两条入口。A 手动关窗前保留编辑，重开后显示原方案或无旧稿入口。

[原版工程复验](engineering.md)按本批重新核对 Python 1,011 项、原版工作台 406 项、操作 58 项及 17 项主线直接检查。空名称模型仍入列。

[A 组终端状态补测](../001/terminal-states.md)使用本批主线源码。七项受控条件均取得预期业务帧。

[双端与模拟终端完成](../001/completion.md)串联两端撤卡、前台抑制和后台去重投递。本批 A 六次均未产生原生代答。

[A 组消息格式变化](../001/message-states.md)以模拟接口复核本批原版 Web 的历史重订阅、草稿和终端检查提示。

[普通模式重新生成计划](../001/regenerate.md)在本批 A 的两个子场景中均提前解除等待，取消和确认次数正确。

[A 组业务回执](A-observations.md)按原版 Web 与 Python 源码服务单列首轮和追加观察。

[服务方法与模型目录](service-methods.md)分别复验四个单文件、独立命令和离线测试。两处模型目录在四组都保留空名称，INT-036 未关闭。

[原版独立包复核](original-review.md)将同一主线原件与本批构建核对，单列打包前后摘要和审计限制。[数据与回退](migration.md)按服务类型、版本、失败保护及自动接入分列，新增 12 组离线检查，跨程序双端首轮仍为 35/48。

[双端完成补测](completion-groups.md)确认 B、C、D 18 场均撤去待办且没有网页代答。原版和新版 Python 各核对实际入队与本地模拟投递。Rust 组逐端回读 H052，未在本次双端条件下模拟推送提供方。

[服务与通道对照](services.md)保留每组 234 项首轮和复验。WebKit 的 D 组终端替换仍有报错后关闭，保留 INT-026。

[在途切换与人工核对](transitions.md)按组核验结果未知、发送、补充、中断和上传。[WebKit 上传诊断](upload-transport.md)将转发丢失请求体与 A 模拟触摸的页面错误拆开。

[同批模拟工作台 A/B](../../comparison/007/ui/README.md)三内核首轮各 4,368 项。A 通过 4,160 项，B 通过 4,311 项。两组各有一次跳过。

[发送与补充](delivery.jsonl)首轮 503/504 通过，含独立双端先导。D Firefox 桌面 `delivery-scope-binding` 停在登录超时，未进入业务检查。[同输入单独重放](delivery-repeat.jsonl)先导 15 个检查和主体 4 个检查均通过。首轮仍记失败，未获得可归因的服务写入异常。

[协议逐项对照](../../comparison/007/protocols/README.md)保留 10,876 个 HTTP 去重样本及 47 条通道观察。HTTP 的 114 个操作和消息契约的 66 条定义按组逐一标记。读到状态码或事件不等于完整业务通过。

[上传与发送](writes.jsonl)120 场中，A、B 各 30/30，C、D 各 18/30。两种 Rust 配对在上传期间点击发送或按回车均未取得报告，24 次均不能推断原生次数。[单列串行能力](serial.jsonl)后，四组各 18/18，含每组 6 次先导和 12 次主体。保留 INT-041 的两套输入。

[正式浏览器全量对照](../../comparison/007/pairs/review/README.md)涵盖 43 套首轮和 75 条追加记录。另行原样复测 6 个输入，保留相应的 6 次独立客户端接入。A、B 的 [WebKit 桌面成员检查](retests/member.jsonl)各通过一次。Chromium 的 [C 触摸请求](retests/transport-C.jsonl)、[D 桌面和触摸请求](retests/transport-D.jsonl)及 [D 桌面读取](retests/trace-D.jsonl)均通过。这 12 条新增记录只用于复验，不写回首轮统计。

## 原版、新版 Web 接 Rust 的归档重放

两个组合各取 2,283 个历史输入。每组先导 5 条另存，首次未达到历史观察的输入各独立重放一次，按任务名核对四个分段，无重复或缺失。

| 组合 | 首轮符合历史观察 | 首轮未符合 | 重放后新增符合 | 末轮仍未符合 | W 有部分直接或间接记录 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [C](archive-C/summary.json) | 610 | 1,673 | 3 | 1,670 | [1,733](../../comparison/007/runtime/C/interactions.tsv) |
| [D](archive-D/summary.json) | 663 | 1,620 | 4 | 1,616 | [1,772](../../comparison/007/runtime/D/interactions.tsv) |

历史预期和当前业务断言分别统计。状态按[原版页面](../../comparison/007/runtime/C/results.json)与[新版页面](../../comparison/007/runtime/D/results.json)的各自来源复算。没有将读到编号、此前通过或脚本退出直接换算为整项功能等价。

## A 历史任务与参考范围

[2,556 个原始输入](archive-A/summary.json)中有 2,245 个取得观察。对首轮其余 311 个逐个复验，13 个后续取得观察，298 个仍未取得。[609 条失败记录](../../comparison/007/baseline/triage/details.tsv)另附 24 条草稿通知的核对信息。按[任务名](../../comparison/007/baseline/triage/failures.tsv)保留两次状态。历史任务无法取得观察有多种原因，不能直接按产品问题计数。

[按交互核对](../../comparison/007/runtime/A/results.json)列出部分验证 3,371 个、未测 3,781 个，另有 6 个历史编号转查后继。[分层对照](../../comparison/007/baseline/scope/summary.json)另列直接联调、归档、条件、模拟和参考依据。模拟三核、Python 参考等不增加直接通过数。

## B 历史复验与四组交集

[B 首轮 2,556 个输入及复验](archive-B/summary.json)中，首轮 2,424 个取得观察。132 个首败全部在独立目录重放，10 个随后取得观察，122 个仍未取得。[逐次记录](archive-B/jobs.jsonl)保留 2,688 行。[B 交互核对](../../comparison/007/runtime/B/results.json)中 3,625 个部分验证、3,527 个未测，另有 6 个历史编号转查后继。

[四组对照](../../comparison/007/README.md#四组交集与末次观察)分别核对同输入的浏览器首轮和历史重放。B 相对 A 尚有 59 个独有未决输入。D 相对其余三组的独有失败中，浏览器首轮 4 个、历史重放末次 5 个。两套数据不得相加计为产品缺陷。
