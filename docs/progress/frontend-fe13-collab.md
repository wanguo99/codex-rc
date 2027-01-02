# FE13.15c～15d · 独立功能的协同验收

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

<a id="fe13-collab-5cc8"></a>

## FE13.15d · 其余 12 个协同功能与计划浮窗

2026-12-30 固定 `5cc8be9c91411479e6b0c547964b2a0d14447521`。A 与 Python 仍为 `315a1e8b` 对应树，B 为本次新前端。实验目录先核对提交、服务树、静态及压缩资源摘要。只在私有数据目录使用合成用户、目标与原生事件。

- [48 组运行摘要](frontend-fe13-collab.tsv)记录三核每版 24 组，一次执行即通过。Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2。每版浏览器检查标签 132、服务标签 24。表中标签为零的两个排序脚本返回结构化终态，另核对修订、序位和写入。最后一列是对应私有输出的 SHA-256，表中不保存原始请求或会话。摘要相同不能证明不同输入。
- [共用 29 个 Python 用例](frontend-fe13-collab-tests.txt)执行一次全部通过。三核每核 A 12 项、B 13 项原工作台模拟题均通过，新增的一项为换号诊断。另用实际隔离 Python 分别验证跨端菜单、排序，A/B 各 6 组通过。终端晚到和完整倒序另有 B 专项，归属同一批浏览器回归，避免重复累计。
- [观察 1275～1298](frontend-fe13-results.jsonl#L1275)逐项区分浏览器模拟、服务单测和真实 HTTP、WSS 联动。前文两项为前一候选的独立结论。14 项都有具体断言，多层分别执行的题仍需核对同一链路，均保留真机、真实业务及 Rust 边界。

| 编号 | 实际输入与结果 | 可复查位置 |
| --- | --- | --- |
| F04-014 | 375、1280 两种宽度分别撤权和换代。旧视图卸载，旧正文与草稿未进入新视图，无误写。服务另验挂起读取中撤销绑定或设备，未撤设备仍获 200 | [模拟页面](../../rust-frontend/tests/workspace/multi-device.mjs#L201)、[目录授权](../../tests/test_catalog_authorization.py#L63) |
| F08-035 | 同号换账号。原生事件触发退役，旧行和输入框消失，重连前不再读到正文。只点一次连接，未自动打开旧项，新作用域下无旧草稿，旧代次恢复 409、原生恢复零次 | [浏览器](../../scripts/frontend_acceptance/fe13_account_change_pair.mjs#L55)、[事件与读取](../../scripts/frontend_acceptance/fe13_account_change_pair.py#L12) |
| F11-037 | Linux 根不可选，更换目标或代次后清空路径。Windows 模拟手机无常用目录，选择后返回保留名称和路径，确认只新建一次、未发命令。服务另验目录授权、原生路径和元数据 | [选择目录](../../rust-frontend/tests/workspace/directory-browser.mjs#L5)、[目录树](../../tests/test_directory_tree.py#L102)、[会话创建](../../tests/test_catalog_lifecycle.py#L109) |
| F14-021 | 同一订阅 512 个单字增量进入一个气泡，目录和正文均无额外读。每个增量后控制序号与目录修订不变 | [原生增量](../../scripts/frontend_acceptance/fe13_reads_pair.py#L121) |
| F16-015 | 初读只给正文和活动标记，原生端延迟工具输出。用户展开后只请求一次，正文与输出同时可见 | [活动读取](../../scripts/frontend_acceptance/fe13_reads_pair.py#L130) |
| F16-020 | 首轮读完且有更早轮时自动补一次，31 项轮内未完仅显示手动入口，没有更早轮时无入口。切换与检索后再计数，三种情况仍为 2、1、1 次 | [原生分页](../../scripts/frontend_acceptance/fe13_reads_pair.py#L137) |
| F16-029 | 普通历史整串、归档全部词可换序。核对 NFC、大小写、点号字面和漏词、跨条目反例。普通与归档各一次，未恢复历史 | [检索页面](../../scripts/frontend_acceptance/fe13_reads_pair.mjs)、[原生调用](../../scripts/frontend_acceptance/fe13_reads_pair.py#L150) |
| F20-017 | 同号同代次更换账号，旧终端窗格清退。命名空间按身份、工作区、目标、线程和原生账号隔离由 Python 单测核对 | [前端](../../rust-frontend/tests/workspace/terminal.mjs#L1154)、[命名空间](../../tests/test_terminal_mux.py#L38) |
| F20-025 | 不自动接管记忆槽位，旧查询失败和旧清单成功均不能覆盖新实例。服务另验旧实例写入和临时身份不落盘 | [旧清单](../../rust-frontend/tests/fe13/terminal-late-inventory.test.mjs)、[存储](../../tests/test_thread_store.py#L34) |
| F21-087 | 两版均核对拖动、取消、不可用项。B 另验键盘倒转全部十二项，保存前零写入、一次 PUT、常用与静音不变。服务拒绝缺项、重复和无效值 | [倒序](../../rust-frontend/tests/fe13/menu-order-reverse.test.mjs)、[排列校验](../../tests/test_personal_sync.py#L69) |
| F21-092 | 跨端菜单保存与同步。单改全部操作顺序不撤提醒，同时改静音时只撤对应会话，由服务事件单测核对 | [双端](../../scripts/probe-browser-receipts.py#L114)、[通知](../../tests/test_commercial_runtime_events.py#L182) |
| F21-112 | 两目标同号先交换，旧端清空单目标旧序位并标已读，再有新回复时网页标已读。核对两次提醒与消失、写入、刷新和落库，最终修订 3/1、序位 1/0 | [浏览器](../../scripts/frontend_acceptance/fe13_order_seen.mjs)、[单目标偏好](../../scripts/frontend_acceptance/fe13_order_seen.py) |

另查 [F21-111、F21-131、F24-107](../../scripts/frontend_acceptance/fe13_order_slots.py)。旧序位 AH，可见 AB，隐藏槽 H 保留，写入一次后读回 BHA。三种非法输入被拒，另一用户状态不变。两端的排序对照还验证手机拖动、桌面方向键各一次，各端刷新后的序位与修订一致。此处覆盖部分共同条件。

### 计划平移与尺寸调整

[每版三次桌面检查](../../scripts/frontend_acceptance/fe13_plan_keyboard_pair.mjs#L31)逐键比较可信事件、焦点、窗口矩形、尺寸记忆和页面滚动。W19-031～035 普通方向键每次平移 24 px，Home 复位并清空记忆。Shift 加左右键从左侧改变宽度，上下键改变高度，步长 24 px。两版相同。[F18-011 实现](../../rust-frontend/src/features/tasks/PlanWindow.vue#L94)与 W19-491、495、499、503 的平移文字冲突，四条仍生效，I113 保留待核订，未当作通过。

### 首次确认与滚动

I005 的历史修复 `4a514ba9` 另按 [W18-338、357、358](../../rust-frontend/tests/fe13/layout-keyboard.test.mjs#L114)做双版受控对照。原版一次独立构建在 `accessible-controls.mjs:83` 等待可见性超时，尚未执行零写入断言。当次无请求记录。单独原样执行键盘与空格函数，两版各 2/2。后面用可控时序重现的误提交，不能反推出该次超时的原因。

Chromium 844×390，12 个长选项，焦点留在第 11 项，手动滚到顶部。分别在原生 125% 缩放恢复时及迟到的视觉视口事件后按键。两版分别复制同一测试到隔离副本 `frontend/tests/fe13`，用原空格脚本和仅把两次 `press('Space')` 改为 `press('Enter')` 的副本，保持 8 秒超时、焦点和请求断言不变。原版 4/4 在首键前已自动回到 2026，首键发出一次模拟 POST。新版 4/4 首键前仍在 0，首键只滚动、请求与写入为零，再确认才唯一提交选项 11。见[原版自动定位](../../frontend/src/InteractionDock.vue#L772)、[新版布局](../../rust-frontend/src/features/interactions/useDockLayout.ts#L113)及[可见性检查](../../rust-frontend/src/features/interactions/interactionFocus.ts#L22)。未测上方候选 W18-339 或真实原生写入。

### 复现本批

用[实验入口](frontend-fe13-acceptance.md#复现入口)分别准备同一提交的 A/B 空目录并完成 clients。以下 Bash 从仓库根执行，`lab` 为单组绝对路径，`group` 为 A 或 B。服务单测共用一份，无需按前端重复。

~~~bash
set -euo pipefail
root="$PWD"
py="$root/.venv/bin/python"
runner="$root/scripts/frontend_acceptance/fe13_lab.py"
mapfile -t cases <docs/progress/frontend-fe13-collab-tests.txt
pat='^A7: foreground (revocation|epoch) discards stale reads and isolates drafts (375|1280)$|^lifecycle: (browsing Linux directories clears stale choices across targets and epochs|mobile creation in a new Windows directory without any recent directories)$|^W06-056.*distinct failure hints|^terminal: (a stale slot|replacing a native account|a late inspection failure|remembered slots are passive|mobile interactions refresh)|^session menu: independently drag and save'
(
  cd "${lab:?}"
  PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance "$py" -B -W error -m unittest -bv "${cases[@]}"
)
for engine in chromium firefox webkit
do
  export PLAYWRIGHT_BROWSER="$engine"
  for case_name in account-change reads order-seen
  do
    "$py" -B "$runner" --lab "$lab" "$case_name"
    "$py" -B "$runner" --lab "$lab" "$case_name" --narrow
  done
  "$py" -B "$runner" --lab "$lab" order-slots
  "$py" -B "$runner" --lab "$lab" plan-keyboard
  (
    cd "$lab/frontend"
    extra=()
    if [[ "${group:?}" = B ]]
    then
      extra+=(tests/workspace/connection-diagnostics.mjs)
    fi
    node --test --test-concurrency=1 --test-name-pattern="$pat" tests/workspace/{catalog-availability,session-actions,session-menu,terminal}.mjs "${extra[@]}"
    if [[ "$group" = B ]]
    then
      node --test --test-concurrency=1 tests/fe13/{menu-order-reverse,terminal-late-inventory}.test.mjs
    fi
  )
  (
    cd "$lab"
    PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance "$py" -B -W error scripts/probe-browser-receipts.py -v BrowserProbe.test_session_order_between_mobile_and_desktop BrowserProbe.test_session_menu_between_mobile_and_desktop
  )
  "$py" -B "$runner" --lab "$lab" verify
done
~~~
