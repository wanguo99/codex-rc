"""Observe the pinned 006/007 D order_seen fixture separately from the unmodified runs.

Each visit reuses the fixture's coverage resets and samples. One additional page
evaluation follows the original deadline check or hit, before returning to the
list. It measures the subsequent layout, not the instant markSeen was called.
The extra CPU work and post-window evaluation can affect later timing.
"""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
from textwrap import indent

import service_lab as lab
from batch import BE, ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import git
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read, require
from service_results import attempt, routes

BATCHES = {
    "006": (
        "increment",
        "1cf36f52bf2f440c9a70d48c02799bd7",
        "7ed3211b7a8f87cfe9398cc107f0258a230b21dabfca1829b83b1e9bcda20b61",
    ),
    "007": (
        "matrix",
        "0758f07e88b04e8ab9c79280b0d73ac0",
        "09f7899d6f03b8d8f178e48f86c925a46319b5b5eac2c0c22676af3a94c40bce",
    ),
}
WEB = "490142d2404cbef966462898a0967eadeb7ff0ea57dfafecde2cac5e6e68cf35"
WORKSPACE = "SessionWorkspace-C3NnD_90.js"
PREFERENCES = "sessionPreferences-BNvdPdgj.js"
SCRIPT = "rust_order_seen.mjs"
ORIGINAL = "39c55e637443857b4392a2654c7dab5149b7ed1fb455f08bbea4bb5ba40c9ec5"
HELPERS = {
    "rust_regression.py": lab.REGRESSION,
    "test_rust_order_seen.py": "e3bd5157c782178134d62e1f9b4e7906a91336bfaf09658c1765feb22a33621f",
    "test_rust_workspace_frames.py": "9b70ca7482ad9815b9b0d5edff5d021d41371c6893e9a4bf0deba3b29acd56ae",
}
CASES = tuple((side, case) for case in ("saved", "newer", "removed", "failed") for side in ("Python", "Rust"))
PREFIX = b"INT order_seen "


def instrument(raw):
    """Add diagnostics only in the disposable fixture. stdout remains the Python IPC channel."""
    require(sha256(raw).hexdigest() == ORIGINAL, "Review changed order_seen")
    text = raw.decode()

    def after(anchor, extra):
        nonlocal text
        require(text.count(anchor) == 1, "Changed observation point")
        text = text.replace(anchor, anchor + "\n" + extra)

    after(
        "const coordinatorUrl = origin + coordinator.path",
        f"""const workspaceUrl = origin + '/assets/{WORKSPACE}'
const observed = {{ outcome, visits: [], h114Fetched: null, h114Delivered: null,
  browserH074Before: 0, browserH074After: null, uiComplete: false }}""",
    )
    # Count only PATCH attempts from this browser, including blocked ones. The
    # competing device in "failed" is a Python request, outside this context.
    after(
        "    if (response.url() === order) delivered = true",
        """    if (response.url() === order && observed.h114Delivered === null) {
      observed.h114Delivered = response.status()
      observed.browserH074After = 0
    }""",
    )
    after(
        "        patches.push(url)",
        """        if (url === prefs(alpha) || url === prefs(beta)) {
          if (delivered) observed.browserH074After++
          else observed.browserH074Before++
        }""",
    )
    after(
        "  const response = await route.fetch({ maxRedirects: 0 })",
        "  observed.h114Fetched = response.status()",
    )

    # Do not reset coverage again, change the matching asset, log to disk, or
    # await another browser action in the five-second check.
    begin = text.index("      const deadline = Date.now() + 5000")
    end = text.index("      await page.getByRole(", begin)
    loop = text[begin:end].replace(
        "        if (marks.length) break",
        """        sample.polls++
        sample.store += marks.reduce((n, fn) => n + fn.ranges[0].count, 0)
        for (const asset of result) {
          if (asset.url !== workspaceUrl) continue
          for (const fn of asset.functions)
            if (fn.functionName === 'markSeen') sample.workspace += fn.ranges[0].count
        }
        if (marks.length) break""",
    )
    text = (
        text[:begin]
        + """      const sample = { workspace: 0, store: 0, polls: 0, timedOut: false, returned: false, screen: null }
      observed.visits.push(sample)
      const began = performance.now()
      try {
"""
        + indent(loop, "  ")
        + """      } catch (error) {
        sample.timedOut = error.code === 'ERR_ASSERTION' &&
          error.message === 'visible reply did not reach markSeen in ' + coordinator.path
        throw error
      } finally {
        sample.elapsedMs = Math.round(performance.now() - began)
        try {
          sample.screen = await page.evaluate(() => {
            const elements = document.querySelectorAll('.transcript')
            const view = elements.length === 1 ? elements[0] : null
            return {
              visible: document.visibilityState === 'visible',
              views: elements.length,
              distanceToTail: view ? view.scrollHeight - view.clientHeight - view.scrollTop : null,
            }
          })
        } catch {
          // Preserve the original outcome when the page is already unavailable.
        }
      }
"""
        + text[end:]
    )
    after("      assert.deepEqual(patches, [order])", "      sample.returned = true")
    after("  assert.deepEqual(blocked, [])", "  observed.uiComplete = true")
    after(
        "  await run(browser)\n} finally {",
        f"  console.error('{PREFIX.decode()}' + JSON.stringify(observed))",
    )
    return text.encode()


