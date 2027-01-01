"""Verify a deliberate missed counter. No successful product sample is emitted."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, require
from message_states import unique
import order_023_seen as original
from order_023_seen_results import read
from preflight_probe_report import exact
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import seen_delta_023 as driver
from service_results import attempt, summarize

PREFIX = "RC_DIAG "
MISSED = "AssertionError [ERR_ASSERTION]: visible reply did not reach markSeen in /assets/"
STOP = "rust_diff.CheckFailed: ('Chromium', 'read-twice')"
KINDS = {"targets", "operations", "transcript", "control", "reading"}


def number(n, start=0, end=10000000):
    return type(n) is int and start <= n <= end


def diagnostic(lines, asset):
    markers = [
        s
        for s in lines
        if s.startswith(("Rust ", "Python ", "PASS", PREFIX, "AssertionError", "rust_diff.CheckFailed"))
    ]
    require(
        len(markers) == 4
        and markers[0] == "Rust failed"
        and markers[1].startswith(PREFIX)
        and markers[2:] == [MISSED + asset, STOP]
        and lines[-1] == STOP,
        "Expected the first missed mark, then the failed read-twice handshake",
    )
    data = json.loads(markers[1][len(PREFIX) :], object_pairs_hook=unique)
    require(
        set(data) == {"masked", "version", "diagnostic"}
        and number(data["masked"], 1)
        and re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,6}){3}", data["version"]),
        "A real positive coverage result must have been masked",
    )
    d = data["diagnostic"]
    require(
        set(d) == {"outcome", "visit", "scripts", "offsets", "visible", "bottom", "reads"}
        and d["outcome"] == "failed"
        and number(d["visit"], 0, 0)
        and number(d["scripts"], 1, 32)
        and d["visible"] is True
        and type(d["bottom"]) in (int, float)
        and -1 <= d["bottom"] <= 1,
        "Unexpected visit or viewport",
    )
    offsets = d["offsets"]
    require(
        type(offsets) is list
        and 0 < len(offsets) <= 1024
        and all(number(n) for n in offsets)
        and len(set(offsets)) == len(offsets),
        "Invalid offsets",
    )
    reads = d["reads"]
    require(type(reads) is list and 0 < len(reads) <= 512, "No timing observations")
    last = 0
    for row in reads:
        require(
            set(row) == {"kind", "end", "status"}
            and row["kind"] in KINDS
            and number(row["end"], last)
            and number(row["status"], 0, 599),
            "Unexpected resource or order",
        )
        last = row["end"]
    require(
        any(r["kind"] == "transcript" and r["status"] == 200 for r in reads),
        "Missing successful transcript in timing report",
    )
    return data


def scripts(lab, pins):
    files = lab / "scripts"
    driver.change(pins)
    for name in driver.FILES - {"rust_order_seen.mjs"}:
        raw = git(ROOT, "show", pins[BE] + ":scripts/" + name)
        require((files / name).read_bytes() == raw, "Unexpected second updated fixture")
    path = ":scripts/rust_update_polling.mjs"
    require(sha256(git(ROOT, "show", driver.DELTA + path)).hexdigest() == driver.POLLING, "Review polling")
    entry = driver.control(lab / "frontend/dist")
    actual = original.INPUTS | {
        "rust_order_seen.mjs": sha256(entry).hexdigest(),
        "delta-order.mjs": driver.SEEN,
    }
    for name, expected in actual.items():
        require(digest(files / name) == expected, "Wrong test script")
    return actual


def report(matrix, folder):
    pins, ids, target, proof = original.candidate(matrix)
    lab = folder / "lab"
    dist = lab / "frontend/dist"
    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Different staged Web")
    [asset] = (dist / "assets").glob("sessionPreferences-*.js")
    actual = scripts(lab, pins)
    binary = proof["binarySha256"]
    plan = dict(
        batch=original.BATCH,
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=original.INVENTORY,
        matrixSource=[pins[BE], pins[FE], digest(target / "backend/build-evidence.json")],
        binary=binary,
        web=proof["frontendSha256"],
        runner=original.INPUTS["rust_regression.py"],
        tool=digest(Path(driver.__file__)),
        suites=original.SUITES,
    )
    exact(read(folder / "plan.json"), plan, "Wrong control plan")
    log = folder / "result.log"
    captures = folder / "captures"
    rows, samples = attempt(captures, log, binary, ids, original.SUITES, original.INVENTORY)
    result = rows["order_seen"]
    require(not samples and result["exit"] == 1 and result["seconds"] >= 5, "Unexpected control result")
    summary = summarize(ids, original.SUITES, [("initial", rows, samples)])
    full = dict(plan, exit=1, log=digest(log), results=summary)
    exact(read(folder / "service.json"), full, "Wrong runner result")
    observed = diagnostic((captures / "order_seen.log").read_text().splitlines(), asset.name)
    return dict(
        plan,
        productVerdict="not-assessed",
        mode="masked-markSeen",
        service="Rust",
        exit=1,
        receipt=digest(folder / "service.json"),
        log=digest(log),
        suite=result,
        delta=driver.DELTA,
        pollingStaticOnly=driver.POLLING,
        coordinator=digest(asset),
        scripts=actual,
        observed=observed,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = report(args.matrix.resolve(strict=True), args.folder.resolve(strict=True))
    if args.check:
        exact(read(args.archive), data, "Changed diagnostic")
    else:
        with args.archive.open("x") as out:
            print(json.dumps(data, sort_keys=True, indent=2), file=out)
    print("D negative control verified, runner exit", data["exit"])
