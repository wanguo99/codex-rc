"""007 in-flight actions with matched inputs across the three additional groups."""

import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from a_browser import HERE, VIEWS, command, verified_response
import answer_uncertain
from baseline_profiles import ENGINES
from batch import ROOT, read_pins, require
import delivery_switch
from evidence import checked_group, context
from observations import inputs_for
import paired
from rollup import boundary, tls_files
from scripts.build.common import digest
from transition_fixture import CASES, install, projected
import upload_switch
from web_lab import run_browser

TYPES = {s.__name__: s for s in (answer_uncertain, delivery_switch, upload_switch)}
PREFIXES = {"delivery_switch": "NATIVE ", "upload_switch": "UPLOAD ", "answer_uncertain": "ANSWER "}
SCRIPTS = (
    "transition_fixture",
    "transition_review",
    "paired",
    "a_browser",
    "web_lab",
    "rollup",
    "baseline_profiles",
)
BINARY = "candidate"


def native_counts(suite, case, facts, passed):
    """Never infer zero native calls when the service trace is incomplete."""
    if suite == "answer_uncertain":
        require(
            case is None
            and facts == answer_uncertain.NATIVE[: len(facts)]
            and all(type(f["steers"]) is int for f in facts),
            "Wrong answer trace",
        )
        require(not passed or facts == answer_uncertain.NATIVE, "Missing answer measurements")
        return facts
    if suite == "delivery_switch":
        require(case in delivery_switch.CASES, "Invalid delivery case")
        action, timing = case.split("-")
        calls = [] if action == "start" else ["turn/start"]
        if timing == "after":
            calls.append("turn/" + action)
        require(all(type(f.get("checks")) is int for f in facts), "Invalid delivery counts")
        expected = dict(checks=4, first=calls, second=[])
    else:
        require(suite == "upload_switch" and case is None, "Wrong upload input")
        expected = {k: v for k, v in upload_switch.EXPECTED.items() if k not in ("posts", "status")}
        if facts:
            n = facts[0].get("resumes")
            require(
                type(n) is int and n >= 0 and all(type(facts[0].get(k)) is int for k in expected),
                "Invalid upload counts",
            )
            expected["resumes"] = n
    require(facts == [expected] or (not passed and not facts), "Wrong native actions")
    return facts


def receipt(data, code, meta, case, engine):
    suite, group = meta["suite"], meta["group"]
    require(
        type(code) is int and 0 <= code <= 255 and engine in ENGINES and group in ("A", "B", "C", "D"),
        "Unknown outcome",
    )
    lines = data.splitlines()
    reports = [json.loads(s) for s in lines if s.startswith("{") and s.endswith("}")]
    raw = reports[0] if reports else {}
    prefix = PREFIXES[suite]
    facts = [json.loads(s[len(prefix) :]) for s in lines if s.startswith(prefix)]
    row = paired.summarize(raw, code, engine, group, suite.replace("_", "-"), meta["frontendFiles"])
    passed = row["passed"]
    verified_response(data, meta["served"], passed)
    require(not raw or row["assets"], "Mismatched service")
    require(
        not raw.get("serviceChecks") and row.get("browser") in (None, ENGINES[engine]), "Mismatched engine"
    )
    checks = TYPES[suite].CHECKS
    ids = row["checks"]
    require(ids == checks[: len(ids)], "Unrecognized step")
    if passed:
        require(
            ids == checks and row.get("browser") == ENGINES[engine] and not raw.get("boundary"),
            "Partial browser report",
        )
    else:
        row["next"] = checks[len(ids)] if len(ids) < len(checks) else "native-verification"
        if row["failure"] not in checks:
            row["failure"] = "unverified"
        if raw.get("kind") in ("assertion", "timeout", "exception"):
            row["kind"] = raw["kind"]
        if type(raw.get("line")) is int and 0 < raw["line"] <= 600:
            row["line"] = raw["line"]
        if raw.get("boundary"):
            row["boundary"] = boundary(raw["boundary"])
    row["native"] = native_counts(suite, case, facts, passed)
    if suite == "upload_switch" and "INT.uploadSwitch.held" in ids:
        row["uploadResponse"] = dict(status=201, size=20, edge="browser")
    return row