def counter(value):
    return type(value) is int and 0 <= value < 2**53


def check_visit(sample):
    require(
        type(sample) is dict
        and set(sample) == {"workspace", "store", "polls", "timedOut", "returned", "screen", "elapsedMs"},
        "Unexpected visit fields",
    )
    require(
        all(counter(sample[k]) for k in ("workspace", "store", "polls", "elapsedMs"))
        and type(sample["returned"]) is bool
        and type(sample["timedOut"]) is bool
        and (sample["polls"] or not (sample["workspace"] or sample["store"] or sample["timedOut"]))
        and (not sample["timedOut"] or not sample["store"])
        and (not sample["returned"] or sample["store"]),
        "Invalid visit",
    )
    screen = sample["screen"]
    if screen is not None:
        require(
            type(screen) is dict
            and set(screen) == {"visible", "views", "distanceToTail"}
            and type(screen["visible"]) is bool
            and counter(screen["views"]),
            "Invalid display sample",
        )
        gap = screen["distanceToTail"]
        if screen["views"] == 1:
            require(type(gap) in (int, float) and abs(gap) < 2**53 and math.isfinite(gap), "Invalid gap")
        else:
            require(gap is None, "Ambiguous scroll element")


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Repeated field")
    return obj


def observation(payload, case):
    row = json.loads(payload, object_pairs_hook=unique)
    require(
        type(row) is dict
        and set(row)
        == {
            "outcome",
            "visits",
            "h114Fetched",
            "h114Delivered",
            "browserH074Before",
            "browserH074After",
            "uiComplete",
        }
        and row["outcome"] == case
        and type(row["uiComplete"]) is bool,
        "Unexpected order fields",
    )
    fetched, delivered = row["h114Fetched"], row["h114Delivered"]
    before, after = row["browserH074Before"], row["browserH074After"]
    require(
        all(s is None or (type(s) is int and 100 <= s <= 599) for s in (fetched, delivered))
        and counter(before)
        and (after is None if delivered is None else counter(after)),
        "Bad delivery boundary",
    )
    visits = row["visits"]
    require(type(visits) is list and len(visits) <= 2, "Unexpected visit count")
    for sample in visits:
        check_visit(sample)
    require(len(visits) < 2 or visits[0]["returned"], "Second visit without a return")
    expected = 409 if case == "failed" else 200
    require(not visits or fetched == expected, "Reached visits without held receipt")
    if row["uiComplete"]:
        require(
            fetched == delivered == expected
            and len(visits) == 2
            and all(v["returned"] for v in visits)
            and before == 0
            and after == int(case == "saved"),
            "Contradictory UI success",
        )
    return row


def parse(raw, code):
    """Accept a failing prefix, never infer native checks from the browser's own result."""
    require(type(code) is int, "Missing exit status")
    rows = []
    active = None
    for line in raw.splitlines():
        if line.startswith(PREFIX):
            require(active is not None and active["browser"] is None, "Orphan or duplicate sample")
            active["browser"] = observation(line[len(PREFIX) :], active["case"])
        elif line.startswith((b"Python ", b"Rust ")):
            require(not active and len(rows) < len(CASES), "Overlapping or repeated case")
            side, case = CASES[len(rows)]
            require(line == f"{side} {case}".encode(), "Unexpected case order")
            active = dict(side=side, case=case, browser=None, nativePassed=False)
            rows.append(active)
        elif line.startswith((b"PASS Python ", b"PASS Rust ")):
            require(
                active is not None
                and line == f"PASS {active['side']} {active['case']}".encode()
                and active["browser"]
                and active["browser"]["uiComplete"],
                "Missing or mixed evidence",
            )
            active["nativePassed"] = True
            active = None
    require(code != 0 or (len(rows) == len(CASES) and active is None), "Incomplete successful run")
    return rows


