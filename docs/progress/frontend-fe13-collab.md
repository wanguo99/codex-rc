# FE13.15c · 独立功能的协同验收

2026-12-30 · [逐号来源](frontend-fe13-independent.tsv) · [前端进度](frontend.md) · [验收边界](frontend-fe13-coverage.md#fe13-frozen-independent)

`0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b` 为两组实验的固定提交，使用各自独立的静态构建。A 和 Python 与 `315a1e8b986f4692015035fe19a591ed0c86f46a` 同树，B 为 `rust-frontend`。仅使用隔离身份、临时数据、模拟接口或合成原生端。所有移动视口均为模拟。这里按 F 补查具体输入，引用的历史回放或构建场次不重复加入全量统计。

前端分工的 166 个独立 F 中，截至观察账第 1259 行，仅有服务来源的 103 个包含 89 个服务分工和 14 个协同分工。以下按协同分工补充。独立 F 没有生效 W，引用 W 的局部场景不能替代该 F 的其他验收条件。

<a id="goal-intent"></a>

## F18-029 和 F18-101 · 操作意图与旧版字段

从同一份 2556 个 Python 回放输入选出下列 48 个。A、B 各 48/48，每版 795 条浏览器检查，含前置条件。逐次核对所选批次的快照、结果、原件和日志摘要，另验组别、静态及压缩资源摘要、浏览器、输入方式和关键断言。批次内其他输入的失败仍计入全量结果。初次单独汇总用文件字节校验快照时未通过，按[生成端](../../scripts/frontend_acceptance/fe13_replay.py#L58)对解析后的快照做相同规范化编码后吻合。

| 每版题数 | 实际检查 |
| --- | --- |
| [生命周期](../../scripts/frontend_acceptance/goal_lifecycle_pair.mjs) 6 | 从首次真实 H088 移去 `creationModes`，模拟只支持普通创建的服务。每次 H089 严格按 create、pause、edit、resume、edit、clear 六步，第二次 edit 明确重拟。确认各次回读及清空结果。[合成原生目标](../../scripts/frontend_acceptance/goal_lifecycle_pair.py)逐笔比对正文和状态，未收到用于比较的版本或额外命令 |
| [手动创建](../../scripts/frontend_acceptance/goal_manual_pair.mjs) 6 | 显式暂停创建与清除。桌面恢复后，分别用 Enter 和空格确认各一次，均为最新时间与修订、`replaceIfIdle=true`、新正文，没有创建模式或新轮次 |
| [附件](../../scripts/frontend_acceptance/goal_attachment_pair.mjs) 9 | 六组长目标重拟与改回短目标，仅长正文同时传 `useAttachment=true`。[服务夹具](../../scripts/frontend_acceptance/goal_attachment_pair.py#L51)核对三个文件的实际内容、目录和最终状态。另三组验证附件不可读时的操作边界 |
| [立即启动](../../scripts/frontend_acceptance/goal_launch_pair.mjs) 6 | `creationMode=start`，逐次区分合成队列非空时跳过、发送一次和已观察到新轮次。合成服务按顺序比对目标修改及轮次调用 |
| [计划](../../scripts/frontend_acceptance/goal_plan_pair.mjs#L78) 15 | 暂停、启动、兼容、已在默认模式。创建携模式和方案修订，仅切换模式时另带原模式证明。暂停为双视口，其余为桌面 |
| [拒绝后重试](../../scripts/frontend_acceptance/goal_proposal_pair.mjs#L59) 6 | 原生夹具先返回临时占用，保留编辑稿。用户再次确认，使用新操作号，不重复切模式，最后读回暂停目标 |

[请求拦截](../../scripts/frontend_acceptance/task_fixture_pair.mjs#L42)核对目标、路径、方法、操作号唯一、代次相符，其余字段整体深比较。[回执和读回](../../scripts/frontend_acceptance/task_fixture_pair.mjs#L172)与[合成原生调用](../../scripts/frontend_acceptance/task_fixture_pair.py#L60)另核。每版 `FE8.H089` 的 create、pause、edit、resume、clear 分别出现 36、9、36、15、27 次。该标签只统计共用提交函数，键盘和计划的独立请求另有断言，不能直接据此计算目标写入次数。

### 复验

先按[实验目录说明](frontend-fe13-acceptance.md#复现入口)分别准备 A/B，并核对实验目录中的候选。下例用于各目录，不给缺失标签补记成功。

~~~bash
set -euo pipefail
args=(--prefix goal_lifecycle_pair- --prefix goal_manual_pair- --prefix goal_attachment_pair- --prefix goal_launch_pair- --prefix goal_plan_pair- --prefix goal_proposal_pair-)
runner=scripts/frontend_acceptance/fe13_replay.py
.venv/bin/python -B "$runner" --list "${args[@]}" | wc -l
.venv/bin/python -B "$runner" --lab "${lab:?}" --commit 0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b \
  --jobs 1 "${args[@]}"
~~~

同一提交独立导出的 Python 源码和原用例通过 10/10。四个方法分别包含旧字段指纹、五类写入、创建模式以及按方案开工的混合字段校验。另六个来自[重拟测试](../../tests/test_goal_replacement.py)，含 8 组非法参数、原操作重读和同秒改版。

~~~bash
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -W error -m unittest -bv \
  test_task_progress.TaskProgressTests.test_goal_revision_validation_and_legacy_fingerprint \
  test_task_progress.TaskProgressTests.test_goal_changes_are_current_authorized_explicit_and_not_replayed \
  test_goal_start.GoalStartTests.test_only_explicit_creation_can_request_start \
  test_plan_workflow.PlanWorkflowTests.test_incomplete_or_mixed_settings_and_goal_parameters_never_reach_native_writes \
  test_goal_replacement.GoalReplacementTests
~~~

另以同一隔离路由夹具逐项检查 66 种非法请求体，全部返回 422。每一项后立即核对合成原生调用仍为零。此组两版共享，和原测试有重叠。以下复验用当前测试账户夹具，运行范围限于内存服务和临时数据。

~~~bash
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -W error - <<'PY'
import unittest

from test_goal_replacement import GoalReplacementTests


def invalid(goal):
    edit = {k: v for k, v in goal.items() if k != "replaceIfIdle"}
    version = {k: v for k, v in goal.items() if k.startswith("expected")}
    create = {"change": "create", "objective": "synthetic"}
    other = [{"change": name, **version} for name in ("pause", "resume", "clear")]
    actions = [create, edit, *other]
    for action in actions:
        for value in (None, False, 1, "true"):
            yield action | {"replaceIfIdle": value}
        if action != edit:
            yield action | {"replaceIfIdle": True}
        if action != create:
            yield action | {"creationMode": "paused"}
            yield {k: v for k, v in action.items() if k != "expectedUpdatedAt"}
    for action in other:
        yield action | {"objective": "synthetic"}
    for name in version:
        yield create | {name: version[name]}
        yield {k: v for k, v in goal.items() if k != name}
    for name, values in [
        ("expectedRevision", [None, "", "A" * 64, "g" * 64, "a" * 63, "f" * 65, 1]),
        ("expectedUpdatedAt", [None, -1, 1.5, True, "1"]),
        ("creationMode", ["paused", "start"]),
        ("expectedModeRevision", ["a" * 32]),
        ("expectedSwitchRevision", ["a" * 32]),
        ("expectedProposalRevision", ["a" * 64]),
        ("objective", [None, " ", "a\0b", "x" * 4001]),
        ("useAttachment", [None, True, False]),
    ]:
        for value in values:
            yield goal | {name: value}
    proof = {"expectedModeRevision": "a" * 32, "expectedProposalRevision": "a" * 64}
    yield goal | proof
    for name in proof:
        yield create | {name: proof[name]}


class Checks(GoalReplacementTests):
    async def test_fields(self):
        self.assertEqual(len(self.wire.calls), 0)
        for i, values in enumerate(invalid(self.edit), 1):
            reply = await self.a.patch(self.base + "/goal", json=self.body(**values))
            self.assertEqual(reply.status_code, 422, i)
            self.assertEqual(len(self.wire.calls), 0, i)
        self.assertEqual(i, 66)
        print("rejected", i)


unittest.main(defaultTest="Checks.test_fields")
PY
~~~
