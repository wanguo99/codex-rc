"""Check INT-065 workbook, real transport and native counts before publishing 018 results."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from batch import ROOT, require
from candidate_controls import bound
from evidence import checked_group, context
from message_states import unique
import priority_018_results as priority
import replay
import replay_evidence
import replay_trace
import rollup
from scripts.build.common import digest
import supplement_018_reconcile as guard
import supplement_018_reconcile_denial as refusal
import supplement_018_reconcile_console as console
import supplement_018_reconcile_asset as asset
from upload_018_asset import CODES
from upload_018_console import diagnose

BASE = ROOT / "docs/acceptance/018"
MATRIX = BASE / "matrix.json"
READS = {"H045", "H067", "H068", "H086"}
REGISTRY = "aa89cb4febe3ed127599eeb4a1aabdd3b68f9c8b8ce7a93cafedc0fe887b72bf"
AUXILIARY = {"H020", "H074"}
transport = bound(
    priority.transport,
    FOCUS=priority.WRITES | AUXILIARY | READS | {"H064"},
    WRITES=priority.WRITES | AUXILIARY,
)
# The two reviewed readers differ only in blank-page diagnostic fields and assertions.
# These runs use neither blank-page nor navigation scenarios.
REFRESH = {
    "1e31193a725f627509b45ff6a1a2e3837722609de6c9a02ba16c96679a37a724",
    "94d0ba57c1618e44b68e0170e31679cdb5edce37c4c3d97bae649275bd5b265f",
}


def inputs(tool):
    if tool in (console, asset):
        return list(product(["B"], ["clients", *refusal.CASES], ["chromium"], ["touch"]))
    if tool is guard:
        cases, engines = ["reconcile"], ["chromium", "firefox", "webkit"]
    else:
        cases, engines = refusal.CASES, ["chromium"]
    return list(product("BD", ["clients", *cases], engines, ["desktop", "touch"]))


def native(row, errors):
    """Keep only the asserted counters. Missing evidence is never interpreted as zero."""
    case = row["case"]
    lines = [line for line in errors.splitlines() if line.startswith(b"INT guard ")]
    if case == "reconcile":
        require(lines == [guard.NATIVE.encode()], "Missing exact two-target native sequence")
        return dict(turnStart=[1, 0], turnSteer=[0, 0], operation="unknown", reviewed=False)
    require(not lines and case in refusal.CASES, "Unexpected native source")
    require(
        row["checks"].count("FE11.delivery.native") == 1 and "W17-075" in row["checks"],
        "Missing native ID comparison after rejection",
    )
    return dict(turnStart=[int(case == refusal.CASES[0])], turnSteer=[0], first="rejected")


def confirm(row, report, errors):
    case = row["case"]
    if case == "clients":
        require(priority.additional(case, row["view"], report, row), "Unexpected pilot writes")
        return
    devices = {(x["input"], x["viewport"]["width"], x["viewport"]["height"]) for x in report["checks"]}
    expected = ("touch", 390, 844) if row["view"] == "touch" else ("mouse", 1360, 840)
    require(devices == {expected}, "Wrong browser viewport")
    require(not (set(row["errors"]) - {"console"}), "Page or socket error")
    # A completed sequence is still ineligible for a clean result with any console error.
    row["verified"] = not row["errors"]
    writes = [(path, code, failure) for _, _, _, path, code, failure in row["writes"]]
    expected_writes = 2 if case == refusal.CASES[0] else 1
    require(writes == [("H096", 200, None)] * expected_writes, "Missing or unexpected send or review")
    if case == "reconcile":
        require(
            all(row["http"].get(h, {}).get("200", 0) >= (3 if h == "H068" else 4) for h in READS),
            "Missing control, operations, target or receipt reads",
        )
    else:
        require(row["http"].get("H086", {}).get("200", 0) >= 2, "Retry lacks control refresh")
        require(
            [x["id"] for x in report.get("serviceChecks", [])] == ["FE11.delivery.native"],
            "Missing service-side evidence",
        )
    row["native"] = native(row, errors)


def check_assets(trace, row, paths):
    path = trace.with_suffix(".trace.assets")
    records = json.loads(path.read_bytes())
    require(
        isinstance(records, list)
        and all(
            type(device) is int
            and device in ((1, 2) if row["case"] == "clients" else (1,))
            and type(ms) is int
            and ms >= 0
            and event in ("failed", "console")
            and label in paths
            and reason in [*CODES, "other"]
            for device, ms, event, label, reason in records
        ),
        "Unrecognized asset record",
    )
    require(
        sum(r[2] == "console" for r in records) == sum(r[2] == "asset" for r in row["console"]),
        "Changed asset count",
    )
    row.update(assetsObserved=records, assetsSha256=digest(path))


def expand(folder, row, tool, paths=None):
    path = folder / "private" / "-".join(rollup.identity(row))
    if "trace" in row:
        trace = path.with_suffix(".trace")
        require(digest(trace) == row["trace"], "Changed transport log")
        events = replay_trace.check(json.loads(trace.read_bytes()), successful=row["state"] == "passed")
        row.update(transport(events))
        # Login and preference writes are visible in the trace but do not send messages.
        row["auxiliary"] = [w for w in row["writes"] if w[3] in AUXILIARY]
        row["writes"] = [w for w in row["writes"] if w[3] not in AUXILIARY]
        if tool in (console, asset):
            diagnostic = diagnose(folder, dict(row, traceSha256=row["trace"]))
            row.update(console=diagnostic["console"], consoleSha256=diagnostic["consoleSha256"])
        if tool is asset:
            check_assets(trace, row, paths)
        if row["case"] != "clients" and row["errors"]:
            before = next((w[0] for w in row["auxiliary"] if w[3] == "H020"), None)
            row["beforeLogin"] = [e for e in events if before is not None and e[0] < before]
    if "raw" not in row:
        require(row["state"] in {"interrupted", "not-run", "tool-error"}, "Missing raw verdict")
        return
    err = path.with_suffix(".err")
    errors = err.read_bytes()
    row["stderr"] = digest(err)
    details = replay.diagnostics(errors)
    require(all(row[k] == v for k, v in details.items()), "Mismatched child diagnostics")
    if row["state"] not in {"passed", "extra-check-failed"}:
        return
    raw = path.with_suffix(".out")
    require(digest(raw) == row["raw"], "Changed browser report")
    report = json.loads(raw.read_bytes(), object_pairs_hook=unique)
    check = refusal.assess if tool in (console, asset) else tool.assess
    require(check(row, report) == (row["state"] == "passed"), "Changed additional verdict")
    if row["state"] == "passed":
        require(details.get("nodeOutput") and details["nodeExit"] == row["exit"] == 0, "Nonzero child")
        confirm(row, report, errors)


def collect(folder, tool, source, proofs, paths=None):
    run, rows = replay_evidence.collect(folder, guard.fixed(), source, proofs)
    info = json.loads((folder / "run.json").read_bytes(), object_pairs_hook=unique)
    require(info["runner"] == info["tools"]["replay.py"], "Changed runner")
    require(
        set(info["groups"]) == {i[0] for i in inputs(tool)}
        and all(g["registry"] == REGISTRY for g in info["groups"].values()),
        "Wrong observed fixture",
    )
    require([rollup.identity(r) for r in rows] == inputs(tool), "Wrong or incomplete input sequence")
    driver = Path(tool.__file__)
    files = {
        driver.name,
        "replay.py",
        "paired.py",
        "rollup.py",
        "replay_trace.py",
        "replay_trace.mjs",
    }
    if tool in (console, asset):
        files.add(Path(refusal.__file__).name)
    actual = dict(run["tools"])
    require(actual.pop("replay_refresh.py", None) in REFRESH, "Unreviewed refresh verifier")
    require(actual == {k: digest(driver.with_name(k)) for k in files}, "Unreviewed runner")
    for row in rows:
        expand(folder, row, tool, paths)
    require((run["state"] == "finished") == all(r["state"] == "passed" for r in rows), "Mixed verdict")
    return dict(
        **run,
        registry=REGISTRY,
        rows=rows,
        verified=all(r["state"] == "passed" and (r["case"] == "clients" or r.get("verified")) for r in rows),
    )


def export(matrix, full, denied, retry, assets):
    pins = guard.fixed()
    source = context(matrix, pins)
    public = json.loads(MATRIX.read_bytes(), object_pairs_hook=unique)
    require(source[0]["batch"] == public["batch"], "Incorrect assembly")
    proofs = {}
    for group in "BD":
        target, proof = checked_group(matrix, source, group)
        require(proof == public["groups"][group], "Mismatched release proof")
        dist = target / "frontend/dist"
        proofs[group] = proof, rollup.tls_files(dist)
        if group == "B":
            paths = {
                sha256(("/" + p.relative_to(dist).as_posix()).encode()).hexdigest()
                for p in (dist / "assets").iterdir()
                if p.is_file() and p.suffix in (".js", ".css", ".woff2", ".png", ".svg")
            }
    attempts = [
        collect(full, guard, source, proofs),
        collect(denied, refusal, source, proofs),
        collect(retry, console, source, proofs),
        collect(assets, asset, source, proofs, paths),
    ]
    require(len({a["attempt"] for a in attempts}) == len(attempts), "Reused run")
    return dict(
        batch=public["batch"],
        pins=pins,
        groups={g: {k: proof[k] for k in replay_evidence.PROOF} for g, (proof, _) in proofs.items()},
        attempts=attempts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "full", "denied", "retry", "assets", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = export(
        *(p.resolve(strict=True) for p in (args.matrix, args.full, args.denied, args.retry, args.assets))
    )
    with args.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2), file=stream)
    raise SystemExit(int(any(not run["verified"] for run in result["attempts"])))
