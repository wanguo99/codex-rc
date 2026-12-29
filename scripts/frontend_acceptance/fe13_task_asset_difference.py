"""Offline W19-469 diagnostics. Never change the archived verdict or produce W anchors.

Run with --commit FULL_SHA --group B LAB/.local/fe13-replay-B-... [MORE_DIRS...].
Exit 1 retains a failed panel attempt, even when only its interception count differs.
Exit 2 denotes an invalid batch or no panel attempts. No browser or service is used.
"""

import argparse
import json
import re
import sys

from pathlib import Path

from fe11_comparison import encode
from fe13_replay import ERRORS, catalog, sha
from fe13_replay_audit import batch, lab_for, read
from matrix import require
from pair_evidence import ASSETS

PANEL = ("--case", "panel")
IDS = ["FE8.thread", "W19-469", "FE8.intents", "FE3.account.scope"]
TEXT = re.compile(r"工作计划分包拦截 ([12]) 次，未打开浮窗、读取详情或重载，原聊天输入不变")


def count_change(expected, actual):
    """Compare every field in order, including exact caller lines, limits and input."""
    if set(actual) != set(expected) | {"engine", "browserVersion", "backend", *ASSETS}:
        return None
    if [c["id"] for c in actual["checks"]] != IDS:
        return None
    scopes = []
    bodies = []
    for report in (expected, actual):
        checks = [dict(c) for c in report["checks"]]
        match = TEXT.fullmatch(checks[1].pop("scope"))
        if not match:
            return None
        scopes.append(int(match[1]))
        bodies.append(encode({**{k: report[k] for k in expected}, "checks": checks}))
    if bodies[0] == bodies[1] and scopes[0] != scopes[1]:
        return dict(archived=scopes[0], observed=scopes[1])


def explain(commit, group, folders):
    root, info = lab_for(folders, group, commit)
    tasks = catalog(root)
    attempts = []
    for serial, folder in enumerate(folders, 1):
        record, results = batch(root, folder, info, tasks, serial)
        require("invalid" not in record, "Invalid replay batch")
        for row, _ in results:
            job = row["job"]
            task = tasks[job]
            if task.case.entry != "task_assets_pair" or task.case.args not in (PANEL, (*PANEL, "--narrow")):
                continue
            item = {key: row[key] for key in ("run", "line", "job", "status", "reason", "rawSha256")}
            if row["reason"] == "different-oracle":
                data = read(folder / (job + ".jsonl"))
                require(sha(data) == row["rawSha256"], "Changed observation")
                expected = task.groups[0][1][0]
                item["countOnly"] = count_change(expected, json.loads(data))
            attempts.append(item)
    require(attempts, "No W19-469 observations")
    return dict(checkout=commit, group=group, attempts=attempts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--group", required=True, choices=("A", "B"))
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        report = explain(args.commit, args.group, args.folders)
    except ERRORS:
        print("Invalid replay inputs or missing panel scenario.", file=sys.stderr)
        return 2
    print(encode(report))
    return int(any(item["status"] == "failed" for item in report["attempts"]))


if __name__ == "__main__":
    raise SystemExit(main())
