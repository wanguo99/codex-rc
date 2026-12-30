"""Link Rust test summaries, explicitly filtered suites and offline inventory checks to the attested sources."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import BE, INT, ROOT, read_pins
from legacy_markers import extend
from prepare_matrix import extract
from scripts.build.common import digest, require
from service_results import routes, attempt, service_catalog
from service_lab import suite_names
from verify_matrix import checked


def cargo(log, receipt, commit):
    data = log.read_text()
    require(
        re.findall(r"^config-.*$", data, re.M) == [f"{receipt['profile']} {commit} dirty {receipt['run']}"],
        "Different or repeated Devtool run",
    )
    totals = re.findall(
        r"^test result: ok\. (\d+) passed; 0 failed; (\d+) ignored; 0 measured; 0 filtered out; finished in ([\d.]+)s$",
        data,
        re.M,
    )
    require(len(totals) == 1, "Missing Rust summary")
    count, skips, seconds = totals[0]
    # The merged Rust stdout/stderr stream can insert the synthetic slow-read
    # notice between the test prefix and its result. Still require the explicit
    # adjacent 'ok', the unique test name and the complete Cargo summary.
    direct = re.findall(r"^test ([A-Za-z0-9_:]+) \.\.\. ok$", data, re.M)
    split = re.findall(
        r"^test ([A-Za-z0-9_:]+) \.\.\. Slow preference GET queue_ms=0 account_ms=2000 total_ms=2000\nok$",
        data,
        re.M,
    )
    tests = sorted([*direct, *split])
    ignored = sorted(re.findall(r"^test ([A-Za-z0-9_:]+) \.\.\. ignored,", data, re.M))
    require(
        len(set(tests)) == len(tests) == int(count) > 0
        and len(set(ignored)) == len(ignored) == int(skips)
        and not set(tests) & set(ignored),
        "Different test totals",
    )
    require(
        {n.split("::")[-1] for n in ignored}
        == {"python_reference", "signer_download_interop", "installed_probe", "signer_interop"},
        "Changed opt-in tests",
    )
    return dict(
        run=receipt["run"],
        log=digest(log),
        passed=len(tests),
        ignored=ignored,
        seconds=float(seconds),
        passedNamesSha256=sha256("\n".join(tests).encode()).hexdigest(),
        **({"interleavedSlowRead": sorted(split)} if split else {}),
    )


def filtered(lab, log, pins):
    # These are hardware-independent developer fixtures, not a candidate signature.
    data = log.read_text()
    require(
        data.count("PASS Python personal data, WAL integrity, ownership and offline Rust conversion") == 1
        and re.findall(r"^Ran (\d+) tests in [\d.]+s\s+OK$", data, re.M) == ["5", "16", "8"]
        and len(re.findall(r"^test_[a-z_]+ \(__main__.ManagedProbe.* \.\.\. ok$", data, re.M)) == 5
        and "FAIL" not in data
        and "ERROR" not in data,
        "Incomplete auxiliary tests",
    )
    with TemporaryDirectory() as folder:
        original = Path(folder)
        extract(ROOT, pins[BE], original, ("rust", "scripts", "examples", "LICENSE"))
        extract(ROOT, pins["main"], original, ("backend", "tests"))
        for file in original.rglob("*"):
            if file.is_file():
                require(digest(file) == digest(lab / file.relative_to(original)), "Changed Rust test input")
    return dict(
        log=digest(log),
        runner=digest(lab / "scripts/verify-rust-container.sh"),
        personalImport=True,
        managedProbe=5,
        releaseVectors=16,
        releaseChain=8,
    )


def supplemental(folder, pins, proof):
    rows, _ = attempt(
        folder / "captures",
        folder / "result.log",
        proof["binarySha256"],
        routes(pins),
        suite_names(pins),
        service_catalog(pins),
    )
    require(
        list(rows) == ["target_requests"] and not rows["target_requests"]["exit"], "Incomplete legacy check"
    )
    with TemporaryDirectory() as directory:
        script = "scripts/test_rust_target_requests.py"
        extract(ROOT, pins[BE], Path(directory), (script,))
        extend(Path(directory) / script)
        actual = digest(folder / "lab" / script)
        require(digest(Path(directory) / script) == actual, "Wrong supplement")
    log = (folder / "captures/target_requests.log").read_text()
    for statement in (
        "PASS F05-062 Python five historical marker checks",
        "PASS F05-062 Rust five historical marker checks",
        "PASS F01-002 explicit Rust state",
    ):
        require(log.splitlines().count(statement) == 1, "Missing historical case")
    return dict(
        fixture=actual,
        run=proof["run"],
        **rows["target_requests"],
        explicitRustState=True,
        markerChecksPerSide=5,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--lab", type=Path, required=True)
    p.add_argument("--filtered-log", type=Path, required=True)
    p.add_argument("--markers", type=Path, required=True)
    p.add_argument("--cargo-log", type=Path, nargs="+", required=True)
    p.add_argument("--engineering", type=Path, nargs="+", required=True)
    a = p.parse_args()
    pins = read_pins(a.pins)
    data = checked(a.matrix.absolute())
    require(pins == {k: r["commit"] for k, r in data["branches"].items()}, "Wrong matrix")
    receipts = []
    for path in a.engineering:
        receipt = checked(path.absolute())
        require(receipt["matrix"] == data["batch"] and receipt["group"] in ("C", "D"), "Wrong Rust batch")
        group = data["groups"][receipt["group"]]
        require(
            receipt["profile"] == group["profile"]
            and receipt["frontendSha256"] == group["frontendSha256"]
            and receipt["binarySha256"] == group["binarySha256"],
            "Mismatched engineering build",
        )
        receipts.append(receipt)
        if "separateBackend" in receipt:
            retry = receipt["separateBackend"]
            require(
                retry["profile"] == group["profile"] and retry["frontendSha256"] == group["frontendSha256"],
                "Mismatched backend retest",
            )
            receipts.append(retry)
    require(len({row["run"] for row in receipts}) == len(receipts) == len(a.cargo_log), "Missing Rust runs")
    reports = [cargo(log, row, pins[INT]) for log, row in zip(a.cargo_log, receipts, strict=True)]
    require(
        len({s["passedNamesSha256"] for s in reports}) == 1
        and len({s["log"] for s in reports}) == len(reports),
        "Different Rust tests or duplicate runs",
    )
    report = dict(
        batch=data["batch"],
        cargo=reports,
        filtered=filtered(a.lab, a.filtered_log, pins),
        legacy=supplemental(a.markers, pins, data["groups"]["C"]),
    )
    with a.output.open("x") as f:
        print(json.dumps(report, indent=2, sort_keys=True), file=f)
    print("Validated", len(reports), "Cargo runs and standalone suites")


if __name__ == "__main__":
    main()
