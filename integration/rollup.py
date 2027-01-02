"""Recheck private browser reports against the selected, attested matrix. Export only safe fields."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from batch import read_pins
from evidence import checked_group, context
from paired import CASES, ENGINES, summarize
from scripts.build.common import require

PAGE_ERRORS = {"resize", "load", "other", "TypeError", "AbortError", "ReferenceError", "SyntaxError"}
BLANK_FIELDS = {
    "installed",
    "pagehide",
    "scriptError",
    "resourceError",
    "unhandledRejection",
    "pagePendingAccess",
    "pageOther",
    "consolePendingAccess",
    "consoleCancelled",
    "console503",
    "consoleOther",
    "requestCancelled",
    "requestFailed",
    "duringReloadPendingAccess",
}


def blank_events(counts):
    require(
        isinstance(counts, dict)
        and counts.keys() == BLANK_FIELDS
        and all(type(v) is int and v >= 0 for v in counts.values()),
        "Unexpected blank page diagnostics",
    )
    return dict(sorted(counts.items()))


def boundary(data):
    """Expose fixed categories only. Discard error objects, messages, URLs, and request details."""
    counts = data["errors"], data["blocked"]
    labels = data["categories"]
    require(
        all(type(n) is int and n >= 0 for n in counts)
        and isinstance(labels, list)
        and len(labels) == counts[0]
        and set(labels) <= PAGE_ERRORS,
        "Unexpected browser boundary report",
    )
    return {"blocked": counts[1], "errors": dict(sorted(Counter(labels).items()))}


def tls_files(dist):
    """Recompute FE's runtime_pair raw-file and content-encoding digests from Devtool output."""
    raw, encoded = sha256(), sha256()
    count, copies = 0, {"br": 0, "gzip": 0}
    for file in sorted(dist.rglob("*")):
        if not file.is_file() or file.suffix in {".br", ".gz"}:
            continue
        name = file.relative_to(dist).as_posix()
        if name not in {"index.html", "sw.js", "manifest.webmanifest"} and not name.startswith(
            ("assets/", "icons/")
        ):
            continue
        raw.update(name.encode() + b"\0" + sha256(file.read_bytes()).digest())
        count += 1
        for coding, suffix in (("br", ".br"), ("gzip", ".gz")):
            variant = file.with_name(file.name + suffix)
            if variant.is_file():
                encoded.update((name + suffix).encode() + b"\0" + sha256(variant.read_bytes()).digest())
                copies[coding] += 1
    require(count > 1 and (dist / "index.html").is_file(), "No public Web")
    return dict(
        publicFiles=count,
        compressedFiles=copies,
        manifestSha256=raw.hexdigest(),
        compressedSha256=encoded.hexdigest(),
    )


def identity(row):
    return tuple(row[key] for key in ("group", "case", "engine", "view"))


def verify(row, raw, expected, batch, proof):
    group, case, engine, view = identity(row)
    require(row["batch"] == batch and row["run"] == proof["run"], "Mixed build or batch")
    require(type(row["exit"]) is int and type(row["passed"]) is bool, "Invalid exit or verdict")
    try:
        report = json.loads(raw)
    except json.JSONDecodeError:
        report = {}
    summary = summarize(report, row["exit"], engine, group, case, proof["frontendFiles"], view)
    require({k: row.get(k) for k in summary} == summary, "Changed observation")
    require(
        row.keys() == summary.keys() | {"group", "case", "engine", "view", "batch", "run"}, "Extra fields"
    )
    if row["assets"]:
        require(all(report.get(k) == v for k, v in expected.items()), "Wrong TLS bytes")
    if row["passed"]:
        require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,4}", row.get("browser", "")), "Missing browser")
    if case in ("clients", "events") and row["passed"]:
        actual = {(x["viewport"]["width"], x["viewport"]["height"], x["input"]) for x in report["checks"]}
        views = {(1360, 840, "mouse")}
        if view == "touch":
            views.add((390, 844, "touch"))
        require(views == actual, "Wrong device evidence")
    clean = dict(row)
    if case.startswith("blank-") and (row["passed"] or report.get("events")):
        clean["events"] = blank_events(report.get("events"))
    if "boundary" in report:
        require(not row["passed"], "Unexpected successful page with captured error")
        clean["boundary"] = boundary(report["boundary"])
    if not row["passed"]:
        reason = report.get("kind")
        clean["reason"] = reason if reason in ("assertion", "timeout") else "fixture-or-report"
        if row["failure"].endswith(".gap") and row["exit"] == 0 and row["assets"]:
            clean["reason"] = "gap-reproduced"
        if type(report.get("line")) is int:
            clean["line"] = report["line"]
    return clean


def collect(folders, scope, batch, builds):
    rows = {}
    for folder in folders:
        for line in (folder / "results.jsonl").read_text().splitlines():
            row = json.loads(line)
            key = identity(row)
            require(key in scope, "Unexpected case")
            require(key not in rows, "Repeated result, preserve separate attempts")
            raw = (folder / "private" / ("-".join(key) + ".out")).read_bytes()
            proof, expected = builds[key[0]]
            rows[key] = verify(row, raw, expected, batch, proof)
    require(rows.keys() == scope, "Incomplete evidence")
    return [rows[key] for key in sorted(rows)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("folders", type=Path, nargs="+")
    p.add_argument("--groups", nargs="+", choices=list("ABCD"), default=list("ABCD"))
    p.add_argument("--cases", nargs="+", choices=list(CASES), default=["clients"])
    p.add_argument("--engines", nargs="+", choices=ENGINES, default=ENGINES)
    p.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop", "touch"])
    a = p.parse_args()
    root = a.matrix.absolute()
    src = context(root, read_pins(a.pins))
    builds = {}
    for group in a.groups:
        target, proof = checked_group(root, src, group)
        builds[group] = proof, tls_files(target / "frontend/dist")
    scope = set(product(a.groups, {"clients", *a.cases}, a.engines, a.views))
    rows = collect(a.folders, scope, src[0]["batch"], builds)
    with a.output.open("x") as f:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=f)
    print(
        "Complete observations",
        len(rows),
        "Passed by group",
        Counter(r["group"] for r in rows if r["passed"]),
    )


if __name__ == "__main__":
    main()
