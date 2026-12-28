"""Validate a same-build pairing ledger and its bidirectional W references."""

from collections import Counter, defaultdict
from functools import lru_cache
import io
import re
import subprocess
import tarfile

from check_ledger import git_tree
from matrix import INVENTORY, ROOT, require
from pair_evidence import (
    ARCHIVE,
    ASSETS,
    ENGINES,
    PAIRED_STAGES,
    SERVICES,
    Scenario,
    assertion_key,
    summarize,
    variants,
    w_ids,
)


@lru_cache(maxsize=1)
def sources(commit):
    """Resolve historical line numbers against the recorded tests, even after a fixture edit."""
    git_tree(commit)
    data = subprocess.check_output(
        ["git", "archive", "--format=tar", commit, "--", "scripts/frontend_acceptance"], cwd=ROOT
    )
    with tarfile.open(fileobj=io.BytesIO(data)) as bundle:
        return {
            f.name: bundle.extractfile(f).read().decode().splitlines()
            for f in bundle
            if f.isfile() and f.name.endswith((".py", ".mjs"))
        }


def verify_assertion(check, files):
    path, line = check["check"].rsplit(":", 1)
    content = files.get(path, ())
    require(
        0 < int(line) <= len(content)
        and any(word in content[int(line) - 1] for word in ("check(", "assert", "record(")),
        f"Missing check {path}:{line}",
    )
    assertion_key(check)


def check_snapshot(snapshot, stage):
    require(
        snapshot["record"] == "snapshot"
        and snapshot["stage"] == stage
        and snapshot["inventoryCommit"] == INVENTORY
        and "frontend/package.json" in git_tree(snapshot["commit"]),
        "Wrong paired build",
    )
    assets, binaries = snapshot["assets"], snapshot["binaries"]
    require(
        set(snapshot["engines"]) == set(ENGINES)
        and all(snapshot["engines"].values())
        and set(binaries) == set(SERVICES)
        and len(set(binaries.values())) == len(SERVICES)
        and set(assets) == set(ASSETS)
        and set(assets["compressedFiles"]) == {"br", "gzip"}
        and all(0 < count <= assets["publicFiles"] for count in assets["compressedFiles"].values())
        and all(
            re.fullmatch("[0-9a-f]{64}", v)
            for v in (*binaries.values(), assets["manifestSha256"], assets["compressedSha256"])
        ),
        "Missing browser or artifact identity",
    )


def pair_index(snapshot, rows, files, archive=ARCHIVE):
    """Group only directly observed IDs. A shared entry does not imply equal service coverage."""
    seen = set()
    refs = defaultdict(lambda: defaultdict(dict))
    counts = {s: Counter() for s in SERVICES}
    for number, row in enumerate(rows, 2):
        case = Scenario.from_record(row)
        require(
            row["record"] == "pair" and case.name not in seen and case.script.as_posix() in files,
            f"Missing or duplicate paired case {case.name}",
        )
        seen.add(case.name)
        total = counts[case.backend]
        total["scenarios"] += 1
        for engine, reports in variants(row).items():
            total["runs"] += 1
            if case.entry != "pair_probe":
                version = snapshot["engines"][engine]
                raw = [
                    dict(r, **snapshot["assets"], engine=engine, backend=case.backend, browserVersion=version)
                    for r in reports
                ]
                require(
                    summarize(case, engine, raw, snapshot["assets"], version) == reports,
                    f"Unexpected fields in {case.name}",
                )
                for report in reports:
                    total["checks"] += len(report["checks"])
                    for c in report["checks"] + report.get("serviceChecks", []):
                        verify_assertion(c, files)
            else:
                for report in reports:
                    kind = "simulatedMoves" if report["mode"] == "simulated-rust" else "moves"
                    total[kind] += len(report["moves"])
            for key in w_ids(case, engine, reports):
                anchor = f"{archive.name}:{number}"
                refs[key][case.backend].setdefault(anchor, []).append(engine)
    for service in SERVICES:
        counts[service]["w"] = sum(service in by_service for by_service in refs.values())
    require(snapshot["summary"] == counts, "Paired scenario or W totals changed")
    return refs


