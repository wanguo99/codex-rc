"""Verify the desktop/drawer transition controls independently of service observations."""

from collections import defaultdict
import re
import subprocess

from matrix import INVENTORY, PROGRESS, ROOT, require
from pair_evidence import ENGINES
from review_pairs import verify_browser_links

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
    return verify_browser_links(snapshot, new, refs, progress, "focus")
