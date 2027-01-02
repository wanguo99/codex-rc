"""Run the same reviewed script and delayed-stylesheet test on both sides of the 009 change."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from batch import BE, FE, ROOT, git, read_pins, require
from engineering import tap
from evidence import checked_group, context
from increment import validate
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import ENGINES, setup_web, run_browser

TEST = "tests/fe13/menu-assets.test.mjs"
HASHES = dict(
    before="09328e6a1dfd767151eb4ddecda0f1f9911af3f798426100a173982408a67500",
    after="0957237cd94ad3833c258030fc62f098f1ad096a921531924b5b476518840fbd",
)
SLOTS = (
    "SessionManagement",
    "SessionBatchPanel",
    "TaskProgress",
    "WorkspaceDialog",
    "LifecycleDialog",
    "SessionMenuEditor",
    "OperationHistoryPanel",
    "SettingsDialog",
    "ManagementPanel",
    "TutorialPanel",
    "SshTerminal",
    "HistorySearchPanel",
    "QuotaDetailsDialog",
    "ModelPermissionsDialog",
)
BATCH = {"008": "7f234386af5246a787172b059a2b4fe1", "009": "379405bc89bb4cb18ccf9836a9aca5b5"}


def compare(pins):
    a, b = pins["008"], pins["009"]
    require(all(a[k] == b[k] for k in ("main", BE)), "Reference changed")
    require(git(ROOT, "rev-parse", b[FE] + "^").decode().strip() == a[FE], "Unexpected parent")
    paths = git(ROOT, "diff", "--name-only", a[FE], b[FE]).decode().splitlines()
    require(paths == ["rust-frontend/" + TEST, "rust-frontend/vite.config.ts"], "Other Web changes")
    reviewed = git(ROOT, "show", b[FE] + ":rust-frontend/" + TEST)
    require(sha256(reviewed).hexdigest() == HASHES["after"], "Test changed")
    return reviewed


def inputs(n, matrix, pins):
    book = ROOT / "docs/acceptance" / n
    report = json.loads((book / "increment.json").read_bytes())
    selected = context(matrix, pins)
    require(
        report["batch"] == selected[0]["batch"] == BATCH[n]
        and report["kind"] == "incremental"
        and report["versions"] == digest(book / "versions.json") == digest(matrix / "versions.json")
        and {k: v["commit"] for k, v in report["branches"].items()} == pins,
        "Unreviewed build",
    )
    groups = report["groups"]
    require(set(groups) == set("BD"), "Missing group")
    validate(groups, {p["run"] for p in groups.values()})
    for group in "BD":
        target, proof = checked_group(matrix, selected, group)
        require(proof == groups[group], "Unreviewed artifact")
        if group == "B":
            web = target
    return web, dict(
        batch=BATCH[n],
        frontend=pins[FE],
        frontendSha256=groups["B"]["frontendSha256"],
        runs={g: groups[g]["run"] for g in "BD"},
    )


def parse(text, code):
    require(type(code) is int and code in (0, 1), "Runner failed")
    counts = tap(text, failed=bool(code))
    require(
        counts["tests"] == len(SLOTS) and counts["pass"] + counts["fail"] == len(SLOTS), "Partial execution"
    )
    results = re.findall(r"^(not ok|ok) (\d+) - ([^ \n]+)", text, re.M)
    require(len(results) == len(SLOTS), "Wrong TAP entries")
    rows = {}
    for index, (title, (status, num, word)) in enumerate(zip(SLOTS, results, strict=True), 1):
        require(
            str(index) == num and word == ("W23-008" if title == "SshTerminal" else title), "Wrong test order"
        )
        rows[title] = dict(passed=status == "ok")
    for raw in re.findall(r"^# (\{.*\})$", text, re.M):
        row = json.loads(raw)
        require(
            set(row) == {"name", "scripts", "preloaded"}
            and row["name"] in rows
            and "scripts" not in rows[row["name"]]
            and type(row["scripts"]) is int
            and row["scripts"] >= 1
            and type(row["preloaded"]) is bool,
            "Invalid diagnostics",
        )
        rows[row["name"]].update(scripts=row["scripts"], preloaded=row["preloaded"])
    require(
        all(not r["passed"] or r.get("scripts") == 1 for r in rows.values()), "Missing single-request proof"
    )
    return dict(counts=counts, cases=rows)


def execute(args):
    os.umask(0o077)
    require(os.geteuid() and __debug__, "Unprivileged assertions required")
    folder = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    require(
        folder == folder.resolve() and not folder.is_relative_to(ROOT) and not folder.is_relative_to(matrix),
        "Use a private folder",
    )
    pins = {k: read_pins(ROOT / f"integration/batches/{k}.json") for k in BATCH}
    reviewed = compare(pins)
    n = args.number
    target, identity = inputs(n, matrix, pins[n])
    source, dist = setup_web(folder, matrix, pins[n], target, "B")
    test = source / "frontend" / TEST
    original = HASHES["before" if n == "008" else "after"]
    require(digest(test) == original, "Wrong original test")
    if n == "008":
        test.write_bytes(reviewed)
    with (folder / "results.jsonl").open("x") as rows:
        for engine in ENGINES:
            require(
                digest(test) == HASHES["after"] and manifest(dist)["sha256"] == identity["frontendSha256"],
                "Changed inputs",
            )
            proc = run_browser(
                source,
                args.browsers.resolve(strict=True),
                folder,
                engine,
                engine,
                ["node", "--test", "--test-concurrency=1", "frontend/" + TEST],
            )
            entry = dict(
                **identity,
                engine=engine,
                original=original,
                test=digest(test),
                exit=proc.returncode,
                log=digest(folder / (engine + ".log")),
            )
            print(json.dumps(entry, sort_keys=True), file=rows, flush=True)
            print(n, engine, proc.returncode, flush=True)
    publish(folder, identity, original)


def publish(folder, identity, original):
    entries = (folder / "results.jsonl").read_text().splitlines()
    engines = {}
    for engine, line in zip(ENGINES, entries, strict=True):
        entry = json.loads(line)
        log = folder / (engine + ".log")
        require(
            entry
            == dict(
                **identity,
                engine=engine,
                original=original,
                test=HASHES["after"],
                exit=entry["exit"],
                log=digest(log),
            ),
            "Mixed result",
        )
        engines[engine] = dict(exit=entry["exit"], log=entry["log"], **parse(log.read_text(), entry["exit"]))
    result = dict(**identity, original=original, test=HASHES["after"], engines=engines, scope="Web fixture")
    with (folder / "report.json").open("x") as f:
        print(json.dumps(result, indent=2, sort_keys=True), file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", choices=BATCH)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    execute(p.parse_args())
