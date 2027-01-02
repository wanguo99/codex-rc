"""021 B. Run selected, unmodified frontend tests on verified assets or isolated domain source."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from candidate_controls import bound
from evidence import checked_group, context
from paired import ENGINES
from priority_018_web import outcome
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import target_019_web
from web_lab import run_browser

PINS = ROOT / "integration/batches/021.json"
PINS_SHA = "36fcd157fefad5bbe4c01a0d948606fa5bf453886d2d03e98241abfd5e96dc67"
PRODUCT = "5e171cf3fdb9611659f601d4475c4cf67cd09461"
BATCH = "3f271fe1055a4476a0ba22fd4f73f9f6"
WEB = "rust-frontend/"
TEST = WEB + "tests/"
SCRIPTS = {
    "040": "session-list-store.mjs",
    "016": "workspace/connection-diagnostics.mjs",
    "042": "commercial-ui/receipts.test.mjs",
    "029": "fe13/layout-upload.test.mjs",
    "059": "workspace/reading.mjs",
    "account": "fe13/order-account.test.mjs",
    "062": "fe13/access-terminal.test.mjs",
}
SUITES = {
    "040": [
        "W09-226–238: invalid H114 receipts publish no partial ranks and refresh only participating scopes",
        "INT-040 W09-241 a save coalesces newer catalog markers without replaying the edit",
        *(
            "INT-040 W09-226/227 invalid ranks reconcile each delivered marker once · " + case
            for case in ("failed read", "changed during read", "retired")
        ),
        *(
            "W09-097/226 H114 recovery remembers only the marker observed at H073 dispatch · " + when
            for when in ("known", "before read", "during read", "after read", "other epoch", "no marker")
        ),
    ],
    "016": [
        "INT-016 W06-174/177 imported offline cards check status once, details recheck and manual verification clears the notice",
        "INT-016 a late offline hint cannot replace a new status or a manual disconnect",
    ],
    "042": [
        "one batch ID survives a missing receipt · " + case
        for case in ("partial", "rejected", "ambiguous", "history before 404", "history after 404")
    ],
    "029": [
        "FE13.11 preview, two upload receipts and editor teardown on " + kind for kind in ("desktop", "touch")
    ],
    "059": [
        "chat: jump to a long reply, hold the reading position, and restore tail following",
        "INT-059 W12-147/148: returning to latest keeps the thumbnail slot until its viewer is ready",
    ],
    "account": [
        *(
            "W09-102/239 a conflicted reorder withdraws rebound rows until their replacement is verified · "
            + side
            for side in ("west", "east")
        ),
        "F09-067 W09-215 a pending keyboard move cannot follow a newly bound account",
    ],
    "062": [
        *(
            "W23-005,014,059,060 retire a pane without ending a remote instance on " + case
            for case in ("restricted", "epoch", "revoked", "logout")
        ),
        *(
            "W23-014 · an old H045 arrives " + when + " the revocation response"
            for when in ("before", "after")
        ),
        "W23-014 · a failed H045 dispatched before E04 delivery cannot own the epoch check",
        "W23-014 · a stale H045 cannot satisfy a missing read or strand the close listener",
    ],
}
decode = bound(outcome, SUITES=SUITES)


def sources():
    require(digest(PINS) == PINS_SHA, "Changed 021 input")
    pins = read_pins(PINS)
    tree = git(ROOT, "rev-parse", pins[FE] + ":" + WEB + "src")
    require(tree == git(ROOT, "rev-parse", PRODUCT + ":" + WEB + "src"), "Changed product")
    files = [TEST + v for v in SCRIPTS.values()] + [
        TEST + "fe13/terminal-roster.mjs",
        TEST + "fixture-browser.mjs",
        TEST + "workspace/fixture.mjs",
        TEST + "workspace/fixture-assets.mjs",
        TEST + "workspace/connection-panel.mjs",
        WEB + "package-lock.json",
    ]
    return (
        pins,
        tree.decode().strip(),
        {name: sha256(git(ROOT, "show", pins[FE] + ":" + name)).hexdigest() for name in files},
    )


def inputs(engines, cases):
    require(
        engines and len(set(engines)) == len(engines) and set(engines) <= set(ENGINES), "Unexpected browser"
    )
    require(cases and len(set(cases)) == len(cases) and set(cases) <= SCRIPTS.keys(), "Unexpected scope")
    keys = [("B", "040", "node", "domain")] if "040" in cases else []
    return keys + [("B", case, engine, "mock") for engine, case in product(engines, cases) if case != "040"]


def command(case):
    pattern = "^(?:" + "|".join(map(re.escape, SUITES[case])) + ")$"
    return [
        "node",
        "--test",
        "--test-reporter=tap",
        "--test-concurrency=1",
        "--test-name-pattern=" + pattern,
        TEST + SCRIPTS[case],
    ]


def observation(folder, name, engine, code):
    path = folder / (name + "-" + engine + ".log")
    require(path.resolve() == path and type(code) is int, "Unverified private log")
    text = path.read_text()
    values = {"exit": code, "log": digest(path)}
    try:
        counts = decode(name, text, code)
        marks = re.findall(r"^(ok|not ok) (\d+) - ", text, re.M)
        require(re.findall(r"^1\.\.(\d+)$", text, re.M) == [str(len(SUITES[name]))], "Missing or extra plan")
        require(sum(flag == "ok" for flag, _ in marks) == counts["pass"], "Inconsistent TAP footer")
    except ValueError:
        return dict(values, state="invalid-report")
    failures = [int(n) for flag, n in marks if flag == "not ok"]
    return dict(
        values,
        state="failed" if code else "passed",
        failedTests=failures,
        tests=counts["tests"],
        passed=counts["pass"],
    )


def execute(matrix, folder, browsers, journal):
    pins, tree, files = sources()
    version = context(matrix, pins)
    require(version[0]["batch"] == BATCH, "Wrong batch")
    target, proof = checked_group(matrix, version, "B")
    journal.data.update(
        pins=pins,
        batch=BATCH,
        product=PRODUCT,
        tree=tree,
        files=files,
        runner=digest(Path(__file__)),
        serviceStarted=False,
    )
    journal.data["groups"]["B"] = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as temp:
        src = stage(Path(temp), target, matrix, pins)
        require(all(digest(src / name) == sha for name, sha in files.items()), "Changed frontend fixture")
        package = src / WEB / "node_modules/playwright-core"
        journal.data["runtime"] = {
            "node": subprocess.check_output(["/usr/bin/node", "--version"], text=True, env={}).strip(),
            "playwright": json.loads((package / "package.json").read_bytes())["version"],
            "browserManifest": {
                b["name"]: [b["revision"], b["browserVersion"]]
                for b in json.loads((package / "browsers.json").read_bytes())["browsers"]
                if b["name"] in ENGINES
            },
        }
        journal.save("running")
        dist = src / WEB / "dist"
        for key in journal.keys:
            _, name, engine, mode = key
            journal.phase = mode
            journal.emit(key, "started")
            require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed B assets")
            result = run_browser(src, browsers, folder, engine, name + "-" + engine, command(name))
            fields = observation(folder, name, engine, result.returncode)
            journal.emit(key, **fields)
            print(name, engine, fields["state"], fields.get("passed"), flush=True)
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed B assets")


def run(matrix, folder, browsers, engines, cases):
    keys = inputs(engines, cases)
    return bound(target_019_web.run, inputs=lambda _: keys, execute=execute)(
        matrix, folder, browsers, engines
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--engines", choices=ENGINES, nargs="+", default=list(ENGINES))
    cli.add_argument("--cases", choices=SCRIPTS, nargs="+", default=list(SCRIPTS))
    args = cli.parse_args()
    raise SystemExit(
        run(
            args.matrix.resolve(strict=True),
            args.folder.absolute(),
            (Path.home() / ".cache/ms-playwright").resolve(strict=True),
            args.engines,
            args.cases,
        )
    )
