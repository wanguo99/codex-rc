"""Record the standalone FE11 assertions not collected by fe11_browser.

Run on an isolated copy of the candidate with its own node_modules and dist.
Each file runs separately. An unsuccessful file is retained and contributes
no calls. Original failed runs must be kept if a new run is started.
Set FE11_DELTA_COMMIT to the full pinned revision for all delta commands.
The default is the original 0d716125 capture. For 0f7d36ab index and
movement reviews, set FE11_DELTA_MOVE_ROOT to a b0d28770 checkout or export.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

from fe11_browser import green_tap, parsed
from fe11_snapshot import inventory_digest
from matrix import ROOT, require
from run_browser import digest

HERE = Path(__file__).resolve().parent
OBSERVER = HERE / "fe11_delta_observer.mjs"
SIX = "0d716125309aa5292112d7447230da03100a826d"
SEVEN = "b0d28770005b7a04d531484ca880cb068217c9d2"
EIGHT = "0f7d36abaeb9396d601aa7a9a6b046bb763d4f23"
FIRST_INVENTORY = "da458a803aaf7f6df15401a7d52d39b51d5a1ed5"
LATEST_INVENTORY = "9b68fa976d734ff71ae3ac42d74d9a41b14510c9"


def snapshot(commit):
    """Inventory, inventory digest, source, assets and tests are inseparable."""
    if commit == SIX:
        return (
            FIRST_INVENTORY,
            "e08f8d80f5c6af4eeba63169bcb179ce0d722099ac9d6ff675a79412a5770ed6",
            "dc3be936122cd89ab3da84a7e9a2a7b3915e937a9d3bd85c334cb106a4ed7586",
            "5a3146ffeef72b44ecaa8dad571c72e2871124a5b1716fb32ab03cd86a5e860e",
            "914bb45ed382668ae3a297aa3de39932161cf7455a7f81f3169b264e143f922f",
        )
    require(commit in (SEVEN, EIGHT), "Expected a pinned FE11_DELTA_COMMIT")
    if commit == SEVEN:
        source = "6f3a6cf3a7151c4d360907b5d847d5396f4e5a76ea48bf28a9860593795f3708"
        assets = "8eabb08957ccd401c05f4307b0ec226653ffa6470d57b4124e52e9b323c79c5b"
    else:
        source = "d008a7af01fd4d6682dc9b6197c9fa65f42831e69886f7da12504b5669a8c2b3"
        assets = "53fbe3b7aab834ba5ff640668dcac2e78b705912dcb19b89116e8173921bae3a"
    return (
        LATEST_INVENTORY,
        "6444cc408ac9c7651298f20c77272b370a444e17f448354412551788dcf4b7be",
        source,
        assets,
        "fd9a5cec3132e967766d0ff652e504e71bac5b97d81eadcb93821fee4f694859",
    )


COMMIT = os.environ.get("FE11_DELTA_COMMIT", SIX)
INVENTORY, BOOK_SHA, SOURCE, ASSETS, TESTS = snapshot(COMMIT)
ENGINES = ("chromium", "firefox", "webkit")
CASES = {
    "catalog_highlight": 2,
    "catalog_batch": 2,
    "catalog_keys": 2,
    "forced_colors": 2,
    "approval_input": 6,
    "approval_ime": 2,
    "focus_cycle": 3,
    "plan_viewport": 4,
    "plan_touch": 1,
    "plan_capacity": 2,
    "plan_controls": 3,
    "plan_locks": 2,
    "plan_scope": 1,
    "plan_refresh": 2,
    "plan_readback": 9,
    "plan_contracts": 7,
    "approval_transition": 2,
    "plan_return": 7,
    "plan_unmount": 6,
}


def stamp(path):
    return sha256(path.read_bytes()).hexdigest()


def entries(engine):
    require(engine in ENGINES, "Unknown engine")
    return {
        "scripts/frontend_acceptance/"
        + ("" if key in ("plan_contracts", "plan_readback") else "fe11_")
        + key
        + ".mjs": count
        for key, count in CASES.items()
        if key != "approval_ime" or engine == "chromium"
    }


def frozen_candidate(root):
    book = root / "docs/product-inventory"
    require(inventory_digest(book) == BOOK_SHA, f"Expected {INVENTORY[:8]} with the {COMMIT[:8]} candidate")
    frontend = root / "frontend"
    require(digest(frontend / "src") == SOURCE, "Different candidate source")
    require(digest(frontend / "tests") == TESTS, "Different candidate test fixtures")
    return book


def move_root(root):
    """0f7d36ab has the expand test. Its W18-567 oracle still comes from b0d28770."""
    if COMMIT != EIGHT:
        return root
    source = os.environ.get("FE11_DELTA_MOVE_ROOT")
    require(source, "Provide FE11_DELTA_MOVE_ROOT from b0d28770")
    earlier = Path(source).resolve(strict=True)
    _, book, src, _, tests = snapshot(SEVEN)
    require(
        earlier != root.resolve()
        and inventory_digest(earlier / "docs/product-inventory") == book
        and digest(earlier / "frontend/src") == src
        and digest(earlier / "frontend/tests") == tests,
        "Expected a separate b0d28770 source tree",
    )
    return earlier


def build(root):
    require(re.fullmatch(r"[0-9a-f]{40}", COMMIT), "A review preview cannot consume runs")
    frozen_candidate(root)
    require(digest(root / "frontend/dist") == ASSETS, "Different candidate build")
    return dict(commit=COMMIT, source=SOURCE, assets=ASSETS, tests=TESTS, observer=stamp(OBSERVER))


def file_names(path):
    name = Path(path).stem
    return name + ".log", name + ".jsonl"


def validate_entry(lab, record, engine, path, sites, expected, count):
    """An assertion is usable only in a complete successful run of its entry."""
    log, hits = (lab / name for name in file_names(path))
    require(
        record["source"] == expected
        and record["log"] == stamp(log)
        and record["hits"] == stamp(hits)
        and type(record["exit"]) is int,
        f"Changed entry or evidence {path}",
    )
    if record["exit"]:
        return None
    require(green_tap(log.read_text()) == count, f"Incomplete TAP for {path}")
    (row,) = [json.loads(raw) for raw in hits.read_bytes().splitlines()]
    require(
        row["path"] == path
        and row["sha256"] == expected
        and row["engine"] == engine
        and type(row["code"]) is int
        and row["code"] == 0
        and row["observations"],
        f"Unexpected child {path}",
    )
    result = {}
    for line, n in row["observations"].items():
        require(
            re.fullmatch("[1-9][0-9]*", line) and type(n) is int and n > 0 and sites.get(line),
            f"Missing, ambiguous or invalid assertion {path}:{line}",
        )
        result[path + ":" + line] = n
    return result


def read_lab(root, lab, expected, sites):
    manifest = lab / "manifest.json"
    run = json.loads(manifest.read_bytes())
    require(run["build"] == build(root), "Changed candidate or observer")
    engine = run["engine"]
    tests = entries(engine)
    require(set(run["entries"]) == set(tests), "Missing or unexpected supplemental entry")
    observations, failed = {}, []
    for path, count in tests.items():
        values = validate_entry(lab, run["entries"][path], engine, path, sites[path], expected[path], count)
        if values is None:
            failed.append(path)
        else:
            observations.update(values)
    return engine, dict(sha256=stamp(manifest), node=run["node"], failed=failed), observations


def record(root, lab, engine):
    require(
        not any(
            os.environ.get(k)
            for k in (
                "NODE_OPTIONS",
                "PLAYWRIGHT_BROWSER_EXECUTABLE",
                "PLAYWRIGHT_CHROMIUM_EXECUTABLE",
                "NODE_TEST_CONTEXT",
            )
        ),
        "Use the standard browser and node test runner",
    )
    build_id = build(root)
    files = entries(engine)
    inputs = {path: (root / path).read_text() for path in files}
    sites = parsed(root / "frontend", inputs)
    sources = {p: stamp(root / p) for p in files}
    lab.mkdir(mode=0o700, parents=True, exist_ok=False)
    meta = dict(
        build=build_id,
        engine=engine,
        node=subprocess.check_output(["node", "--version"], text=True).strip(),
        entries={},
    )
    for path in files:
        log, hits = (lab / name for name in file_names(path))
        hits.touch(mode=0o600, exist_ok=False)
        env = dict(os.environ, PLAYWRIGHT_BROWSER=engine, RC_FE11_HITS=str(hits))
        cmd = [
            "node",
            "--import",
            str(OBSERVER),
            "--test",
            "--test-concurrency=1",
            "--test-reporter=tap",
            path,
        ]
        with log.open("xb") as f:
            outcome = subprocess.run(cmd, env=env, cwd=root, stdout=f, stderr=subprocess.STDOUT)
        require(stamp(root / path) == sources[path], "Changed test during execution")
        meta["entries"][path] = dict(
            source=sources[path], log=stamp(log), hits=stamp(hits), exit=outcome.returncode
        )
        print(engine, path, outcome.returncode, flush=True)
    (lab / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    _, report, _ = read_lab(root, lab, sources, sites)
    require(not report["failed"], "Failures retained: " + str(report["failed"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument("--engine", choices=ENGINES, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    record(args.candidate.resolve(), args.out.resolve(), args.engine)
