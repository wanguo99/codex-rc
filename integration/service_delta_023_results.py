"""Check the Rust fixture delta and the independent same-input model probe. Omit all payloads."""

import argparse
from itertools import product
import json
from pathlib import Path
import re

from batch import BE, FE, require
from message_states import unique
import order_023_seen as base
from order_023_seen_results import read
from preflight_probe_report import exact
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import service_delta_023 as driver
import service_delta_023_catalog as catalog
from service_results import attempt, summarize

SERVICES = ("Python", "Rust")
CASES = {
    "models": ("creation, model receipts and revocation",),
    "order": ("order", "observation", "atomic"),
    "order_revocation": ("revoke", "account"),
    "p0_routes": ("pin boundary, pending snapshot, batch 200",),
}
STATUS = {
    "models": dict(H065=(200, 404, 409), H097=(200, 404), H107=(200, 403, 404, 409, 422)),
    "order": dict(H074=(200, 409, 422, 503), H114=(200, 409, 422, 503)),
    "order_revocation": dict(H073=(200, 404, 409), H114=(404, 409)),
    "p0_routes": dict(H031=(403,), H054=(200, 404), H070=(200, 404)),
}


def check_http(suite, samples):
    required = dict(H020=(200,), H030=(201,), **STATUS[suite])
    require(
        all(s in ("python", "rust") and kind != "placeholder" for op, s, kind, code in samples),
        "Untested side",
    )
    for side in ("python", "rust"):
        actual = {(op, code) for op, s, kind, code in samples if s == side}
        require(
            all((op, code) in actual for op, codes in required.items() for code in codes),
            "Missing HTTP control",
        )
    return len({op for op, s, kind, code in samples if kind == "checked"})


def markers(suite, lines, code, samples):
    rows = []
    expected = []
    for case, service in product(CASES[suite], SERVICES):
        title = f"{service} {case}"
        if suite in ("order", "order_revocation"):
            expected.append(title)
        if suite == "order_revocation":
            decline = (
                "404 HTTP_404 account/read [2, 1]"
                if case == "revoke"
                else "409 STALE_SCOPE account/read [2, 2]"
            )
            expected.extend(
                (f"HTTP {decline} thread/list [1, 1]", "preferencesRevision [0] second target absent")
            )
        expected.append("PASS " + title)
        rows.append(dict(suite=suite, case=case, service=service, state="passed"))
    if code:
        # No per-operation capture is available on failure, even for a completed prefix.
        prefix = [
            line
            for line in lines
            if line.startswith(("PASS ", "HTTP ", "preferencesRevision ", "Python ", "Rust "))
        ]
        require(prefix == expected[: len(prefix)], "Unexpected partial suite")
        for row in rows:
            title = f"{row['service']} {row['case']}"
            row["state"] = (
                "unverified-prefix"
                if "PASS " + title in prefix
                else "failed"
                if title in prefix
                else "unconfirmed"
            )
    else:
        checked = check_http(suite, samples)
        require(
            lines
            == [
                *expected,
                f"PASS: {checked} v2 HTTP operations validated against the reference route models",
            ],
            "Incomplete or mixed suite markers",
        )
    return rows


def nonce(obj):
    token = obj["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", token), "Invalid attempt")
    return token


