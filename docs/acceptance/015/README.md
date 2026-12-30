# 015 · 目录不可用、上传焦点与计划拒绝

[四方提交](../../../integration/batches/015.json) · [增量矩阵](increment.json) · [冻结记录](freeze.json) · [来源](versions.json) · [前批对照](../014/README.md)

主线 `315a1e8b`，后端 `cae2643a`，前端 `22caed21`，联调 `13a05c76`。与 014 相比，前端有五个提交、18 个文件变化。只重建 B、D，A、C 无新版页面。这批结果与 [010 完整候选](../010/README.md)分别保留。

- `682f82e6` 保存单目录构建与分版结果，包括前端自测的冷启动及重发失败，不能替代本次运行。
- `723cac70` 让目录不可用时仍有只读状态栏，撤权应清退会话。实际变更在 `SessionWorkspace.vue`。
- `651a2369` 修改浏览器回执断言，排除点击前已取消的控制请求，保留版本不匹配的失败条件。
- `e062a779` 更新选件确认按钮的禁用和焦点处理，涉及 `SessionWorkspace.vue` 和 `useAttachments.ts`。
- `22caed21` 增加计划拒绝及切换流程图时的取消检查。

## 同一批增量构建

[前端工具隔离自检](frontend-checks.json)共 16 模块、143 项通过。Devtool 0.35.14 按本批输入分别完成 B、D 的集成构建与运行。两端页面文件均为 281 个，SHA-256 前缀均为 `0c33ecdcc162`。完整摘要和各自运行号见增量矩阵。

| 组合 | 字节 | 单文件 SHA-256 前缀 | 启动与连接 |
| --- | ---: | --- | --- |
| B 新版 Web、Python | 48,950,648 | `0f14ae1075d8` | 首次启动、HTTPS、双向通道、改密和重启 |
| D 新版 Web、Rust | 30,873,592 | `ffc80b49e0e1` | 合成目标、双客户端、活动会话、增量及审批 |

## 同输入核对

[检查入口](../../../integration/selection_015.py)将 `22caed21` 新增的两对浏览器用例分别放入隔离测试副本。旧页面使用原构建和服务，仅在临时测试目录补上这四个文件。B 直接运行 Python 原件。D 显式选择 Rust 服务，替换原先只接受额度占位响应的历史前置条件，要求实际额度可用、无占位响应、原生读取一次。保留目录 503、只读、恢复、目标和会话绑定、计划拒绝回执、草稿及原生写入计数检查。模拟触摸和桌面均使用合成身份和回环目标。

[014 Chromium 桌面参照](conditions/prior.jsonl)中 B、D 的计划拒绝均通过，状态栏均在完成初始作用域检查后超时。独立[桌面复验和触摸参照](conditions/prior-strip.jsonl)的四次状态栏检查也都超时。两份文件保留 014 的批次与运行号。诊断行号指向查询连接标签的公共函数，不能单凭最后一个成功标记归因。两批对照不能替代用户真实设备验证。

[015 三内核双视口](conditions/current.jsonl)共 36/36 通过。每个组合有 6 次双客户端先导、6 次目录读取失败与恢复、6 次计划拒绝。新页面在 503 后保留只读连接提示，旧模型和可写入口撤下，清空搜索后原代次的显示恢复。计划检查先读控制、再由合成对端改变协作模式，保留拒绝回执、错误提示和输入，未触发新的原生轮次、追加、设置更新或审批答复。

[INT-063 新旧断言对照](preflight.md)单独使用共享 Python 测试环境。015 的 B、D 构建分别重跑回执浏览器整套 6/6、单项各 2/2。额外合成一次点击前取消时，新版用例能识别实际发送的控制响应，新旧均拒绝错误版本。此结论不覆盖独立服务的完整业务。

### 重放命令

在私有目录中按[运行约定](../../../integration/README.md)准备矩阵和解释器。每组必须使用空的新输出目录。完整前置、原件、复验和其他后端参照各自保留。以下以 015 为例，014 参照改用该批输入、清单及目录，首轮限定 Chromium 桌面，第二轮只选 `strip` 且含触摸。

```bash
for g in B D
do
  "$PYTHON" -EsB integration/selection_015.py integration/batches/015.json "$MATRIX" "$NEW/$g" \
    --groups "$g" --cases strip refusal --engines chromium firefox webkit --views desktop touch
done
python3 -EsB integration/selection_015.py publish integration/batches/015.json "$MATRIX" "$NEW/current.jsonl" \
  "$NEW/B" "$NEW/D" --groups B D --cases strip refusal
```

