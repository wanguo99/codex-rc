"""Re-run the 017 FE13 upload/roster tests and synthetic Python send-race controls on B or D Web."""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from engineering import tap
from evidence import checked_group, context
from paired import ENGINES
from preflight_probe import BROWSER, CASE, SCRIPT, expected, fixtures, verify_assets
from preflight_probe_controls import patch, replace_one
from preflight_probe_report import check_log, exact
from scripts.build.common import digest
from web_lab import run_browser

WEB = "rust-frontend/tests/fe13/"
ROSTER = "^W23-.*(retire a pane|an old H045|a stale H045)"
SUITES = {
    "sequence": ("upload-sequence", 5),
    "destination": ("upload-catalog-race", 14),
    "roster": ("access-terminal", 7),
}
RECEIPT = ("original", "normal", "cancel", "wrong", "duplicate")

# Repeat precisely the synthetic, already rejected operation. No new operation ID.
DUPLICATE = """    const duplicate = await first.evaluate(async ({path, body, device}) => {
      const response = await fetch(path, {method: 'POST', headers: {
        'Content-Type': 'application/json', 'X-RC-Device': device,
      }, body: JSON.stringify(body)})
      const reply = await response.json()
      return response.status === 200 && reply.operationId === body.operationId && reply.state === 'rejected'
    }, {path, body: stale, device: held.headers()['x-rc-device']})
    assert.equal(duplicate, true)
    assert.deepEqual(posts, [stale, peer, stale])
    console.error('INT063 duplicate rejected')
"""


def scripts(js, py, choice):
    if choice == "original":
        return js, py
    if choice != "duplicate":
        return patch(js, py, choice)
    js, py = patch(js, py, "normal")
    limit = "    assert.equal(posts.length, 2)\n"
    stale = '            self.assertEqual((await child.stdout.readline()).strip(), b"stale-rejected")\n'
    # Keep the exact two-POST assertion. Capture the native counters even when it fails.
    return replace_one(js, limit, DUPLICATE + limit), replace_one(
        py,
        stale,
        '            rejected = await child.stdout.readline()\n            mark_native("repeat")\n'
        '            self.assertEqual(rejected.strip(), b"stale-rejected")\n',
    )


def receipt(choice, result, text, js):
    if choice != "duplicate":
        name = "single" if choice == "original" else "amended-" + choice
        return check_log(name, result, text, js.encode())
    marks = [json.loads(line[7:]) for line in text.splitlines() if line.startswith("INT063:")]
    require(marks, "No duplicate control witness")
    exact(
        marks[-1],
        dict(stage="repeat", eof=False, starts=1, confirmed=1, rejected=1, total=2),
        "Unexpected native duplicate",
    )
    require(
        result == 1
        and "INT063 duplicate rejected" in text
        and "3 !== 2" in text
        and "self.assertEqual(rejected.strip()" in text
        and text.rstrip().endswith("FAILED (failures=1)"),
        "Unexpected duplicate control outcome",
    )
    return dict(duplicateRejected=True, observed=marks[-1], expectedPosts=2, actualPosts=3)


def evaluate(choice, code, text, js):
    if choice in RECEIPT:
        return {"receipt": receipt(choice, code, text, js)}
    counts = tap(text, failed=bool(code))
    require(code == 0 and counts["tests"] == counts["pass"] == SUITES[choice][1], "Incomplete Node checks")
    return counts


def roster(text):
    traces = [json.loads(s[7:]) for s in text.splitlines() if s.startswith("# H045 ")]
    require(len(traces) == 7, "Missing H045 evidence")
    result = {}
    for label, trace in zip(("before", "after", "missing"), traces[-3:], strict=True):
        selected = [row for row in trace if row.get("held") or row.get("selected")]
        held = next((row["request"] for row in selected if row.get("held")), None)
        require(type(held) is int and held > 0, "Invalid H045 request")
        fresh = next((row["request"] for row in selected if row.get("selected")), None)
        if label != "missing":
            require(type(fresh) is int and fresh > held, "Not a newer H045 request")
        old = dict(request=held, status=200, held=True, manage=True, restricted=False)
        new = dict(request=fresh, status=200, selected=True, manage=False, restricted=False)
        expected = {"before": [old, new], "after": [new, old], "missing": [old]}[label]
        exact(selected, expected, "Incorrect H045 selection or arrival order")
        result[label] = expected
    return result


