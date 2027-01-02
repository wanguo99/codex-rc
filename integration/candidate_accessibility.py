r"""FE13 per-version accessibility on the reviewed 7b73c57c four-group candidate.

Use a private detached FE clone and the independently verified matrix, in the locked venv.
Run only after source review. Archive includes any failed first attempts and their same-input replays.

python -EsB integration/candidate_accessibility.py run "$pins" "$matrix" "$repo"
python -EsB integration/candidate_accessibility.py archive "$pins" "$matrix" "$repo" \
    "$space/accessibility.json" --load "$space/load.json"

Use --groups A or B for separate runs. Archive always requires both. Without --load each
cross-check is null. Supplying it requires same-batch load_results.py output for both Web builds.
Exit 1 preserves a failed first trial even after success on replay. A Web-only run never covers C/D.
"""

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys

from batch import FE, ROOT, git, read_pins, require
from candidate_accessibility_evidence import CANDIDATE, SHA, crossover, driver, parse, reviewed
from candidate_accessibility_lab import attempts, audit, execute, locate
from history_delta import TOOLS
from history_lab import LEDGER
from paired import ENGINES
from scripts.build.common import digest
from verify_matrix import verify


def public_attempt(group, info, row, output, parent):
    engine, code = row["engine"], row["code"]
    log_sha = sha256(output).hexdigest()
    require(
        info["suite"] == "accessibility"
        and info["filtered"] is False
        and info["engine"] == engine
        and info["exitCode"] == code
        and info["state"] == ("failed" if code else "complete")
        and info["args"] == ["browser", "--suite", "accessibility", "--jobs", "1"]
        and info["sha256"] == row["receipt"]
        and info["logs"]["output.log"] == log_sha
        and SHA.fullmatch(info["sha256"])
        and SHA.fullmatch(info["inputSha256"])
        and re.fullmatch(r"v\d+\.\d+\.\d+", info["node"])
        and type(info["seconds"]) in (int, float)
        and math.isfinite(info["seconds"])
        and info["seconds"] > 0
        and type(info["assertionLines"]) is int
        and info["assertionLines"] >= 0
        and info["eligible"] is (not code and info["assertionLines"] > 0),
        "Unexpected FE13 accessibility audit",
    )
    previous = None
    if parent:
        require(
            parent["exitCode"] == 1
            and parent["engine"] == engine
            and info["replayOf"] == parent["run"]
            and parent["inputSha256"] == info["inputSha256"]
            and parent["sha256"] != info["sha256"],
            "Different replay inputs",
        )
        previous = parent["sha256"]
    else:
        require("replayOf" not in info, "Unexpected replay")
    detail = parse(group, engine, output.decode(), code)
    if not code:
        require(
            info["surveys"] == len(detail["surveys"]) and info["markers"] == len(detail["markers"]),
            "FE13 completion counts differ",
        )
    return dict(
        exit=code,
        seconds=info["seconds"],
        state=info["state"],
        node=info["node"],
        runSha256=info["sha256"],
        logSha256=log_sha,
        inputSha256=info["inputSha256"],
        replayOf=previous,
        assertionLines=info["assertionLines"],
        eligible=info["eligible"],
        **detail,
    )


def collect(lab, common):
    rows = attempts(lab)
    report = audit(lab, rows)
    src = report["source"]
    binding = lab.binding
    group = binding["group"]
    require(
        report["selected"]
        and report["runs"].keys() == {row["name"] for row in rows}
        and src["group"] == group
        and src["checkout"] == binding["commit"]
        and src["source"] == ("frontend" if group == "A" else "rust-frontend")
        and src["frontend"] == (binding["main"] if group == "A" else binding["commit"])
        and src["backend"] == binding["main"]
        and src["tree"] == binding["web"]
        and src["backendTree"] == binding["python"]
        and src["matrixSha256"] == LEDGER,
        "Different candidate or FE13 selection",
    )
    result = {e: {"commonBDriver": common[group, e]} for e in ENGINES}
    first = {}
    for row in rows:
        name, engine = row["name"], row["engine"]
        info = report["runs"][name]
        require(info["run"] == name, "Different FE13 trial")
        output = (lab.local / name / "output.log").read_bytes()
        record = public_attempt(group, info, row, output, first.get(engine))
        result[engine][row["lane"]] = record
        if row["lane"] == "first":
            first[engine] = info
    return dict(binding=binding, script=driver(group), engines=result)


