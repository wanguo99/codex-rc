# INT-046 双端先导与目标预览撤下

2027-01-01 · 联调工具已修订，等待正式候选回归。原判保留。仅用 [017 固定输入](../../integration/batches/017.json)、[四组构建回执](../acceptance/017/matrix.json)、两个独立浏览器上下文和隔离合成 SSH 目标。C、D 运行对应单文件，B 运行固定 Python 源码与已核验页面。Chromium 158.0.8127.18，桌面 1360 × 840，触摸模拟 390 × 844。每个输入重新建库、登录、分配回环端口，使用独立 HOME、临时目录与测试进程。

## 失败机制与边界

- [007 的 D 预览异常](../acceptance/007/reentry-rejection.json)记录了第 110 行的 `route.fulfill` 重复处理。[010 首败与复测](../acceptance/010/retests/dismiss.json)和 [015 首轮](../acceptance/015/dismiss.jsonl)、[重放](../acceptance/015/dismiss-repeat.jsonl)还出现过没有浏览器结果或首个同址回复无法证明管理权变更的情况。[017 原样观察](../acceptance/017/dismiss.jsonl)另存。
- [确定性反例](../../integration/preview_control.mjs)在隔离页面截住已取回的目录响应，再执行旧的 `page.unroute`。上下文处理器先交付了原值 `manageable=true`，迟到的交付报 `alreadyHandled`。改为等待该页唯一的 H045 拦截处理完成后交付 `false`，上下文级写入限制保持不变。使用 017 锁定 Playwright 的 Chromium，两个控制均命中预期。该机制可解释 007 的这一异常。其他未保留 stderr 的场次缺少独立归因依据。
- 旧先导先启动目录等待，再单独等待导航和登录。后两者中断时，关闭浏览器可能让悬空的目录等待触发未处理拒绝。新先导把这三步放在一个受控操作内，在两端分别核对唯一在线且可管理的目标，继续执行原代次、原线程、待办、重放和原生后置检查。单测模拟登录失败后的目录晚拒绝。首轮缺报无法据此追认同因。
- [预览检查](../../integration/preview_pair.mjs)按首次拦截的 GET 请求对象核对 H045，忽略路由注册前的同址旧回执。先验证浏览器收到在线且不可管理的合成目标，再验窗口、输入和提交情况。处理器抛错时主动失败。恢复阶段以新请求及其自身响应确认在线可管理，第二个信号返回时以及读回后都检查没有自动打开和写入。

## 运行记录

[逐次去敏回执](recheck-preview.jsonl)保留原批次号、成品运行号、各阶段核验项目及原始报告摘要。最初沙箱内 esbuild 子进程报 EPERM，未启动先导。下列执行均为重新建立的隔离目录。前两类使用旧运行器，后面三类使用带过程记录的新运行器。

| 行 | 输入 | 结果及保留范围 |
| --- | --- | --- |
| 1–2 | 原先导 C、D 桌面 | 各完成 15 个断言，均通过。没有请求顺序插桩 |
| 3–10 | 探索版 D、B 桌面与触摸 | 8/8。恢复阶段先等新请求再取其回复。随后改为注册有界响应等待并按请求对象核对 |
| 11–12 | 修订版 C、D 桌面独立先导 | 2/2。关闭首端 WSS、重订阅同代次，待审批重放和双端完成同步都通过 |
| 13–20 | 修订版 D、B 桌面与触摸 | 每组先导 2/2、撤下 2/2。每例撤下均有 1 次有效撤权回执，恢复成功，目标读取 1 次，目标写入 0 次 |
| 21–22 | 独立 D 桌面故障注入 | 在私有副本首次进入 `watchPeer` 前让 Node 退出 73，记为 `no-report`。另一例在撤下处理器取 H045 之前抛错，退出 1，保留 5 个已完成步骤和第 105 行。两次均未通过，原生后置未执行。最末通过项 FE8.limits.enabled 不代表失败原因 |

六次修订版先导均有 4 次明确提交。两端各 2 次，按请求对象记录的 HTTP 状态依次为 200、200、409、200，最后一次回执为 rejected。原生仅收到一次拒绝和一次作答。WSS 重接不会自动作答。每行 `counts` 的 A 至 D 后缀表示第 1 至 4 次提交。sent、reply 共用本次双端的观察顺序，events 为已看到的 targets.changed 条数。回执之前事件条数在不同服务有差别，未把跨连接观察先后解释为服务端因果。预览用例保留原生读取次数、只读方法白名单和状态断言，未执行目标设置、清除、起轮或追加。

本项只改了受摘要核验的临时浏览器夹具。这里控制的是浏览器接收的管理标记，真实服务端撤权、恢复后重新打开及持久草稿清理仍需按 [INT-044](017-decisions.md) 验收。保留 W19-274 仅失去开工资格时的独立检查。没有据此将 INT-046 或其他产品问题销号。

## 重放

按[隔离前提](../../integration/README.md)准备已核验的矩阵、锁定 Python 环境、Node 和浏览器。下列 `M` 指向矩阵，`D` 为新的私有目录，`MODULES` 为同一锁文件离线安装的 node_modules。后两次分别保存 run.json、attempts.jsonl、基础判定 results.jsonl（新运行器失败时转为 base-results.jsonl）和私有原报。复测须使用新输出路径。

```bash
umask 077
python3 -EsB -m unittest discover -s integration -p test_preview_probe.py
node integration/preview_control.mjs "$MODULES"
"$PY" -EsB integration/preview_probe.py integration/batches/017.json "$M" "$D/cd" --groups C D --clients-only --views desktop
"$PY" -EsB integration/preview_probe.py integration/batches/017.json "$M" "$D/bd" --groups D B --views desktop touch
```

实测时脚本 SHA-256 前缀分别为 `preview_probe.py 6cf395c33e01`、`preview_pair.mjs 03c9d3c1d7a7`、`preview_control.mjs 843f62105004`、`replay.py 43a87726ac00`。工具单测 4 项通过，包含同址异请求、登录晚拒绝、处理器失败、重写夹具、状态码及写入反例。
