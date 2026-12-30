"""Publish and independently recompute 010 stage 09. No process or network use by this checker."""

import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
import candidate_migration as candidate
import candidate_migration_data as direct
import candidate_migration_lab as lab
from migration_review import BROWSERS, encoded, proof, same, versions
from migration_review import service_drivers, service_report
import rollback_results as recovery
from scripts.build.common import digest
from verify_matrix import checked

PUBLIC = direct.PUBLIC
INDEX = PUBLIC / "migration/attempts.json"
SUMMARY = PUBLIC / "migration/summary.json"
NAMES = {
    "settings": "groups",
    "integrity": "groups",
    "personal": "cases",
    "offline": "results",
    "extra": "results",
    "inheritance": "results",
    "authority": "results",
    "triggers": "results",
}
WEB_KEYS = (
    "restored connection source imported rollback pendingConverted testedStates profileRevisions "
    "independentInstances authorityUnchanged passed exit checks assets browser batch engine view runs"
).split()
COUNTS = "authAttempts replays responses browserLine".split()


def browsers(matrix, task, rows, focus=None):
    """Validate all counts, the exact role of each program and each original pair receipt."""
    _, mode = candidate.PAIRS[task]
    result = {}
    for row, selected in zip(rows, lab.selection(task, focus), strict=True):
        group, engine, view = selected
        same(
            [row["restored"], row["engine"], row["view"], row["browser"]],
            [group, engine, view, BROWSERS[engine]],
        )
        item = recovery.review(row, mode, matrix)
        keys = set(WEB_KEYS) | (set() if row["passed"] else {"failure"})
        require(row.keys() == keys, "Unexpected source fields in recovery evidence")
        same(row["source"], recovery.COUNTS)
        same(row["rollback"], recovery.COUNTS)
        same(row["imported"], recovery.COUNTS | dict(web_sessions=0))
        same(
            [row["profileRevisions"], row["exit"], row["pendingConverted"]],
            [[0, 1, 2], int(not row["passed"]), 2],
        )
        same(
            row["connection"],
            dict(
                state=item["state"],
                policy="legacy",
                manuallyDisconnected=False,
                error=False,
                priorVerification=True,
                manual=mode == "manual",
                afterManualRestart=mode == "restart",
                **{k: item[k] for k in COUNTS},
            ),
        )
        if row["passed"]:
            same(item["checks"], recovery.PRE_BOUNDARY + ["FE3.account.scope"] * 2)
            require(item["authAttempts"] == 1, "Review changed connection counts")
        else:
            require(
                group in "CD" and mode == "auto" and row["failure"] == "login",
                "Review additional failure separately",
            )
        result["-".join(selected)] = item
    return result


def observed(task, report, matrix, focus=None):
    if task in lab.PAIRS:
        rows = browsers(matrix, task, report, focus)
        receipt = b"".join(encoded(item) for item in report)
    else:
        items = report[NAMES[task]]
        if isinstance(items, dict):
            rows = items
        else:
            rows = {r["group"] if task == "inheritance" else r["group"] + "-" + r["case"]: r for r in items}
            require(len(rows) == len(items), "Duplicate migration observation")
        receipt = encoded(report, indent=2)
    passed = "matchesExpectedReads" if task == "integrity" else "passed"
    return dict(
        report=sha256(receipt).hexdigest(),
        missing=[],
        failed=sorted(k for k, row in rows.items() if row[passed] is False),
        passed=sorted(k for k, row in rows.items() if row[passed] is True),
    )


def verify_attempt(stamp, matrix, item, report, first=None):
    repeat = first is not None
    task, focus = item["task"], item["focus"]
    require(item.keys() == {"task", "focus", "completedUtc", "attempt", "report", "exit"}, "Unexpected trace")
    utc = datetime.fromisoformat(item["completedUtc"])
    require(utc.utcoffset() == timedelta(0), "Expect UTC")
    if repeat:
        require(
            first["task"] == task and utc > datetime.fromisoformat(first["completedUtc"]), "Early recheck"
        )
    if task in lab.PAIRS and repeat:
        require(focus, "A recheck must specify the failing browser input")
    else:
        require(focus is None, "Unexpected browser filter")
    outcome = observed(task, report, matrix, focus)
    expected = dict(
        source=stamp,
        task=task,
        phase="recheck" if repeat else "first",
        first=first["attempt"] if repeat else None,
        focus=focus,
        exit=int(bool(outcome["failed"])),
        complete=True,
        outcome=outcome,
        drivers={
            f: digest(candidate.TOOLS / f) for f in ("candidate_migration.py", "candidate_migration_lab.py")
        },
    )
    same(
        [item["attempt"], item["report"], item["exit"]],
        [sha256(encoded(expected, indent=2)).hexdigest(), outcome["report"], expected["exit"]],
    )
    return dict(passed=len(outcome["passed"]), failed=outcome["failed"], exit=item["exit"])