[分支清单对照](../../comparison/015/ledger/README.md)将相对 001 和 010 的变化分开，保留 3 个已自报的功能差距。

## 附件确认与落盘

[焦点与目录对照](upload.md)保留首次无效夹具及校正后的独立结果。两套服务都出现写入新目录，仍按 [INT-055](../../issues/INT-055.md) 阻塞收录。

[016 新增回执检查在本版的对照](../../issues/INT-065.md)中，B、D 共 12 次停在核对恢复。两次独立诊断均读到旧提示。

## 系统配色复核

[D 工程首轮](engineering-D-first.json)完整归档 9 套前端 TAP，共 1,420 项通过，随后 `tab-sessions.mjs:280` 读取浏览器配色为浅色，预期深色。工程于此退出 1，尚未执行后端检查。[B 工程](engineering-B.json)独立完成。可用 `python3 -EsB integration/browser_color_prefix.py "$WORK/engineering-015-D" "$OUT"` 对首轮原件复算，输出至新文件。

[两次同脚本重放及一次带计时的对照](theme.md)均通过。计时样本开始时文档根节点已是深色，不能解释首报的两个独立读取。[INT-066](../../issues/INT-066.md)保持待定位。

## 目标管理范围变化的两套预期

[原输入](../../../integration/current_goals.py)模拟浏览器读到目标已不再可管理。[B 的 6 次复验](permission-repeat-B.jsonl)和 [D 的 6 次复验](permission-repeat-D.jsonl)都仍在 `FE8.limits.enabled` 之后未达预期。这里不能代替仍有管理权、仅无法开始工作的输入。INT-044 还需分别核对原窗恢复、主动关闭和自动撤下时如何处理草稿。

[单独观察页面撤下](dismiss.jsonl)时，B 的 6 次和 D 的 4 次完成。D 的 Chromium 桌面未形成有效报告，触摸未通过断言。[两次重放](dismiss-repeat.jsonl)均完成。达到撤下条件不等同于通过原有 W19-274 的编辑器要求。

[D 的另两次预检重放](preflight-repeat.jsonl)在 Chromium、Firefox 触摸均完成。上述五个文件合计含 28 条通过的双设备先导，先导未计作业务结论。

## 23 类相邻检查

[288 条首轮记录](adjacent.jsonl)取同批 B、D 各自单文件，每组各 23 类业务 × 3 内核 × 2 视口，另有 6 次先导。覆盖目录与可用状态、草稿、待办、回执、目标权限、计划，以及发送的目标绑定、修订和权限变化。B 首轮 138/144 通过，D 首轮 136/144 通过，12 次先导全部通过。按组、场景、内核、视口、批号和运行号与上节的复验一一匹配。

| 首轮未通过 | 原始位置 | 对应复验 |
| --- | --- | --- |
| B、D 的管理范围变化各 6 次 | 通过 `FE8.limits.enabled` 后等待超时 | 12 次仍未通过，保留 INT-044 |
| D Chromium 与 Firefox 触摸各 1 次发送前预检 | 通过 `FE8.H088.goal` 后等待超时 | 2 次均通过，保留 INT-045 的首次等待中断 |

另做的撤下观察使用另一套断言，单独计数。使用[同批执行入口](../../../integration/paired.py)和[汇总工具](../../../integration/rollup.py)时，按各文件的 `case`、`engine`、`view` 选取输入并保留两个独立运行目录。

## 工程复核

[D 首轮](engineering-D-first.json)在桌面配色读取中断。随后在新目录从相同来源重新构建，原样执行，工作台 695 项全部通过，桌面配色检查越过 [INT-066](../../issues/INT-066.md) 的原断点。首轮失败仍保留，复验通过无法确定当时是否有时序问题。

[B 工程记录](engineering-B.json)和 [D 工程记录](engineering-D.json)中的程序均与各自的同批构建逐字节一致。两组各有 1420 个归档的前端 TAP 检查通过，其中 FE13 有 385 个。两组 Python 各 1,011 项，跳过 10 项。[质量核对](quality.json)另列 Cargo 通过 499 项、忽略 4 项。B 退出 0，D 到达可信审计后退出 2，仍缺 [INT-018](../../issues/README.md) 所需的完整审计材料。
