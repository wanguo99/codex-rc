"""Link mainline Python evidence IDs to measured module digests. Never infer Rust behavior."""

import argparse
import ast
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import tarfile

from batch import ROOT, git, read_pins, require
from coverage_index import BOOK, table
from rust_archive import MATRIX_007
from scripts.build.common import digest
from scripts.build.python_tests import ids_sha256
from verify_matrix import checked, expect

# Independent scope notes for tests added after the U/Y ledgers. They have no new product IDs.
UPDATES = {
    "test_preference_account_does_not_wait_for_quota_and_coalesces_reads": ("6cf115d1", "F21-018 F21-022"),
    "test_lock_observation_propagates_read_error": ("259a3a1e", "F24-035"),
    "test_lock_observation_reopens_after_miss_and_stops_at_match": ("259a3a1e", "F24-035"),
    "test_lock_observation_stops_after_four_misses": ("259a3a1e", "F24-035"),
    "test_chat_controls_on_existing_database_allow_independent_and_empty_choices": (
        "ee625a36",
        "F21-140 F21-141",
    ),
    "test_failed_chat_controls_write_rolls_back_other_preferences_and_revision": (
        "ee625a36",
        "F21-140 F21-141",
    ),
    "test_cold_restart_retains_plan_until_valid_replacement": ("40cd74db", "F18-012 F18-016"),
    "test_empty_update_keeps_snapshot_but_deletion_still_forbids_resurrection": (
        "40cd74db",
        "F18-012 F18-016",
    ),
    "test_repeated_reports_and_unusable_replacements_preserve_the_last_large_plan": (
        "d2da14d9",
        "F18-012 F18-015",
    ),
    "test_buffered_empty_update_keeps_latest_valid_steps_and_rejects_older_turns": ("40cd74db", "F18-013"),
    "test_slow_read_logs_only_timings_and_limits_repeats": ("6cf115d1", "F21-018"),
}


def additions(commit, unit, sites):
    reference = defaultdict(set)
    for entry in inventory(commit, "changes/definitions"):
        reference[entry["commit"][:8]].add(entry["id"])
    notes = {}
    for k in sites.keys() - unit.keys():
        short = k.rsplit(".", 1)[1]
        require(short in UPDATES, "Review new reference case")
        sha, scope = UPDATES[short]
        require(set(scope.split()) <= reference[sha], "Unreviewed feature update")
        notes[k] = (sha, scope.split())
    require(
        {k.rsplit(".", 1)[1] for k in notes} == UPDATES.keys() and len(notes) == len(UPDATES),
        "Recheck added test references",
    )
    return notes


def inventory(commit, path):
    return [
        json.loads(line)
        for line in git(ROOT, "show", commit + ":" + BOOK + "/" + path + ".jsonl").splitlines()
    ]


def linked(commit):
    unit, web, links = {}, {}, defaultdict(set)
    for row in inventory(commit, "evidence/runtime/python"):
        key = Path(row["source"].split(":")[0]).stem + "." + row["test"]
        require(key not in unit, "Repeated Python test")
        unit[key] = row["id"]
    for row in inventory(commit, "evidence/runtime/web"):
        if row["record"] == "python":
            require(row["case"] not in web, "Repeated Web reference")
            web[row["case"]] = row["id"]
    names = {v: k for block in (unit, web) for k, v in block.items()}
    require(len(names) == len(unit) + len(web), "Duplicate inventory identifier")
    for category, fields in (
        ("feature", ("unit", "skipped")),
        ("interaction", ("unit", "relatedPython")),
        ("operations", ("handlers",)),
    ):
        for r in inventory(commit, "acceptance/" + category):
            for field in fields:
                for key in r.get(field, []):
                    links[names[key]].add(r["id"])
    return unit, web, links


def declarations(source, module):
    result = {}
    for group in ast.parse(source).body:
        if not isinstance(group, ast.ClassDef):
            continue
        for child in group.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test"):
                name = ".".join((module, group.name, child.name))
                require(name not in result, "Shadowed test")
                result[name] = f"tests/{module}.py:{child.lineno}"
    return result


def observed(module, names, entry):
    """Only admit an exact match to the measured full and skipped ID lists."""
    require(
        len(names) == entry["tests"] and ids_sha256(list(names)) == entry["idsSha256"], "Unmatched module IDs"
    )
    skipped = set()
    if module == "test_terminal_mux":
        skipped = {"test_terminal_mux.TerminalMuxTests.test_private_server_detach_reopen_and_end_one"}
    if module == "test_windows_platform":
        skipped = set(names)
    require(
        skipped <= set(names)
        and len(skipped) == entry["skipped"]
        and ids_sha256(list(skipped)) == entry["skippedIdsSha256"],
        "Unmatched skip IDs",
    )
    return skipped


