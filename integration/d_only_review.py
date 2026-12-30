"""Offline reconstruction of 001 archiveLatest.onlyD. No product execution."""

import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from batch import ROOT, git, require
import d_only as lab
import d_only_expiry as expiry
from four_way import summarize
from scripts.build.common import digest, read

COMPARISON = ROOT / "docs/comparison/001"
ARCHIVE = lab.PUBLIC / "archive-D"
TABLE = COMPARISON / "groups/archive-inputs.tsv"
SOURCE = "docs/progress/frontend-fe10-2.jsonl"
INDEXES = (621, 625, 629, 1145, 1349, 1347, 1347, 1470)
HASHES = {
    TABLE: "7ab03a1ca35fdacc99060c02f474d0654f10971ab4882a6cbe29725d83cd3bae",
    ARCHIVE / "summary.json": "32a06fca0f48e6b3911b9a3b75a886250c6bfa110cd14c9033844c349486484a",
    ARCHIVE / "jobs.jsonl": "d47b9861289d0b355598643e7dd3fe460f1d49a00b29109a8dabd19b52542c43",
    lab.PUBLIC / "matrix.json": lab.MATRIX,
    lab.HERE / "batches/001.json": lab.PINS,
    lab.HERE / "d_only.py": "3639d5a6d3c447a08f02783183ae6dbddb3d37467f517f25abe8eaf37d47b1f4",
    lab.HERE / "d_only_expiry.py": "531a3bc68702e47211194518ad28ae118325779b3f26333489052aac386e4008",
}
PHASES = {"first": list(lab.CASES), "control": expiry.LABELS, "repeat": ["D-logout"]}
RECEIPTS = "0e839ab98567d50512dd0097fe0d219104b570349bee2fdb3af9e5c45dc993cc"


def signature(value):
    return sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def checked(path, expected):
    require(path.resolve() == path and path.is_file() and digest(path) == expected, "Unreviewed artifact")
    return path.read_bytes()


def reference():
    for path, value in HASHES.items():
        checked(path, value)
    published = read(COMPARISON / "four-way.json")
    summary = read(ARCHIVE / "summary.json")
    require(
        published["number"] == "001"
        and published["batch"] == summary["batch"] == read(lab.PUBLIC / "matrix.json")["batch"]
        and summary["commit"] == lab.VERSION
        and summary["group"] == "D",
        "Different source",
    )
    with TABLE.open() as f:
        table = list(csv.DictReader(f, delimiter="\t"))
    results = summarize(table, archive=True)
    require(
        signature(results) == signature(published["archiveLatest"]) and len(results["onlyD"]) == 8,
        "Changed comparison",
    )
    old = git(ROOT, "show", f"{lab.VERSION}:{SOURCE}")
    require(
        sha256(old).hexdigest() == "f16cf6be7e37983cec738883f6c0fca8e772298e6b0569c030852b4e16ffebb1",
        "Wrong FE10 inputs",
    )
    history = old.splitlines()
    rows = (ARCHIVE / "jobs.jsonl").read_bytes().splitlines()
    tasks = []
    for item, idx in zip(results["onlyD"], INDEXES, strict=True):
        key, engine = item["key"]
        row = table[item["line"] - 2]
        job = key + "-rust-" + engine
        original = json.loads(history[idx - 1])
        require(
            row["Rust来源"] == f"frontend-fe10-2.jsonl:{idx}" and job == original["id"] + "-" + engine,
            "Different Rust case",
        )
        options = [s["reports"] for s in original["variants"] if engine in s["engines"]]
        require(len(options) == len(options[0]) == 1, "Missing browser expectation")
        pair = []
        for run, number in enumerate(map(int, item["source"]["D"].split("|")), 1):
            saved = json.loads(rows[number - 1])
            require(
                saved["job"] == job
                and saved["engine"] == engine
                and saved["run"] == run
                and saved["status"] == "failed",
                "Changed archive record",
            )
            pair.append(saved)
        require(
            len(pair) == 2
            and pair[0]["rawSha256"] == pair[1]["rawSha256"]
            and pair[0]["logSha256"] == pair[1]["logSha256"],
            "Original and retry content changed",
        )
        tasks.append((item, pair, options[0][0]))
    return tasks


def panel(report, oracle):
    # Compare all archived fields before and after replacing a single count in W19-469.
    current = {
        k: report[k]
        for k in ("checks", "serviceChecks", "limits", "case", "viewport", "viewports")
        if k in report
    }
    require(
        [q["id"] for q in current["checks"]] == ["FE8.thread", "W19-469", "FE8.intents", "FE3.account.scope"]
        and current != oracle,
        "Different panel case",
    )
    updated = json.loads(json.dumps(current))
    item = updated["checks"][1]
    require(item["scope"].count("拦截 1 次") == 1, "Missing original panel count")
    item["scope"] = item["scope"].replace("拦截 1 次", "拦截 2 次")
    require(updated == oracle, "More than the panel count changed")


