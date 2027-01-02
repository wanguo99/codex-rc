"""Recompute 014 mock assertions, historical-fixture controls and real upload destinations separately."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, git, require
from candidate_controls import bound
import check_014 as now
import check_014_callers as observed
import check_014_prior as old
from engineering import tap
from historical_collectors import check_collector
import scope_012_results as reference
from scripts.build.common import digest, read

BOOKS = {"upload-controls": ("mock", "prior", "callers"), "upload-destination": ("directory",)}
TOOLS = {
    "scope_012_results.py": "f6f2f13173416598aeb0dc3877dbf2db7bd0580f073dee1fc691d71e97001c39",
    "upload_destination_extra_results.py": "c9292b1b2c38dba0ae5f93bd9d78c1942b5c08a28de512db500868c9eb58afaf",
    "upload_destination_results.py": "4ad4a0e5a2b6fc82fe70289efea1a21d97b3bc15d79923a6cb5e12caa955712c",
    "engineering.py": "0ed407adbe1dfdb3d89868bd5a70950f96d4b5a495819df35a4f5088be9beb7a",
}
HISTORY = {
    "010": (
        "35ea64a05636a1116f4246e3a8f9a7f4bd0ef40caacce0f58aa2771920cf4b5a",
        "ba2062ed973915a022bb4a7913268cbf3fe115bf5f9af37ff5cfe76b348e9400",
    ),
    "011": (
        "2a1cb4d8afcf43d00898c3b2196b3833a4146af5ef06c267bf2e6157e114fe35",
        "a192fcca8ff8d9e5a1c4abce5d3f104ffd6063e28d809a9403052a1a66c46525",
    ),
}
REFERENCE = "430cb6a8396107628f64cd174bee3d9e8851c3a71ec10bc9a084390c2c3f468e"
FIELDS = ("label", "start", "finish", "exit", "log")
ORDER = [
    "INT-056: check H086 and H101 completion even with identical requests · pending " + task
    for task in ("neither", "directory", "receipt")
]
PUBLISHED = [
    f"W16-162/179 {action} · older control after {state} directory"
    for action in ("overflow", "confirmed", "picker")
    for state in ("changed", "stable")
]
SILENT = [
    "W16-162/179/186/191 verify each destination without a catalog event · " + event
    for event in now.CASES[:-1]
] + ["W16-160/162 refresh alone rejects an old picker without authorizing a file"]
COMMAND, DIRECTORY, WRITE = "readCommandControl", "readProjectDirectory", "uploadProjectFile"
STEPS = {
    "before": ([DIRECTORY], ["new"]),
    "between": ([DIRECTORY, WRITE, DIRECTORY], ["old", "new"]),
    "other thread": ([DIRECTORY], ["error"]),
    "cancel": ([DIRECTORY], ["aborted"]),
    "stable": ([DIRECTORY, WRITE, DIRECTORY, WRITE], ["old", "old"]),
    "refresh first": ([], []),
}


def history(book):
    if book == "upload-destination":
        path = now.lab.PUBLIC / "upload-destination.json"
        require(digest(path) == REFERENCE, "012 reference changed")
        data = read(path)
        reference.validate(book, data)
        return {
            "012": dict(
                source=REFERENCE,
                batch=data["source"]["freeze"]["batch"],
                results={
                    key: {k: r["result"] for k, r in v["results"].items()}
                    for key, v in data["lanes"]["directory"].items()
                },
            )
        }
    output = {}
    for number, hashes in HISTORY.items():
        paths = [
            ROOT / "docs/acceptance" / number / f"upload-{name}.json" for name in ("controls", "callers")
        ]
        require(tuple(map(digest, paths)) == hashes, "Unknown historical observation")
        control, callers = map(read, paths)
        first = control["initial010"]
        rows = [r for r in control["runs"] if r["test"] == str(now.PATH / now.SUITE)]
        require(
            control["group"] == "B"
            and control["scope"] == "mock"
            and callers["scope"] == "chromium-mock"
            and not control["runtime"]
            and not callers["runtime"]
            and control["commit"] == callers["commit"]
            and callers["fixture"] == old.OLD
            and git(ROOT, "show", f"{control['commit']}:rust-{now.PATH}/{now.SUITE}") == old.original()
            and first["tests"]["failedTests"] == [319]
            and first["case"] == "before"
            and first["observed"] == ["GET", "GET"]
            and first["expected"] == ["GET"]
            and [(r["engine"], r["attempt"]) for r in rows]
            == [(e, n) for e in now.lab.ENGINES for n in (1, 2, 3)]
            and all(r["source"] == old.OLD and r["counts"]["tests"] == 10 for r in rows),
            "Not the original mock receiver",
        )
        failed = {
            f"{r['engine']}-{r['attempt']}": [now.CASES[i - 7] for i in r["counts"]["failedTests"]]
            for r in rows
            if r["exit"]
        }
        scoped = [
            dict(mode=mode, attempt=r["attempt"], case=q["case"], methods=q["callers"], passed=q["passed"])
            for mode in ("stack", "asyncRepeat")
            for r in callers["modes"][mode]["replays"]
            for q in r["observations"]
            if not q["passed"] or q["callers"] == [COMMAND]
        ]
        output[number] = dict(
            controls=hashes[0],
            callers=hashes[1],
            batch=control["batch"],
            commit=control["commit"],
            passed=sum(r["counts"]["pass"] for r in rows),
            total=90,
            failed=failed,
            callerExamples=scoped,
        )
        if number == "010":
            output[number]["initial010"] = first
    return output


def profiles(lane):
    return {old.LANE: old, observed.LANE: observed}.get(lane, now).profiles(lane)


def titles(label):
    if label == "B-node-order":
        return ORDER
    if label.endswith("-trace"):
        return SILENT
    if label in profiles(old.LANE) + profiles(observed.LANE):
        return SILENT[:4]
    require(label in now.profiles("mock"), "No mock case")
    return PUBLISHED + SILENT


def validate_trace(engine, event, row):
    steps, dirs = STEPS[event]
    methods = row["methods"]
    counting = methods.count(COMMAND)
    n = steps.count(WRITE)
    require(
        set(row)
        == {
            "event",
            "methods",
            "wire",
            "order",
            "directories",
            "receipts",
            "sent",
            "missingWireBody",
            "refresh",
        }
        and row["event"] == event
        and methods[:1] == [COMMAND]
        and [m for m in methods if m != COMMAND] == steps
        and row["wire"] == ["POST" if m == WRITE else "GET" for m in methods]
        and len(row["refresh"]) == counting
        and set(row["refresh"]) <= {"old", "new", "other"}
        and row["refresh"][0] == ("new" if event == "refresh first" else "old")
        and row["directories"] == dirs
        and row["receipts"] == [9] * n
        and row["order"] == [[i * 2 + 1, i * 2 + 2] for i in range(len(steps))]
        and all(type(k) is int for pair in row["order"] for k in pair)
        and type(row["sent"]) is int
        and row["sent"] == n
        and type(row["missingWireBody"]) is int
        and 0 <= row["missingWireBody"] <= (n if engine == "webkit" else 0),
        "Invalid caller, completion, wire or File observation",
    )


def mismatch(lane, text, i):
    detail = text.split(f"\nnot ok {i} - ", 1)[1].split("\n  ...", 1)[0]
    name = old.NAME if lane == old.LANE else observed.NAME
    offset = 212 if lane == old.LANE else 214
    if (
        i == 3
        and f"{name}:{offset - 7}:53" in detail
        and all(k in detail for k in ("TimeoutError", "Timeout 7000ms exceeded", "waitFor", "会话连接已变化"))
    ):
        return dict(index=i, kind="thread-notice-timeout", originalLine=205, timeoutMs=7000)
    block = re.search(r"  expected:\n(.*?)  actual:\n(.*?)  operator: 'deepStrictEqual'", detail, re.S)
    if not block or "code: 'ERR_ASSERTION'" not in detail or f"{name}:{offset}:16" not in detail:
        return dict(index=i, kind="other")

    def wire(values):
        out = []
        for index, line in enumerate(values.splitlines()):
            hit = re.fullmatch(rf"    {index}: '(GET|POST offer\.txt)'", line)
            require(hit, "Unknown historical request")
            out.append("GET" if hit[1] == "GET" else "POST")
        return out

    return dict(index=i, kind="sequence", expected=wire(block[1]), actual=wire(block[2]))


def validate_prior(label, row):
    differences = row["differences"]
    require([r["index"] for r in differences] == row["failed"], "Incomplete prior failure detail")
    for r in differences:
        if r["kind"] == "thread-notice-timeout":
            require(
                r == dict(index=3, kind="thread-notice-timeout", originalLine=205, timeoutMs=7000),
                "Wrong historical timeout",
            )
            continue
        if r["kind"] == "other":
            require(set(r) == {"index", "kind"}, "Unexpected failure text")
            continue
        require(
            r["kind"] == "sequence"
            and set(r) == {"index", "kind", "expected", "actual"}
            and r["expected"] == (["GET", "POST", "GET"] if r["index"] == 2 else ["GET"])
            and r["expected"] != r["actual"]
            and set(r["actual"]) <= {"GET", "POST"},
            "Unverified historical order",
        )
    traces = row["trace"]
    if label in profiles(old.LANE):
        require(not traces, "Unmodified historical tests have no caller observations")
        return
    require([t["event"] for t in traces] == list(now.CASES[:4]), "Wrong caller sequence")
    for i, data in enumerate(traces, 1):
        require(
            set(data) == {"event", "methods", "wire"}
            and set(data["methods"]) <= {COMMAND, DIRECTORY, WRITE}
            and data["wire"] == ["POST" if m == WRITE else "GET" for m in data["methods"]],
            "Unexpected historical caller",
        )
        if i not in row["failed"]:
            require(data["wire"] == (["GET", "POST", "GET"] if i == 2 else ["GET"]), "Wrong pass")
        else:
            detail = next(r for r in differences if r["index"] == i)
            require(detail.get("actual", data["wire"]) == data["wire"], "Different observed requests")


def validate_mock(label, row):
    expected = titles(label)
    n = len(expected)
    failures = row["failed"]
    require(
        set(row) == {*FIELDS, "tests", "passed", "failed", "result", "trace", "differences"}
        and row["exit"] in (0, 1)
        and bool(row["exit"]) == bool(failures)
        and row["result"] == ("failed" if failures else "passed")
        and failures == sorted(set(failures))
        and all(type(k) is int and 1 <= k <= n for k in failures)
        and row["tests"] == n
        and row["passed"] == n - len(failures),
        "Incomplete mock suite",
    )
    if label in profiles(old.LANE) + profiles(observed.LANE):
        return validate_prior(label, row)
    require(not row["differences"], "Mixed fixture")
    traces = row["trace"]
    successful = (
        [case for i, case in enumerate(now.CASES, 1) if i not in failures] if label.endswith("-trace") else []
    )
    require([r["event"] for r in traces] == successful, "Missing or unexpected trace")
    for event, item in zip(successful, traces, strict=True):
        validate_trace(label.split("-")[1], event, item)


def mock(lane, label, code, text, _served):
    require(label in profiles(lane), "Wrong mock fixture or label")
    counts = tap(text, failed=bool(code))
    expected = titles(label)
    selection = re.findall(r"^(?:not )?ok (\d+) - (.+)$", text, re.M)
    require(
        counts["tests"] == counts["fail"] + counts["pass"] == len(expected)
        and selection == [(str(i), title) for i, title in enumerate(expected, 1)]
        and re.findall(r"^1\.\.(\d+)$", text, re.M) == [str(len(expected))],
        "Unexpected TAP order, skips or selectors",
    )
    return dict(
        result="failed" if code else "passed",
        tests=counts["tests"],
        passed=counts["pass"],
        failed=counts.get("failedTests", []),
        differences=[mismatch(lane, text, i) for i in counts.get("failedTests", [])]
        if lane in (old.LANE, observed.LANE)
        else [],
        trace=[json.loads(s[11:]) for s in text.splitlines() if s.startswith("# CHECK014 ")],
    )


def failures(lane, results):
    if lane == "directory":
        return reference.failures(lane, results)
    return [key for key in profiles(lane) if results[key]["exit"]]


def readout(root, lane, meta, labels, retry=False):
    path = root / (lane + ("-retry" if retry else ""))
    if lane == old.LANE:
        meta = meta | old.fingerprints()
    if lane == observed.LANE:
        meta = meta | observed.fingerprints()
    return bound(reference.readout, pair=mock)(path, lane, meta, labels, retry)


def tools():
    require(
        all((now.HERE / f).resolve() == now.HERE / f and digest(now.HERE / f) == v for f, v in TOOLS.items()),
        "Changed collector",
    )
    return TOOLS | {Path(__file__).name: digest(Path(__file__))}


def validate_source(source):
    pins, pub = now.public()
    frozen = read(now.PUBLIC / "freeze.json")
    groups = {}
    served = source["groups"]["B"]["served"]
    require(
        served
        == dict(
            publicFiles=115,
            compressedFiles={"br": 83, "gzip": 83},
            manifestSha256="7f6c51ea4e6e9f0ff7bb08749f304e1b205e68c9d6c265fc56a45bab7b7dc811",
            compressedSha256="16e2753e006895c4ce352a2ae5e25019c0b7a5ce2e8c0b0c994dda80f56dd50c",
        ),
        "Unverified Web assets",
    )
    for group in "BD":
        proof = pub["groups"][group]
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Incomplete Web",
        )
        groups[group] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
            service=pins["main"] if group == "B" else proof["binarySha256"],
        )
    require(
        frozen == {k: pub[k] for k in ("batch", "versions", "snapshot")}
        and source
        == dict(
            number="014", matrix=now.MATRIX, pins=pins, freeze=frozen, groups=groups, **now.fingerprints()
        ),
        "Not the 014 Web and services",
    )


def validate_row(lane, key, row, previous):
    start, finish = (datetime.fromisoformat(row[k]) for k in ("start", "finish"))
    require(
        row["label"] == key
        and start.tzinfo == finish.tzinfo == timezone.utc
        and start < finish
        and (previous is None or previous < start)
        and type(row["exit"]) is int
        and -127 <= row["exit"] <= 255
        and re.fullmatch("[a-f0-9]{64}", row["log"]),
        "Mixed attempt",
    )
    if lane == "directory":
        require(
            (
                set(row) <= {*FIELDS, "checks", "result", "host", "partial", "reason", "line"}
                and ("line" not in row or type(row["line"]) is int and 0 < row["line"] <= 500)
            )
            if row["exit"]
            else set(row) == {*FIELDS, "browser", "checks", "result", "host", "page"},
            "Unexpected service data",
        )
        reference.validate_destination(key, row)
    else:
        validate_mock(key, row)
    return finish


def validate_attempts(lane, attempts):
    labels = profiles(lane)
    last = None
    for phase in ("first", "retry"):
        if not labels:
            break
        require(phase in attempts, "Missing first or required retest")
        attempt = attempts[phase]
        rows = attempt["results"]
        require(
            set(attempt) == {"results", "counts", "ledger"}
            and set(rows) == set(labels)
            and attempt["counts"] == dict(Counter(v["result"] for v in rows.values())),
            "Extra or missing row",
        )
        ledger = sha256()
        for key in labels:
            row = rows[key]
            last = validate_row(lane, key, row, last)
            item = {k: row[k] for k in FIELDS}
            ledger.update((json.dumps(item, sort_keys=True) + "\n").encode())
        require(ledger.hexdigest() == attempt["ledger"], "Order, exit or log changed")
        if phase == "first":
            labels = failures(lane, rows)
    require(set(attempts) == ({"first", "retry"} if labels else {"first"}), "Wrong retest selection")


def summary(lane, rows):
    if lane == "directory":
        return dict(Counter(row["result"] for row in rows.values()))
    totals = {}
    for key, row in rows.items():
        group = "node" if key == "B-node-order" else "trace" if key.endswith("-trace") else key.split("-")[1]
        counts = totals.setdefault(group, {"tests": 0, "passed": 0})
        counts["tests"] += row["tests"]
        counts["passed"] += row["passed"]
    return totals


def validate(book, data):
    validate_source(data["source"])
    mock = book == "upload-controls"
    require(
        set(data) == {"source", "collector", "history", "lanes", "runtime", "prior", "caller"}
        and data["caller"] == (observed.fingerprints()["caller"] if mock else None)
        and data["runtime"] is (not mock)
        and data["history"] == history(book)
        and set(data["lanes"]) == set(BOOKS[book])
        and data["prior"] == (old.fingerprints()["prior"] if mock else None),
        "Wrong scope or comparison",
    )
    check_collector(data["collector"], tools())
    for lane, attempts in data["lanes"].items():
        validate_attempts(lane, attempts)


def collect(book, matrix, root):
    _, meta = now.binding(matrix)
    mock = book == "upload-controls"
    data = dict(
        source=meta,
        collector=tools(),
        history=history(book),
        lanes={},
        runtime=not mock,
        prior=old.fingerprints()["prior"] if mock else None,
        caller=observed.fingerprints()["caller"] if mock else None,
    )
    for lane in BOOKS[book]:
        first = readout(root, lane, meta, profiles(lane))
        attempts = dict(first=first)
        labels = failures(lane, first["results"])
        if labels:
            attempts["retry"] = readout(root, lane, meta, labels, True)
        data["lanes"][lane] = attempts
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("book", choices=tuple(BOOKS))
    p.add_argument("--matrix", type=Path)
    p.add_argument("--root", type=Path)
    p.add_argument("--publish", action="store_true")
    p.add_argument("--retry", choices=(*now.LANES, old.LANE, observed.LANE))
    a = p.parse_args()
    path = now.PUBLIC / (a.book + ".json")
    require(
        bool(a.matrix) == bool(a.root) and (a.matrix or not (a.publish or a.retry)), "Private inputs required"
    )
    if a.retry:
        require(a.retry in BOOKS[a.book] and not a.publish, "Unrelated replay")
        _, meta = now.binding(a.matrix.absolute())
        first = readout(a.root.absolute(), a.retry, meta, profiles(a.retry))
        print("\n".join(failures(a.retry, first["results"])))
        return
    data = collect(a.book, a.matrix.absolute(), a.root.absolute()) if a.root else read(path)
    validate(a.book, data)
    if a.publish:
        with path.open("x") as stream:
            print(json.dumps(data, sort_keys=True, indent=2), file=stream)
    require(data == read(path), "Different public evidence")
    for lane, attempts in data["lanes"].items():
        for name, attempt in attempts.items():
            print(lane, name, summary(lane, attempt["results"]))


if __name__ == "__main__":
    main()
