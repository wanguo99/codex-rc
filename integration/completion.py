"""A only. Pair a synthetic terminal completion with two active browsers and a local provider spy."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins
from evidence import checked_group, context
from observations import inputs_for
import paired
from scripts.build.common import digest, require
from web_lab import run_browser

HERE = Path(__file__).parent
FIXTURES = ("completion_probe.py", "completion_pair.mjs")
CHECKS = [f"INT.completion.{label}" for label in ("scope", "waiting", "resolved", "dedup", "noAnswer")] + [
    "FE3.account.scope"
] * 2
EXPECTED = dict(completed=2, queued=1, posts=1, devices=3, foreground=2, webAnswers=0)


def receipts(data, code, engine, count):
    lines = data.splitlines()
    reports = [json.loads(l) for l in lines if l.startswith("{") and l.endswith("}")]
    facts = [json.loads(l.removeprefix("DELIVERY ")) for l in lines if l.startswith("DELIVERY ")]
    report = reports[0] if len(reports) == 1 else {}
    result = paired.summarize(report, code, engine, "A", "completion", count)
    require(all(x in CHECKS for x in result["checks"]), "Unexpected step")
    if result["passed"]:
        require(
            result["checks"] == CHECKS
            and facts == [EXPECTED]
            and all(type(v) is int for v in facts[0].values()),
            "Unverified terminal or notification delivery",
        )
        result["delivery"] = facts[0]
    else:
        if result["failure"] not in CHECKS:
            result["failure"] = "unverified"
        if type(report.get("line")) is int and 0 < report["line"] < 500:
            result["line"] = report["line"]
    return result


def tools():
    return {name: digest(HERE / name) for name in (*FIXTURES, Path(__file__).name, "paired.py", "web_lab.py")}


def run(args):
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
    pins = read_pins(ROOT / f"integration/batches/{args.batch}.json")
    public, _ = inputs_for(ROOT / f"docs/acceptance/{args.batch}", pins)
    src = context(matrix, pins)
    target, proof = checked_group(matrix, src, "A")
    require(
        proof == public["groups"]["A"]
        and src[0]["branches"] == public["branches"]
        and src[1] == public["sources"]
        and src[2] == {k: public[k] for k in ("batch", "versions", "snapshot")},
        "Wrong A build",
    )
    folder.mkdir(mode=0o700)
    report = dict(
        number=args.batch,
        batch=public["batch"],
        pins=pins,
        group="A",
        tools=tools(),
        scope="python-source",
        run=proof["run"],
        web=proof["frontendSha256"],
        profiles=[],
    )
    with TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        source, _ = paired.prepare(root, target, src[0], "A", matrix, browsers)
        scripts = source / "scripts/frontend_acceptance"
        for name in FIXTURES:
            path = scripts / name
            require(not path.exists(), "Unexpected fixture")
            shutil.copyfile(HERE / name, path)
        for engine, view in product(args.engines, args.views):
            label = engine + "-" + view
            command = [sys.executable, "-B", "-W", "error", "scripts/frontend_acceptance/completion_probe.py"]
            if view == "touch":
                command.append("--narrow")
            require(
                paired.manifest(source / "frontend/dist")["sha256"] == report["web"]
                and all(digest(scripts / f) == report["tools"][f] for f in FIXTURES),
                "Changed program or test",
            )
            status = run_browser(source, browsers, folder, engine, label, command)
            log = folder / (label + ".log")
            row = receipts(log.read_text(), status.returncode, engine, proof["frontendFiles"])
            print(label, row["exit"], row.get("failure"), flush=True)
            report["profiles"].append(dict(engine=engine, view=view, log=digest(log), **row))
    require(report["tools"] == tools(), "Tool drift")
    with (folder / "results.json").open("x") as dest:
        print(json.dumps(report, indent=2, sort_keys=True), file=dest)
    return int(any(not x["passed"] for x in report["profiles"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("batch", choices=("001", "007"))
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--engines", nargs="+", choices=paired.ENGINES, default=paired.ENGINES)
    p.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=("desktop", "touch"))
    args = p.parse_args()
    require(
        len(set(args.engines)) == len(args.engines) and len(set(args.views)) == len(args.views),
        "Duplicate profile",
    )
    raise SystemExit(run(args))