def binding(matrix, group, suite):
    pins = read_pins(ROOT / "integration/batches/007.json")
    public, _ = inputs_for(ROOT / "docs/acceptance/007", pins)
    src = context(matrix, pins)
    target, proof = checked_group(matrix, src, group)
    require(
        proof == public["groups"][group]
        and src[0]["branches"] == public["branches"]
        and src[1] == public["sources"]
        and src[2] == {k: public[k] for k in ("batch", "versions", "snapshot")},
        "Wrong 007 build",
    )
    files = projected(pins, suite, group)
    meta = dict(
        batch=public["batch"],
        pins=pins,
        group=group,
        suite=suite,
        run=proof["run"],
        web=proof["frontendSha256"],
        frontendFiles=proof["frontendFiles"],
        served=tls_files(target / "frontend/dist"),
        source="python-source" if group in "AB" else "rust-binary",
        service=pins["main"] if group in "AB" else proof["binarySha256"],
        fixtures={k: sha256(v).hexdigest() for k, v in files.items()},
        tools={k: digest(HERE / (k + ".py")) for k in (*SCRIPTS, suite)},
    )
    return src[0], target, files, meta


def all_inputs(suite):
    return product(delivery_switch.CASES if suite == "delivery_switch" else (None,), ENGINES, VIEWS)


def label(case, engine, view):
    return "-".join(filter(None, (case, engine, view)))


def read_folder(folder, meta, expected):
    require(folder == folder.resolve() and not folder.is_relative_to(ROOT), "Private logs only")
    report = json.loads((folder / "results.json").read_bytes())
    rows = report.pop("profiles")
    require(
        meta == report and rows and [(r["case"], r["engine"], r["view"]) for r in rows] == list(expected),
        "Wrong run or selection",
    )
    for row in rows:
        name = label(row["case"], row["engine"], row["view"])
        log = folder / (name + ".log")
        require(log == log.resolve() and digest(log) == row["log"], "Changed log")
        code = json.loads((folder / (name + ".exit")).read_bytes())
        data = receipt(log.read_text(), code, meta, row["case"], row["engine"])
        require(
            row == dict(engine=row["engine"], view=row["view"], case=row["case"], log=digest(log), **data),
            "Wrong receipt",
        )
    return rows


def execute(args, matrix, folder, version, target, files, meta, inputs):
    browsers = args.browsers.resolve(strict=True)
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, browsers, matrix, Path(sys.prefix))),
        "Use private storage and environment",
    )
    folder.mkdir(mode=0o700)
    result = []
    with TemporaryDirectory(dir=folder) as tmp:
        src, _ = paired.prepare(Path(tmp), target, version, args.group, matrix, browsers)
        base = src / "scripts/frontend_acceptance"
        install(base, files)
        rust = args.group in "CD"
        if rust:
            require(not (src / BINARY).exists(), "Candidate already staged")
            shutil.copy2(target / "backend/codex-rc", src / BINARY)
        for case, engine, view in inputs:
            name = label(case, engine, view)
            require(
                paired.manifest(src / "frontend/dist")["sha256"] == meta["web"]
                and all((base / k).read_bytes() == v for k, v in files.items())
                and (not rust or digest(src / BINARY) == meta["service"]),
                "Changed test assets",
            )
            cmd = command(args.suite, case, view)
            if rust:
                cmd.extend(["--rust-binary", BINARY])
            code = run_browser(src, browsers, folder, engine, name, cmd).returncode
            (folder / (name + ".exit")).write_text(str(code))
            raw = folder / (name + ".log")
            data = receipt(raw.read_text(), code, meta, case, engine)
            result.append(dict(engine=engine, view=view, case=case, log=digest(raw), **data))
            print(name, code, data["passed"], data.get("next"), flush=True)
    with (folder / "results.json").open("x") as out:
        print(json.dumps(dict(**meta, profiles=result), sort_keys=True, indent=2), file=out)
    return result


def run(args):
    os.umask(0o077)
    matrix = args.matrix.resolve(strict=True)
    folder = args.folder.absolute()
    version, target, files, meta = binding(matrix, args.group, args.suite)
    inputs = list(all_inputs(args.suite))
    if args.pilot:
        require(not args.repeat and not args.publish, "Pilot kept private")
        inputs = [inputs[0]]
    elif args.repeat:
        prior = read_folder(args.repeat.absolute(), meta, inputs)
        inputs = [p for p, r in zip(inputs, prior, strict=True) if not r["passed"]]
        require(inputs, "No previous failure")
    if not args.publish:
        execute(args, matrix, folder, version, target, files, meta, inputs)
    rows = read_folder(folder, meta, inputs)
    if args.publish:
        with args.publish.open("x") as out:
            print(json.dumps(dict(**meta, profiles=rows), sort_keys=True, indent=2), file=out)
    print(args.group, args.suite, sum(r["passed"] for r in rows), len(rows))
    return int(not args.publish and any(not r["passed"] for r in rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("group", choices=tuple("ABCD"))
    cli.add_argument("suite", choices=CASES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--pilot", action="store_true")
    cli.add_argument("--repeat", type=Path)
    cli.add_argument("--publish", type=Path)
    sys.exit(run(cli.parse_args()))
