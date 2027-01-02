"""Resolve source candidates in the two frozen Web trees without guessing from file names."""

from collections import defaultdict
from difflib import SequenceMatcher
from functools import cache
import json

from fe11_baseline import lines, require, tree
from fe11_features import Sources, compare, span, unique_lines
from fe11_snapshot import CURRENT
from fe13_inventory import history_tables
from fe13_mapping_review import ORIGIN, SITES
from matrix import BOOK, ROOT

# 013b64c1:frontend and this product tree are identical. Only the printed path
# changes after migration. Never look up FE11 locations in the restored A tree.
PRODUCT = "2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659"
HISTORY = "013b64c14359afa1ff67cc3f2345e66a95a7ade4"


def rebase(ref):
    require(ref.startswith("frontend/"), f"Expected historical frontend location {ref}")
    return "rust-" + ref


def parts(ref):
    name, location = ref.rsplit(":", 1)
    start, _, end = location.partition("-")
    return name, int(start), int(end or start)


@cache
def contents(commit, path):
    require(path in tree(commit), f"Missing {commit}:{path}")
    return lines(tree(commit)[path])


@cache
def excerpt(commit, ref):
    name, start, end = parts(ref)
    body = contents(commit, name)
    require(0 < start <= end <= len(body), f"Bad anchor {commit}:{ref}")
    return body[start - 1 : end]


@cache
def checkout(path):
    file = ROOT / path
    require(
        file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(ROOT),
        f"Missing checkout path {path}",
    )
    return file.read_text(encoding="utf-8").splitlines()


def check_checkout(ref):
    """Optional drift check. Historical and currently tested sources remain distinct."""
    old = ref.removeprefix("rust-") if ref.startswith("rust-frontend/") else ref
    commit = PRODUCT if ref != old else CURRENT
    path, start, end = parts(ref)
    require(checkout(path)[start - 1 : end] == excerpt(commit, old), f"Changed checkout anchor {ref}")


@cache
def unique(commit):
    return unique_lines(
        (path, lines(blob))
        for path, blob in tree(commit).items()
        if path.startswith(("frontend/src/", "frontend/public/", "frontend/index.html"))
        and path.endswith((".vue", ".ts", ".js", ".mjs", ".css", ".html"))
    )


@cache
def unchanged_lines(old, current):
    """Only project lines inside unchanged diff blocks, never the nearest line of an edit."""
    a, b = lines(old), lines(current)
    return {
        i + delta + 1: j + delta + 1
        for i, j, count in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
        if count >= 3
        for delta in range(count)
        if len(a[i + delta].strip()) >= 10
    }


@cache
def locate(revision, source):
    path, start, end = parts(source)
    previous = contents(revision, path)
    current = contents(CURRENT, path)
    origin = compare(source, previous, current).get("current")
    if not origin:
        # A changed definition can retain only part of an old block.
        common = unchanged_lines(tree(revision)[path], tree(CURRENT)[path])
        line = next((common[i] for i in range(start, end + 1) if i in common), None)
        if line:
            origin = span(path, line, line)
    if not source.startswith("frontend/"):
        return origin, []
    result = {}
    if path in tree(PRODUCT):
        direct = compare(source, previous, contents(PRODUCT, path))
        if "current" in direct:
            result[path] = direct["current"]
    # Several services may now reside in separate modules. Retain one unique
    # source line per destination file. A text match is a navigation aid only.
    for n in range(start, end + 1):
        text = previous[n - 1].strip()
        if unique(revision).get(text) == f"{path}:{n}":
            candidate = unique(PRODUCT).get(text)
            if candidate:
                result.setdefault(candidate.split(":")[0], candidate)
    return origin, list(result.values())


def unit_sites(units):
    """History used the opposite rule for an empty plan. Never carry its verdict forward."""
    replacements = {
        "U0529": "PlanHistoryTests.test_empty_update_keeps_snapshot_but_deletion_still_forbids_resurrection",
        "U0535": "HistoryProposalTests.test_buffered_empty_update_keeps_latest_valid_steps_and_rejects_older_turns",
    }
    sources = Sources(CURRENT)
    result = {}
    for key, record in units.items():
        trace = sources.archived(record)
        if key in replacements:
            require(trace["body"] == "missing" and trace["supersededAssertions"], f"Review {key}")
            path = parts(record["source"])[0]
            start, end = sources.tests(path)[replacements[key]]
            result[key] = dict(source=span(path, start, end), body="superseded")
        else:
            require("currentTest" in trace, f"Review removed method {key}")
            result[key] = dict(source=trace["currentTest"], body=trace["body"])
    return result


class Locations:
    def __init__(self, changes):
        self.changes = changes
        # The sync revised only some references. Never move the other anchors
        # of the same F/W to the commit which happened to change its wording.
        self.initial = {
            row["id"]: row
            for name, data in history_tables(BOOK).items()
            if name.startswith(("features/F", "interactions/W"))
            for row in map(json.loads, data.splitlines())
        }
        self.base = json.loads((BOOK / "baseline.json").read_bytes())["review014c2f5e"]
        self.reviewed = {}
        for group, sites in SITES.items():
            for key in group.split():
                require(key not in self.reviewed, f"Duplicate review {key}")
                self.reviewed[key] = ["frontend/src/" + site for site in sites.split()]
        self.unresolved = defaultdict(list)

    def revision(self, key, field, source):
        initial = self.initial[key]
        if source in initial[field]:
            return initial.get("revision", self.base)
        require(len(self.changes[key]) == 1, f"Identify revision for {key} {source}")
        return self.changes[key][0]

    def web(self, item, reviewed):
        key = item["id"]
        field = "sources" if key.startswith("W") else "frontend"
        origin, matched = {}, {}
        for source in item[field]:
            if not source.startswith("frontend/"):
                # F24-155 also declares the shared container job in the Web column.
                continue
            revision = self.revision(key, field, source)
            old, candidates = locate(revision, source)
            if old:
                origin.setdefault(old.split(":")[0], old)
            for ref in candidates:
                matched.setdefault(ref.split(":")[0], ref)
        curated = self.reviewed.get(key, []) + list(reviewed)
        for ref in curated:
            excerpt(PRODUCT, ref)
        # A manually reviewed branch takes precedence over a text match in
        # the same file. A test reference cannot substitute for a UI entry.
        for site in curated:
            matched.pop(site.split(":")[0], None)
        if key in ORIGIN:
            ref = ORIGIN[key]
            excerpt(CURRENT, ref)
            origin[ref.split(":")[0]] = ref
        if not origin:
            self.unresolved["origin"].append(key)
        if not matched and not curated:
            self.unresolved["rust"].append(key)
        row = {"origin": sorted(origin.values())}
        if matched:
            row["rustCandidates"] = sorted(map(rebase, matched.values()))
        if curated:
            row["rustReviewed"] = sorted(set(map(rebase, curated)))
        return row

    def server(self, item, reviewed):
        key = item["id"]
        result = {}
        for ref in item["backend"]:
            revision = self.revision(key, "backend", ref)
            site, _ = locate(revision, ref)
            if site:
                result.setdefault(site.split(":")[0], site)
        for site in reviewed:
            if site.startswith("backend/"):
                excerpt(CURRENT, site)
                result[site.split(":")[0]] = site
        require(result, f"Missing service/tool candidate {key}")
        return sorted(result.values())
