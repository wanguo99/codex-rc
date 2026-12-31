"""Replay the original 019 W18-712 check and the approved H091 decision on a single 022 page."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from batch import FE, ROOT, git, read_pins, require
import browser_shutdown
from candidate_controls import bound
import decision_069 as decision
from evidence import checked_group, context
from goal_flows import replace_once
from message_states import unique
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

PINS = ROOT / "integration/batches/022.json"
PIN_SHA = "4935aaef69753f56d83ac39f60a677416507d4cb456d2463abcd7afee4640117"
BATCH = "2b450a0e0c374e45ac153ccc2fc7f278"
CONTROL = "5abb6481a0b5ccc375937bb6e5a008a62ea3367b1fb98177e53c83ffb3e5ffaa"
PRIOR = "eb6ad187cf9ee05962ce700911caafaeb5667087577a8ff7647302505df41d16"
FILES = (
    "package-lock.json",
    "tests/fixture-browser.mjs",
    "tests/fixture-deployment.mjs",
    "tests/session-filter.mjs",
    "tests/session-inspection.mjs",
    "tests/workspace/fixture.mjs",
    "tests/workspace/fixture-assets.mjs",
    "tests/workspace/login.mjs",
)
CASES = ("503", "404", "original")


def scripts():
    # Both pages use the 022 frontend's fixed W18-712 input with their own fixture and login helpers.
    require(digest(PINS) == PIN_SHA and digest(Path(decision.__file__)) == PRIOR, "Changed 022 controls")
    original = bound(decision.old.scripts, web=SimpleNamespace(PINS=PINS))
    adapter = SimpleNamespace(__file__=decision.old.__file__, scripts=original)
    probes = dict(original=original()["original"], **bound(decision.scripts, old=adapter)())
    require(sha256(probes["control"]).hexdigest() == CONTROL, "Changed 019 H091 input")
    return probes


def inputs(group):
    require(group in ("A", "B"), "Only 022 A/B pages")
    return [(group, name, "chromium", "mixed") for name in CASES]


def source(matrix, group):
    inputs(group)
    require(digest(PINS) == PIN_SHA, "Wrong 022 pins")
    pins = read_pins(PINS)
    frame = context(matrix, pins)
    require(frame[0]["batch"] == BATCH, "Unexpected 022 batch")
    target, proof = checked_group(matrix, frame, group)
    tree = pins["main"] + ":frontend/" if group == "A" else pins[FE] + ":rust-frontend/"
    return target, dict(
        pins=pins,
        batch=BATCH,
        versions=digest(matrix / "versions.json"),
        groups={group: {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}},
        runner=digest(Path(__file__)),
        decision=PRIOR,
        base=decision.BASE,
        fixtures={f: sha256(git(ROOT, "show", tree + f)).hexdigest() for f in FILES},
        serviceStarted=False,
    )


def parse(name, text, code):
    require(name in CASES and type(code) is int and code in (0, 1), "Wrong test status")
    require(re.findall(r"^1\.\.(\d+)$", text, re.M) == ["2"], "Incomplete TAP")
    if name == "original":
        return decision.old.parse(name, text, code)
    pairs = re.findall(r"^# (DETAIL|H091) (.+)$", text, re.M)
    require([k for k, _ in pairs] == ["DETAIL", "H091"] * 2, "Changed trace order")
    for _, raw in pairs:
        json.loads(raw, object_pairs_hook=unique)
    return decision.parse(name, text, code)


def receipt(folder, name, code):
    log = folder / (name + ".log")
    require(log == log.resolve(), "Linked raw output")
    text = log.read_text()
    data = parse(name, text, code)
    if code:
        data["lines"] = [int(s) for s in re.findall(r"h091-(?:original|control)\.mjs:(\d+):\d+\)", text)]
    return dict(data, log=digest(log), exit=code, script=decision.old.SHA if name == "original" else CONTROL)


def execute(matrix, folder, browsers, journal):
    group = journal.keys[0][0]
    probes = scripts()
    target, meta = source(matrix, group)
    journal.data.update(meta)
    journal.phase = "prepare"
    journal.save("running")
    web = meta["groups"][group]["frontendSha256"]
    # The shared isolated installer places either extracted tree under rust-frontend.
    setup = replace_once(browser_shutdown.STAGE, 'target, "B")', f'target, "{group}")')
    stage = bound(browser_shutdown.stage, STAGE=setup)
    with TemporaryDirectory(dir=folder) as tmp:
        src = stage(Path(tmp), target, matrix, meta["pins"])
        root = src / "rust-frontend"
        require(all(digest(root / f) == sha for f, sha in meta["fixtures"].items()), "Changed page fixtures")
        tests = root / "tests/workspace"
        for key, body in probes.items():
            with (tests / f"h091-{key}.mjs").open("xb") as stream:
                stream.write(body)
        for key in journal.keys:
            _, name, engine, _ = key
            journal.phase = "probe"
            journal.emit(key, "started")
            kind = "original" if name == "original" else "control"
            script = tests / f"h091-{kind}.mjs"
            require(
                manifest(root / "dist")["sha256"] == web and script.read_bytes() == probes[kind],
                "Changed page or probe",
            )
            titles = "|".join(map(re.escape, decision.old.SUITES[name]))
            cmd = [
                "node",
                "--test",
                "--test-reporter=tap",
                "--test-concurrency=1",
                "--test-name-pattern=^(?:" + titles + ")$",
                str(script),
            ]
            run = run_browser(src, browsers, folder, engine, name, cmd)
            try:
                result = receipt(folder, name, run.returncode)
            except (ValueError, TypeError, KeyError):
                result = dict(
                    state="invalid-report", exit=run.returncode, log=digest(folder / (name + ".log"))
                )
            journal.emit(key, **result)
            print(group, name, result["state"], flush=True)
        require(manifest(root / "dist")["sha256"] == web, "Web changed after probe")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("A", "B"))
    args = parser.parse_args()
    run = bound(decision.web.run, inputs=lambda _: inputs(args.group), execute=execute)
    raise SystemExit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            (Path.home() / ".cache/ms-playwright").resolve(strict=True),
            ["chromium"],
        )
    )
