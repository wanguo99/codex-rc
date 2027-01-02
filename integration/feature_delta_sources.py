"""Read-only frontend change attribution from pinned objects, without executing the candidate."""

import ast
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cache
from pathlib import PurePosixPath
import re

from batch import BE, FE, ROOT, git, require, validate
from coverage_index import index, jsonlines

MAP = "scripts/frontend_acceptance/fe13_mapping_candidate.py"
SOURCE = "scripts/frontend_acceptance/fe13_mapping_sources.py"
CANDIDATES = "docs/progress/frontend-fe13-features.jsonl"
LEDGER = "docs/progress/frontend.jsonl"
RESULTS = "docs/progress/frontend-fe13-results.jsonl"
PRODUCT = "2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659"
VITE = "rust-frontend/vite.config.ts"
UI = "rust-frontend/src/"
TESTS = "rust-frontend/tests/"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)
SPAN = re.compile(r"([^:]+):([1-9]\d*)(?:-([1-9]\d*))?$")
TITLE = re.compile(r"""^\s*test\(\s*['"]([FW]\d{2}-(?:\d{3})(?:[,/]\d{3})*)\b""")
UNCHANGED = (
    "docs/product-inventory",
    "docs/api-v2.json",
    LEDGER,
    CANDIDATES,
    RESULTS,
    SOURCE,
    "rust-frontend/package.json",
    "rust-frontend/package-lock.json",
)


@cache
def content(commit, name):
    require(re.fullmatch("[0-9a-f]{40}", commit), "Use complete commit IDs")
    return git(ROOT, "show", commit + ":" + name).decode()


@cache
def identity(commit, name):
    return git(ROOT, "rev-parse", "--verify", commit + ":" + name).decode().strip()


def source_check(before, after):
    for pins in (before, after):
        validate(pins)
    require(before[BE] == after[BE] and before["main"] == after["main"], "Review backend/main separately")
    old, new = before[FE], after[FE]
    unchanged = {}
    for path in UNCHANGED:
        blob = identity(old, path)
        require(blob == identity(new, path), "Review changes to " + path)
        unchanged[path] = blob
    for path in ("docs/product-inventory", "docs/api-v2.json"):
        require(unchanged[path] == identity(after["main"], path), "Canonical main inventory differs")
    require(f'PRODUCT = "{PRODUCT}"' in content(new, SOURCE), "Review changed FE13 coordinate base")
    return unchanged


def scope(path):
    if path.startswith(UI):
        return "前端源码"
    if path.startswith(TESTS):
        return "前端测试"
    if path == VITE:
        return "构建配置"
    if path == MAP:
        return "定位工具"
    raise ValueError("Unreviewed frontend change: " + path)


def spans(patch):
    """Both sides of a zero-context diff. An insertion is not an edit to its preceding line."""
    pairs = []
    for a, na, b, nb in HUNK.findall(patch):
        changes = []
        for start, length in ((a, na), (b, nb)):
            low, size = int(start), int(length or "1")
            changes.append(range(low, low + size))
        pairs.append(changes)
    return pairs


def ranges(changes):
    return ",".join(
        str(lines.start) if len(lines) == 1 else f"{lines.start}-{lines.stop - 1}"
        for lines in changes
        if lines
    )


def touches(lines, start, end):
    require(0 < start <= end, "Bad anchor span")
    return any(part and part.start <= end and start < part.stop for part in lines)


@dataclass
class Change:
    path: str
    left: str
    right: str
    old: list
    new: list

    def row(self):
        return [
            self.path,
            scope(self.path),
            self.left,
            self.right,
            str(sum(map(len, self.old))),
            str(sum(map(len, self.new))),
            ranges(self.old),
            ranges(self.new),
        ]


def changes(old, new):
    common = (
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--diff-algorithm=myers",
        "--no-indent-heuristic",
    )
    raw = git(ROOT, "diff", *common, "--raw", "--no-abbrev", old, new).decode()
    result = {}
    for line in raw.splitlines():
        meta, path = line.split("\t")
        mode1, mode2, a, b, status = meta[1:].split()
        require(
            status == "M" and mode1 == mode2 and mode1 in ("100644", "100755"),
            "Review added, removed, renamed or mode-changing files before attribution",
        )
        scope(path)
        patch = git(ROOT, "diff", *common, "-U0", old, new, "--", path).decode()
        pieces = spans(patch)
        require(pieces and path not in result, "Missing text diff")
        left, right = zip(*pieces, strict=True)
        result[path] = Change(path, a, b, list(left), list(right))
    require(result, "No changed frontend objects")
    return result


