"""Replay the unchanged FE terminal pairs with the matrix Web and stock Python service on loopback."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, require
from prepare_matrix import extract
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from terminal_review import ENGINES, VIEWS, inputs, project, sandbox

SUITES = ("menu", "inspect", "authority")
PAIR = "scripts/frontend_acceptance/terminal_"


def labels(name, view):
    if name == "authority":
        return [(115, 21), (116, 40), (130, 66)]
    if name == "inspect":
        return [(372, 139), (373, 139), (374, 139), (329, 152), (33, 161)]
    common = [(358, 205), (362, 49), (368, 85), (29, 113), (30, 126)]
    if view == "touch":
        return [(363, 27), *common, (364, 135), (369, 176)]
    return [*common, (365, 135), (366, 146), (369, 176)]


def summarize(proc, name, engine, view, tls):
    data = json.loads(proc.stdout)
    require(
        data["engine"] == engine
        and data["backend"] == "python"
        and proc.returncode in (0, 1)
        and all(data[k] == v for k, v in tls.items()),
        "Expected fixed Python service assets",
    )
    touch = view == "touch"
    tags = [*labels(name, view), (None, 75)]
    checked = []
    for actual, (code, line) in zip(data["checks"], tags):
        file = f"{PAIR}{name}_pair.mjs" if code else "scripts/frontend_acceptance/registry_fixture.mjs"
        require(
            actual["id"] == (f"W23-{code:03d}" if code else "FE3.account.scope")
            and actual["input"] == ("touch" if touch else "mouse")
            and actual["viewport"] == (dict(width=390, height=844) if touch else dict(width=1360, height=840))
            and actual["check"] == f"{file}:{line}",
            "Unexpected assertion source",
        )
        checked.append(dict(id=actual["id"], line=line))
    require(len(checked) == len(data["checks"]), "Extra checks")
    passed = proc.returncode == 0
    require(
        not passed or (not data.get("failed") and len(checked) == len(tags) and not proc.stderr),
        "Incomplete controlled browser checks",
    )
    result = dict(passed=passed, checks=checked, verifiedHttps=True)
    if not passed:
        if data.get("kind") in ("exception", "assertion", "timeout") and type(data.get("line")) is int:
            result.update(kind=data["kind"], line=data["line"])
        else:
            result.update(kind="driver")
    return result


def run(args):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use ordinary isolated venv")
    output = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    require(
        output == output.resolve()
        and not any(output.is_relative_to(x) for x in (ROOT, matrix, browsers, Path(sys.prefix))),
        "Use a private fresh output",
    )
    for selection in (args.engines, args.views, args.suites):
        require(len(selection) == len(set(selection)), "Repetition requires a separate run")
    pins, record, evidence = inputs(args.number, matrix)
    proof = record["groups"]["B"]
    web = matrix / "output" / proof["profile"] / "target/frontend/dist"
    runner = Path(__file__).resolve()
    report = dict(
        number=args.number,
        batch=record["batch"],
        group="B",
        run=proof["run"],
        pins=pins,
        evidenceSha256=evidence,
        scope="python-service-memory-terminal",
        serviceBinaryTested=False,
        webSha256=proof["frontendSha256"],
        served=tls_files(web),
        cases=[],
        runner=digest(runner),
        common=digest(runner.with_name("terminal_review.py")),
    )
    require(
        report["served"]["publicFiles"] + sum(report["served"]["compressedFiles"].values())
        == proof["frontendFiles"],
        "Incomplete assets",
    )
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as temp:
        app = Path(temp) / "app"
        report["playwright"] = project(app, matrix, record, web)
        extract(ROOT, pins[FE], app, ("scripts", "tests"))
        extract(ROOT, pins["main"], app, ("backend",))
        report["pairs"] = {
            name + "." + suffix: digest(app / f"{PAIR}{name}_pair.{suffix}")
            for name in args.suites
            for suffix in ("py", "mjs")
        }
        mounts = [(app, "/app"), (browsers, "/browsers"), (Path(sys.prefix), "/lab-venv")]
        for engine in args.engines:
            for view in args.views:
                for name in args.suites:
                    cmd = [
                        "/lab-venv/bin/python",
                        "-B",
                        "-W",
                        "error",
                        f"{PAIR}{name}_pair.py",
                        "--simulation",
                    ]
                    if view == "touch":
                        cmd.append("--narrow")
                    proc = sandbox(output, mounts, cmd, engine=engine, timeout=145)
                    label = f"{name}-{engine}-{view}"
                    row = dict(
                        engine=engine,
                        view=view,
                        pair=name,
                        exit=proc.returncode,
                        stdout=sha256(proc.stdout).hexdigest(),
                        stderr=sha256(proc.stderr).hexdigest(),
                    )
                    try:
                        row.update(summarize(proc, name, engine, view, report["served"]))
                    except (KeyError, ValueError, TypeError):
                        row.update(passed=False, kind="incomplete")
                    with (output / (label + ".json")).open("x") as f:
                        print(json.dumps(row, sort_keys=True), file=f)
                    report["cases"].append(row)
                    print(
                        label,
                        row["exit"],
                        row["passed"],
                        len(row.get("checks", [])),
                        row.get("kind"),
                        flush=True,
                    )
        require(
            manifest(app / "frontend/dist")["sha256"] == manifest(web)["sha256"] == report["webSha256"]
            and digest(runner) == report["runner"]
            and digest(runner.with_name("terminal_review.py")) == report["common"],
            "Changed inputs",
        )
    with (output / "report.json").open("x") as file:
        print(json.dumps(report, sort_keys=True, indent=2), file=file)
    return int(any(not row["passed"] for row in report["cases"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("number")
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--engines", choices=ENGINES, nargs="+", default=ENGINES)
    parser.add_argument("--views", choices=VIEWS, nargs="+", default=VIEWS)
    parser.add_argument("--suites", choices=SUITES, nargs="+", default=SUITES)
    sys.exit(run(parser.parse_args()))
