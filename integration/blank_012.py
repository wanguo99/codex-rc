"""Replay first-message navigation at 012, including the Python-only HTTP 204 gate."""

import argparse
import json
from itertools import product
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

import explain
import paired
from batch import require
from candidate_controls import bound
from navigation_012 import REGISTRY
from navigation_recovery import environment, projection
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

PREFIX = "scripts/frontend_acceptance/"
DRIVERS = {
    "fe13_blank_pair.py": "1df8ffdff1c5253ba58bf477e550c0dec627e3d8b5fa921a8c773ec9fe29541a",
    "fe13_blank_pair.mjs": "719f9aae77dbf254b75f393d3c0aad3b1ddb40bbff73dd2cce0da8cc2f08f4bb",
    "registry_fixture.mjs": REGISTRY,
}
CASES = ("immediate", "rendered", "held", "cancel")
NAMES = set(
    """installed pagehide scriptError resourceError unhandledRejection pagePendingAccess pageOther
consolePendingAccess consoleCancelled console503 consoleOther requestCancelled requestFailed
duringReloadPendingAccess confirmedSend reloadStarted reloadHistoryRequests reloadHistoryReceived
reloadFailedScript reloadFailedStylesheet reloadFailedHistory reloadFailedOther""".split()
)
ERROR = re.compile(
    "(?:cancel|reload|other)_(?:session|pending|targets|operations|limits|control|transcript|unknown)_errors"
)


def command(group, case, view):
    require(group in ("B", "D") and view in ("desktop", "touch") and case in CASES, "Unknown selection")
    require(group == "B" or case in CASES[:2], "Python service gate required")
    variant = "rendered" if case == "rendered" else "immediate"
    cmd = [sys.executable, "-B", "-W", "error", PREFIX + "fe13_blank_pair.py", "--case", variant]
    if case in ("held", "cancel"):
        cmd.extend(["--reload-ms", "120", "--hold-limits"])
    if case == "cancel":
        cmd.append("--cancel-reload")
    if group == "D":
        cmd.extend(["--rust-binary", "./candidate"])
    if view == "touch":
        cmd.append("--narrow")
    return cmd


def observations(raw, code, group, case, engine, view, count):
    reports = []
    for line in raw.splitlines():
        if not line.startswith(b"{"):
            continue
        try:
            report = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(report, dict) and "checks" in report:
            reports.append(report)
    require(len(reports) <= 1, "Ambiguous reports")
    data = reports[0] if reports else {}
    timing = data.get("timing", {})
    events = data.get("events", {})
    require(
        all(k in NAMES or ERROR.fullmatch(k) for k in events)
        and set(timing) <= {"delayMs", "reloads", "held", "cancelled"}
        and all(type(v) is int and v >= 0 for v in [*events.values(), *timing.values()]),
        "Unknown event",
    )
    variant = "rendered" if case == "rendered" else "immediate"
    extra = {"F16-011.cancel"} if case == "cancel" else set()
    blank = bound(explain.blank_result, BLANK_PAGE=explain.BLANK_PAGE | extra)
    summarize = bound(paired.summarize, blank_result=blank)
    row = summarize(data, code, engine, group, "blank-" + variant, count, view)
    if row["passed"]:
        expected = {}
        if case == "held":
            expected = dict(delayMs=120, reloads=1, held=1)
        if case == "cancel":
            expected = dict(delayMs=120, reloads=2, held=1, cancelled=1)
        require(
            timing == expected
            and NAMES <= events.keys()
            and events["confirmedSend"] == events["reloadStarted"] == events["reloadHistoryReceived"] == 1
            and events["reloadHistoryRequests"] >= 1,
            "Missing navigation evidence",
        )
    return dict(**row, timing=timing, events=events)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=("B", "D"))
    cli.add_argument("--cases", nargs="+", choices=CASES)
    cli.add_argument("--engines", nargs="+", choices=paired.ENGINES, default=paired.ENGINES)
    cli.add_argument("--views", nargs="+", choices=["desktop", "touch"], default=["desktop", "touch"])
    a = cli.parse_args()
    group = a.group
    jobs = list(product(a.cases or (CASES if group == "B" else CASES[:2]), a.engines, a.views))
    require(len(set(jobs)) == len(jobs), "Repeated jobs")
    matrix, dest = a.matrix.resolve(strict=True), a.output.absolute()
    browsers = environment(dest, matrix)
    target, proof, _, book, binding = projection(matrix, group)
    dest.mkdir(mode=0o700)
    bad = 0
    with TemporaryDirectory(dir=dest) as base, (dest / "observations.jsonl").open("x") as f:
        src, _ = paired.prepare(Path(base), target, binding[0], group, matrix, browsers)
        verify = DRIVERS.copy()
        require(all(digest(src / PREFIX / name) == v for name, v in verify.items()), "Review drivers")
        if group == "D":
            bound(explain.blank_target, BLANK_SHA=DRIVERS["fe13_blank_pair.py"])(src)
            verify["fe13_blank_pair.py"] = digest(src / PREFIX / "fe13_blank_pair.py")
            shutil.copy2(target / "backend/codex-rc", src / "candidate")
        web = src / "frontend/dist"

        def check():
            require(
                all(digest(src / PREFIX / name) == v for name, v in verify.items())
                and manifest(web)["sha256"] == proof["frontendSha256"]
                and (group == "B" or digest(src / "candidate") == proof["binarySha256"]),
                "Changed inputs",
            )

        for case, engine, view in jobs:
            check()
            label = "-".join((case, engine, view))
            job = run_browser(src, browsers, dest, engine, label, command(group, case, view))
            log = dest / (label + ".log")
            row = observations(
                log.read_bytes(), job.returncode, group, case, engine, view, proof["frontendFiles"]
            )
            row.update(
                batch=book["batch"],
                run=proof["run"],
                group=group,
                case=case,
                engine=engine,
                view=view,
                log=digest(log),
                driver=verify["fe13_blank_pair.py"],
            )
            print(json.dumps(row, sort_keys=True), file=f, flush=True)
            print(label, job.returncode, len(row["checks"]), row["passed"], flush=True)
            bad += int(not row["passed"])
        check()
    require(projection(matrix, group)[1] == proof, "Changed original")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
