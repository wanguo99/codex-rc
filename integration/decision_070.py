"""019 INT-070. Independent original and replacement pages with held loopback H101 replies."""

import argparse
import json
import os
from pathlib import Path
import sys

from batch import ROOT, require
from evidence import checked_group, context
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from target_019_layout import PINS, selected
from web_lab import run_browser, setup_web

SCRIPT = Path(__file__).with_suffix(".mjs")
PUBLIC = ROOT / "docs/acceptance/019/matrix.json"
JOBS = ("forbidden", "unavailable", "network")
ENGINES = ("chromium", "firefox", "webkit")
FOLDER = Path("frontend/tests/workspace")


def execute(matrix, folder, browsers, journal):
    pins = selected("019")
    src = context(matrix, pins)
    public = json.loads(PUBLIC.read_bytes())
    require(src[0]["batch"] == public["batch"] == PINS["019"][1], "Wrong batch")
    journal.data.update(
        pins=pins,
        batch=public["batch"],
        runner=digest(Path(__file__)),
        script=digest(SCRIPT),
        serviceStarted=False,
    )
    labs = {}
    for key in journal.keys:
        g, job, engine, view = key
        if g not in labs:
            journal.phase = "prepare"
            target, proof = checked_group(matrix, src, g)
            require(proof == public["groups"][g], "Wrong Web or run")
            base, dist = setup_web(folder / g, matrix, pins, target, g)
            script = base / FOLDER / SCRIPT.name
            with script.open("xb") as out:
                out.write(SCRIPT.read_bytes())
            files = {
                name: digest(script.parent / name)
                for name in ("fixture.mjs", "login.mjs", "fixture-assets.mjs")
            }
            journal.data["groups"][g] = dict(run=proof["run"], web=proof["frontendSha256"], fixtures=files)
            labs[g] = (base, dist, script, proof)
            journal.save("running")
        base, dist, script, proof = labs[g]
        label = "-".join(key)
        journal.phase = "browser"
        journal.emit(key, "started")

        def verify():
            require(
                digest(script) == journal.data["script"]
                and manifest(dist)["sha256"] == proof["frontendSha256"],
                "Changed script or page",
            )

        verify()
        code = run_browser(
            base, browsers, folder, engine, label, ["node", str(FOLDER / SCRIPT.name), view]
        ).returncode
        verify()
        log = folder / (label + ".log")
        fields = dict(exit=code, logSha256=digest(log))
        try:
            rows = [
                json.loads(line) for line in log.read_bytes().splitlines() if line.startswith(b'{"kind":')
            ]
            require(
                [r["kind"] for r in rows] == list(JOBS)
                and all(r["view"] == view for r in rows)
                and (not code) == all(r["passed"] for r in rows),
                "Missing terminal result",
            )
        except (KeyError, TypeError, ValueError):
            journal.emit(key, "invalid-report", **fields)
        else:
            journal.emit(key, "passed" if not code else "failed", **fields)
        print(label, code, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--engines", nargs="+", choices=ENGINES, default=["chromium"])
    cli.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop"])
    args = cli.parse_args()
    os.umask(0o077)
    folder = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    require(
        sys.prefix != sys.base_prefix and sys.platform == "linux" and __debug__ and os.geteuid(),
        "Private Linux venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and not folder.parent.stat().st_mode & 0o077,
        "Choose private output",
    )
    keys = [
        (group, "upload", engine, view) for engine in args.engines for view in args.views for group in "AB"
    ]
    require(len(set(keys)) == len(keys), "Repeated input")
    folder.mkdir()
    journal = Journal(folder, keys)
    with interruptible():
        try:
            execute(matrix, folder, (Path.home() / ".cache/ms-playwright").resolve(strict=True), journal)
        except BaseException as exc:
            journal.failed = True
            journal.data["exception"] = type(exc).__name__
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    raise SystemExit(main())
