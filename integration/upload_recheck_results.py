"""Verify complete upload replay journals and export only public counts and check IDs."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
from evidence import checked_group, context
from rollup import identity, tls_files, verify
from upload_recheck import CASES, ENGINES, GROUPS, VIEWS, assess, safe_trace


# Before failed observations moved to base-results.jsonl. Only the original
# 017 diagnostic runs may use the old filename after a failed assertion.
OLD_RUNNERS = {
    "43a87726ac006d20af63dc622d486da30b3b07f80011c2a2dcd89cb28bc7f947",
    "e36c03cf1326034e1dc5f1c34dda4c0b0694c5ca6839394e70d0a97cbc954109",
    "e8360c46c52743d29c82ba640ae7522c52ddba8d71c196382e5df26945f00f1b",
    "e14bf149e73dc8349dd65752ed49219114538b164479021ed865043b0df07206",
}


def ledger(folder, run):
    require(run["phase"] == "complete" and run["state"] in ("finished", "failed"), "Incomplete probe")
    regular = folder / "results.jsonl"
    base = folder / "base-results.jsonl"
    runner = run["runner"]
    if runner not in OLD_RUNNERS:
        tools = run.get("tools", {})
        require(
            re.fullmatch("[0-9a-f]{64}", runner)
            and tools.get("replay.py") == runner
            and re.fullmatch("[0-9a-f]{64}", tools.get("upload_recheck.py", "")),
            "Missing replay metadata",
        )
    source = base if run["state"] == "failed" and runner not in OLD_RUNNERS else regular
    require(
        not regular.is_symlink()
        and not base.is_symlink()
        and source.is_file()
        and not (regular.exists() and base.exists()),
        "Ambiguous or missing observations",
    )
    return [json.loads(line) for line in source.read_bytes().splitlines()]


def details(report):
    clean = {}
    if "trace" in report:
        require(safe_trace(report["trace"]), "Unknown request or response")
        clean["trace"] = report["trace"]
    for field in ("beforeSelection", "refreshes", "foreign401", "removals"):
        if field in report:
            require(type(report[field]) is int and report[field] >= 0, "Invalid phase count")
            clean[field] = report[field]
    if "upload" in report:
        counts = {}
        for key, value in report["upload"].items():
            if key in ("starts", "steers", "interrupts", "files"):
                require(type(value) is int and value >= 0, "Invalid service count")
                counts[key] = value
            elif key in ("verified", "sameOperation"):
                require(type(value) is bool, "Invalid verification flag")
                counts[key] = value
        clean["upload"] = counts
    return clean


def observations(folder, pins, batch, builds):
    run = json.loads((folder / "run.json").read_bytes())
    require(run["pins"] == pins and run["batch"] == batch, "Unexpected batch")
    records = ledger(folder, run)
    attempt = run["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Invalid attempt ID")
    scope = [tuple(key) for key in run["inputs"]]
    require(scope and len(set(scope)) == len(scope), "Repeated or missing input")
    for group, case, engine, view in scope:
        require(
            group in GROUPS and case in {"clients", *CASES} and engine in ENGINES and view in VIEWS,
            "Not an upload probe",
        )
        require((group, "clients", engine, view) in scope, "Missing pilot")
        proof = builds[group][0]
        require(
            all(run["groups"][group][k] == proof[k] for k in ("binarySha256", "frontendSha256", "run")),
            "Group does not match the build",
        )
    lines = [json.loads(line) for line in (folder / "attempts.jsonl").read_bytes().splitlines()]
    failed = False
    for key, observed, begin, end in zip(scope, records, lines[::2], lines[1::2], strict=True):
        require(
            identity(observed) == identity(begin) == identity(end) == key
            and begin["attempt"] == end["attempt"] == attempt
            and begin["phase"] == end["phase"] == "probe"
            and begin["state"] == "started",
            "Attempt mismatch",
        )
        raw = (folder / "private" / ("-".join(key) + ".out")).read_bytes()
        proof, expected = builds[key[0]]
        row = verify(observed, raw, expected, batch, proof)
        for label in ("checks", "exit", "browser", "failure", "reason", "line", "boundary"):
            require(row.get(label) == end.get(label), "Changed result")
        report = json.loads(raw) if row["assets"] else {}
        ok = assess(row, report)
        if not raw:
            require(
                end["state"] in ("no-report", "timeout", "port-conflict", "startup-error"), "Missing report"
            )
        else:
            state = "passed" if ok else "extra-check-failed" if row["passed"] else "failed"
            require(state == end["state"], "Changed verdict")
        failed |= not ok
        require(type(end["elapsedMs"]) is int and end["elapsedMs"] >= 0, "Invalid duration")
        row.update(
            attempt=attempt,
            state=end["state"],
            elapsedMs=end["elapsedMs"],
            basePassed=row["passed"],
            passed=ok,
        )
        if row["case"] != "clients":
            row.update(details(report))
        yield row
    require(run["state"] == ("failed" if failed else "finished"), "Changed overall verdict")


def export(matrix, folders):
    pins = read_pins(ROOT / "integration/batches/017.json")
    source = context(matrix, pins)
    batch = source[0]["batch"]
    published = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
    require(published["batch"] == batch, "Wrong 017 batch")
    builds = {}
    for group in GROUPS:
        target, proof = checked_group(matrix, source, group)
        require(proof == published["groups"][group], "Wrong group")
        builds[group] = proof, tls_files(target / "frontend/dist")
    rows = []
    attempts = set()
    for folder in folders:
        current = list(observations(folder, pins, batch, builds))
        attempt = current[0]["attempt"]
        require(attempt not in attempts, "Repeated attempt")
        attempts.add(attempt)
        rows.extend(current)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    rows = export(args.matrix.resolve(strict=True), args.folders)
    with args.output.open("x") as stream:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=stream)