def verify_prerequisite(archives, direct, item):
    """An observation at an earlier Rust gate cannot be reused as a direct W result."""
    require("python" in direct and "rust" not in direct, "Not a blocked companion case")
    require(set(item) == {"reference", "id", "scope"}, "Unexpected prerequisite fields")
    name, line = item["reference"].rsplit(":", 1)
    path = next((p for p in archives if p.name == name), None)
    require(
        path and line.isdecimal() and 2 <= int(line) <= len(archives[path]),
        "Missing prerequisite reference",
    )
    row = archives[path][int(line) - 1]
    require(
        row["backend"] == "rust"
        and any(
            check["id"] == item["id"] and check["scope"] == item["scope"]
            for variant in row["variants"]
            for report in variant["reports"]
            for field in ("checks", "serviceChecks")
            for check in report.get(field, ())
        ),
        "Missing Rust prerequisite check",
    )


def verify_browser_links(snapshot, paired, refs, progress, field):
    """Bind browser branches to one update, without inferring any service was reached."""
    require(snapshot["commit"] == paired["commit"], "Browser and pair builds differ")
    linked = set()
    for key, item in progress.items():
        for n, update in enumerate(item["updates"]):
            evidence = update["evidence"]
            if field not in evidence:
                continue
            test = paired["testCommit"] if evidence.get("observed") else snapshot["testCommit"]
            require(
                n > 0
                and key in refs
                and key not in linked
                and evidence["stage"] == snapshot["stage"]
                and update["commit"] == snapshot["commit"]
                and evidence["testCommit"] == test
                and evidence["previous"] == item["updates"][n - 1]["evidence"]["references"][0]
                and evidence[field] == refs[key]
                and (evidence.get("observed") or evidence["references"] == refs[key]),
                f"{field} evidence mismatch for {key}",
            )
            linked.add(key)
    require(linked == refs.keys(), f"Unlinked {field} case")
    return refs


def verify_pairs(archives, progress, stage="FE10.2", *, browser=None):
    """Check one stage without inheriting any observations from another build or phase."""
    paths = PAIRED_STAGES[stage]
    require(archives.keys() == set(paths), "Missing paired build")
    snapshots = {}
    refs = defaultdict(lambda: defaultdict(dict))
    builds = set()
    assets = set()
    for archive in paths:
        snapshot, *rows = archives[archive]
        check_snapshot(snapshot, stage)
        require(
            rows and snapshot["engines"] == archives[paths[0]][0]["engines"],
            f"Empty archive or mismatched browser versions in {archive.name}",
        )
        builds.add(snapshot["commit"])
        assets.add(snapshot["assets"]["manifestSha256"])
        current = pair_index(snapshot, rows, sources(snapshot["testCommit"]), archive)
        for key, results in current.items():
            snapshots.setdefault(key, snapshot)
            for service, anchors in results.items():
                refs[key][service].update(anchors)

    require(
        len(builds) == len(assets) == len(paths),
        "Duplicate product build or asset manifest",
    )
    updates = {}
    for key, item in progress.items():
        for index, entry in enumerate(item["updates"]):
            evidence = entry["evidence"]
            if evidence["stage"] == stage:
                if browser and key in browser and key not in refs:
                    require(
                        "observed" not in evidence and "rustPrerequisite" not in evidence,
                        f"Browser-only case cannot supply a service observation for {key}",
                    )
                    continue
                require(key not in updates and index > 0, f"Duplicate or unowned pair {key}")
                updates[key] = (entry, item["updates"][index - 1])
    require(refs.keys() == updates.keys(), "Missing or unobserved paired W")
    for key, (update, previous) in updates.items():
        snapshot = snapshots[key]
        evidence = update["evidence"]
        if "rustPrerequisite" in evidence:
            verify_prerequisite(archives, refs[key], evidence["rustPrerequisite"])
        expected = [
            anchor
            for archive in paths
            for service in SERVICES
            for anchor in refs[key].get(service, {})
            if anchor.startswith(archive.name + ":")
        ]
        observed = {
            service: [engine for engine in ENGINES if any(engine in seen for seen in by_ref.values())]
            for service, by_ref in refs[key].items()
        }
        require(
            update["commit"] == snapshot["commit"]
            and evidence["testCommit"] == snapshot["testCommit"]
            and evidence["previous"] == previous["evidence"]["references"][0]
            and evidence["observed"] == observed
            and evidence["references"] == expected,
            f"Mismatch between paired references and evidence for {key}",
        )
    return refs
