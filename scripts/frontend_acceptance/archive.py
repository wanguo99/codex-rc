"""Export content-free assertion locations for a single source and asset snapshot."""

import argparse
import json
from pathlib import Path
import subprocess

from hits import delta_cases, reconcile
from matrix import ROOT, INVENTORY, matrix, validate, require
from run_browser import digest


def source_revision(revision, labs):
    sha = subprocess.check_output(
        ["git", "rev-parse", "--verify", f"{revision}^{{commit}}"], cwd=ROOT, text=True
    ).strip()
    subprocess.run(["git", "diff", "--exit-code", "--quiet", sha, "--", "frontend/src"], cwd=ROOT, check=True)
    unknown = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "--", "frontend/src"], cwd=ROOT
    )
    require(not unknown, "Commit the implementation before collecting stage evidence")
    sources = digest(ROOT / "frontend/src")
    require(all(m["source"] == sources for m in labs.values()), "Source differs from selected code")
    return sha


def archive(revision, rows, labs):
    manifests = {lab.name: json.loads((lab / "run.json").read_text()) for lab in labs}
    require(len(labs) == len(manifests), "Duplicate runs")
    sha = source_revision(revision, manifests)
    # Fully reconcile (and validate checksums) before writing the first line.
    traces = list(reconcile(rows, labs))
    first = next(iter(manifests.values()))
    yield {
        "record": "snapshot",
        "inventoryCommit": INVENTORY,
        "commit": sha,
        "source": first["source"],
        "assets": first["assets"],
        "snapshot": first["snapshot"],
        "total": len(rows),
        "hits": sum(bool(trace["hits"]) for trace in traces),
    }
    jobs = {}
    for name, meta in manifests.items():
        key = (
            meta["suite"] + ("-probes" if meta["probes"] else "") + "-" + meta["logs"]["assertions.jsonl"][:8]
        )
        if meta["engine"] in ("webkit", "firefox"):
            key += "-" + meta["engine"]
        require(key not in jobs.values(), "Duplicate suite evidence")
        jobs[name] = key
        yield {
            "record": "suite",
            "id": key,
            **{
                k: meta[k]
                for k in (
                    "suite",
                    "engine",
                    "engineOverride",
                    "node",
                    "tests",
                    "tools",
                    "seconds",
                    "logs",
                    "assertionLines",
                )
            },
            "frontend": meta["frontend"],
            "cases": meta.get("cases", {}),
            "files": len(meta["files"]),
            "match": meta["match"],
            "priority": meta["priority"],
            "owner": meta.get("owner"),
            "jobs": meta.get("jobs"),
        }
    for trace in traces:
        checks = {}
        for ref, matches in trace["hits"].items():
            # An assertion may run in several successful suites. Group their
            # line numbers without treating repeat observations as new cases.
            for name, location in matches:
                path, number = location.rsplit(":", 1)
                target = checks.setdefault(ref, {}).setdefault(jobs[name], {})
                target.setdefault(path, []).append(int(number))
        yield {
            "record": "interaction",
            "id": trace["id"],
            "owner": trace["owner"],
            "checks": checks,
            "missing": trace["missing"],
            "missingDelta": trace["missingDelta"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="committed version of the tested frontend/src")
    parser.add_argument("--owner")
    parser.add_argument(
        "--include-delta", action="store_true", help="retain all 44 cross-domain regression IDs"
    )
    parser.add_argument("labs", nargs="+", type=Path)
    args = parser.parse_args()
    rows = matrix()
    validate(rows)
    if args.owner:
        owned = [row for row in rows if args.owner in (row["owner"], row["owner"].split(".")[0])]
        require(owned, "No matching owner")
        selected = {row["id"] for row in owned}
        if args.include_delta:
            selected.update(delta_cases())
        rows = [row for row in rows if row["id"] in selected]
    for record in archive(args.commit, rows, args.labs):
        print(json.dumps(record, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
