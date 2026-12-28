"""Export FE10.1 supplemental assertions only. Phase results are checked separately."""

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from archive import source_revision
from case_assertions import groups, read_cases
from hits import read_run
from matrix import INVENTORY, ROOT, require

ENGINES = {"chromium", "webkit", "firefox"}
NOTICES = {f"W24-{n}" for n in range(393, 409)}
DELIVERY = "scripts/frontend_acceptance/notice_delivery.py"


def early_groups():
    return {
        name: cases
        for name, (_, cases) in groups().items()
        if name.startswith("early_") or name in {"account", "administration", "enrollment", "connections"}
    }


def delivery_checks():
    """Run the named isolated tests. Never infer a success from finding a method in source."""
    env = dict(os.environ, PYTHONPATH="backend:tests:docs/web-feature-inventory/tests")
    run = subprocess.run(
        [sys.executable, "-B", DELIVERY], cwd=ROOT, env=env, text=True, capture_output=True, check=True
    )
    lines = (ROOT / DELIVERY).read_text().splitlines()
    verified = {}
    for entry in run.stderr.splitlines():
        match = re.fullmatch(r"(test_(\d{3})_\w+) \(__main__\.Delivery\.\1\) \.\.\. ok", entry)
        if not match:
            continue
        method, number = match.groups()
        k = f"W24-{number}"
        require(k in NOTICES and k not in verified, f"Unexpected notice {k}")
        start = lines.index(f"    async def {method}(self):") + 1
        end = next(
            (n for n in range(start, len(lines)) if re.match(r"    (async )?def ", lines[n])), len(lines)
        )
        require(any(f'"{k}"' in line for line in lines[start:end]), f"Missing delivery assertion {k}")
        verified[k] = {"method": f"Delivery.{method}", "check": f"{DELIVERY}:{start}"}
    require(verified.keys() == NOTICES, "Incomplete notice delivery")
    return verified


def collect(commit, tests, labs):
    manifests = {}
    suites = {}
    observations = defaultdict(dict)
    selected = {k for cases in early_groups().values() for k in cases}
    for lab in labs:
        require(lab.name not in manifests, "Duplicate lab")
        meta, _ = read_run(lab)
        manifests[lab.name] = meta
        engine = meta["engine"]
        require(
            meta["suite"] == "history" and meta["cases"] and meta["probes"] and engine in ENGINES,
            "Expected a history run with conditions and case probes",
        )
        result = {}
        read_cases(lab, meta, result)
        key = engine + "-" + meta["logs"]["cases.jsonl"][:12]
        require(key not in suites and selected.intersection(result), "Duplicate or unrelated run")
        summary = (lab / "output.log").read_text().splitlines()
        totals = {m[1]: int(m[2]) for s in summary if (m := re.fullmatch(r"# (\w+) (\d+)", s))}
        require(totals["tests"] == totals["pass"] > 0 and totals["skipped"] == 0, "Unfinished scenario")
        suites[key] = {
            "record": "suite",
            "id": key,
            "passed": totals["pass"],
            **{
                field: meta[field]
                for field in (
                    "engine",
                    "match",
                    "jobs",
                    "node",
                    "tests",
                    "tools",
                    "logs",
                    "seconds",
                    "assertionLines",
                )
            },
        }
        for k in selected.intersection(result):
            observations[k][key] = sorted({src for _, src in result[k]})
    require(observations.keys() == selected, "Missing independent probes")
    for k, runs in observations.items():
        require({suites[key]["engine"] for key in runs} == ENGINES, f"Missing browser {k}")
    builds = {(m["snapshot"], m["source"], m["assets"]) for m in manifests.values()}
    require(len(builds) == 1, "Mismatched builds")
    snapshot, source, assets = builds.pop()
    revision = source_revision(commit, manifests)
    test_revision = subprocess.check_output(
        ["git", "rev-parse", "--verify", f"{tests}^{{commit}}"], cwd=ROOT, text=True
    ).strip()
    subprocess.run(
        ["git", "diff", "--exit-code", "--quiet", test_revision, "--", "scripts/frontend_acceptance"],
        cwd=ROOT,
        check=True,
    )
    notices = delivery_checks()
    yield {
        "record": "snapshot",
        "inventoryCommit": INVENTORY,
        "commit": revision,
        "verificationCommit": test_revision,
        "source": source,
        "assets": assets,
        "snapshot": snapshot,
        "browserCases": len(observations),
        "deliveryCases": len(notices),
        "deliverySha256": hashlib.sha256((ROOT / DELIVERY).read_bytes()).hexdigest(),
    }
    yield from suites.values()
    for k, checks in sorted(observations.items()):
        yield {"record": "probe", "id": k, "checks": checks}
    for k, check in sorted(notices.items()):
        yield {"record": "probe", "id": k, "python": check}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit")
    parser.add_argument("--tests", default="HEAD")
    parser.add_argument("--match", action="store_true", help="print a --match selection for run_browser.py")
    parser.add_argument("labs", nargs="*", type=Path)
    args = parser.parse_args()
    if args.match:
        files = {Path(name).name + ".test.mjs" for group in early_groups() for name in groups()[group][0]}
        print(",".join(sorted(files)))
        return
    if not args.commit or not args.labs:
        parser.error("--commit and one or more history labs are required")
    for record in collect(args.commit, args.tests, args.labs):
        print(json.dumps(record, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
