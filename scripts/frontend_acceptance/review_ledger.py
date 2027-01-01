"""Resolve W, F and transport IDs to independent phase evidence, the FE10.1 supplement and paired runs."""

import argparse
from collections import Counter
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import subprocess

from case_assertions import case_lines, filename
from check_ledger import PHASES, check_archive, git_tree, read_rows
from fe11_locations import interaction_locations
from hits import original
from ledger_sources import BASELINE_TESTS, check_call, locations, recorded, span, verify_phase
from matrix import INVENTORY, PROGRESS, ROOT, index, matrix, require, validate
from pair_evidence import FINAL, FOCUS_BUILD, LAYOUT, PAIRED_STAGES, PANELS, SERVICES, SHORT
from review_boundaries import BOUNDARIES, PANEL, SWIPE, boundary_index
from review_focus import FOCUS, verify_focus
from review_pairs import verify_browser_links, verify_pairs
from review_probes import DELIVERY, ENGINES, NOTICES, early_groups
from rust_gap_closure import verify_gates

SUPPLEMENT = PROGRESS.with_name("frontend-fe10-1.jsonl")
STATUSES = {"已验证通过", "部分验证", "存在功能差距", "仅静态核对", "环境受限", "测试异常"}


@cache
def probe_lines(tests, path):
    return case_lines(original(tests, path), Path(path).stem)


def verify_probes(records, progress):
    build = records[0]
    require(build["record"] == "snapshot" and build["inventoryCommit"] == INVENTORY, "Wrong FE10.1 build")
    tests = build["verificationCommit"]
    files = git_tree(tests)
    source = git_tree(build["commit"])
    suites = index(r for r in records if r["record"] == "suite")
    probes = index(r for r in records if r["record"] == "probe")
    paths = {
        key: "scripts/frontend_acceptance/" + filename(group).as_posix()
        for group, keys in early_groups().items()
        for key in keys
    }
    require(
        len(records) == 1 + len(suites) + len(probes)
        and len(paths) == build["browserCases"] == 1020
        and build["deliveryCases"] == len(NOTICES)
        and probes.keys() == paths.keys() | NOTICES,
        "Wrong supplemental W set",
    )
    delivery = original(tests, DELIVERY)
    require(
        hashlib.sha256(("\n".join(delivery) + "\n").encode()).hexdigest() == build["deliverySha256"],
        "Changed delivery source",
    )
    for suite in suites.values():
        require(
            suite["engine"] in ENGINES
            and suite["passed"] > 0
            and suite["id"] == suite["engine"] + "-" + suite["logs"]["cases.jsonl"][:12],
            "Invalid supplemental run",
        )
    used = set()
    result = {}
    for line, probe in enumerate(records, 1):
        if probe["record"] != "probe":
            continue
        k = probe["id"]
        if k in NOTICES:
            method = probe["python"]["method"].removeprefix("Delivery.")
            path, n = probe["python"]["check"].rsplit(":", 1)
            require(
                path == DELIVERY
                and method.startswith(f"test_{k[4:]}_")
                and 0 < int(n) <= len(delivery)
                and delivery[int(n) - 1].strip() == f"async def {method}(self):",
                f"Invalid notification assertion {k}",
            )
        else:
            checks = probe["checks"]
            require(
                checks.keys() <= suites.keys() and {suites[s]["engine"] for s in checks} == ENGINES,
                f"Incomplete browser evidence {k}",
            )
            used.update(checks)
            for refs in checks.values():
                require(refs and len(set(refs)) == len(refs), f"Invalid probe list {k}")
                for ref in refs:
                    path, n = ref.rsplit(":", 1)
                    require(path == paths[k] and path in files, f"Wrong case group {k}")
                    check_call(k, path, original(tests, path), int(n))
                    require(
                        k in probe_lines(tests, path).get(int(n), set()),
                        f"Missing case assertion {k}",
                    )
        anchor = f"{SUPPLEMENT.name}:{line}"
        entries = [u for u in progress[k]["updates"] if u["evidence"]["stage"] == "FE10.1"]
        require(len(entries) == 1, f"Missing or duplicate supplement {k}")
        update = entries[0]
        require(
            update["commit"] == build["commit"]
            and update["evidence"]["testCommit"] == tests
            and update["evidence"]["references"][0] == anchor
            and set(update["locations"]) <= source
            and all(probe[key] == update[key] for key in ("status", "remaining", "difference")),
            f"Stale supplement {k}",
        )
        result[k] = anchor
    require(used == suites.keys(), "Unlinked supplemental run")
    recorded(SUPPLEMENT, records)
    return result