def suites(matrix, folder):
    pins, ids, target, proof = driver.candidate(matrix)
    sha = proof["binarySha256"]
    web = proof["frontendSha256"]
    build = digest(target / "backend/build-evidence.json")
    lab = folder / "lab"
    driver.verify_lab(lab, pins)
    inputs = read(folder / "fixtures.json")
    exact(inputs, driver.metadata(pins, nonce(inputs)), "Wrong fixture IDs")
    require(manifest(lab / "frontend/dist")["sha256"] == web, "Wrong Web")
    plan = dict(
        batch=base.BATCH,
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=base.INVENTORY,
        matrixSource=[pins[BE], pins[FE], build],
        binary=sha,
        web=web,
        runner=base.service.DRIVER,
        tool=digest(Path(driver.__file__)),
        suites=driver.SUITES,
    )
    exact(read(folder / "plan.json"), plan, "Different run plan")
    log = folder / "result.log"
    captures = folder / "captures"
    require(
        not captures.is_symlink()
        and not log.is_symlink()
        and all(f.is_file() and not f.is_symlink() for f in captures.iterdir()),
        "Linked service evidence",
    )
    runs, samples = attempt(captures, log, sha, ids, driver.SUITES, base.INVENTORY)
    require(tuple(runs) == driver.SUITES, "Incomplete ordered suite list")
    code = int(any(item["exit"] for item in runs.values()))
    summary = summarize(ids, driver.SUITES, [("initial", runs, samples)])
    exact(
        read(folder / "service.json"),
        dict(plan, exit=code, log=digest(log), results=summary),
        "Changed service capture",
    )
    rows = []
    for name, result in runs.items():
        if not result["exit"]:
            read(captures / (name + ".json"))
        rows.extend(
            markers(
                name,
                (captures / (name + ".log")).read_text().splitlines(),
                result["exit"],
                samples.get(name, []),
            )
        )
    return dict(
        plan,
        fixtures=inputs,
        exit=code,
        log=digest(log),
        receipt=digest(folder / "service.json"),
        results=runs,
        cases=rows,
        observations=samples,
        checkedBoth=summary["coverage"]["both"],
    )


def catalog_case(row, index):
    visible, service, route = index
    expected = dict(visible=visible, service=service, route=route)
    exact({k: row[k] for k in expected}, expected, "Wrong model probe sequence")
    require(
        set(row) == set(expected) | {"calls", "items", "status", "tail", "exact", "paginationConflict"}
        and all(type(row[k]) is int and 0 <= row[k] <= 999 for k in ("calls", "items", "status"))
        and 100 <= row["status"] <= 599
        and 1 <= row["calls"] <= 6
        and all(type(row[k]) is bool for k in ("tail", "exact", "paginationConflict")),
        "Invalid observation",
    )
    if visible == 500:
        wanted = dict(status=409, calls=5, items=0, tail=False, exact=False, paginationConflict=True)
    else:
        wanted = dict(status=200, calls=6, items=visible + 1, tail=True, exact=True, paginationConflict=False)
    return dict(row, meetsContract=row == dict(expected, **wanted))


def boundary(matrix, folder):
    pins, _, _, proof = driver.candidate(matrix)
    plan = read(folder / "plan.json")
    exact(plan, catalog.inputs(pins, proof, folder / "lab", nonce(plan)), "Wrong catalog inputs")
    result = read(folder / "result.json")
    log = folder / "D.out"
    err = folder / "D.err"
    require(type(result["exit"]) is int and not log.is_symlink() and not err.is_symlink(), "Invalid receipt")
    exact(
        result, dict(plan, exit=result["exit"], log=digest(log), stderr=digest(err)), "Wrong catalog receipt"
    )
    lines = log.read_text().splitlines()
    require(
        not result["exit"]
        and len(lines) == 13
        and re.fullmatch(
            r"PASS: [1-9]\d* v2 HTTP operations validated against the reference route models", lines[-1]
        ),
        "Incomplete boundary probe",
    )
    order = product((0, 499, 500), SERVICES, ("H065", "H097"))
    cases = [
        catalog_case(json.loads(line, object_pairs_hook=unique), index)
        for line, index in zip(lines[:-1], order, strict=True)
    ]
    return dict(
        result,
        cases=cases,
        receipt=digest(folder / "result.json"),
        mismatches=sum(not r["meetsContract"] for r in cases),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("mode", choices=("suites", "catalog"))
    for name in ("matrix", "folder", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    collect = suites if args.mode == "suites" else boundary
    result = collect(args.matrix.resolve(strict=True), args.folder.resolve(strict=True))
    if args.check:
        exact(read(args.output), result, "Changed public archive")
    else:
        with args.output.open("x") as out:
            print(json.dumps(result, sort_keys=True, indent=2), file=out)
    failures = result.get("mismatches", result["exit"])
    print(args.mode, "cases", len(result["cases"]), "failures", failures)
    raise SystemExit(int(bool(failures)))
