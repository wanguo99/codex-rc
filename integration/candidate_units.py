"""Reconstruct the 010 Python U/Y tables from four fresh engineering receipts."""

import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from batch import INT, ROOT, git, require
from candidate_methods import BATCH, BOOK, COMPARISON, MATRIX, PIN_FILE, PINS, TOOLS, reviewed
import candidate_method_receipts
from coverage_index import table
from ledger_delta import FILES
import ledger_delta
from observations import DEFINITIONS
from scripts.build.common import digest
from verify_matrix import checked, expect

FROZEN = {"unit_index", "protocol_review", "protocol_review_inputs", "nonweb_review"}
BASE = COMPARISON.parent / "001"
B_HASH = "6c5276d038959b17d00e925fb84d30b05dde3b0cc457f58ffadf639a89e89c8a"
B_REPEAT = "c57238517406d60f0735dc6a1e0aaa78ff96c334a6f72e1b02c3abdd290f725f"


def separate(name):
    """Load an independently named copy of the frozen reconciliation code without editing it."""
    require(name in FROZEN, "Unapproved comparison code")
    path = TOOLS / f"{name}.py"
    require(
        path.resolve() == path
        and path.read_bytes() == git(ROOT, "show", PINS[INT] + ":integration/" + path.name),
        "Recheck comparison logic after changes to " + name,
    )
    spec = spec_from_file_location("_candidate_" + name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ledger():
    reviewed()
    prior = COMPARISON / "ledger"
    change = checked(COMPARISON / "upload-delta.json")
    expect(change["pins"], **{"010": PINS})
    summary = expect(
        checked(prior / "counts.json"),
        pins=PINS,
        active=7152,
        features=1442,
        tables=change["ledger"]["afterSha256"],
        changedInteractionStatus=21,
        changes={"features.tsv": 58, "interactions.tsv": 108},
    )
    require(set(summary["tables"]) == set(FILES), "Missing inventory tables")
    continuity(prior, change)
    with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
        target = Path(tmp) / "ledger"
        ledger_delta.run(PINS, target)
        for file in ("counts.json", "changes.tsv", "remaining.tsv"):
            path = prior / file
            require(
                path == path.resolve() and digest(path) == digest(target / file), "Ledger changed: " + file
            )
    return summary


def continuity(ledger, change):
    """Applying the published 007-to-010 changes to the 001-to-007 table must yield 001-to-010."""
    previous = COMPARISON.parent / "007/ledger/changes.tsv"
    require(
        previous.read_bytes() == git(ROOT, "show", PINS[INT] + ":docs/comparison/007/ledger/changes.tsv"),
        "Different historical evidence",
    )
    source = COMPARISON / "upload-delta-changes.tsv"
    require(digest(source) == change["tables"][source.name]["sha256"], "Changed 007-to-010 ledger")
    updates = ledger_delta.rows(source)[1:]
    baseline = {r[0]: r for r in ledger_delta.rows(previous)[1:]}
    require(
        len(updates) == 22
        and len(baseline) == 146
        and {r[0] for r in updates} & baseline.keys() == {"W09-097", "W18-660"},
        "Check ledger overlap",
    )
    for entry in updates:
        label = entry[0]
        row = baseline.get(label, [*entry[:5], *entry[2:5]])
        require(row[:2] == entry[:2] and row[5:] == entry[2:5], "Wrong intermediate observation")
        baseline[label] = row[:5] + entry[5:8]
    actual = ledger_delta.rows(ledger / "changes.tsv")[1:]
    require(
        len(baseline) == len(actual) == 166 and all(row == baseline[row[0]] for row in actual),
        "Inconsistent frontend ledger path",
    )


def resumed_backend(record):
    """Only B has a separate Python run. Retain the first failure and the unstarted backend."""
    expect(record, group="B", matrix=BATCH)
    expect(record["suites"]["backend"], status="not-run")
    failure = expect(record["suites"]["frontend"], status="failed", exit=1)
    expect(failure["tap"]["fe13"], tests=375, fail=1, failedTests=[319], **{"pass": 374})
    row = expect(
        record["separateBackend"],
        status="verified",
        commit=PINS[INT],
        dirty=True,
        profile=record["profile"],
        frontendSha256=record["frontendSha256"],
    )
    require(all(row[k] != record[k] for k in ("batch", "snapshot", "run")), "Missing separate backend")
    expect(row["python"], tests=1011, skipped=10)
    require(len(row["python"]["modules"]) == 104, "Review Python reference")
    return row


def repeated_b(record, first, candidate):
    """The separate backend, the failed engineering repeat and two controls answer different questions."""
    expect(
        record,
        group="B",
        matrix=BATCH,
        matrixSha256=MATRIX,
        number="010",
        sameBinary=True,
        sources=PINS,
        issue="INT-057",
        first=dict(issue="INT-056", sha256=B_HASH, run=first["run"]),
    )
    proof = candidate["groups"]["B"]
    expect(
        record,
        **{
            k: proof[k]
            for k in ("profile", "binarySha256", "frontendFiles", "frontendSha256", "image", "cacheKey")
        },
    )
    for name in ("contract", "integration", "framework"):
        expect(record["suites"][name], status="verified")
    web = expect(record["suites"]["frontend"], status="failed", exit=1)
    expect(web["tap"]["fe13"], fail=0, tests=375, **{"pass": 375})
    expect(web["sharedLogin"], terminalNodePass=True, loginCodes=[200, 409], pythonAfterServe="not-run")
    expect(record["suites"]["backend"], status="not-run")
    controls = expect(record["controls"], matrixRun=proof["run"], mode="isolated-python-source")
    for trial, number in zip(controls["trials"], (1, 2), strict=True):
        expect(trial, trial=number, exit=0, terminalNodePass=True, pythonAfterServe="passed")
        require(sorted(trial["loginCodes"]) == [200, 409], "Review repeated login result")
    return dict(
        run=record["run"],
        batch=record["batch"],
        receipt=B_REPEAT,
        frontend="failed",
        fe13="375/375",
        issue="INT-057",
        backend="not-run",
        isolatedControls=2,
    )


def values(folder, candidate):
    summary = COMPARISON / "units/summary.json"
    require(summary == summary.resolve() and summary.is_file(), "Missing 010 unit index")
    frozen = summary.read_bytes()
    require(
        sha256(frozen).hexdigest() == "ee4106dd12d8c46ac6081c5c9668e221707a5f639e0a36edf2e5bed691e4e526",
        "Changed 010 unit index",
    )
    published = json.loads(frozen)
    runs = {}
    hashes = {}
    for g in "ABCD":
        path = folder / f"engineering-{g}.json"
        require(path == path.resolve(), "Unverified engineering path")
        row = expect(checked(path), group=g, matrix=candidate["batch"], sameBinary=True)
        proof = candidate["groups"][g]
        expect(
            row, **{name: proof[name] for name in ("binarySha256", "frontendSha256", "profile", "cacheKey")}
        )
        require(
            row["run"] != proof["run"] and row["batch"] != candidate["batch"], "Independent build expected"
        )
        hashes[path.name] = digest(path)
        suites = row["suites"]
        require(
            set(suites) == {"framework", "contract", "integration", "frontend", "backend"},
            "Unexpected engineering profile",
        )
        for name in ("framework", "contract", "integration"):
            expect(suites[name], status="verified")
        if g != "B":
            expect(suites["frontend"], status="verified")
        runs[g] = dict(
            run=row["run"],
            batch=row["batch"],
            frontend=dict(status=suites["frontend"]["status"]),
            backend=suites["backend"]["status"],
        )
        if g in "CD":
            expect(suites["backend"], status="incomplete", exit=2)
            require(hashes[path.name] == published["inputs"][path.name], "Changed 010 attempt")
            runs[g] = expect(published["candidate"]["engineering"][g], **runs[g], backendExit=2)
        if g == "A":
            expect(suites["backend"], status="verified")
        if g == "B":
            require(hashes[path.name] == B_HASH, "Review B's failed first run and independent backend")
            fresh = resumed_backend(row)
            path = folder / "engineering-B-repeat.json"
            require(path.resolve() == path and digest(path) == B_REPEAT, "Review B's independent retry")
            runs[g].update(
                snapshot=row["snapshot"],
                frontend=dict(failedTests=[319], status="failed", notRun=row["suites"]["frontend"]["notRun"]),
                backend="not-run",
                repeat=repeated_b(checked(path), row, candidate),
                separateBackend={
                    k: fresh[k] for k in ("run", "batch", "snapshot", "commit", "dirty", "status")
                },
            )
    independent = runs["B"]["separateBackend"]
    require(
        all(
            len({entry[field] for entry in [*runs.values(), independent, runs["B"]["repeat"]]}) == 6
            for field in ("run", "batch")
        ),
        "Repeated engineering run",
    )
    return runs, hashes


def y_table(source, output, matrix):
    reference = checked(source)
    labels = candidate_method_receipts.reference_y(reference, matrix)
    data = reference["groups"]
    rows = [
        [k, n, data["A"]["cases"][k], data["B"]["cases"][k]]
        for n, k in sorted(labels.items(), key=lambda kv: kv[1])
    ]
    table(output, "Y 独立用例 A B", rows)
    return dict(
        source=digest(source),
        table=digest(output),
        groups={g: dict(run=r["run"], web=r["web"], log=r["log"], exit=r["exit"]) for g, r in data.items()},
    )


def report(args):
    require(args.pins == PIN_FILE and args.acceptance == BOOK, "Use the fixed candidate ledger")
    matrix = reviewed()
    files, hashes = values(BOOK, matrix)
    # The selected non-original path in the driver requires the full matrix digest, four
    # equal module inventories and the distinct backend completion states for A/B and C/D.
    units = separate("unit_index")
    units.MATRIX_007 = MATRIX
    original_evidence = units.python_evidence

    def evidence(group, row, *, original):
        require(not original, "Unexpected old evidence")
        if group == "B":
            return resumed_backend(row)["python"]
        return original_evidence(group, row, original=False)

    units.python_evidence = evidence
    with redirect_stdout(io.StringIO()):
        units.report(args)
    summary = args.out / "summary.json"
    data = expect(checked(summary), batch=BATCH, inputs=hashes, main=PINS["main"])
    current = digest(args.out / "python.tsv")
    require(
        data["sha256"] == current == digest(BASE / "units/python.tsv") == DEFINITIONS["units/python.tsv"],
        "Reassess changed Python evidence",
    )
    data["candidate"] = dict(
        matrix=MATRIX,
        pins=PINS,
        engineering=files,
        independent=y_table(BOOK / "reference-Y.json", args.out / "reference-Y.tsv", matrix),
    )
    require(values(BOOK, matrix) == (files, hashes), "Engineering inputs changed")
    summary.write_text(
        json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return data


def arguments(path):
    return SimpleNamespace(pins=PIN_FILE, acceptance=BOOK, out=path)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, nargs="?")
    a = cli.parse_args()
    print(ledger()["changes"])
    if a.output:
        print(report(arguments(a.output.absolute()))["all"])
