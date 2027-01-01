# 024 · 同源 Python 的业务配对

2027-01-01。[固定输入](README.md) · [按场摘要](business/paired.jsonl) · [运行绑定](business/runs.json) · [等待专项](waiting.md)

使用两份已核实的 Web 成品、同一 Python 源树和合成目标。Chromium 桌面和触摸模拟分别启动。每场保留页面核对、进程退出、原始报告及请求轨迹摘要。先导用例在多个目录重复，用于确认测试上下文，不累计为不同业务覆盖。

## 原输入与追加输入

- `business` 每组两视口各有一次双端先导和 15 个场景。交互同键合并、关闭和新修订，未接入会话，回执、开始、追加、重新生成，选取和历史，上传、事件、顺序和发送前检查分场核对。
- `goals` 每组触摸 6/6，含一次先导。INT-044 分别检查仅失去开工资格、撤销管理权限、预览、详情和双目标撤权。管理权消失时要求 W19-022 撤下窗口，继续通知不能重开。保留管理权时按 W19-274 等核对禁用和恢复。
- `queue` 每组触摸 5/5，含一次先导。INT-009 更题、旧队列撤销和双端竞争结果符合。INT-037 覆盖 W09-209、211、098、212 的临时偏好交接。真实原生换号与独立 SSH 环境待验。
- 两组各两次上传回放每次 84 项，包含 INT-008 图片与文件收到回执和暂存时的移除、草稿与进度。配合[目录变更与中断](upload.md)阅读。INT-070 的另一个断流场景仍失败。
- `scopepair` 是绑定等待脚本后的双端先导。此前有一次关键字参数准备失败，已在 [P0 说明](README.md#历史-p0-复验)保留。追加测试曾因拖动几何只能单独用触摸输入、新版撤权观察需单独执行，以及旧版 Goal 工具拒绝新版夹具摘要而停止在准备阶段。未执行的用例不作失败或通过统计。选用已核对的 [W19-022 入口](../../../integration/plan_018.py)，沿用原有守卫与通过条件。没有运行混入队列的手势诊断。

## 结果与重读

[标准流水](business/paired.jsonl)的 88 行均通过。其中 business 为 A、B 各 32/32，goals 各 6/6，queue 各 5/5，scopepair 各 1/1。包含先导与重叠检查。[P0 回放](priority/paired.jsonl)的失败另计，不能称为 P0、P1、P2 全部通过。B selection 新两场均有报告且通过，INT-092 的旧缺报原因没有由此补齐。

以下命令中 P 为本批清单，M 为私有矩阵，T 为私有新目录。验证存档时在末行改用仓库内的 business 目录作为输出并加 `--check`，其余目录取原始运行。

```sh
"$PY" -EsB integration/pair_024.py "$P" "$M" "$T/business" --groups A B --cases coalesced pending-dismissal detached receipts capability-receipts-distinct task-views-start task-views-steer report revision selection history uploads events plan-order preflight --engines chromium --views desktop touch
"$PY" -EsB integration/goals_024.py "$P" "$M" "$T/goals" --groups AB
"$PY" -EsB integration/pair_024.py "$P" "$M" "$T/queue" --groups A B --cases queue delivery competition ranks-temporary --engines chromium --views touch
"$PY" -EsB integration/pair_024.py "$P" "$M" "$T/scopepair" --groups A B --cases clients --engines chromium --views desktop
"$PY" -EsB integration/replay_evidence.py "$P" "$M" "$T/archive" "$T/business" "$T/goals" "$T/queue" "$T/scopepair"
```
