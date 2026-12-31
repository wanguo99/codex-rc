"""Compare fixed WebKit assets with identical 019 synthetic layout and scroll inputs."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import ROOT, require
from candidate_controls import bound
from evidence import checked_group, context
from priority_018_web import outcome
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from target_019_layout import PINS, selected
from web_lab import setup_web, run_browser

TARGETS = [("018", "A"), ("019", "A"), ("019", "C")]
SCRIPTS = {
    "commercial-ui/composer.test": "2d8fda783f4bb294bb3f75978ea53b058249af3022ab2527034ecc9a7d935176",
    "workspace/reading": "7c9a7e4b714c8ab34e487b41f0dd69bf0fd5732b3dc642f8ca76b6f166e480f6",
}
SUITES = {
    "commercial-ui/composer.test": ["a file read cannot reach another selected thread or send a message"],
    "workspace/reading": [
        "INT-059: a layout clamp after returning to latest is not a second scroll gesture",
        "INT-059: a lazy history thumbnail keeps its space when jumping back to live messages",
    ],
}
counts = bound(outcome, SUITES=SUITES)


def record(name, text, code):
    """Publish only numeric assertion differences from the reviewed negative controls."""
    report = counts(name, text, code)
    if code:
        pairs = re.findall(r"^\s*expected: (-?[\d.]+)\s*\n\s*actual: (-?[\d.]+)\s*$", text, re.M)
        report["numbers"] = [[float(a), float(b)] for a, b in pairs]
        data = re.findall(
            r"(\{\"before\":[-\d.]+,\"initial\":[-\d.]+,\"clamp\":[-\d.]+,\"pending\":[-\d.]+,\"after\":[-\d.]+\})",
            text,
        )
        if data:
            report["geometry"] = json.loads(data[0])
    return report


def run(matrix18, matrix19, output):
    os.umask(0o077)
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use locked venv")
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.parent.stat().st_mode & 0o077
        and not any(output.is_relative_to(p) for p in (matrix18, matrix19)),
        "Private only",
    )
    output.mkdir()
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    attempt = uuid4().hex
    failed = False
    with (output / "results.jsonl").open("x") as sink:
        for number, group in TARGETS:
            matrix = matrix19 if number == "019" else matrix18
            src = context(matrix, selected(number))
            target, proof = checked_group(matrix, src, group)
            public = json.loads((ROOT / f"docs/acceptance/{number}/matrix.json").read_bytes())
            require(
                src[0]["batch"] == PINS[number][1] == public["batch"] and public["groups"][group] == proof,
                "Wrong assembly",
            )
            with TemporaryDirectory(dir=output) as temp:
                source, dist = setup_web(Path(temp) / "lab", matrix19, selected("019"), target, group)
                for name, cases in SUITES.items():
                    path = f"frontend/tests/{name}.mjs"
                    require(
                        digest(source / path) == SCRIPTS[name]
                        and manifest(dist)["sha256"] == proof["frontendSha256"],
                        "Changed script or Web",
                    )
                    label = number + group + "-" + name.split("/")[-1]
                    pattern = "^(?:" + "|".join(map(re.escape, cases)) + ")$"
                    cmd = ["node", "--test", "--test-concurrency=1", "--test-name-pattern=" + pattern, path]
                    code = run_browser(source, browsers, output, "webkit", label, cmd).returncode
                    log = output / (label + ".log")
                    result = dict(
                        attempt=attempt,
                        engine="webkit",
                        candidate=number,
                        group=group,
                        batch=src[0]["batch"],
                        run=proof["run"],
                        web=proof["frontendSha256"],
                        fixture=selected("019")["main"],
                        runner=digest(Path(__file__)),
                        suite=name,
                        script=SCRIPTS[name],
                        log=digest(log),
                        exit=code,
                        tap=record(name, log.read_text(), code),
                    )
                    print(json.dumps(result, separators=(",", ":")), file=sink, flush=True)
                    print(label, code, flush=True)
                    failed |= code != 0
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("matrix18", "matrix19", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    raise SystemExit(
        run(args.matrix18.resolve(strict=True), args.matrix19.resolve(strict=True), args.output.absolute())
    )
