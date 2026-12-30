# 001 · INT-061 · 控制读取失败后的气泡与终端菜单

[001 固定版本](../../../integration/batches/001.json) · [构建](matrix.json) · [独立回执](receipt-guard.json) · [历史定位表](../../comparison/001/triage/B-priorities.md) · [后续 010 单独复查](../010/receipt-guard.md)

**P2，建议由 `feature/rust-rc-frontend` 验收脚本维护者和主线清单维护者核定。** 两处旧断言对界面实现有额外假设，分别涉及控制失效时继续展示本地气泡、配置变化后菜单必须等人关闭。保留 [P21–26 和 P61](../../comparison/001/triage/web/priority-B.tsv) 的旧失败，以下额外回执不替换首轮、不直接销号。未观察到换目标后显示原消息或原草稿。没有据此推断全部回执或终端流程通过。

## 消息核对

[W21-007](../../product-inventory/interactions/W21.md#w21-007) · [F23-045](../../product-inventory/features/F23.md#f23-045) · [W17-086](../../product-inventory/interactions/W17.md#w17-086) · [F12-032](../../product-inventory/features/F12.md#f12-032)

两台独立合成目标使用相同原生会话号。只向第一台发送一次合成消息，保留未知结果并继续编辑。沿用 `05ab68e4:scripts/frontend_acceptance/receipt_publication_pair.mjs:351–478`。H045、H067、H086、H068 的有效读取按原脚本在浏览器交付时受控调整，未改变真实账号权限、服务保存的状态或原始写入。每次诊断都先通过 W21-129、W21-130、W17-077，最后一项验证六种不匹配的终态不核销原操作。

| 时点 | A 原版 Firefox 桌面 | B 新版三内核、桌面与模拟触摸共 6 项 |
| --- | --- | --- |
| 交付带等待标记的控制后，再交付 H086 403 | 提示可见，旧等待标记撤下。未知气泡仍可见 | 6 项提示均可见，旧等待标记均撤下，旧气泡均暂时离开页面 |
| 同一时点的操作与草稿 | 未决编号、两处核对入口和后续草稿均在，禁发 | 6 项相同。原检查继续要求未知气泡可见，故该处均未通过 |
| 恢复控制，H068 按原编号交付明确拒绝 | 提示操作未执行。保留后续草稿，旧编号与两处核对入口清除，气泡不再标为未知 | 6 项气泡均重新可见，提示、草稿、未决编号和入口均与 A 一致 |
| 打开第二台的同号会话 | 只见新目标正文，输入为空，无原消息和输入区错误 | 6 项相同。未见第一台正文、消息或草稿，两种错误均未显示 |
| 合成服务后置核查 | 第一台、第二台原生 `turn/start` 为 1、0 | 每次分别 1、0。两台均调用原夹具的完整写入检查，未自动重发 |

B 的 `denied.unknown=false` 使 `cleared=false`。原 `&&` 求值跳过等待标记和切换后的三个检查，故 `denied` 没有 `unmarked`，`switched` 为空。这些值没有被补成通过。`control.hiddenMarker` 和 `after` 分别来自独立补读，后者在旧联合表达式求值完成后采集。仅代表该次切换后观察时点，不涵盖逐帧瞬态、撤权或真实拒绝。

代码对照支持暂隐的解释。前端 `05ab68e4` 的 `rust-frontend/src/application/commands/commandStore.ts:279–283` 在控制失败时使控制失效。`workspace/SessionWorkspace.vue:621–624,663–674` 和 `workspace/transcriptStore.ts:320–324,335–339` 负责暂停或恢复输入核验。`features/operations/outgoingMessages.ts:68–72` 在未核验时隐藏本地预览。后三处均相对 `rust-frontend/src/`。建议将 W21-007 的错误归属和 W17-086 的预览展示分开验收，主线确认控制暂失时适用的展示规则。原生重发、拒绝未清理或换目标出现旧内容须独立报错。

## 配置变更

[W23-014](../../product-inventory/interactions/W23.md#w23-014) · [F20-038](../../product-inventory/features/F20.md#f20-038) · [B 历史归档](archive-B/jobs.jsonl)

P61 的 Firefox 桌面第 2258、2699 行分别是第 1、5 轮。核对原文件摘要，两份 JSONL 均为零字节，日志均止于 `runtime_pair.py:102`。该处只在浏览器进程结束且无标准输出时抛错。原夹具舍弃该进程的错误流，空输出的更早原因无法从归档还原。**本次重放产生了报告，不能倒推当时也卡在相同步骤。**

- `terminal_binding_pair.py --simulation` 仅用内存终端，浏览器投影同代次的配置修订变化和移除旧槽位的目录。没有真实终端、命令执行或键盘输入。重放 B 得到 `login`、`73` 等待超时。带阶段记录的独立重放已完成登录、首次模拟开窗、目录核对、旧通道关闭和面板及摘要移除。
- 旧 `terminal_binding_pair.mjs:107–125` 在 111 仍要求点击关闭会话管理。B 超时时菜单及关闭按钮都不可见。仅一条模拟连接，未到达重新打开步骤，后置检查失败。A 在同一步可手动关闭并成功重开。
- 独立对照保持旧的目录读取、等待上限、旧通道检查和实例条件。只在原菜单节点仍连接时执行原点击，并对两组都要求原节点和菜单已脱离。B 自动脱离，A 手动关闭。两组均得到新实例，不复用旧标识，各有两条模拟连接、两个内存接收器、零字节输入、一次新实例准备，页面和服务后置检查均通过。
- 建议允许自动关闭，同时保留旧实例已释放、未重用和重新接入检查。这里只核同代配置变化的 Firefox 桌面。不可外推至 W23-015 账号变化、其他终端场景或其他内核。

## 回执次序和重放

[启动](../../../integration/receipt_guard_run.py) · [分步观察](../../../integration/receipt_guard_probe.py) · [附加对照](../../../integration/receipt_guard_detail.py) · [复核](../../../integration/receipt_guard.py) · [离线测试](../../../integration/test_receipt_guard.py)

`attempts` 从 1 数。第 1–2 项为原样 B，3–4、5–6 为保留原断言顺序的 B、A 观察，7–8、9–10 为加入补读和菜单判断的 B、A 对照。每两项依次为消息和菜单，均为 Firefox 桌面。第 11–15 项补齐 B 消息的 Chromium、WebKit 双视口和 Firefox 模拟触摸。B 原消息检查均按未通过保留，`serviceVerified` 单列原生后置检查。`nativeCounts` 消息依次为两个合成目标的启动次数，菜单依次为模拟链路、接收器、输入字节和准备次数。原样若在浏览器失败处中止则不补原生计数。

采用 [001 隔离环境](../../../integration/README.md)，从仓库根目录调用。`M` 为本批完整矩阵，`PY` 为隔离虚拟环境 Python，`D` 为新建私有父目录，`FIRST` 和 `FIFTH` 为当时保留的第 1、5 轮 B 历史重放目录。仅备有公开摘要时不能独立还原空输出调用栈。浏览器逐个串行，各次只读固定源码和已验证页面的临时副本。分步观察在旧联合判定后补读切换状态，附加对照还在控制失败和拒绝后增加读取，不能用来衡量性能或替代未改脚本的时序。退出 1 保留在对应目录。依次独立执行以下 Bash 命令，审核回执前先确认每次有完整索引。

```bash
umask 077
python3 -EsB integration/test_receipt_guard.py
run=("$PY" -EsB integration/receipt_guard_run.py 001 "$M")
detail=("$PY" -EsB integration/receipt_guard_detail.py 001 "$M")
pair=(--cases guard binding --engines firefox --views desktop)
"${run[@]}" "$D/original-B" --group B "${pair[@]}"
"${run[@]}" "$D/observed-B" --group B "${pair[@]}" --diagnostic
"${run[@]}" "$D/observed-A" --group A "${pair[@]}" --diagnostic
"${detail[@]}" "$D/details-B" --group B "${pair[@]}" --diagnostic
"${detail[@]}" "$D/details-A" --group A "${pair[@]}" --diagnostic
"${detail[@]}" "$D/extra-B" --group B --cases guard --engines chromium webkit --views desktop touch --diagnostic
"${detail[@]}" "$D/touch-B" --group B --cases guard --engines firefox --views touch --diagnostic
"$PY" -EsB integration/receipt_guard.py 001 "$M" "$D/review.json" \
  "$D"/{original-B,observed-B,observed-A,details-B,details-A,extra-B,touch-B} \
  --archive "$FIRST" "$FIFTH"
```

原目录复算可使用 `--check` 比对已有输出。新运行的回执摘要按新证据保留，不覆盖历史文件。