def inputs(batch, matrix):
    record, identifier, pin_sha = BATCHES[batch]
    path = ROOT / f"integration/batches/{batch}.json"
    require(digest(path) == pin_sha, "Unexpected batch pins")
    pins = read_pins(path)
    public = read(ROOT / f"docs/acceptance/{batch}/{record}.json")
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "D")
    require(
        source[0]["batch"] == public["batch"] == identifier
        and proof == public["groups"]["D"]
        and proof["frontendSha256"] == WEB,
        "Expected fixed D build",
    )
    lab.package_info(target, pins, proof, "D")
    script = instrument(git(ROOT, "show", pins[BE] + ":scripts/" + SCRIPT))
    return pins, target / "backend/codex-rc", proof, script


def check_stage(pending, program, proof, script):
    web = pending / "frontend/dist"
    require(digest(program) == proof["binarySha256"] and manifest(web)["sha256"] == WEB, "Different D build")
    for asset in (WORKSPACE, PREFERENCES):
        require(b"markSeen" in (web / "assets" / asset).read_bytes(), "Expected pinned read assets")
    for name, expected in HELPERS.items():
        require(digest(pending / "scripts" / name) == expected, "Changed native helper")
    require((pending / "scripts" / SCRIPT).read_bytes() == script, "Changed observation")


def launch(args, program, proof, script):
    """Use the normal one-suite stage and regression runner including its private network."""
    settings = argparse.Namespace(
        matrix=args.matrix,
        pins=ROOT / f"integration/batches/{args.batch}.json",
        folder=args.folder,
        pair="D",
        group=None,
        suite=["order_seen"],
        adapt=False,
        engine=None,
        legacy_markers=False,
        synthetic_paste=False,
        observe_close=False,
        jobs=1,
        browsers=args.browsers,
        stage_only=True,
    )
    require(lab.run(settings) == 0, "Failed to stage")
    pending = args.folder / "lab"
    file = pending / "scripts" / SCRIPT
    require(file.resolve() == file and digest(file) == ORIGINAL, "Unexpected staged script")
    file.write_bytes(script)
    check_stage(pending, program, proof, script)
    cmd = [
        pending / ".venv/bin/python",
        "-B",
        "scripts/rust_regression.py",
        program,
        "--jobs",
        "1",
        "--frontend",
        pending / "frontend",
        "--browsers",
        args.browsers.resolve(strict=True),
        "--output",
        args.folder / "captures",
        "--suite",
        "order_seen",
    ]
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(args.folder),
        TMPDIR=str(args.folder),
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    with (args.folder / "result.log").open("xb") as log:
        result = subprocess.run(
            cmd, cwd=pending, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
    return result.returncode


def report(batch, folder, pins, program, proof, script):
    check_stage(folder / "lab", program, proof, script)
    captures, log = folder / "captures", folder / "result.log"
    history, _ = attempt(captures, log, proof["binarySha256"], routes(pins), {"order_seen"}, pins["main"])
    result = history["order_seen"]
    rows = parse((captures / "order_seen.log").read_bytes(), result["exit"])
    return dict(
        batch=BATCHES[batch][1],
        group="D",
        diagnostic="order_seen",
        run=proof["run"],
        binarySha256=proof["binarySha256"],
        frontendSha256=WEB,
        originalSha256=ORIGINAL,
        diagnosticSha256=sha256(script).hexdigest(),
        resultLog=digest(log),
        attempt=result,
        cases=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "report"))
    parser.add_argument("batch", choices=BATCHES)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    args.matrix, args.folder = args.matrix.absolute(), args.folder.absolute()
    pins, program, proof, script = inputs(args.batch, args.matrix)
    running = args.mode == "run"
    if running:
        code = launch(args, program, proof, script)
    row = report(args.batch, args.folder, pins, program, proof, script)
    failed = bool(row["attempt"]["exit"])
    if running:
        require(code == int(failed), "Runner exit mismatch")
        with (args.folder / "observation.json").open("x") as output:
            print(json.dumps(row, indent=2, sort_keys=True), file=output)
    else:
        print(json.dumps(row, indent=2, sort_keys=True))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