def gather(private):
    stamp, matrix = direct.sources()
    original = {}
    all_runs, web = [], {}
    for path in sorted(private.glob("*/attempt.json")):
        raw = checked(path)
        require(raw["task"] in lab.TASKS, "Unexpected private attempt")
        all_runs.append((raw["phase"], path, raw))
    index = []
    for phase, path, raw in sorted(all_runs):
        task, focus = raw["task"], raw["focus"]
        repeat = phase == "recheck"
        parent = original[task]["attempt"] if repeat else None
        require(phase in ("first", "recheck") and (repeat or task not in original), "Duplicate first attempt")
        _, trace = direct.first_or_repeat(stamp, path.parent, task, parent, focus)
        entry = dict(task=task, focus=focus, **trace)
        if task in lab.PAIRS:
            log = path.parent / "attempt/results.jsonl"
            require(log.resolve() == log, "Linked raw cases")
            report = [json.loads(line) for line in log.read_text().splitlines()]
            web[trace["attempt"]] = report
        else:
            report, _, _ = direct.collect(stamp, matrix, private, task, name=path.parent.name, parent=parent)
            if repeat:
                require(task == "authority", "No repeated copies of other handoff files")
            same(report, checked(PUBLIC / direct.OUTPUT[task]))
        verify_attempt(stamp, matrix, entry, report, original.get(task))
        if not repeat:
            original[task] = entry
        index.append(entry)
    return dict(source=stamp, attempts=index, browser=web)


def totals(matrix, reports):
    result = {}
    for task, rows in reports.items():
        _, mode = lab.PAIRS[task]
        for row in browsers(matrix, task, rows).values():
            k = row["group"] + "-" + mode
            stats = result.setdefault(k, dict(cases=0, passed=0, authAttempts=0, replays=0, responses=0))
            stats["cases"] += 1
            for field in ("passed", "authAttempts", "replays", "responses"):
                stats[field] += row[field]
    require(
        len(result) == 8 and all(t["cases"] == 6 for t in result.values()), "Incomplete 48-browser matrix"
    )
    return result


def summary(book):
    stamp, matrix = direct.sources()
    same(book["source"], stamp)
    require(set(book) == {"source", "attempts", "browser"}, "Unexpected index fields")
    reports = {k: checked(PUBLIC / p) for k, p in direct.OUTPUT.items()}
    results = {k: direct.inspect(stamp, matrix, k, r) for k, r in reports.items()}
    history = {}
    first, web, retries = {}, {}, []
    browser_ids = set()
    for item in book["attempts"]:
        task, ident = item["task"], item["attempt"]
        require(task in lab.TASKS and re.fullmatch("[a-f0-9]{64}", ident), "Invalid attempt")
        if task in lab.PAIRS:
            require(ident not in browser_ids, "Repeated browser evidence")
            browser_ids.add(ident)
            report = book["browser"][ident]
        else:
            report = reports[task]
        current = verify_attempt(stamp, matrix, item, report, first.get(task))
        if task not in first:
            require(not retries, "Keep all first cases together")
            first[task] = item
            history[task] = current
            if task in lab.PAIRS:
                web[task] = report
        else:
            require(
                task == "authority" or task in lab.PAIRS and item["focus"] in history[task]["failed"],
                "Only an independent authority check or failed-input recheck",
            )
            retries.append(dict(task=task, focus=item["focus"], **current))
    same(sorted(browser_ids), sorted(book["browser"]))
    same(sorted(first), sorted(lab.TASKS))
    require(sum(t["task"] == "authority" for t in retries) == 1, "Missing second reconciliation")
    return dict(
        stage="09",
        number=stamp["number"],
        batch=matrix["batch"],
        matrix=stamp["matrix"],
        pins=stamp["pins"],
        programs=proof(matrix, "ABCD", web=True),
        digest=sha256(encoded(book, indent=2)).hexdigest(),
        evidence={name: digest(PUBLIC / path) for name, path in direct.OUTPUT.items()},
        first=history,
        rechecks=retries,
        browsers=totals(matrix, web),
        offline=versions(results.pop("offline") + results.pop("extra")),
        **results,
    )


def services():
    """Optional, same-batch independent captures. Never stand in for the 14 migration tasks."""
    stamp, matrix = direct.sources()
    pins = stamp["pins"]
    service_drivers(pins)
    result = {}
    for group in "CD":
        report = PUBLIC / f"service-{group}.json"
        channels = PUBLIC / f"channels-{group}.json"
        require(report.is_file() and channels.is_file(), "Missing 010 service or channel observations")
        result[group] = service_report(
            matrix, pins, group, checked(report), checked(channels), digest(report)
        )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--from-private", type=Path)
    cli.add_argument("--services", action="store_true", help="Also require both 010 service campaigns")
    args = cli.parse_args()
    if args.from_private:
        book = gather(args.from_private.absolute())
        report = summary(book)
        direct.publish(INDEX, book)
        direct.publish(SUMMARY, report)
    else:
        report = summary(checked(INDEX))
        same(checked(SUMMARY), report)
    print("010 first browser passes", sum(v["passed"] for v in report["browsers"].values()), "/48")
    print("Independent repeats", len(report["rechecks"]))
    if args.services:
        for group, result in services().items():
            print(
                group,
                "service first passes",
                result["initialPassed"],
                "captures",
                result["reconstructedCaptures"],
            )