def archived(first, retry):
    tasks = reference()
    summary = read(ARCHIVE / "summary.json")
    for folder, record in zip((first, retry), summary["runs"], strict=True):
        require(folder.resolve() == folder and not folder.is_relative_to(ROOT), "Different lab")
        snap = read(folder / "snapshot.json")
        rows = checked(folder / "results.jsonl", record["resultsSha256"]).splitlines()
        require(
            signature(snap) == record["snapshotSha256"]
            and len(rows) == record["received"]
            and snap["config"]["binary"] == summary["binary"],
            "Wrong archive run",
        )
        for _, pair, expected in tasks:
            entry = pair[record["run"] - 1]
            job = entry["job"]
            worker = json.loads(rows[entry["line"] - 1])
            require(
                worker["name"] == job
                and all(worker[k] == entry[k] for k in ("rawSha256", "logSha256", "status")),
                "Mismatched run line",
            )
            checked(folder / (job + ".log"), entry["logSha256"])
            raw = json.loads(checked(folder / (job + ".jsonl"), entry["rawSha256"]))
            require(
                raw["engine"] == entry["engine"]
                and raw["browserVersion"] == entry["version"]
                and raw["backend"] == "rust"
                and all(raw[k] == v for k, v in snap["assets"].items())
                and "boundary" not in raw
                and "rejected" not in raw,
                "Different service control",
            )
            if entry["failure"] == "different-oracle":
                panel(raw, expected)
            else:
                require(
                    (raw["failed"], raw["line"], raw["kind"])
                    == (entry["stage"], entry["sourceLine"], entry["failure"])
                    and not raw["checks"],
                    "Different exception",
                )


def observed(key, phase, row):
    data = row["observed"]
    require(data.get("login") is True, "Missing observation")
    if key.endswith("-upload"):
        expected = dict(
            control=1 if phase == "control" and key == "D-upload" else 0,
            files=0,
            files401=0,
            sessions=1,
            login=True,
            admitted=False,
            eventsAfter=1,
            filesAfter=0,
            workspacesAfter=0,
        )
        expected["control401"] = expected["control"]
        if phase == "control":
            parts = ["operations", "targets", "control"] if key == "D-upload" else ["preferences", "threads"]
            expected["replies"] = [["GET", k, 401] for k in parts] + [["GET", "session", 200]]
        require(signature(data) == signature(expected), "Different expiry observation")
        return "W16-214", 35, "assertion"
    if key == "D-logout":
        require(
            signature(data)
            == signature(
                dict(
                    login=True,
                    inspect=True,
                    resumeCount=1,
                    disabled=True,
                    held=True,
                    list=True,
                    loggedOut=True,
                )
            ),
            "Different resume state",
        )
        return None, None, None
    require(
        signature(data)
        == signature(dict(login=True, offline=True, aborted=True, waiting=True, queries=0, replies=0, ok=0)),
        "Different rotation state",
    )
    return "login", 194, "timeout"


def private(matrix, root):
    proof = {}
    require(root.resolve() == root and not root.is_relative_to(ROOT), "Private verification only")
    _, source = lab.inputs(matrix)
    _, control = expiry.inputs(matrix)
    for phase, keys in PHASES.items():
        folder = root / phase
        src = control if phase == "control" else source
        require(read(folder / "source.json") == dict(**src, labels=keys), "Different driver or service")
        ledger = folder / "results.jsonl"
        entries = [json.loads(line) for line in ledger.read_bytes().splitlines()]
        require([e["key"] for e in entries] == keys, "Repeat, omission or changed task")
        previous = None
        for entry in entries:
            key = entry["key"]
            start, finish = (datetime.fromisoformat(entry[k]) for k in ("start", "finish"))
            require(
                start.tzinfo == finish.tzinfo == timezone.utc
                and start < finish
                and (not previous or previous < start),
                "Wrong observation order",
            )
            previous = finish
            raw = checked(folder / (key + ".log"), entry["log"])
            reports = [json.loads(x) for x in raw.splitlines() if x.startswith(b"{") and x.endswith(b"}")]
            require(len(reports) == 1, "One anonymous report per case")
            row = reports[0]
            served = src["groups"][key[0]]["served"]
            browser = lab.CASES[key][0]
            version = {"chromium": "158.0.8127.18", "firefox": "159.0"}[browser]
            require(
                row["engine"] == browser
                and row["browserVersion"] == version
                and row["backend"] == "rust"
                and all(row[k] == v for k, v in served.items())
                and "boundary" not in row
                and "rejected" not in row,
                "Wrong driver, Web or backend",
            )
            expected = observed(key, phase, row)
            require(
                tuple(row.get(k) for k in ("failed", "line", "kind")) == expected
                and entry["exit"] == int(bool(expected[0])),
                "Review assertion outcome",
            )
            if key == "D-logout":
                oracle = next(o for i, _, o in reference() if i["line"] == 1892)
                require(
                    row["checks"] == oracle["checks"]
                    and row["limits"] == oracle["limits"]
                    and not any(
                        part in raw
                        for part in (b"Traceback", b"handler failed", b"AssertionError", b"unhandled")
                    ),
                    "Not a full logout run",
                )
            else:
                require(not row["checks"], "Unexpected passed checks")
        proof[phase] = dict(source=digest(folder / "source.json"), ledger=digest(ledger))
    require(signature(proof) == RECEIPTS, "Different private evidence")
    return signature(proof)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--archive", nargs=2, type=Path)
    p.add_argument("--matrix", type=Path)
    p.add_argument("--root", type=Path)
    args = p.parse_args()
    require(bool(args.matrix) == bool(args.root), "Need both inputs")
    for item, pair, _ in reference():
        row = pair[-1]
        print(item["line"], row["job"], item["source"]["D"], row["failure"], row.get("sourceLine", "-"))
    if args.archive:
        archived(*(path.absolute() for path in args.archive))
        print("16 archived reports verified")
    if args.matrix:
        print("9 independent diagnostics", private(args.matrix.absolute(), args.root.absolute()))
