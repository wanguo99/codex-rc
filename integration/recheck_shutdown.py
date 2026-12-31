"""INT-057. Exercise the paired login and terminal shutdown using the pinned Python service."""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, require, read_pins
from evidence import context, checked_group
from scripts.build.common import digest
from scripts.build.artifacts import manifest
from web_lab import setup_web, run_browser


def run(matrix, output):
    os.umask(0o077)
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use the isolated runtime")
    require(
        output == output.resolve()
        and not output.is_relative_to(matrix)
        and not output.is_relative_to("/tmp"),
        "Use a new directory outside the matrix and visible to bwrap",
    )
    pins = read_pins(ROOT / "integration/batches/017.json")
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "B")
    public = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_text())
    require(source[0]["batch"] == public["batch"] and proof == public["groups"]["B"], "Expected 017 B")
    output.mkdir(mode=0o700)
    command = [
        "/usr/bin/env",
        "RC_TEST_FRONTEND=rust-frontend",
        "WEB_VARIANT=rust-frontend",
        "BACKEND_VARIANT=backend",
        "RC_TIMELINE_HEAP=1",
        "PYTHONPATH=backend",
        sys.executable,
        "-B",
        "-W",
        "error",
        "scripts/test-shared-login.py",
        "--terminal",
    ]
    failed = False
    with (output / "observations.jsonl").open("x") as stream:
        for number in (1, 2):
            with TemporaryDirectory(dir=output) as tmp:
                src, dist = setup_web(Path(tmp) / "stage", matrix, pins, target, "B")
                web = src / "rust-frontend"
                dist.parent.rename(web)
                require(manifest(web / "dist")["sha256"] == proof["frontendSha256"], "Web changed")
                label = f"trial-{number}"
                code = run_browser(
                    src, Path.home() / ".cache/ms-playwright", output, "chromium", label, command
                ).returncode
                log = output / (label + ".log")
                print(
                    json.dumps(
                        dict(
                            batch=public["batch"],
                            run=proof["run"],
                            trial=number,
                            exit=code,
                            log=digest(log),
                            driver=digest(src / "scripts/test-shared-login.py"),
                            web=proof["frontendSha256"],
                        )
                    ),
                    file=stream,
                    flush=True,
                )
                failed |= code != 0
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.exit(run(args.matrix.resolve(strict=True), args.output.absolute()))
