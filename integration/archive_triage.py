"""Reconcile the two pinned Rust archive histories. Never assign a product verdict."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from archive_results import STAGE
from batch import FE, ROOT, git, read_pins, require
from candidate_series import CANDIDATES, candidate_number
from coverage_index import table
from observations import archive, browser, definitions
from observations import inputs_for as matrix_inputs
from paired import CASES, ENGINES
from rust_archive import FE10, FE10_FILES, FRONT, REPLAY_007, RUNNER, WORKER_007
from scripts.build.common import digest
from verify_matrix import checked, expect

ORDER = {"W09-106", "W09-107", "W09-116", "W09-199", "W09-200", "W09-225"}
MISSING = {"no-report", "unverified-report", "unreadable-report", "invalid-report"}
FAILURES = MISSING | {
    "assertion",
    "timeout",
    "exception",
    "fixture",
    "runner",
    "earlier-oracle",
    "different-oracle",
}
REASONS = {"capture", "invalid-report", "worker-timeout", "earlier-oracle", "different-oracle"}
# Historic denials are a review cue, never a replacement for an observation.
CUE = re.compile(
    r"占位|NOT_IMPLEMENTED|Rust[^。；]{0,50}(422|405|拒绝|未(?:返回|提供|声明|接入|派发|支持)|"
    r"无(?:匿名|子项|历史|可用)|不(?:提供|支持|可用))"
)
NEGATIVE = re.compile(r"blocked|unavailable|unsupported|refused|gap", re.I)
# Exact old assertions, independently reviewed in both pinned script trees.
# Line numbers refer to the frozen test, not the line recorded by the historic report.
DIRECT = {
    "W01-004.blocked": ("gap_boundaries_pair", 46, "entry.status() === 404"),
    "FE3.recovery.unavailable": ("account_pair", 72, "!first.accountRecovery"),
    "W04-117": ("administration_pair", 76, "requireRegistry ?"),
    "FE8.status.scope": ("status_controls_pair", 114, "x-rc-stub"),
    "FE8.Rust.goal": ("task_fixture_pair", 111, "data.goal === null"),
    "W09-093.blocked": ("catalog_mutes_pair", 107, "one.status() === 422"),
    "W10-102.refused": ("catalog_review_pair", 86, "triggered.status() === 422"),
    "FE4.archive.scope": ("catalog_scan_pair", 248, "r.status() === 422"),
    "W09-034.blocked": ("catalog_search_pair", 411, "x-rc-stub"),
    "W09-035.blocked": ("catalog_search_pair", 411, "x-rc-stub"),
    "W10-021": ("catalog_unavailable_pair", 68, "x-rc-stub"),
    "W11-093": ("directory_writes_pair", 105, "invalid.r.status() === 422"),
    "FE5.live.pagination.failure": ("activity_earlier_pair", 111, "NOT_IMPLEMENTED"),
    "FE6.systemError.blocked": ("delivery_state_pair", 78, "!control.thread.canSend"),
    "W24-337.blocked": ("event_settings_pair", 252, "first.status === 422"),
    "W24-339.blocked": ("event_settings_pair", 257, "first.status === 422"),
    "W07-158.blocked": ("favorite_copy_pair", 169, "response.status() === 422"),
    "W07-141.blocked": ("favorite_copy_pair", 169, "response.status() === 422"),
    "W13-031.plan.blocked": ("history_plans_pair", 131, "NOT_IMPLEMENTED"),
    "W12-028.blocked": ("history_results_pair", 119, "x-rc-stub"),
    "FE6.Rust.delivery.images.blocked": ("image_delivery_pair", 66, "NOT_IMPLEMENTED"),
    "W09-243.blocked": ("session_order_pair", 183, "response.status() === 405"),
}
# The recorded stack has a number but no filename. These are candidate sites only.
SITES = {
    ("account_links_pair", 25): "session.accountTickets",
    ("activity_pair", 85): "error.waitFor",
    ("batch_pair", 64): "检查失败",
    ("catalog_batch_recovery_pair", 99): "已拒绝 2",
    ("catalog_batch_round_pair", 168): ".waitFor()",
    ("catalog_inspection_pair", 74): "if (rust)",
    ("catalog_manage_pair", 99): "error.waitFor",
    ("child_empty_pair", 15): "无法提供子智能体",
    ("child_history_pair", 31): "无法提供子智能体",
    ("common_paths_pair", 117): "fallback.waitFor",
    ("creation_followup_pair", 142): "模型列表不可用",
    ("event_settings_pair", 132): "x-rc-stub",
    ("goal_draft_pair", 9): "还没有方案",
    ("interaction_drafts_pair", 174): "result.status(), 422",
}
# Same test family under a current expectation. Keep separate outcomes and actual profiles.
NEAR = {
    "account": "registry-account",
    "account_links": "registry-links",
    "admin_members": "registry-members",
    "administration": "registry-administration",
    "invitation": "registry-invitations",
    "issued_recovery": "registry-recovery",
    "recovery_deadline": "registry-deadline",
    "catalog_search": "search",
    "batch": "batch",
    "catalog_batch_round": "catalog-round",
    "catalog_batch_recovery": "catalog-recovery",
    "catalog_manage": "catalog-manage",
    "catalog_review": "catalog-review",
    "catalog_inspection": "catalog-inspection",
    "activity": "capability-activity",
    "child_history": "capability-children",
    "common_paths": "creation-paths",
    "directory_writes": "creation-directories",
    "menu_copy": "archives-copy",
    "list_preferences": "archives-pins",
    "interaction_forms": "panels-forms",
    "interaction_context": "panels-context",
    "interaction_async": "interaction-topics",
    "interaction_async_answers": "interaction-popup",
    "plan_modes": "goal-mode",
    "goal_attachment": "goal-attachment",
    "goal_plan": "goal-adopt-default",
    "interaction_stack": "pending-stack",
    "interaction_dismissal": "pending-dismissal",
    "catalog_paging": "history",
    "prompts": "prompts-current",
    "pair_probe": "order-settings appearance-settings",
    "session_order": "order",
}
for family, prefix, choices in (
    ("activity", "activity-", "history earlier outputs"),
    ("creation", "creation-", "targets receipts followup"),
    ("goal", "goal-", "lifecycle receipt quiet usage launch switch"),
    ("plan", "task-views-", "entries navigation parent child follow"),
    ("interaction", "", "revision queue coalesced delivery"),
):
    for key in choices.split():
        NEAR[family + "_" + key] = prefix + key


def nearby(row, number="001"):
    stem = row["entry"].removesuffix("_pair")
    args = [arg for arg in row["args"] if arg != "--narrow"]
    if number in ("007", *CANDIDATES):
        if stem == "interaction_availability" and args[:1] == ["--case"]:
            return ["availability-" + args[1]]
        if stem == "plan_return" and args[:1] == ["--case"]:
            key = {"immediate": "now", "retry": "retry"}[args[1]]
            prefix = "return-" if row["backend"] == "python" else "current-return-"
            return [prefix + key, "current-release-" + key]
        if not args and stem in ("catalog_denied", "draft"):
            return ["denied" if stem == "catalog_denied" else "draft"]
    if stem.startswith("delivery_") and args[:1] == ["--case"]:
        name = stem.replace("_", "-") + "-" + args[1]
        return [name] if name in CASES else []
    if stem == "plan_clarification":
        return [
            "task-views-steer" if row.get("env", {}).get("FE8_START_ACTIVE") == "1" else "task-views-start"
        ]
    if args:
        return {
            ("interaction_async_answers", "--inline"): ["interaction-inline"],
            ("interaction_focus", "--case", "expand"): ["focus"],
            ("receipt_parallel", "--case", "same"): ["receipts"],
            ("receipt_parallel", "--case", "distinct"): ["capability-receipts-distinct"],
            ("interaction_approvals", "--family", "mcp"): ["interaction-mcp"],
            ("interaction_approvals", "--family", "writeStdin"): ["interaction-writeStdin"],
        }.get((stem, *args), [])
    controls = NEAR.get(stem, "").split()
    if number in ("007", *CANDIDATES) and stem in ("pair_probe", "menu_copy", "list_preferences"):
        controls += ["current-" + c for c in controls]
    return controls


@dataclass(frozen=True)
class Oracle:
    entry: str
    ref: str
    expected: tuple
    checks: tuple
    controls: tuple
    view: str
    number: str = "001"


def reviewed(pins, folder=None):
    """Bind the whole four-commit tuple to the frozen assembly, including in a private copy."""
    number = "001" if pins.get(FE) == FRONT else "007"
    if pins != read_pins(ROOT / f"integration/batches/{number}.json"):
        number = candidate_number(pins)
        reference = read_pins(ROOT / "integration/batches/007.json")
        require(
            not git(
                ROOT,
                "diff",
                "--name-only",
                reference[FE],
                pins[FE],
                "--",
                "scripts/frontend_acceptance/*.mjs",
                "docs/progress/frontend-fe10-*.jsonl",
            ),
            "Review the candidate's historical fixtures",
        )
    matrix, _ = matrix_inputs(folder or ROOT / "docs/acceptance" / number, pins)
    if number in CANDIDATES:
        require(matrix["batch"] == CANDIDATES[number][0], "Mixed full-matrix candidates")
    return number, matrix


def inputs_for(pins, folder, out, partial_controls):
    number, matrix = reviewed(pins, folder)
    require(
        not partial_controls or (number != "001" and not out.is_relative_to(ROOT)),
        "Incomplete 007 controls are for private screening only",
    )
    # Both matrices pin the same main and product definitions. Never take 001 test results for 007.
    features, interactions, _ = definitions(ROOT / "docs/comparison/001", include_units=number == "001")
    ids = {r["W"] for r in interactions}
    return number, matrix, ids, ids | {r["F"] for r in features}


def history_records(front):
    """FE13 selects the last oracle in this order. The two commits share the frozen FE10 inputs."""
    replay = git(ROOT, "show", f"{front}:scripts/frontend_acceptance/fe13_replay.py")
    require(sha256(replay).hexdigest() == REPLAY_007, "Review changed replay rules")
    checksums = []
    for suffix in FE10_FILES:
        name = f"frontend-fe10-{suffix}.jsonl"
        data = git(ROOT, "show", f"{front}:docs/progress/{name}")
        checksums.append((name, sha256(data).hexdigest()))
        yield name, data.splitlines()
    encoded = json.dumps(checksums, separators=(",", ":")).encode()
    require(sha256(encoded).hexdigest() == FE10, "Review changed FE10 archive or order")


def source(pins):
    number, _ = reviewed(pins)
    hints = list(DIRECT.values())
    hints += [(file, n, part) for (file, n), part in SITES.items()]
    hints += [
        ("registry_fixture", 35, "assert.ok(valid)"),
        ("fe11_registry_contract", 7, "mode === 'python'"),
        ("task_fixture_pair", 108, "当前后台暂时无法提供目标信息"),
    ]
    modules = {}
    for file, n, part in hints:
        if file not in modules:
            data = git(ROOT, "show", f"{pins[FE]}:scripts/frontend_acceptance/{file}.mjs")
            modules[file] = data.decode().splitlines()
        require(part in modules[file][n - 1], f"Review {file} line {n}")
    jobs = {}
    for name, rows in history_records(pins[FE]):
        for line, item in enumerate(map(json.loads, rows), 1):
            if item["record"] != "pair" or item["backend"] != "rust":
                continue
            entry = item["entry"]
            controls = tuple(nearby(item, number))
            require(set(controls) <= CASES.keys(), "Unknown neighboring case")
            view = "touch" if "--narrow" in item["args"] else "desktop"
            for block in item["variants"]:
                checks = tuple(c for report in block["reports"] for c in report.get("checks", ()))
                labels = {m[0] for c in checks if (m := re.match(r"W\d\d-\d\d\d(?!\d)", c["id"]))}
                if entry == "receipt_parallel_pair":
                    labels = {"W21-102", "W21-159"}
                for engine in block["engines"]:
                    if entry == "pair_probe":
                        labels = ORDER | ({"W09-117"} if engine == "chromium" else set())
                    jobs[item["id"] + "-" + engine] = Oracle(
                        entry, f"{name}:{line}", tuple(sorted(labels)), checks, controls, view, number
                    )
    require(len(jobs) == 2283 and len({v.entry for v in jobs.values()}) == 302, "Review FE10 inputs")
    require(
        all(re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", c["id"]) for item in jobs.values() for c in item.checks),
        "Unreviewed historical label",
    )
    return jobs


def verify(hist, jobs=None, partial=False):
    if jobs is not None:
        require(set(hist) <= jobs.keys() and (partial or hist.keys() == jobs.keys()), "Wrong archive input")
    for name, attempts in hist.items():
        for _, row in attempts:
            if row["status"] == "observed":
                continue
            require(row["reason"] in REASONS and row.get("failure") in FAILURES, "Unknown rejection")
            if row["reason"] in ("earlier-oracle", "different-oracle"):
                require(row["failure"] == row["reason"], "Inconsistent oracle mismatch")
            if "stage" in row:
                require(
                    isinstance(row["stage"], str)
                    and STAGE.fullmatch(row["stage"])
                    and len(row["stage"]) <= 96,
                    "Invalid stage",
                )
            if "sourceLine" in row:
                require(type(row["sourceLine"]) is int and row["sourceLine"] > 0, "Invalid line")
            if jobs is not None:
                require(tuple(row["affected"]) == jobs[name].expected, "Affected IDs differ from FE10")


def classify(row, task):
    """The marker can be the last successful check, not the source of an asynchronous error."""
    if row["status"] == "observed":
        return "复跑吻合", ""
    failure = row["failure"]
    if failure in MISSING or row["reason"] in ("worker-timeout", "invalid-report"):
        return "证据不足", ""
    if failure in ("earlier-oracle", "different-oracle"):
        return "历史记录差异", ""
    if failure in ("fixture", "runner"):
        return "执行或夹具异常", ""
    stage, line = row.get("stage"), row.get("sourceLine")
    matches = [c for c in task.checks if c["id"] == stage]
    if failure == "assertion" and line == 35 and matches:
        if stage in DIRECT:
            module, n, _ = DIRECT[stage]
            if all(c["check"].startswith("scripts/frontend_acceptance/" + module + ".mjs:") for c in matches):
                return "旧能力断言", f"{module}.mjs:{n}"
        if any(CUE.search(c["scope"]) or NEGATIVE.search(c["id"]) for c in matches):
            return "负例标签待核", ""
    if (task.entry, line) in SITES:
        return "候选旧分支", f"{task.entry}.mjs:{line}"
    if stage == "FE8.H088.goal" and line == 108 and any(c["id"] == "FE8.Rust.goal" for c in task.checks):
        return "候选旧分支", "task_fixture_pair.mjs:108"
    return {"timeout": "等待超时", "assertion": "断言待查", "exception": "执行异常"}[failure], ""


def signature(row):
    return (row["status"], row.get("reason"), row.get("failure"), row.get("stage"), row.get("sourceLine"))


def trace(series):
    output = []
    for number, row in series:
        if row["status"] == "observed":
            output.append(f"{number}/吻合")
        else:
            _, *parts = signature(row)
            output.append(f"{number}/" + "/".join(str(x) if x is not None else "-" for x in parts))
    return output


def evidence(rows):
    controls = defaultdict(list)
    for file, line, case, engine, view, result in rows:
        controls[(case, engine, view)].append(f"{file}:{line}/{result}")
    return controls


def compare(group, histories, name):
    other = "D" if group == "C" else "C"
    key, engine = name.rsplit("-", 1)
    peers = histories[other].get(name, ())
    siblings = {e: histories[group].get(f"{key}-{e}", ()) for e in ENGINES if e != engine}
    available = [s[-1][1] for s in [peers, *siblings.values()] if s]
    row = histories[group][name][-1][1]
    if row["status"] == "observed":
        label = "复跑吻合"
    elif peers and peers[-1][1]["status"] == "observed":
        label = "另一组吻合"
    elif any(r["status"] == "observed" for r in available):
        label = "其他内核吻合"
    elif any(signature(r) != signature(row) for r in available):
        label = "失败特征不同"
    elif len(available) == len(ENGINES):
        label = "四条失败特征一致"
    else:
        label = "样本不全"
    return label, trace(peers), [f"{e}/{part}" for e, items in siblings.items() for part in trace(items)]


def select(entries):
    """Select only unresolved jobs. Do not keep suggesting a second retry for every stable failure."""
    groups = {key: set() for key in ("all", "divergent", "missing", "sample", "retry")}
    chosen = set()
    for name, (series, entry, category, relation) in sorted(entries.items()):
        row = series[-1][1]
        if row["status"] != "failed":
            continue
        groups["all"].add(name)
        key = entry, signature(row)
        if len(series) > 1:
            chosen.add(key)
            continue
        if relation in ("另一组吻合", "其他内核吻合", "失败特征不同"):
            groups["divergent"].add(name)
            chosen.add(key)
        if category == "证据不足":
            groups["missing"].add(name)
    # At most one additional example for each unresolved location per entry.
    for name, (series, entry, category, _) in sorted(entries.items()):
        key = entry, signature(series[-1][1])
        if name in groups["all"] and key not in chosen and category != "旧能力断言":
            groups["sample"].add(name)
            chosen.add(key)
    groups["retry"] = groups["sample"] | groups["divergent"]
    return {key: sorted(values) for key, values in groups.items()}


def rows_for(group, jobs, histories, controls):
    result, entries, classes, adjacent = [], {}, Counter(), Counter()
    first_classes, supporting = Counter(), Counter()
    partner = "A" if group == "C" else "B"
    for name, series in sorted(histories[group].items()):
        first, latest = series[0][1], series[-1][1]
        if first["status"] != "failed":
            continue
        task = jobs[name]
        relation, peer, engines = compare(group, histories, name)
        old, anchor = classify(first, task)
        category, source_line = classify(latest, task)
        position = [
            f"{case}/{item}"
            for case in task.controls
            for item in controls.get((case, latest["engine"], task.view), ())
        ]
        affected = list(task.expected)
        cues = sorted({c["id"] for c in task.checks if CUE.search(c["scope"]) or NEGATIVE.search(c["id"])})
        if task.entry == "pair_probe":
            cues = ["H016-422", "H114-405"]
        same_web = name.removesuffix("-rust-" + latest["engine"]) + "-python-" + latest["engine"]
        previous = trace(histories.get(partner, {}).get(same_web, ()))
        result.append(
            [
                group,
                name,
                task.ref,
                trace(series),
                old,
                anchor,
                category,
                source_line,
                relation,
                peer,
                engines,
                previous,
                cues,
                position,
                affected,
            ]
        )
        entries[name] = series, task.entry, category, relation
        first_classes[old] += 1
        classes[category] += 1
        adjacent[relation] += 1
        signs = {r.rsplit("/", 1)[-1] for r in position}
        supporting["未关联" if not signs else "混合" if len(signs) > 1 else signs.pop()] += 1
    selection = select(entries)
    require(len(selection["all"]) + classes["复跑吻合"] == len(entries), "Mismatched unresolved failures")
    selected = defaultdict(list)
    for key, names in selection.items():
        for name in names:
            selected[name].append(key)
    for row in result:
        row.append(selected[row[1]])
    counts = dict(
        initial=len(entries),
        first=first_classes,
        latest=classes,
        comparison=adjacent,
        neighboringControls=supporting,
    )
    return result, counts, selection


def run(a):
    os.umask(0o077)
    folder = a.evidence.absolute()
    out = a.out.absolute()
    private = a.retry_dir.absolute()
    require(
        out == out.resolve()
        and private == private.resolve()
        and not private.is_relative_to(ROOT)
        and not private.is_relative_to(out)
        and not out.is_relative_to(private),
        "Separate outputs and keep replay selectors private",
    )
    require(not a.partial or not out.is_relative_to(ROOT), "Do not publish pilot data")
    require(not out.exists() and not private.exists(), "Choose two new output folders")
    pins = read_pins(a.pins)
    partial_controls = getattr(a, "partial_controls", False)
    number, matrix, ids, known = inputs_for(pins, folder, out, partial_controls)
    jobs = source(pins)
    links = {label for job in jobs.values() for label in job.expected}
    require(links <= ids, "Missing current definition for a historical W")
    inputs = {"C": a.c.absolute(), "D": a.d.absolute()}
    if a.with_python:
        inputs.update(A=folder / "archive-A", B=folder / "archive-B")
    meta = dict(
        batch=matrix["batch"],
        pins=pins,
        partial=a.partial,
        matrix=digest(folder / "matrix.json"),
        tool=digest(Path(__file__)),
        catalog=dict(
            jobs=len(jobs),
            historicalW=len(links),
            noHistoricalW=sum(not item.expected for item in jobs.values()),
            neighboringInputs=sum(bool(item.controls) for item in jobs.values()),
        ),
        groups={},
        archives={},
    )
    if number != "001":
        require(digest(RUNNER) == WORKER_007, "Review changed 007 worker")
        meta["partialControls"] = partial_controls
    histories = {}
    for group, src in inputs.items():
        require(not out.is_relative_to(src) and not private.is_relative_to(src), "Preserve source evidence")
        histories[group] = archive(src, group, matrix, pins, a.partial and group in "CD", ids)
        if group in "CD":
            expect(checked(src / "summary.json"), worker=digest(RUNNER))
            verify(histories[group], jobs, a.partial)
        else:
            verify(histories[group])
        meta["archives"][group] = {
            "summary": digest(src / "summary.json"),
            "jobs": digest(src / "jobs.jsonl"),
        }
    output, lists = [], {}
    for group in "CD":
        _, rows, sources = browser(folder, group, matrix, known, partial=partial_controls)
        failed, metrics, selection = rows_for(group, jobs, histories, evidence(rows))
        output.extend(failed)
        metrics.update(browser=sources, retry={})
        for label, names in selection.items():
            text = "".join(k + "\n" for k in names)
            lists[f"{label}-{group}.txt"] = text
            metrics["retry"][label] = dict(count=len(names), sha256=sha256(text.encode()).hexdigest())
        meta["groups"][group] = metrics
    out.mkdir(mode=0o700)
    private.mkdir(mode=0o700)
    for filename, data in lists.items():
        with (private / filename).open("x") as stream:
            stream.write(data)
    target = out / "failures.tsv"
    table(
        target,
        "组 输入 历史位置 本组记录 首次分类 首次候选位置 末次分类 末次候选位置 "
        "末次对照 另一组记录 本组其他内核 同页面Python 历史条件 相邻实测 历史关联W 待复跑集合",
        output,
    )
    meta["failures"] = digest(target)
    with (out / "summary.json").open("x") as stream:
        print(json.dumps(meta, ensure_ascii=False, sort_keys=True, indent=2), file=stream)
    for group, results in meta["groups"].items():
        print(
            group,
            results["initial"],
            "initial failures",
            {key: row["count"] for key, row in results["retry"].items()},
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("pins", "evidence", "c", "d", "out"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--retry-dir", type=Path, required=True)
    parser.add_argument("--with-python", action="store_true")
    parser.add_argument("--partial", action="store_true", help="Use audited pilot inputs privately")
    parser.add_argument(
        "--partial-controls",
        action="store_true",
        help="Private 007 screening before all browser suites finish",
    )
    run(parser.parse_args())
