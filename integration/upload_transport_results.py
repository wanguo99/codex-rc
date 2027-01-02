"""Recompute 007 upload observations and verify the prerequisite for a separate File relay."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, require
from scripts.build.common import digest, read
from rollup import PAGE_ERRORS
import transition_review as review
import upload_switch
import upload_transport as lab

HERE = Path(__file__).resolve().parent
TRACE_COUNTS = {
    "attempted",
    "permitted",
    "dispatched",
    "files",
    "fileBytes",
    "aborts",
    "ends",
    "loads",
    "errors",
    "timeouts",
}
OPTIONAL = {"bufferBytes", "relayedBytes", "status"}
FILE_COUNTS = {"originalFiles", "secondFiles", "stages"}
LINES = [121, 138, 150, 161, 172, 181, 78]
OBSERVER = "e6656c6d7c2a27f5bca380632e10e50f61416361821608a70a63b948ac9e0152"
TRACE = "53cc575ffe554f810a53b8b9f9e8e19f34d9dffbb4e4df828c24100da28fa44d"
BRIDGE = "ee30a5d5558bd98074f265476b5db9c335c319b2554bc9c3dfdd7104a1642c11"


def count(n):
    return type(n) is int and 0 <= n < 10000


def evidence(raw, row):
    reports = [json.loads(line) for line in raw.splitlines() if line.startswith("{") and line.endswith("}")]
    storage = [json.loads(line[8:]) for line in raw.splitlines() if line.startswith("STORAGE ")]
    require(len(reports) == len(storage) == 1, "Missing or duplicate receipt")
    report = reports[0]
    touch = row["view"] == "touch"
    viewport = dict(width=390, height=844) if touch else dict(width=1360, height=840)
    require(len(report["checks"]) == len(row["checks"]), "Wrong completion depth")
    for i, check in enumerate(report["checks"]):
        script = "registry_fixture" if i == len(LINES) - 1 else "upload_switch_pair"
        require(
            check["id"] == upload_switch.CHECKS[i]
            and check["check"] == f"scripts/frontend_acceptance/{script}.mjs:{LINES[i]}"
            and check["viewport"] == viewport
            and check["input"] == ("touch" if touch else "mouse"),
            "Unexpected assertion or viewport",
        )
    return dict(row, transport=report["transport"], storage=storage[0])


def validate_row(row, relay):
    t, disk = row["transport"], row["storage"]
    require(
        set(t) == TRACE_COUNTS | OPTIONAL | {"hasBuffer", "responseVerified"}
        and all(count(t[k]) for k in TRACE_COUNTS)
        and all(t[k] is None or count(t[k]) for k in OPTIONAL)
        and (t["hasBuffer"] is None or type(t["hasBuffer"]) is bool)
        and type(t["responseVerified"]) is bool
        and (t["hasBuffer"] is True) == (t["bufferBytes"] is not None)
        and set(disk) == FILE_COUNTS | {"originalBytes", "exact"}
        and all(count(disk[k]) for k in FILE_COUNTS)
        and (disk["originalBytes"] is None or count(disk["originalBytes"]))
        and type(disk["exact"]) is bool,
        "Unexpected or non-numeric transport fields",
    )
    require(
        row["engine"] in ("webkit", "chromium")
        and row["view"] in review.VIEWS
        and row["case"] is None
        and type(row["exit"]) is int
        and row["passed"] is (row["exit"] == 0)
        and row["assets"] is True
        and row["browser"] == review.ENGINES[row["engine"]]
        and re.fullmatch("[a-f0-9]{64}", row["log"])
        and row["checks"] == upload_switch.CHECKS[: len(row["checks"])],
        "Unexpected profile",
    )
    require(
        t["attempted"] == t["permitted"] == t["dispatched"] == t["files"] == 1
        and t["fileBytes"] == 20
        and (relay or t["relayedBytes"] is None),
        "Wrong request counts",
    )
    review.native_counts(lab.SUITE, None, row["native"], row["passed"])
    keys = {
        "transport",
        "storage",
        "passed",
        "exit",
        "assets",
        "checks",
        "engine",
        "view",
        "browser",
        "log",
        "case",
        "native",
    }
    if "INT.uploadSwitch.held" in row["checks"]:
        keys.add("uploadResponse")
        require(row["uploadResponse"] == dict(status=201, size=20, edge="browser"), "Wrong upload response")
    if row["passed"]:
        require(row["checks"] == upload_switch.CHECKS, "Missing browser guard")
    if "INT.uploadSwitch.noReplay" in row["checks"]:
        require(
            t["hasBuffer"] is not relay
            and t["bufferBytes"] == (None if relay else 20)
            and t["relayedBytes"] == (20 if relay else None)
            and t["responseVerified"]
            and t["status"] == 201
            and t["aborts"] == t["ends"] == 1
            and t["errors"] == t["timeouts"] == t["loads"] == 0
            and disk == dict(originalFiles=1, originalBytes=20, exact=True, secondFiles=0, stages=3),
            "Missing real receipt, abort or file verification",
        )
    if not row["passed"]:
        if "boundary" in row:
            keys.add("boundary")
            detail = row["boundary"]
            require(
                set(detail) == {"blocked", "errors"}
                and count(detail["blocked"])
                and set(detail["errors"]) <= PAGE_ERRORS
                and all(count(n) and n > 0 for n in detail["errors"].values())
                and row["next"] == "FE3.account.scope"
                and row["failure"] == "FE3.account.scope",
                "Unexpected boundary",
            )
        keys.update({"failure", "next", "kind", "line"})
        require(
            row["failure"] in (*upload_switch.CHECKS, "unverified")
            and row["kind"] in ("assertion", "timeout", "exception")
            and count(row["line"])
            and row["line"] <= 600
            and row["next"] == (upload_switch.CHECKS + ["native-verification"])[len(row["checks"])],
            "Unexpected failure",
        )
    require(set(row) == keys, "Unexpected fields")


def check_missing(rows):
    """Only the observed, repeatable absent-buffer path may be tested with the exact original File."""
    labels = {f"{g}-{e}-{v}" for g in "ABCD" for _, e, v in lab.selection(g, False)}
    require(labels == rows.keys(), "Missing control or observation")
    for key, row in rows.items():
        validate_row(row, False)
        require(key.endswith("-" + row["engine"] + "-" + row["view"]), "Wrong selection")
        if row["engine"] == "chromium":
            require(row["passed"], "Invalid Chromium control")
            continue
        t = row["transport"]
        require(
            row["exit"] == 1
            and row["checks"] == upload_switch.CHECKS[:1]
            and row["kind"] == "assertion"
            and row["line"] == 134
            and row["next"] == "INT.uploadSwitch.held"
            and not row["native"]
            and t["hasBuffer"] is False
            and t["bufferBytes"] is None
            and t["status"] == 422
            and not t["responseVerified"]
            and row["storage"]
            == dict(originalFiles=0, originalBytes=None, exact=False, secondFiles=0, stages=0),
            "No matching missing-body observation",
        )


def collect(matrix, folder, relay):
    require(
        digest(HERE / "upload_transport.py") == OBSERVER
        and digest(HERE / lab.TRACE) == TRACE
        and digest(HERE / lab.BRIDGE) == BRIDGE,
        "Review the changed diagnostic",
    )
    witnesses = {}
    for group in "ABCD":
        _, _, _, meta = lab.source(matrix, group, relay)
        directory = folder.absolute() / group
        require(directory.resolve() == directory and not directory.is_relative_to(ROOT), "Use private logs")
        rows = review.read_folder(directory, meta, lab.selection(group, relay))
        for row in rows:
            name = review.label(None, row["engine"], row["view"])
            result = evidence((directory / (name + ".log")).read_text(), row)
            validate_row(result, relay)
            witnesses[group + "-" + name] = result
    return witnesses


def require_missing_buffers(matrix, folder):
    rows = collect(matrix, folder, False)
    check_missing(rows)
    return rows


def sources():
    """Recompute the public binding independently of the private test machine."""
    pins, matrix = lab.reviewed("007")
    groups = {}
    for group in "ABCD":
        build = matrix["groups"][group]
        base = lab.PUBLIC / f"upload-switch-{group}.json"
        repeat = lab.PUBLIC / f"upload-switch-{group}-repeat.json"
        raw = read(base)
        repeated = read(repeat)
        first, later = raw.pop("profiles"), repeated.pop("profiles")
        files = review.projected(pins, lab.SUITE, group)
        require(
            raw == repeated
            and raw["batch"] == matrix["batch"]
            and raw["group"] == group
            and raw["run"] == build["run"]
            and raw["web"] == build["frontendSha256"]
            and raw["pins"] == pins
            and raw["suite"] == lab.SUITE
            and raw["service"] == (pins["main"] if group in "AB" else build["binarySha256"])
            and raw["fixtures"] == {k: sha256(v).hexdigest() for k, v in files.items()}
            and raw["tools"] == {k: digest(HERE / (k + ".py")) for k in (*review.SCRIPTS, lab.SUITE)},
            "Inconsistent original inputs",
        )
        for rows, engines in ((first, review.ENGINES), (later, ("webkit",))):
            require(
                [(r["engine"], r["view"]) for r in rows] == [(e, v) for e in engines for v in review.VIEWS]
                and all(
                    (not r["passed"] and r.get("next") == "INT.uploadSwitch.held" and r.get("line") == 133)
                    if r["engine"] == "webkit"
                    else r["passed"]
                    for r in rows
                ),
                "Review the prior transport results",
            )
        phases = {}
        for relay in (False, True):
            projected = lab.project(files, relay)
            phases["relay" if relay else "observed"] = {
                k: sha256(v).hexdigest() for k, v in projected.items()
            }
        groups[group] = dict(
            first=digest(base),
            repeat=digest(repeat),
            run=raw["run"],
            service=raw["service"],
            web=raw["web"],
            **phases,
        )
    require(
        digest(HERE / "upload_transport.py") == OBSERVER
        and digest(HERE / lab.TRACE) == TRACE
        and digest(HERE / lab.BRIDGE) == BRIDGE,
        "Changed observer",
    )
    return dict(number="007", pins=pins, batch=matrix["batch"], observer=OBSERVER, groups=groups)


def validate(data):
    require(set(data) == {"source", "observed", "relay"} and data["source"] == sources(), "Changed input")
    check_missing(data["observed"])
    extra = data["relay"]
    require(
        set(extra) == {k for k in data["observed"] if "-webkit-" in k},
        "Wrong diagnostic coverage",
    )
    for key, row in extra.items():
        require(
            key.endswith("-" + row["engine"] + "-" + row["view"])
            and row["log"] != data["observed"][key]["log"],
            "Misidentified relay",
        )
        validate_row(row, True)


def run(args):
    matrix = args.matrix.resolve(strict=True)
    observed = require_missing_buffers(matrix, args.original)
    relay = collect(matrix, args.relay, True)
    data = dict(source=sources(), observed=observed, relay=relay)
    validate(data)
    with args.output.open("x") as dest:
        print(json.dumps(data, sort_keys=True, indent=2), file=dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("relay", type=Path)
    p.add_argument("output", type=Path)
    run(p.parse_args())