def archive(matrix, pins, labs, raw):
    reviewed(pins)
    require(
        pins == {branch: v["commit"] for branch, v in matrix["branches"].items()}
        and labs.keys() == {"A", "B"},
        "Expected both Web projections from this matrix",
    )
    common = crossover(raw, matrix)
    reports = {}
    for group, lab in labs.items():
        profile = matrix["groups"][group]
        web = "frontend" if group == "A" else "rust-frontend"
        require(
            lab.binding
            == dict(
                commit=pins[FE],
                main=pins["main"],
                batch=matrix["batch"],
                group=group,
                web=matrix["sources"][web]["tree"],
                python=matrix["sources"]["backend"]["tree"],
                run=profile["run"],
                sha256=profile["frontendSha256"],
            ),
            "Mixed Web projections",
        )
        reports[group] = collect(lab, common)
    rows = [r for report in reports.values() for r in report["engines"].values()]
    require(len(rows) == 6, "Expected A and B on three engines")
    return dict(
        batch=matrix["batch"],
        pins=pins,
        versions=matrix["versions"],
        fe13LedgerSha256=LEDGER,
        scope="per-version Web with simulated services",
        serviceGroupsTested=[],
        tools={
            name: sha256(git(ROOT, "show", f"{CANDIDATE}:{TOOLS}/{name}")).hexdigest()
            for name in ("fixtures.py", "run_browser.py", "fe13_coverage.py", "fe13_coverage_runs.py")
        },
        loadSha256=sha256(raw).hexdigest() if raw is not None else None,
        firstFailures=sum(r["first"]["exit"] for r in rows),
        repeats=sum("repeat" in r for r in rows),
        repeatedFailures=sum(r.get("repeat", {}).get("exit", 0) for r in rows),
        commonFirstFailures=sum(c["first"]["exit"] for c in common.values()) if raw is not None else None,
        int020="profiles/A/engines/chromium/commonBDriver" if raw is not None else "missing-common-driver",
        profiles=reports,
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="Create new private projections and run local-only Web tests")
    publish = sub.add_parser("archive", help="Audit and export counts and hashes only")
    for cli in (run, publish):
        for name in ("pins", "matrix", "checkout"):
            cli.add_argument(name, type=Path)
    run.add_argument("--groups", choices=("A", "B"), nargs="+", default=["A", "B"])
    run.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    publish.add_argument("output", type=Path)
    publish.add_argument("--load", type=Path, help="Same-batch load_results.py report for INT-020")
    args = parser.parse_args()
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use the private venv without root")
    os.umask(0o077)
    pins = read_pins(args.pins)
    reviewed(pins)
    root = args.matrix.resolve(strict=True)
    checkout = args.checkout.resolve(strict=True)
    require(
        not root.is_relative_to(ROOT) and not root.is_relative_to(checkout), "Use independent directories"
    )
    matrix = verify(root, pins)
    groups = args.groups if args.action == "run" else ["A", "B"]
    require(len(groups) == len(set(groups)), "Repeated group")
    labs = {g: locate(pins, root, checkout, g) for g in groups}
    if args.action == "run":
        browsers = args.browsers.resolve(strict=True)
        require(
            all(not lab.work.exists() for lab in labs.values()), "Use fresh runs, preserve existing evidence"
        )
        failed = [execute(lab, browsers) for lab in labs.values()]
        require(matrix == verify(root, pins), "Matrix changed during Web execution")
        return int(any(failed))
    require(not args.output.exists(), "Use a fresh output file")
    if args.load is not None:
        require(args.load.is_file() and not args.load.is_symlink(), "Expected audited load report")
    raw = args.load.read_bytes() if args.load is not None else None
    data = archive(matrix, pins, labs, raw)
    require(matrix == verify(root, pins), "Matrix changed during audit")
    require(raw is None or digest(args.load) == data["loadSha256"], "Comparison changed during audit")
    with args.output.open("x") as stream:
        print(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2), file=stream)
    print(
        "First failures",
        data["firstFailures"],
        "replays",
        data["repeats"],
        "common failures",
        data["commonFirstFailures"],
    )
    return int(bool(data["firstFailures"] or data["commonFirstFailures"]))


if __name__ == "__main__":
    sys.exit(main())
