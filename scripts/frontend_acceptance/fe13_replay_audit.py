"""Audit FE13 Python replay folders in execution order. Never assign W verdicts.

Use --a DIR1 DIR2 ... and/or --b DIR1 DIR2 ... . Keep the first attempt and
all retries. --require-all checks for missing inputs in each supplied group.
--retry-dir saves only missing required jobs and latest failures by group.
counts and distinctW include every validated attempt. latest counts one attempt per job.
The original checks column includes second-device Python assertions in enrollment_pair.py.
"""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import sys

from fe11_comparison import encode
from fe11_replay_review import NEGATIVE, diagnose, oracle_differences
from fe13_attempts import checks_by_origin, failure_context, latest_summary
from fe13_lab import verify
from fe13_replay import ARCHIVES, ERRORS, archives, catalog, digest, inspect, sha, snapshot
from matrix import require
from pair_evidence import ASSETS, identities, signature, w_ids

NOTICE = (
    "观察只说明脚本实际断言符合最近归档。旧负例、受控交付、单次派发、推导和排序模拟单独复查。"
    "条件标记供定位，未列标记仍须检查原范围和产品定义。结果不自动更新 W。"
)
ALERT = re.compile(r"\.(?:failed|failure|denied|rejected|invalid|error|conflict|timeout)(?:\.|$)", re.I)
DISPATCH = re.compile(r"\.(?:attempt|request|dispatch|click|trigger|pressed|sent)(?:\.|$)", re.I)
NEGATIVE_SCOPE = re.compile(
    r"拒绝|失败|撤销|不可用|不支持|超时|丢失|(?:^|\D)(?:40[013459]|422|429|50[0-4])(?:\D|$)"
)
CONTROLLED_SCOPE = re.compile(r"受控|模拟|改写|注入|仅在浏览器|拦截|替换响应|人工构造")
TRIGGER_SCOPE = re.compile(
    r"(?:仅|只)(?:触发|验证入口|检查入口|检查请求|记录请求)|未(?:覆盖|核对)(?:结果|成功|写入)"
)
JOBS = {"name", "status", "reason", "elapsed", "rawSha256", "logSha256"}


class UnverifiedEnrollment(ValueError):
    """The enrollment fixture emitted its service failure marker without build identity."""