def validate_progress(definitions, progress):
    replaced = {k: v["acceptance"]["follow"] for k, v in progress.items() if v["life"] == "已替换"}
    require(len(replaced) == 6 and len(definitions) == 7152, "Lifecycle count drift")
    for k, follow in replaced.items():
        require(
            follow
            and len(follow) == len(set(follow))
            and set(follow) <= definitions.keys()
            and not progress[k]["updates"],
            f"Invalid replacement {k}",
        )
    baseline = read_rows(PROGRESS.with_name("frontend-baseline.jsonl"))
    require(
        baseline[0]["inventoryCommit"] == INVENTORY
        and index(t for t in baseline if t["record"] == "interaction").keys() == definitions.keys(),
        "Wrong baseline coverage",
    )
    verify_phase(PROGRESS.with_name("frontend-baseline.jsonl"), baseline)
    for k, definition in definitions.items():
        updates = progress[k]["updates"]
        stages = [u["evidence"]["stage"] for u in updates]
        require(updates and len(stages) == len(set(stages)), f"Missing or repeated updates {k}")
        require(("FE0.9" in stages) == bool(definition["priority"]), f"Priority mismatch {k}")
        for u in updates:
            ev = u["evidence"]
            require(
                u["inventoryCommit"] == INVENTORY
                and u["status"] in STATUSES
                and re.fullmatch(r"\d{4}-\d\d-\d\d", u["date"])
                and re.fullmatch("[a-f0-9]{40}", u["commit"])
                and u["locations"]
                and u["difference"]
                and u["remaining"]
                and ev["features"] == definition["features"]
                and all(
                    ev.get(field)
                    for field in ("input", "environment", "python", "rust", "realDevice", "references")
                ),
                f"Invalid update {k}",
            )
            locations(k, u)
            if ev["stage"] == "FE0.9":
                file, line = ev["references"][0].rsplit(":", 1)
                require(
                    file == "frontend-baseline.jsonl"
                    and 0 < int(line) <= len(baseline)
                    and baseline[int(line) - 1]["id"] == k
                    and baseline[0]["commit"] == u["commit"]
                    and ev.get("testCommit") == BASELINE_TESTS,
                    f"Wrong baseline reference {k}",
                )
            else:
                require(ev["owner"] == definition["owner"] and ev["device"], f"Missing owner or device {k}")
    return replaced


def basis(k, case, extra, counts):
    # A shared baseline, navigation driver or successful wait is never sufficient.
    if k in extra:
        return "通知投递专项" if k in NOTICES else "三内核补充分支"
    checks = case["checks"]
    if "case" in checks:
        return "分支断言"
    if case.get("pair"):
        return "同号配对"
    if case.get("review"):
        return "专项复核"
    if case.get("additional"):
        return "补充断言"
    if "result" in checks:
        return "条件后结果"
    if "delta" in checks:
        return "增量断言"
    if any(
        re.fullmatch(r"(replacement:)?V\d+", name) and counts[name.removeprefix("replacement:")] == 1
        for name in checks
    ):
        return "独立原断言"
    if case.get("python"):
        return "同号服务用例"
    raise ValueError(f"No independent assertion for {k}")


def pair_runs(refs, snapshots):
    """Expose each run without attributing stage-wide services to one build."""
    for service, observations in refs.items():
        for anchor, engines in observations.items():
            build = snapshots[anchor.rsplit(":", 1)[0]]
            yield {
                "reference": anchor,
                "commit": build["commit"],
                "testCommit": build["testCommit"],
                "service": service,
                "engines": engines,
            }


