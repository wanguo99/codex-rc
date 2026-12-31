"""Compare the attested 018 and 019 B pages in one frozen synthetic workspace fixture."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from uuid import uuid4

from batch import ROOT, FE, read_pins, require
from browser_shutdown import stage
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

PINS = {
    "018": (
        "9991ede4fcd2a1ff8175fb5d91ca54662adff7d3f4a083712e45896936c7ab85",
        "6a8307a74bd44900a0c20c5c0cc4cd73",
    ),
    "019": (
        "ce0a12bf57504a7869d82be6422b74775e35dd3c741e11a790af4fcbef36635f",
        "ff23fea8d6d2488abcb3e72a2455af0f",
    ),
}
SIZES = [
    (320, 450, "touch"),
    (640, 360, "touch"),
    (844, 390, "touch"),
    (761, 460, "mouse"),
    (1024, 480, "mouse"),
    (390, 844, "touch"),
    (1280, 800, "mouse"),
]
ENGINES = ("chromium", "webkit", "firefox")
SCRIPT = Path(__file__).with_suffix(".mjs")


def selected(number):
    expected, _ = PINS[number]
    pin = ROOT / f"integration/batches/{number}.json"
    require(digest(pin) == expected, "Check matrix pin")
    return read_pins(pin)


def inputs(engine, mode):
    if mode == "boundary":
        return [("boundary", *SIZES[4])]
    if mode == "tab":
        return [("tab", *size) for size in SIZES]
    if mode == "late":
        return [("late", *SIZES[n]) for n in [0, 3]]
    if mode == "pilot":
        return [("motion", *SIZES[n]) for n in [0, 3]]
    if mode == "immediate":
        require(engine == "chromium", "Immediate tap uses Chromium touch input")
        return [("immediate", *SIZES[n]) for n in (0, 1, 5)]
    if mode == "timing":
        return [("limits", *SIZES[4]), ("idle", *SIZES[6])]
    require(mode == "motion", "Unknown layout selection")
    return [("motion", *size) for size in SIZES]


def read(args, engine, key, lines, code):
    mode, w, h, kind = key
    payload = [json.loads(line) for line in lines if line.startswith(b'{"engine":')]
    if not payload:
        require(code != 0, "Missing successful report")
        return dict(
            engine=engine,
            mode=mode,
            width=w,
            height=h,
            touch=kind == "touch",
            checks=[],
            passed=False,
            phase="setup",
            reason="no-report",
        )
    (row,) = payload
    require(
        row["engine"] == engine
        and row["mode"] == mode
        and row["width"] == w
        and row["height"] == h
        and row["touch"] == (kind == "touch")
        and row["finger"] == (kind == "touch" and engine == "chromium")
        and row["passed"] == (code == 0)
        and re.fullmatch("[0-9.]+", row["browser"])
        and len(set(row["checks"])) == len(row["checks"]),
        "Changed layout measurement",
    )
    require(
        all(re.fullmatch("[A-Za-z0-9-]+", tag) for tag in [row["phase"], *row["checks"]]), "Unexpected label"
    )
    if row["passed"]:
        checks = ["noOverlap", "usableTrack"]
        if mode == "limits":
            checks += ["height89", "height90"]
        elif mode == "boundary":
            checks += ["height89", "height90", "height91"]
        elif mode == "late":
            checks += ["unseen", "beforeResponse", "unreadCleared", "lateReply"]
        elif mode == "idle":
            checks += ["idle", "return", "focusRetained"]
        else:
            if mode != "immediate":
                checks += ["tap"] if row["touch"] else ["secondaryIgnored", "point"]
            checks += ["touchDrag" if row["finger"] else "mouseDrag", "released"]
            if mode == "tab":
                checks += ["directSeek", "tab"]
            if mode != "immediate":
                checks.append("keyboard")
            checks += ["startHit", "atStart", "latestHit", "follow"]
        require(
            row["checks"] == checks + ["banner", "noMutation"]
            and row["errors"] == 0
            and row["writes"] == [0, 0, 0, 0]
            and row["phase"] == "complete",
            "Partial navigation",
        )
        require(
            all(
                row[name]["h"] >= 40 and row[name]["hit"] == [True] * 3
                for name in ("start", "latest", "slider")
            ),
            "Small or obscured target",
        )
    return row


def run(args):
    os.umask(0o077)
    matrix = args.matrix.resolve(strict=True)
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    output = args.output.absolute()
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and output == output.resolve()
        and output.parent.stat().st_mode & 0o077 == 0
        and not output.is_relative_to(matrix)
        and output.is_relative_to(ROOT / ".local"),
        "Use a private directory under .local and a locked venv",
    )
    source = context(matrix, selected(args.number))
    target, proof = checked_group(matrix, source, "B")
    require(source[0]["batch"] == PINS[args.number][1], "Different assembly")
    published = ROOT / f"docs/acceptance/{args.number}/matrix.json"
    if published.is_file():
        pub = json.loads(published.read_bytes())
        require(pub["batch"] == source[0]["batch"] and pub["groups"]["B"] == proof, "Different public matrix")
    suite = [(engine, key) for engine in args.engines for key in inputs(engine, args.mode)]
    require(suite and len(set(suite)) == len(suite), "Empty or duplicate input")
    output.mkdir()
    provenance = dict(
        group="B",
        candidate=args.number,
        frontend=selected(args.number)[FE],
        fixture=selected("019")[FE],
        batch=source[0]["batch"],
        run=proof["run"],
        web=proof["frontendSha256"],
        runner=digest(Path(__file__)),
        probe=digest(SCRIPT),
        attempt=uuid4().hex,
    )
    (output / "inputs.json").write_text(json.dumps(dict(provenance, inputs=suite)))
    failed = 0
    with TemporaryDirectory(dir=output) as temp, (output / "results.jsonl").open("x") as results:
        # Keep both sets of browser data, selectors and API responses identical.
        src = stage(Path(temp), target, matrix, selected("019"))
        dest = src / "rust-frontend/tests" / SCRIPT.name
        require(not dest.exists(), "Fixture name collision")
        shutil.copyfile(SCRIPT, dest)
        for engine, key in suite:
            mode, w, h, kind = key
            label = f"{engine}-{mode}-{w}-{h}-{kind}"
            require(
                digest(dest) == provenance["probe"]
                and manifest(src / "rust-frontend/dist")["sha256"] == proof["frontendSha256"],
                "Modified web or controller",
            )
            start = monotonic_ns()
            code = run_browser(
                src,
                browsers,
                output,
                engine,
                label,
                ["node", str(dest.relative_to(src)), mode, str(w), str(h), kind],
            ).returncode
            log = output / (label + ".log")
            row = read(args, engine, key, log.read_bytes().splitlines(), code)
            elapsed = (monotonic_ns() - start) // 1000000
            row.update(provenance, elapsedMs=elapsed, exit=code, log=digest(log))
            print(json.dumps(row, separators=(",", ":")), file=results, flush=True)
            print(label, row["phase"], flush=True)
            failed += not row["passed"]
    return int(failed > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("number", choices=tuple(PINS))
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--engines", choices=ENGINES, nargs="+", default=ENGINES)
    parser.add_argument(
        "--mode",
        choices=("pilot", "motion", "timing", "immediate", "tab", "late", "boundary"),
        default="motion",
    )
    raise SystemExit(run(parser.parse_args()))
