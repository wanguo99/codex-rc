"""Verify the desktop/drawer transition controls independently of service observations."""

from collections import defaultdict
import re
import subprocess

from matrix import INVENTORY, PROGRESS, ROOT, require
from pair_evidence import ENGINES

FOCUS = PROGRESS.with_name("frontend-fe10-3-focus.jsonl")
TESTS = (
    "frontend/tests/workspace-rail-return.mjs",
    "frontend/tests/workspace-panel-focus.mjs",
    "frontend/tests/workspace-delivery-motion.mjs",
)


def focus_cases(sources):
    """Take the case names from the test, including its list/chat and pinned/collapsed variants."""
    cases = {}
    for path, source in sources.items():
        for line, text in enumerate(source.splitlines(), 1):
            if text.lstrip().startswith("//"):
                continue
            for key in re.findall(r"'(W\d\d-\d{3}(?:\.[\w-]+)?)'", text):
                require(key not in cases, f"Duplicate focus case {key}")
                cases[key] = f"{path}:{line}"
    return cases


def focus_index(rows, sources):
    cases = focus_cases(sources)
    refs = defaultdict(list)
    seen = set()
    for n, row in enumerate(rows, 2):
        key = row["id"]
        require(
            key in cases and key not in seen and row["record"] == "focus" and row["test"] == cases[key],
            f"Unknown or repeated focus assertion {key}",
        )
        seen.add(key)
        require(
            all(
                set(row[phase]) == set(ENGINES) and all(type(v) is bool for v in row[phase].values())
                for phase in ("before", "panels", "after")
            )
            and all(v is True for v in row["after"].values()),
            f"Missing browser observation or lost focus in {key}",
        )
        refs[key.split(".")[0]].append(f"{FOCUS.name}:{n}")
    require(seen and seen == cases.keys(), "Missing focus variant")
    return refs


def verify_focus(archive, old, panels, new, progress):
    snapshot, *rows = archive
    require(
        snapshot["record"] == "snapshot"
        and snapshot["stage"] == "FE10.3"
        and snapshot["inventoryCommit"] == INVENTORY
        and snapshot["previousCommit"] == old["commit"]
        and snapshot["panelCommit"] == panels["commit"]
        and snapshot["commit"] == new["commit"] == snapshot["testCommit"]
        and snapshot["engines"] == old["engines"] == panels["engines"] == new["engines"]
        and snapshot["previousAssets"] == old["assets"]
        and snapshot["panelAssets"] == panels["assets"]
        and snapshot["assets"] == new["assets"],
        "Wrong focus comparison",
    )
    require(re.fullmatch("[0-9a-f]{40}", snapshot["testCommit"]), "Invalid UI test commit")
    sources = {
        path: subprocess.check_output(
            ["git", "show", f"{snapshot['testCommit']}:{path}"], cwd=ROOT, text=True
        )
        for path in TESTS
    }
    refs = focus_index(rows, sources)
    linked = set()
    for key, item in progress.items():
        for n, update in enumerate(item["updates"]):
            evidence = update["evidence"]
            if "focus" not in evidence:
                continue
            require(
                n > 0
                and key in refs
                and key not in linked
                and evidence["stage"] == snapshot["stage"]
                and update["commit"] == snapshot["commit"]
                and evidence["testCommit"]
                == (new["testCommit"] if evidence.get("observed") else snapshot["testCommit"])
                and evidence["previous"] == item["updates"][n - 1]["evidence"]["references"][0]
                and evidence["focus"] == refs[key]
                and (evidence.get("observed") or evidence["references"] == refs[key]),
                f"Focus evidence mismatch for {key}",
            )
            linked.add(key)
    require(linked == refs.keys(), "Unlinked focus case")
    return refs
