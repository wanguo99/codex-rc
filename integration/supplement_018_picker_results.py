"""Verify the 018 Firefox picker and Chromium palette against private journals and original logs."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT, require
import catalog_recheck_web as web
from message_states import unique
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import supplement_018_picker as picker
import supplement_018_picker_workspace as workspace

PUBLIC = ROOT / "docs/acceptance/018/matrix.json"
PLANS = {
    "chooser": ("A", picker.TASKS["A"]),
    "light": ("D", picker.TASKS["D"]),
    "order": ("A", ("workspace",)),
}


def exact(found, expected):
    require(
        json.dumps(found, allow_nan=False, sort_keys=True)
        == json.dumps(expected, allow_nan=False, sort_keys=True),
        "Unexpected picker evidence",
    )


def palette(data, name):
    """Do not count an already dark page as proof that system mode was saved."""
    events, points = data["events"], data["points"]
    (choice,) = [row for row in events if row["kind"] == "select"]
    (media,) = [row for row in events if row["kind"] == "media"]
    require(choice["select"] == "system" and media["media"] == "dark", "Missing system selection")
    before = name == "menu"
    require(choice["media"] == ("light" if before else "dark"), "Choice at wrong media")
    saved = points["saved"]["us"]
    applied = points["applied"]
    require(choice["us"] <= saved <= applied["us"] <= events[-3]["us"], "Incorrect acknowledgement order")
    if before:
        require(applied["us"] <= media["us"], "Late system preference")
    if name == "hold":
        point = points["early"]
        require(
            choice["us"] <= point["us"] <= saved
            and point["preference"] == "dark"
            and point["select"] == "system"
            and point["media"] == point["root"] == point["scheme"] == point["tint"] == "dark",
            "Unproven delayed save",
        )
    for row in (applied, *events[-3:]):
        expected = "light" if before and row is applied else "dark"
        require(
            row["select"] == row["preference"] == "system"
            and row["media"] == row["root"] == row["scheme"] == row["tint"] == expected,
            "Media and page disagree",
        )


def parse(raw, name, code):
    require(type(code) is int and code in (0, 1), "Unknown exit status")
    if name in picker.TASKS["D"]:
        data = web.theme_result(raw, name, bool(code))
        if not code and name in ("media", "menu", "hold"):
            palette(data, name)
        return data, {}
    data = web.attachment_result(raw, bool(code), name == "picker")
    tap = data["tap"]
    ordered = name == "workspace"
    exact(data["caseNumber"], 97 if ordered else 1)
    exact(tap["tests"], 429 if ordered else 1)
    exact(re.findall(r"^(?:not ok|ok) ([0-9]+) - ", raw, re.M), [str(i + 1) for i in range(tap["tests"])])
    skipped = re.findall(r"^ok ([0-9]+) - .* # SKIP.*$", raw, re.M)
    exact(len(skipped), tap["skipped"])
    (elapsed,) = re.findall(
        r"^(?:not ok|ok) \d+ - " + re.escape(web.TEST) + r"\n  ---\n  duration_ms: (\d+(?:\.\d+)?)$",
        raw,
        re.M,
    )
    return data, dict(targetMs=float(elapsed), skippedTests=list(map(int, skipped)))


def collect(folder, plan, matrix):
    group, jobs = PLANS[plan]
    driver = workspace if plan == "order" else picker
    proof = matrix["groups"][group]
    lab = folder / "lab"
    source = lab / "src/frontend"
    test = source / "tests" / picker.FILES[group][0]
    exact(manifest(source / "dist")["sha256"], proof["frontendSha256"])
    exact(digest(test), picker.FILES[group][1])
    for filename, expected in driver.DRIVERS.items():
        exact(digest(Path(__file__).with_name(filename)), expected)
    if plan == "order":
        for filename, expected in workspace.INPUTS.items():
            exact(digest(source / filename), expected)
    run = json.loads((folder / "run.json").read_bytes(), object_pairs_hook=unique)
    ledger = folder / "attempts.jsonl"
    rows = [json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines()]
    attempt = run["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Invalid attempt")
    keys = [[group, job, *web.BROWSER[group]] for job in jobs]
    exact(len(rows), len(keys) * 2)
    results = []
    for key, started, finished in zip(keys, rows[::2], rows[1::2], strict=True):
        _, name, engine, view = key
        base = dict(group=group, case=name, engine=engine, view=view, attempt=attempt, phase="browser")
        exact(started, dict(base, state="started"))
        script = (
            test
            if name in ("attachments", "workspace", "current")
            else test.with_name("int-" + name + ".mjs")
        )
        exact(digest(script), picker.SCRIPTS.get(name, picker.FILES[group][1]))
        log = lab / (name + ".log")
        code = finished["exit"]
        data, extra = parse(log.read_text(), name, code)
        passed = not code and data.get("targetPassed", True)
        expected = dict(
            base,
            state="passed" if passed else "failed",
            exit=code,
            logSha256=digest(log),
            script=digest(script),
            **data,
        )
        exact(finished, expected)
        results.append(expected | extra)
    failure = any(r["state"] != "passed" for r in results)
    expected = dict(
        attempt=attempt,
        batch=matrix["batch"],
        drivers=driver.DRIVERS,
        groups={group: dict(run=proof["run"], web=proof["frontendSha256"])},
        inputs=keys,
        phase="complete",
        pins=picker.fixed(),
        runner=digest(Path(driver.__file__)),
        serviceStarted=False,
        state="failed" if failure else "finished",
    )
    exact(run, expected)
    return expected | dict(
        plan=plan, runSha256=digest(folder / "run.json"), journalSha256=digest(ledger), results=results
    )


def export(private, ordered):
    matrix = json.loads(PUBLIC.read_bytes(), object_pairs_hook=unique)
    exact({key: row["commit"] for key, row in matrix["branches"].items()}, picker.fixed())
    plans = ("order",) if ordered else ("chooser", "light")
    receipts = [collect(private / name, name, matrix) for name in plans]
    require(len({r["attempt"] for r in receipts}) == len(plans), "Reused attempt")
    return receipts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("private", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--workspace", action="store_true")
    args = cli.parse_args()
    results = export(args.private, args.workspace)
    with args.output.open("x") as stream:
        for row in results:
            print(json.dumps(row, separators=(",", ":")), file=stream)
    raise SystemExit(int(any(row["state"] != "finished" for row in results)))
