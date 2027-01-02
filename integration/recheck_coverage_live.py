"""Check out-of-scope WSS frames against the two frozen Web bundles in synthetic workspaces."""

import argparse
import json
import os
from pathlib import Path
import sys

from baseline_profiles import ENGINES
from batch import ROOT, read_pins, require
from evidence import checked_group, context
from message_states import unique
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

PROBE = Path(__file__).with_suffix(".mjs")
STEPS = ["baseline", "W22-040", "W22-041", "W22-042", "W22-043", "W22-044", "no-actions"]
PREFIX = b"INT scope "


def parse(raw, engine, code):
    rows = []
    for line in raw.splitlines():
        if not line.startswith(PREFIX):
            continue
        r = json.loads(line[len(PREFIX) :], object_pairs_hook=unique)
        require(
            type(r) is dict and r.keys() == {"view", "engine", "checks", "version", "passed", "pageErrors"},
            "Unreviewed fixture fields",
        )
        require(
            len(rows) < 2
            and r["view"] == ("desktop", "touch")[len(rows)]
            and r["engine"] == engine
            and r["version"] in (None, ENGINES[engine])
            and type(r["pageErrors"]) is int
            and r["pageErrors"] >= 0
            and type(r["passed"]) is bool
            and type(r["checks"]) is list
            and r["checks"] == STEPS[: len(r["checks"])]
            and (not r["passed"] or (r["checks"] == STEPS and r["version"] and not r["pageErrors"])),
            "Incomplete or unexpected fixture checks",
        )
        rows.append(r)
    return dict(rows=rows, exit=code, passed=code == 0 and len(rows) == 2 and all(r["passed"] for r in rows))


def run(matrix, browsers, output, number="017"):
    require(number in ("017", "018"), "Unreviewed candidate")
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux virtual environment",
    )
    require(
        output.resolve() == output
        and not output.is_relative_to("/tmp")
        and all(not output.is_relative_to(root) for root in (browsers, matrix, Path(sys.prefix))),
        "Use a fresh private directory visible inside the network namespace",
    )
    require(not output.is_relative_to(ROOT) or output.is_relative_to(ROOT / ".local"), "Use private output")
    return execute(matrix, browsers, output, number)


def execute(matrix, browsers, output, number="017"):
    output.mkdir(mode=0o700)
    keys = [
        (g, "live-scope", engine, view) for g in "AB" for engine in ENGINES for view in ("desktop", "touch")
    ]
    journal = Journal(output, keys)
    with interruptible():
        try:
            journal.save("running")
            status = check(matrix, browsers, output, journal, number)
        except BaseException as exc:
            journal.data["exception"] = type(exc).__name__
            journal.failed = True
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
        return int(bool(status or journal.failed))


def check(matrix, browsers, output, journal, number):
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    public = json.loads((ROOT / f"docs/acceptance/{number}/matrix.json").read_text())
    src = context(matrix, pins)
    require(src[0]["batch"] == public["batch"], "Wrong matrix")
    report = dict(
        attempt=journal.run,
        pins=pins,
        batch=public["batch"],
        mode="workspace-fixture",
        serviceStarted=False,
        steps=STEPS,
        probe=digest(PROBE),
        runner=digest(Path(__file__)),
        groups={},
    )
    journal.data.update(pins=pins, batch=public["batch"], mode=report["mode"])
    for group in "AB":
        journal.phase = "prepare-" + group
        journal.save("running")
        target, proof = checked_group(matrix, src, group)
        require(public["groups"][group] == proof, "Wrong product")
        journal.data["groups"][group] = dict(run=proof["run"], web=proof["frontendSha256"])
        root = output / group
        source, dist = setup_web(root, matrix, pins, target, group)
        probe = source / "frontend/tests" / PROBE.name
        with probe.open("xb") as fp:
            fp.write(PROBE.read_bytes())
        results = {}
        report["groups"][group] = dict(run=proof["run"], web=proof["frontendSha256"], results=results)
        for engine in ENGINES:
            require(
                manifest(dist)["sha256"] == proof["frontendSha256"] and digest(probe) == report["probe"],
                "Changed inputs",
            )
            command = ["timeout", "--kill-after=10s", "90s", "node", f"frontend/tests/{probe.name}"]
            journal.phase = "browser"
            journal.save("running")
            key = (group, "live-scope", engine)
            journal.emit((*key, "desktop"), "started")
            code = run_browser(source, browsers, root, engine, engine, command).returncode
            log = root / f"{engine}.log"
            try:
                result = parse(log.read_bytes(), engine, code)
            except (ValueError, TypeError):
                result = dict(exit=code, passed=False, invalidReceipt=True)
            require(
                manifest(dist)["sha256"] == proof["frontendSha256"] and digest(probe) == report["probe"],
                "Changed inputs during run",
            )
            results[engine] = dict(log=digest(log), **result)
            journal.failed |= not result["passed"]
            for i, view in enumerate(("desktop", "touch")):
                item = (*key, view)
                if i >= len(result.get("rows", [])):
                    journal.emit(item, "no-report", exit=code)
                    continue
                row = result["rows"][i]
                journal.emit(
                    item,
                    "passed" if row["passed"] else "failed",
                    checks=row["checks"],
                    remaining=STEPS[len(row["checks"]) :],
                    pageErrors=row["pageErrors"],
                )
            print(group, engine, code, result["passed"], flush=True)
            with (root / f"{engine}.json").open("x") as f:
                print(json.dumps(results[engine], indent=2), file=f)
    report["passed"] = all(r["passed"] for g in report["groups"].values() for r in g["results"].values())
    with (output / "results.json").open("x") as f:
        print(json.dumps(report, indent=2), file=f)
    return int(not report["passed"])


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "browsers", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--batch", choices=("017", "018"), default="017")
    args = cli.parse_args()
    sys.exit(
        run(args.matrix.absolute(), args.browsers.resolve(strict=True), args.output.absolute(), args.batch)
    )