def read(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked file")
    return path.read_bytes()


def entry(task):
    """Publish all original references and normalized differences, never report bodies."""
    sources = []
    for index, (refs, reports) in enumerate(task.groups):
        sources.append(
            dict(
                oracle=index,
                references=refs,
                signatureSha256=digest(sorted(map(signature, reports))),
                labels=sorted(w_ids(task.case, task.engine, reports)),
            )
        )
    if len(sources) > 1:
        for source, delta in zip(sources, oracle_differences(task.groups), strict=True):
            source["differences"] = [dict(label=c["id"], path=c["check"], sha256=digest(c)) for c in delta]
    return dict(
        record="input",
        job=task.name,
        case=task.case.name,
        engine=task.engine,
        script=task.case.script.as_posix(),
        args=list(task.case.args),
        env=dict(task.case.env),
        sources=sources,
    )


def classification(check):
    """Conservative review flags only. Unflagged text cannot imply product success."""
    label, text = check["id"], check["scope"]
    if check["column"] == "serviceChecks":
        kind = "native"
    elif check.get("check", "").rsplit(":", 1)[0].endswith(".py"):
        # enrollment_pair.py records its second-device and fixture checks
        # in the same historical column as browser checks.
        kind = "python-check"
    elif NEGATIVE.search(label) or ALERT.search(label):
        kind = "negative-label"
    elif DISPATCH.search(label):
        kind = "dispatch-label"
    else:
        kind = "assertion"
    flags = []
    for pattern, flag in (
        (NEGATIVE_SCOPE, "negative-text"),
        (CONTROLLED_SCOPE, "controlled-text"),
        (TRIGGER_SCOPE, "trigger-text"),
    ):
        if pattern.search(text):
            flags.append(flag)
    return kind, flags


def anchors(task, checks, raw):
    named_checks = []
    for c in checks:
        require(re.fullmatch(r"[A-Za-z0-9._-]+", c["id"]), "Unexpected label")
        if c["column"] == "checks":
            named_checks.append(c)
        kind, flags = classification(c)
        link = dict(
            label=c["id"],
            source=c["check"],
            column=c["column"],
            row=c["row"],
            index=c["index"],
            kind=kind,
            scopeSha256=sha(c["scope"].encode()),
            flags=flags,
        )
        for field in ("input", "viewport"):
            if field in c:
                link[field] = c[field]
        for key in identities([c]):
            link["w"] = key
        yield link
    # order_checks() checks moves, write counts, status and rereads including
    # a simulated rejection control. Its trace has no named W assertions.
    current = w_ids(task.case, task.engine, raw)
    for key in sorted(current - identities(named_checks)):
        require(task.case.entry in ("pair_probe", "receipt_parallel_pair"), "Unexpected indirect label")
        kind = "order-trace" if task.case.entry == "pair_probe" else "derived"
        yield dict(w=key, kind=kind)


def attempt(root, folder, task, row, assets):
    require(set(row) == JOBS and row["name"] == task.name, "Wrong attempt")
    elapsed = row["elapsed"]
    require(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0, "Invalid time")
    data = read(folder / (task.name + ".jsonl"))
    log = read(folder / (task.name + ".log"))
    require(sha(data) == row["rawSha256"] and sha(log) == row["logSha256"], "Changed raw files")
    require(not data or data.endswith(b"\n"), "Truncated report")
    raw = [json.loads(line) for line in data.splitlines()]
    reason = row["reason"]
    version = {}
    if raw:
        for report in raw:
            if (
                task.case.entry == "enrollment_pair"
                and row["status"] == "failed"
                and set(report) == {"case", "failed", "error"}
                and report["failed"] == "service"
            ):
                # enrollment_pair.py cannot attest the build or engine here.
                # Preserve quarantine, even if another gesture has valid metadata.
                raise UnverifiedEnrollment
            value = report["browserVersion"]
            require(
                report["engine"] == task.engine
                and re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", value)
                and version.setdefault("version", value) == value,
                "Wrong browser",
            )
            if task.case.entry != "pair_probe":
                require(
                    report["backend"] == "python" and all(report[k] == assets[k] for k in ASSETS),
                    "Wrong build",
                )
    if row["status"] == "failed":
        require(
            reason in ("capture", "invalid-report", "worker-timeout", "earlier-oracle", "different-oracle"),
            "Unknown failure",
        )
        detail = diagnose(raw, task.groups, task.case, task.engine, assets)
        detail.update(failure_context(raw))
        if task.case.entry == "pair_probe":
            # Only a diagnostic for partial traces. Missing modes never become W anchors.
            detail["traceRows"] = [
                [r["mode"], r["targets"]]
                for r in raw
                if r.get("mode") in ("python", "simulated-rust") and r.get("targets") in (1, 2)
            ]
            hits = re.findall(rb"pair_probe[.]mjs:([0-9]+):[0-9]+", log)
            if hits:
                detail["stackLines"] = sorted({int(n) for n in hits})
        if reason in ("earlier-oracle", "different-oracle"):
            require(detail["failure"] == reason, "Changed mismatch")
        return dict(**version, **detail), []
    require(row["status"] == "observed" and reason is None, "Bad status")
    require(not re.search(rb"Traceback|handler failed|AssertionError|unhandled", log), "Failed worker")
    outcome, checks = inspect(task, raw, assets, root)
    require(outcome["matched"] == [0], "Changed assertion set")
    outcome["rawRows"] = len(raw)
    outcome["perReportAssets"] = task.case.entry != "pair_probe"
    return outcome, list(anchors(task, checks, raw))


def batch(root, folder, info, tasks, serial):
    """Do not grant observations for an interrupted or altered batch."""
    group = info["group"]
    record = dict(record="run", run=serial, group=group, failures=0, received=0)
    step = "snapshot"
    try:
        snap = json.loads(read(folder / "snapshot.json"))
        names = snap["jobs"]
        require(
            isinstance(names, list)
            and names
            and len(set(names)) == len(names)
            and set(names) <= tasks.keys(),
            "Invalid selection",
        )
        require(snap == snapshot(info, names), "Different replay inputs")
        record.update(selected=len(names), snapshotSha256=digest(snap))
        step = "results"
        data = read(folder / "results.jsonl")
        record["resultsSha256"] = sha(data)
        rows = []
        for i, line in enumerate(data.splitlines(keepends=True), 1):
            step = f"result-{i}"
            require(line.endswith(b"\n"), "Truncated result")
            row = json.loads(line)
            rows.append(row)
            record["received"] += 1
            if row.get("status") == "failed":
                record["failures"] += 1
                if row["name"] in tasks:
                    record.setdefault("failedRows", []).append([i, row["name"]])
        step = "selection"
        require(len(rows) == len(names) and {r["name"] for r in rows} == set(names), "Missing or extra tasks")
        step = "finish"
        require(
            json.loads(read(folder / "finished.json"))
            == dict(exit=int(bool(record["failures"])), resultsSha256=sha(data), snapshotSha256=digest(snap)),
            "Missing or inconsistent completion",
        )
        step = "raw-set"
        expected = {"results.jsonl"} | {name + suffix for name in names for suffix in (".jsonl", ".log")}
        require(
            {p.name for p in folder.iterdir() if p.suffix in (".jsonl", ".log")} == expected, "Unpaired files"
        )
        assets = {k: info[k] for k in ASSETS}
        results = []
        for i, row in enumerate(rows, 1):
            step = f"attempt-{i}"
            task = tasks[row["name"]]
            result, checks = attempt(root, folder, task, row, assets)
            coords = dict(group=group, run=serial, line=i, engine=task.engine, job=task.name)
            results.append(
                (
                    dict(record="attempt", **coords, **row, **result),
                    [dict(record="check", **coords, **check) for check in checks],
                )
            )
        return record, results
    except ERRORS as exc:
        record["invalid"] = step + "/unverified-enrollment" if isinstance(exc, UnverifiedEnrollment) else step
        return record, []


def lab_for(folders, group, commit):
    require(folders, "No runs")
    root = folders[0].parent.parent.resolve()
    require(len({p.resolve() for p in folders}) == len(folders), "Duplicate runs")
    require(
        all(
            p.parent.parent.resolve() == root
            and p.parent.name == ".local"
            and p.name.startswith(f"fe13-replay-{group}-")
            and not p.is_symlink()
            and not p.parent.is_symlink()
            for p in folders
        ),
        "Different replay labs",
    )
    info = verify(root)
    require(info["group"] == group and info["checkout"] == commit, "Different candidates")
    return root, info


def audit(commit, batches, require_all=False):
    require(re.fullmatch("[a-f0-9]{40}", commit) and batches and set(batches) <= {"A", "B"}, "Bad selection")
    summary = dict(
        checkout=commit,
        archives=ARCHIVES,
        groups={},
        versions={},
        pairs=Counter(),
        review=NOTICE,
        requireAll=require_all,
    )
    details = []
    history = defaultdict(list)
    tasks = None
    retry = {}
    for group, folders in sorted(batches.items()):
        root, info = lab_for(folders, group, commit)
        for key in ("backend", "backendTree", "matrix", "matrixSha256"):
            require(summary.setdefault(key, info[key]) == info[key], "Mixed contracts")
        if tasks is None:
            tasks = catalog(root)
        else:
            archives(root)
        group_summary = summary["groups"][group] = dict(
            source=info, runs=len(folders), counts=Counter(), expected=len(tasks)
        )
        counts = group_summary["counts"]
        labels = defaultdict(set)
        latest_jobs = {}
        for serial, folder in enumerate(folders, 1):
            record, results = batch(root, folder, info, tasks, serial)
            details.append(record)
            if "invalid" in record:
                counts["invalidRuns"] += 1
                counts["quarantinedFailures"] += record["failures"]
                group_summary.setdefault("invalid", []).append(
                    {
                        k: record[k]
                        for k in ("run", "invalid", "selected", "received", "failures")
                        if k in record
                    }
                )
                continue
            for item, checks in results:
                name = item["job"]
                latest_jobs[name] = item, checks
                history[group, name].append(item)
                counts[item["status"]] += 1
                if "version" in item:
                    require(
                        summary["versions"].setdefault(item["engine"], item["version"]) == item["version"],
                        "Mixed browser versions",
                    )
                counts.update(checks_by_origin(checks))
                for check in checks:
                    counts[check["kind"]] += 1
                    for flag in check.get("flags", []):
                        counts[flag] += 1
                    if "w" in check:
                        labels[check["kind"]].add(check["w"])
                details.extend((item, *checks))
        group_summary["distinctW"] = {kind: len(keys) for kind, keys in labels.items()}
        group_summary["latest"] = latest_summary(latest_jobs.values())
        group_summary.update(present=len(latest_jobs), missing=len(tasks) - len(latest_jobs))
        retry[group] = []
    selected = set(tasks) if require_all else {name for _, name in history}
    for name in sorted(selected):
        task = tasks[name]
        details.append(entry(task))
        pair = dict(record="pair", job=name, engine=task.engine)
        for group in sorted(batches):
            attempts = history.get((group, name), [])
            counts = summary["groups"][group]["counts"]
            states = [[x["run"], x["line"], x["status"]] for x in attempts]
            latest = states[-1][-1] if states else "absent"
            pair[group] = dict(latest=latest, attempts=states)
            counts["repeatedJobs"] += len(states) > 1
            counts["rerunAfterFailure"] += latest == "observed" and any(
                s[-1] == "failed" for s in states[:-1]
            )
            counts["failedLatest"] += latest == "failed"
            if latest == "failed" or (require_all and latest == "absent"):
                retry[group].append(name)
        if len(batches) == 2:
            summary["pairs"][pair["A"]["latest"] + "/" + pair["B"]["latest"]] += 1
        details.append(pair)
    invalid = False
    failed = False
    for group, info in summary["groups"].items():
        info["retryJobs"] = len(retry[group])
        invalid |= bool(info["counts"]["invalidRuns"] or (require_all and info["missing"]))
        failed |= bool(info["counts"]["failed"])
    summary["exit"] = 2 if invalid else int(failed)
    return summary, details, retry


def export(args, summary, details, retry):
    outputs = [p for p in (args.summary, args.details) if p]
    names = {}
    if args.retry_dir:
        require(args.retry_dir.is_dir(), "Create a private output directory first")
        names = {g: args.retry_dir / f"retry-{g}.txt" for g in retry}
        outputs.extend(names.values())
    require(
        len({p.resolve() for p in outputs}) == len(outputs)
        and all(p.parent.is_dir() and not p.exists() and not p.is_symlink() for p in outputs),
        "New outputs only",
    )
    if args.details:
        with args.details.open("x") as out:
            print(encode(dict(record="summary", **summary)), file=out)
            for item in details:
                print(encode(item), file=out)
    for g, path in names.items():
        with path.open("x") as out:
            for name in retry[g]:
                print(name, file=out)
    if args.summary:
        with args.summary.open("x") as out:
            print(encode(summary), file=out)
    else:
        print(encode(summary))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--commit", required=True)
    for group in "ab":
        p.add_argument("--" + group, type=Path, nargs="+", action="extend", metavar="DIR")
    p.add_argument("--require-all", action="store_true")
    p.add_argument("--summary", type=Path)
    p.add_argument("--details", type=Path)
    p.add_argument("--retry-dir", type=Path)
    args = p.parse_args(argv)
    batches = {g: paths for g in "AB" if (paths := getattr(args, g.lower()))}
    try:
        summary, details, retry = audit(args.commit, batches, args.require_all)
        export(args, summary, details, retry)
        return summary["exit"]
    except ERRORS:
        print("Invalid candidate, archive, browser version, run selection or output path.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
