"""Offline W19-469 and W19-471 diagnostics. Never change the archived verdict or produce W anchors.

Run with --commit FULL_SHA --group B LAB/.local/fe13-replay-B-... [MORE_DIRS...].
The default is panel (W19-469). Use --case release for W19-471.
Exit 1 retains a failed attempt, even when only its interception count differs.
Exit 2 denotes an invalid batch or no selected attempts. No browser or service is used.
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

CASES = {
    "panel": (
        ["FE8.thread", "W19-469", "FE8.intents", "FE3.account.scope"],
        1,
        re.compile(r"工作计划分包拦截 ([12]) 次，未打开浮窗、读取详情或重载，原聊天输入不变"),
    ),
    "release": (
        ["FE8.thread", "FE8.H088.plan", "W19-471", "FE8.intents", "FE3.account.scope"],
        2,
        re.compile(r"应用分包拦截 ([12]) 次，配置及开关可用，未出现应用按钮或触发预检和写入"),
    ),
}


def count_change(expected, actual, case="panel"):
    """Compare every field in order, including exact caller lines, limits and input."""
    if set(actual) != set(expected) | {"engine", "browserVersion", "backend", *ASSETS}:
        return None
    ids, index, text = CASES[case]
    if [c["id"] for c in actual["checks"]] != ids:
        return None
    scopes = []
    bodies = []
    for report in (expected, actual):
        checks = [dict(c) for c in report["checks"]]
        match = text.fullmatch(checks[index].pop("scope"))
        if not match:
            return None
        scopes.append(int(match[1]))
        bodies.append(encode({**{k: report[k] for k in expected}, "checks": checks}))
    if bodies[0] == bodies[1] and scopes[0] != scopes[1]:
        return dict(archived=scopes[0], observed=scopes[1])


def explain(commit, group, folders, case="panel"):
    args = ("--case", case)
    root, info = lab_for(folders, group, commit)
    tasks = catalog(root)
    attempts = []
    for serial, folder in enumerate(folders, 1):
        record, results = batch(root, folder, info, tasks, serial)
        require("invalid" not in record, "Invalid replay batch")
        for row, _ in results:
            job = row["job"]
            task = tasks[job]
            if task.case.entry != "task_assets_pair" or task.case.args not in (args, (*args, "--narrow")):
                continue
            item = {key: row[key] for key in ("run", "line", "job", "status", "reason", "rawSha256")}
            if row["reason"] == "different-oracle":
                data = read(folder / (job + ".jsonl"))
                require(sha(data) == row["rawSha256"], "Changed observation")
                expected = task.groups[0][1][0]
                item["countOnly"] = count_change(expected, json.loads(data), case)
            attempts.append(item)
    require(attempts, "No selected observations")
    return dict(checkout=commit, group=group, attempts=attempts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--group", required=True, choices=("A", "B"))
    parser.add_argument("--case", choices=CASES, default="panel")
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        report = explain(args.commit, args.group, args.folders, args.case)
    except ERRORS:
        print("Invalid replay inputs or missing requested scenario.", file=sys.stderr)
        return 2
    print(encode(report))
    return int(any(item["status"] == "failed" for item in report["attempts"]))


if __name__ == "__main__":
    raise SystemExit(main())
