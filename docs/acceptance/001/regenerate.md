# A 组 · 已有计划时重新生成

**INT-001 的等待错误仍可复现。** [001](regenerate-check.json)与[007](../007/regenerate-check.json)各有一次双端先导通过，两条重新生成路径都在应当等待时提前解锁。原来的 [report 与 timeout](core.jsonl)停在前置断言，本次用独立入口核对原来未执行到的确认操作。两批结果分列。

## 操作及实际结果

使用原版 Web、主线 Python 源码，Chromium 桌面 1360×840，合成原生服务。创建一条活动轮次和一份 0/1 清单，在会话输入框留一份未发送草稿。每个子场景单独启动。对应 [W19-349](../../product-inventory/interactions/W19-04.md#w19-349)、[W19-350](../../product-inventory/interactions/W19-04.md#w19-350)、[W19-356](../../product-inventory/interactions/W19-04.md#w19-356) 与 [W19-358](../../product-inventory/interactions/W19-04.md#w19-358)。

| 步骤 | 每个子场景的证据 |
| --- | --- |
| 初始与取消确认 | 输入仍在，未发送，清单、修订、确认时间均不变 |
| 明确确认 | H086 先核对当前目标、代次、输入版本和活动轮，H096 一次消息收到 confirmed，操作号与会话相符。原生端收到一次同轮 `turn/steer` |
| 清单尚未交付 | 未能等到应有的等待提示，页面显示“本轮已结束”，更新与重新生成按钮均已解锁。手动只读刷新仍是原活动轮，清单仍为 0/1 |
| 子场景一 · 空表 | 收到新报告标识，显示无有效阶段，仍为原 0/1 清单和原确认时间 |
| 子场景二 · 有效替换 | 收到新报告标识，清单变为 1/2，第一项已完成、第二项进行中 |

四次都保留了未发送的草稿。工具设置始终折叠，配置读写、目标变更、开启新轮、原生 `update_plan` 调用均为零。合成端发出清单事件，不运行真实模型。未见重复发送，提前解锁意味着用户可再次点按。后续清单成功到达不能抵消提前解锁。

## 排查与重放

主线 `315a1e8b:frontend/src/workspace/PlanActions.vue` 第 50～63、111～135 行使用 `activeTurnId` 从非空变为空来标记结束。恢复为同一轮时会重新记入轮次编号，代码中没有同步清除该次结束标记。已核实前置及刷新时轮次仍在，未采集每个中间页面属性值，仍需区分临时空状态和真实结束。修复后必须同时覆盖真正结束、迟到回执、60 秒只读重查及成功更新。此次不修改产品。

按[双端隔离要求](../../../integration/README.md#双客户端和业务专项)准备矩阵和独立私有目录。两批 `run` 都以 1 退出，两份 `verify` 均成功核对原始失败记录。

```bash
python -EsB integration/regenerate_check.py run --batch 001 "$matrix001" "$space/regen001"
python3 -EsB integration/regenerate_check.py verify "$space/regen001/regenerate-check.json"
python -EsB integration/regenerate_check.py run --batch 007 "$matrix007" "$space/regen007"
python3 -EsB integration/regenerate_check.py verify "$space/regen007/regenerate-check.json"
python3 -EsB -m unittest discover -s integration -p test_regenerate_check.py
```
