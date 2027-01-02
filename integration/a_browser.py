"""Run focused original Web / Python scenarios against one immutable A build."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from evidence import checked_group, context
from observations import inputs_for
import paired
from rollup import tls_files
from scripts.build.common import digest
from web_lab import run_browser

HERE = Path(__file__).parent
VIEWS = ("desktop", "touch")


def checksums(name, fixtures):
    return {
        file: digest(HERE / file)
        for file in (*fixtures, name + ".py", "a_browser.py", "paired.py", "web_lab.py")
    }


def selection(args):
    for entries in (args.cases, args.engines, args.views):
        require(entries and len(set(entries)) == len(entries), "Duplicate or empty profile")
    return product(args.cases, args.engines, args.views)


def command(name, case, view):
    require(re.fullmatch("[a-z_]+", name) and view in VIEWS, "Unknown test")
    cmd = [sys.executable, "-B", "-W", "error", f"scripts/frontend_acceptance/{name}_probe.py"]
    if case is not None:
        require(re.fullmatch("[a-z][a-z0-9-]*", case), "Unknown test case")
        cmd.extend(["--case", case])
    if view == "touch":
        cmd.append("--narrow")
    return cmd


def verify_group(matrix, number):
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    public, _ = inputs_for(ROOT / f"docs/acceptance/{number}", pins)
    src = context(matrix, pins)
    target, proof = checked_group(matrix, src, "A")
    require(
        proof == public["groups"]["A"]
        and src[0]["branches"] == public["branches"]
        and src[1] == public["sources"]
        and src[2] == {k: public[k] for k in ("batch", "versions", "snapshot")},
        "Wrong A build",
    )
    return pins, public, src[0], target, proof


def verified_response(data, served, passed):
    reports = [json.loads(line) for line in data.splitlines() if line.startswith("{") and line.endswith("}")]
    require(len(reports) <= 1 and (reports or not passed), "Wrong number of browser receipts")
    if reports:
        require(all(reports[0].get(key) == value for key, value in served.items()), "Different HTTPS assets")


def run(args, name, receipts, fixtures):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use unprivileged venv")
    folder = args.folder.absolute()
    browsers = args.browsers.resolve(strict=True)
    matrix = args.matrix.resolve(strict=True)
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix))),
        "Use a new private directory",
    )
    profiles = selection(args)
    pins, public, source_manifest, target, proof = verify_group(matrix, args.batch)
    report = dict(
        number=args.batch,
        batch=public["batch"],
        pins=pins,
        group="A",
        tools=checksums(name, fixtures),
        scope="python-source",
        run=proof["run"],
        web=proof["frontendSha256"],
        served=tls_files(target / "frontend/dist"),
        profiles=[],
    )
    folder.mkdir(mode=0o700)
    with TemporaryDirectory(dir=folder) as temp:
        source, _ = paired.prepare(Path(temp), target, source_manifest, "A", matrix, browsers)
        scripts = source / "scripts/frontend_acceptance"
        for file in fixtures:
            path = scripts / file
            require(not path.exists() and path.parent == scripts, "Unexpected fixture")
            shutil.copyfile(HERE / file, path)
        for case, engine, view in profiles:
            cmd = command(name, case, view)
            label = "-".join(filter(None, (case, engine, view)))
            require(
                paired.manifest(source / "frontend/dist")["sha256"] == report["web"]
                and all(digest(scripts / f) == report["tools"][f] for f in fixtures),
                "Changed program or test",
            )
            result = run_browser(source, browsers, folder, engine, label, cmd)
            log = folder / (label + ".log")
            data = log.read_text()
            row = receipts(data, result.returncode, engine, proof["frontendFiles"], case)
            verified_response(data, report["served"], row["passed"])
            require(
                type(row["passed"]) is bool
                and row["exit"] == result.returncode
                and (not row["passed"] or (result.returncode == 0 and row["assets"] and row["checks"])),
                "Inconsistent browser result",
            )
            print(label, row["exit"], row["passed"], row.get("failure"), flush=True)
            report["profiles"].append(dict(engine=engine, view=view, case=case, log=digest(log), **row))
    require(report["tools"] == checksums(name, fixtures), "Tool drift")
    with (folder / "results.json").open("x") as dest:
        print(json.dumps(report, indent=2, sort_keys=True), file=dest)
    return int(any(not row["passed"] for row in report["profiles"]))


def main(name, description, receipts, *, cases=(), extra=()):
    cli = argparse.ArgumentParser(description=description, allow_abbrev=False)
    cli.add_argument("batch", choices=("001", "007"))
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--engines", nargs="+", choices=paired.ENGINES, default=("chromium",))
    cli.add_argument("--views", nargs="+", choices=VIEWS, default=VIEWS)
    if cases:
        cli.add_argument("--cases", nargs="+", choices=cases, default=cases)
    else:
        cli.set_defaults(cases=(None,))
    return run(cli.parse_args(), name, receipts, (name + "_probe.py", name + "_pair.mjs", *extra))
