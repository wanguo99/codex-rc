"""Run matched in-flight transitions against candidate 010. Retain first and retry separately."""

import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys

import a_browser
from batch import require
from candidate_controls import NUMBER, bound, sources
import paired
import transition_review as rev
import transition_fixture

DRIVERS = "6cee555ccc475ae28f066fd9d4fb3b54092549f011a29734709443641b00411b"


def checked_sources(matrix):
    names = ("transition_review", "transition_fixture", *rev.SCRIPTS[2:], *rev.TYPES)
    require(
        sha256(b"".join((rev.HERE / (k + ".py")).read_bytes() for k in names)).hexdigest() == DRIVERS,
        "Review transition drivers",
    )
    return sources(NUMBER, matrix)


def binding(matrix, group, suite):
    pins, public, src = checked_sources(matrix)
    target, proof = rev.checked_group(matrix, src, group)
    require(proof == public["groups"][group], "Wrong 010 build")
    files = rev.projected(pins, suite, group)
    meta = dict(
        batch=public["batch"],
        pins=pins,
        group=group,
        suite=suite,
        run=proof["run"],
        web=proof["frontendSha256"],
        frontendFiles=proof["frontendFiles"],
        served=rev.tls_files(target / "frontend/dist"),
        source="python-source" if group in "AB" else "rust-binary",
        service=pins["main"] if group in "AB" else proof["binarySha256"],
        fixtures={k: sha256(v).hexdigest() for k, v in files.items()},
        tools={k: rev.digest(rev.HERE / (k + ".py")) for k in (*rev.SCRIPTS, suite)},
    )
    return src[0], target, files, meta


def logged(source, browsers, output, engine, label, command):
    result = a_browser.run_browser(source, browsers, output, engine, label, command)
    with (output / (label + ".exit")).open("x") as out:
        print(result.returncode, file=out)
    return result


def original_receipts(folder, meta, suite, expected, count):
    require(folder == folder.resolve() and not folder.is_relative_to(rev.ROOT), "Private logs only")
    report = json.loads((folder / "results.json").read_bytes())
    rows = report.pop("profiles")
    require(meta == report and rows and len(rows) == len(expected), "Wrong A receipt or size")
    for row, (case, engine, view) in zip(rows, expected, strict=True):
        label = rev.label(case, engine, view)
        log = folder / (label + ".log")
        code = json.loads((folder / (label + ".exit")).read_bytes())
        require(log == log.resolve() and type(code) is int, "Unexpected A input")
        data = log.read_text()
        result = rev.TYPES[suite].receipts(data, code, engine, count, case)
        a_browser.verified_response(data, meta["served"], result["passed"])
        require(
            row == dict(engine=engine, view=view, case=case, log=rev.digest(log), **result),
            "Changed A result",
        )
    return rows


def original(args):
    matrix = args.matrix.resolve(strict=True)
    pins, pub, _ = checked_sources(matrix)
    pp, _, _, target, proof = a_browser.verify_group(matrix, NUMBER)
    require(pins == pp and proof == pub["groups"]["A"], "Wrong original group")
    suite = args.suite
    files = (suite + "_probe.py", suite + "_pair.mjs")
    checks = a_browser.checksums(suite, files)
    require(all(checks[k] == transition_fixture.FILES[k] for k in files), "Review original fixtures")
    meta = dict(
        number=NUMBER,
        batch=pub["batch"],
        pins=pins,
        group="A",
        tools=checks,
        scope="python-source",
        run=proof["run"],
        web=proof["frontendSha256"],
        served=rev.tls_files(target / "frontend/dist"),
    )
    cases = rev.delivery_switch.CASES if suite == "delivery_switch" else (None,)
    inputs = list(product(cases, paired.ENGINES, a_browser.VIEWS))
    if args.repeat:
        old = original_receipts(args.repeat.absolute(), meta, suite, inputs, proof["frontendFiles"])
        inputs = [p for p, r in zip(inputs, old, strict=True) if not r["passed"]]
        require(inputs, "No A failure to recheck")
    if not args.publish:
        args.batch = NUMBER
        bound(a_browser.run, run_browser=logged, selection=lambda _: iter(inputs))(
            args, suite, rev.TYPES[suite].receipts, files
        )
    rows = original_receipts(args.folder.absolute(), meta, suite, inputs, proof["frontendFiles"])
    if args.publish:
        with args.publish.open("x") as out:
            print(json.dumps(dict(**meta, profiles=rows), sort_keys=True, indent=2), file=out)
    print("A", suite, sum(r["passed"] for r in rows), len(rows))
    return int(not args.publish and any(not r["passed"] for r in rows))


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("group", choices=tuple("ABCD"))
    cli.add_argument("suite", choices=rev.CASES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--repeat", type=Path)
    cli.add_argument("--publish", type=Path)
    cli.add_argument("--service-gate", action="store_true")
    args = cli.parse_args()
    require(
        not args.service_gate or (args.group == "A" and args.suite == "upload_switch"), "Only original upload"
    )
    if args.group == "A" and (args.service_gate or args.suite != "upload_switch"):
        return original(args)
    args.pilot = False
    return bound(rev.run, binding=binding)(args)


if __name__ == "__main__":
    sys.exit(main())
