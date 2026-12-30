"""Compare FE13 A/B Python replay failures without changing an archive or deciding a W."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from archive_results import STAGE
from archive_triage import (
    MISSING,
    ORDER,
    Oracle,
    evidence,
    history_records,
    inputs_for,
    nearby,
    reviewed,
    trace,
    verify,
)
from batch import FE, ROOT, git, read_pins, require
from coverage_index import table
from observations import archive, browser
from paired import CASES, ENGINES
from rust_archive import FE10, REPLAY_007
from scripts.build.common import digest
from verify_matrix import checked, expect

PREFIX = "scripts/frontend_acceptance/"
LOCATION = re.compile(r"scripts/frontend_acceptance/([a-z0-9_]+[.](?:py|mjs):[1-9]\d*)")
PRELUDE = {"start", "login", "browser", "native", "service"}
CATEGORIES = {"TypeError", "AbortError", "ReferenceError", "SyntaxError", "resize", "load", "other"}
FE13_FAILURES = {
    "assertion",
    "timeout",
    "exception",
    "fixture",
    "runner",
    "earlier-oracle",
    "different-oracle",
    "no-report",
    "invalid-report",
}
# The fixture records only a number. Check the candidate statement in the pinned script.
SITES = {
    ("account_links_pair", "timeout", 114): ("account_links_pair", "重新读取登录状态"),
    ("appearance_guard_pair", "timeout", 19): ("appearance_guard_pair", "page.waitForResponse"),
    ("event_settings_pair", "timeout", 38): ("event_settings_pair", "page.waitForResponse"),
    ("checked_registration_pair", "timeout", 54): ("checked_registration_pair", "await address.fill"),
    ("goal_limits_pair", "timeout", 116): ("goal_limits_pair", "暂时无法开始"),
    ("interaction_access_pair", "assertion", 107): ("interaction_access_pair", "assert.equal"),
    ("interaction_availability_pair", "exception", 28): ("interaction_pair", "condition not met"),
}
AVAILABILITY_001 = {
    ("interaction_availability_pair", "assertion", 84): ("interaction_availability_pair", "!reads.length"),
    ("interaction_availability_pair", "assertion", 91): ("interaction_availability_pair", "!earlyCatalog"),
    ("interaction_availability_pair", "assertion", 92): (
        "interaction_availability_pair",
        "reads[0].revision",
    ),
    ("interaction_availability_pair", "exception", 92): (
        "interaction_availability_pair",
        "reads[0].revision",
    ),
}
# At b302558d the first pending read is matched to its own response after a quiet interval.
# Lines 84, 91 and 92 no longer identify the hidden/read-order assertions.
AVAILABILITY_007 = {
    ("interaction_availability_pair", "assertion", 112): (
        "interaction_availability_pair",
        "!attempts && !reads.length",
    ),
    ("interaction_availability_pair", "timeout", 124): ("interaction_availability_pair", "reads[0]?.request"),
    ("interaction_availability_pair", "timeout", 125): (
        "interaction_availability_pair",
        "page.waitForResponse(session)",
    ),
    ("interaction_availability_pair", "assertion", 128): ("interaction_availability_pair", "!earlyCatalog"),
    ("interaction_availability_pair", "assertion", 129): (
        "interaction_availability_pair",
        "reads[0].revision",
    ),
    ("interaction_availability_pair", "exception", 129): (
        "interaction_availability_pair",
        "reads[0].revision",
    ),
}
LOCATIONS = {"001": SITES | AVAILABILITY_001, "007": SITES | AVAILABILITY_007}
VARIANTS_007 = {
    112: {"availability-hidden"},
    125: {"availability-expired"},
    128: {"availability-forbidden", "availability-missing"},
}
# FE10 check references remain historical. Validate moved previous successes separately.
MOVED_007 = {
    "interaction_availability_pair": {
        "W18-816": 132,
        "W18-817": 151,
        "W18-818": 151,
        "W18-823": 163,
        "W18-812": 170,
        "W18-825": 183,
        "W18-824": 196,
        "W18-811": 202,
        "W18-820": 213,
    },
    "catalog_denied_pair": {
        "FE4.denied.initial": 105,
        "W08-033": 159,
        "W08-034": 164,
        "W08-035": 170,
        "FE4.denied.survivor": 184,
    },
}
# An indication to review another contract, never a finding that the other clauses passed.
CONFLICTS = {
    ("catalog_paging_pair", "W08-121", "assertion", 35): "分页提示差异",
    ("delivery_preflight_pair", "W17-072", "assertion", 35): "脱离显示时序",
    ("goal_limits_pair", "FE8.limits.enabled", "timeout", 116): "撤权范围差异",
}


def controls_for(row, number="001"):
    args = [s for s in row["args"] if s != "--narrow"]
    if row["entry"] == "delivery_preflight_pair" and args == ["--case", "controlled"]:
        return ("detached",)
    if row["entry"] == "interaction_availability_pair" and args[:1] == ["--case"]:
        return ("availability-" + args[1],)
    return tuple(nearby(row, number))


def source(pins):
    number, _ = reviewed(pins)
    # reviewed() also verifies unchanged browser sources before reusing the 007 locations.
    locations = LOCATIONS["001" if number == "001" else "007"]
    sites = [(file, n, part) for (_, _, n), (file, part) in locations.items()]
    if number != "001":
        for entry, moved in MOVED_007.items():
            for label, line in moved.items():
                sites.extend([(entry, line, "check("), (entry, line + 1, f"'{label}'")])
    sites += [
        ("registry_fixture", 35, "assert.ok(valid)"),
        ("registry_fixture", 112, "match(callerLocation)"),
        ("catalog_paging_pair", 151, "getByRole('alert')"),
        ("fe13_paging_pair", 90, "FE13.R52.notice"),
        ("delivery_preflight_pair", 267, "发送失败"),
        ("fe13_detached_pair", 101, "FE13.detached.W17-086"),
        ("fe13_detached_pair", 116, "FE13.detached.restored"),
        ("goal_limits_pair", 108, "row.manageable = false"),
    ]
    modules = {}
    for file, n, part in sites:
        if file not in modules:
            modules[file] = git(ROOT, "show", f"{pins[FE]}:{PREFIX}{file}.mjs").decode().splitlines()
        require(part in modules[file][n - 1], "Recheck fixture location")
    # As in FE13 catalog(), the last matching source is the newest oracle. Only the
    # checks column contributes W IDs, with explicit Python exceptions in pair_evidence.
    jobs = {}
    for name, rows in history_records(pins[FE]):
        for line, item in enumerate(map(json.loads, rows), 1):
            if item["record"] != "pair" or item["backend"] != "python":
                continue
            entry = item["entry"]
            controls = controls_for(item, number)
            require(set(controls) <= CASES.keys(), "Unknown comparison case")
            view = "touch" if "--narrow" in item["args"] else "desktop"
            for block in item["variants"]:
                checks = tuple(c for r in block["reports"] for c in r.get("checks", ()))
                labels = {m[0] for c in checks if (m := re.match(r"W\d\d-\d\d\d(?!\d)", c["id"]))}
                if entry == "receipt_parallel_pair":
                    labels = {"W21-102", "W21-159"}
                for engine in block["engines"]:
                    if entry == "pair_probe":
                        labels = ORDER | ({"W09-117"} if engine == "chromium" else set())
                    jobs[item["id"] + "-" + engine] = Oracle(
                        entry, f"{name}:{line}", tuple(sorted(labels)), checks, controls, view, number
                    )
    require(len(jobs) == 2556 and len({v.entry for v in jobs.values()}) == 336, "Review Python inputs")
    require(
        all(
            re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", c["id"]) and LOCATION.fullmatch(c["check"])
            for job in jobs.values()
            for c in job.checks
        ),
        "Review FE10 labels or check locations",
    )
    return jobs


def read_bytes(path):
    require(path == path.resolve() and path.is_file(), "Missing or linked private input")
    return path.read_bytes()


def raw_runs(paths, group, binding, history):
    """Bind optional private reports to the exact exported attempts, including retry order."""
    if not paths:
        return {}
    expect(binding, group=group)
    runs = binding["runs"]
    require(len(paths) == len(runs) == len(set(paths)), "Supply each archived run once, in order")
    expected = defaultdict(dict)
    for series in history.values():
        for number, row in series:
            expected[row["run"]][row["line"]] = number, row
    failures = {}
    for index, (path, meta) in enumerate(zip(paths, runs, strict=True), 1):
        require(path == path.resolve() and not path.is_relative_to(ROOT), "Use private runs outside the repo")
        snapshot = json.loads(read_bytes(path / "snapshot.json"))
        encoded = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        results = read_bytes(path / "results.jsonl")
        hashes = dict(snapshotSha256=sha256(encoded).hexdigest(), resultsSha256=sha256(results).hexdigest())
        expect(meta, run=index, **hashes)
        expect(snapshot, schema="fe13-replay-1", runner=REPLAY_007, archives=FE10)
        expect(
            snapshot["source"],
            group=group,
            checkout=binding["commit"],
            backend=binding["main"],
            frontend=binding["main"] if group == "A" else binding["commit"],
            source="frontend" if group == "A" else "rust-frontend",
            tree=binding["web"],
            backendTree=binding["python"],
        )
        finish = json.loads(read_bytes(path / "finished.json"))
        require(finish == dict(exit=int(bool(meta["failures"])), **hashes), "Unfinished archive")
        lines = results.splitlines()
        require(
            len(lines) == len(snapshot["jobs"]) == len(expected[index]) == meta["received"]
            and results.endswith(b"\n")
            and set(snapshot["jobs"]) == {r["job"] for _, r in expected[index].values()},
            "Incomplete private results",
        )
        for line, data in enumerate(lines, 1):
            number, row = expected[index][line]
            name = row["job"]
            expect(
                json.loads(data),
                name=name,
                status=row["status"],
                reason=row.get("reason"),
                rawSha256=row["rawSha256"],
                logSha256=row["logSha256"],
            )
            if row["status"] == "failed":
                report = read_bytes(path / (name + ".jsonl"))
                require(
                    (not report or report.endswith(b"\n"))
                    and sha256(report).hexdigest() == row["rawSha256"]
                    and sha256(read_bytes(path / (name + ".log"))).hexdigest() == row["logSha256"],
                    "Changed failure evidence",
                )
                records = list(map(json.loads, report.splitlines()))
                for record in records:
                    expect(record, engine=row["engine"], browserVersion=row["version"])
                    if not name.startswith("pair_probe-"):
                        expect(record, backend="python")
                failures[number] = records
    return failures


NOTICE = re.compile(r"draft_notice_pair-case-(retry|switch)(-narrow)?-python-(chromium|firefox|webkit)")
VISIBILITY = re.compile(
    r"两次手动恢复均实读同账号新代次，首次受控 422 未填入，按钮解锁，重试后文字及空格一致。"
    r"首个错误在列表 (true|false)，可见 (true|false)，可访问警报 (\d{1,2})，"
    r"切换隔离 (true|false|未切换)，重试后清除 (true|false)"
)


def notice_rows(history, reports):
    """Retain individual visibility checks, never a free-form description or message."""
    rows = []
    for task, series in history.items():
        match = NOTICE.fullmatch(task)
        if not match:
            continue
        action, narrow, engine = match.groups()
        width, height = (390, 844) if narrow else (1360, 840)
        for line, job in series:
            if job.get("stage") != "W15-106" or line not in reports:
                continue
            (report,) = reports[line]
            expect(report, failed="W15-106", kind="assertion", engine=engine)
            first, second = report["checks"]
            for check, label, loc in ((first, "W15-104.retry", 177), (second, "FE6.draft.retry", 192)):
                expect(
                    check,
                    id=label,
                    input="touch" if narrow else "mouse",
                    viewport=dict(width=width, height=height),
                    check=PREFIX + f"draft_notice_pair.mjs:{loc}",
                )
            facts = VISIBILITY.fullmatch(second["scope"])
            require(facts and (facts[4] == "未切换") == (action == "retry"), "Unknown draft check")
            rows.append([str(line), str(job["run"]), action, engine, str(width), *facts.groups()])
    return sorted(rows, key=lambda row: int(row[0]))


@dataclass(frozen=True)
class Marker:
    row: str
    stage: str
    previous: str
    previous_at: str
    failure: str
    line: str
    candidate: str
    category: str
    boundary: tuple

    def signature(self):
        return self.failure, self.stage, self.line, self.category, self.boundary


def old_locations(task, stage):
    return sorted({c["check"].removeprefix(PREFIX) for c in task.checks if c["id"] == stage})


def marker(task, number, report):
    # Never copy text, filenames, errors or arbitrary tags from the private record.
    labels = PRELUDE | {c["id"] for c in task.checks}
    stage = report.get("failed")
    if not isinstance(stage, str) or stage not in labels:
        stage = ""
    kind = report.get("kind")
    if kind not in ("assertion", "timeout", "exception"):
        kind = "fixture"
    previous = position = ""
    checks = report.get("checks", [])
    if isinstance(checks, list) and checks and isinstance(checks[-1], dict):
        ck = checks[-1]
        if isinstance(ck.get("id"), str) and ck["id"] in labels:
            previous = ck["id"]
            anchors = old_locations(task, previous)
            if task.number != "001" and previous in MOVED_007.get(task.entry, {}):
                anchors = [f"{task.entry}.mjs:{MOVED_007[task.entry][previous]}"]
            for anchor in anchors:
                if ck.get("check") == PREFIX + anchor:
                    position = anchor
    line = report.get("line")
    if type(line) is not int or not 0 < line < 100000:
        line = None
    candidate = ""
    category = {
        "assertion": "断言待查",
        "timeout": "等待超时",
        "exception": "执行异常",
        "fixture": "夹具待查",
    }[kind]
    key = task.entry, kind, line
    if site := LOCATIONS["001" if task.number == "001" else "007"].get(key):
        # The report carries no script name. Suppress a line if the variant cannot reach it.
        variants = VARIANTS_007.get(line) if task.number != "001" and key in AVAILABILITY_007 else None
        if not variants or variants.intersection(task.controls):
            candidate = f"{site[0]}.mjs:{line}"
    if kind == "assertion" and line == 35 and old_locations(task, stage):
        candidate = "registry_fixture.mjs:35"
        category = "检查断言"
    boundary = report.get("boundary")
    if not isinstance(boundary, dict):
        boundary = {}
    values = boundary.get("categories")
    flags = sorted(x for x in CATEGORIES if isinstance(values, list) and x in values)
    if boundary.get("errors"):
        flags.append("页面错误")
    if boundary.get("blocked") or "rejected" in report:
        flags.append("请求被拦截")
    if flags:
        category = "页面或请求异常"
    elif candidate and (
        task.entry != "goal_limits_pair" or (previous == stage and "W19-274.permission" in labels)
    ):
        category = CONFLICTS.get((task.entry, stage, kind, line), category)
    return Marker(
        str(number), stage, previous, position, kind, str(line or ""), candidate, category, tuple(flags)
    )


def diagnose(task, row, reports):
    """The published stage comes from the first eligible marker, failure kind from the last."""
    if reports is not None:
        stages = (r.get("failed") for r in reports)
        first = next((s for s in stages if isinstance(s, str) and len(s) <= 90 and STAGE.fullmatch(s)), None)
        require(first == row.get("stage"), "First public stage differs")
        markers = [
            marker(task, n, r)
            for n, r in enumerate(reports, 1)
            if {"failed", "rejected", "boundary"}.intersection(r)
        ]
        if markers:
            require(markers[-1].failure == row["failure"], "Last marker and archived failure differ")
            return markers
    category = "仅归档摘要" if reports is None else "未记录报错位置"
    if row["failure"] in MISSING or row["reason"] in ("worker-timeout", "invalid-report"):
        category = "证据不足"
    elif row["failure"] in ("earlier-oracle", "different-oracle"):
        category = "历史记录差异"
    elif row["failure"] == "runner":
        category = "执行异常"
    # No assembly of a synthetic location from the public stage and failure.
    return [Marker("", "", "", "", "", "", "", category, ())]


def observations_for(hist, jobs, private):
    attempts = {}
    for name, series in hist.items():
        for pointer, row in series:
            if row["status"] == "failed":
                require(row["failure"] in FE13_FAILURES, "Unsupported Python archive failure")
                attempts[pointer] = diagnose(jobs[name], row, private.get(pointer))
    return attempts


def categories(markers):
    return list(dict.fromkeys(m.category for m in markers)) or ["复跑吻合"]


def siblings(history, name):
    key, engine = name.rsplit("-", 1)
    return {e: history.get(f"{key}-{e}", ()) for e in ENGINES if e != engine}


def sibling_trace(history, name):
    return [f"{e}/{s}" for e, items in siblings(history, name).items() for s in trace(items)]


def compare(group, name, histories):
    """Compare the same task and engine first. Do not treat missing runs as observations."""
    own = histories[group][name]
    other = histories["B" if group == "A" else "A"].get(name, ())
    if own[-1][1]["status"] == "observed":
        return "本组复跑吻合"
    if not other:
        return "对照不全"
    if other[-1][1]["status"] == "failed":
        return "两组仍失败"
    return "对组复跑吻合" if len(other) > 1 else "仅" + group + "失败"


def priority(name, histories, markers):
    """Order unresolved B-only signals. Agreement across engines does not identify a cause."""

    def signal(attempt):
        pointer, row = attempt
        if row["status"] != "failed":
            return None
        return row["reason"], row["failure"], row.get("stage"), tuple(m.signature() for m in markers[pointer])

    series = histories["B"][name]
    latest = series[-1]
    if compare("B", name, histories) != "仅B失败":
        return "", [], 0
    matching = [
        engine
        for engine, items in siblings(histories["B"], name).items()
        if items
        and compare("B", items[-1][1]["job"], histories) == "仅B失败"
        and signal(items[-1]) == signal(latest)
    ]
    repeated = sum(signal(item) == signal(latest) for item in series)
    kinds = set(categories(markers[latest[0]]))
    if latest[1]["reason"] in ("worker-timeout", "invalid-report"):
        label = "3 补证或核对记录"
    elif kinds <= set(CONFLICTS.values()):
        label = "4 核对要求差异"
    elif kinds & {"证据不足", "仅归档摘要", "未记录报错位置", "历史记录差异", "夹具待查"}:
        label = "3 补证或核对记录"
    elif matching or repeated > 1:
        label = "1 多内核或复跑重现"
    else:
        label = "2 单次待核"
    return label, matching, repeated


def controls(folder, group, matrix, known, partial=False):
    index, rows, files = browser(folder, group, matrix, known, partial=partial)
    direct = defaultdict(list)
    for code, values in index.items():
        for pointer in sorted(values["browser"] | values["stop"]):
            file, line, case, engine, view, result = rows[pointer - 2]
            direct[(code, engine, view)].append(f"{code}/{case}/{file}:{line}/{result}")
    return evidence(rows), direct, files


def links(task, engine, related):
    nearby_cases, direct, _ = related
    adjacent = [
        f"{case}/{record}"
        for case in task.controls
        for record in nearby_cases.get((case, engine, task.view), ())
    ]
    same_w = [record for w in task.expected for record in direct.get((w, engine, task.view), ())]
    return adjacent, same_w


def rows_for(group, jobs, histories, markers, related):
    other = "B" if group == "A" else "A"
    rows, detail, review = [], [], []
    first_classes, latest_classes, relations, ranks = Counter(), Counter(), Counter(), Counter()
    for name, series in sorted(histories[group].items()):
        first, row = series[0]
        if row["status"] != "failed":
            continue
        latest = series[-1][0]
        task = jobs[name]
        for pointer, attempt in series:
            for m in markers.get(pointer, ()):
                detail.append(
                    [
                        group,
                        name,
                        str(pointer),
                        str(attempt["run"]),
                        str(attempt["line"]),
                        attempt["reason"],
                        attempt["failure"],
                        attempt.get("stage", ""),
                        m.row,
                        m.failure,
                        m.stage,
                        m.previous,
                        m.previous_at,
                        m.line,
                        m.candidate,
                        old_locations(task, m.stage if m.row else attempt.get("stage")),
                        list(m.boundary),
                        m.category,
                    ]
                )
        old = categories(markers[first])
        new = categories(markers.get(latest, ()))
        relation = compare(group, name, histories)
        peer = trace(histories[other].get(name, ()))
        adjacent, same_w = links(task, row["engine"], related)
        rank = ""
        if group == "B" and relation == "仅B失败":
            rank, matching, repeated = priority(name, histories, markers)
            latest_markers = markers[latest]
            stages = [m.stage for m in latest_markers if m.stage]
            if not stages and series[-1][1].get("stage"):
                stages = [series[-1][1]["stage"]]
            by_stage = [v for v in same_w if any(v.split("/", 1)[0] == s.split(".", 1)[0] for s in stages)]
            review.append(
                [
                    rank,
                    name,
                    str(latest),
                    peer,
                    matching,
                    str(repeated),
                    new,
                    stages,
                    [m.candidate or m.line for m in latest_markers if m.candidate or m.line],
                    sorted({site for stage in stages for site in old_locations(task, stage)}),
                    list(task.expected),
                    adjacent,
                    by_stage,
                ]
            )
            ranks[rank] += 1
        rows.append(
            [
                group,
                name,
                task.ref,
                task.view,
                trace(series),
                old,
                new,
                relation,
                peer,
                sibling_trace(histories[group], name),
                sibling_trace(histories[other], name),
                list(task.expected),
                adjacent,
                same_w,
                rank,
            ]
        )
        first_classes["、".join(old)] += 1
        latest_classes["、".join(new)] += 1
        relations[relation] += 1
    counts = dict(
        initial=len(rows),
        unresolved=len(rows) - latest_classes["复跑吻合"],
        failedAttempts=len(markers),
        detailRows=len(detail),
        first=first_classes,
        latest=latest_classes,
        comparison=relations,
        priority=ranks,
        controls=related[2],
    )
    return rows, detail, review, counts


TABLES = {
    "failures.tsv": "组 输入 历史位置 视口 本组记录 首次分类 末次分类 末次对照 另一组记录 本组其他内核 另一组其他内核 历史关联W 相邻场景 同W实测 B复核",
    "details.tsv": "组 输入 归档行 轮次 轮内行 原因 归档分类 归档标签 报告行 标记分类 标记标签 前一检查 前一检查位置 采集行 候选位置 历史标签位置 边界 筛查",
    "priority-B.tsv": "次序 输入 B末次归档行 A记录 其他同表现内核 同表现次数 末次分类 末次标记 候选位置或行号 历史标签位置 历史关联W 相邻场景 标记同W实测",
}


def run(a):
    os.umask(0o077)
    folder, out = a.evidence.absolute(), a.out.absolute()
    require(out == out.resolve() and not out.exists(), "Choose a new output directory")
    require(not a.partial or not out.is_relative_to(ROOT), "Keep pilot reports private")
    inputs = {"A": a.a, "B": a.b}
    raw = {"A": a.raw_a, "B": a.raw_b}
    baseline = getattr(a, "baseline_only", False)
    if baseline:
        require(
            not a.partial and not getattr(a, "partial_controls", False) and not a.b and not a.raw_b,
            "A baseline requires complete inputs and no B reports",
        )
        inputs = {"A": a.a}
    elif a.partial:
        inputs = {g: path for g, path in inputs.items() if path}
        require(inputs, "Specify at least one audited pilot archive")
    require(all(not paths or g in inputs for g, paths in raw.items()), "Private report without export")
    pins = read_pins(a.pins)
    partial_controls = getattr(a, "partial_controls", False)
    number, matrix, ids, known = inputs_for(pins, folder, out, partial_controls)
    jobs = source(pins)
    all_labels = PRELUDE | {c["id"] for task in jobs.values() for c in task.checks}
    labels = {label for task in jobs.values() for label in task.expected}
    require(labels <= ids, "Unknown FE10 W")
    meta = dict(
        batch=matrix["batch"],
        pins=pins,
        partial=a.partial,
        matrix=digest(folder / "matrix.json"),
        jobs=len(jobs),
        historicalW=len(labels),
        noHistoricalW=sum(not v.expected for v in jobs.values()),
        tools={
            name: digest(ROOT / "integration" / name)
            for name in ("web_triage.py", "archive_triage.py", "archive_results.py", "observations.py")
        },
        archives={},
        groups={},
        files={},
    )
    if number != "001":
        meta["partialControls"] = partial_controls
    if baseline:
        meta["baselineOnly"] = True
    histories = {"A": {}, "B": {}}
    markers = {}
    notices = []
    for group, requested in inputs.items():
        src = requested.absolute() if requested else folder / ("archive-" + group)
        paths = [p.absolute() for p in raw[group]]
        require(
            all(not out.is_relative_to(p) and p == p.resolve() for p in [src, *paths])
            and not (src / "jobs.jsonl").is_symlink(),
            "Keep inputs distinct and unchanged",
        )
        hist = histories[group] = archive(src, group, matrix, pins, a.partial, ids)
        verify(hist, jobs, a.partial)
        summary = checked(src / "summary.json")
        private = raw_runs(paths, group, summary, hist)
        if baseline and private:
            notices = notice_rows(hist, private)
        markers[group] = observations_for(hist, jobs, private)
        masked = 0
        for series in hist.values():
            for _, row in series:
                if row.get("stage") and row["stage"] not in all_labels:
                    del row["stage"]
                    masked += 1
        require(not paths or markers[group].keys() == private.keys(), "Missing raw failure")
        meta["archives"][group] = dict(
            summary=digest(src / "summary.json"),
            jobs=digest(src / "jobs.jsonl"),
            runs=len(summary["runs"]),
            verifiedRawFailures=len(private),
            privateReports=bool(paths),
            maskedStages=masked,
        )
    data = {key: [] for key in TABLES}
    for group in inputs:
        related = controls(folder, group, matrix, known, partial_controls)
        results = rows_for(group, jobs, histories, markers[group], related)
        meta["groups"][group] = results[-1]
        for output, block in zip(data.values(), results[:-1], strict=True):
            output.extend(block)
    data["priority-B.tsv"].sort()
    out.mkdir(mode=0o700)
    if notices:
        name = "draft-notice.tsv"
        table(out / name, "归档行 轮次 输入 内核 宽度 列表 可见 可访问警报 切换联合断言 重试后清除", notices)
        meta["files"][name] = digest(out / name)
    for name, fields in TABLES.items():
        if baseline and name == "priority-B.tsv":
            continue
        table(out / name, fields, data[name])
        meta["files"][name] = digest(out / name)
    with (out / "summary.json").open("x") as stream:
        print(json.dumps(meta, ensure_ascii=False, sort_keys=True, indent=2), file=stream)
    for group, result in meta["groups"].items():
        print(
            group,
            result["initial"],
            "initial failures,",
            result["unresolved"],
            "unresolved,",
            result["failedAttempts"],
            "failed attempts,",
            f"{len(data['priority-B.tsv'])} B-only pending review" if group == "B" else "",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("pins", "evidence", "out"):
        parser.add_argument(field, type=Path)
    for name in ("a", "b"):
        parser.add_argument(
            "--" + name, type=Path, help="Archive folder, defaults to evidence/archive-" + name.upper()
        )
        parser.add_argument(
            "--raw-" + name,
            type=Path,
            action="extend",
            nargs="+",
            default=[],
            help="Optional complete private runs, in recorded order",
        )
    parser.add_argument("--partial", action="store_true", help="Private pilot subsets only")
    parser.add_argument(
        "--baseline-only", action="store_true", help="Audit all original Web jobs without assuming a B result"
    )
    parser.add_argument(
        "--partial-controls",
        action="store_true",
        help="Private 007 screening before all browser suites finish",
    )
    run(parser.parse_args())
