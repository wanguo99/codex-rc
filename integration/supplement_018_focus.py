"""INT-019 and INT-020. Use the original cross-version probes with the frozen 018 A Web."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from evidence import checked_group, context
from load_results import viewport
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from verify_matrix import checked
from web_lab import run_browser

RAIL = "workspace-rail-return.mjs"
ZOOM = "workspace-accessibility.mjs"
HISTORICAL = {
    RAIL: "e9d38209fc7c456594eb23dfc7eaf4d57403ad95b0eca04ce973a0bd69e5861c",
    ZOOM: "50761ab73ff45f846687eff353d2f0ed4c34df8e33846f67f688091be6c26bc1",
}
ENGINES = ("chromium", "firefox", "webkit")

# Keep all 25 checks, including the fallback expected by the old test after replacement.
# Inspect the original DOM node, never a fresh locator matching a replacement button.
OBSERVE = """
async function reportFocus(page, expected, original, id, focused) {
const observed = await expected.evaluate((button, launch) => {
  const available = (el) => {
    if (!el?.isConnected || el.tabIndex < 0 || el.matches(':disabled') || el.closest('[inert]')) return false
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0 && el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
  }
  const current = document.activeElement
  return {
    original: Boolean(launch), connected: Boolean(launch?.isConnected), available: available(launch),
    restored: current === launch, same: button === launch, targetActive: current === button,
    targetAvailable: available(button), body: current === document.body
  }
}, original)
console.log(JSON.stringify({ engine, id, focused, observed, version: page.context().browser().version() }))
}
"""
FLAGS = set("original connected available restored same targetActive targetAvailable body".split())


def instrument(script):
    # Preserve line numbers for the existing 010 viewport failure classifier.
    for key, value in (
        ("function returned(id, panel, expected)", "function returned(id, panel, expected, original = null)"),
        (
            "await launch.press('Enter')",
            "const original = await launch.elementHandle(); await launch.press('Enter')",
        ),
        ("await returned(id, panel, target)", "await returned(id, panel, target, original)"),
        (
            "console.log(JSON.stringify({ engine, id, focused }))",
            "await reportFocus(page, expected, original, id, focused)",
        ),
    ):
        if key == "await returned(id, panel, target)":
            require(script.count(key) == 2, "Changed launch sites")
        else:
            require(script.count(key) == 1, "Changed rail probe")
        script = script.replace(key, value, 1)
    return script + OBSERVE


def parse(job, engine, log, code):
    lines = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    metrics = viewport(job, engine, lines, log, code)
    if job == "rail":
        versions = {line["version"] for line in lines}
        require(len(versions) == 1 and re.fullmatch("[0-9.]+", next(iter(versions))), "Browser version")
        details = {line["id"]: line["observed"] for line in lines}
        require(
            all(set(v) == FLAGS and all(type(b) is bool for b in v.values()) for v in details.values()),
            "Unreviewed focus attributes",
        )
        metrics.update(version=versions.pop(), observations=details)
    return metrics


def run(matrix, output, *, save=False):
    os.umask(0o077)
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and output.parent.stat().st_mode & 0o077 == 0,
        "Private scratch folder and virtual environment required",
    )
    output.mkdir()
    pins = read_pins(ROOT / "integration/batches/018.json")
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "A")
    public = checked(ROOT / "docs/acceptance/018/matrix.json")
    require(public["batch"] == source[0]["batch"] and proof == public["groups"]["A"], "Wrong Web")
    old = read_pins(ROOT / "integration/batches/010.json")[FE]
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    header = dict(
        batch=public["batch"],
        group="A",
        run=proof["run"],
        web=proof["frontendSha256"],
        pins=pins,
        original=old,
        probe=HISTORICAL,
        driver=digest(Path(__file__)),
        attempt=uuid4().hex,
    )
    failed = False
    with TemporaryDirectory(dir=output) as tmp, (output / "results.jsonl").open("x") as out:
        # stage() supplies the FE fixtures, but takes its dist strictly from the checked A target.
        src = stage(Path(tmp), target, matrix, pins)
        tests = src / "rust-frontend/tests"
        dist = tests.parent / "dist"
        for name, expected in HISTORICAL.items():
            original = git(ROOT, "show", f"{old}:rust-frontend/tests/{name}")
            require(digest(tests / name) == sha256(original).hexdigest() == expected, "Different probe")
        if save:
            from supplement_018_focus_save import scenarios, analyze

            jobs = scenarios(tests)
        else:
            rail = tests / RAIL
            rail.write_text(instrument(rail.read_text()))
            jobs = [("rail", e, RAIL) for e in ENGINES] + [("accessible", "chromium", ZOOM)]
        (output / "inputs.json").write_text(json.dumps(dict(header, jobs=jobs)))
        for job, engine, script in jobs:
            require(manifest(dist)["sha256"] == header["web"], "Changed original Web")
            label = f"{job}-{engine}"
            proc = run_browser(
                src, browsers, output, engine, label, ["node", f"rust-frontend/tests/{script}"]
            )
            log = output / (label + ".log")
            row = dict(
                job=job, engine=engine, script=digest(tests / script), exit=proc.returncode, log=digest(log)
            )
            try:
                reader = analyze if save else parse
                detail = reader(job, engine, log.read_text(), proc.returncode)
                row.update(state="failed" if proc.returncode else "passed", detail=detail)
            except (ValueError, KeyError, TypeError):
                row.update(state="unclassified")
            print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
            print(label, row["state"], flush=True)
            failed |= row["state"] != "passed"
        require(manifest(dist)["sha256"] == header["web"], "Changed final Web")
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute(), save=args.save))