def rules(source):
    """Read only literal registrations. Do not import or run candidate mapping scripts."""
    strings = {}

    def literal(value):
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return value.value
        if isinstance(value, ast.Name) and value.id in strings:
            return strings[value.id]
        if isinstance(value, ast.JoinedStr):
            values = []
            for part in value.values:
                if isinstance(part, ast.FormattedValue):
                    require(part.format_spec is None and part.conversion == -1, "Unsupported formatting")
                    part = part.value
                values.append(literal(part))
            return "".join(values)
        raise ValueError("Expected a literal FE13 anchor")

    for node in ast.parse(source).body:
        if (
            not isinstance(node, ast.Assign)
            or len(node.targets) != 1
            or not isinstance(node.targets[0], ast.Name)
        ):
            continue
        key = node.targets[0].id
        if key == "REPLACEMENTS":
            result = {}
            require(isinstance(node.value, ast.Dict), "Expected registration table")
            for k, v in zip(node.value.keys, node.value.values, strict=True):
                ref = literal(k)
                require(ref not in result and isinstance(v, ast.Tuple) and len(v.elts) == 2, "Invalid rule")
                result[ref] = tuple(map(literal, v.elts))
            return result
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            strings[key] = literal(node.value)
    raise ValueError("Missing FE13 registration table")


@cache
def coordinates(path, commit):
    base = content(PRODUCT, path.removeprefix("rust-")).splitlines()
    candidate = content(commit, path).splitlines()
    blocks = SequenceMatcher(None, base, candidate, autojunk=False).get_matching_blocks()
    return {a + i + 1: b + i + 1 for a, b, length in blocks for i in range(length)}


def locate(ref, commit, replacements):
    match = SPAN.fullmatch(ref)
    require(match, "Bad FE13 candidate location")
    path, first, last = match.groups()
    start, end = int(first), int(last or first)
    require(0 < start <= end, "Invalid source location")
    positions = coordinates(path, commit)
    if start in positions and all(
        positions.get(i) == positions[start] + i - start for i in range(start, end + 1)
    ):
        return path, positions[start], positions[end], "原文"
    if ref not in replacements:
        return None
    target, fragment = replacements[ref]
    matches = [i for i, line in enumerate(content(commit, target).splitlines(), 1) if fragment in line]
    require(len(matches) == 1, "Recheck missing or ambiguous anchor: " + ref)
    return target, matches[0], matches[0], "登记替换"


def location(item):
    if not item:
        return ""
    path, start, end, kind = item
    pos = str(start) if start == end else f"{start}-{end}"
    return f"{path}:{pos}（{kind}）"


def hit(item, delta, side):
    if not item or item[0] not in delta:
        return False
    return touches(getattr(delta[item[0]], side), item[1], item[2])


def anchor_rows(old, new, delta, ids):
    mapping = index(jsonlines(new, CANDIDATES), "FE13")
    require(mapping.keys() == ids, "Compare the current feature and interaction IDs")
    before, after = rules(content(old, MAP)), rules(content(new, MAP))
    changed = {ref for ref in before.keys() | after.keys() if before.get(ref) != after.get(ref)}
    rows, seen = [], set()
    for key, r in sorted(mapping.items()):
        for ref in sorted(set(r.get("rustCandidates", [])) | set(r.get("rustReviewed", []))):
            targets = {ref.split(":")[0]}
            for ruleset in (before, after):
                if ref in ruleset:
                    targets.add(ruleset[ref][0])
            if targets.isdisjoint(delta) and ref not in changed:
                continue
            a = locate(ref, old, before)
            b = locate(ref, new, after)
            if not a or not b:
                kind = "定位待核"
            elif hit(a, delta, "old") or hit(b, delta, "new"):
                kind = "变更行"
            else:
                kind = "同文件"
            category = "新增" if ref not in before else "移除" if ref not in after else "修改"
            rows.append([key, kind, ref, location(a), location(b), category if ref in changed else ""])
            seen.add(ref)
    require(changed <= seen, "Review unreferenced mapping rule")
    return rows


def tagged_titles(source):
    """A title explicitly naming several IDs is a test scope, not an assertion count."""
    for number, line in enumerate(source.splitlines(), 1):
        match = TITLE.match(line)
        if match:
            domain, suffix = match[1].split("-")
            for item in re.split("[,/]", suffix):
                yield domain + "-" + item, number, match[1]


