"""Reconcile 001 update-browser receipts and the manually reviewed W-level assertion index offline."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, ROOT, git, read_pins, require
from coverage_index import BOOK, index, jsonlines
from verify_matrix import checked, expect

ACCEPTANCE = ROOT / "docs/acceptance/001"
PUBLIC = ROOT / "docs/comparison/001/versions"
FEATURES = {f"F24-{n:03d}" for n in (*range(4, 17), *range(18, 22))}
CASES = {
    "flows": "policy conflict consent preview loss replaced rollback interrupted".split(),
    "polling": "cadence manual access network restart planned expired revoked".split(),
    "binding": "visibility portable github local github-race local-race".split(),
}
SUITE = {case: suite for suite, names in CASES.items() for case in names}
SERVICES = ("Rust", "Python")
# Bytes of the complete ordered PASS sequence, including final LF. Both dist variants
# yielded the same metrics. No other text from a private log is eligible for export.
PASS_SHA = {
    "flows": "2be2a9be9e2931db25b0f569995873f6bfec2558039bc23454954ffec88733e6",
    "polling": "fae9dae185373872ed4ca642e267091a0a289618bfe03fe1506e3e978fa73767",
    "binding": "fa53079e7ad7424439caace55e1a12009752094c04b591efe82bd0e07cc993fc",
}
RECEIPTS_SHA = "5d1fbc5e2790a67c3a1c970f3b5cd810b30a1ddb9c0a874df52b863d2eb5e4b5"


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def sources(pins):
    files = {}
    for suite in CASES:
        for name in (f"rust_update_{suite}.mjs", f"test_rust_update_{suite}.py"):
            path = f"scripts/{name}"
            data = git(ROOT, "show", f"{pins[BE]}:{path}")
            files[name] = {"sha256": sha256(data).hexdigest(), "lines": len(data.splitlines())}
    return files


def inventory(commit):
    def read_rows(path):
        return index(jsonlines(commit, f"{BOOK}/{path}.jsonl"), path)

    require(FEATURES <= read_rows("features/F24").keys(), "Missing F24 features")
    links = read_rows("mappings/interaction-feature")
    selected = {w: FEATURES.intersection(row["features"]) for w, row in links.items()}
    domains = {key[:3] for key, owners in selected.items() if owners}
    rows = {}
    for domain in sorted(domains):
        for w, row in read_rows(f"interactions/{domain}").items():
            if selected[w] and "life" not in row:
                require(len(selected[w]) == 1, "Review overlapping feature assignments")
                rows[w] = (row["name"], next(iter(selected[w])))
    require(len(rows) == 120 and {f for _, f in rows.values()} == FEATURES, "Review W scope")
    return rows


def review(path, expected, files):
    by_feature = defaultdict(Counter)
    used, ids = set(), []
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        require(next(rows) == "W 名称 本次F 证据层级 场景及行号 本批所见 本批未验".split(), "Bad columns")
        for w, title, f, level, refs, observed, gap in rows:
            require(expected.get(w) == (title, f), f"Wrong title or owner for {w}")
            require(level in ("主路径", "局部", "缺口") and observed and gap, f"Incomplete review for {w}")
            ids.append(w)
            by_feature[f][level] += 1
            for item in refs.split("|"):
                case, spans = item.split(":")
                require(case in SUITE, f"Unknown scenario for {w}")
                used.add(case)
                suite = SUITE[case]
                for span in spans.split(","):
                    match = re.fullmatch(r"(p?)([1-9]\d*)(?:-([1-9]\d*))?", span)
                    require(match, f"Bad citation on {w}")
                    host, first, last = match.groups()
                    name = f"test_rust_update_{suite}.py" if host else f"rust_update_{suite}.mjs"
                    require(int(first) <= int(last or first) <= files[name]["lines"], f"Bad line on {w}")
    require(ids == sorted(expected), "Missing, unordered or duplicate W")
    require(used == SUITE.keys(), "Unused browser scenario")
    return {"interactions": sum(by_feature.values(), Counter()), "features": dict(by_feature)}


def parse_pass(suite, raw):
    # Called only after the entire PASS block is matched to its frozen fingerprint.
    _, service, case, rest = raw.decode("ascii").split(" ", 3)
    if suite == "flows":
        tag, endpoint, counters = rest.split(" ", 2)
        require(endpoint == "H006/H007", "Unexpected operation tag")
        metrics = {k: int(v) for k, v in (entry.split("=") for entry in counters.split())}
    else:
        tag, payload = ("", rest) if suite == "binding" else rest.split(" ", 1)
        metrics = json.loads(payload)
    return service, case, tag, metrics


def parse_log(suite, raw, group):
    web, binary = group["frontendSha256"], group["binarySha256"]
    lines = raw.splitlines()
    markers = [
        (n, line)
        for n, line in enumerate(lines, 1)
        if line.startswith((b"Rust dist.", b"Python dist.", b"PASS", b"FAIL"))
    ]
    block = b"".join(line + b"\n" for _, line in markers if line.startswith(b"PASS"))
    require(sha256(block).hexdigest() == PASS_SHA[suite], f"Unexpected PASS labels or metrics in {suite}")
    width = len(CASES[suite]) + 1
    require(len(markers) == 2 * width, "Unexpected header or failure")
    headers, cases = {}, {}
    for i, service in enumerate(SERVICES):
        start = i * width
        n, line = markers[start]
        header = f"{service} dist.sha256={web}" + (f" binary.sha256={binary}" if i == 0 else "")
        require(line == header.encode(), f"Wrong {service} source in {suite}")
        headers[service] = n
        for j, case in enumerate(CASES[suite], 1):
            row, line = markers[start + j]
            require(row == n + j and line.startswith(b"PASS "), "Unexpected receipt order")
            label, name, tag, metrics = parse_pass(suite, line)
            require((label, name) == (service, case), "Unexpected service or scenario")
            record = cases.setdefault(case, {"scriptTag": tag, "offset": j})
            require(record["scriptTag"] == tag, "Inconsistent tags")
            record[service] = metrics
    return headers, cases


def extract(matrix, locations):
    receipts = {}
    for suite in CASES:
        entry = receipts[suite] = {}
        for key in "CD":
            base = locations[key].absolute() / f"update_{suite}"
            path = base.with_suffix(".log")
            require(path == path.resolve() and path.is_file() and path.stat().st_size < 16384, "Bad log")
            raw = path.read_bytes()
            group = matrix["groups"][key]
            headers, cases = parse_log(suite, raw, group)
            capture = base.with_suffix(".json")
            data = checked(capture)
            require(
                data
                == {
                    "format": "rust-contract-v1",
                    "inventory": "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9",
                    "binarySha256": group["binarySha256"],
                    "script": f"test_rust_update_{suite}.py",
                    "observations": [],
                },
                "Unexpected observation envelope",
            )
            require(entry.setdefault("cases", cases) == cases, "Review differing C/D PASS counters")
            entry[key] = {
                "headers": headers,
                "log": sha256(raw).hexdigest(),
                "capture": sha256(capture.read_bytes()).hexdigest(),
            }
    return receipts


def counts(receipts):
    require(receipts.keys() == CASES.keys(), "Review browser suites")
    totals = {}
    for suite, names in CASES.items():
        cases = receipts[suite]["cases"]
        require(cases.keys() == set(names), "Review scenario coverage")
        row = totals[suite] = Counter()
        for offset, name in enumerate(names, 1):
            case = cases[name]
            expect(case, offset=offset)
            rust = case["Rust"].copy()
            python = case["Python"].copy()
            if name == "portable":
                require(
                    rust.pop("portableOffer") is False and python.pop("portableOffer") is True,
                    "Review portable offers",
                )
            if "mockWakes" in python:
                require(python.pop("mockWakes") == python["jobs"], "Python wake count")
            require(rust == python, "Review differing service counters")
            row["passes"] += 1
            row["browserPosts"] += rust["browserPosts" if suite == "flows" else "posts"]
            row["jobs"] += rust["jobs"]
    return totals


def first_attempts(matrix, service, receipts):
    group = matrix["groups"]["C"]
    expect(service, batch=matrix["batch"], group="C", run=group["run"], binarySha256=group["binarySha256"])
    failed = {}
    for suite in CASES:
        initial, repeat = service["attempts"][f"update_{suite}"]
        expect(initial, mode="initial", exit=1)
        item = receipts[suite]["C"]
        expect(repeat, mode="repeat", exit=0, log=item["log"], capture=item["capture"], samples=0)
        failed[suite] = initial["log"]
    return failed


def report(locations=None):
    pins = read_pins(ROOT / "integration/batches/001.json")
    matrix_path = ACCEPTANCE / "matrix.json"
    matrix = checked(matrix_path)
    require(
        sha256(matrix_path.read_bytes()).hexdigest()
        == "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156",
        "Expected matrix 001",
    )
    for branch, commit in pins.items():
        expect(matrix["branches"][branch], commit=commit)
    groups = {}
    for key, control, web in (("C", "A", "origin"), ("D", "B", "rust")):
        builds = matrix["groups"]
        group = expect(
            builds[key],
            profile=f"config-rust-backend-{web}-frontend",
            frontendSha256=builds[control]["frontendSha256"],
        )
        groups[key] = {k: group[k] for k in ("run", "profile", "frontendSha256", "binarySha256")}
    receipts = extract(matrix, locations) if locations else checked(PUBLIC / "receipts.json")
    totals = counts(receipts)
    require(sha256(encode(receipts)).hexdigest() == RECEIPTS_SHA, "Unexpected 001 receipt set")
    failed = first_attempts(matrix, checked(ACCEPTANCE / "service-C.json"), receipts)
    files = sources(pins)
    table = PUBLIC / "interactions.tsv"
    summary = {
        "batch": matrix["batch"],
        "main": pins["main"],
        "scriptsCommit": pins[BE],
        "scripts": files,
        "groups": groups,
        "failedInitialLogsC": failed,
        "perGroupPerService": totals,
        "passRows": sum(t["passes"] for t in totals.values()) * len(groups) * len(SERVICES),
        "receiptsSha256": RECEIPTS_SHA,
        "interactionsSha256": sha256(table.read_bytes()).hexdigest(),
        **review(table, inventory(pins["main"]), files),
    }
    return {"receipts.json": encode(receipts), "summary.json": encode(summary)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--captures-c", type=Path)
    cli.add_argument("--captures-d", type=Path)
    cli.add_argument("--out", type=Path, help="Write the two derived reports into a fresh directory")
    args = cli.parse_args()
    if bool(args.captures_c) != bool(args.captures_d):
        cli.error("Supply both private capture directories or neither")
    files = report({"C": args.captures_c, "D": args.captures_d} if args.captures_c else None)
    if args.out:
        args.out.mkdir(mode=0o700)
    for name, data in files.items():
        if args.out:
            with (args.out / name).open("xb") as stream:
                stream.write(data)
        else:
            require((PUBLIC / name).read_bytes() == data, f"Stale {name}")
    result = json.loads(files["summary.json"])
    print(result["passRows"], "PASS", result["interactions"])


if __name__ == "__main__":
    main()