def publish(folder, group):
    """Recalculate each receipt from the original log. Keep negative control exit codes."""
    versions = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
    proof = versions["groups"][group]
    pins = read_pins(ROOT / "integration/batches/017.json")
    js = git(ROOT, "show", pins[FE] + ":" + BROWSER).decode()
    py = git(ROOT, "show", pins["main"] + ":" + SCRIPT).decode()
    source = [json.loads(line) for line in (folder / "results.jsonl").read_bytes().splitlines()]
    result = []
    for choice in (*SUITES, *RECEIPT):
        script = scripts(js, py, choice)[0] if choice in RECEIPT else None
        for engine in ENGINES if choice in ("destination", "roster") else ("chromium",):
            log = folder / (choice + "-" + engine + ".log")
            code = int(choice in ("wrong", "duplicate"))
            text = log.read_text()
            row = dict(
                group=group,
                web=proof["frontendSha256"],
                batch=versions["batch"],
                run=proof["run"],
                case=choice,
                engine=engine,
                exit=code,
                log=digest(log),
                matched=True,
                **evaluate(choice, code, text, script),
            )
            exact(source[len(result)], row, "Changed controls")
            if choice == "roster":
                row["responses"] = roster(text)
            row["fixture"] = "node" if choice == "sequence" else "workspace" if choice in SUITES else "python"
            result.append(row)
    require(len(source) == len(result), "Extra input")
    return result


def run(matrix, output, group):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use the isolated lab venv")
    require(
        output == output.resolve()
        and not output.is_relative_to(matrix)
        and (not output.is_relative_to(ROOT) or output.is_relative_to(ROOT / ".local")),
        "Use private output",
    )
    pins = read_pins(ROOT / "integration/batches/017.json")
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, group)
    public = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
    require(public["batch"] == source[0]["batch"] and proof == public["groups"][group], "Wrong 017 group")
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    output.mkdir(mode=0o700)
    failed = False
    with TemporaryDirectory(dir=output) as folder, (output / "results.jsonl").open("x") as ledger:
        src = stage(Path(folder), target, matrix, pins)
        fixtures(src, expected(pins))
        originals = [(src / path).read_text() for path in (BROWSER, SCRIPT)]
        for choice in (*SUITES, *RECEIPT):
            browser_case = choice in SUITES
            js = None
            if not browser_case:
                js, py = scripts(*originals, choice)
                (src / BROWSER).write_text(js)
                (src / SCRIPT).write_text(py)
            for engine in ENGINES if choice in ("destination", "roster") else ("chromium",):
                verify_assets(src, proof)
                label = choice + "-" + engine
                if browser_case:
                    suite = SUITES[choice][0]
                    cmd = ["node", "--test", "--test-concurrency=1"]
                    if choice == "roster":
                        cmd.append("--test-name-pattern=" + ROSTER)
                    cmd.append(WEB + suite + ".test.mjs")
                else:
                    cmd = [
                        "/usr/bin/env",
                        "RC_TEST_FRONTEND=rust-frontend",
                        "WEB_VARIANT=rust-frontend",
                        "PYTHONPATH=backend:tests",
                        sys.executable,
                        "-B",
                        "-W",
                        "error",
                        SCRIPT,
                        CASE,
                    ]
                code = run_browser(src, browsers, output, engine, label, cmd).returncode
                raw = output / (label + ".log")
                row = dict(
                    group=group,
                    web=proof["frontendSha256"],
                    batch=public["batch"],
                    run=proof["run"],
                    case=choice,
                    engine=engine,
                    exit=code,
                    log=digest(raw),
                )
                try:
                    row.update(evaluate(choice, code, raw.read_text(), js))
                    row["matched"] = True
                except (ValueError, IndexError, AssertionError, KeyError) as error:
                    row.update(matched=False, review=type(error).__name__)
                    failed = True
                print(json.dumps(row, separators=(",", ":")), file=ledger, flush=True)
                print(group, label, code, row["matched"], flush=True)
        verify_assets(src, proof)
    return int(failed)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("B", "D"))
    parser.add_argument("--publish", action="store_true", help="Verify a finished run and print public JSONL")
    args = parser.parse_args()
    if args.publish:
        for row in publish(args.output, args.group):
            print(json.dumps(row, separators=(",", ":")))
        sys.exit(0)
    sys.exit(run(args.matrix.resolve(strict=True), args.output.absolute(), args.group))
