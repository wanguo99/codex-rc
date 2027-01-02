"""Summarize a fixed range for test selection. Do not create a candidate or grant test credit."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

import batch
from batch import BE, FE, ROOT, git, require
from joint_delta import LINKS

IDENTIFIER = re.compile(r"(?<![A-Z0-9])(?:INT-\d{3}|FE13-I\d{3}|[FW]\d{2}-\d{3}|H\d{3}|[ET]\d{2})(?!\d)")
# Key shared behavior must never be narrowed to just the tickets mentioned by a commit.
CORE = re.compile(
    r"auth|session|login|database|storage|sqlite|migrat|identity|connection|permission|lifecycle|feed|socket|protocol|schema|store\.",
    re.I,
)
WEBS = {"frontend": "AC", "backend": "AB", "rust-frontend": "BD", "rust": "CD"}
WIDE = ("configs/", "tests/build/", "scripts/build/", ".github/", "devtool", "requirements")
CONTRACT = ("docs/product-inventory/", "docs/api-v2", "docs/events-v2")


def classify(branch, path):
    """A non-product path may still change a test, its ground truth or the build."""
    if path.startswith(CONTRACT):
        return "contract", "ABCD"
    if path.startswith(WIDE) or path.endswith((".lock", "-lock.json", "package.json", "Cargo.toml")):
        return "build", "ABCD"
    if path.startswith(("integration/", "scripts/", "tests/")):
        return "tool", "ABCD"
    if path.startswith("docs/") and path.endswith(".md"):
        return "review-doc", ""
    if path.startswith("docs/"):
        return "evidence", "ABCD"
    root = path.split("/", 1)[0]
    if root not in WEBS or (branch, root) not in {
        ("main", "frontend"),
        ("main", "backend"),
        (FE, "rust-frontend"),
        (BE, "rust"),
    }:
        return "unknown", "ABCD"
    if "/tests/" in path or "/scripts/" in path:
        return "test", WEBS[root]
    return ("shared-state", "ABCD") if CORE.search(path) else ("product", WEBS[root])


def links():
    refs, probes = defaultdict(set), defaultdict(set)
    for table in ("initial", "followup", "handoff", "additional"):
        with (ROOT / f"docs/issues/{table}.tsv").open() as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                issue = row["编号"]
                require(issue not in refs, "Repeated issue")
                refs[issue].add(issue)
                for key in ("F", "W", "接口"):
                    for ref in IDENTIFIER.findall(row[key]):
                        refs[ref].add(issue)
    for row in LINKS.splitlines():
        n, groups, *cases = row.split()
        probes["INT-" + n].update(cases)
    return refs, probes


def impact(branch, old, new, refs, probes):
    batch.ancestor(old, new)
    commits = []
    mapping = defaultdict(set)
    # First-parent commits identify the handoff. Diffing against their first
    # parent also includes files arriving through a merge.
    for line in git(ROOT, "log", "--first-parent", "--format=%H %s", old + ".." + new).decode().splitlines():
        sha, message = line.split(" ", 1)
        named = set(IDENTIFIER.findall(message))
        issues = set().union(*(refs.get(tag, set()) for tag in named))
        names = (
            git(ROOT, "diff", "--no-renames", "--name-only", "-z", sha + "^", sha, "--")
            .decode()
            .split("\0")[:-1]
        )
        for path in names:
            mapping[path].update(issues)
        commits.append(
            dict(commit=sha, identifiers=sorted(named), modules=sorted({n.split("/")[0] for n in names}))
        )
    rows = []
    net = batch.changes({branch: old}, {branch: new}).get(branch, {}).get("files", [])
    for name in net:
        kind, groups = classify(branch, name)
        hints = sorted(mapping[name])
        cases = sorted(set().union(*(probes[key] for key in hints)))
        if kind == "review-doc":
            level = "confirm-inputs"
        elif kind in ("product", "test") and cases:
            level = "targeted-plus-pilot"
        else:
            level = "expanded"
        rows.append(dict(file=name, kind=kind, groups=groups, hints=hints, paired=cases, level=level))
    return dict(before=old, after=new, commits=commits, files=rows)


def report(old, new, tags):
    refs, probes = links()
    unknown = sorted(set(tags) - refs.keys())
    cases = sorted(set().union(*(refs.get(x, set()) for x in tags)))
    return dict(
        before=old,
        after=new,
        changed={
            key: impact(key, old[key], new[key], refs, probes) for key in sorted(old) if old[key] != new[key]
        },
        requested=sorted(set(tags)),
        issues=cases,
        paired=sorted(set().union(*(probes[x] for x in cases))),
        unmapped=unknown,
        noPaired=[x for x in cases if not probes[x]],
        credit=False,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("prior", type=Path)
    cli.add_argument("next", type=Path)
    cli.add_argument("--ids", nargs="+", default=[])
    args = cli.parse_args()
    require(all(IDENTIFIER.fullmatch(tag) for tag in args.ids), "Use exact ticket, F, W or contract IDs")
    old, new = map(batch.read_pins, (args.prior, args.next))
    for commit in set(old.values()) | set(new.values()):
        require(batch.oid(ROOT, commit + "^{commit}") == commit, "Need local commit")
    print(json.dumps(report(old, new, args.ids), indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
