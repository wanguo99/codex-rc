"""Rebuild one bounded W21-007 / W23-014 audit without opening any new target."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from batch import ROOT, require
from paired import ENGINES, summarize
from receipt_guard_detail import sources as details
from receipt_guard_probe import DENIED, MILESTONES, REJECTED, SWITCHED
from receipt_guard_run import CASES, PINNED, VIEWS, sources
from rollup import tls_files, verify
from scripts.build.common import digest

OLD = "terminal_binding_pair-simulation-fe9_binding-config-python-firefox"
OLD_LINES = (2258, 2699)
COMMON = ("W21-129", "W21-130", "W17-077", "W21-007", "FE3.account.scope")
BINDING = ("W23-014", "FE3.account.scope")
AFTER = {
    "distinct",
    "betaVisible",
    "alphaVisible",
    "oldMessageInDOM",
    "oldMessageVisible",
    "anyComposerError",
    "deniedVisible",
    "rejectionVisible",
    "empty",
    "oldDraft",
    "oldText",
    "roundsVerified",
}
CONTROL = {"hiddenMarker", "errorVisible", "bubbleInDOM", "bubbleVisible", "unknownInDOM"}
REJECTION = {"failureVisible", "bubbleInDOM", "bubbleVisible", "unknownInDOM", "draft"}


def original(folders):
    """Only the two approved historical reports, with no text taken from their logs."""
    path = ROOT / "docs/acceptance/001/archive-B/jobs.jsonl"
    require(
        digest(path) == "83224cd23c6e6377dbc9a8eb69a5eeb0fd847b226ae0a8604667ec6c43e7c794", "Archive changed"
    )
    items = path.read_text().splitlines()
    result = []
    for line, run, folder in zip(OLD_LINES, (1, 5), folders, strict=True):
        ref = json.loads(items[line - 1])
        p = folder.resolve(strict=True)
        raw, log = (p / (OLD + ext) for ext in (".jsonl", ".log"))
        require(
            ref["run"] == run
            and ref["job"] == OLD
            and ref["failure"] == "no-report"
            and raw.resolve() == raw
            and log.resolve() == log
            and not raw.read_bytes()
            and digest(raw) == ref["rawSha256"]
            and digest(log) == ref["logSha256"],
            "Wrong historical report",
        )
        trace = log.read_bytes()
        require(
            b'/runtime_pair.py", line 102, in probe' in trace
            and b"AssertionError: python browser produced no runtime report" in trace,
            "Different empty-report path",
        )
        result.append(dict(line=line, run=run, log=digest(log), bytes=0, runtimeLine=102))
    return result


def flags(data, fields):
    require(
        isinstance(data, dict) and data.keys() == set(fields) and all(type(v) is bool for v in data.values()),
        "Wrong diagnostic fields",
    )


def terms(row, keys, enabled=True):
    """Fail closed on a missing check, including gaps before a short circuit."""
    remaining = enabled
    seen = set()
    for key in keys:
        if remaining:
            require(key in row, "Missing predicate before short circuit")
            seen.add(key)
            remaining = row[key]
    flags(row, seen)
    return remaining


def receipt(data, detailed):
    fields = {"denied", "rejected", "switched", "cleared", "refused", "original", "after"}
    if detailed:
        fields.update(("control", "rejection"))
        flags(data["control"], CONTROL)
        flags(data["rejection"], REJECTION)
    require(data.keys() == fields, "Unreviewed guard output")
    cleared = terms(data["denied"], [*DENIED, "unmarked"])
    refused = terms(data["rejected"], REJECTED)
    joint = terms(data["switched"], SWITCHED, cleared and refused)
    require(
        data["cleared"] is cleared and data["refused"] is refused and data["original"] is joint,
        "Different guard expression",
    )
    flags(data["after"], AFTER)
    return joint


def terminal(data, detailed):
    steps = data["steps"]
    require(
        data.get("config") is True and steps == [name for name, _ in MILESTONES][: len(steps)],
        "Binding is not the approved configuration-only case",
    )
    extra = set(data) - {"steps", "config"}
    permitted = {"automatic", "detached"} if detailed else {"menuVisible", "closeVisible"}
    require(extra <= permitted, "Unreviewed menu output")
    flags({k: data[k] for k in extra}, extra)
    if detailed and "dismissed" in steps:
        require(extra == permitted and data["detached"], "Original menu may still be attached")


def split(content):
    """The FE Python wrapper writes a JSON line before raising. Never copy its traceback."""
    raw = None
    counters = {}
    for line in content.splitlines():
        if not line.startswith(b"{"):
            continue
        data = json.loads(line)
        if "engine" in data:
            require(raw is None, "Multiple browser reports")
            raw = line
            continue
        require(
            len(data) == 1
            and set(data) <= {"emptyExit", "nativeCounts", "serviceVerified"}
            and not counters.keys() & data.keys(),
            "Unexpected fixture footer",
        )
        counters.update(data)
    return raw, counters


def observed(row, info, data, counters, mode):
    case = row["case"]
    if mode == "original":
        require(not counters and "guard" not in data and "binding" not in data, "Altered control")
        return
    if "emptyExit" in counters:
        require(not data and not row["passed"] and type(counters["emptyExit"]) is int, "Unexpected exit")
        row["emptyExit"] = counters.pop("emptyExit")
    if counters:
        expected = [1, 0] if case == "guard" else [2, 2, 0, 1]
        values = counters.get("nativeCounts")
        verified = counters.get("serviceVerified")
        require(
            type(verified) is bool
            and isinstance(values, list)
            and len(values) == len(expected)
            and all(type(n) is int and n >= 0 for n in values)
            and (not verified or values == expected),
            "Invalid synthetic counter receipt",
        )
        row.update(counters)
    if row["passed"]:
        require(row.get("serviceVerified") is True and case in data, "Missing postcondition")
    if case in data:
        require(row["assets"] and info.get("checks") == row["checks"], "Unbound observation")
        fields = data[case]
        if case == "guard":
            joint = receipt(fields, mode == "details")
            require(
                (joint or (not row["passed"] and row["failure"] == "W21-007"))
                and row["checks"][:3] == list(COMMON[:3]),
                "Changed W21-007 failure",
            )
            if row["passed"]:
                require(joint, "Failed legacy check reported as passed")
        else:
            terminal(fields, mode == "details")
            if row["passed"]:
                require(len(fields["steps"]) == len(MILESTONES), "Missing simulated reopen")
        row[case] = fields


def audit_row(folder, item, group, mode, build, web, batch):
    case, engine, view = key = tuple(item[k] for k in ("case", "engine", "view"))
    require(
        case in CASES and engine in ENGINES and view in VIEWS and type(item.get("exit")) is int,
        "Unknown trial",
    )
    path = folder / ("-".join(key) + ".log")
    require(path.resolve() == path, "Unexpected trial path")
    content = path.read_bytes()
    require(sha256(content).hexdigest() == item["log"], "Private receipt changed")
    raw, counters = split(content)
    data = json.loads(raw) if raw else {}
    obs = summarize(data, item["exit"], engine, group, case, build["frontendFiles"], view)
    row = dict(group=group, case=case, engine=engine, view=view, batch=batch, run=build["run"], **obs)
    safe = verify(row, raw or b"", web, batch, build)
    expected = COMMON if case == "guard" else BINDING
    require(
        (not data or safe["assets"])
        and safe["checks"] == list(expected[: len(safe["checks"])])
        and (not safe["passed"] or safe["checks"] == list(expected)),
        "Incorrect TLS, check order or completion",
    )
    for check in data.get("checks", []):
        width, height, action = (390, 844, "touch") if view == "touch" else (1360, 840, "mouse")
        require(
            check["viewport"] == dict(width=width, height=height) and check["input"] == action,
            "Wrong input device",
        )
    if "failure" in safe:
        require(safe["failure"] in {*expected, "start", "login", "unverified"}, "Unexpected failure name")
    observed(safe, obs, data, counters, mode)
    return dict(mode=mode, log=item["log"], **safe)


def inputs(number):
    base = list(product(CASES, ["firefox"], ["desktop"]))
    both = [("observed", "B", base), ("details", "B", base)]
    if number == "010":
        return both
    return [
        ("original", "B", base),
        both[0],
        ("observed", "A", base),
        both[1],
        ("details", "A", base),
        ("details", "B", list(product(["guard"], ["chromium", "webkit"], VIEWS))),
        ("details", "B", [("guard", "firefox", "touch")]),
    ]


def audit(number, matrix, folders, archive):
    require(number in PINNED, "This receipt only covers 001 and 010")
    require(bool(archive) == (number == "001"), "Historical evidence belongs only to 001")
    report = dict(
        number=number,
        matrix=PINNED[number],
        tool=digest(Path(__file__)),
        profiles={},
        attempts=[],
    )
    if archive:
        report["archive"] = original(archive)
    builds = {}
    for folder, (mode, group, sequence) in zip(folders, inputs(number), strict=True):
        stage = folder.resolve(strict=True)
        profile = f"{mode}-{group}"
        if profile not in builds:
            source = details if mode == "details" else sources
            _, target, proof, binding, _ = source(number, group, matrix, mode != "original")
            builds[profile] = proof, tls_files(target / "frontend/dist")
            report["profiles"][profile] = binding
        binding = report["profiles"][profile]
        proof, web = builds[profile]
        expected = [list(item) for item in sequence]
        require(
            json.loads((stage / "inputs.json").read_bytes()) == dict(binding=binding, selected=expected),
            "Wrong group, fixture fingerprint or sequence",
        )
        lines = (stage / "attempts.jsonl").read_text().splitlines()
        for line, key in zip(lines, expected, strict=True):
            item = json.loads(line)
            require(
                [item[k] for k in ("case", "engine", "view")] == key,
                "Missing or repeated input",
            )
            row = audit_row(stage, item, group, mode, proof, web, binding["batch"])
            report["attempts"].append(row)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", choices=PINNED)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--archive", nargs=2, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = audit(args.number, args.matrix.resolve(strict=True), args.folders, args.archive)
    body = json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        require(args.out.read_text() == body, "Published receipt changed")
    else:
        with args.out.open("x", encoding="utf8") as out:
            out.write(body)
    for index, row in enumerate(result["attempts"], 1):
        print(index, row["mode"], row["group"], row["case"], row["engine"], row["view"], row["exit"])


if __name__ == "__main__":
    main()