def review(pair_stage="FE10.2"):
    rows = matrix()
    validate(rows)
    definitions = index(rows)
    progress = index(read_rows(PROGRESS))
    replaced = validate_progress(definitions, progress)
    owned = {}
    for phase in PHASES:
        path = PROGRESS.with_name(f"frontend-{phase.lower()}.jsonl")
        check_archive(phase, path, definitions, progress, owned)
    require(owned.keys() == definitions.keys(), "Incomplete primary ownership")
    extra = verify_probes(read_rows(SUPPLEMENT), progress)
    require(
        extra.keys()
        == {k for k, v in progress.items() if any(u["evidence"]["stage"] == "FE10.1" for u in v["updates"])},
        "Unlinked supplement",
    )
    # Keep the original full regression as the default view. All subsequent
    # targeted runs are verified even when looking up a different stage.
    paired_runs = {}
    snapshots = {}
    focus = {}
    boundaries = {}
    for stage, paths in PAIRED_STAGES.items():
        archives = {path: read_rows(path) for path in paths}
        snapshots.update((path.name, rows[0]) for path, rows in archives.items())
        browser = None
        if stage == "FE10.3":
            focus_rows = read_rows(FOCUS)
            focus = verify_focus(
                focus_rows, archives[LAYOUT][0], archives[PANELS][0], archives[SHORT][0], progress
            )
            recorded(FOCUS, focus_rows)
            browser = focus
        elif stage == "FE10.7":
            ui = read_rows(BOUNDARIES)
            require({PANEL, SWIPE} <= git_tree(ui[0]["testCommit"]), "Missing UI test sources")
            boundaries = verify_browser_links(
                ui[0], archives[FOCUS_BUILD][0], boundary_index(ui), progress, "boundaries"
            )
            recorded(BOUNDARIES, ui)
            for ref in [*ui[0]["shared"], *(row["test"] for row in ui[1:])]:
                span(ui[0]["testCommit"], ref)
            browser = boundaries
            verify_gates(archives[FINAL], progress)
        paired_runs[stage] = verify_pairs(archives, progress, stage, browser=browser)
    pairs = paired_runs[pair_stage]
    counts = Counter(
        ref.removeprefix("replacement:") for _, case, _ in owned.values() for ref in case["checks"]
    )
    # Keep provenance anchored to the recorded tree. Resolve the later
    # implementation path separately against this checkout's tracked sources.
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    sources = git_tree(head)
    result = []
    for d in rows:
        k = d["id"]
        ref, case, _ = owned[k]
        u = d["current"]
        resolved = locations(k, u)
        current = interaction_locations(k, d["transport"], resolved, sources)
        require(all((ROOT / path).is_file() for path in current), f"Review moved implementation {k}")
        item = {
            "id": k,
            "features": d["features"],
            "owner": d["owner"],
            "definition": d["definition"],
            "name": d["case"]["name"],
            "transport": d["transport"],
            "requires": d["requires"],
            "priority": d["priority"],
            "initial": d["baseline"]["verdict"],
            "scope": d["baseline"]["scope"],
            "basis": basis(k, case, extra, counts),
            "phase": ref,
            "recordedCommit": u["commit"],
            "recordedLocations": u["locations"],
            "locations": current,
            "status": u["status"],
            "difference": u["difference"],
            "remaining": u["remaining"],
            "latest": u["evidence"]["references"][0],
        }
        if resolved != u["locations"]:
            item["correctedLocations"] = resolved
        if k in extra:
            item["supplement"] = extra[k]
        if k in focus:
            item["focus"] = focus[k]
        if k in boundaries:
            item["boundaries"] = boundaries[k]
        if k in pairs:
            item["pairs"] = pairs[k]
            item["pairStage"] = pair_stage
            item["pairRuns"] = list(pair_runs(pairs[k], snapshots))
            paired = next(
                x["evidence"] for x in progress[k]["updates"] if x["evidence"]["stage"] == pair_stage
            )
            item["pairedEvidence"] = {
                name: paired[name] for name in (*SERVICES, "device", "realDevice", "observed")
            }
            if "rustPrerequisite" in paired:
                item["rustPrerequisite"] = paired["rustPrerequisite"]
        result.append(item)
    require(
        Counter(x["scope"] for x in result if x["initial"] == "部分验证")
        == {
            "浏览器条件": 130,
            "浏览器断言": 134,
            "主线增量核对": 44,
        },
        "Partial coverage mismatch",
    )
    return result, replaced


def observed_on(item, service):
    """Select direct observations from a single stage separately from prerequisite checks."""
    pairs = item.get("pairs", {})
    if service == "both":
        return all(name in pairs for name in SERVICES)
    if service == "rust-prerequisite":
        return "rustPrerequisite" in item
    return service is None or service in pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", help="W (including an old W), F, H, E, T or P")
    parser.add_argument("--partial", action="store_true", help="review all originally partial items")
    parser.add_argument("--priority", action="store_true")
    parser.add_argument(
        "--pair-stage", choices=tuple(PAIRED_STAGES), default="FE10.2", help="Pairing archive to inspect"
    )
    parser.add_argument(
        "--observed",
        choices=(*SERVICES, "both", "rust-prerequisite"),
        help="Select direct observations or an earlier Rust gate. Includes refusals.",
    )
    parser.add_argument("--status", choices=sorted(STATUSES), help="Filter by the latest W verdict")
    parser.add_argument("--jsonl", action="store_true")
    args = parser.parse_args()
    rows, replaced = review(args.pair_stage)
    ids = replaced.get(args.id, [args.id])
    selected = [
        r
        for r in rows
        if (not args.partial or r["initial"] == "部分验证")
        and (not args.priority or r["priority"])
        and (not args.status or r["status"] == args.status)
        and observed_on(r, args.observed)
        and (not args.id or r["id"] in ids or args.id in r["features"] + r["transport"] + r["requires"])
    ]
    if not selected:
        parser.error("No matching interaction")
    if args.jsonl:
        for row in selected:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    else:
        print(len(selected), "W", len({f for r in selected for f in r["features"]}), "F")
        print(dict(Counter(r["status"] for r in selected)))
        print(dict(Counter(r["basis"] for r in selected)))
        if args.id:
            for row in selected:
                print(row["id"], row["name"], row["status"], row["phase"], row["latest"], *row["locations"])
        else:
            for k, follow in replaced.items():
                print(k, "->", *follow)


if __name__ == "__main__":
    main()
