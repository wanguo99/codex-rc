"""Exercise target scope changes against the verified B/D Web on the stock FE mock. No service or shell."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, require
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from terminal_review import ENGINES, inputs, mock_result, project, sandbox

NAMES = {
    "W23-038 remove both observations and one pending check on one target only": "W23-038",
    "W23-031 only an explicit check opens the next target after cancellation": "W23-031",
    "W23-014/015 retire one target menu and hidden pane on configuration": "W23-014",
    "W23-014/015 retire one target menu and hidden pane on account": "W23-015",
}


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
    require(len(args.engines) == len(set(args.engines)), "Repetition requires a separate run")
    pins, record, evidence = inputs(args.number, matrix)
    proof = record["groups"]["B"]
    web = matrix / "output" / proof["profile"] / "target/frontend/dist"
    require(proof["frontendSha256"] == record["groups"]["D"]["frontendSha256"], "Different Web")
    runner = Path(__file__).resolve()
    script = runner.with_suffix(".mjs")
    report = dict(
        number=args.number,
        batch=record["batch"],
        pins=pins,
        evidenceSha256=evidence,
        scope="browser-mock",
        serviceTested=False,
        webSha256=proof["frontendSha256"],
        cases=[],
        runner=digest(runner),
        common=digest(runner.with_name("terminal_review.py")),
        script=digest(script),
    )
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as temp:
        app = Path(temp) / "app"
        report["playwright"] = project(app, matrix, record, web)
        dest = app / "frontend/tests" / script.name
        require(not dest.exists(), "Unexpected fixture")
        shutil.copyfile(script, dest)
        for engine in args.engines:
            cmd = [
                "node",
                "--test",
                "--test-concurrency=1",
                "--test-reporter=tap",
                str(dest.relative_to(app)),
            ]
            proc = sandbox(output, [(app, "/app"), (browsers, "/browsers")], cmd, engine=engine, timeout=100)
            row = dict(
                engine=engine,
                view="desktop",
                exit=proc.returncode,
                stdout=sha256(proc.stdout).hexdigest(),
                stderr=sha256(proc.stderr).hexdigest(),
            )
            try:
                row.update(mock_result(proc, NAMES))
                for n in row["counts"].get("failedTests", []):
                    text = proc.stdout.decode().split(f"not ok {n} - ", 1)[1].split("\n# Subtest:", 1)[0]
                    row["failedLines"][list(NAMES.values())[n - 1]] = sorted(
                        {int(line) for line in re.findall(r"/terminal_review_scope\.mjs:(\d{1,3}):\d+", text)}
                    )
            except (KeyError, ValueError, TypeError):
                row.update(passed=False, kind="incomplete")
            with (output / (engine + ".json")).open("x") as f:
                print(json.dumps(row, sort_keys=True), file=f)
            report["cases"].append(row)
            print(engine, row["exit"], row["passed"], row.get("failedLines"), flush=True)
        require(
            manifest(app / "frontend/dist")["sha256"] == manifest(web)["sha256"] == report["webSha256"]
            and digest(runner) == report["runner"]
            and digest(runner.with_name("terminal_review.py")) == report["common"]
            and digest(script) == digest(dest) == report["script"],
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
    sys.exit(run(parser.parse_args()))
