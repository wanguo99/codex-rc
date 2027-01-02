"""Reconcile 001 FE8 H088 plan/goal conditions with current, independently recorded browser cases."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path

from archive_triage import MISSING, source, trace, verify
from batch import ROOT, git, read_pins, require
from coverage_index import cell
from observations import archive, check_labels, catalogue, definitions
from paired import ENGINES
from rust_archive import FRONT, RUNNER
from scripts.build.common import digest
from verify_matrix import checked, expect

BOOK = "339b9676386198d522acbab4985120d489947ff9"
FILES = "core mobile other extended extended-touch goal-clauses".split()
TASK = "scripts/frontend_acceptance/"
PIN_FILE = ROOT / "integration/batches/001.json"
TARGET = {"FE8.H088.plan", "FE8.H088.goal"}
GOAL = "FE8.Rust.goal"
NO_PROPOSAL = {"FE8.Rust.no-draft", "FE8.Rust.proposal", "FE8.Rust.pending"}
# These historical entries have no explicit --case. The parser uses cases[0].
DEFAULTS = {
    "goal_attachment": ("file", 79),
    "goal_draft": ("recovery", 34),
    "goal_plan": ("paused", 7),
    "plan_settings": ("workspace", 90),
    "plan_unknown": ("workspace", 35),
}

# A proposal is seeded by the native fixture. Whether the page accepted and
# displayed it still needs a run. The mixed planning script has its own route.
SEEDS = {
    "goal_draft/recovery": ("goal_draft_pair.py", 8, "Draft(PlanGoal)"),
    "goal_limits/permission": ("goal_limits_pair.py", 29, "else [PROPOSAL]"),
    "goal_limits/proposal": ("goal_limits_pair.py", 29, "else [PROPOSAL]"),
    "goal_plan/paused": ("goal_plan_pair.py", 31, "[PROPOSAL]"),
    "goal_proposal": ("goal_proposal_pair.py", 31, "**PROPOSAL"),
    "goal_reentry": ("goal_reentry_pair.py", 49, "[PROPOSAL]"),
    "goal_return_guard/early": ("goal_return_guard_pair.py", 10, "Guard(Switch)"),
    "goal_return_guard/synced": ("goal_return_guard_pair.py", 10, "Guard(Switch)"),
    "goal_switch": ("goal_switch_pair.py", 9, "Switch(Reentry)"),
    "proposal_pending": ("proposal_pending_pair.py", 8, "Pending(PlanGoal)"),
}


@dataclass(frozen=True)
class Rule:
    entry_line: int
    branch: str
    wait: int
    subject: str
    positive_line: int
    token: str
    current: str = ""
    nearby: str = ""


def goal(line, subject, n, token, current="", nearby=""):
    return Rule(line, GOAL, 108, subject, n, token, current, nearby)


def plan(line, branch, subject, n, token, current="", nearby=""):
    return Rule(line, "FE8.Rust." + branch, line, subject, n, token, current, nearby)


# Each key denotes the original target factory plus the effective case argument. A
# positive script location is a review instruction, not a claim that the old job got there.
RULES = {
    "goal_attachment/file": goal(
        10, "附件长度、保存、编辑与恢复", 57, "FE8.attachment.limit", "goal-attachment", "goal-unbound"
    ),
    "goal_draft/recovery": plan(
        9, "no-draft", "目标读取错误后恢复已有草稿", 103, "W19-472", nearby="goal-adopt-default"
    ),
    "goal_events": goal(13, "原生连续修订与静默读取迟到", 66, "W19-223", nearby="goal-quiet goal-usage"),
    "goal_launch": goal(5, "启动、清除及未按预期启动", 69, "W19-287", "goal-launch"),
    "goal_lifecycle": goal(19, "首次移除双选标志，核对创建、编辑及清除", 32, "W19-246", "goal-lifecycle"),
    "goal_limits/manual": goal(
        10,
        "无方案手动开工，待交互或模式版本缺失时仅可暂停创建",
        154,
        "暂时只能创建暂停目标",
        nearby="goal-launch goal-mode",
    ),
    "goal_limits/permission": goal(10, "整台目标撤权，区分撤下编辑器与仅丢失启动资格", 116, "暂时无法开始"),
    "goal_limits/proposal": goal(
        10,
        "方案预览保留管理权，待交互、忙碌、模式或方案失效",
        180,
        "W19-274",
        nearby="goal-adopt-paused goal-mode",
    ),
    "goal_manual": goal(
        17, "手动创建、桌面键盘重拟和按当前版本清除", 117, "W19-263", nearby="goal-lifecycle"
    ),
    "goal_plan/paused": plan(
        16,
        "proposal",
        "退出 Plan 后按方案创建暂停目标",
        146,
        "W19-276",
        "goal-adopt-paused",
        "goal-adopt-start goal-adopt-default",
    ),
    "goal_preflight": goal(
        14, "恢复时转 Plan、重拟时变忙、确认前目标变化", 87, "W19-575", nearby="goal-switch goal-mode"
    ),
    "goal_proposal": goal(
        6, "退出 Plan 后首次创建被拒，保留编辑并再次确认", 129, "W19-303", nearby="goal-adopt-paused"
    ),
    "goal_quiet": goal(6, "静默读取等待、故障、合并与恢复", 94, "W19-603", "goal-quiet", "goal-usage"),
    "goal_receipt": goal(5, "创建、编辑和暂停恢复的分项回执及核对", 52, "W19-293", "goal-receipt"),
    "goal_reentry": goal(
        5, "卸载清除预览，重新接入后阻止旧稿覆盖新目标", 113, "W19-482", nearby="goal-switch"
    ),
    "goal_return_guard/early": goal(
        19, "已重新接入而目录仍旧，退出 Plan 后目标冲突", 184, "W19-282.reentry", nearby="goal-switch"
    ),
    "goal_return_guard/synced": goal(
        19, "重新接入和目录同步完成后退出 Plan，仍须防目标冲突", 184, "W19-282.reentry", nearby="goal-switch"
    ),
    "goal_review": goal(
        7, "附件目标编辑按原操作号核对，避免重提", 148, "W19-612", nearby="goal-receipt goal-attachment"
    ),
    "goal_status": goal(5, "各目标状态、未知状态及会话执行异常", 15, "W19-205"),
    "goal_switch": goal(6, "退出 Plan 后目标已变化，阻止继续创建", 63, "W19-282", "goal-switch"),
    "goal_uncertain": goal(5, "派发前 422 校验与启动结果未知分开处理", 25, "W19-292", nearby="goal-launch"),
    "goal_usage": goal(5, "静默读取错误后前台补读及旧提示清理", 65, "W19-700", "goal-usage", "goal-quiet"),
    "plan_release": plan(
        29, "release", "H099 预检后仍需验证 H100 确认和卸载", 171, "allow(url", nearby="preflight"
    ),
    "plan_return/immediate": plan(
        24, "plan-return", "立即卸载后的精确查找、显式恢复", 149, "W19-463", nearby="preflight"
    ),
    "plan_return/retry": plan(
        24, "plan-return", "目标级读取失败后再次查找、显式恢复", 143, "W19-464", nearby="preflight"
    ),
    "plan_review": plan(29, "review", "H100 未决后重开、按原操作核对", 70, "W19-457", nearby="preflight"),
    "plan_settings/workspace": plan(
        63,
        "H071",
        "计划面板内 H071 重试与 H072 配置写入、读回",
        114,
        "FE8.H072.confirm",
        "tool-workspace",
        "tool-connection",
    ),
    "plan_unknown/workspace": plan(
        36, "H071.unknown", "保存未知时按原编号核对配置，折叠再开", 83, "code(386)", nearby="tool-workspace"
    ),
    "planning": Rule(
        320,
        "FE8.Rust.limits.gap",
        0,
        "综合额度、方案、清单、目标与子项，先过额度条件",
        252,
        "W19-112",
        nearby="stages limits report timeout goal-lifecycle capability-children task-views-entries",
    ),
    "proposal_pending": plan(
        13,
        "pending",
        "新方案整理中与旧预览的切换，保留草稿",
        69,
        "W19-008",
        nearby="report task-views-start task-views-steer",
    ),
    "receipt_plan_tool": plan(
        15,
        "plan.receipt.blocked",
        "H068 核对计划工具操作归属和回执字段",
        81,
        "W21-128.thread",
        nearby="tool-workspace",
    ),
    "task_assets/loaded": plan(
        63, "assets", "读取配置后按次序加载原会话应用组件", 93, "W19-470", nearby="tool-workspace"
    ),
    "task_assets/release": plan(
        63, "assets", "应用组件加载失败时仍可设置，禁止直接应用", 82, "W19-471", nearby="tool-workspace"
    ),
}

# Minimum identifying checks on independently completed controls. All checks in
# the archived row remain authoritative. In particular, report is not goal creation.
CONTROLS = {
    "goal-mode": "W19-315 W19-331 FE8.mode.bounds",
    "capability-children": "FE8.H088.children FE8.children.reopen W19-101",
    "task-views-entries": "FE8.entries.readonly W19-518.wait W19-518.cold FE11.task_views.native",
    "task-views-start": "W19-777.start W19-358.start W19-777.review FE11.task_views.native",
    "task-views-steer": "W19-777.steer W19-358.steer W19-777.review FE11.task_views.native",
    "goal-attachment": "W19-265 W19-266 W19-579",
    "goal-unbound": "W19-220 W19-221 FE8.unbound",
    "goal-launch": "W19-255 W19-287 W19-286",
    "goal-lifecycle": "W19-246 W19-259 FE8.goal.reset",
    "goal-quiet": "W19-603 W19-617",
    "goal-receipt": "W19-293.create W19-312",
    "goal-switch": "W19-282",
    "goal-usage": "W19-700 W19-700.action W19-700.manual",
    "goal-adopt-paused": "FE8.preview.paused W19-276",
    "goal-adopt-start": "FE8.preview.start W19-277",
    "goal-adopt-default": "FE8.preview.default W19-281 W19-276",
    "tool-workspace": "FE8.H071.lazy FE8.H072.response.0 FE8.H071.recheck.0",
    "tool-connection": "FE8.H071.lazy FE8.H072.response.0 FE8.H071.recheck.0",
    "preflight": "W19-435 FE11.H099.readonly",
    "stages": "W19-105.current W19-112.collapse",
    "limits": "W19-105.n500 W19-105.n501 W19-778.repeat",
    "report": "W19-773.revision W19-349.report W19-778.repeat",
    "timeout": "W19-349.report W19-358.timeout",
}


@cache
def script(name):
    return git(ROOT, "show", f"{FRONT}:{TASK}{name}").decode().splitlines()


def anchor(name, number, text):
    require(text in script(name)[number - 1], f"Review {name}:{number}")
    return f"{name}:{number}"


def condition(name, task):
    engine = name.rsplit("-", 1)[-1]
    suffix = ("-narrow" if task.view == "touch" else "") + "-rust-" + engine
    require(engine in ENGINES and name.endswith(suffix), "Wrong view or browser")
    entry, explicit, case = name.removesuffix(suffix).partition("-case-")
    require(entry == task.entry and entry.endswith("_pair"), "Unexpected FE10 parameters")
    stem = entry.removesuffix("_pair")
    require(bool(explicit) == bool(case) and not (case and stem in DEFAULTS), "Unexpected case override")
    effective = case or DEFAULTS.get(stem, ("", 0))[0]
    key = stem + ("/" + effective if effective else "")
    require(key in RULES, "Unreviewed goal or plan condition")
    return key, engine, task.view


def cohort(jobs):
    selected = {
        name: condition(name, task)
        for name, task in jobs.items()
        if TARGET.intersection(c["id"] for c in task.checks)
    }
    expected = {(k, e, v) for k in RULES for e in ENGINES for v in ("desktop", "touch")}
    require(len(selected) == len(expected) == 198 and set(selected.values()) == expected, "FE10 profile gap")
    for name, (key, _, _) in selected.items():
        require(any(c["id"] == RULES[key].branch for c in jobs[name].checks), "Wrong archived branch")
    return selected


def predecessor(rule):
    if rule.branch == GOAL:
        return "FE8.H088.goal"
    if rule.branch == "FE8.Rust.H071":
        return "FE8.H071.lazy"
    if not rule.wait:
        return "FE8.attached"
    return "FE8.H088.plan"


def conditions(jobs, selected):
    require(
        {c for rule in RULES.values() for c in (rule.current, *rule.nearby.split()) if c} == CONTROLS.keys(),
        "Unreviewed neighboring case",
    )
    for module, number, text in (
        ("task_fixture_pair.py", 124, "default=cases[0]"),
        ("task_fixture_pair.py", 76, 'not self.calls("thread/goal/get")'),
        ("registry_fixture.mjs", 73, "el.tap()"),
        ("registry_fixture.mjs", 112, "callerLocation"),
        ("task_fixture_pair.mjs", 86, "page.waitForResponse"),
        ("task_fixture_pair.mjs", 87, "activate(trigger)"),
        ("task_fixture_pair.mjs", 90, "check("),
        ("task_fixture_pair.mjs", 94, "x-rc-stub"),
        ("task_fixture_pair.mjs", 105, "创建或执行"),
        ("task_fixture_pair.mjs", 108, "当前后台暂时无法提供目标信息"),
        ("task_fixture_pair.mjs", 111, "data.goal === null"),
        ("task_fixture_pair.mjs", 236, "fe11_tool_pair.mjs"),
        ("task_fixture_pair.mjs", 238, "fe11_goal_pair.mjs"),
        ("fe11_goal_pair.py", 29, 'PlanGoal(root, case.removeprefix("adopt-"))'),
        ("fe11_goal_pair.py", 31, 'Attached(root, "file"'),
        ("fe11_goal_pair.py", 34, "target.require_goals = True"),
        ("fe11_goal_pair.mjs", 14, "goal_plan_pair.mjs"),
        ("fe11_goal_pair.mjs", 17, "goal_attachment_pair.mjs"),
        ("fe11_tool_pair.py", 8, "require_config = True"),
        ("fe11_preflight_pair.mjs", 12, "FE11.H099.readonly"),
        ("plan_release_pair.mjs", 120, "if (inspectOnly) return"),
        ("goal_limits_pair.mjs", 108, "row.manageable = false"),
        ("goal_limits_pair.py", 103, 'if backend == "python" else []'),
        ("goal_preflight_pair.py", 40, '3 if backend == "python" else 0'),
        ("goal_uncertain_pair.mjs", 26, "rejected.status() === 422"),
        ("planning_pair.mjs", 114, "data[key] === null"),
        ("planning_pair.mjs", 99, "check("),
        ("planning_pair.mjs", 323, "x-rc-stub"),
    ):
        anchor(module, number, text)
    result = []
    for key, rule in RULES.items():
        stem = key.partition("/")[0]
        mjs = stem + "_pair.mjs"
        py = stem + "_pair.py"
        default = ""
        seed = anchor(*SEEDS[key]) if key in SEEDS else ""
        if stem in DEFAULTS:
            case, n = DEFAULTS[stem]
            default = anchor(py, n, '"' + case + '"')
        verify_line = next((i for i, s in enumerate(script(py), 1) if "def verify(" in s), None)
        require(verify_line is not None, "Missing native verifier")
        tests = [jobs[name] for name, (k, _, _) in selected.items() if k == key]
        markers = ["FE8.H088.plan"]
        if rule.branch == GOAL or key == "planning":
            markers.append("FE8.H088.goal")
        site = "planning_pair.mjs:99" if key == "planning" else "task_fixture_pair.mjs:90"
        previous = set()
        for task in tests:
            require(
                [(c["id"], c["check"]) for c in task.checks if c["id"] in TARGET]
                == [(marker, TASK + site) for marker in markers],
                "Unexpected H088 marker",
            )
            labels = [c["id"] for c in task.checks]
            position = labels.index(rule.branch)
            require(position > 0 and labels[position - 1] == predecessor(rule), "Unexpected preceding check")
            previous.add(task.checks[position - 1]["check"].removeprefix(TASK))
        require(len(previous) == 1, "Different preceding sites")
        old = [c["check"].removeprefix(TASK) for task in tests for c in task.checks if c["id"] == rule.branch]
        require(len(old) == 6 and len(set(old)) == 1, "Multiple historic assertion sites")
        module, n = old[0].split(":")
        require(rule.branch in "\n".join(script(module)[int(n) - 1 : int(n) + 1]), "Old marker moved")
        if rule.branch == GOAL:
            route = anchor(mjs, rule.entry_line, "goals(page, activate)")
            wait = "task_fixture_pair.mjs:108"
            kind = "目标能力缺失"
        elif not rule.wait:
            route = anchor(mjs, rule.entry_line, "check(")
            wait = ""
            kind = "综合旧条件"
        elif rule.branch in NO_PROPOSAL:
            route = wait = anchor(mjs, rule.wait, "还没有方案")
            kind = "无方案"
        else:
            route = wait = anchor(mjs, rule.wait, "waitFor()")
            require(
                "x-rc-stub" in "\n".join(script(mjs)[rule.wait : rule.wait + 8]), "Expected old H071 stub"
            )
            kind = "H071 占位"
        business = anchor(mjs, rule.positive_line, rule.token)
        result.append(
            [
                key,
                default,
                kind,
                seed,
                markers,
                site,
                route,
                wait,
                predecessor(rule),
                previous.pop(),
                rule.branch,
                old[0],
                f"{py}:{verify_line}",
                rule.subject,
                business,
                rule.current,
                rule.nearby.split(),
            ]
        )
    return result


def required_tags(name):
    prefix = ["FE8.H088.plan", "FE8.H088.goal"] if name.startswith("goal-") and name != "goal-mode" else []
    return prefix + CONTROLS[name].split()


def reference(filename, line, record):
    if record["passed"]:
        require(set(required_tags(record["case"])) <= set(record["checks"]), "Incomplete current control")
        status = "通过"
    else:
        status = "未通过"
        label = record.get("failure", "")
        if label in (
            "W19-700",
            "INT.detail.goal-usage.error",
            "W19-349.report",
            "W19-777.start",
            "INT.detail.task-views-start.locked",
            "login",
        ):
            status += "/" + label
        if type(record.get("line")) is int and record["line"] > 0:
            status += "/" + str(record["line"])
    return f"{filename}:{line}/{status}"


def book(pins, known):
    """Use one committed edition of 001. Never mix later incremental batches into a profile."""
    digests = {}

    def read(filename):
        data = git(ROOT, "show", f"{BOOK}:docs/acceptance/001/{filename}")
        digests[filename] = sha256(data).hexdigest()
        return data

    matrix = json.loads(read("matrix.json"))
    for branch, commit in pins.items():
        expect(matrix["branches"][branch], commit=commit)
    index = defaultdict(lambda: defaultdict(list))
    for base in FILES:
        file = base + ".jsonl"
        for n, r in enumerate(map(json.loads, read(file).splitlines()), 1):
            if r["case"] not in CONTROLS:
                continue
            group = r["group"]
            expect(r, batch=matrix["batch"], run=matrix["groups"][group]["run"])
            check_labels(r, known, catalogue(), n)
            key = r["case"], r["engine"], r["view"]
            index[key][group].append((r["passed"], reference(file, n, r)))
    expected = {
        (key, engine, view)
        for key in CONTROLS
        for engine in (ENGINES if key in ("report", "timeout", "limits", "stages") else ("chromium",))
        for view in ("desktop", "touch")
    }
    require(
        set(index) == expected and all(set(d) == set("ABCD") for d in index.values()),
        "Incomplete control matrix",
    )
    rows = []
    refs = {}
    for i, (key, by_group) in enumerate(sorted(index.items()), 2):
        refs[key] = f"controls.tsv:{i}"
        rows.append([*key, required_tags(key[0]), *[[ref for _, ref in by_group[g]] for g in "ABCD"]])
    return matrix, index, rows, refs, digests


def verdicts(current, engine, view, index):
    if not current:
        return ["无同条件场景"] * 4
    groups = index.get((current, engine, view))
    if not groups:
        return ["无该配置实测"] * 4
    labels = {frozenset([True]): "通过", frozenset([False]): "未通过", frozenset([True, False]): "混合"}
    return [labels[frozenset(result for result, _ in groups[g])] for g in "ABCD"]


def profiles(jobs, selected, index, refs):
    totals = {g: Counter() for g in "ABCD"}
    result = []
    for name, (key, engine, view) in sorted(selected.items()):
        rule = RULES[key]
        direct = refs.get((rule.current, engine, view), "")
        adjacent = [refs[k] for c in rule.nearby.split() if (k := (c, engine, view)) in refs]
        states = verdicts(rule.current, engine, view, index)
        for g, status in zip("ABCD", states, strict=True):
            totals[g][status] += 1
        result.append(
            [name, key, engine, view, jobs[name].ref, list(jobs[name].expected), direct, *states, adjacent]
        )
    return result, totals


def classify(rule, row):
    """Only nominate an old wait when both stage and failure location agree."""
    if row["status"] == "observed":
        return "符合历史预期"
    failure = row["failure"]
    if row["reason"] != "capture" or failure in MISSING:
        return "历史记录差异" if failure in ("earlier-oracle", "different-oracle") else "证据不足"
    stage, line = row.get("stage"), row.get("sourceLine")
    if failure == "assertion" and line == 35:
        if stage in TARGET:
            return "详情响应复合断言待核"
        if stage == rule.branch:
            return "旧分支复合断言待核"
    if failure == "timeout":
        if rule.branch == GOAL:
            if stage == predecessor(rule) and line == rule.wait:
                return "候选旧等待·目标不可用"
            if stage == "FE8.H088.plan" and line in (73, 86, 87, 105):
                return "目标入口或等待读取待核"
        elif rule.wait:
            if stage == predecessor(rule) and line == rule.wait:
                return "候选旧等待·无方案" if rule.branch in NO_PROPOSAL else "候选旧等待·配置重试"
    return "其他待查"


def series_rows(histories, selected):
    rows = []
    counts = {}
    for group in "CD":
        first = Counter()
        last = Counter()
        for line, (name, (key, _, _)) in enumerate(sorted(selected.items()), 2):
            series = histories[group][name]
            states = [classify(RULES[key], r) for _, r in series]
            first[states[0]] += 1
            last[states[-1]] += 1
            rows.append([group, name, f"profiles.tsv:{line}", states[0], states[-1], trace(series), states])
        counts[group] = dict(first=first, latest=last)
    return rows, counts


def tsv(fields, rows):
    buf = StringIO(newline="")
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow(fields.split())
    for row in rows:
        require(len(row) == len(fields.split()), "Wrong TSV row length")
        writer.writerow([cell(v) for v in row])
    return buf.getvalue().encode()


def build(c=None, d=None):
    require((c is None) == (d is None), "Use both complete C/D archives together")
    pins = read_pins(PIN_FILE)
    jobs = source(pins)
    selected = cohort(jobs)
    rules = conditions(jobs, selected)
    features, interactions, _ = definitions(ROOT / "docs/comparison/001")
    ids = {r["W"] for r in interactions}
    matrix, index, controls, refs, digests = book(pins, ids | {r["F"] for r in features})
    rows, totals = profiles(jobs, selected, index, refs)
    files = {
        "conditions.tsv": tsv(
            "条件 默认参数 旧前提 预置方案入口 历史详情标签 详情断言 旧入口 旧等待 前一标签 前一位置 旧断言 标记位置 原生验证 需正验 正验示例 同场景 相邻场景",
            rules,
        ),
        "controls.tsv": tsv("场景 内核 视图 通过时至少包含 A B C D", controls),
        "profiles.tsv": tsv("历史任务 条件 内核 视图 历史来源 历史W 同场景证据 A B C D 相邻证据", rows),
    }
    meta = dict(
        batch=matrix["batch"],
        pins=pins,
        book=BOOK,
        browserSources=digests,
        tool=digest(Path(__file__)),
        historicalInputs=len(selected),
        conditions=dict(Counter(r[2] for r in rules)),
        controls=len(controls),
        controlRows=sum(len(v) for group in index.values() for v in group.values()),
        matchedControls=totals,
        archives={},
    )
    if c is not None:
        hist = {}
        for g, folder in (("C", c.absolute()), ("D", d.absolute())):
            hist[g] = archive(folder, g, matrix, pins, False, ids)
            expect(checked(folder / "summary.json"), worker=digest(RUNNER))
            verify(hist[g], jobs)
            meta["archives"][g] = dict(
                summary=digest(folder / "summary.json"), jobs=digest(folder / "jobs.jsonl")
            )
        series, meta["archiveReview"] = series_rows(hist, selected)
        files["archive.tsv"] = tsv("组 历史任务 关联配置 初次判断 最后判断 各次记录 各次判断", series)
    meta["sha256"] = {k: sha256(data).hexdigest() for k, data in files.items()}
    files["summary.json"] = (json.dumps(meta, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    return files


def run(out, check=False, c=None, d=None):
    os.umask(0o077)
    out = out.absolute()
    require(out == out.resolve(), "No output symlinks")
    require(
        not out.is_relative_to(ROOT) or out == ROOT / "docs/comparison/001/triage/goals",
        "Use dedicated output folder",
    )
    for src in (c, d):
        if src is not None:
            require(not out.is_relative_to(src.resolve()), "Do not write into archive sources")
    require(check or not out.exists(), "Choose a fresh output folder")
    files = build(c, d)
    if check:
        require({p.name for p in out.iterdir() if p.name != "README.md"} == files.keys(), "File set changed")
        for name, data in files.items():
            path = out / name
            require(not path.is_symlink() and path.read_bytes() == data, f"Stale {name}")
    else:
        out.mkdir(parents=True)
        for name, data in files.items():
            with (out / name).open("xb") as f:
                f.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--c", type=Path)
    parser.add_argument("--d", type=Path)
    run(**vars(parser.parse_args()))