def python_evidence(group, run, *, original):
    """001 had independent B/C reruns. Never use them to fill another batch."""
    backend = run["suites"]["backend"]
    if not original:
        require("separateBackend" not in run, "Review new backend attempt")
    if group == "A" or (group == "B" and not original):
        expect(backend, status="verified")
    if group == "A":
        expect(run["web"]["terminal-chromium"], exit=0, tests=4)
    if original and group == "B":
        expect(backend, status="not-run")
        backend = expect(run["separateBackend"], status="verified")
    if original and group == "C":
        expect(backend, status="failed", exit=1)
        expect(backend["python"], failed=["test_commercial_runtime_events"])
        backend = run["separateBackend"]
    if group in "CD":
        expect(backend, status="incomplete", exit=2)
    return backend["python"]


def runs(folder, matrix):
    modules = None
    evidence = {}
    original = matrix["batch"] == "82df2e9cf94b42e9a5402b0995879a91"
    require(original or digest(folder / "matrix.json") == MATRIX_007, "Review Python build selection")
    for group in "ABCD":
        path = folder / f"engineering-{group}.json"
        proof = matrix["groups"][group]
        run = expect(
            checked(path),
            group=group,
            matrix=matrix["batch"],
            sameBinary=True,
            **{key: proof[key] for key in ("frontendSha256", "binarySha256", "profile", "cacheKey")},
        )
        report = python_evidence(group, run, original=original)
        rows = report["modules"]
        require(
            not report.get("failed")
            and sum(e["tests"] for e in rows.values()) == report["tests"]
            and sum(e["skipped"] for e in rows.values()) == report["skipped"],
            "Incomplete Python reference",
        )
        require(modules is None or rows == modules, "Different reference IDs")
        modules = rows
        evidence[path.name] = digest(path)
    return modules, evidence


def current(commit, modules):
    sources = git(ROOT, "archive", commit, "tests")
    sites, skipped = {}, set()
    with tarfile.open(fileobj=BytesIO(sources), mode="r:") as data:
        for name, entry in sorted(modules.items()):
            item = data.getmember(f"tests/{name}.py")
            require(item.isfile(), "Test source must be a regular file")
            tests = declarations(data.extractfile(item).read(), name)
            skipped.update(observed(name, tests, entry))
            sites.update(tests)
    return sites, skipped


def reconcile(unit, web, links, sites, skipped):
    rows = []
    for key in sorted(set(unit) | set(sites) | set(web), key=lambda k: (unit.get(k, "Z"), k)):
        if key in skipped:
            label = "跳过"
        elif key in sites:
            label = "通过"
        elif key in unit:
            label = "仅历史名称"
        else:
            label = "独立脚本"
        linked_ids = sorted(links.get(key, []))
        rows.append(
            [
                unit.get(key),
                web.get(key),
                key,
                sites.get(key),
                label,
                [i for i in linked_ids if i.startswith("F")],
                [i for i in linked_ids if i.startswith("W")],
                [i for i in linked_ids if i[0] not in "FW"],
            ]
        )
    return rows


def report(args):
    pins = read_pins(args.pins)
    folder = args.acceptance.absolute()
    matrix = checked(folder / "matrix.json")
    for branch, sha in pins.items():
        expect(matrix["branches"][branch], commit=sha)
    modules, inputs = runs(folder, matrix)
    unit, web, links = linked(pins["main"])
    sites, skipped = current(pins["main"], modules)
    rows = reconcile(unit, web, links, sites, skipped)
    notes = additions(pins["main"], unit, sites)
    for row in rows:
        row.extend(notes.get(row[2], (None, [])))
    report = {
        "batch": matrix["batch"],
        "main": pins["main"],
        "inputs": inputs,
        "modules": len(modules),
        "inventory": len(unit),
        "webReferences": len(web),
        "shared": len(set(unit) & set(web)),
        "all": Counter(r[4] for r in rows),
        "historical": Counter(r[4] for r in rows if r[0]),
        "web": Counter(r[4] for r in rows if r[1]),
        "additions": len(sites.keys() - unit.keys()),
        "linkedFeatures": len(set().union(*(r[5] for r in rows if r[4] == "通过"))),
        "linkedInteractions": len(set().union(*(r[6] for r in rows if r[4] == "通过"))),
    }
    args.out.mkdir()
    target = args.out / "python.tsv"
    table(target, "U Y 测试标识 本批源码 本批参考工程 关联F 关联W 关联操作 变更提交 补查F", rows)
    report["sha256"] = digest(target)
    with (args.out / "summary.json").open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False), file=f)
    print({k: v for k, v in report.items() if k not in ("inputs", "sha256", "main")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("pins", "acceptance", "out"):
        cli.add_argument(k, type=Path)
    report(cli.parse_args())