def test_rows(old, new, delta, ids):
    rows = []
    for path, change in sorted(delta.items()):
        if not path.startswith(TESTS):
            continue
        for commit, label, lines in ((new, "本版", change.new), (old, "旧版", change.old)):
            for key, n, title in tagged_titles(content(commit, path)):
                require(key in ids, "No such inventory ID in changed test title: " + key)
                modified = touches(lines, n, n)
                if label == "本版" or modified:
                    rows.append([key, "标题变更" if modified else "同测试文件", label, f"{path}:{n}", title])
    return sorted(rows)


def imports(text):
    # Only literal, relative ESM dependencies in the tracked test tree.
    return re.findall(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"](\.[^'"]+)['"]""", text)


def test_importers(commit, changed):
    """Follow literal imports to identify shared helpers and public test entry points."""
    raw = git(ROOT, "ls-tree", "-r", "--name-only", commit, "--", TESTS).decode().splitlines()
    paths = {p for p in raw if PurePosixPath(p).suffix in (".js", ".mjs", ".ts", ".mts")}
    todo = paths & set(changed)
    if not todo:
        return {}
    dependencies = {}
    for path in sorted(paths):
        links = set()
        for ref in imports(content(commit, path)):
            parts = list(PurePosixPath(path).parent.parts)
            for part in PurePosixPath(ref).parts:
                if part == "..":
                    require(parts, "Import leaves repository")
                    parts.pop()
                else:
                    parts.append(part)
            name = "/".join(parts)
            links.update(
                f for suffix in ("", ".ts", ".mjs", ".js", "/index.ts") if (f := name + suffix) in paths
            )
        dependencies[path] = links
    via = {path: [path] for path in sorted(todo)}
    while todo:
        previous = set(via)
        todo = set()
        for path, links in dependencies.items():
            if path not in previous and (choices := sorted(links & previous)):
                source = min(choices, key=lambda item: (len(via[item]), item))
                via[path] = [path, *via[source]]
                todo.add(path)
    return via


def ledger_rows(new, delta, ledger):
    """The pre-split frontend/ only counts at its original commit and matching original blob."""
    from coverage_index import latest

    former = {p.removeprefix("rust-"): p for p in delta if p.startswith("rust-frontend/")}
    result = []
    for key, item in sorted(ledger.items()):
        record = latest(item)
        for raw in record["locations"]:
            path = raw.split(":")[0]
            if path not in delta and path not in former:
                continue
            commit = record["commit"]
            if path in former:
                require(
                    identity(commit, path) == identity(PRODUCT, path), "Recheck pre-split source: " + path
                )
                current, kind = former[path], "迁移前同源"
            else:
                identity(commit, path)
                current, kind = path, "同路径"
            refs = record.get("evidence", {}).get("references", [])
            result.append([key, kind, raw, commit, current, refs])
    for line, item in enumerate(jsonlines(new, RESULTS), 1):
        for raw in item.get("evidence", []):
            if raw.split(":")[0] in delta:
                path = raw.split(":")[0]
                test_commit = item.get("testCommit", item["commit"])
                if location_ref := SPAN.fullmatch(raw):
                    source = content(test_commit, path)
                    require(
                        0
                        < int(location_ref[2])
                        <= int(location_ref[3] or location_ref[2])
                        <= len(source.splitlines()),
                        "Wrong historical test lines",
                    )
                refs = [f"{RESULTS}:{line}"]
                if test_commit != item["commit"]:
                    refs.append("testCommit=" + test_commit)
                result.append([item["id"], "旧测试记录", raw, item["commit"], path, refs])
    return result


def commands(new, importers):
    """Find explicit scripts and globs. No npm evaluation or inferred execution."""
    import json

    scripts = json.loads(content(new, "rust-frontend/package.json"))["scripts"]
    patterns = {
        k: re.findall(r"""(?:^|\s)(tests/[^'"\s;&]+\.(?:mjs|js|ts))(?:$|(?=\s))""", v)
        for k, v in scripts.items()
    }
    rows = []
    for path, chain in sorted(importers.items()):
        relative = PurePosixPath(path).relative_to("rust-frontend")
        direct = sorted(name for name, files in patterns.items() if any(relative.match(p) for p in files))
        kind = "自身变化" if len(chain) == 1 else "直接引入" if len(chain) == 2 else "间接引入"
        rows.append([path, kind, chain[-1], direct, chain])
    return rows
