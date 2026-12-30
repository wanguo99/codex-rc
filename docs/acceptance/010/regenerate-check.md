# 010 · 原版工作计划确认后提前解锁

**INT-001 在 A 组重新生成计划时仍可复现。** [首轮](regenerate-check.json)和[独立复测](regenerate-check-repeat.json)各有双端先导一次通过。两轮的空表和有效替换场景均提前解锁，合计失败 4 场。本次只测原版 Web、主线 Python 源码、Chromium 158.0.8127.18 桌面 1360 × 840，使用合成原生端。B、C、D 及移动端不计入本专项。

## 操作与断言

按 [W19-349](../../product-inventory/interactions/W19-04.md#w19-349)、[W19-350](../../product-inventory/interactions/W19-04.md#w19-350)、[W19-356](../../product-inventory/interactions/W19-04.md#w19-356)、[W19-358](../../product-inventory/interactions/W19-04.md#w19-358) 独立进入已有清单的活动轮，每场保留一份未发送草稿。与 [001 和 007 的同条件记录](../001/regenerate.md)分批判定。

1. 初始进度 0/1。取消“重新生成计划”后未发送消息。阶段、修订与确认时间不变。
2. 明确确认后，页面先用 H086 复查目标、代次、活动轮和输入版本，再发出一次 H096。[操作号、原消息和会话](../../../integration/regenerate_check_pair.mjs#L105)一致，收到 `confirmed`。
3. [等待清单送达](../../../integration/regenerate_check_pair.mjs#L117)时页面提前显示“本轮已结束，未收到新的阶段清单。请检查计划工具设置。”更新和重新生成按钮都已解锁。手动只读刷新时仍为同一活动轮及原 0/1 清单。每场均命中 `INT.regen.early.gap`。
4. 随后分别交付空表或有效清单。空表得到无有效阶段的提示，原进度和确认时间仍在。有效表显示 1/2，第一项完成、第二项进行中。两种后续事件均未造成再次发送，草稿都保留。

[原生计数](../../../integration/regenerate_check_pair.py#L57)每场 `turn/steer` 一次，五个观测点累计值为 0、0、0、1、1。开启新轮、目标变更、线程设置更新、配置读写以及原生 `update_plan` 次数均为零。清单由合成端发出，未运行真实模型。没有实际重复点击第二次，提前解锁时再次提交会发生什么仍未验证。

## 复算

在仓库根，按[隔离前提](../../../integration/README.md#双客户端和业务专项)准备已核验的 `matrix010`、只读浏览器、非特权虚拟环境和仓库外 0700 目录 `space`。`python` 指该虚拟环境。沿用 007 的固定观察脚本及断言，重新核对 [010 的四组来源](matrix.json)、前端资源和脚本摘要。每一轮使用新目录，断网准备，逐场独立启动合成环境。

```sh
umask 077
for n in 1 2
do
  status=0
  python -EsB -W error integration/candidate_completion.py regenerate-check "$matrix010" "$space/plan-$n" || status=$?
  printf 'round %s exit %s\n' "$n" "$status"
  python3 -EsB -W error integration/candidate_completion_results.py capture regenerate-check "$matrix010" "$space/plan-$n" "$space/plan-$n.json" || exit 1
done
python3 -EsB -W error integration/candidate_completion_results.py timeline "$matrix010" "$space/plan-1" "$space/plan-2" "$space/timeline.json"
python3 -EsB -W error integration/candidate_completion_results.py verify regenerate-check docs/acceptance/010/regenerate-check.json
python3 -EsB -W error integration/candidate_completion_results.py verify regenerate-check docs/acceptance/010/regenerate-check-repeat.json
python3 -EsB -W error -m unittest discover -s integration -p test_candidate_completion.py
```

两轮浏览器进程均正常退出，观察到差距的场景记录为 `passed=false` 和 `reason=gap-reproduced`，两轮驱动各退出 1。离线核验成功只证明回执结构及观察符合判据。摘要不含原文和时间，两个试验的主记录逐字节相同。[时间记录](regenerate-check-runs.json)另存两轮私有准备文件及结果文件的写入时刻和摘要，验证先后关系。独立重放会产生新的写入时刻。
